//! 判卷机核心对表测试（kernel_parity）——Rust v1 内核对 Python 实跑向量逐条断言
//! （RUL rust-core-v1 的验收面；执法门＝py/kernel_check.py 第十七道「内核对表」门）。
//!
//! 向量来源：generated/model/kernel-vectors.json（py/kernel_vectors.py 实跑
//! py/tide_poc.py 法源产出——95 条公式〔tier/canon/canon_free/content_parts/identity〕
//! ＋全部公理〔version〕＋ 2^n 组 ctx_version〔全部公理子集，正逆双喂〕
//! ＋退人档 3 例＋公理版本退人半边 2 例）。权威不翻：向量面由 Python 法源定义。

use sihankor_core::alpha::{canonical, canon_free, Tier};
use sihankor_core::boundary::json_in::parse_json;
use sihankor_core::canon::JVal;
use sihankor_core::identity::{
    axiom_version, content_parts, ctx_version, derive_identity, render_identities_tsv,
    recompute_all, FormulaRec, IdentityRow,
};
use std::collections::BTreeMap;
use std::path::PathBuf;

fn repo_root() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("../..")
        .canonicalize()
        .expect("仓库根解析失败")
}

fn vectors() -> JVal {
    let path = repo_root().join("generated/model/kernel-vectors.json");
    let text = std::fs::read_to_string(&path)
        .unwrap_or_else(|e| panic!("读不到向量件 {path:?}：{e}（先跑 python3 py/kernel_vectors.py 落盘）"));
    parse_json(&text).expect("向量件 JSON 解析失败")
}

fn obj_get<'a>(v: &'a JVal, key: &str) -> &'a JVal {
    match v {
        JVal::Obj(rows) => rows
            .iter()
            .find(|(k, _)| k == key)
            .map(|(_, v)| v)
            .unwrap_or_else(|| panic!("向量行缺键 {key}")),
        _ => panic!("向量行非对象"),
    }
}

fn as_str(v: &JVal) -> String {
    match v {
        JVal::Str(s) => s.clone(),
        JVal::Null => String::new(),
        _ => panic!("向量值非串"),
    }
}

fn is_null(v: &JVal) -> bool {
    matches!(v, JVal::Null)
}

fn as_arr(v: &JVal) -> &[JVal] {
    match v {
        JVal::Arr(items) => items,
        _ => panic!("向量值非数组"),
    }
}

fn tier_of(v: &JVal) -> Tier {
    match as_str(v).as_str() {
        "alpha_normalized" => Tier::AlphaNormalized,
        "unsupported" => Tier::Unsupported,
        other => panic!("未知档位 {other}"),
    }
}

fn opt_text(v: &JVal) -> Option<String> {
    if is_null(v) {
        None
    } else {
        Some(as_str(v))
    }
}

/// 公理版本表（向量 axioms 节实跑值——Python 法源定义）。
fn version_table(v: &JVal) -> BTreeMap<String, String> {
    let mut out = BTreeMap::new();
    for a in as_arr(obj_get(v, "axioms")) {
        out.insert(as_str(obj_get(a, "axiom_id")), as_str(obj_get(a, "version")));
    }
    out
}

#[test]
fn formulas_canonical_and_canon_free_match_python() {
    let v = vectors();
    for f in as_arr(obj_get(&v, "formulas")) {
        let fid = as_str(obj_get(f, "fact_id"));
        let expr = as_str(obj_get(f, "expression"));
        // 第一规范形
        let (tier, canon) = canonical(&expr);
        assert_eq!(
            tier,
            tier_of(obj_get(f, "tier")),
            "{fid} 档位对不上（expr={expr:?}）"
        );
        assert_eq!(
            canon,
            opt_text(obj_get(f, "canon")),
            "{fid} canon 对不上（expr={expr:?}）"
        );
        // 第二规范形
        let (cf_tier, cf) = canon_free(&expr);
        assert_eq!(
            cf_tier,
            tier_of(obj_get(f, "canon_free_tier")),
            "{fid} canon_free 档位对不上"
        );
        assert_eq!(
            cf,
            opt_text(obj_get(f, "canon_free")),
            "{fid} canon_free 对不上（expr={expr:?}）"
        );
    }
}

#[test]
fn formulas_identity_chain_matches_python() {
    let v = vectors();
    let axioms = version_table(&v);
    // 从向量面重建公式记录（fact_id／expression／ctx／derived）
    let recs: Vec<FormulaRec> = as_arr(obj_get(&v, "formulas"))
        .iter()
        .map(|f| FormulaRec {
            fact_id: as_str(obj_get(f, "fact_id")),
            expression: as_str(obj_get(f, "expression")),
            axiom_context: as_arr(obj_get(f, "ctx"))
                .iter()
                .map(as_str)
                .collect(),
            derived_from: as_arr(obj_get(f, "derived"))
                .iter()
                .map(as_str)
                .collect(),
        })
        .collect();
    let rows: BTreeMap<String, IdentityRow> = recompute_all(&axioms, &recs)
        .expect("全册重算失败")
        .into_iter()
        .map(|r| (r.fact_id.clone(), r))
        .collect();
    for f in as_arr(obj_get(&v, "formulas")) {
        let fid = as_str(obj_get(f, "fact_id"));
        let want_ident = as_str(obj_get(f, "identity"));
        let row = rows.get(&fid).unwrap_or_else(|| panic!("{fid} 重算缺行"));
        assert_eq!(row.identity, want_ident, "{fid} 身份对不上（权威＝Python 法源）");
        // content_parts 原串（身份三元组编码的明文面）
        let ups: Vec<String> = as_arr(obj_get(f, "derived"))
            .iter()
            .map(|u| rows[&as_str(u)].identity.clone())
            .collect();
        let ctx_versions: Vec<String> = as_arr(obj_get(f, "ctx"))
            .iter()
            .map(|a| axioms[&as_str(a)].clone())
            .collect();
        let parts = content_parts(
            &as_str(obj_get(f, "expression")),
            &ctx_versions,
            opt_text(obj_get(f, "canon")).as_deref(),
            &ups,
        );
        assert_eq!(
            parts,
            as_str(obj_get(f, "content_parts")),
            "{fid} content_parts 原串对不上"
        );
    }
}

#[test]
fn rust_recompute_matches_python_identities_tsv_on_disk() {
    // 全册重算的 TSV 渲染与盘上 Python 面（generated/model/identities.tsv）逐字节对
    let v = vectors();
    let axioms = version_table(&v);
    let recs: Vec<FormulaRec> = as_arr(obj_get(&v, "formulas"))
        .iter()
        .map(|f| FormulaRec {
            fact_id: as_str(obj_get(f, "fact_id")),
            expression: as_str(obj_get(f, "expression")),
            axiom_context: as_arr(obj_get(f, "ctx")).iter().map(as_str).collect(),
            derived_from: as_arr(obj_get(f, "derived")).iter().map(as_str).collect(),
        })
        .collect();
    let rows = recompute_all(&axioms, &recs).expect("全册重算失败");
    let tsv = render_identities_tsv(&rows);
    let disk = std::fs::read_to_string(repo_root().join("generated/model/identities.tsv"))
        .expect("读不到盘上 generated/model/identities.tsv");
    assert_eq!(
        tsv, disk,
        "Rust 重算 TSV 必须与 Python 面 identities.tsv 逐字节一致"
    );
}

#[test]
fn axioms_version_and_both_normal_forms_match_python() {
    let v = vectors();
    for a in as_arr(obj_get(&v, "axioms")) {
        let aid = as_str(obj_get(a, "axiom_id"));
        let stmt = as_str(obj_get(a, "statement"));
        assert_eq!(
            axiom_version(&stmt),
            as_str(obj_get(a, "version")),
            "{aid} 公理版本对不上（＝sha16(canon or statement)）"
        );
        let (tier, canon) = canonical(&stmt);
        assert_eq!(tier, tier_of(obj_get(a, "tier")), "{aid} 档位对不上");
        assert_eq!(canon, opt_text(obj_get(a, "canon")), "{aid} canon 对不上");
        let (cf_tier, cf) = canon_free(&stmt);
        assert_eq!(cf_tier, tier_of(obj_get(a, "canon_free_tier")), "{aid} cf 档位对不上");
        assert_eq!(cf, opt_text(obj_get(a, "canon_free")), "{aid} canon_free 对不上");
    }
}

#[test]
fn ctx_version_all_subsets_match_python() {
    // 全部公理的全部子集（含空集）：正序喂入对上 Python；逆序喂入双侧都吸收
    let v = vectors();
    let axioms = version_table(&v);
    let mut n = 0usize;
    for c in as_arr(obj_get(&v, "ctx_versions")) {
        let ids: Vec<String> = as_arr(obj_get(c, "ids")).iter().map(as_str).collect();
        let versions: Vec<String> = ids.iter().map(|a| axioms[a].clone()).collect();
        let want = as_str(obj_get(c, "ctx_version"));
        assert_eq!(ctx_version(&versions), want, "ctx_version({ids:?}) 对不上");
        // Python 侧逆序喂入自证（ctxVersion_perm：sorted 吸收顺序）
        assert_eq!(
            as_str(obj_get(c, "ctx_version_rev")), want,
            "向量自证红：Python 逆序喂入不同（{ids:?}）"
        );
        // Rust 侧逆序喂入同理
        let mut rev = versions.clone();
        rev.reverse();
        assert_eq!(ctx_version(&rev), want, "Rust 逆序喂入不同（{ids:?}）");
        n += 1;
    }
    assert_eq!(n, 1usize << axioms.len(),
               "应为 2^n 组（全部公理子集，含空集；n＝公理条数）");
}

#[test]
fn human_tier_matches_python() {
    // 退人档口径：unsupported 档、无 canon、身份＝human: 前缀（机械派生被禁止）
    let v = vectors();
    for h in as_arr(obj_get(&v, "human_cases")) {
        let fid = as_str(obj_get(h, "fact_id"));
        let expr = as_str(obj_get(h, "expression"));
        let (tier, canon) = canonical(&expr);
        assert_eq!(tier, Tier::Unsupported, "{fid} 应为退人档");
        assert!(canon.is_none(), "{fid} 退人档无 canon");
        let (cf_tier, cf) = canon_free(&expr);
        assert_eq!(cf_tier, Tier::Unsupported, "{fid} canon_free 应为退人档");
        assert!(cf.is_none(), "{fid} 退人档无 canon_free");
        let (t2, c2, ident) = derive_identity(&fid, &expr, &[], &[]);
        assert_eq!((t2, c2.is_none()), (Tier::Unsupported, true));
        assert_eq!(ident, as_str(obj_get(h, "identity")), "{fid} 退人档身份对不上");
        assert_eq!(ident, format!("human:{fid}"), "退人档身份形＝human:+fact_id");
    }
}

#[test]
fn unsupported_axiom_version_eats_raw_statement() {
    // 公理版本退人半边：解析不了 → sha16(statement)（canon 空档吃原文）
    let v = vectors();
    for u in as_arr(obj_get(&v, "unsupported_axiom_version")) {
        let stmt = as_str(obj_get(u, "statement"));
        assert_eq!(
            axiom_version(&stmt),
            as_str(obj_get(u, "version")),
            "退人公理版本应＝sha16(原文)（stmt={stmt:?}）"
        );
    }
}

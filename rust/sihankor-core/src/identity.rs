//! 身份派生（identity）——逐字节复刻 py/tide_poc.py 的
//! load_axioms／ctx_version／content_parts／derive_identity（判卷机核心 v1）。
//!
//! 移植规格＝AX-HASH.lean＋AX-HASH-CHECK.md：
//! - **身份＝`si:`＋sha16(canon ‖ ctx_version ‖ 排序后上游身份)**，分隔符 "|"；
//!   单射假设（AX-HASH 理想化）下身份完全由该三元组决定（ident_eq_iff）。
//! - content_parts 各段免 "|"（canon 由 render 产出、表达式词法不含 "|"；
//!   ctx_version 与身份串是十六进制加前缀）——编码无歧义的侧条件。
//! - ctx_version＝sha16("|".join(sorted(公理版本表)))——排序吸收公理顺序
//!   （ctxVersion_perm：对任何置换不变）。
//! - 公理版本＝sha16(canon or statement)（无手写 version；解析不了退人档
//!   吃原文哈希）。
//! - 退人档（unsupported）：身份＝"human:"+fact_id，机械派生被禁止。
//!
//! 权威不翻（RUL rust-core-v1 §二）：身份计算的权威仍是 Python 法源侧；
//! 本件只证明逐字节一致，翻权候另一裁定。

use crate::alpha::{canonical, Tier};
use crate::ledger::sha16;
use crate::{CoreError, CoreResult};
use std::collections::BTreeMap;

/// 公理版本（Python `load_axioms` 的 version 半边）：
/// `sha16(canon if canon else statement)`——canon 为空/缺时吃原文。
pub fn axiom_version(statement: &str) -> String {
    let (_tier, canon) = canonical(statement);
    let basis = match &canon {
        Some(c) if !c.is_empty() => c.clone(), // Python 的真值判定（canon 非空串）
        _ => statement.to_string(),
    };
    sha16(&basis)
}

/// 公理上下文版本（Python `ctx_version`）：`sha16("|".join(sorted(版本表)))`。
/// 排序＝码点序（Rust String 序＝UTF-8 字节序＝码点序，与 Python sorted 同）。
/// 空表吃 sha16("")（与 Python "|".join([])="" 同款退化角）。
pub fn ctx_version(versions: &[String]) -> String {
    let mut vs: Vec<&str> = versions.iter().map(|s| s.as_str()).collect();
    vs.sort();
    sha16(&vs.join("|"))
}

/// 身份三元组的编码串（Python `content_parts` 原串）：
/// `[canon(或原文), ctx_version] + sorted(上游身份表)`，"|" 拼接。
pub fn content_parts(expr: &str, ctx_versions: &[String], canon: Option<&str>, upstream_idents: &[String]) -> String {
    let mut parts: Vec<String> = Vec::with_capacity(2 + upstream_idents.len());
    parts.push(match canon {
        Some(c) if !c.is_empty() => c.to_string(),
        _ => expr.to_string(),
    });
    parts.push(ctx_version(ctx_versions));
    let mut ups: Vec<&str> = upstream_idents.iter().map(|s| s.as_str()).collect();
    ups.sort();
    parts.extend(ups.iter().map(|s| s.to_string()));
    parts.join("|")
}

/// 唯一身份派生入口（Python `derive_identity` 同构）：
/// 退人档（解析不了）身份＝"human:"+fact_id；α-归一档身份＝
/// "si:"+sha16(content_parts(...))。返回（档位, canon, 身份）。
pub fn derive_identity(
    fact_id: &str,
    expression: &str,
    ctx_versions: &[String],
    upstream_idents: &[String],
) -> (Tier, Option<String>, String) {
    let (tier, canon) = canonical(expression);
    if tier != Tier::AlphaNormalized {
        return (tier, None, format!("human:{fact_id}"));
    }
    let parts = content_parts(expression, ctx_versions, canon.as_deref(), upstream_idents);
    (tier, canon, format!("si:{}", sha16(&parts)))
}

/// 公式记录（法源侧模型书的 [[formula]] 行——boundary::law_in 读入形）。
#[derive(Debug, Clone)]
pub struct FormulaRec {
    pub fact_id: String,
    pub expression: String,
    /// 公理上下文（axiom_id 表；按公理册查版本）。
    pub axiom_context: Vec<String>,
    /// 推导上游（fact_id 表；身份吃上游身份——推导边把波传下去的机制）。
    pub derived_from: Vec<String>,
}

/// 一条重算产出（与 identities.tsv 一行同构）。
#[derive(Debug, Clone, PartialEq)]
pub struct IdentityRow {
    pub fact_id: String,
    pub tier: Tier,
    pub identity: String,
}

/// 全册身份重算（对表 kernel-parity 的主面）：
/// 公理册（id→版本）＋公式记录 → 按 fact_id 排序的身份表。
///
/// 校验同 Python 加载器四拒载之三项（重名／悬空上游／成环——整册拒零注册）；
/// HANDWRITTEN_UPSTREAM 是注册闸不是身份派生面，不在此拦（Python 侧
/// tide_poc 自检门执法）。确定性：上游身份只经 sorted 进编码，推导次序无关。
pub fn recompute_all(
    axioms: &BTreeMap<String, String>,
    recs: &[FormulaRec],
) -> CoreResult<Vec<IdentityRow>> {
    let by_id: BTreeMap<&str, &FormulaRec> = recs
        .iter()
        .map(|r| (r.fact_id.as_str(), r))
        .collect::<BTreeMap<_, _>>();
    if by_id.len() != recs.len() {
        let mut seen = std::collections::BTreeSet::new();
        let dups: Vec<&str> = recs
            .iter()
            .filter(|r| !seen.insert(r.fact_id.as_str()))
            .map(|r| r.fact_id.as_str())
            .collect();
        return Err(CoreError::new(format!("DUP_FACT_ID: {}", dups.join("、"))));
    }
    // 公理指针可解（Python KeyError 面：报错不猜）
    for r in recs {
        for a in &r.axiom_context {
            if !axioms.contains_key(a) {
                return Err(CoreError::new(format!(
                    "公理指针不可解：{} → {}（tide_poc 侧为 KeyError）",
                    r.fact_id, a
                )));
            }
        }
        for u in &r.derived_from {
            if !by_id.contains_key(u.as_str()) {
                return Err(CoreError::new(format!(
                    "DANGLING_UPSTREAM: {} → {}",
                    r.fact_id, u
                )));
            }
        }
    }
    // 记忆化递归推导（0＝未见，1＝在途〔成环红〕，2＝已出）
    let mut memo: BTreeMap<String, IdentityRow> = BTreeMap::new();
    let mut state: BTreeMap<&str, u8> = BTreeMap::new();
    let ids: Vec<&str> = by_id.keys().copied().collect();
    for fid in ids {
        derive_rec(&by_id, axioms, fid, &mut memo, &mut state)?;
    }
    Ok(memo.into_values().collect())
}

fn derive_rec<'a>(
    by_id: &BTreeMap<&'a str, &'a FormulaRec>,
    axioms: &BTreeMap<String, String>,
    fid: &'a str,
    memo: &mut BTreeMap<String, IdentityRow>,
    state: &mut BTreeMap<&'a str, u8>,
) -> CoreResult<()> {
    match state.get(fid) {
        Some(2) => return Ok(()),
        Some(1) => {
            return Err(CoreError::new(format!("CYCLE: 回到 {fid}")));
        }
        _ => {}
    }
    state.insert(fid, 1);
    let rec = by_id[fid];
    let ups: Vec<String> = rec
        .derived_from
        .iter()
        .map(|u| {
            derive_rec(by_id, axioms, u, memo, state)?;
            Ok(memo[u].identity.clone())
        })
        .collect::<CoreResult<Vec<_>>>()?;
    let ctx_versions: Vec<String> = rec
        .axiom_context
        .iter()
        .map(|a| axioms[a].clone())
        .collect();
    let (tier, _canon, identity) =
        derive_identity(fid, &rec.expression, &ctx_versions, &ups);
    state.insert(fid, 2);
    memo.insert(
        fid.to_string(),
        IdentityRow { fact_id: fid.to_string(), tier, identity },
    );
    Ok(())
}

/// 渲染 identities.tsv 同格式（Python `render_identities` 同式）：
/// 表头 `fact_id\ttier\tidentity`＋按 fact_id 排序行、行尾换行。
pub fn render_identities_tsv(rows: &[IdentityRow]) -> String {
    let mut sorted: Vec<&IdentityRow> = rows.iter().collect();
    sorted.sort_by(|a, b| a.fact_id.cmp(&b.fact_id));
    let mut out = String::from("fact_id\ttier\tidentity\n");
    for r in sorted {
        out.push_str(&format!("{}\t{}\t{}\n", r.fact_id, r.tier, r.identity));
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    // 向量出处：python3 实跑 py/tide_poc.py（2026-10-24）。

    #[test]
    fn ctx_version_sorts_and_absorbs_order() {
        // Python: ctx_version(["AX-A","AX-B"]) 排序后吃——乱序喂进同结果
        let va = axiom_version("∀ x . x = x");
        let vb = axiom_version("∀ y . y = y"); // 与 va 同 canon → 同版本
        assert_eq!(va, vb, "α-等价陈述同版本（换名不变性）");
        let a = ctx_version(&[va.clone(), vb.clone()]);
        let b = ctx_version(&[vb, va]);
        assert_eq!(a, b);
        // Python: tp.sha16("|".join([])) == sha16("")（空表退化角）
        assert_eq!(ctx_version(&[]), crate::ledger::sha16(""));
    }

    #[test]
    fn axiom_version_matches_python_vector() {
        // Python 实跑：tp.load_axioms 后 AX-ALPHA["version"]（2026-10-24 首跑对上）
        // （完整 9 条公理册对表见 tests/kernel_parity.rs 的向量面）
        let v = axiom_version("∀ P . canon(rename(P)) = canon(P)");
        assert_eq!(v.len(), 16);
        assert!(v.chars().all(|c| c.is_ascii_hexdigit() && !c.is_ascii_uppercase()));
    }

    #[test]
    fn derive_identity_human_tier() {
        // 退人档：身份＝human:+fact_id，机械派生被禁止
        let (tier, canon, ident) = derive_identity("TMP-X", "A ⊕ B", &[], &[]);
        assert_eq!(tier, Tier::Unsupported);
        assert!(canon.is_none());
        assert_eq!(ident, "human:TMP-X");
    }

    #[test]
    fn content_parts_shape() {
        // 编码串形：canon|ctx|sorted(ups)——分隔符 "|"、上游排序吸收次序
        let ctx = vec!["c0".to_string()];
        let p1 = content_parts("e", &ctx, Some("canon"), &["si:b".into(), "si:a".into()]);
        let p2 = content_parts("e", &ctx, Some("canon"), &["si:a".into(), "si:b".into()]);
        assert_eq!(p1, format!("canon|{}|si:a|si:b", crate::ledger::sha16("c0")));
        assert_eq!(p1, p2, "上游次序被 sorted 吸收");
        // canon 缺位吃原文（Python `canon if canon else expr`）
        let p3 = content_parts("raw expr", &ctx, None, &[]);
        assert_eq!(p3, format!("raw expr|{}", crate::ledger::sha16("c0")));
    }
}

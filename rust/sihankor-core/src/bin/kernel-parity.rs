//! sihankor-kernel-parity——判卷机核心 v1 的对表命令面（RUL rust-core-v1）。
//!
//! 用法：sihankor-kernel-parity [--root <仓库根>] [--out <产出目录>]
//! - 默认仓库根：从当前目录向上找 core/mathematical-model；
//! - 默认产出目录：<根>/generated/model/——写 rust-identities.tsv
//!   （与 Python 面 identities.tsv 同格式：`fact_id\ttier\tidentity` 表头＋按
//!   fact_id 排序行）。
//! - stdout 末行输出单行 JSON（tool/status/detail/forms_pending，仓规同形），
//!   detail 带源哈希（模型书与公理册逐件 sha16——新鲜度与溯源面）。
//! 退出码：0＝全册重算并落盘；1＝对表重算红；2＝用法错或异常。
//!
//! 权威不翻：身份计算的权威仍是 Python（py/tide_poc.py）；本命令重算一遍
//! Rust 面身份，逐行逐字节对表由第十七道门（py/kernel_check.py）执法。

use std::collections::BTreeMap;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use sihankor_core::boundary::law_in;
use sihankor_core::identity::{render_identities_tsv, recompute_all};
use sihankor_core::ledger::sha16;
use sihankor_core::{CoreError, CoreResult};

fn find_root() -> Option<PathBuf> {
    let mut dir = std::env::current_dir().ok()?;
    loop {
        if dir.join("core/mathematical-model").is_dir() && dir.join("core/law/axioms").is_dir() {
            return Some(dir);
        }
        if !dir.pop() {
            return None;
        }
    }
}

fn usage() -> ExitCode {
    eprintln!("用法：sihankor-kernel-parity [--root <仓库根>] [--out <产出目录>]");
    ExitCode::from(2)
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mut root: Option<PathBuf> = None;
    let mut out: Option<PathBuf> = None;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--root" => {
                i += 1;
                root = Some(PathBuf::from(args.get(i).unwrap_or_else(|| {
                    eprintln!("--root 缺值");
                    std::process::exit(2);
                })));
            }
            "--out" => {
                i += 1;
                out = Some(PathBuf::from(args.get(i).unwrap_or_else(|| {
                    eprintln!("--out 缺值");
                    std::process::exit(2);
                })));
            }
            _ => return usage(),
        }
        i += 1;
    }
    let root = match root.or_else(find_root) {
        Some(r) => r,
        None => {
            eprintln!("找不到仓库根（从当前目录向上找 core/mathematical-model）");
            return ExitCode::from(2);
        }
    };
    let out_dir = out.unwrap_or_else(|| root.join("generated/model"));
    match run(&root, &out_dir) {
        Ok(code) => ExitCode::from(code),
        Err(e) => {
            eprintln!("[kernel-parity] {e}");
            ExitCode::from(2)
        }
    }
}

/// 源哈希（模型书＋公理册逐件 sha16，按文件名序）——新鲜度与溯源面。
/// 哈希吃文件全文（与 Python sha16(文件全文) 同口径）。
fn source_hashes(root: &Path) -> CoreResult<BTreeMap<String, String>> {
    let mut out = BTreeMap::new();
    let model_dir = root.join("core/mathematical-model");
    let ax_dir = root.join("core/law/axioms");
    for dir in [model_dir, ax_dir] {
        let mut names: Vec<String> = std::fs::read_dir(&dir)
            .map_err(|e| CoreError::new(format!("读不到目录 {dir:?}：{e}")))?
            .filter_map(|e| e.ok())
            .map(|e| e.file_name().to_string_lossy().to_string())
            .filter(|n| n.ends_with(".toml"))
            .collect();
        names.sort();
        for n in names {
            let text = std::fs::read_to_string(dir.join(&n))
                .map_err(|e| CoreError::new(format!("读不到 {n}：{e}")))?;
            out.insert(n, sha16(&text));
        }
    }
    Ok(out)
}

fn run(root: &Path, out_dir: &Path) -> CoreResult<u8> {
    // 公理册 → 版本表；模型书 → 公式记录；全册重算 → TSV
    let axioms = law_in::axiom_version_table(root)?;
    let books = law_in::load_model_records(root)?;
    let recs: Vec<sihankor_core::identity::FormulaRec> =
        books.iter().map(|(_, r)| r.clone()).collect();
    let rows = recompute_all(&axioms, &recs)?;
    let tsv = render_identities_tsv(&rows);

    std::fs::create_dir_all(out_dir)
        .map_err(|e| CoreError::new(format!("建产出目录失败：{e}")))?;
    let tsv_path = out_dir.join("rust-identities.tsv");
    std::fs::write(&tsv_path, &tsv).map_err(|e| CoreError::new(format!("写 {tsv_path:?} 失败：{e}")))?;

    let human = rows.iter().filter(|r| r.tier.as_str() == "unsupported").count();
    let src = source_hashes(root)?;
    let detail = serde_free_json(&rows, &src, human);
    println!("{detail}");
    Ok(0)
}

/// 手拼末行 JSON（serde 红线下手写——canon::JVal 也可，此处键序固定故直拼）。
fn serde_free_json(rows: &[sihankor_core::identity::IdentityRow], src: &BTreeMap<String, String>, human: usize) -> String {
    let src_parts: Vec<String> = src
        .iter()
        .map(|(k, v)| format!("{}:\"{}\"", sihankor_core::canon::py_json_str(k), v))
        .collect();
    format!(
        "{{\"tool\":\"kernel-parity\",\"status\":\"ok\",\"detail\":{{\
\"formulas\":{},\"alpha\":{},\"human\":{},\"sources\":{{{}}}}},\"forms_pending\":[]}}",
        rows.len(),
        rows.len() - human,
        human,
        src_parts.join(",")
    )
}

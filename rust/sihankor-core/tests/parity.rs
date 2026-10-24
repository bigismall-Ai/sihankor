//! 真机对表集成测试——Rust PCM 对盘上铁鸟 Python 账本整本逐字节对表
//! （RUL rust-core-v0 的验收面；执法门＝py/ironbird/crosscheck.py 第十五道门）。

use std::path::PathBuf;

fn repo_root() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("../..")
        .canonicalize()
        .expect("仓库根解析失败")
}

#[test]
fn rust_ledger_matches_python_ironbird_ledger_byte_for_byte() {
    let root = repo_root();
    let b = sihankor_core::pcm::run_batch(&root).expect("Rust PCM 跑批失败");
    let disk = std::fs::read_to_string(root.join("generated/ironbird/ledger.ndjson"))
        .expect("读不到盘上铁鸟账本 generated/ironbird/ledger.ndjson");
    assert!(
        b.ledger.chain_verify().expect("链验异常"),
        "Rust 账本哈希链自验必须绿"
    );
    assert_eq!(
        b.ledger_text, disk,
        "Rust 产出必须与铁鸟 Python 账本逐字节一致（RUL rust-core-v0 对表口径）"
    );
}

#[test]
fn two_runs_render_byte_identical() {
    // D 三规矩：两跑两渲字节同（无时间戳无随机）
    let root = repo_root();
    let a = sihankor_core::pcm::run_batch(&root).expect("跑批一");
    let b = sihankor_core::pcm::run_batch(&root).expect("跑批二");
    assert_eq!(a.ledger_text, b.ledger_text);
    assert_eq!(a.report_text, b.report_text);
    assert_eq!(a.ledger_head, b.ledger_head);
}

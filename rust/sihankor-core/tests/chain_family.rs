//! 链验族五本同答（忠实性锚 chain-verify-family 的 rust 本）——
//!
//! 读环境变量 `SIH_CHAIN_FAMILY_LEDGER` 指向的 NDJSON 账（一行一条事件，
//! 形状 type/payload/t/prev/hash），与 python 四本（runtime ledger／exec_audit／
//! tide_poc／ironbird gateway）吃**同一份字节**；逐条重算哈希链，按
//! `SIH_CHAIN_FAMILY_EXPECT`（"true"／"false"）断言并把实际判定打在 stdout：
//!   SIH_CHAIN_FAMILY_VERDICT=<true|false>       ——真判定（chain_verify）
//!   SIH_CHAIN_FAMILY_VERDICT_NO_T=<true|false>  ——旧病形判定（删掉 t 单查）
//! 锚件（runtime/proofs/chain-verify-family-faithful.py）读这两行对表；
//! 断言不成立时 cargo test 退出码非零＝rust 本当场红。
//!
//! 口径来源：src/ledger.rs 的 Ledger::chain_verify（t＝行位单查＋prev＋hash
//! 三查；R-08 五本对齐，2026-11-15 修）。本文件只做「读同一份账给答案」，
//! 不改核心判定（核心判定的负例在 src/ledger.rs 的 chain_tamper_t_only_detected）。

use sihankor_core::boundary::json_in::parse_json;
use sihankor_core::canon::JVal;
use sihankor_core::ledger::{Event, Ledger, GENESIS};

fn field<'a>(rows: &'a [(String, JVal)], key: &str) -> Option<&'a JVal> {
    rows.iter().find(|(k, _)| k == key).map(|(_, v)| v)
}

fn as_str(v: Option<&JVal>, what: &str) -> String {
    match v {
        Some(JVal::Str(s)) => s.clone(),
        _ => panic!("事件缺字段或型不对：{what}"),
    }
}

/// 旧病形判定（R-08 修前形态）：只查 prev 与 hash，**不查 t**——t 不入哈希体，
/// 不单查就看不见行号被挪。本锚用它对表：篡 t 的样本上它必与真判定分歧。
fn verify_no_t(events: &[Event]) -> bool {
    let mut prev = GENESIS.to_string();
    for ev in events {
        let recomputed = ev.recompute_hash().expect("重算哈希失败");
        if ev.prev != prev || recomputed != ev.hash {
            return false;
        }
        prev = ev.hash.clone();
    }
    true
}

#[test]
fn chain_family_verdict_matches_expected() {
    // 没指账＝本轮不是锚件在跑（cargo test 全量跑时没有账可验）——不判红，
    // 但也不许静默装绿：锚件侧看的是这行判定，缺了这行它当场红（fail-closed）。
    let Ok(path) = std::env::var("SIH_CHAIN_FAMILY_LEDGER") else {
        println!("SIH_CHAIN_FAMILY_SKIPPED=1（未设账路径：锚件跑时才有账）");
        return;
    };
    let expect = std::env::var("SIH_CHAIN_FAMILY_EXPECT")
        .expect("SIH_CHAIN_FAMILY_EXPECT 未设（锚件要指期望判定）");
    let text = std::fs::read_to_string(&path).expect("账本读不了");

    let mut led = Ledger::new();
    for (i, line) in text.lines().enumerate() {
        if line.trim().is_empty() {
            continue;
        }
        let val = parse_json(line)
            .unwrap_or_else(|e| panic!("第 {} 行 JSON 解析失败：{}", i + 1, e));
        let JVal::Obj(rows) = val else {
            panic!("第 {} 行不是表", i + 1)
        };
        let etype = as_str(field(&rows, "type"), "type");
        let payload = field(&rows, "payload").cloned().unwrap_or(JVal::Null);
        let t = match field(&rows, "t") {
            Some(JVal::Int(n)) => *n as usize,
            _ => panic!("第 {} 行 t 缺或型不对", i + 1),
        };
        let prev = as_str(field(&rows, "prev"), "prev");
        let hash = as_str(field(&rows, "hash"), "hash");
        led.events.push(Event {
            etype,
            payload,
            t,
            prev,
            hash,
        });
    }
    assert!(!led.events.is_empty(), "账本里一条事件都没有");

    let verdict = led.chain_verify().expect("链验异常");
    let verdict_no_t = verify_no_t(&led.events);
    println!("SIH_CHAIN_FAMILY_VERDICT={}", verdict);
    println!("SIH_CHAIN_FAMILY_VERDICT_NO_T={}", verdict_no_t);
    assert_eq!(
        verdict.to_string(),
        expect,
        "链验族 rust 本判定与期望不符（账 {}）",
        path
    );
}

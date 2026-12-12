//! sihankor-core——真机 Rust 核心（v0 运行时内核＋v1 判卷机核心）。
//!
//! v0（D7 口径，RUL rust-core-v0）：设备（七件照铭牌）＋网关（唯一组合点执法）
//! ＋账本哈希链（逐字节复刻 py/tide_poc.py 的 canonical_json＋sha16＋append_event）
//! ＋PCM 执行（跑铁鸟同一任务集）。
//!
//! v1（判卷机核心移植，RUL rust-core-v1）：分词器（[`lex`]）＋解析器（[`parse`]，
//! 与 Python 完全同一优先级与结合性）＋α-归一渲染与两个规范形（[`alpha`]：
//! render/canonical/canon_free——占位名 q0,q1,…／qfv0,qfv1… 与 Python 一致）＋
//! 身份派生（[`identity`]：content_parts/derive_identity/ctx_version/公理版本——
//! 身份＝si:＋sha16(canon ‖ ctx_version ‖ 排序后上游身份)，分隔符 "|"）＋
//! 公理版本（sha16(canon or statement)）。权威不翻：身份计算的权威仍是
//! Python 法源侧（py/tide_poc.py）；Rust 面只证明逐字节一致（第十七道
//! 「内核对表」门），翻权候另一裁定。
//!
//! 红线：本 crate 零私设规则——v0 面复用铁鸟同一组法源侧数据件；v1 面复用
//! 模型书与公理册同一份数据文件，口型不在 Rust 里复制第二份；行为对得上
//! Lean 证书口径（AX-ALPHA／AX-HASH 及其 -CHECK.md）。
//!
//! 防腐层：外部 crate（sha2/toml）只出现在 [`boundary`]；核心模块自有类型
//! （[`canon::JVal`]、[`data::TVal`]、[`devices::Val`]、[`ledger::Event`]）。

pub mod alpha;
pub mod boundary;
pub mod canon;
pub mod data;
pub mod devices;
pub mod evidence;
pub mod gateway;
pub mod identity;
pub mod ledger;
pub mod lex;
pub mod parse;
pub mod pcm;
pub mod tla;

use std::fmt;

/// 内核错误：`rule`＝网关拒接的法源编号（GateReject 口径，如 "ONT-04"）；
/// `None`＝设备报错（DeviceError 口径：报错不猜）或内核/用法错。
#[derive(Debug, Clone)]
pub struct CoreError {
    pub rule: Option<String>,
    pub msg: String,
}

impl CoreError {
    pub fn new(msg: impl Into<String>) -> Self {
        CoreError { rule: None, msg: msg.into() }
    }

    /// 网关拒接（带法源编号）。
    pub fn reject(rule: &str, msg: impl Into<String>) -> Self {
        CoreError { rule: Some(rule.to_string()), msg: msg.into() }
    }
}

impl fmt::Display for CoreError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match &self.rule {
            Some(r) => write!(f, "[{r}] {}", self.msg),
            None => write!(f, "{}", self.msg),
        }
    }
}

impl std::error::Error for CoreError {}

pub type CoreResult<T> = Result<T, CoreError>;

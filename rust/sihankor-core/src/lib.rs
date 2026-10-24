//! sihankor-core——真机 Rust 核心 v0（D7 口径，RUL rust-core-v0）。
//!
//! 范围（运行时内核）：设备（七件照铭牌）＋网关（唯一组合点执法）＋账本哈希链
//! （逐字节复刻 py/tide_poc.py 的 canonical_json＋sha16＋append_event）＋PCM 执行
//! （跑铁鸟同一任务集）。身份派生与公式解析暂留 Python 法源侧（候 v1）。
//!
//! 红线：本 crate 零私设规则——装配册 py/ironbird/plans.toml、铭牌
//! core/law/device-plates.toml、夹具 py/ironbird/fixtures/ 全部复用法源侧同一份数据，
//! 口型与阈值不在 Rust 里复制第二份；行为全部对得上铁鸟法源编号
//! （ONT-01/02/03/04/08/10/12/15/16/17/20/22/23/24＋TID-03/04＋EVI-01/02/03/04）。
//!
//! 防腐层：外部 crate（sha2/toml）只出现在 [`boundary`]；核心模块自有类型
//! （[`canon::JVal`]、[`data::TVal`]、[`devices::Val`]、[`ledger::Event`]）。

pub mod boundary;
pub mod canon;
pub mod data;
pub mod devices;
pub mod evidence;
pub mod gateway;
pub mod ledger;
pub mod pcm;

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

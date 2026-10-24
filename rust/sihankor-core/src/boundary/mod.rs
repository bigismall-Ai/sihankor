//! 防腐层（boundary）——外部 crate 只许出现在本目录（RUL rust-core-v0 §二、
//! rust-core-v1 §三）：
//! - [`crypto`]：sha2（sha256 摘要）；
//! - [`toml_in`]：toml（法源侧数据件解析，转成自有 [`crate::data::TVal`]）；
//! - [`law_in`]：模型书与公理册的 [[formula]]／[[axiom]] 行读入（经 toml_in，
//!   判卷机核心 v1 的进界面）；
//! - [`json_in`]：手写最小 JSON 解析（零外部 crate；读对照向量件用）。
//! 核心模块只调本层的自有签名，不认识外部 crate 的类型。

pub mod crypto;
pub mod json_in;
pub mod law_in;
pub mod toml_in;

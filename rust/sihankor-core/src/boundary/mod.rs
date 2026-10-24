//! 防腐层（boundary）——外部 crate 只许出现在本目录（RUL rust-core-v0 §二）：
//! - [`crypto`]：sha2（sha256 摘要）；
//! - [`toml_in`]：toml（法源侧数据件解析，转成自有 [`crate::data::TVal`]）。
//! 核心模块只调本层的自有签名，不认识外部 crate 的类型。

pub mod crypto;
pub mod toml_in;

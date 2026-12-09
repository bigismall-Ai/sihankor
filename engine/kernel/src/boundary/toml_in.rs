//! TOML 解析——外部 crate `toml` 的唯一出现处（防腐层）。
//! 解析结果转成自有 [`crate::data::TVal`]；Datetime 不在铁鸟数据域，遇即报错不猜。

use crate::data::TVal;
use crate::{CoreError, CoreResult};

/// 解析一份 TOML 文档（顶层必为表——铁鸟数据件全是表）。
pub fn parse_toml(text: &str) -> CoreResult<TVal> {
    let value: toml::Value = text
        .parse()
        .map_err(|e| CoreError::new(format!("TOML 解析失败：{e}")))?;
    convert(&value)
}

fn convert(v: &toml::Value) -> CoreResult<TVal> {
    Ok(match v {
        toml::Value::String(s) => TVal::Str(s.clone()),
        toml::Value::Integer(i) => TVal::Int(*i),
        toml::Value::Float(f) => TVal::Float(*f),
        toml::Value::Boolean(b) => TVal::Bool(*b),
        toml::Value::Array(items) => {
            TVal::Arr(items.iter().map(convert).collect::<CoreResult<Vec<_>>>()?)
        }
        toml::Value::Table(t) => TVal::Table(
            t.iter()
                .map(|(k, val)| Ok((k.clone(), convert(val)?)))
                .collect::<CoreResult<Vec<_>>>()?,
        ),
        toml::Value::Datetime(_) => {
            return Err(CoreError::new(
                "TOML Datetime 不在铁鸟数据域（铭牌／装配册／夹具无日期时刻），报错不猜",
            ))
        }
    })
}

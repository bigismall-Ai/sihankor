//! 自有 TOML 值模型（TVal）——法源侧数据件（铭牌／装配册／夹具）解析后的核心类型。
//! 外部 toml crate 只出现在 [`crate::boundary::toml_in`]，转成本模型后进核心。
//!
//! 与 Python `tomllib` 的类型对齐：Integer↔Int（i64）、Float↔Float（f64）分立
//! （Python json 里 0 与 0.0 不同串，哈希链输入面必须保型）；Table 保序（Vec 对），
//! 供按插入序读装配册（排序面一律由 canon 的 sort_keys 口径管）。

/// 自有 TOML 值。
#[derive(Debug, Clone)]
pub enum TVal {
    Str(String),
    Int(i64),
    Float(f64),
    Bool(bool),
    Arr(Vec<TVal>),
    Table(Vec<(String, TVal)>),
}

impl TVal {
    /// 表取键（非表返回 None）。
    pub fn get(&self, key: &str) -> Option<&TVal> {
        match self {
            TVal::Table(rows) => rows.iter().find(|(k, _)| k == key).map(|(_, v)| v),
            _ => None,
        }
    }

    pub fn as_str(&self) -> Option<&str> {
        match self {
            TVal::Str(s) => Some(s),
            _ => None,
        }
    }

    pub fn as_i64(&self) -> Option<i64> {
        match self {
            TVal::Int(i) => Some(*i),
            _ => None,
        }
    }

    pub fn as_f64(&self) -> Option<f64> {
        match self {
            TVal::Float(f) => Some(*f),
            _ => None,
        }
    }

    pub fn as_bool(&self) -> Option<bool> {
        match self {
            TVal::Bool(b) => Some(*b),
            _ => None,
        }
    }

    pub fn as_arr(&self) -> Option<&[TVal]> {
        match self {
            TVal::Arr(items) => Some(items),
            _ => None,
        }
    }

    pub fn as_table(&self) -> Option<&[(String, TVal)]> {
        match self {
            TVal::Table(rows) => Some(rows),
            _ => None,
        }
    }

    /// Python `in`（键在场）口径。
    pub fn has(&self, key: &str) -> bool {
        self.get(key).is_some()
    }
}

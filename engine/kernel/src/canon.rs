//! 规范 JSON（canonical JSON）——逐字节复刻 Python `json.dumps(x, ensure_ascii=False,
//! sort_keys=True)` 的输出（哈希链的输入面，对表一致的前提）。
//!
//! 复刻口径（RUL rust-core-v0 §三）：
//! - 键按码点排序（UTF-8 字节序＝码点序，核心模块按 String 序即得）；
//! - 分隔符＝Python 默认 `", "` 与 `": "`（带空格——serde_json 的紧凑形不是本口径）；
//! - 字符串只转义 `"`、`\`、\n、\r、\t、\b、\f 与 <0x20 控制字符（`\u00xx` 小写十六进制），
//!   非 ASCII 一律不转义（ensure_ascii=False）；
//! - 浮点＝Python `repr(float)` 口径：最短往返十进制、整值补 `.0`；
//!   复刻域＝`|x| < 1e16 且 |x| ≥ 1e-4`（或 0）——域外（Python 会走指数记法）报错不猜，
//!   这是已声明的复刻边界，不是数据规则；
//! - `NaN`／`±Infinity` 照 Python json 默认（`NaN`／`Infinity`／`-Infinity`）。

use crate::{CoreError, CoreResult};

/// 规范 JSON 值（核心自有类型；Int 与 Float 分立——Python json 里 0 与 0.0 不同串）。
#[derive(Debug, Clone, PartialEq)]
pub enum JVal {
    Null,
    Bool(bool),
    Int(i64),
    Float(f64),
    Str(String),
    Arr(Vec<JVal>),
    Obj(Vec<(String, JVal)>),
}

impl JVal {
    pub fn s(v: impl Into<String>) -> JVal {
        JVal::Str(v.into())
    }
}

/// 渲染成 Python `json.dumps(…, ensure_ascii=False, sort_keys=True)` 的逐字节同串。
pub fn canonical_json(v: &JVal) -> CoreResult<String> {
    let mut out = String::new();
    render(v, &mut out)?;
    Ok(out)
}

fn render(v: &JVal, out: &mut String) -> CoreResult<()> {
    match v {
        JVal::Null => out.push_str("null"),
        JVal::Bool(true) => out.push_str("true"),
        JVal::Bool(false) => out.push_str("false"),
        JVal::Int(i) => out.push_str(&i.to_string()),
        JVal::Float(f) => out.push_str(&py_float_repr(*f)?),
        JVal::Str(s) => out.push_str(&py_json_str(s)),
        JVal::Arr(items) => {
            out.push('[');
            for (i, it) in items.iter().enumerate() {
                if i > 0 {
                    out.push_str(", ");
                }
                render(it, out)?;
            }
            out.push(']');
        }
        JVal::Obj(entries) => {
            // sort_keys=True：所有对象键按码点排序（UTF-8 字节序＝码点序）。
            let mut sorted: Vec<&(String, JVal)> = entries.iter().collect();
            sorted.sort_by(|a, b| a.0.cmp(&b.0));
            out.push('{');
            for (i, (k, val)) in sorted.iter().enumerate() {
                if i > 0 {
                    out.push_str(", ");
                }
                out.push_str(&py_json_str(k));
                out.push_str(": ");
                render(val, out)?;
            }
            out.push('}');
        }
    }
    Ok(())
}

/// Python json 字符串转义（ensure_ascii=False）：只转义 `"`、`\`、
/// \n \r \t \b \f 与其余 <0x20 控制字符（`\u00xx` 小写）；非 ASCII 原样。
pub fn py_json_str(s: &str) -> String {
    let mut out = String::with_capacity(s.len() + 2);
    out.push('"');
    for c in s.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            '\u{08}' => out.push_str("\\b"),
            '\u{0c}' => out.push_str("\\f"),
            c if (c as u32) < 0x20 => {
                out.push_str(&format!("\\u{:04x}", c as u32));
            }
            c => out.push(c),
        }
    }
    out.push('"');
    out
}

/// Python `repr(float)` 口径（json.dumps 对 float 的渲染）：
/// 最短往返十进制；整值补 `.0`（Rust `{}` 给 "1000"、Python 给 "1000.0"）。
/// 复刻域＝1e-4 ≤ |x| < 1e16 或 x==0——域外 Python 走指数记法（`1e+16`／`1e-05`），
/// 本内核不复刻指数域，域外报错不猜（RUL rust-core-v0 §三）。
///
/// 域外**维持报错**（R-10 fv 一期 2026-11-15 钉死）：独立蓝队判「报错是
/// fail-closed 正确选择」——渲染域外去猜 Python 指数记法＝引入未对表的猜测面。
/// 「要不要照 Python 渲染指数域」列候裁不实现（用户裁定面，非本批辖）。
pub fn py_float_repr(f: f64) -> CoreResult<String> {
    if f.is_nan() {
        return Ok("NaN".to_string());
    }
    if f.is_infinite() {
        return Ok(if f > 0.0 { "Infinity" } else { "-Infinity" }.to_string());
    }
    if f == 0.0 {
        return Ok(if f.is_sign_negative() { "-0.0" } else { "0.0" }.to_string());
    }
    let a = f.abs();
    if !(1e-4..1e16).contains(&a) {
        return Err(CoreError::new(format!(
            "浮点 {f} 出复刻域（|x| 须在 [1e-4, 1e16)——Python repr 指数记法域不复刻，报错不猜）"
        )));
    }
    let mut s = format!("{}", f); // Rust 最短往返十进制（与 Python repr 同_digits 算法族）
    if !s.contains('.') {
        s.push_str(".0");
    }
    Ok(s)
}

/// 标准带填充 base64（Python `base64.b64encode` 同口径：A-Za-z0-9+/，`=` 补位）。
pub fn b64_encode(data: &[u8]) -> String {
    const ALPHABET: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut out = String::with_capacity((data.len() + 2) / 3 * 4);
    for chunk in data.chunks(3) {
        let b = [chunk[0], *chunk.get(1).unwrap_or(&0), *chunk.get(2).unwrap_or(&0)];
        let n = ((b[0] as u32) << 16) | ((b[1] as u32) << 8) | (b[2] as u32);
        out.push(ALPHABET[(n >> 18) as usize & 63] as char);
        out.push(ALPHABET[(n >> 12) as usize & 63] as char);
        out.push(if chunk.len() > 1 { ALPHABET[(n >> 6) as usize & 63] as char } else { '=' });
        out.push(if chunk.len() > 2 { ALPHABET[n as usize & 63] as char } else { '=' });
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    // 向量出处：python3 实跑（铁鸟法源侧 py/tide_poc.py＋py/ironbird/devices.py，2026-10-24）——
    // 单元测试的对照面是 Python 侧真产出，不是手抄的期望值。

    #[test]
    fn sha16_style_separators_and_sorting() {
        // json.dumps({"a": 1}, ensure_ascii=False, sort_keys=True) == '{"a": 1}'（冒号后带空格）
        assert_eq!(canonical_json(&JVal::Obj(vec![("a".into(), JVal::Int(1))])).unwrap(),
                   "{\"a\": 1}");
        // 数组分隔符 ", "
        assert_eq!(canonical_json(&JVal::Arr(vec![JVal::Int(1), JVal::Int(2)])).unwrap(),
                   "[1, 2]");
        // 键按码点排序（UTF-8 字节序＝码点序）：不(4E0D) < 原(539F) < 对(5BF9) < 本(672C)
        let obj = JVal::Obj(vec![
            ("本".into(), JVal::Int(1)),
            ("不".into(), JVal::Int(2)),
            ("原".into(), JVal::Int(3)),
            ("对".into(), JVal::Int(4)),
        ]);
        assert_eq!(canonical_json(&obj).unwrap(),
                   "{\"不\": 2, \"原\": 3, \"对\": 4, \"本\": 1}");
    }

    #[test]
    fn canonical_json_python_vector() {
        // Python: json.dumps({"a": 1, "中文": [True, None, 0.5], "z": {"嵌": "套"}},
        //                    ensure_ascii=False, sort_keys=True)
        let v = JVal::Obj(vec![
            ("a".into(), JVal::Int(1)),
            ("中文".into(), JVal::Arr(vec![JVal::Bool(true), JVal::Null, JVal::Float(0.5)])),
            ("z".into(), JVal::Obj(vec![("嵌".into(), JVal::s("套"))])),
        ]);
        let body = canonical_json(&v).unwrap();
        assert_eq!(body, "{\"a\": 1, \"z\": {\"嵌\": \"套\"}, \"中文\": [true, null, 0.5]}");
        // Python: sha16("0"*16 + "|" + "batch" + "|" + body) == "aa00d612bba28a67"
        assert_eq!(crate::ledger::sha16(&format!("{}|{}|{}", "0".repeat(16), "batch", body)),
                   "aa00d612bba28a67");
    }

    #[test]
    fn string_escaping_matches_python() {
        // 控制字符 \u00xx 小写；非 ASCII 不转义
        assert_eq!(py_json_str("\u{1}\u{7}\u{13}"), "\"\\u0001\\u0007\\u0013\"");
        assert_eq!(py_json_str("a\"b\\c\nd\te"), "\"a\\\"b\\\\c\\nd\\te\"");
        assert_eq!(py_json_str("—　铁鸟"), "\"—　铁鸟\"");
    }

    #[test]
    fn float_repr_matches_python() {
        for (f, want) in [
            (1042.75, "1042.75"),
            (1000.0, "1000.0"),
            (42.75, "42.75"),
            (0.05, "0.05"),
            (0.001, "0.001"),
            (60.0, "60.0"),
            (0.0, "0.0"),
            (-0.0, "-0.0"),
            (9999999999999998.0, "9999999999999998.0"),
        ] {
            assert_eq!(py_float_repr(f).unwrap(), want, "float {f}");
        }
        // 复刻域外（Python repr 走 1e+16／1e-05 指数记法）：报错不猜
        assert!(py_float_repr(1e16).is_err());
        assert!(py_float_repr(0.00001).is_err());
        assert!(py_float_repr(f64::INFINITY).is_ok()); // Infinity 照 Python json 默认
    }

    #[test]
    fn b64_matches_python() {
        // Python: base64.b64encode("次卡：多空白与换行。\n\n铁鸟　读夹具　不接真活。\nEND".encode())
        let raw = "次卡：多空白与换行。\n\n铁鸟　读夹具　不接真活。\nEND".as_bytes();
        assert_eq!(
            b64_encode(raw),
            "5qyh5Y2h77ya5aSa56m655m95LiO5o2i6KGM44CCCgrpk4HpuJ/jgIDor7vlpLnlhbfjgIDkuI3mjqXnnJ/mtLvjgIIKRU5E"
        );
        assert_eq!(b64_encode(b""), "");
        assert_eq!(b64_encode(b"a"), "YQ==");
        assert_eq!(b64_encode(b"ab"), "YWI=");
        assert_eq!(b64_encode(b"abc"), "YWJj");
    }
}

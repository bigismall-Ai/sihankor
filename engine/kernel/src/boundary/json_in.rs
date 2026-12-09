//! JSON 读入（json_in）——手写最小 JSON 解析器，产出核心自有 [`crate::canon::JVal`]
//! （判卷机核心 v1 的进界面；零外部 crate——serde 红线下自写，防腐层内转自有类型）。
//!
//! 服务面：读 Python 侧实跑产出的对照向量件（generated/model/kernel-vectors.json）。
//! 支持全集：null／true／false／数（整数＋小数，含负号与指数）／串（含
//! `\" \\ \/ \b \f \n \r \t \uXXXX` 转义与代理对）／数组／对象；键值序保留原序
//! （向量件由 Python sort_keys=True 写出，本面不重排）。

use crate::canon::JVal;
use crate::{CoreError, CoreResult};

/// 解析一份 JSON 文档。
pub fn parse_json(text: &str) -> CoreResult<JVal> {
    let chars: Vec<char> = text.chars().collect();
    let mut p = P { c: &chars, i: 0 };
    p.ws();
    let v = p.value()?;
    p.ws();
    if p.i != p.c.len() {
        return Err(CoreError::new(format!("JSON 尾随字符 @{}: {}", p.i, p.rest8())));
    }
    Ok(v)
}

struct P<'a> {
    c: &'a [char],
    i: usize,
}

impl<'a> P<'a> {
    fn rest8(&self) -> String {
        self.c[self.i..(self.i + 8).min(self.c.len())].iter().collect()
    }

    fn ws(&mut self) {
        while self.i < self.c.len() && self.c[self.i].is_ascii_whitespace() {
            self.i += 1;
        }
    }

    fn peek(&self) -> Option<char> {
        self.c.get(self.i).copied()
    }

    fn eat(&mut self, want: char) -> CoreResult<()> {
        if self.peek() == Some(want) {
            self.i += 1;
            Ok(())
        } else {
            Err(CoreError::new(format!(
                "JSON 期望 {want:?} @{}：{}",
                self.i,
                self.rest8()
            )))
        }
    }

    fn lit(&mut self, word: &str) -> CoreResult<()> {
        for w in word.chars() {
            self.eat(w)?;
        }
        Ok(())
    }

    fn value(&mut self) -> CoreResult<JVal> {
        match self.peek() {
            Some('n') => {
                self.lit("null")?;
                Ok(JVal::Null)
            }
            Some('t') => {
                self.lit("true")?;
                Ok(JVal::Bool(true))
            }
            Some('f') => {
                self.lit("false")?;
                Ok(JVal::Bool(false))
            }
            Some('"') => Ok(JVal::Str(self.string()?)),
            Some('[') => {
                self.i += 1;
                let mut items = Vec::new();
                self.ws();
                if self.peek() == Some(']') {
                    self.i += 1;
                    return Ok(JVal::Arr(items));
                }
                loop {
                    self.ws();
                    items.push(self.value()?);
                    self.ws();
                    match self.peek() {
                        Some(',') => self.i += 1,
                        Some(']') => {
                            self.i += 1;
                            return Ok(JVal::Arr(items));
                        }
                        _ => {
                            return Err(CoreError::new(format!(
                                "JSON 数组期望 , 或 ] @{}：{}",
                                self.i,
                                self.rest8()
                            )))
                        }
                    }
                }
            }
            Some('{') => {
                self.i += 1;
                let mut rows = Vec::new();
                let mut seen: std::collections::HashSet<String> =
                    std::collections::HashSet::new();
                self.ws();
                if self.peek() == Some('}') {
                    self.i += 1;
                    return Ok(JVal::Obj(rows));
                }
                loop {
                    self.ws();
                    let k = self.string()?;
                    // R-10（fv 一期，2026-11-15）：读入面对象键**重复改拒收**
                    // （fail-closed）——静默取后者＝篡改面：同一行两个 "verdict"，
                    // 读入值与写盘值可被人挪动，链验还看不见。渲染面（canon）本就
                    // 按键去重排序，重复键只可能来自读入面，在此拦死。
                    if !seen.insert(k.clone()) {
                        return Err(CoreError::new(format!(
                            "JSON 对象键重复（fail-closed 拒收）：{k}"
                        )));
                    }
                    self.ws();
                    self.eat(':')?;
                    self.ws();
                    let v = self.value()?;
                    rows.push((k, v));
                    self.ws();
                    match self.peek() {
                        Some(',') => self.i += 1,
                        Some('}') => {
                            self.i += 1;
                            return Ok(JVal::Obj(rows));
                        }
                        _ => {
                            return Err(CoreError::new(format!(
                                "JSON 对象期望 , 或 }} @{}：{}",
                                self.i,
                                self.rest8()
                            )))
                        }
                    }
                }
            }
            Some(c) if c == '-' || c.is_ascii_digit() => self.number(),
            other => Err(CoreError::new(format!(
                "JSON 不认识的值 @{:?}：{}",
                other, self.rest8()
            ))),
        }
    }

    fn number(&mut self) -> CoreResult<JVal> {
        // R-10（fv 一期 2026-11-15）：超 i64 大整数照此路径报错（fail-closed
        // 维持）；「要不要照 Python 渲染大整数域」列候裁不实现（用户裁定面）。
        let start = self.i;
        if self.peek() == Some('-') {
            self.i += 1;
        }
        while matches!(self.peek(), Some(c) if c.is_ascii_digit()) {
            self.i += 1;
        }
        let mut is_float = false;
        if self.peek() == Some('.') {
            is_float = true;
            self.i += 1;
            while matches!(self.peek(), Some(c) if c.is_ascii_digit()) {
                self.i += 1;
            }
        }
        if matches!(self.peek(), Some('e') | Some('E')) {
            is_float = true;
            self.i += 1;
            if matches!(self.peek(), Some('+') | Some('-')) {
                self.i += 1;
            }
            while matches!(self.peek(), Some(c) if c.is_ascii_digit()) {
                self.i += 1;
            }
        }
        let text: String = self.c[start..self.i].iter().collect();
        if is_float {
            let f: f64 = text
                .parse()
                .map_err(|_| CoreError::new(format!("JSON 浮点解析失败：{text}")))?;
            Ok(JVal::Float(f))
        } else {
            let n: i64 = text
                .parse()
                .map_err(|_| CoreError::new(format!("JSON 整数解析失败：{text}")))?;
            Ok(JVal::Int(n))
        }
    }

    fn string(&mut self) -> CoreResult<String> {
        self.eat('"')?;
        let mut out = String::new();
        loop {
            let c = self
                .peek()
                .ok_or_else(|| CoreError::new("JSON 字符串未收口"))?;
            self.i += 1;
            match c {
                '"' => return Ok(out),
                '\\' => {
                    let e = self
                        .peek()
                        .ok_or_else(|| CoreError::new("JSON 转义未收口"))?;
                    self.i += 1;
                    match e {
                        '"' => out.push('"'),
                        '\\' => out.push('\\'),
                        '/' => out.push('/'),
                        'b' => out.push('\u{08}'),
                        'f' => out.push('\u{0c}'),
                        'n' => out.push('\n'),
                        'r' => out.push('\r'),
                        't' => out.push('\t'),
                        'u' => {
                            let hi = self.hex4()?;
                            let cp = if (0xd800..0xdc00).contains(&hi) {
                                // 代理对：\uD83D\uDE00 形
                                self.lit("\\u")?;
                                let lo = self.hex4()?;
                                let combined = 0x10000
                                    + ((hi - 0xd800) << 10)
                                    + (lo - 0xdc00);
                                u32::try_from(combined)
                                    .ok()
                                    .and_then(char::from_u32)
                                    .ok_or_else(|| {
                                        CoreError::new("JSON 代理对非法")
                                    })?
                            } else {
                                char::from_u32(hi)
                                    .ok_or_else(|| CoreError::new("JSON \\u 非法码点"))?
                            };
                            out.push(cp);
                        }
                        other => {
                            return Err(CoreError::new(format!(
                                "JSON 不认识的转义 \\{other}"
                            )))
                        }
                    }
                }
                c if (c as u32) < 0x20 => {
                    return Err(CoreError::new("JSON 裸控制字符非法"));
                }
                c => out.push(c),
            }
        }
    }

    fn hex4(&mut self) -> CoreResult<u32> {
        let mut v = 0u32;
        for _ in 0..4 {
            let c = self
                .peek()
                .ok_or_else(|| CoreError::new("JSON \\u 转义缺位"))?;
            self.i += 1;
            let d = c
                .to_digit(16)
                .ok_or_else(|| CoreError::new(format!("JSON \\u 非十六进制 {c:?}")))?;
            v = v * 16 + d;
        }
        Ok(v)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn roundtrip_basic_shapes() {
        let v = parse_json(
            r#"{"a": [1, 2.5, null, true, false], "中": "∀", "n": -3, "esc": "q\n\u00e9"}"#,
        )
        .unwrap();
        match &v {
            JVal::Obj(rows) => {
                assert_eq!(rows.len(), 4);
                assert!(matches!(&rows[1].1, JVal::Str(s) if s == "∀"));
                assert!(matches!(&rows[3].1, JVal::Str(s) if s == "q\né"));
            }
            _ => panic!("结构不对"),
        }
        // 渲回去：canon 面排序键、分隔符 ", "/" : "
        assert_eq!(
            crate::canon::canonical_json(&v).unwrap(),
            "{\"a\": [1, 2.5, null, true, false], \"esc\": \"q\\né\", \"n\": -3, \"中\": \"∀\"}"
        );
    }

    #[test]
    fn rejects_broken_input() {
        assert!(parse_json("[1,").is_err());
        assert!(parse_json("{\"a\" 1}").is_err());
        assert!(parse_json("nul").is_err());
        assert!(parse_json("{}x").is_err());
    }

    // R-10（fv 一期 2026-11-15）：读入面重复键拒收（fail-closed）——修前静默取后者。
    #[test]
    fn rejects_duplicate_object_keys() {
        assert!(parse_json(r#"{"a": 1, "a": 2}"#).is_err());
        // 嵌套对象里的重复键同样拒；渲染面（sort_keys 去重）不见这种输入。
        assert!(parse_json(r#"{"外": {"k": 1, "k": 2}, "b": 3}"#).is_err());
        // 同名不同层不算重复；不重复的照常收。
        assert!(parse_json(r#"{"a": {"a": 1}}"#).is_ok());
    }
}

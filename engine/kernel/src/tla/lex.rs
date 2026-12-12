//! TLA+ 子集词法（`tla/lex.rs`）——只认 closed-gate 一族棋规用到的子集，越界即报错。
//!
//! 收编的词法：标识符、整数、字符串、`==`、`/\`、`\/`、`~`、`=>`、`<=>`、`#`、`=`、
//! `/=`
//! （写作 `/= `）、`\in`、`\notin`、`<`、`<=`、`>`、`>=`、`+`、`-`、`*`、`'`（撇号＝
//! 后继态）、`<<`、`>>`、`{`、`}`、`(`、`)`、`[`、`]`、`,`、`.`、`_`（动作下标）、
//! 行注释 `\*`、块注释 `(* … *)`（可嵌套，照 TLA+ 语言定义）、`---- MODULE X ----`
//! 与 `====` 分隔线（作为 [`Tk::Sep`] 交给解析器滤掉）。
//!
//! 未收编的字符/算符（`/` 除法、`&`、`|`、`:`、`;`、`@` 等）一律报错——报错不猜。

use super::TlaError;

/// 一个词法记号。
#[derive(Debug, Clone, PartialEq)]
pub enum Tk {
    /// 标识符（含 `MODULE`／`EXTENDS`／`IF`／`THEN`／`UNCHANGED` 等关键字，按原文留名）。
    Ident(String),
    /// 整数（十进制，非负；负号是算符）。
    Int(i64),
    /// 字符串字面量（去引号后的内容；TLA+ 字符串无转义）。
    Str(String),
    /// `\A`／`\E`／`\o` 之类未收编的反斜杠关键字（原样留名，供解析器点名拒收）。
    Backslash(String),
    EqEq,
    SlashAnd,
    SlashOr,
    Not,
    Implies,
    Equiv,
    Neq,
    Eq,
    In,
    NotIn,
    Lt,
    Le,
    Gt,
    Ge,
    Plus,
    Minus,
    Star,
    Prime,
    LAngle2,
    RAngle2,
    LBrace,
    RBrace,
    LParen,
    RParen,
    LBracket,
    RBracket,
    Comma,
    Dot,
    Underscore,
    /// `<>`（时序「终于」）——只为了让解析器点名拒收，不求值。
    Diamond,
    /// `~>`（leadsto）——同上。
    LeadsTo,
    /// `----`／`====` 分隔线。
    Sep,
}

impl Tk {
    /// 报错用的可读形。
    pub fn show(&self) -> String {
        match self {
            Tk::Ident(s) => format!("标识符 {s:?}"),
            Tk::Int(n) => format!("整数 {n}"),
            Tk::Str(s) => format!("字符串 {s:?}"),
            Tk::Backslash(s) => format!("\\{s}"),
            other => format!("{other:?}"),
        }
    }
}

/// 带行号的记号。
#[derive(Debug, Clone, PartialEq)]
pub struct Tok {
    pub line: usize,
    pub tk: Tk,
}

/// 分词。整件一遍过；块注释与行注释丢在这里，行号逐行累计。
pub fn lex(src: &str) -> Result<Vec<Tok>, TlaError> {
    let cs: Vec<char> = src.chars().collect();
    let mut out: Vec<Tok> = Vec::new();
    let mut i = 0usize;
    let mut line = 1usize;
    while i < cs.len() {
        let c = cs[i];
        if c == '\n' {
            line += 1;
            i += 1;
            continue;
        }
        if c == ' ' || c == '\t' || c == '\r' || c == '\u{0b}' || c == '\u{0c}' {
            i += 1;
            continue;
        }
        // 块注释 (* … *)：可嵌套（TLA+ 语言定义允许）
        if c == '(' && cs.get(i + 1) == Some(&'*') {
            let start = line;
            let mut depth = 1usize;
            i += 2;
            while i < cs.len() && depth > 0 {
                if cs[i] == '(' && cs.get(i + 1) == Some(&'*') {
                    depth += 1;
                    i += 2;
                } else if cs[i] == '*' && cs.get(i + 1) == Some(&')') {
                    depth -= 1;
                    i += 2;
                } else {
                    if cs[i] == '\n' {
                        line += 1;
                    }
                    i += 1;
                }
            }
            if depth > 0 {
                return Err(TlaError::at(start, "块注释 (* … *) 未闭合"));
            }
            continue;
        }
        // 反斜杠族：行注释 \*、析取 \/、关键字 \in \notin \leq \geq \lnot \equiv
        if c == '\\' {
            match cs.get(i + 1) {
                Some('*') => {
                    while i < cs.len() && cs[i] != '\n' {
                        i += 1;
                    }
                    continue;
                }
                Some('/') => {
                    out.push(Tok { line, tk: Tk::SlashOr });
                    i += 2;
                    continue;
                }
                Some(c2) if c2.is_ascii_alphabetic() => {
                    let start = i + 1;
                    let mut j = start;
                    while j < cs.len() && cs[j].is_ascii_alphabetic() {
                        j += 1;
                    }
                    let w: String = cs[start..j].iter().collect();
                    let tk = match w.as_str() {
                        "in" => Tk::In,
                        "notin" => Tk::NotIn,
                        "leq" => Tk::Le,
                        "geq" => Tk::Ge,
                        "lnot" => Tk::Not,
                        "equiv" => Tk::Equiv,
                        _ => Tk::Backslash(w),
                    };
                    out.push(Tok { line, tk });
                    i = j;
                    continue;
                }
                _ => {
                    return Err(TlaError::at(
                        line,
                        "孤立反斜杠（本子集只认 \\in \\notin \\leq \\geq \\lnot \\equiv \\/ \\*）",
                    ))
                }
            }
        }
        // 合取 / 除号
        if c == '/' {
            match cs.get(i + 1) {
                Some('\\') => {
                    out.push(Tok { line, tk: Tk::SlashAnd });
                    i += 2;
                    continue;
                }
                Some('=') => {
                    out.push(Tok { line, tk: Tk::Neq });
                    i += 2;
                    continue;
                }
                _ => return Err(TlaError::at(line, "算符 / 不在本子集（除法未收编）")),
            }
        }
        if c.is_ascii_digit() {
            let start = i;
            while i < cs.len() && cs[i].is_ascii_digit() {
                i += 1;
            }
            let s: String = cs[start..i].iter().collect();
            let n: i64 = s
                .parse()
                .map_err(|_| TlaError::at(line, format!("整数 {s} 超出 i64 域")))?;
            out.push(Tok { line, tk: Tk::Int(n) });
            continue;
        }
        if c.is_ascii_alphabetic() {
            let start = i;
            while i < cs.len() && (cs[i].is_ascii_alphanumeric() || cs[i] == '_') {
                i += 1;
            }
            let w: String = cs[start..i].iter().collect();
            out.push(Tok { line, tk: Tk::Ident(w) });
            continue;
        }
        if c == '"' {
            let start = line;
            i += 1;
            let mut s = String::new();
            loop {
                if i >= cs.len() {
                    return Err(TlaError::at(start, "字符串未闭合"));
                }
                let d = cs[i];
                if d == '\n' {
                    return Err(TlaError::at(start, "字符串跨行（TLA+ 字符串不跨行）"));
                }
                if d == '"' {
                    i += 1;
                    break;
                }
                s.push(d);
                i += 1;
            }
            out.push(Tok { line, tk: Tk::Str(s) });
            continue;
        }
        match c {
            '=' => {
                let mut j = i;
                while j < cs.len() && cs[j] == '=' {
                    j += 1;
                }
                let run = j - i;
                if run == 1 && cs.get(j) == Some(&'>') {
                    out.push(Tok { line, tk: Tk::Implies });
                    i = j + 1;
                } else if run >= 4 {
                    out.push(Tok { line, tk: Tk::Sep });
                    i = j;
                } else if run == 2 {
                    out.push(Tok { line, tk: Tk::EqEq });
                    i = j;
                } else if run == 1 {
                    out.push(Tok { line, tk: Tk::Eq });
                    i = j;
                } else {
                    return Err(TlaError::at(line, "连等号（非 == 非 ====）不在本子集"));
                }
                continue;
            }
            '-' => {
                let mut j = i;
                while j < cs.len() && cs[j] == '-' {
                    j += 1;
                }
                let run = j - i;
                if run >= 4 {
                    out.push(Tok { line, tk: Tk::Sep });
                    i = j;
                } else if run == 1 {
                    out.push(Tok { line, tk: Tk::Minus });
                    i = j;
                } else {
                    return Err(TlaError::at(line, "连字符号（非单个 - 非 --- 分隔线）不在本子集"));
                }
                continue;
            }
            '<' => {
                if cs.get(i + 1) == Some(&'=') && cs.get(i + 2) == Some(&'>') {
                    out.push(Tok { line, tk: Tk::Equiv });
                    i += 3;
                } else if cs.get(i + 1) == Some(&'<') {
                    out.push(Tok { line, tk: Tk::LAngle2 });
                    i += 2;
                } else if cs.get(i + 1) == Some(&'=') {
                    out.push(Tok { line, tk: Tk::Le });
                    i += 2;
                } else if cs.get(i + 1) == Some(&'>') {
                    out.push(Tok { line, tk: Tk::Diamond });
                    i += 2;
                } else {
                    out.push(Tok { line, tk: Tk::Lt });
                    i += 1;
                }
                continue;
            }
            '>' => {
                if cs.get(i + 1) == Some(&'>') {
                    out.push(Tok { line, tk: Tk::RAngle2 });
                    i += 2;
                } else if cs.get(i + 1) == Some(&'=') {
                    out.push(Tok { line, tk: Tk::Ge });
                    i += 2;
                } else {
                    out.push(Tok { line, tk: Tk::Gt });
                    i += 1;
                }
                continue;
            }
            '~' => {
                if cs.get(i + 1) == Some(&'>') {
                    out.push(Tok { line, tk: Tk::LeadsTo });
                    i += 2;
                } else {
                    out.push(Tok { line, tk: Tk::Not });
                    i += 1;
                }
                continue;
            }
            '#' => {
                out.push(Tok { line, tk: Tk::Neq });
                i += 1;
                continue;
            }
            '+' => {
                out.push(Tok { line, tk: Tk::Plus });
                i += 1;
                continue;
            }
            '*' => {
                out.push(Tok { line, tk: Tk::Star });
                i += 1;
                continue;
            }
            '\'' => {
                out.push(Tok { line, tk: Tk::Prime });
                i += 1;
                continue;
            }
            '_' => {
                out.push(Tok { line, tk: Tk::Underscore });
                i += 1;
                continue;
            }
            '{' => {
                out.push(Tok { line, tk: Tk::LBrace });
                i += 1;
                continue;
            }
            '}' => {
                out.push(Tok { line, tk: Tk::RBrace });
                i += 1;
                continue;
            }
            '(' => {
                out.push(Tok { line, tk: Tk::LParen });
                i += 1;
                continue;
            }
            ')' => {
                out.push(Tok { line, tk: Tk::RParen });
                i += 1;
                continue;
            }
            '[' => {
                out.push(Tok { line, tk: Tk::LBracket });
                i += 1;
                continue;
            }
            ']' => {
                out.push(Tok { line, tk: Tk::RBracket });
                i += 1;
                continue;
            }
            ',' => {
                out.push(Tok { line, tk: Tk::Comma });
                i += 1;
                continue;
            }
            '.' => {
                out.push(Tok { line, tk: Tk::Dot });
                i += 1;
                continue;
            }
            ':' => {
                return Err(TlaError::at(
                    line,
                    "未支持的构造：`:`（TLA 的量词／LET 体分隔符未收编，故量词与 LET 都不在本子集）",
                ))
            }
            other => {
                return Err(TlaError::at(
                    line,
                    format!("字符 {other:?} 不在本子集（& | ; @ 等一律拒收）"),
                ))
            }
        }
    }
    Ok(out)
}

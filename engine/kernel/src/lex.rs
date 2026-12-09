//! 分词器（lex）——逐字节复刻 py/tide_poc.py 的 ALIAS 替换＋TOKEN_RE（判卷机核心 v1）。
//!
//! 复刻口径（移植规格＝AX-ALPHA.lean 文件头的子集说明＋tide_poc 一、表达式节）：
//! - 先做别名替换（"<->"→⟺、"->"→→、"<="→≤、">="→≥、"!="→≠，按此次序整串替换）；
//!   别名字符（< > - !）都不在标识符字符集内，替换不会误伤标识符。
//! - 词法三群（按 TOKEN_RE 的交替次序）：
//!   num＝`\d+(\.\d+)?`（贪婪，点后无数字则点不进 num）；
//!   op＝单字运算符全集（⟺→∧∨¬≠≤≥∈∉⊆∪∩∩∀∃Σ 与 `=*/+-^=<>,.:()`；Σ＝v2 有界求和）；
//!   ident＝`[A-Za-zΑ-Ωα-ω][A-Za-zΑ-Ωα-ω0-9_'.]*`——点号／撇号是名字续字符
//!   （`edge.all`、`intent.N_max` 是单个标识符），希腊字母区间按码点
//!   （Α-Ω＝U+0391..U+03A9、α-ω＝U+03B1..U+03C9，含区间内全部码点照 Python 正则）。
//! - 空白＝Python re（str 型）`\s` 全集（含 U+001C–001F，与 Rust std is_whitespace
//!   不同——同 v0 devices 的 is_py_ws 口径，逐点照 Python 列）。
//! - 数字只认 ASCII 0-9：Python `\d` 还认 Unicode Nd 数字，本内核不复刻该域，
//!   遇非 ASCII 数字字符报错不猜（已声明的复刻边界，语料零非 ASCII 数字）。
//!
//! 权威不翻（RUL rust-core-v1 §二）：身份计算的权威仍是 Python 法源侧
//! （py/tide_poc.py）；本件只证明逐字节一致，翻权候另一裁定。

/// 表达式错误（对应 Python `ExprError`）：词法／语法／渲染失败——
/// canonical/canon_free 捕获后落 unsupported 档，不中断内核。
#[derive(Debug, Clone)]
pub struct ExprError(pub String);

impl std::fmt::Display for ExprError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "{}", self.0)
    }
}

/// 词法 token 三群（与 Python `("num", v)`／`("op", v)`／`("ident", v)` 同构）。
#[derive(Debug, Clone, PartialEq)]
pub enum Tok {
    Num(String),
    Op(String),
    Ident(String),
}

/// Python re（str 型）`\s` 全集（TOKEN_RE 的 `\s*` 前缀）——
/// 与 Rust std `is_whitespace` 不同（后者不含 U+001C–001F），逐点照 Python 列。
fn is_py_ws(c: char) -> bool {
    matches!(
        c,
        '\t' | '\n'
            | '\u{0b}'
            | '\u{0c}'
            | '\r'
            | '\u{1c}'
            | '\u{1d}'
            | '\u{1e}'
            | '\u{1f}'
            | ' '
            | '\u{85}'
            | '\u{a0}'
            | '\u{1680}'
            | '\u{2028}'
            | '\u{2029}'
            | '\u{202f}'
            | '\u{205f}'
            | '\u{3000}'
    ) || ('\u{2000}'..='\u{200a}').contains(&c)
}

/// 标识符首字符：A-Za-z 或希腊字母区间（Α-Ω＝U+0391..U+03A9、α-ω＝U+03B1..U+03C9）。
fn is_ident_start(c: char) -> bool {
    c.is_ascii_alphabetic() || ('\u{0391}'..='\u{03a9}').contains(&c)
        || ('\u{03b1}'..='\u{03c9}').contains(&c)
}

/// 标识符续字符：首字符集＋0-9＋下划线＋撇号＋点号（点号名字的承重点）。
fn is_ident_cont(c: char) -> bool {
    is_ident_start(c) || c.is_ascii_digit() || c == '_' || c == '\'' || c == '.'
}

/// 别名替换（Python ALIAS，按声明次序整串替换）。
pub fn apply_alias(src: &str) -> String {
    let mut s = src.to_string();
    for (a, b) in [("<->", "⟺"), ("->", "→"), ("<=", "≤"), (">=", "≥"), ("!=", "≠")] {
        s = s.replace(a, b);
    }
    s
}

/// 单字运算符全集（TOKEN_RE 的 op 群；别名替换后全部是单字符）。
fn is_op_char(c: char) -> bool {
    matches!(
        c,
        '⟺' | '→'
            | '∧'
            | '∨'
            | '¬'
            | '≠'
            | '≤'
            | '≥'
            | '∈'
            | '∉'
            | '⊆'
            | '∪'
            | '∩'
            | '∀'
            | '∃'
            | 'Σ'
            | '*'
            | '='
            | '/'
            | '+'
            | '-'
            | '^'
            | '<'
            | '>'
            | ','
            | '.'
            | ':'
            | '('
            | ')'
    )
}

/// 分词（Python `tokenize` 同构）：先整串别名替换，再逐 token 三群匹配。
/// 尾部纯空白合法收尾；遇到不认识的字符报 [`ExprError`]（报错不猜）。
pub fn tokenize(src: &str) -> Result<Vec<Tok>, ExprError> {
    let src = apply_alias(src);
    let chars: Vec<char> = src.chars().collect();
    let mut out = Vec::new();
    let mut i = 0usize;
    while i < chars.len() {
        // `\s*`：先跳过 Python re 全集空白
        while i < chars.len() && is_py_ws(chars[i]) {
            i += 1;
        }
        if i >= chars.len() {
            break; // 尾部纯空白，Python 侧 `src[pos:].strip() == ""` 分支
        }
        let c = chars[i];
        let start = i;
        if c.is_ascii_digit() {
            // num：`\d+(\.\d+)?`（点后无数字则点不消费，留给 op 群）
            i += 1;
            while i < chars.len() && chars[i].is_ascii_digit() {
                i += 1;
            }
            if i + 1 < chars.len() && chars[i] == '.' && chars[i + 1].is_ascii_digit() {
                i += 2;
                while i < chars.len() && chars[i].is_ascii_digit() {
                    i += 1;
                }
            }
            out.push(Tok::Num(chars[start..i].iter().collect()));
            continue;
        }
        if c.is_numeric() {
            // Python `\d` 认 Unicode Nd；本内核不复刻该域（语料零非 ASCII 数字）
            return Err(ExprError(format!(
                "lex@{start}: 非 ASCII 数字 {c:?} 不在复刻域（报错不猜）"
            )));
        }
        if is_op_char(c) {
            out.push(Tok::Op(c.to_string()));
            i += 1;
            continue;
        }
        if is_ident_start(c) {
            i += 1;
            while i < chars.len() && is_ident_cont(chars[i]) {
                i += 1;
            }
            out.push(Tok::Ident(chars[start..i].iter().collect()));
            continue;
        }
        let rest: String = chars[i..(i + 8).min(chars.len())].iter().collect();
        return Err(ExprError(format!("lex@{start}: {rest:?}")));
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    // 向量出处：python3 实跑 py/tide_poc.py 的 tokenize（2026-10-24）。

    #[test]
    fn tokenize_basic_groups() {
        let toks = tokenize("∀ x, y . f(x, y) ∧ edge.all ⊆ G ∪ 1.5").unwrap();
        let texts: Vec<&str> = toks
            .iter()
            .map(|t| match t {
                Tok::Num(v) | Tok::Op(v) | Tok::Ident(v) => v.as_str(),
            })
            .collect();
        assert_eq!(
            texts,
            vec!["∀", "x", ",", "y", ".", "f", "(", "x", ",", "y", ")", "∧",
                 "edge.all", "⊆", "G", "∪", "1.5"]
        );
        // 点号名字是单个 ident；1.5 是单个 num
        assert!(matches!(&toks[12], Tok::Ident(s) if s == "edge.all"));
        assert!(matches!(&toks[16], Tok::Num(s) if s == "1.5"));
    }

    #[test]
    fn alias_replacement_matches_python() {
        // Python: tokenize("a <-> b -> c <= d >= e != f") 的 op 全是 Unicode 运算符
        let toks = tokenize("a <-> b -> c <= d >= e != f").unwrap();
        let ops: Vec<&str> = toks
            .iter()
            .filter_map(|t| match t {
                Tok::Op(v) => Some(v.as_str()),
                _ => None,
            })
            .collect();
        assert_eq!(ops, vec!["⟺", "→", "≤", "≥", "≠"]);
    }

    #[test]
    fn num_dot_without_digit_stays_out() {
        // "1.x"：num "1"＋op "."＋ident "x"（`(?:\.\d+)?` 回溯留点）
        let toks = tokenize("1.x").unwrap();
        assert!(matches!(&toks[0], Tok::Num(s) if s == "1"));
        assert!(matches!(&toks[1], Tok::Op(s) if s == "."));
        assert!(matches!(&toks[2], Tok::Ident(s) if s == "x"));
    }

    #[test]
    fn greek_and_underscore_idents() {
        let toks = tokenize("α + Ω_max = θ'").unwrap();
        assert!(matches!(&toks[0], Tok::Ident(s) if s == "α"));
        assert!(matches!(&toks[2], Tok::Ident(s) if s == "Ω_max"));
        assert!(matches!(&toks[4], Tok::Ident(s) if s == "θ'"));
    }

    #[test]
    fn trailing_whitespace_ok_and_bad_char_errs() {
        assert_eq!(tokenize("a = a \t\n").unwrap().len(), 3);
        assert!(tokenize("A ⊕ B").is_err()); // Python 侧同款越界例（退人档）
        assert!(tokenize("1٢").is_err()); // 非 ASCII 数字：报错不猜（复刻边界）
    }
}

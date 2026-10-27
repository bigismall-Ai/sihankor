//! 解析器（parse）——递归下降，优先级与结合性逐层照 py/tide_poc.py 的 Parser
//! （判卷机核心 v1）。节点形与 Python 元组 AST 同构：
//!
//! | Python 元组                          | 本件 [`Expr`]                    |
//! |--------------------------------------|----------------------------------|
//! | `("num", v)`                         | [`Expr::Num`]                    |
//! | `("id", v)`                          | [`Expr::Id`]                     |
//! | `("call", f, args)`                  | [`Expr::Call`]（函数名不换名）   |
//! | `("tuple", items)`                   | [`Expr::Tuple`]                  |
//! | `("type", l, r)`                     | [`Expr::Type`]（`:` 右结合）     |
//! | `("bin", op, l, r)`                  | [`Expr::Bin`]（左结合）          |
//! | `("un", "¬", e)`                     | [`Expr::Un`]（op 恒 ¬）          |
//! | `("quant", q, binds, body)`          | [`Expr::Quant`]                  |
//!
//! 优先级层（低→高）：type(:) < iff(⟺) < imp(→) < or(∨) < and(∧) < cmp
//! (= ≠ ≤ ≥ < > ∈ ∉ ⊆) < add(+ - ∪) < mul(* / ∩ ^) < unary(¬ ∀ ∃) < atom。
//! 量词体＝parse_type（取最大体）；绑定头＝名字（可带 ∈ 域注解，域＝parse_atom）
//! 逗号并列到 `.` 收口；括号原子＝parse_type 逗号并列（单项即该项，多项＝元组）。

use crate::lex::{ExprError, Tok};

/// 量词种类（∀／∃／Σ——Σ＝v2 语法有界求和，绑定形与量词同构，语义差在求值侧，
/// 核内只算规范形故零特判；裁定 intent-dock-1 丙项，docs/grammar-v2-design.md）。
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum QKind {
    Fa,
    Ex,
    Sum,
}

impl QKind {
    /// 渲染符号（照 Python 的 q 字符串）。
    pub fn sym(self) -> char {
        match self {
            QKind::Fa => '∀',
            QKind::Ex => '∃',
            QKind::Sum => 'Σ',
        }
    }
}

/// 表达式 AST（与 Python 元组 AST 同构；详见模块注释的对照表）。
#[derive(Debug, Clone, PartialEq)]
pub enum Expr {
    /// 数字字面量（保留词法原文，如 "1.5"／"0"——不重排数字）。
    Num(String),
    /// 标识符（自由出现还是约束出现由渲染时的环境决定）。
    Id(String),
    /// 函数套用：函数名＋实参表（函数名不参与 α-换名——照 Python render）。
    Call(String, Vec<Expr>),
    /// 元组（括号内逗号并列两项及以上）。
    Tuple(Vec<Expr>),
    /// 类型注解 `l : r`（右结合：`a : b : c`＝`a : (b : c)`）。
    Type(Box<Expr>, Box<Expr>),
    /// 二元连接词（op 为词法原文，如 "="／"∧"／"⊆"）。
    Bin(String, Box<Expr>, Box<Expr>),
    /// 一元否定 ¬（op 恒 "¬"，不存）。
    Un(Box<Expr>),
    /// 量词：种类＋绑定表 `[(名字, 域注解)]`＋体。域注解在绑定作用域之外。
    Quant(QKind, Vec<(String, Option<Expr>)>, Box<Expr>),
}

/// 比较层运算符（Python `Parser.CMP` 全集）。
fn is_cmp_op(op: &str) -> bool {
    matches!(op, "=" | "≠" | "≤" | "≥" | "<" | ">" | "∈" | "∉" | "⊆")
}

/// 加法层运算符。
fn is_add_op(op: &str) -> bool {
    matches!(op, "+" | "-" | "∪")
}

/// 乘法层运算符。
fn is_mul_op(op: &str) -> bool {
    matches!(op, "*" | "/" | "∩" | "^")
}

/// 递归下降解析器（照 Python Parser 的逐方法结构）。
pub struct Parser<'a> {
    toks: &'a [Tok],
    i: usize,
}

impl<'a> Parser<'a> {
    pub fn new(toks: &'a [Tok]) -> Self {
        Parser { toks, i: 0 }
    }

    fn peek(&self) -> Option<&Tok> {
        self.toks.get(self.i)
    }

    /// Python `accept(val, kind="op")`：匹配则前移并返回 true。
    fn accept_op(&mut self, val: &str) -> bool {
        if let Some(Tok::Op(v)) = self.peek() {
            if v == val {
                self.i += 1;
                return true;
            }
        }
        false
    }

    /// Python `expect("ident")`。
    fn expect_ident(&mut self) -> Result<String, ExprError> {
        if let Some(Tok::Ident(v)) = self.peek() {
            let v = v.clone();
            self.i += 1;
            return Ok(v);
        }
        Err(ExprError(format!("expect ident, got {:?}", self.peek())))
    }

    /// Python `expect("op", val)`。
    fn expect_op(&mut self, val: &str) -> Result<(), ExprError> {
        if self.accept_op(val) {
            return Ok(());
        }
        Err(ExprError(format!("expect op {val:?}, got {:?}", self.peek())))
    }

    /// 入口：解析整串（尾随 token 即错——Python parse 同款）。
    pub fn parse(&mut self) -> Result<Expr, ExprError> {
        let node = self.parse_type()?;
        if self.i != self.toks.len() {
            return Err(ExprError("trailing tokens".to_string()));
        }
        Ok(node)
    }

    /// 类型层：`l : r` 右结合（可以叠：`a : b : c`）。
    fn parse_type(&mut self) -> Result<Expr, ExprError> {
        let l = self.parse_iff()?;
        if self.accept_op(":") {
            let r = self.parse_type()?;
            return Ok(Expr::Type(Box::new(l), Box::new(r)));
        }
        Ok(l)
    }

    fn parse_iff(&mut self) -> Result<Expr, ExprError> {
        let mut l = self.parse_imp()?;
        while self.accept_op("⟺") {
            let r = self.parse_imp()?;
            l = Expr::Bin("⟺".into(), Box::new(l), Box::new(r));
        }
        Ok(l)
    }

    fn parse_imp(&mut self) -> Result<Expr, ExprError> {
        let mut l = self.parse_or()?;
        while self.accept_op("→") {
            let r = self.parse_or()?;
            l = Expr::Bin("→".into(), Box::new(l), Box::new(r));
        }
        Ok(l)
    }

    fn parse_or(&mut self) -> Result<Expr, ExprError> {
        let mut l = self.parse_and()?;
        while self.accept_op("∨") {
            let r = self.parse_and()?;
            l = Expr::Bin("∨".into(), Box::new(l), Box::new(r));
        }
        Ok(l)
    }

    fn parse_and(&mut self) -> Result<Expr, ExprError> {
        let mut l = self.parse_cmp()?;
        while self.accept_op("∧") {
            let r = self.parse_cmp()?;
            l = Expr::Bin("∧".into(), Box::new(l), Box::new(r));
        }
        Ok(l)
    }

    fn parse_cmp(&mut self) -> Result<Expr, ExprError> {
        let mut l = self.parse_add()?;
        while let Some(Tok::Op(v)) = self.peek() {
            if !is_cmp_op(v) {
                break;
            }
            let op = v.clone();
            self.i += 1;
            let r = self.parse_add()?;
            l = Expr::Bin(op, Box::new(l), Box::new(r));
        }
        Ok(l)
    }

    fn parse_add(&mut self) -> Result<Expr, ExprError> {
        let mut l = self.parse_mul()?;
        while let Some(Tok::Op(v)) = self.peek() {
            if !is_add_op(v) {
                break;
            }
            let op = v.clone();
            self.i += 1;
            let r = self.parse_mul()?;
            l = Expr::Bin(op, Box::new(l), Box::new(r));
        }
        Ok(l)
    }

    fn parse_mul(&mut self) -> Result<Expr, ExprError> {
        let mut l = self.parse_unary()?;
        while let Some(Tok::Op(v)) = self.peek() {
            if !is_mul_op(v) {
                break;
            }
            let op = v.clone();
            self.i += 1;
            let r = self.parse_unary()?;
            l = Expr::Bin(op, Box::new(l), Box::new(r));
        }
        Ok(l)
    }

    fn parse_unary(&mut self) -> Result<Expr, ExprError> {
        if let Some(Tok::Op(v)) = self.peek() {
            if v == "¬" {
                self.i += 1;
                let e = self.parse_unary()?;
                return Ok(Expr::Un(Box::new(e)));
            }
            if v == "∀" {
                self.i += 1;
                return self.parse_quant(QKind::Fa);
            }
            if v == "∃" {
                self.i += 1;
                return self.parse_quant(QKind::Ex);
            }
            if v == "Σ" {
                self.i += 1;
                return self.parse_quant(QKind::Sum);
            }
        }
        self.parse_atom()
    }

    /// 量词绑定头：名字（可带 ∈ 域注解，域＝atom）逗号并列到 `.` 收口；
    /// 体＝parse_type（最大体）。
    fn parse_quant(&mut self, q: QKind) -> Result<Expr, ExprError> {
        let mut binds: Vec<(String, Option<Expr>)> = Vec::new();
        loop {
            let name = self.expect_ident()?;
            let mut dom = None;
            if self.accept_op("∈") {
                dom = Some(self.parse_atom()?);
            }
            binds.push((name, dom));
            if self.accept_op(",") {
                continue;
            }
            break;
        }
        self.expect_op(".")?;
        let body = self.parse_type()?;
        Ok(Expr::Quant(q, binds, Box::new(body)))
    }

    /// 原子：num｜括号组（parse_type 逗号并列，单项即该项）｜ident（后随 "("＝call）。
    fn parse_atom(&mut self) -> Result<Expr, ExprError> {
        match self.peek() {
            Some(Tok::Num(v)) => {
                let v = v.clone();
                self.i += 1;
                Ok(Expr::Num(v))
            }
            Some(Tok::Op(v)) if v == "(" => {
                self.i += 1; // 消 "("
                let mut items = vec![self.parse_type()?];
                while self.accept_op(",") {
                    items.push(self.parse_type()?);
                }
                self.expect_op(")")?;
                Ok(if items.len() == 1 {
                    items.pop().expect("单项组必有元素")
                } else {
                    Expr::Tuple(items)
                })
            }
            Some(Tok::Ident(v)) => {
                let name = v.clone();
                self.i += 1;
                if self.accept_op("(") {
                    let mut args = vec![self.parse_type()?];
                    while self.accept_op(",") {
                        args.push(self.parse_type()?);
                    }
                    self.expect_op(")")?;
                    return Ok(Expr::Call(name, args));
                }
                Ok(Expr::Id(name))
            }
            t => Err(ExprError(format!("atom got {t:?}"))),
        }
    }
}

/// 解析整串（tokenize＋parse 一条龙；错误即 [`ExprError`]）。
pub fn parse_expr(src: &str) -> Result<Expr, ExprError> {
    let toks = crate::lex::tokenize(src)?;
    Parser::new(&toks).parse()
}

#[cfg(test)]
mod tests {
    use super::*;

    // 向量出处：python3 实跑 py/tide_poc.py 的 Parser（2026-10-24）；
    // 结构断言用同构 AST 手写期望。

    #[test]
    fn priority_matches_python() {
        // "a = b ∧ c → d" Python 侧：bin(→, bin(∧, bin(=, a, b), c), d)
        let e = parse_expr("a = b ∧ c → d").unwrap();
        match e {
            Expr::Bin(op, l, _) => {
                assert_eq!(op, "→");
                assert!(matches!(&*l, Expr::Bin(o, _, _) if o == "∧"));
            }
            other => panic!("结构不对：{other:?}"),
        }
    }

    #[test]
    fn cmp_and_add_left_assoc() {
        // "a + b - c" 左结合：bin(-, bin(+, a, b), c)；cmp 层循环同理
        let e = parse_expr("a + b - c").unwrap();
        match e {
            Expr::Bin(op, l, _) => {
                assert_eq!(op, "-");
                assert!(matches!(&*l, Expr::Bin(o, _, _) if o == "+"));
            }
            other => panic!("结构不对：{other:?}"),
        }
        let e = parse_expr("a ∈ b ∈ c").unwrap();
        assert!(matches!(&e, Expr::Bin(op, _, _) if op == "∈"));
    }

    #[test]
    fn quant_max_body_and_binds() {
        // "∀ x ∈ S, y . x = y ∧ z"：体取最大（含 ∧ 与 =）；域注解是 atom（S）
        let e = parse_expr("∀ x ∈ S, y . x = y ∧ z").unwrap();
        match e {
            Expr::Quant(QKind::Fa, binds, body) => {
                assert_eq!(binds.len(), 2);
                assert!(matches!(&binds[0].1, Some(Expr::Id(s)) if s == "S"));
                assert!(binds[1].1.is_none());
                // 体＝bin(∧, bin(=, x, y), z)（cmp 层吃 =，and 层吃 ∧）
                assert!(matches!(&*body, Expr::Bin(o, _, _) if o == "∧"));
            }
            other => panic!("结构不对：{other:?}"),
        }
    }

    #[test]
    fn tuple_and_type_and_call() {
        // "(a, b)"＝Tuple；"a : b : c" 右结合；"f(x)"＝Call（函数名保留）
        assert!(matches!(parse_expr("(a, b)").unwrap(), Expr::Tuple(_)));
        assert!(matches!(
            parse_expr("(a)").unwrap(),
            Expr::Id(_) // 单项括号组即该项本身（非元组）
        ));
        match parse_expr("a : b : c").unwrap() {
            Expr::Type(l, r) => {
                assert!(matches!(&*l, Expr::Id(_)));
                assert!(matches!(&*r, Expr::Type(_, _))); // 右结合
            }
            other => panic!("结构不对：{other:?}"),
        }
        assert!(matches!(
            parse_expr("hash(u)").unwrap(),
            Expr::Call(f, args) if f == "hash" && args.len() == 1
        ));
    }

    #[test]
    fn errors_are_unsupported_tier_inputs() {
        // Python 侧同款退人例：越界算符、尾随 token、空括号
        assert!(parse_expr("A ⊕ B").is_err());
        assert!(parse_expr("a = b c").is_err());
        assert!(parse_expr("f()").is_err());
        assert!(parse_expr("∀ . x = x").is_err());
    }
}

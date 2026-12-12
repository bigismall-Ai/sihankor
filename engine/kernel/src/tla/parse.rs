//! TLA+ 子集解析（`tla/parse.rs`）——模块结构＋表达式递归下降。
//!
//! 收编的结构：`---- MODULE X ----` 头、`EXTENDS`、`CONSTANTS`、`VARIABLES`、
//! `名 == 表达式` 定义；表达式里收 `/\` 合取（含前导 `/\` 的合取栅）、`\/` 析取
//! （含前导 `\/`）、`=>`、`<=>`、`~`、比较（`=` `/=` `#` `<` `<=` `>` `>=` `\in`
//! `\notin`）、算术（`+` `-` `*`）、`IF THEN ELSE`、`UNCHANGED <<…>>`、`[]` 包裹、
//! `[A]_v` 动作下标、`{a, b, …}` 集合、`<<…>>` 元组、字符串与数字字面量、撇号 `'`。
//!
//! 未收编的构造（量词 `\A`／`\E`、`LET`、`CASE`、函数定义、记录、`SUBSET`／
//! `UNION`、时序 `<>`／`~>`／`[]<>`、`INSTANCE`、`RECURSIVE` 等）在解析期点名报错，
//! 不静默跳过、不当它恒真。

use super::lex::{lex, Tk, Tok};
use super::TlaError;

/// 比较层运算符。
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum CmpOp {
    Eq,
    Ne,
    Lt,
    Le,
    Gt,
    Ge,
    In,
    NotIn,
}

/// 算术层运算符。
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ArithOp {
    Add,
    Sub,
    Mul,
}

/// 表达式 AST（本子集全部构造）。
#[derive(Debug, Clone, PartialEq)]
pub enum Expr {
    Int(i64),
    Str(String),
    Bool(bool),
    Id(String),
    /// 后继态引用 `e'`（只许出现在动作赋值里）。
    Prime(Box<Expr>),
    Set(Vec<Expr>),
    Tuple(Vec<Expr>),
    And(Box<Expr>, Box<Expr>),
    Or(Box<Expr>, Box<Expr>),
    Not(Box<Expr>),
    Implies(Box<Expr>, Box<Expr>),
    Equiv(Box<Expr>, Box<Expr>),
    Cmp(CmpOp, Box<Expr>, Box<Expr>),
    Arith(ArithOp, Box<Expr>, Box<Expr>),
    If(Box<Expr>, Box<Expr>, Box<Expr>),
    /// `UNCHANGED x`／`UNCHANGED <<x, y>>`。
    Unchanged(Box<Expr>),
    /// `[] P`（时序「恒常」）——不变式位置剥掉后按状态谓词求值。
    Box(Box<Expr>),
    /// `[A]_v` 动作下标（只在 `Spec` 里认形状，不求值）。
    Subscript(Box<Expr>, Box<Expr>),
    /// 函数套用 `f(…)`——解析得出来，求值时报未支持（失败关闭）。
    Call(String, Vec<Expr>),
}

/// 一个模块（本子集只认单模块件）。
#[derive(Debug, Clone)]
pub struct Module {
    pub name: String,
    pub extends: Vec<String>,
    pub constants: Vec<String>,
    pub variables: Vec<String>,
    pub defs: Vec<(String, Expr)>,
}

impl Module {
    pub fn def(&self, name: &str) -> Option<&Expr> {
        self.defs.iter().find(|(n, _)| n == name).map(|(_, e)| e)
    }

    pub fn is_var(&self, name: &str) -> bool {
        self.variables.iter().any(|v| v == name)
    }
}

/// 节关键字（`name_list` 的收口条件之一）。
const UNIT_KEYWORDS: &[&str] = &["EXTENDS", "CONSTANTS", "CONSTANT", "VARIABLES", "VARIABLE"];

/// 表达式里的收口关键字（`IF c THEN a ELSE b` 的边界）。
const STOP_KEYWORDS: &[&str] = &["THEN", "ELSE", "IN"];

/// 本子集**明确不收**的构造（点名报错）。
const UNSUPPORTED_KEYWORDS: &[&str] = &[
    "LET",
    "CASE",
    "WITH",
    "LAMBDA",
    "CHOOSE",
    "SUBSET",
    "UNION",
    "DOMAIN",
    "ENABLED",
    "ASSUME",
    "THEOREM",
    "LEMMA",
    "PROOF",
    "RECURSIVE",
    "INSTANCE",
    "LOCAL",
    "ACTION",
    "TEMPORAL",
    "SYMMETRY",
    "CONSTRAINT",
    "WF_",
    "SF_",
];

struct P {
    toks: Vec<Tok>,
    i: usize,
}

impl P {
    fn peek(&self) -> Option<&Tok> {
        self.toks.get(self.i)
    }

    fn peek2(&self) -> Option<&Tok> {
        self.toks.get(self.i + 1)
    }

    fn line(&self) -> usize {
        match self.toks.get(self.i) {
            Some(t) => t.line,
            None => self.toks.last().map(|t| t.line).unwrap_or(1),
        }
    }

    fn err(&self, msg: impl Into<String>) -> TlaError {
        TlaError::at(self.line(), msg)
    }

    fn bump(&mut self) -> Option<Tok> {
        let t = self.toks.get(self.i).cloned();
        if t.is_some() {
            self.i += 1;
        }
        t
    }

    fn at_ident(&self, s: &str) -> bool {
        matches!(self.peek().map(|t| &t.tk), Some(Tk::Ident(v)) if v == s)
    }

    fn accept_ident(&mut self, s: &str) -> bool {
        if self.at_ident(s) {
            self.i += 1;
            true
        } else {
            false
        }
    }

    fn expect_ident_kw(&mut self, s: &str) -> Result<(), TlaError> {
        if self.accept_ident(s) {
            Ok(())
        } else {
            Err(self.err(format!("期望关键字 {s}")))
        }
    }

    fn name(&mut self) -> Result<String, TlaError> {
        match self.bump() {
            Some(Tok { tk: Tk::Ident(s), .. }) => Ok(s),
            Some(t) => Err(TlaError::at(t.line, format!("期望名字，得到 {}", t.tk.show()))),
            None => Err(self.err("件意外结束（期望名字）")),
        }
    }

    fn accept(&mut self, tk: &Tk) -> bool {
        if self.peek().map(|t| &t.tk) == Some(tk) {
            self.i += 1;
            true
        } else {
            false
        }
    }

    fn expect(&mut self, tk: Tk) -> Result<(), TlaError> {
        if self.accept(&tk) {
            Ok(())
        } else {
            Err(self.err(format!("期望 {}，得到 {}", tk.show(), match self.peek() {
                Some(t) => t.tk.show(),
                None => "件结束".to_string(),
            })))
        }
    }

    /// `EXTENDS`／`CONSTANTS`／`VARIABLES` 后面的名字表（逗号分隔，到节关键字或
    /// 「名 ==」为止）。
    fn name_list(&mut self) -> Result<Vec<String>, TlaError> {
        let mut v = Vec::new();
        loop {
            let is_name = match self.peek().map(|t| &t.tk) {
                Some(Tk::Ident(s)) => {
                    !UNIT_KEYWORDS.contains(&s.as_str()) && !STOP_KEYWORDS.contains(&s.as_str())
                }
                _ => false,
            } && !matches!(self.peek2().map(|t| &t.tk), Some(Tk::EqEq));
            if !is_name {
                break;
            }
            v.push(self.name()?);
            if !self.accept(&Tk::Comma) {
                break;
            }
        }
        Ok(v)
    }

    fn module(&mut self) -> Result<Module, TlaError> {
        if !self.accept_ident("MODULE") {
            return Err(self.err("缺 `---- MODULE <名> ----` 头（本子集只认单模块件）"));
        }
        let name = self.name()?;
        let mut m = Module {
            name,
            extends: Vec::new(),
            constants: Vec::new(),
            variables: Vec::new(),
            defs: Vec::new(),
        };
        while self.peek().is_some() {
            if self.accept_ident("EXTENDS") {
                m.extends = self.name_list()?;
            } else if self.accept_ident("CONSTANTS") || self.accept_ident("CONSTANT") {
                m.constants = self.name_list()?;
            } else if self.accept_ident("VARIABLES") || self.accept_ident("VARIABLE") {
                m.variables = self.name_list()?;
            } else if matches!(self.peek().map(|t| &t.tk), Some(Tk::Ident(_))) {
                if !matches!(self.peek2().map(|t| &t.tk), Some(Tk::EqEq)) {
                    return Err(self.err(
                        "模块顶层只收 EXTENDS／CONSTANTS／VARIABLES／`名 == 定义`（其余构造未收编）",
                    ));
                }
                let nm = self.name()?;
                self.expect(Tk::EqEq)?;
                let body = self.expr()?;
                m.defs.push((nm, body));
            } else {
                let got = self.peek().map(|t| t.tk.show()).unwrap_or_default();
                return Err(self.err(format!("模块顶层出现 {got}")));
            }
        }
        Ok(m)
    }

    // ---- 表达式（优先级低→高：IF < ⟺ < => < \/ < /\ < 比较 < 加 < 乘 < 一元 < 原子）----

    fn expr(&mut self) -> Result<Expr, TlaError> {
        // 前导 `/\`／`\/`：TLA+ 的合取/析取栅（IF 两臂与 Init/Next 体都是这个形）
        if self.accept(&Tk::SlashAnd) {
            return self.and_expr();
        }
        if self.accept(&Tk::SlashOr) {
            return self.or_expr();
        }
        self.equiv()
    }

    fn equiv(&mut self) -> Result<Expr, TlaError> {
        let mut l = self.implies()?;
        while self.accept(&Tk::Equiv) {
            let r = self.implies()?;
            l = Expr::Equiv(Box::new(l), Box::new(r));
        }
        Ok(l)
    }

    fn implies(&mut self) -> Result<Expr, TlaError> {
        let mut l = self.or_expr()?;
        while self.accept(&Tk::Implies) {
            let r = self.or_expr()?;
            l = Expr::Implies(Box::new(l), Box::new(r));
        }
        Ok(l)
    }

    fn or_expr(&mut self) -> Result<Expr, TlaError> {
        let mut l = self.and_expr()?;
        while self.accept(&Tk::SlashOr) {
            let r = self.and_expr()?;
            l = Expr::Or(Box::new(l), Box::new(r));
        }
        Ok(l)
    }

    fn and_expr(&mut self) -> Result<Expr, TlaError> {
        let mut l = self.cmp()?;
        while self.accept(&Tk::SlashAnd) {
            let r = self.cmp()?;
            l = Expr::And(Box::new(l), Box::new(r));
        }
        Ok(l)
    }

    fn cmp(&mut self) -> Result<Expr, TlaError> {
        let mut l = self.add()?;
        loop {
            let op = match self.peek().map(|t| &t.tk) {
                Some(Tk::Eq) => CmpOp::Eq,
                Some(Tk::Neq) => CmpOp::Ne,
                Some(Tk::Lt) => CmpOp::Lt,
                Some(Tk::Le) => CmpOp::Le,
                Some(Tk::Gt) => CmpOp::Gt,
                Some(Tk::Ge) => CmpOp::Ge,
                Some(Tk::In) => CmpOp::In,
                Some(Tk::NotIn) => CmpOp::NotIn,
                _ => break,
            };
            self.i += 1;
            let r = self.add()?;
            l = Expr::Cmp(op, Box::new(l), Box::new(r));
        }
        Ok(l)
    }

    fn add(&mut self) -> Result<Expr, TlaError> {
        let mut l = self.mul()?;
        loop {
            let op = match self.peek().map(|t| &t.tk) {
                Some(Tk::Plus) => ArithOp::Add,
                Some(Tk::Minus) => ArithOp::Sub,
                _ => break,
            };
            self.i += 1;
            let r = self.mul()?;
            l = Expr::Arith(op, Box::new(l), Box::new(r));
        }
        Ok(l)
    }

    fn mul(&mut self) -> Result<Expr, TlaError> {
        let mut l = self.unary()?;
        loop {
            let op = match self.peek().map(|t| &t.tk) {
                Some(Tk::Star) => ArithOp::Mul,
                _ => break,
            };
            self.i += 1;
            let r = self.unary()?;
            l = Expr::Arith(op, Box::new(l), Box::new(r));
        }
        Ok(l)
    }

    fn unary(&mut self) -> Result<Expr, TlaError> {
        if self.accept(&Tk::Not) {
            let e = self.unary()?;
            return Ok(Expr::Not(Box::new(e)));
        }
        // `[]` 包裹（下一个记号是 `]` 才算时序恒常；否则是 `[A]_v` 动作下标）
        if matches!(self.peek().map(|t| &t.tk), Some(Tk::LBracket))
            && matches!(self.peek2().map(|t| &t.tk), Some(Tk::RBracket))
        {
            self.i += 2;
            let e = self.unary()?;
            return Ok(Expr::Box(Box::new(e)));
        }
        if self.accept_ident("UNCHANGED") {
            let e = self.unary()?;
            return Ok(Expr::Unchanged(Box::new(e)));
        }
        self.atom()
    }

    fn if_expr(&mut self) -> Result<Expr, TlaError> {
        let c = self.expr()?;
        self.expect_ident_kw("THEN")?;
        let a = self.expr()?;
        self.expect_ident_kw("ELSE")?;
        let b = self.expr()?;
        Ok(Expr::If(Box::new(c), Box::new(a), Box::new(b)))
    }

    fn atom(&mut self) -> Result<Expr, TlaError> {
        let t = match self.peek().cloned() {
            Some(t) => t,
            None => return Err(self.err("表达式位置意外结束")),
        };
        match t.tk {
            Tk::Int(n) => {
                self.i += 1;
                Ok(Expr::Int(n))
            }
            Tk::Str(s) => {
                self.i += 1;
                Ok(Expr::Str(s))
            }
            Tk::Ident(ref s) if s == "TRUE" => {
                self.i += 1;
                Ok(Expr::Bool(true))
            }
            Tk::Ident(ref s) if s == "FALSE" => {
                self.i += 1;
                Ok(Expr::Bool(false))
            }
            Tk::Ident(ref s) if s == "IF" => {
                self.i += 1;
                self.if_expr()
            }
            Tk::Ident(ref s) if STOP_KEYWORDS.contains(&s.as_str()) => Err(TlaError::at(
                t.line,
                format!("此处不应出现关键字 {s}（IF THEN ELSE 的边界没对上？）"),
            )),
            Tk::Ident(ref s) if UNSUPPORTED_KEYWORDS.contains(&s.as_str()) => Err(TlaError::at(
                t.line,
                format!("未支持的构造：{s}（本引擎只做有界穷举子集，遇到即报错退出、不静默跳过）"),
            )),
            Tk::Ident(ref s) => {
                let name = s.clone();
                self.i += 1;
                if self.accept(&Tk::LParen) {
                    let mut args = vec![self.expr()?];
                    while self.accept(&Tk::Comma) {
                        args.push(self.expr()?);
                    }
                    self.expect(Tk::RParen)?;
                    return Ok(Expr::Call(name, args));
                }
                let mut e = Expr::Id(name);
                while self.accept(&Tk::Prime) {
                    e = Expr::Prime(Box::new(e));
                }
                Ok(e)
            }
            Tk::LBrace => {
                self.i += 1;
                let mut items = Vec::new();
                if self.accept(&Tk::RBrace) {
                    return Ok(Expr::Set(items));
                }
                loop {
                    items.push(self.expr()?);
                    if self.accept(&Tk::Comma) {
                        continue;
                    }
                    break;
                }
                self.expect(Tk::RBrace)?;
                Ok(Expr::Set(items))
            }
            Tk::LAngle2 => {
                self.i += 1;
                let mut items = Vec::new();
                if self.accept(&Tk::RAngle2) {
                    return Ok(Expr::Tuple(items));
                }
                loop {
                    items.push(self.expr()?);
                    if self.accept(&Tk::Comma) {
                        continue;
                    }
                    break;
                }
                self.expect(Tk::RAngle2)?;
                Ok(Expr::Tuple(items))
            }
            Tk::LParen => {
                self.i += 1;
                let e = self.expr()?;
                self.expect(Tk::RParen)?;
                Ok(e)
            }
            Tk::LBracket => {
                self.i += 1;
                let a = self.expr()?;
                self.expect(Tk::RBracket)?;
                self.expect(Tk::Underscore)?;
                let v = self.atom()?;
                Ok(Expr::Subscript(Box::new(a), Box::new(v)))
            }
            Tk::Diamond => Err(TlaError::at(t.line, "未支持的构造：时序联结词 `<>`")),
            Tk::LeadsTo => Err(TlaError::at(t.line, "未支持的构造：时序联结词 `~>`")),
            Tk::Backslash(ref w) => Err(TlaError::at(
                t.line,
                format!("未支持的构造：\\{w}（量词／反斜杠算符未收编）"),
            )),
            Tk::Prime => Err(TlaError::at(t.line, "撇号前缺变量名")),
            other => Err(TlaError::at(
                t.line,
                format!("表达式位置出现 {}", other.show()),
            )),
        }
    }
}

/// 解析整件（词法＋模块结构）。
pub fn parse_module(src: &str) -> Result<Module, TlaError> {
    let all = lex(src)?;
    let toks: Vec<Tok> = all
        .into_iter()
        .filter(|t| !matches!(t.tk, Tk::Sep))
        .collect();
    let mut p = P { toks, i: 0 };
    p.module()
}

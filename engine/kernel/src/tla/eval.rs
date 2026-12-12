//! TLA+ 子集求值（`tla/eval.rs`）——值域与求值器。
//!
//! 值：整数／布尔／字符串／集合／元组，另有两个**集合标记** `Nat`（Naturals 的
//! `Nat`）与 `BOOLEAN`（TLC 的布尔集）——只供 `\in` 判定与 `TypeOK` 一类谓词用，
//! 不做无限展开。函数与记录不在本子集：遇到即报错（失败关闭）。
//!
//! 求值只认「当前态」：`env.vars` 是变量取值表，`env.consts` 是 cfg 常量表，
//! `env.defs` 是模块定义（`Id` 落到定义上就地展开，带深度上限防循环定义）。
//! 撇号（后继态）与 `[]`／`[A]_v` 在求值位置一律报错——它们该在探索器/剥壳那里
//! 处理掉，漏到这里就是口径没对上。

use std::collections::BTreeMap;

use super::parse::{ArithOp, CmpOp, Expr};
use super::TlaError;

/// 值。
#[derive(Debug, Clone, PartialEq)]
pub enum Val {
    Int(i64),
    Bool(bool),
    Str(String),
    /// 有限集合（保字面次序，按结构相等判成员）。
    Set(Vec<Val>),
    Tuple(Vec<Val>),
    /// `Nat` 标记（`x \in Nat` ⇔ x 为非负整数）。
    Nat,
    /// `BOOLEAN` 标记（`x \in BOOLEAN` ⇔ x 是布尔）。
    BoolSet,
}

impl Val {
    /// 类型名（报错用）。
    pub fn kind(&self) -> &'static str {
        match self {
            Val::Int(_) => "整数",
            Val::Bool(_) => "布尔",
            Val::Str(_) => "字符串",
            Val::Set(_) => "集合",
            Val::Tuple(_) => "元组",
            Val::Nat => "Nat",
            Val::BoolSet => "BOOLEAN",
        }
    }

    /// 规范化串（状态去重键与 TLC 式人读输出用；**只用于去重，不作身份**）。
    pub fn canon(&self) -> String {
        match self {
            Val::Int(n) => n.to_string(),
            Val::Bool(b) => if *b { "TRUE" } else { "FALSE" }.to_string(),
            Val::Str(s) => format!("\"{s}\""),
            Val::Set(items) => format!(
                "{{{}}}",
                items.iter().map(|v| v.canon()).collect::<Vec<_>>().join(",")
            ),
            Val::Tuple(items) => format!(
                "<<{}>>",
                items.iter().map(|v| v.canon()).collect::<Vec<_>>().join(",")
            ),
            Val::Nat => "Nat".to_string(),
            Val::BoolSet => "BOOLEAN".to_string(),
        }
    }

    /// JSON 形（单行 JSON 报告用；布尔按 JSON 的 true/false，不按 TLA 的 TRUE/FALSE）。
    pub fn json(&self) -> String {
        match self {
            Val::Int(n) => n.to_string(),
            Val::Bool(b) => b.to_string(),
            Val::Str(s) => {
                let mut out = String::from("\"");
                for c in s.chars() {
                    match c {
                        '"' => out.push_str("\\\""),
                        '\\' => out.push_str("\\\\"),
                        '\n' => out.push_str("\\n"),
                        c => out.push(c),
                    }
                }
                out.push('"');
                out
            }
            Val::Set(items) | Val::Tuple(items) => format!(
                "[{}]",
                items.iter().map(|v| v.json()).collect::<Vec<_>>().join(",")
            ),
            Val::Nat => "\"Nat\"".to_string(),
            Val::BoolSet => "\"BOOLEAN\"".to_string(),
        }
    }
}

/// 求值环境（三张表都是借用，不复制）。
pub struct Env<'a> {
    pub consts: &'a BTreeMap<String, Val>,
    pub vars: &'a BTreeMap<String, Val>,
    pub defs: &'a [(String, Expr)],
}

fn as_bool(v: &Val, ctx: &str) -> Result<bool, TlaError> {
    match v {
        Val::Bool(b) => Ok(*b),
        other => Err(TlaError::plain(format!(
            "{ctx} 位置期望布尔，求值得{}",
            other.kind()
        ))),
    }
}

/// 求值（带定义展开深度上限）。
pub fn eval(e: &Expr, env: &Env<'_>) -> Result<Val, TlaError> {
    eval_at(e, env, 0)
}

fn eval_at(e: &Expr, env: &Env<'_>, depth: usize) -> Result<Val, TlaError> {
    if depth > 64 {
        return Err(TlaError::plain("定义展开超过 64 层（疑似递归/循环定义，未支持）"));
    }
    match e {
        Expr::Int(n) => Ok(Val::Int(*n)),
        Expr::Str(s) => Ok(Val::Str(s.clone())),
        Expr::Bool(b) => Ok(Val::Bool(*b)),
        Expr::Id(n) => {
            if let Some(v) = env.consts.get(n) {
                return Ok(v.clone());
            }
            if let Some(v) = env.vars.get(n) {
                return Ok(v.clone());
            }
            if let Some(body) = env.defs.iter().find(|(k, _)| k == n).map(|(_, b)| b) {
                return eval_at(body, env, depth + 1);
            }
            match n.as_str() {
                "Nat" | "Naturals" => Ok(Val::Nat),
                "BOOLEAN" => Ok(Val::BoolSet),
                _ => Err(TlaError::plain(format!(
                    "未知标识符 {n}（既不是常量/变量，也没有定义）"
                ))),
            }
        }
        Expr::Set(items) => {
            let vals = items
                .iter()
                .map(|i| eval_at(i, env, depth))
                .collect::<Result<Vec<_>, _>>()?;
            Ok(Val::Set(vals))
        }
        Expr::Tuple(items) => {
            let vals = items
                .iter()
                .map(|i| eval_at(i, env, depth))
                .collect::<Result<Vec<_>, _>>()?;
            Ok(Val::Tuple(vals))
        }
        Expr::Not(x) => {
            let v = eval_at(x, env, depth)?;
            Ok(Val::Bool(!as_bool(&v, "~")?))
        }
        Expr::And(l, r) => {
            if !as_bool(&eval_at(l, env, depth)?, "/\\")? {
                return Ok(Val::Bool(false));
            }
            Ok(Val::Bool(as_bool(&eval_at(r, env, depth)?, "/\\")?))
        }
        Expr::Or(l, r) => {
            if as_bool(&eval_at(l, env, depth)?, "\\/")? {
                return Ok(Val::Bool(true));
            }
            Ok(Val::Bool(as_bool(&eval_at(r, env, depth)?, "\\/")?))
        }
        Expr::Implies(l, r) => {
            if !as_bool(&eval_at(l, env, depth)?, "=>")? {
                return Ok(Val::Bool(true));
            }
            Ok(Val::Bool(as_bool(&eval_at(r, env, depth)?, "=>")?))
        }
        Expr::Equiv(l, r) => {
            let a = as_bool(&eval_at(l, env, depth)?, "<=>")?;
            let b = as_bool(&eval_at(r, env, depth)?, "<=>")?;
            Ok(Val::Bool(a == b))
        }
        Expr::If(c, a, b) => {
            if as_bool(&eval_at(c, env, depth)?, "IF")? {
                eval_at(a, env, depth)
            } else {
                eval_at(b, env, depth)
            }
        }
        Expr::Cmp(op, l, r) => {
            let a = eval_at(l, env, depth)?;
            let b = eval_at(r, env, depth)?;
            cmp(*op, &a, &b)
        }
        Expr::Arith(op, l, r) => {
            let a = eval_at(l, env, depth)?;
            let b = eval_at(r, env, depth)?;
            let (x, y) = match (&a, &b) {
                (Val::Int(x), Val::Int(y)) => (*x, *y),
                _ => {
                    return Err(TlaError::plain(format!(
                        "算术要求整数（得到{} 与 {}）",
                        a.kind(),
                        b.kind()
                    )))
                }
            };
            let v = match op {
                ArithOp::Add => x
                    .checked_add(y)
                    .ok_or_else(|| TlaError::plain("整数加法溢出"))?,
                ArithOp::Sub => x
                    .checked_sub(y)
                    .ok_or_else(|| TlaError::plain("整数减法溢出"))?,
                ArithOp::Mul => x
                    .checked_mul(y)
                    .ok_or_else(|| TlaError::plain("整数乘法溢出"))?,
            };
            Ok(Val::Int(v))
        }
        Expr::Prime(_) => Err(TlaError::plain(
            "求值位置出现撇号（后继态引用只许出现在动作赋值 `v' = e` 里）",
        )),
        Expr::Unchanged(_) => Err(TlaError::plain("求值位置出现 UNCHANGED（只许出现在动作里）")),
        Expr::Box(_) | Expr::Subscript(_, _) => Err(TlaError::plain(
            "求值位置出现时序联结词（不变式的 [] 包裹应在求值前剥掉）",
        )),
        Expr::Call(f, _) => Err(TlaError::plain(format!(
            "未支持的构造：函数套用 {f}(…)（本子集无函数求值）"
        ))),
    }
}

fn cmp(op: CmpOp, a: &Val, b: &Val) -> Result<Val, TlaError> {
    let r = match op {
        CmpOp::Eq => a == b,
        CmpOp::Ne => a != b,
        CmpOp::Lt | CmpOp::Le | CmpOp::Gt | CmpOp::Ge => {
            let (x, y) = match (a, b) {
                (Val::Int(x), Val::Int(y)) => (*x, *y),
                _ => {
                    return Err(TlaError::plain(format!(
                        "大小比较要求整数（得到{} 与 {}）",
                        a.kind(),
                        b.kind()
                    )))
                }
            };
            match op {
                CmpOp::Lt => x < y,
                CmpOp::Le => x <= y,
                CmpOp::Gt => x > y,
                _ => x >= y,
            }
        }
        CmpOp::In | CmpOp::NotIn => {
            let member = match b {
                Val::Set(items) => items.iter().any(|v| v == a),
                Val::Nat => matches!(a, Val::Int(n) if *n >= 0),
                Val::BoolSet => matches!(a, Val::Bool(_)),
                other => {
                    return Err(TlaError::plain(format!(
                        "\\in 右侧期望集合，求值得{}",
                        other.kind()
                    )))
                }
            };
            if op == CmpOp::In {
                member
            } else {
                !member
            }
        }
    };
    Ok(Val::Bool(r))
}

/// 表达式里是否出现指定名字的变量（用于 Init 的「只许常量初始化」检查）。
pub fn mentions_var(e: &Expr, vars: &[String]) -> bool {
    match e {
        Expr::Id(n) => vars.iter().any(|v| v == n),
        Expr::Prime(x) | Expr::Not(x) | Expr::Unchanged(x) | Expr::Box(x) => mentions_var(x, vars),
        Expr::Set(items) | Expr::Tuple(items) => items.iter().any(|i| mentions_var(i, vars)),
        Expr::And(l, r)
        | Expr::Or(l, r)
        | Expr::Implies(l, r)
        | Expr::Equiv(l, r)
        | Expr::Cmp(_, l, r)
        | Expr::Arith(_, l, r)
        | Expr::Subscript(l, r) => mentions_var(l, vars) || mentions_var(r, vars),
        Expr::If(c, a, b) => {
            mentions_var(c, vars) || mentions_var(a, vars) || mentions_var(b, vars)
        }
        Expr::Call(_, args) => args.iter().any(|a| mentions_var(a, vars)),
        Expr::Int(_) | Expr::Str(_) | Expr::Bool(_) => false,
    }
}

/// 表达式里是否出现撇号（赋值右侧的跨步引用检查）。
pub fn has_prime(e: &Expr) -> bool {
    match e {
        Expr::Prime(_) => true,
        Expr::Not(x) | Expr::Unchanged(x) | Expr::Box(x) => has_prime(x),
        Expr::Set(items) | Expr::Tuple(items) => items.iter().any(has_prime),
        Expr::And(l, r)
        | Expr::Or(l, r)
        | Expr::Implies(l, r)
        | Expr::Equiv(l, r)
        | Expr::Cmp(_, l, r)
        | Expr::Arith(_, l, r)
        | Expr::Subscript(l, r) => has_prime(l) || has_prime(r),
        Expr::If(c, a, b) => has_prime(c) || has_prime(a) || has_prime(b),
        Expr::Call(_, args) => args.iter().any(has_prime),
        Expr::Int(_) | Expr::Str(_) | Expr::Bool(_) | Expr::Id(_) => false,
    }
}

//! α-归一渲染与两个规范形（alpha）——逐字节复刻 py/tide_poc.py 的
//! render／canonical／canon_free（判卷机核心 v1）。
//!
//! 移植规格＝AX-ALPHA.lean（机器检查证书）＋其 -CHECK.md：
//! - **换名不变性的精确口径**：约束变量按绑定序改占位名 q0,q1,…（先绑定先拿号，
//!   号池是整棵树共享的计数器——域注解渲染也会推进它）；自由变量保名。
//! - 量词语义：进入量词体时环境压入全部绑定（newenv＝外层环境的副本加新绑定，
//!   同名绑定遮蔽外层——先压先查）；**域注解用外层环境渲染**（域在绑定作用域
//!   之外，且逐绑定交错推进：先拿号、先入环境、后渲域）。
//! - 复合节点（bin／type／un／quant）作子项时加括号（Python NEEDS_PAREN 全集）；
//!   tuple 不在该集（它自己渲染括号）；call 实参与 tuple 项不加括号。
//! - 函数名不换名；数字保词法原文。
//!
//! canon_free＝第二规范形（判重用，不进身份派生）：自由变量按首现序（＝渲染序）
//! 改占位名 qfv0、qfv1…，占位名避让式内已出现的全部名字（含函数名与约束名，
//! 撞车即续撇号），约束变量照旧 α-归一。

use crate::parse::{parse_expr, Expr};
use std::collections::HashSet;

/// 解析档位（与 Python tier 字符串逐字同）。
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Tier {
    AlphaNormalized,
    Unsupported,
}

impl Tier {
    pub fn as_str(self) -> &'static str {
        match self {
            Tier::AlphaNormalized => "alpha_normalized",
            Tier::Unsupported => "unsupported",
        }
    }
}

impl std::fmt::Display for Tier {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(self.as_str())
    }
}

/// 渲染环境：名字→占位名。前压先查（最新绑定遮蔽旧绑定——
/// 与 Python `dict(env)` 副本后覆盖、Lean `push` 前压同语义）。
type Env = Vec<(String, String)>;

fn lookup_env<'a>(env: &'a Env, name: &str) -> Option<&'a str> {
    env.iter().find(|(k, _)| k == name).map(|(_, v)| v.as_str())
}

/// 子项是否要套括号（Python NEEDS_PAREN＝{bin, type, un, quant}；tuple 不在）。
fn needs_paren(e: &Expr) -> bool {
    matches!(e, Expr::Bin(..) | Expr::Type(..) | Expr::Un(..) | Expr::Quant(..))
}

/// 子项渲染＋按需套括号（Python `_par`）。
fn par(e: &Expr, env: &Env, ctr: &mut usize) -> String {
    let s = render(e, env, ctr);
    if needs_paren(e) {
        format!("({s})")
    } else {
        s
    }
}

/// α-归一规范渲染（Python `render` 同构）：约束变量按绑定序改 q0,q1,…，
/// 自由变量保名；ctr 是整棵树共享的占位号池。
pub fn render(e: &Expr, env: &Env, ctr: &mut usize) -> String {
    match e {
        Expr::Num(v) => v.clone(), // 数字保词法原文（"0"／"1.5" 原样）
        Expr::Id(name) => lookup_env(env, name).unwrap_or(name).to_string(),
        Expr::Call(f, args) => {
            // 函数名不换名；实参继承当前环境渲染、不套括号
            let parts: Vec<String> = args.iter().map(|a| render(a, env, ctr)).collect();
            format!("{f}({})", parts.join(", "))
        }
        Expr::Tuple(items) => {
            let parts: Vec<String> = items.iter().map(|a| render(a, env, ctr)).collect();
            format!("({})", parts.join(", "))
        }
        Expr::Type(l, r) => format!("{} : {}", par(l, env, ctr), par(r, env, ctr)),
        Expr::Bin(op, l, r) => format!("{} {op} {}", par(l, env, ctr), par(r, env, ctr)),
        Expr::Un(e) => format!("¬{}", par(e, env, ctr)),
        Expr::Quant(q, binds, body) => {
            // 逐绑定交错：先拿号（推进共享号池）→压入环境→渲域（外层环境，
            // 域渲染自身也可能推进号池，影响后续绑定的号）
            let mut newenv = env.to_vec();
            let mut parts: Vec<String> = Vec::with_capacity(binds.len());
            for (name, dom) in binds {
                let qn = format!("q{ctr}");
                *ctr += 1;
                newenv.insert(0, (name.clone(), qn.clone()));
                parts.push(match dom {
                    Some(d) => format!("{qn} ∈ {}", render(d, env, ctr)),
                    None => qn,
                });
            }
            format!("{} {} . {}", q.sym(), parts.join(", "), render(body, &newenv, ctr))
        }
    }
}

/// 解析档判定（Python `canonical` 的档位半边）。
pub fn canonical_tier(stmt: &str) -> Tier {
    match parse_expr(stmt) {
        Ok(_) => Tier::AlphaNormalized,
        Err(_) => Tier::Unsupported,
    }
}

/// 第一规范形（Python `canonical`）：能解析→alpha_normalized 档附规范文本；
/// 否则 unsupported 档无文本（退人）。
pub fn canonical(stmt: &str) -> (Tier, Option<String>) {
    match parse_expr(stmt) {
        Ok(ast) => {
            let mut ctr = 0usize;
            let empty: Env = Vec::new();
            (Tier::AlphaNormalized, Some(render(&ast, &empty, &mut ctr)))
        }
        Err(_) => (Tier::Unsupported, None),
    }
}

/// 按渲染序（＝文本首现序）收自由变量名；约束作用域内不算（Python `_free_in_order`）。
fn free_in_order(
    e: &Expr,
    bound: &HashSet<String>,
    order: &mut Vec<String>,
    seen: &mut HashSet<String>,
) {
    match e {
        Expr::Num(_) => {}
        Expr::Id(name) => {
            if !bound.contains(name) && !seen.contains(name) {
                seen.insert(name.clone());
                order.push(name.clone());
            }
        }
        Expr::Call(_, args) => {
            for a in args {
                free_in_order(a, bound, order, seen);
            }
        }
        Expr::Bin(_, l, r) => {
            free_in_order(l, bound, order, seen);
            free_in_order(r, bound, order, seen);
        }
        Expr::Un(c) => free_in_order(c, bound, order, seen),
        Expr::Quant(_, binds, body) => {
            // 域注解在绑定作用域之外：先按外层 bound 走（照 Python 逐绑定序）
            for (_name, dom) in binds {
                if let Some(d) = dom {
                    free_in_order(d, bound, order, seen);
                }
            }
            let mut inner = bound.clone();
            for (name, _) in binds {
                inner.insert(name.clone());
            }
            free_in_order(body, &inner, order, seen);
        }
        Expr::Tuple(items) => {
            for a in items {
                free_in_order(a, bound, order, seen);
            }
        }
        Expr::Type(l, r) => {
            free_in_order(l, bound, order, seen);
            free_in_order(r, bound, order, seen);
        }
    }
}

/// 收式内出现过的所有名字（含函数名与约束名），占位名避让用（Python `_all_names`）。
fn all_names(e: &Expr, acc: &mut HashSet<String>) {
    match e {
        Expr::Num(_) => {}
        Expr::Id(name) => {
            acc.insert(name.clone());
        }
        Expr::Call(f, args) => {
            acc.insert(f.clone());
            for a in args {
                all_names(a, acc);
            }
        }
        Expr::Bin(_, l, r) => {
            all_names(l, acc);
            all_names(r, acc);
        }
        Expr::Un(c) => all_names(c, acc),
        Expr::Quant(_, binds, body) => {
            for (name, dom) in binds {
                acc.insert(name.clone());
                if let Some(d) = dom {
                    all_names(d, acc);
                }
            }
            all_names(body, acc);
        }
        Expr::Tuple(items) => {
            for a in items {
                all_names(a, acc);
            }
        }
        Expr::Type(l, r) => {
            all_names(l, acc);
            all_names(r, acc);
        }
    }
}

/// 第二规范形（Python `canon_free` 同构）：自由变量按首现序改 qfv0、qfv1…
/// （占位名避让式内既存名字，撞车续撇号）；约束变量照旧 α-归一。
/// 判重用第二证据，不进身份派生。
pub fn canon_free(stmt: &str) -> (Tier, Option<String>) {
    let ast = match parse_expr(stmt) {
        Ok(a) => a,
        Err(_) => return (Tier::Unsupported, None),
    };
    let mut order = Vec::new();
    let mut seen = HashSet::new();
    free_in_order(&ast, &HashSet::new(), &mut order, &mut seen);
    let mut used = HashSet::new();
    all_names(&ast, &mut used);
    let mut env: Env = Vec::with_capacity(order.len());
    for (i, name) in order.iter().enumerate() {
        let mut ph = format!("qfv{i}");
        while used.contains(&ph) {
            ph.push('\'');
        }
        used.insert(ph.clone());
        env.push((name.clone(), ph));
    }
    let mut ctr = 0usize;
    (Tier::AlphaNormalized, Some(render(&ast, &env, &mut ctr)))
}

#[cfg(test)]
mod tests {
    use super::*;

    // 向量出处：python3 实跑 py/tide_poc.py 的 render/canonical/canon_free（2026-10-24）。

    #[test]
    fn canonical_basics() {
        // Python: canonical("∀ x . x = x") → ("alpha_normalized", "∀ q0 . q0 = q0")
        assert_eq!(
            canonical("∀ x . x = x"),
            (Tier::AlphaNormalized, Some("∀ q0 . q0 = q0".into()))
        );
        // α-等价：换约束名同规范形
        assert_eq!(
            canonical("∀ y . y = y"),
            (Tier::AlphaNormalized, Some("∀ q0 . q0 = q0".into()))
        );
        // 自由变量保名
        assert_eq!(
            canonical("canon(x) ≠ canon(y)"),
            (Tier::AlphaNormalized, Some("canon(x) ≠ canon(y)".into()))
        );
        // 越界例退人
        assert_eq!(canonical("A ⊕ B"), (Tier::Unsupported, None));
    }

    #[test]
    fn quant_binds_share_counter_with_dom() {
        // 多绑定＋域注解：号池逐绑定交错推进（q0、q1 各归一绑定，域用外层环境）
        // Python: canonical("∀ x ∈ S, y . f(x, y) = S") →
        //   "∀ q0 ∈ S, q1 . f(q0, q1) = S"
        assert_eq!(
            canonical("∀ x ∈ S, y . f(x, y) = S"),
            (Tier::AlphaNormalized, Some("∀ q0 ∈ S, q1 . f(q0, q1) = S".into()))
        );
        // 嵌套量词：外层先拿号
        // Python: canonical("∃ e . ∀ x . mark(e, x)") → "∃ q0 . ∀ q1 . mark(q0, q1)"
        assert_eq!(
            canonical("∃ e . ∀ x . mark(e, x)"),
            (Tier::AlphaNormalized, Some("∃ q0 . ∀ q1 . mark(q0, q1)".into()))
        );
    }

    #[test]
    fn sum_binder_v2() {
        // v2 语法（裁定 intent-dock-1 丙项）：Σ 走量词同构绑定，α 归一同法。
        // Python: canonical("(Σ x ∈ D . P(x)) = 3/4") →
        //   "(Σ q0 ∈ D . P(q0)) = (3 / 4)"——与 py/tide_poc.py 实跑逐字节同。
        assert_eq!(
            canonical("(Σ x ∈ D . P(x)) = 3/4"),
            (Tier::AlphaNormalized, Some("(Σ q0 ∈ D . P(q0)) = (3 / 4)".into()))
        );
        // α-等价：换约束名同规范形；嵌套 Σ 号池外层先拿
        assert_eq!(
            canonical("Σ y ∈ D . P(y)"),
            canonical("Σ x ∈ D . P(x)")
        );
        assert_eq!(
            canonical("Σ x ∈ D . Σ y ∈ E . f(x, y)"),
            (Tier::AlphaNormalized, Some("Σ q0 ∈ D . Σ q1 ∈ E . f(q0, q1)".into()))
        );
    }

    #[test]
    fn parens_and_compound() {
        // 嵌套复合子项套括号；atom（id/call/num）不套
        // Python: canonical("(a ∧ b) ∨ c") → "(a ∧ b) ∨ c"（bin 子项套括号）
        assert_eq!(
            canonical("(a ∧ b) ∨ c"),
            (Tier::AlphaNormalized, Some("(a ∧ b) ∨ c".into()))
        );
        // Python: canonical("¬(a ∧ b)") → "¬(a ∧ b)"
        assert_eq!(
            canonical("¬(a ∧ b)"),
            (Tier::AlphaNormalized, Some("¬(a ∧ b)".into()))
        );
        // Python: canonical("¬a") → "¬a"（id 子项不套）
        assert_eq!(canonical("¬a"), (Tier::AlphaNormalized, Some("¬a".into())));
        // 元组渲染自带括号；类型注解带 " : "
        assert_eq!(
            canonical("(a, b) = (c, d)"),
            (Tier::AlphaNormalized, Some("(a, b) = (c, d)".into()))
        );
        assert_eq!(
            canonical("a : b"),
            (Tier::AlphaNormalized, Some("a : b".into()))
        );
    }

    #[test]
    fn canon_free_renames_free_in_order() {
        // Python: canon_free("∀ x . hash(u) ≠ hash(v)") →
        //   ("alpha_normalized", "∀ q0 . hash(qfv0) ≠ hash(qfv1)")
        assert_eq!(
            canon_free("∀ x . hash(u) ≠ hash(v)"),
            (
                Tier::AlphaNormalized,
                Some("∀ q0 . hash(qfv0) ≠ hash(qfv1)".into())
            )
        );
        // 换自由变量名等价（第二规范形判重的理由）
        assert_eq!(
            canon_free("∀ y . hash(a) ≠ hash(b)"),
            (
                Tier::AlphaNormalized,
                Some("∀ q0 . hash(qfv0) ≠ hash(qfv1)".into())
            )
        );
        // 真不同语义不误伤
        assert_ne!(
            canon_free("∀ z . hash(c) < hash(d)"),
            canon_free("∀ z . hash(c) ≠ hash(d)")
        );
    }

    #[test]
    fn canon_free_placeholder_avoidance() {
        // 式内已有 qfv0（既存名字）：占位名续撇号避让
        // Python: canon_free("qfv0 = w") → ("alpha_normalized", "qfv0' = qfv1")
        // ——qfv0 是自由变量（首现），但它已在 used 集里（避让），w 拿 qfv0'？
        // 实跑口径：order=[qfv0, w]；i=0 时 ph="qfv0" 撞 used → "qfv0'"；
        // i=1 时 ph="qfv1" 不撞 → w→qfv1。渲染＝"qfv0' = qfv1"。
        assert_eq!(
            canon_free("qfv0 = w"),
            (Tier::AlphaNormalized, Some("qfv0' = qfv1".into()))
        );
    }

    #[test]
    fn counter_interleave_and_shadowing() {
        // Python 实跑（2026-10-24）五条边角：域注解引用外层绑定（外层 env 渲染）、
        // 同名遮蔽（内层压前先查）、域内 call 混合、type 右侧复合套括号、量词作子项
        for (src, want) in [
            ("∀ x . ∀ y ∈ f(x) . y = x", "∀ q0 . ∀ q1 ∈ f(q0) . q1 = q0"),
            ("∀ x . ∀ x . x = x", "∀ q0 . ∀ q1 . q1 = q1"),
            ("∃ a, b . ∀ c ∈ g(a, b) . c = a ∧ b",
             "∃ q0, q1 . ∀ q2 ∈ g(q0, q1) . (q2 = q0) ∧ q1"),
            ("f(x) : T = 1.5", "f(x) : (T = 1.5)"),
            ("(∀ x . x) ∧ y", "(∀ q0 . q0) ∧ y"),
        ] {
            assert_eq!(canonical(src).1.as_deref(), Some(want), "canon {src:?}");
        }
        for (src, want) in [
            ("∀ x . ∀ y ∈ f(x) . y = x", "∀ q0 . ∀ q1 ∈ f(q0) . q1 = q0"),
            ("f(x) : T = 1.5", "f(qfv0) : (qfv1 = 1.5)"),
            ("(∀ x . x) ∧ y", "(∀ q0 . q0) ∧ qfv0"),
        ] {
            assert_eq!(canon_free(src).1.as_deref(), Some(want), "canon_free {src:?}");
        }
    }

    #[test]
    fn alpha_rename_invariance_on_corpus_shapes() {
        // AX-ALPHA 性质面的内核自测：约束变量换名不改第一规范形
        // （换名映射避让式内全部名字——prop_tests 的避撞口径）
        for (src, renamed) in [
            ("∀ x . x = x", "∀ w . w = w"),
            ("∀ x ∈ S, y . f(x, y) = S", "∀ w ∈ S, v . f(w, v) = S"),
            ("∃ e . ∀ x . mark(e, x)", "∃ w . ∀ v . mark(w, v)"),
        ] {
            let a = canonical(src);
            let b = canonical(renamed);
            assert_eq!(a, b, "换名不变性破：{src} vs {renamed}");
        }
    }
}

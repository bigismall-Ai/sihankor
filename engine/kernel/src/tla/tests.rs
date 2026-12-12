//! `tla` 模块自测：词法／语法／求值／探索器／失败关闭，外加一条**仓本位真棋规**
//! 的两臂对表（锚 TLC 金标读数，见 `records/formal-runs/tlc-b51/run-manifest.md`）。

use std::collections::BTreeMap;

use super::eval::{eval, Env, Val};
use super::parse::parse_module;
use super::{check, Options};

// ---------- 词法 ----------

#[test]
fn lex_operators_and_comments() {
    let toks = super::lex::lex(
        "---- MODULE T ----\n(* 块注 (* 嵌套 *) 仍 *) A == x /\\ y \\/ z' => q\n\\* 行注\n====\n",
    )
    .expect("应能分词");
    let kinds: Vec<String> = toks.iter().map(|t| t.tk.show()).collect();
    // 分隔线（Sep）已产出，交给上层滤掉；这里确认注释内的 `/\` 没被当记号
    assert!(kinds.iter().any(|k| k.contains("MODULE")));
    assert!(kinds.iter().any(|k| k.contains("SlashAnd")));
    assert!(kinds.iter().any(|k| k.contains("SlashOr")));
    assert!(kinds.iter().any(|k| k.contains("Prime")));
    assert!(!kinds.iter().any(|k| k.contains("嵌套")));
}

#[test]
fn lex_rejects_out_of_subset_chars() {
    assert!(super::lex::lex("A & B").is_err());
    assert!(super::lex::lex("A | B").is_err());
    assert!(super::lex::lex("A : B").is_err());
    assert!(super::lex::lex("(* 未闭合 ").is_err());
    assert!(super::lex::lex("A / B").is_err()); // 除法未收编
}

#[test]
fn lex_strings_ints_and_backslash_words() {
    let toks = super::lex::lex("x = \"LIV-05\" /\\ y = 42 /\\ z \\in Nat").expect("应能分词");
    let shows: Vec<String> = toks.iter().map(|t| t.tk.show()).collect();
    assert!(shows.iter().any(|s| s == "字符串 \"LIV-05\""));
    assert!(shows.iter().any(|s| s == "整数 42"));
    assert!(shows.iter().any(|s| s.contains("In")));
}

// ---------- 语法 ----------

const MINI: &str = "\
---- MODULE Mini ----
EXTENDS Naturals

CONSTANTS Limit

VARIABLES n, seen

vars == <<n, seen>>

Init ==
    /\\ n = 0
    /\\ seen = FALSE

Step ==
    /\\ n < Limit
    /\\ IF n + 1 >= Limit
          THEN /\\ n' = Limit
               /\\ seen' = TRUE
          ELSE /\\ n' = n + 1
               /\\ seen' = seen

Next == Step
Spec == Init /\\ [][Next]_vars
====
";

#[test]
fn parse_module_structure() {
    let m = parse_module(MINI).expect("应能解析");
    assert_eq!(m.name, "Mini");
    assert_eq!(m.extends, vec!["Naturals".to_string()]);
    assert_eq!(m.constants, vec!["Limit".to_string()]);
    assert_eq!(m.variables, vec!["n".to_string(), "seen".to_string()]);
    assert!(m.def("Init").is_some());
    assert!(m.def("vars").is_some());
    assert!(m.def("Spec").is_some());
}

#[test]
fn parse_prime_if_and_tuple() {
    let m = parse_module(MINI).expect("应能解析");
    let vars = m.def("vars").expect("vars");
    assert!(matches!(vars, super::parse::Expr::Tuple(items) if items.len() == 2));
    let step = m.def("Step").expect("Step");
    // Step 是合取，右支是 IF
    assert!(matches!(step, super::parse::Expr::And(_, _)));
}

// ---------- 求值 ----------

const EVALM: &str = "\
---- MODULE E ----
EXTENDS Naturals
CONSTANTS K
VARIABLES x
A == x + 2 * K
B == x \\in Nat
C == x \\in BOOLEAN
D == IF x > 1 THEN \"big\" ELSE \"small\"
E == (x >= 1) => (x /= 0)
F == {1, 2, x}
G == <<x, K>>
====
";

fn eval_def(name: &str, consts: &BTreeMap<String, Val>, vars: &BTreeMap<String, Val>) -> Val {
    let m = parse_module(EVALM).expect("应能解析");
    let e = m.def(name).expect("应有该定义");
    let env = Env { consts, vars, defs: &m.defs };
    eval(e, &env).expect("应能求值")
}

#[test]
fn eval_arith_cmp_if_membership() {
    let mut consts = BTreeMap::new();
    consts.insert("K".to_string(), Val::Int(3));
    let mut vars = BTreeMap::new();
    vars.insert("x".to_string(), Val::Int(2));

    assert_eq!(eval_def("A", &consts, &vars), Val::Int(8)); // 2 + 2*3
    assert_eq!(eval_def("B", &consts, &vars), Val::Bool(true)); // 2 ∈ Nat
    assert_eq!(eval_def("C", &consts, &vars), Val::Bool(false)); // 2 ∉ BOOLEAN
    assert_eq!(eval_def("D", &consts, &vars), Val::Str("big".to_string()));
    assert_eq!(eval_def("E", &consts, &vars), Val::Bool(true)); // 2>=1 → 2/=0
    assert_eq!(
        eval_def("F", &consts, &vars),
        Val::Set(vec![Val::Int(1), Val::Int(2), Val::Int(2)])
    );
    assert_eq!(
        eval_def("G", &consts, &vars),
        Val::Tuple(vec![Val::Int(2), Val::Int(3)])
    );
}

#[test]
fn eval_negative_nat_and_unknown_ident() {
    let consts: BTreeMap<String, Val> = BTreeMap::new();
    let mut vars = BTreeMap::new();
    vars.insert("x".to_string(), Val::Int(-1));
    assert_eq!(eval_def("B", &consts, &vars), Val::Bool(false)); // -1 ∉ Nat
    let m = parse_module("---- MODULE U ----\nA == nope\n====\n").expect("应能解析");
    let e = m.def("A").expect("A");
    let env = Env {
        consts: &consts,
        vars: &vars,
        defs: &m.defs,
    };
    assert!(eval(e, &env).is_err());
}

// ---------- 探索器 ----------

#[test]
fn explore_reports_counterexample_with_trace() {
    let spec = "\
---- MODULE Boom ----
VARIABLES n
vars == <<n>>
Init == n = 0
Next == n' = n + 1
Spec == Init /\\ [][Next]_vars
NeverThree == [] (n /= 3)
====
";
    let cfg = "\
SPECIFICATION Spec
INVARIANTS
    NeverThree
";
    let r = check(spec, cfg, &Options::default()).expect("应跑完并报反例");
    assert_eq!(r.violated, vec!["NeverThree".to_string()]);
    assert_eq!((r.states_generated, r.distinct, r.left_on_queue), (4, 4, 0));
    assert_eq!(r.trace.len(), 4);
    assert_eq!(r.trace[0].action, "Init");
    assert_eq!(r.trace[3].state.get("n"), Some(&Val::Int(3)));
}

#[test]
fn explore_safe_model_exhausts_without_counterexample() {
    let spec = "\
---- MODULE Safe ----
EXTENDS Naturals
CONSTANTS Limit
VARIABLES n
vars == <<n>>
Init == n = 0
Step == /\\ n < Limit
        /\\ n' = n + 1
Next == Step
Spec == Init /\\ [][Next]_vars
NonNeg == [] (n >= 0)
====
";
    let cfg = "\
SPECIFICATION Spec
CONSTANTS
    Limit = 3
INVARIANTS
    NonNeg
";
    let r = check(spec, cfg, &Options::default()).expect("应跑完");
    assert!(r.violated.is_empty());
    assert_eq!((r.states_generated, r.distinct, r.left_on_queue), (4, 4, 0));
    assert_eq!(r.depth, 4);
}

#[test]
fn deadlock_switch_reports_terminal_state() {
    let spec = "\
---- MODULE D ----
VARIABLES n
vars == <<n>>
Init == n = 0
Next == n' = n + 1
Spec == Init /\\ [][Next]_vars
Ok == TRUE
====
";
    let cfg = "\
SPECIFICATION Spec
INVARIANTS
    Ok
";
    // 缺省不报死锁；开开关则报（这里用上限兜住无穷增长）
    let mut opts = Options::default();
    opts.max_states = Some(3);
    let r = check(spec, cfg, &opts).expect("应跑完");
    assert!(r.bound_hit);
    assert!(r.deadlock_trace.is_none());

    let term = "\
---- MODULE T2 ----
VARIABLES n
vars == <<n>>
Init == n = 0
Next == n < 1 /\\ n' = n + 1
Spec == Init /\\ [][Next]_vars
Ok == TRUE
====
";
    let mut opts2 = Options::default();
    opts2.check_deadlock = true;
    let r = check(term, cfg, &opts2).expect("应跑完");
    assert!(r.deadlock_trace.is_some());
}

// ---------- 有环／无界（带环状态图必须终止） ----------

const CYCLIC: &str = "\
---- MODULE Cyc ----
EXTENDS Naturals
CONSTANTS Cap
VARIABLES n
vars == <<n>>
Init == n = 0
Step == /\\ n < Cap
        /\\ n' = n + 1
Stay == n' = n
Next == Step \\/ Stay
Spec == Init /\\ [][Next]_vars
Ok == TRUE
NeverTwo == [] (n /= 2)
====
";

#[test]
fn cyclic_graph_terminates_with_correct_distinct() {
    // 计数器 Cap=2 ＋自环 Stay：ZCode 亲核过的探针，旧引擎在此永不终止
    let cfg = "SPECIFICATION Spec\nCONSTANTS\n    Cap = 2\nINVARIANTS\n    Ok\n";
    let r = check(CYCLIC, cfg, &Options::default()).expect("带环模型应终止");
    assert!(r.violated.is_empty());
    assert!(!r.bound_hit);
    assert!(r.deadlock_trace.is_none());
    assert_eq!((r.states_generated, r.distinct, r.left_on_queue), (6, 3, 0));
    assert_eq!(r.distinct, 3); // n ∈ {0, 1, 2}
    assert_eq!(r.states_generated, 6); // 初始 1 ＋ 每个唯一状态各 2 个后继
    assert_eq!(r.depth, 3);
}

#[test]
fn cyclic_violation_reports_shortest_trace() {
    // 有环且违例：最短反例不得绕自环（Init → Step → Step）
    let cfg = "SPECIFICATION Spec\nCONSTANTS\n    Cap = 2\nINVARIANTS\n    NeverTwo\n";
    let r = check(CYCLIC, cfg, &Options::default()).expect("应报出反例");
    assert_eq!(r.violated, vec!["NeverTwo".to_string()]);
    assert_eq!((r.states_generated, r.distinct), (4, 3));
    assert_eq!(r.trace.len(), 3);
    assert_eq!(r.trace[0].action, "Init");
    assert_eq!(r.trace[1].action, "Step");
    assert_eq!(r.trace[2].action, "Step");
    assert_eq!(r.trace[1].state.get("n"), Some(&Val::Int(1)));
    assert_eq!(r.trace[2].state.get("n"), Some(&Val::Int(2)));
}

#[test]
fn unbounded_model_hits_bound_instead_of_hanging() {
    // 无界计数器（无 Cap）：小 --max-states 下撞界，bound_hit＝true，不得挂死
    let spec = "\
---- MODULE Unb ----
VARIABLES n
vars == <<n>>
Init == n = 0
Next == n' = n + 1
Spec == Init /\\ [][Next]_vars
Ok == TRUE
====
";
    let cfg = "SPECIFICATION Spec\nINVARIANTS\n    Ok\n";
    let mut opts = Options::default();
    opts.max_states = Some(20);
    let r = check(spec, cfg, &opts).expect("撞界应正常返回");
    assert!(r.bound_hit);
    assert!(r.violated.is_empty());
    assert_eq!(r.distinct, 20);
    assert_eq!(r.states_generated, 20);
}

#[test]
fn self_loop_only_state_is_not_deadlock() {
    // 后继只有自己的状态：不是死锁（该状态有后继，只是已见）
    let spec = "\
---- MODULE SelfLoop ----
VARIABLES n
vars == <<n>>
Init == n = 0
Next == n' = n
Spec == Init /\\ [][Next]_vars
Ok == TRUE
====
";
    let cfg = "SPECIFICATION Spec\nINVARIANTS\n    Ok\n";
    let mut opts = Options::default();
    opts.check_deadlock = true;
    let r = check(spec, cfg, &opts).expect("应跑完并终止");
    assert!(!r.bound_hit);
    assert!(r.deadlock_trace.is_none(), "只有自环后继不算死锁");
    assert_eq!((r.states_generated, r.distinct, r.left_on_queue), (2, 1, 0));
}

// ---------- 失败关闭 ----------

#[test]
fn fail_closed_on_unsupported_syntax() {
    // LET
    let e = parse_module("---- MODULE T ----\nA == LET y == 1 IN y\n====\n").unwrap_err();
    assert!(e.to_string().contains("未支持"), "{e}");
    // 量词
    let e = parse_module("---- MODULE T ----\nA == \\A x \\in S : x = x\n====\n").unwrap_err();
    assert!(e.to_string().contains("未支持"), "{e}");
    // 时序 <>
    let e = parse_module("---- MODULE T ----\nA == <> (x = 1)\n====\n").unwrap_err();
    assert!(e.to_string().contains("时序"), "{e}");
    // 函数定义（f(x) 只解析不求值）
    let m = parse_module("---- MODULE T ----\nA == f(1)\n====\n").expect("应能解析");
    let consts: BTreeMap<String, Val> = BTreeMap::new();
    let vars: BTreeMap<String, Val> = BTreeMap::new();
    let env = Env { consts: &consts, vars: &vars, defs: &m.defs };
    let e = eval(m.def("A").unwrap(), &env).unwrap_err();
    assert!(e.to_string().contains("未支持"), "{e}");
}

#[test]
fn fail_closed_on_action_not_assigning_all_vars() {
    let spec = "\
---- MODULE Half ----
VARIABLES n, m
vars == <<n, m>>
Init == /\\ n = 0
        /\\ m = 0
Next == n' = n + 1
Spec == Init /\\ [][Next]_vars
Ok == TRUE
====
";
    let cfg = "SPECIFICATION Spec\nINVARIANTS\n    Ok\n";
    let e = check(spec, cfg, &Options::default()).unwrap_err();
    assert!(e.to_string().contains("未给变量 m 赋值"), "{e}");
}

#[test]
fn fail_closed_on_unknown_cfg_directive() {
    let spec = "---- MODULE T ----\nVARIABLES n\nvars == <<n>>\nInit == n = 0\nNext == n' = n\nSpec == Init /\\ [][Next]_vars\n====\n";
    let cfg = "SPECIFICATION Spec\nSYMMETRY Sym\n";
    assert!(super::cfg::parse_cfg(cfg).is_err());
    let e = check(spec, cfg, &Options::default()).unwrap_err();
    assert!(e.to_string().contains("未支持"), "{e}");
}

// ---------- 仓本位真棋规：两臂对表 TLC 金标 ----------

#[test]
fn closure_gate_arms_match_tlc_golden() {
    let spec = include_str!("../../../../core/formal/closure-gate.tla");
    let prefix = include_str!("../../../../core/formal/closure-gate-prefix.cfg");
    let postfix = include_str!("../../../../core/formal/closure-gate-postfix.cfg");

    // 有牙臂：Safety 被违反，3/3/0，反例 Init → ModelRound(clock=3) → ModelRound(clock=6)
    let r = check(spec, prefix, &Options::default()).expect("有牙臂应跑完并报反例");
    assert_eq!(r.violated, vec!["Safety".to_string()]);
    assert_eq!((r.states_generated, r.distinct, r.left_on_queue), (3, 3, 0));
    assert_eq!(r.trace.len(), 3);
    assert_eq!(r.trace[0].action, "Init");
    assert_eq!(r.trace[1].action, "ModelRound");
    assert_eq!(r.trace[2].action, "ModelRound");
    assert_eq!(r.trace[1].state.get("clock"), Some(&Val::Int(3)));
    assert_eq!(r.trace[2].state.get("clock"), Some(&Val::Int(6)));
    assert_eq!(r.trace[2].state.get("turn"), Some(&Val::Int(2)));
    assert_eq!(
        r.trace[2].state.get("terminal"),
        Some(&Val::Str("none".to_string()))
    );
    assert_eq!(r.trace[2].state.get("submitted"), Some(&Val::Bool(false)));

    // 保险臂：界内全穷尽，3/3/0，无反例
    let r = check(spec, postfix, &Options::default()).expect("保险臂应跑完");
    assert!(r.violated.is_empty());
    assert_eq!((r.states_generated, r.distinct, r.left_on_queue), (3, 3, 0));
}

//! 显式状态广度优先探索（`tla/explore.rs`）——穷举＋逐状态查不变式＋反例回溯。
//!
//! 口径（与 TLC 逐项对表时要对得上的几处）：
//!
//! - **状态**＝变量到值的映射（全变量必给值；动作漏给变量即报错，不按「任意值」展开）。
//! - **初始状态**：`Init` 里的 `v = 常量式` 合取给候选态，再用完整 `Init` 谓词复核
//!   （只支持常量初始化——右侧引用变量即报错）。
//! - **后继**：`Next` 的每个顶层析取是一个动作；动作里的 `/\` 合取按守卫＋赋值拆，
//!   `IF` 按条件选臂（两臂都进拆分，不是忽略 ELSE），`UNCHANGED` 取旧值，
//!   带撇号的 `v' = e` 取新值。同一变量被赋两个不同值＝该候选不可满足（丢弃）。
//! - **去重**：规范化序列化串进哈希表；**指纹只用于去重，不作身份**。
//! - **入队只认首次发现**：`seen.insert(key)` 为真（该状态第一次出现）才入队展开；
//!   已见状态只计 `states_generated`／不重入队。这是终止的根据——可达图有环（自环
//!   或长环）时也只展开每个唯一状态一次。`states_generated` 仍数**每个生成的后继**
//!   （与 TLC 口径一致），`distinct` 数唯一状态，`left_on_queue` 照旧。
//! - **不变式**：每个首次发现的状态逐条求值（含初始状态）；发现假即停，回溯完整
//!   步骤序列（每步标动作名与全部变量赋值）。BFS 首次发现即最短，故反例序列是
//!   **最短**的。
//! - **死锁**：＝该状态**没有任何后继**（只有自环／见到的后继不算死锁）。缺省不报
//!   （本模型终态无后继是有意设计）；`--check-deadlock` 打开才当反例。
//! - **状态上限**：缺省 1,000,000 个 distinct 状态（`--max-states N` 可覆盖）；撞顶
//!   即 `bound_hit＝true`——**界内未穷尽，不是「无反例」**（命令面退出码 13）。

use std::collections::{BTreeMap, HashSet, VecDeque};

use super::cfg::Config;
use super::eval::{eval, has_prime, mentions_var, Env, Val};
use super::parse::{CmpOp, Expr, Module};
use super::TlaError;

/// 缺省状态上限：1,000,000 个 distinct 状态（防无界模型挂死；`--max-states` 可覆盖）。
pub const DEFAULT_MAX_STATES: usize = 1_000_000;

/// 探索开关。
#[derive(Debug, Clone)]
pub struct Options {
    /// 把「无后继状态」当死锁反例报（缺省关：本模型终态无后继是有意设计）。
    pub check_deadlock: bool,
    /// 状态数上限（distinct 到顶即停，`bound_hit＝true`；不是错误，是「界内未穷尽」）。
    pub max_states: Option<usize>,
}

impl Default for Options {
    fn default() -> Self {
        Options {
            check_deadlock: false,
            max_states: Some(DEFAULT_MAX_STATES),
        }
    }
}

/// 反例序列的一步：动作名＋该步落到的状态。
#[derive(Debug, Clone)]
pub struct Step {
    pub action: String,
    pub state: BTreeMap<String, Val>,
}

/// 探索读数。
#[derive(Debug, Clone)]
pub struct Report {
    /// 变量声明次序（报告按此序列化状态）。
    pub vars: Vec<String>,
    /// 生成过多少状态（含重复，含初始状态）——TLC 的 "states generated"。
    pub states_generated: usize,
    /// 去重后多少个——TLC 的 "distinct states found"。
    pub distinct: usize,
    /// 停下时队列里还剩多少——TLC 的 "states left on queue"。
    pub left_on_queue: usize,
    /// 反例/最长沙盘深度（状态数）——TLC 的 "depth of the complete state graph search"。
    pub depth: usize,
    /// 被违反的不变式名（空＝无）。
    pub violated: Vec<String>,
    /// 反例步骤序列（无违例则空）。
    pub trace: Vec<Step>,
    /// 死锁反例（仅 `--check-deadlock` 打开且命中时非空）。
    pub deadlock_trace: Option<Vec<Step>>,
    /// 状态数上限是否触顶。
    pub bound_hit: bool,
}

/// 跑一遍：初始状态 → 广度优先 → 逐状态查不变式。
pub fn run(
    module: &Module,
    cfg: &Config,
    init_name: &str,
    next_name: &str,
    opts: &Options,
) -> Result<Report, TlaError> {
    let vars = &module.variables;
    let defs = &module.defs;
    let consts = &cfg.consts;

    let init_def = module
        .def(init_name)
        .ok_or_else(|| TlaError::plain(format!("缺定义 {init_name}")))?;
    let next_def = module
        .def(next_name)
        .ok_or_else(|| TlaError::plain(format!("缺定义 {next_name}")))?;

    let mut invs: Vec<(String, Expr)> = Vec::new();
    for n in &cfg.invariants {
        let e = module
            .def(n)
            .ok_or_else(|| TlaError::plain(format!("cfg 的 INVARIANTS 点名 {n}，但模块里没有这个定义")))?;
        invs.push((n.clone(), strip_box(e)));
    }

    let inits = init_states(init_def, vars, consts, defs)?;

    let mut queue: VecDeque<(BTreeMap<String, Val>, Vec<Step>)> = VecDeque::new();
    let mut seen: HashSet<String> = HashSet::new();
    let mut r = Report {
        vars: vars.clone(),
        states_generated: 0,
        distinct: 0,
        left_on_queue: 0,
        depth: 0,
        violated: Vec::new(),
        trace: Vec::new(),
        deadlock_trace: None,
        bound_hit: false,
    };

    for st in inits {
        r.states_generated += 1;
        let key = key_of(vars, &st);
        if !seen.insert(key) {
            continue; // 重复初始状态：只计生成数，不再查不变式也不入队
        }
        r.distinct += 1;
        let tr = vec![Step {
            action: "Init".to_string(),
            state: st.clone(),
        }];
        r.depth = r.depth.max(tr.len());
        if let Some(name) = check_invs(&invs, vars, consts, defs, &st)? {
            r.violated = vec![name];
            r.trace = tr;
            return Ok(r);
        }
        queue.push_back((st, tr));
    }

    // 广度优先：每个唯一状态只展开一次（首次发现才入队）——有环（自环或长环）的
    // 状态图因此必然终止；反例序列因首次发现即最短而最短。
    'bfs: while let Some((st, tr)) = queue.pop_front() {
        let succs = successors(next_def, module, consts, defs, &st)?;
        // 死锁＝该状态没有任何后继（只有自环／已见后继都不算）
        if succs.is_empty() && opts.check_deadlock {
            r.deadlock_trace = Some(tr.clone());
            break 'bfs;
        }
        for (name, nst) in succs {
            r.states_generated += 1;
            let key = key_of(vars, &nst);
            if !seen.insert(key) {
                continue; // 已见状态：只计生成数，不重入队（否则环上无限膨胀）
            }
            r.distinct += 1;
            let mut ntr = tr.clone();
            ntr.push(Step {
                action: name,
                state: nst.clone(),
            });
            r.depth = r.depth.max(ntr.len());
            if let Some(vname) = check_invs(&invs, vars, consts, defs, &nst)? {
                r.violated = vec![vname];
                r.trace = ntr;
                break 'bfs;
            }
            if let Some(limit) = opts.max_states {
                if r.distinct >= limit {
                    r.bound_hit = true;
                    break 'bfs;
                }
            }
            queue.push_back((nst, ntr));
        }
    }

    r.left_on_queue = queue.len();
    Ok(r)
}

/// 不变式位置的 `[]` 包裹剥掉：只沿顶层与合取链剥（`[]P` 对 Spec 全部行为成立 ⇔
/// `P` 对全部可达状态成立）。剥不掉的（藏在 `\/`／`=>` 里的 `[]`、`[A]_v`）留给
/// 求值器报错——不当它恒真。
pub fn strip_box(e: &Expr) -> Expr {
    match e {
        Expr::Box(x) => strip_box(x),
        Expr::And(l, r) => Expr::And(Box::new(strip_box(l)), Box::new(strip_box(r))),
        other => other.clone(),
    }
}

fn check_invs(
    invs: &[(String, Expr)],
    vars: &[String],
    consts: &BTreeMap<String, Val>,
    defs: &[(String, Expr)],
    st: &BTreeMap<String, Val>,
) -> Result<Option<String>, TlaError> {
    let _ = vars;
    let env = Env { consts, vars: st, defs };
    for (name, e) in invs {
        match eval(e, &env)? {
            Val::Bool(true) => {}
            Val::Bool(false) => return Ok(Some(name.clone())),
            other => {
                return Err(TlaError::plain(format!(
                    "不变式 {name} 求值不是布尔（是{}）",
                    other.kind()
                )))
            }
        }
    }
    Ok(None)
}

/// 状态去重键（变量声明次序上的规范化串）。
fn key_of(vars: &[String], st: &BTreeMap<String, Val>) -> String {
    let mut s = String::new();
    for v in vars {
        s.push_str(v);
        s.push('=');
        match st.get(v) {
            Some(x) => s.push_str(&x.canon()),
            None => s.push_str("<?>"),
        }
        s.push(';');
    }
    s
}

/// 初始状态：`v = 常量式` 合取给候选，完整 `Init` 谓词复核。
pub fn init_states(
    init: &Expr,
    vars: &[String],
    consts: &BTreeMap<String, Val>,
    defs: &[(String, Expr)],
) -> Result<Vec<BTreeMap<String, Val>>, TlaError> {
    let mut assigned: BTreeMap<String, Val> = BTreeMap::new();
    collect_init(init, vars, consts, defs, &mut assigned)?;
    for v in vars {
        if !assigned.contains_key(v) {
            return Err(TlaError::plain(format!(
                "Init 未给变量 {v} 定值（本引擎只支持常量初始化，不按「任意值」展开）"
            )));
        }
    }
    let env = Env { consts, vars: &assigned, defs };
    match eval(init, &env)? {
        Val::Bool(true) => Ok(vec![assigned]),
        Val::Bool(false) => Err(TlaError::plain("Init 在 cfg 给定常量下无解")),
        other => Err(TlaError::plain(format!(
            "Init 求值不是布尔（是{}）",
            other.kind()
        ))),
    }
}

fn collect_init(
    e: &Expr,
    vars: &[String],
    consts: &BTreeMap<String, Val>,
    defs: &[(String, Expr)],
    out: &mut BTreeMap<String, Val>,
) -> Result<(), TlaError> {
    match e {
        Expr::And(l, r) => {
            collect_init(l, vars, consts, defs, out)?;
            collect_init(r, vars, consts, defs, out)?;
            Ok(())
        }
        Expr::Cmp(CmpOp::Eq, l, r) => {
            let (name, rhs) = match (&**l, &**r) {
                (Expr::Id(n), rhs) if vars.contains(n) => (n.clone(), rhs),
                (lhs, Expr::Id(n)) if vars.contains(n) => (n.clone(), lhs),
                // 不是「变量 = …」的等式：留给整谓词复核，这里不猜
                _ => return Ok(()),
            };
            if mentions_var(rhs, vars) {
                return Err(TlaError::plain(format!(
                    "Init 的 {name} 右侧引用了变量（本引擎只支持常量初始化）"
                )));
            }
            let empty: BTreeMap<String, Val> = BTreeMap::new();
            let env = Env { consts, vars: &empty, defs };
            let v = eval(rhs, &env)?;
            if let Some(old) = out.get(&name) {
                if old != &v {
                    return Err(TlaError::plain(format!("Init 给 {name} 定了两个不同的值")));
                }
            } else {
                out.insert(name, v);
            }
            Ok(())
        }
        Expr::Or(_, _) => Err(TlaError::plain(
            "Init 里出现析取 `\\/`（本引擎只支持合取式常量初始化）",
        )),
        _ => Ok(()),
    }
}

/// 后继：`Next` 的每个顶层析取各算一遍。
fn successors(
    next: &Expr,
    module: &Module,
    consts: &BTreeMap<String, Val>,
    defs: &[(String, Expr)],
    st: &BTreeMap<String, Val>,
) -> Result<Vec<(String, BTreeMap<String, Val>)>, TlaError> {
    let env = Env { consts, vars: st, defs };
    let mut out = Vec::new();
    for (name, body) in disjuncts(next, defs) {
        for assigns in action(&body, &env, &module.variables)? {
            let mut nst: BTreeMap<String, Val> = BTreeMap::new();
            for v in &module.variables {
                match assigns.get(v) {
                    Some(x) => {
                        nst.insert(v.clone(), x.clone());
                    }
                    None => {
                        return Err(TlaError::plain(format!(
                            "动作 {name} 未给变量 {v} 赋值（TLA 语义下为任意值，本引擎失败关闭）"
                        )))
                    }
                }
            }
            out.push((name.clone(), nst));
        }
    }
    Ok(out)
}

/// 顶层析取拆表：`Or` 递归拆；裸 `Id` 展开到定义体但名字留定义名。
fn disjuncts(e: &Expr, defs: &[(String, Expr)]) -> Vec<(String, Expr)> {
    match e {
        Expr::Or(l, r) => {
            let mut v = disjuncts(l, defs);
            v.extend(disjuncts(r, defs));
            v
        }
        Expr::Id(n) => match defs.iter().find(|(k, _)| k == n).map(|(_, b)| b) {
            Some(body) => vec![(n.clone(), resolve_chain(body, defs, 0))],
            None => vec![(n.clone(), e.clone())],
        },
        _ => vec![("Next".to_string(), e.clone())],
    }
}

fn resolve_chain(e: &Expr, defs: &[(String, Expr)], depth: usize) -> Expr {
    if depth > 16 {
        return e.clone();
    }
    if let Expr::Id(n) = e {
        if let Some(b) = defs.iter().find(|(k, _)| k == n).map(|(_, b)| b) {
            return resolve_chain(b, defs, depth + 1);
        }
    }
    e.clone()
}

/// 一个动作的候选赋值表（空＝该动作在本状态不可满足）。
fn action(
    e: &Expr,
    env: &Env<'_>,
    vars: &[String],
) -> Result<Vec<BTreeMap<String, Val>>, TlaError> {
    match e {
        Expr::And(l, r) => {
            let a = action(l, env, vars)?;
            if a.is_empty() {
                return Ok(a);
            }
            let b = action(r, env, vars)?;
            let mut out = Vec::new();
            for x in &a {
                for y in &b {
                    if let Some(m) = merge(x, y) {
                        out.push(m);
                    }
                }
            }
            Ok(out)
        }
        Expr::Or(l, r) => {
            let mut v = action(l, env, vars)?;
            v.extend(action(r, env, vars)?);
            Ok(v)
        }
        Expr::If(c, t, f) => {
            // 两臂都进拆分，按条件选臂（不是忽略 ELSE）
            let cv = eval(c, env)?;
            let b = match cv {
                Val::Bool(b) => b,
                other => {
                    return Err(TlaError::plain(format!(
                        "动作里 IF 的条件求值不是布尔（是{}）",
                        other.kind()
                    )))
                }
            };
            if b {
                action(t, env, vars)
            } else {
                action(f, env, vars)
            }
        }
        Expr::Unchanged(inner) => {
            let mut m: BTreeMap<String, Val> = BTreeMap::new();
            for n in unchanged_names(inner)? {
                if !vars.contains(&n) {
                    return Err(TlaError::plain(format!("UNCHANGED 里的 {n} 不是本模块变量")));
                }
                let v = env
                    .vars
                    .get(&n)
                    .cloned()
                    .ok_or_else(|| TlaError::plain(format!("UNCHANGED {n}：当前态里没有这个变量")))?;
                m.insert(n, v);
            }
            Ok(vec![m])
        }
        Expr::Cmp(CmpOp::Eq, l, r) => {
            if let Expr::Prime(inner) = &**l {
                return assign(inner, r, env, vars);
            }
            if let Expr::Prime(inner) = &**r {
                return assign(inner, l, env, vars);
            }
            predicate(e, env)
        }
        Expr::Prime(_) => Err(TlaError::plain(
            "动作位置出现裸撇号（应为 `v' = e`）",
        )),
        _ => predicate(e, env),
    }
}

fn assign(
    lhs: &Expr,
    rhs: &Expr,
    env: &Env<'_>,
    vars: &[String],
) -> Result<Vec<BTreeMap<String, Val>>, TlaError> {
    let name = match lhs {
        Expr::Id(n) => n.clone(),
        _ => return Err(TlaError::plain("赋值左侧不是变量名")),
    };
    if !vars.contains(&name) {
        return Err(TlaError::plain(format!("赋值给非本模块变量 {name}")));
    }
    if has_prime(rhs) {
        return Err(TlaError::plain(format!(
            "赋值 {name}' = … 的右侧带撇号（跨步引用）未支持"
        )));
    }
    let v = eval(rhs, env)?;
    let mut m: BTreeMap<String, Val> = BTreeMap::new();
    m.insert(name, v);
    Ok(vec![m])
}

fn predicate(e: &Expr, env: &Env<'_>) -> Result<Vec<BTreeMap<String, Val>>, TlaError> {
    match eval(e, env)? {
        Val::Bool(true) => Ok(vec![BTreeMap::new()]),
        Val::Bool(false) => Ok(Vec::new()),
        other => Err(TlaError::plain(format!(
            "动作位置出现非布尔表达式（求值得{}）",
            other.kind()
        ))),
    }
}

fn unchanged_names(e: &Expr) -> Result<Vec<String>, TlaError> {
    match e {
        Expr::Id(n) => Ok(vec![n.clone()]),
        Expr::Tuple(items) => {
            let mut out = Vec::new();
            for i in items {
                match i {
                    Expr::Id(n) => out.push(n.clone()),
                    _ => return Err(TlaError::plain("UNCHANGED 只收变量名或变量名元组")),
                }
            }
            Ok(out)
        }
        _ => Err(TlaError::plain("UNCHANGED 只收变量名或 `<<…>>` 变量名元组")),
    }
}

fn merge(
    a: &BTreeMap<String, Val>,
    b: &BTreeMap<String, Val>,
) -> Option<BTreeMap<String, Val>> {
    let mut m = a.clone();
    for (k, v) in b {
        match m.get(k) {
            Some(old) => {
                if old != v {
                    return None; // 同变量两个不同值：该候选不可满足
                }
            }
            None => {
                m.insert(k.clone(), v.clone());
            }
        }
    }
    Some(m)
}

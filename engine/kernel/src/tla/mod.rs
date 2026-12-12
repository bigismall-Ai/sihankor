//! TLA+ 有界模型检验（tla）——把 `core/formal/closure-gate.tla` 这类**有界棋规**
//! 搬进 Rust 内核自己跑：显式状态广度优先穷举，逐状态求 INVARIANTS，发现反例即
//! 停并回溯出完整步骤序列。
//!
//! 口径（读仓本位 spec 原样，不学 TLC 那两处机械形变）：
//!
//! - **不要求文件名＝模块名**：仓本位连字符件名（`closure-gate.tla`）直接读，
//!   模块名只从 `---- MODULE X ----` 头取。TLC 要求件 stem＝模块名，是它的
//!   解析器限制，不是本模型的性质，本引擎不为它改件名。
//! - **不变式位置的 `[]` 包裹剥掉后按状态谓词求值**：TLC 的 `INVARIANTS` 槽只收
//!   状态谓词，故批51尾款给它的是运行副本（`[] (` 改成 `(`）。本引擎按仓本位
//!   原件读，`[]` 包裹在求值前**结构性**剥掉（只沿顶层与合取链剥：`[]P` 对 Spec
//!   全部行为成立 ⇔ `P` 对全部可达状态成立，逐状态查即后者）。这不是放宽：
//!   剥完还带时序联结词（`<>`、`[]<>`、`~>`、公平性）一律报错退出，码 2。
//! - **默认不把死锁当错**：本模型终态无后继是有意设计（全部动作以
//!   `terminal = "none"` 为门）；TLC 跑保险臂时加了 `-deadlock` 关掉死锁断言。
//!   本引擎缺省与之一致，另给 `--check-deadlock` 开关把「无后继状态」当反例报
//!   （只有自环／已见后继的状态不是死锁）。
//! - **探索必然终止**：广度优先只把「首次发现」的状态入队（指纹为真才入队），环上
//!   不重展开；另设缺省状态上限 1,000,000 distinct（`--max-states` 可覆盖），撞界
//!   即 `bound_hit`——界内未穷尽，命令面退出码 13，不是「无反例」。
//!
//! 界限（如实）：这是**有界穷举**——「界内无反例」≠ 数学定理；定理级证明走 Lean
//! 证明层。状态指纹（规范化序列化串）只用于去重，不作身份。
//!
//! 只用标准库：本模块不认识 `boundary` 里的 sha2／toml。

pub mod cfg;
pub mod eval;
pub mod explore;
pub mod lex;
pub mod parse;
#[cfg(test)]
mod tests;

use std::fmt;

pub use explore::{Options, Report, Step};

/// TLA+ 面错误：`line`＝件内行号（词法/语法/配置错有，求值/探索错可能没有）。
/// 一切「本子集之外的构造」都从这里出去——报错不猜、不静默跳过。
#[derive(Debug, Clone)]
pub struct TlaError {
    pub line: Option<usize>,
    pub msg: String,
}

impl TlaError {
    pub fn at(line: usize, msg: impl Into<String>) -> Self {
        TlaError { line: Some(line), msg: msg.into() }
    }

    pub fn plain(msg: impl Into<String>) -> Self {
        TlaError { line: None, msg: msg.into() }
    }
}

impl fmt::Display for TlaError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self.line {
            Some(l) => write!(f, "第 {l} 行：{}", self.msg),
            None => write!(f, "{}", self.msg),
        }
    }
}

impl std::error::Error for TlaError {}

/// 一遍跑完：读 spec 文本＋cfg 文本，穷举，出 [`Report`]。
///
/// `Ok` 里 `violated` 非空＝发现不变式反例（不是错误，是读数）；`Err`＝用法、
/// 语法、未支持构造、求值失败（失败关闭）。
pub fn check(spec_src: &str, cfg_src: &str, opts: &Options) -> Result<Report, TlaError> {
    let module = parse::parse_module(spec_src)?;
    let config = cfg::parse_cfg(cfg_src)?;

    // 常量对表：模块声明的必给、cfg 给的必是模块声明过的（多给少给都报错）
    for name in &module.constants {
        if !config.consts.contains_key(name) {
            return Err(TlaError::plain(format!("cfg 未给常量 {name} 定值")));
        }
    }
    for name in config.consts.keys() {
        if !module.constants.contains(name) {
            return Err(TlaError::plain(format!(
                "cfg 给了模块未声明的常量 {name}（本引擎不做静默容忍）"
            )));
        }
    }

    let (init_name, next_name) = entry_points(&module, &config)?;
    explore::run(&module, &config, &init_name, &next_name, opts)
}

/// 从 cfg 的 `INIT`／`NEXT` 取入口；否则从 `SPECIFICATION <名>` 认
/// `Init /\ [][Next]_vars` 这一形（本引擎只支持此形，其它时序结构报错退出）。
fn entry_points(module: &parse::Module, config: &cfg::Config) -> Result<(String, String), TlaError> {
    if let (Some(i), Some(n)) = (config.init.clone(), config.next.clone()) {
        return Ok((i, n));
    }
    let spec = config
        .specification
        .as_ref()
        .ok_or_else(|| TlaError::plain("cfg 缺 SPECIFICATION（也没有 INIT／NEXT）"))?;
    let body = module
        .def(spec)
        .ok_or_else(|| TlaError::plain(format!("SPECIFICATION {spec} 在模块里没有定义")))?;
    if let parse::Expr::And(l, r) = body {
        if let parse::Expr::Id(init) = &**l {
            if let parse::Expr::Box(inner) = &**r {
                match &**inner {
                    parse::Expr::Subscript(sub, _) => {
                        if let parse::Expr::Id(next) = &**sub {
                            return Ok((init.clone(), next.clone()));
                        }
                    }
                    parse::Expr::Id(next) => return Ok((init.clone(), next.clone())),
                    _ => {}
                }
            }
        }
    }
    Err(TlaError::plain(format!(
        "SPECIFICATION {spec} 不是 `Init /\\ [][Next]_vars` 形状（本引擎只支持此形；其它时序结构遇到即报错退出）"
    )))
}

// ---- 报告 → 单行 JSON（手写，不引 serde：防腐层纪律，核心模块只用标准库）----

fn json_str(s: &str) -> String {
    let mut out = String::with_capacity(s.len() + 2);
    out.push('"');
    for c in s.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out.push('"');
    out
}

fn json_str_array(items: &[String]) -> String {
    let body: Vec<String> = items.iter().map(|s| json_str(s)).collect();
    format!("[{}]", body.join(","))
}

impl Report {
    /// 单行 JSON（stdout 末行）：states_generated／distinct／left_on_queue／
    /// depth／violated／bound_hit／deadlock／trace（每步＝动作名＋全部变量赋值）。
    pub fn to_json(&self) -> String {
        let mut s = String::new();
        s.push('{');
        s.push_str(&format!("\"states_generated\":{}", self.states_generated));
        s.push_str(&format!(",\"distinct\":{}", self.distinct));
        s.push_str(&format!(",\"left_on_queue\":{}", self.left_on_queue));
        s.push_str(&format!(",\"depth\":{}", self.depth));
        s.push_str(&format!(",\"violated\":{}", json_str_array(&self.violated)));
        s.push_str(&format!(",\"bound_hit\":{}", self.bound_hit));
        s.push_str(&format!(",\"deadlock\":{}", self.deadlock_trace.is_some()));
        s.push_str(",\"trace\":[");
        for (i, step) in self.trace.iter().enumerate() {
            if i > 0 {
                s.push(',');
            }
            s.push_str("{\"action\":");
            s.push_str(&json_str(&step.action));
            s.push_str(",\"state\":{");
            for (j, v) in self.vars.iter().enumerate() {
                if j > 0 {
                    s.push(',');
                }
                s.push_str(&json_str(v));
                s.push(':');
                match step.state.get(v) {
                    Some(val) => s.push_str(&val.json()),
                    None => s.push_str("null"),
                }
            }
            s.push_str("}}");
        }
        s.push_str("]}");
        s
    }
}

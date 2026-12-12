//! TLC 配置文件（`.cfg`）子集解析（`tla/cfg.rs`）。
//!
//! 只认本试点用到的指令：`SPECIFICATION <名>`、`CONSTANTS`（布尔／整数／字符串
//! 定值）、`INVARIANTS`（不变式名，一行一个），外加 `INIT <名>`／`NEXT <名>`。
//! 其余指令（`SYMMETRY`／`VIEW`／`CONSTRAINT`／`CHECK_DEADLOCK` 等）一律报错退出
//! —— 本子集不吃没实现的开关，也不静默当没写。
//!
//! 注释只认整行或行尾 `\*`（字符串里出现 `\*` 的概率为零，本子集不为此加引号感知）。

use std::collections::BTreeMap;

use super::eval::Val;
use super::TlaError;

/// 一份 cfg。
#[derive(Debug, Clone, Default)]
pub struct Config {
    pub specification: Option<String>,
    pub init: Option<String>,
    pub next: Option<String>,
    pub consts: BTreeMap<String, Val>,
    pub invariants: Vec<String>,
}

#[derive(PartialEq)]
enum Sec {
    None,
    Consts,
    Invs,
}

/// 解析 cfg。
pub fn parse_cfg(src: &str) -> Result<Config, TlaError> {
    let mut sec = Sec::None;
    let mut cfg = Config::default();

    for (idx, raw) in src.lines().enumerate() {
        let line_no = idx + 1;
        let body = match raw.find("\\*") {
            Some(p) => &raw[..p],
            None => raw,
        };
        let line = body.trim();
        if line.is_empty() {
            continue;
        }
        let mut it = line.split_whitespace();
        let head = it.next().unwrap_or("");
        let rest: Vec<&str> = it.collect();

        match head {
            "SPECIFICATION" => {
                let n = rest
                    .first()
                    .ok_or_else(|| TlaError::at(line_no, "SPECIFICATION 缺公式名"))?;
                cfg.specification = Some((*n).to_string());
                sec = Sec::None;
            }
            "CONSTANTS" | "CONSTANT" => {
                sec = Sec::Consts;
            }
            "INVARIANTS" | "INVARIANT" => {
                sec = Sec::Invs;
            }
            "INIT" => {
                let n = rest
                    .first()
                    .ok_or_else(|| TlaError::at(line_no, "INIT 缺公式名"))?;
                cfg.init = Some((*n).to_string());
                sec = Sec::None;
            }
            "NEXT" => {
                let n = rest
                    .first()
                    .ok_or_else(|| TlaError::at(line_no, "NEXT 缺公式名"))?;
                cfg.next = Some((*n).to_string());
                sec = Sec::None;
            }
            "SYMMETRY" | "VIEW" | "CONSTRAINT" | "CONSTRAINTS" | "CHECK_DEADLOCK" => {
                return Err(TlaError::at(
                    line_no,
                    format!("cfg 指令 {head} 未支持（遇到即报错退出）"),
                ))
            }
            _ => match sec {
                Sec::Consts => {
                    let eq = line
                        .find('=')
                        .ok_or_else(|| TlaError::at(line_no, format!("常量行 {line:?} 缺 `=`")))?;
                    let name = line[..eq].trim();
                    if name.is_empty() {
                        return Err(TlaError::at(line_no, "常量行缺名字"));
                    }
                    let val_src = line[eq + 1..].trim();
                    let v = parse_value(val_src, line_no)?;
                    cfg.consts.insert(name.to_string(), v);
                }
                Sec::Invs => {
                    cfg.invariants.push((*head).to_string());
                }
                Sec::None => {
                    return Err(TlaError::at(
                        line_no,
                        format!("cfg 行 {line:?} 不在任何节里（先写 CONSTANTS／INVARIANTS 头）"),
                    ))
                }
            },
        }
    }
    Ok(cfg)
}

fn parse_value(s: &str, line: usize) -> Result<Val, TlaError> {
    let t = s.trim();
    if t == "TRUE" {
        return Ok(Val::Bool(true));
    }
    if t == "FALSE" {
        return Ok(Val::Bool(false));
    }
    if t.len() >= 2 && t.starts_with('"') && t.ends_with('"') {
        return Ok(Val::Str(t[1..t.len() - 1].to_string()));
    }
    if let Ok(n) = t.parse::<i64>() {
        return Ok(Val::Int(n));
    }
    Err(TlaError::at(
        line,
        format!("常量值 {t:?} 不是布尔/整数/字符串字面量"),
    ))
}

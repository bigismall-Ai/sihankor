//! sihankor-tla——TLA+ 有界模型检验命令面（真机内核 tla 模块的 CLI）。
//!
//! 用法：sihankor-tla --spec <件.tla> --config <件.cfg> [--deadlock] [--max-states N]
//!
//! - `--spec`／`--config` 直接吃**仓本位原件**（连字符件名、带 `[]` 的不变式都不用改：
//!   本引擎按仓本位原样读，`[]` 包裹在求值前剥掉）。
//! - `--deadlock`：把「无后继状态」当死锁反例报（缺省不报——本模型终态无后继是有意
//!   设计，与 TLC 跑保险臂加 `-deadlock` 同口径）。
//! - `--max-states N`：distinct 状态数到顶即停（`bound_hit＝true`，不是错误）。
//!
//! 退出码：0＝界内无反例；12＝不变式被违反（或 `--deadlock` 命中死锁）；2＝用法、
//! 读件失败或本子集之外的构造（失败关闭）。
//! stdout 末行输出单行 JSON（states_generated／distinct／left_on_queue／violated／trace…）。
//!
//! 界限（如实）：这是**有界穷举**——「界内无反例」≠ 数学定理。

use std::process::ExitCode;

use sihankor_core::tla::{self, Options};

fn usage() -> ExitCode {
    eprintln!("用法：sihankor-tla --spec <件.tla> --config <件.cfg> [--deadlock] [--max-states N]");
    ExitCode::from(2)
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mut spec: Option<String> = None;
    let mut config: Option<String> = None;
    let mut opts = Options::default();

    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--spec" => {
                i += 1;
                match args.get(i) {
                    Some(v) => spec = Some(v.clone()),
                    None => {
                        eprintln!("--spec 缺值");
                        return ExitCode::from(2);
                    }
                }
            }
            "--config" => {
                i += 1;
                match args.get(i) {
                    Some(v) => config = Some(v.clone()),
                    None => {
                        eprintln!("--config 缺值");
                        return ExitCode::from(2);
                    }
                }
            }
            "--deadlock" => opts.deadlock = true,
            "--max-states" => {
                i += 1;
                match args.get(i).and_then(|s| s.parse::<usize>().ok()) {
                    Some(n) if n > 0 => opts.max_states = Some(n),
                    _ => {
                        eprintln!("--max-states 缺值或不是正整数");
                        return ExitCode::from(2);
                    }
                }
            }
            _ => return usage(),
        }
        i += 1;
    }

    let (spec_path, cfg_path) = match (spec, config) {
        (Some(a), Some(b)) => (a, b),
        _ => return usage(),
    };

    let spec_src = match std::fs::read_to_string(&spec_path) {
        Ok(s) => s,
        Err(e) => {
            eprintln!("读 spec 失败 {spec_path}: {e}");
            return ExitCode::from(2);
        }
    };
    let cfg_src = match std::fs::read_to_string(&cfg_path) {
        Ok(s) => s,
        Err(e) => {
            eprintln!("读 config 失败 {cfg_path}: {e}");
            return ExitCode::from(2);
        }
    };

    match tla::check(&spec_src, &cfg_src, &opts) {
        Ok(r) => {
            println!("spec {spec_path}｜config {cfg_path}");
            println!(
                "  {} states generated, {} distinct states found, {} states left on queue.",
                r.states_generated, r.distinct, r.left_on_queue
            );
            println!("  The depth of the complete state graph search is {}.", r.depth);
            if !r.violated.is_empty() {
                println!("Error: Invariant {} is violated.", r.violated.join(", "));
                println!("Error: The behavior up to this point is:");
                for (k, step) in r.trace.iter().enumerate() {
                    println!("State {}: <{}>", k + 1, step.action);
                    for v in &r.vars {
                        let val = step
                            .state
                            .get(v)
                            .map(|x| x.canon())
                            .unwrap_or_else(|| "<?>".to_string());
                        println!("/\\ {v} = {val}");
                    }
                }
            } else if let Some(tr) = &r.deadlock_trace {
                println!("Error: Deadlock reached.（--deadlock 打开；无后继状态，{} 步）", tr.len());
            } else {
                if r.bound_hit {
                    println!("  Note: 状态数上限已触顶（--max-states），不是穷尽。");
                }
                println!("Model checking completed. No error has been found.（有界穷举；界内无反例 ≠ 定理）");
            }
            println!("{}", r.to_json());
            if !r.violated.is_empty() || r.deadlock_trace.is_some() {
                ExitCode::from(12)
            } else {
                ExitCode::from(0)
            }
        }
        Err(e) => {
            eprintln!("[sihankor-tla] {e}");
            ExitCode::from(2)
        }
    }
}

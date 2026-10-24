//! sihankor-pcm——真机 PCM 命令面（Rust 核心 v0）。
//!
//! 用法：sihankor-pcm [--root <仓库根>] [--out <产出目录>]
//! - 默认仓库根：从当前目录向上找 py/ironbird/plans.toml；
//! - 默认产出目录：<根>/generated/ironbird/——写 rust-ledger.ndjson 与 rust-report.md。
//! 退出码：0＝跑批且账链自验绿；1＝跑批红；2＝用法错或异常。
//! stdout 末行输出单行 JSON（tool/status/detail/forms_pending，与工作区工具约定同形）。

use std::path::{Path, PathBuf};
use std::process::ExitCode;

use sihankor_core::pcm;

fn find_root() -> Option<PathBuf> {
    let mut dir = std::env::current_dir().ok()?;
    loop {
        if dir.join("py/ironbird/plans.toml").is_file()
            && dir.join("core/law/device-plates.toml").is_file()
        {
            return Some(dir);
        }
        if !dir.pop() {
            return None;
        }
    }
}

fn usage() -> ExitCode {
    eprintln!("用法：sihankor-pcm [--root <仓库根>] [--out <产出目录>]");
    ExitCode::from(2)
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mut root: Option<PathBuf> = None;
    let mut out: Option<PathBuf> = None;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--root" => {
                i += 1;
                root = Some(PathBuf::from(args.get(i).unwrap_or_else(|| {
                    eprintln!("--root 缺值");
                    std::process::exit(2);
                })));
            }
            "--out" => {
                i += 1;
                out = Some(PathBuf::from(args.get(i).unwrap_or_else(|| {
                    eprintln!("--out 缺值");
                    std::process::exit(2);
                })));
            }
            _ => return usage(),
        }
        i += 1;
    }
    let root = match root.or_else(find_root) {
        Some(r) => r,
        None => {
            eprintln!("找不到仓库根（从当前目录向上找 py/ironbird/plans.toml）");
            return ExitCode::from(2);
        }
    };
    let out_dir = out.unwrap_or_else(|| root.join("generated/ironbird"));
    match run(&root, &out_dir) {
        Ok(code) => ExitCode::from(code),
        Err(e) => {
            eprintln!("[rust-pcm] {e}");
            ExitCode::from(2)
        }
    }
}

fn run(root: &Path, out_dir: &Path) -> Result<u8, sihankor_core::CoreError> {
    let b = pcm::run_batch(root)?;
    std::fs::create_dir_all(out_dir)
        .map_err(|e| sihankor_core::CoreError::new(format!("建产出目录失败：{e}")))?;
    let ledger_path = out_dir.join("rust-ledger.ndjson");
    let report_path = out_dir.join("rust-report.md");
    std::fs::write(&ledger_path, &b.ledger_text)
        .map_err(|e| sihankor_core::CoreError::new(format!("写 {ledger_path:?} 失败：{e}")))?;
    std::fs::write(&report_path, &b.report_text)
        .map_err(|e| sihankor_core::CoreError::new(format!("写 {report_path:?} 失败：{e}")))?;
    let dev_calls: usize = b.runs.iter().map(|r| r.exec.steps.len()).sum();
    println!(
        "  任务 {}｜设备调用 {} 台次｜事件 {} 条｜账本 head {}",
        b.runs.len(),
        dev_calls,
        b.ledger.events.len(),
        b.ledger_head
    );
    println!(
        "  账本 {}｜报告 {}",
        ledger_path.display(),
        report_path.display()
    );
    // 单行 JSON（与工作区工具 stdout 约定同形；路径为仓库内相对形）
    let rel = |p: &Path| -> String {
        p.strip_prefix(root)
            .map(|r| r.to_string_lossy().to_string())
            .unwrap_or_else(|_| p.to_string_lossy().to_string())
    };
    println!(
        "{{\"tool\": \"rust-pcm\", \"status\": \"ok\", \"detail\": {{\"tasks\": {}, \"dev_calls\": {}, \"events\": {}, \"ledger_head\": \"{}\", \"ledger\": \"{}\", \"report\": \"{}\"}}, \"forms_pending\": []}}",
        b.runs.len(),
        dev_calls,
        b.ledger.events.len(),
        b.ledger_head,
        rel(&ledger_path),
        rel(&report_path)
    );
    Ok(0)
}

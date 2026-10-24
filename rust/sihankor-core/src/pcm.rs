//! PCM（真机侧）——跑铁鸟同一任务集（同一夹具、同一装配册、同一铭牌），
//! 产出与铁鸟 Python 账本对表的 Rust 账本（rust-ledger.ndjson）与跑批报告
//! （rust-report.md）。对表执法面住 py/ironbird/crosscheck.py（第十五道门）。
//!
//! 与 py/ironbird/pcm.py 的分工（D7 口径，RUL rust-core-v0 §五）：
//! - 本模块只跑「实测侧」——网关照装配执行七件设备，事件照潮汐入账；
//! - 预测侧（plans.toml 的 predict 口径）与偏差对照住 Python 法源侧，本侧不复制；
//! - batch 事件的源指纹与铁鸟同一组源（devices/gateway 指 py/ironbird 法源侧
//!   参考实现件——它们定义被复刻的语义；Rust 实现自身指纹住 crosscheck.md 的 rust@）。

use std::collections::BTreeMap;
use std::path::Path;

use crate::boundary::toml_in;
use crate::canon::JVal;
use crate::data::TVal;
use crate::devices::{load_plates, WorldDocs};
use crate::gateway::{exec_component, load_plans, Component, ExecResult, Task};
use crate::ledger::{sha16, Ledger};
use crate::{CoreError, CoreResult};

// ==========================================================================
// 一、夹具（世界面）与标准任务集——数据件复用法源侧 py/ironbird/fixtures/ 同一份
// ==========================================================================
#[derive(Debug, Clone)]
pub struct Fixture {
    pub kind: String,  // "card" | "clock"
    pub name: String,  // 卡＝doc.card.id；钟＝文件名去后缀
    pub rel: String,   // py/ironbird/fixtures/<file>
    pub doc: TVal,
    pub text: String,  // 原文（源指纹用）
}

pub fn load_fixtures(root: &Path) -> CoreResult<Vec<Fixture>> {
    let dir = root.join("py/ironbird/fixtures");
    let mut files: Vec<String> = std::fs::read_dir(&dir)
        .map_err(|e| CoreError::new(format!("读不到夹具目录 {dir:?}：{e}")))?
        .filter_map(|e| e.ok())
        .map(|e| e.file_name().to_string_lossy().to_string())
        .filter(|n| n.ends_with(".toml"))
        .collect();
    files.sort(); // Python sorted(glob) 同序（按文件名）
    let mut out = Vec::new();
    for fname in files {
        let path = dir.join(&fname);
        let text = std::fs::read_to_string(&path)
            .map_err(|e| CoreError::new(format!("读不到夹具 {path:?}：{e}")))?;
        let doc = toml_in::parse_toml(&text)?;
        let rel = format!("py/ironbird/fixtures/{fname}");
        let (kind, name) = if let Some(card) = doc.get("card") {
            let id = card
                .get("id")
                .and_then(|v| v.as_str())
                .ok_or_else(|| CoreError::new(format!("夹具 {fname} 的 card 缺 id")))?;
            ("card".to_string(), id.to_string())
        } else if doc.get("clock").is_some() {
            ("clock".to_string(), fname.trim_end_matches(".toml").to_string())
        } else {
            return Err(CoreError::new(format!("夹具 {fname} 既非卡也非钟（缺 card／clock 节）")));
        };
        out.push(Fixture { kind, name, rel, doc, text });
    }
    if out.is_empty() {
        return Err(CoreError::new("夹具目录为空（标准任务集派不出）"));
    }
    Ok(out)
}

/// 任务集口径（Python build_tasks 同式）：组件 world 对夹具种类，逐件全跑；
/// 组件按名序（BTreeMap）、夹具按名序，任务号 T1 起顺排。
pub fn build_tasks(
    plans: &BTreeMap<String, Component>,
    fixtures: &[Fixture],
) -> CoreResult<Vec<(String, Task)>> {
    let mut out = Vec::new();
    for (cname, comp) in plans {
        let mut names: Vec<&Fixture> = fixtures.iter().filter(|f| f.kind == comp.world).collect();
        names.sort_by(|a, b| a.name.cmp(&b.name));
        for fx in names {
            let id = format!("T{}", out.len() + 1);
            out.push((
                cname.clone(),
                Task { id, fixture_name: fx.name.clone(), fixture_rel: fx.rel.clone() },
            ));
        }
    }
    if out.is_empty() {
        return Err(CoreError::new("任务集为空：组件 world 对不上任何夹具种类"));
    }
    Ok(out)
}

// ==========================================================================
// 二、源指纹（与铁鸟 batch 事件同一组源——RUL rust-core-v0 §四）
// ==========================================================================
#[derive(Debug, Clone)]
pub struct Fingerprints {
    pub plates: String,
    pub plans: String,
    pub devices: String,
    pub gateway: String,
    pub evidence: String,
    pub fixtures: Vec<(String, String)>, // (name, sha16)，按名序
    pub ironbird: String,
}

fn sha16_file(path: &Path) -> CoreResult<String> {
    let text = std::fs::read_to_string(path)
        .map_err(|e| CoreError::new(format!("读不到 {path:?}：{e}")))?;
    Ok(sha16(&text))
}

pub fn source_fingerprints(root: &Path, fixtures: &[Fixture]) -> CoreResult<Fingerprints> {
    let plates = sha16_file(&root.join("core/law/device-plates.toml"))?;
    let plans = sha16_file(&root.join("py/ironbird/plans.toml"))?;
    let devices = sha16_file(&root.join("py/ironbird/devices.py"))?;
    let gateway = sha16_file(&root.join("py/ironbird/gateway.py"))?;
    let evidence = sha16_file(&root.join("py/ironbird/evidence.py"))?;
    let mut fx: Vec<(String, String)> = fixtures
        .iter()
        .map(|f| (f.name.clone(), sha16(&f.text)))
        .collect();
    fx.sort_by(|a, b| a.0.cmp(&b.0)); // Python {n: h for n, _ in sorted(...)} 同序
    let joined = [
        plates.clone(),
        plans.clone(),
        devices.clone(),
        gateway.clone(),
        evidence.clone(),
    ]
    .iter()
    .map(|s| s.as_str())
    .chain(fx.iter().map(|(_, h)| h.as_str()))
    .collect::<Vec<_>>()
    .join("|");
    Ok(Fingerprints {
        plates,
        plans,
        devices,
        gateway,
        evidence,
        fixtures: fx,
        ironbird: sha16(&joined),
    })
}

// ==========================================================================
// 三、跑批（实测侧；batch 事件先落，事件照序入账）
// ==========================================================================
#[derive(Debug, Clone)]
pub struct TaskRun {
    pub task: Task,
    pub component_id: String,
    pub exec: ExecResult,
}

#[derive(Debug, Clone)]
pub struct BatchResult {
    pub src: Fingerprints,
    pub runs: Vec<TaskRun>,
    pub ledger: Ledger,
    pub ledger_text: String,
    pub ledger_head: String,
    pub report_text: String,
}

pub fn run_batch(root: &Path) -> CoreResult<BatchResult> {
    let fixtures = load_fixtures(root)?;
    let plans = load_plans(root)?; // 装配加载即验（ONT-01/04/10/15/16/17）
    let _plates = load_plates(root)?; // 铭牌读入（网关执法面已用；此处确认可读）
    let tasks = build_tasks(&plans, &fixtures)?;
    let world: WorldDocs = fixtures
        .iter()
        .map(|f| (f.rel.clone(), f.doc.clone()))
        .collect();
    let src = source_fingerprints(root, &fixtures)?;
    let mut ledger = Ledger::new();
    ledger.append(
        "batch",
        JVal::Obj(vec![
            ("ironbird".into(), JVal::s(&src.ironbird)),
            ("plates".into(), JVal::s(&src.plates)),
            ("plans".into(), JVal::s(&src.plans)),
            ("devices".into(), JVal::s(&src.devices)),
            ("gateway".into(), JVal::s(&src.gateway)),
            ("evidence".into(), JVal::s(&src.evidence)),
            (
                "fixtures".into(),
                JVal::Obj(
                    src.fixtures
                        .iter()
                        .map(|(n, h)| (n.clone(), JVal::s(h)))
                        .collect(),
                ),
            ),
            (
                "tasks".into(),
                JVal::Arr(tasks.iter().map(|(_, t)| JVal::s(&t.id)).collect()),
            ),
        ]),
    )?;
    let mut runs = Vec::new();
    for (cname, task) in &tasks {
        let comp = plans
            .get(cname)
            .ok_or_else(|| CoreError::new(format!("组件 {cname} 不在册（不应到）")))?;
        let exec = exec_component(comp, task, &world, &mut ledger, crate::evidence::verify)?;
        runs.push(TaskRun { task: task.clone(), component_id: cname.clone(), exec });
    }
    if !ledger.chain_verify()? {
        return Err(CoreError::new("Rust 账本哈希链自验红（内核缺陷，不应到）"));
    }
    let ledger_text = ledger.serialize()?;
    let ledger_head = ledger.head();
    let report_text = render_report(&src, &runs, &ledger_head, ledger_text.lines().count());
    Ok(BatchResult { src, runs, ledger, ledger_text, ledger_head, report_text })
}

// ==========================================================================
// 四、报告渲染（D 三规矩：两渲字节同、不回流、不编造）
// ==========================================================================
fn h8(x: &str) -> String {
    x.chars().take(8).collect()
}

fn render_report(
    src: &Fingerprints,
    runs: &[TaskRun],
    ledger_head: &str,
    events: usize,
) -> String {
    let dev_calls: usize = runs.iter().map(|r| r.exec.steps.len()).sum();
    let mut l = vec![
        format!("<!-- source: ironbird-acceptance@{} · rust-ledger@{} -->", src.ironbird, ledger_head),
        "# 真机 PCM 跑批报告（Rust 核心 v0；生成物，勿手改）".to_string(),
        String::new(),
        format!(
            "一句话结论：{} 任务、{} 台次设备调用、事件 {} 条，账链自验绿；对表结论（与铁鸟 Python 账本逐事件对表）见 generated/ironbird/crosscheck.md。",
            runs.len(),
            dev_calls,
            events
        ),
        String::new(),
        "## 批源指纹（铁鸟验收单同一组源——双源共用，RUL rust-core-v0 §四）".to_string(),
        String::new(),
        format!("- 铭牌 device-plates.toml：`{}`（RUL iron-bird-laws）", src.plates),
        format!("- 计划 py/ironbird/plans.toml：`{}`（ONT-10 三件齐）", src.plans),
        format!(
            "- 设备 py/ironbird/devices.py：`{}`｜网关 py/ironbird/gateway.py：`{}`（法源侧参考实现——本内核对其行为逐字节复刻）",
            src.devices, src.gateway
        ),
        format!(
            "- 证据件 py/ironbird/evidence.py：`{}`（independent_verifier，RUL preflight-screws）",
            src.evidence
        ),
        "- 夹具：".to_string()
            + &src
                .fixtures
                .iter()
                .map(|(n, h)| format!("{n}@`{}`", h8(h)))
                .collect::<Vec<_>>()
                .join("、"),
        format!(
            "- Rust 账本 generated/ironbird/rust-ledger.ndjson：head `{}`（事件 {} 条，哈希链复刻 tide_poc 机制）",
            ledger_head, events
        ),
        String::new(),
        "## 一、逐任务执行（设备序列／每步进出口哈希／验收判定）".to_string(),
        String::new(),
    ];
    for r in runs {
        l.push(format!("### {} {} · {}", r.task.id, r.component_id, r.task.fixture_name));
        l.push(String::new());
        l.push(format!(
            "- 步骤序列：{}（{} 台设备）",
            r.exec.steps.join("→"),
            r.exec.steps.len()
        ));
        l.push(String::new());
        l.push("| 步 | 设备 | in_hash | out_hash |".to_string());
        l.push("|---|---|---|---|".to_string());
        for rec in &r.exec.records {
            l.push(format!(
                "| {} | {} | {} | {} |",
                rec.step,
                rec.device,
                h8(&rec.in_hash),
                h8(&rec.out_hash)
            ));
        }
        l.push(String::new());
        l.push(format!("- 息消：息 {}／消 {}", r.exec.flows, r.exec.ebbs));
        l.push(format!(
            "- 验收：门 {}｜verdict {}｜passed={}（ONT-23＋EVI-04：门判过且独立证据判过才过；不确定度随流受 ONT-24 执法）",
            r.exec.gate_name,
            r.exec.verdict,
            if r.exec.passed { "是" } else { "否" }
        ));
        l.push(String::new());
    }
    l.push("## 二、限度（RUL rust-core-v0 §五）".to_string());
    l.push(String::new());
    l.push("- 对表靶＝铁鸟（Python 法源侧参考实现），不是真世界；效应件读夹具记录，非真 IO（同 RUL iron-bird-env §五）。".to_string());
    l.push("- 身份派生与公式解析不在本内核（D7：暂留 Python 法源侧，候 v1）。".to_string());
    l.push("- 预测侧（plans 的 predict 口径）与偏差对照住 Python 法源侧；本侧只跑实测侧。".to_string());
    l.push("- Rust 实现自身指纹（crate 源哈希）住 generated/ironbird/crosscheck.md 的 rust@。".to_string());
    l.push(String::new());
    l.join("\n") + "\n"
}

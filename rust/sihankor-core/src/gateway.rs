//! 铁鸟网关（Rust 真机侧）——唯一组合点（ONT-03：compose(c) = gateway(plan.of(c))），
//! 与 py/ironbird/gateway.py 同口径执法、零私设规则：
//! - 装配加载即验（[`load_plans`]／[`check_wiring`]）：ONT-10 三件齐、ONT-15 计划排的
//!   都是设备（铭牌在册）、ONT-16 参数即规格非空、ONT-17 验收即挂门、ONT-01 口名逐字
//!   对铭牌、ONT-04 每条边两端类型字面相等才接——拒接一律带法源编号（CoreError.rule）；
//! - 执行（[`exec_component`]）：逐台 dev.record（ONT-22：in_hash／out_hash 齐，效应件
//!   附不确定度）、每步每边一息一消（TID-03／TID-04，consumed 对得上息发出之值）、
//!   验收挂门（ONT-17 声明式口径；ONT-23 passed ⟺ verdict=pass）；
//! - 口的「型」全部来自装配声明（py/ironbird/plans.toml，数据件复用法源侧同一份）；
//!   本件不做任何型换算。

use std::collections::BTreeMap;
use std::path::Path;

use crate::boundary::toml_in;
use crate::canon::JVal;
use crate::data::TVal;
use crate::devices::{
    hash_inputs, hash_val, load_plates, parse_plate_sig, registry_get, vdata_from_tval, Inputs,
    Plate, SigOut, Val, VData, WorldDocs,
};
use crate::ledger::Ledger;
use crate::{CoreError, CoreResult};

// ==========================================================================
// 一、装配声明的核心类型（从 plans.toml 数据件机械读入）
// ==========================================================================
#[derive(Debug, Clone)]
pub struct Param {
    pub ptype: String,
    pub value: TVal,
}

#[derive(Debug, Clone)]
pub enum BindSrc {
    Param(String),
    Step { step: usize, field: String },
}

#[derive(Debug, Clone)]
pub struct Bind {
    pub slot: String,
    pub btype: String,
    pub from: BindSrc,
}

#[derive(Debug, Clone, Default)]
pub struct OutDecl {
    pub otype: Option<String>,
    pub fields: Vec<(String, String)>, // (name, type)
}

#[derive(Debug, Clone)]
pub struct Step {
    pub device: String,
    pub binds: Vec<Bind>,
    pub out: OutDecl,
    /// 预测口径（plans.toml 的 predict 字段：world:*/expect:*——独立复算件读末台的期望面口径）。
    pub predict: Option<String>,
}

#[derive(Debug, Clone, Default)]
pub struct AcceptSpec {
    pub astype: Option<String>,
    pub nonempty: Option<bool>,
    pub fields: Vec<String>,
    pub equals: Option<TVal>,
}

#[derive(Debug, Clone)]
pub struct Accepts {
    pub gate: String,
    pub on_last: AcceptSpec,
}

#[derive(Debug, Clone)]
pub struct Component {
    pub id: String,
    pub world: String,
    pub params: Vec<(String, Param)>,
    pub steps: Vec<Step>,
    pub accepts: Accepts,
}

fn tstr(t: &TVal, what: &str) -> CoreResult<String> {
    t.as_str()
        .map(|s| s.to_string())
        .ok_or_else(|| CoreError::new(format!("{what} 应为字符串（装配册数据件）")))
}

fn parse_step(row: &TVal, i: usize) -> CoreResult<Step> {
    let device = tstr(
        row.get("device")
            .ok_or_else(|| CoreError::new(format!("计划步 {i} 缺 device")))?,
        "plan.device",
    )?;
    let mut binds = Vec::new();
    if let Some(arr) = row.get("bind").and_then(|v| v.as_arr()) {
        for b in arr {
            let slot = tstr(b.get("slot").ok_or_else(|| CoreError::new("bind 缺 slot"))?, "bind.slot")?;
            let btype = tstr(b.get("type").ok_or_else(|| CoreError::new("bind 缺 type"))?, "bind.type")?;
            let src = b
                .get("from")
                .ok_or_else(|| CoreError::new("bind 缺 from（接线声明）"))?;
            let from = if let Some(p) = src.get("param") {
                BindSrc::Param(tstr(p, "bind.from.param")?)
            } else {
                let step = src
                    .get("step")
                    .and_then(|v| v.as_i64())
                    .ok_or_else(|| CoreError::new("bind.from 缺 step（接线声明只有 param／step 两形）"))?;
                BindSrc::Step {
                    step: usize::try_from(step)
                        .map_err(|_| CoreError::new(format!("bind.from.step 非法：{step}")))?,
                    field: src
                        .get("field")
                        .and_then(|v| v.as_str())
                        .unwrap_or("")
                        .to_string(),
                }
            };
            binds.push(Bind { slot, btype, from });
        }
    }
    let mut out = OutDecl::default();
    if let Some(o) = row.get("out") {
        out.otype = o.get("type").and_then(|v| v.as_str()).map(|s| s.to_string());
        if let Some(fields) = o.get("fields").and_then(|v| v.as_arr()) {
            for f in fields {
                out.fields.push((
                    tstr(f.get("name").ok_or_else(|| CoreError::new("out.fields 缺 name"))?, "out.fields.name")?,
                    tstr(f.get("type").ok_or_else(|| CoreError::new("out.fields 缺 type"))?, "out.fields.type")?,
                ));
            }
        }
    }
    let predict = row
        .get("predict")
        .and_then(|v| v.as_str())
        .map(|s| s.to_string());
    Ok(Step { device, binds, out, predict })
}

fn parse_component(name: &str, row: &TVal) -> CoreResult<Component> {
    let world = tstr(
        row.get("world")
            .ok_or_else(|| CoreError::new(format!("组件 {name} 缺 world")))?,
        "component.world",
    )?;
    let mut params = Vec::new();
    let param_table = row
        .get("param")
        .and_then(|v| v.as_table())
        .ok_or_else(|| CoreError::new(format!("组件 {name} 缺 param 表")))?;
    for (pname, p) in param_table {
        let ptype = tstr(
            p.get("type")
                .ok_or_else(|| CoreError::new(format!("参数 {pname} 缺 type")))?,
            "param.type",
        )?;
        let value = p
            .get("value")
            .ok_or_else(|| CoreError::new(format!("参数 {pname} 缺 value（ONT-16 带值）")))?
            .clone();
        params.push((pname.clone(), Param { ptype, value }));
    }
    let mut steps = Vec::new();
    let plan_arr = row
        .get("plan")
        .and_then(|v| v.as_arr())
        .ok_or_else(|| CoreError::new(format!("组件 {name} 缺 plan 数组")))?;
    for (i, st) in plan_arr.iter().enumerate() {
        steps.push(parse_step(st, i)?);
    }
    let acc = row
        .get("accepts")
        .ok_or_else(|| CoreError::new(format!("组件 {name} 缺 accepts（ONT-17）")))?;
    let gate = tstr(
        acc.get("gate")
            .ok_or_else(|| CoreError::new(format!("组件 {name} 缺验收门名")))?,
        "accepts.gate",
    )?;
    let on_last_row = acc
        .get("on_last")
        .ok_or_else(|| CoreError::new(format!("组件 {name} 验收门没挂口（on_last 缺）")))?;
    let on_last = AcceptSpec {
        astype: on_last_row.get("type").and_then(|v| v.as_str()).map(|s| s.to_string()),
        nonempty: on_last_row.get("nonempty").and_then(|v| v.as_bool()),
        fields: on_last_row
            .get("fields")
            .and_then(|v| v.as_arr())
            .map(|arr| {
                arr.iter()
                    .map(|f| tstr(f, "accepts.on_last.fields"))
                    .collect::<CoreResult<Vec<_>>>()
            })
            .transpose()?
            .unwrap_or_default(),
        equals: on_last_row.get("equals").cloned(),
    };
    Ok(Component {
        id: name.to_string(),
        world,
        params,
        steps,
        accepts: Accepts { gate, on_last },
    })
}

/// 读组件册并加载即验（坏件即拒）——数据件＝py/ironbird/plans.toml（法源侧同一份）。
pub fn load_plans(root: &Path) -> CoreResult<BTreeMap<String, Component>> {
    let path = root.join("py/ironbird/plans.toml");
    let text = std::fs::read_to_string(&path)
        .map_err(|e| CoreError::new(format!("读不到组件册 {path:?}：{e}")))?;
    let doc = toml_in::parse_toml(&text)?;
    let plates = load_plates(root)?;
    let comps_table = doc
        .get("component")
        .and_then(|v| v.as_table())
        .ok_or_else(|| CoreError::new("组件册无 component 表"))?;
    let mut out = BTreeMap::new();
    for (name, row) in comps_table {
        let comp = parse_component(name, row)?;
        check_wiring(&comp, &plates)?;
        out.insert(name.to_string(), comp);
    }
    if out.is_empty() {
        return Err(CoreError::reject("ONT-10", "组件册为空"));
    }
    Ok(out)
}

// ==========================================================================
// 二、装配执法：一件组件的全部接线对表铭牌与类型相等（复刻 check_wiring 逐条序）
// ==========================================================================
fn source_type(src: &BindSrc, steps: &[Step], params: &[(String, Param)]) -> CoreResult<String> {
    match src {
        BindSrc::Param(name) => match params.iter().find(|(n, _)| n == name) {
            Some((_, p)) => Ok(p.ptype.clone()),
            None => Err(CoreError::reject("ONT-04", format!("边引用不存在的参数 {name}"))),
        },
        BindSrc::Step { step: k, field } => {
            let decl = steps
                .get(*k)
                .ok_or_else(|| CoreError::reject("ONT-04", format!("边引用悬空步 {k}")))?
                .out
                .clone();
            if field.is_empty() {
                decl.otype
                    .ok_or_else(|| CoreError::reject("ONT-04", format!("步 {k} 缺出口型声明")))
            } else {
                for (name, ftype) in &decl.fields {
                    if name == field {
                        return Ok(ftype.clone());
                    }
                }
                Err(CoreError::reject("ONT-04", format!("边引用不存在的出口字段 {k}.{field}")))
            }
        }
    }
}

/// 装配执法：违者拒接（CoreError.rule＝法源编号，与 Python GateReject 同口径）。
pub fn check_wiring(comp: &Component, plates: &BTreeMap<String, Plate>) -> CoreResult<()> {
    if comp.steps.is_empty() {
        return Err(CoreError::reject("ONT-10", format!("{} 缺计划（三件不齐）", comp.id)));
    }
    if comp.params.is_empty() {
        return Err(CoreError::reject("ONT-16", format!("{} 缺参数（参数即规格非空）", comp.id)));
    }
    for (pname, p) in &comp.params {
        if p.ptype.trim().is_empty() {
            return Err(CoreError::reject("ONT-16", format!("{} 参数 {pname} 缺型或缺值", comp.id)));
        }
    }
    if comp.accepts.gate.trim().is_empty() {
        return Err(CoreError::reject("ONT-17", format!("{} 缺验收门", comp.id)));
    }
    if comp.accepts.on_last.astype.is_none() && comp.accepts.on_last.equals.is_none() {
        return Err(CoreError::reject("ONT-17", format!("{} 验收门没挂口（on_last 缺）", comp.id)));
    }
    for (i, st) in comp.steps.iter().enumerate() {
        let plate = plates.get(&st.device).ok_or_else(|| {
            CoreError::reject("ONT-15", format!("{} 计划排了不在册设备 {}", comp.id, st.device))
        })?;
        let sig = parse_plate_sig(&plate.sig)?;
        let slots: Vec<&str> = st.binds.iter().map(|b| b.slot.as_str()).collect();
        if slots != sig.ins {
            return Err(CoreError::reject(
                "ONT-01",
                format!("{} 口名 {slots:?} 与铭牌 {:?} 不对（基础件带口）", st.device, sig.ins),
            ));
        }
        if sig.effect {
            // 效应件出口 Raw 是元语言记号：具体形由装配声明；元组口字段名逐字对铭牌
            let names: Vec<&str> = st.out.fields.iter().map(|(n, _)| n.as_str()).collect();
            match &sig.out {
                SigOut::Many(want) if names != want.iter().map(|s| s.as_str()).collect::<Vec<_>>() => {
                    return Err(CoreError::reject(
                        "ONT-01",
                        format!("{} 出口字段 {names:?} 与铭牌 {want:?} 不对", st.device),
                    ));
                }
                SigOut::One(_) if !st.out.fields.is_empty() => {
                    return Err(CoreError::reject(
                        "ONT-01",
                        format!("{} 铭牌单出口，装配却声明多字段", st.device),
                    ));
                }
                _ => {}
            }
        } else {
            let ok = match (&st.out.otype, &sig.out) {
                (Some(t), SigOut::One(want)) => t == want,
                _ => false,
            };
            if !ok {
                return Err(CoreError::reject(
                    "ONT-04",
                    format!(
                        "{} 出口型 {:?} ≠ 铭牌 {:?}",
                        st.device, st.out.otype, sig.out
                    ),
                ));
            }
        }
        for b in &st.binds {
            let src_t = source_type(&b.from, &comp.steps, &comp.params)?;
            if src_t != b.btype {
                let kind = match &b.from {
                    BindSrc::Param(p) => format!("param:{p}"),
                    BindSrc::Step { step: k, field } => format!("s{k}.{field}"),
                };
                return Err(CoreError::reject(
                    "ONT-04",
                    format!(
                        "{} 边 {kind}→s{i}.{} 源型 {src_t:?} ≠ 口型 {:?}（口对不上不接）",
                        comp.id, b.slot, b.btype
                    ),
                ));
            }
        }
    }
    Ok(())
}

// ==========================================================================
// 三、执行：组合只在此发生（ONT-03）；逐台入账（ONT-22）；一息一消（TID-03/04）
// ==========================================================================
/// 任务（Python pcm.build_tasks 的产出同构）。
#[derive(Debug, Clone)]
pub struct Task {
    pub id: String,
    pub fixture_name: String,
    pub fixture_rel: String,
}

/// 一步的入账摘要（报告面用；事件本体已入 Ledger）。
#[derive(Debug, Clone)]
pub struct StepRecord {
    pub step: usize,
    pub device: String,
    pub in_hash: String,
    pub out_hash: String,
}

#[derive(Debug, Clone)]
pub struct ExecResult {
    pub steps: Vec<String>,
    pub records: Vec<StepRecord>,
    pub flows: usize,
    pub ebbs: usize,
    pub gate_name: String,
    pub verdict: String,
    pub passed: bool,
}

fn resolve_binding(
    src: &BindSrc,
    outputs: &[Val],
    params: &[(String, Param)],
    steps: &[Step],
) -> CoreResult<(Val, String)> {
    match src {
        BindSrc::Param(name) => {
            let (_, p) = params
                .iter()
                .find(|(n, _)| n == name)
                .ok_or_else(|| CoreError::new(format!("参数 {name} 不在册（加载已验，执行面不应到）")))?;
            Ok((
                Val { vtype: p.ptype.clone(), data: vdata_from_tval(&p.value)?, unc: None },
                format!("param:{name}"),
            ))
        }
        BindSrc::Step { step: k, field } => {
            let out = outputs
                .get(*k)
                .ok_or_else(|| CoreError::new(format!("悬空步 {k}（加载已验，执行面不应到）")))?;
            if field.is_empty() {
                Ok((out.clone(), format!("s{k}")))
            } else {
                let decl = &steps[*k].out;
                let ftype = decl
                    .fields
                    .iter()
                    .find(|(n, _)| n == field)
                    .map(|(_, t)| t.clone())
                    .ok_or_else(|| CoreError::new(format!("出口字段 {k}.{field} 不在声明")))?;
                Ok((
                    Val {
                        vtype: ftype,
                        data: out
                            .data
                            .map_get(field)
                            .cloned()
                            .ok_or_else(|| CoreError::new(format!("步 {k} 出口缺字段 {field}")))?,
                        // 不确定度随流切传：从多字段值的 unc 里切单字段那份（ONT-24）
                        unc: crate::devices::field_unc(&out.unc, field),
                    },
                    format!("s{k}.{field}"),
                ))
            }
        }
    }
}

/// 验收门（ONT-17/23）：声明式口径——非空／字段齐／等值，只判 pass／fail。
pub fn evaluate_accepts(comp: &Component, final_val: &Val) -> String {
    let spec = &comp.accepts.on_last;
    if Some(final_val.vtype.as_str()) != spec.astype.as_deref() {
        return "fail".into();
    }
    let d = &final_val.data;
    if spec.nonempty == Some(true) && !d.py_truthy() {
        return "fail".into();
    }
    for f in &spec.fields {
        // 终值须是行列表（命中列表形），每行都带该字段
        let rows = match d {
            VData::List(rows) => rows,
            _ => return "fail".into(),
        };
        if !rows.iter().all(|row| row.map_get(f).is_some()) {
            return "fail".into();
        }
    }
    if let Some(eq) = &spec.equals {
        if !d.py_eq_tval(eq) {
            return "fail".into();
        }
    }
    "pass".into()
}

/// 跑一台组件一轮：事件照序入 ledger（batch 事件由调用方先落）。
/// ONT-24（纯设备不缩小不确定度）在每条 dev.record 前断言，违者拒记；
/// 验收吃证据（ONT-23＋EVI-04）：门判过且独立证据判过才过。
pub fn exec_component(
    comp: &Component,
    task: &Task,
    world: &WorldDocs,
    ledger: &mut Ledger,
    verifier: fn(&Component, &Task, &WorldDocs) -> CoreResult<crate::evidence::Evidence>,
) -> CoreResult<ExecResult> {
    let mut outputs: Vec<Val> = Vec::new();
    let mut records: Vec<StepRecord> = Vec::new();
    let mut flows = 0usize;
    let mut ebbs = 0usize;
    for (i, st) in comp.steps.iter().enumerate() {
        let mut ins = Inputs::new();
        let mut edges: Vec<(String, String, Val)> = Vec::new(); // (slot, src_id, val)
        for b in &st.binds {
            let (val, src_id) = resolve_binding(&b.from, &outputs, &comp.params, &comp.steps)?;
            ins.push(&b.slot, val.clone());
            edges.push((b.slot.clone(), src_id, val));
        }
        for (_slot, src_id, val) in &edges {
            // TID-03 息：每步每边一记
            ledger.append(
                "flow",
                JVal::Obj(vec![
                    ("task".into(), JVal::s(&task.id)),
                    ("from".into(), JVal::s(src_id)),
                    ("to".into(), JVal::s(format!("s{i}"))),
                    ("out".into(), JVal::s(hash_val(val)?)),
                ]),
            )?;
            flows += 1;
        }
        let run = registry_get(&st.device)
            .ok_or_else(|| CoreError::new(format!("设备 {} 在铭牌但 Rust 实现缺席（七件之外）", st.device)))?;
        let ctx = Ctx2 { fixture_rel: &task.fixture_rel, fixture_name: &task.fixture_name, world };
        let out = run(&ins, &ctx)?;
        // ONT-24：出口不确定度包络 ≥ 进口包络，违者拒记（RUL preflight-screws §一）
        assert_uncertainty_law(&st.device, &ins, &out)?;
        let unc = match &out.unc {
            None => JVal::Null,
            Some(u) => u.to_jval(),
        };
        records.push(StepRecord {
            step: i,
            device: st.device.clone(),
            in_hash: hash_inputs(&ins)?,
            out_hash: hash_val(&out)?,
        });
        // ONT-22 执行必入账
        ledger.append(
            "dev.record",
            JVal::Obj(vec![
                ("task".into(), JVal::s(&task.id)),
                ("component".into(), JVal::s(&comp.id)),
                ("step".into(), JVal::Int(i as i64)),
                ("device".into(), JVal::s(&st.device)),
                ("in_hash".into(), JVal::s(records.last().unwrap().in_hash.clone())),
                ("out_hash".into(), JVal::s(records.last().unwrap().out_hash.clone())),
                ("uncertainty".into(), unc),
            ]),
        )?;
        outputs.push(out);
        for (slot, src_id, val) in &edges {
            // TID-04 消：消费完回执（consumed 对得上息发出之值）
            let consumed = hash_val(ins.get(slot).expect("槽在场（binds 已入 ins）"))?;
            let accept = consumed == hash_val(val)?;
            ledger.append(
                "ebb",
                JVal::Obj(vec![
                    ("task".into(), JVal::s(&task.id)),
                    ("from".into(), JVal::s(format!("s{i}"))),
                    ("to".into(), JVal::s(src_id)),
                    ("consumed".into(), JVal::s(consumed)),
                    ("accept".into(), JVal::Bool(accept)),
                ]),
            )?;
            ebbs += 1;
        }
    }
    let final_val = outputs.last().expect("steps 非空（加载已验）");
    let verdict = evaluate_accepts(comp, final_val);
    // —— 证据族执法面（EVI-01/02/03；RUL preflight-screws §二）——
    let evd = verifier(comp, task, world)?;      // 独立复算：不调用被验组件
    if !["pass", "fail", "unknown"].contains(&evd.verdict.as_str()) {
        return Err(CoreError::reject(
            "EVI-01",
            format!("证据判值 {:?} 不在三值闭集", evd.verdict),
        ));
    }
    if evd.producer == comp.id || evd.producer == EXECUTOR {
        return Err(CoreError::reject(
            "EVI-02",
            format!(
                "证据生产者 {:?} 是担断言者（{}）或执行者（{}）——生产者不得自证",
                evd.producer, comp.id, EXECUTOR
            ),
        ));
    }
    ledger.append(
        // EVI-03：只存 id＋判定＋生产者，不存复算正文
        "evidence",
        JVal::Obj(vec![
            ("task".into(), JVal::s(&task.id)),
            ("component".into(), JVal::s(&comp.id)),
            ("evidence".into(), JVal::s(&evd.id)),
            ("verdict".into(), JVal::s(&evd.verdict)),
            ("producer".into(), JVal::s(&evd.producer)),
        ]),
    )?;
    let passed = verdict == "pass" && evd.verdict == "pass"; // ONT-23＋EVI-04
    ledger.append(
        "gate",
        JVal::Obj(vec![
            ("task".into(), JVal::s(&task.id)),
            ("component".into(), JVal::s(&comp.id)),
            ("gate".into(), JVal::s(&comp.accepts.gate)),
            ("verdict".into(), JVal::s(&verdict)),
            ("evidence".into(), JVal::s(&evd.id)),
            ("evidence_verdict".into(), JVal::s(&evd.verdict)),
            ("passed".into(), JVal::Bool(passed)),
        ]),
    )?;
    Ok(ExecResult {
        steps: comp.steps.iter().map(|s| s.device.clone()).collect(),
        records,
        flows,
        ebbs,
        gate_name: comp.accepts.gate.clone(),
        verdict,
        passed,
    })
}

/// EVI-02：验收断言的执行者身份（网关执行面；与 Python gateway.EXECUTOR 同值）。
pub const EXECUTOR: &str = "gateway";

/// ONT-24 断言（dev.record 前执法，违者拒接带法源编号）：
/// unc(out(d)) ≥ unc(consumed(d))（逐值包络比较——效应件空输入包络为 0，天然过）。
pub fn assert_uncertainty_law(device: &str, ins: &Inputs, out: &Val) -> CoreResult<()> {
    let env_out = crate::devices::unc_envelope(&out.unc);
    let env_in = crate::devices::inputs_unc_max(ins);
    if env_out < env_in {
        return Err(CoreError::reject(
            "ONT-24",
            format!(
                "{device} 出口不确定度包络 {env_out} < 进口包络 {env_in}（纯设备不缩小不确定度，违者拒记）"
            ),
        ));
    }
    Ok(())
}

/// 执行上下文（devices::Ctx 的别名面——网关内组装，避免泛型传染）。
type Ctx2<'a> = crate::devices::Ctx<'a>;

#[cfg(test)]
mod tests {
    use super::*;

    fn root() -> std::path::PathBuf {
        std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../..")
    }

    #[test]
    fn accepts_declared_dsl() {
        // 声明式口径四判（与 Python evaluate_accepts 同式）：
        // 型不符 fail／空清单 fail（nonempty）／行缺字段 fail／equals 不等 fail
        let comp = Component {
            id: "t".into(),
            world: "card".into(),
            params: vec![("k".into(), Param { ptype: "关键词".into(), value: TVal::Str("铁鸟".into()) })],
            steps: vec![Step {
                device: "search_keyword".into(),
                binds: vec![],
                out: OutDecl { otype: Some("命中列表".into()), fields: vec![] },
                predict: Some("expect:hits".into()),
            }],
            accepts: Accepts {
                gate: "g".into(),
                on_last: AcceptSpec {
                    astype: Some("命中列表".into()),
                    nonempty: Some(true),
                    fields: vec!["file".into(), "pos".into()],
                    equals: None,
                },
            },
        };
        let hit = |file: &str, pos: i64| {
            VData::Map(vec![("file".into(), VData::Str(file.into())), ("pos".into(), VData::Int(pos))])
        };
        let good = Val { vtype: "命中列表".into(), data: VData::List(vec![hit("a", 0), hit("a", 9)]), unc: None };
        assert_eq!(evaluate_accepts(&comp, &good), "pass");
        let empty = Val { vtype: "命中列表".into(), data: VData::List(vec![]), unc: None };
        assert_eq!(evaluate_accepts(&comp, &empty), "fail"); // nonempty
        let wrong_type = Val { vtype: "判定".into(), data: VData::Str("pass".into()), unc: None };
        assert_eq!(evaluate_accepts(&comp, &wrong_type), "fail"); // 型不符
        let no_field = Val { vtype: "命中列表".into(), data: VData::List(vec![VData::Map(vec![
            ("file".into(), VData::Str("a".into())),
        ])]), unc: None };
        assert_eq!(evaluate_accepts(&comp, &no_field), "fail"); // 行缺 pos
        // equals 口径（clock_age_check 形）
        let eq_comp = Component {
            accepts: Accepts {
                gate: "g".into(),
                on_last: AcceptSpec {
                    astype: Some("判定".into()),
                    nonempty: None,
                    fields: vec![],
                    equals: Some(TVal::Str("pass".into())),
                },
            },
            ..comp.clone()
        };
        let pass = Val { vtype: "判定".into(), data: VData::Str("pass".into()), unc: None };
        assert_eq!(evaluate_accepts(&eq_comp, &pass), "pass");
        let fail = Val { vtype: "判定".into(), data: VData::Str("fail".into()), unc: None };
        assert_eq!(evaluate_accepts(&eq_comp, &fail), "fail");
    }

    #[test]
    fn wiring_rejects_with_rule() {
        // 闸可杀：坏装配按法源编号拒接（与 Python check_wiring 同规则集）
        let plates = load_plates(&root()).unwrap();
        let plans = load_plans(&root()).unwrap();
        let base = plans.get("find_card_hits").unwrap().clone();
        // 基线绿
        check_wiring(&base, &plates).unwrap();
        // 边类型不合 → ONT-04
        let mut bad = base.clone();
        bad.steps[1].binds[0].btype = "Text".into();
        assert_eq!(check_wiring(&bad, &plates).unwrap_err().rule.as_deref(), Some("ONT-04"));
        // 口名不对铭牌 → ONT-01
        let mut bad = base.clone();
        bad.steps[2].binds[0].slot = "Textx".into();
        assert_eq!(check_wiring(&bad, &plates).unwrap_err().rule.as_deref(), Some("ONT-01"));
        // 计划排不在册设备 → ONT-15
        let mut bad = base.clone();
        bad.steps[3].device = "find_card".into();
        assert_eq!(check_wiring(&bad, &plates).unwrap_err().rule.as_deref(), Some("ONT-15"));
        // 参数空 → ONT-16
        let mut bad = base.clone();
        bad.params.clear();
        assert_eq!(check_wiring(&bad, &plates).unwrap_err().rule.as_deref(), Some("ONT-16"));
        // 缺验收门 → ONT-17
        let mut bad = base.clone();
        bad.accepts.gate.clear();
        assert_eq!(check_wiring(&bad, &plates).unwrap_err().rule.as_deref(), Some("ONT-17"));
        // 效应件出口字段名不对铭牌（clock_pair 元组口）→ ONT-01
        let mut bad = plans.get("clock_age_check").unwrap().clone();
        bad.steps[0].out.fields[0].0 = "本地钟".into();
        assert_eq!(check_wiring(&bad, &plates).unwrap_err().rule.as_deref(), Some("ONT-01"));
        // 纯件出口型不对铭牌 → ONT-04
        let mut bad = plans.get("clock_age_check").unwrap().clone();
        bad.steps[1].out.otype = Some("钟读数".into());
        assert_eq!(check_wiring(&bad, &plates).unwrap_err().rule.as_deref(), Some("ONT-04"));
    }

    #[test]
    fn uncertainty_law_and_evi02_rejects() {
        // ONT-24：出口包络小于进口包络 → 拒（带法源编号）
        let mut ins = Inputs::new();
        ins.push("读数一", Val { vtype: "钟读数".into(), data: VData::Float(1042.75),
                                unc: Some(VData::Float(0.05)) });
        ins.push("读数二", Val { vtype: "钟读数".into(), data: VData::Float(1000.0),
                                unc: Some(VData::Float(0.001)) });
        let shrunk = Val { vtype: "偏差量".into(), data: VData::Float(42.75), unc: None };
        assert_eq!(assert_uncertainty_law("diff_time", &ins, &shrunk).unwrap_err().rule.as_deref(),
                   Some("ONT-24"));
        let enveloped = Val { vtype: "偏差量".into(), data: VData::Float(42.75),
                              unc: Some(VData::Float(0.05)) };
        assert!(assert_uncertainty_law("diff_time", &ins, &enveloped).is_ok());

        // EVI-02：组件自证（producer＝担断言者）→ exec 拒；网关自证（producer＝executor）同拒
        let plans = load_plans(&root()).unwrap();
        let comp = plans.get("clock_age_check").unwrap().clone();
        let task = Task { id: "T1".into(), fixture_name: "clock".into(),
                          fixture_rel: "py/ironbird/fixtures/clock.toml".into() };
        let fixtures = crate::pcm::load_fixtures(&root()).unwrap();
        let world: WorldDocs = fixtures
            .iter()
            .map(|f| (f.rel.clone(), f.doc.clone()))
            .collect();
        fn self_cert(_c: &Component, _t: &Task, _w: &WorldDocs) -> CoreResult<crate::evidence::Evidence> {
            Ok(crate::evidence::Evidence {
                id: "ev:selfcert".into(), verdict: "pass".into(),
                producer: "clock_age_check".into() })   // producer＝担断言者（组件名）
        }
        let mut led = Ledger::new();
        let err = exec_component(&comp, &task, &world, &mut led, self_cert).unwrap_err();
        assert_eq!(err.rule.as_deref(), Some("EVI-02"));
        // 正装验证器：EVI-01 三值判 pass，事件照序入账（evidence 在 gate 前）
        let mut led2 = Ledger::new();
        let res = exec_component(&comp, &task, &world, &mut led2, crate::evidence::verify).unwrap();
        assert_eq!(res.verdict, "pass");
        assert!(res.passed);
        let kinds: Vec<&str> = led2.events.iter().map(|e| e.etype.as_str()).collect();
        assert!(kinds.contains(&"evidence"));
        assert_eq!(kinds.last(), Some(&"gate"));
    }
}

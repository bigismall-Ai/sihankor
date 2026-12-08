#!/usr/bin/env python3
"""铁鸟 PCM（产品校准监控 PoC）——每批跑标准任务集，量测「法源预测 vs 铁鸟实测」的偏差。

用法：
    python3 py/ironbird/pcm.py            # 跑批：对照→写报告与账本（generated/ironbird/）
    python3 py/ironbird/pcm.py --drill    # 回炉演练：注入→抓到→归因→处置→复验五步入册，再跑批落盘
    python3 py/ironbird/pcm.py --check    # 门禁面：重跑重渲对盘上报告（diff 零）＋账链自洽＋零未处置偏差
退出码：0＝绿；1＝有偏差或有红；2＝用法错或工具异常。
stdout 末行输出单行 JSON（tool/status/detail/forms_pending）。

两侧口径（RUL iron-bird-env §二）：
  · 预测侧＝由法源与夹具机械推出期望事件流：设备序列取装配声明（plans.toml，法源 ONT-10 锚）；
    效应件（open_file／read_bytes／clock_pair）读夹具世界面记录值（记录不重算）；
    纯件（normalize_text／search_keyword／diff_time／threshold_gate）读夹具记录的定值
    （可由法源口径机械算出、造夹具时记录在案）——预测侧不跑任何设备代码。
  · 实测侧＝铁鸟真跑：网关（gateway.py，ONT-03 唯一组合点）照装配执行七件设备，
    事件照潮汐入账（TID-03/04）、每台调用一条 dev.record（ONT-22）、验收挂门（ONT-17/23）。
偏差四分类：序列偏差／哈希偏差／闭合偏差／验收偏差；零偏差也显式写零（D 三规矩：不编造）。
回炉五步制（§四）：注入→抓到→归因→处置→复验，全程入 append-only 回炉账（rework-log.ndjson）。
"""
from __future__ import annotations

import copy
import json
import sys
import tomllib
from pathlib import Path

IRONBIRD = Path(__file__).resolve().parent
# 引导（登记形·R129.1 第二步）：本包的家（设备面）进 sys.path（现布局＝py 面；目标布局＝本设备
# src 面），根一律经引导件取——**不数父目录、不猜布局**。
sys.path.insert(0, str(IRONBIRD.parent))
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
ROOT = boot.repo_root(Path(__file__))
import tide_poc as tp  # noqa: E402  复用同一套哈希链机制

sys.path.insert(0, str(IRONBIRD))
import devices as dev  # noqa: E402
import evidence as evidence_dev  # noqa: E402  独立复算件（预测侧与实测侧同一件出证据）
import gateway as gw  # noqa: E402

GEN = ROOT / "generated" / "ironbird"
REPORT = GEN / "report.md"
LEDGER_FILE = GEN / "ledger.ndjson"
REWORK_LOG = GEN / "rework-log.ndjson"
FIXTURES_DIR = IRONBIRD / "fixtures"

TOOL = "pcm"
KINDS = ("序列", "哈希", "闭合", "验收")
DRILL_STEPS = ("注入", "抓到", "归因", "处置", "复验")


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


# ==========================================================================
# 一、夹具（世界面＋期望面）与标准任务集
# ==========================================================================
def load_fixtures() -> dict:
    out = {}
    for p in sorted(FIXTURES_DIR.glob("*.toml")):
        doc = tomllib.loads(p.read_text(encoding="utf-8"))
        if "card" in doc:
            kind, name = "card", doc["card"]["id"]
        elif "clock" in doc:
            kind, name = "clock", p.stem
        else:
            raise ValueError(f"夹具 {p.name} 既非卡也非钟（缺 card／clock 节）")
        out[name] = {"kind": kind, "doc": doc, "name": name,
                     "rel": f"py/ironbird/fixtures/{p.name}", "path": p}
    if not out:
        raise ValueError(f"夹具目录为空：{FIXTURES_DIR}")
    return out


def build_tasks(plans: dict, fixtures: dict) -> list[dict]:
    """任务集口径：组件 world 对夹具种类，组件×同种夹具逐件全跑（固定夹具目录＝标准任务集）。"""
    tasks = []
    for cname in sorted(plans):
        comp = plans[cname]
        for name in sorted(n for n, fx in fixtures.items() if fx["kind"] == comp["world"]):
            tasks.append({"id": f"T{len(tasks) + 1}", "component": comp,
                          "fixture": fixtures[name], "fixture_name": name,
                          "fixture_rel": fixtures[name]["rel"]})
    if not tasks:
        raise ValueError("任务集为空：组件 world 对不上任何夹具种类")
    return tasks


# ==========================================================================
# 二、预测侧：由法源与夹具机械推出期望事件流（不跑设备）
# ==========================================================================
def predict_step_value(step: dict, task: dict) -> dev.Val:
    src, fx, doc = step["predict"], task["fixture"], task["fixture"]["doc"]
    if src == "world:file":
        val = dev.Val("文件源", {"path": fx["rel"], "name": task["fixture_name"]})
    elif src == "world:raw":
        val = dev.Val("Bytes", {"file": task["fixture_name"],
                                "raw": doc["card"]["raw"].encode("utf-8")})
    elif src == "world:clock":
        c = doc["clock"]
        val = dev.Val("钟读数对", {
            "本地钟读数": c["local"], "原子钟读数": c["atomic"], "对齐偏差": c["offset"]},
            unc={"本地钟读数": c["local_unc"], "原子钟读数": c["atomic_unc"]})
    elif src.startswith("expect:"):
        val = dev.expect_face_value(src, doc, task["fixture_name"])   # 与独立复算件共用一处读法
    else:
        raise ValueError(f"预测侧不认识的口径 {src!r}（闭集：world:file/raw/clock｜expect:normalized/hits/age/verdict）")
    if val.type != step["out"]["type"]:
        raise ValueError(f"{step['device']} 装配出口型 {step['out']['type']!r} 与预测口径 {src} 的形 {val.type!r} 不一致")
    return val


def predict_step_unc(step: dict, task: dict, outputs: dict, params: dict,
                     steps: list) -> dev.Val:
    """预测侧的不确定度口径（ONT-24 与实测同一保守包络，不跑设备代码）：
    效应步＝读世界带来的不确定度（夹具记录）；纯件步＝进口包络（inherit_unc 同式）。
    与 predict_step_value 合并成带 unc 的完整预测值。"""
    data_val = predict_step_value(step, task)
    src = step["predict"]
    if src == "world:clock":
        return data_val                                   # 世界面已带双源不确定度
    unc = 0.0
    for b in step["bind"]:
        val, _src_id = gw.resolve_binding(b["from"], outputs, params, steps)
        unc = max(unc, dev.unc_envelope(val.unc))
    return dev.Val(data_val.type, data_val.data, None if unc == 0 else unc)


def predict_task(task: dict) -> dict:
    """期望事件流：设备序列＋每步进出口哈希（含不确定度随流）＋息消＋证据＋验收判
    ——与实测同构，逐位可比。"""
    comp, steps = task["component"], task["component"]["plan"]
    outputs: dict[int, dev.Val] = {}
    dev_records, flows, ebbs = [], [], []
    for i, st in enumerate(steps):
        out = predict_step_unc(st, task, outputs, comp["param"], steps)
        outputs[i] = out
        ins, edges = {}, []
        for b in st["bind"]:
            val, src_id = gw.resolve_binding(b["from"], outputs, comp["param"], steps)
            ins[b["slot"]] = val
            edges.append((src_id, val))
        for src_id, val in edges:
            flows.append({"task": task["id"], "from": src_id, "to": f"s{i}",
                          "out": dev.hash_val(val)})
        dev_records.append({"task": task["id"], "component": comp["id"], "step": i,
                            "device": st["device"], "in_hash": dev.hash_inputs(ins),
                            "out_hash": dev.hash_val(out), "uncertainty": out.unc})
        for src_id, val in edges:
            ebbs.append({"task": task["id"], "from": f"s{i}", "to": src_id,
                         "consumed": dev.hash_val(val), "accept": True})
    final = outputs[len(steps) - 1]
    verdict = gw.evaluate_accepts(comp, final)
    evd = evidence_dev.verify(comp, task)             # 预测侧证据＝同一独立复算件（不跑设备）
    evidence_payload = {"task": task["id"], "component": comp["id"],
                        "evidence": evd["id"], "verdict": evd["verdict"],
                        "producer": evd["producer"]}
    return {"task": task, "steps": [st["device"] for st in steps],
            "dev_records": dev_records, "flows": flows, "ebbs": ebbs,
            "evidence": evidence_payload,
            "gate": {"task": task["id"], "component": comp["id"],
                     "gate": comp["accepts"]["gate"], "verdict": verdict,
                     "evidence": evd["id"], "evidence_verdict": evd["verdict"],
                     "passed": verdict == "pass" and evd["verdict"] == "pass"},
            "outputs": outputs}


# ==========================================================================
# 三、对照：偏差四分类（序列／哈希／闭合／验收）
# ==========================================================================
def closure_check(flows: list, ebbs: list) -> str | None:
    """息消配对闭合（TID-03/04/05 口径）：逐边一息一消、consumed 对得上、accept 全真。"""
    if len(flows) != len(ebbs):
        return f"息 {len(flows)} 条 ≠ 消 {len(ebbs)} 条"
    fset = {(f["from"], f["to"]): f["out"] for f in flows}
    eset: dict = {}
    for e in ebbs:
        k = (e["to"], e["from"])
        if k in eset:
            return f"边 {k} 重复回执"
        eset[k] = e
    if set(fset) != set(eset):
        return "息消边集不配对"
    for k, out in fset.items():
        if eset[k]["consumed"] != out:
            return f"边 {k} consumed 对不上息发出之值"
        if not eset[k]["accept"]:
            return f"边 {k} accept 假"
    return None


def _value_note(pv: dev.Val, mv: dev.Val) -> str:
    if pv.type == "命中列表" and mv.type == "命中列表":
        return (f"期望 {len(pv.data)} 命中（位 {[h['pos'] for h in pv.data]}），"
                f"实测 {len(mv.data)} 命中（位 {[h['pos'] for h in mv.data]}）")
    return f"期望 {dev.canon_val(pv)[:48]}｜实测 {dev.canon_val(mv)[:48]}"


def compare_task(pred: dict, meas: dict) -> list[dict]:
    out, tid = [], meas["task"]["id"]
    if pred["steps"] != meas["steps"]:
        out.append({"task": tid, "kind": "序列", "where": "计划设备序列",
                    "expected": "→".join(pred["steps"]), "actual": "→".join(meas["steps"]),
                    "note": "装配或执行走了别的设备（法源预测的序列对不上）"})
    for i, (p, m) in enumerate(zip(pred["dev_records"], meas["dev_records"])):
        for field in ("in_hash", "out_hash"):
            if p[field] != m[field]:
                note = ("入口哈希与预测不符（设备消费的值与法源预测不一致）" if field == "in_hash"
                        else _value_note(pred["outputs"][i], meas["outputs"][i]))
                out.append({"task": tid, "kind": "哈希",
                            "where": f"步{i}·{m['device']}·{field}",
                            "expected": p[field], "actual": m[field],
                            "note": note})
    cl = closure_check(meas["flows"], meas["ebbs"])
    if cl is not None:
        out.append({"task": tid, "kind": "闭合", "where": "息消配对",
                    "expected": "逐边一息一消且 consumed 对上、accept 全真", "actual": cl,
                    "note": ""})
    if pred["gate"]["verdict"] != meas["gate"]["verdict"]:
        out.append({"task": tid, "kind": "验收",
                    "where": f"门 {meas['gate']['gate']} 判值",
                    "expected": pred["gate"]["verdict"], "actual": meas["gate"]["verdict"],
                    "note": "实测判值与夹具记录的期望判值不符（EVI-01 判值口径）"})
    if pred["evidence"] != meas["evidence"]:
        out.append({"task": tid, "kind": "验收", "where": "证据引用（EVI-03）",
                    "expected": pred["evidence"], "actual": meas["evidence"],
                    "note": "实测证据与预测侧独立复算不符（证据 id 或判定漂移）"})
    want_passed = (meas["gate"]["verdict"] == "pass"
                   and meas["gate"]["evidence_verdict"] == "pass")
    if meas["gate"]["passed"] != want_passed:
        out.append({"task": tid, "kind": "验收",
                    "where": "ONT-23＋EVI-04 passed⟺门判过∧证据判过",
                    "expected": "门判 pass 且证据判 pass 才过（无证据或非 pass 皆不得过）",
                    "actual": f"verdict={meas['gate']['verdict']} "
                              f"evidence={meas['gate']['evidence_verdict']} "
                              f"passed={meas['gate']['passed']}",
                    "note": ""})
    return out


# ==========================================================================
# 四、网关拒接自证（闸可杀：每道执法都给反例，不自己证明自己）
# ==========================================================================
def _rejects(comp: dict, plates: dict, rule: str) -> bool:
    try:
        gw.check_wiring(comp, plates)
        return False
    except gw.GateReject as e:
        return e.rule == rule


def gateway_selfchecks(plans: dict, plates: dict, tasks: list[dict],
                       meas: list[dict], registry: dict) -> list[tuple[str, bool, str]]:
    out: list[tuple[str, bool, str]] = []
    base = plans["find_card_hits"]

    def rec(name, ok, detail=""):
        out.append((name, bool(ok), str(detail)))

    bad = copy.deepcopy(base)
    bad["plan"][1]["bind"][0]["type"] = "Text"
    rec("闸可杀·边类型不合拒接（ONT-04）", _rejects(bad, plates, "ONT-04"))
    bad = copy.deepcopy(base)
    bad["plan"][2]["bind"][0]["slot"] = "Textx"
    rec("闸可杀·口名不对铭牌拒接（ONT-01）", _rejects(bad, plates, "ONT-01"))
    bad = copy.deepcopy(base)
    bad["plan"][3]["device"] = "find_card"      # 组件不入铭牌（RUL iron-bird-laws §三成例）——正好当反例
    rec("闸可杀·计划排不在册设备拒接（ONT-15）", _rejects(bad, plates, "ONT-15"))
    bad = copy.deepcopy(base)
    bad["param"] = {}
    rec("闸可杀·参数空拒接（ONT-16）", _rejects(bad, plates, "ONT-16"))
    bad = copy.deepcopy(base)
    bad["accepts"] = {}
    rec("闸可杀·缺验收门拒接（ONT-17）", _rejects(bad, plates, "ONT-17"))

    # ONT-23＋EVI-04：真跑一趟「阈值收紧到必 fail」——门判 fail 时即使证据判过也不得过
    clock_task = next(t for t in tasks if t["component"]["id"] == "clock_age_check")
    tight = copy.deepcopy(plans["clock_age_check"])
    tight["param"]["threshold"]["value"] = 40.0   # age 42.75 ≥ 40 → fail
    saved = list(tp.LEDGER)
    res = gw.exec_component(tight, clock_task, registry)
    tp.LEDGER[:] = saved
    rec("闸可杀·fail 判值不得过（ONT-23 真跑；证据判过也救不回）",
        res["gate"]["verdict"] == "fail" and res["gate"]["passed"] is False
        and res["evidence"]["verdict"] == "pass",
        f"verdict={res['gate']['verdict']} evidence={res['evidence']['verdict']} "
        f"passed={res['gate']['passed']}")

    # ONT-24：真跑一趟「出口不确定度缩小」——违者拒记带法源编号
    def _shrink_diff(inputs, _ctx):
        return dev.Val("偏差量", abs(inputs["读数一"].data - inputs["读数二"].data))  # unc=None：吞掉进口不确定度
    bad_reg = dict(registry)
    bad_reg["diff_time"] = _shrink_diff
    saved = list(tp.LEDGER)
    try:
        gw.exec_component(plans["clock_age_check"], clock_task, bad_reg)
        rejected, rule = False, ""
    except gw.GateReject as e:
        rejected, rule = True, e.rule
    tp.LEDGER[:] = saved
    rec("闸可杀·不确定度缩小拒记（ONT-24 真跑：diff_time 吞 0.05 进口包络）",
        rejected and rule == "ONT-24", f"rule={rule}")

    # EVI-02：真跑一趟「组件自证」——证据生产者＝担断言者即拒
    self_cert = lambda comp, task: {"id": "ev:selfcert", "verdict": "pass",
                                    "producer": comp["id"]}
    saved = list(tp.LEDGER)
    try:
        gw.exec_component(plans["clock_age_check"], clock_task, registry,
                          verifier=self_cert)
        rejected, rule = False, ""
    except gw.GateReject as e:
        rejected, rule = True, e.rule
    tp.LEDGER[:] = saved
    rec("闸可杀·组件自证拒（EVI-02 真跑：producer＝担断言者）",
        rejected and rule == "EVI-02", f"rule={rule}")

    events = list(tp.LEDGER)
    if events:
        tampered = copy.deepcopy(events)
        tampered[-1]["payload"]["verdict"] = "unknown"
        rec("闸可杀·账本篡改由链验检出",
            not gw.chain_verify(tampered) and gw.chain_verify(events))
        # R-08（fv 一期）：「只篡 t」样本——prev/hash 全不动、只动行号 t；t 不入
        # 哈希体，链验不查 t 就看不见（五本对齐：t＝行位，查了才同答案）。
        tam_t = copy.deepcopy(events)
        tam_t[-1]["t"] = 99
        rec("闸可杀·只篡 t 也由链验检出（R-08 五本对齐）",
            not gw.chain_verify(tam_t) and gw.chain_verify(events))
    else:
        rec("闸可杀·账本篡改由链验检出", False, "账本为空，无可篡改样本")
    # ONT-22 执行必入账（GRA-02 现算血缘）：search_keyword 三卡任务各一条，一条不多一条不少
    lin = gw.lineage_from_ledger(events, "search_keyword")
    want = sum(1 for m in meas if "search_keyword" in m["steps"])
    rec("闸可杀·执行必入账（ONT-22：血缘现算对表）",
        len(lin) == want and all(r["device"] == "search_keyword" for r in lin),
        f"账上 {len(lin)} 条＝应记 {want} 条")
    # EVI-03：gate 引用的证据 id 必须在账上的证据事件里（指空即红，现算对表）
    evids = {e["payload"]["evidence"] for e in events if e["type"] == "evidence"}
    gates = [e["payload"] for e in events if e["type"] == "gate"]

    def _dangling(gate_list):
        return [g["task"] for g in gate_list if g.get("evidence") not in evids]

    dangling = _dangling(gates)
    forged = copy.deepcopy(gates[0]) if gates else None
    if forged is not None:
        forged["evidence"] = "ev:" + "f" * 16                 # 伪造指空 id
    rec("闸可杀·证据指空即红（EVI-03 引用完整性：gate 证据 id 对回账上证据事件）",
        not dangling and bool(gates) and _dangling([forged]) != [],
        f"指空={dangling}；账上证据 {len(evids)} 份／gate {len(gates)} 道")
    # EVI-01：独立复算件只出三值；铭牌在场三格齐（NPL-01）
    verdicts = {m["evidence"]["verdict"] for m in meas}
    rec("证据三值闭集（EVI-01：独立复算只出 pass/fail/unknown）",
        verdicts <= {"pass", "fail", "unknown"}, str(sorted(verdicts)))
    rec("独立复算件铭牌在场三格齐（NPL-01，RUL preflight-screws）",
        all(ok for _, ok, _ in evidence_dev.attest_plate()),
        "；".join(d for _, ok, d in evidence_dev.attest_plate() if not ok))
    return out


# ==========================================================================
# 五、源指纹与批源事件
# ==========================================================================
def source_fingerprints() -> dict:
    plates = tp.sha16(dev.PLATES_PATH.read_text(encoding="utf-8"))
    plans = tp.sha16((IRONBIRD / "plans.toml").read_text(encoding="utf-8"))
    devices = tp.sha16((IRONBIRD / "devices.py").read_text(encoding="utf-8"))
    gateway_ = tp.sha16((IRONBIRD / "gateway.py").read_text(encoding="utf-8"))
    evidence_ = tp.sha16((IRONBIRD / "evidence.py").read_text(encoding="utf-8"))
    fixtures = {n: tp.sha16(fx["path"].read_text(encoding="utf-8"))
                for n, fx in sorted(load_fixtures().items())}
    joined = "|".join([plates, plans, devices, gateway_, evidence_, *fixtures.values()])
    return {"plates": plates, "plans": plans, "devices": devices,
            "gateway": gateway_, "evidence": evidence_,
            "fixtures": fixtures, "ironbird": tp.sha16(joined)}


# ==========================================================================
# 六、跑批
# ==========================================================================
def run_batch(registry: dict | None = None) -> dict:
    fixtures = load_fixtures()
    plans = gw.load_plans()
    plates = dev.load_plates()
    registry = registry or dev.build_registry()
    tasks = build_tasks(plans, fixtures)
    tp.LEDGER.clear()
    src = source_fingerprints()
    tp.append_event("batch", {"ironbird": src["ironbird"], "plates": src["plates"],
                              "plans": src["plans"], "devices": src["devices"],
                              "gateway": src["gateway"], "evidence": src["evidence"],
                              "fixtures": src["fixtures"],
                              "tasks": [t["id"] for t in tasks]})
    preds = [predict_task(t) for t in tasks]
    meas = [gw.exec_component(t["component"], t, registry) for t in tasks]
    deviations = [d for p, m in zip(preds, meas) for d in compare_task(p, m)]
    attests = dev.attest_all(registry, fixtures)
    selfchecks = gateway_selfchecks(plans, plates, tasks, meas, registry)
    ledger_text = gw.serialize_ledger()
    b = {"tasks": tasks, "preds": preds, "meas": meas, "deviations": deviations,
         "attests": attests, "selfchecks": selfchecks, "src": src,
         "ledger_text": ledger_text,
         "ledger_head": tp.ledger_hash() if tp.LEDGER else tp.GENESIS}
    b["report"] = render_report(b)
    return b


def green(b: dict) -> bool:
    return (not b["deviations"]
            and all(ok for _, ok, _ in b["attests"])
            and all(ok for _, ok, _ in b["selfchecks"]))


def write_outputs(b: dict) -> None:
    GEN.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(b["report"], encoding="utf-8")
    LEDGER_FILE.write_text(b["ledger_text"], encoding="utf-8")


# ==========================================================================
# 七、回炉账（append-only 哈希链，复用 tide_poc 机制）
# ==========================================================================
def load_rework() -> list[dict]:
    if not REWORK_LOG.exists():
        return []
    return [json.loads(ln) for ln in
            REWORK_LOG.read_text(encoding="utf-8").splitlines() if ln.strip()]


def append_rework(round_no: int, steps: list[tuple[str, dict]]) -> None:
    events = load_rework()
    tp.LEDGER.clear()
    tp.LEDGER.extend(events)
    for name, payload in steps:
        tp.append_event("drill", {"round": round_no, "step": name, **payload})
    GEN.mkdir(parents=True, exist_ok=True)
    REWORK_LOG.write_text(gw.serialize_ledger(), encoding="utf-8")


def rework_rounds() -> list[dict]:
    """回炉账折成轮：轮号→五步（缺口即红：五步制缺一不可）。"""
    rounds: dict[int, dict] = {}
    for e in load_rework():
        p = e["payload"]
        rounds.setdefault(p["round"], {})[p["step"]] = p
    return [rounds[k] for k in sorted(rounds)]


def rework_problems() -> list[str]:
    out = []
    events = load_rework()
    if events and not gw.chain_verify(events):
        out.append("回炉账哈希链断（被改或伪造）")
    for r in rework_rounds():
        n = next((k for k, v in r.items()), None)
        missing = [s for s in DRILL_STEPS if s not in r]
        if missing:
            out.append(f"第 {r[n].get('round')} 轮缺步 {missing}（五步制缺一不可）")
        elif r["复验"].get("deviations") != 0:
            out.append(f"第 {r[n].get('round')} 轮复验未归零（未处置偏差）")
    return out


# ==========================================================================
# 八、报告渲染（D 三规矩：两渲字节同、不回流、不编造——零偏差如实写零）
# ==========================================================================
def _h8(x: str | None) -> str:
    return "∅" if x is None else x[:8]


def render_report(b: dict) -> str:
    dev_calls = sum(len(m["steps"]) for m in b["meas"])
    flows = sum(len(m["flows"]) for m in b["meas"])
    ebbs = sum(len(m["ebbs"]) for m in b["meas"])
    by_kind = {k: sum(1 for d in b["deviations"] if d["kind"] == k) for k in KINDS}
    L = [f"<!-- source: ironbird@{b['src']['ironbird']} · ledger@{b['ledger_head']} -->",
         "# 铁鸟 PCM 偏差对照报告（生成物，勿手改）", "",
         f"一句话结论：{len(b['tasks'])} 任务、{dev_calls} 台次设备调用，"
         f"偏差 {len(b['deviations'])}（序列 {by_kind['序列']}／哈希 {by_kind['哈希']}"
         f"／闭合 {by_kind['闭合']}／验收 {by_kind['验收']}）——"
         + ("本批零偏差，如实写零。" if not b["deviations"] else "有偏差，逐条归因见 §二。"), "",
         "## 批源指纹（源哈希）", "",
         f"- 铭牌 device-plates.toml：`{b['src']['plates']}`（七件＋独立复算件，RUL iron-bird-laws／preflight-screws）",
         f"- 计划 py/ironbird/plans.toml：`{b['src']['plans']}`（两件组件，ONT-10 三件齐）",
         f"- 设备 py/ironbird/devices.py：`{b['src']['devices']}`｜网关 py/ironbird/gateway.py：`{b['src']['gateway']}`",
         f"- 证据件 py/ironbird/evidence.py：`{b['src']['evidence']}`（independent_verifier，RUL preflight-screws）",
         "- 夹具：" + "、".join(f"{n}@`{h[:8]}`" for n, h in b["src"]["fixtures"].items()),
         f"- 铁鸟账本 generated/ironbird/ledger.ndjson：head `{b['ledger_head']}`"
         f"（事件 {len(b['ledger_text'].splitlines())} 条，哈希链复用 tide_poc 机制）", ""]

    L += ["## 一、逐任务对照（步骤序列／每步哈希／息消配对／验收判定）", ""]
    for p, m in zip(b["preds"], b["meas"]):
        t = m["task"]
        seq_ok = "一致" if p["steps"] == m["steps"] else "不一致（序列偏差）"
        L.append(f"### {t['id']} {t['component']['id']} · {t['fixture_name']}")
        L.append("")
        L.append(f"- 步骤序列：期望 {'→'.join(p['steps'])}｜实测 {seq_ok}（{len(m['steps'])} 台设备）")
        L.append("")
        L.append("| 步 | 设备 | in 期望/实测 | out 期望/实测 | 判 |")
        L.append("|---|---|---|---|---|")
        for i, (pr, mr) in enumerate(zip(p["dev_records"], m["dev_records"])):
            ok = (pr["in_hash"] == mr["in_hash"] and pr["out_hash"] == mr["out_hash"])
            L.append(f"| {i} | {mr['device']} | {_h8(pr['in_hash'])}/{_h8(mr['in_hash'])} "
                     f"| {_h8(pr['out_hash'])}/{_h8(mr['out_hash'])} | {'同' if ok else '偏差'} |")
        cl = closure_check(m["flows"], m["ebbs"])
        L.append("")
        L.append(f"- 息消配对：息 {len(m['flows'])}／消 {len(m['ebbs'])}——"
                 + ("逐边闭合、consumed 对上、accept 全真" if cl is None else f"不闭合：{cl}"))
        unc_note = ""
        clock_rec = next((r for r in m["dev_records"] if r["uncertainty"]), None)
        if clock_rec is not None:
            u = clock_rec["uncertainty"]
            unc_note = (f"；clock_pair 双源不确定度随值入账"
                        f"（本地 ±{u['本地钟读数']}、原子 ±{u['原子钟读数']}，记录不重算）"
                        f"并沿 diff_time→threshold_gate 保守包络传播（本地包络 "
                        f"{max(u['本地钟读数'], u['原子钟读数'])} 一路随流，ONT-24 执法）")
        L.append(f"- 证据：`{m['evidence']['evidence'][:11]}…`｜判定 {m['evidence']['verdict']}"
                 f"｜producer {m['evidence']['producer']}"
                 f"（EVI-03：账面只存 id 与判定，不存正文；独立复算自夹具期望面，不调组件）")
        L.append(f"- 验收：门 {m['gate']['gate']}｜期望 {p['gate']['verdict']}｜"
                 f"实测 {m['gate']['verdict']}｜证据判 {m['gate']['evidence_verdict']}｜"
                 f"passed={'是' if m['gate']['passed'] else '否'}"
                 f"（ONT-23＋EVI-04：门判过且证据判过才过）{unc_note}")
        L.append("")

    L += ["## 二、偏差量化与归因", "",
          f"- 总偏差 {len(b['deviations'])}：序列 {by_kind['序列']}／哈希 {by_kind['哈希']}"
          f"／闭合 {by_kind['闭合']}／验收 {by_kind['验收']}。"]
    if not b["deviations"]:
        L.append("- 本批零偏差——预测侧与实测侧逐任务逐位对上；零偏差显式写零，不编造。")
    else:
        for d in b["deviations"]:
            L.append(f"- 【{d['kind']}】{d['task']} {d['where']}："
                     f"期望 {_h8(d['expected']) if d['kind'] == '哈希' else d['expected']}"
                     f"／实测 {_h8(d['actual']) if d['kind'] == '哈希' else d['actual']}"
                     + (f"｜{d['note']}" if d["note"] else ""))
    L.append("")

    L += ["## 三、设备自证（七件各证铭牌 spec；登记门与纯性最小面）", ""]
    for name, ok, detail in b["attests"]:
        L.append(f"- [{'PASS' if ok else 'FAIL'}] {name}" + (f"｜{detail}" if detail and not ok else ""))
    L.append("")

    L += ["## 四、网关拒接自证（闸可杀：每道执法给反例）", ""]
    for name, ok, detail in b["selfchecks"]:
        L.append(f"- [{'PASS' if ok else 'FAIL'}] {name}" + (f"｜{detail}" if detail and not ok else ""))
    L.append("")

    L += ["## 五、证据节（EVI 执法面：独立复算×验收吃证据，RUL preflight-screws §二）", ""]
    for m in b["meas"]:
        e = m["evidence"]
        L.append(f"- {m['task']['id']} {m['task']['component']['id']}："
                 f"`{e['evidence']}`｜判定 {e['verdict']}｜producer {e['producer']}"
                 f"｜门吃证据：verdict {m['gate']['verdict']} ∧ 证据 {m['gate']['evidence_verdict']}"
                 f" → passed={'是' if m['gate']['passed'] else '否'}")
    L.append("- 负例双证见 §四：组件自证（producer＝担断言者）拒（EVI-02）；gate 证据指空即红（EVI-03）。")
    L.append("")

    L += ["## 六、回炉记录（append-only：generated/ironbird/rework-log.ndjson）", ""]
    rounds = rework_rounds()
    if not rounds:
        L.append("- 尚无回炉轮（本批未演练；--drill 走五步制入账）。")
        L.append("")
    for r in rounds:
        no = next(iter(r.values()))["round"]
        L.append(f"### 第 {no} 轮（{r['注入'].get('型', '实现漂移型')}）")
        L.append("")
        for s in DRILL_STEPS:
            p = r[s]
            body = {k: v for k, v in p.items() if k not in ("round", "step")}
            L.append(f"{DRILL_STEPS.index(s) + 1}. **{s}**：{json.dumps(body, ensure_ascii=False)}")
        L.append("")

    L += ["## 七、限度（如实报，不夸口）", "",
          "- 铁鸟是 PoC 级模拟：地面联试不接真活；效应件读夹具非真 IO"
          "（open_file／read_bytes 读夹具数据件，payload 即字节源）；clock_pair 读夹具双源，非真钟。",
          "- 不确定度随值传播并受 ONT-24 保守下界执法（出口包络 ≥ 进口包络）；"
          "传播公式未立——设备侧取进口包络＝满足律的最小选择，候真实不确定度数据再修法"
          "（RUL preflight-screws §一，修订 RUL iron-bird-env §五对应条目）。",
          "- 预测侧的纯件定值来自夹具记录（造夹具时机械算出并独立核验），预测侧不跑设备代码。",
          "- 独立复算件只验「期望面满足门判据」，不重跑组件；组件本值的对表仍靠 §一 哈希对照"
          "（证据的独立性边界见 RUL preflight-screws §二）。",
          "- pure(x) 正式定义候办（THM-04 传播律先行；自证以「纯件两跑同输出」最小口径执行）。",
          "- 环境与口径全录：core/law/rulings/iron-bird-env.md；本批三螺丝：core/law/rulings/preflight-screws.md。", ""]
    return "\n".join(L) + "\n"


# ==========================================================================
# 九、命令面
# ==========================================================================
def cmd_run() -> int:
    b = run_batch()
    write_outputs(b)
    _print_summary(b)
    return emit("ok" if green(b) else "reject",
                {"tasks": len(b["tasks"]), "deviations": len(b["deviations"]),
                 "by_kind": {k: sum(1 for d in b["deviations"] if d["kind"] == k) for k in KINDS},
                 "attest_red": [n for n, ok, _ in b["attests"] if not ok],
                 "selfcheck_red": [n for n, ok, _ in b["selfchecks"] if not ok],
                 "ledger_head": b["ledger_head"],
                 "report": str(REPORT.relative_to(ROOT))},
                0 if green(b) else 1)


def _print_summary(b: dict) -> None:
    dev_calls = sum(len(m["steps"]) for m in b["meas"])
    print(f"  任务 {len(b['tasks'])}｜设备调用 {dev_calls} 台次｜"
          f"偏差 {len(b['deviations'])}｜自证红 {sum(1 for _, ok, _ in b['attests'] if not ok)}"
          f"｜拒接自证红 {sum(1 for _, ok, _ in b['selfchecks'] if not ok)}")
    print(f"  账本 head {b['ledger_head']}｜报告 {REPORT.relative_to(ROOT)}")


def cmd_drill() -> int:
    """回炉演练五步制（RUL iron-bird-env §四）：实现漂移型首轮。"""
    round_no = len(rework_rounds()) + 1
    # 1 注入：把 search_keyword 换成行为漂移变体（夹具 card-c 埋了它抓不到的写法：关键词压最末一位）
    drift = dev.DRIFT_VARIANTS["search_keyword"]
    inject = {"型": "实现漂移型", "device": "search_keyword", "variant": "dev_search_keyword_drift",
              "漂移点": "扫描上界少一（off-by-one）——夹具 card-c 把关键词压在正文最末一位（位 14），该写法漂移件抓不到"}
    bd = run_batch(registry=dev.build_registry({"search_keyword": drift}))
    # 2 抓到：演练跑批（不落盘）——偏差与自证红如实收数
    caught = {"deviations": len(bd["deviations"]),
              "by_kind": {k: sum(1 for d in bd["deviations"] if d["kind"] == k) for k in KINDS},
              "attest_red": [n for n, ok, _ in bd["attests"] if not ok],
              "逐条": [{"task": d["task"], "kind": d["kind"], "where": d["where"],
                        "note": d["note"]} for d in bd["deviations"]]}
    if not caught["deviations"]:
        return emit("reject", {"drill": "注入未被抓到——演练失效（预测侧或对照面有洞）"}, 1)
    # 3 归因：定性＝设备实现与铭牌 spec 不符（不是法源错、不是夹具错）
    cause = {"定性": "设备实现与铭牌 spec 不符（铭牌 spec：机械字面匹配＝全部字面出现；漂移件漏末位命中）",
             "涉法源": "core/law/device-plates.toml 的 search_keyword 行（RUL iron-bird-laws §三）——法源与夹具无涉",
             "证据": [f"{d['task']}·{d['where']}（{d['note']}）" for d in bd["deviations"]]}
    # 4 处置：修设备实现（不是改法、不是改夹具）
    fix = {"处置": "修设备实现——恢复铭牌 spec 的全区间左到右不重叠扫描（devices.dev_search_keyword）",
           "零改动面": "法源（公理/公式/铭牌）、组件装配册、夹具一律零改动",
           "回炉通道": "实现漂移走「修设备」正门；法源错才走誊写→公式→潮汐改法通道（本轮不涉）"}
    # 5 复验：干净注册表复跑全任务集
    b2 = run_batch()
    reverify = {"deviations": len(b2["deviations"]),
                "by_kind": {k: sum(1 for d in b2["deviations"] if d["kind"] == k) for k in KINDS},
                "attest_red": [n for n, ok, _ in b2["attests"] if not ok],
                "selfcheck_red": [n for n, ok, _ in b2["selfchecks"] if not ok],
                "ledger_head": b2["ledger_head"]}
    append_rework(round_no, [("注入", inject), ("抓到", caught), ("归因", cause),
                             ("处置", fix), ("复验", reverify)])
    b2["report"] = render_report(b2)      # 回炉账入册后重渲（回炉记录进报告）
    write_outputs(b2)
    print(f"  回炉第 {round_no} 轮（实现漂移型）：注入→抓到 {caught['deviations']} 偏差"
          f"→归因→修设备→复验 {reverify['deviations']} 偏差")
    _print_summary(b2)
    ok = green(b2) and reverify["deviations"] == 0
    return emit("ok" if ok else "reject",
                {"round": round_no, "caught": caught["deviations"],
                 "reverify": reverify["deviations"], "ledger_head": b2["ledger_head"]},
                0 if ok else 1)


def cmd_check() -> int:
    problems: list[str] = []
    b = run_batch()
    if not REPORT.is_file():
        problems.append(f"缺报告 {REPORT.relative_to(ROOT)}（先跑 python3 py/ironbird/pcm.py）")
    else:
        disk = REPORT.read_text(encoding="utf-8")
        if disk != b["report"]:
            problems.append("报告不新鲜（重渲 diff 非零——手改过或未随源重渲）")
        if disk != render_report(b):
            problems.append("报告渲染不确定（两渲字节不同）")
    if not LEDGER_FILE.is_file():
        problems.append(f"缺账本 {LEDGER_FILE.relative_to(ROOT)}")
    else:
        disk_led = LEDGER_FILE.read_text(encoding="utf-8")
        if disk_led != b["ledger_text"]:
            problems.append("账本不新鲜（重跑产出与盘上不一致）")
        events = [json.loads(ln) for ln in disk_led.splitlines() if ln.strip()]
        if not gw.chain_verify(events):
            problems.append("账本哈希链断（被改或伪造）")
    problems += rework_problems()
    if b["deviations"]:
        problems.append(f"当前批偏差 {len(b['deviations'])} 条未处置（零未处置偏差是门条件）")
    red_attest = [n for n, ok, _ in b["attests"] if not ok]
    if red_attest:
        problems.append(f"设备自证红 {len(red_attest)} 项")
    red_gate = [n for n, ok, _ in b["selfchecks"] if not ok]
    if red_gate:
        problems.append(f"网关拒接自证红 {len(red_gate)} 项")
    _print_summary(b)
    for p in problems:
        print(f"  [RED] {p}")
    print(f"  门禁面：{'绿' if not problems else '红'}（重渲 diff 零＋账链自洽＋零未处置偏差）")
    return emit("ok" if not problems else "reject",
                {"problems": problems, "deviations": len(b["deviations"]),
                 "ledger_head": b["ledger_head"]},
                0 if not problems else 1)


def main(argv: list[str]) -> int:
    try:
        if not argv:
            return cmd_run()
        if argv == ["--drill"]:
            return cmd_drill()
        if argv == ["--check"]:
            return cmd_check()
        return emit("usage", "pcm.py [--drill | --check]", 2)
    except (OSError, ValueError, KeyError, tomllib.TOMLDecodeError) as e:
        return emit("error", f"{type(e).__name__}: {e}", 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

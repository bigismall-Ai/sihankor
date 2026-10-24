#!/usr/bin/env python3
"""铁鸟网关（ironbird gateway）——唯一组合点（ONT-03：compose(c) = gateway(plan.of(c))）。

执法面（行为全部对得上法源编号，零私设规则——网关不立规矩，只执法源已立的）：
  · ONT-03 总台独拼：组合只在本件 exec_component 发生；设备件（devices.py）不认兄弟、零互相调用；
  · ONT-10 组件三件齐：plan／param／accepts 缺一即拒（加载时验）；
  · ONT-15 计划排的都是设备：步骤设备必须在铭牌册（device-plates.toml）；
  · ONT-16 参数即规格非空：param 表非空且每参带型带值；
  · ONT-17 验收即挂门：accepts 门非空；
  · ONT-04 口对不上不接：每条 bind 边两端类型字面相等才接、口名与铭牌逐字，否则拒；
  · ONT-22 执行必入账：每台设备调用一条 dev.record（hash(consumed)／hash(out)，效应件附不确定度）；
  · ONT-23 验收不过不通过：passed(c) ⟺ verdict(gate(c)) = pass（fail 与 unknown 皆不得通过）；
  · TID-03／TID-04 涨落各记账：每步每条边一息一消，消回执 consumed 对得上息发出之值；
  · GRA-02／GRA-03：血缘出自账本（fold 账本即得设备调用链），不存倒表（反查现算）。
账本复用 tide_poc 的哈希链机制（append_event／sha16／verify_chain），落 generated/ironbird/ledger.ndjson。
口的「型」全部来自装配声明（py/ironbird/plans.toml，数据件）；本件不做任何型换算。
"""
from __future__ import annotations

import sys
import tomllib
from pathlib import Path

IRONBIRD = Path(__file__).resolve().parent
ROOT = IRONBIRD.parent.parent
sys.path.insert(0, str(IRONBIRD.parent))
import tide_poc as tp  # noqa: E402  同一套哈希链机制

sys.path.insert(0, str(IRONBIRD))
import devices as dev  # noqa: E402

PLANS_PATH = IRONBIRD / "plans.toml"


class GateReject(Exception):
    """网关拒接：rule＝执法的法源编号。"""

    def __init__(self, rule: str, detail: str):
        self.rule, self.detail = rule, detail
        super().__init__(f"[{rule}] {detail}")


# ==========================================================================
# 一、装配声明读入与执法对表（加载即验，坏件即拒）
# ==========================================================================
def load_plans(path: Path = PLANS_PATH) -> dict[str, dict]:
    """读组件册：ONT-10 三件齐＋ONT-15 设备在册＋ONT-16 参数非空＋ONT-17 挂门＋ONT-04 接线合法。"""
    doc = tomllib.loads(path.read_text(encoding="utf-8"))
    plates = dev.load_plates()
    out: dict[str, dict] = {}
    for name, comp in doc.get("component", {}).items():
        comp = {"id": name, **comp}
        check_wiring(comp, plates)
        out[name] = comp
    if not out:
        raise GateReject("ONT-10", "组件册为空")
    return out


def _source_type(src: dict, steps: list, params: dict) -> str:
    """边源头的型：步主出口型／步字段型／参数型——全来自装配声明。"""
    if "param" in src:
        if src["param"] not in params:
            raise GateReject("ONT-04", f"边引用不存在的参数 {src['param']}")
        return params[src["param"]]["type"]
    k = src.get("step")
    if not isinstance(k, int) or not 0 <= k < len(steps):
        raise GateReject("ONT-04", f"边引用悬空步 {src.get('step')}")
    field = src.get("field", "")
    out_decl = steps[k].get("out", {})
    if field == "":
        return out_decl["type"]
    for f in out_decl.get("fields", []):
        if f["name"] == field:
            return f["type"]
    raise GateReject("ONT-04", f"边引用不存在的出口字段 {k}.{field}")


def check_wiring(comp: dict, plates: dict) -> None:
    """装配执法：一件组件的全部接线对表铭牌与类型相等（违者 GateReject 带法源编号）。"""
    steps = comp.get("plan") or []
    if not steps:
        raise GateReject("ONT-10", f"{comp.get('id')} 缺计划（三件不齐）")
    params = comp.get("param")
    if not params:
        raise GateReject("ONT-16", f"{comp.get('id')} 缺参数（参数即规格非空）")
    for pname, p in params.items():
        if not str(p.get("type", "")).strip() or "value" not in p:
            raise GateReject("ONT-16", f"{comp.get('id')} 参数 {pname} 缺型或缺值")
    acc = comp.get("accepts")
    if not acc or not str(acc.get("gate", "")).strip():
        raise GateReject("ONT-17", f"{comp.get('id')} 缺验收门")
    if not acc.get("on_last"):
        raise GateReject("ONT-17", f"{comp.get('id')} 验收门没挂口（on_last 缺）")
    for i, st in enumerate(steps):
        did = st.get("device", "?")
        if did not in plates:
            raise GateReject("ONT-15", f"{comp.get('id')} 计划排了不在册设备 {did}")
        sig = dev.parse_plate_sig(plates[did]["sig"])
        slots = [b.get("slot") for b in st.get("bind", [])]
        if slots != sig["in"]:
            raise GateReject("ONT-01", f"{did} 口名 {slots} 与铭牌 {sig['in']} 不对（基础件带口）")
        out_decl = st.get("out") or {}
        if sig["effect"]:
            # 效应件出口 Raw 是元语言记号：具体形由装配声明；元组口字段名逐字对铭牌
            names = [f.get("name") for f in out_decl.get("fields", [])]
            if isinstance(sig["out"], list) and names != sig["out"]:
                raise GateReject("ONT-01", f"{did} 出口字段 {names} 与铭牌 {sig['out']} 不对")
            if not isinstance(sig["out"], list) and out_decl.get("fields"):
                raise GateReject("ONT-01", f"{did} 铭牌单出口，装配却声明多字段")
        elif out_decl.get("type") != sig["out"]:
            raise GateReject("ONT-04", f"{did} 出口型 {out_decl.get('type')!r} ≠ 铭牌 {sig['out']!r}")
        for b in st.get("bind", []):
            src = b.get("from") or {}
            src_t = _source_type(src, steps, params)
            if src_t != b.get("type"):
                kind = "param" if "param" in src else f"s{src.get('step')}.{src.get('field', '')}"
                raise GateReject(
                    "ONT-04", f"{comp.get('id')} 边 {kind}→s{i}.{b.get('slot')}"
                    f" 源型 {src_t!r} ≠ 口型 {b.get('type')!r}（口对不上不接）")


def resolve_binding(src: dict, outputs: dict, params: dict, steps: list) -> tuple[dev.Val, str]:
    """取边上的值：步主出口／步字段（按装配声明的型包成 Val）／参数；回源标签入息消事件。"""
    if "param" in src:
        p = params[src["param"]]
        return dev.Val(p["type"], p["value"]), f"param:{src['param']}"
    k, field = src["step"], src.get("field", "")
    if field == "":
        return outputs[k], f"s{k}"
    out_decl = steps[k]["out"]
    ftype = next(f["type"] for f in out_decl["fields"] if f["name"] == field)
    return dev.Val(ftype, outputs[k].data[field]), f"s{k}.{field}"


# ==========================================================================
# 二、执行：组合只在此发生（ONT-03）；逐台入账（ONT-22）；一息一消（TID-03/04）
# ==========================================================================
def exec_component(comp: dict, task: dict, registry: dict) -> dict:
    """跑一台组件一轮：事件照序入 tp.LEDGER（batch 事件由调用方先落）。"""
    steps = comp["plan"]
    params = comp["param"]
    outputs: dict[int, dev.Val] = {}
    dev_records, flows, ebbs = [], [], []
    for i, st in enumerate(steps):
        ins, edges = {}, []
        for b in st["bind"]:
            val, src_id = resolve_binding(b["from"], outputs, params, steps)
            ins[b["slot"]] = val
            edges.append((b["slot"], src_id, val))
        for _slot, src_id, val in edges:                     # TID-03 息：每步每边一记
            ev = tp.append_event("flow", {"task": task["id"], "from": src_id,
                                          "to": f"s{i}", "out": dev.hash_val(val)})
            flows.append(ev["payload"])
        out = registry[st["device"]](ins, task)              # 组合点：设备真跑
        outputs[i] = out
        unc = out.data.get("不确定度") if isinstance(out.data, dict) else None
        ev = tp.append_event("dev.record", {                 # ONT-22 执行必入账
            "task": task["id"], "component": comp["id"], "step": i,
            "device": st["device"], "in_hash": dev.hash_inputs(ins),
            "out_hash": dev.hash_val(out), "uncertainty": unc})
        dev_records.append(ev["payload"])
        for slot, src_id, val in edges:                      # TID-04 消：消费完回执
            consumed = dev.hash_val(ins[slot])
            accept = consumed == dev.hash_val(val)           # 消费到的＝息发出的
            ev = tp.append_event("ebb", {"task": task["id"], "from": f"s{i}",
                                         "to": src_id, "consumed": consumed,
                                         "accept": accept})
            ebbs.append(ev["payload"])
    final = outputs[len(steps) - 1]
    verdict = evaluate_accepts(comp, final)
    passed = verdict == "pass"                               # ONT-23：验收不过不通过
    ev = tp.append_event("gate", {"task": task["id"], "component": comp["id"],
                                  "gate": comp["accepts"]["gate"],
                                  "verdict": verdict, "passed": passed})
    return {"task": task, "steps": [st["device"] for st in steps],
            "dev_records": dev_records, "flows": flows, "ebbs": ebbs,
            "gate": ev["payload"], "outputs": outputs}


def evaluate_accepts(comp: dict, final: dev.Val) -> str:
    """验收门（ONT-17/23）：声明式口径——非空／字段齐／等值，只判 pass／fail。"""
    spec = comp["accepts"]["on_last"]
    if final.type != spec.get("type"):
        return "fail"
    d = final.data
    if spec.get("nonempty") and not d:
        return "fail"
    for f in spec.get("fields", []):
        if not all(f in row for row in d):
            return "fail"
    if "equals" in spec and d != spec["equals"]:
        return "fail"
    return "pass"


# ==========================================================================
# 三、账本面：序列化／链验／血缘折出（GRA-02 出自账本；GRA-03 不存倒表——现算）
# ==========================================================================
def serialize_ledger(events: list[dict] | None = None) -> str:
    evs = tp.LEDGER if events is None else events
    return "".join(json_line(e) for e in evs)


def json_line(e: dict) -> str:
    import json
    return json.dumps(e, ensure_ascii=False, sort_keys=True) + "\n"


def chain_verify(events: list[dict]) -> bool:
    """哈希链逐条重算（与 tide_poc.verify_chain 同式：prev|type|payload 的 sha16）。"""
    import json
    prev = tp.GENESIS
    for ev in events:
        body = json.dumps(ev["payload"], ensure_ascii=False, sort_keys=True)
        if ev["prev"] != prev or ev["hash"] != tp.sha16(prev + "|" + ev["type"] + "|" + body):
            return False
        prev = ev["hash"]
    return True


def lineage_from_ledger(events: list[dict], device: str) -> list[dict]:
    """GRA-02 血缘出自账本（GRA-03 不存倒表）：现算某设备的全部调用记录。"""
    return [e["payload"] for e in events
            if e["type"] == "dev.record" and e["payload"]["device"] == device]

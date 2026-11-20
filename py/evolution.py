#!/usr/bin/env python3
"""触发器（evolution）——巡检二级制＋优先级仲裁＋容量阀＋涉法只建议＋idle 合法态。

用法：
    python3 py/evolution.py patrol [--dry-run] [--dispatch] [--root <dir>]   # 巡检→仲裁→产建议单
    python3 py/evolution.py queue  [--root <dir>]                            # 建议队列现势＋容量余量
    python3 py/evolution.py --selftest                                       # 负例自证
退出码：0＝绿；1＝有红；2＝用法错。
stdout 末行输出单行 JSON（tool/status/detail/forms_pending）。

判据住 core/law/evolution-policy.toml（巡检源闭集／严重度与优先级映射／容量阀两参／
涉法前缀闭集／建议单骨架模板）；本件只求值，代码零私设规则。

纪律（照本仓红线下规矩）：
  · 二级制：唤醒→巡检读病灶聚合→有病灶且过仲裁→产出派单建议单；无病灶＝零建议零派单
    （idle 是合法态，不判红）——「自动推进」的一切发车形态在无病灶时被结构性禁止。
  · 容量阀：窗口内超限→建议照产、dispatch 拒并如实报「容量满」（不静默、不降级）。
  · 涉法只建议：判据侧件涉法病灶只产建议，永不自动派单（升级人裁）。
  · 幂等：建议单带病灶指纹；同日重入不产重复建议。
  · 真派单走 taskbook dispatch（完整验收链——lint 硬闸不降级）。
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import tempfile
import tomllib
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOL = "evolution"
POLICY_REL = "core/law/evolution-policy.toml"

REQUIRED_SECTIONS = ("schema", "patrol", "arbitration", "capacity", "guardrails", "suggestion")


class EvolutionError(Exception):
    """触发器面的红（失败关闭，不猜、不默认）。"""


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha16(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def canon(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


# ==========================================================================
# 一、政策件装载（fail-closed：缺段／越闭集／缺格一律拒载）
# ==========================================================================
def load_policy(path: Path) -> dict:
    path = Path(path)
    if not path.is_file():
        raise EvolutionError(f"政策件缺件：{path}（fail-closed，不跳过）")
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise EvolutionError(f"政策件解析失败：{exc}")
    missing = [s for s in REQUIRED_SECTIONS if s not in doc]
    if missing:
        raise EvolutionError(f"政策件缺段：{'、'.join(missing)}（fail-closed，不跳过）")
    _check_patrol(doc["patrol"])
    _check_arbitration(doc["arbitration"], doc["patrol"])
    _check_capacity(doc["capacity"])
    _check_guardrails(doc["guardrails"])
    _check_suggestion(doc["suggestion"])
    return doc


def _check_patrol(patrol: dict) -> None:
    for key in ("sources", "states"):
        vals = patrol.get(key)
        if (not isinstance(vals, list) or not vals
                or not all(isinstance(v, str) and v.strip() for v in vals)):
            raise EvolutionError(f"政策件 [patrol].{key} 不合法（须非空字符串数组）")
        if len(set(vals)) != len(vals):
            raise EvolutionError(f"政策件 [patrol].{key} 有重复：{vals}")
    dedupe = patrol.get("dedupe")
    if not isinstance(dedupe, dict) or dedupe.get("scope") not in ("day", "global"):
        raise EvolutionError("政策件 [patrol].dedupe 不合法（须表且 scope∈{day,global}）")
    for key in ("suggestion_dir", "suggestion_ledger", "dispatch_ledger"):
        if not str(patrol.get(key, "")).strip():
            raise EvolutionError(f"政策件 [patrol].{key} 缺（路径不合法）")
    fields = patrol.get("suggestion_fields")
    if (not isinstance(fields, list) or not fields
            or not all(isinstance(f, str) and f.strip() for f in fields)):
        raise EvolutionError("政策件 [patrol].suggestion_fields 不合法（须非空字符串数组）")


def _check_arbitration(arb: dict, patrol: dict) -> None:
    prio = arb.get("priority_closed_set")
    sev = arb.get("severity_closed_set")
    if (not isinstance(prio, list) or not prio
            or not all(isinstance(p, str) and p.strip() for p in prio)):
        raise EvolutionError("政策件 [arbitration].priority_closed_set 不合法")
    if (not isinstance(sev, list) or not sev
            or not all(isinstance(s, str) and s.strip() for s in sev)):
        raise EvolutionError("政策件 [arbitration].severity_closed_set 不合法")
    if len(set(prio)) != len(prio) or len(set(sev)) != len(sev):
        raise EvolutionError("政策件 [arbitration] 闭集有重复")
    order = arb.get("priority_order")
    if not isinstance(order, list) or set(order) != set(prio):
        raise EvolutionError(f"政策件 [arbitration].priority_order 与优先级闭集对不上："
                             f"闭集 {sorted(prio)}／排序 {order}")
    default = arb.get("default_severity")
    if not isinstance(default, dict):
        raise EvolutionError("政策件 [arbitration].default_severity 缺（须表）")
    sources = list(patrol.get("sources") or [])
    for src, sv in default.items():
        if src not in sources:
            raise EvolutionError(f"政策件 [arbitration].default_severity 的源 {src!r} 不在巡检源闭集")
        if sv not in sev:
            raise EvolutionError(f"政策件 [arbitration].default_severity[{src!r}]={sv!r} "
                                 f"越严重度闭集 {sev}")
    for rule in arb.get("severity_rule") or []:
        if not isinstance(rule, dict):
            raise EvolutionError("政策件 [arbitration.severity_rule] 行不合法（须表）")
        if rule.get("source") not in sources:
            raise EvolutionError(f"政策件 [arbitration.severity_rule] 的源 {rule.get('source')!r} "
                                 f"不在巡检源闭集 {sources}")
        if not str(rule.get("keyword", "")).strip():
            raise EvolutionError("政策件 [arbitration.severity_rule] 缺 keyword")
        if rule.get("severity") not in sev:
            raise EvolutionError(f"政策件 [arbitration.severity_rule] 的严重度 "
                                 f"{rule.get('severity')!r} 越闭集 {sev}")
    rules = arb.get("rule") or []
    if not isinstance(rules, list) or not rules:
        raise EvolutionError("政策件 [arbitration].rule 空（仲裁表缺——不许代码兜底）")
    seen: set[tuple[str, str]] = set()
    for rule in rules:
        if not isinstance(rule, dict):
            raise EvolutionError("政策件 [arbitration.rule] 行不合法（须表）")
        src = str(rule.get("source", ""))
        sv = str(rule.get("severity", ""))
        pr = str(rule.get("priority", ""))
        if src not in sources:
            raise EvolutionError(f"政策件 [arbitration.rule] 的源 {src!r} 不在巡检源闭集 {sources}")
        if sv not in sev:
            raise EvolutionError(f"政策件 [arbitration.rule] 的严重度 {sv!r} 越闭集 {sev}")
        if pr not in prio:
            raise EvolutionError(f"政策件 [arbitration.rule] 的优先级 {pr!r} 越优先级闭集 {prio}")
        key = (src, sv)
        if key in seen:
            raise EvolutionError(f"政策件 [arbitration.rule] 重复格 {key}")
        seen.add(key)
    for src in sources:
        for sv in sev:
            if (src, sv) not in seen:
                raise EvolutionError(f"政策件 [arbitration.rule] 缺格 {src}×{sv}"
                                     f"（仲裁表须穷举每格——不许代码兜底默认优先级）")


def _check_capacity(cap: dict) -> None:
    for key in ("window_hours", "max_dispatch_per_window"):
        v = cap.get(key)
        if not isinstance(v, int) or isinstance(v, bool) or v < 0:
            raise EvolutionError(f"政策件 [capacity].{key} 不合法（非负整数）：{v!r}")
    if not isinstance(cap.get("calibrated"), bool):
        raise EvolutionError("政策件 [capacity].calibrated 必须是真布尔")
    if str(cap.get("on_overflow", "")) != "suggest-only":
        raise EvolutionError("政策件 [capacity].on_overflow 必须为 suggest-only"
                             "（超限只产建议、不派单——不许静默降级）")
    if not str(cap.get("overflow_message", "")).strip():
        raise EvolutionError("政策件 [capacity].overflow_message 缺（超限须如实报）")


def _check_guardrails(gr: dict) -> None:
    prefixes = gr.get("law_touch_prefixes")
    if (not isinstance(prefixes, list) or not prefixes
            or not all(isinstance(p, str) and p.strip() for p in prefixes)):
        raise EvolutionError("政策件 [guardrails].law_touch_prefixes 不合法（须非空数组）")
    fields = gr.get("law_touch_fields")
    if (not isinstance(fields, list) or not fields
            or not all(isinstance(f, str) and f.strip() for f in fields)):
        raise EvolutionError("政策件 [guardrails].law_touch_fields 不合法")
    if str(gr.get("law_touch_action", "")) != "suggest-only":
        raise EvolutionError("政策件 [guardrails].law_touch_action 必须为 suggest-only"
                             "（涉法只产建议，永不自动派单）")
    if gr.get("idle_is_legal") is not True:
        raise EvolutionError("政策件 [guardrails].idle_is_legal 必须为 true"
                             "（无病灶＝零建议零派单的合法态）")


def _check_suggestion(sug: dict) -> None:
    actions = sug.get("action_by_source")
    if not isinstance(actions, dict) or not actions:
        raise EvolutionError("政策件 [suggestion].action_by_source 缺（须表）")
    for src, act in actions.items():
        if not str(act).strip():
            raise EvolutionError(f"政策件 [suggestion].action_by_source[{src!r}] 为空")
    spec = sug.get("spec")
    if not isinstance(spec, dict) or not str(spec.get("template", "")).strip():
        raise EvolutionError("政策件 [suggestion.spec].template 缺（建议单骨架须住政策件）")
    if not str(sug.get("dispatch_backend", "")).strip():
        raise EvolutionError("政策件 [suggestion].dispatch_backend 缺")


def policy_path(root: Path) -> Path:
    return Path(root) / POLICY_REL


# ==========================================================================
# 一·〇、章程装载（fail-closed：缺段／越闭集／缺锚一律拒载）
# ==========================================================================
# 《进化总章程》＝进化引擎的宪法件（治理分级＋五闸＋idle＋定时器原语）。
# 判据住 core/law/evolution-charter.toml，本面只求值——代码零私设规则：
#   治理域闭集、事前审批四口、自旋起步闭集、三铁律、降级线阈、五闸闭集与锚、
#   idle 合法态、定时器原语两分——全部现读本件；越值／缺段／缺锚一律拒载。
CHARTER_REL = "core/law/evolution-charter.toml"
CHARTER_REQUIRED_SECTIONS = ("schema", "domains", "gates", "idle", "timer",
                             "same_origin", "signpost")


def charter_path(root: Path) -> Path:
    return Path(root) / CHARTER_REL


def load_charter(path: Path, root: Path | None = None) -> dict:
    """装载《进化总章程》——缺段／越闭集／缺锚一律拒载（fail-closed）。"""
    path = Path(path)
    if not path.is_file():
        raise EvolutionError(f"章程缺件：{path}（fail-closed，不跳过）")
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise EvolutionError(f"章程解析失败：{exc}")
    missing = [s for s in CHARTER_REQUIRED_SECTIONS if s not in doc]
    if missing:
        raise EvolutionError(f"章程缺段：{'、'.join(missing)}（fail-closed，不跳过）")
    repo = Path(root) if root else path.parent.parent.parent
    _check_domains(doc["domains"], repo)
    _check_gates(doc["gates"], repo)
    _check_idle(doc["idle"])
    _check_timer(doc["timer"])
    _check_same_origin(doc["same_origin"])
    _check_signpost(doc["signpost"])
    return doc


def _anchor_ok(repo: Path, anchor_file: str, anchor_section: str) -> bool:
    """锚件在场且含锚段——缺锚即红（不许代码兜底另指一份）。"""
    if not str(anchor_file).strip() or not str(anchor_section).strip():
        return False
    target = Path(repo) / str(anchor_file)
    if not target.is_file():
        return False
    try:
        doc = tomllib.loads(target.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError):
        return False
    return str(anchor_section) in doc


def _file_ok(repo: Path, rel: str) -> bool:
    """锚件在场（只查文件在不在——不要求指到某段）。"""
    if not str(rel).strip():
        return False
    return (Path(repo) / str(rel)).is_file()


def _check_domains(dom: dict, repo: Path) -> None:
    modes = dom.get("mode_closed_set")
    if (not isinstance(modes, list) or len(modes) != 2
            or not all(isinstance(m, str) and m.strip() for m in modes)):
        raise EvolutionError("章程 [domains].mode_closed_set 不合法（须两值治理域闭集）")
    port_closed = dom.get("port_closed_set")
    if (not isinstance(port_closed, list) or len(port_closed) != 4
            or not all(isinstance(x, str) and x.strip() for x in port_closed)):
        raise EvolutionError("章程 [domains].port_closed_set 不合法（闭集四口须恰四值）")
    if len(set(port_closed)) != len(port_closed):
        raise EvolutionError(f"章程 [domains].port_closed_set 有重复：{port_closed}")
    for key in ("pre_approval_ports", "post_hoc_starting_set"):
        vals = dom.get(key)
        if (not isinstance(vals, list) or not vals
                or not all(isinstance(v, str) and v.strip() for v in vals)):
            raise EvolutionError(f"章程 [domains].{key} 不合法（须非空字符串数组）")
        if len(set(vals)) != len(vals):
            raise EvolutionError(f"章程 [domains].{key} 有重复：{vals}")
    if str(dom.get("admission_criterion", "")) != "reversible":
        raise EvolutionError("章程 [domains].admission_criterion 必须为 reversible"
                             "（事后否决域准入判据＝动作可逆）")
    out_of_set = [p for p in dom["pre_approval_ports"] if p not in port_closed]
    if out_of_set:
        raise EvolutionError(f"章程 [domains].pre_approval_ports 越闭集：{out_of_set}"
                             f"（事前审批口闭集四口 {port_closed}）")
    overlap = set(dom["pre_approval_ports"]) & set(dom["post_hoc_starting_set"])
    if overlap:
        raise EvolutionError(f"章程治理域有交叉：{sorted(overlap)}（两域须分立）")
    laws = dom.get("iron_laws")
    if not isinstance(laws, dict):
        raise EvolutionError("章程 [domains.iron_laws] 缺（须表）")
    lset = laws.get("closed_set")
    if (not isinstance(lset, list) or len(lset) != 3
            or not all(isinstance(x, str) and x.strip() for x in lset)):
        raise EvolutionError("章程 [domains.iron_laws].closed_set 不合法（三铁律闭集须三值）")
    dg = dom.get("downgrade")
    if not isinstance(dg, dict):
        raise EvolutionError("章程 [domains.downgrade] 缺（降级线须住册）")
    thr = dg.get("threshold")
    if not isinstance(thr, (int, float)) or isinstance(thr, bool) or not (0 < float(thr) <= 1):
        raise EvolutionError(f"章程 [domains.downgrade].threshold 不合法（须 (0,1]）：{thr!r}")
    if str(dg.get("on_exceed", "")) != "downgrade-to-pre-approval":
        raise EvolutionError("章程 [domains.downgrade].on_exceed 必须为 downgrade-to-pre-approval"
                             "（超阈该子域降回事前审批域）")
    if str(dg.get("metric", "")) != "overturn-rate":
        raise EvolutionError("章程 [domains.downgrade].metric 必须为 overturn-rate（被翻案率）")
    entries = dom.get("post_hoc")
    if not isinstance(entries, list) or not entries:
        raise EvolutionError("章程 [domains.post_hoc] 缺（自旋子域须逐个声明可逆性）")
    seen: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise EvolutionError("章程 [domains.post_hoc] 行不合法（须表）")
        sid = str(entry.get("id", ""))
        if sid not in dom["post_hoc_starting_set"]:
            raise EvolutionError(f"章程 [domains.post_hoc] 的子域 {sid!r} 不在自旋起步闭集 "
                                 f"{dom['post_hoc_starting_set']}")
        if sid in seen:
            raise EvolutionError(f"章程 [domains.post_hoc] 子域重复：{sid!r}")
        seen.add(sid)
        if not isinstance(entry.get("reversible"), bool):
            raise EvolutionError(f"章程 [domains.post_hoc][{sid!r}].reversible 须真布尔")
        if not str(entry.get("reversal", "")).strip():
            raise EvolutionError(f"章程 [domains.post_hoc][{sid!r}] 缺 reversal（可逆性判据）")
        if not _file_ok(repo, str(entry.get("anchor", ""))):
            raise EvolutionError(f"章程 [domains.post_hoc][{sid!r}] 锚件不在场："
                                 f"{entry.get('anchor')!r}")


def _check_gates(gates: dict, repo: Path) -> None:
    closed = gates.get("closed_set")
    if (not isinstance(closed, list) or len(closed) != 5
            or not all(isinstance(g, str) and g.strip() for g in closed)):
        raise EvolutionError("章程 [gates].closed_set 不合法（五闸闭集须五值）")
    entries = gates.get("entry")
    if not isinstance(entries, list) or len(entries) != len(closed):
        raise EvolutionError("章程 [gates.entry] 条数与五闸闭集对不上")
    seen: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise EvolutionError("章程 [gates.entry] 行不合法（须表）")
        gid = str(entry.get("id", ""))
        if gid not in closed:
            raise EvolutionError(f"章程 [gates.entry] 的闸 {gid!r} 不在五闸闭集 {closed}")
        if gid in seen:
            raise EvolutionError(f"章程 [gates.entry] 闸重复：{gid!r}")
        seen.add(gid)
        if not str(entry.get("effect", "")).strip():
            raise EvolutionError(f"章程 [gates.entry][{gid!r}] 缺 effect（闸效力声明）")
        if not _anchor_ok(repo, str(entry.get("anchor_file", "")),
                          str(entry.get("anchor_section", ""))):
            raise EvolutionError(f"章程 [gates.entry][{gid!r}] 锚不在场："
                                 f"{entry.get('anchor_file')!r}#{entry.get('anchor_section')!r}"
                                 "（缺锚即拒载）")
    missing = [g for g in closed if g not in seen]
    if missing:
        raise EvolutionError(f"章程 [gates.entry] 缺闸：{missing}（五闸须齐）")


def _check_idle(idle: dict) -> None:
    if not str(idle.get("action", "")).strip():
        raise EvolutionError("章程 [idle].action 缺")
    if idle.get("is_legal") is not True:
        raise EvolutionError("章程 [idle].is_legal 必须为 true"
                             "（idle 是合法态不是红）")


def _check_timer(timer: dict) -> None:
    kinds = timer.get("kinds")
    if (not isinstance(kinds, list) or not kinds
            or not all(isinstance(k, str) and k.strip() for k in kinds)):
        raise EvolutionError("章程 [timer].kinds 不合法（须非空数组）")
    if set(kinds) != {"follow-up", "schedule"}:
        raise EvolutionError(f"章程 [timer].kinds 必须恰为 follow-up＋schedule 二分：{kinds}")
    if timer.get("durable") is not True:
        raise EvolutionError("章程 [timer].durable 必须为 true（定时器状态持久存储）")
    if str(timer.get("delivery", "")) != "emit-event":
        raise EvolutionError("章程 [timer].delivery 必须为 emit-event"
                             "（定时器到点投事件、不直接启 run）")


def _check_same_origin(so: dict) -> None:
    if not str(so.get("expect_section_heading", "")).startswith("## "):
        raise EvolutionError("章程 [same_origin].expect_section_heading 不合法（须二级标题）")
    for key in ("expect_pin_field", "stub_pin_field", "stub_dir", "stub_rule"):
        if not str(so.get(key, "")).strip():
            raise EvolutionError(f"章程 [same_origin].{key} 缺")
    if str(so.get("stub_rule", "")) != "must-exist-unchanged":
        raise EvolutionError("章程 [same_origin].stub_rule 必须为 must-exist-unchanged"
                             "（桩必在且既有内容不变）")


def _check_signpost(sp: dict) -> None:
    if sp.get("self_is_law_side") is not True:
        raise EvolutionError("章程 [signpost].self_is_law_side 必须为 true（章程是法源侧件）")
    if str(sp.get("amendment_channel", "")) != "ruling":
        raise EvolutionError("章程 [signpost].amendment_channel 必须为 ruling"
                             "（章程修改走裁定通道）")


def charter_policy_crosscheck(charter: dict, policy: dict) -> None:
    """章程与触发器政策件的同源闸参数逐字对表——对不上即拒载（双源不许漂）。"""
    cso = charter.get("same_origin") or {}
    pso = policy.get("same_origin") or {}
    for key in ("expect_section_heading", "expect_pin_field", "stub_dir",
                "stub_pin_field", "stub_rule", "stub_may_add"):
        if key in cso and key in pso and cso[key] != pso[key]:
            raise EvolutionError(f"章程与触发器政策件的同源闸参数对不上：{key}"
                                 f"（章程 {cso[key]!r}／政策件 {pso[key]!r}）")


# ==========================================================================
# 一·一、同源闸两件的机械面（预期钉账＋考题桩）＋治理域裁决
# ==========================================================================
def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def extract_section(text: str, heading: str) -> str:
    """取指定二级标题段的内容（到下一个二级标题止）——预注册预期段取样。"""
    want = str(heading).strip()
    out: list[str] = []
    on = False
    for line in text.splitlines():
        if not on and line.strip() == want:
            on = True
            out.append(line)
            continue
        if on and line.startswith("## "):
            break
        if on:
            out.append(line)
    if not out:
        raise EvolutionError(f"spec 缺「{want}」段（预注册预期段必含——缺段即红）")
    return "\n".join(out).rstrip()


def admit_post_hoc(action_id: str, charter: dict) -> dict:
    """事后否决域准入裁决：可逆动作准自旋；不可逆／闭集外一律拒入自旋域。"""
    dom = charter["domains"]
    ports = list(dom["pre_approval_ports"])
    starting = list(dom["post_hoc_starting_set"])
    if action_id in ports:
        return {"admitted": False, "mode": "pre-approval",
                "reason": f"动作属事前审批域四口（{action_id}）——必须人批先行，不进自旋域"}
    if action_id not in starting:
        return {"admitted": False, "mode": "none",
                "reason": f"动作 {action_id!r} 在闭集外——拒入自旋域（退回事前审批域）"}
    entry = next((e for e in dom.get("post_hoc", []) if str(e.get("id")) == action_id), None)
    if entry is None:
        return {"admitted": False, "mode": "none",
                "reason": f"子域 {action_id!r} 未声明可逆性判据——未准入"}
    if entry.get("reversible") is not True:
        return {"admitted": False, "mode": "pre-approval",
                "reason": f"子域 {action_id!r} 动作不可逆——不自旋（退回事前审批域）"}
    return {"admitted": True, "mode": "post-hoc-veto",
            "reason": "动作可逆——准自旋（全程落账＋保留翻案权，事后可否决）"}


def downgrade_state(charter: dict, rates: dict[str, float]) -> dict:
    """降级线裁决：子域被翻案率超阈→降回事前审批域（自旋资格暂停）。"""
    dg = charter["domains"]["downgrade"]
    thr = float(dg["threshold"])
    out: dict[str, dict] = {}
    for entry in charter["domains"].get("post_hoc", []):
        sid = str(entry.get("id"))
        rate = float(rates.get(sid, 0.0))
        over = rate > thr
        out[sid] = {"overturn_rate": rate, "threshold": thr, "downgraded": over,
                    "mode": "pre-approval" if over else "post-hoc-veto",
                    "reason": ("被翻案率超阈——降回事前审批域（自旋资格暂停，待人签复升）"
                               if over else "未超阈——维持自旋（事后否决域）")}
    return out


# ==========================================================================
# 二、病灶现势（读病灶台账聚合——巡检源闭集现读，不拷进账）
# ==========================================================================
def _import_lesion():
    import importlib.util
    path = Path(__file__).resolve().parent / "lesion.py"
    spec = importlib.util.spec_from_file_location("sih_evolution_lesion", path)
    if spec is None or spec.loader is None:
        raise EvolutionError("病灶台账模块读不了（fail-closed）")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def patrol_lesions(root: Path, policy: dict) -> list[dict]:
    """巡检面病灶现势：机器四路现算＋人报账合并（读病灶台账聚合面，零拷贝）。"""
    root = Path(root)
    lesion = _import_lesion()
    lpolicy = lesion.load_policy(lesion.policy_path(root))
    machine = list(lpolicy["aggregate"]["machine_sources"])
    patrol_sources = list(policy["patrol"]["sources"])
    if set(patrol_sources) != set(machine):
        raise EvolutionError(f"巡检源闭集与病灶台账机器源闭集对不上："
                             f"巡检 {sorted(patrol_sources)}／台账 {sorted(machine)}")
    if policy["patrol"].get("human_source") != lpolicy["aggregate"]["human_source"]:
        raise EvolutionError("巡检段 human_source 与病灶台账人报源对不上")
    rows = lesion.list_lesions(root=root)
    states = list(policy["patrol"]["states"])
    out = []
    for row in rows:
        if str(row.get("source")) not in patrol_sources:
            continue
        if str(row.get("state")) not in states:
            continue
        out.append(row)
    return out


def fingerprint(row: dict) -> str:
    """病灶指纹（机器派生：源＋证据引用＋病灶号——不手抄）。"""
    return sha16(f"{row.get('source','')}|{row.get('evidence_ref','')}|{row.get('id','')}")


# ==========================================================================
# 三、仲裁（严重度→优先级；同级排序；涉法判定）——判据现读政策件
# ==========================================================================
def severity_of(row: dict, policy: dict) -> str:
    arb = policy["arbitration"]
    src = str(row.get("source", ""))
    note = str(row.get("note", "")) or str(row.get("evidence_ref", ""))
    for rule in arb.get("severity_rule") or []:
        if str(rule.get("source")) != src:
            continue
        if str(rule.get("keyword")) in note:
            return str(rule["severity"])
    return str(arb["default_severity"][src])


def priority_of(source: str, severity: str, policy: dict) -> str:
    for rule in policy["arbitration"].get("rule") or []:
        if str(rule.get("source")) == source and str(rule.get("severity")) == severity:
            return str(rule["priority"])
    raise EvolutionError(f"仲裁表缺格 {source}×{severity}（穷举表不许兜底）")


def law_touch_of(row: dict, policy: dict) -> bool:
    gr = policy["guardrails"]
    for field in gr["law_touch_fields"]:
        text = str(row.get(field, "") or "")
        for prefix in gr["law_touch_prefixes"]:
            if prefix in text:
                return True
    return False


def _found_key(row: dict) -> tuple[str, str]:
    return (str(row.get("found_at", "") or "￿"), str(row.get("id", "")))


def arbitrate(rows: list[dict], policy: dict) -> list[dict]:
    """仲裁排序：优先级升序→病灶龄长优先→id 升序（判据现读政策件）。"""
    arb = policy["arbitration"]
    order = {p: i for i, p in enumerate(arb["priority_order"])}
    out = []
    for row in rows:
        sev = severity_of(row, policy)
        prio = priority_of(str(row.get("source", "")), sev, policy)
        out.append({**row, "severity": sev, "priority": prio,
                    "law_touch": law_touch_of(row, policy)})
    out.sort(key=lambda r: (order[r["priority"]], *_found_key(r)))
    return out


# ==========================================================================
# 四、运行账（建议账＋派单账；append-only）
# ==========================================================================
def _append_ledger(draft: dict, path: Path, fields: list[str]) -> dict:
    extra = sorted(set(draft) - set(fields))
    missing = sorted(set(fields) - set(draft))
    if extra or missing:
        raise EvolutionError(f"账行字段越闭集：多键 {extra}／缺键 {missing}（须 {fields}）")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(draft, ensure_ascii=False, sort_keys=True) + "\n")
    return draft


def read_ledger(path: Path) -> list[dict]:
    path = Path(path)
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


# ==========================================================================
# 五、容量阀（窗口内已派计数；超限＝拒派并如实报「容量满」）
# ==========================================================================
def capacity_state(root: Path, policy: dict) -> dict:
    cap = policy["capacity"]
    hours = int(cap["window_hours"])
    maxn = int(cap["max_dispatch_per_window"])
    rows = read_ledger(Path(root) / str(policy["patrol"]["dispatch_ledger"]))
    now = datetime.now(timezone.utc)
    window_start = now - timedelta(hours=hours)
    used = 0
    for row in rows:
        if str(row.get("event", "")) != "dispatched":
            continue
        ts = str(row.get("ts", ""))
        try:
            when = datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if when >= window_start:
            used += 1
    return {"window_hours": hours, "max_dispatch_per_window": maxn,
            "calibrated": bool(cap.get("calibrated")),
            "used": used, "remaining": max(0, maxn - used),
            "full": used >= maxn,
            "overflow_message": str(cap["overflow_message"])}


# ==========================================================================
# 六、建议单产出（每单：病灶引用＋建议动作一句话＋优先级＋spec 骨架草案）
# ==========================================================================
def render_spec(template: str, values: dict[str, str]) -> str:
    out = template
    for key, val in values.items():
        out = out.replace("{{" + key + "}}", str(val))
    left = re.findall(r"\{\{[A-Z_]+\}\}", out)
    if left:
        raise EvolutionError(f"建议单骨架有未替换占位符 {sorted(set(left))}")
    return out


def build_suggestion(row: dict, policy: dict, root: Path, branch: str) -> dict:
    fp = fingerprint(row)
    sid = "ev-" + fp
    action = str(policy["suggestion"]["action_by_source"][str(row["source"])])
    spec_dir = Path(root) / str(policy["patrol"]["suggestion_dir"])
    spec_rel = f"{policy['patrol']['suggestion_dir']}/{sid}.md"
    values = {
        "ID": sid,
        "WORKTREE": str(root),
        "BRANCH": branch,
        "ACTION": action,
        "PRIORITY": row["priority"],
        "SEVERITY": row["severity"],
        "LESION_ID": str(row.get("id", "")),
        "EVIDENCE": str(row.get("evidence_ref", "")),
        "EXPECT_RED": (f"病灶 {row.get('id', '')} 所指面现况为红"
                       f"（证据：{row.get('evidence_ref', '')}）——修前必红"),
        "EXPECT_GREEN": ("同一面修后转绿（判据不变、只改病灶所指处）；"
                         "本段预注册不得回改——改口即红、预注册作废"),
    }
    spec_text = render_spec(str(policy["suggestion"]["spec"]["template"]), values)
    so = policy["same_origin"]
    expect_text = extract_section(spec_text, str(so["expect_section_heading"]))
    expect_sha = sha256_text(expect_text)
    stub_rel = f"{so['stub_dir']}/{sid}.py"
    stub_text = render_spec(str(so["stub"]["template"]), {
        "ID": sid,
        "ID_UPPER": sid.upper().replace("-", "_"),
        "LESION_ID": str(row.get("id", "")),
        "SOURCE": str(row.get("source", "")),
    })
    return {"id": sid, "fingerprint": fp, "lesion_id": str(row.get("id", "")),
            "source": str(row.get("source", "")), "evidence_ref": str(row.get("evidence_ref", "")),
            "severity": row["severity"], "priority": row["priority"],
            "law_touch": bool(row["law_touch"]), "action": action,
            "spec_path": spec_rel, "day": today(), "ts": _utc_now(),
            "expect_sha256": expect_sha, "stub_path": stub_rel,
            "stub_sha256": sha256_text(stub_text),
            "stub_text": stub_text,
            "spec_text": spec_text, "spec_dir": str(spec_dir)}


def default_dispatcher(spec_path: Path, root: Path, policy: dict) -> dict:
    """真派单走 taskbook dispatch（完整验收链——lint 硬闸不降级）。"""
    import importlib.util
    path = Path(__file__).resolve().parent / "taskbook.py"
    spec = importlib.util.spec_from_file_location("sih_evolution_taskbook", path)
    if spec is None or spec.loader is None:
        raise EvolutionError("任务书闸模块读不了（fail-closed）")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    tpolicy = mod.load_policy()
    backend = str(policy["suggestion"].get("dispatch_backend", "mcode-exec"))
    return mod.dispatch(spec_path, policy=tpolicy, backend=backend, repo_dir=Path(root))


# ==========================================================================
# 七、执法面（patrol／queue）
# ==========================================================================
def patrol(root: Path, *, dry_run: bool = False, dispatch: bool = False,
           branch: str = "law/evolution-auto", dispatcher=None) -> dict:
    """巡检→聚合→仲裁→产建议单；--dispatch 且容量阀内且纯涉码→真派单。"""
    root = Path(root)
    policy = load_policy(policy_path(root))
    charter = load_charter(charter_path(root), root)
    charter_policy_crosscheck(charter, policy)
    rows = patrol_lesions(root, policy)
    arbitrated = arbitrate(rows, policy)
    cap = capacity_state(root, policy)
    fields = list(policy["patrol"]["suggestion_fields"])

    existing = read_ledger(root / str(policy["patrol"]["suggestion_ledger"]))
    scope = str(policy["patrol"]["dedupe"].get("scope", "day"))
    seen_today = {str(r.get("fingerprint")) for r in existing
                  if scope == "day" and str(r.get("day")) == today()}
    seen_all = {str(r.get("fingerprint")) for r in existing}

    produced: list[dict] = []
    deduped: list[str] = []
    for row in arbitrated:
        fp = fingerprint(row)
        if fp in (seen_today if scope == "day" else seen_all):
            deduped.append(fp)
            continue
        sug = build_suggestion(row, policy, root, branch)
        if not dry_run:
            spec_path = Path(root) / sug["spec_path"]
            spec_path.parent.mkdir(parents=True, exist_ok=True)
            spec_path.write_text(sug.pop("spec_text"), encoding="utf-8")
            stub_path = Path(root) / sug["stub_path"]
            stub_path.parent.mkdir(parents=True, exist_ok=True)
            stub_path.write_text(sug.pop("stub_text"), encoding="utf-8")
            sug.pop("spec_dir", None)
            _append_ledger({k: sug[k] for k in fields},
                           root / str(policy["patrol"]["suggestion_ledger"]), fields)
            seen_today.add(fp)
            seen_all.add(fp)
        else:
            sug.pop("spec_text", None)
            sug.pop("stub_text", None)
            sug.pop("spec_dir", None)
        produced.append(sug)

    dispatched: list[dict] = []
    refused: list[dict] = []
    if dispatch:
        for sug in produced:
            if sug["law_touch"]:
                refused.append({"id": sug["id"], "reason": "涉法只建议",
                                "detail": "病灶触及判据侧件——只产建议、永不自动派单（升级人裁）"})
                continue
            if cap["full"]:
                refused.append({"id": sug["id"], "reason": cap["overflow_message"],
                                "detail": f"容量阀满（窗内已派 {cap['used']}/{cap['max_dispatch_per_window']}）"
                                          f"——建议照产，dispatch 拒"})
                continue
            spec_path = Path(root) / sug["spec_path"]
            if not spec_path.is_file():
                refused.append({"id": sug["id"], "reason": "spec 不在场",
                                "detail": f"建议单文件不在场：{sug['spec_path']}"})
                continue
            fn = dispatcher or default_dispatcher
            try:
                res = fn(spec_path, root, policy)
            except EvolutionError:
                raise
            except Exception as exc:  # noqa: BLE001 —— 派单面红如实记
                res = {"status": "reject", "detail": {"reason": f"派单面抛错：{exc}"}}
            status = str(res.get("status", "reject"))
            rec = {"id": sug["id"], "status": status,
                   "detail": res.get("detail", {}),
                   "ts": _utc_now(), "event": "dispatched" if status == "ok" else "rejected",
                   "fingerprint": sug["fingerprint"], "spec_path": sug["spec_path"]}
            if status == "ok":
                dispatched.append(rec)
            else:
                refused.append(rec)
            if not dry_run:
                _append_ledger(rec, root / str(policy["patrol"]["dispatch_ledger"]),
                               ["id", "event", "ts", "fingerprint", "spec_path", "status", "detail"])
    elif produced and not dry_run:
        # 无 --dispatch：只产建议单（不派单），派单面不动。
        pass

    return {"status": "ok", "detail": {
        "mode": "dry-run" if dry_run else ("dispatch" if dispatch else "suggest"),
        "lesions": len(rows), "suggestions": len(produced),
        "deduped": len(deduped), "dispatched": len(dispatched),
        "refused": refused, "capacity": cap,
        "produced": produced,
        "idle": (not rows),
    }}


def queue(root: Path) -> dict:
    """建议队列现势（含容量余量）。"""
    root = Path(root)
    policy = load_policy(policy_path(root))
    rows = read_ledger(root / str(policy["patrol"]["suggestion_ledger"]))
    latest: dict[str, dict] = {}
    order: list[str] = []
    for row in rows:
        fp = str(row.get("fingerprint", ""))
        if fp not in latest:
            order.append(fp)
        latest[fp] = row
    cap = capacity_state(root, policy)
    items = [latest[fp] for fp in order]
    return {"status": "ok", "detail": {"count": len(items), "items": items,
                                        "capacity": cap}}


# ==========================================================================
# 七·〇、collect 面（施工完成对照：预期钉账＋考题桩两件对表——改口即红）
# ==========================================================================
def collect(root: Path, suggestion_id: str) -> dict:
    """施工完成对照（collect）：对照建议单账的钉账值与盘上现值。

    ① 预期钉账：spec 现值「预注册预期」段 hash ≠ 钉账值 → 改口即红（点名）。
    ② 考题桩：钉账的桩必在，且既有内容 hash 不变；新增独立考题文件允许（不判红）。
    """
    root = Path(root)
    policy = load_policy(policy_path(root))
    charter = load_charter(charter_path(root), root)
    charter_policy_crosscheck(charter, policy)
    so = policy["same_origin"]
    rows = read_ledger(root / str(policy["patrol"]["suggestion_ledger"]))
    sug = None
    for row in rows:
        if str(row.get("id")) == suggestion_id:
            sug = row
    if sug is None:
        raise EvolutionError(f"建议单账里没有 {suggestion_id}（collect 拒收）")
    checks: list[dict] = []
    failures: list[str] = []

    spec_path = root / str(sug.get("spec_path", ""))
    if not spec_path.is_file():
        checks.append({"name": "建议单在场", "ok": False, "detail": f"spec 不在场：{sug.get('spec_path')}"})
        failures.append("建议单不在场——无法对照")
    else:
        try:
            cur = sha256_text(extract_section(spec_path.read_text(encoding="utf-8"),
                                              str(so["expect_section_heading"])))
        except EvolutionError as exc:
            cur = ""
            checks.append({"name": "预注册预期段在场", "ok": False, "detail": str(exc)})
            failures.append("预注册预期段不在场——改口即红（预注册作废）")
        else:
            pinned = str(sug.get(str(so["expect_pin_field"]), ""))
            ok = bool(pinned) and cur == pinned
            checks.append({"name": "预注册预期未被改口", "ok": ok,
                           "detail": f"钉账 {pinned[:16]}…／现值 {cur[:16]}…"})
            if not ok:
                failures.append("预注册预期段被改——改口即红（预注册作废，报告点名）")

    stub_path = root / str(sug.get("stub_path", ""))
    if not stub_path.is_file():
        checks.append({"name": "考题桩在位", "ok": False, "detail": f"桩不在场：{sug.get('stub_path')}"})
        failures.append("考题桩不在场——桩不得被删")
    else:
        cur = sha256_file(stub_path)
        pinned = str(sug.get(str(so["stub_pin_field"]), ""))
        ok = bool(pinned) and cur == pinned
        checks.append({"name": "考题桩未被改", "ok": ok,
                       "detail": f"钉账 {pinned[:16]}…／现值 {cur[:16]}…"})
        if not ok:
            failures.append("考题桩被改——桩不得被改（考题与施工分席）")
    extra = 0
    if so.get("stub_may_add"):
        sd = root / str(so["stub_dir"])
        if sd.is_dir():
            extra = max(0, len([p for p in sd.iterdir() if p.is_file()]) - 1)
        checks.append({"name": "新增独立考题文件（允许）", "ok": True,
                       "detail": f"桩目录另有 {extra} 件独立考题文件——允许（不判红）"})

    status = "ok" if not failures else "red"
    detail = {"suggestion_id": suggestion_id, "checks": checks, "failures": failures,
              "status": status}
    rec = {"id": suggestion_id, "event": "collected", "ts": _utc_now(),
           "fingerprint": str(sug.get("fingerprint", "")),
           "spec_path": str(sug.get("spec_path", "")), "status": status,
           "detail": {"checks": checks, "failures": failures}}
    _append_ledger(rec, root / str(policy["patrol"]["dispatch_ledger"]),
                   ["id", "event", "ts", "fingerprint", "spec_path", "status", "detail"])
    return {"status": status, "detail": detail}


# ==========================================================================
# 八、负例自证（闸可杀：坏料必被抓住）
# ==========================================================================
def selftest(root: Path = ROOT) -> int:
    checks: list[tuple[str, bool]] = []
    src = policy_path(root)
    if not src.is_file():
        return emit("reject", [f"政策件缺件：{src}"], 1)
    text = src.read_text(encoding="utf-8")

    def red(name: str, fn) -> None:
        try:
            fn()
        except EvolutionError:
            checks.append((name, True))
        except Exception as exc:  # noqa: BLE001
            checks.append((f"{name}（错型：{exc}）", True))
        else:
            checks.append((name, False))

    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp) / "repo"
        law = base / "core" / "law"
        law.mkdir(parents=True)
        (law / "evolution-policy.toml").write_text(text, encoding="utf-8")

        def patched(old: str, new: str) -> Path:
            (law / "evolution-policy.toml").write_text(text.replace(old, new), encoding="utf-8")
            return law / "evolution-policy.toml"

        red("坏料①优先级越闭集拒载", lambda: load_policy(
            patched('priority = "P3"\n\n[[arbitration.rule]]\nsource = "mutation-red"\nseverity = "low"',
                    'priority = "P9"\n\n[[arbitration.rule]]\nsource = "mutation-red"\nseverity = "low"')))
        red("坏料②仲裁表缺格拒载", lambda: load_policy(
            patched('[[arbitration.rule]]\nsource = "mutation-red"\nseverity = "low"\npriority = "P3"',
                    '[[arbitration.rule]]\nsource = "mutation-red"\nseverity = "low"\npriority = "P4"')))
        red("坏料③政策件缺段拒载", lambda: load_policy(
            patched("[capacity]\n", "")))
        red("坏料④涉法动作越界拒载", lambda: load_policy(
            patched('law_touch_action = "suggest-only"', 'law_touch_action = "dispatch"')))
        red("坏料⑤容量超限动作越界拒载", lambda: load_policy(
            patched('on_overflow = "suggest-only"', 'on_overflow = "dispatch-anyway"')))
    failed = [n for n, ok in checks if not ok]
    detail = {"checks": [{"name": n, "red": ok} for n, ok in checks], "failed": failed}
    if failed:
        return emit("red", detail, 1)
    return emit("ok", detail, 0)


# ==========================================================================
# 九、CLI 面
# ==========================================================================
def _take_option(args: list[str], name: str) -> tuple[str | None, list[str]]:
    if name not in args:
        return None, list(args)
    i = args.index(name)
    if i + 1 >= len(args):
        raise EvolutionError(f"用法错：{name} 缺值")
    out = list(args)
    value = out[i + 1]
    del out[i:i + 2]
    return value, out


def main(argv: list[str]) -> int:
    args = list(argv[1:])
    root = ROOT
    try:
        value, args = _take_option(args, "--root")
        if value:
            root = Path(value)
        if "--selftest" in args:
            return selftest(root)
        if not args:
            print(__doc__.splitlines()[0])
            print("用法：patrol [--dry-run] [--dispatch]｜queue｜--selftest")
            return emit("ok", {"policy": POLICY_REL}, 0)
        cmd, rest = args[0], args[1:]
        if cmd == "patrol":
            dry_run = "--dry-run" in rest
            dispatch = "--dispatch" in rest
            branch, rest = _take_option(rest, "--branch")
            rest = [a for a in rest if a not in ("--dry-run", "--dispatch")]
            if rest:
                return emit("reject", [f"用法错：patrol 多余参数 {rest}"], 2)
            res = patrol(root, dry_run=dry_run, dispatch=dispatch,
                         branch=branch or "law/evolution-auto")
            return emit("ok", res["detail"], 0)
        if cmd == "queue":
            if rest:
                return emit("reject", [f"用法错：queue 多余参数 {rest}"], 2)
            return emit("ok", queue(root)["detail"], 0)
        if cmd == "collect":
            if len(rest) != 1:
                return emit("reject", [f"用法错：collect 须给一个建议单号"], 2)
            res = collect(root, rest[0])
            return emit(res["status"], res["detail"], 0 if res["status"] == "ok" else 1)
        if cmd == "charter":
            if rest:
                return emit("reject", [f"用法错：charter 多余参数 {rest}"], 2)
            ch = load_charter(charter_path(root), root)
            return emit("ok", {"charter": CHARTER_REL,
                               "domains": ch["domains"]["mode_closed_set"],
                               "gates": [e.get("id") for e in ch["gates"].get("entry", [])]}, 0)
        return emit("reject", [f"未知子命令 {cmd!r}"], 2)
    except EvolutionError as exc:
        return emit("reject", [str(exc)], 1)


if __name__ == "__main__":
    sys.exit(main(sys.argv))

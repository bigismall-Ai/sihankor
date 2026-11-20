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
    }
    spec_text = render_spec(str(policy["suggestion"]["spec"]["template"]), values)
    return {"id": sid, "fingerprint": fp, "lesion_id": str(row.get("id", "")),
            "source": str(row.get("source", "")), "evidence_ref": str(row.get("evidence_ref", "")),
            "severity": row["severity"], "priority": row["priority"],
            "law_touch": bool(row["law_touch"]), "action": action,
            "spec_path": spec_rel, "day": today(), "ts": _utc_now(),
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
            sug.pop("spec_dir", None)
            _append_ledger({k: sug[k] for k in fields},
                           root / str(policy["patrol"]["suggestion_ledger"]), fields)
            seen_today.add(fp)
            seen_all.add(fp)
        else:
            sug.pop("spec_text", None)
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
        return emit("reject", [f"未知子命令 {cmd!r}"], 2)
    except EvolutionError as exc:
        return emit("reject", [str(exc)], 1)


if __name__ == "__main__":
    sys.exit(main(sys.argv))

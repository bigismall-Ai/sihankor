#!/usr/bin/env python3
"""健康指标面（health）——六指标现算＋法源锚冻结基线＋漂移报警走人确认口＋重冻须人签。

用法：
    python3 health.py status [--emit-candidates <件>]   # 六指标现算＋对基线＋漂移报告
    python3 health.py refreeze --dry-run                 # 产待签重冻件（不落段——机器永不自冻）
    python3 health.py refreeze --signed <件>             # 校验签发件后落段＋记重冻记录
    python3 health.py --selftest                         # 负例自证
退出码：0＝绿；1＝有红（漂移报警／基线过期／用法内红）；2＝用法错。
stdout 末行输出单行 JSON（tool/status/detail/forms_pending）。

判据住 health-policy.toml（core_law 键；指标闭集／指标口径／基线段／重冻纪律／漂移阈）；
本件只求值，代码零私设规则（闭集、阈值、方向、候选出口、签发纪律全部现读政策件）。

纪律（照进化引擎辩论裁决修订 v2＋本仓红线下规矩）：
  · 六指标全部现算零手抄（读源件现况）；基线锚法源侧（源文件 sha256 指纹）。
  · 基线过期 ≠ 漂移：源文件变了→指纹失配→报「基线过期须重冻」，不报漂移误报。
  · 漂移只报劣化（劣化 ≥ 阈即报；改善不报）。
  · 报警不直接成病灶：只产病灶候选＋人确认命令；人跑确认命令才入台账成 open
    （闸①纪律：合法性来自账面病灶，而账面的入口是人确认——机器判断不得扩大闸①）。
  · 机器永不自冻：重冻只产待签件；落段只认带来源行、签发人、日期且与现势一致的签发件。
"""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import tomllib
from datetime import datetime, timezone
from pathlib import Path

from boot import repo_root, paths as _paths  # noqa: E402  唯一 bootstrap

ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)
#: 仓根锚＝向路径源要（注册表自带的仓根锚；模块级 ROOT 变量不参与路径拼装）。
REPO_ANCHOR = PATHS.root
sys.path.insert(0, str(PATHS.get("toolkit_devices")))
TOOL = "health"
POLICY_REL = PATHS.rel("core_law", "health-policy.toml")

REQUIRED_SECTIONS = ("schema", "indicators", "baseline", "refreeze", "drift", "canary")
INDICATOR_MODES = ("toml-count", "lesion-open", "gate-red-diff", "model-snapshot")
DIRECTIONS = ("higher-worse", "lower-worse")
DRIFT_MODES = ("degrade-only",)
ALARM_OUTPUTS = ("lesion-candidate",)
BASELINE_STATES = ("pending", "frozen")
INDICATOR_KEYS = {
    "toml-count": ("file", "table"),
    "lesion-open": ("ledger", "policy"),
    "gate-red-diff": ("ledger", "state_key", "ok_value"),
    "model-snapshot": ("ledger",),
}
CANARY_STATUS_SETS = ("ok", "unknown", "error")


class HealthError(Exception):
    """健康指标面的红（失败关闭，不猜、不默认）。"""


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def canon(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


# ==========================================================================
# 一、政策件装载（fail-closed：缺段／越闭集／坏值一律拒载）
# ==========================================================================
def load_policy(path: Path) -> dict:
    """读政策件并即验（缺段、越闭集、坏类型＝拒载，不猜默认值）。"""
    path = Path(path)
    if not path.is_file():
        raise HealthError(f"政策件缺件：{path}（fail-closed，不跳过）")
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise HealthError(f"政策件解析失败：{exc}")
    missing = [s for s in REQUIRED_SECTIONS if s not in doc]
    if missing:
        raise HealthError(f"政策件缺段：{'、'.join(missing)}（fail-closed，不跳过）")

    closed, modes = _check_schema(doc["schema"])
    _check_indicators(doc["indicators"], closed, modes)
    _check_baseline(doc["baseline"], closed)
    _check_refreeze(doc["refreeze"])
    _check_drift(doc["drift"], closed)
    _check_canary(doc["canary"])
    return doc


def _check_schema(schema: dict) -> tuple[list[str], list[str]]:
    closed = schema.get("indicator_closed_set")
    if (not isinstance(closed, list) or not closed
            or not all(isinstance(n, str) and n.strip() for n in closed)):
        raise HealthError("政策件 [schema].indicator_closed_set 不合法（须非空字符串数组）")
    if len(set(closed)) != len(closed):
        raise HealthError(f"政策件 [schema].indicator_closed_set 越闭集（有重复）：{closed}")
    modes = schema.get("modes")
    if not isinstance(modes, list) or not modes or not all(isinstance(m, str) for m in modes):
        raise HealthError("政策件 [schema].modes 不合法（须非空字符串数组）")
    for m in modes:
        if m not in INDICATOR_MODES:
            raise HealthError(f"政策件 [schema].modes 里的 {m!r} 越口径闭集 {list(INDICATOR_MODES)}")
    dirs = schema.get("directions")
    if not isinstance(dirs, list) or not dirs or not all(isinstance(d, str) for d in dirs):
        raise HealthError("政策件 [schema].directions 不合法（须非空字符串数组）")
    for d in dirs:
        if d not in DIRECTIONS:
            raise HealthError(f"政策件 [schema].directions 里的 {d!r} 越方向闭集 {list(DIRECTIONS)}")
    if not str(schema.get("id", "")).strip():
        raise HealthError("政策件 [schema].id 缺（拒载）")
    return list(closed), list(modes)


def _check_indicators(ind: dict, closed: list[str], modes: list[str]) -> None:
    if not isinstance(ind, dict):
        raise HealthError("政策件 [indicators] 不合法（须表）")
    names = sorted(ind)
    if names != sorted(closed):
        extra = sorted(set(names) - set(closed))
        lack = sorted(set(closed) - set(names))
        raise HealthError(f"政策件 [indicators] 与指标闭集对不上：闭集 {sorted(closed)}／"
                          f"段 {names}（越闭集 {extra}／缺段 {lack}）")
    for name in sorted(ind):
        spec = ind[name]
        if not isinstance(spec, dict):
            raise HealthError(f"政策件 [indicators].{name} 不合法（须表）")
        mode = spec.get("mode")
        if mode not in modes:
            raise HealthError(f"政策件 [indicators].{name}.mode={mode!r} 越口径闭集 {modes}")
        for key in INDICATOR_KEYS.get(mode, ()):
            if not str(spec.get(key, "")).strip():
                raise HealthError(f"政策件 [indicators].{name} 缺必填键 {key!r}")
        if mode == "toml-count":
            if "field" in spec and not "value" in spec:
                raise HealthError(f"政策件 [indicators].{name} 有 field 却缺 value（计数口径不完整）")
            if "value" in spec and "field" not in spec:
                raise HealthError(f"政策件 [indicators].{name} 有 value 却缺 field（计数口径不完整）")


def _check_baseline(base: dict, closed: list[str]) -> None:
    state = base.get("state")
    if state not in BASELINE_STATES:
        raise HealthError(f"政策件 [baseline].state={state!r} 越状态闭集 {list(BASELINE_STATES)}")
    values = base.get("values")
    if not isinstance(values, dict):
        raise HealthError("政策件 [baseline].values 不合法（须表）")
    if state == "frozen":
        missing = [n for n in closed if n not in values]
        if missing:
            raise HealthError(f"政策件 [baseline].values 缺指标 {missing}（frozen 态须全项）")
        extra = sorted(set(values) - set(closed))
        if extra:
            raise HealthError(f"政策件 [baseline].values 越指标闭集 {extra}")
        for n in closed:
            if not _is_int(values[n]):
                raise HealthError(f"政策件 [baseline].values.{n}={values[n]!r} 非整数（计数须整数）")
        if not str(base.get("frozen_at", "")).strip():
            raise HealthError("政策件 [baseline].frozen_at 缺（frozen 态须有冻结时刻）")
        if not str(base.get("signed_by", "")).strip():
            raise HealthError("政策件 [baseline].signed_by 缺（frozen 态须有签发人——机器永不自冻）")
    fps = base.get("fingerprint_files")
    if not isinstance(fps, list) or not fps or not all(isinstance(f, str) and f.strip() for f in fps):
        raise HealthError("政策件 [baseline].fingerprint_files 不合法（须非空字符串数组）")
    if len(set(fps)) != len(fps):
        raise HealthError(f"政策件 [baseline].fingerprint_files 有重复：{fps}")
    red = base.get("red_set")
    if not isinstance(red, list) or not all(isinstance(r, str) for r in red):
        raise HealthError("政策件 [baseline].red_set 不合法（须字符串数组）")
    fp_map = base.get("fingerprints")
    if not isinstance(fp_map, dict):
        raise HealthError("政策件 [baseline.fingerprints] 不合法（须表）")
    if state == "frozen":
        lack = [f for f in fps if f not in fp_map]
        if lack:
            raise HealthError(f"政策件 [baseline.fingerprints] 缺锚 {lack}（frozen 态须锚全）")
    # P0-5：模型快照期望表（[baseline.model_snapshots]）——缺席＝旧账形（P0-5 之前
    #   冻的基线）按空期望待（不冒充已钉）；在场则键值都须非空字符串。
    snaps = base.get("model_snapshots")
    if snaps is None:
        snaps = {}
    if not isinstance(snaps, dict):
        raise HealthError("政策件 [baseline.model_snapshots] 不合法（须表）")
    for k, v in snaps.items():
        if not str(k).strip():
            raise HealthError(f"政策件 [baseline.model_snapshots] 有空键（须「端点#模型」）")
        if not isinstance(v, str) or not v.strip():
            raise HealthError(f"政策件 [baseline.model_snapshots].{k} 值须非空字符串指纹")


def _check_refreeze(ref: dict) -> None:
    for key in ("pending_dir", "pending_prefix", "record_path"):
        if not str(ref.get(key, "")).strip():
            raise HealthError(f"政策件 [refreeze].{key} 缺（拒载）")
    fields = ref.get("record_fields")
    if not isinstance(fields, list) or not fields or not all(isinstance(f, str) for f in fields):
        raise HealthError("政策件 [refreeze].record_fields 不合法（须非空字符串数组）")
    if len(set(fields)) != len(fields):
        raise HealthError(f"政策件 [refreeze].record_fields 有重复：{fields}")
    sign = ref.get("sign_fields")
    if not isinstance(sign, list) or not sign or not all(isinstance(s, str) for s in sign):
        raise HealthError("政策件 [refreeze].sign_fields 不合法（须非空字符串数组）")
    if not str(ref.get("source_line_key", "")).strip():
        raise HealthError("政策件 [refreeze].source_line_key 缺（拒载）")
    if ref.get("machine_self_sign") is not False:
        raise HealthError("政策件 [refreeze].machine_self_sign 必须为 false"
                          "（机器永不自冻——基线重冻须人签）")
    if not isinstance(ref.get("require_live_match"), bool):
        raise HealthError("政策件 [refreeze].require_live_match 必须是真布尔")
    tmpl = str(ref.get("confirm_command_template", ""))
    for token in ("{source}", "{evidence}", "{note}"):
        if token not in tmpl:
            raise HealthError(f"政策件 [refreeze].confirm_command_template 缺占位 {token}")


def _check_canary(can: dict) -> None:
    """金丝雀段装载即验（P0-5）：台账落点／身份键闭集／状态闭集／字段闭集／探针常量。"""
    for key in ("ledger", "fingerprint_prefix", "unknown_sentinel",
                "probe_prompt", "probe_session"):
        if not str(can.get(key, "")).strip():
            raise HealthError(f"政策件 [canary].{key} 缺（拒载）")
    for key in ("probe_max_tokens",):
        if not _is_int(can.get(key)) or int(can.get(key) or 0) <= 0:
            raise HealthError(f"政策件 [canary].{key} 须正整数")
    idkeys = can.get("identity_keys")
    if (not isinstance(idkeys, list) or not idkeys
            or not all(isinstance(k, str) and k.strip() for k in idkeys)):
        raise HealthError("政策件 [canary].identity_keys 不合法（须非空字符串数组）")
    if len(set(idkeys)) != len(idkeys):
        raise HealthError(f"政策件 [canary].identity_keys 有重复：{idkeys}")
    statuses = can.get("statuses")
    if (not isinstance(statuses, list) or not statuses
            or not all(isinstance(s, str) and s.strip() for s in statuses)):
        raise HealthError("政策件 [canary].statuses 不合法（须非空字符串数组）")
    if sorted(statuses) != sorted(CANARY_STATUS_SETS):
        raise HealthError(f"政策件 [canary].statuses 越状态闭集 {list(CANARY_STATUS_SETS)}：{statuses}")
    fields = can.get("fields")
    if (not isinstance(fields, list) or not fields
            or not all(isinstance(f, str) and f.strip() for f in fields)):
        raise HealthError("政策件 [canary].fields 不合法（须非空字符串数组）")
    if len(set(fields)) != len(fields):
        raise HealthError(f"政策件 [canary].fields 有重复：{fields}")


def _check_drift(drift: dict, closed: list[str]) -> None:
    if drift.get("mode") not in DRIFT_MODES:
        raise HealthError(f"政策件 [drift].mode={drift.get('mode')!r} 越漂移模式闭集 {list(DRIFT_MODES)}")
    direction = drift.get("direction")
    if not isinstance(direction, dict):
        raise HealthError("政策件 [drift].direction 不合法（须表）")
    if sorted(direction) != sorted(closed):
        raise HealthError(f"政策件 [drift].direction 与指标闭集对不上：闭集 {sorted(closed)}／"
                          f"映射 {sorted(direction)}")
    for n in sorted(direction):
        if direction[n] not in DIRECTIONS:
            raise HealthError(f"政策件 [drift].direction.{n}={direction[n]!r} 越方向闭集 {list(DIRECTIONS)}")
    delta = drift.get("warn_delta")
    if not isinstance(delta, dict):
        raise HealthError("政策件 [drift].warn_delta 不合法（须表）")
    if sorted(delta) != sorted(closed):
        raise HealthError(f"政策件 [drift].warn_delta 与指标闭集对不上：闭集 {sorted(closed)}／"
                          f"映射 {sorted(delta)}")
    for n in sorted(delta):
        if not _is_int(delta[n]):
            raise HealthError(f"政策件 [drift].warn_delta.{n}={delta[n]!r} 非整数")
        if delta[n] < 0:
            raise HealthError(f"政策件 [drift].warn_delta.{n}={delta[n]!r} 越值（阈不许负）")
    if drift.get("alarm_output") not in ALARM_OUTPUTS:
        raise HealthError(f"政策件 [drift].alarm_output={drift.get('alarm_output')!r} "
                          f"越报警出口闭集 {list(ALARM_OUTPUTS)}")
    if drift.get("auto_write") is not False:
        raise HealthError("政策件 [drift].auto_write 必须为 false"
                          "（机器不许自己写台账——报警只产候选，人确认才成 open 病灶）")
    if not str(drift.get("candidate_source", "")).strip():
        raise HealthError("政策件 [drift].candidate_source 缺（拒载）")
    if not str(drift.get("candidate_evidence_prefix", "")).strip():
        raise HealthError("政策件 [drift].candidate_evidence_prefix 缺（拒载）")


def policy_path(root: Path) -> Path:
    return Path(root) / POLICY_REL


# ==========================================================================
# 二、五指标现算（读源件现况，零手抄）
# ==========================================================================
def indicator_values(root: Path, policy: dict) -> dict[str, int]:
    """五指标现算（逐项现读源件；源件不在场／坏件即红——不猜默认值）。"""
    root = Path(root)
    out: dict[str, int] = {}
    for name in policy["schema"]["indicator_closed_set"]:
        spec = policy["indicators"][name]
        mode = str(spec["mode"])
        if mode == "toml-count":
            out[name] = _toml_count(root, spec)
        elif mode == "lesion-open":
            out[name] = _lesion_open(root, spec)
        elif mode == "gate-red-diff":
            out[name] = _gate_red_diff(root, spec, policy)
        elif mode == "model-snapshot":
            out[name] = _model_snapshot_drift(root, spec, policy)
        else:
            raise HealthError(f"指标 {name!r} 口径 {mode!r} 无实现（越口径闭集）")
    return out


# ==========================================================================
# 二之五、金丝雀台账读面（P0-5 模型快照身份）——现算零手抄；坏行红；缺席＝空
# ==========================================================================
def canary_rows(root: Path, policy: dict) -> tuple[list[dict], list[str]]:
    """金丝雀台账装载（字段闭集＋状态闭集即验；台账缺席＝空账不红——照
    gate-red-diff 的台账缺席先例；坏行＝红，fail-closed）。"""
    path = Path(root) / str(policy["canary"]["ledger"])
    if not path.is_file():
        return [], []
    fields = [str(f) for f in policy["canary"]["fields"]]
    statuses = [str(s) for s in policy["canary"]["statuses"]]
    rows: list[dict] = []
    problems: list[str] = []
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            problems.append(f"第 {i} 行不是 JSON（{exc}）")
            continue
        if not isinstance(row, dict):
            problems.append(f"第 {i} 行不是对象")
            continue
        extra = sorted(set(row) - set(fields))
        missing = sorted(set(fields) - set(row))
        if extra:
            problems.append(f"第 {i} 行多键 {extra}（字段闭集）")
        if missing:
            problems.append(f"第 {i} 行缺键 {missing}")
        if row.get("status") not in statuses:
            problems.append(f"第 {i} 行状态越闭集 {statuses}：{row.get('status')!r}")
        rows.append(row)
    return rows, problems


def snapshot_states(root: Path, policy: dict) -> dict[str, dict]:
    """金丝雀台账 → 各「端点#模型」的现势快照身份（最新有效行现算，零手抄）。

    现势口径：台账 append-only，**行序即时序**——每键取最后一行有效行；
    `status=error` 行不更新现势身份（传输抖动不是身份证据），`status=ok` 抄指纹、
    `status=unknown` 抄 unknown 哨兵（端点不给身份＝如实 unknown，不冒充已钉）。
    """
    rows, problems = canary_rows(root, policy)
    if problems:
        raise HealthError("金丝雀台账装载红（越字段／越状态闭集）——快照读数不可信："
                          + "；".join(problems[:3]))
    sentinel = str(policy["canary"]["unknown_sentinel"])
    states: dict[str, dict] = {}
    for row in rows:
        status = str(row.get("status", ""))
        if status == "error":
            continue
        endpoint = str(row.get("endpoint", ""))
        model = str(row.get("model", ""))
        key = f"{endpoint}#{model}"
        states[key] = {"key": key, "endpoint": endpoint, "model": model,
                       "current": str(row.get("fingerprint", "") or sentinel),
                       "status": status, "ts": str(row.get("ts", ""))}
    return states


def snapshot_map(root: Path, policy: dict) -> dict[str, str]:
    """现势快照身份的**可钉面**：只收已知指纹（unknown／空不进——不冒充已钉）。

    这是重冻（基线冻结）落 [baseline.model_snapshots] 的原料：期望只能钉已知，
    钉不住的键留在台账里如实 unknown，不伪造。
    """
    sentinel = str(policy["canary"]["unknown_sentinel"])
    return {key: s["current"] for key, s in snapshot_states(root, policy).items()
            if s["current"] and s["current"] != sentinel}


def _model_snapshot_drift(root: Path, spec: dict, policy: dict) -> int:
    """同名换指纹漂移现数：最新指纹 ≠ 冻结基线期望的键数（unknown／无数据不算）。"""
    base = policy["baseline"]
    expected = base.get("model_snapshots") or {}
    if base.get("state") != "frozen":
        return 0            # 无基线期望＝无从对起（不猜、不误报）
    sentinel = str(policy["canary"]["unknown_sentinel"])
    drift = 0
    for key, state in snapshot_states(root, policy).items():
        current = state["current"]
        if not current or current == sentinel:
            continue        # unknown／无数据：不算漂移（另在 snapshots 面如实报）
        want = expected.get(key)
        if want is not None and want != current:
            drift += 1
    return drift


def snapshot_report(root: Path, policy: dict) -> list[dict]:
    """快照身份对照面（status 的 snapshots 面行集：期望 vs 现势，逐键如实）。

    状态闭集（读面口径，非账面字段）：`ok`＝现势＝期望；`drifted`＝同名换指纹；
    `unknown`＝端点无快照能力（现势是 unknown——不冒充已钉，优先于期望判定）；
    `new`／`no_baseline`＝基线外新键（frozen／pending）；`no_data`＝期望在册但
    台账已无现势行（端点下线——不猜、如实另报）。
    """
    base = policy["baseline"]
    expected = base.get("model_snapshots") or {}
    sentinel = str(policy["canary"]["unknown_sentinel"])
    frozen = base.get("state") == "frozen"
    states = snapshot_states(root, policy)
    out: list[dict] = []
    for key in sorted(set(states) | set(expected)):
        state = states.get(key)
        if state is None:
            out.append({"key": key, "endpoint": key.rsplit("#", 1)[0],
                        "model": key.rsplit("#", 1)[-1],
                        "baseline": expected.get(key) or "", "current": "",
                        "state": "no_data", "ts": ""})
            continue
        current = state["current"]
        want = expected.get(key)
        if not current or current == sentinel:
            row_state = "unknown"          # 现势如实：端点不给身份＝unknown
        elif want is None:
            row_state = "new" if frozen else "no_baseline"
        elif current != want:
            row_state = "drifted"
        else:
            row_state = "ok"
        out.append({"key": key, "endpoint": state["endpoint"],
                    "model": state["model"], "baseline": want or "",
                    "current": current, "state": row_state, "ts": state["ts"]})
    return out


def _toml_count(root: Path, spec: dict) -> int:
    path = root / str(spec["file"])
    if not path.is_file():
        raise HealthError(f"指标源件不在场：{spec['file']}（fail-closed，不猜默认值）")
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise HealthError(f"指标源件解析失败：{spec['file']}（{exc}）")
    rows = doc.get(str(spec["table"]))
    if not isinstance(rows, list):
        raise HealthError(f"指标源件 {spec['file']} 缺数组段 [{spec['table']}]（fail-closed）")
    field = spec.get("field")
    if not field:
        return len(rows)
    value = str(spec.get("value", ""))
    return sum(1 for r in rows if isinstance(r, dict) and str(r.get(str(field), "")) == value)


def _lesion_open(root: Path, spec: dict) -> int:
    """病灶台账人报一手的 open 现数（复用病灶台账的字段闭集与状态机——不另设规则）。"""
    import lesion  # 病灶台账执法面（闭集／状态机住 lesion-policy.toml，core_law 键）
    pol_path = root / str(spec["policy"])
    try:
        lpol = lesion.load_policy(pol_path)
    except Exception as exc:  # noqa: BLE001 —— 病灶政策件坏了即红单
        raise HealthError(f"病灶政策件装载红：{exc}")
    ledger = root / str(spec["ledger"])
    try:
        rows, problems = lesion.load_ledger(ledger, lpol)
    except Exception as exc:  # noqa: BLE001
        raise HealthError(f"病灶账装载红：{exc}")
    if problems:
        raise HealthError("病灶账装载红：" + "；".join(problems[:3]))
    chain = lesion.chain_problems(rows, lpol)
    if chain:
        raise HealthError("病灶账链验红：" + "；".join(chain[:3]))
    entries = lesion.derive_human(rows, lpol)
    return sum(1 for e in entries if str(e.get("state")) == "open")


def current_red_set(root: Path, policy: dict) -> list[str]:
    """门禁红名单现算（门禁台账最近一行的红门——台账缺席即空名单，不猜）。"""
    spec = policy["indicators"]["gate_red_drift"]
    path = Path(root) / str(spec["ledger"])
    if not path.is_file():
        return []
    lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if not lines:
        return []
    try:
        row = json.loads(lines[-1])
    except json.JSONDecodeError as exc:
        raise HealthError(f"门禁台账末行不是 JSON：{exc}")
    gates = row.get(str(spec["state_key"]))
    if not isinstance(gates, dict):
        raise HealthError(f"门禁台账末行缺 {spec['state_key']} 面（fail-closed）")
    ok = str(spec["ok_value"])
    return sorted(k for k, v in gates.items() if str(v) != ok)


def _gate_red_diff(root: Path, spec: dict, policy: dict) -> int:
    red_now = set(current_red_set(root, policy))
    base = policy["baseline"]
    red_base = set(base.get("red_set") or []) if base.get("state") == "frozen" else set()
    return len(red_now - red_base)


# ==========================================================================
# 三、基线指纹（基线锚法源侧：源文件变 → 指纹失配 → 基线过期，不当漂移误报）
# ==========================================================================
def fingerprint_now(root: Path, policy: dict) -> dict[str, str | None]:
    out: dict[str, str | None] = {}
    for rel in policy["baseline"]["fingerprint_files"]:
        p = Path(root) / rel
        out[rel] = "sha256:" + hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None
    return out


def fingerprint_mismatches(root: Path, policy: dict) -> list[dict]:
    """基线指纹失配清单（纯函数：现算 vs 基线锚）。"""
    base = policy["baseline"]
    if base.get("state") != "frozen":
        return []
    anchored = {k: v for k, v in (base.get("fingerprints") or {}).items() if k != "note"}
    now = fingerprint_now(root, policy)
    out: list[dict] = []
    for rel in policy["baseline"]["fingerprint_files"]:
        expect = anchored.get(rel)
        actual = now.get(rel)
        if actual is None:
            out.append({"file": rel, "expected": expect, "actual": None,
                        "reason": "源件不在场"})
        elif expect != actual:
            out.append({"file": rel, "expected": expect, "actual": actual,
                        "reason": "指纹失配（源件已变——基线过期，不是指标漂移）"})
    return out


# ==========================================================================
# 四、漂移判定（只报劣化；改善不报；报警出口＝病灶候选，不落账）
# ==========================================================================
def compute_drift(current: dict[str, int], base: dict, policy: dict) -> list[dict]:
    """漂移现算（纯函数：现势 vs 基线；劣化 ≥ 阈即报，改善不报）。"""
    drift = policy["drift"]
    if base.get("state") != "frozen":
        return []
    values = base.get("values") or {}
    out: list[dict] = []
    for name in policy["schema"]["indicator_closed_set"]:
        if name not in values:
            continue
        direction = str(drift["direction"][name])
        threshold = int(drift["warn_delta"][name])
        b = int(values[name])
        c = int(current[name])
        worse_delta = (c - b) if direction == "higher-worse" else (b - c)
        if worse_delta < threshold:
            continue
        out.append({"indicator": name, "baseline": b, "current": c,
                    "delta": worse_delta, "threshold": threshold,
                    "direction": direction})
    return out


def build_candidates(drift: list[dict], policy: dict, root: Path) -> list[dict]:
    """漂移 → 病灶候选（候选态，不落账；带人确认命令）。"""
    d = policy["drift"]
    tmpl = str(policy["refreeze"]["confirm_command_template"])
    root_suffix = "" if Path(root).resolve() == REPO_ANCHOR else f" --root {Path(root).resolve()}"
    out: list[dict] = []
    for row in drift:
        name = str(row["indicator"])
        evidence = f"{d['candidate_evidence_prefix']}{name}"
        note = (f"漂移报警：{name} 基线 {row['baseline']} → 现势 {row['current']}"
                f"（劣化 {row['delta']} 格，阈 {row['threshold']}，方向 {row['direction']}）")
        cmd = tmpl.format(source=str(d["candidate_source"]), evidence=evidence,
                          note=note, root_suffix=root_suffix)
        out.append({"indicator": name, "source": str(d["candidate_source"]),
                    "evidence_ref": evidence, "note": note,
                    "baseline": row["baseline"], "current": row["current"],
                    "delta": row["delta"], "threshold": row["threshold"],
                    "landed": False,
                    "confirm_command": cmd,
                    "state": "candidate"})
    return out


# ==========================================================================
# 五、status（五指标现算＋对基线＋漂移报告，含基线指纹校验）
# ==========================================================================
def status(root: Path) -> dict:
    root = Path(root)
    policy = load_policy(policy_path(root))
    current = indicator_values(root, policy)
    base = policy["baseline"]
    mismatches = fingerprint_mismatches(root, policy)
    expired = bool(mismatches)
    alarms: list[str] = []
    notices: list[str] = []
    drift: list[dict] = []
    candidates: list[dict] = []
    if base.get("state") != "frozen":
        notices.append("基线未签（pending）——漂移不可判（机器永不自冻；"
                       "跑 health refreeze --dry-run 产待签件，人签后 --signed 落段）")
    else:
        if expired:
            for m in mismatches:
                alarms.append(f"基线过期须重冻：{m['file']} {m['reason']}")
        else:
            drift = compute_drift(current, base, policy)
            candidates = build_candidates(drift, policy, root)
            for row in drift:
                alarms.append(f"漂移报警：{row['indicator']} 劣化 {row['delta']} 格"
                              f"（基线 {row['baseline']} → 现势 {row['current']}，阈 {row['threshold']}）")
    return {
        "baseline_state": str(base.get("state", "")),
        "baseline": {"frozen_at": str(base.get("frozen_at", "")),
                     "signed_by": str(base.get("signed_by", "")),
                     "values": base.get("values") or {},
                     "red_set": base.get("red_set") or [],
                     "model_snapshots": base.get("model_snapshots") or {}},
        "indicators": current,
        "fingerprint": {"files": list(base.get("fingerprint_files") or []),
                        "mismatched": mismatches},
        # P0-5：快照身份对照面（逐「端点#模型」：期望 vs 现势，unknown／new／
        # no_data 如实各报各态——无快照能力不冒充已钉）。
        "snapshots": snapshot_report(root, policy),
        "baseline_expired": expired,
        "drift": drift,
        "candidates": candidates,
        "alarms": alarms,
        "notices": notices,
    }


# ==========================================================================
# 六、重冻（待签件 → 人签 → 落段；机器永不自冻）
# ==========================================================================
def _pending_path(root: Path, policy: dict, ts: str) -> Path:
    d = Path(root) / str(policy["refreeze"]["pending_dir"])
    d.mkdir(parents=True, exist_ok=True)
    stamp = ts.replace(":", "").replace("-", "")
    return d / f"{policy['refreeze']['pending_prefix']}{stamp}.toml"


def _render_inline_table(d: dict) -> str:
    return "{ " + ", ".join(f"{k} = {int(v)}" for k, v in sorted(d.items())) + " }"


def _render_inline_str_table(d: dict) -> str:
    return "{ " + ", ".join(f'"{k}" = "{v}"' for k, v in sorted(d.items())) + " }"


def _render_inline_list(items) -> str:
    return "[" + ", ".join(f'"{i}"' for i in items) + "]"


def refreeze_dry_run(root: Path) -> dict:
    """产待签重冻件（机器永不自冻——只产件，不落段）。"""
    root = Path(root)
    policy = load_policy(policy_path(root))
    current = indicator_values(root, policy)
    fps_now = fingerprint_now(root, policy)
    red_now = current_red_set(root, policy)
    # P0-5：快照期望随冻——新期望＝金丝雀台账现势的**可钉面**（unknown 不进，
    # 不冒充已钉）；旧期望＝基线里已冻结的期望表。
    snaps_now = snapshot_map(root, policy)
    base = policy["baseline"]
    anchored = {k: v for k, v in (base.get("fingerprints") or {}).items() if k != "note"}
    old_snaps = {k: str(v) for k, v in (base.get("model_snapshots") or {}).items()}
    body = {
        "old_values": {k: int(v) for k, v in (base.get("values") or {}).items()},
        "new_values": {k: int(v) for k, v in current.items()},
        "old_fingerprints": {k: str(v) for k, v in anchored.items() if v},
        "new_fingerprints": {k: str(v) for k, v in fps_now.items() if v},
        "old_red_set": list(base.get("red_set") or []),
        "new_red_set": list(red_now),
        "old_model_snapshots": old_snaps,
        "new_model_snapshots": {k: str(v) for k, v in snaps_now.items()},
    }
    ts = _utc_now()
    source_line = sha256_hex(canon(body))
    path = _pending_path(root, policy, ts)
    lines = [
        "# 健康指标面基线重冻待签件（待人签——机器永不自冻；人签后方可落段）。",
        "# 人签办法：只填下面 signed_by 与 signed_at 两行；其余一行不许动",
        "#   （「来源」行是正文指纹——正文一动来源行即失配，签发件当场作废）。",
        "# 落段命令：python3 health.py refreeze --signed " + str(path),
        f"generated_at = \"{ts}\"",
        "signed_by = \"\"",
        "signed_at = \"\"",
        f"\"{policy['refreeze']['source_line_key']}\" = \"{source_line}\"",
        f"old_values = {_render_inline_table(body['old_values'])}",
        f"new_values = {_render_inline_table(body['new_values'])}",
        f"old_red_set = {_render_inline_list(body['old_red_set'])}",
        f"new_red_set = {_render_inline_list(body['new_red_set'])}",
        "",
        "[old_fingerprints]",
    ]
    for k, v in sorted(body["old_fingerprints"].items()):
        lines.append(f'"{k}" = "{v}"')
    lines += ["", "[new_fingerprints]"]
    for k, v in sorted(body["new_fingerprints"].items()):
        lines.append(f'"{k}" = "{v}"')
    lines += ["", "[old_model_snapshots]"]
    for k, v in sorted(body["old_model_snapshots"].items()):
        lines.append(f'"{k}" = "{v}"')
    lines += ["", "[new_model_snapshots]"]
    for k, v in sorted(body["new_model_snapshots"].items()):
        lines.append(f'"{k}" = "{v}"')
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"pending": str(path), "source_line": source_line,
            "old_values": body["old_values"], "new_values": body["new_values"],
            "old_red_set": body["old_red_set"], "new_red_set": body["new_red_set"],
            "old_model_snapshots": body["old_model_snapshots"],
            "new_model_snapshots": body["new_model_snapshots"],
            "signed_by": "", "signed_at": "",
            "note": "待签件已产（未落段）——人填 signed_by 与 signed_at 后跑 "
                    "health refreeze --signed <件> 落段"}


def _parse_signed(path: Path, policy: dict) -> tuple[dict, str, dict]:
    """装载签发件并校验（无来源行＝伪签发件；来源行与正文对不上＝正文被改过）。"""
    path = Path(path)
    if not path.is_file():
        raise HealthError(f"签发件缺件：{path}（fail-closed）")
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise HealthError(f"签发件解析失败：{exc}")
    key = str(policy["refreeze"]["source_line_key"])
    source_line = str(doc.get(key, "") or "")
    if not source_line.strip():
        raise HealthError(f"签发件无来源行（{key}）——伪签发件，拒")
    skip = {"generated_at", key} | set(policy["refreeze"]["sign_fields"])
    body = {k: v for k, v in doc.items() if k not in skip}
    expect = sha256_hex(canon(body))
    if expect != source_line:
        raise HealthError("签发件来源行与正文对不上（正文被改过）——伪签发件，拒")
    for field in policy["refreeze"]["sign_fields"]:
        if not str(doc.get(field, "") or "").strip():
            raise HealthError(f"签发件缺 {field}（人签才生效——机器永不自冻）")
    signed_at = str(doc.get("signed_at", "")).strip()
    try:
        datetime.strptime(signed_at, "%Y-%m-%d")
    except ValueError:
        raise HealthError(f"签发件 signed_at={signed_at!r} 不是日期（须 YYYY-MM-DD）")
    return body, source_line, doc


def refreeze_signed(root: Path, signed_path: Path) -> dict:
    """落段（校验签发件 → 改 [baseline] → 记重冻记录；旧值留痕）。"""
    root = Path(root)
    policy = load_policy(policy_path(root))
    body, source_line, doc = _parse_signed(signed_path, policy)
    closed = list(policy["schema"]["indicator_closed_set"])
    new_values = body.get("new_values")
    if not isinstance(new_values, dict):
        raise HealthError("签发件缺 new_values（正文不完整）")
    lack = [n for n in closed if n not in new_values]
    if lack:
        raise HealthError(f"签发件 new_values 缺指标 {lack}（指标闭集不全）")
    extra = sorted(set(new_values) - set(closed))
    if extra:
        raise HealthError(f"签发件 new_values 越指标闭集 {extra}")
    for n in closed:
        if not _is_int(new_values[n]):
            raise HealthError(f"签发件 new_values.{n}={new_values[n]!r} 非整数")
    if policy["refreeze"].get("require_live_match"):
        live = indicator_values(root, policy)
        if {k: int(v) for k, v in new_values.items()} != live:
            raise HealthError("签发件与现势对不上——签的不是盘上读数（重签或先理清漂移）")
    new_fps = body.get("new_fingerprints") or {}
    if not isinstance(new_fps, dict):
        raise HealthError("签发件 new_fingerprints 不合法（须表）")
    new_red = body.get("new_red_set") or []
    if not isinstance(new_red, list) or not all(isinstance(r, str) for r in new_red):
        raise HealthError("签发件 new_red_set 不合法（须字符串数组）")
    # P0-5：快照期望随签——签发件 new_model_snapshots 键值须非空字符串
    # （unknown／空不进锚——不冒充已钉）。
    new_snaps = body.get("new_model_snapshots") or {}
    if not isinstance(new_snaps, dict):
        raise HealthError("签发件 new_model_snapshots 不合法（须表）")
    for k, v in new_snaps.items():
        if not str(k).strip():
            raise HealthError("签发件 new_model_snapshots 有空键（须「端点#模型」）")
        if not isinstance(v, str) or not v.strip():
            raise HealthError(f"签发件 new_model_snapshots.{k} 值须非空字符串指纹")
    base = policy["baseline"]
    old_values = {k: int(v) for k, v in (base.get("values") or {}).items()}
    old_anchored = {k: str(v) for k, v in (base.get("fingerprints") or {}).items() if k != "note"}
    old_red = list(base.get("red_set") or [])
    old_snaps = {k: str(v) for k, v in (base.get("model_snapshots") or {}).items()}
    if policy["refreeze"].get("require_live_match"):
        live_snaps = snapshot_map(root, policy)
        if {k: str(v) for k, v in new_snaps.items()} != live_snaps:
            raise HealthError("签发件 new_model_snapshots 与现势对不上——"
                              "签的不是盘上金丝雀读数（重探或先理清快照漂移）")
    signed_by = str(doc.get("signed_by", "") or "").strip()
    signed_at = str(doc.get("signed_at", "") or "").strip()
    ts = _utc_now()
    _land_baseline(root, policy, new_values, new_fps, new_red, new_snaps,
                   signed_by, signed_at, ts)
    record = {"ts": ts, "signed_by": signed_by, "signed_at": signed_at,
              "old_values": old_values, "new_values": {k: int(v) for k, v in new_values.items()},
              "old_fingerprints": old_anchored, "new_fingerprints": {k: str(v) for k, v in new_fps.items()},
              "old_red_set": old_red, "new_red_set": list(new_red),
              "old_model_snapshots": old_snaps,
              "new_model_snapshots": {k: str(v) for k, v in new_snaps.items()},
              "source_line": source_line}
    _append_record(root, policy, record)
    return {"landed": True, "old_values": old_values,
            "new_values": {k: int(v) for k, v in new_values.items()},
            "old_red_set": old_red, "new_red_set": list(new_red),
            "old_model_snapshots": old_snaps,
            "new_model_snapshots": {k: str(v) for k, v in new_snaps.items()},
            "signed_by": signed_by, "signed_at": signed_at,
            "source_line": source_line,
            "record_path": str(root / str(policy["refreeze"]["record_path"]))}


def _section_span(lines: list[str], name: str) -> tuple[int, int]:
    start = -1
    for i, ln in enumerate(lines):
        if ln.strip() == f"[{name}]":
            start = i
            break
    if start < 0:
        raise HealthError(f"政策件缺段 [{name}]（落段拒——fail-closed）")
    end = len(lines)
    for j in range(start + 1, len(lines)):
        s = lines[j].strip()
        if s.startswith("[") and s != f"[{name}]" and not s.startswith(f"[{name}."):
            end = j
            break
    return start, end


def _replace_key_line(lines: list[str], name: str, key: str, new_line: str) -> list[str]:
    start, end = _section_span(lines, name)
    for i in range(start, end):
        if lines[i].split("=")[0].strip() == key:
            lines[i] = new_line
            return lines
    raise HealthError(f"政策件 [{name}] 缺键 {key}（落段拒——fail-closed）")


def _land_baseline(root: Path, policy: dict, new_values: dict, new_fps: dict,
                   new_red: list, new_snaps: dict,
                   signed_by: str, signed_at: str, ts: str) -> None:
    """把签发件落进 [baseline] 段（文本级就地改写——不动本段以外的字）。"""
    path = policy_path(root)
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    lines = _replace_key_line(lines, "baseline", "state", 'state = "frozen"')
    lines = _replace_key_line(lines, "baseline", "frozen_at", f'frozen_at = "{ts}"')
    lines = _replace_key_line(lines, "baseline", "signed_by", f'signed_by = "{signed_by}"')
    lines = _replace_key_line(lines, "baseline", "values", f"values = {_render_inline_table(new_values)}")
    lines = _replace_key_line(lines, "baseline", "red_set", f"red_set = {_render_inline_list(new_red)}")
    start, end = _section_span(lines, "baseline.fingerprints")
    block = [f'"{k}" = "{v}"' for k, v in sorted(new_fps.items())]
    lines = lines[:start + 1] + block + lines[end:]
    # P0-5：快照期望随落段（同 fingerprints 的段级就地替换；unknown 已在签发件
    # 校验挡外——落进锚的只有已知指纹）。
    start, end = _section_span(lines, "baseline.model_snapshots")
    block = [f'"{k}" = "{v}"' for k, v in sorted(new_snaps.items())]
    lines = lines[:start + 1] + block + lines[end:]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _append_record(root: Path, policy: dict, record: dict) -> None:
    """重冻记录（append-only；字段闭集越型即拒）。"""
    fields = list(policy["refreeze"]["record_fields"])
    extra = sorted(set(record) - set(fields))
    lack = sorted(set(fields) - set(record))
    if extra or lack:
        raise HealthError(f"重冻记录字段越闭集：多键 {extra}／缺键 {lack}（须 {fields}）")
    path = Path(root) / str(policy["refreeze"]["record_path"])
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


# ==========================================================================
# 七、负例自证（闸可杀：坏料必被抓住）
# ==========================================================================
def selftest(root: Path = ROOT) -> int:
    """负例自证：沙箱里跑六型坏料，坏料必被抓住（红＝闸失灵）。"""
    checks: list[tuple[str, bool]] = []
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp) / "repo"
        law = base / PATHS.rel("core_law")
        law.mkdir(parents=True)
        policy_src = policy_path(root)
        if not policy_src.is_file():
            return emit("reject", [f"政策件缺件：{policy_src}"], 1)
        text = policy_src.read_text(encoding="utf-8")
        target = law / "health-policy.toml"

        def put(t: str) -> None:
            target.write_text(t, encoding="utf-8")

        def red(name: str, fn) -> None:
            try:
                fn()
            except HealthError:
                checks.append((name, True))
            except Exception as exc:  # noqa: BLE001 —— 坏料被抓住即为红单成立
                checks.append((f"{name}（错型：{exc}）", True))
            else:
                checks.append((name, False))

        def patched(old: str, new: str):
            """打坏政策件 → 装载 → 复原（每型独立，坏料不串味）。"""
            def go() -> None:
                put(text.replace(old, new))
                try:
                    load_policy(target)
                finally:
                    put(text)
            return go

        red("坏料①指标闭集带重复拒载", patched(
            'indicator_closed_set = ["yellow_count", "broken_count", "lesion_open", "gate_red_drift", "ruling_backlog", "model_snapshot_drift"]',
            'indicator_closed_set = ["yellow_count", "yellow_count", "lesion_open", "gate_red_drift", "ruling_backlog", "model_snapshot_drift"]'))
        red("坏料②阈越值（负数）拒载", patched(
            'warn_delta = { yellow_count = 1, broken_count = 1, lesion_open = 1, gate_red_drift = 1, ruling_backlog = 1, model_snapshot_drift = 1 }',
            'warn_delta = { yellow_count = -1, broken_count = 1, lesion_open = 1, gate_red_drift = 1, ruling_backlog = 1, model_snapshot_drift = 1 }'))
        red("坏料③政策件缺段拒载", patched("[drift]\n", ""))
        red("坏料④指标段越闭集拒载", patched(
            "[indicators.yellow_count]\n", "[indicators.not_a_metric]\n"))
        red("坏料⑤机器自冻拒（machine_self_sign=true）", patched(
            "machine_self_sign = false", "machine_self_sign = true"))
        red("坏料⑦金丝雀状态越闭集拒载", patched(
            'statuses = ["ok", "unknown", "error"]',
            'statuses = ["ok", "unknown", "error", "guess"]'))

        def forged() -> None:
            put(text)
            forged_file = law / "forged-signed.toml"
            forged_file.write_text('signed_by = "某甲"\nsigned_at = "2026-11-20"\n'
                                   'new_values = { yellow_count = 0 }\n', encoding="utf-8")
            _parse_signed(forged_file, load_policy(target))

        red("坏料⑥无来源行签发件拒", forged)
        put(text)
    failed = [n for n, ok in checks if not ok]
    detail = {"checks": [{"name": n, "red": ok} for n, ok in checks], "failed": failed}
    if failed:
        return emit("red", detail, 1)
    return emit("ok", detail, 0)


def _write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


# ==========================================================================
# 八、CLI 面
# ==========================================================================
def _take_option(args: list[str], name: str) -> tuple[str | None, list[str]]:
    """取 --name <value>（缺值＝用法错）。"""
    if name not in args:
        return None, list(args)
    i = args.index(name)
    if i + 1 >= len(args):
        raise HealthError(f"用法错：{name} 缺值")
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
    except HealthError as exc:
        return emit("reject", [str(exc)], 2)

    if not args:
        print(__doc__.splitlines()[0])
        print("用法：status [--emit-candidates <件>]｜refreeze --dry-run｜"
              "refreeze --signed <件>｜--selftest")
        return emit("ok", {"policy": POLICY_REL}, 0)
    if args[0] == "--selftest":
        return selftest(root)

    cmd, rest = args[0], args[1:]
    try:
        if cmd == "status":
            emit_path, rest = _take_option(rest, "--emit-candidates")
            if rest:
                return emit("reject", [f"用法错：status 多余参数 {rest}"], 2)
            detail = status(root)
            if emit_path:
                p = Path(emit_path)
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(json.dumps(detail["candidates"], ensure_ascii=False,
                                        indent=2, sort_keys=True) + "\n", encoding="utf-8")
                detail["candidates_file"] = str(p)
            return emit("red" if detail["alarms"] else "ok", detail,
                        1 if detail["alarms"] else 0)
        if cmd == "refreeze":
            signed, rest = _take_option(rest, "--signed")
            dry = "--dry-run" in rest
            if dry:
                rest = [a for a in rest if a != "--dry-run"]
            if rest:
                return emit("reject", [f"用法错：refreeze 多余参数 {rest}"], 2)
            if dry:
                return emit("ok", refreeze_dry_run(root), 0)
            if signed:
                return emit("ok", refreeze_signed(root, Path(signed)), 0)
            return emit("reject", ["重冻须人签：机器永不自冻——"
                                   "refreeze --dry-run 产待签件，人签后 --signed <件> 落段"], 1)
        return emit("reject", [f"未知子命令 {cmd!r}"], 2)
    except HealthError as exc:
        return emit("reject", [str(exc)], 1)


if __name__ == "__main__":
    sys.exit(main(sys.argv))

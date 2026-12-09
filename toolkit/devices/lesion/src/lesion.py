#!/usr/bin/env python3
"""病灶台账（lesion）——病灶源闭集五路＋状态机＋聚合索引纪律；人报一手记录口＋机器四路现算聚合。

用法：
    python3 lesion.py report <source> --evidence <ref> [--note <text>]  # 人报一手记录
    python3 lesion.py list [--state <s>]                                # 聚合现势
    python3 lesion.py mark <id> --state <s>                             # 状态转移
    python3 lesion.py policy                                           # 读面：现读政策件（闭集）
    python3 lesion.py machine                                          # 读面：机器四路现算（不含人报账）
    python3 lesion.py human                                            # 读面：人报账派生现势
    python3 lesion.py --selftest                                        # 负例自证
退出码：0＝绿；1＝有红；2＝用法错。
stdout 末行输出单行 JSON（tool/status/detail/forms_pending）。
（P4-B12 开口面：policy／machine／human 三条具名子命令——只读面，逐条有契约。）

判据住 lesion-policy.toml（core_law 键；源闭集五值／条目字段闭集／状态机／聚合纪律／接线／账字段闭集）；
本件只求值，代码零私设规则（闭集、字段、转移、账路、传感器口径全部现读政策件）。

纪律（照本仓红线下规矩）：
  · 台账是索引不是拷贝：机器四路病灶现读源件现算，不落账；人报行是台账的一手行。
  · 账是只追加＋哈希链：历史行一字不改；状态转移靠事件行推进。
  · 终态不回退：cleared／withdrawn 不许退回（翻案走 FB 通道留痕，不走台账改行）。
  · 传感器路本轮只读：人报口不许代写传感器路（自动写入归轮 3 触发器）。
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
TOOL = "lesion"
POLICY_REL = PATHS.rel("core_law", "lesion-policy.toml")

REQUIRED_SECTIONS = ("schema", "entry", "aggregate", "wiring", "ledger")
REQUIRED_ENTRY_FIELDS = ("id", "source", "evidence_ref", "found_at", "state", "note")
REQUIRED_LEDGER_FIELDS = ("id", "event", "source", "evidence_ref", "found_at", "state",
                          "prev_state", "note", "ts", "prev", "hash")
SOURCE_KINDS = ("machine", "human")
SENSOR_KEYS = {
    "toml-status": ("file", "table", "id_field", "status_field", "status_value"),
    "ndjson": ("file", "id_field"),
    "mutation-target": ("dir", "ext", "id_field"),
}


class LesionError(Exception):
    """病灶台账面的红（失败关闭，不猜、不默认）。"""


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


def row_hash(body: dict, prev: str) -> str:
    b = {k: v for k, v in body.items() if k not in ("prev", "hash")}
    return sha16(prev + "|" + canon(b))


# ==========================================================================
# 一、政策件装载（fail-closed：缺段／越闭集／坏值一律拒载）
# ==========================================================================
def load_policy(path: Path) -> dict:
    """读政策件并即验（缺段、越闭集、坏类型＝拒载，不猜默认值）。"""
    path = Path(path)
    if not path.is_file():
        raise LesionError(f"政策件缺件：{path}（fail-closed，不跳过）")
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise LesionError(f"政策件解析失败：{exc}")
    missing = [s for s in REQUIRED_SECTIONS if s not in doc]
    if missing:
        raise LesionError(f"政策件缺段：{'、'.join(missing)}（fail-closed，不跳过）")

    _check_schema(doc["schema"])
    _check_entry(doc["entry"])
    _check_aggregate(doc["aggregate"])
    _check_wiring(doc["wiring"], doc["ledger"])
    _check_ledger(doc["ledger"])
    return doc


def _check_schema(schema: dict) -> None:
    sources = schema.get("sources")
    if (not isinstance(sources, list) or not sources
            or not all(isinstance(s, str) and s.strip() for s in sources)):
        raise LesionError("政策件 [schema].sources 源闭集不合法（须非空字符串数组）")
    if len(set(sources)) != len(sources):
        raise LesionError(f"政策件 [schema].sources 源闭集有重复：{sources}")
    kinds = schema.get("source_kinds")
    if not isinstance(kinds, dict) or set(kinds) != set(sources):
        got = sorted(kinds) if isinstance(kinds, dict) else kinds
        raise LesionError(f"政策件 [schema].source_kinds 与源闭集对不上：闭集 {sorted(sources)}／映射 {got}")
    for name, kind in sorted(kinds.items()):
        if kind not in SOURCE_KINDS:
            raise LesionError(f"政策件 [schema].source_kinds[{name}]={kind!r} 越种类闭集 {list(SOURCE_KINDS)}")


def _check_entry(entry: dict) -> None:
    fields = entry.get("fields")
    if (not isinstance(fields, list) or len(fields) != len(REQUIRED_ENTRY_FIELDS)
            or set(fields) != set(REQUIRED_ENTRY_FIELDS)):
        raise LesionError(f"政策件 [entry].fields 字段闭集与约定不符"
                          f"（须 {list(REQUIRED_ENTRY_FIELDS)}）：{fields!r}")
    states = entry.get("states")
    if (not isinstance(states, list) or not states
            or not all(isinstance(s, str) and s.strip() for s in states)):
        raise LesionError("政策件 [entry].states 状态闭集不合法（须非空字符串数组）")
    if len(set(states)) != len(states):
        raise LesionError(f"政策件 [entry].states 状态闭集有重复：{states}")
    if entry.get("initial_state") not in states:
        raise LesionError(f"政策件 [entry].initial_state={entry.get('initial_state')!r} 越状态闭集 {states}")
    transitions = entry.get("transitions")
    if not isinstance(transitions, dict) or set(transitions) != set(states):
        raise LesionError(f"政策件 [entry].transitions 与状态闭集对不上：闭集 {sorted(states)}／"
                          f"映射 {sorted(transitions) if isinstance(transitions, dict) else transitions}")
    for st, targets in sorted(transitions.items()):
        if not isinstance(targets, list) or not all(isinstance(t, str) for t in targets):
            raise LesionError(f"政策件 [entry].transitions[{st}] 不合法（须字符串数组）")
        for t in targets:
            if t not in states:
                raise LesionError(f"政策件 [entry].transitions[{st}] 的目标态 {t!r} 越状态闭集 {states}")
    for st in entry.get("terminal_states", []):
        if st not in states:
            raise LesionError(f"政策件 [entry].terminal_states 里的 {st!r} 越状态闭集 {states}")


def _check_aggregate(agg: dict) -> None:
    sources = None
    human = agg.get("human_source")
    machine = agg.get("machine_sources")
    if not isinstance(machine, list) or not machine:
        raise LesionError("政策件 [aggregate].machine_sources 不合法（须非空数组）")
    modes = agg.get("sensor_modes")
    if not isinstance(modes, list) or not modes or not all(isinstance(m, str) for m in modes):
        raise LesionError("政策件 [aggregate].sensor_modes 不合法（须非空字符串数组）")
    sensors = agg.get("sensors")
    if not isinstance(sensors, dict) or set(sensors) != set(machine):
        got = sorted(sensors) if isinstance(sensors, dict) else sensors
        raise LesionError(f"政策件 [aggregate].sensors 与机器源闭集对不上：机器源 {sorted(machine)}／"
                          f"传感器 {got}")
    for name, spec in sorted(sensors.items()):
        if not isinstance(spec, dict):
            raise LesionError(f"政策件 [aggregate].sensors.{name} 不合法（须表）")
        mode = spec.get("mode")
        if mode not in modes:
            raise LesionError(f"政策件 [aggregate].sensors.{name}.mode={mode!r} 越传感器模式闭集 {modes}")
        for key in SENSOR_KEYS.get(mode, ()):
            if not str(spec.get(key, "")).strip():
                raise LesionError(f"政策件 [aggregate].sensors.{name} 缺必填键 {key!r}")
    return None


def _check_wiring(wiring: dict, ledger: dict) -> None:
    events = ledger.get("events")
    if not isinstance(events, list) or not events:
        raise LesionError("政策件 [ledger].events 不合法（须非空数组）")
    for key in ("report_event", "mark_event"):
        if wiring.get(key) not in events:
            raise LesionError(f"政策件 [wiring].{key}={wiring.get(key)!r} 越事件闭集 {events}")
    if wiring.get("report_event") == wiring.get("mark_event"):
        raise LesionError("政策件 [wiring].report_event 与 mark_event 同值（两种事件须可区分）")
    if wiring.get("sensor_auto_write") is not False:
        raise LesionError("政策件 [wiring].sensor_auto_write 必须为 false"
                          "（本轮只接人报口＋读聚合；传感器自动写入归轮 3 触发器，不许半实现）")
    rnd = wiring.get("sensor_auto_write_round")
    if not isinstance(rnd, int) or isinstance(rnd, bool) or rnd < 1:
        raise LesionError(f"政策件 [wiring].sensor_auto_write_round 不合法（正整数）：{rnd!r}")


def _check_ledger(ledger: dict) -> None:
    fields = ledger.get("fields")
    if (not isinstance(fields, list) or len(fields) != len(REQUIRED_LEDGER_FIELDS)
            or set(fields) != set(REQUIRED_LEDGER_FIELDS)):
        raise LesionError(f"政策件 [ledger].fields 字段闭集与约定不符"
                          f"（须 {list(REQUIRED_LEDGER_FIELDS)}）：{fields!r}")
    events = ledger.get("events")
    if not isinstance(events, list) or not events or not all(isinstance(e, str) for e in events):
        raise LesionError("政策件 [ledger].events 不合法（须非空字符串数组）")
    if len(set(events)) != len(events):
        raise LesionError(f"政策件 [ledger].events 有重复：{events}")
    if not isinstance(ledger.get("genesis"), str) or not ledger["genesis"]:
        raise LesionError("政策件 [ledger].genesis 不合法（须非空字符串）")
    if not isinstance(ledger.get("path"), str) or not ledger["path"]:
        raise LesionError("政策件 [ledger].path 不合法（须非空字符串）")


def policy_path(root: Path) -> Path:
    return Path(root) / POLICY_REL


def ledger_path(root: Path, policy: dict) -> Path:
    return Path(root) / str(policy["ledger"]["path"])


# ==========================================================================
# 二、账（append-only＋哈希链；字段闭集现读政策件）
# ==========================================================================
def load_ledger(path: Path, policy: dict) -> tuple[list[dict], list[str]]:
    """装载病灶账并即验（越型事件／多键／缺键／越源／越态＝红单）。"""
    fields = list(policy["ledger"]["fields"])
    events = list(policy["ledger"]["events"])
    sources = list(policy["schema"]["sources"])
    states = list(policy["entry"]["states"])
    rows: list[dict] = []
    problems: list[str] = []
    path = Path(path)
    if not path.exists():
        return rows, problems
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
        if row.get("event") not in events:
            problems.append(f"第 {i} 行事件越闭集 {events}：{row.get('event')!r}")
        if row.get("source") not in sources:
            problems.append(f"第 {i} 行 source 越源闭集 {sources}：{row.get('source')!r}")
        if row.get("state") not in states:
            problems.append(f"第 {i} 行状态越闭集 {states}：{row.get('state')!r}")
        rows.append(row)
    return rows, problems


def chain_problems(rows: list[dict], policy: dict) -> list[str]:
    """账链自洽（纯函数）：prev 链断／hash 对不上即红。"""
    problems: list[str] = []
    prev = str(policy["ledger"]["genesis"])
    for i, row in enumerate(rows, start=1):
        if row.get("prev") != prev:
            problems.append(f"第 {i} 行 prev 链断（对上条的 hash）")
        if "hash" in row:
            expect = row_hash(row, str(row.get("prev", "")))
            if row.get("hash") != expect:
                problems.append(f"第 {i} 行 hash 对不上（账本被改过）")
        prev = str(row.get("hash", prev))
    return problems


def check_chain(path: Path, policy: dict) -> list[str]:
    rows, problems = load_ledger(path, policy)
    return problems + chain_problems(rows, policy)


def body_fields(policy: dict) -> list[str]:
    return [f for f in policy["ledger"]["fields"] if f not in ("prev", "hash")]


def append_event(draft: dict, path: Path, policy: dict) -> dict:
    """追加一行病灶账（字段闭集越型即拒；prev/hash 由本件补；只追加不改历史行）。"""
    fields = body_fields(policy)
    extra = sorted(set(draft) - set(fields))
    missing = sorted(set(fields) - set(draft))
    if extra or missing:
        raise LesionError(f"病灶账行字段越闭集：多键 {extra}／缺键 {missing}（须 {fields}）")
    if draft.get("event") not in policy["ledger"]["events"]:
        raise LesionError(f"病灶账事件越闭集 {policy['ledger']['events']}：{draft.get('event')!r}")
    path = Path(path)
    rows, problems = load_ledger(path, policy)
    if problems:
        raise LesionError("病灶账本身坏了：" + "；".join(problems[:3]))
    chain = chain_problems(rows, policy)
    if chain:
        raise LesionError("病灶账链验红：" + "；".join(chain[:3]))
    body = dict(draft)
    body["prev"] = str(rows[-1]["hash"]) if rows else str(policy["ledger"]["genesis"])
    body["hash"] = row_hash(body, body["prev"])
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(body, ensure_ascii=False, sort_keys=True) + "\n")
    return body


# ==========================================================================
# 三、人报行现势（事件推导，不设内存态）
# ==========================================================================
def derive_human(rows: list[dict], policy: dict) -> list[dict]:
    """从事件账单遍推导人报病灶的现势（字段闭集＝entry.fields）。"""
    entry = policy["entry"]
    report_event = str(policy["wiring"]["report_event"])
    mark_event = str(policy["wiring"]["mark_event"])
    initial = str(entry["initial_state"])
    entries: dict[str, dict] = {}
    order: list[str] = []
    for row in rows:
        lid = str(row.get("id", ""))
        if not lid:
            continue
        if lid not in entries:
            entries[lid] = {"id": lid, "source": str(row.get("source", "")),
                            "evidence_ref": str(row.get("evidence_ref", "")),
                            "found_at": str(row.get("found_at", "")), "state": initial,
                            "note": str(row.get("note", ""))}
            order.append(lid)
        ev = str(row.get("event", ""))
        if ev == report_event:
            entries[lid].update(source=str(row.get("source", "")),
                                evidence_ref=str(row.get("evidence_ref", "")),
                                found_at=str(row.get("found_at", "")),
                                note=str(row.get("note", "")),
                                state=initial)
        elif ev == mark_event:
            entries[lid]["state"] = str(row.get("state", ""))
    return [entries[l] for l in order]


# ==========================================================================
# 四、机器四路现算（索引不是拷贝——源件是唯一真源）
# ==========================================================================
def _parse_mutations(path: Path) -> list[dict]:
    """解析 .mutations 件（照 mutation-policy.toml（core_law 键）的 [format] 段形态）。"""
    out: list[dict] = []
    cur: dict | None = None
    minus: list[str] = []
    plus: list[str] = []

    def flush() -> None:
        nonlocal cur, minus, plus
        if cur is not None:
            cur["minus_block"] = "\n".join(minus)
            cur["plus_block"] = "\n".join(plus)
            out.append(cur)
        cur, minus, plus = None, [], []

    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.rstrip()
        if not line.strip():
            flush()
            continue
        if line.startswith("#"):
            continue
        if line.startswith("mutation "):
            flush()
            cur = {"mutation": line[len("mutation "):].strip()}
            continue
        if cur is None:
            continue
        if line.startswith("- "):
            minus.append(line[2:])
            continue
        if line.startswith("+ "):
            plus.append(line[2:])
            continue
        for key in ("detects", "target", "only"):
            if line.startswith(key + " "):
                cur[key] = line[len(key) + 1:].strip()
                break
    flush()
    return out


def machine_lesions(root: Path, policy: dict) -> list[dict]:
    """机器四路病灶现算（读源件现况，不落账）。"""
    root = Path(root)
    agg = policy["aggregate"]
    out: list[dict] = []
    for source in agg["machine_sources"]:
        spec = agg["sensors"][source]
        mode = str(spec["mode"])
        if mode == "toml-status":
            path = root / str(spec["file"])
            if not path.is_file():
                continue
            try:
                doc = tomllib.loads(path.read_text(encoding="utf-8"))
            except tomllib.TOMLDecodeError:
                continue
            for row in doc.get(str(spec["table"])) or []:
                if not isinstance(row, dict):
                    continue
                if str(row.get(str(spec["status_field"]), "")) != str(spec["status_value"]):
                    continue
                ident = str(row.get(str(spec["id_field"]), ""))
                if not ident:
                    continue
                out.append({"id": f"{source}/{ident}", "source": source,
                            "evidence_ref": f"{spec.get('evidence_prefix', '')}{ident}",
                            "found_at": "", "state": str(policy["entry"]["initial_state"]),
                            "note": str(row.get(str(spec.get("note_field", "")), "") or "")})
        elif mode == "ndjson":
            path = root / str(spec["file"])
            if not path.is_file():
                continue
            for line in path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(row, dict):
                    continue
                ident = str(row.get(str(spec["id_field"]), ""))
                if not ident:
                    continue
                out.append({"id": f"{source}/{ident}", "source": source,
                            "evidence_ref": f"{spec.get('evidence_prefix', '')}{ident}",
                            "found_at": str(row.get(str(spec.get("ts_field", "")), "") or ""),
                            "state": str(policy["entry"]["initial_state"]),
                            "note": str(row.get(str(spec.get("note_field", "")), "") or "")})
        elif mode == "mutation-target":
            d = root / str(spec["dir"])
            if not d.is_dir():
                continue
            for f in sorted(d.glob("*" + str(spec["ext"]))):
                for idx, mut in enumerate(_parse_mutations(f), start=1):
                    target_rel = str(mut.get("target", ""))
                    if not target_rel:
                        continue
                    target = root / target_rel
                    why = ""
                    if not target.is_file():
                        why = f"靶件不在场：{target_rel}"
                    else:
                        block = str(mut.get("minus_block", ""))
                        n = target.read_text(encoding="utf-8", errors="replace").count(block) if block else 0
                        if n != 1:
                            why = f"靶行块在靶件内出现 {n} 次（须恰 1 次）"
                    if not why:
                        continue
                    ident = f"{f.stem}#{idx}"
                    out.append({"id": f"{source}/{ident}", "source": source,
                                "evidence_ref": f"{spec.get('evidence_prefix', '')}{f.name}#{idx}",
                                "found_at": "", "state": str(policy["entry"]["initial_state"]),
                                "note": f"{mut.get('mutation', '')}——{why}"})
    return out


# ==========================================================================
# 五、执法面（report／list／mark）
# ==========================================================================
def report(*, root: Path, source: str, evidence: str, note: str = "") -> dict:
    """人报一手记录（只接人报口；证据引用必填；落 reported 行）。"""
    root = Path(root)
    policy = load_policy(policy_path(root))
    sources = list(policy["schema"]["sources"])
    human = str(policy["aggregate"]["human_source"])
    if source not in sources:
        raise LesionError(f"源 {source!r} 越源闭集 {sources}")
    if source != human:
        raise LesionError(f"传感器路〈{source}〉不由人报口代写"
                          f"（本轮只接人报口；传感器自动写入归轮 "
                          f"{policy['wiring']['sensor_auto_write_round']} 触发器）")
    if not evidence or not str(evidence).strip():
        raise LesionError("人报必须带证据引用（证据引用必填——病灶要有可查的出处）")
    ts = _utc_now()
    lid = "le-" + sha16(f"{source}|{evidence}|{ts}")
    state = str(policy["entry"]["initial_state"])
    draft = {"id": lid, "event": str(policy["wiring"]["report_event"]), "source": source,
             "evidence_ref": str(evidence).strip(), "found_at": ts, "state": state,
             "prev_state": "", "note": note or "", "ts": ts}
    append_event(draft, ledger_path(root, policy), policy)
    return {"id": lid, "source": source, "evidence_ref": str(evidence).strip(),
            "found_at": ts, "state": state, "note": note or ""}


def mark(*, root: Path, lesion_id: str, state: str) -> dict:
    """状态转移（闭集校验＋合法转移校验；越转移拒；落 marked 行）。"""
    root = Path(root)
    policy = load_policy(policy_path(root))
    states = list(policy["entry"]["states"])
    if state not in states:
        raise LesionError(f"目标态 {state!r} 越状态闭集 {states}")
    ledger = ledger_path(root, policy)
    rows, problems = load_ledger(ledger, policy)
    if problems:
        raise LesionError("病灶账装载红：" + "；".join(problems[:3]))
    chain = chain_problems(rows, policy)
    if chain:
        raise LesionError("病灶账链验红：" + "；".join(chain[:3]))
    entries = {e["id"]: e for e in derive_human(rows, policy)}
    cur = entries.get(str(lesion_id))
    if cur is None:
        raise LesionError(f"病灶 {lesion_id!r} 不在场（账里没有这一条；机器路本轮只读，不许改行）")
    allowed = list(policy["entry"]["transitions"].get(str(cur["state"]), []))
    if state not in allowed:
        raise LesionError(f"非法转移 {cur['state']}→{state}（合法转移闭集：{allowed}；"
                          f"终态不回退——翻案走 FB 通道留痕，不走台账改行）")
    ts = _utc_now()
    draft = {"id": cur["id"], "event": str(policy["wiring"]["mark_event"]), "source": cur["source"],
             "evidence_ref": cur["evidence_ref"], "found_at": cur["found_at"], "state": state,
             "prev_state": str(cur["state"]), "note": cur["note"], "ts": ts}
    append_event(draft, ledger, policy)
    out = dict(cur)
    out["state"] = state
    return out


def list_lesions(*, root: Path, state: str | None = None) -> list[dict]:
    """聚合现势：机器四路现算＋人报账合并（可按态过滤）。"""
    root = Path(root)
    policy = load_policy(policy_path(root))
    if state is not None and state not in policy["entry"]["states"]:
        raise LesionError(f"过滤态 {state!r} 越状态闭集 {policy['entry']['states']}")
    rows = machine_lesions(root, policy)
    ledger = ledger_path(root, policy)
    lrows, problems = load_ledger(ledger, policy)
    if problems:
        raise LesionError("病灶账装载红：" + "；".join(problems[:3]))
    chain = chain_problems(lrows, policy)
    if chain:
        raise LesionError("病灶账链验红：" + "；".join(chain[:3]))
    rows.extend(derive_human(lrows, policy))
    if state is not None:
        rows = [r for r in rows if r["state"] == state]
    return rows


# ==========================================================================
# 六、负例自证（闸可杀：坏料必被抓住）
# ==========================================================================
def selftest(root: Path = ROOT) -> int:
    """负例自证：沙箱里跑五型坏料，坏料必被抓住（红＝闸失灵）。"""
    checks: list[tuple[str, bool]] = []
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp) / "repo"
        law = base / PATHS.rel("core_law")
        law.mkdir(parents=True)
        policy_src = policy_path(root)
        if not policy_src.is_file():
            return emit("reject", [f"政策件缺件：{policy_src}"], 1)
        text = policy_src.read_text(encoding="utf-8")
        (law / "lesion-policy.toml").write_text(text, encoding="utf-8")
        (law / "mutations").mkdir()
        (law / Path(PATHS.rel("feedback_queue")).name).write_text("", encoding="utf-8")
        (law / "model-coverage.toml").write_text("", encoding="utf-8")
        (law / "enforcement-registry.toml").write_text("", encoding="utf-8")

        def red(name: str, fn) -> None:
            try:
                fn()
            except LesionError:
                checks.append((name, True))
            except Exception as exc:  # noqa: BLE001 —— 坏料被抓住即为红单成立
                checks.append((f"{name}（错型：{exc}）", True))
            else:
                checks.append((name, False))

        red("坏料①源闭集越值拒载", lambda: report(root=base, source="not-a-source",
                                                evidence="x:1"))
        red("坏料②字段闭集缺键拒载", lambda: load_policy(
            _patch_policy(law / "lesion-policy.toml", text,
                           'fields = ["id", "source", "evidence_ref", "found_at", "state", "note"]',
                           'fields = ["id", "source", "found_at", "state", "note"]')))
        red("坏料③状态越闭集拒", lambda: mark(root=base, lesion_id="le-none",
                                             state="not-a-state"))
        red("坏料④无证据引用拒报", lambda: report(root=base, source="human-report", evidence=""))
        red("坏料⑤传感器路代写拒", lambda: report(root=base, source="model-coverage-yellow",
                                                  evidence="x:1"))
        red("坏料⑥政策件缺段拒载", lambda: load_policy(
            _patch_policy(law / "lesion-policy.toml", text, "[aggregate]\n", "")))
    failed = [n for n, ok in checks if not ok]
    detail = {"checks": [{"name": n, "red": ok} for n, ok in checks], "failed": failed}
    if failed:
        return emit("red", detail, 1)
    return emit("ok", detail, 0)


def _patch_policy(path: Path, text: str, old: str, new: str) -> Path:
    path.write_text(text.replace(old, new), encoding="utf-8")
    return path


# ==========================================================================
# 七、CLI 面
# ==========================================================================
def _take_option(args: list[str], name: str) -> tuple[str | None, list[str]]:
    """取 --name <value>（缺值＝用法错）。"""
    if name not in args:
        return None, list(args)
    i = args.index(name)
    if i + 1 >= len(args):
        raise LesionError(f"用法错：{name} 缺值")
    out = list(args)
    value = out[i + 1]
    del out[i:i + 2]
    return value, out


def cmd_policy(root: Path) -> int:
    """读面：现读政策件（源闭集／条目字段闭集／状态机／账字段闭集）。

    只读：不连库、不落件、不现算病灶。
    """
    policy = load_policy(policy_path(root))
    return emit("ok", {"policy": policy}, 0)


def cmd_machine(root: Path) -> int:
    """读面：机器四路病灶现算（读源件现况，不落账；**不含人报账**）。

    与 `list` 的差别：`list` 是机器四路＋人报账的合并聚合面；本面只给机器路。
    """
    policy = load_policy(policy_path(root))
    rows = machine_lesions(root, policy)
    return emit("ok", {"count": len(rows), "lesions": rows}, 0)


def cmd_human(root: Path) -> int:
    """读面：人报病灶现势（从事件账单遍推导，不落账）。

    与 `list` 的差别：`list` 是合并聚合面；本面只给人报路（`derive_human` 的现算结果）。
    病灶账装载有红单即红（不退半截结果）。
    """
    policy = load_policy(policy_path(root))
    ledger = ledger_path(root, policy)
    lrows, problems = load_ledger(ledger, policy)
    if problems:
        return emit("reject", {"ledger": str(ledger), "problems": list(problems)}, 1)
    chain = chain_problems(lrows, policy)
    if chain:
        return emit("reject", {"ledger": str(ledger), "problems": list(chain)}, 1)
    rows = derive_human(lrows, policy)
    return emit("ok", {"ledger": str(ledger), "count": len(rows), "lesions": rows}, 0)


def main(argv: list[str]) -> int:
    args = list(argv[1:])
    root = ROOT
    try:
        value, args = _take_option(args, "--root")
        if value:
            root = Path(value)
    except LesionError as exc:
        return emit("reject", [str(exc)], 2)

    if not args:
        print(__doc__.splitlines()[0])
        print("用法：report <source> --evidence <ref> [--note <t>]｜list [--state <s>]｜"
              "mark <id> --state <s>｜policy｜machine｜human｜--selftest")
        return emit("ok", {"policy": POLICY_REL}, 0)
    if args[0] == "--selftest":
        return selftest(root)

    cmd, rest = args[0], args[1:]
    try:
        if cmd == "policy":
            if rest:
                return emit("reject", [f"用法错：policy 多余参数 {rest}"], 2)
            return cmd_policy(root)
        if cmd == "machine":
            if rest:
                return emit("reject", [f"用法错：machine 多余参数 {rest}"], 2)
            return cmd_machine(root)
        if cmd == "human":
            if rest:
                return emit("reject", [f"用法错：human 多余参数 {rest}"], 2)
            return cmd_human(root)
        if cmd == "report":
            source_opt, rest = _take_option(rest, "--source")
            evidence, rest = _take_option(rest, "--evidence")
            note, rest = _take_option(rest, "--note")
            if len(rest) > 1:
                return emit("reject", [f"用法错：report 多余参数 {rest[1:]}"], 2)
            source = source_opt or (rest[0] if rest else None)
            if source is None:
                return emit("reject", ["用法错：report 缺源（report <source> --evidence <ref>）"], 2)
            row = report(root=root, source=source, evidence=evidence or "", note=note or "")
            return emit("ok", {"lesion": row}, 0)
        if cmd == "list":
            state, rest = _take_option(rest, "--state")
            if rest:
                return emit("reject", [f"用法错：list 多余参数 {rest}"], 2)
            rows = list_lesions(root=root, state=state)
            return emit("ok", {"count": len(rows), "lesions": rows}, 0)
        if cmd == "mark":
            state, rest = _take_option(rest, "--state")
            if not rest:
                return emit("reject", ["用法错：mark 缺病灶号（mark <id> --state <s>）"], 2)
            lesion_id = rest[0]
            if state is None:
                return emit("reject", ["用法错：mark 缺 --state"], 2)
            row = mark(root=root, lesion_id=lesion_id, state=state)
            return emit("ok", {"lesion": row}, 0)
        return emit("reject", [f"未知子命令 {cmd!r}"], 2)
    except LesionError as exc:
        return emit("reject", [str(exc)], 1)


if __name__ == "__main__":
    sys.exit(main(sys.argv))

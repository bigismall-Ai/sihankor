#!/usr/bin/env python3
"""决策登记器（decision-registry）——结构化决策写入、冲突/冗余机械检查与只追加账。

用法：
    python3 decision_registry.py add <decision.json>
    python3 decision_registry.py check
    python3 decision_registry.py list
    python3 decision_registry.py --selftest

decision.json 形状：{"decision_id":"D-1","scope":"build",
                     "precondition":["spec.sealed"],"effect":["run.tests"],"note":"..."}
判据住 decision-policy.toml（core_law 键）；账＝decisions.ndjson（decisions 键；append-only＋哈希链）。
"""
from __future__ import annotations

import hashlib
import json
import sys
import tomllib
from datetime import datetime, timezone
from pathlib import Path

from boot import repo_root, paths as _paths  # noqa: E402  唯一 bootstrap

ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)
import pathreg  # noqa: E402  共享解析库（沙箱根也经它取键）
PATHS = _paths(ROOT)
POLICY = PATHS.join("core_law", "decision-policy.toml")
TOOL = "decision-registry"
REQUIRED_SECTIONS = ("schema", "ledger", "relations")


def _paths_for(root: Path = ROOT):
    """按根取逻辑句柄：生产根用本件句柄；沙箱根复用真注册表（R77.1-3）。"""
    root = Path(root).resolve()
    if root == ROOT:
        return PATHS
    return pathreg.Registry(root, registry_path=PATHS.registry_path)


class DecisionError(Exception):
    """决策登记面的红（失败关闭，不猜、不默认）。"""


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


def load_policy(path: Path = POLICY) -> dict:
    path = Path(path)
    if not path.is_file():
        raise DecisionError(f"政策件缺件：{path}（fail-closed）")
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise DecisionError(f"政策件解析失败：{exc}") from exc
    missing = [s for s in REQUIRED_SECTIONS if s not in doc]
    if missing:
        raise DecisionError(f"政策件缺段：{'、'.join(missing)}（fail-closed）")
    ledger, rel = doc["ledger"], doc["relations"]
    fields = ledger.get("fields")
    if not isinstance(fields, list) or not fields or len(set(fields)) != len(fields):
        raise DecisionError("政策件 [ledger].fields 不合法")
    events = ledger.get("events")
    if not isinstance(events, list) or not events or len(set(events)) != len(events):
        raise DecisionError("政策件 [ledger].events 不合法")
    if not isinstance(ledger.get("path"), str) or not ledger["path"]:
        raise DecisionError("政策件 [ledger].path 不合法")
    if not isinstance(ledger.get("genesis"), str) or not ledger["genesis"]:
        raise DecisionError("政策件 [ledger].genesis 不合法")
    expected = {
        "scope": "exact",
        "precondition": "set_equal_for_conflict",
        "effect": "set_not_equal_for_conflict",
        "subsumes_precondition": "right_subset_left",
        "subsumes_effect": "left_subset_right",
    }
    for key, value in expected.items():
        if rel.get(key) != value:
            raise DecisionError(f"政策件 [relations].{key} 须为 {value!r}")
    if rel.get("reject_on_register") is not True:
        raise DecisionError("政策件 [relations].reject_on_register 必须为 true")
    return doc


def canon(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha16(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def row_hash(body: dict, prev: str) -> str:
    core = {k: v for k, v in body.items() if k not in ("prev", "hash")}
    return sha16(prev + "|" + canon(core))


def load_ledger(path: Path, policy: dict) -> tuple[list[dict], list[str]]:
    path = Path(path)
    rows: list[dict] = []
    problems: list[str] = []
    if not path.exists():
        return rows, problems
    fields = list(policy["ledger"]["fields"])
    events = list(policy["ledger"]["events"])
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
            problems.append(f"第 {i} 行多键 {extra}")
        if missing:
            problems.append(f"第 {i} 行缺键 {missing}")
        if row.get("event") not in events:
            problems.append(f"第 {i} 行事件越闭集 {events}：{row.get('event')!r}")
        rows.append(row)
    prev = str(policy["ledger"]["genesis"])
    for i, row in enumerate(rows, start=1):
        if row.get("prev") != prev:
            problems.append(f"第 {i} 行 prev 链断")
        if "hash" in row and row.get("hash") != row_hash(row, str(row.get("prev", ""))):
            problems.append(f"第 {i} 行 hash 对不上（账本被改过）")
        prev = str(row.get("hash", prev))
    return rows, problems


def _body(row: dict) -> dict:
    return {k: row.get(k) for k in ("decision_id", "scope", "precondition", "effect", "note")}


def _validate_record(record: dict) -> dict:
    if not isinstance(record, dict):
        raise DecisionError("决策登记必须是对象")
    extra = sorted(set(record) - {"decision_id", "scope", "precondition", "effect", "note"})
    if extra:
        raise DecisionError(f"决策登记多键 {extra}")
    for key in ("decision_id", "scope"):
        if not isinstance(record.get(key), str) or not record[key].strip():
            raise DecisionError(f"决策登记缺非空 {key}")
    for key in ("precondition", "effect"):
        value = record.get(key)
        if not isinstance(value, list) or not value or not all(isinstance(x, str) and x for x in value):
            raise DecisionError(f"决策登记 {key} 须为非空字符串数组")
        if len(set(value)) != len(value):
            raise DecisionError(f"决策登记 {key} 有重复项")
    note = record.get("note", "")
    if not isinstance(note, str):
        raise DecisionError("决策登记 note 必须是字符串")
    return {"decision_id": record["decision_id"].strip(), "scope": record["scope"].strip(),
            "precondition": list(record["precondition"]), "effect": list(record["effect"]),
            "note": note}


def same_scope(a: dict, b: dict, policy: dict) -> bool:
    return str(a["scope"]) == str(b["scope"])


def same_precondition(a: dict, b: dict, policy: dict) -> bool:
    return set(a["precondition"]) == set(b["precondition"])


def conflict(a: dict, b: dict, policy: dict) -> bool:
    return same_scope(a, b, policy) and same_precondition(a, b, policy) \
        and set(a["effect"]) != set(b["effect"])


def subsumes(a: dict, b: dict, policy: dict) -> bool:
    """a 收纳 b：同作用域；b 的前决更窄；a 的效果更小。"""
    return same_scope(a, b, policy) \
        and set(b["precondition"]).issubset(set(a["precondition"])) \
        and set(a["effect"]).issubset(set(b["effect"]))


def redundant(a: dict, b: dict, policy: dict) -> bool:
    return subsumes(a, b, policy) and subsumes(b, a, policy)


def check(records: list[dict], policy: dict) -> dict:
    conflicts: list[dict] = []
    redundancies: list[dict] = []
    for i, a in enumerate(records):
        for b in records[i + 1:]:
            pair = sorted([str(a["decision_id"]), str(b["decision_id"])])
            if conflict(a, b, policy):
                conflicts.append({"decision_ids": pair, "scope": a["scope"],
                                  "precondition": sorted(set(a["precondition"]))})
            if redundant(a, b, policy):
                redundancies.append({"decision_ids": pair, "scope": a["scope"]})
    return {"ok": not conflicts and not redundancies, "count": len(records),
            "conflicts": conflicts, "redundancies": redundancies}


def _append(record: dict, path: Path, policy: dict) -> dict:
    rows, problems = load_ledger(path, policy)
    if problems:
        raise DecisionError("决策账坏了：" + "；".join(problems[:3]))
    body = {"decision_id": record["decision_id"], "event": str(policy["ledger"]["events"][0]),
            "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "scope": record["scope"], "precondition": record["precondition"],
            "effect": record["effect"], "note": record["note"]}
    body["prev"] = str(rows[-1]["hash"]) if rows else str(policy["ledger"]["genesis"])
    body["hash"] = row_hash(body, body["prev"])
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(body, ensure_ascii=False, sort_keys=True) + "\n")
    return body


def register(record: dict, *, policy: dict, repo: Path) -> dict:
    rec = _validate_record(record)
    path = _paths_for(repo).resolve_declared(str(policy["ledger"]["path"]))
    rows, problems = load_ledger(path, policy)
    if problems:
        raise DecisionError("决策账装载红：" + "；".join(problems[:3]))
    same = [r for r in rows if str(r.get("decision_id")) == rec["decision_id"]]
    if same:
        if _body(same[-1]) == rec:
            return same[-1]
        raise DecisionError(f"决策 {rec['decision_id']} 同键换内容——冲突拒载")
    if policy["relations"]["reject_on_register"]:
        report = check([*rows, rec], policy)
        if report["conflicts"]:
            raise DecisionError(f"决策 {rec['decision_id']} 与既有决策冲突：{report['conflicts']}")
        if report["redundancies"]:
            raise DecisionError(f"决策 {rec['decision_id']} 与既有决策冗余：{report['redundancies']}")
    return _append(rec, path, policy)


def cmd_add(policy: dict, repo: Path, argv: list[str]) -> int:
    if len(argv) != 1:
        return emit("usage", "decision-registry add <decision.json>", 2)
    path = Path(argv[0])
    if not path.is_file():
        return emit("reject", f"决策件不在场：{path}", 1)
    try:
        row = register(json.loads(path.read_text(encoding="utf-8")), policy=policy, repo=repo)
    except (DecisionError, json.JSONDecodeError) as exc:
        return emit("reject", str(exc), 1)
    return emit("ok", row, 0)


def cmd_check(policy: dict, repo: Path, argv: list[str]) -> int:
    if argv:
        return emit("usage", "decision-registry check", 2)
    path = _paths_for(repo).resolve_declared(str(policy["ledger"]["path"]))
    rows, problems = load_ledger(path, policy)
    if problems:
        return emit("reject", {"problems": problems}, 1)
    report = check(rows, policy)
    return emit("ok" if report["ok"] else "reject", report, 0 if report["ok"] else 1)


def cmd_list(policy: dict, repo: Path, argv: list[str]) -> int:
    if argv:
        return emit("usage", "decision-registry list", 2)
    path = repo / str(policy["ledger"]["path"])
    rows, problems = load_ledger(path, policy)
    if problems:
        return emit("reject", {"problems": problems}, 1)
    return emit("ok", {"count": len(rows), "decisions": [_body(r) for r in rows]}, 0)


def selftest() -> int:
    policy = load_policy(POLICY)
    a = _validate_record({"decision_id": "D-1", "scope": "build",
                          "precondition": ["spec.sealed"], "effect": ["run.tests"]})
    b = _validate_record({"decision_id": "D-2", "scope": "build",
                          "precondition": ["spec.sealed"], "effect": ["run.lint"]})
    c = _validate_record({"decision_id": "D-3", "scope": "build",
                          "precondition": ["spec.sealed"], "effect": ["run.tests"]})
    broad = _validate_record({"decision_id": "D-4", "scope": "build",
                              "precondition": ["spec.sealed", "budget.ok"],
                              "effect": ["run.tests"]})
    checks = [
        ("冲突闸可杀", conflict(a, b, policy)),
        ("异作用域不误判", not conflict(a, {**b, "scope": "review"}, policy)),
        ("冗余闸可杀", redundant(a, c, policy)),
        ("单向收纳不判冗余", subsumes(broad, a, policy)
         and not subsumes(a, broad, policy) and not redundant(broad, a, policy)),
    ]
    red = [name for name, ok in checks if not ok]
    for name, ok in checks:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}")
    return emit("reject" if red else "ok", {"red": red}, 1 if red else 0)


def main(argv: list[str]) -> int:
    try:
        policy = load_policy(POLICY)
    except DecisionError as exc:
        return emit("reject", str(exc), 2)
    if not argv:
        return emit("usage", "decision-registry <add|check|list|--selftest>", 2)
    op, rest = argv[0], argv[1:]
    if op == "--selftest":
        return selftest()
    if op == "add":
        return cmd_add(policy, ROOT, rest)
    if op == "check":
        return cmd_check(policy, ROOT, rest)
    if op == "list":
        return cmd_list(policy, ROOT, rest)
    return emit("usage", f"不认得子命令 {op!r}", 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

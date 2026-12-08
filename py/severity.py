#!/usr/bin/env python3
"""严酷检验台账（severity）——把每次检验的严酷度与结论记进只追加账本。

用法：
    python3 severity.py check                      # 账本自洽＋严酷度不虚报＋状态现算（门禁用）
    python3 severity.py log <draft.json>           # 校验后追加一条（prev/hash 由本件补）
    python3 severity.py show [claim|test_id]       # 人读：逐条与按公式汇总
    python3 severity.py freeze <out.json> <file…>  # 冻结清单：若干文件的 sha256（--by 署名）
    python3 severity.py --selftest                 # 负例自检（虚报／缺认输条件／链断／状态不符）
退出码：0＝绿/已写；1＝有红；2＝用法错。

判据（住 severe-testing.toml（core_law 键），本件只求值）：
  · 每条记录必有 test_id／claim／statement／kind／arm／would_concede／severity／evidence／outcome／scope／by；
  · claim 必须是模型书里的真实公式；kind 必须是政策件规定的类型（经验型）；
  · 声明的严酷度必须恰好等于证据支撑的严酷度（虚报红、低报也红——两边都不许含糊）；
  · 状态由「结果＋严酷度」现算：falsified→已杀死；低于 S2→初步；其余按结果分存活／已知边界／无结论；
  · 账本只追加：prev/hash 逐条对，改中间一行即链断。
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import tempfile
import tomllib
from pathlib import Path

from boot import repo_root, paths as _paths  # noqa: E402  唯一 bootstrap

ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)
import pathreg  # noqa: E402  共享解析库（沙箱根也经它取键）

POLICY = PATHS.join("core_law", "severe-testing.toml")
LEDGER = PATHS.path("severe_tests")
MODEL = PATHS.get("core_mathematical_model")
TOOL = "severity"
GENESIS = "0000000000000000"
REQUIRED = ("test_id", "claim", "statement", "kind", "arm", "would_concede",
            "severity", "evidence", "outcome", "scope", "by")
STATE_OF = {"support": "存活", "boundary": "已知边界", "inconclusive": "无结论"}


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


def sha16(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:16]


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def canon(o) -> str:
    return json.dumps(o, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def row_hash(body: dict, prev: str) -> str:
    b = {k: v for k, v in body.items() if k not in ("prev", "hash")}
    return sha16(prev + "|" + str(b.get("test_id", "")) + "|" + canon(b))


def load_policy(path: Path = POLICY) -> dict:
    doc = tomllib.loads(path.read_text(encoding="utf-8"))
    levels = doc.get("level", [])
    if not levels:
        raise ValueError("政策件缺 [[level]]")
    return {"policy": doc.get("policy", {}), "levels": levels,
            "rules": doc.get("state_rules", {})}


def _paths_for(root: Path = ROOT):
    """按根取逻辑句柄：生产根用本件句柄；沙箱根复用真注册表（R77.1-3）。"""
    root = Path(root).resolve()
    if root == ROOT:
        return PATHS
    return pathreg.Registry(root, registry_path=PATHS.registry_path)


def formula_ids(root: Path = ROOT) -> set[str]:
    out: set[str] = set()
    model_dir = _paths_for(root).get("core_mathematical_model")
    for p in sorted(model_dir.glob("*.toml")):
        for r in tomllib.loads(p.read_text(encoding="utf-8")).get("formula", []):
            out.add(str(r.get("fact_id", "")))
    return out


def req_ok(name: str, ev: dict, policy: dict) -> bool:
    if name == "control_arm":
        return ev.get("control_arm") is True
    if name in ("prereg_sha", "criteria_sha"):
        return bool(str(ev.get(name, "")).strip())
    if name == "blind":
        return ev.get("blind") is True
    if name == "negative_control":
        n = ev.get("negative_controls")
        return isinstance(n, int) and n >= 1
    if name == "holdout":
        return ev.get("holdout") is True
    if name == "replication":
        n = ev.get("replications")
        return isinstance(n, int) and n >= 1
    if name == "mutation_score":
        m = ev.get("mutation_score")
        return isinstance(m, (int, float)) and m >= float(policy["policy"].get("mutation_min", 0.8))
    return False


def earned(ev: dict, policy: dict) -> tuple[str, list[str]]:
    """证据支撑的最高等级，以及下一级还差哪些要求。"""
    best: str = policy["levels"][0]["id"]
    for lv in policy["levels"]:
        miss = [r for r in lv.get("requires", []) if not req_ok(r, ev, policy)]
        if miss:
            return best, miss
        best = lv["id"]
    return best, []


def sev_index(sev: str, policy: dict) -> int:
    order = [lv["id"] for lv in policy["levels"]]
    return order.index(sev) if sev in order else -1


def state_of(sev: str, outcome: str, scope: str, policy: dict) -> str:
    rules = policy["rules"]
    if outcome == "falsified":
        return "已杀死"
    if sev_index(sev, policy) <= sev_index(str(rules.get("preliminary_max_severity", "S1")), policy):
        return "初步"
    st = STATE_OF.get(outcome, "无结论")
    if st in rules.get("require_scope", []) and not scope.strip():
        return "无结论"
    return st


def row_problems(row: dict, policy: dict, formulas: set[str]) -> list[str]:
    tid = str(row.get("test_id", "?"))
    miss = [k for k in REQUIRED if not str(row.get(k, "")).strip()]
    if miss:
        return [f"{tid} 缺字段 {miss}"]
    p: list[str] = []
    if str(row["kind"]) != policy["policy"].get("kind", "empirical"):
        p.append(f"{tid} 的 kind 只能是 {policy['policy'].get('kind', 'empirical')!r}，收到 {row['kind']!r}")
    if str(row["claim"]) not in formulas:
        p.append(f"{tid} 的 claim {row['claim']!r} 不在模型书里（公式不存在）")
    if len(str(row["would_concede"]).strip()) < 4:
        p.append(f"{tid} 没有像样的认输条件（would_concede）——写不出就不算检验")
    if str(row["outcome"]) not in policy["policy"].get("outcomes", []):
        p.append(f"{tid} 的 outcome {row['outcome']!r} 不在闭集")
    ev = row.get("evidence")
    if not isinstance(ev, dict):
        p.append(f"{tid} 的 evidence 须为对象")
        return p
    got, lack = earned(ev, policy)
    if str(row["severity"]) != got:
        p.append(f"{tid} 声明 {row['severity']}，证据只支撑 {got}"
                 f"（还差：{lack or '无'}）——严酷度不许虚报也不许低报")
    return p


def load_ledger(path: Path = LEDGER) -> tuple[list[dict], list[str]]:
    if not path.is_file():
        return [], [f"账本不在场：{path.relative_to(ROOT) if path.is_relative_to(ROOT) else path}"]
    rows, problems = [], []
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as exc:
            problems.append(f"第 {i} 行不是 JSON（{exc}）")
    return rows, problems


def chain_problems(rows: list[dict]) -> list[str]:
    problems, prev, seen = [], GENESIS, set()
    for row in rows:
        tid = str(row.get("test_id", "?"))
        if tid in seen:
            problems.append(f"{tid} 重复（test_id 须唯一）")
        seen.add(tid)
        if row.get("prev") != prev:
            problems.append(f"{tid} prev 链断（对不上前一条哈希）")
        if row.get("hash") != row_hash(row, str(row.get("prev", ""))):
            problems.append(f"{tid} hash 对不上（账本被改过）")
        prev = str(row.get("hash", ""))
    return problems


def check_ledger(path: Path = LEDGER, policy: dict | None = None,
                 root: Path = ROOT) -> tuple[list[str], list[dict]]:
    policy = policy or load_policy()
    rows, problems = load_ledger(path)
    problems += chain_problems(rows)
    formulas = formula_ids(root)
    for row in rows:
        problems += row_problems(row, policy, formulas)
    return problems, rows


def summary(rows: list[dict], policy: dict) -> tuple[dict, dict]:
    latest: dict[str, dict] = {}
    for row in rows:
        latest[str(row.get("claim"))] = row
    by_state: dict[str, int] = {}
    for row in latest.values():
        st = state_of(str(row["severity"]), str(row["outcome"]), str(row.get("scope", "")), policy)
        by_state[st] = by_state.get(st, 0) + 1
    by_sev: dict[str, int] = {}
    for row in rows:
        by_sev[str(row["severity"])] = by_sev.get(str(row["severity"]), 0) + 1
    return by_state, by_sev


def append_row(draft: dict, path: Path = LEDGER, policy: dict | None = None,
               root: Path = ROOT) -> dict:
    policy = policy or load_policy()
    rows, problems = load_ledger(path)
    if problems:
        raise ValueError("；".join(problems))
    body = {k: v for k, v in draft.items() if k not in ("prev", "hash")}
    body["prev"] = str(rows[-1]["hash"]) if rows else GENESIS
    body["hash"] = row_hash(body, body["prev"])
    problems = row_problems(body, policy, formula_ids(root)) + chain_problems(rows + [body])
    if problems:
        raise ValueError("；".join(problems))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(body, ensure_ascii=False, sort_keys=True) + "\n")
    return body


def main(argv: list[str]) -> int:
    if "--selftest" in argv:
        return selftest()
    if not argv:
        print("用法：severity.py check | log <draft.json> | show [claim] | freeze <out.json> <file…> | --selftest")
        return emit("usage", "check|log|show|freeze|--selftest", 2)
    try:
        policy = load_policy()
    except (OSError, ValueError, tomllib.TOMLDecodeError) as exc:
        return emit("reject", [f"政策件读不了：{exc}"], 1)

    cmd, rest = argv[0], argv[1:]
    if cmd == "check":
        if rest:
            return emit("usage", "severity.py check", 2)
        problems, rows = check_ledger(policy=policy)
        by_state, by_sev = summary(rows, policy)
        for p in problems:
            print(f"  [RED] {p}")
        if problems:
            return emit("reject", {"problems": problems}, 1)
        print(f"  严酷台账绿｜{len(rows)} 条记录｜状态 " +
              "、".join(f"{k} {v}" for k, v in sorted(by_state.items())) +
              "｜严酷度 " + "、".join(f"{k} {v}" for k, v in sorted(by_sev.items())))
        return emit("ok", {"rows": len(rows), "by_state": by_state, "by_severity": by_sev}, 0)

    if cmd == "log":
        if len(rest) != 1:
            return emit("usage", "severity.py log <draft.json>", 2)
        draft = Path(rest[0])
        try:
            body = json.loads(draft.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return emit("reject", [f"草稿读不了：{exc}"], 1)
        try:
            row = append_row(body, policy=policy)
        except ValueError as exc:
            for p in str(exc).split("；"):
                print(f"  [RED] {p}")
            return emit("reject", {"problems": str(exc).split("；")}, 1)
        print(f"  已追加 {row['test_id']}｜claim {row['claim']}｜{row['severity']}｜hash {row['hash']}")
        return emit("ok", {"test_id": row["test_id"], "hash": row["hash"]}, 0)

    if cmd == "show":
        problems, rows = check_ledger(policy=policy)
        for p in problems:
            print(f"  [RED] {p}")
        if problems:
            return emit("reject", {"problems": problems}, 1)
        want = rest[0] if rest else ""
        latest: dict[str, dict] = {}
        for row in rows:
            latest[str(row["claim"])] = row
        for claim in sorted(latest):
            row = latest[claim]
            if want and want not in (claim, str(row["test_id"])):
                continue
            st = state_of(str(row["severity"]), str(row["outcome"]), str(row.get("scope", "")), policy)
            print(f"  {claim:<8} {st:<6} {row['severity']:<3} {row['outcome']:<12} "
                  f"{row['test_id']:<12} {str(row.get('scope', ''))[:40]}")
        return emit("ok", {"claims": len(latest)}, 0)

    if cmd == "freeze":
        by = "未署actor"
        if "--by" in rest:
            i = rest.index("--by")
            if i + 1 >= len(rest):
                return emit("usage", "severity.py freeze <out.json> <file…> [--by 名]", 2)
            by = rest[i + 1]
            rest = rest[:i] + rest[i + 2:]
        files = [Path(x) for x in rest]
        if len(files) < 2:
            return emit("usage", "severity.py freeze <out.json> <file…> [--by 名]", 2)
        out, ins = files[0], files[1:]
        missing = [str(p) for p in ins if not p.is_file()]
        if missing:
            return emit("reject", [f"冻结源不在场：{missing}"], 1)
        doc = {"by": by, "files": {str(p): sha256_file(p) for p in ins}}
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                       encoding="utf-8")
        print(f"  已冻结 {len(ins)} 件 → {out}（{sha16(canon(doc))}）")
        return emit("ok", {"out": str(out), "files": len(ins)}, 0)

    print("用法：severity.py check | log <draft.json> | show [claim] | freeze <out.json> <file…> | --selftest")
    return emit("usage", "severity.py check | log <draft.json> | show [claim] | freeze <out.json> <file…> | --selftest", 2)


def selftest() -> int:
    ok = True

    def rec(name, cond, detail=""):
        nonlocal ok
        ok = ok and bool(cond)
        print(f"  [{'PASS' if cond else 'FAIL'}] {name}" + (f"   ← {detail}" if not cond else ""))

    policy = load_policy()
    formulas = formula_ids()

    good_ev = {"control_arm": True, "prereg_sha": "a" * 64, "criteria_sha": "b" * 64}
    good = {"test_id": "T-1", "claim": sorted(formulas)[0], "statement": "夹具命题",
            "kind": "empirical", "arm": "on vs off", "would_concede": "掉超过 10pp 即认输",
            "severity": "S2", "evidence": good_ev, "outcome": "support",
            "scope": "夹具题型", "by": "selftest"}

    rec("正例·S2 记录无红", not row_problems(dict(good), policy, formulas))
    rec("闸可杀·虚报 S3（证据无盲判）即红",
        any("只支撑" in x for x in row_problems(dict(good, severity="S3"), policy, formulas)))
    rec("闸可杀·低报 S1 也红",
        any("只支撑" in x for x in row_problems(dict(good, severity="S1"), policy, formulas)))
    bad = dict(good); bad.pop("would_concede")
    rec("闸可杀·缺认输条件即红",
        any("缺字段" in x for x in row_problems(bad, policy, formulas)))
    rec("闸可杀·claim 不在模型书即红",
        any("不在模型书" in x for x in row_problems(dict(good, claim="NOPE-99"), policy, formulas)))
    rec("闸可杀·outcome 越闭集即红",
        any("闭集" in x for x in row_problems(dict(good, outcome="win"), policy, formulas)))
    rec("状态现算·falsified → 已杀死",
        state_of("S2", "falsified", "", policy) == "已杀死")
    rec("状态现算·support 但只 S1 → 初步",
        state_of("S1", "support", "x", policy) == "初步")
    rec("状态现算·存活缺边界 → 无结论",
        state_of("S2", "support", "", policy) == "无结论")

    with tempfile.TemporaryDirectory() as td:
        sandbox = pathreg.Registry(td, registry_path=PATHS.registry_path)
        led = sandbox.path("severe_tests")
        led.parent.mkdir(parents=True, exist_ok=True)
        led.write_text("", encoding="utf-8")
        r1 = append_row(dict(good), led, policy)
        r2 = append_row(dict(good, test_id="T-2", outcome="falsified"), led, policy)
        problems, rows = check_ledger(led, policy)
        rec("正例·两条链好账无红", not problems and len(rows) == 2)
        rec("链好·后一条 prev＝前一条 hash", r2["prev"] == r1["hash"])
        text = led.read_text(encoding="utf-8").splitlines()
        rows[0]["statement"] = "被改过了"
        text[0] = json.dumps(rows[0], ensure_ascii=False, sort_keys=True)
        led.write_text("\n".join(text) + "\n", encoding="utf-8")
        problems, _ = check_ledger(led, policy)
        rec("闸可杀·改中间一行即链断红", any("链断" in x or "hash" in x for x in problems))
        try:
            append_row(dict(good, test_id="T-3", severity="S4"), led, policy)
            rec("闸可杀·坏行进不了账", False, "居然追加成功")
        except ValueError:
            rec("闸可杀·坏行进不了账", True)

    print(f"  {'全绿' if ok else '有红'}｜severity 自检")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

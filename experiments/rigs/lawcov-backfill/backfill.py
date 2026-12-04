#!/usr/bin/env python3
"""F3 补签收口：给漏签的 L2／N1 两批与 page-ledger 政策笔补 E1／D1 包。

用法（在施工工作树根跑，PYTHONPATH=py）：
    python3 experiments/rigs/lawcov-backfill/backfill.py diag
    python3 experiments/rigs/lawcov-backfill/backfill.py build-e1 <name> <start_commit> <end_commit>
    python3 experiments/rigs/lawcov-backfill/backfill.py build-d1 <name> <start_commit> <end_commit>

build-e1：before＝start_commit 的第一父、after＝end_commit 的法源快照；变更清单以
lawcov 权威红名单里该批逐提交的 (fact_id, kind) 并集核对，证据七件在 HEAD 现算。
build-d1：方向类（policy_changed）走六件套人签包。
本脚本只读法源、只写包仓，不写台账（签名仍走 py/signoff.py）。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
ROOT = HERE.parents[3]
sys.path.insert(0, str(ROOT / "py"))
import lawcov  # noqa: E402
import signoff  # noqa: E402


def _parent(rev: str) -> str:
    return lawcov._git("rev-parse", f"{rev}^").strip()


def _lawcov_missing(start: str, end: str) -> set[tuple[str, str]]:
    """lawcov 权威红名单里 start..end 各提交的 (fact_id, kind) 并集。"""
    report = lawcov.analyze(lawcov.DEFAULT_BASE)
    wanted: set[tuple[str, str]] = set()
    seen: set[str] = set()
    for row in report["red_commits"]:
        if row["commit"] in seen:
            continue
        seen.add(row["commit"])
        wanted |= {(m["fact_id"], m["kind"]) for m in row["missing"]}
    # 只取本批提交段内的（按 git 祖先关系：start^..end 的提交）
    batch_commits = set(lawcov._git(
        "rev-list", f"{_parent(start)}..{end}").split())
    out = set()
    for row in report["red_commits"]:
        if row["commit"] in batch_commits:
            out |= {(m["fact_id"], m["kind"]) for m in row["missing"]}
    return out


def _change_keys(changes: list[dict]) -> set[tuple[str, str]]:
    return {(c["fact_id"], k) for c in changes for k in c["kinds"]}


def diag() -> int:
    batches = {
        "l2": ("0a26e16255ec7ed10e3276fd130e144cf3db6fba",
               "2f14016dcc50cef8593d31e440ed7b4807c847bd"),
        "n1": ("4425820cab13d88e8c4371dee43aec9467437f73",
               "f6eb892ea597e100f4e1fb7bd3473c7e1924d477"),
        "page": ("37f47140cefe8d70046029a10a2c5b051c6e5a8b",
                 "37f47140cefe8d70046029a10a2c5b051c6e5a8b"),
    }
    pol = signoff.load_policy()
    for tag, (start, end) in batches.items():
        before = lawcov.snapshot(_parent(start))
        after = lawcov.snapshot(end)
        cls = signoff.classify(before, after, pol)
        net = _change_keys(cls["changes"])
        want = _lawcov_missing(start, end)
        print(f"[{tag}] tier={cls['tier']} disp={cls['disposition']} "
              f"matched={cls['matched']}")
        print(f"  net={sorted(net)}")
        print(f"  lawcov={sorted(want)}")
        print(f"  缺(法定需覆盖而净差无)={sorted(want - net)}")
        print(f"  多(净差有而法定未点名)={sorted(net - want)}")
    return 0


def _build_e1(name: str, start: str, end: str) -> int:
    pol = signoff.load_policy()
    before = lawcov.snapshot(_parent(start))
    after = lawcov.snapshot(end)
    cls = signoff.classify(before, after, pol)
    net = _change_keys(cls["changes"])
    want = _lawcov_missing(start, end)
    missing = want - net
    if missing:
        print(json.dumps({"tool": "backfill", "status": "reject",
                          "reason": "净差未覆盖法定变更", "missing": sorted(missing)},
                         ensure_ascii=False))
        return 1
    events, _bad = signoff.load_events(signoff.DEFAULT_LEDGER)
    retracted, _src, _fail = signoff._resolve_retractions(events)
    baseline = signoff._last_evidence_baseline(events, retracted)
    packet = signoff.build_evidence_pack(before, after, cls, pol,
                                         lean_baseline=baseline,
                                         rebases=signoff._load_rebases())
    ph = signoff._evidence_hash(packet["policy"], packet["tier"],
                                packet["disposition"], packet["basis"],
                                packet["changes"], packet["evidence"]["digest"])
    packet["packet_hash"] = ph
    path = signoff.write_evidence_packet(packet, name, pol)
    print(json.dumps({"tier": packet["tier"], "packet_hash": ph,
                      "digest": packet["evidence"]["digest"],
                      "missing": packet["evidence"]["missing"],
                      "items": {k: bool(v.get("ok")) for k, v in
                                packet["evidence"]["items"].items()},
                      "changes": sorted(c["fact_id"] for c in packet["changes"]),
                      "path": str(path)}, ensure_ascii=False, indent=2))
    return 0


def _build_d1(name: str, start: str, end: str) -> int:
    pol = signoff.load_policy()
    before = lawcov.snapshot(_parent(start))
    after = lawcov.snapshot(end)
    cls = signoff.classify(before, after, pol)
    packet = signoff.build_packet(before, after, cls, pol)
    store = signoff.packet_store(pol)
    store.mkdir(parents=True, exist_ok=True)
    path = store / f"{name}.json"
    path.write_text(json.dumps(packet, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                    encoding="utf-8")
    print(json.dumps({"tier": packet["tier"], "packet_hash": packet["packet_hash"],
                      "changes": packet["changes"], "path": str(path)},
                     ensure_ascii=False, indent=2))
    return 0


def main(argv: list[str]) -> int:
    if argv[:1] == ["diag"]:
        return diag()
    if len(argv) == 4 and argv[0] == "build-e1":
        return _build_e1(argv[1], argv[2], argv[3])
    if len(argv) == 4 and argv[0] == "build-d1":
        return _build_d1(argv[1], argv[2], argv[3])
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

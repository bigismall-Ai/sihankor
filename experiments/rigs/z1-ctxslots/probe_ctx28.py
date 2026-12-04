#!/usr/bin/env python3
"""CTX-28 真跑探针：合法槽位通过；未知槽位／未声明／错位必须拒装。"""
from __future__ import annotations

import copy
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "py"))
import context_assembler as ca  # noqa: E402


def plan() -> dict:
    return {"task": {"budget": 1000, "agent": "probe"},
            "section": [
                {"id": "charter:probe", "kind": "charter", "tokens": 5,
                 "source": "agents.toml", "content": "章程"},
                {"id": "a.py#1-2", "kind": "snippet", "tokens": 5,
                 "source": "a.py:1-2", "content": "x = 1", "match": "hit"},
            ]}


def run_one(reg: dict, art: Path, mutate) -> dict:
    candidate = copy.deepcopy(plan())
    ca.declare_slots(candidate, reg)
    mutate(candidate)
    try:
        result = ca.assemble(candidate, reg, art, allow_foreign=True)
        return {"ok": True, "sections": [
            {"id": c["id"], "kind": c["kind"], "slot": c["slot"],
             "declared_slot": c["declared_slot"]} for c in result["sections"]],
            "slots_version": result["slots_version"]}
    except ca.AssembleError as exc:
        return {"ok": False, "error": str(exc)}


def main() -> int:
    reg = ca.load_registry()
    with tempfile.TemporaryDirectory() as td:
        art = Path(td)
        legal = run_one(reg, art, lambda _p: None)
        unknown = run_one(reg, art, lambda p: p["section"][1].update(slot=21))
        undeclared = run_one(reg, art, lambda p: p["section"][1].update(declared_slot=False))
        mismatch = run_one(reg, art, lambda p: p["section"][0].update(slot=1))
    out = {"closed": reg["context_slots"]["closed"],
           "slots_version": reg["context_slots"]["version"],
           "legal": legal, "unknown": unknown,
           "undeclared": undeclared, "mismatch": mismatch}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    ok = (legal["ok"] and not unknown["ok"] and not undeclared["ok"]
          and not mismatch["ok"] and "CTX-28" in unknown["error"]
          and "CTX-28" in undeclared["error"] and "CTX-28" in mismatch["error"])
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

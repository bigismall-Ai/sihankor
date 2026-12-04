#!/usr/bin/env python3
"""CTX-23 常量绑定负例探针：把 dropped_why_closed 在定义层换成 ["bad"]，语句链接必须红。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "py"))
import formula_link as link  # noqa: E402


def main() -> int:
    fact_id = "CTX-23"
    spec = link.load_link(fact_id)
    prelude = ROOT / str(spec["prelude"])
    original = prelude.read_text(encoding="utf-8")
    old = "def dropped_why_closed : List Content := dropWhys"
    new = 'def dropped_why_closed : List Content := [Content.raw "bad" [] 0 false]'
    if old not in original:
        print(json.dumps({"ok": False, "reason": "找不到常量定义，负例无法构造"}, ensure_ascii=False))
        return 1
    ok, why, output = link.check_fact(fact_id, prelude_text=original.replace(old, new, 1))
    result = {"fact_id": fact_id, "constant": "dropped_why_closed",
              "mutated_to": ["bad"], "ok": ok, "detail": why,
              "lean_error": next((line.strip() for line in output.splitlines()
                                  if ": error" in line), "")}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if not ok and fact_id in why else 1


if __name__ == "__main__":
    raise SystemExit(main())

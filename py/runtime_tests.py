#!/usr/bin/env python3
"""真机运行时（runtime-tests）——runtime 侧考题真跑（门「真机运行时」）。

用法：
    python3 py/runtime_tests.py          # 门面：照覆盖面册钉面逐件真跑（每件独立进程）
    python3 py/runtime_tests.py --stats  # 读数（钉面清单，不跑）
退出码：0＝全绿；1＝有红；2＝用法错。

判据住 core/law/gate-wiring.toml（[[gate]] name="真机运行时" 的 pin 面＝钉面清单），
代码只求值：一件钉面＝一件 runtime 考题件，门跑的时候就在跑它。
每件独立进程跑（跨件状态不串：runtime 考题多有全局态打桩，串跑会互相污染）。
跑法与 runtime/tests 既有约定同款：cwd=runtime，PYTHONPATH 指向仓根。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAW_PATH = ROOT / "core" / "law" / "gate-wiring.toml"
REGISTRY_PATH = ROOT / "core" / "law" / "enforcement-registry.toml"
CLI_NAME = "runtime-tests"


def load_pin(path: Path = LAW_PATH) -> tuple[list[str], list[str]]:
    """装载覆盖面册取本门钉面（失败关闭）：段缺／名单缺／件不在盘即红。"""
    problems: list[str] = []
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        return [], [f"覆盖面册读不了（fail-closed）：{exc}"]
    for g in doc.get("gate") or []:
        if not isinstance(g, dict) or g.get("cli") != CLI_NAME:
            continue
        pin = g.get("pin")
        if not isinstance(pin, list) or not pin:
            return [], [f"覆盖面册门 {g.get('name')!r} 缺 pin（钉面清单空＝门跑不了任何东西）"]
        for p in pin:
            if not (ROOT / p).is_file():
                problems.append(f"钉面件不在盘：{p}")
        return [str(p) for p in pin], problems
    return [], [f"覆盖面册无 cli={CLI_NAME} 的门段（本门判据缺位）"]


def run_one(rel: str) -> tuple[bool, str]:
    """一件钉面＝一个独立进程的真跑（cwd=runtime，PYTHONPATH=仓根）。"""
    name = Path(rel).name
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT)
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", name],
        cwd=str(ROOT / "runtime"), env=env, capture_output=True, text=True, timeout=600)
    tail = [ln for ln in (proc.stdout + proc.stderr).strip().splitlines() if ln.strip()]
    return proc.returncode == 0, (tail[-1][:160] if tail else "")


def witnessed(rel: str) -> list[str]:
    """一件钉面见证哪些法条（读登记册机核钉面——门读数里带法条 ID＝这条真被执行）。"""
    try:
        doc = tomllib.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return []
    out: list[str] = []
    for row in doc.get("entry") or []:
        if not isinstance(row, dict) or row.get("status") != "enforced":
            continue
        for t in row.get("tests") or []:
            if not isinstance(t, dict):
                continue
            ref = str(t.get("ref") or "")
            if ref.startswith(rel + "::"):
                out.append(str(row.get("fact_id")))
                break
    return sorted(out)


def main(argv: list[str]) -> int:
    if argv not in ([], ["--stats"]):
        print(json.dumps({"tool": "runtime-tests", "status": "usage",
                          "detail": "runtime_tests.py [--stats]", "forms_pending": []},
                         ensure_ascii=False))
        return 2

    pin, problems = load_pin()
    if problems:
        for p in problems:
            print(f"    - {p}")
        print(json.dumps({"tool": "runtime-tests", "status": "reject",
                          "detail": {"gate_wiring": problems}, "forms_pending": []},
                         ensure_ascii=False))
        return 1

    if argv == ["--stats"]:
        print(json.dumps({"tool": "runtime-tests", "status": "ok",
                          "detail": {"pin": pin, "count": len(pin)},
                          "forms_pending": []}, ensure_ascii=False))
        return 0

    failed: list[str] = []
    for rel in pin:
        ok, tail = run_one(rel)
        ids = witnessed(rel)
        tag = f"  ← 见证 {'、'.join(ids)}" if ids else ""
        print(f"  [{'PASS' if ok else 'FAIL'}] {rel}{tag}" + (f"  ← {tail}" if not ok else ""))
        if not ok:
            failed.append(rel)
    print(f"  {len(pin)} 件钉面：{len(pin) - len(failed)}/{len(pin)} 绿")
    print(json.dumps({"tool": "runtime-tests",
                      "status": "ok" if not failed else "reject",
                      "detail": {"pin": len(pin), "failed": failed},
                      "forms_pending": []}, ensure_ascii=False))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

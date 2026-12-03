#!/usr/bin/env python3
"""H1 种类子类型回归闸：用 G2 钉好的 14 本 lean 基线验「单向 coercion 只动该动的书」。

判据（全部机械，不人肉挑）：
  1. 重跑 `py/lean_sketch.py --all --semantic`，读末行 JSON；
  2. 按每本的 `coercions` 现算「受影响」：>0 的书允许与基线不同，=0 的书必须逐字节相同；
  3. 总降级数必须 < 39（G2 基线读数）；
  4. 任何一本书变红（exit≠0 / red>0）即失败，不许新增错误。

用法：
    python3 experiments/rigs/h1-subtype/check_h1.py [--baseline DIR] [--limit 39]
退出码：0＝全过；1＝有违例；2＝生成器自身跑挂。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent.parent
BASELINE = HERE / "baseline"
LIMIT = 39


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_generator() -> dict:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT / "py")
    env["PATH"] = str(Path.home() / ".elan" / "bin") + ":" + env.get("PATH", "")
    p = subprocess.run(
        [sys.executable, str(ROOT / "py" / "lean_sketch.py"), "--all", "--semantic"],
        cwd=str(ROOT), env=env, capture_output=True, text=True,
    )
    lines = [ln for ln in (p.stdout + p.stderr).splitlines() if ln.strip()]
    payload = None
    for ln in reversed(lines):
        try:
            payload = json.loads(ln)
            break
        except json.JSONDecodeError:
            continue
    if payload is None:
        print("生成器没有输出可解析的 JSON，末尾输出：", file=sys.stderr)
        for ln in lines[-12:]:
            print("  " + ln, file=sys.stderr)
        raise SystemExit(2)
    if payload.get("status") not in ("ok", "reject"):
        raise SystemExit(2)
    return payload


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--baseline", default=str(BASELINE))
    ap.add_argument("--limit", type=int, default=LIMIT)
    args = ap.parse_args()
    base = Path(args.baseline)
    if not base.is_dir():
        print(f"基线目录不存在：{base}", file=sys.stderr)
        return 2
    baseline = sorted(base.glob("*.lean"))
    if len(baseline) != 14:
        print(f"基线应 14 件，实为 {len(baseline)} 件：{base}", file=sys.stderr)
        return 2

    payload = run_generator()
    detail = payload.get("detail") or {}
    books = detail.get("books") or {}
    degraded = detail.get("degraded")
    problems: list[str] = []

    if payload.get("status") != "ok":
        problems.append(f"生成器状态 {payload.get('status')}（有红）")

    print("== H1 回归闸：逐本对 G2 基线 ==")
    same = affected = 0
    for bf in baseline:
        name = bf.stem
        rec = books.get(name)
        if rec is None:
            problems.append(f"{name}：生成器没有这本的读数")
            continue
        gen = ROOT / "generated" / "lean" / f"{name}.lean"
        if not gen.is_file():
            problems.append(f"{name}：生成物缺失")
            continue
        uses_coercion = int(rec.get("coercions") or 0) > 0
        identical = sha256(bf) == sha256(gen)
        if rec.get("exit") != 0 or int(rec.get("red") or 0) > 0:
            problems.append(f"{name}：变红（exit={rec.get('exit')}，red={rec.get('red')}）")
        if uses_coercion:
            affected += 1
            mark = "受影响" if not identical else "受影响·未变"
            print(f"  [{mark}] {name}｜coercion {rec.get('coercions')}｜降级 {rec.get('degraded')}")
        else:
            if identical:
                same += 1
                print(f"  [不变] {name}｜降级 {rec.get('degraded')}")
            else:
                problems.append(f"{name}：没用 coercion 却与基线不同（必须逐字节相同）")
                print(f"  [违规·变了] {name}｜coercion 0｜降级 {rec.get('degraded')}")

    # 生成物里多出来的书也算差异信号。
    for gf in sorted((ROOT / "generated" / "lean").glob("*.lean")):
        if gf.name.startswith("_"):
            continue
        if not (base / gf.name).is_file():
            problems.append(f"{gf.name}：基线里没有这本（新增即差异）")

    if degraded is None:
        problems.append("读数缺 total degraded")
    elif degraded >= args.limit:
        problems.append(f"总降级 {degraded} 未低于基线 {args.limit}")
    print(f"== 结果：未受影响逐字节同 {same} 件｜受影响 {affected} 件｜"
          f"总降级 {degraded}（基线 {args.limit}）==")

    if problems:
        for p in problems:
            print("  [FAIL] " + p)
        return 1
    print("OK：没用 coercion 的书逐字节不变；总降级下降；无新增红。")
    return 0


if __name__ == "__main__":
    sys.exit(main())

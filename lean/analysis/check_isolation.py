#!/usr/bin/env python3
"""分析档隔离闸（analysis isolation gate）——机械检查两件事，任红即非零退出。

制度前提（用户 2026-12-02 同意）：语义分两档——核心档零依赖秒级，分析档可引 mathlib、只进 CI。
本闸守的正是这条边界。分析档有两个落点（承 lean-semantic-tier.md §二③）：

  * 构建基建：`lean/analysis/`（lakefile／manifest／本闸，产物 .lake 也在此）；
  * 证明源：`core/law/axioms/analysis/`（与核心档同法源树、分目录）。

  1. 上述两个落点**之外**的任何 `.lean` 不许 import Mathlib（含 `import Mathlib.X`）；
     —— 核心档证明必须保持零依赖，首次构建才秒级。
  2. 分析档两个落点之内不许出现 `sorry` / `admit`（证明不许留洞）；
     另加一条卫生：不许 `import Mathlib` 一把梭（只许引具体模块）。

用法：
    python3 lean/analysis/check_isolation.py            # 从脚本位置自动找仓根
    python3 lean/analysis/check_isolation.py --root DIR # 指定仓根（CI 用）

退出码：0＝绿；1＝有违例；2＝用法错/仓根不合。
stdout 末行输出单行 JSON（tool/status/checked/violations）。

注释处理：先剥 `/- -/`（可嵌套）与 `--` 行注释再匹配，避免注释里的字样误报。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

TOOL = "analysis-isolation"
PKG_PARTS = ("lean", "analysis")                    # 构建基建落点
PROOF_PARTS = ("core", "law", "axioms", "analysis")  # 分析档证明源落点
HOLE_RE = re.compile(r"\b(sorry|admit)\b")


def strip_comments(text: str) -> str:
    """剥掉 Lean 注释（块注释可嵌套），保留换行以维持行号。"""
    out: list[str] = []
    i, n = 0, len(text)
    depth = 0
    while i < n:
        if depth == 0 and text.startswith("/-", i):
            depth = 1
            i += 2
            continue
        if depth > 0:
            if text.startswith("/-", i):
                depth += 1
                i += 2
            elif text.startswith("-/", i):
                depth -= 1
                i += 2
            else:
                if text[i] == "\n":
                    out.append("\n")
                i += 1
            continue
        if text.startswith("--", i):
            while i < n and text[i] != "\n":
                i += 1
            continue
        out.append(text[i])
        i += 1
    return "".join(out)


def scan_file(path: Path, root: Path) -> list[str]:
    rel = path.relative_to(root).as_posix()
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:  # 读不了即红——fail-closed
        return [f"{rel}: 读取失败（{exc}）"]
    code = strip_comments(raw)
    hits: list[str] = []
    parts = path.relative_to(root).parts
    in_pkg = parts[:2] == PKG_PARTS or parts[:4] == PROOF_PARTS

    for lineno, line in enumerate(code.splitlines(), start=1):
        stripped = line.strip()
        if in_pkg:
            if stripped == "import Mathlib":
                hits.append(f"{rel}:{lineno}: 禁 `import Mathlib` 一把梭，只引具体模块")
        elif stripped.startswith("import "):
            # 核心档/生成物/任何包外 .lean：禁 mathlib 依赖
            mods = stripped[len("import "):].split()
            if any(m == "Mathlib" or m.startswith("Mathlib.") for m in mods):
                hits.append(f"{rel}:{lineno}: 包外文件 import mathlib（{stripped}）")
    if in_pkg:
        for m in HOLE_RE.finditer(code):
            lineno = code.count("\n", 0, m.start()) + 1
            hits.append(f"{rel}:{lineno}: 分析档内禁 `{m.group(1)}`（证明不许留洞）")
    return hits


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="分析档隔离闸：包外禁 mathlib，包内禁 sorry。")
    ap.add_argument("--root", default=None, help="仓根（缺省＝从脚本位置上溯找 .git）")
    args = ap.parse_args(argv)

    if args.root:
        root = Path(args.root).resolve()
    else:
        root = Path(__file__).resolve().parent
        while root != root.parent and not (root / ".git").exists():
            root = root.parent
        if not (root / ".git").exists():
            print(f"[{TOOL}] 用法错：找不到仓根（可用 --root 指定）", file=sys.stderr)
            return 2

    pkg = root.joinpath(*PKG_PARTS)
    if not pkg.is_dir():
        print(f"[{TOOL}] 用法错：仓根下没有 {'/'.join(PKG_PARTS)}/（root={root}）", file=sys.stderr)
        return 2

    violations: list[str] = []
    outside = inside = 0
    for path in sorted(root.rglob("*.lean")):
        rel = path.relative_to(root)
        if any(part.startswith(".") for part in rel.parts):
            continue
        if rel.parts[:2] == PKG_PARTS or rel.parts[:4] == PROOF_PARTS:
            inside += 1
        else:
            outside += 1
        violations.extend(scan_file(path, root))

    status = "ok" if not violations else "fail"
    for v in violations:
        print(f"[{TOOL}] RED {v}")
    print(f"[{TOOL}] checked: 包外 {outside} 件 / 包内 {inside} 件；违例 {len(violations)}")
    print(json.dumps({
        "tool": TOOL,
        "status": status,
        "outside": outside,
        "inside": inside,
        "violations": violations,
    }, ensure_ascii=False))
    return 0 if status == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())

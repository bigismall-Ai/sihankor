#!/usr/bin/env python3
"""H1 正负例现跑：证明 id→content 只单向放行，反向真红。

正例（真符号）：`appears(hash(id), Raw)`——hash 吃 content，实得 id（0 元 meta `id` : SId）→
  必须 typed、记 coercion、Lean 真接受。
负例（真符号）：`committed(Raw)`——committed 吃 id，实得 content（`Raw` : SContent）→
  必须 fallback，错误里出现 `content vs id`。

用法：python3 experiments/rigs/h1-subtype/fixture_check.py
退出码：0＝两例都符合预期；1＝不符合；2＝起不来。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent.parent
sys.path.insert(0, str(ROOT / "py"))
import lean_sketch as L  # noqa: E402


def compile_lean(src: str, tag: str) -> tuple[int, str]:
    binary, why = L.lean_path()
    if binary is None:
        return 2, why or "没有 lean"
    L.OUT.mkdir(parents=True, exist_ok=True)
    path = L.OUT / f"_h1_fixture_{tag}.lean"
    try:
        path.write_text(src, encoding="utf-8")
        p = subprocess.run([binary, str(path)], capture_output=True, text=True,
                           cwd=str(L.OUT),
                           env={**os.environ,
                                "PATH": str(Path(binary).parent) + ":" + os.environ.get("PATH", "")})
        return p.returncode, (p.stdout + p.stderr).strip()
    finally:
        path.unlink(missing_ok=True)


def main() -> int:
    sig = L.load_signature()
    sorts = L.load_sorts()
    symtypes = L.load_symbol_types(sig, sorts)
    cases = [
        ("pos", "appears(hash(id), Raw)", "typed"),
        ("neg", "committed(Raw)", "fallback"),
    ]
    report = {}
    ok = True
    for tag, expr, want in cases:
        book = {"name": f"_h1_{tag}",
                "formulas": [{"fact_id": f"H1-{tag.upper()}", "expression": expr,
                              "semantic_label": "H1 正负例"}]}
        src, meta = L.render_book_semantic(book, sig, sorts, symtypes)
        got = meta.get("semantic")
        coercions = len(meta.get("coercions") or [])
        errors = meta.get("semantic_errors") or []
        lean_rc = None
        if got == "typed":
            lean_rc, lean_out = compile_lean(src, tag)
        passed = got == want
        if tag == "pos":
            passed = passed and coercions > 0 and lean_rc == 0
        else:
            passed = passed and coercions == 0 and any("content vs id" in e for e in errors)
        ok = ok and passed
        report[tag] = {"expr": expr, "want": want, "got": got,
                       "coercions": coercions, "semantic_errors": errors,
                       "lean_exit": lean_rc, "pass": passed}
        print(f"  [{'PASS' if passed else 'FAIL'}] {tag}｜{expr}｜语义 {got}｜"
              f"coercion {coercions}｜Lean exit {lean_rc}")
        for e in errors:
            print(f"        · {e}")
    print(json.dumps({"tool": "h1_fixture", "status": "ok" if ok else "reject",
                      "detail": report, "forms_pending": []}, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

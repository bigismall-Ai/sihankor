#!/usr/bin/env python3
"""S1 prop 种类的边界自证（实验夹具，不进 CI）——prop 位不许被糊成万能 U／Bool。

用法：
    env PYTHONPATH=py PATH="$HOME/.elan/bin:$PATH" python3 experiments/s1-propsort/prop_boundary.py

判据（与 lean_sketch --semantic 同一条推理路，只换成内存夹具，不落盘、不改符号表）：
  ① 边界：content／bool／id 值传给 prop 位，必须红；prop 种类的值传给 prop 位，必须绿。
  ② 目标：真实谓词 accept(u)（kind=predicate，返回 Prop）传给 prop 位，
     必须绿——这是 ebb.record 第 4 个实参的原始形。
退出码：0＝①与②都过；1＝有不过（②不过是本批已报的代码闸，见 REPORT-s1-propsort.md）。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "py"))
import lean_sketch as L  # noqa: E402


# 内存夹具：照 signature.toml 的行形造，只为本测试存在。
FIXTURE = [
    # name, kind, arity, type
    ("holds", "function", 1, "prop -> id"),          # 一个吃命题的函数
    ("accept", "predicate", 1, "id"),                 # 真实谓词：accept(u) : Prop
    ("accept_prop", "function", 1, "id -> prop"),     # 命题值当函数返回（prop 种类内）
    ("content_of", "function", 1, "id -> content"),   # content 值
    ("flag", "function", 1, "id -> bool"),            # Bool 值
    ("get", "function", 1, "id -> id"),               # 普通对象值
]


def build_sig(sorts):
    sig = {}
    for name, kind, arity, text in FIXTURE:
        row = {"name": name, "kind": kind, "arity": arity, "type": text,
               "status": "stable", "term": "s1-propsort"}
        sig[name] = {"kind": kind, "arity": arity, "multi": False, "row": row}
    return sig, L.load_symbol_types(sig, sorts)


def type_of(sig, symtypes, sorts, expr):
    """跑一次语义档，返回选定 DSL 的判定：typed／fallback 与原因。"""
    book = {"name": "_s1_prop_boundary",
            "formulas": [{"fact_id": "_S1P", "expression": expr,
                          "semantic_label": "S1 prop 边界自证"}]}
    try:
        src, meta = L.render_book_semantic(book, sig, sorts, symtypes)
    except (L.SketchError, L.SortError) as e:
        return "hard", str(e), None
    return meta.get("semantic"), (meta.get("semantic_errors") or [None])[0], src


def main() -> int:
    sorts = L.load_sorts()
    row = sorts.get("prop")
    print("== 种类行 ==")
    print(f"prop = {row}")
    if row is None:
        print("[RED] sorts.toml 没有 prop 行")
        return 1
    want = {"name": "prop", "cn": "命题", "lean": "Prop", "params": 0,
            "ordered": False, "numeric": False}
    bad = {k: (row.get(k), v) for k, v in want.items() if row.get(k) != v}
    if bad:
        print(f"[RED] prop 行字段不符：{bad}")
        return 1
    print("[PASS] prop 行：name/cn/lean/params/ordered/numeric 全对")

    sig, symtypes = build_sig(sorts)

    checks = [
        # 标签, 式子, 期望
        ("content 值 → prop 位", "holds(content_of(u)) = holds(content_of(p))", "fallback"),
        ("bool 值 → prop 位", "holds(flag(u)) = holds(flag(p))", "fallback"),
        ("普通值(id) → prop 位", "holds(get(u)) = holds(get(p))", "fallback"),
        ("prop 值 → prop 位", "holds(accept_prop(u)) = holds(accept_prop(p))", "typed"),
        ("真谓词单独当命题（顶层）", "accept(u)", "typed"),
        ("真谓词 accept(u) → prop 位（目标形）", "holds(accept(u)) = holds(accept(p))", "typed"),
    ]
    print("\n== 逐条判定 ==")
    failed: list[str] = []
    green_src = None
    for label, expr, expected in checks:
        got, why, src = type_of(sig, symtypes, sorts, expr)
        ok = got == expected
        print(f"{'[PASS]' if ok else '[FAIL]'} {label:34s} 期望 {expected:8s} 实得 {got:8s}"
              + (f"｜{why}" if why else ""))
        if not ok:
            failed.append(label)
        if expected == "typed" and got == "typed":
            green_src = src

    if green_src:
        red = L._selftest_compile(green_src)
        print("\n== Lean 真吃一遍（绿式） ==")
        print("[PASS] Lean 接受" if red is None else f"[FAIL] Lean 拒收：{red}")
        if red is not None:
            failed.append("Lean 编译绿式")

    print("\n== 结论 ==")
    if not failed:
        print("[PASS] prop 位只吃命题：content／bool／id 全红，prop 值与真谓词全绿")
        return 0
    print(f"[FAIL] {len(failed)} 条未过：{failed}")
    if "真谓词 accept(u) → prop 位（目标形）" in failed:
        print("       ↑ 这是本批的阻塞点：类型推理里 Ty('prop') 与内部 PROP 是两个名字，"
              "数据行加完也没接上；")
        print("         要让 ebb.record 的第 4 个实参 accept(u) 过，必须在 "
              "py/lean_sketch.py 里把 lean='Prop' 的原子种类识别成 PROP（约 3 行代码改）。")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

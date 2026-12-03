#!/usr/bin/env python3
"""L1 最小泛型（`set *`）命门负例——真跑 py/lean_sketch.py 的装载器与合一器。

用法（仓根）：env PYTHONPATH=py python3 experiments/rigs/l1-minigen/negatives.py
退出码 0＝四条负例全红、两条正例全过、四条装载负例全拒；1＝有预期落空。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "py"))

import lean_sketch as L  # noqa: E402
from tide_poc import Parser, tokenize  # noqa: E402


def main() -> int:
    sorts = L.load_sorts()
    sig = L.load_signature()
    # 只为负例补三个「值」：真实符号表里没有 0 元的 id／content／set id 常量。
    for name, ty in (("neg_id", "id"), ("neg_content", "content"),
                     ("neg_set_id", "set id"), ("neg_set_claim", "set claim")):
        sig[name] = {"kind": "meta", "arity": 0, "multi": False,
                     "row": {"name": name, "kind": "meta", "arity": 0,
                             "type": ty, "status": "stable", "term": "rig"}}
    symtypes = L.load_symbol_types(sig, sorts)

    def infer(expr: str):
        ast = Parser(tokenize(expr)).parse()
        inf = L.Inferencer(sig, symtypes, sorts, "L1-NEG")
        inf.infer_formula(ast)
        return inf

    failures: list[str] = []

    def expect_red(label: str, expr: str) -> None:
        try:
            infer(expr)
            failures.append(f"负例没红：{label}（{expr}）")
            print(f"  [BAD ] {label}：{expr} —— 仍然通过（应红）")
        except Exception as e:  # noqa: BLE001 - 任何拒绝都算红
            print(f"  [RED ] {label}：{expr} —— {e}")

    def expect_ok(label: str, expr: str) -> None:
        try:
            infer(expr)
            print(f"  [OK  ] {label}：{expr}")
        except Exception as e:  # noqa: BLE001
            failures.append(f"正例被拒：{label}（{expr}）：{e}")
            print(f"  [FAIL] {label}：{expr} —— {e}")

    print("== 合一负例／正例（真跑 Inferencer）==")
    expect_red("数字当集合传", "count(42) ≥ 0")
    expect_red("id 值当集合传", "count(neg_id) ≥ 0")
    expect_red("单个 content 值当集合传", "declared(neg_content)")
    expect_ok("任意元素集合：set id", "count(neg_set_id) ≥ 0")
    expect_ok("任意元素集合：set claim", "declared(neg_set_claim)")

    print("== 装载负例（真跑 parse_sig_type）==")
    for why, text, kind, arity in (
        ("返回位写 *", "set * -> set *", "function", 1),
        ("裸用 *", "* -> count", "function", 1),
        ("prod 里写 *", "prod * content -> count", "function", 1),
        ("嵌在更深层 set 里", "set (set *) -> count", "function", 1),
    ):
        row = {"name": "neg_sig", "kind": kind, "arity": arity, "type": text}
        try:
            L.parse_sig_type(row, sorts, arity, "neg_sig")
            failures.append(f"装载负例没拒：{why}（{text}）")
            print(f"  [BAD ] {why}：{text} —— 装载通过（应拒）")
        except L.SortError as e:
            print(f"  [RED ] {why}：{text} —— {e}")

    if failures:
        print("\nFAIL：")
        for f in failures:
            print("  ·", f)
        return 1
    print("\nOK：四条合一负例全红、两条正例全过、四条装载负例全拒")
    return 0


if __name__ == "__main__":
    sys.exit(main())

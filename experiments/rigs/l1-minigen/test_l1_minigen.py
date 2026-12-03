#!/usr/bin/env python3
"""L1 最小泛型（`set *`）收口考题——真跑装载器与合一器。

运行（仓根）：python3 -m unittest discover -s experiments/rigs/l1-minigen -p test_l1_minigen.py
覆盖：两条签名装载／任意元素集合放行／非集合拒红／返回位与其它形式装载即拒。
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "py"))

import lean_sketch as L  # noqa: E402
from tide_poc import Parser, tokenize  # noqa: E402


class MinimalGenericTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.sorts = L.load_sorts()
        cls.sig = L.load_signature()
        for name, ty in (("neg_id", "id"), ("neg_content", "content"),
                         ("neg_set_id", "set id"), ("neg_set_claim", "set claim")):
            cls.sig[name] = {"kind": "meta", "arity": 0, "multi": False,
                             "row": {"name": name, "kind": "meta", "arity": 0,
                                     "type": ty, "status": "stable", "term": "test"}}
        cls.symtypes = L.load_symbol_types(cls.sig, cls.sorts)

    def infer(self, expr: str):
        ast = Parser(tokenize(expr)).parse()
        inf = L.Inferencer(self.sig, self.symtypes, self.sorts, "TEST")
        inf.infer_formula(ast)
        return inf

    def test_count_and_declared_are_set_star(self) -> None:
        wild = L.Ty("set", (L.WILD,))
        self.assertEqual(self.symtypes["count"], L.SigType((wild,), L.Ty("count")))
        self.assertEqual(self.symtypes["declared"], L.SigType((wild,), L.PROP))

    def test_any_set_element_is_accepted(self) -> None:
        for expr in ("count(neg_set_id) ≥ 0", "declared(neg_set_claim)",
                     "count(neg_set_claim) ≥ 0"):
            with self.subTest(expr=expr):
                self.infer(expr)

    def test_non_set_is_rejected(self) -> None:
        for expr in ("count(42) ≥ 0", "count(neg_id) ≥ 0",
                     "declared(neg_content)", "declared(42)"):
            with self.subTest(expr=expr):
                with self.assertRaises((L.Unresolved, L.SortError)):
                    self.infer(expr)

    def test_return_position_and_other_forms_rejected_at_load(self) -> None:
        for text in ("set * -> set *", "* -> count", "prod * content -> count",
                     "set (set *) -> count"):
            with self.subTest(text=text):
                row = {"name": "bad", "kind": "function", "arity": 1, "type": text}
                with self.assertRaises(L.SortError):
                    L.parse_sig_type(row, self.sorts, 1, "bad")


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""类型层收口考题——真跑装载器与合一器（F1 类型真值守卫修复后口径）。

运行（仓根）：python3 -m unittest discover -s experiments/rigs/l1-minigen -p test_l1_minigen.py
覆盖：`∀ α` 两条签名装载／任意元素集合计数／declared 保留域放行／非集合与越域值拒红／
`*` 已废（参数位、返回位、裸用、嵌套一律装载即拒）。

注：`set *` 语法在 F1 批已废；本文件保留目录位置（L1 历史 rig），考题口径随之更新。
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
                         ("neg_claim", "claim"), ("neg_set_id", "set id"),
                         ("neg_set_claim", "set claim"), ("neg_set_content", "set content")):
            cls.sig[name] = {"kind": "meta", "arity": 0, "multi": False,
                             "row": {"name": name, "kind": "meta", "arity": 0,
                                     "type": ty, "status": "stable", "term": "test"}}
        cls.symtypes = L.load_symbol_types(cls.sig, cls.sorts)

    def infer(self, expr: str):
        ast = Parser(tokenize(expr)).parse()
        inf = L.Inferencer(self.sig, self.symtypes, self.sorts, "TEST")
        inf.infer_formula(ast)
        return inf

    def test_generic_signatures_are_forall(self) -> None:
        count = self.symtypes["count"]
        self.assertEqual(len(count.binder), 1)
        self.assertEqual(count.args[0].name, "set")
        self.assertEqual(count.args[0].args[0].id, count.binder[0][0])
        self.assertEqual(count.ret, L.Ty("count"))
        declared = self.symtypes["declared"]
        self.assertEqual(declared.ret, L.PROP)
        dom = {a.name if not a.args else
               a.name + "(" + ",".join(x.name for x in a.args) + ")"
               for a in declared.binder[0][2]}
        self.assertEqual(dom, {"count", "content", "set(content)", "id"},
                         "declared 域已收紧：claim／set claim 零使用，不许回加")

    def test_any_set_element_is_accepted(self) -> None:
        for expr in ("count(neg_set_id) ≥ 0", "count(neg_set_claim) ≥ 0",
                     "declared(neg_set_content)", "declared(neg_content)"):
            with self.subTest(expr=expr):
                self.infer(expr)

    def test_non_set_and_out_of_domain_are_rejected(self) -> None:
        for expr in ("count(42) ≥ 0", "count(neg_id) ≥ 0",
                     "declared(neg_claim)", "declared(neg_set_claim)"):
            with self.subTest(expr=expr):
                with self.assertRaises((L.Unresolved, L.BoundViolation, L.SortError)):
                    self.infer(expr)

    def test_star_is_rejected_at_load_everywhere(self) -> None:
        for text in ("set * -> set *", "set * -> count", "* -> count",
                     "prod * content -> count", "set (set *) -> count"):
            with self.subTest(text=text):
                row = {"name": "bad", "kind": "function", "arity": 1, "type": text}
                with self.assertRaises(L.SortError):
                    L.parse_sig_type(row, self.sorts, 1, "bad")


if __name__ == "__main__":
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

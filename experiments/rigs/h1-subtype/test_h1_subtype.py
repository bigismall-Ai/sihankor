#!/usr/bin/env python3
"""H1 子类型回归考题（unittest）：单向 id→content 的装载、正例、负例与坏数据拒载。"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "py"))
import lean_sketch as L  # noqa: E402


class H1SubtypeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sig = L.load_signature()
        cls.sorts = L.load_sorts()
        cls.symtypes = L.load_symbol_types(cls.sig, cls.sorts)

    def _render(self, expr: str):
        book = {"name": "_h1_test",
                "formulas": [{"fact_id": "H1-T", "expression": expr,
                              "semantic_label": "H1 考题"}]}
        return L.render_book_semantic(book, self.sig, self.sorts, self.symtypes)

    def test_only_one_edge_and_direction(self):
        self.assertEqual(self.sorts.subtypes, [("id", "content")])
        self.assertTrue(self.sorts.coerces("id", "content"))
        self.assertFalse(self.sorts.coerces("content", "id"))

    def test_positive_id_into_content(self):
        _src, meta = self._render("appears(hash(id), Raw)")
        self.assertEqual(meta.get("semantic"), "typed")
        self.assertGreaterEqual(len(meta.get("coercions") or []), 1)
        self.assertEqual(meta["coercions"][0]["from"], "id")
        self.assertEqual(meta["coercions"][0]["to"], "content")

    def test_negative_content_into_id(self):
        _src, meta = self._render("committed(Raw)")
        self.assertEqual(meta.get("semantic"), "fallback")
        self.assertEqual(meta.get("coercions") or [], [])
        self.assertTrue(any("content vs id" in e for e in meta.get("semantic_errors") or []))

    def test_bad_subtype_rows_are_rejected(self):
        for rows in (
            [{"from": "id", "to": "id"}],                                  # 自环
            [{"from": "id", "to": "content"},
             {"from": "content", "to": "id"}],                             # 成环
            [{"from": "id", "to": "nope"}],                                # 端点不在册
            [{"from": "id", "to": "content", "extra": 1}],                 # 越闭集
        ):
            with self.assertRaises(L.SortError):
                L._load_subtypes(rows, self.sorts.sorts)


if __name__ == "__main__":
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

#!/usr/bin/env python3
"""V1 lease＋evolution-control 定义层探针。

跑法（仓根）：
  python3 -m unittest discover -s experiments/rigs/theorem-line -p test_v1_lease_evo.py
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "py"))

import formula_link as fl  # noqa: E402


class V1LeaseEvolutionTests(unittest.TestCase):
    def test_multi_prelude_order_and_empty_rejected(self) -> None:
        link = fl.load_link("LSE-14")
        paths = fl.prelude_paths("LSE-14", link)
        self.assertEqual([p.name for p in paths],
                         ["lease-evolution-common.lean", "lease.lean"])
        with self.assertRaises(fl.LinkError):
            fl.prelude_paths("LSE-14", {"preludes": []})

    def test_evc04_original_has_independent_free_binders(self) -> None:
        book = next(b for b in fl.sketch.load_books() if b["name"] == "evolution-control")
        rendered = fl.render_book(book)["EVC-04"]
        self.assertEqual(rendered["binders"], [
            {"names": ["v"], "ty": "SId"},
            {"names": ["post", "frozen_expectation"], "ty": "SContent"},
        ])

    def test_two_linked_and_nine_b_assumed(self) -> None:
        linked = fl.linked_facts()
        self.assertIn("LSE-14", linked)
        self.assertIn("EVC-06", linked)
        scope, assumed, problems = fl.load_assumed()
        self.assertEqual(problems, [])
        self.assertIn("lease", scope)
        self.assertIn("evolution-control", scope)
        for fid in ("LSE-02", "LSE-07", "LSE-08", "LSE-12",
                    "EVC-03", "EVC-04", "EVC-05", "EVC-07", "EVC-08"):
            self.assertIn(fid, assumed)


if __name__ == "__main__":
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

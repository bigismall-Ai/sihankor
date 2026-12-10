#!/usr/bin/env python3
"""J1 混排误升红回归考题（unittest）：

1. 引擎修正：`＝`／`≠` 靠 id→content coercion 放行时，文本必须显式套 `coerce_…`，
   AGT-17 那条必须在 Lean 侧真被接受（不再「引擎绿、Lean 红」）。
2. 安全网：引擎判可类型化、Lean 真拒收时，**只回退那一条**旧译法，计数留痕、退出仍绿。
3. 归不到具体公式的错误不许吞：保持红，`engine_disagreement` 为空。
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "py"))
import lean_sketch as L  # noqa: E402


class J1LeanFallbackTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sig = L.load_signature()
        cls.sorts = L.load_sorts()
        cls.symtypes = L.load_symbol_types(cls.sig, cls.sorts)

    # —— 1. 引擎修正：显式 coerce ——
    # 用自证签名造一条与原 AGT-17 同构的等式（id = content），不绑具体法源签名——
    # 这样 I1 等后续批次改签名后，本考题仍只考「合一放行后文本是否显式写 coerce」。
    def test_eq_coercion_is_written_explicitly(self):
        sig, _symtypes = L._selftest_sig(self.sorts)
        row = {"name": "st_ct", "kind": "function", "arity": 1,
               "type": "id -> content", "status": "stable", "term": "selftest"}
        sig["st_ct"] = {"kind": "function", "arity": 1, "multi": False, "row": row}
        symtypes = L.load_symbol_types(sig, self.sorts)
        book = {"name": "_j1_eq_coerce",
                "formulas": [{"fact_id": "J1-EQ", "expression": "st_idv = st_ct(st_idv)",
                              "semantic_label": "id=content 等式"}]}
        src, meta = L.render_book_semantic(book, sig, self.sorts, symtypes)
        self.assertEqual(meta.get("semantic"), "typed")
        prop = next(f["prop"] for f in meta["facts"] if f["fact_id"] == "J1-EQ")
        self.assertIn("(coerce_id_content st_idv)", prop)
        self.assertIn("coerce_id_content", src)

    @unittest.skipUnless(L.lean_path()[0], "没有 lean，跳过真编译考题")
    def test_agent_runtime_is_really_accepted_by_lean(self):
        book = next(b for b in L.load_books() if b["name"] == "agent-runtime")
        src, meta, res = L.render_semantic_checked(
            book, self.sig, self.sorts, self.symtypes, L.lean_path()[0])
        self.assertEqual(res["exit"], 0, res["errors"])
        self.assertEqual(meta.get("engine_disagreement"), [])
        self.assertIn("引擎/Lean 判定不一致 0 条", src)

    # —— 2. 安全网：Lean 拒收单条 → 只回退那一条 ——
    def test_single_formula_lean_reject_falls_back_with_trace(self):
        sig, symtypes = L._selftest_sig(self.sorts)
        book = {"name": "_j1_fallback",
                "formulas": [
                    {"fact_id": "J1-A", "expression": "st_holds(st_idv)",
                     "semantic_label": "正例（id→content）"},
                    {"fact_id": "J1-B", "expression": "st_prop(st_idv)",
                     "semantic_label": "普通真类型"},
                ]}
        calls = {"n": 0}

        def fake_run(_binary, _path, _book, _line_map):
            calls["n"] += 1
            if calls["n"] == 1:       # 第一次：假装 Lean 拒收 J1-A
                return {"exit": 1, "seconds": 0.0, "output": [],
                        "errors": [{"book": "_j1_fallback", "fact_id": "J1-A",
                                    "where": "_j1_fallback.lean:99",
                                    "message": "...:99:1: error: Application type mismatch"}]}
            return {"exit": 0, "seconds": 0.0, "errors": [], "output": []}

        L.OUT.mkdir(parents=True, exist_ok=True)
        with mock.patch.object(L, "run_lean", side_effect=fake_run):
            src, meta, res = L.render_semantic_checked(
                book, sig, self.sorts, symtypes, "lean")
        self.assertEqual(res["exit"], 0)
        self.assertEqual(meta.get("engine_disagreement"), ["J1-A"])
        self.assertIn("引擎/Lean 判定不一致 1 条（J1-A）", src)
        # J1-A 落回旧译法（U 侧），J1-B 仍是真类型（Coerced 命名空间）
        self.assertIn("axiom F_J1_A : (st_holds st_idv)", src)
        self.assertIn("Coerced.st_prop", src)
        (L.OUT / "_j1_fallback.lean").unlink(missing_ok=True)

    # —— 3. 归不到具体公式：不回退、不吞错 ——
    def test_unattributable_error_stays_red(self):
        sig, symtypes = L._selftest_sig(self.sorts)
        book = {"name": "_j1_unattributed",
                "formulas": [{"fact_id": "J1-C", "expression": "st_holds(st_idv)",
                              "semantic_label": "正例"}]}

        def fake_run(_binary, _path, _book, _line_map):
            return {"exit": 1, "seconds": 0.0, "output": [],
                    "errors": [{"book": "_j1_unattributed", "fact_id": None,
                                "where": "_j1_unattributed.lean:1",
                                "message": "...:1:1: error: unknown identifier"}]}

        L.OUT.mkdir(parents=True, exist_ok=True)
        with mock.patch.object(L, "run_lean", side_effect=fake_run):
            _src, meta, res = L.render_semantic_checked(
                book, sig, self.sorts, symtypes, "lean")
        self.assertEqual(res["exit"], 1)
        self.assertEqual(meta.get("engine_disagreement"), [])
        (L.OUT / "_j1_unattributed.lean").unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

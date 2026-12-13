"""符号表门禁（symbols）自测：真跑符号抽取、元数归一与映射表三查。

导入面：卡上 acceptance_cmd 只给本设备 src，故本件按 cwd（从仓根跑）把 py 喂进
导入面，经 boot／desk_wake 唤醒后由 boot.import_surface_dirs 取装配好的导入面；
不写仓内位置字面。公式与映射表全在内存造；code_ref 指位只在 tempfile 里验。
"""
from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest
from pathlib import Path

_ROOT = pathlib.Path.cwd()
sys.path.insert(0, str(_ROOT.joinpath("py")))

import boot
import desk_wake

if not desk_wake.is_awake():
    desk_wake.wake(project_dir=boot.repo_root(), paths=boot.paths(boot.repo_root()))
sys.path[:0] = boot.import_surface_dirs(_ROOT)

import symbols


class ObserveTest(unittest.TestCase):
    def test_call_in_term_position_is_a_function_with_one_arity(self):
        table, variables, errors = symbols.observe([("F-1", "count(c) ≥ 0")])
        self.assertEqual(errors, [])
        self.assertEqual(table["count"]["kind"], "function")
        self.assertEqual(table["count"]["arities"], [1])
        self.assertIn("c", variables)

    def test_call_in_boolean_position_is_a_predicate(self):
        table, _variables, errors = symbols.observe([("F-2", "gate(x) ∧ plan(y)")])
        self.assertEqual(errors, [])
        self.assertEqual(table["gate"]["kind"], "predicate")
        self.assertEqual(table["gate"]["arities"], [1])

    def test_meta_token_is_meta_even_bare(self):
        table, _variables, _errors = symbols.observe([("F-3", "In → Out")])
        self.assertEqual(table["In"]["kind"], "meta")

    def test_unparseable_expression_is_reported_not_swallowed(self):
        table, variables, errors = symbols.observe([("F-4", "count( ")])
        self.assertTrue(errors and errors[0].startswith("F-4"), errors)
        self.assertEqual(table, {})
        self.assertEqual(variables, {})

    def test_defined_in_records_left_side_definition(self):
        table, _variables, _errors = symbols.observe([("F-5", "hit(c) = count(c)")])
        self.assertEqual(table["hit"]["defined_in"], ["F-5"])


class ArityAndRenderTest(unittest.TestCase):
    def test_single_arity_becomes_list(self):
        self.assertEqual(symbols.arity_of({"arity": 2}), [2])

    def test_arity_array_is_sorted(self):
        self.assertEqual(symbols.arity_of({"arity": [2, 1]}), [1, 2])

    def test_negative_arity_is_illegal(self):
        self.assertIsNone(symbols.arity_of({"arity": -1}))

    def test_boolean_arity_is_illegal(self):
        self.assertIsNone(symbols.arity_of({"arity": True}))

    def test_tsv_is_sorted_with_header(self):
        text = symbols.render_tsv({
            "b_fn": {"kind": "function", "arities": [1], "count": 2, "defined_in": []},
            "a_pred": {"kind": "predicate", "arities": [1], "count": 1, "defined_in": ["F-1"]},
        })
        lines = text.splitlines()
        self.assertEqual(lines[0], "name\tkind\tarity\tcount\tdefined_in")
        self.assertTrue(lines[1].startswith("a_pred\t"))
        self.assertEqual(lines[1].split("\t")[4], "F-1")


class SymbolMapTest(unittest.TestCase):
    def _table(self):
        return {"effects": {"name": "effects"}}

    def test_good_row_is_clean(self):
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "sample.py").write_text("def effect():\n    return 1\n", encoding="utf-8")
            row = {"formula_symbol": "effects", "code_symbol": "effect", "code_ref": "sample.py:effect",
                   "divergence": "样例", "debt": "aligned"}
            self.assertEqual(symbols.check_symbol_map([row], self._table(), Path(td))[0], [])

    def test_formula_symbol_not_declared_is_red(self):
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "sample.py").write_text("def effect():\n    return 1\n", encoding="utf-8")
            row = {"formula_symbol": "no_such_formula", "code_symbol": "effect",
                   "code_ref": "sample.py:effect", "divergence": "样例", "debt": "aligned"}
            problems, _yellow, _pending = symbols.check_symbol_map([row], self._table(), Path(td))
        self.assertTrue(any("不在 signature.toml 在册" in p for p in problems), problems)

    def test_code_ref_pointing_nowhere_is_red(self):
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "sample.py").write_text("def effect():\n    return 1\n", encoding="utf-8")
            row = {"formula_symbol": "effects", "code_symbol": "effect",
                   "code_ref": "sample.py:no_such_symbol", "divergence": "样例", "debt": "aligned"}
            problems, _yellow, _pending = symbols.check_symbol_map([row], self._table(), Path(td))
        self.assertTrue(any("指空" in p for p in problems), problems)

    def test_line_ref_out_of_range_is_red(self):
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "sample.py").write_text("def effect():\n    return 1\n", encoding="utf-8")
            ok, why = symbols.code_ref_exists("sample.py:99", Path(td))
        self.assertFalse(ok)
        self.assertIn("越界", why)

    def test_missing_field_is_red(self):
        row = {"formula_symbol": "effects", "code_symbol": "effect", "code_ref": "sample.py:effect",
               "divergence": "", "debt": "aligned"}
        problems, _yellow, _pending = symbols.check_symbol_map([row], self._table(), Path("."))
        self.assertTrue(any("divergence" in p for p in problems), problems)

#: 跑测器子进程的账本语境自述（本件不碰账本：ledger=none）。
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'none'}


if __name__ == "__main__":
    unittest.main()

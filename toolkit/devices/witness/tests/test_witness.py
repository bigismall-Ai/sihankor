"""组件构成见证（witness）自测：真跑求值器（有限赋值）与取值键，正负各证。

导入面：卡上 acceptance_cmd 只给本设备 src，故本件按 cwd（从仓根跑）把 py 喂进
导入面，经 boot／desk_wake 唤醒后由 boot.import_surface_dirs 取装配好的导入面；
不写仓内位置字面。夹具赋值与解释表全在内存给，不读真夹具、不写盘。
"""
from __future__ import annotations

import pathlib
import sys
import unittest
from fractions import Fraction

_ROOT = pathlib.Path.cwd()
sys.path.insert(0, str(_ROOT.joinpath("py")))

import boot
import desk_wake

if not desk_wake.is_awake():
    desk_wake.wake(project_dir=boot.repo_root(), paths=boot.paths(boot.repo_root()))
sys.path[:0] = boot.import_surface_dirs(_ROOT)

import witness


def _case(assign=None, fn=None, domains=None):
    return {"assign": dict(assign or {}), "fn": list(fn or []), "domains": dict(domains or {})}


def _row(name, args, value):
    return {"name": name, "args": args, "value": value}


class EvalTest(unittest.TestCase):
    def test_arithmetic_precedence_true_and_false(self):
        self.assertTrue(witness.eval_formula("1 + 2 * 3 = 7", _case()))
        self.assertFalse(witness.eval_formula("1 + 2 * 3 = 9", _case()))

    def test_decimal_is_exact_not_float(self):
        self.assertTrue(witness.eval_formula("0.1 + 0.2 = 0.3", _case()))
        self.assertTrue(witness.eval_formula("0.5 = 1/2", _case()))

    def test_division_by_zero_is_an_error(self):
        with self.assertRaises(witness.EvalError):
            witness.eval_formula("1 / 0 = 1", _case())

    def test_literal_over_rational_bound_is_an_error(self):
        with self.assertRaises(witness.EvalError):
            witness.eval_formula("1099511627777 + 1 = 1", _case())

    def test_forall_over_finite_domain(self):
        case = _case(assign={"D": ["a", "b"]},
                     fn=[_row("P", ["a"], True), _row("P", ["b"], True)])
        self.assertTrue(witness.eval_formula("∀ x ∈ D . P(x)", case))
        case["fn"] = [_row("P", ["a"], True), _row("P", ["b"], False)]
        self.assertFalse(witness.eval_formula("∀ x ∈ D . P(x)", case))

    def test_quantifier_without_domain_is_an_error(self):
        with self.assertRaises(witness.EvalError) as ctx:
            witness.eval_formula("∀ x . P(x)", _case())
        self.assertIn("量词域", str(ctx.exception))

    def test_missing_interpretation_entry_is_an_error(self):
        with self.assertRaises(witness.EvalError) as ctx:
            witness.eval_formula("gate(x)", _case(assign={"x": "x1"}))
        self.assertIn("解释表缺项", str(ctx.exception))

    def test_unassigned_free_variable_is_an_error(self):
        with self.assertRaises(witness.EvalError):
            witness.eval_formula("x = x", _case())

    def test_sigma_sums_rational_strings_exactly(self):
        case = _case(assign={"D": ["a", "b"]}, fn=[_row("P", ["a"], "1/2"), _row("P", ["b"], "1/4")])
        self.assertTrue(witness.eval_formula("(Σ x ∈ D . P(x)) = 3/4", case))

    def test_sigma_over_empty_domain_is_zero(self):
        self.assertTrue(witness.eval_formula("(Σ x ∈ D . P(x)) = 0", _case(assign={"D": []})))


class ValueKeyTest(unittest.TestCase):
    def test_booleans_and_rationals_have_type_distinct_keys(self):
        self.assertEqual(witness.key(True), "true")
        self.assertEqual(witness.key(False), "false")
        self.assertEqual(witness.key(Fraction(1, 2)), "1/2")
        self.assertEqual(witness.key(Fraction(4, 1)), "4")

    def test_sequences_keep_order_and_structure(self):
        self.assertEqual(witness.key(["a", "b"]), "[a, b]")
        self.assertNotEqual(witness.key(["a", "b"]), witness.key(["b", "a"]))

    def test_as_rat_rejects_boolean_and_zero_denominator(self):
        with self.assertRaises(witness.EvalError):
            witness.as_rat(True, "夹具")
        with self.assertRaises(witness.EvalError):
            witness.as_rat("1/0", "夹具")

    def test_as_coll_rejects_scalars(self):
        with self.assertRaises(witness.EvalError):
            witness.as_coll("a", "夹具")

    def test_as_bool_rejects_non_boolean(self):
        with self.assertRaises(witness.EvalError):
            witness.as_bool(1, "夹具")

#: 跑测器子进程的账本语境自述（本件不碰账本：ledger=none）。
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'none'}


if __name__ == "__main__":
    unittest.main()

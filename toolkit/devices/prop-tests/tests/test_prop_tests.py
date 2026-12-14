"""公理性质测试（prop_tests）自测：真跑换名器、绑定变量收集与抽样单射。

导入面：卡上 acceptance_cmd 只给本设备 src，故本件按 cwd（从仓根跑）把 py 喂进
导入面，经 boot／desk_wake 唤醒后由 boot.import_surface_dirs 取装配好的导入面；
不写仓内位置字面。样本式与输入全在内存给，不读真语料、不跑全册批。
"""
from __future__ import annotations

import pathlib
import sys
import unittest

_ROOT = pathlib.Path.cwd()
sys.path.insert(0, str(_ROOT.joinpath("py")))

import boot
import desk_wake

if not desk_wake.is_awake():
    desk_wake.wake(project_dir=boot.repo_root(), paths=boot.paths(boot.repo_root()))
sys.path[:0] = boot.import_surface_dirs(_ROOT)

import prop_tests


def _idents(toks):
    return [text for kind, text in toks if kind == "ident"]


class AlphaRenameTest(unittest.TestCase):
    def test_bound_variable_is_renamed_and_canonical_form_is_preserved(self):
        expr = "∀ u ∈ D . P(u)"
        toks = list(prop_tests.TOKENIZE(expr))
        renamed = " ".join(text for _kind, text in prop_tests.alpha_rename(toks, {"u": "w"}))
        self.assertNotIn("u", _idents(list(prop_tests.TOKENIZE(renamed))))
        self.assertEqual(prop_tests.CANONICAL(renamed), prop_tests.CANONICAL(expr))

    def test_free_variable_is_not_renamed(self):
        expr = "plan(c) ∧ param(c)"
        toks = list(prop_tests.TOKENIZE(expr))
        ids = _idents(prop_tests.alpha_rename(toks, {"c": "z"}))
        self.assertIn("c", ids)
        self.assertNotIn("z", ids)

    def test_renaming_is_vacuous_with_empty_mapping(self):
        toks = list(prop_tests.TOKENIZE("∀ u ∈ D . P(u)"))
        self.assertEqual(toks, prop_tests.alpha_rename(toks, {}))


class BoundNamesTest(unittest.TestCase):
    def test_quantifier_binding_is_collected(self):
        ast = prop_tests.PARSER(prop_tests.TOKENIZE("∀ x ∈ D . P(x)")).parse()
        self.assertEqual(prop_tests.bound_names(ast), {"x"})

    def test_formula_without_quantifier_has_no_bound_names(self):
        ast = prop_tests.PARSER(prop_tests.TOKENIZE("a = a")).parse()
        self.assertEqual(prop_tests.bound_names(ast), set())


class SampleInjectiveTest(unittest.TestCase):
    def test_lowercase_collides_on_mixed_case_inputs(self):
        self.assertFalse(prop_tests.sample_injective(str.lower, ["AbC", "abc"]))

    def test_identity_is_injective_on_distinct_inputs(self):
        self.assertTrue(prop_tests.sample_injective(lambda s: s, ["a", "b", "c"]))


class GlossProjectionTest(unittest.TestCase):
    def test_projected_pair_ignores_gloss(self):
        self.assertEqual(prop_tests.ideal_hash(prop_tests.pair_projected("P", "人话")),
                         prop_tests.ideal_hash("P"))

    def test_tuple_reading_separates_gloss_under_ideal_hash(self):
        self.assertNotEqual(prop_tests.ideal_hash(prop_tests.pair_tuple("P", "人话")),
                            prop_tests.ideal_hash("P"))


class FamilyAndCompositionTest(unittest.TestCase):
    def test_family_of_prefix_hits(self):
        self.assertEqual(prop_tests.family_of("AX-ALPHA·F-1（书）"), "AX-ALPHA")
        self.assertEqual(prop_tests.family_of("AX-LEX·正样本"), "AX-LEX")

    def test_family_of_unknown_prefix_falls_back_to_rep(self):
        self.assertEqual(prop_tests.family_of("AX-REP·左逆"), "AX-REP")
        self.assertEqual(prop_tests.family_of("别的名字"), "AX-REP")

    def test_after_applies_right_then_left(self):
        double_then_inc = prop_tests.after(lambda n: n + 1, lambda n: n * 2)
        self.assertEqual(double_then_inc(5), 11)

class HelpUsageTest(unittest.TestCase):
    """--help／-h（唯一一个参数）：只回用法文本，不跑任何测试、不写任何文件。"""

    def test_help_prints_usage_and_skips_tests(self):
        import contextlib
        import io
        from unittest import mock

        def _boom(*_a, **_k):
            raise AssertionError('问用法时起了业务动作')

        for flag in ("--help", "-h"):
            buf = io.StringIO()
            with mock.patch.object(prop_tests, "run_ax_alpha", _boom), \
                    mock.patch.object(prop_tests, "run_ax_rep", _boom), \
                    mock.patch.object(prop_tests, "run_ax_gloss", _boom), \
                    mock.patch.object(prop_tests, "run_ax_lex", _boom), \
                    contextlib.redirect_stdout(buf):
                rc = prop_tests.main([flag])
            self.assertEqual(rc, 2, flag)
            self.assertIn("用法", buf.getvalue(), flag)


#: 跑测器子进程的账本语境自述（本件不碰账本：ledger=none）。
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'none'}


if __name__ == "__main__":
    unittest.main()

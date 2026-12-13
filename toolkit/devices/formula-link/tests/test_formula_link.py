"""formula-link 自测：渲染绑定拆解与覆盖一态查（纯函数面，不跑 Lean）。

跑法（以设备卡 acceptance_cmd 为准，cwd＝仓根）：
    python3 -m unittest discover -s toolkit/devices/formula-link/tests
"""
from __future__ import annotations

import _wake_stub

_wake_stub.ensure()

import unittest  # noqa: E402

import formula_link as fl  # noqa: E402


class BinderParseTest(unittest.TestCase):
    """渲染绑定：括号组按深度切、名字与类型分栏；形不合即红。"""

    def test_two_groups(self):
        self.assertEqual(fl._parse_binders('(i j : SId) (r : SId)'),
                         [{'names': ['i', 'j'], 'ty': 'SId'},
                          {'names': ['r'], 'ty': 'SId'}])

    def test_nested_type_kept_whole(self):
        self.assertEqual(fl._parse_binders('(f : List (List Nat))'),
                         [{'names': ['f'], 'ty': 'List (List Nat)'}])

    def test_empty_text_gives_empty_list(self):
        self.assertEqual(fl._parse_binders('   '), [])

    def test_missing_colon_rejected(self):
        with self.assertRaises(fl.LinkError):
            fl._parse_binders('(i j SId)')

    def test_unbalanced_parenthesis_rejected(self):
        with self.assertRaises(fl.LinkError):
            fl._parse_binders('(i : SId')

    def test_missing_type_rejected(self):
        with self.assertRaises(fl.LinkError):
            fl._parse_binders('(i : )')

    def test_binder_text_roundtrip(self):
        groups = [{'names': ['i', 'j'], 'ty': 'SId'}, {'names': ['r'], 'ty': 'SId'}]
        self.assertEqual(fl.binder_text(groups), '(i j : SId) (r : SId)')
        self.assertEqual(fl.binder_text([]), '')


class CoverageOneStateTest(unittest.TestCase):
    """一条公式只许两态之一：挂了链接件证书，或在未证登记里。"""

    FACTS = {'B1': ['F1', 'F2']}

    def test_all_covered_passes(self):
        self.assertEqual(fl.coverage_problems({'F1'}, {'F2'}, self.FACTS, ['B1']), [])

    def test_third_state_is_red(self):
        problems = fl.coverage_problems({'F1'}, set(), self.FACTS, ['B1'])
        self.assertTrue(any('F2' in p and '第三态' in p for p in problems), problems)

    def test_both_states_is_red(self):
        problems = fl.coverage_problems({'F1'}, {'F1'}, self.FACTS, ['B1'])
        self.assertTrue(any('一态不许两写' in p for p in problems), problems)

    def test_unknown_book_is_red(self):
        problems = fl.coverage_problems(set(), set(), self.FACTS, ['B9'])
        self.assertTrue(any('不在册' in p for p in problems), problems)

    def test_selftest_catches_missing_link(self):
        self.assertEqual(fl.coverage_selftest(['B1'], set(), self.FACTS, {'F1'}), [])

    def test_selftest_needs_a_linked_fact(self):
        problems = fl.coverage_selftest(['B1'], set(), {'B1': []}, set())
        self.assertTrue(any('无法构造' in p for p in problems), problems)


if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'none'}

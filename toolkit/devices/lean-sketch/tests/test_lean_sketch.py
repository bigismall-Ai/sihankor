"""lean-sketch 自测：Lean 命名、符号类型、种类类型串解析与渲染（纯 Python 面）。

跑法（以设备卡 acceptance_cmd 为准，cwd＝仓根）：
    python3 -m unittest discover -s toolkit/devices/lean-sketch/tests

不跑 Lean：只钉译法前的类型面与命名纪律（真机 Lean 由门在 CI 跑）。
"""
from __future__ import annotations

import _wake_stub

_wake_stub.ensure()

import unittest  # noqa: E402

import lean_sketch as ls  # noqa: E402


def _row(name, lean, params, ordered=False, numeric=False):
    return {'name': name, 'cn': name, 'meaning': name, 'lean': lean,
            'params': params, 'ordered': ordered, 'numeric': numeric}


def _sorts():
    return ls.SortTable({'ref': _row('ref', 'Ref', 0),
                         'set': _row('set', 'Set {0}', 1)},
                        {'id': 't', 'ruling': 't'},
                        [('ref', 'set')])


class NamingTest(unittest.TestCase):
    """Lean 名：fact_id 连字符换下划线；先占名改名；普通名不动。"""

    def test_axiom_name_replaces_hyphen(self):
        self.assertEqual(ls.axiom_name('ONT-01'), 'F_ONT_01')
        self.assertEqual(ls.axiom_name('A.B-2'), 'F_A_B_2')
        self.assertEqual(ls.axiom_name('X_1'), 'F_X_1')

    def test_reserved_names_are_renamed(self):
        self.assertEqual(ls.lean_ident('match'), 'u_match')
        self.assertEqual(ls.lean_ident('id'), 'id_unit')
        self.assertEqual(ls.lean_ident('Acc'), 'u_Acc')

    def test_plain_name_untouched(self):
        self.assertEqual(ls.lean_ident('order'), 'order')


class SymbolTypeTest(unittest.TestCase):
    """符号 kind／arity → Lean 类型：谓词出 Prop，函数出 U。"""

    def test_binary_predicate(self):
        self.assertEqual(ls.symbol_type({'kind': 'predicate', 'arity': 2}),
                         'U → U → Prop')

    def test_nullary_predicate(self):
        self.assertEqual(ls.symbol_type({'kind': 'predicate', 'arity': 0}), 'Prop')

    def test_unary_function(self):
        self.assertEqual(ls.symbol_type({'kind': 'function', 'arity': 1}), 'U → U')


class TypeParseTest(unittest.TestCase):
    """类型串解析：种类按登记元数吃参数；未登记／星号／缺参即红。"""

    def test_arrow_chain(self):
        parsed = ls.parse_type_list('ref -> set ref', _sorts())
        self.assertEqual(parsed, [ls.Ty('ref'),
                                  ls.Ty('set', (ls.Ty('ref'),))])

    def test_unknown_sort_rejected(self):
        with self.assertRaises(ls.SortError):
            ls.parse_type_list('ref -> nope', _sorts())

    def test_star_syntax_rejected(self):
        with self.assertRaises(ls.SortError):
            ls.parse_type_list('set *', _sorts())

    def test_missing_argument_rejected(self):
        with self.assertRaises(ls.SortError):
            ls.parse_type_list('ref -> set', _sorts())


class SortRenderTest(unittest.TestCase):
    """种类项渲染与占位符检查。"""

    def test_render_parameterized_sort(self):
        self.assertEqual(_sorts().lean(ls.Ty('set', (ls.Ty('ref'),))), 'Set Ref')

    def test_unbound_type_variable_rejected(self):
        with self.assertRaises(ls.SortError):
            _sorts().lean(ls.TyVar(-1))

    def test_wrong_arity_rejected(self):
        with self.assertRaises(ls.SortError):
            _sorts().lean(ls.Ty('set', ()))

    def test_template_placeholders_must_match_params(self):
        ls._check_lean_template('set', 'Set {0}', 1)
        with self.assertRaises(ls.SortError):
            ls._check_lean_template('ref', 'Ref {0}', 0)
        with self.assertRaises(ls.SortError):
            ls._check_lean_template('pair', 'Pair {0}', 2)

    def test_coercion_is_one_way(self):
        sorts = _sorts()
        self.assertTrue(sorts.coerces('ref', 'set'))
        self.assertFalse(sorts.coerces('set', 'ref'))


if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'none'}

"""intent-chain 自测：算术面四式（predict／normalizer／update／jump）与定点量化。

跑法（以设备卡 acceptance_cmd 为准，cwd＝仓根）：
    python3 -m unittest discover -s toolkit/devices/intent-chain/tests

全程 Fraction、零浮点：夹具用可手算的整分表。
"""
from __future__ import annotations

import _wake_stub

_wake_stub.ensure()

import unittest  # noqa: E402
from fractions import Fraction  # noqa: E402

import intent_chain as ic  # noqa: E402

HALF = Fraction(1, 2)


class ArithHelpersTest(unittest.TestCase):
    """字符估算与有理数包装：不进浮点。"""

    def test_est_tokens_rounds_up_by_four(self):
        self.assertEqual(ic.est_tokens(''), 0)
        self.assertEqual(ic.est_tokens('abcd'), 1)
        self.assertEqual(ic.est_tokens('abcde'), 2)

    def test_F_keeps_fraction_and_wraps_int(self):
        self.assertEqual(ic.F(HALF), HALF)
        self.assertEqual(ic.F(2), Fraction(2))

    def test_quant_is_deterministic_fraction_on_grid(self):
        once = ic.quant(Fraction(1, 3), 10)
        self.assertIsInstance(once, Fraction)
        self.assertEqual(once, ic.quant(Fraction(1, 3), 10))
        self.assertEqual(once.denominator, 10)
        self.assertIsInstance(ic.quant(Fraction(0), 5), Fraction)

    def test_quant_rejects_non_positive_denominator(self):
        with self.assertRaises(ic.ChainError):
            ic.quant(HALF, 0)


class ChainStepsTest(unittest.TestCase):
    """四式的定义逐式核：可手算的小表。"""

    INTENTS = ('a',)
    STATES = ('s1', 's2')
    CELLS = (('a', 's1'), ('a', 's2'))

    def setUp(self):
        self.post = {('a', 's1'): HALF, ('a', 's2'): HALF}

    def test_predict_sums_over_next_states(self):
        pred = ic.predict(self.post, lambda s, s2, i: HALF, self.CELLS,
                          self.INTENTS, self.STATES)
        self.assertEqual(pred, {('a', 's1'): HALF, ('a', 's2'): HALF})

    def test_normalizer_sums_emit_times_pred(self):
        pred = {('a', 's1'): Fraction(1, 4), ('a', 's2'): Fraction(1, 4)}
        z = ic.normalizer(pred, lambda i, s: Fraction(1), self.CELLS)
        self.assertEqual(z, HALF)

    def test_update_divides_by_normalizer(self):
        pred = {('a', 's1'): Fraction(1, 4), ('a', 's2'): Fraction(1, 4)}
        upd = ic.update(pred, lambda i, s: Fraction(1), HALF, self.CELLS)
        self.assertEqual(upd, {('a', 's1'): HALF, ('a', 's2'): HALF})

    def test_update_with_zero_normalizer_is_red(self):
        pred = {('a', 's1'): HALF, ('a', 's2'): HALF}
        with self.assertRaises(ic.ChainError):
            ic.update(pred, lambda i, s: Fraction(0), Fraction(0), self.CELLS)

    def test_jump_moves_mass_through_kernel(self):
        upd = {('a', 's1'): HALF, ('a', 's2'): HALF}
        post = ic.jump(upd, lambda s2, i: 's1', self.CELLS, self.INTENTS)
        self.assertEqual(post[('a', 's1')], Fraction(1))
        self.assertEqual(post[('a', 's2')], Fraction(0))


class HelpUsageTest(unittest.TestCase):
    """--help／-h（唯一一个参数）：只回用法文本，不起任务、不写任何文件。"""

    def test_help_prints_usage_and_skips_task(self):
        import contextlib
        import io
        from unittest import mock

        def _boom(*_a, **_k):
            raise AssertionError('问用法时起了业务动作')

        for flag in ('--help', '-h'):
            buf = io.StringIO()
            with mock.patch.object(ic, 'run_task', _boom), \
                    mock.patch.object(ic, 'selftest', _boom), \
                    contextlib.redirect_stderr(buf):
                rc = ic.main([flag])
            self.assertEqual(rc, 2, flag)
            self.assertIn('用法：', buf.getvalue(), flag)


if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'none'}

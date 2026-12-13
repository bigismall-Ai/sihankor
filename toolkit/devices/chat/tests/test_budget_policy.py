"""chat（budget_policy）自测：预算册装载即验、代理／场景回读、指针解析。

跑法（以设备卡 acceptance_cmd 为准，cwd＝仓根）：
    python3 -m unittest discover -s toolkit/devices/chat/tests

夹具册落 tempfile：不读真预算册、不写任何状态。
"""
from __future__ import annotations

import _wake_stub

_wake_stub.ensure()

import tempfile  # noqa: E402
import unittest  # noqa: E402
from pathlib import Path  # noqa: E402

import budget_policy as bp  # noqa: E402

POLICY = '''[meta]
ruling_date = "2026-01-01"
ruling_quotes = ["预算可以改成 0"]
calibration = "uncalibrated"
zero_semantics = "0 即不设"

[[agent]]
name = "alpha"

[agent.budget]
calls = 10
tokens = 1000
context_tokens = 200

[scene.chat.session.budget]
calls = 4
tokens = 40

[scene.bench.writer.budget]
calls = 2
tokens = 20
'''


class BudgetShapeTest(unittest.TestCase):
    """预算表校验：整数且 ≥0；context_tokens 须正；缺键即拒。"""

    def test_non_negative_int_accepted(self):
        self.assertEqual(bp._budget({'calls': 0, 'tokens': 5}, 't', require_context=False),
                         {'calls': 0, 'tokens': 5})

    def test_bool_is_not_int(self):
        with self.assertRaises(bp.BudgetPolicyError):
            bp._budget({'calls': True, 'tokens': 5}, 't', require_context=False)

    def test_negative_rejected(self):
        with self.assertRaises(bp.BudgetPolicyError):
            bp._budget({'calls': -1, 'tokens': 5}, 't', require_context=False)

    def test_missing_key_rejected(self):
        with self.assertRaises(bp.BudgetPolicyError):
            bp._budget({'calls': 1}, 't', require_context=False)

    def test_context_tokens_required_for_agent(self):
        with self.assertRaises(bp.BudgetPolicyError):
            bp._budget({'calls': 1, 'tokens': 2}, 't', require_context=True)

    def test_context_tokens_must_be_positive(self):
        with self.assertRaises(bp.BudgetPolicyError):
            bp._budget({'calls': 1, 'tokens': 2, 'context_tokens': 0}, 't',
                       require_context=True)


class PolicyReadTest(unittest.TestCase):
    """整册装载与回读：代理段、场景段、指针三条路径都真读。"""

    def setUp(self):
        self.td = tempfile.mkdtemp()
        self.path = Path(self.td) / 'budget.toml'
        self.path.write_text(POLICY, encoding='utf-8')
        bp.reset_cache()

    def tearDown(self):
        bp.reset_cache()

    def test_agent_budget_read(self):
        self.assertEqual(bp.agent_budget('alpha', self.path),
                         {'calls': 10, 'tokens': 1000, 'context_tokens': 200})

    def test_unknown_agent_names_the_gap(self):
        with self.assertRaises(bp.BudgetPolicyError) as ctx:
            bp.agent_budget('beta', self.path)
        self.assertIn('beta', str(ctx.exception))

    def test_scene_budget_read(self):
        self.assertEqual(bp.chat_session_budget(self.path), {'calls': 4, 'tokens': 40})
        self.assertEqual(bp.bench_writer_budget(self.path), {'calls': 2, 'tokens': 20})

    def test_missing_scene_group_rejected(self):
        with self.assertRaises(bp.BudgetPolicyError):
            bp.scene_budget('nope', 'x', self.path)

    def test_pointer_both_forms(self):
        self.assertEqual(bp.resolve_budget_pointer('budget-policy:agent.alpha', self.path),
                         {'calls': 10, 'tokens': 1000, 'context_tokens': 200})
        self.assertEqual(bp.resolve_budget_pointer('budget-policy:scene.chat.session', self.path),
                         {'calls': 4, 'tokens': 40})

    def test_bad_pointer_rejected(self):
        for bad in ('', 'agent.alpha', 'budget-policy:agent', 'budget-policy:scene.chat'):
            with self.subTest(pointer=bad), self.assertRaises(bp.BudgetPolicyError):
                bp.resolve_budget_pointer(bad, self.path)

    def test_malformed_policy_rejected(self):
        broken = Path(self.td) / 'broken.toml'
        broken.write_text('[meta]\nruling_date = "2026-01-01"\n', encoding='utf-8')
        with self.assertRaises(bp.BudgetPolicyError):
            bp.load_budget_policy(broken)


if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'none'}

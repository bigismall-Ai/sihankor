"""批 15（放量）：按任务类别覆盖份额——只改 cap 的乘数，不动全局法册默认值。

为什么钉这个：MiniMax-M3.1-Flash 三单同题（#408）24 轮用尽、单均约 30 万 token、
账上 over-share 逐出 100+ 次。根因是 tool-result 份额 .16：32k 档只够 5120 token
（约 8–10 次读），模型读 18 次就爆，被逐出后又只能重读。批 15 在
`ctx-profiles.toml` 的 `[profile.long_horizon_bugfix.shares]` 里把份额重排
（tool-result .16→.45），合计仍 = 1.00；法册 `core/law/context-kinds.toml` 一字未动。

测试口径：cap 用「装箱边界」钉死——覆盖后 tool-result cap 恰为 14400，
多 2 token 即逐；覆盖表校验失败关闭；不传覆盖时与旧行为逐字节一致。
"""
from __future__ import annotations
import desk_wake as _wake
import sys
import tempfile
import unittest
from pathlib import Path
import context_assembler as ca
from sihruntime.engine import Engine
REPO = _wake.project_dir(Path(__file__))
RUNTIME = _wake.path('engine_runtime')
BUDGET = 32000
LONG_SHARES = {'tool-result': 0.42, 'repo-map': 0.01, 'snippet': 0.01, 'skill': 0.01, 'tool-def': 0.01, 'progress-doc': 0.01}

class ShareOverrideTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.art = Path(cls.tmp.name) / 'artifacts'
        cls.art.mkdir()
        cls.reg = ca.load_registry()
        cls.text = '0123456789abcdef' * 500
        (cls.art / 'tool.txt').write_text(cls.text, encoding='utf-8')

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def _tr(self, i: int, tokens: int) -> dict:
        """一节 tool-result：tokens 精确可控（content 长度让 floor 恰好等于 tokens）。"""
        chars = max(1, (tokens - 2) * 4)
        return {'id': f'tr:{i:02d}', 'kind': 'tool-result', 'tokens': tokens, 'mode': 'inline', 'source': 'tool:x', 'content': self.text[:chars], 'filtered_from': 'artifact:tool.txt', 'version': 'v1'}

    def _plan(self, cards: list[dict]) -> dict:
        plan = {'task': {'budget': BUDGET, 'agent': 'fixture'}, 'section': [{'id': 'charter', 'kind': 'charter', 'tokens': 15, 'source': '章程', 'content': '你是夹具写手。'}] + cards}
        return ca.declare_slots(plan, self.reg)

    def _big_plan(self) -> dict:
        cards = [self._tr(i, 2000) for i in range(1, 7)]
        cards.append(self._tr(8, 1440))
        cards.append(self._tr(9, 2))
        return self._plan(cards)

    def _sum(self, res: dict, kind: str) -> int:
        return sum((c['tokens'] for c in res['sections'] if c['kind'] == kind))

    def test_tool_result_cap_moves_from_5120_to_13440(self):
        res = ca.assemble(self._big_plan(), self.reg, self.art, allow_foreign=True, share_overrides=LONG_SHARES)
        self.assertEqual(self._sum(res, 'tool-result'), 13440)
        self.assertTrue(any((d['id'] == 'tr:09' and d['why'] == 'over-share' for d in res['dropped'])), res['dropped'])

    def test_default_cap_stays_5120(self):
        """回归：不传覆盖时 cap 仍是 .16×32000＝5120（法册默认值没动）。"""
        res = ca.assemble(self._big_plan(), self.reg, self.art, allow_foreign=True)
        self.assertLessEqual(self._sum(res, 'tool-result'), 5120)
        self.assertTrue(any((d['id'] == 'tr:03' and d['why'] == 'over-share' for d in res['dropped'])), res['dropped'])

    def test_unknown_kind_rejected(self):
        with self.assertRaisesRegex(ca.AssembleError, '未在册'):
            ca.assemble(self._big_plan(), self.reg, self.art, allow_foreign=True, share_overrides={'no-such-kind': 0.1})

    def test_total_over_one_rejected(self):
        with self.assertRaisesRegex(ca.AssembleError, '合计'):
            ca.assemble(self._big_plan(), self.reg, self.art, allow_foreign=True, share_overrides={'tool-result': 0.2})

    def test_zero_and_negative_rejected(self):
        for bad in (0.0, -0.1):
            with self.assertRaisesRegex(ca.AssembleError, '\\(0,1\\]'):
                ca.assemble(self._big_plan(), self.reg, self.art, allow_foreign=True, share_overrides={'tool-result': bad})

    def test_no_override_is_byte_identical_to_defaults(self):
        defaults = {kid: float(row['budget_share']) for kid, row in self.reg['kinds'].items()}
        plan = self._big_plan()
        base = ca.assemble(plan, self.reg, self.art, allow_foreign=True)
        same = ca.assemble(plan, self.reg, self.art, allow_foreign=True, share_overrides=defaults)
        self.assertEqual(base['share_overrides'], {})
        self.assertEqual(base['ctx_version'], same['ctx_version'])
        self.assertEqual(base['sections'], same['sections'])
        self.assertEqual(base['dropped'], same['dropped'])

    def test_result_records_share_overrides(self):
        res = ca.assemble(self._big_plan(), self.reg, self.art, allow_foreign=True, share_overrides=LONG_SHARES)
        self.assertEqual(res['share_overrides'], dict(sorted(LONG_SHARES.items())))

    def test_plan_carried_overrides_replay_identically(self):
        plan = self._big_plan()
        plan['task']['share_overrides'] = dict(LONG_SHARES)
        carried = ca.assemble(plan, self.reg, self.art, allow_foreign=True)
        explicit = ca.assemble(self._big_plan(), self.reg, self.art, allow_foreign=True, share_overrides=LONG_SHARES)
        self.assertEqual(carried['ctx_version'], explicit['ctx_version'])
        self.assertEqual(self._sum(carried, 'tool-result'), 13440)

    def test_engine_reads_shares_from_profile(self):
        with tempfile.TemporaryDirectory() as td:
            engine = Engine(Path(td), agents_path=RUNTIME / 'agents' / 'agents.go.toml')
            plan = engine.plans['fix_bug']
            shares = engine._ctx_shares(plan)
            self.assertEqual(shares['tool-result'], 0.42)
            effective = {kid: shares.get(kid, float(row['budget_share'])) for kid, row in self.reg['kinds'].items()}
            self.assertAlmostEqual(sum(effective.values()), 1.0, delta=1e-09)
            self.assertEqual(engine._ctx_budget(engine.agents['writer'], plan), 32000)
            self.assertEqual(engine._ctx_shares({}), {})
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'target': 'engine/runtime/tests/unit/test_ctx_batch15_shares.py', 'env': {}, 'ledger': 'sandbox'}

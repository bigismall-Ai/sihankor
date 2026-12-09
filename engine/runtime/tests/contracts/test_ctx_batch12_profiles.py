"""批 12：上下文窗口按任务类别（计划上的 profile）取，不写死在手牌上。

为什么钉这个：32k 是「长程修 bug 类」的实测值（F11/F12：16k 1/3、32k 6/6、64k 2/3），
不是通用最优。写在 `agents.go.toml` 上会让它冒充通用默认；预算要跟**任务类别**走，
手牌只留兜底值。
"""
import desk_wake as _wake
import tempfile
import unittest
from pathlib import Path
from sihruntime.engine import Engine
REPO = _wake.project_dir(Path(__file__))
RUNTIME = _wake.path('engine_runtime')

class CtxProfileTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.engine = Engine(Path(cls.tmp.name), agents_path=RUNTIME / 'agents' / 'agents.go.toml')

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_long_horizon_profile_wins(self):
        writer = self.engine.agents['writer']
        self.assertEqual(writer['budget']['context_tokens'], 8000)
        for plan in ('fix_bug', 'fix_bug_self', 'fix_bug_pre'):
            self.assertEqual(self.engine._ctx_budget(writer, self.engine.plans[plan]), 32000, plan)

    def test_missing_or_unknown_profile_falls_back(self):
        writer = self.engine.agents['writer']
        self.assertEqual(self.engine._ctx_budget(writer, {'profile': ''}), 8000)
        self.assertEqual(self.engine._ctx_budget(writer, {'profile': 'nope'}), 8000)
        self.assertEqual(self.engine._ctx_budget(writer, {}), 8000)

    def test_profile_file_carries_basis(self):
        """每档都要写依据；没依据的档不许冒充有据。"""
        prof = self.engine.ctx_profiles['long_horizon_bugfix']
        self.assertEqual(prof['context_tokens'], 32000)
        self.assertIn('32k', prof['basis'])
        self.assertIn('untested', self.engine.ctx_profiles['default']['basis'])
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'target': 'engine/runtime/tests/contracts/test_ctx_batch12_profiles.py', 'env': {}, 'ledger': 'sandbox'}

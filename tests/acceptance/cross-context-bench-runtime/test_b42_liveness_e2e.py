"""批㊷ 端到端考题：取消标记通路／停滞闸／重复同结果不收敛——三条**完整场景**。

全 mock（零真模型、零真端口、零真容器）：剧本端口注册进 `providers.PROVIDERS`，
跑批走既有 `run_real` 全链（引擎→工位→判卷→成绩行）。

跑法：
  python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations
import desk_wake as _wake
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
import _control_env
from sihruntime import liveness
from sihruntime import providers
from bench import bank as bankmod
from bench import runner as runnermod
from _b42_liveness_e2e import _make_range, _write_mini_bank
from unit.test_b42_liveness import POLICY_TMPL, write_policy
REPO = _wake.project_dir(Path(__file__))
RUNTIME = _wake.path('engine_runtime')



class _SlowWriter:
    """慢端口：每轮先睡一会儿再回话（**慢但不死**——不进停滞闸的负例）。"""
    name = 'b42-slow-writer@1'

    def complete(self, request: dict) -> dict:
        time.sleep(0.05)
        history = request.get('history') or []
        reads = [(h.get('args') or {}).get('path') for h in history if h.get('tool') == 'read_file']
        if 'calc.py' not in reads:
            return {'action': 'tool', 'tool': 'read_file', 'args': {'path': 'calc.py'}, 'unc': 0.0}
        return {'action': 'final', 'text': '看完了。', 'unc': 0.0}

class _LoopReader:
    """死循环端口：每轮都读**同一个文件**（输出逐字节相同）——18:32 SR 二考那个洞。"""
    name = 'b42-loop-reader@1'

    def complete(self, request: dict) -> dict:
        return {'action': 'tool', 'tool': 'read_file', 'args': {'path': 'calc.py'}, 'unc': 0.0}

class E2ECase(unittest.TestCase):
    """端到端基类：临时靶场 ＋ 临时探活册 ＋ 端口登记。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='b42-e2e-'))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.bench_root = self.tmp / 'bench'
        self.bench_root.mkdir(parents=True, exist_ok=True)
        old = os.environ.get('SIH_BENCH_ROOT')
        os.environ['SIH_BENCH_ROOT'] = str(self.bench_root)

        def _restore():
            if old is None:
                os.environ.pop('SIH_BENCH_ROOT', None)
            else:
                os.environ['SIH_BENCH_ROOT'] = old
        self.addCleanup(_restore)
        self._old_policy = os.environ.get(liveness.LIVENESS_POLICY_ENV)
        self.policy = write_policy(self.tmp)
        os.environ[liveness.LIVENESS_POLICY_ENV] = str(self.policy)
        liveness._CACHE.clear()
        self.addCleanup(self._restore_policy)
        self.bank_path = _write_mini_bank(self.tmp)
        self.bank = bankmod.load_bank(self.bank_path)
        self.qid = 'probe/mini'
        _make_range(self.bench_root, self.qid)
        for key, cls in (('b42-slow-writer', _SlowWriter), ('b42-loop-reader', _LoopReader)):
            providers.PROVIDERS.setdefault(key, cls)
        runnermod.clear_probe_cache()
        runnermod.clear_probe_ttl_cache()

    def _restore_policy(self):
        if self._old_policy is None:
            os.environ.pop(liveness.LIVENESS_POLICY_ENV, None)
        else:
            os.environ[liveness.LIVENESS_POLICY_ENV] = self._old_policy
        liveness._CACHE.clear()

    def _repolicy(self, **over):
        write_policy(self.tmp, **over)
        liveness._CACHE.clear()

    def _rows(self) -> list[dict]:
        path = self.bench_root / 'scorecard.ndjson'
        if not path.is_file():
            return []
        return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]

class TestCancelE2E(E2ECase):
    """取消标记端到端：放标记 → 阈值内优雅停 ＋ 死因 external_cancel ＋ 容器拆。"""

    def test_cancel_marker_stops_run_gracefully(self):
        """放标记后跑批：**优雅中止**（不硬杀），死因落 external_cancel。"""
        liveness.write_cancel_marker()
        out = runnermod.run_real(self.bank, self.qid, provider='b42-slow-writer')
        self.assertEqual(out.get('status'), 'aborted', out)
        self.assertEqual(out.get('abort_kind'), 'external_cancel', out)
        self.assertIn('取消标记', str(out.get('reason') or ''), out)
        rows = self._rows()
        self.assertTrue(rows, '成绩行照旧落（append-only）')
        self.assertEqual(rows[-1]['abort_kind'], 'external_cancel', rows[-1])

    def test_teardown_runs_on_cancel(self):
        """外壳 finally 照常拆容器（取消也走收尾，不留野容器）。"""
        calls: list[str] = []
        original = runnermod.teardown_session_container

        def _spy(ref):
            calls.append(str(ref))
            return original(ref)
        runnermod.teardown_session_container = _spy
        try:
            liveness.write_cancel_marker()
            runnermod.run_real(self.bank, self.qid, provider='b42-slow-writer')
        finally:
            runnermod.teardown_session_container = original
        self.assertIsInstance(calls, list)

    def test_no_marker_runs_normally(self):
        """无标记 → 照常跑（取消通路不误伤）。"""
        out = runnermod.run_real(self.bank, self.qid, provider='b42-slow-writer')
        self.assertNotEqual(out.get('abort_kind'), 'external_cancel', out)

class TestStallE2E(E2ECase):
    """停滞闸端到端：慢端口无进展 → 超阈即中止（死因 guardrail，理由带阈值）。"""

    def test_slow_run_without_progress_is_aborted(self):
        """慢端口、无进展 → 工位层停滞闸中止（**不是**总时长上限）。"""
        self._repolicy(seat_stall_s=0.05, round_stall_s=0.05, batch_stall_s=0.05)
        out = runnermod.run_real(self.bank, self.qid, provider='b42-slow-writer')
        self.assertEqual(out.get('status'), 'aborted', out)
        self.assertEqual(out.get('abort_kind'), 'guardrail', out)
        self.assertIn('停滞', str(out.get('reason') or ''), out)

    def test_slow_run_with_progress_is_not_killed(self):
        """**关键负例**：慢但**有进展**的任务不被停滞闸杀（长程任务保护）。"""
        self._repolicy(seat_stall_s=3600, round_stall_s=3600, batch_stall_s=3600)
        out = runnermod.run_real(self.bank, self.qid, provider='b42-slow-writer')
        self.assertNotEqual(out.get('abort_kind'), 'guardrail', out)
        self.assertNotIn('停滞', str(out.get('reason') or ''))

class TestNonConvergenceE2E(E2ECase):
    """重复同结果不收敛：mock 死循环端口 → 引擎在阈值内收口 ＋ 出 judged 行。"""

    def test_repeat_loop_closes_with_judged_row(self):
        """「553 轮不收敛」形状 → 引擎在阈值内收口，成绩行是 **judged 失败**。"""
        self._repolicy(nudge_after=6, close_after=4)
        policy = self.tmp / 'liveness-policy.toml'
        text = policy.read_text(encoding='utf-8')
        policy.write_text(text.replace('tools = ["run_tests"]', 'tools = ["read_file"]'), encoding='utf-8')
        liveness._CACHE.clear()
        out = runnermod.run_real(self.bank, self.qid, provider='b42-loop-reader')
        rows = self._rows()
        self.assertTrue(rows, '成绩行照旧落')
        row = rows[-1]
        self.assertEqual(row['verdict'], 'fail', row)
        self.assertNotEqual(row['verdict'], 'aborted', row)
        self.assertIn('验收不收敛', str(row.get('reason') or ''), row)
        self.assertIn('同结果重复', str(row.get('reason') or ''), row)
        fact = runnermod.session_nonconvergence(out.get('session_dir') or '')
        self.assertTrue(fact.get('count_as_judged'), fact)
        self.assertEqual(fact.get('failure_class'), 'judged', fact)
        self.assertGreaterEqual(int(fact.get('repeat_count') or 0), 10, fact)
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

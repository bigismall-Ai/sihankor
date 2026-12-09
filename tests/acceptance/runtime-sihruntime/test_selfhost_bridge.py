"""自举二批（law/selfhost-bridge）——考题九组（轮尽自动交卷五题＋会话面四题）。

一句话目标：拆自举试点两处结构性拦路虎——①交付型步 AGT-07 轮尽时引擎机械把已
落盘改动交付给管线判（auto=true 落账、诚实判无重试、空卷照旧判死、模型已 present
不重复）；②会话安全验收面 gates --face session（跳 4 跑 20、明标、跳过清单住
core/law/gate-faces.toml 装载即验、缺省全量面逐字节不变）。shell 牢笼落正回归归
test_shell_jail.py（随批 cherry-pick 两笔）。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations
import desk_wake as _wake
import hashlib
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from sihruntime import workorder as womod
from sihruntime.engine import DEFAULT_TASKS, Engine
from sihruntime.providers import PROVIDERS
# 共用夹具（夹具仓＋意图事件账＋环境变量帮手＋几档夹具工）已搬进**唯一登记的夹具家**
# （R204：测试件不许 import 别的家的测试件；被多家共用的那部分住夹具家）。
from _selfhost_bridge import (AGENTS, PLAN, INTENT_OPENED, INTENT_TRANSITIONED,
                              DEFAULT_TASKS, _Env, _NeverDeliver, _git, _prov,
                              _register, _repo, _seed_intents, _tool, _wo)
REPO_ROOT = _wake.project_dir(Path(__file__))
RUNTIME = _wake.path('engine_runtime')
REPO = REPO_ROOT
PIPE_CMDS = ['cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests', 'env PYTHONPATH=src python3 py/gates.py']








def _judged(s) -> list[dict]:
    kind = womod.event_kinds(womod.load_policy())['judged']
    return [e['payload'] for e in s.ledger.events if e['type'] == kind]


class _BadCoder:
    """夹具工（考题②）：写坏既有测试，全程不交付——轮尽→自动交付→管线 fail。"""
    name = 'selfhost-bad-coder@1'
    BROKEN = 'import unittest\n\n\nclass TestPipeline(unittest.TestCase):\n    def test_green(self):\n        self.fail("自举二批夹具故意改红")\n'

    def complete(self, request: dict) -> dict:
        history = request.get('history') or []
        if not any((h.get('tool') == 'write_file' for h in history)):
            return _tool('write_file', {'path': 'runtime/tests/test_pipeline.py', 'content': self.BROKEN})
        return _tool('shell', {'cmd': 'true'})

class _EmptyWorker:
    """夹具工（考题③）：零改动空转——轮尽照旧 task.failed（无假交付）。"""
    name = 'selfhost-empty-worker@1'

    def complete(self, request: dict) -> dict:
        return _tool('shell', {'cmd': 'true'})

class _PresentThenDrift:
    """夹具工（考题④）：自己 present 过，此后只打磨不收尾——轮尽不重复自动交付。"""
    name = 'selfhost-present-drift@1'

    def complete(self, request: dict) -> dict:
        history = request.get('history') or []
        tools = [h.get('tool') for h in history]
        if 'write_file' not in tools:
            return _tool('write_file', {'path': 'DELIVERY.md', 'content': '# 交付\n'})
        if 'present' not in tools:
            return _tool('present', {'files': [{'path': 'DELIVERY.md'}], 'note': '模型自己声明的交付'})
        return _tool('shell', {'cmd': 'true'})

class _Mutator:
    """夹具工（考题⑤）：改一件、删一件、增一件——自动面 targets＝git 实况三态。"""
    name = 'selfhost-mutator@1'

    def complete(self, request: dict) -> dict:
        history = request.get('history') or []
        tools = [h.get('tool') for h in history]
        writes = [(h.get('args') or {}).get('path') for h in history if h.get('tool') == 'write_file']
        if 'out.txt' not in writes:
            return _tool('write_file', {'path': 'out.txt', 'content': '改过的内容\n'})
        if 'shell' not in tools:
            return _tool('shell', {'cmd': 'rm old.txt'})
        if 'new.txt' not in writes:
            return _tool('write_file', {'path': 'new.txt', 'content': '新增\n'})
        return _tool('shell', {'cmd': 'true'})

class ExamAutoDeliver(unittest.TestCase):
    """设计①考题：轮尽自动交卷的触发、对账、诚实判与边界。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.repo = _repo(self.tmp)
        self.intents = self.tmp / 'intent-events.ndjson'
        _seed_intents(self.intents)
        _Env(self, SIH_INTENT_EVENTS=str(self.intents), SIH_TASK=None, SIH_PLAN=None, SIH_TEST_SELECTOR=None)

    def _eng(self, builder, *, retry: bool=False, cmds: list | None=None):
        _register(builder.name, builder)
        agents = self.tmp / f'agents-{builder.name}-{retry}.toml'
        agents.write_text(AGENTS.format(provider=builder.name, max_turns=3), encoding='utf-8')
        plan = self.tmp / f'plan-{builder.name}-{retry}.toml'
        plan.write_text(PLAN.format(retry_line='accept_retry_max = 1' if retry else ''), encoding='utf-8')
        envelope = _wo(cmds=cmds)
        eng = Engine(self.tmp / 'run', agents_path=agents, plans_path=plan, tasks_path=DEFAULT_TASKS, demo_src=self.repo)
        sid = eng.create('自举二批夹具单', arm='D', source=self.repo, task_class='task.construction', workorder=envelope)
        return (eng, sid)

    def _invoked(self, s, tool: str) -> list[dict]:
        return [e['payload'] for e in s.ledger.events if e['type'] == 'tool.invoked' and e['payload'].get('tool') == tool]

    def _presented_rows(self, s) -> list[dict]:
        return [e['payload']['files'] for e in s.ledger.events if e['type'] == 'evidence.presented']

    def test_exhausted_writes_auto_deliver_and_pass(self):
        """考题①：写文件不交付 → 轮尽 → 自动 present（auto=true 落账）→ 管线 pass
        → completed；targets＝实际改动集合；task_done summary 报机械兜底。"""
        eng, sid = self._eng(_NeverDeliver, cmds=[{'cmd': 'test -s deliver.txt', 'provenance': _prov('user')}])
        st = eng.state(sid)
        s = eng.session(sid)
        self.assertEqual(st['done'], 'completed', [e['type'] for e in s.ledger.events])
        present_rows = self._invoked(s, 'present')
        self.assertEqual(len(present_rows), 1)
        self.assertTrue(present_rows[0].get('auto'))
        done_rows = self._invoked(s, 'task_done')
        self.assertEqual(len(done_rows), 1)
        self.assertTrue(done_rows[0].get('auto'))
        summary = s.artifacts.get(done_rows[0]['args_ref']).get('summary') or ''
        self.assertTrue(str(summary).startswith('轮尽自动交卷（机械兜底）'), summary)
        presented = self._presented_rows(s)
        self.assertEqual(len(presented), 1)
        self.assertEqual({row['path']: row['kind'] for row in presented[0]}, {'deliver.txt': 'created', 'notes.txt': 'created'})
        judged = _judged(s)
        self.assertEqual(len(judged), 1)
        self.assertEqual(judged[-1]['verdict'], 'pass')
        self.assertIn('task.completed', [e['type'] for e in s.ledger.events])

    def test_exhausted_bad_code_fails_without_retry(self):
        """考题②：写坏既有测试 → 轮尽 → 自动交付 → 管线 fail → task.failed
        reason 点名红命令；打回已耗尽（AGT-07）——无重试、无第二批判卷。"""
        eng, sid = self._eng(_BadCoder, retry=True, cmds=[{'cmd': cmd, 'provenance': _prov('compiled')} for cmd in PIPE_CMDS])
        st = eng.state(sid)
        s = eng.session(sid)
        self.assertEqual(st['done'], 'failed', [e['type'] for e in s.ledger.events])
        judged = _judged(s)
        self.assertEqual(len(judged), 2)
        self.assertEqual([row['verdict'] for row in judged], ['fail', 'pass'])
        failed = [e['payload'] for e in s.ledger.events if e['type'] == 'task.failed']
        self.assertEqual(len(failed), 1)
        self.assertEqual(failed[0].get('rule'), 'AGT-07')
        reason = str(failed[0].get('reason') or '')
        self.assertIn('轮尽自动交卷', reason)
        self.assertIn('无重试', reason)
        self.assertIn(PIPE_CMDS[0], reason)
        kicks = [e for e in s.ledger.events if e['type'] == 'model.requested' and e['payload'].get('retry_kick')]
        self.assertEqual(kicks, [])

    def test_exhausted_empty_tree_still_fails(self):
        """考题③：零改动轮尽 → 照旧 task.failed AGT-07（空卷不冒充交付）。"""
        eng, sid = self._eng(_EmptyWorker)
        st = eng.state(sid)
        s = eng.session(sid)
        self.assertEqual(st['done'], 'failed', [e['type'] for e in s.ledger.events])
        failed = [e['payload'] for e in s.ledger.events if e['type'] == 'task.failed']
        self.assertEqual(len(failed), 1)
        self.assertEqual(failed[0].get('rule'), 'AGT-07')
        self.assertIn('超过最大轮数', str(failed[0].get('reason') or ''))
        self.assertEqual(self._presented_rows(s), [])
        self.assertEqual(self._invoked(s, 'present'), [])
        self.assertEqual(self._invoked(s, 'task_done'), [])

    def test_exhausted_after_model_present_no_duplicate(self):
        """考题④：模型已 present → 轮尽不重复自动交付（无第二条 evidence.presented、
        无 auto=true 的 present），只机械补 task_done → 管线 pass → completed。"""
        eng, sid = self._eng(_PresentThenDrift, cmds=[{'cmd': 'test -s DELIVERY.md', 'provenance': _prov('user')}])
        st = eng.state(sid)
        s = eng.session(sid)
        self.assertEqual(st['done'], 'completed', [e['type'] for e in s.ledger.events])
        presented = self._presented_rows(s)
        self.assertEqual(len(presented), 1)
        present_rows = self._invoked(s, 'present')
        self.assertEqual(len(present_rows), 1)
        self.assertIsNone(present_rows[0].get('auto'))
        done_rows = self._invoked(s, 'task_done')
        self.assertEqual(len(done_rows), 1)
        self.assertTrue(done_rows[0].get('auto'))
        judged = _judged(s)
        self.assertEqual(judged[-1]['verdict'], 'pass')

    def test_auto_targets_match_git_reality_three_kinds(self):
        """考题⑤：自动面 targets＝实际改动（created／modified／deleted 三态照
        git diff --name-status 派生——多报少报被 present 对账闸天然挡住）。"""
        eng, sid = self._eng(_Mutator)
        st = eng.state(sid)
        s = eng.session(sid)
        self.assertEqual(st['done'], 'completed', [e['type'] for e in s.ledger.events])
        presented = self._presented_rows(s)
        self.assertEqual(len(presented), 1)
        self.assertEqual({row['path']: row['kind'] for row in presented[0]}, {'new.txt': 'created', 'old.txt': 'deleted', 'out.txt': 'modified'})
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

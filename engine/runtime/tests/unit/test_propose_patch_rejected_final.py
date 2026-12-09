"""版数到顶收口吃最后一次成功提案批（fix/propose-patch-rejected-final，2026-11-14）。

病根＝live4 真模型单（swe-lite/pytest-dev__pytest-7220，会话 s264071be33）验尸：
writer investigate 步第一次 propose_patch **成功**（result 带 path／old_sha／
new_sha／diff），第二次被 AGT-03 拒（「old 片段出现 0 次，必须恰好一次」——result
是拒绝详情，**没有 path 键**）；两版到顶触发 AGT-07 机械收口交验收时，
`_on_final` 取「最后一次 propose_patch history 项」的 result 落 proposal.created，
被拒的那次也在内 → `prop["path"]` 直接 KeyError: 'path'，整会话 aborted。

语义错：版数到顶收口交验收时，验收该吃**最后一次成功的提案**，不是把被拒的
当提案；一条成功的都没有＝保持现行「无提案」语义（不落 proposal.created、
uses_proposal 步按 AGT-03「没有可落盘的补丁」收口）——不发明新行为。

三考题（先红后绿）：
  ① 场景复刻：第一版成功、第二版被拒 → 版数到顶收口 → 不抛 KeyError；账上
     proposal.created 落的是**第一次成功**那单的 path 与 sha；apply 步吃到的
     就是这份成功补丁（后续判卷拿成功补丁走）。
  ② 全被拒：两版都被拒 → 收口 → 不崩、不落 proposal.created、按现行无提案
     语义走（apply 步 AGT-03「没有可落盘的补丁」→ task.failed）。
  ③ 口径对齐：fold 出的 st["proposals"] 与账上 proposal.created 同源同形——
     引擎只从 proposal.created 事件折账（engine.py:435），本批修的就是
     proposal.created 的**源头**，两处口径自动一致。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations
import desk_wake as _wake
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
import _control_env
from sihruntime.canon import sha16
from sihruntime.engine import Engine, fold
from sihruntime.providers import PROVIDERS
REPO = _wake.project_dir(Path(__file__))
RUNTIME = _wake.path('engine_runtime')
BAD_OLD = 'NOPE-NOT-IN-FILE'

def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(['git', *args], cwd=cwd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr)
    return proc.stdout.strip()

def _repo(tmp: Path) -> Path:
    """夹具仓：一个待修的 out.txt（'base\\n'——好补丁的 old 恰好唯一命中）。"""
    repo = tmp / 'repo'
    repo.mkdir()
    _git(repo, 'init', '-q', '-b', 'main')
    _git(repo, 'config', 'user.name', 'fixture')
    _git(repo, 'config', 'user.email', 'fixture@localhost')
    (repo / '.gitignore').write_text('__pycache__/\n', encoding='utf-8')
    (repo / 'out.txt').write_text('base\n', encoding='utf-8')
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-q', '-m', '初始版本')
    return repo

def _tool(tool: str, args: dict) -> dict:
    return {'action': 'tool', 'tool': tool, 'args': args, 'unc': 0.0}

class _TwoShotWriter:
    """两枪写手：第一版好补丁（old 唯一命中 → 成功），第二版坏补丁（old 出现
    0 次 → AGT-03 拒）。两枪打完由 AGT-07 版数到顶机械收口——正是事故现场的
    形状（s264071be33：turn 14 成功、turn 17 被拒、版数到顶收口炸 KeyError）。"""
    name = 'reject-two-shot@1'
    calls: list[dict] = []

    def complete(self, request: dict) -> dict:
        history = request.get('history') or []
        made = sum((1 for h in history if h.get('tool') == 'propose_patch'))
        if made == 0:
            return _tool('propose_patch', {'path': 'out.txt', 'old': 'base', 'new': 'GOOD'})
        return _tool('propose_patch', {'path': 'out.txt', 'old': BAD_OLD, 'new': 'WORSE'})

class _AllRejectedWriter:
    """全被拒写手：每一枪都是坏补丁——专测「一条成功的都没有」的负例。"""
    name = 'reject-all-bad@1'
    calls: list[dict] = []

    def complete(self, request: dict) -> dict:
        return _tool('propose_patch', {'path': 'out.txt', 'old': BAD_OLD, 'new': 'WORSE'})
AGENTS = '[agent.writer]\ncharter = "被拒提案收口夹具：写手提补丁。"\nprovider = "{provider}"\nmodel = "demo"\ntools = ["read_file", "search", "git_diff", "propose_patch"]\nbudget = {{ calls = 20, tokens = 200000, context_tokens = 4000 }}\nmax_turns = 10\n\n[agent.applier]\ncharter = "被拒提案收口夹具：落盘员。"\nprovider = "{provider}"\nmodel = "demo"\ntools = ["apply_patch", "git_tree", "git_commit", "git_rollback"]\nbudget = {{ calls = 8, tokens = 1000, context_tokens = 2000 }}\nmax_turns = 1\n'
PLAN = '[plan.prop]\ndescription = "被拒提案收口夹具：写手提补丁 → 落盘员打进分支"\nprofile = "long_horizon_bugfix"\n\n[[plan.prop.step]]\nid = "investigate"\nagent = "writer"\nneeds = []\n\n[[plan.prop.step]]\nid = "apply"\nagent = "applier"\ntool = "apply_patch"\nneeds = ["investigate"]\nuses_proposal = true\n'

class _Base(unittest.TestCase):
    """夹具面：临时仓＋自带工牌（writer＝scripted 演员）＋两步计划。"""
    provider = _TwoShotWriter

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.repo = _repo(self.tmp)
        for key in ('SIH_TASK', 'SIH_PLAN', 'SIH_TEST_SELECTOR', 'SIH_MODEL'):
            os.environ.pop(key, None)
        PROVIDERS.setdefault(self.provider.name, self.provider)
        self.agents = self.tmp / 'agents.toml'
        self.agents.write_text(AGENTS.format(provider=self.provider.name), encoding='utf-8')
        self.plan = self.tmp / 'plan.toml'
        self.plan.write_text(PLAN, encoding='utf-8')
        self.provider.calls = []

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _eng(self) -> Engine:
        return Engine(self.tmp / 'run', agents_path=self.agents, plans_path=self.plan, demo_src=self.repo)

class SecondRejectedFinal(_Base):
    """① 第二版被拒 → 收口吃第一版成功提案：不崩、账对、落盘对、判卷对。"""

    def test_auto_finish_takes_last_successful_proposal(self):
        eng = self._eng()
        sid = eng.create('被拒提案收口夹具单：先成后拒', plan_id='prop', source=self.repo, ctx=False)
        sess = eng.session(sid)
        events = sess.ledger.events
        types = [e['type'] for e in events]
        auto = [e['payload'] for e in events if e['type'] == 'step.auto_finished']
        self.assertEqual(len(auto), 1, types)
        self.assertEqual(auto[0]['proposals'], 2)
        self.assertEqual(auto[0]['rule'], 'AGT-07')
        returned = [e['payload'] for e in events if e['type'] == 'tool.returned' and e['payload'].get('tool') == 'propose_patch']
        rejected = [e['payload'] for e in events if e['type'] == 'tool.rejected' and e['payload'].get('tool') == 'propose_patch']
        self.assertEqual(len(returned), 1, types)
        self.assertEqual(len(rejected), 1, types)
        self.assertEqual(rejected[0]['rule'], 'AGT-03')
        created = [e['payload'] for e in events if e['type'] == 'proposal.created']
        self.assertEqual(len(created), 1, types)
        self.assertEqual(created[0]['step'], 'investigate')
        self.assertEqual(created[0]['path'], 'out.txt')
        self.assertEqual(created[0]['old_sha'], sha16('base\n'))
        self.assertEqual(created[0]['new_sha'], sha16('GOOD\n'))
        self.assertEqual((sess.work / 'out.txt').read_text(encoding='utf-8'), 'GOOD\n')
        self.assertEqual(eng.state(sid)['done'], 'completed', types)
        self.assertNotIn('task.failed', types)

    def test_state_proposals_tracks_successful_only(self):
        """③ 口径对齐：st["proposals"]（fold 面）与账上 proposal.created 同源同形
        ——只收成功提案；apply 步（st["proposals"][-1]）与 _subject_agent
        （st["proposals"][-1]["step"]）吃的都是同一份成功提案。"""
        eng = self._eng()
        sid = eng.create('被拒提案收口夹具单：先成后拒', plan_id='prop', source=self.repo, ctx=False)
        sess = eng.session(sid)
        created = [e['payload'] for e in sess.ledger.events if e['type'] == 'proposal.created']
        self.assertEqual(len(created), 1)
        st = fold(sess)
        self.assertEqual(len(st['proposals']), 1)
        self.assertEqual(st['proposals'][0]['step'], created[0]['step'])
        self.assertEqual(st['proposals'][0]['path'], created[0]['path'])
        self.assertEqual(st['proposals'][0]['old_sha'], created[0]['old_sha'])
        self.assertEqual(st['proposals'][0]['new_sha'], created[0]['new_sha'])
        self.assertEqual(sess.artifacts.get(st['proposals'][-1]['artifact'])['new_content'], 'GOOD\n')

class AllRejectedFinal(_Base):
    """② 两版都被拒 → 收口 → 不崩、不落 proposal.created、按无提案语义走。"""
    provider = _AllRejectedWriter

    def test_all_rejected_keeps_no_proposal_semantics(self):
        eng = self._eng()
        sid = eng.create('被拒提案收口夹具单：全被拒', plan_id='prop', source=self.repo, ctx=False)
        sess = eng.session(sid)
        events = sess.ledger.events
        types = [e['type'] for e in events]
        auto = [e for e in events if e['type'] == 'step.auto_finished']
        self.assertEqual(len(auto), 1, types)
        rejected = [e for e in events if e['type'] == 'tool.rejected' and e['payload'].get('tool') == 'propose_patch']
        self.assertEqual(len(rejected), 2, types)
        self.assertNotIn('proposal.created', types)
        self.assertEqual((sess.work / 'out.txt').read_text(encoding='utf-8'), 'base\n')
        failed = [e['payload'] for e in events if e['type'] == 'task.failed']
        self.assertTrue(failed, types)
        self.assertEqual(failed[-1]['rule'], 'AGT-03')
        self.assertIn('没有可落盘的补丁', str(failed[-1]['reason']))
        self.assertEqual(eng.state(sid)['done'], 'failed')
        self.assertEqual(fold(sess)['proposals'], [])
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'target': 'engine/runtime/tests/unit/test_propose_patch_rejected_final.py', 'env': {}, 'ledger': 'sandbox'}

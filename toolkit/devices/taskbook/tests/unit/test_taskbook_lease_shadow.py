"""taskbook × 影子租约账接线（H3a）考题面：派单／收稿／取消＋并发满位回滚缺陷。

判据：core/law/taskbook-policy.toml（派单／收稿／运行账字段闭集）与
     core/law/lease-policy.toml（租约态／事件闭集、排他、押金、账字段闭集）。
执法面：toolkit/devices/taskbook/src/taskbook.py 的 dispatch／collect／cancel 接线，
     影子账接口在 lease.py（shadow_*）。影子模式开关＝环境变量 SIH_LEASE_SHADOW_PATH
     非空；未设＝旧正式账路径（行为不变）。

考题（每型必须红得起来——断言「拒」而不是「没发生」）：
  一、影子模式 dispatch：影子账有 sealed 行（带 run_id／mode=shadow），正式
      lease.ndjson 字节不变；
  二、影子模式 collect merged：影子账追加 returned（同一 lease_id），同 branch 可再签；
  三、并发满位（acquire 抛 ConcurrencyError）：返回 reject 不崩（无 UnboundLocalError），
      已建工地／分支／录制目录全部回滚，影子账与正式账都无新增行；
  四、未设 SIH_LEASE_SHADOW_PATH：仍走正式账旧行为（sealed 落正式账、影子账不写）。

纪律：只在测试临时目录建沙箱仓；后端会话用替身 runner（零真会话、零联网）；
      不写仓内正式账、不改政策件；LEGACY 账本模式（不启页账写）。
"""
from __future__ import annotations
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock
import taskbook
from _ledger_mode import session_pin

def _git(repo: Path, *args: str, check: bool=True) -> subprocess.CompletedProcess:
    proc = subprocess.run(['git', *args], cwd=str(repo), capture_output=True, text=True)
    if check and proc.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} 红：{proc.stdout}{proc.stderr}")
    return proc

def _sha(repo: Path, ref: str='HEAD') -> str:
    return _git(repo, 'rev-parse', ref).stdout.strip()

def _git_repo(tmp: Path) -> Path:
    """沙箱仓（basename=sihankor：收稿 profile 按仓名认，避免真起跨仓面）。"""
    repo = tmp / 'sihankor'
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, 'init', '-q', '-b', 'master')
    _git(repo, 'config', 'user.email', 'taskbook@example.com')
    _git(repo, 'config', 'user.name', 'taskbook')
    (repo / 'base.txt').write_text('base\n', encoding='utf-8')
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '--no-verify', '-q', '-m', 'chore: 影子租约考题沙箱基线')
    return repo

class _ShadowBase(unittest.TestCase):
    """派单夹具：真沙箱 git 仓＋轻替身（lint／work 闸／后端会话），不真起后端。"""

    def setUp(self) -> None:
        self._mode_pin = session_pin(read_mode='legacy', write_mode='legacy_only')
        self._mode_pin.__enter__()
        self.addCleanup(self._mode_pin.__exit__, None, None, None)
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.tmp = Path(self._td.name)
        self.repo = _git_repo(self.tmp)
        self.policy = taskbook.load_policy()
        self.spec = self.tmp / 'spec.md'
        self.spec.write_text('# 影子租约接线考题\n\n> 一句话目标：验影子账 sealed→returned 闭环。\n', encoding='utf-8')
        self.shadow = self.tmp / 'lease-shadow.ndjson'
        lease_mod = taskbook._import_lease()
        lease_policy = lease_mod.load_policy()
        self.formal = lease_mod.ledger_path(lease_policy, self.repo)
        self.runner_calls: list[list[str]] = []

        def _runner(argv, wt_dir, out_path, err_path):
            self.runner_calls.append(list(argv))
            return 0

        self._patches = [
            mock.patch.object(taskbook, 'lint', return_value={'violations': [], 'type': '施工', 'how': 'stub', 'manual': []}),
            mock.patch.object(taskbook, 'work_gate', return_value=None),
            mock.patch.object(taskbook, '_dedupe_note', return_value=None),
        ]
        for patch in self._patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.runner = _runner

    def _shadow_env(self):
        return mock.patch.dict(os.environ, {'SIH_LEASE_SHADOW_PATH': str(self.shadow)}, clear=False)

    def _formal_env(self):
        patcher = mock.patch.dict(os.environ, {}, clear=False)
        patcher.start()
        os.environ.pop('SIH_LEASE_SHADOW_PATH', None)
        return patcher

    def _dispatch(self, *, branch: str='law/shadow-probe'):
        return taskbook.dispatch(self.spec, policy=self.policy, backend='mcode-exec', seat='d', branch=branch, repo_dir=self.repo, prober=lambda argv: (0, '', ''), runner=self.runner)

class ShadowDispatchTest(_ShadowBase):
    """一：影子模式 dispatch 落影子账 sealed，正式账字节不变。"""

    def test_10_dispatch_seals_shadow_row_and_leaves_formal_bytes(self):
        self.formal.parent.mkdir(parents=True, exist_ok=True)
        sentinel = b'{"sentinel":"formal-ledger-untouched"}\n'
        self.formal.write_bytes(sentinel)
        with self._shadow_env():
            res = self._dispatch()
        self.assertEqual(res['status'], 'ok', f'影子派单没成：{res}')
        detail = res['detail']
        lease_mod = taskbook._import_lease()
        policy = lease_mod.load_policy()
        rows, problems = lease_mod.load_shadow(self.shadow, policy)
        self.assertEqual(problems, [], f'影子账装回红：{problems}')
        self.assertEqual(len(rows), 1, f'影子账应恰一行 sealed，实得 {rows}')
        row = rows[0]
        self.assertEqual(row['event'], str(policy['wiring']['dispatch_event']))
        self.assertEqual(row['mode'], 'shadow')
        self.assertEqual(row['run_id'], detail['run_id'])
        self.assertEqual(row['branch'], 'law/shadow-probe')
        self.assertEqual(row['lease_id'], detail['lease_id'])
        self.assertEqual(self.formal.read_bytes(), sentinel, '影子 dispatch 改动了正式租约账字节')
        self.assertEqual(len(self.runner_calls), 1, '替身后端没被调用')
        runs = (self.repo / str(self.policy['runs']['path'])).read_text(encoding='utf-8').splitlines()
        self.assertEqual([json.loads(x)['event'] for x in runs if x.strip()], ['dispatched'])

class ShadowCollectTest(_ShadowBase):
    """二：collect merged 后影子账追加 returned（同一 lease_id）；同 branch 可再签。"""

    def test_20_collect_returns_shadow_lease_and_branch_can_reseal(self):
        with self._shadow_env():
            res = self._dispatch()
            self.assertEqual(res['status'], 'ok', f'影子派单没成：{res}')
            d = res['detail']
            Path(d['output_file']).write_text('worker done\n', encoding='utf-8')
            with mock.patch.object(taskbook, 'run_close_checks', return_value=([], [], [], '')), \
                 mock.patch.object(taskbook, 'merge_finish', return_value={'ok': True, 'steps': []}):
                collected = taskbook.collect(d['run_id'], policy=self.policy, repo_dir=self.repo, main_dir=self.repo, wait_seconds=0)
        self.assertEqual(collected['status'], 'ok', f'影子收稿没成：{collected}')
        self.assertEqual(collected['detail']['lease']['status'], 'ok', f"收稿没归还影子租约：{collected['detail']['lease']}")
        lease_mod = taskbook._import_lease()
        policy = lease_mod.load_policy()
        rows, problems = lease_mod.load_shadow(self.shadow, policy)
        self.assertEqual(problems, [], f'归还后影子账红：{problems}')
        self.assertEqual([r['event'] for r in rows], ['sealed', 'returned'])
        self.assertEqual({r['lease_id'] for r in rows}, {d['lease_id']}, '归还行没绑同一 lease_id')
        again = lease_mod.shadow_seal(branch='law/shadow-probe', base_commit=_sha(self.repo, 'master'), holder='d', worktree=str(self.tmp / 'wt-again'), run_id='run-resign', policy=policy, repo=self.repo, path=self.shadow)
        self.assertNotEqual(again['lease_id'], d['lease_id'], '归还后同分支再签撞了旧租约号')
        rows, problems = lease_mod.load_shadow(self.shadow, policy)
        self.assertEqual(problems, [], f'再签后影子账红：{problems}')
        self.assertEqual([r['event'] for r in rows], ['sealed', 'returned', 'sealed'])

class ConcurrencyRejectTest(_ShadowBase):
    """三：并发满位返回 reject 不崩，工地／分支／录制全回滚，两账零新增。"""

    class _FullConc:
        class ConcurrencyError(Exception):
            pass

        @staticmethod
        def load_policy():
            return {}

        @staticmethod
        def acquire(lane, repo, policy):
            raise ConcurrencyRejectTest._FullConc.ConcurrencyError('施工位 4／4 满')

    def test_30_concurrency_full_rejects_and_rolls_back_unsealed_site(self):
        with self._shadow_env(), mock.patch.object(taskbook, '_import_concurrency', return_value=self._FullConc):
            res = self._dispatch()
        self.assertEqual(res['status'], 'reject', f'并发满位没拒：{res}')
        detail = res['detail']
        self.assertIn('并发闸红', str(detail.get('reason', '')))
        self.assertNotIn('lease_id', detail, '未签约路径不该带 lease_id')
        self.assertTrue(detail.get('rollback', {}).get('steps'), '回滚读数没点名')
        wt = Path(str(detail.get('worktree', '')).replace('（已回滚）', ''))
        self.assertFalse(wt.exists(), f'工地没回滚：{wt}')
        branch = str(detail.get('branch', '')).replace('（已回滚）', '')
        code = _git(self.repo, 'rev-parse', '--verify', f'refs/heads/{branch}', check=False).returncode
        self.assertNotEqual(code, 0, f'本单新建分支没删：{branch}')
        rec_root = self.repo / str(self.policy['runs']['recording_dir'])
        self.assertFalse(rec_root.exists() and any(rec_root.iterdir()), f'录制目录没清：{rec_root}')
        self.assertFalse(self.shadow.exists(), '并发满位不该落影子行')
        self.assertFalse((self.repo / str(self.policy['runs']['path'])).exists(), '并发满位不该落运行账行')

class FormalModeRegressionTest(_ShadowBase):
    """四：未设 SIH_LEASE_SHADOW_PATH 时仍走正式账旧行为。"""

    def test_40_formal_mode_seals_formal_ledger_and_writes_no_shadow(self):
        patcher = self._formal_env()
        try:
            res = self._dispatch()
        finally:
            patcher.stop()
        self.assertEqual(res['status'], 'ok', f'正式模式派单没成：{res}')
        lease_mod = taskbook._import_lease()
        policy = lease_mod.load_policy()
        self.assertTrue(self.formal.is_file(), '正式模式没落正式租约账')
        rows, problems = lease_mod.load_ledger(self.formal, policy)
        self.assertEqual(problems, [], f'正式账装回红：{problems}')
        self.assertEqual([r['event'] for r in rows], ['sealed'])
        self.assertEqual(rows[0]['lease_id'], res['detail']['lease_id'])
        self.assertFalse(self.shadow.exists(), '正式模式不该写影子账')

class SealFailureRollbackTest(_ShadowBase):
    """五：影子 seal 失败（LeaseError）也回滚已建工地／分支，不留裸建场。"""

    def test_50_shadow_seal_failure_rolls_back_new_site(self):
        lease_mod = taskbook._import_lease()
        self.formal.parent.mkdir(parents=True, exist_ok=True)
        sentinel = b'{"sentinel":"formal-ledger-untouched"}\n'
        self.formal.write_bytes(sentinel)
        with self._shadow_env(), mock.patch.object(lease_mod, 'shadow_seal', side_effect=lease_mod.LeaseError('押金满（考题）')):
            res = self._dispatch(branch='law/shadow-seal-fail')
        self.assertEqual(res['status'], 'reject', f'seal 失败没拒：{res}')
        detail = res['detail']
        self.assertIn('签约失败', str(detail.get('reason', '')))
        self.assertTrue(detail.get('rollback', {}).get('steps'), 'seal 失败回滚读数没点名')
        wt = Path(str(detail.get('worktree', '')).replace('（已回滚）', ''))
        self.assertFalse(wt.exists(), f'seal 失败后工地仍在：{wt}')
        branch = str(detail.get('branch', '')).replace('（已回滚）', '')
        code = _git(self.repo, 'rev-parse', '--verify', f'refs/heads/{branch}', check=False).returncode
        self.assertNotEqual(code, 0, f'seal 失败后本单分支没删：{branch}')
        self.assertFalse(self.shadow.exists(), 'seal 失败不该落影子行')
        self.assertEqual(self.formal.read_bytes(), sentinel, 'seal 失败路径动了正式租约账')

class ShadowCancelTest(_ShadowBase):
    """六：影子模式 cancel 只读影子账并落影子 cancelled 行，正式账零触碰。"""

    def test_60_cancel_reads_shadow_ledger_and_appends_cancelled(self):
        self.formal.parent.mkdir(parents=True, exist_ok=True)
        sentinel = b'{"sentinel":"formal-ledger-untouched"}\n'
        self.formal.write_bytes(sentinel)
        with self._shadow_env():
            res = self._dispatch(branch='law/shadow-cancel')
            self.assertEqual(res['status'], 'ok', f'影子派单没成：{res}')
            d = res['detail']
            cancelled = taskbook.cancel(d['run_id'], policy=self.policy, repo_dir=self.repo, reason='考题正规取消')
        self.assertEqual(cancelled['status'], 'ok', f'影子取消没成：{cancelled}')
        lease_mod = taskbook._import_lease()
        policy = lease_mod.load_policy()
        rows, problems = lease_mod.load_shadow(self.shadow, policy)
        self.assertEqual(problems, [], f'取消后影子账红：{problems}')
        self.assertEqual([r['event'] for r in rows], ['sealed', str(policy['cancel']['event'])])
        self.assertEqual({r['lease_id'] for r in rows}, {d['lease_id']})
        self.assertEqual(self.formal.read_bytes(), sentinel, '影子取消动了正式租约账')

if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

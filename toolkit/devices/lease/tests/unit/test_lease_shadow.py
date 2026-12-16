"""影子租约账考题面（test_lease_shadow）——H3a：独立账件＋mode=shadow＋链验。

判据：core/law/lease-policy.toml（态闭集／事件闭集／参数／扫场／接线／账字段闭集）。
执法面：toolkit/devices/lease/src/lease.py 里的影子账接口：
  shadow_ledger_path／load_shadow／shadow_derive／shadow_seal／shadow_returned／shadow_expired。

考题（每型必须红得起来——断言「拒」而不是「没发生」）：
  一、影子 seal → 独立影子文件落盘（不在正式账路），行带 mode=shadow、哈希链可验；
  二、load_shadow 装回零 problems；篡改中间行 → 链验红；越型／缺键／非 shadow／越闭集事件 → 红；
  三、同 branch 二次 seal 拒（未归还/未到期）；归还后同 branch 可再签（新号不撞）；
  四、押金上限（政策件副本改小上限，不改仓内政策件）：达上限即拒；
  五、shadow_returned 后现势＝returned；未知 lease_id／分支不符／已终态 → 拒；
  六、shadow_expired 留痕后到期态释放分支与押金；
  七、影子账路优先级：显式 path ＞ SIH_LEASE_SHADOW_PATH（非空）＞ 仓内缺省；
  八、调用影子接口前后，正式账 records/ledger/lease/lease.ndjson 字节不变（临时仓夹＋真仓只读比对）；
  九、正式租约账的读写路径行为不变（沙箱仓真 seal→returned 仍落正式账）。

纪律：所有写入只落测试临时目录或显式临时 shadow path；不写仓内正式租约账、不改政策件。
"""
from __future__ import annotations
import desk_wake as _wake
import copy
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock
REPO_ROOT = _wake.project_dir()
import lease
POLICY_PATH = _wake.path_join('core_law', 'lease-policy.toml')
from _ledger_mode import session_pin

def _git(repo: Path, *args: str, check: bool=True) -> subprocess.CompletedProcess:
    proc = subprocess.run(['git', *args], cwd=str(repo), capture_output=True, text=True)
    if check and proc.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} 红：{proc.stdout}{proc.stderr}")
    return proc

def _sha(repo: Path, ref: str='HEAD') -> str:
    return _git(repo, 'rev-parse', ref).stdout.strip()

def _git_repo(tmp: Path) -> Path:
    """沙箱 git 仓（真 master 基线；只落临时目录，不碰仓内主检出）。"""
    repo = tmp / 'repo'
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, 'init', '-b', 'master')
    _git(repo, 'config', 'user.email', 'lease@example.com')
    _git(repo, 'config', 'user.name', 'lease')
    (repo / 'base.txt').write_text('base\n', encoding='utf-8')
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '--no-verify', '-m', 'chore: 影子账沙箱基线')
    return repo

def _policy() -> dict:
    return lease.load_policy(POLICY_PATH)

def _seal(repo: Path, policy: dict, branch: str, shadow: Path, *, holder: str='g', run_id: str='run-1', base: str='') -> dict:
    return lease.shadow_seal(branch=branch, base_commit=base or _sha(repo, 'master'), holder=holder, worktree=str(repo.parent / 'wt' / branch.replace('/', '-')), run_id=run_id, policy=policy, repo=repo, path=shadow)

class _ShadowBase(unittest.TestCase):
    def setUp(self) -> None:
        self._mode_pin = session_pin(read_mode='legacy', write_mode='legacy_only')
        self._mode_pin.__enter__()
        self.addCleanup(self._mode_pin.__exit__, None, None, None)

class ShadowSealTest(_ShadowBase):
    """一：影子 seal 独立落盘＋mode=shadow＋链可验＋现势推导。"""

    def test_10_shadow_seal_writes_mode_shadow_row_with_valid_chain(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            repo = _git_repo(tmp)
            policy = _policy()
            shadow = tmp / 'lease-shadow.ndjson'
            wt = str(tmp / 'wt-one')
            row = lease.shadow_seal(branch='law/shadow-one', base_commit=_sha(repo, 'master'), holder='g', worktree=wt, run_id='run-s1', policy=policy, repo=repo, path=shadow)
            self.assertEqual(row['mode'], 'shadow')
            self.assertEqual(row['event'], str(policy['wiring']['dispatch_event']))
            self.assertEqual(row['branch'], 'law/shadow-one')
            self.assertTrue(row['lease_id'], '影子行缺 lease_id')
            self.assertTrue(row['ts'], '影子行缺 ts')
            self.assertEqual(row['sealed_at'], row['ts'], 'sealed_at 应等于 sealed 时刻')
            self.assertEqual(row['holder'], 'g')
            self.assertEqual(row['worktree'], wt)
            self.assertEqual(row['run_id'], 'run-s1')
            self.assertEqual(row['prev'], str(policy['ledger']['genesis']))
            self.assertEqual(row['hash'], lease.row_hash(row, row['prev']), '影子行 hash 与 row_hash 口径不符')
            self.assertTrue(shadow.is_file(), '影子账文件没落盘')
            lines = shadow.read_text(encoding='utf-8').splitlines()
            self.assertEqual(len(lines), 1, '影子账应恰一行')
            self.assertEqual(json.loads(lines[0]), row)
            self.assertNotEqual(shadow, lease.ledger_path(policy, repo), '影子账路不得等于正式账路')
            rows, problems = lease.load_shadow(shadow, policy)
            self.assertEqual(problems, [], f'影子账装回红：{problems}')
            self.assertEqual(len(rows), 1)
            leases = lease.shadow_derive(rows, policy, lease.ahead_fn(repo))
            self.assertEqual(len(leases), 1)
            self.assertEqual(leases[0]['state'], 'sealed')
            self.assertEqual(leases[0]['mode'], 'shadow')
            self.assertEqual(leases[0]['last_ts'], row['ts'])
            self.assertFalse(leases[0]['terminal'])

    def test_11_load_shadow_missing_file_is_empty_and_does_not_create(self):
        with tempfile.TemporaryDirectory() as td:
            policy = _policy()
            missing = Path(td) / 'no-shadow.ndjson'
            rows, problems = lease.load_shadow(missing, policy)
            self.assertEqual((rows, problems), ([], []))
            self.assertFalse(missing.exists(), 'load_shadow 不该生成文件')

class ShadowChainAndClosedSetTest(_ShadowBase):
    """二：装回无红；篡改中间行即红；越型/缺键/非 shadow/越闭集事件即红。"""

    def test_20_roundtrip_two_rows_chain_and_tamper_caught(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            repo = _git_repo(tmp)
            policy = _policy()
            shadow = tmp / 'lease-shadow.ndjson'
            r1 = _seal(repo, policy, 'law/s1', shadow, run_id='r1')
            r2 = _seal(repo, policy, 'law/s2', shadow, run_id='r2')
            rows, problems = lease.load_shadow(shadow, policy)
            self.assertEqual(problems, [], f'影子账装回有红：{problems}')
            self.assertEqual([r['event'] for r in rows], ['sealed', 'sealed'])
            self.assertEqual(rows[1]['prev'], rows[0]['hash'], '第二行没接第一行的链')
            self.assertEqual(rows[1]['hash'], lease.row_hash(rows[1], rows[1]['prev']))
            self.assertEqual({r['lease_id'] for r in rows}, {r1['lease_id'], r2['lease_id']})
            states = {L['lease_id']: L['state'] for L in lease.shadow_derive(rows, policy, lease.ahead_fn(repo))}
            self.assertEqual(states, {r1['lease_id']: 'sealed', r2['lease_id']: 'sealed'})
            lines = shadow.read_text(encoding='utf-8').splitlines()
            tampered = json.loads(lines[0])
            tampered['holder'] = 'mallory'
            lines[0] = json.dumps(tampered, ensure_ascii=False, sort_keys=True)
            shadow.write_text('\n'.join(lines) + '\n', encoding='utf-8')
            rows2, problems2 = lease.load_shadow(shadow, policy)
            self.assertTrue(problems2, '篡改中间行后 load_shadow 没红')
            self.assertTrue(any(('hash' in p for p in problems2)), f'链验没点名 hash 对不上：{problems2}')
            self.assertEqual(len(rows2), 2)
            lines = shadow.read_text(encoding='utf-8').splitlines()
            row1 = json.loads(lines[1])
            row1['prev'] = '0' * 16
            lines[1] = json.dumps(row1, ensure_ascii=False, sort_keys=True)
            shadow.write_text('\n'.join(lines) + '\n', encoding='utf-8')
            _rows3, problems3 = lease.load_shadow(shadow, policy)
            self.assertTrue(any(('prev' in p for p in problems3)), f'断链没点名 prev：{problems3}')

    def test_21_closed_set_mode_and_event_problems_caught(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            policy = _policy()
            good_body = {f: '' for f in lease.body_fields(policy)}
            good_body.update({'lease_id': 'ls-bad-1', 'event': 'sealed', 'ts': '2026-12-16T00:00:00Z', 'mode': 'shadow', 'prev': str(policy['ledger']['genesis']), 'hash': ''})
            missing = dict(good_body)
            del missing['holder']
            wrong_mode = dict(good_body)
            wrong_mode['mode'] = 'formal'
            bad = tmp / 'bad-fields.ndjson'
            bad.write_text(json.dumps(missing, ensure_ascii=False) + '\n' + json.dumps(wrong_mode, ensure_ascii=False) + '\n', encoding='utf-8')
            _rows, problems = lease.load_shadow(bad, policy)
            blob = '；'.join(problems)
            self.assertIn('缺键', blob, f'缺键没红：{problems}')
            self.assertIn('mode', blob, f'非 shadow 行没红：{problems}')
            extra_row = dict(good_body)
            extra_row['ghost_key'] = 'x'
            bad_extra = tmp / 'bad-extra.ndjson'
            bad_extra.write_text(json.dumps(extra_row, ensure_ascii=False) + '\n', encoding='utf-8')
            _rows, p_extra = lease.load_shadow(bad_extra, policy)
            self.assertTrue(any(('多键' in p for p in p_extra)), f'多键没红：{p_extra}')
            bad_event = dict(good_body)
            bad_event['event'] = 'bogus'
            bad_event_file = tmp / 'bad-event.ndjson'
            bad_event_file.write_text(json.dumps(bad_event, ensure_ascii=False) + '\n', encoding='utf-8')
            _rows, p_ev = lease.load_shadow(bad_event_file, policy)
            self.assertTrue(any(('事件越闭集' in p for p in p_ev)), f'越闭集事件没红：{p_ev}')

class ShadowExclusiveAndDepositTest(_ShadowBase):
    """三／四：同 branch 二次 seal 拒；押金达上限拒（政策件副本改上限，不改仓内件）。"""

    def test_30_same_branch_second_seal_refused_until_returned(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            repo = _git_repo(tmp)
            policy = _policy()
            shadow = tmp / 'lease-shadow.ndjson'
            first = _seal(repo, policy, 'law/dup', shadow, run_id='r1')
            with self.assertRaises(lease.LeaseError) as ctx:
                _seal(repo, policy, 'law/dup', shadow, run_id='r2')
            msg = str(ctx.exception)
            self.assertIn('law/dup', msg, '拒签时没点名分支')
            self.assertIn(first['lease_id'], msg, '拒签时没点名既有影子租约')
            rows, problems = lease.load_shadow(shadow, policy)
            self.assertEqual(problems, [])
            self.assertEqual(len(rows), 1, '被拒的影子签约仍落了行')
            lease.shadow_returned(first['lease_id'], policy=policy, repo=repo, path=shadow, note='归还后同分支可再签')
            again = _seal(repo, policy, 'law/dup', shadow, run_id='r3')
            self.assertNotEqual(again['lease_id'], first['lease_id'], '归还后同分支再签撞了旧租约号')
            rows, problems = lease.load_shadow(shadow, policy)
            self.assertEqual(problems, [], f'归还＋再签后链验红：{problems}')
            self.assertEqual([r['event'] for r in rows], ['sealed', 'returned', 'sealed'])
            states = {L['lease_id']: L['state'] for L in lease.shadow_derive(rows, policy, lease.ahead_fn(repo))}
            self.assertEqual(states[first['lease_id']], 'returned')
            self.assertEqual(states[again['lease_id']], 'sealed')

    def test_31_deposit_limit_counts_shadow_active_and_refuses_over_limit(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            repo = _git_repo(tmp)
            policy = _policy()
            real_limit = int(policy['params']['deposit_max_active'])
            patched = copy.deepcopy(policy)
            patched['params']['deposit_max_active'] = 2
            shadow = tmp / 'lease-shadow.ndjson'
            _seal(repo, patched, 'law/ok0', shadow, run_id='r0')
            _seal(repo, patched, 'law/ok1', shadow, run_id='r1')
            with self.assertRaises(lease.LeaseError) as ctx:
                _seal(repo, patched, 'law/over', shadow, run_id='r2')
            msg = str(ctx.exception)
            self.assertIn('2', msg, '拒签时没点名押金上限')
            self.assertIn('押金', msg, '拒签时没点名押金闸')
            rows, problems = lease.load_shadow(shadow, policy)
            self.assertEqual(problems, [])
            self.assertEqual(len(rows), 2, '超限的影子签约仍落了行')
            self.assertEqual(int(_policy()['params']['deposit_max_active']), real_limit, '仓内政策件上限被改了')

class ShadowReturnedAndExpiredTest(_ShadowBase):
    """五／六：shadow_returned 现势＝returned；未知/分支不符/终态拒；shadow_expired 释放分支与押金。"""

    def test_40_returned_folds_state_and_refusals(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            repo = _git_repo(tmp)
            policy = _policy()
            shadow = tmp / 'lease-shadow.ndjson'
            sealed = _seal(repo, policy, 'law/ret', shadow, run_id='r1')
            lid = sealed['lease_id']
            with self.assertRaises(lease.LeaseError) as ctx_unknown:
                lease.shadow_returned('ls-not-there', policy=policy, repo=repo, path=shadow)
            self.assertIn('ls-not-there', str(ctx_unknown.exception))
            with self.assertRaises(lease.LeaseError) as ctx_branch:
                lease.shadow_returned(lid, policy=policy, repo=repo, path=shadow, branch='law/wrong-branch')
            self.assertIn('law/wrong-branch', str(ctx_branch.exception))
            rows, _ = lease.load_shadow(shadow, policy)
            self.assertEqual(len(rows), 1, '被拒的归还仍落了行')
            row = lease.shadow_returned(lid, policy=policy, repo=repo, path=shadow, note='影子归还考题')
            self.assertEqual(row['event'], str(policy['wiring']['collect_merged_event']))
            self.assertEqual(row['mode'], 'shadow')
            self.assertEqual(row['lease_id'], lid)
            self.assertEqual(row['prev'], sealed['hash'])
            self.assertEqual(row['note'], '影子归还考题')
            rows, problems = lease.load_shadow(shadow, policy)
            self.assertEqual(problems, [], f'归还后影子账红：{problems}')
            states = {L['lease_id']: L for L in lease.shadow_derive(rows, policy, lease.ahead_fn(repo))}
            L = states[lid]
            self.assertEqual(L['state'], 'returned')
            self.assertTrue(L['terminal'])
            token = str(policy['states']['event_state'][str(policy['wiring']['collect_merged_event'])])
            self.assertEqual(token, 'returned')
            with self.assertRaises(lease.LeaseError) as ctx_again:
                lease.shadow_returned(lid, policy=policy, repo=repo, path=shadow)
            self.assertIn('终态', str(ctx_again.exception))
            self.assertEqual(len(shadow.read_text(encoding='utf-8').splitlines()), 2, '重复归还应被拒、不落行')

    def test_41_expired_marks_state_and_releases_branch_and_deposit(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            repo = _git_repo(tmp)
            policy = _policy()
            patched = copy.deepcopy(policy)
            patched['params']['deposit_max_active'] = 1
            shadow = tmp / 'lease-shadow.ndjson'
            sealed = _seal(repo, patched, 'law/exp', shadow, run_id='r-exp')
            with self.assertRaises(lease.LeaseError):
                _seal(repo, patched, 'law/blocked', shadow, run_id='r-block')
            exp_row = lease.shadow_expired(sealed['lease_id'], policy=patched, repo=repo, path=shadow)
            self.assertEqual(exp_row['event'], str(patched['sweep']['expired_event']))
            self.assertEqual(exp_row['mode'], 'shadow')
            rows, problems = lease.load_shadow(shadow, policy)
            self.assertEqual(problems, [])
            states = {L['lease_id']: L for L in lease.shadow_derive(rows, policy, lease.ahead_fn(repo))}
            exp_state = str(policy['states']['event_state'][str(policy['sweep']['expired_event'])])
            self.assertEqual(states[sealed['lease_id']]['state'], exp_state)
            redo = _seal(repo, patched, 'law/exp', shadow, run_id='r-again')
            self.assertTrue(redo['lease_id'])
            with self.assertRaises(lease.LeaseError) as ctx_dup:
                lease.shadow_expired(sealed['lease_id'], policy=patched, repo=repo, path=shadow)
            self.assertIn('到期', str(ctx_dup.exception))

class ShadowPathPriorityTest(_ShadowBase):
    """七：显式 path ＞ SIH_LEASE_SHADOW_PATH（非空）＞ 默认 repo/records/ledger/lease/lease-shadow.ndjson。"""

    def test_50_path_priority_env_explicit_default(self):
        policy = _policy()
        repo = Path('/tmp/lease-shadow-path-probe-repo')
        default = repo / Path(policy['ledger']['path']).with_name(Path(policy['ledger']['path']).stem + '-shadow.ndjson')
        explicit = Path('/tmp/lease-shadow-explicit.ndjson')
        envp = Path('/tmp/lease-shadow-env.ndjson')
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop('SIH_LEASE_SHADOW_PATH', None)
            self.assertEqual(lease.shadow_ledger_path(policy, repo), default)
            self.assertEqual(lease.shadow_ledger_path(policy, repo, explicit), explicit)
            os.environ['SIH_LEASE_SHADOW_PATH'] = str(envp)
            self.assertEqual(lease.shadow_ledger_path(policy, repo), envp)
            self.assertEqual(lease.shadow_ledger_path(policy, repo, explicit), explicit, '显式 path 未压过环境变量')
            os.environ['SIH_LEASE_SHADOW_PATH'] = '   '
            self.assertEqual(lease.shadow_ledger_path(policy, repo), default, '空白环境变量应回退缺省')
            os.environ['SIH_LEASE_SHADOW_PATH'] = ''
            self.assertEqual(lease.shadow_ledger_path(policy, repo), default, '空环境变量应回退缺省')

    def test_51_env_var_drives_seal_and_explicit_overrides(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            repo = _git_repo(tmp)
            policy = _policy()
            envp = tmp / 'env-shadow.ndjson'
            explicit = tmp / 'explicit-shadow.ndjson'
            with mock.patch.dict(os.environ, {'SIH_LEASE_SHADOW_PATH': str(envp)}, clear=False):
                r1 = lease.shadow_seal(branch='law/env', base_commit=_sha(repo, 'master'), holder='g', worktree=str(tmp / 'wt-env'), run_id='r-env', policy=policy, repo=repo)
                self.assertTrue(envp.is_file(), 'SIH_LEASE_SHADOW_PATH 没生效（环境账路未落盘）')
                self.assertFalse(explicit.exists())
                r2 = lease.shadow_seal(branch='law/exp', base_commit=_sha(repo, 'master'), holder='g', worktree=str(tmp / 'wt-exp'), run_id='r-exp', policy=policy, repo=repo, path=explicit)
                self.assertTrue(explicit.is_file(), '显式 path 没生效')
                self.assertEqual(len(envp.read_text(encoding='utf-8').splitlines()), 1, '显式 path 调用污染了环境账路')
                self.assertEqual(len(explicit.read_text(encoding='utf-8').splitlines()), 1)
                self.assertEqual(r1['mode'], 'shadow')
                self.assertEqual(r2['mode'], 'shadow')
                env_rows, env_problems = lease.load_shadow(envp, policy)
                exp_rows, exp_problems = lease.load_shadow(explicit, policy)
                self.assertEqual((env_problems, exp_problems), ([], []))
                self.assertEqual([x['lease_id'] for x in env_rows], [r1['lease_id']])
                self.assertEqual([x['lease_id'] for x in exp_rows], [r2['lease_id']])

class ShadowDoesNotTouchFormalLedgerTest(_ShadowBase):
    """八：影子接口前后正式账字节不变（临时仓夹＋真仓只读比对），不写合成行。"""

    def test_60_formal_ledger_bytes_unchanged_in_sandbox_repo(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            repo = _git_repo(tmp)
            policy = _policy()
            formal = lease.ledger_path(policy, repo)
            formal.parent.mkdir(parents=True, exist_ok=True)
            sentinel = b'{"lease_id":"ls-formal-sentinel","event":"sealed"}\n'
            formal.write_bytes(sentinel)
            before = formal.read_bytes()
            shadow = tmp / 'lease-shadow.ndjson'
            r = lease.shadow_seal(branch='law/iso', base_commit=_sha(repo, 'master'), holder='g', worktree=str(tmp / 'wt'), run_id='r1', policy=policy, repo=repo, path=shadow)
            lease.shadow_returned(r['lease_id'], policy=policy, repo=repo, path=shadow)
            after = formal.read_bytes() if formal.exists() else None
            self.assertEqual(after, before, '影子接口改动了正式租约账字节')
            self.assertEqual(formal.read_bytes(), sentinel)
            self.assertNotEqual(shadow, formal)

    def test_61_real_repo_formal_ledger_bytes_unchanged_and_no_shadow_default_written(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            policy = _policy()
            formal = lease.ledger_path(policy, REPO_ROOT)
            before = formal.read_bytes() if formal.exists() else None
            before_stat = (formal.stat().st_size, formal.stat().st_mtime_ns) if formal.exists() else None
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop('SIH_LEASE_SHADOW_PATH', None)
                shadow_default = lease.shadow_ledger_path(policy, REPO_ROOT)
            default_before = shadow_default.exists()
            shadow = tmp / 'real-shadow.ndjson'
            r = lease.shadow_seal(branch='hygiene/shadow-readonly-probe', base_commit='a' * 40, holder='d', worktree=str(tmp / 'wt-probe'), run_id='probe', policy=policy, repo=REPO_ROOT, path=shadow)
            lease.shadow_returned(r['lease_id'], policy=policy, repo=REPO_ROOT, path=shadow)
            rows, problems = lease.load_shadow(shadow, policy)
            self.assertEqual(problems, [])
            self.assertEqual([x['event'] for x in rows], ['sealed', 'returned'])
            after = formal.read_bytes() if formal.exists() else None
            after_stat = (formal.stat().st_size, formal.stat().st_mtime_ns) if formal.exists() else None
            self.assertEqual(after, before, '影子接口改动了真仓正式租约账字节')
            self.assertEqual(after_stat, before_stat, '影子接口动了真仓正式租约账的 mtime/size')
            self.assertEqual(shadow_default.exists(), default_before, '显式 path 调用不应在真仓写缺省影子账')

class FormalLedgerPathUnchangedTest(_ShadowBase):
    """九：正式租约账读写路径行为不变（沙箱仓真 seal→returned 仍落正式账、链验绿）。"""

    def test_70_formal_seal_and_returned_still_use_formal_ledger(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            repo = _git_repo(tmp)
            policy = _policy()
            formal = lease.ledger_path(policy, repo)
            shadow_default = tmp / 'lease-shadow-untouched.ndjson'
            base = _sha(repo, 'master')
            with mock.patch.dict(os.environ, {'SIH_LEASE_SHADOW_PATH': str(shadow_default)}, clear=False):
                sealed = lease.seal(branch='law/formal-probe', base_commit=base, holder='g', worktree=str(tmp / 'wt-formal'), run_id='run-formal', policy=policy, repo=repo)
                self.assertEqual(sealed['event'], 'sealed')
                self.assertTrue(formal.is_file(), '正式 seal 没落正式账')
                rows, problems = lease.load_ledger(formal, policy)
                self.assertEqual(problems, [])
                self.assertEqual([r['event'] for r in rows], ['sealed'])
                ret = lease.returned(sealed['lease_id'], policy=policy, repo=repo, note='正式归还考题')
                self.assertEqual(ret['event'], 'returned')
                rows, problems = lease.load_ledger(formal, policy)
                self.assertEqual(problems, [])
                self.assertEqual([r['event'] for r in rows], ['sealed', 'returned'])
                self.assertEqual(lease.check_chain(formal, policy), [], '正式账链验红')
                states = {L['lease_id']: L['state'] for L in lease.derive(rows, policy, lease.ahead_fn(repo))}
                self.assertEqual(states[sealed['lease_id']], 'returned')
                self.assertFalse(shadow_default.exists(), '正式 seal 不该写影子账')

if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

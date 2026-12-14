"""仓务总台薄壳自测（搬后布局）：单子进信封出／名册门／两副面孔／退码域。

落位：``toolkit/devices/cli/tests/unit/``（cli 设备＝入口面家族；归 owner 行见归属表）。
口径同 v3 自测：验形八负例＋未知键宽容＋名册门＋两副面孔同构＋退码域＋
``face=api`` 缺栏按定死文案拒（名册现在没有 import_name／entry 栏——补栏是另一笔）。
"""
from __future__ import annotations
import desk_wake as _wake
import json
import subprocess
import pathlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
REPO = _wake.project_dir(Path(__file__))
import pathreg
import desk_gateway as dg
PROJECT = str(REPO)

def spec(**over):
    base = {'tool': 'sih', 'payload': {'project_dir': PROJECT}, 'face': 'cli', 'cli': {'argv': ['sih']}}
    base.update(over)
    return base

class _FakeProc:
    """替身子进程：形状够 ``_run_job`` 用（不真起进程，只记实参）。

    R40-W5-deskb：总台起子进程改 ``Popen(start_new_session=True)``（作业自成进程组），
    ``subprocess.run`` 不再是起进程的那一面——两例的替身目标随之从 run 换成 Popen；
    断言内容不变（env／cwd 到子进程），另加「必须自成进程组」「超时档传到底」。
    """

    def __init__(self, argv, **kwargs):
        self.argv = argv
        self.args = argv
        self.kwargs = kwargs
        self.pid = 2147480000          # 不存在的 pid：不收尾、不误判活组
        self.returncode = 0
        self.timeouts = []

    def communicate(self, input=None, timeout=None):
        self.timeouts.append(timeout)
        return '{"status": "ok"}\n', ''

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def poll(self):
        return self.returncode

    def kill(self):
        self.returncode = -9

class SpecShapeTest(unittest.TestCase):

    def test_not_dict(self):
        self.assertTrue(dg.call(['tool'])['reason'].startswith('调用单须为 dict'))

    def test_missing_tool(self):
        self.assertEqual(dg.call({'payload': {'project_dir': PROJECT}})['reason'], dg.MSG_TOOL_MISSING)

    def test_missing_payload(self):
        self.assertEqual(dg.call({'tool': 'sih'})['reason'], dg.MSG_PAYLOAD_MISSING)

    def test_bad_face(self):
        self.assertTrue(dg.call(spec(face='socket'))['reason'].startswith('face 给了不认识的值'))

    def test_missing_project_dir(self):
        self.assertEqual(dg.call(spec(payload={}))['reason'], dg.MSG_PROJDIR_MISSING)

    def test_cli_argv_bad(self):
        self.assertEqual(dg.call(spec(cli={'argv': 'x'}))['reason'], dg.MSG_CLI_ARGV_BAD)
        self.assertEqual(dg.call(spec(cli={'argv': ['a', 1]}))['reason'], dg.MSG_CLI_ARGV_BAD)
        self.assertEqual(dg.call(spec(cli={'argv': []}))['status'], 'ok')

    def test_cli_env_bad(self):
        self.assertEqual(dg.call(spec(cli={'argv': ['sih'], 'env': {'K': 1}}))['reason'], dg.MSG_CLI_ENV_BAD)

    def test_cli_timeout_bad(self):
        self.assertEqual(dg.call(spec(cli={'argv': ['sih'], 'timeout': 0}))['reason'], dg.MSG_CLI_TIMEOUT_BAD)

    def test_face_cli_without_cli_pkg(self):
        env = dg.call({'tool': 'sih', 'payload': {'project_dir': PROJECT}, 'face': 'cli'})
        self.assertEqual(env['reason'], dg.MSG_CLI_MISSING)

    def test_unknown_keys_tolerated(self):
        env = dg.call(spec(extra_key=1))
        self.assertEqual(env['status'], 'ok')
        self.assertEqual(env['device_exit_code'], 0)

class RosterTest(unittest.TestCase):

    def test_unknown_device(self):
        env = dg.call(spec(tool='no-such-device'))
        self.assertEqual(env['reason'], '台账无名册：no-such-device——先点名')
        self.assertIn('未登记命令', env['detail'])
        self.assertEqual(dg.relay_exit(env), 2)

    def test_roster_override_broken(self):
        env = dg.call(spec(registry=str(REPO / 'no' / 'such.toml')))
        self.assertTrue(env['reason'].startswith('名册不合写法：'))

class DispatchTest(unittest.TestCase):

    def test_cli_face_runs_device(self):
        env = dg.call(spec())
        self.assertEqual(env['status'], 'ok')
        self.assertEqual(env['route'], 'cli')
        self.assertEqual(env['device_exit_code'], 0)
        self.assertEqual(env['device_envelope']['tool'], 'sih')

    def test_env_and_cwd_reach_child(self):
        fake = _FakeProc(['x'])
        with mock.patch.object(dg.subprocess, 'Popen', return_value=fake) as popen:
            dg.call(spec(cli={'argv': ['--x'], 'env': {'SIH_LEDGER_HOME': '/sandbox'}}))
        job_calls = [call for call in popen.call_args_list if call[1].get('cwd')]
        self.assertEqual(len(job_calls), 1, '起作业的子进程恰一只')
        argv, kwargs = job_calls[0][0][0], job_calls[0][1]
        self.assertEqual(kwargs['cwd'], PROJECT)
        self.assertEqual(kwargs['env']['SIH_LEDGER_HOME'], '/sandbox')
        self.assertEqual(argv[1], '-c')
        self.assertTrue(str(argv[3]).endswith('sih.py'), argv)
        self.assertIs(kwargs['start_new_session'], True)     # 作业自成进程组

    def test_api_face_calls_sih_entry(self):
        env = dg.call(spec(face='api', payload={'project_dir': PROJECT, 'argv': []}))
        self.assertEqual(env['status'], 'ok')
        self.assertEqual(env['route'], 'api')
        self.assertIsInstance(env['device_envelope'], dict)

class ExitDomainTest(unittest.TestCase):

    def _env(self, status, device_status=None):
        return {'status': status, 'device_envelope': None if device_status is None else {'status': device_status}}

    def test_domain(self):
        self.assertEqual(dg.relay_exit(self._env('ok', 'ok')), 0)
        self.assertEqual(dg.relay_exit(self._env('ok', 'reject')), 1)
        self.assertEqual(dg.relay_exit(self._env('error')), 2)
        self.assertEqual(dg.relay_exit({'status': 'ok', 'device_exit_code': 2, 'device_envelope': {'status': 'usage'}}), 3)
        self.assertEqual(dg.relay_exit({'status': 'ok', 'device_exit_code': 0, 'device_envelope': {'status': 'usage'}}), 0)
        self.assertEqual(dg.relay_exit('not-a-dict'), 2)

class TwoFacesTest(unittest.TestCase):

    def _cli(self, spec_doc):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / 'spec.json'
            path.write_text(json.dumps(spec_doc, ensure_ascii=False), encoding='utf-8')
            return subprocess.run([sys.executable, str(Path(dg.__file__)), 'call', str(path)], cwd=PROJECT, capture_output=True, text=True, timeout=300)

    def test_same_envelope_and_exit_ok(self):
        proc = self._cli(spec())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        envelope = dg._last_json(proc.stdout)
        api = dg.call(spec())
        self.assertEqual(set(envelope), set(api))
        self.assertEqual(envelope['device_envelope'], api['device_envelope'])

    def test_exit_two_unknown_roster(self):
        self.assertEqual(self._cli(spec(tool='no-such-device')).returncode, 2)

    def test_exit_three_device_usage(self):
        self.assertEqual(self._cli(spec(cli={'argv': ['no-such-command']})).returncode, 3)

    def test_exit_one_device_reject(self):
        proc = self._cli(spec(tool='models', cli={'argv': ['list']}))
        self.assertEqual(proc.returncode, 1, proc.stderr)

class AtexitRegressionTest(unittest.TestCase):
    """2026-12-13 R40-o3：脚本模式早退后退出钩子不得引用未定义名（d3dd6631 的回归例）。

    复现条件：`python3 desk_gateway.py` 无参 → 在 `if __name__ == "__main__"` 处 `sys.exit` 早退，
    模块尾部（沙盒定义 `_KEEP_SANDBOXES`／`cleanup_test_ledgers`）尚未求值；进程退出时 atexit
    兜底若直接引用它们即抛 NameError（旧实现）。退出钩子须从 globals() 取、取不到即跳过。
    """

    def test_script_early_exit_has_no_atexit_nameerror(self):
        proc = subprocess.run([sys.executable, str(Path(dg.__file__))],
                              cwd=PROJECT, capture_output=True, text=True, timeout=300)
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertNotIn('NameError', proc.stderr, proc.stderr)
        self.assertNotIn('Exception ignored', proc.stderr, proc.stderr)

class WakeContextTest(unittest.TestCase):
    """唤醒面：唤醒态可取值；未唤醒失败关闭（与 v3 同一口径）。"""

    def test_asleep_fails_closed(self):
        import desk_wake
        desk_wake.asleep()
        with self.assertRaises(desk_wake.WakeError):
            desk_wake.path('core_law')
        desk_wake.wake(project_dir=REPO, paths=pathreg.Registry(REPO))
        self.assertEqual(desk_wake.path('core_law').name, 'law')

class ApiFaceTest(unittest.TestCase):
    """face=api 真通：同进程按**包名**导入入口、经单子调、拿回信封（5 台设备）。"""
    DEVICES = ('four-numbers', 'terms', 'plate-map', 'bench', 'bench-report')

    def test_api_face_calls_devices(self):
        seen = []
        for name in self.DEVICES:
            env = dg.call({'tool': name, 'face': 'api', 'payload': {'project_dir': PROJECT, 'argv': []}})
            self.assertEqual(env['status'], 'ok', (name, env.get('reason')))
            self.assertEqual(env['route'], 'api')
            seen.append(name)
        # 覆盖 bench 里两台（bench／bench-report）＋三台基础件
        self.assertIn('bench', seen)
        self.assertIn('bench-report', seen)
        self.assertEqual(len(seen), 5)

    def test_api_face_rejects_unknown_tool(self):
        env = dg.call({'tool': 'no-such-device', 'face': 'api', 'payload': {'project_dir': PROJECT, 'argv': []}})
        self.assertEqual(env['status'], 'error')
        self.assertIn('台账无名册', env['reason'])
class TestLedgerSandbox(unittest.TestCase):
    """R175 测试账本·总台侧：沙盒六条约束＋跑测器按 __wake__ 递账本。"""

    def test_make_test_ledger_six_constraints(self):
        import desk_wake
        made = dg.make_test_ledger(REPO)
        ctx = made['ctx']
        self.assertEqual(set(ctx), set(desk_wake.LEDGER_CTX_KEYS))
        self.assertNotEqual(ctx['page_root'], ctx['db_path'])
        for key in ('page_root', 'db_path'):
            p = pathlib.Path(ctx[key])
            self.assertFalse(str(p).startswith(str(REPO)), key)      # 树外
            self.assertFalse(p.is_symlink(), key)
        for node in pathlib.Path(ctx['page_root']).parents:          # 父链无符号链接
            self.assertFalse(node.is_symlink(), str(node))
        self.assertNotIn('SIH_LEDGER_WRITE_AUTHORIZED', made['env'])
        ticket = json.loads(made['env']['SIH_LEDGER_MODE_SESSION'])
        self.assertTrue(str(ticket['by']).startswith('sim-'))
        self.assertNotEqual(ticket['read_mode'], '')

    def test_runner_sandbox_patch(self):
        import runtime_tests as rt
        file = _wake.rel('tests', 'unit', 'test_accept_env.py')
        patch, why = rt._ledger_child_env(file)
        self.assertEqual(why, '')
        for key in ('SIH_LEDGER_HOME', 'SIH_LEDGER_DB', 'SIH_LEDGER_MODE_SESSION'):
            self.assertTrue(patch.get(key))
        self.assertTrue(str(patch['SIH_LEDGER_HOME']).find(str(REPO)) != 0)
        self.assertIn('SIH_DESK_LEDGER', patch)

    def test_runner_none_clears_env(self):
        import runtime_tests as rt
        original = rt._wake_decl
        rt._wake_decl = lambda rel: ({'tool': 'runtime-tests', 'ledger': 'none'}, '')
        try:
            patch, why = rt._ledger_child_env('engine/runtime/tests/unit/test_accept_env.py')
        finally:
            rt._wake_decl = original
        self.assertEqual(why, '')
        for key in ('SIH_LEDGER_HOME', 'SIH_LEDGER_DB', 'SIH_LEDGER_MODE_SESSION'):
            self.assertIsNone(patch[key])

    def test_runner_missing_wake_is_violation(self):
        import runtime_tests as rt
        original = rt._wake_decl
        rt._wake_decl = lambda rel: (None, '违例：缺 __wake__（测试参数不自包含）')
        try:
            patch, why = rt._ledger_child_env('engine/runtime/tests/unit/test_accept_env.py')
        finally:
            rt._wake_decl = original
        self.assertEqual(patch, {})
        self.assertIn('违例', why)

    def test_runner_bad_ledger_value_is_violation(self):
        import runtime_tests as rt
        original = rt._wake_decl
        rt._wake_decl = lambda rel: ({'ledger': 'prod'}, '')
        try:
            patch, why = rt._ledger_child_env('engine/runtime/tests/unit/test_accept_env.py')
        finally:
            rt._wake_decl = original
        self.assertEqual(patch, {})
        self.assertIn('闭集', why)


class TestLedgerScrub(unittest.TestCase):
    """B-15b：继承旗清洗／sim 票＋真时刻／拒建不留盘。"""

    FLAGS = ('SIH_LEDGER_WRITE_AUTHORIZED', 'SIH_LEDGER_WRITER_REHEARSAL',
             'SIH_LEDGER_CUTOVER_AUTHORIZED', 'SIH_SIGNOFF_PAGE_READ',
             'SIH_PAGE_LEDGER', 'SIH_SIGNOFF_PAGE_LEDGER')

    def setUp(self):
        import os as _os
        self._saved = {k: _os.environ.get(k) for k in self.FLAGS}
        for i, k in enumerate(self.FLAGS):
            _os.environ[k] = str(i + 1)
        _os.environ['SIH_DESK_TICKET'] = 'outer-ticket'

    def tearDown(self):
        import os as _os
        for k, v in self._saved.items():
            if v is None:
                _os.environ.pop(k, None)
            else:
                _os.environ[k] = v
        _os.environ.pop('SIH_DESK_TICKET', None)

    def _child_env(self, ledger):
        import os as _os
        import runtime_tests as rt
        original = rt._wake_decl
        rt._wake_decl = lambda rel: ({'tool': 'runtime-tests', 'ledger': ledger}, '')
        try:
            patch, why = rt._ledger_child_env('engine/runtime/tests/unit/test_accept_env.py')
        finally:
            rt._wake_decl = original
        self.assertEqual(why, '')
        base = rt._scrub_ledger_env(dict(_os.environ))
        return rt._apply_patch(base, patch)

    def test_sandbox_scrubs_inherited_flags(self):
        env = self._child_env('sandbox')
        for name in self.FLAGS:
            self.assertNotIn(name, env, name)
        self.assertNotEqual(env.get('SIH_DESK_TICKET'), 'outer-ticket')
        for name in ('SIH_LEDGER_HOME', 'SIH_LEDGER_DB', 'SIH_LEDGER_MODE_SESSION'):
            self.assertIn(name, env, name)

    def test_none_scrubs_inherited_flags(self):
        env = self._child_env('none')
        for name in self.FLAGS + ('SIH_DESK_TICKET', 'SIH_LEDGER_HOME',
                                  'SIH_LEDGER_DB', 'SIH_LEDGER_MODE_SESSION'):
            self.assertNotIn(name, env, name)

    def test_ticket_is_sim_and_real_time(self):
        import json as _json
        made = dg.make_test_ledger(REPO)
        ticket = _json.loads(made['env']['SIH_LEDGER_MODE_SESSION'])
        self.assertTrue(str(ticket['by']).startswith('sim-'))
        self.assertTrue(str(ticket['ticket']).startswith('sim-'))
        self.assertNotIn('sim-sim', str(ticket['by']))          # 单一前缀
        self.assertEqual(str(ticket['ticket']), 'sim-runner')
        self.assertRegex(str(ticket['at']), r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$')
        self.assertNotEqual(ticket['at'], '2026-12-09T00:00:00Z')

    def test_refusal_leaves_no_directory(self):
        import glob as _glob
        import os as _os
        import page_ledger.pairing as pairing
        tempdir = _os.environ.get('TMPDIR', '/tmp')
        before = set(_glob.glob(_os.path.join(tempdir, 'sih-test-ledger-*')))
        original = pairing.is_production_root
        pairing.is_production_root = lambda policy, path: True
        try:
            with self.assertRaises(dg.DeskError):
                dg.make_test_ledger(REPO)
        finally:
            pairing.is_production_root = original
        after = set(_glob.glob(_os.path.join(tempdir, 'sih-test-ledger-*')))
        self.assertEqual(after - before, set())


class TestLedgerTicketDelivery(unittest.TestCase):
    """B-15c：票的 id 串走 SIH_DESK_TICKET；登记面读不出＝该件记红。"""

    def test_child_patch_carries_ticket_id_only(self):
        import runtime_tests as rt
        original = rt._wake_decl
        rt._wake_decl = lambda rel: ({'tool': 'runtime-tests', 'ledger': 'sandbox'}, '')
        try:
            patch, why = rt._ledger_child_env('engine/runtime/tests/unit/test_accept_env.py')
        finally:
            rt._wake_decl = original
        self.assertEqual(why, '')
        self.assertEqual(patch['SIH_DESK_TICKET'], 'sim-runner')
        self.assertNotIn('{', str(patch['SIH_DESK_TICKET']))     # 不是整张票的 JSON
        self.assertIn('page_root', patch['SIH_DESK_LEDGER'])

    def test_registry_unreadable_is_violation(self):
        import runtime_tests as rt
        original = rt._ledger_env_names

        def boom():
            raise rt.LedgerEnvError('登记面读不出（core/paths.toml）：测试替身')
        rt._ledger_env_names = boom
        try:
            patch, why = rt._ledger_child_env('engine/runtime/tests/unit/test_accept_env.py')
        finally:
            rt._ledger_env_names = original
        self.assertEqual(patch, {})
        self.assertIn('违例', why)
        self.assertIn('登记面读不出', why)


class SpawnFaceTest(unittest.TestCase):
    """器件子进程面（`spawn`）：总台在子进程里现建唤醒上下文——四型目标＋失败关闭。"""

    def _child_file(self, body: str) -> str:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / 'child.py'
            path.write_text(body, encoding='utf-8')
            res = dg.spawn({'file': str(path)})
        return res

    def test_spawn_file_child_gets_wake_context(self):
        """按件位起：子进程里 `_wake.project_dir()` 拿得到值（＝子进程是醒的）。"""
        res = self._child_file("import desk_wake\nfrom pathlib import Path\n"
                               "print('AWAKE', desk_wake.project_dir(Path(__file__)))\n")
        self.assertEqual(res['status'], 'ok', res.get('reason'))
        self.assertEqual(res['device_exit_code'], 0)
        out = (res.get('streams') or {}).get('stdout', '')
        self.assertIn('AWAKE', out)
        self.assertIn(str(REPO), out)

    def test_spawn_module_child_runs_module(self):
        """按模块名起：模块真跑（`this` 打印禅语——确定性读数）。"""
        res = dg.spawn({'module': 'this'})
        self.assertEqual(res['status'], 'ok', res.get('reason'))
        self.assertEqual(res['device_exit_code'], 0)
        self.assertIn('Zen of Python', (res.get('streams') or {}).get('stdout', ''))

    def test_spawn_code_child_runs_code(self):
        """按源码起：内联码真跑。"""
        res = dg.spawn({'code': "print('SPAWN-CODE-OK', 1 + 1)"})
        self.assertEqual(res['status'], 'ok', res.get('reason'))
        self.assertEqual(res['device_exit_code'], 0)
        self.assertIn('SPAWN-CODE-OK', (res.get('streams') or {}).get('stdout', ''))

    def test_spawn_tool_routes_by_roster(self):
        """按名册名起：走名册取入口件（`sih` 转发面）。"""
        res = dg.spawn({'tool': 'sih', 'argv': []})
        self.assertEqual(res['status'], 'ok', res.get('reason'))
        self.assertEqual(res['device_exit_code'], 0)
        self.assertEqual(res['device_envelope']['tool'], 'sih')

    def test_spawn_env_reaches_child_and_none_deletes(self):
        """env：给了就到；值为 None＝从子进程环境里删掉。"""
        res = dg.spawn({'code': "import os\nprint('SEEN', os.environ.get('SIH_SPAWN_PROBE', '-'))\n",
                        'env': {'SIH_SPAWN_PROBE': 'yes', 'PATH': None}})
        self.assertEqual(res['device_exit_code'], 0)
        self.assertIn('SEEN yes', (res.get('streams') or {}).get('stdout', ''))

    def test_spawn_cwd_reaches_child(self):
        """cwd：子进程的工作目录照给的。"""
        with tempfile.TemporaryDirectory() as td:
            res = dg.spawn({'code': "import os\nprint('CWD', os.getcwd())\n", 'cwd': td})
        self.assertEqual(res['device_exit_code'], 0)
        self.assertIn('CWD', (res.get('streams') or {}).get('stdout', ''))

    def test_spawn_shape_failures_are_refused(self):
        """验形：目标恰一个／argv／env／timeout 各有定死文案。"""
        self.assertEqual(dg.spawn({})['reason'], dg.MSG_SPAWN_NO_TARGET)
        self.assertEqual(dg.spawn({'file': 'x', 'code': 'y'})['reason'], dg.MSG_SPAWN_MULTI_TARGET)
        self.assertEqual(dg.spawn({'file': 'x', 'argv': 'no'})['reason'], dg.MSG_SPAWN_ARGV_BAD)
        self.assertEqual(dg.spawn({'file': 'x', 'env': {'K': 1}})['reason'], dg.MSG_SPAWN_ENV_BAD)
        self.assertEqual(dg.spawn({'file': 'x', 'timeout': 0})['reason'], dg.MSG_SPAWN_TIMEOUT_BAD)
        self.assertEqual(dg.spawn({'file': '/no/such/file.py'})['reason'],
                         dg.MSG_SPAWN_FILE_MISSING % '/no/such/file.py')

    def test_spawn_unwoken_process_fails_closed(self):
        """没醒不许取仓根：失败关闭（不给「没唤醒也能取仓根」留口子）。"""
        import desk_wake
        desk_wake.asleep()
        try:
            res = dg.spawn({'file': '/etc/hosts'})
        finally:
            desk_wake.wake(project_dir=REPO, paths=pathreg.Registry(REPO))
        self.assertEqual(res['status'], 'error')
        self.assertEqual(res['reason'], dg.MSG_SPAWN_NOT_AWOKEN)


class TimeoutCapTest(unittest.TestCase):
    """R217：总台的**超时上限**＝1800 秒（门跑测器明写的那个数）。

    旧口径上限 300 会**悄悄截住**调用方的意图（截成 300 跑，调用方看不出）；
    新口径：上限提到 1800，且**请求超上限时明拒**（回执里写清上限是多少），
    不悄悄截。cli 面（名册五键调用单）与 spawn 面（器件子进程面）同口径。
    """

    def test_timeout_at_cap_is_accepted(self):
        """请求 1800（恰在上限）照过——递给作业的等待上限就是 1800，没被截。"""
        fake = _FakeProc(['x'])
        with mock.patch.object(dg.subprocess, 'Popen', return_value=fake):
            env = dg.call(spec(cli={'argv': ['--x'], 'timeout': dg.TIMEOUT_CAP}))
        self.assertEqual(env['status'], 'ok')
        self.assertIn(dg.TIMEOUT_CAP, fake.timeouts)
        self.assertEqual(max(fake.timeouts), dg.TIMEOUT_CAP)
        # spawn 面同口径：1800 照过
        fake2 = _FakeProc(['x'])
        with mock.patch.object(dg.subprocess, 'Popen', return_value=fake2):
            res = dg.spawn({'file': str(Path(dg.__file__)), 'timeout': dg.TIMEOUT_CAP})
        self.assertEqual(res['status'], 'ok')
        self.assertIn(dg.TIMEOUT_CAP, fake2.timeouts)

    def test_timeout_over_cap_is_refused(self):
        """请求超上限**明拒**：回执的 reason 写清请求值与上限值，不悄悄截。"""
        over = dg.TIMEOUT_CAP + 1
        env = dg.call(spec(cli={'argv': ['--x'], 'timeout': over}))
        self.assertEqual(env['status'], 'error')
        self.assertEqual(env['reason'],
                         dg.MSG_TIMEOUT_OVER_CAP % (float(over), dg.TIMEOUT_CAP))
        self.assertIn(str(int(dg.TIMEOUT_CAP)), env['reason'])
        # spawn 面同口径：超上限也明拒
        res = dg.spawn({'file': str(Path(dg.__file__)), 'timeout': over})
        self.assertEqual(res['status'], 'error')
        self.assertEqual(res['reason'],
                         dg.MSG_TIMEOUT_OVER_CAP % (float(over), dg.TIMEOUT_CAP))


class _HelpProc:
    """替身子进程：按给定 stdout／stderr／退码回——测「问怎么用」归一化（不真起进程）。"""

    def __init__(self, stdout='', stderr='', returncode=0):
        self.argv = []
        self.args = []
        self.kwargs = {}
        self.pid = 2147480000          # 不存在的 pid：不收尾、不误判活组
        self.returncode = returncode
        self.timeouts = []
        self._stdout = stdout
        self._stderr = stderr

    def communicate(self, input=None, timeout=None):
        self.timeouts.append(timeout)
        return self._stdout, self._stderr

    def poll(self):
        return self.returncode

    def kill(self):
        self.returncode = -9

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


class HelpNormalizationTest(unittest.TestCase):
    """甲-4 第二步：argv 恰为 ``--help``／``-h`` 时总台归一化，各台仍答各家的。

    归一化口径：设备退码 0／2 且有输出 → 信封 status=ok、退码按 0 报、用法文本原样进
    ``help`` 键；真出错（退码既非 0 也非 2，或输出为空）不装成功——退码照实透传，
    relay 记设备侧错（3）。混参与非「问怎么用」的调用一律不动。
    """

    #: 非 help 调用的信封键集（本 spec 未给 return_streams，故无 streams 键；
    #: 无 help 键——逐键同改前既有形状）。
    _ENV_KEYS = {'tool', 'version', 'status', 'device', 'route', 'device_exit_code',
                 'device_envelope', 'detail', 'observe_duration', 'observe_timed_out',
                 'observe_stdout_tail', 'observe_stderr_tail', 'job_id', 'slot'}

    def _call_help(self, proc, argv=('--help',)):
        with mock.patch.object(dg.subprocess, 'Popen', return_value=proc):
            return dg.call(spec(cli={'argv': list(argv)}))

    def test_rc2_with_usage_is_normalized(self):
        """负例①：设备回用法、退码 2 → 总台回 ok、按 0、help 键有文本。"""
        proc = _HelpProc(stdout='usage: foo [--bar]\n', returncode=2)
        env = self._call_help(proc)
        self.assertEqual(env['status'], 'ok')
        self.assertEqual(env['device_exit_code'], 0)
        self.assertEqual(env['help'], 'usage: foo [--bar]\n')
        self.assertEqual(dg.relay_exit(env), 0)

    def test_rc0_with_text_is_normalized(self):
        """负例②：设备退码 0 → 同上（-h 同款）。"""
        proc = _HelpProc(stdout='  -h, --help  show this help message and exit\n', returncode=0)
        env = self._call_help(proc, argv=('-h',))
        self.assertEqual(env['status'], 'ok')
        self.assertEqual(env['device_exit_code'], 0)
        self.assertEqual(env['help'], '  -h, --help  show this help message and exit\n')
        self.assertEqual(dg.relay_exit(env), 0)

    def test_crash_is_device_side_error_not_faked(self):
        """负例③：设备崩了（退码 1、无用法）→ 仍回设备侧错，不装成功。"""
        proc = _HelpProc(stdout='', stderr='boom\n', returncode=1)
        env = self._call_help(proc)
        self.assertEqual(env['status'], 'ok')
        self.assertEqual(env['device_exit_code'], 1)
        self.assertNotIn('help', env)
        self.assertEqual(dg.relay_exit(env), 3)      # 设备侧错透传

    def test_empty_output_clean_rc_is_not_faked(self):
        """空输出（退码 0）也不装成功：明报设备答 --help 却无输出。"""
        proc = _HelpProc(stdout='', stderr='', returncode=0)
        env = self._call_help(proc)
        self.assertEqual(env['status'], 'error')
        self.assertEqual(env['reason'], dg.MSG_HELP_EMPTY)
        self.assertNotIn('help', env)

    def test_mixed_argv_untouched(self):
        """负例④：混参 → 与改前同码（不归一化、无 help 键）。"""
        proc = _HelpProc(stdout='usage: foo\n', returncode=2)
        env = self._call_help(proc, argv=('--list', '--help'))
        self.assertEqual(env['status'], 'ok')
        self.assertEqual(env['device_exit_code'], 2)
        self.assertNotIn('help', env)
        self.assertEqual(dg.relay_exit(env), 3)      # 改前同码

    def test_non_help_envelope_keys_unchanged(self):
        """负例⑤：不是「问怎么用」的调用 → 信封与改前逐键相同（无 help 键）。"""
        proc = _HelpProc(stdout='{"tool":"x"}\n', returncode=0)
        with mock.patch.object(dg.subprocess, 'Popen', return_value=proc):
            env = dg.call(spec(cli={'argv': ['list']}))
        self.assertEqual(set(env), self._ENV_KEYS)
        self.assertEqual(env['status'], 'ok')
        self.assertEqual(env['device_exit_code'], 0)


if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

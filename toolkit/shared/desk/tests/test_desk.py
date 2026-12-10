"""desk 门面自测（共享标准库自测，非重测试家族）。

跑法（导入环境由命令/runner 给，不在本文件改 sys.path）：
    python3 -m unittest discover -s <desk 自测目录> -p test_desk.py
（导入位＝仓根＋设备源码面键＋desk 与 pathreg 的共享库键；由命令环境构造。）
"""
from __future__ import annotations
import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
import desk
import cli_registry
import pathreg
import desk_gateway as _desk

class DeskTest(unittest.TestCase):

    def test_root_forwards_boot(self):
        self.assertEqual(str(desk.root()), str(desk.paths.get('repo_root')))

    def test_paths_handle_resolves_key(self):
        self.assertEqual(desk.paths.get('tests'), desk.paths.root / desk.paths.rel('tests'))
        self.assertTrue(desk.paths.get('tests').is_dir())
        self.assertTrue(desk.paths.registry_path.is_file())

    def test_tool_returns_command_handle(self):
        handle = desk.tool('feedback')
        self.assertEqual(handle['name'], 'feedback')
        self.assertTrue(handle['path'].is_file())
        self.assertTrue(handle['interpreter'])

    def test_call_runs_registered_command(self):
        """按名跑注册命令 → 退出码 0＋末行回执（tool=feedback）。

        器件子进程一律经总台起（唤醒上下文由总台在子进程里现建）。共享门面
        ``desk.call`` 那条旧路绕开总台（子进程拿不到唤醒上下文），要改它属产品码
        （本单只列不改）。
        """
        res = _desk.spawn({'tool': 'feedback', 'argv': ['list']})
        stdout = (res.get('streams') or {}).get('stdout', '') or ''
        stderr = (res.get('streams') or {}).get('stderr', '') or ''
        self.assertEqual(res.get('device_exit_code'), 0, stderr)
        last = [ln for ln in stdout.splitlines() if ln.strip()]
        self.assertTrue(last, '设备无回执行')
        payload = json.loads(last[-1])
        self.assertIsInstance(payload, dict)
        self.assertEqual(payload['tool'], 'feedback')

    def test_unknown_tool_fails_closed(self):
        with self.assertRaises(SystemExit):
            desk.tool('no-such-device')

    def test_runner_builds_import_env_for_nested_device_dir(self):
        """动态反例（更正三第 7 条／更正四：沙箱一律 tempfile，键用环境变量覆盖指过去）。

        做法：沙箱里把设备目录放成「不直接挂仓根顶层」的深层位，用环境变量覆盖
        设备源码面键（SIH_TOOLKIT_ROOT）指过去；清单里那条自测件 import 的探针
        模块只住沙箱设备目录。若 subprocess 的导入面不是 runner 现搭的（比如被外层
        调 PYTHONPATH 顺手捎进来），本用例就该红。测试面也用环境变量（SIH_TESTS_ROOT）
        指到 tempfile 沙箱，不往已跟踪测试目录写临时件；件跑完即删，不进仓。
        """
        root = desk.root()
        self.assertIsNone(importlib.util.find_spec('desk_import_env_probe'))
        with tempfile.TemporaryDirectory(dir=str(root), prefix='.testkit-dyn-') as tds:
            sandbox = Path(tds)
            nested = sandbox / 'nested' / 'deeper' / 'devices'
            nested.mkdir(parents=True)
            (nested / 'desk_import_env_probe.py').write_text("MARKER = 'sandbox-only'\n", encoding='utf-8')
            test_home = sandbox / 'testhome'
            test_home.mkdir()
            test_name = 'test_zz_desk_import_env_probe.py'
            (test_home / test_name).write_text("import unittest\nimport desk_import_env_probe\nclass Probe(unittest.TestCase):\n    def test_marker(self):\n        self.assertEqual(desk_import_env_probe.MARKER, 'sandbox-only')\n__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}\n", encoding='utf-8')
            rel = desk.paths.rel('tests', test_name)
            # 合成件的归属行（R209：家由归属表说了算）——沙箱配置位经 SIH_RUNTIME_TESTS_CONFIG 覆盖。
            cfg = sandbox / 'cfg'
            cfg.mkdir()
            (cfg / 'ownership.csv').write_text('path,owner,kind,import_keys\n' + f'{rel},runtime/sihruntime,unit,\n', encoding='utf-8')
            manifest = sandbox / 'manifest.json'
            manifest.write_text(json.dumps({'files': [rel], 'entries': {rel: {'owner': 'runtime-tests', 'kind': 'unit', 'import_keys': ['toolkit_devices']}}}), encoding='utf-8')
            env = {'SIH_TOOLKIT_ROOT': str(nested), 'SIH_TESTS_ROOT': str(test_home), 'SIH_RUNTIME_TESTS_CONFIG': str(cfg), 'PYTHONDONTWRITEBYTECODE': '1'}
            res = _desk.spawn({'tool': 'runtime-tests', 'argv': ['--run-manifest', str(manifest)], 'env': env, 'cwd': str(root), 'timeout': 300})
            self.assertEqual(res.get('status'), 'ok', res.get('reason'))
            stdout = (res.get('streams') or {}).get('stdout', '') or ''
            stderr = (res.get('streams') or {}).get('stderr', '') or ''
            self.assertEqual(int(res.get('device_exit_code') or 0), 0, stdout + stderr)
            last = [ln for ln in stdout.splitlines() if ln.strip()][-1]
            doc = json.loads(last)
            self.assertEqual(doc['status'], 'ok')
            self.assertEqual(doc['detail']['cases'], 1)

class CliRegistryLoadTest(unittest.TestCase):
    """注册表失败路径：缺 [registry].ruling 必须进问题清单，不许崩栈（更正五第 2 条）。"""

    def test_missing_registry_ruling_is_problem_not_crash(self):
        with tempfile.TemporaryDirectory() as tds:
            path = Path(tds) / 'cli-registry.toml'
            path.write_text('[[cli]]\nname = "demo"\npath = "demo.py"\nusage = "demo"\nin_gates = false\n', encoding='utf-8')
            rows, problems = cli_registry.load(path)
            self.assertEqual(len(rows), 1)
            self.assertTrue(any(('[registry].ruling 缺' in p for p in problems)), problems)

class CliRegistryLocateTest(unittest.TestCase):
    """``locate`` 按登记串解析（``resolve_declared``）：对不上任何键即红，不许静默回退。

    负例（路丙①）：注册表里写一个对不上任何键的 ``path`` → ``locate`` 报红
    （不是悄悄退回「按仓根相对串直接拼」那种旧办法）。
    """

    def _sandbox(self, tds: str, registry_path: str) -> Path:
        """搭一间带自定义注册表的沙箱仓（注册表 path 栏＝待验的那一串）。

        登记表相对位由 pathreg 库给出（它自己认这个位）——本件不手拼路径字面。
        """
        root = Path(tds)
        (root / 'alpha' / 'beta').mkdir(parents=True)
        table = root / pathreg.REGISTRY_REL
        table.parent.mkdir(parents=True, exist_ok=True)
        table.write_text('schema = "test/minimal-paths@1"\n\n[[paths]]\nid = "core_law"\nkind = "directory"\ncurrent = "alpha/beta"\nenv = "SIH_CORE_LAW"\non_missing = "fail"\n', encoding='utf-8')
        (root / 'alpha' / 'beta' / 'cli-registry.toml').write_text(f'[registry]\nruling = "test/cli-registry"\n\n[[cli]]\nname = "demo"\npath = "{registry_path}"\nusage = "demo"\nin_gates = false\n', encoding='utf-8')
        return root

    def test_unregistered_path_is_red_not_silent_fallback(self):
        with tempfile.TemporaryDirectory() as tds:
            root = self._sandbox(tds, 'no/such/registered/key.py')
            with self.assertRaises(SystemExit) as ctx:
                cli_registry.locate('demo', root=root)
            self.assertIn('对不上逻辑键', str(ctx.exception))

    def test_registered_path_resolves(self):
        """正例：登记串对上键 → locate 给得出句柄（对照负例）。"""
        with tempfile.TemporaryDirectory() as tds:
            root = self._sandbox(tds, 'alpha/beta/demo.py')
            (root / 'alpha' / 'beta' / 'demo.py').write_text('x = 1\n', encoding='utf-8')
            handle = cli_registry.locate('demo', root=root)
            self.assertEqual(handle['name'], 'demo')
            self.assertTrue(handle['path'].is_file())
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

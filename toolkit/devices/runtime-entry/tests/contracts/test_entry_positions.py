"""入口两处启动位＋导入面装配（第十二批·乙段③／R119(a)(e)／R114.1／R114.2）。

四型：
  ① 两处启动位同形：顶层 ``sih`` 与老位 ``py/sih.py`` 跑同一条命令，回执一致；
  ② 老位零断：老位入口在本树里照旧可用（迁移后它变两行转发壳，转发目标不变）；
  ③ 导入面装配：登记面（``toolkit/registry.toml``）在盘 ⇒ 引导件按它把设备 src 装进
     ``sys.path``；登记面不在盘 ⇒ 装配件为空（现布局），不红；
  ④ 登记面形状：只放「设备名 → src 键」，**不放任何仓内位置串**（位置一律按键表取）。
"""
from __future__ import annotations
import desk_wake as _wake
import desk_gateway as _desk
import json
import subprocess
import sys
import tomllib
import unittest
from pathlib import Path
REPO = _wake.project_dir()
sys.path.insert(0, str(REPO / 'py'))
import boot
PY_FACE = _wake.path('toolkit_devices')
PY_LIB = _wake.path('py_face')

def _run(argv: list[str], cwd: Path | None=None) -> subprocess.CompletedProcess:
    env = dict(__import__('os').environ)
    # 老位入口（sih_src 现指 toolkit/devices/cli/src/sih.py）要读 py 家的引导件（desk_wake）：
    # 导入面＝py 家（py_face 键）＋设备家（toolkit_devices 键）——两键都在册。
    _paths = [str(PY_LIB), str(PY_FACE)]
    if env.get('PYTHONPATH'):
        _paths.append(env['PYTHONPATH'])
    env['PYTHONPATH'] = __import__('os').pathsep.join(_paths)
    return subprocess.run([sys.executable, *argv], capture_output=True, text=True, cwd=str(cwd or REPO), env=env)

def _run_via_desk(path: Path, argv: list[str]) -> subprocess.CompletedProcess:
    """老位入口现是须总台唤醒的设备壳：经总台起（唤醒上下文由总台现建），按件位跑。"""
    res = _desk.spawn({'file': str(path), 'argv': list(argv), 'cwd': str(REPO), 'timeout': 120})
    if res.get('status') != 'ok':
        raise AssertionError(f'总台没转成：file={path}｜reason={res.get("reason")!r}')
    streams = res.get('streams') or {}
    return subprocess.CompletedProcess([str(path), *argv], int(res.get('device_exit_code') or 0),
                                       streams.get('stdout', '') or '', streams.get('stderr', '') or '')

class EntryPositionsTest(unittest.TestCase):
    """型①②：两处启动位同形、老位零断。"""

    def test_01_top_level_and_old_entry_same_receipt(self):
        top = _run([str(REPO / 'sih'), 'four-numbers'])
        old = _run_via_desk(boot.entry_file('sih_src'), ['four-numbers'])
        self.assertEqual(top.returncode, old.returncode, f'顶层与老位退出码不同：{top.returncode} vs {old.returncode}')
        top_last = _last_json(top.stdout)
        old_last = _last_json(old.stdout)
        self.assertEqual(top_last.get('tool'), old_last.get('tool'))
        self.assertEqual(top_last.get('status'), old_last.get('status'))

    def test_02_top_level_lists_commands(self):
        res = _run([str(REPO / 'sih')])
        self.assertEqual(res.returncode, 0, res.stdout[-300:])
        self.assertIn('统一入口', res.stdout)

    def test_03_entry_key_resolves_to_one_file(self):
        entry = boot.entry_file('sih_src')
        self.assertTrue(entry.is_file(), f'登记键 sih_src 指向的入口件不在盘：{entry}')

class ImportSurfaceTest(unittest.TestCase):
    """型③④：装配面与登记面形状。"""

    def test_10_registry_lists_devices_with_keys_only(self):
        registry = boot.device_registry_path(REPO)
        self.assertTrue(registry.is_file(), f'设备登记面不在盘：{registry}')
        doc = tomllib.loads(registry.read_text(encoding='utf-8'))
        devices = doc.get('devices')
        self.assertIsInstance(devices, dict, '登记面缺 [devices] 段')
        self.assertTrue(devices, '登记面 [devices] 段为空')
        for name, key in devices.items():
            self.assertIsInstance(key, str, f'{name} 的 src 键不是字符串')
            self.assertNotIn('/', key, f'{name} 的 src 键写成位置串了（位置一律按键表取）')
            resolved = _wake.path(key)
            self.assertTrue(resolved.exists(), f'{name} 的键 {key} 不在键表或不在盘')

    def test_11_assemble_import_surface_is_idempotent(self):
        first = boot.assemble_import_surface(REPO)
        second = boot.assemble_import_surface(REPO)
        self.assertEqual(first, second, '装配面不幂等（第二次又装了）')

    def test_12_device_dirs_are_importable_after_assembly(self):
        boot.assemble_import_surface(REPO)
        import importlib.util
        entry = boot.entry_file('sih_src')
        self.assertTrue(entry.is_file())
        self.assertIsNotNone(importlib.util.spec_from_file_location('sih_entry', entry))

def _last_json(stdout: str) -> dict:
    for line in reversed(stdout.splitlines()):
        text = line.strip()
        if not text:
            continue
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            return payload
    return {}
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

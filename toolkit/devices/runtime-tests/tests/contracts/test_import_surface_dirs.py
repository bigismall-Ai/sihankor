"""导入面目录集的现布局读数钉住（R129.1 第一步：子进程 PYTHONPATH 逐字节不变）。

口径：
- 装配面（按登记面取）装好的目录集＝**目录集**（同一目录多台设备共用时只留一次）；
- 跑测器与入口起子进程时，``PYTHONPATH`` ＝ 仓根 ＋ **导入面目录集** ＋ 固定通道
  ＋（跑测器）清单行 import_keys 指到的目录——**不逐键拼、不写死键名**；
- **现布局**：设备各归各的 ``src/``，目录集＝各台设备的 src 目录（同一目录多台设备
  共用时只留一次），故子进程 ``PYTHONPATH`` ＝ 仓根＋导入面目录集＋运行时树
  （＋import_keys 目录）。
"""
from __future__ import annotations
import desk_wake as _wake
import os
import sys
import unittest
from pathlib import Path
REPO = _wake.project_dir()
sys.path.insert(0, str(REPO / 'py'))
import boot
import runtime_tests as rt
DEVICE_FACE_KEY = 'toolkit_devices'
DESK_SRC_KEY = 'desk_src'


def _device_faces() -> list[str]:
    """现布局的导入面设备面：登记面 ``[devices]`` 各台的 src 目录（位置一律按键取）。"""
    import tomllib
    registry = boot.device_registry_path(REPO)
    if registry is None:
        return []
    doc = tomllib.loads(registry.read_text(encoding='utf-8'))
    faces = []
    for key in sorted(str(k) for k in (doc.get('devices') or {}).values()):
        entry = _wake.path(key)
        faces.append(str(entry.parent if entry.is_file() else entry))
    return faces

class ImportSurfaceDirsTest(unittest.TestCase):
    """导入面目录集：现布局读数钉住（改前逐字节相同的那个形状）。"""

    def test_01_dirs_are_a_set_without_duplicates(self):
        dirs = boot.import_surface_dirs(REPO)
        self.assertEqual(dirs, sorted(set(dirs), key=dirs.index), '导入面目录集有重复（同一目录多台设备共用时只留一次）')
        self.assertTrue(dirs, '导入面目录集为空（现布局设备都在设备面上）')

    def test_02_current_layout_dirs_are_the_device_face(self):
        dirs = boot.import_surface_dirs(REPO)
        faces = _device_faces()
        self.assertTrue(faces, '登记面 [devices] 没有设备面（现布局各台 src 目录）')
        missing = [face for face in faces if face not in dirs]
        self.assertEqual(missing, [], f'现布局的导入面里没有设备面：{missing}（目录集 {dirs}）')
        self.assertGreater(len(dirs), 1, f'现布局的导入面目录集应是各台设备面（非单一 py 面）：{dirs}')

    def test_03_runner_child_path_is_byte_identical_to_the_old_shape(self):
        surface = boot.import_surface_dirs(REPO)
        expected = os.pathsep.join([str(REPO), *surface, str(rt._runtime_tree())])
        self.assertEqual(rt._test_import_path([]), expected, '跑测器子进程 PYTHONPATH 与导入面不逐字节相同')
        with_keys = rt._test_import_path([DESK_SRC_KEY])
        self.assertTrue(with_keys.startswith(expected + os.pathsep), with_keys)
        self.assertTrue(with_keys.endswith(str(_wake.path(DESK_SRC_KEY))), with_keys)

    def test_04_entry_child_path_starts_with_the_import_surface(self):
        dirs = boot.import_surface_dirs(REPO)
        self.assertTrue(dirs, '导入面目录集为空')
        face = str(_wake.path(DEVICE_FACE_KEY))
        self.assertTrue(os.pathsep.join(dirs).startswith(face), dirs)

    def test_05_surface_always_contains_the_boot_home(self):
        here = Path(boot.__file__).resolve()
        boot_home = str(here.parent)
        dirs = boot.import_surface_dirs(REPO)
        self.assertIn(boot_home, dirs, f'装配面缺引导件自己的家（{boot_home}）：目标布局 import boot 会落空：{dirs}')

    def test_06_device_dirs_with_src_are_registered(self):
        """有 src 的设备目录 ⊆ 登记面（目录现算，不写死名单）：漏登即红（R40-W6-regfix）。"""
        face = _wake.path(DEVICE_FACE_KEY)
        with_src = sorted(p.name for p in face.iterdir() if p.is_dir() and (p / 'src').is_dir())
        self.assertTrue(with_src, f'设备面下没有一个带 src 的设备目录（{face}）')
        import tomllib
        registry = boot.device_registry_path(REPO)
        self.assertIsNotNone(registry, '设备登记面不在盘（引导件给不出位置）')
        names = {str(name) for name in (tomllib.loads(Path(registry).read_text(encoding='utf-8')).get('devices') or {})}
        self.assertTrue(names, f'登记面 [devices] 没有设备：{registry}')
        missing = [name for name in with_src if name not in names]
        self.assertEqual(missing, [], f'有 src 的设备目录不在登记面（登记册漏登）：{missing}')
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

#!/usr/bin/env python3
"""导入面目录集的现布局读数钉住（R129.1 第一步：子进程 PYTHONPATH 逐字节不变）。

口径：
- 装配面（按登记面取）装好的目录集＝**目录集**（同一目录多台设备共用时只留一次）；
- 跑测器与入口起子进程时，``PYTHONPATH`` ＝ 仓根 ＋ **导入面目录集** ＋ 固定通道
  ＋（跑测器）清单行 import_keys 指到的目录——**不逐键拼、不写死键名**；
- **现布局下逐字节不变**：目录集＝设备面那一个（现布局设备都在 py 面），故子进程
  ``PYTHONPATH`` ＝ 仓根＋设备面＋运行时树（＋import_keys 目录）。
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
import runtime_tests as rt  # noqa: E402  跑测器（子进程 PYTHONPATH 的出处）

DEVICE_FACE_KEY = "toolkit_devices"
DESK_SRC_KEY = "desk_src"


class ImportSurfaceDirsTest(unittest.TestCase):
    """导入面目录集：现布局读数钉住（改前逐字节相同的那个形状）。"""

    def test_01_dirs_are_a_set_without_duplicates(self):
        dirs = boot.import_surface_dirs(REPO)
        self.assertEqual(dirs, sorted(set(dirs), key=dirs.index),
                         "导入面目录集有重复（同一目录多台设备共用时只留一次）")
        self.assertTrue(dirs, "导入面目录集为空（现布局设备都在设备面上）")

    def test_02_current_layout_dirs_are_the_device_face(self):
        dirs = boot.import_surface_dirs(REPO)
        face = str(boot.paths(REPO).get(DEVICE_FACE_KEY))
        self.assertIn(face, dirs, f"现布局的导入面里没有设备面：{dirs}")
        self.assertEqual(len(dirs), 1, f"现布局的导入面目录集应只有设备面：{dirs}")

    def test_03_runner_child_path_is_byte_identical_to_the_old_shape(self):
        face = str(boot.paths(REPO).get(DEVICE_FACE_KEY))
        expected = os.pathsep.join([str(REPO), face, str(rt._runtime_tree())])
        self.assertEqual(rt._test_import_path([]), expected,
                         "跑测器子进程 PYTHONPATH 与改前不逐字节相同")
        with_keys = rt._test_import_path([DESK_SRC_KEY])
        self.assertTrue(with_keys.startswith(expected + os.pathsep), with_keys)
        self.assertTrue(with_keys.endswith(str(boot.paths(REPO).get(DESK_SRC_KEY))), with_keys)

    def test_04_entry_child_path_starts_with_the_import_surface(self):
        dirs = boot.import_surface_dirs(REPO)
        self.assertTrue(dirs, "导入面目录集为空")
        face = str(boot.paths(REPO).get(DEVICE_FACE_KEY))
        self.assertTrue(os.pathsep.join(dirs).startswith(face), dirs)

    def test_05_surface_always_contains_the_boot_home(self):
        # R134.1：装配面**恒含引导件自己的家**——目标布局下设备各归各的 src/，引导件
        # 留在原家（永不搬），登记面里没有键指向它；缺这条，目标布局下 `import boot`
        # 一律落空（入口起、跑测器起、直起都一样）。现布局下家＝设备面（去重后同一
        # 目录），这条钉住的是「设备搬走之后它仍在面上」。
        here = Path(boot.__file__).resolve()
        boot_home = str(here.parent)
        dirs = boot.import_surface_dirs(REPO)
        self.assertIn(boot_home, dirs,
                      f"装配面缺引导件自己的家（{boot_home}）：目标布局 import boot 会落空：{dirs}")


if __name__ == "__main__":
    unittest.main()

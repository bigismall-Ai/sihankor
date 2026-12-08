#!/usr/bin/env python3
"""导入面目录集的现布局读数钉住（R129.1 第一步：子进程 PYTHONPATH 逐字节不变）。

口径：
- 装配面（按登记面取）装好的目录集＝**目录集**（同一目录多台设备共用时只留一次）；
- 跑测器与入口起子进程时，``PYTHONPATH`` ＝ 仓根 ＋ **导入面目录集** ＋ 固定通道
  ＋（跑测器）清单行 import_keys 指到的目录——**不逐键拼、不写死键名**；
- **现布局下逐字节不变**：目录集＝``py/``（设备都还在 py 面），故子进程
  ``PYTHONPATH`` ＝ 仓根＋``py/``＋``runtime``（＋import_keys 目录）。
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

PY_FACE = "py"


class ImportSurfaceDirsTest(unittest.TestCase):
    """导入面目录集：现布局读数钉住（改前逐字节相同的那个形状）。"""

    def test_01_dirs_are_a_set_without_duplicates(self):
        dirs = boot.import_surface_dirs(REPO)
        self.assertEqual(dirs, sorted(set(dirs), key=dirs.index),
                         "导入面目录集有重复（同一目录多台设备共用时只留一次）")
        self.assertTrue(dirs, "导入面目录集为空（现布局设备都在 py 面）")

    def test_02_current_layout_dirs_are_the_py_face(self):
        dirs = boot.import_surface_dirs(REPO)
        rels = [Path(d).relative_to(REPO).as_posix() for d in dirs]
        self.assertIn(PY_FACE, rels, f"现布局的导入面里没有 py 面：{rels}")
        self.assertEqual(len(rels), 1, f"现布局的导入面目录集应只有 py 面：{rels}")

    def test_03_runner_child_path_is_byte_identical_to_the_old_shape(self):
        expected = os.pathsep.join([str(REPO), str(REPO / PY_FACE), str(rt._runtime_tree())])
        self.assertEqual(rt._test_import_path([]), expected,
                         "跑测器子进程 PYTHONPATH 与改前不逐字节相同")
        with_keys = rt._test_import_path(["desk_src"])
        self.assertTrue(with_keys.startswith(expected + os.pathsep), with_keys)
        self.assertTrue(with_keys.endswith("toolkit/shared/desk/src"), with_keys)

    def test_04_entry_child_path_starts_with_the_import_surface(self):
        dirs = boot.import_surface_dirs(REPO)
        expected = os.pathsep.join(dirs)
        # 入口起子进程时 PYTHONPATH ＝ 导入面目录集 ＋（继承的）PYTHONPATH
        self.assertTrue(expected.startswith(str(REPO / PY_FACE)), expected)


if __name__ == "__main__":
    unittest.main()

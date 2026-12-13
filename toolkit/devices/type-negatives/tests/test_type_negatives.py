"""类型层负例（type-negatives）自测：真跑门面（该红都红）与探针符号面。

导入面：卡上 acceptance_cmd 只给本设备 src，故本件按 cwd（从仓根跑）把 py 喂进
导入面，经 boot／desk_wake 唤醒后由 boot.import_surface_dirs 取装配好的导入面；
不写仓内位置字面。本件只跑门面本身的退出语义与探针符号面，不另立判据。
"""
from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest

_ROOT = pathlib.Path.cwd()
sys.path.insert(0, str(_ROOT.joinpath("py")))

import boot
import desk_wake

if not desk_wake.is_awake():
    desk_wake.wake(project_dir=boot.repo_root(), paths=boot.paths(boot.repo_root()))
sys.path[:0] = boot.import_surface_dirs(_ROOT)

import type_negatives


class GateFaceTest(unittest.TestCase):
    def test_extra_argument_is_usage_error(self):
        self.assertEqual(type_negatives.main(["--bogus"]), 2)


class SymtypeFixturesTest(unittest.TestCase):
    def test_probe_values_are_declared_with_zero_arity_and_typed(self):
        sig, symtypes, _sorts = type_negatives.build_symtypes()
        for name in ("tn_id", "tn_content", "tn_claim", "tn_set_id", "tn_set_claim", "tn_set_content"):
            self.assertIn(name, sig)
            self.assertEqual(sig[name]["arity"], 0)
            self.assertIn(name, symtypes)
        self.assertIn("id", repr(symtypes["tn_id"]))
        self.assertIn("set", repr(symtypes["tn_set_content"]))

    def test_negative_lists_cover_the_star_syntax_and_are_well_formed(self):
        self.assertEqual(len(type_negatives.LOAD_NEGATIVES), 7)
        self.assertTrue(type_negatives.INFER_NEGATIVES)
        self.assertTrue(type_negatives.INFER_POSITIVES)
        star_rows = [row for row in type_negatives.LOAD_NEGATIVES if "*" in row[1]]
        self.assertEqual(len(star_rows), 5)
        for why, text, kind, arity in type_negatives.LOAD_NEGATIVES:
            self.assertTrue(why and text)
            self.assertIn(kind, ("function", "predicate"))
            self.assertIsInstance(arity, int)


class ConstantNegativeDirTest(unittest.TestCase):
    """搬家后取位回归：真仓上取到的常量负例目录必须非空（正例），空位照旧红（负例）。"""

    def test_real_repo_dir_is_nonempty(self):
        # 正例：门面模块级取到的常量负例目录在真仓上存在且非空。
        directory = type_negatives.CONSTANT_NEGATIVE_DIR
        self.assertTrue(directory.is_dir(), directory)
        self.assertTrue(list(directory.glob("*.toml")))

    def test_empty_dir_still_red(self):
        # 负例：目录指向空位（临时目录派生，不写仓内位置字面）时，门面照旧判红。
        original = type_negatives.CONSTANT_NEGATIVE_DIR
        empty = pathlib.Path(tempfile.mkdtemp())
        try:
            type_negatives.CONSTANT_NEGATIVE_DIR = empty
            self.assertEqual(type_negatives.main([]), 1)
        finally:
            type_negatives.CONSTANT_NEGATIVE_DIR = original

    def test_gate_face_rc_zero_on_real_repo(self):
        # 空参数门面在真仓上 rc=0。
        self.assertEqual(type_negatives.main([]), 0)

#: 跑测器子进程的账本语境自述（本件不碰账本：ledger=none）。
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'none'}


if __name__ == "__main__":
    unittest.main()

"""设备脚手架（scaffold）自测：真跑 sig 推导、口形切分与五件格式门。

导入面：卡上 acceptance_cmd 只给本设备 src，故本件按 cwd（从仓根跑）把 py 喂进
导入面，经 boot／desk_wake 唤醒后由 boot.import_surface_dirs 取装配好的导入面；
不写仓内位置字面。草稿只在内存生成（render_all 返回串，不落盘）。
"""
from __future__ import annotations

import pathlib
import sys
import unittest

_ROOT = pathlib.Path.cwd()
sys.path.insert(0, str(_ROOT.joinpath("py")))

import boot
import desk_wake

if not desk_wake.is_awake():
    desk_wake.wake(project_dir=boot.repo_root(), paths=boot.paths(boot.repo_root()))
sys.path[:0] = boot.import_surface_dirs(_ROOT)

import scaffold

_SPEC = "数文本里的标题数"
_NAME = "sample_device"


class SigAndPortsTest(unittest.TestCase):
    def test_single_port_sig(self):
        sig = scaffold.build_sig(["Text"], "标题数", False, _SPEC)
        self.assertEqual(sig, "口：Text → 标题数（计算件：" + _SPEC + "）")
        self.assertEqual(scaffold.draft_sig_ports(sig), (["Text"], ["标题数"]))

    def test_multi_port_sig_is_tuple(self):
        sig = scaffold.build_sig(["Text", "Raw"], "命中", False, _SPEC)
        self.assertEqual(scaffold.draft_sig_ports(sig), (["Text", "Raw"], ["命中"]))

    def test_effect_sig_has_nil_input(self):
        sig = scaffold.build_sig([], "钟读数", True, "读一次世界钟")
        self.assertIn("nil", sig)
        self.assertEqual(scaffold.draft_sig_ports(sig), ([], ["钟读数"]))

    def test_sig_without_port_shape_cuts_nothing(self):
        self.assertIsNone(scaffold.draft_sig_ports("数文本出数，没有口形"))


class DraftGateTest(unittest.TestCase):
    def _good(self):
        files = scaffold.render_all(_SPEC, ["Text"], "标题数", False, _NAME)
        self.assertEqual(sorted(files), sorted(list(scaffold.FIVE) + ["fixtures/" + _NAME + "-fixture.toml"]))
        return files

    def test_good_draft_passes_all_shape_gates(self):
        self.assertEqual(scaffold.gate_draft_set(self._good()), [])

    def test_effect_draft_passes_all_shape_gates(self):
        files = scaffold.render_all("读一次世界钟", [], "钟读数", True, "sample_effect")
        self.assertEqual(scaffold.gate_draft_set(files), [])

    def test_plate_missing_prov_is_red(self):
        files = self._good()
        files["plate.toml"] = files["plate.toml"].replace('prov = "待签：人填出处"\n', "")
        problems = scaffold.gate_draft_set(files)
        self.assertTrue(any("prov" in p for p in problems), problems)

    def test_witness_without_boundary_case_is_red(self):
        files = self._good()
        files["witness.toml"] = files["witness.toml"].replace('kind = "边界"', 'kind = "旁例"')
        problems = scaffold.gate_draft_set(files)
        self.assertTrue(any("边界" in p for p in problems), problems)

    def test_plans_predict_prefix_outside_closed_set_is_red(self):
        files = self._good()
        files["plans-fragment.toml"] = files["plans-fragment.toml"].replace(
            'predict = "expect:' + scaffold.TODO + '"', 'predict = "guess:xxx"')
        problems = scaffold.gate_draft_set(files)
        self.assertTrue(any("predict" in p for p in problems), problems)

    def test_python_snippet_with_syntax_error_is_red(self):
        files = self._good()
        files["device.py"] = files["device.py"] + "\n\ndef broken(:\n"
        problems = scaffold.gate_draft_set(files)
        self.assertTrue(any("编译不过" in p for p in problems), problems)

    def test_rust_snippet_without_same_name_function_is_red(self):
        files = self._good()
        files["device.rs"] = files["device.rs"].replace("fn dev_" + _NAME + "(", "fn dev_other(")
        problems = scaffold.gate_draft_set(files)
        self.assertTrue(any("dev_" + _NAME in p for p in problems), problems)

#: 跑测器子进程的账本语境自述（本件不碰账本：ledger=none）。
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'none'}


if __name__ == "__main__":
    unittest.main()

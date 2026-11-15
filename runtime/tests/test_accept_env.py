import os
import sys
import unittest
from pathlib import Path

# parents[2]=仓库根，parents[1]=runtime——sihruntime 住 runtime/ 下，两条都入路。
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sihruntime.devices import shell


class TestAcceptFaceEnv(unittest.TestCase):
    """验收执行面环境两断链（自举工单①重跑 2026-11-15 真跑实证抓出）。

    一、`/bin/sh -lc` 登录壳重读 /etc/profile 把继承的 PATH 洗成系统默认——
    验收面 inherit_env=True 承诺「跑批进程环境照实继承」（law/construction-class）
    被 -l 击穿：pyenv python3 变 Xcode 3.9（tomllib 缺失），包线内两条验收命令
    导入即崩（套件 845ms 全 E、门禁 39ms import 崩）。修法＝验收面 `-c`（不重读
    登录档），模型面 `-lc` 不动。
    二、批 44 的 [1,300] 钳把验收面请求的 900s 压回 300s——selfhost-bridge law
    「墙钟钳放宽到 900s」的接线是虚的（requested=900 / applied=300 实录）。
    修法＝shell 设备加 clamp_high 形参，验收面传请求值（验收钳顶＝包线法定窗口），
    模型面钳顶 300 不动（批 44 法不碰）。
    """

    def setUp(self):
        self.root = Path(__file__).resolve().parents[2]

    def test_accept_face_path_inherited(self):
        """考题一：验收面子进程 PATH＝跑批进程 PATH（登录壳不得重置）。"""
        r = shell(self.root, 'echo "$PATH"', inherit_env=True)
        self.assertEqual(r["exit_code"], 0, r["stderr"][:200])
        self.assertEqual(r["stdout"].strip(), os.environ.get("PATH", ""))

    def test_accept_face_timeout_honored(self):
        """考题二：验收面请求 900s → applied=900（验收钳顶＝请求值）。"""
        r = shell(self.root, "true", timeout_s=900, inherit_env=True, clamp_high=900)
        self.assertEqual(r["requested_timeout_s"], 900)
        self.assertEqual(r["applied_timeout_s"], 900)

    def test_model_face_clamp_unchanged(self):
        """批 44 回归：模型面请求 900s → applied=300（钳顶 300 不动）。"""
        r = shell(self.root, "true", timeout_s=900)
        self.assertEqual(r["requested_timeout_s"], 900)
        self.assertEqual(r["applied_timeout_s"], 300)

    def test_accept_window_class_scoped(self):
        """考题三：验收墙钟窗口按类别走——施工类 900s（法定窗，三路验收步共用），
        其余类别照旧 300s（旧行为逐字节不变）。"""
        import tempfile

        from sihruntime.engine import (ACCEPT_CMD_TIMEOUT_S,
                                       ACCEPT_CMD_TIMEOUT_SELFHOST_S, Engine)
        with tempfile.TemporaryDirectory() as td:
            eng = Engine(Path(td) / "run")
        self.assertEqual(eng._accept_window({"task_class": "task.construction"}),
                         ACCEPT_CMD_TIMEOUT_SELFHOST_S)
        self.assertEqual(eng._accept_window({"task_class": ""}),
                         ACCEPT_CMD_TIMEOUT_S)


class TestRunTestsLayout(unittest.TestCase):
    """run_tests 嵌套布局修复（验收环境批随批）。

    真跑实证（自举工单①重跑）：pytest 全仓收集被 bench 金标夹具毒化
    （ModuleNotFoundError: toolkit → rc2）、unittest `-s .` 从根只扫顶层（0 例）
    ——模型唯一一次用对本设备得到 rc2，弃用后陷入解释器游猎。修法＝根层无
    测试件时发现 tests 目录（金标／材料／隐藏／venv 面整枝剪掉），pytest 显式
    喂目录参、unittest 逐目录并账；扁平布局与根层有测试件＝旧路径不变。
    """

    OK_TEST = ("import unittest\n\n\nclass TOk(unittest.TestCase):\n"
               "    def test_ok(self):\n"
               "        self.assertTrue(True)\n")

    def _build(self, root: Path, *, nested: bool = False, poison: bool = False,
               flat: bool = False) -> None:
        root.mkdir(parents=True, exist_ok=True)
        if flat:
            t = root / "tests"
            t.mkdir()
            (t / "test_ok.py").write_text(self.OK_TEST, encoding="utf-8")
        if nested:
            t = root / "runtime" / "tests"
            t.mkdir(parents=True)
            (t / "test_ok.py").write_text(self.OK_TEST, encoding="utf-8")
        if poison:
            g = (root / "runtime" / "bench" / "gold" / "self" / "x"
                 / "solution" / "tests")
            g.mkdir(parents=True)
            (g / "test_bad.py").write_text(
                "import unittest\nimport toolkit_不存在模块\n\n\n"
                "class TBad(unittest.TestCase):\n"
                "    def test_bad(self):\n"
                "        self.assertTrue(True)\n", encoding="utf-8")

    def test_nested_with_poison_passes(self):
        """考题：嵌套布局＋金标毒化 → 发现面剪掉 gold，套件绿（修复前 rc2）。"""
        import tempfile

        from sihruntime.devices import run_tests
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._build(root, nested=True, poison=True)
            r = run_tests(root)
        self.assertTrue(r["passed"], r["summary"])
        self.assertEqual(r["returncode"], 0)

    def test_flat_layout_unchanged(self):
        """考题：扁平 root/tests 布局 → 旧路径照旧（发现面让位）。"""
        import tempfile

        from sihruntime.devices import run_tests
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._build(root, flat=True)
            r = run_tests(root)
        self.assertTrue(r["passed"], r["summary"])

    def test_discovery_skips_gold_and_materials(self):
        """考题：发现面剪枝——gold／materials 面不出列，嵌套 tests 命中。"""
        import tempfile

        from sihruntime.devices import _discover_test_dirs
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._build(root, nested=True, poison=True)
            (root / "runtime" / "materials" / "tests").mkdir(parents=True)
            (root / "runtime" / "materials" / "tests" / "test_m.py").write_text(
                self.OK_TEST, encoding="utf-8")
            dirs = _discover_test_dirs(root)
        self.assertEqual([d.relative_to(root).as_posix() for d in dirs],
                         ["runtime/tests"])


if __name__ == "__main__":
    unittest.main()

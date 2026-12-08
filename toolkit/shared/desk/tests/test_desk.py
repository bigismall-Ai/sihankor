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
import cli_registry  # noqa: E402  注册表装载器（负例：缺 ruling 只报问题、不崩栈）
import pathreg  # noqa: E402  共享库（登记表相对位由它给出）


class DeskTest(unittest.TestCase):
    def test_root_forwards_boot(self):
        # 按归属：仓根就是 repo_root 键的 current（"." 解析成的仓根）
        self.assertEqual(str(desk.root()), str(desk.paths.get("repo_root")))

    def test_paths_handle_resolves_key(self):
        # 比完整路径（不只判「是个目录」）：键位＝仓根＋键登记的现名
        self.assertEqual(desk.paths.get("tests"), desk.paths.root / desk.paths.rel("tests"))
        self.assertTrue(desk.paths.get("tests").is_dir())
        # 句柄自带注册表位（不拼路径字面）
        self.assertTrue(desk.paths.registry_path.is_file())

    def test_tool_returns_command_handle(self):
        handle = desk.tool("feedback")
        self.assertEqual(handle["name"], "feedback")
        self.assertTrue(handle["path"].is_file())
        self.assertTrue(handle["interpreter"])

    def test_call_runs_registered_command(self):
        proc = desk.call("feedback", ["list"])
        self.assertEqual(proc["exit"], 0, proc["stderr"])
        self.assertIsInstance(proc["last_json"], dict)
        self.assertEqual(proc["last_json"]["tool"], "feedback")

    def test_unknown_tool_fails_closed(self):
        with self.assertRaises(SystemExit):
            desk.tool("no-such-device")

    def test_runner_builds_import_env_for_nested_device_dir(self):
        """动态反例（更正三第 7 条／更正四：沙箱一律 tempfile，键用环境变量覆盖指过去）。

        做法：沙箱里把设备目录放成「不直接挂仓根顶层」的深层位，用环境变量覆盖
        设备源码面键（SIH_TOOLKIT_ROOT）指过去；清单里那条自测件 import 的探针
        模块只住沙箱设备目录。若 subprocess 的导入面不是 runner 现搭的（比如被外层
        调 PYTHONPATH 顺手捎进来），本用例就该红。测试面也用环境变量（SIH_TESTS_ROOT）
        指到 tempfile 沙箱，不往已跟踪测试目录写临时件；件跑完即删，不进仓。
        """
        root = desk.root()
        handle = desk.tool("runtime-tests")
        # 外层进程导入面里没有探针模块：证明下面的 import 只来自 runner 构造的环境
        self.assertIsNone(importlib.util.find_spec("desk_import_env_probe"))
        # 沙箱建在仓根下（dir=仓根）：pathreg 的根解析不许越出仓根，临时树放仓外取不到键。
        # 退出即删，不在仓里留痕。
        with tempfile.TemporaryDirectory(dir=str(root), prefix=".testkit-dyn-") as tds:
            sandbox = Path(tds)
            nested = sandbox / "nested" / "deeper" / "devices"
            nested.mkdir(parents=True)
            # 「不在仓根顶层」：设备目录的真实落位就是沙箱三层下的 devices。
            # 这条由上面的构造式保证（不另写同义反复断言）；整路径比在别处做。
            (nested / "desk_import_env_probe.py").write_text(
                "MARKER = 'sandbox-only'\n", encoding="utf-8")
            test_home = sandbox / "testhome"
            test_home.mkdir()
            test_name = "test_zz_desk_import_env_probe.py"
            (test_home / test_name).write_text(
                "import unittest\n"
                "import desk_import_env_probe\n"
                "class Probe(unittest.TestCase):\n"
                "    def test_marker(self):\n"
                "        self.assertEqual(desk_import_env_probe.MARKER, 'sandbox-only')\n",
                encoding="utf-8")
            rel = desk.paths.rel("tests", test_name)
            manifest = sandbox / "manifest.json"
            manifest.write_text(json.dumps({
                "files": [rel],
                "entries": {rel: {"owner": "runtime-tests", "kind": "unit",
                                  "import_keys": []}},
            }), encoding="utf-8")
            env = dict(os.environ)
            env["SIH_TOOLKIT_ROOT"] = str(nested)
            env["SIH_TESTS_ROOT"] = str(test_home)
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            proc = subprocess.run(
                [handle["interpreter"], str(handle["path"]),
                 "--run-manifest", str(manifest)],
                cwd=str(root), env=env, capture_output=True, text=True, timeout=300)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            last = [ln for ln in proc.stdout.splitlines() if ln.strip()][-1]
            doc = json.loads(last)
            self.assertEqual(doc["status"], "ok")
            self.assertEqual(doc["detail"]["cases"], 1)


class CliRegistryLoadTest(unittest.TestCase):
    """注册表失败路径：缺 [registry].ruling 必须进问题清单，不许崩栈（更正五第 2 条）。"""

    def test_missing_registry_ruling_is_problem_not_crash(self):
        with tempfile.TemporaryDirectory() as tds:
            path = Path(tds) / "cli-registry.toml"
            path.write_text(
                '[[cli]]\n'
                'name = "demo"\n'
                'path = "demo.py"\n'
                'usage = "demo"\n'
                'in_gates = false\n',
                encoding="utf-8")
            rows, problems = cli_registry.load(path)
            self.assertEqual(len(rows), 1)
            self.assertTrue(any("[registry].ruling 缺" in p for p in problems), problems)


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
        (root / "alpha" / "beta").mkdir(parents=True)
        table = root / pathreg.REGISTRY_REL
        table.parent.mkdir(parents=True, exist_ok=True)
        table.write_text(
            'schema = "test/minimal-paths@1"\n\n'
            '[[paths]]\nid = "core_law"\nkind = "directory"\n'
            'current = "alpha/beta"\nenv = "SIH_CORE_LAW"\non_missing = "fail"\n',
            encoding="utf-8")
        (root / "alpha" / "beta" / "cli-registry.toml").write_text(
            '[registry]\nruling = "test/cli-registry"\n\n'
            '[[cli]]\nname = "demo"\n'
            f'path = "{registry_path}"\n'
            'usage = "demo"\n'
            'in_gates = false\n',
            encoding="utf-8")
        return root

    def test_unregistered_path_is_red_not_silent_fallback(self):
        with tempfile.TemporaryDirectory() as tds:
            root = self._sandbox(tds, "no/such/registered/key.py")
            with self.assertRaises(SystemExit) as ctx:
                cli_registry.locate("demo", root=root)
            self.assertIn("对不上逻辑键", str(ctx.exception))

    def test_registered_path_resolves(self):
        """正例：登记串对上键 → locate 给得出句柄（对照负例）。"""
        with tempfile.TemporaryDirectory() as tds:
            root = self._sandbox(tds, "alpha/beta/demo.py")
            (root / "alpha" / "beta" / "demo.py").write_text("x = 1\n", encoding="utf-8")
            handle = cli_registry.locate("demo", root=root)
            self.assertEqual(handle["name"], "demo")
            self.assertTrue(handle["path"].is_file())


if __name__ == "__main__":
    unittest.main()

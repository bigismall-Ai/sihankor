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


class DeskTest(unittest.TestCase):
    def test_root_forwards_boot(self):
        # 按归属：仓根就是 repo_root 键的 current（"." 解析成的仓根）
        self.assertEqual(str(desk.root()), str(desk.paths.get("repo_root")))

    def test_paths_handle_resolves_key(self):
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
        """动态反例（更正三第 7 条）：设备目录挪到非顶层位置，经 runner 跑仍成立。

        做法：沙箱里把设备目录放成「不直接挂仓根顶层」的深层位，用环境变量覆盖
        设备源码面键（SIH_TOOLKIT_ROOT）指过去；清单里那条自测件 import 的探针
        模块只住沙箱设备目录。若 subprocess 的导入面不是 runner 现搭的（比如被外层
        调 PYTHONPATH 顺手捎进来），本用例就该红。探针模块住 tempfile 沙箱、件跑完
        即删，不进仓。
        """
        root = desk.root()
        tests_dir = desk.paths.get("tests")
        handle = desk.tool("runtime-tests")
        # 外层进程导入面里没有探针模块：证明下面的 import 只来自 runner 构造的环境
        self.assertIsNone(importlib.util.find_spec("desk_import_env_probe"))
        with tempfile.TemporaryDirectory(dir=str(root), prefix=".testkit-dyn-") as tds:
            nested = Path(tds) / "nested" / "deeper" / "devices"
            nested.mkdir(parents=True)
            # 「不在仓根顶层」：设备目录离沙箱顶至少三层
            self.assertGreaterEqual(len(nested.relative_to(root).parts), 4)
            (nested / "desk_import_env_probe.py").write_text(
                "MARKER = 'sandbox-only'\n", encoding="utf-8")
            test_name = "test_zz_desk_import_env_probe.py"
            probe = tests_dir / test_name
            probe.write_text(
                "import unittest\n"
                "import desk_import_env_probe\n"
                "class Probe(unittest.TestCase):\n"
                "    def test_marker(self):\n"
                "        self.assertEqual(desk_import_env_probe.MARKER, 'sandbox-only')\n",
                encoding="utf-8")
            rel = desk.paths.rel("tests", test_name)
            manifest = Path(tds) / "manifest.json"
            manifest.write_text(json.dumps({
                "files": [rel],
                "entries": {rel: {"owner": "runtime-tests", "kind": "unit",
                                  "import_keys": []}},
            }), encoding="utf-8")
            env = dict(os.environ)
            env["SIH_TOOLKIT_ROOT"] = str(nested)
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            try:
                proc = subprocess.run(
                    [handle["interpreter"], str(handle["path"]),
                     "--run-manifest", str(manifest)],
                    cwd=str(root), env=env, capture_output=True, text=True, timeout=300)
            finally:
                probe.unlink(missing_ok=True)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            last = [ln for ln in proc.stdout.splitlines() if ln.strip()][-1]
            doc = json.loads(last)
            self.assertEqual(doc["status"], "ok")
            self.assertEqual(doc["detail"]["cases"], 1)


if __name__ == "__main__":
    unittest.main()

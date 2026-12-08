"""通道用例门面形态（承接 root 设备原 test_boot_channel.py 的通道覆盖）。

形态（更正二）：导入环境由 runner 给；本文件只 ``import desk`` 与按名经门面，
不改 sys.path、不 import boot 原文件路径、不拼布局字面。

覆盖：
    ① 单锚转发：``desk.root()`` 在真仓跑通，``desk.paths``／``desk.tool`` 形状在位；
    ② 完整 canonical marker 集的沙箱 → 解析到该沙箱（boot 认唯一一套标志组合）；
    ③ 半套标志（缺一件）→ 失败关闭 root_not_found；
    ④ 换掉 py 段标志（非 canonical 组合）→ 失败关闭 root_not_found；
    ⑤ cwd 与模块位置不同根 → 失败关闭 root_ambiguous。

（字面锚「boot 只许一个布局字面锚」的计数归 negcheck-layout／hardcoding 扫描器
常设判据，不在进程内自证。）
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import desk  # noqa: E402  总台门面（导入环境由 runner 给）


def _marker_rels() -> tuple[str, str, str]:
    """canonical marker 组合的仓根相对名（经键取，不拼布局字面）。"""
    return (desk.paths.rel("core_law", "cli-registry.toml"),
            desk.paths.rel("toolkit_devices", "sih.py"),
            "lean-toolchain")


def _write(root: Path, rels: tuple[str, ...]) -> None:
    for rel in rels:
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("pilot\n", encoding="utf-8")


def _current_combo_in_place() -> bool:
    """现行布局的 canonical 标志件是否在真仓在位（按键取）。

    目标布局的 marker 组合由 root 设备持有，门面不自存第二套——换布局时这两条
    「要造完整标志根」的用例跳过（红例仍照跑）。
    """
    return (desk.paths.join("toolkit_devices", "sih.py").is_file()
            and desk.paths.join("core_law", "cli-registry.toml").is_file())


def _probe_with_cwd(cwd: Path) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env.pop("SIH_REPO_ROOT", None)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run([sys.executable, "-c", "import desk; print(desk.root())"],
                          cwd=str(cwd), env=env, capture_output=True, text=True, timeout=60)


class BootChannelTest(unittest.TestCase):
    def test_root_and_handles_in_real_repo(self):
        self.assertEqual(desk.root(), desk.paths.get("repo_root"))
        handle = desk.tool("feedback")
        self.assertEqual(set(handle), {"name", "rel", "path", "interpreter"})
        self.assertTrue(handle["path"].is_file())

    def test_canonical_marker_sandbox_resolves(self):
        if not _current_combo_in_place():
            self.skipTest("目标布局的 marker 组合由 root 设备持有（门面不自存第二套）")
        with tempfile.TemporaryDirectory() as tds:
            sandbox = Path(tds) / "sandbox"
            sandbox.mkdir()
            _write(sandbox, _marker_rels())
            self.assertEqual(desk.root(start=sandbox), sandbox.resolve())

    def test_partial_marker_sandbox_is_red(self):
        with tempfile.TemporaryDirectory() as tds:
            sandbox = Path(tds) / "sandbox"
            sandbox.mkdir()
            _write(sandbox, _marker_rels()[:2])  # 缺一件
            with self.assertRaises(SystemExit) as ctx:
                desk.root(start=sandbox)
            self.assertIn("root_not_found", str(ctx.exception))

    def test_noncanonical_marker_combination_is_red(self):
        with tempfile.TemporaryDirectory() as tds:
            sandbox = Path(tds) / "sandbox"
            sandbox.mkdir()
            # 有 py 段文件，但不是 canonical 的 sih.py → 该套组合不被认
            other_py = desk.paths.rel("toolkit_devices", "not_sih.py")
            _write(sandbox, (desk.paths.rel("core_law", "cli-registry.toml"),
                             other_py, "lean-toolchain"))
            with self.assertRaises(SystemExit) as ctx:
                desk.root(start=sandbox)
            self.assertIn("root_not_found", str(ctx.exception))

    def test_cwd_and_module_different_roots_is_red(self):
        if not _current_combo_in_place():
            self.skipTest("目标布局的 marker 组合由 root 设备持有（门面不自存第二套）")
        with tempfile.TemporaryDirectory() as tds:
            sandbox = Path(tds) / "cwd-repo"
            sandbox.mkdir()
            _write(sandbox, _marker_rels())  # cwd 侧一套完整标志根
            proc = _probe_with_cwd(sandbox)  # 模块侧（真仓）与 cwd 侧不同根
            self.assertNotEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("root_ambiguous", proc.stderr + proc.stdout)


if __name__ == "__main__":
    unittest.main()

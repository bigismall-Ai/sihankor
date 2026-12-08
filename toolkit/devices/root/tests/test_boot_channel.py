"""R77.1-1 通道收口 tests：boot 只转发 root 设备，不存第二套 marker 组合。

覆盖：
    * ``boot.repo_root`` 转发 root 设备（cwd／显式起点／失败关闭）；
    * ``boot.paths`` 句柄与逻辑键；
    * ``boot.tool`` 转发 ``cli_registry.locate``（形状、未登记即红）；
    * 负例：沙箱只放 py/＋core/（不成完整组合）→ 必须红；
    * 负例：沙箱铺一套**非设备** marker 组合 → 必须红（boot 不认第二套）。

沙箱树只落在 TMPDIR；源件位置由件自身路径与逻辑键得来，不手拼布局段。
"""
from __future__ import annotations

import importlib.util
import os
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(os.path.abspath(__file__))
DEVICE = Path(os.path.dirname(os.path.dirname(HERE)))

sys.path.insert(0, str(DEVICE / "src"))
import root_resolver  # noqa: E402

RESOLVER = Path(root_resolver.__file__).resolve()
REPO = next(p for p in (DEVICE, *DEVICE.parents)
            if all((p / rel).is_file() for rel in root_resolver.MARKER_SETS["current"]))
PATHS = root_resolver.resolve_paths(root=REPO)
PY_DIR = PATHS.get("toolkit_devices")

sys.path.insert(0, str(PY_DIR))
import boot  # noqa: E402  被测件：py/boot.py

BOOT_SRC = Path(boot.__file__).resolve()
BOOT_REL = BOOT_SRC.relative_to(REPO)
RESOLVER_REL = RESOLVER.relative_to(REPO)


def _env(home: Path | None = None) -> dict[str, str]:
    env = dict(os.environ)
    for key in ("SIH_REPO_ROOT", "SIH_LAYOUT"):
        env.pop(key, None)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if home is not None:
        env["HOME"] = str(home)
    return env


def _run_probe(boot_path: Path, cwd: Path, env: dict[str, str], *expr: str):
    code = (
        "import importlib.util, sys\n"
        "spec = importlib.util.spec_from_file_location('boot', sys.argv[1])\n"
        "boot = importlib.util.module_from_spec(spec)\n"
        "sys.modules['boot'] = boot\n"
        "spec.loader.exec_module(boot)\n"
        "print(boot.repo_root())\n"
    )
    return subprocess.run([sys.executable, "-c", code, str(boot_path)],
                          cwd=str(cwd), env=env, capture_output=True, text=True, timeout=60)


def _install_boot_sandbox(root: Path) -> Path:
    boot_dest = root / BOOT_REL
    boot_dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(BOOT_SRC, boot_dest)
    resolver_dest = root / RESOLVER_REL
    resolver_dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(RESOLVER, resolver_dest)
    return boot_dest


def _write_markers(root: Path, rels: tuple[str, ...]) -> None:
    for rel in rels:
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("pilot\n", encoding="utf-8")


class BootChannelTests(unittest.TestCase):
    def test_repo_root_forwards_to_root_device(self):
        self.assertEqual(boot.repo_root(), REPO)
        self.assertEqual(boot.repo_root(PATHS.get("core_law")), REPO)

    def test_paths_returns_logical_registry(self):
        reg = boot.paths(REPO)
        self.assertEqual(reg.root, REPO)
        self.assertEqual(reg.join("core_law", "cli-registry.toml"),
                         PATHS.join("core_law", "cli-registry.toml"))
        self.assertEqual(boot.paths().root, boot.repo_root())

    def test_tool_returns_located_handle(self):
        handle = boot.tool("feedback", root=REPO)
        self.assertEqual(set(handle), {"name", "rel", "path", "interpreter"})
        self.assertEqual(handle["name"], "feedback")
        self.assertEqual(handle["interpreter"], sys.executable)
        self.assertEqual(handle["path"], PATHS.resolve_rel(handle["rel"]))
        self.assertTrue(handle["path"].is_file())

    def test_tool_unknown_name_is_fail_closed(self):
        with self.assertRaises(SystemExit) as ctx:
            boot.tool("__no_such_cli__", root=REPO)
        self.assertIn("未登记命令", str(ctx.exception))

    def test_boot_carries_no_marker_table_and_no_domain_filenames(self):
        self.assertFalse(hasattr(boot, "MARKERS"))
        for attr in ("GATE_LEDGER", "FEEDBACK_QUEUE", "FEEDBACK_LEDGER", "SELFTEST_LEDGER"):
            self.assertFalse(hasattr(boot, attr), attr)
        text = BOOT_SRC.read_text(encoding="utf-8")
        for marker in root_resolver.MARKER_SETS["current"] + root_resolver.MARKER_SETS["target"]:
            self.assertNotIn(marker, text, f"boot 抄到了 marker {marker!r}")

    def test_partial_sandbox_tree_is_red(self):
        with tempfile.TemporaryDirectory() as td:
            sandbox = Path(td) / "sandbox"
            sandbox.mkdir()
            # 只铺 py/ 与 core/ 两段、缺完整组合（缺一套 marker 的组合判据）
            current = root_resolver.MARKER_SETS["current"]
            registry_marker = PATHS.rel("core_law", "cli-registry.toml")
            py_marker = next(m for m in current if m.endswith(".py"))
            _write_markers(sandbox, (py_marker, registry_marker))
            boot_dest = _install_boot_sandbox(sandbox)
            result = _run_probe(boot_dest, sandbox, _env(sandbox))
            self.assertNotEqual(result.returncode, 0, result.stdout)
            self.assertIn("root_not_found", result.stderr)

    def test_second_marker_combination_is_not_recognised(self):
        with tempfile.TemporaryDirectory() as td:
            sandbox = Path(td) / "sandbox"
            sandbox.mkdir()
            registry_marker = PATHS.rel("core_law", "cli-registry.toml")
            union = set(root_resolver.MARKER_SETS["current"]) | set(root_resolver.MARKER_SETS["target"])
            second = tuple(sorted(union - {registry_marker}))
            _write_markers(sandbox, second)
            boot_dest = _install_boot_sandbox(sandbox)
            result = _run_probe(boot_dest, sandbox, _env(sandbox))
            self.assertNotEqual(result.returncode, 0, result.stdout)
            self.assertIn("root_not_found", result.stderr)

    def test_cwd_and_module_different_roots_is_red(self):
        with tempfile.TemporaryDirectory() as td:
            outer = Path(td)
            module_repo = outer / "module-repo"
            cwd_repo = outer / "cwd-repo"
            complete = root_resolver.MARKER_SETS["current"]
            for repo in (module_repo, cwd_repo):
                _write_markers(repo, tuple(complete))
            boot_dest = _install_boot_sandbox(module_repo)
            result = _run_probe(boot_dest, cwd_repo, _env(module_repo))
            self.assertNotEqual(result.returncode, 0, result.stdout)
            self.assertIn("root_ambiguous", result.stderr)


if __name__ == "__main__":
    unittest.main()

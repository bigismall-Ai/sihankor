#!/usr/bin/env python3
"""共享 mathlib 缓存装配器的考题（不联网、秒级）。

验四件事：
1. 空共享根＋种子：装配出符号链接，共享目录里真有 mathlib；
2. 幂等：同键复跑零动作、只留一个缓存键；
3. 换 manifest：自动换键，旧键保留（可回滚）；
4. 目标树已有本地包目录：收进共享（mv）后补链接，不销毁数据。

跑法：
    python3 -m unittest discover -s experiments/rigs/mathlib_cache -p 'test_*.py'
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "setup_shared_cache.sh"
TOOLCHAIN = "leanprover/lean4:v4.35.0\n"

# 夹具键表件名与分析档键：位置值一律从仓里真键表按键取，不写字面位置。
CORE_DIR = "core"
PATHS_FILE = "paths.toml"
LEAN_KEY = "formal_lean_workspace"


def _repo_root_with_key_table() -> Path:
    for candidate in (HERE, *HERE.parents):
        if (candidate / CORE_DIR / PATHS_FILE).is_file():
            return candidate
    raise AssertionError(f"找不到 {CORE_DIR}/{PATHS_FILE}（从 {HERE} 向上）")


def _lean_ws_current() -> str:
    table = _repo_root_with_key_table() / CORE_DIR / PATHS_FILE
    doc = tomllib.loads(table.read_text(encoding="utf-8"))
    for row in doc.get("paths", []):
        if row.get("id") == LEAN_KEY:
            return str(row["current"])
    raise AssertionError(f"键表里没有键 {LEAN_KEY}")


# 分析档工作区（仓相对）：夹具树与各例断言共用这一个常量。
LEAN_WS = _lean_ws_current()


def make_worktree(root: Path, manifest: str = '{"version":"1.0.0","packages":[]}\n') -> Path:
    """建新布局树：树根自带 core/paths.toml（指 LEAN_WS），分析档目录落在该键值处。"""
    (root / CORE_DIR).mkdir(parents=True, exist_ok=True)
    (root / CORE_DIR / PATHS_FILE).write_text(
        f'[[paths]]\nid = "{LEAN_KEY}"\ncurrent = "{LEAN_WS}"\n'
        f'target = "{LEAN_WS}"\nkind = "directory"\n',
        encoding="utf-8",
    )
    pkg = root / LEAN_WS
    pkg.mkdir(parents=True, exist_ok=True)
    (pkg / "lean-toolchain").write_text(TOOLCHAIN, encoding="utf-8")
    (pkg / "lake-manifest.json").write_text(manifest, encoding="utf-8")
    return root


def run_setup(*args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", str(SCRIPT), *args],
        text=True, capture_output=True, timeout=120, encoding="utf-8", env=env,
    )


def key_of(pkg: Path) -> str:
    def h(path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    joined = (h(pkg / "lean-toolchain") + "\n" + h(pkg / "lake-manifest.json") + "\n").encode()
    return hashlib.sha256(joined).hexdigest()[:16]


class SharedCacheTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.wt = make_worktree(self.root / "wt")
        self.shared = self.root / "shared"
        self.seed = self.root / "seed"
        (self.seed / "mathlib").mkdir(parents=True)
        (self.seed / "mathlib" / "dummy.olean").write_text("x", encoding="utf-8")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def link(self) -> Path:
        return self.wt / LEAN_WS / ".lake" / "packages"

    def test_symlink_and_seed(self) -> None:
        cp = run_setup("--worktree", str(self.wt), "--shared", str(self.shared),
                       "--seed-from", str(self.seed))
        self.assertEqual(cp.returncode, 0, cp.stderr)
        self.assertTrue(self.link().is_symlink())
        target = Path(os.path.realpath(self.link()))
        expected = self.shared / "mathlib" / key_of(self.wt / LEAN_WS) / "packages"
        self.assertEqual(target, Path(os.path.realpath(expected)))
        self.assertTrue((target / "mathlib" / "dummy.olean").is_file())

    def test_idempotent_and_key_rotation(self) -> None:
        args = ("--worktree", str(self.wt), "--shared", str(self.shared),
                "--seed-from", str(self.seed))
        self.assertEqual(run_setup(*args).returncode, 0)
        first = os.path.realpath(self.link())
        second = run_setup(*args)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertIn("已装配", second.stdout)
        self.assertEqual(os.path.realpath(self.link()), first)
        self.assertEqual(len(list((self.shared / "mathlib").iterdir())), 1)

        # 换 manifest＝换键：链接变、旧键缓存保留。
        (self.wt / LEAN_WS / "lake-manifest.json").write_text(
            '{"version":"1.0.0","packages":[{"name":"mathlib"}]}\n', encoding="utf-8")
        third = run_setup(*args)
        self.assertEqual(third.returncode, 0, third.stderr)
        rotated = os.path.realpath(self.link())
        self.assertNotEqual(rotated, first)
        self.assertTrue(Path(first).is_dir())
        self.assertEqual(len(list((self.shared / "mathlib").iterdir())), 2)

    def test_adopts_existing_local_packages(self) -> None:
        local = self.wt / LEAN_WS / ".lake" / "packages"
        (local / "mathlib").mkdir(parents=True)
        (local / "mathlib" / "local.olean").write_text("y", encoding="utf-8")
        cp = run_setup("--worktree", str(self.wt), "--shared", str(self.shared))
        self.assertEqual(cp.returncode, 0, cp.stderr)
        self.assertTrue(self.link().is_symlink())
        target = Path(os.path.realpath(self.link()))
        self.assertTrue((target / "mathlib" / "local.olean").is_file())


    def test_dry_run_touches_nothing(self) -> None:
        cp = run_setup("--worktree", str(self.wt), "--shared", str(self.shared),
                       "--seed-from", str(self.seed), "--dry-run")
        self.assertEqual(cp.returncode, 0, cp.stderr)
        self.assertIn("dry-run", cp.stdout)
        self.assertFalse(self.shared.exists())
        self.assertFalse((self.wt / LEAN_WS / ".lake").exists())

    def test_rollback_restores_local_dir(self) -> None:
        local = self.wt / LEAN_WS / ".lake" / "packages"
        (local / "mathlib").mkdir(parents=True)
        (local / "mathlib" / "local.olean").write_text("y", encoding="utf-8")
        # 共享缓存同键已有 mathlib → 触发「本地目录改名留档」再建链；在链接前注入故障。
        cached = self.shared / "mathlib" / key_of(self.wt / LEAN_WS) / "packages" / "mathlib"
        cached.mkdir(parents=True)
        (cached / "cached.olean").write_text("z", encoding="utf-8")
        env = dict(os.environ, SIH_CACHE_FAULT="before-link")
        cp = run_setup("--worktree", str(self.wt), "--shared", str(self.shared), env=env)
        self.assertNotEqual(cp.returncode, 0)
        self.assertIn("回滚", cp.stderr)
        self.assertTrue(local.is_dir())
        self.assertFalse(local.is_symlink())
        self.assertTrue((local / "mathlib" / "local.olean").is_file())
        self.assertEqual(list(local.parent.glob("packages.local-*")), [])

    def test_sh_invocation_refused(self) -> None:
        cp = subprocess.run(["sh", str(SCRIPT), "--help"], text=True,
                            capture_output=True, encoding="utf-8")
        self.assertNotEqual(cp.returncode, 0)
        self.assertIn("bash", cp.stderr)

    def test_preflight_refuses_readonly_shared(self) -> None:
        ro = self.root / "ro"
        ro.mkdir()
        os.chmod(ro, 0o555)
        try:
            cp = run_setup("--worktree", str(self.wt), "--shared", str(ro),
                           "--seed-from", str(self.seed))
        finally:
            os.chmod(ro, 0o755)
        self.assertNotEqual(cp.returncode, 0)
        self.assertIn("不可写", cp.stderr)
        self.assertFalse((self.wt / LEAN_WS / ".lake").exists())

    def test_idempotent_with_readonly_cache(self) -> None:
        args = ("--worktree", str(self.wt), "--shared", str(self.shared),
                "--seed-from", str(self.seed))
        self.assertEqual(run_setup(*args).returncode, 0)
        key_dir = self.shared / "mathlib" / key_of(self.wt / LEAN_WS)
        os.chmod(key_dir, 0o555)
        try:
            cp = run_setup(*args)
        finally:
            os.chmod(key_dir, 0o755)
        self.assertEqual(cp.returncode, 0, cp.stderr)
        self.assertIn("已装配", cp.stdout)


if __name__ == "__main__":
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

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
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "setup_shared_cache.sh"
TOOLCHAIN = "leanprover/lean4:v4.35.0\n"


def make_worktree(root: Path, manifest: str = '{"version":"1.0.0","packages":[]}\n') -> Path:
    pkg = root / "lean" / "analysis"
    pkg.mkdir(parents=True)
    (pkg / "lean-toolchain").write_text(TOOLCHAIN, encoding="utf-8")
    (pkg / "lake-manifest.json").write_text(manifest, encoding="utf-8")
    return root


def run_setup(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", str(SCRIPT), *args],
        text=True, capture_output=True, timeout=120,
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
        return self.wt / "lean" / "analysis" / ".lake" / "packages"

    def test_symlink_and_seed(self) -> None:
        cp = run_setup("--worktree", str(self.wt), "--shared", str(self.shared),
                       "--seed-from", str(self.seed))
        self.assertEqual(cp.returncode, 0, cp.stderr)
        self.assertTrue(self.link().is_symlink())
        target = Path(os.path.realpath(self.link()))
        expected = self.shared / "mathlib" / key_of(self.wt / "lean" / "analysis") / "packages"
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
        (self.wt / "lean" / "analysis" / "lake-manifest.json").write_text(
            '{"version":"1.0.0","packages":[{"name":"mathlib"}]}\n', encoding="utf-8")
        third = run_setup(*args)
        self.assertEqual(third.returncode, 0, third.stderr)
        rotated = os.path.realpath(self.link())
        self.assertNotEqual(rotated, first)
        self.assertTrue(Path(first).is_dir())
        self.assertEqual(len(list((self.shared / "mathlib").iterdir())), 2)

    def test_adopts_existing_local_packages(self) -> None:
        local = self.wt / "lean" / "analysis" / ".lake" / "packages"
        (local / "mathlib").mkdir(parents=True)
        (local / "mathlib" / "local.olean").write_text("y", encoding="utf-8")
        cp = run_setup("--worktree", str(self.wt), "--shared", str(self.shared))
        self.assertEqual(cp.returncode, 0, cp.stderr)
        self.assertTrue(self.link().is_symlink())
        target = Path(os.path.realpath(self.link()))
        self.assertTrue((target / "mathlib" / "local.olean").is_file())


if __name__ == "__main__":
    unittest.main()

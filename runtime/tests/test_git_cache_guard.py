"""缓存护栏：验收跑测试生成的缓存不许混进提交。

病灶＝M5 验收单 sfd21094d91 的 `git add -A` 把 `__pycache__/*.pyc` 一并暂存。
本套覆盖六件事（全离线，只用本地 git）：
  一 有 `__pycache__/x.pyc` 的仓：snapshot 后索引与提交里都没有它，源码照进；
  二 `.pytest_cache/` 等目录缓存同样出索引、工作区文件不动；
  三 被人 `git add -f` 强制暂存的缓存 → `git_commit` 硬拒，错误串含路径；
  四 幂等：连续两次 snapshot 不重复写 `.git/info/exclude`；
  五 不污染源仓：源仓的 exclude／.gitignore 一字不变，只改会话克隆本地；
  六 覆盖判定：两边都不覆盖即拒（错误串带可粘贴模板）；.gitignore 全覆盖即通过。
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


from sihruntime.devices import (  # noqa: E402
    CACHE_PATTERNS,
    DeviceError,
    cache_ignore_guard,
    cache_ignore_status,
    git_commit,
    git_tree,
    snapshot_tree,
)
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")


def _run_git(repo: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=repo, capture_output=True,
                          text=True, timeout=30, env=dict(os.environ))
    if proc.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} 失败：{proc.stderr}")
    return proc.stdout


def _make_repo(root: Path) -> Path:
    repo = root / "repo"
    repo.mkdir()
    _run_git(repo, "init", "-q")
    _run_git(repo, "config", "user.email", "test@example.com")
    _run_git(repo, "config", "user.name", "test")
    (repo / "src").mkdir()
    (repo / "src" / "a.py").write_text("x = 1\n", encoding="utf-8")
    (repo / "__pycache__").mkdir()
    (repo / "__pycache__" / "x.pyc").write_bytes(b"\x00pyc-cache")
    return repo


def _commit_all(repo: Path, message: str) -> None:
    _run_git(repo, "add", "-A")
    _run_git(repo, "commit", "-q", "-m", message)


class GitCacheGuardTest(unittest.TestCase):
    def setUp(self) -> None:
        # 隔离全局 git 配置：不受机器上的全局 excludes 干扰，测试可重复。
        self._saved = {k: os.environ.get(k) for k in
                       ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_NOSYSTEM")}
        os.environ["GIT_CONFIG_GLOBAL"] = os.devnull
        os.environ["GIT_CONFIG_NOSYSTEM"] = "1"
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self._tmp.cleanup()

    def test_cache_not_in_index_or_commit(self):
        repo = _make_repo(self.tmp)
        tree = git_tree(repo)["tree"]
        self.assertEqual(_run_git(repo, "ls-files").split(), ["src/a.py"])
        git_commit(repo, "feat: 加源码", tree)
        tracked = _run_git(repo, "ls-tree", "-r", "--name-only", "HEAD").split()
        self.assertEqual(tracked, ["src/a.py"])
        self.assertFalse(any("pycache" in row for row in tracked), tracked)
        self.assertTrue((repo / "__pycache__" / "x.pyc").exists(),
                        "缓存只出索引，工作区文件不许删")

    def test_other_cache_dirs_also_excluded(self):
        repo = _make_repo(self.tmp)
        (repo / ".pytest_cache" / "v").mkdir(parents=True)
        (repo / ".pytest_cache" / "v" / "cache").write_text("x\n", encoding="utf-8")
        (repo / "htmlcov").mkdir()
        (repo / "htmlcov" / "index.html").write_text("<html/>", encoding="utf-8")
        (repo / ".coverage").write_text("data\n", encoding="utf-8")
        git_tree(repo)
        staged = _run_git(repo, "ls-files").split()
        self.assertEqual(staged, ["src/a.py"], staged)
        self.assertTrue((repo / ".pytest_cache" / "v" / "cache").exists())

    def test_forced_added_cache_is_rejected(self):
        repo = _make_repo(self.tmp)
        tree = git_tree(repo)["tree"]
        _run_git(repo, "add", "-f", "__pycache__/x.pyc")
        with self.assertRaises(DeviceError) as ctx:
            git_commit(repo, "bad", tree)
        message = str(ctx.exception)
        self.assertIn("缓存文件不得提交", message)
        self.assertIn("__pycache__/x.pyc", message)
        self.assertIn("强制 add", message)
        self.assertEqual(_run_git(repo, "rev-list", "--all").split(), [],
                         "硬拒后不许落提交")

    def test_snapshot_exclude_is_idempotent(self):
        repo = _make_repo(self.tmp)
        git_tree(repo)
        exclude = repo / ".git" / "info" / "exclude"
        first = exclude.read_bytes()
        for pattern in CACHE_PATTERNS:
            self.assertIn(pattern, first.decode("utf-8"))
        git_tree(repo)
        self.assertEqual(exclude.read_bytes(), first, "第二次 snapshot 不许重写")
        text = first.decode("utf-8")
        self.assertEqual(text.count("sihruntime 缓存护栏"), 1)
        for pattern in CACHE_PATTERNS:
            self.assertEqual(text.splitlines().count(pattern), 1, pattern)

    def test_source_repo_is_not_polluted(self):
        source = self.tmp / "source"
        source.mkdir()
        _run_git(source, "init", "-q")
        _run_git(source, "config", "user.email", "test@example.com")
        _run_git(source, "config", "user.name", "test")
        (source / "a.py").write_text("y = 2\n", encoding="utf-8")
        (source / ".gitignore").write_text("*.log\n", encoding="utf-8")
        _commit_all(source, "init")
        source_exclude = source / ".git" / "info" / "exclude"
        before_exclude = source_exclude.read_bytes()
        before_gitignore = (source / ".gitignore").read_bytes()

        clone = self.tmp / "session"
        _run_git(self.tmp, "clone", "-q", str(source), str(clone))
        git_tree(clone)

        self.assertEqual(source_exclude.read_bytes(), before_exclude)
        self.assertEqual((source / ".gitignore").read_bytes(), before_gitignore)
        clone_exclude = clone / ".git" / "info" / "exclude"
        self.assertNotEqual(clone_exclude.read_bytes(), before_exclude)
        for pattern in CACHE_PATTERNS:
            self.assertIn(pattern, clone_exclude.read_text(encoding="utf-8"))
        self.assertEqual((clone / ".gitignore").read_bytes(), before_gitignore)

    def test_ignore_guard_rejects_with_paste_template(self):
        repo = _make_repo(self.tmp)
        status = cache_ignore_status(repo)
        self.assertFalse(status["covered"])
        with self.assertRaises(DeviceError) as ctx:
            cache_ignore_guard(repo)
        message = str(ctx.exception)
        self.assertIn("缓存文件不得提交", message)
        self.assertIn("粘贴以下模板", message)  # 模板整块随错误串给出
        for pattern in CACHE_PATTERNS:
            self.assertIn(pattern, message)

    def test_gitignore_full_coverage_passes_without_exclude(self):
        repo = _make_repo(self.tmp)
        (repo / ".gitignore").write_text(
            "\n".join(CACHE_PATTERNS) + "\n", encoding="utf-8")
        self.assertTrue(cache_ignore_guard(repo)["covered"])
        exclude = repo / ".git" / "info" / "exclude"
        before = exclude.read_bytes()
        git_tree(repo)
        self.assertEqual(exclude.read_bytes(), before, "已全覆盖时不许碰 exclude")
        self.assertNotIn("sihruntime 缓存护栏", exclude.read_text(encoding="utf-8"))
        self.assertEqual(_run_git(repo, "ls-files").split(), [".gitignore", "src/a.py"])

    def test_snapshot_keeps_tree_hash_stable(self):
        repo = _make_repo(self.tmp)
        first = snapshot_tree(repo)
        second = snapshot_tree(repo)
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()

"""P2-04／R77.1-1 root resolver tests.

These tests use only temporary trees under TMPDIR; they never touch production
paths, ledgers, databases or another session's worktree. Sandbox marker trees are
built from the device's own ``MARKER_SETS``（不在此抄第二份组合名），仓内源件位置
一律由逻辑键得来，不手拼布局段、不数层级、不改 sys.path（R77.1-3；更正一）。

跑法（导入环境由命令给；cwd＝仓根，resolve 从这里向上认根）::

    env PYTHONPATH=<root 设备 src> python3 -m unittest discover -s <root 设备 tests>
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import root_resolver  # noqa: E402  导入环境由跑测试的命令给（PYTHONPATH=<device src>）


def _env() -> dict[str, str]:
    env = dict(os.environ)
    for key in ("SIH_REPO_ROOT", "SIH_LAYOUT"):
        env.pop(key, None)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


RESOLVER = Path(root_resolver.__file__).resolve()
REPO = Path(root_resolver.resolve(env=_env(), cwd=Path.cwd())["repo_root"])
PATHS = root_resolver.resolve_paths(root=REPO)
DEVICE_REL = RESOLVER.relative_to(REPO)


def _last_json(stdout: str) -> dict:
    lines = [line for line in stdout.splitlines() if line.strip()]
    return json.loads(lines[-1])


def _run(argv: list[str], cwd: Path, env: dict[str, str] | None = None):
    return subprocess.run([sys.executable, *argv], cwd=str(cwd), env=env or _env(),
                          capture_output=True, text=True, timeout=60)


def _write_markers(root: Path, layout: str) -> list[str]:
    """按设备自有的 ``MARKER_SETS[layout]`` 铺一套完整 marker（返回所写相对位）。"""
    required = list(root_resolver.MARKER_SETS[layout])
    for rel in required:
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("pilot\n", encoding="utf-8")
    return required


def _write_custom_markers(root: Path, rels: tuple[str, ...]) -> None:
    """铺一套**非设备组合**的 marker（负例用：boot 不许认第二套组合）。"""
    for rel in rels:
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("pilot\n", encoding="utf-8")


def _install_resolver(root: Path) -> Path:
    dest = root / DEVICE_REL
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(RESOLVER, dest)
    return dest


class RootResolverTests(unittest.TestCase):
    def test_repo_layout_resolves_from_cwd(self):
        result = _run([str(RESOLVER), "resolve", "--json"], REPO)
        self.assertEqual(result.returncode, 0, result.stderr)
        detail = _last_json(result.stdout)["detail"]
        self.assertEqual(detail["repo_root"], str(REPO))
        self.assertEqual(detail["layout"], "current")
        self.assertIn(detail["source"], {"cwd", "module"})
        self.assertTrue(detail["marker_evidence"])
        self.assertEqual(detail["pathreg_version"], "pilot-root@draft-2026-12-08")

    def test_explicit_invalid_root_does_not_fall_back(self):
        with tempfile.TemporaryDirectory() as td:
            empty = Path(td) / "empty"
            empty.mkdir()
            result = _run([str(RESOLVER), "resolve", "--repo-root", str(empty), "--json"], REPO)
            self.assertEqual(result.returncode, 1)
            detail = _last_json(result.stdout)["detail"]
            self.assertEqual(detail["code"], "root_not_found")
            self.assertEqual(detail["source"], "explicit")

    def test_explicit_beats_env(self):
        with tempfile.TemporaryDirectory() as td:
            outer = Path(td)
            chosen = outer / "chosen"
            other = outer / "other"
            for repo in (chosen, other):
                repo.mkdir()
                _write_markers(repo, "current")
            resolver = _install_resolver(chosen)
            env = _env()
            env["SIH_REPO_ROOT"] = str(other)
            result = _run([str(resolver), "resolve", "--repo-root", str(chosen), "--json"],
                          outer, env)
            self.assertEqual(result.returncode, 0, result.stderr)
            detail = _last_json(result.stdout)["detail"]
            self.assertEqual(detail["source"], "explicit")
            self.assertEqual(detail["repo_root"], str(chosen.resolve()))

    def test_env_relative_root(self):
        with tempfile.TemporaryDirectory() as td:
            outer = Path(td)
            repo = outer / "repo"
            repo.mkdir()
            _write_markers(repo, "current")
            resolver = _install_resolver(repo)
            env = _env()
            env["SIH_REPO_ROOT"] = "repo"
            result = _run([str(resolver), "resolve", "--json"], outer, env)
            self.assertEqual(result.returncode, 0, result.stderr)
            detail = _last_json(result.stdout)["detail"]
            self.assertEqual(detail["source"], "env")
            self.assertEqual(detail["repo_root"], str(repo.resolve()))
            self.assertEqual(detail["layout"], "current")

    def test_blank_env_is_treated_as_unset(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "repo"
            repo.mkdir()
            _write_markers(repo, "current")
            resolver = _install_resolver(repo)
            env = _env()
            env["SIH_REPO_ROOT"] = "   "
            result = _run([str(resolver), "resolve", "--json"], repo, env)
            self.assertEqual(result.returncode, 0, result.stderr)
            detail = _last_json(result.stdout)["detail"]
            self.assertEqual(detail["source"], "cwd")
            self.assertEqual(detail["repo_root"], str(repo.resolve()))

    def test_env_dotdot_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "repo"
            repo.mkdir()
            _write_markers(repo, "current")
            resolver = _install_resolver(repo)
            env = _env()
            env["SIH_REPO_ROOT"] = "../repo"
            result = _run([str(resolver), "resolve", "--json"], repo, env)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(_last_json(result.stdout)["detail"]["code"], "invalid_input")

    def test_cwd_discovery_in_temp_repo(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "repo"
            repo.mkdir()
            _write_markers(repo, "current")
            resolver = _install_resolver(repo)
            result = _run([str(resolver), "resolve", "--json"], repo)
            self.assertEqual(result.returncode, 0, result.stderr)
            detail = _last_json(result.stdout)["detail"]
            self.assertEqual(detail["source"], "cwd")
            self.assertEqual(detail["repo_root"], str(repo.resolve()))

    def test_module_fallback_when_cwd_is_outside(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "repo"
            repo.mkdir()
            _write_markers(repo, "target")
            resolver = _install_resolver(repo)
            elsewhere = Path(td) / "elsewhere"
            elsewhere.mkdir()
            result = _run([str(resolver), "resolve", "--json"], elsewhere)
            self.assertEqual(result.returncode, 0, result.stderr)
            detail = _last_json(result.stdout)["detail"]
            self.assertEqual(detail["source"], "module")
            self.assertEqual(detail["layout"], "target")

    def test_cwd_and_module_different_roots_is_red(self):
        with tempfile.TemporaryDirectory() as td:
            outer = Path(td)
            module_repo = outer / "module-repo"
            cwd_repo = outer / "cwd-repo"
            for repo in (module_repo, cwd_repo):
                repo.mkdir()
                _write_markers(repo, "current")
            resolver = _install_resolver(module_repo)
            result = _run([str(resolver), "resolve", "--json"], cwd_repo)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(_last_json(result.stdout)["detail"]["code"], "root_ambiguous")

    def test_dual_layout_requires_declaration(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "repo"
            repo.mkdir()
            _write_markers(repo, "current")
            _write_markers(repo, "target")
            resolver = _install_resolver(repo)
            result = _run([str(resolver), "resolve", "--json"], repo)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(_last_json(result.stdout)["detail"]["code"], "layout_conflict")
            chosen = _run([str(resolver), "resolve", "--layout", "target", "--json"], repo)
            self.assertEqual(chosen.returncode, 0, chosen.stderr)
            self.assertEqual(_last_json(chosen.stdout)["detail"]["layout"], "target")

    def test_nested_repos_are_ambiguous(self):
        with tempfile.TemporaryDirectory() as td:
            outer = Path(td) / "outer"
            inner = outer / "inner"
            inner.mkdir(parents=True)
            _write_markers(outer, "current")
            _write_markers(inner, "current")
            resolver = _install_resolver(outer)
            result = _run([str(resolver), "resolve", "--json"], inner)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(_last_json(result.stdout)["detail"]["code"], "root_ambiguous")

    def test_doctor_never_reports_values(self):
        result = _run([str(RESOLVER), "doctor", "--json"], REPO)
        self.assertEqual(result.returncode, 0, result.stderr)
        detail = _last_json(result.stdout)["detail"]
        self.assertTrue(detail["doctor_read_only"])
        for key in ("SIH_MODELS_ROOT", "SIH_BENCH_ROOT", "SIH_LEDGER_HOME", "SIH_LEDGER_DB"):
            self.assertNotIn("value", detail["environment"][key])
            self.assertFalse(detail["environment"][key]["reinterpreted"])


class ResolvePathsTests(unittest.TestCase):
    """resolve_paths 一行转发共享 pathreg：根＋逻辑键，未知键 fail-closed。"""

    def test_resolve_paths_returns_logical_registry(self):
        reg = root_resolver.resolve_paths(cwd=REPO)
        self.assertEqual(reg.get("core_law"), PATHS.get("core_law"))
        self.assertTrue(reg.get("generated").is_dir())
        self.assertEqual(reg.join("core_law", "cli-registry.toml"),
                         PATHS.join("core_law", "cli-registry.toml"))

    def test_resolve_paths_accepts_known_root(self):
        reg = root_resolver.resolve_paths(root=REPO)
        self.assertEqual(reg.root, REPO)
        self.assertEqual(reg.get("toolkit_devices"), PATHS.get("toolkit_devices"))

    def test_resolve_paths_unknown_key_is_fail_closed(self):
        reg = root_resolver.resolve_paths(cwd=REPO)
        with self.assertRaises(Exception) as ctx:
            reg.get("__no_such_key__")
        self.assertEqual(getattr(ctx.exception, "code", ""), "unknown_key")

    def test_pathreg_source_is_the_single_announced_slot(self):
        src = root_resolver.pathreg_source(REPO)
        self.assertTrue(src.is_dir())
        # 共享库的包就在那里；消费者只经此函数拿导入位，不另存落位字面。
        import pathreg  # noqa: PLC0415  resolve_paths 已把它放进导入面
        # 整路径比（不用 startswith）：包文件必须恰是该告知位下的 pathreg/__init__.py
        self.assertEqual(Path(pathreg.__file__).resolve(),
                         (Path(src) / "pathreg" / "__init__.py").resolve(),
                         f"pathreg 模块须从告知位导入：{pathreg.__file__} vs {src}")

    def test_resolve_rel_rejects_escaping_paths(self):
        reg = root_resolver.resolve_paths(root=REPO)
        rel = PATHS.rel("core_law", "cli-registry.toml")
        self.assertEqual(reg.resolve_rel(rel), PATHS.join("core_law", "cli-registry.toml"))
        for bad in ("../outside", "/abs/path", "py\\sih.py"):
            with self.assertRaises(Exception) as ctx:
                reg.resolve_rel(bad)
            self.assertEqual(getattr(ctx.exception, "code", ""), "invalid_input")


if __name__ == "__main__":
    unittest.main()

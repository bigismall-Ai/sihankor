"""P2-04 pilot root resolver tests.

The resolver is the pilot subset of the P3-03 root contract. These tests use
only temporary trees under TMPDIR; they never touch production paths, ledgers,
databases or another session's worktree.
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

HERE = Path(__file__).resolve()
REPO = next(p for p in (HERE, *HERE.parents) if (p / "lean-toolchain").is_file()
            and (p / "py/sih.py").is_file())
DEVICE = HERE.parent.parent
DEVICE_REL = DEVICE.relative_to(REPO)
RESOLVER = DEVICE / "src/root_resolver.py"

sys.path.insert(0, str(DEVICE / "src"))
import root_resolver  # noqa: E402  同件进程内导入（resolve_paths 转发共享 pathreg）


def _env() -> dict[str, str]:
    env = dict(os.environ)
    for key in ("SIH_REPO_ROOT", "SIH_LAYOUT"):
        env.pop(key, None)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def _last_json(stdout: str) -> dict:
    lines = [line for line in stdout.splitlines() if line.strip()]
    return json.loads(lines[-1])


def _run(argv: list[str], cwd: Path, env: dict[str, str] | None = None):
    return subprocess.run([sys.executable, *argv], cwd=str(cwd), env=env or _env(),
                          capture_output=True, text=True, timeout=60)


def _write_markers(root: Path, layout: str) -> None:
    (root / "lean-toolchain").write_text("pilot\n", encoding="utf-8")
    (root / "core/law").mkdir(parents=True, exist_ok=True)
    (root / "core/law/cli-registry.toml").write_text("[registry]\n", encoding="utf-8")
    if layout in {"current", "both"}:
        (root / "py").mkdir(parents=True, exist_ok=True)
        (root / "py/sih.py").write_text("# pilot\n", encoding="utf-8")
    if layout in {"target", "both"}:
        (root / "toolkit").mkdir(parents=True, exist_ok=True)
        (root / "toolkit/registry.toml").write_text("[registry]\n", encoding="utf-8")


def _install_resolver(root: Path) -> Path:
    dest = root / DEVICE_REL / "src/root_resolver.py"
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

    def test_dual_layout_requires_declaration(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "repo"
            repo.mkdir()
            _write_markers(repo, "both")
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
        self.assertEqual(reg.get("core_law"), (REPO / "core" / "law").resolve())
        self.assertTrue(reg.get("generated").is_dir())
        self.assertEqual(reg.join("core_law", "cli-registry.toml"),
                         (REPO / "core" / "law" / "cli-registry.toml").resolve())

    def test_resolve_paths_unknown_key_is_fail_closed(self):
        reg = root_resolver.resolve_paths(cwd=REPO)
        with self.assertRaises(Exception) as ctx:
            reg.get("__no_such_key__")
        self.assertEqual(getattr(ctx.exception, "code", ""), "unknown_key")


if __name__ == "__main__":
    unittest.main()

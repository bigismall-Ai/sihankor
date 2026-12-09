"""批 63：补 P1 两件工具——worktree 三件与 AST 符号检索（symbol_search）。

全部离线，不接 LSP：
  一 worktree_create 建在同级目录、名字校验、重名拒、隔离不变量；
  二 worktree_list 列出新建块并标出当前会话工作区；
  三 worktree_remove 干净删／脏拒／force 强删并落账；
  四 force=True 的动态风险档（risk_hits 与网关人签）；
  五 symbol_search 精确／前缀／子串三档得分递减；
  六 kind=def｜ref｜call 三种过滤；
  七 跳过 .git／node_modules／.venv／__pycache__／build／dist；
  八 k 截断、空查询拒、path_prefix 过滤；
  九 接线：PLATES／IMPL／TOOL_SCHEMAS 在册，只挂 builder 工牌。
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path


from sihruntime.artifacts import Artifacts  # noqa: E402
from sihruntime.devices import (  # noqa: E402
    IMPL, PLATES, DeviceError, risk_hits, symbol_search, worktree_create,
    worktree_list, worktree_remove,
)
from sihruntime.gateway import ApprovalRequired, Gateway  # noqa: E402
from sihruntime.ledger import Ledger  # noqa: E402
from sihruntime.providers import ENGINE_ONLY_TOOLS, TOOL_SCHEMAS  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr)
    return proc.stdout.strip()


def _make_repo(tmp: Path) -> Path:
    repo = tmp / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "fixture")
    _git(repo, "config", "user.email", "fixture@localhost")
    (repo / "base.py").write_text("def base():\n    return 1\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    return repo


class _FakeLedger:
    def __init__(self):
        self.events = []

    def append(self, type_: str, payload: dict) -> dict:
        self.events.append({"type": type_, "payload": payload})
        return self.events[-1]


class _RepoCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.repo = _make_repo(self.tmp)

    def tearDown(self):
        # force 清掉本用例建的 worktree，避免临时目录里留 git 登记。
        for path in sorted(self.tmp.glob("sih-wt-*")):
            subprocess.run(["git", "worktree", "remove", "--force", str(path)],
                           cwd=self.repo, capture_output=True, text=True)
        self._tmp.cleanup()


class WorktreeCreate(_RepoCase):
    def test_create_sibling_and_base_commit(self):
        base = _git(self.repo, "rev-parse", "HEAD")
        out = worktree_create(self.repo, "alpha")
        target = self.tmp / "sih-wt-alpha"
        self.assertEqual(out["name"], "alpha")
        self.assertEqual(Path(out["path"]), target.resolve())
        self.assertEqual(out["base_commit"], base)
        self.assertTrue(target.is_dir())
        # 隔离不变量：不在会话工作区内部。
        self.assertNotEqual(target, self.repo)
        self.assertNotIn(self.repo, target.parents)

    def test_duplicate_rejected(self):
        worktree_create(self.repo, "dup")
        with self.assertRaises(DeviceError) as ctx:
            worktree_create(self.repo, "dup")
        self.assertIn("已存在", str(ctx.exception))

    def test_illegal_names_rejected(self):
        for name in ("Bad", "../x", "-lead", "with/slash", "", "a" * 42):
            with self.subTest(name=name):
                with self.assertRaises(DeviceError):
                    worktree_create(self.repo, name)

    def test_inside_session_dir_rejected(self):
        # 构造：把一个位于会话工作区内部的路径交给 remove，隔离判据必须拒。
        inside = self.repo / "sih-wt-inside"
        inside.mkdir()
        with self.assertRaises(DeviceError) as ctx:
            worktree_remove(self.repo, str(inside))
        self.assertIn("内部", str(ctx.exception))


class WorktreeList(_RepoCase):
    def test_lists_new_worktree_and_marks_current(self):
        created = worktree_create(self.repo, "listed")
        out = worktree_list(self.repo)
        paths = {Path(row["path"]).resolve() for row in out["worktrees"]}
        self.assertIn(Path(created["path"]).resolve(), paths)
        self.assertIn(self.repo.resolve(), paths)
        current = [row for row in out["worktrees"] if row["current"]]
        self.assertEqual(len(current), 1)
        self.assertEqual(Path(current[0]["path"]).resolve(), self.repo.resolve())
        self.assertEqual(Path(out["session_worktree"]).resolve(), self.repo.resolve())


class WorktreeRemove(_RepoCase):
    def test_clean_remove_success(self):
        created = worktree_create(self.repo, "clean")
        ledger = _FakeLedger()
        out = worktree_remove(self.repo, created["path"], ledger=ledger)
        self.assertTrue(out["removed"])
        self.assertFalse(out["forced"])
        self.assertFalse(Path(created["path"]).exists())
        self.assertEqual([ev["type"] for ev in ledger.events], ["worktree.removed"])

    def test_dirty_rejected_with_file_list(self):
        created = worktree_create(self.repo, "dirty")
        (Path(created["path"]) / "dirty.txt").write_text("x", encoding="utf-8")
        with self.assertRaises(DeviceError) as ctx:
            worktree_remove(self.repo, created["path"])
        self.assertIn("dirty.txt", str(ctx.exception))
        self.assertTrue(Path(created["path"]).exists())

    def test_force_remove_logs_force_removed(self):
        created = worktree_create(self.repo, "forced")
        (Path(created["path"]) / "dirty.txt").write_text("x", encoding="utf-8")
        ledger = _FakeLedger()
        out = worktree_remove(self.repo, created["path"], force=True, ledger=ledger)
        self.assertTrue(out["removed"])
        self.assertTrue(out["forced"])
        self.assertFalse(Path(created["path"]).exists())
        self.assertEqual([ev["type"] for ev in ledger.events],
                         ["worktree.force_removed"])

    def test_force_is_dynamic_packet(self):
        self.assertEqual(PLATES["worktree_remove"]["risk"], "auto")
        self.assertEqual(risk_hits("worktree_remove", {"force": True}),
                         ["worktree-force"])
        self.assertEqual(risk_hits("worktree_remove", {"force": False}), [])
        ledger = Ledger(self.tmp / "ledger.ndjson")
        agents = {"builder": {
            "id": "builder", "charter": "构建工", "provider": "scripted-writer",
            "model": "demo", "tools": ["worktree_remove"],
            "budget": {"calls": 5, "tokens": 1000, "context_tokens": 100},
            "max_turns": 2,
        }}
        gate = Gateway(ledger, Artifacts(self.tmp / "art"), agents, self.repo)
        with self.assertRaises(ApprovalRequired):
            gate.invoke("builder", "worktree_remove",
                        {"path": str(self.tmp / "sih-wt-nope"), "force": True})
        decided = [ev for ev in ledger.events if ev["type"] == "effect.decided"]
        self.assertEqual(decided[-1]["payload"]["danger"], ["worktree-force"])


class SymbolSearch(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "pkg").mkdir()
        (self.root / "pkg" / "syms.py").write_text(
            "def alpha():\n"
            "    return 1\n"
            "\n"
            "def alphabet():\n"
            "    return 2\n"
            "\n"
            "def myalpha():\n"
            "    return 3\n"
            "\n"
            "def caller():\n"
            "    alpha()\n"
            "    ref = alphabet\n"
            "    return ref\n",
            encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def test_score_tiers_exact_prefix_substring(self):
        rows = symbol_search(self.root, "alpha", kind="def")["results"]
        scores = {row["symbol"]: row["score"] for row in rows}
        self.assertEqual(scores["alpha"], 100)
        self.assertEqual(scores["alphabet"], 80)
        self.assertEqual(scores["myalpha"], 60)
        self.assertEqual([row["symbol"] for row in rows][:3],
                         ["alpha", "alphabet", "myalpha"])

    def test_case_insensitive_falls_back(self):
        rows = symbol_search(self.root, "ALPHA", kind="def")["results"]
        scores = {row["symbol"]: row["score"] for row in rows}
        self.assertEqual(scores["alpha"], 90)
        self.assertEqual(scores["alphabet"], 70)
        self.assertEqual(scores["myalpha"], 50)

    def test_kind_filters(self):
        defs = symbol_search(self.root, "alpha", kind="def")["results"]
        refs = symbol_search(self.root, "alpha", kind="ref")["results"]
        calls = symbol_search(self.root, "alpha", kind="call")["results"]
        self.assertTrue(all(row["kind"] == "def" for row in defs))
        self.assertTrue(all(row["kind"] == "ref" for row in refs))
        self.assertTrue(all(row["kind"] == "call" for row in calls))
        # 精确名 alpha：定义面含精确／前缀／子串三个函数；引用含 alpha() 的 Name；
        # 调用点只有 alpha 这一处（alphabet 只是被赋值引用，没有被调用）。
        self.assertIn("alpha", [row["symbol"] for row in defs])
        self.assertIn("alpha", [row["symbol"] for row in refs])
        self.assertEqual([row["symbol"] for row in calls], ["alpha"])

    def test_skip_noise_dirs(self):
        for noise in (".git", "node_modules", ".venv", "__pycache__", "build", "dist"):
            d = self.root / noise
            d.mkdir(exist_ok=True)
            (d / "hidden.py").write_text("def hidden_symbol():\n    pass\n",
                                         encoding="utf-8")
        rows = symbol_search(self.root, "hidden_symbol", kind="def")["results"]
        self.assertEqual(rows, [])
        rows = symbol_search(self.root, "alpha", kind="def")["results"]
        self.assertEqual({row["path"] for row in rows}, {"pkg/syms.py"})

    def test_k_truncation(self):
        out = symbol_search(self.root, "alpha", kind="def", k=2)
        self.assertEqual(len(out["results"]), 2)
        self.assertGreater(out["total"], 2)
        self.assertTrue(out["truncated"])

    def test_empty_query_rejected(self):
        for query in ("", "   "):
            with self.subTest(query=query):
                with self.assertRaises(DeviceError):
                    symbol_search(self.root, query)

    def test_path_prefix_filter(self):
        (self.root / "other.py").write_text("def alpha_other():\n    pass\n",
                                            encoding="utf-8")
        rows = symbol_search(self.root, "alpha", kind="def",
                             path_prefix="pkg/")["results"]
        self.assertTrue(rows)
        self.assertTrue(all(row["path"].startswith("pkg/") for row in rows))

    def test_invalid_kind_rejected(self):
        with self.assertRaises(DeviceError):
            symbol_search(self.root, "alpha", kind="bogus")


class Wiring(unittest.TestCase):
    NEW = ("worktree_create", "worktree_list", "worktree_remove", "symbol_search")

    def test_registered_everywhere(self):
        for name in self.NEW:
            self.assertIn(name, PLATES)
            self.assertIn(name, IMPL)
            self.assertIn(name, TOOL_SCHEMAS)
        self.assertIs(IMPL["symbol_search"], symbol_search)
        self.assertEqual(set(PLATES), set(TOOL_SCHEMAS) | set(ENGINE_ONLY_TOOLS))

    def test_builder_badge_only(self):
        doc = tomllib.loads((RUNTIME / "agents" / "agents.toml").read_text(
            encoding="utf-8"))
        builder = doc["agent"]["builder"]["tools"]
        for name in self.NEW:
            self.assertIn(name, builder)
        for agent in ("writer", "writer_self", "verifier", "applier"):
            tools = doc["agent"][agent]["tools"]
            for name in self.NEW:
                self.assertNotIn(name, tools)


if __name__ == "__main__":
    unittest.main()

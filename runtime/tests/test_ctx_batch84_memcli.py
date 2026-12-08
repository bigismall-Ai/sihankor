"""批 84：`sih memory` CLI——开工前就能写 project 记忆（不经过会话）。

批 83 端到端踩到的顺序坑：project scope 只能写进「已开出来的会话工作区」，
于是必须先 `create(max_steps=0)` → 再写 → 再 `advance`。本批把顺序修顺：

  一 `sih memory add --scope project` 在临时工作区写出 `.sih/memory.jsonl`，
    字段（scope／text／kind／confidence／source）与退出码都对；
  二 `.sih/` 自动建且权限 0o700；工作区有 `.gitignore` 时只补 `.sih/` 一条；
  三 `list`／`stats` 出单行 JSON，条数正确；`agent` scope 落 `SIH_MEMORY_DIR`；
  四 开工前写好的 project 记忆，`create(..., max_steps=0)` ＋ `advance` 的
    装配里能命中（脚本 provider，不跑真模型）；
  五 非法 scope／kind／confidence、空 text 一律拒（非零，失败关闭）；
  六 CLI 与模型侧 `memory` 工具写同一份存储——追加即可，互不覆盖。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RUNTIME))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）
from sihruntime import devices  # noqa: E402
from sihruntime.engine import Engine  # noqa: E402
from sihruntime.providers import PROVIDERS, _final  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

BIN = PATHS.get("file_runtime_bin_sih")

CAPABILITIES = """
[capability.writer]
charter = "实施工：先看再改。"
provider = "test-b84-final"
model = "demo"
tools = ["read_file"]
budget = { calls = 4, tokens = 8000, context_tokens = 8000 }
max_turns = 1
"""

PLAN = """
[plan.p]
description = "批 84 夹具计划"

[[plan.p.step]]
id = "work"
capability = "implementer"
needs = []
"""


class _FinalProvider:
    """不发工具、第一轮就 final——只要把装配面走完，不跑真模型。"""

    CAPTURED: list[dict] = []

    def complete(self, request: dict) -> dict:
        _FinalProvider.CAPTURED.append(request)
        return _final("已交卷")


PROVIDERS["test-b84-final"] = _FinalProvider


def _git(repo: Path, *args: str) -> None:
    proc = subprocess.run(
        ["git", "-c", "user.name=b84", "-c", "user.email=b84@localhost",
         *args], cwd=str(repo), capture_output=True, text=True)
    if proc.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} 失败：{proc.stderr}")


def _last_json(proc: subprocess.CompletedProcess) -> dict:
    lines = [line for line in proc.stdout.splitlines() if line.strip()]
    if not lines:
        raise AssertionError(f"没有 JSON 输出：{proc.stderr}")
    return json.loads(lines[-1])


class _Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name).resolve()
        self.workspace = self.tmp / "ws"
        self.workspace.mkdir()
        self.memory_dir = self.tmp / "memory"
        self._old = {name: os.environ.get(name)
                     for name in ("SIH_MEMORY_DIR", "SIH_MEMORY_CONFIG")}
        os.environ["SIH_MEMORY_DIR"] = str(self.memory_dir)
        os.environ["SIH_MEMORY_CONFIG"] = str(self.tmp / "memory.toml")
        _FinalProvider.CAPTURED.clear()

    def tearDown(self):
        for name, value in self._old.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        self._tmp.cleanup()

    # ---- 夹具 ----
    def env(self) -> dict:
        env = dict(os.environ)
        env["SIH_MEMORY_DIR"] = str(self.memory_dir)
        env["SIH_MEMORY_CONFIG"] = str(self.tmp / "memory.toml")
        return env

    def cli(self, *args: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(BIN), *args],
                              cwd=str(cwd or self.workspace),
                              capture_output=True, text=True, env=self.env())

    def add(self, *extra: str, cwd: Path | None = None) -> dict:
        proc = self.cli("memory", "add", *extra, cwd=cwd)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return _last_json(proc)

    def wal(self, root: Path | None = None) -> Path:
        return (root or self.workspace) / ".sih" / "memory.jsonl"

    def rows(self, root: Path | None = None) -> list[dict]:
        path = self.wal(root)
        return [json.loads(line) for line in
                path.read_text(encoding="utf-8").splitlines() if line.strip()]


class CliAddWritesProjectScope(_Base):
    def test_add_project_writes_fields_and_0700_dir(self):
        detail = self.add("--scope", "project", "--text", "本仓测试命令是 pytest。",
                          "--kind", "rule", "--confidence", "0.9",
                          "--source", "raw:manual-b84")
        self.assertEqual(detail["status"], "ok")
        body = detail["detail"]
        self.assertEqual(body["action"], "append")
        self.assertEqual(body["scope"], "project")
        self.assertEqual(body["text"], "本仓测试命令是 pytest。")
        self.assertEqual(body["kind"], "rule")
        self.assertEqual(float(body["confidence"]), 0.9)
        self.assertEqual(body["source"], "raw:manual-b84")
        self.assertEqual(Path(body["path"]), self.wal())
        self.assertTrue(self.wal().is_file())
        mode = self.wal().parent.stat().st_mode & 0o777
        self.assertEqual(mode, 0o700)
        row = self.rows()[0]
        self.assertEqual(row["scope"], "project")
        self.assertEqual(row["text"], "本仓测试命令是 pytest。")
        self.assertEqual(row["kind"], "rule")
        self.assertEqual(row["source"], "raw:manual-b84")

    def test_gitignore_gets_only_one_sih_line(self):
        (self.workspace / ".gitignore").write_text("build/\n", encoding="utf-8")
        first = self.add("--scope", "project", "--text", "第一条约定。")
        self.assertTrue(first["detail"]["gitignore_added"])
        second = self.add("--scope", "project", "--text", "第二条约定。")
        self.assertFalse(second["detail"]["gitignore_added"])
        lines = (self.workspace / ".gitignore").read_text(
            encoding="utf-8").splitlines()
        self.assertEqual(lines.count(".sih/"), 1)

    def test_agent_scope_lands_in_memory_dir(self):
        detail = self.add("--scope", "agent", "--text", "跨项目经验：先跑测试。",
                          "--kind", "lesson")
        self.assertEqual(detail["detail"]["scope"], "agent")
        path = self.memory_dir / "agent.jsonl"
        self.assertTrue(path.is_file())
        self.assertFalse((self.workspace / ".sih" / "agent.jsonl").exists())


class CliListAndStats(_Base):
    def test_list_and_stats_counts(self):
        self.add("--scope", "project", "--text", "项目约定甲。")
        self.add("--scope", "project", "--text", "项目约定乙。")
        self.add("--scope", "agent", "--text", "代理经验丙。")

        listed = _last_json(self.cli("memory", "list", "--scope", "project",
                                     "--k", "10"))
        self.assertEqual(listed["status"], "ok")
        self.assertEqual(listed["detail"]["count"], 2)
        texts = {row["text"] for row in listed["detail"]["results"]}
        self.assertEqual(texts, {"项目约定甲。", "项目约定乙。"})

        all_listed = _last_json(self.cli("memory", "list", "--k", "10"))
        self.assertEqual(all_listed["detail"]["scope"], "all")
        self.assertEqual(all_listed["detail"]["count"], 3)

        stats = _last_json(self.cli("memory", "stats"))
        self.assertEqual(stats["status"], "ok")
        self.assertEqual(stats["detail"]["total_entries"], 3)
        self.assertEqual(stats["detail"]["scopes"]["project"]["entries"], 2)
        self.assertEqual(stats["detail"]["scopes"]["agent"]["entries"], 1)
        self.assertTrue(stats["detail"]["scopes"]["agent"]["path"].startswith(
            str(self.memory_dir)))


class CliValidation(_Base):
    def _reject(self, *args: str) -> dict:
        proc = self.cli("memory", "add", *args)
        self.assertNotEqual(proc.returncode, 0)
        return _last_json(proc)

    def test_bad_scope_rejected(self):
        detail = self._reject("--scope", "bogus", "--text", "x")
        self.assertEqual(detail["status"], "error")
        self.assertIn("scope", detail["detail"]["error"])
        self.assertFalse(self.wal().exists())

    def test_bad_kind_rejected(self):
        detail = self._reject("--scope", "project", "--text", "x",
                              "--kind", "nope")
        self.assertIn("kind", detail["detail"]["error"])
        self.assertFalse(self.wal().exists())

    def test_bad_confidence_rejected(self):
        for bad in ("-0.1", "1.01", "abc"):
            detail = self._reject("--scope", "project", "--text", "x",
                                  "--confidence", bad)
            self.assertIn("confidence", detail["detail"]["error"])
        self.assertFalse(self.wal().exists())

    def test_empty_text_rejected(self):
        detail = self._reject("--scope", "project", "--text", "   ")
        self.assertIn("text", detail["detail"]["error"])
        self.assertFalse(self.wal().exists())


class SessionSeesPreworkMemory(_Base):
    def _repo(self) -> Path:
        repo = self.tmp / "repo"
        repo.mkdir()
        (repo / "calc.py").write_text("def add(a, b):\n    return a - b\n",
                                      encoding="utf-8")
        _git(repo, "init", "-q")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "seed")
        return repo

    def test_advance_assembles_prework_project_memory(self):
        repo = self._repo()
        phrase = "本仓测试命令是 python3 -m pytest test/。"
        self.add("--scope", "project", "--text", phrase, "--kind", "rule",
                 "--confidence", "0.9", cwd=repo)
        # 源头 `.sih/` 不入 git：clone 不会带过去，靠开仓时的同步带进工作区。
        self.assertTrue((repo / ".sih" / "memory.jsonl").is_file())

        caps = self.tmp / "capabilities.toml"
        plan = self.tmp / "plan.toml"
        caps.write_text(CAPABILITIES, encoding="utf-8")
        plan.write_text(PLAN, encoding="utf-8")
        eng = Engine(self.tmp / "run", agents_path=caps, plans_path=plan,
                     demo_src=repo, tasks_path=self.tmp / "tasks.toml")
        sid = eng.create("修 pytest 测试失败", plan_id="p", arm="C",
                         ctx=True, max_steps=0)
        session = eng.session(sid)
        self.assertTrue((session.work / ".sih" / "memory.jsonl").is_file(),
                        "开仓时 project 记忆没带进会话工作区")
        self.assertEqual(_FinalProvider.CAPTURED, [])

        eng.advance(sid, max_steps=1)
        self.assertTrue(_FinalProvider.CAPTURED)
        session = eng.session(sid)   # 重新取会话：账本已续写
        events = [ev for ev in session.ledger.events
                  if ev["type"] == "context.assembled"]
        self.assertTrue(events, "没有 context.assembled")
        payload = events[0]["payload"]
        cards = [card for card in payload["sections"] if card["kind"] == "memory"]
        self.assertEqual(len(cards), 1, payload["sections"])
        self.assertTrue(payload.get("memory_ids"))
        plan_obj = session.artifacts.get(payload["plan_ref"])
        self.assertIn("pytest", json.dumps(plan_obj, ensure_ascii=False))


class SharedStoreWithModelTool(_Base):
    def test_cli_and_model_tool_share_project_store(self):
        self.add("--scope", "project", "--text", "CLI 写的约定。")
        written = devices.memory(self.workspace, "append", "project",
                                 text="模型工具写的经验。", kind="lesson",
                                 confidence=0.7, actor="writer", step="work")
        # MEM-13：非空 actor 的模型写入先进隔离账，不污染活跃召回。
        self.assertEqual(written["action"], "quarantine")
        self.assertEqual([row["text"] for row in self.rows()], ["CLI 写的约定。"])
        quarantined = devices.memory(self.workspace, "quarantine_list", "project")
        self.assertIn("模型工具写的经验。",
                      {row["text"] for row in quarantined["results"]})
        # 可信调用方（空 actor）显式转正后，CLI 与模型侧写进同一 project 存储。
        devices.memory(self.workspace, "promote", "project", id=written["id"])
        self.assertEqual({row["text"] for row in self.rows()},
                         {"CLI 写的约定。", "模型工具写的经验。"})
        stats = devices.memory(self.workspace, "stats")
        self.assertEqual(stats["scopes"]["project"]["entries"], 2)


if __name__ == "__main__":
    unittest.main()

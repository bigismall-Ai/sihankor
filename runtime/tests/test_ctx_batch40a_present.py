"""批 40-A（MOD-06）：present（交付物声明）与 task_done（收尾闸）。

覆盖（对应批令的 8 条，另加门判据一条）：
  一 present 正常（created／modified 各一）→ 账本落 evidence.presented，sha 正确；
  二 多报一个没改的文件 → 拒；
  三 少报一个实际改动的文件 → 拒；
  四 路径越界（../x）→ 拒；
  五 task_done 无 present → 拒，且 final.rejected 带 missing；
  六 present 之后又改文件 → task_done 拒（新鲜度）；
  七 validation 指向不存在的 out_hash → 拒；
  八 全满足 → 落 task.done；经引擎跑完整计划 → 会话 completed；
  九 当前步骤挂了 gate 且门未 pass → 拒（拿 gate.evaluated 核对）。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime.canon import sha16  # noqa: E402
from sihruntime.devices import DeviceError, present, task_done  # noqa: E402
from sihruntime.engine import Engine, fold  # noqa: E402
from sihruntime.ledger import Ledger  # noqa: E402
from sihruntime.providers import PROVIDERS  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

BASE = "old content\n"


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr)
    return proc.stdout.strip()


def _repo(tmp: Path) -> Path:
    repo = tmp / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "fixture")
    _git(repo, "config", "user.email", "fixture@localhost")
    (repo / ".gitignore").write_text("__pycache__/\n.pytest_cache/\n", encoding="utf-8")
    (repo / "base.txt").write_text(BASE, encoding="utf-8")
    (repo / "out.txt").write_text(BASE, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "初始版本")
    return repo


def _ledger(tmp: Path, repo: Path) -> Ledger:
    ledger = Ledger(tmp / "ledger.ndjson")
    ledger.append("session.opened", {
        "task": "交付夹具", "plan": "recreate_loop", "source": str(repo),
        "base_commit": _git(repo, "rev-parse", "HEAD"),
        "branch": "sih/test", "arm": "D", "ctx_schema": "none",
    })
    return ledger


def _last(ledger: Ledger, event_type: str) -> dict:
    rows = [ev for ev in ledger.events if ev["type"] == event_type]
    return rows[-1]["payload"] if rows else {}


def _bytes_sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


class PresentMechanics(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.repo = _repo(self.tmp)
        self.ledger = _ledger(self.tmp, self.repo)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_present_created_and_modified(self):
        (self.repo / "new.txt").write_text("brand new\n", encoding="utf-8")
        (self.repo / "base.txt").write_text("changed\n", encoding="utf-8")
        result = present(self.repo, [{"path": "new.txt"}, {"path": "base.txt"}],
                         note="v1", ledger=self.ledger)
        self.assertEqual(result["presented"], 2)
        rows = {row["path"]: row for row in result["files"]}
        self.assertEqual(rows["new.txt"]["kind"], "created")
        self.assertEqual(rows["new.txt"]["sha"], _bytes_sha("brand new\n"))
        self.assertEqual(rows["base.txt"]["kind"], "modified")
        self.assertEqual(rows["base.txt"]["sha"], _bytes_sha("changed\n"))
        event = _last(self.ledger, "evidence.presented")
        self.assertEqual(event["proof"], "git-verified")
        self.assertEqual(event["note"], "v1")
        self.assertEqual(event["files"], result["files"])

    def test_present_over_reports_unchanged_file(self):
        (self.repo / "new.txt").write_text("brand new\n", encoding="utf-8")
        with self.assertRaises(DeviceError) as ctx:
            present(self.repo, [{"path": "new.txt"}, {"path": "base.txt"}],
                    ledger=self.ledger)
        self.assertIn("base.txt", str(ctx.exception))
        self.assertFalse(any(ev["type"] == "evidence.presented"
                             for ev in self.ledger.events))

    def test_present_under_reports_actual_change(self):
        (self.repo / "new.txt").write_text("brand new\n", encoding="utf-8")
        (self.repo / "base.txt").write_text("changed\n", encoding="utf-8")
        with self.assertRaises(DeviceError) as ctx:
            present(self.repo, [{"path": "base.txt"}], ledger=self.ledger)
        self.assertIn("new.txt", str(ctx.exception))
        self.assertIn("少报", str(ctx.exception))

    def test_present_rejects_path_escape(self):
        (self.tmp / "outside.txt").write_text("x\n", encoding="utf-8")
        with self.assertRaises(DeviceError) as ctx:
            present(self.repo, [{"path": "../outside.txt"}], ledger=self.ledger)
        self.assertIn("越界", str(ctx.exception))


class TaskDoneMechanics(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.repo = _repo(self.tmp)
        self.ledger = _ledger(self.tmp, self.repo)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_task_done_without_present_rejected(self):
        with self.assertRaises(DeviceError):
            task_done(self.repo, "做完了", ledger=self.ledger,
                      actor="builder", step="build")
        rejected = _last(self.ledger, "final.rejected")
        self.assertEqual(rejected["rule"], "MOD-06")
        self.assertIn("present:missing", rejected["missing"])
        self.assertTrue(rejected["notice"])

    def test_task_done_rejects_stale_deliverable(self):
        (self.repo / "new.txt").write_text("v1\n", encoding="utf-8")
        present(self.repo, [{"path": "new.txt"}], ledger=self.ledger)
        (self.repo / "new.txt").write_text("v2\n", encoding="utf-8")
        with self.assertRaises(DeviceError):
            task_done(self.repo, "做完了", ledger=self.ledger,
                      actor="builder", step="build")
        rejected = _last(self.ledger, "final.rejected")
        self.assertIn("deliverable:new.txt:stale", rejected["missing"])

    def test_task_done_rejects_unknown_validation_hash(self):
        (self.repo / "new.txt").write_text("v1\n", encoding="utf-8")
        present(self.repo, [{"path": "new.txt"}], ledger=self.ledger)
        with self.assertRaises(DeviceError):
            task_done(self.repo, "做完了", validation=["deadbeefdeadbeef"],
                      ledger=self.ledger, actor="builder", step="build")
        rejected = _last(self.ledger, "final.rejected")
        self.assertIn("validation:deadbeefdeadbeef:not-found", rejected["missing"])

    def test_task_done_rejects_unpassed_gate(self):
        (self.repo / "new.txt").write_text("v1\n", encoding="utf-8")
        present(self.repo, [{"path": "new.txt"}], ledger=self.ledger)
        self.ledger.append("gate.evaluated", {
            "gate": "command", "verdict": "fail", "evidence": []})
        with self.assertRaises(DeviceError):
            task_done(self.repo, "做完了", ledger=self.ledger,
                      actor="builder", step="verify", step_gate="command")
        rejected = _last(self.ledger, "final.rejected")
        self.assertIn("gate:command:not-pass", rejected["missing"])

    def test_task_done_accepts_fresh_present_and_passed_gate(self):
        (self.repo / "new.txt").write_text("v1\n", encoding="utf-8")
        present(self.repo, [{"path": "new.txt"}], ledger=self.ledger)
        self.ledger.append("gate.evaluated", {
            "gate": "command", "verdict": "pass", "evidence": ["ev:x"]})
        result = task_done(self.repo, "做完了", ledger=self.ledger,
                           actor="builder", step="verify", step_gate="command")
        self.assertTrue(result["accepted"])
        self.assertTrue(result["done"])
        self.assertEqual(result["gate"], "command")
        event = _last(self.ledger, "task.done")
        self.assertEqual(event["files"][0]["path"], "new.txt")
        self.assertEqual(event["proof"], "mechanical")


class _BuilderProvider:
    """真跑一遍：apply_patch 改 out.txt → present 声明 → task_done 收尾。"""

    name = "b40a-builder"

    def complete(self, request: dict) -> dict:
        history = request.get("history") or []
        tools = [h.get("tool") for h in history]
        if "apply_patch" not in tools:
            return {"action": "tool", "tool": "apply_patch",
                    "args": {"path": "out.txt",
                             "expected_old_sha": sha16(BASE),
                             "new_content": "new content\n"},
                    "unc": 0.0}
        if "present" not in tools:
            return {"action": "tool", "tool": "present",
                    "args": {"files": [{"path": "out.txt"}], "note": "交付 out.txt"},
                    "unc": 0.0}
        if "task_done" not in tools:
            return {"action": "tool", "tool": "task_done",
                    "args": {"summary": "out.txt 已重建"}, "unc": 0.0}
        return {"action": "final", "text": "已完成", "unc": 0.0}


AGENTS = """\
[agent.builder]
charter = "构建工：改文件、present、task_done。"
provider = "b40a-builder"
model = "demo"
tools = ["apply_patch", "present", "task_done"]
budget = { calls = 10, tokens = 10000, context_tokens = 4000 }
max_turns = 5

# create() 用 writer 工牌记端口三元组；本夹具不跑它，只补一张合法工牌。
[agent.writer]
charter = "占位写手。"
provider = "b40a-builder"
model = "demo"
tools = ["read_file"]
budget = { calls = 2, tokens = 1000, context_tokens = 1000 }
max_turns = 1
"""

PLAN = """\
[plan.recreate_loop]
description = "批 40-A 夹具：构建工交付并收尾"
profile = "long_horizon_bugfix"

[[plan.recreate_loop.step]]
id = "build"
agent = "builder"
needs = []
"""


class EngineCompletion(unittest.TestCase):
    def test_full_delivery_marks_session_completed(self):
        PROVIDERS.setdefault("b40a-builder", _BuilderProvider)
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            repo = _repo(tmp)
            agents = tmp / "agents.toml"
            agents.write_text(AGENTS, encoding="utf-8")
            plan = tmp / "plan.toml"
            plan.write_text(PLAN, encoding="utf-8")
            for key in ("SIH_TASK", "SIH_PLAN", "SIH_TEST_SELECTOR"):
                os.environ.pop(key, None)
            eng = Engine(tmp / "run", agents_path=agents, plans_path=plan,
                         demo_src=repo)
            sid = eng.create("重建 out.txt", plan_id="recreate_loop",
                             source=repo, ctx=False)
            st = fold(eng.session(sid))
            self.assertEqual(st["done"], "completed")
            types = [ev["type"] for ev in eng.session(sid).ledger.events]
            self.assertIn("evidence.presented", types)
            self.assertIn("task.done", types)
            self.assertIn("task.completed", types)
            done = _last(eng.session(sid).ledger, "task.done")
            self.assertEqual(done["files"][0]["path"], "out.txt")
            self.assertEqual(done["files"][0]["kind"], "modified")


if __name__ == "__main__":
    unittest.main()

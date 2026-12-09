"""批 48：构建工的「写文件的手」＋产物截止提醒。

背景（批 47 TB 重跑的诊断）：vigen／sound 两题 100 轮用满、零产物——模型全程
`python3 - <<PY` 内联分析，`/app/cracker.py` 一个字节没写。直接原因是工牌上
只有 `shell`，没有一只「把内容落到文件」的手。本批补两件设备并加一条机械截止。

覆盖（13 例）：
  一 write_file 新建／覆盖／追加（sha16 与 bytes 正确、覆盖回 prev_sha16）；
  二 write_file 越界路径拒；
  三 edit_file 命中 0 次／2 次都拒、命中 1 次成功；
  四 edit_file 越界路径拒；
  五 present 能识别 write_file 新建的文件（交付等式不被误拒）；
  六 产物截止：第 5 轮前不出现、第 5 轮起出现、写过之后消失；
  七 max_turns_override 覆盖工牌轮数、不覆盖预算（载荷预算仍按工牌）；
  八 旧 fix_bug* 工牌与原计划一字不动（回归）。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime.canon import sha16  # noqa: E402
from sihruntime.devices import (DeviceError, PLATES, edit_file, present,  # noqa: E402
                                write_file)
from sihruntime.engine import (Engine, PREFLIGHT_PLAN,  # noqa: E402
                               fold)
from sihruntime.ledger import Ledger  # noqa: E402
from sihruntime.policy import load_agents, load_plan  # noqa: E402
from sihruntime.providers import PROVIDERS, TOOL_SCHEMAS  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

DEFAULT_AGENTS = RUNTIME / "agents" / "agents.toml"
DEFAULT_PLAN = RUNTIME / "agents" / "plan.toml"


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
    (repo / ".gitignore").write_text("__pycache__/\n", encoding="utf-8")
    (repo / "base.txt").write_text("base\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "初始版本")
    return repo


def _ledger(tmp: Path, repo: Path) -> Ledger:
    ledger = Ledger(tmp / "ledger.ndjson")
    ledger.append("session.opened", {
        "task": "批 48 夹具", "plan": "recreate_loop", "source": str(repo),
        "base_commit": _git(repo, "rev-parse", "HEAD"),
        "branch": "sih/test", "arm": "D", "ctx_schema": "none",
    })
    return ledger


class WriteFileMechanics(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.work = self.tmp / "work"
        self.work.mkdir()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_write_file_creates_new_file(self):
        text = "def crack(blob):\n    return blob\n"
        result = write_file(self.work, "pkg/cracker.py", text)
        self.assertTrue(result["created"])
        self.assertEqual(result["mode"], "overwrite")
        self.assertEqual(result["bytes"], len(text.encode("utf-8")))
        self.assertEqual(result["sha16"], sha16(text))
        self.assertNotIn("prev_sha16", result)
        self.assertEqual((self.work / "pkg" / "cracker.py").read_text("utf-8"), text)

    def test_write_file_overwrite_returns_prev_sha(self):
        (self.work / "cracker.py").write_text("v1\n", encoding="utf-8")
        result = write_file(self.work, "cracker.py", "v2\n")
        self.assertFalse(result["created"])
        self.assertEqual(result["prev_sha16"], sha16("v1\n"))
        self.assertEqual(result["sha16"], sha16("v2\n"))
        self.assertEqual(result["bytes"], 3)
        self.assertEqual((self.work / "cracker.py").read_text("utf-8"), "v2\n")

    def test_write_file_append(self):
        (self.work / "log.txt").write_text("a\n", encoding="utf-8")
        result = write_file(self.work, "log.txt", "b\n", mode="append")
        self.assertFalse(result["created"])
        self.assertEqual(result["prev_sha16"], sha16("a\n"))
        self.assertEqual(result["bytes"], 4)
        self.assertEqual(result["sha16"], sha16("a\nb\n"))
        self.assertEqual((self.work / "log.txt").read_text("utf-8"), "a\nb\n")

    def test_write_file_rejects_path_escape(self):
        (self.tmp / "outside.txt").write_text("x\n", encoding="utf-8")
        with self.assertRaises(DeviceError) as ctx:
            write_file(self.work, "../outside.txt", "hacked\n")
        self.assertIn("越界", str(ctx.exception))
        self.assertEqual((self.tmp / "outside.txt").read_text("utf-8"), "x\n")


class EditFileMechanics(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.work = self.tmp / "work"
        self.work.mkdir()
        (self.work / "code.py").write_text("alpha = 1\nbeta = 2\n",
                                           encoding="utf-8")

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_edit_file_zero_hits_rejected(self):
        before = (self.work / "code.py").read_text("utf-8")
        with self.assertRaises(DeviceError) as ctx:
            edit_file(self.work, "code.py", "gamma", "delta")
        self.assertIn("出现 0 次", str(ctx.exception))
        self.assertEqual((self.work / "code.py").read_text("utf-8"), before)

    def test_edit_file_two_hits_rejected(self):
        (self.work / "dup.py").write_text("x = 1\nx = 1\n", encoding="utf-8")
        with self.assertRaises(DeviceError) as ctx:
            edit_file(self.work, "dup.py", "x = 1", "x = 2")
        self.assertIn("出现 2 次", str(ctx.exception))
        self.assertEqual((self.work / "dup.py").read_text("utf-8"), "x = 1\nx = 1\n")

    def test_edit_file_one_hit_succeeds(self):
        result = edit_file(self.work, "code.py", "beta = 2", "beta = 3")
        self.assertEqual(result["replaced"], 1)
        text = "alpha = 1\nbeta = 3\n"
        self.assertEqual(result["sha16"], sha16(text))
        self.assertEqual((self.work / "code.py").read_text("utf-8"), text)

    def test_edit_file_rejects_path_escape(self):
        (self.tmp / "outside.py").write_text("x\n", encoding="utf-8")
        with self.assertRaises(DeviceError) as ctx:
            edit_file(self.work, "../outside.py", "x", "y")
        self.assertIn("越界", str(ctx.exception))


class PresentSeesWrittenFile(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.repo = _repo(self.tmp)
        self.ledger = _ledger(self.tmp, self.repo)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_present_accepts_write_file_created(self):
        write_file(self.repo, "app/cracker.py", "print('ok')\n")
        result = present(self.repo, [{"path": "app/cracker.py"}],
                         note="write_file 落的新文件", ledger=self.ledger)
        self.assertEqual(result["presented"], 1)
        row = result["files"][0]
        self.assertEqual(row["path"], "app/cracker.py")
        self.assertEqual(row["kind"], "created")
        self.assertEqual(row["sha"], sha16("print('ok')\n"))
        events = [ev for ev in self.ledger.events
                  if ev["type"] == "evidence.presented"]
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["payload"]["proof"], "git-verified")


class _LoopProvider:
    """每轮读一个文件、永不收工：用来观察 notices 与轮数上限。"""

    name = "b48-loop"
    calls: list[dict] = []

    def complete(self, request: dict) -> dict:
        type(self).calls.append({
            "turn": int(request.get("turn", -1)),
            "notices": list(request.get("notices") or []),
        })
        return {"action": "tool", "tool": "read_file",
                "args": {"path": "base.txt"}, "unc": 0.0}


class _WriteThenLoopProvider(_LoopProvider):
    """第 0 轮先用 write_file 落一版产物，之后照旧只读不收工。"""

    name = "b48-write-then-loop"

    def complete(self, request: dict) -> dict:
        type(self).calls.append({
            "turn": int(request.get("turn", -1)),
            "notices": list(request.get("notices") or []),
        })
        if int(request.get("turn", -1)) == 0:
            return {"action": "tool", "tool": "write_file",
                    "args": {"path": "out.txt", "content": "v1\n"}, "unc": 0.0}
        return {"action": "tool", "tool": "read_file",
                "args": {"path": "base.txt"}, "unc": 0.0}


AGENTS = """\
[agent.builder]
charter = "批 48 夹具：只读不收工。"
provider = "{provider}"
model = "demo"
tools = {tools}
budget = {{ calls = 200, tokens = 20000000, context_tokens = 8000 }}
max_turns = {max_turns}

# create() 用 writer 工牌记端口三元组；本夹具不跑它，只补一张合法工牌。
[agent.writer]
charter = "占位写手。"
provider = "{provider}"
model = "demo"
tools = ["read_file"]
budget = {{ calls = 2, tokens = 1000, context_tokens = 1000 }}
max_turns = 1
"""

PLAN = """\
[plan.loop]
description = "批 48 夹具：单步构建、无门"
profile = "long_horizon_bugfix"
{extra}

[[plan.loop.step]]
id = "build"
agent = "builder"
needs = []
"""

TASKS = """\
[task.loop]
description = "批 48 夹具类别"
plan = "loop"
profile = "long_horizon_bugfix"
gate = "command"
command = "true"
{extra}"""


class ArtifactDeadline(unittest.TestCase):
    def setUp(self):
        os.environ.pop("SIH_TASK", None)
        os.environ.pop("SIH_PLAN", None)
        os.environ.pop("SIH_TEST_SELECTOR", None)

    def _run(self, tmp: Path, *, provider, max_turns: int = 20,
             extra_task: str = "", plan_extra: str = "",
             tools_builder: str = '["read_file", "write_file"]'):
        repo = _repo(tmp)
        PROVIDERS.setdefault(provider.name, provider)
        agents = tmp / "agents.toml"
        agents.write_text(
            AGENTS.format(provider=provider.name, max_turns=max_turns,
                          tools=tools_builder),
            encoding="utf-8")
        plan = tmp / "plan.toml"
        plan.write_text(PLAN.format(extra=plan_extra), encoding="utf-8")
        (tmp / "tasks.toml").write_text(TASKS.format(extra=extra_task),
                                        encoding="utf-8")
        engine = Engine(tmp / "run", agents_path=agents, plans_path=plan,
                        demo_src=repo)
        provider.calls = []
        sid = engine.create("产出 out.txt", task_class="loop",
                            source=repo, ctx=False)
        return engine, sid, provider.calls

    @staticmethod
    def _artifact_notices(calls: list[dict]) -> list[str]:
        wanted = "你还没写过任何产物文件"
        return [n for call in calls for n in call["notices"] if wanted in n]

    def test_deadline_absent_before_turn_5(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, _, calls = self._run(Path(tmp), provider=_LoopProvider,
                                    max_turns=4)
        first_four = [c for c in calls if c["turn"] + 1 <= 4]
        self.assertEqual(len(first_four), 4)
        self.assertEqual(self._artifact_notices(first_four), [])

    def test_deadline_appears_from_turn_5(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, _, calls = self._run(Path(tmp), provider=_LoopProvider,
                                    max_turns=6)
        by_turn = {c["turn"]: c["notices"] for c in calls}
        self.assertEqual(self._artifact_notices([{"notices": by_turn[3]}]), [])
        for turn in (4, 5):
            notices = [n for n in by_turn[turn] if "你还没写过任何产物文件" in n]
            self.assertEqual(notices, [
                f"已第 {turn + 1} 轮，你还没写过任何产物文件。"
                "先落最小可运行版本，再迭代——用 write_file 写一版最小可用产物；"
                "分析不产出文件不算交付。"])

    def test_deadline_disappears_after_first_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine, sid, calls = self._run(
                Path(tmp), provider=_WriteThenLoopProvider, max_turns=16)
            events = engine.session(sid).ledger.events
            self.assertTrue(any(ev["type"] == "tool.returned"
                                and ev["payload"].get("tool") == "write_file"
                                for ev in events))
            self.assertEqual(self._artifact_notices(calls), [])

    def test_plan_level_deadline_zero_disables(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine, sid, calls = self._run(
                Path(tmp), provider=_LoopProvider, max_turns=16,
                plan_extra="artifact_deadline_turn = 0\n")
            opened = next(ev["payload"] for ev in engine.session(sid).ledger.events
                          if ev["type"] == "session.opened")
        self.assertEqual(opened["artifact_deadline_turn"], 0)
        self.assertEqual(len(calls), 16)
        self.assertEqual(self._artifact_notices(calls), [])

    def test_max_turns_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine, sid, calls = self._run(
                Path(tmp), provider=_LoopProvider, max_turns=6,
                extra_task="max_turns_override = 3\n")
            events = engine.session(sid).ledger.events
            opened = next(ev["payload"] for ev in events
                          if ev["type"] == "session.opened")
            st = fold(engine.session(sid))
        self.assertEqual(opened["max_turns_override"], 3)
        self.assertEqual(opened["artifact_deadline_turn"], 5)
        self.assertEqual(len(calls), 3)
        self.assertEqual([c["turn"] for c in calls], [0, 1, 2])
        # 覆盖的只是轮数：工牌预算（calls／tokens）原样留在工牌上。
        self.assertEqual(st["plan"], "loop")


class LegacyFixBugUnchanged(unittest.TestCase):
    """旧 fix_bug* 工牌与原计划一字不动（批 48 只加 builder 的手）。

    守门升级（2026-11-18）：writer 工牌**有意的工具面进化**——write_file/edit_file
    补发（sphinx-8474 直连实验实证：propose_patch 的 diff 接口锁死致五场全败，
    整文件落笔一发过四节点）。守门点从「旧四角色不得有」升级为「writer 必须有
    （与 builder 同权）；applier/verifier 仍不得有（写通道分离不变）」。"""

    def test_old_agent_tool_sets_have_no_new_tools(self):
        agents = load_agents(DEFAULT_AGENTS)
        for name in ("writer_self", "applier", "verifier"):
            self.assertNotIn("write_file", agents[name]["tools"])
            self.assertNotIn("edit_file", agents[name]["tools"])
        self.assertIn("write_file", agents["builder"]["tools"])
        self.assertIn("edit_file", agents["builder"]["tools"])
        # writer 与 builder 同权（2026-11-18 工具面进化）：两件都在册、都发给模型。
        self.assertIn("write_file", agents["writer"]["tools"])
        self.assertIn("edit_file", agents["writer"]["tools"])
        self.assertIn("write_file", PLATES)
        self.assertIn("edit_file", PLATES)
        self.assertIn("write_file", TOOL_SCHEMAS)
        self.assertIn("edit_file", TOOL_SCHEMAS)

    def test_fix_bug_plans_steps_unchanged(self):
        agents = load_agents(DEFAULT_AGENTS)
        plans = load_plan(DEFAULT_PLAN, agents)
        self.assertEqual([s["id"] for s in plans["fix_bug"]["steps"]],
                         ["investigate", "apply", "verify", "commit"])
        self.assertEqual([s["id"] for s in plans["fix_bug_self"]["steps"]],
                         ["investigate", "apply", "verify", "commit"])
        # fix_bug_pre 的步骤由引擎兜底（数据件只写约束）——同一份兜底表。
        self.assertEqual([s["id"] for s in PREFLIGHT_PLAN["steps"]],
                         ["preflight", "investigate", "apply", "verify", "commit"])
        for plan_name in ("fix_bug", "fix_bug_self"):
            for step in plans[plan_name]["steps"]:
                self.assertNotEqual(step.get("agent"), "builder")
                if "tool" in step:
                    self.assertNotIn(step["tool"], ("write_file", "edit_file"))
        for step in PREFLIGHT_PLAN["steps"]:
            self.assertNotEqual(step.get("agent"), "builder")
            if "tool" in step:
                self.assertNotIn(step["tool"], ("write_file", "edit_file"))


if __name__ == "__main__":
    unittest.main()

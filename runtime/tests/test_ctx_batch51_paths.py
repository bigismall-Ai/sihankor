"""批 51：工作区绝对路径放行＋产物清单判据（required_artifacts）。

背景（批 50 TB 第三次复跑）：
  * sound 两次写 `/app/...` 被批 48 的越界判据拒掉，白丢两轮；
  * vigen 缺 `requirements.txt`、sound 缺 `ordering.txt`——`task_done` 不知道
    题面点名了哪些附属件，模型交主文件就收工；
  * 适配器 3600 秒墙钟截断 sound（本题给 4 小时）。

覆盖（12 例）：
  一 工作区内绝对路径（write_file／edit_file／read_file）放行；
  二 工作区外绝对路径拒，错误写清解析后落点；
  三 指向工作区外的符号链接拒；
  四 required_artifacts 缺件 → task_done 拒，missing 点名；
  五 件太小（min_bytes 不满足）→ 拒，missing 点名；
  六 清单齐全 → task_done 通过；
  七 清单字段闭集／path 非空非绝对不越界／min_bytes ≥0；
  八 session.opened 只记清单路径与门槛；
  九 第 5 轮起按现状列缺件，补齐后不再列（已有件不列）；
  十 旧 fix_bug* 工牌与计划不变（回归）。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime.canon import sha16  # noqa: E402
from sihruntime.devices import (DeviceError, edit_file, read_file,  # noqa: E402
                                task_done, write_file)
from sihruntime.engine import Engine, PREFLIGHT_PLAN, fold  # noqa: E402
from sihruntime.ledger import Ledger  # noqa: E402
from sihruntime.policy import (PolicyError, load_agents, load_plan,  # noqa: E402
                               load_tasks)
from sihruntime.providers import PROVIDERS  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")


def _ledger(tmp: Path, required: list[dict] | None = None) -> Ledger:
    ledger = Ledger(tmp / "ledger.ndjson")
    payload = {
        "task": "批 51 夹具", "plan": "recreate_loop", "source": str(tmp / "work"),
        "base_commit": None, "branch": None, "arm": "D", "ctx_schema": "none",
    }
    if required is not None:
        payload["required_artifacts"] = required
    ledger.append("session.opened", payload)
    return ledger


def _present(ledger: Ledger, work: Path, files: list[str]) -> None:
    rows = []
    for rel in files:
        text = (work / rel).read_text(encoding="utf-8")
        rows.append({"path": rel, "kind": "created", "sha": sha16(text)})
    ledger.append("evidence.presented",
                  {"files": rows, "note": "夹具", "proof": "git-verified"})


class _TmpCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.work = self.tmp / "work"
        self.work.mkdir()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)


class AbsolutePathsInsideWorkspace(_TmpCase):
    def test_write_file_absolute_inside_workspace(self):
        target = self.work / "pkg" / "x.py"
        result = write_file(self.work, str(target), "print('ok')\n")
        self.assertEqual(result["path"], "pkg/x.py")
        self.assertTrue(target.is_file())
        self.assertEqual(target.read_text("utf-8"), "print('ok')\n")

    def test_edit_and_read_absolute_inside_workspace(self):
        target = self.work / "code.py"
        target.write_text("alpha = 1\n", encoding="utf-8")
        result = edit_file(self.work, str(target), "alpha = 1", "alpha = 2")
        self.assertEqual(result["replaced"], 1)
        self.assertEqual(read_file(self.work, str(target))["text"], "alpha = 2\n")

    def test_absolute_outside_workspace_rejected(self):
        with self.assertRaises(DeviceError) as ctx:
            write_file(self.work, "/etc/sih-batch51-must-not-exist", "x\n")
        text = str(ctx.exception)
        self.assertIn("越界", text)
        self.assertIn("/etc/sih-batch51-must-not-exist", text)
        self.assertIn(str(self.work.resolve()), text)

    def test_symlink_to_outside_rejected(self):
        outside = self.tmp / "outside"
        outside.mkdir()
        (self.work / "link").symlink_to(outside, target_is_directory=True)
        with self.assertRaises(DeviceError) as ctx:
            write_file(self.work, "link/x.py", "x\n")
        self.assertIn("越界", str(ctx.exception))
        self.assertFalse((outside / "x.py").exists())

    def test_symlink_inside_workspace_allowed(self):
        real = self.work / "real.py"
        real.write_text("v1\n", encoding="utf-8")
        (self.work / "alias.py").symlink_to(real)
        result = write_file(self.work, "alias.py", "v2\n")
        self.assertEqual(result["path"], "real.py")
        self.assertEqual(real.read_text("utf-8"), "v2\n")


class RequiredArtifactsTaskDone(_TmpCase):
    REQUIRED = [{"path": "cracker.py", "min_bytes": 1},
                {"path": "requirements.txt", "min_bytes": 1}]

    def _rejected(self, ledger: Ledger):
        with self.assertRaises(DeviceError):
            task_done(self.work, "交付完成", ledger=ledger,
                      actor="builder", step="build")
        return [ev["payload"] for ev in ledger.events
                if ev["type"] == "final.rejected"][-1]

    def test_missing_artifact_rejected_and_named(self):
        (self.work / "cracker.py").write_text("print(1)\n", encoding="utf-8")
        ledger = _ledger(self.tmp, self.REQUIRED)
        _present(ledger, self.work, ["cracker.py"])
        rejected = self._rejected(ledger)
        self.assertIn("artifact:requirements.txt:missing", rejected["missing"])
        self.assertTrue(any("requirements.txt" in r and "缺产物文件" in r
                            for r in rejected["reasons"]))

    def test_too_small_artifact_rejected_and_named(self):
        (self.work / "cracker.py").write_text("print(1)\n", encoding="utf-8")
        (self.work / "requirements.txt").write_text("", encoding="utf-8")
        ledger = _ledger(self.tmp, self.REQUIRED)
        _present(ledger, self.work, ["cracker.py", "requirements.txt"])
        rejected = self._rejected(ledger)
        self.assertIn("artifact:requirements.txt:too_small", rejected["missing"])
        self.assertTrue(any("requirements.txt" in r and "太小" in r
                            for r in rejected["reasons"]))

    def test_all_artifacts_present_passes(self):
        (self.work / "cracker.py").write_text("print(1)\n", encoding="utf-8")
        (self.work / "requirements.txt").write_text("pycryptodome\n",
                                                    encoding="utf-8")
        ledger = _ledger(self.tmp, self.REQUIRED)
        _present(ledger, self.work, ["cracker.py", "requirements.txt"])
        result = task_done(self.work, "交付完成", ledger=ledger,
                           actor="builder", step="build")
        self.assertTrue(result["accepted"])
        self.assertIn("task.done", [ev["type"] for ev in ledger.events])


class RequiredArtifactsPolicy(_TmpCase):
    def _load(self, field: str):
        tasks = self.tmp / "tasks.toml"
        tasks.write_text(
            "[task.loop]\n"
            'description = "批 51 夹具"\n'
            'plan = "loop"\n'
            'profile = "long_horizon_bugfix"\n'
            'gate = "command"\n'
            'command = "true"\n'
            f"{field}\n", encoding="utf-8")
        return load_tasks(tasks, {"loop": {}},
                          {"long_horizon_bugfix": {}}, {"command"})

    def test_bad_shapes_fail_closed(self):
        bad = [
            'required_artifacts = [{ path = "/app/x.py", min_bytes = 1 }]',
            'required_artifacts = [{ path = "../x.py", min_bytes = 1 }]',
            'required_artifacts = [{ path = "x.py", min_bytes = -1 }]',
            'required_artifacts = [{ path = "x.py", sha = "abc" }]',
            'required_artifacts = [{ path = "", min_bytes = 1 }]',
        ]
        for field in bad:
            with self.subTest(field=field):
                with self.assertRaises(PolicyError):
                    self._load(field)

    def test_good_shape_normalized(self):
        loaded = self._load(
            'required_artifacts = ['
            '{ path = "./pkg/../cracker.py", min_bytes = 1 }, '
            '{ path = "requirements.txt" }]')
        self.assertEqual(loaded["loop"]["required_artifacts"],
                         [{"path": "cracker.py", "min_bytes": 1},
                          {"path": "requirements.txt", "min_bytes": 0}])


class _LoopProvider:
    """每轮读文件、永不收工；在指定轮写指定文件，用来观察 notices 现算。"""

    name = "b51-loop"
    calls: list[dict] = []
    writes: dict[int, tuple[str, str]] = {}

    def complete(self, request: dict) -> dict:
        turn = int(request.get("turn", -1))
        type(self).calls.append({"turn": turn,
                                 "notices": list(request.get("notices") or [])})
        if turn in type(self).writes:
            path, content = type(self).writes[turn]
            return {"action": "tool", "tool": "write_file",
                    "args": {"path": path, "content": content}, "unc": 0.0}
        return {"action": "tool", "tool": "read_file",
                "args": {"path": "base.txt"}, "unc": 0.0}


AGENTS = """\
[agent.builder]
charter = "批 51 夹具：按轮写文件／只读循环。"
provider = "{provider}"
model = "demo"
tools = ["read_file", "write_file"]
budget = {{ calls = 200, tokens = 20000000, context_tokens = 8000 }}
max_turns = {max_turns}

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
description = "批 51 夹具：单步构建、无门"
profile = "long_horizon_bugfix"

[[plan.loop.step]]
id = "build"
agent = "builder"
needs = []
"""

TASKS = """\
[task.loop]
description = "批 51 夹具类别"
plan = "loop"
profile = "long_horizon_bugfix"
gate = "command"
command = "true"
artifact_deadline_turn = 5
{extra}"""


class ArtifactNotices(_TmpCase):
    def setUp(self):
        super().setUp()
        for key in ("SIH_TASK", "SIH_PLAN", "SIH_TEST_SELECTOR"):
            os.environ.pop(key, None)
        (self.work / "base.txt").write_text("base\n", encoding="utf-8")

    def _run(self, *, writes: dict[int, tuple[str, str]], max_turns: int = 17,
             extra: str = ""):
        provider = type("B51Loop", (_LoopProvider,), {
            "name": f"b51-{len(writes)}-{max_turns}",
            "calls": [], "writes": writes,
        })
        PROVIDERS.setdefault(provider.name, provider)
        agents = self.tmp / "agents.toml"
        agents.write_text(AGENTS.format(provider=provider.name,
                                        max_turns=max_turns), encoding="utf-8")
        plan = self.tmp / "plan.toml"
        plan.write_text(PLAN, encoding="utf-8")
        (self.tmp / "tasks.toml").write_text(TASKS.format(extra=extra),
                                             encoding="utf-8")
        engine = Engine(self.tmp / "run", agents_path=agents, plans_path=plan,
                        demo_src=self.work)
        sid = engine.create("按清单交付", task_class="loop",
                            source=self.work, ctx=False)
        return engine, sid, provider.calls

    REQUIRED = ('required_artifacts = ['
                '{ path = "out.txt", min_bytes = 1 }, '
                '{ path = "requirements.txt", min_bytes = 1 }]\n')

    @staticmethod
    def _artifact_lines(calls: list[dict]) -> dict[int, list[str]]:
        return {c["turn"]: [n for n in c["notices"] if "产物清单还缺" in n]
                for c in calls}

    def test_opened_records_paths_and_thresholds_only(self):
        engine, sid, _ = self._run(writes={0: ("out.txt", "v1\n")},
                                   max_turns=1, extra=self.REQUIRED)
        opened = next(ev["payload"] for ev in engine.session(sid).ledger.events
                      if ev["type"] == "session.opened")
        self.assertEqual(opened["required_artifacts"],
                         [{"path": "out.txt", "min_bytes": 1},
                          {"path": "requirements.txt", "min_bytes": 1}])
        self.assertEqual(fold(engine.session(sid))["required_artifacts"],
                         opened["required_artifacts"])

    def test_notice_lists_only_missing_from_turn_5(self):
        _, _, calls = self._run(writes={0: ("out.txt", "v1\n")},
                                extra=self.REQUIRED)
        by_turn = self._artifact_lines(calls)
        for turn in range(0, 4):
            self.assertEqual(by_turn.get(turn, []), [])
        for turn in (4, 5, 6):
            lines = by_turn[turn]
            self.assertEqual(len(lines), 1)
            self.assertIn(f"已第 {turn + 1} 轮", lines[0])
            self.assertIn("requirements.txt", lines[0])
            self.assertNotIn("out.txt", lines[0])

    def test_notice_disappears_after_required_file_written(self):
        _, _, calls = self._run(
            writes={0: ("out.txt", "v1\n"), 5: ("requirements.txt", "pyx\n")},
            extra=self.REQUIRED)
        by_turn = self._artifact_lines(calls)
        self.assertEqual(len(by_turn[4]), 1)   # 第 5 轮起：缺 requirements
        self.assertEqual(len(by_turn[5]), 1)   # 本轮调用前还没写
        self.assertEqual(by_turn[6], [])        # 写完即不再列


class LegacyFixBugUnchanged(unittest.TestCase):
    def test_fix_bug_tools_and_steps_unchanged(self):
        """守门升级（2026-11-18）：writer 工牌**有意的工具面进化**——write_file
        补发（sphinx-8474 直连实验实证：propose_patch 的 diff 接口锁死致五场
        全败，整文件落笔一发过四节点）。守门点从「不得有」升级为「writer 必须有；
        applier/verifier/writer_self 仍不得有（写通道分离不变）」。"""
        agents = load_agents(RUNTIME / "agents" / "agents.toml")
        plans = load_plan(RUNTIME / "agents" / "plan.toml", agents)
        self.assertIn("write_file", agents["writer"]["tools"])
        self.assertIn("edit_file", agents["writer"]["tools"])
        for name in ("writer_self", "applier", "verifier"):
            self.assertNotIn("write_file", agents[name]["tools"])
        self.assertEqual([s["id"] for s in plans["fix_bug"]["steps"]],
                         ["investigate", "apply", "verify", "commit"])
        for step in PREFLIGHT_PLAN["steps"]:
            self.assertNotIn(step.get("tool"), ("write_file", "edit_file"))


if __name__ == "__main__":
    unittest.main()

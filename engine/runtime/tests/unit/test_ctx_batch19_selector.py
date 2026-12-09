"""批 19：测试节点选择器（SWE-bench 按节点判卷）＋可替换测试解释器。

覆盖五件事：
  一 `run_tests`／`preflight` 带 selector 时只跑指定节点（红/绿可区分）；
  二 不带 selector 时行为不变（整项目跑）；
  三 计划字段 `test_selector` 能加载，坏类型拒收；
  四 `session.opened.test_selector` 落账，preflight 收到的 selector 与计划一致；
     `--max-steps 1` 只跑预检、不调模型（账上没有 model.requested）；
  五 环境变量 `SIH_TEST_SELECTOR` 优先于计划字段；网关注入的默认 selector
     让验收步的 `run_tests` 走同一条口径。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime.artifacts import Artifacts  # noqa: E402
from sihruntime.devices import preflight, run_tests  # noqa: E402
from sihruntime.engine import Engine, fold  # noqa: E402
from sihruntime.gateway import Gateway  # noqa: E402
from sihruntime.ledger import Ledger  # noqa: E402
from sihruntime.policy import PolicyError, load_agents, load_plan  # noqa: E402
from sihruntime.providers import PROVIDERS, _final  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

TEST_BODY = (
    "def test_red():\n"
    "    assert 1 == 2\n"
    "\n\n"
    "def test_green():\n"
    "    assert 1 == 1\n"
)


class _FinalProvider:
    """不发工具，第一轮就 final（用来证明预检后没有继续调模型）。"""

    CAPTURED: list[dict] = []

    def complete(self, request: dict) -> dict:
        _FinalProvider.CAPTURED.append(request)
        return _final("已交卷")


PROVIDERS["test-b19-final"] = _FinalProvider


def _clean_env():
    os.environ.pop("SIH_TEST_SELECTOR", None)
    os.environ.pop("SIH_TEST_PYTHON", None)


def _make_repo(tmp: Path, git: bool = False) -> Path:
    repo = tmp / "repo"
    repo.mkdir()
    (repo / "test_two.py").write_text(TEST_BODY, encoding="utf-8")
    if git:
        _git(repo, "init", "-q", "-b", "main")
        _git(repo, "config", "user.name", "fixture")
        _git(repo, "config", "user.email", "fixture@localhost")
        (repo / ".gitignore").write_text("__pycache__/\n.pytest_cache/\n", encoding="utf-8")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "fixture")
    return repo


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr)
    return proc.stdout.strip()


class DeviceSelector(unittest.TestCase):
    def setUp(self):
        _clean_env()

    def tearDown(self):
        _clean_env()

    def test_selector_runs_only_named_node(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_repo(Path(tmp))
            green = run_tests(repo, selector="test_two.py::test_green")
            self.assertTrue(green["passed"],
                            "只跑 test_green 时必须全绿；红了说明 test_red 也跑了")
            red = run_tests(repo, selector="test_two.py::test_red")
            self.assertFalse(red["passed"])

    def test_without_selector_behaviour_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_repo(Path(tmp))
            self.assertFalse(run_tests(repo)["passed"])

    def test_preflight_uses_selector(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_repo(Path(tmp), git=True)
            result = preflight(repo, selector="test_two.py::test_green")
            self.assertTrue(result["passed"], result)
            self.assertTrue(result["clean"])
            self.assertEqual(result["stack"], [],
                             "选中的绿节点不该留下失败堆栈")


class PlanField(unittest.TestCase):
    def test_loads_selector(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            agents = tmp / "agents.toml"
            agents.write_text(
                "[agent.writer]\n"
                'charter = "写手。"\n'
                'provider = "test-b19-final"\n'
                'model = "demo"\n'
                'tools = ["read_file"]\n'
                "budget = { calls = 2, tokens = 100, context_tokens = 100 }\n"
                "max_turns = 1\n", encoding="utf-8")
            plan = tmp / "plan.toml"
            plan.write_text(
                '[plan.p]\n'
                'test_selector = "test_two.py::test_red"\n'
                '[[plan.p.step]]\nid = "w"\nagent = "writer"\nneeds = []\n',
                encoding="utf-8")
            loaded = load_plan(plan, load_agents(agents))
            self.assertEqual(loaded["p"]["test_selector"], "test_two.py::test_red")

    def test_bad_type_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            agents = tmp / "agents.toml"
            agents.write_text(
                "[agent.writer]\n"
                'charter = "写手。"\n'
                'provider = "test-b19-final"\n'
                'model = "demo"\n'
                'tools = ["read_file"]\n'
                "budget = { calls = 2, tokens = 100, context_tokens = 100 }\n"
                "max_turns = 1\n", encoding="utf-8")
            plan = tmp / "plan.toml"
            plan.write_text(
                '[plan.p]\n'
                'test_selector = 42\n'
                '[[plan.p.step]]\nid = "w"\nagent = "writer"\nneeds = []\n',
                encoding="utf-8")
            with self.assertRaises(PolicyError):
                load_plan(plan, load_agents(agents))


def _write_policy(tmp: Path) -> tuple[Path, Path]:
    agents = tmp / "agents.toml"
    agents.write_text(
        "[agent.preflight]\n"
        'charter = "预检工。"\n'
        'provider = "scripted-writer"\n'
        'model = "demo"\n'
        'tools = ["preflight"]\n'
        "budget = { calls = 2, tokens = 100, context_tokens = 100 }\n"
        "max_turns = 1\n\n"
        "[agent.writer]\n"
        'charter = "写手。"\n'
        'provider = "test-b19-final"\n'
        'model = "demo"\n'
        'tools = ["read_file"]\n'
        "budget = { calls = 2, tokens = 100, context_tokens = 100 }\n"
        "max_turns = 1\n", encoding="utf-8")
    plan = tmp / "plan.toml"
    plan.write_text(
        '[plan.p]\n'
        'test_selector = "test_two.py::test_red"\n'
        '[[plan.p.step]]\nid = "preflight"\nagent = "preflight"\ntool = "preflight"\nneeds = []\n'
        '[[plan.p.step]]\nid = "investigate"\nagent = "writer"\nneeds = ["preflight"]\n',
        encoding="utf-8")
    return agents, plan


class EngineSelector(unittest.TestCase):
    def setUp(self):
        _clean_env()
        _FinalProvider.CAPTURED.clear()

    def tearDown(self):
        _clean_env()

    def test_opened_and_preflight_use_plan_selector(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            repo = _make_repo(tmp, git=True)
            agents, plan = _write_policy(tmp)
            eng = Engine(tmp / "run", agents_path=agents, plans_path=plan, demo_src=repo)
            sid = eng.create("修一下", plan_id="p", ctx=False, max_steps=1)
            session = eng.session(sid)
            opened = next(ev["payload"] for ev in session.ledger.events
                          if ev["type"] == "session.opened")
            self.assertEqual(opened["test_selector"], "test_two.py::test_red")
            self.assertEqual(fold(session)["test_selector"], "test_two.py::test_red")

            invoked = [ev for ev in session.ledger.events if ev["type"] == "tool.invoked"]
            self.assertEqual([ev["payload"]["tool"] for ev in invoked], ["preflight"])
            args = session.artifacts.get(invoked[0]["payload"]["args_ref"])
            self.assertEqual(args["selector"], "test_two.py::test_red")
            finished = [ev["payload"]["step"] for ev in session.ledger.events
                        if ev["type"] == "step.finished"]
            self.assertEqual(finished, ["preflight"],
                             "--max-steps 1 只许跑预检")
            self.assertFalse([ev for ev in session.ledger.events
                              if ev["type"] == "model.requested"],
                             "预检是零模型步，不许调模型")

    def test_env_selector_wins_over_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            repo = _make_repo(tmp, git=True)
            agents, plan = _write_policy(tmp)
            os.environ["SIH_TEST_SELECTOR"] = "test_two.py::test_green"
            eng = Engine(tmp / "run", agents_path=agents, plans_path=plan, demo_src=repo)
            sid = eng.create("修一下", plan_id="p", ctx=False, max_steps=1)
            session = eng.session(sid)
            opened = next(ev["payload"] for ev in session.ledger.events
                          if ev["type"] == "session.opened")
            self.assertEqual(opened["test_selector"], "test_two.py::test_green")


class GatewayRunTestsDefaults(unittest.TestCase):
    def setUp(self):
        _clean_env()

    def tearDown(self):
        _clean_env()

    def test_run_tests_gets_selector(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            repo = _make_repo(tmp)
            agents = {
                "verifier": {
                    "id": "verifier", "charter": "验收员", "provider": "scripted-verifier",
                    "model": "demo", "tools": ["run_tests"],
                    "budget": {"calls": 5, "tokens": 100, "context_tokens": 100},
                    "max_turns": 1,
                }
            }
            artifacts = Artifacts(tmp / "artifacts")
            ledger = Ledger(tmp / "ledger.ndjson")
            gw = Gateway(ledger, artifacts, agents, repo, require_approval=False,
                         tool_defaults={"run_tests": {"selector": "test_two.py::test_green"}})
            result = gw.invoke("verifier", "run_tests", {})
            self.assertTrue(result["passed"], "注入了绿节点选择器，验收应过")
            invoked = [ev for ev in ledger.events if ev["type"] == "tool.invoked"][0]
            self.assertEqual(artifacts.get(invoked["payload"]["args_ref"])["selector"],
                             "test_two.py::test_green")


if __name__ == "__main__":
    unittest.main()

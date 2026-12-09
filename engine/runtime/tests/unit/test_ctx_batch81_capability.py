"""批 81：能力面（capability）——运行时不再把「人」写进计划引用。

钉十件事：
  一 旧计划（agent=）仍能加载并真的跑完（兼容回归）；
  二 新计划（capability=）能加载，旧 id 通过语义别名落到同一张能力面；
  三 同一步 agent= 与 capability= 混用 → 拒（失败关闭）；
  四 未知 capability → 拒；
  五 capabilities.toml 与旧 agents.toml 同时存在 → 以 capability 为准，并留提示；
  六 同一文件里 capability 表与 agent 表同名 → capability 优先；
  七 session.opened.capabilities_used 按语义名去重记录；
  八 旧 agents.toml 仍作为兼容别名加载；
  九 真模型配置 agents.go.toml 能加载 builder 能力面（不跑模型）；
  十 缺省 Engine 走 capabilities.toml（capability_notice 说明旧件仅作别名）。
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import sys  # noqa: E402

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）
from sihruntime.engine import Engine  # noqa: E402
from sihruntime.policy import (  # noqa: E402
    PolicyError, canonical_capability, load_capabilities, load_capability_set,
    load_plan, resolve_capability)
from sihruntime.providers import PROVIDERS, _final  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

DEFAULT_CAPABILITIES = RUNTIME / "agents" / "capabilities.toml"
DEFAULT_AGENTS = RUNTIME / "agents" / "agents.toml"
GO_CAPABILITIES = RUNTIME / "agents" / "agents.go.toml"

BUILDER_TOOLS = {"read_file", "search", "glob", "symbol_search", "write_file",
                 "edit_file", "shell", "background_job", "present", "task_done",
                 "ask_user"}


class _FinalProvider:
    """不发工具，第一轮就 final（把流程压到最短，只盯加载与开档）。"""

    CAPTURED: list[dict] = []

    def complete(self, request: dict) -> dict:
        _FinalProvider.CAPTURED.append(request)
        return _final("已交卷")


PROVIDERS["test-b81-final"] = _FinalProvider


def _make_repo(tmp: Path) -> Path:
    repo = tmp / "repo"
    repo.mkdir()
    (repo / "calc.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    return repo


def _write_capabilities(tmp: Path, *, table: str = "capability",
                        name: str = "writer", provider: str = "test-b81-final") -> Path:
    path = tmp / "capabilities.toml"
    path.write_text(
        f"[{table}.{name}]\n"
        'charter = "能力面夹具：读材料、交卷。"\n'
        f'provider = "{provider}"\n'
        'model = "demo"\n'
        'tools = ["read_file"]\n'
        "budget = { calls = 5, tokens = 10000, context_tokens = 8000 }\n"
        "max_turns = 2\n",
        encoding="utf-8")
    return path


def _write_plan(tmp: Path, *, key: str = "capability",
                name: str = "implementer", extra: str = "") -> Path:
    path = tmp / "plan.toml"
    path.write_text(
        '[plan.p]\ndescription = "批 81 夹具"\n\n'
        f'[[plan.p.step]]\nid = "work"\n{key} = "{name}"\nneeds = []\n{extra}',
        encoding="utf-8")
    return path


def _opened(eng: Engine, sid: str) -> dict:
    return next(ev["payload"] for ev in eng.session(sid).ledger.events
                if ev["type"] == "session.opened")


class OldPlanStillRuns(unittest.TestCase):
    def test_old_agent_plan_loads_and_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            caps = _write_capabilities(tmp, table="agent", name="writer")
            plan = _write_plan(tmp, key="agent", name="writer")
            _FinalProvider.CAPTURED.clear()
            eng = Engine(tmp / "run", agents_path=caps, plans_path=plan,
                         demo_src=_make_repo(tmp))
            loaded = load_plan(plan, load_capabilities(caps))
            self.assertEqual(loaded["p"]["steps"][0]["agent"], "writer")
            # 内部统一：旧写法也带语义 capability 键。
            self.assertEqual(loaded["p"]["steps"][0]["capability"], "implementer")
            sid = eng.create("修 calc.py", plan_id="p", arm="C", ctx=False)
            self.assertEqual(eng.state(sid)["done"], "completed")
            self.assertTrue(_FinalProvider.CAPTURED)

    def test_old_agents_file_is_compatible_alias(self):
        caps = load_capabilities(DEFAULT_AGENTS)
        for name in ("writer", "writer_self", "applier", "verifier", "builder"):
            self.assertIn(name, caps)
        self.assertIn("write_file", caps["builder"]["tools"])


class NewCapabilityPlan(unittest.TestCase):
    def test_new_capability_plan_loads_and_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            caps = _write_capabilities(tmp, table="capability", name="writer")
            plan = _write_plan(tmp, key="capability", name="implementer")
            _FinalProvider.CAPTURED.clear()
            eng = Engine(tmp / "run", agents_path=caps, plans_path=plan,
                         demo_src=_make_repo(tmp))
            loaded = load_plan(plan, load_capabilities(caps))
            step = loaded["p"]["steps"][0]
            self.assertEqual(step["capability"], "implementer")
            self.assertEqual(step["agent"], "writer", "别名解析到定义文件里的 id")
            sid = eng.create("修 calc.py", plan_id="p", arm="C", ctx=False)
            self.assertEqual(eng.state(sid)["done"], "completed")
            self.assertTrue(_FinalProvider.CAPTURED)

    def test_mixed_agent_and_capability_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            caps = _write_capabilities(tmp)
            plan = _write_plan(
                tmp, key="capability", name="implementer",
                extra='agent = "writer"\n')
            with self.assertRaises(PolicyError) as ctx:
                load_plan(plan, load_capabilities(caps))
            self.assertIn("不许混用", str(ctx.exception))

    def test_unknown_capability_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            caps = _write_capabilities(tmp)
            plan = _write_plan(tmp, key="capability", name="nope")
            with self.assertRaises(PolicyError) as ctx:
                load_plan(plan, load_capabilities(caps))
            self.assertIn("未知能力面", str(ctx.exception))

    def test_step_without_capability_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            caps = _write_capabilities(tmp)
            plan = tmp / "plan.toml"
            plan.write_text(
                "[plan.p]\n"
                '[[plan.p.step]]\nid = "work"\nneeds = []\n',
                encoding="utf-8")
            with self.assertRaises(PolicyError) as ctx:
                load_plan(plan, load_capabilities(caps))
            self.assertIn("缺 capability", str(ctx.exception))


class CapabilityFilePrecedence(unittest.TestCase):
    def test_capabilities_file_wins_and_notice(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "agents.toml").write_text(
                "[agent.writer]\n"
                'charter = "旧件"\n'
                'provider = "test-b81-final"\n'
                'model = "demo"\n'
                'tools = ["read_file"]\n'
                "budget = { calls = 5, tokens = 1000, context_tokens = 8000 }\n"
                "max_turns = 1\n",
                encoding="utf-8")
            (tmp / "capabilities.toml").write_text(
                "[capability.writer]\n"
                'charter = "新件"\n'
                'provider = "test-b81-final"\n'
                'model = "demo"\n'
                'tools = ["read_file"]\n'
                "budget = { calls = 5, tokens = 1000, context_tokens = 8000 }\n"
                "max_turns = 1\n",
                encoding="utf-8")
            caps, notice = load_capability_set(tmp)
            self.assertEqual(caps["writer"]["charter"], "新件")
            self.assertIn("capabilities.toml", notice)
            self.assertIn("agents.toml", notice)
            self.assertIn("兼容别名", notice)

    def test_capability_table_wins_inside_one_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            path = tmp / "both.toml"
            path.write_text(
                "[agent.writer]\n"
                'charter = "旧表"\n'
                'provider = "test-b81-final"\n'
                'model = "demo"\n'
                'tools = ["read_file"]\n'
                "budget = { calls = 5, tokens = 1000, context_tokens = 8000 }\n"
                "max_turns = 1\n"
                "[capability.writer]\n"
                'charter = "新表"\n'
                'provider = "test-b81-final"\n'
                'model = "demo"\n'
                'tools = ["read_file"]\n'
                "budget = { calls = 5, tokens = 1000, context_tokens = 8000 }\n"
                "max_turns = 1\n",
                encoding="utf-8")
            self.assertEqual(load_capabilities(path)["writer"]["charter"], "新表")

    def test_default_engine_uses_capabilities_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng = Engine(Path(tmp))
            self.assertIn("capabilities.toml", eng.capability_notice)
            self.assertIn("agents.toml", eng.capability_notice)
            self.assertIn("writer", eng.agents)

    def test_semantic_alias_resolution(self):
        caps = load_capabilities(DEFAULT_CAPABILITIES)
        self.assertEqual(resolve_capability("implementer", caps), "writer")
        self.assertEqual(resolve_capability("checker", caps), "verifier")
        self.assertEqual(resolve_capability("implementer_self", caps), "writer_self")
        self.assertEqual(resolve_capability("writer", caps), "writer")
        self.assertIsNone(resolve_capability("nope", caps))
        self.assertEqual(canonical_capability("writer"), "implementer")


class OpenedRecord(unittest.TestCase):
    def test_capabilities_used_recorded_by_semantic_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            caps = tmp / "capabilities.toml"
            caps.write_text(
                "[capability.writer]\n"
                'charter = "写"\n'
                'provider = "test-b81-final"\n'
                'model = "demo"\n'
                'tools = ["read_file"]\n'
                "budget = { calls = 5, tokens = 1000, context_tokens = 8000 }\n"
                "max_turns = 2\n"
                "[capability.verifier]\n"
                'charter = "验"\n'
                'provider = "test-b81-final"\n'
                'model = "demo"\n'
                'tools = ["read_file"]\n'
                "budget = { calls = 5, tokens = 1000, context_tokens = 8000 }\n"
                "max_turns = 2\n",
                encoding="utf-8")
            plan = tmp / "plan.toml"
            plan.write_text(
                '[plan.p]\ndescription = "能力面记录夹具"\n\n'
                '[[plan.p.step]]\nid = "write"\ncapability = "implementer"\nneeds = []\n\n'
                '[[plan.p.step]]\nid = "check"\ncapability = "checker"\nneeds = ["write"]\n\n'
                '[[plan.p.step]]\nid = "write2"\ncapability = "implementer"\n'
                'needs = ["check"]\n',
                encoding="utf-8")
            _FinalProvider.CAPTURED.clear()
            eng = Engine(tmp / "run", agents_path=caps, plans_path=plan,
                         demo_src=_make_repo(tmp))
            sid = eng.create("修 calc.py", plan_id="p", arm="C", ctx=False)
            opened = _opened(eng, sid)
            self.assertEqual(opened["capabilities_used"],
                             ["implementer", "checker"])


class RealModelConfigLoading(unittest.TestCase):
    def test_go_config_builder_capability_loads(self):
        caps = load_capabilities(GO_CAPABILITIES)
        self.assertIn("builder", caps)
        self.assertTrue(BUILDER_TOOLS.issubset(set(caps["builder"]["tools"])))
        # 【批㉞（2026-11-25 用户裁定：内层过程限制全撤）】Go 臂工牌（agents.go.toml）
        # 的 calls／max_turns 两档一并归 0＝不设；tokens／context_tokens 两档本单
        # 不碰（原值照旧）。本断言改钉裁定后的事实，不是放松断言。
        self.assertEqual(caps["builder"]["budget"]["calls"], 0)
        self.assertEqual(caps["builder"]["budget"]["tokens"], 800000)
        self.assertEqual(caps["builder"]["budget"]["context_tokens"], 12000)
        self.assertEqual(caps["builder"]["max_turns"], 0)


if __name__ == "__main__":
    unittest.main()

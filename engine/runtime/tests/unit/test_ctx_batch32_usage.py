"""批 32：用量记账补齐 ＋ 思考档位可配（默认不动）。

本批回答两件事，都用机械证据钉住：

  一 **记账**：供应商 `usage` 里的 `prompt_tokens_details.cached_tokens` 与
     `completion_tokens_details.reasoning_tokens` 此前被丢掉（批 31 归因）。
     现在原样抄进 `model.responded`（字段名：`cached_tokens`／`reasoning_tokens`／
     `prompt_tokens`／`completion_tokens`）；缺字段记 0，不推算。`tokens` 旧义不变。
  二 **档位**：`request.reasoning_effort` 可选，只在**显式给出**时进 payload；
     不设＝请求体与批 31 逐字节一致（固定快照 hash 验收）。来源优先级：
     环境变量 `SIH_REASONING_EFFORT` > 任务类别 `reasoning_effort` > 不设；
     未知值失败关闭；`session.opened` 记档位（不设＝空串）。

覆盖：
  1 不设档位 → 固定请求快照 hash 逐字节一致；
  2 设 low → payload 出现 `reasoning_effort: "low"`；
  3 环境变量覆盖任务类别；
  4 未知档位值 → 拒（环境变量与数据件两路）；
  5 usage 有 cached／reasoning → 账本记到；缺失 → 记 0、不崩；
  6 旧账（无这两个字段）重放不受影响；
  7 默认 tasks.toml 的 bugfix／bugfix_nodes 都是 low。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime import gates as gatesmod  # noqa: E402
from sihruntime.artifacts import Artifacts  # noqa: E402
from sihruntime.engine import Engine, Session, fold, spend_total  # noqa: E402
from sihruntime.gateway import Gateway  # noqa: E402
from sihruntime.ledger import Ledger  # noqa: E402
from sihruntime.policy import PolicyError, load_tasks  # noqa: E402
from sihruntime.providers import (  # noqa: E402
    PROVIDERS, OpenAICompatible, ProviderError, _final, render_request)
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

DEFAULT_TASKS = RUNTIME / "agents" / "tasks.toml"

#: 批 32 前的固定请求快照（同一 fixture 在本批改动前渲染出的 body 全宽 sha256）。
#: 本批要求「不设档位＝请求体逐字节一致」，故把它写成硬证据；任何意外加键都会红。
SNAPSHOT_BODY_HASH = "c29856843532dee1cdb6f8cef588db53e0e6669e88973b837cb9ef7213ac2436"

FIXTURE_REQUEST = {
    "agent": "writer",
    "charter": "写手：先看再改。",
    "task": "修复 add 函数",
    "turn": 3,
    "step": "investigate",
    "session": "sFIXTURE",
    "history": [
        {"tool": "read_file", "args": {"path": "calc.py"},
         "result": {"path": "calc.py", "text": "def add(a,b):\n    return a - b\n",
                    "sha": "abc", "total_lines": 2}, "out_hash": "h1"},
        {"tool": "read_file", "args": {"path": "test_calc.py"},
         "result": {"path": "test_calc.py", "text": "assert add(2,3)==5\n",
                    "sha": "def", "total_lines": 1}, "out_hash": "h2"},
    ],
    "tools": ["read_file", "search", "propose_patch", "run_tests"],
}

AGENTS_CAPTURE = """\
[agent.writer]
charter = "写手：先看再改。"
provider = "batch32-capture"
model = "demo"
tools = ["read_file", "search"]
budget = { calls = 10, tokens = 100000, context_tokens = 8000 }
max_turns = 2
"""

PLAN_ONE_STEP = """\
[plan.p]
description = "批 32 夹具：单步立即交卷"

[[plan.p.step]]
id = "investigate"
agent = "writer"
needs = []
"""

TASKS_EFFORT = """\
[task.eff]
description = "带档位的类别"
plan = "p"
profile = "default"
gate = "tests_pass"
reasoning_effort = "medium"

[task.plain]
description = "不带档位的类别"
plan = "p"
profile = "default"
gate = "tests_pass"
"""

CAPTURED: list[dict] = []


class _CaptureProvider:
    """记录每次请求体后立即交卷（只为看请求，不碰工具）。"""

    name = "batch32-capture"

    def complete(self, request: dict) -> dict:
        CAPTURED.append(dict(request))
        return _final("已交卷")


def _register_capture() -> None:
    PROVIDERS.setdefault("batch32-capture", _CaptureProvider)


def _clean_env() -> None:
    for key in ("SIH_REASONING_EFFORT", "SIH_TASK", "SIH_PLAN", "SIH_TEST_SELECTOR"):
        os.environ.pop(key, None)


def _make_repo(tmp: Path) -> Path:
    """非 git 源目录即可：create 走 copytree 分支，测试只关心请求面。"""
    src = tmp / "src"
    src.mkdir()
    (src / "calc.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    return src


def _run_once(tmp: Path, task_class: str) -> tuple[Engine, str]:
    _register_capture()
    src = _make_repo(tmp)
    (tmp / "agents.toml").write_text(AGENTS_CAPTURE, encoding="utf-8")
    (tmp / "plan.toml").write_text(PLAN_ONE_STEP, encoding="utf-8")
    (tmp / "tasks.toml").write_text(TASKS_EFFORT, encoding="utf-8")
    eng = Engine(tmp / "run", agents_path=tmp / "agents.toml",
                 plans_path=tmp / "plan.toml", tasks_path=tmp / "tasks.toml",
                 demo_src=src)
    CAPTURED.clear()
    sid = eng.create("修复 add 函数", arm="C", ctx=True, task_class=task_class)
    return eng, sid


def _opened(eng: Engine, sid: str) -> dict:
    return next(ev["payload"] for ev in eng.session(sid).ledger.events
                if ev["type"] == "session.opened")


class RequestBytes(unittest.TestCase):
    """一／二 默认逐字节不变；显式档位才进 payload。"""

    def setUp(self):
        _clean_env()

    def tearDown(self):
        _clean_env()

    def test_default_request_is_byte_identical(self):
        built = render_request(dict(FIXTURE_REQUEST), "MiniMax-M3.1-Flash")
        self.assertEqual(built["body_hash"], SNAPSHOT_BODY_HASH)
        self.assertNotIn("reasoning_effort", built["payload"])

    def test_explicit_low_appears_in_payload(self):
        built = render_request({**FIXTURE_REQUEST, "reasoning_effort": "low"},
                               "MiniMax-M3.1-Flash")
        self.assertEqual(built["payload"]["reasoning_effort"], "low")
        self.assertIn('"reasoning_effort": "low"', built["body"])
        # 除新增一键外，消息面一字不动。
        base = render_request(dict(FIXTURE_REQUEST), "MiniMax-M3.1-Flash")
        self.assertEqual(built["payload"]["messages"], base["payload"]["messages"])

    def test_empty_effort_is_also_absent(self):
        built = render_request({**FIXTURE_REQUEST, "reasoning_effort": ""},
                               "MiniMax-M3.1-Flash")
        self.assertEqual(built["body_hash"], SNAPSHOT_BODY_HASH)

    def test_unknown_effort_rejected(self):
        with self.assertRaises(ProviderError):
            render_request({**FIXTURE_REQUEST, "reasoning_effort": "minimal"},
                           "MiniMax-M3.1-Flash")


class EnginePriority(unittest.TestCase):
    """三／四 环境变量 > 任务类别 > 不设；未知值拒。"""

    def setUp(self):
        _clean_env()
        _register_capture()

    def tearDown(self):
        _clean_env()

    def test_task_class_value_used_when_env_absent(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng, sid = _run_once(Path(tmp), "eff")
            opened = _opened(eng, sid)
            self.assertEqual(opened["task_class"], "eff")
            self.assertEqual(opened["reasoning_effort"], "medium")
            self.assertEqual(CAPTURED[-1]["reasoning_effort"], "medium")

    def test_env_overrides_task_class(self):
        os.environ["SIH_REASONING_EFFORT"] = "low"
        with tempfile.TemporaryDirectory() as tmp:
            eng, sid = _run_once(Path(tmp), "eff")
            opened = _opened(eng, sid)
            self.assertEqual(opened["reasoning_effort"], "low")
            self.assertEqual(CAPTURED[-1]["reasoning_effort"], "low")

    def test_unset_means_no_key_even_with_task_class(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng, sid = _run_once(Path(tmp), "plain")
            opened = _opened(eng, sid)
            self.assertEqual(opened["reasoning_effort"], "")
            self.assertNotIn("reasoning_effort", CAPTURED[-1])

    def test_unknown_env_value_rejected(self):
        os.environ["SIH_REASONING_EFFORT"] = "ultra"
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ProviderError):
                _run_once(Path(tmp), "eff")

    def test_unknown_tasks_value_rejected_at_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng = Engine(tmp / "run")
            path = tmp / "tasks.toml"
            path.write_text(
                '[task.x]\ndescription="x"\nplan="fix_bug"\n'
                'profile="default"\ngate="tests_pass"\nreasoning_effort="max"\n',
                encoding="utf-8")
            with self.assertRaises(PolicyError):
                load_tasks(path, eng.plans, eng.ctx_profiles, gatesmod.gate_names())

    def test_default_tasks_ship_low(self):
        _clean_env()
        with tempfile.TemporaryDirectory() as tmp:
            eng = Engine(Path(tmp) / "run")
            tasks = load_tasks(DEFAULT_TASKS, eng.plans, eng.ctx_profiles,
                               gatesmod.gate_names())
            self.assertEqual(tasks["bugfix"]["reasoning_effort"], "low")
            self.assertEqual(tasks["bugfix_nodes"]["reasoning_effort"], "low")


class UsageLedger(unittest.TestCase):
    """五／六 用量拆分入账；缺字段记 0；旧账重放不受影响。"""

    def _gateway(self, tmp: Path) -> Gateway:
        agents = {"writer": {"id": "writer",
                             "budget": {"calls": 100, "tokens": 10_000_000}}}
        return Gateway(Ledger(tmp / "ledger.ndjson"), Artifacts(tmp / "artifacts"),
                       agents, tmp)

    def _call(self, usage: dict) -> dict:
        def transport(url, headers, payload, timeout=120):
            return {"choices": [{"message": {"role": "assistant", "content": "好"}}],
                    "usage": usage}
        prov = OpenAICompatible("http://example.invalid", "k", "m", transport=transport)
        with tempfile.TemporaryDirectory() as tmp:
            gw = self._gateway(Path(tmp))
            gw.model_call("writer", 0, prov, {"agent": "writer"})
            responded = [e["payload"] for e in gw.ledger.events
                         if e["type"] == "model.responded"][-1]
        return responded

    def test_cached_and_reasoning_recorded(self):
        ev = self._call({
            "total_tokens": 123,
            "prompt_tokens": 100,
            "completion_tokens": 23,
            "prompt_tokens_details": {"cached_tokens": 80},
            "completion_tokens_details": {"reasoning_tokens": 17},
        })
        self.assertEqual(ev["tokens"], 123)          # 旧义不变：总 token
        self.assertEqual(ev["prompt_tokens"], 100)
        self.assertEqual(ev["completion_tokens"], 23)
        self.assertEqual(ev["cached_tokens"], 80)
        self.assertEqual(ev["reasoning_tokens"], 17)

    def test_missing_details_record_zero_without_crash(self):
        ev = self._call({"total_tokens": 5})
        self.assertEqual(ev["tokens"], 5)
        self.assertEqual(ev["prompt_tokens"], 0)
        self.assertEqual(ev["completion_tokens"], 0)
        self.assertEqual(ev["cached_tokens"], 0)
        self.assertEqual(ev["reasoning_tokens"], 0)

    def test_old_ledger_without_new_fields_still_replays(self):
        """旧账没有 cached／reasoning（也没有 reasoning_effort）：折叠与花费照常。"""
        with tempfile.TemporaryDirectory() as tmp:
            sdir = Path(tmp) / "sold"
            (sdir / "artifacts").mkdir(parents=True)
            ledger = Ledger(sdir / "ledger.ndjson")
            ledger.append("session.opened", {
                "task": "旧会话", "plan": "fix_bug", "arm": "D",
                "ctx_schema": "none"})
            ledger.append("model.requested", {
                "actor": "writer", "turn": 0, "input_tokens": 100})
            ledger.append("model.responded", {
                "actor": "writer", "turn": 0, "action": "final",
                "tokens": 40, "output_tokens": 40, "output_source": "provider",
                "unc": 0.2, "response_hash": "0" * 16})
            session = Session(sdir, Artifacts(sdir / "artifacts"))
            st = fold(session)
            self.assertEqual(st["reasoning_effort"], "")
            # R-05 实付制（2026-11-15）：spend_total 只认实付（responded 输出＋
            # external）；requested 的 input_tokens=100 是估算不入——旧钉死值 140
            # （100估＋40实）随口径改判为 40。
            self.assertEqual(spend_total(session), 40)
            # 重读旧账逐行可解析（账本未因新字段改形）。
            raw = (sdir / "ledger.ndjson").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(raw), 3)
            self.assertNotIn("cached_tokens", json.loads(raw[-1])["payload"])


if __name__ == "__main__":
    unittest.main()

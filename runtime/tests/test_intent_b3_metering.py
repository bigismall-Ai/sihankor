"""B3（R3-FINAL 批 4）：外部调用计费＋意图接缝报表＋真单／夹具标记。

覆盖（≥7 例）：
  1 外部调用进 spend_total：118k → spend_total 恰好多 118k（与模型调用同一本账）；
  2 单次上限超限 → 先拒后账（不写 external.called、spend 不加、拒因留痕）；
  3 工牌 token 预算超限 → 硬拒（外部与模型共用总闸）；
  4 每会话上限（观测值）→ 不判死，只标 over_bound＋fatal=false 的越界事件；
  5 上限从数据件读：工牌 budget.external_call_tokens 覆写缺省 150k；
  6 调前／调后两型：requested 在上界、called 在实付，回执 usage 可改实付；
  7 status --json 零数据 → exit 0、connected=false、denominator=0；
  8 status --json 有数据 → 真单／夹具／未标记三栏分开，降级率按真单分母；
  9 fixture 标记落账：缺省 false／--fixture／SIH_FIXTURE=1 三路；
 10 旧会话无 fixture 键 → fold／status 不崩，归一为 unmarked（不进分母）。
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path


import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）
from sihruntime import cli as climod  # noqa: E402
from sihruntime.artifacts import Artifacts  # noqa: E402
from sihruntime.engine import Engine, Session, fold, resolve_fixture, spend_total  # noqa: E402
from sihruntime.gateway import (  # noqa: E402
    DEFAULT_EXTERNAL_CALL_TOKENS, DEFAULT_EXTERNAL_SESSION_TOKENS,
    Gateway, Reject)
from sihruntime.ledger import Ledger  # noqa: E402
from sihruntime.providers import PROVIDERS, _final  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

AGENTS_BASIC = """\
[agent.writer]
charter = "写手：先看再改。"
provider = "b3-capture"
model = "demo"
tools = ["read_file", "search"]
budget = { calls = 20, tokens = 1000000, context_tokens = 8000 }
max_turns = 2
"""

PLAN_ONE_STEP = """\
[plan.p]
description = "B3 夹具：单步立即交卷"

[[plan.p.step]]
id = "investigate"
agent = "writer"
needs = []
"""

TASKS_PLAIN = """\
[task.plain]
description = "不带花样的类别"
plan = "p"
profile = "default"
gate = "tests_pass"
"""


class _FinalProvider:
    name = "b3-capture"

    def complete(self, request: dict) -> dict:
        return _final("已交卷")


def _register_provider() -> None:
    PROVIDERS.setdefault("b3-capture", _FinalProvider)


def _clean_env() -> None:
    for key in ("SIH_FIXTURE", "SIH_PLAN", "SIH_TASK"):
        os.environ.pop(key, None)


def _ledger_at(tmp: Path) -> tuple[Ledger, Path]:
    sdir = tmp / "s1"
    sdir.mkdir(parents=True, exist_ok=True)
    return Ledger(sdir / "ledger.ndjson"), sdir


def _gateway(tmp: Path, *, tokens: int = 1_000_000, **extra) -> Gateway:
    agents = {"writer": {"id": "writer",
                         "budget": {"calls": 100, "tokens": tokens, **extra}}}
    return Gateway(Ledger(tmp / "ledger.ndjson"), Artifacts(tmp / "artifacts"),
                   agents, tmp)


def _spend(gw: Gateway) -> int:
    sdir = gw.ledger.path.parent
    return spend_total(Session(sdir, Artifacts(sdir / "artifacts")))


def _types(gw: Gateway) -> list[str]:
    return [ev["type"] for ev in gw.ledger.events]


class ExternalAccounting(unittest.TestCase):
    """一／二／三／四／五／六：外部调用记账面。

    2026-11-25 用户裁定：外部调用两档的**缺省是 0＝不设**（引擎不替用户定钱数）——
    缺省时没有单次上限、没有会话上限；用户在工牌上显式写正数，执法面才硬拒／标越界。
    """

    def test_external_call_lands_in_spend_total(self):
        with tempfile.TemporaryDirectory() as tmp:
            gw = _gateway(Path(tmp))
            out = gw.external_call("writer", "decompose", 100_000, 18_000,
                                   {"pipeline": "toy"})
            self.assertEqual(out["tokens"], 118_000)
            self.assertFalse(out["over_bound"])
            self.assertEqual(_spend(gw), 118_000)          # 118k → spend_total ＋118k
            self.assertEqual(_types(gw), ["external.requested", "external.called"])
            requested, called = gw.ledger.events
            # 缺省 0＝不设 → 本次没有上界（None＝不限，不是「上限为零」）。
            self.assertIsNone(requested["payload"]["bound_tokens"])
            self.assertEqual(requested["payload"]["single_cap"], 0)
            self.assertEqual(requested["payload"]["session_cap"], 0)
            self.assertEqual(called["payload"]["tokens"], 118_000)
            self.assertEqual(called["payload"]["meta"], {"pipeline": "toy"})

    def test_zero_tier_means_no_cap(self):
        """缺省（0＝不设）：10 亿 token 的外部调用**不判死**，照常记账。

        工牌 token 档给足（只把**外部两档**留缺省 0）——否则撞的是工牌花费档，
        不是外部单次／会话档（本考题只考那两档）。
        """
        with tempfile.TemporaryDirectory() as tmp:
            gw = _gateway(Path(tmp), tokens=2_000_000_000)
            out = gw.external_call("writer", "decompose", 1_000_000_000, 0)
            self.assertEqual(out["tokens"], 1_000_000_000)
            self.assertFalse(out["over_bound"])
            self.assertEqual(_spend(gw), 1_000_000_000)
            self.assertNotIn("intent.budget.exceeded", _types(gw))

    def test_single_call_cap_rejects_before_booking(self):
        """用户显式设了单次上限 → 硬拒（先拒后账）。"""
        with tempfile.TemporaryDirectory() as tmp:
            gw = _gateway(Path(tmp), external_call_tokens=150_000,
                          external_session_tokens=270_000)
            with self.assertRaises(Reject) as ctx:
                gw.external_call("writer", "decompose", 200_000, 0)
            self.assertEqual(ctx.exception.rule, "AGT-06")
            self.assertNotIn("external.called", _types(gw))   # 先拒：不落实付
            self.assertEqual(_spend(gw), 0)                   # 拒的调用一分不进账
            exceeded = [ev["payload"] for ev in gw.ledger.events
                        if ev["type"] == "intent.budget.exceeded"][-1]
            self.assertEqual(exceeded["kind"], "single_call")
            self.assertTrue(exceeded["fatal"])
            self.assertEqual(exceeded["cap_tokens"], 150_000)

    def test_workcard_budget_shared_with_model_calls(self):
        with tempfile.TemporaryDirectory() as tmp:
            gw = _gateway(Path(tmp), tokens=100_000)
            gw.external_call("writer", "decompose", 60_000, 0)
            with self.assertRaises(Reject):
                gw.external_call("writer", "decompose", 60_000, 0)
            self.assertEqual(_spend(gw), 60_000)
            exceeded = [ev["payload"] for ev in gw.ledger.events
                        if ev["type"] == "intent.budget.exceeded"][-1]
            self.assertEqual(exceeded["kind"], "workcard")
            self.assertEqual(exceeded["cap_tokens"], 100_000)

    def test_session_bound_is_observation_not_death(self):
        """用户显式设了会话上限 → 照常记账并标 over_bound（不判死）。"""
        with tempfile.TemporaryDirectory() as tmp:
            gw = _gateway(Path(tmp), external_call_tokens=150_000,
                          external_session_tokens=270_000)
            gw.external_call("writer", "decompose", 150_000, 0)
            out = gw.external_call("writer", "refine", 150_000, 0)   # 合计 300k > 270k
            self.assertTrue(out["over_bound"])
            self.assertEqual(out["spend_after"], 300_000)            # 照常记账
            self.assertEqual(_spend(gw), 300_000)
            called = [ev["payload"] for ev in gw.ledger.events
                      if ev["type"] == "external.called"][-1]
            self.assertTrue(called["over_bound"])
            self.assertEqual(called["session_cap"], 270_000)
            exceeded = [ev["payload"] for ev in gw.ledger.events
                        if ev["type"] == "intent.budget.exceeded"][-1]
            self.assertEqual(exceeded["kind"], "session_bound")
            self.assertFalse(exceeded["fatal"])
            self.assertEqual(exceeded["over_by"], 30_000)

    def test_caps_read_from_workcard_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            gw = _gateway(Path(tmp), external_call_tokens=1_000,
                          external_session_tokens=5_000)
            with self.assertRaises(Reject):
                gw.external_call("writer", "decompose", 2_000, 0)
            exceeded = [ev["payload"] for ev in gw.ledger.events
                        if ev["type"] == "intent.budget.exceeded"][-1]
            self.assertEqual(exceeded["cap_tokens"], 1_000)   # 数据件覆写缺省 150k
            out = gw.external_call("writer", "decompose", 1_000, 0)
            self.assertFalse(out["over_bound"])

    def test_call_hook_runs_between_requested_and_called(self):
        with tempfile.TemporaryDirectory() as tmp:
            gw = _gateway(Path(tmp))

            def payload():
                self.assertEqual(_types(gw), ["external.requested"])  # 调前锚已落
                return {"ok": True,
                        "usage": {"tokens_in": 1_000, "tokens_out": 200}}

            out = gw.external_call("writer", "decompose", 5, 5, call=payload)
            self.assertEqual(out["tokens"], 1_200)               # 实付以回执为准
            self.assertEqual(_spend(gw), 1_200)
            self.assertEqual(_types(gw), ["external.requested", "external.called"])


class FixtureMark(unittest.TestCase):
    """九：真单／夹具单标记三路解析。"""

    def setUp(self):
        _clean_env()
        _register_provider()

    def tearDown(self):
        _clean_env()

    def _create(self, tmp: Path, **kw) -> dict:
        src = tmp / "src"
        src.mkdir(exist_ok=True)
        (src / "calc.py").write_text("def add(a, b):\n    return a + b\n",
                                     encoding="utf-8")
        (tmp / "agents.toml").write_text(AGENTS_BASIC, encoding="utf-8")
        (tmp / "plan.toml").write_text(PLAN_ONE_STEP, encoding="utf-8")
        (tmp / "tasks.toml").write_text(TASKS_PLAIN, encoding="utf-8")
        eng = Engine(tmp / "run", agents_path=tmp / "agents.toml",
                     plans_path=tmp / "plan.toml", tasks_path=tmp / "tasks.toml",
                     demo_src=src)
        sid = eng.create("看看 add", plan_id="p", source=src, ctx=False, **kw)
        return next(ev["payload"] for ev in eng.session(sid).ledger.events
                    if ev["type"] == "session.opened")

    def test_default_false(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIs(self._create(Path(tmp))["fixture"], False)

    def test_explicit_flag_true(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIs(self._create(Path(tmp), fixture=True)["fixture"], True)

    def test_env_switch(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["SIH_FIXTURE"] = "1"
            try:
                self.assertIs(self._create(Path(tmp))["fixture"], True)
                self.assertTrue(resolve_fixture(None))
            finally:
                _clean_env()
        os.environ["SIH_FIXTURE"] = "0"
        try:
            self.assertFalse(resolve_fixture(None))
        finally:
            _clean_env()

    def test_cli_flag_is_wired(self):
        args = climod.build_parser().parse_args(["run", "--task", "x", "--fixture"])
        self.assertTrue(args.fixture)
        args = climod.build_parser().parse_args(["run", "--task", "x"])
        self.assertFalse(args.fixture)


class StatusReport(unittest.TestCase):
    """七／八／十：status --json 的只读 intent_report。"""

    def _status(self, root: Path, *extra: str) -> tuple[int, dict]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = climod.main(["--root", str(root), "status", "--json", *extra])
        line = [row for row in buf.getvalue().splitlines() if row.strip()][-1]
        return code, json.loads(line)

    def _write_session(self, root: Path, sid: str, *, fixture=None,
                       compiled: int = 0, degraded: int = 0, skipped: int = 0,
                       external_calls: int = 0, external_tokens: int = 11_800) -> None:
        """手写一本只读报表用的账（事件型全用字面量：L1 扫描器不认动态 append）。"""
        sdir = root / ".sessions" / sid
        sdir.mkdir(parents=True, exist_ok=True)
        ledger = Ledger(sdir / "ledger.ndjson")
        opened = {"task": "意图单", "plan": "fix_bug", "arm": "D",
                  "ctx_schema": "none"}
        if fixture is not None:
            opened["fixture"] = fixture
        ledger.append("session.opened", opened)
        for _ in range(compiled):
            ledger.append("intent.compiled", {"actor": "writer", "source": "toy"})
        for _ in range(degraded):
            ledger.append("intent.degraded", {"actor": "writer"})
        for _ in range(skipped):
            ledger.append("intent.skipped", {"actor": "writer"})
        for _ in range(external_calls):
            ledger.append("external.called", {
                "actor": "writer", "name": "decompose",
                "tokens": external_tokens, "over_bound": False})
        ledger.append("task.completed", {"steps": [], "tokens": 0, "tool_calls": 0})

    def test_zero_data_is_exit_zero_and_disconnected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "run"
            root.mkdir()
            code, out = self._status(root)
            self.assertEqual(code, 0)
            report = out["detail"]["intent_report"]
            self.assertIs(report["connected"], False)
            self.assertEqual(report["sessions"], 0)
            self.assertEqual(report["denominator"], 0)
            self.assertIsNone(report["degraded_ratio"])
            self.assertEqual(out["detail"]["session"], None)
            self.assertEqual(out["status"], "ok")

    def test_real_and_fixture_counted_separately(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "run"
            root.mkdir()
            for i in range(10):     # 10 真单：8 compiled / 2 degraded
                self._write_session(
                    root, f"r{i:02d}", fixture=False,
                    compiled=1 if i < 8 else 0,
                    degraded=0 if i < 8 else 1, external_calls=1)
            for i in range(2):      # 2 夹具单：不许进真单分母
                self._write_session(root, f"f{i:02d}", fixture=True,
                                    compiled=1, degraded=1)
            self._write_session(root, "old0", degraded=1)   # 旧账：无 fixture 键
            code, out = self._status(root)
            self.assertEqual(code, 0)
            report = out["detail"]["intent_report"]
            self.assertTrue(report["connected"])
            self.assertEqual(report["sessions"], 13)
            self.assertEqual(report["totals"]["compiled"], 8 + 2)
            self.assertEqual(report["totals"]["degraded"], 2 + 2 + 1)
            self.assertEqual(report["totals"]["external_tokens"], 118_000)
            real, fixture, unmarked = (report["by_kind"]["real"],
                                       report["by_kind"]["fixture"],
                                       report["by_kind"]["unmarked"])
            self.assertEqual((real["sessions"], fixture["sessions"],
                              unmarked["sessions"]), (10, 2, 1))
            self.assertEqual(real["external_tokens"], 118_000)
            self.assertEqual(fixture["external_tokens"], 0)
            self.assertEqual(report["denominator"], 10)     # 夹具／旧账不进分母
            self.assertEqual(report["degraded_ratio"], "0.2")   # 2/10

    def test_ratio_is_trimmed_but_precise(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "run"
            root.mkdir()
            for i in range(12):     # 12 真单：8 compiled / 4 degraded
                self._write_session(
                    root, f"r{i:02d}", fixture=False,
                    compiled=1 if i < 8 else 0,
                    degraded=0 if i < 8 else 1)
            code, out = self._status(root)
            self.assertEqual(code, 0)
            report = out["detail"]["intent_report"]
            self.assertEqual(report["denominator"], 12)
            self.assertEqual(report["degraded_ratio"], "0.333333")   # 4/12

    def test_old_session_without_fixture_key_survives_fold(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "run"
            root.mkdir()
            self._write_session(root, "old0", skipped=1)
            eng = Engine(root)
            state = fold(eng.session("old0"))
            self.assertEqual(state["task"], "意图单")      # 旧账照常可折
            code, out = self._status(root)
            self.assertEqual(code, 0)
            report = out["detail"]["intent_report"]
            self.assertEqual(report["by_kind"]["unmarked"]["sessions"], 1)
            self.assertEqual(report["denominator"], 0)
            self.assertIsNone(report["degraded_ratio"])
            # 真单／夹具两栏都是 0：旧账不许冒充任何一栏。
            self.assertEqual(report["by_kind"]["real"]["sessions"], 0)
            self.assertEqual(report["by_kind"]["fixture"]["sessions"], 0)


if __name__ == "__main__":
    unittest.main()

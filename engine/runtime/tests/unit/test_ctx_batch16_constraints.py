"""批 16：进程约束（constraint）——数据件 → 装配单 → 模型所见原文。

实测背景（#408，MiniMax-M3.1-Flash 8 单全败）：材料齐（定位卡＋失败测试），
但每轮输出从 2,233 涨到 27,702 token、30–53 万 token 仍 0 个补丁。缺的不是
上下文，是「什么时候停、什么时候动手」的约束。本批把约束做成可审计数据件：

  一 `fix_bug_pre` 的装配单里出现 6 条 `kind="project-rule"`、`id="rule:*"`
     小节，全部排在 charter 之后，且约束正文真的进了 request（模型看得到）；
  二 不开臂（ctx=False）一条约束都不带（实验对照不许被污染）；
  三 约束文本里没有测试名／期望值（负例：`_asciidoc_row` 不在任何约束正文里）；
  四 计划没写 constraint 时，装配单里没有 `rule:*`（不许偷偷加默认）；
  五 `session.opened.constraints` 与装配结果一致；
  六 数据件（plan.toml）与代码兜底（engine.PREFLIGHT_PLAN）两份约束逐条一致。
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime import context as ctxmod  # noqa: E402
from sihruntime.canon import sha16  # noqa: E402
from sihruntime.engine import Engine, PREFLIGHT_PLAN  # noqa: E402
from sihruntime.policy import load_agents, load_plan  # noqa: E402
from sihruntime.providers import PROVIDERS, _final  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

DEFAULT_AGENTS = RUNTIME / "agents" / "agents.toml"
DEFAULT_PLAN = RUNTIME / "agents" / "plan.toml"

CONSTRAINT_IDS = ["step-budget", "no-reread", "note-then-act",
                  "scope", "hand-in", "brevity"]


class _FinalProvider:
    """不发工具，第一轮就 final（把流程压到最短，只盯装配面）。"""

    CAPTURED: list[dict] = []

    def complete(self, request: dict) -> dict:
        _FinalProvider.CAPTURED.append(request)
        return _final("已交卷")


PROVIDERS["test-b16-final"] = _FinalProvider


def _real_constraints() -> tuple[list[dict], dict]:
    """从数据件读 `fix_bug_pre` 的约束与 writer 工牌（走真实加载器）。"""
    agents = load_agents(DEFAULT_AGENTS)
    plans = load_plan(DEFAULT_PLAN, agents)
    return plans["fix_bug_pre"]["constraints"], agents["writer"]


def _make_repo(tmp: Path) -> Path:
    repo = tmp / "repo"
    repo.mkdir()
    (repo / "calc.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    return repo


def _write_policy(tmp: Path, with_constraints: bool) -> tuple[Path, Path]:
    agents = tmp / "agents.toml"
    agents.write_text(
        "[agent.writer]\n"
        'charter = "写手：先看再改。"\n'
        'provider = "test-b16-final"\n'
        'model = "demo"\n'
        'tools = ["read_file"]\n'
        "budget = { calls = 5, tokens = 10000, context_tokens = 8000 }\n"
        "max_turns = 2\n",
        encoding="utf-8")
    plan = tmp / "plan.toml"
    body = '[plan.p]\ndescription = "批 16 夹具"\n\n'
    if with_constraints:
        body += ('[[plan.p.constraint]]\n'
                 'id = "step-budget"\n'
                 'text = "第三轮前交第一版补丁。"\n\n'
                 '[[plan.p.constraint]]\n'
                 'id = "brevity"\n'
                 'text = "先给结论再调工具。"\n\n')
    body += '[[plan.p.step]]\nid = "write"\nagent = "writer"\nneeds = []\n'
    plan.write_text(body, encoding="utf-8")
    return agents, plan


def _run(tmp: Path, ctx: bool, with_constraints: bool = True) -> tuple[Engine, str]:
    repo = _make_repo(tmp)
    agents, plan = _write_policy(tmp, with_constraints)
    _FinalProvider.CAPTURED.clear()
    eng = Engine(tmp / "run", agents_path=agents, plans_path=plan, demo_src=repo)
    sid = eng.create("修 calc.py", plan_id="p", arm="C", ctx=ctx)
    return eng, sid


def _rule_cards(blob: dict) -> list[dict]:
    return [s for s in blob["sections"] if str(s.get("id", "")).startswith("rule:")]


class ConstraintsInAssembly(unittest.TestCase):
    def test_fix_bug_pre_has_six_rules_after_charter(self):
        constraints, agent = _real_constraints()
        self.assertEqual([c["id"] for c in constraints], CONSTRAINT_IDS)
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "artifacts").mkdir()
            built = ctxmod.assemble_for_turn(
                agent=agent, task="修 asciidoc 尾随空格", history=[], session="s",
                turn=0, step="investigate", artifacts_dir=tmp / "artifacts",
                budget=32000, constraints=constraints)
            blob = built["blob"]
            cards = _rule_cards(blob)
            self.assertEqual([c["id"] for c in cards],
                             sorted(f"rule:{cid}" for cid in CONSTRAINT_IDS))
            self.assertTrue(all(c["kind"] == "project-rule" for c in cards))
            ids = [s["id"] for s in blob["sections"]]
            charter_at = ids.index(f"charter:{agent['id']}")
            for cid in CONSTRAINT_IDS:
                self.assertGreater(ids.index(f"rule:{cid}"), charter_at,
                                   "规矩必须排在身份（charter）之后")
            by_id = {c["id"]: c for c in constraints}
            for card in cards:
                row = by_id[card["id"][len("rule:"):]]
                self.assertEqual(card["version"], sha16(row["text"]))
            raw_sections = ctxmod.build_sections(agent, "t", [], constraints=constraints)
            for sec in raw_sections:
                if sec["id"].startswith("rule:"):
                    self.assertEqual(sec["kind"], "project-rule")
                    self.assertEqual(sec["source"], "plan.toml")
            # 约束正文真的进了模型所见原文（system），不是只在装配单上躺着。
            for row in constraints:
                self.assertIn(row["text"], built["request"]["charter"])
            self.assertEqual(built["request"]["rules"],
                             [c["id"] for c in cards])

    def test_ctx_off_carries_no_rules(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng, sid = _run(Path(tmp), ctx=False)
            sess = eng.session(sid)
            kinds = [e["type"] for e in sess.ledger.events]
            self.assertNotIn("context.assembled", kinds)
            opened = next(e["payload"] for e in sess.ledger.events
                          if e["type"] == "session.opened")
            self.assertEqual(opened["constraints"], [],
                             "不开臂不装配，也不许声称带了约束")
            self.assertTrue(_FinalProvider.CAPTURED)
            for request in _FinalProvider.CAPTURED:
                text = request.get("charter", "")
                self.assertNotIn("【本步约束】", text)
                self.assertNotIn("第三轮前交第一版补丁", text)

    def test_constraint_text_has_no_test_leak(self):
        constraints, _agent = _real_constraints()
        joined = "\n".join(c["text"] for c in constraints)
        self.assertNotIn("_asciidoc_row", joined,
                         "约束是行为规矩，不许泄露测试函数名")
        self.assertNotIn("assert", joined.lower())
        self.assertNotIn("expected", joined.lower())

    def test_plan_without_constraints_adds_no_rules(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng, sid = _run(Path(tmp), ctx=True, with_constraints=False)
            sess = eng.session(sid)
            ctx_ev = next(e["payload"] for e in sess.ledger.events
                          if e["type"] == "context.assembled")
            blob = sess.artifacts.get(ctx_ev["ctx_ref"])
            self.assertEqual(_rule_cards(blob), [],
                             "计划没写约束，装配单不许偷偷加默认")
            opened = next(e["payload"] for e in sess.ledger.events
                          if e["type"] == "session.opened")
            self.assertEqual(opened["constraints"], [])
            for request in _FinalProvider.CAPTURED:
                self.assertNotIn("rules", request)
                self.assertNotIn("【本步约束】", request.get("charter", ""))

    def test_session_opened_constraints_match_assembly(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng, sid = _run(Path(tmp), ctx=True)
            sess = eng.session(sid)
            opened = next(e["payload"] for e in sess.ledger.events
                          if e["type"] == "session.opened")
            ctx_ev = next(e["payload"] for e in sess.ledger.events
                          if e["type"] == "context.assembled")
            blob = sess.artifacts.get(ctx_ev["ctx_ref"])
            assembled = [c["id"][len("rule:"):] for c in _rule_cards(blob)]
            self.assertEqual(opened["constraints"], assembled)
            self.assertEqual(opened["constraints"], ["brevity", "step-budget"])

    def test_plan_toml_matches_engine_fallback(self):
        constraints, _agent = _real_constraints()
        fallback = [{"id": c["id"], "text": c["text"]}
                    for c in PREFLIGHT_PLAN["constraints"]]
        self.assertEqual(constraints, fallback,
                         "数据件与代码兜底两份约束必须逐条一致")


if __name__ == "__main__":
    unittest.main()

"""批 12：测试也是上下文——失败测试源码直接注入开臂上下文。

覆盖四件事：
  一 preflight 从失败帧里挑**最内层测试侧帧**，用 AST 切出那**一个**测试函数的
     完整源码（12 行）＋断言失败段；同文件里别的测试函数一个字都不许带；
  二 开臂（ctx=True）装配单里出现 `kind=tool-result`／`source=preflight:run_tests`
     的小节（id=`test:<symbol>`），内容含测试源码，且总长 ≤2500 字；
  三 不开臂（ctx=False）不出现该小节、请求里也没有证据；
  四 负例：没有失败测试帧（测试全绿）时 `test_evidence` 为空，不注入、不崩。
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime import context as ctxmod  # noqa: E402
from sihruntime.devices import (  # noqa: E402
    extract_test_evidence, preflight, run_tests)
from sihruntime.engine import Engine  # noqa: E402
from sihruntime.providers import PROVIDERS, _final  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

# 测试函数恰好 12 行（含 def 行）；断言故意写错，pytest 会给出 E 段。
TEST_SOURCE = (
    "from pkg.mod import normalize\n"
    "\n"
    "\n"
    "def test_trim_spaces():\n"
    "    cases = [\n"
    "        (\"  a  \", \"a\"),\n"
    "        (\" b\", \"b\"),\n"
    "        (\"c \", \"c\"),\n"
    "        (\"  d  \", \"d\"),\n"
    "        (\" e \", \"e\"),\n"
    "    ]\n"
    "    for got, want in cases:\n"
    "        assert normalize(got) == want\n"
    "    more = [(\"  f  \", \"f\")]\n"
    "    assert normalize(\"  x  \") == \"y\"\n"
    "\n"
    "\n"
    "def test_other_marker():\n"
    "    assert normalize(\" z \") == \"z\"\n"
)

PASSING_TEST_SOURCE = (
    "from pkg.mod import normalize\n"
    "\n"
    "\n"
    "def test_other_marker():\n"
    "    assert normalize(\" z \") == \"z\"\n"
)


def _make_repo(tmp: Path, passing: bool = False) -> Path:
    repo = tmp / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "test").mkdir()
    (repo / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (repo / "pkg" / "mod.py").write_text(
        "def normalize(text):\n    return text.strip()\n", encoding="utf-8")
    (repo / "test" / "test_x.py").write_text(
        PASSING_TEST_SOURCE if passing else TEST_SOURCE, encoding="utf-8")
    return repo


class RunTestsFailureExcerpt(unittest.TestCase):
    """失败回灌增强（P1 族，2026-11-18）：run_tests fail 时**一律**附断言失败段。

    第七场实证（pylint-6506 两局盲修）：summary 只有末 5 行短摘要，断言原文
    （「usage 进 stderr」等行为契约）在更早的输出段，工人看不见断言原文就盲修。
    excerpt=True（预检面）行为照旧。"""

    def test_failed_run_carries_failure_excerpt(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_repo(Path(tmp))
            result = run_tests(repo)
            self.assertFalse(result["passed"])
            fe = result.get("failure_excerpt") or ""
            self.assertIn("AssertionError", fe)
            self.assertLessEqual(len(fe.splitlines()), 160)

    def test_passed_run_has_no_excerpt(self):
        """测试全绿 → 不带 failure_excerpt（不变胖）。"""
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_repo(Path(tmp), passing=True)
            result = run_tests(repo)
            self.assertTrue(result["passed"])
            self.assertNotIn("failure_excerpt", result)


class PreflightTestEvidence(unittest.TestCase):
    def test_only_the_failing_test_function_and_its_assertion(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_repo(Path(tmp))
            result = preflight(repo)
            self.assertFalse(result["passed"])
            te = result["test_evidence"]
            self.assertEqual(te["path"], "test/test_x.py")
            self.assertEqual(te["symbol"], "test_trim_spaces")
            self.assertEqual(te["span"], {"start": 4, "end": 15})
            self.assertEqual(te["span"]["end"] - te["span"]["start"] + 1, 12)
            source = te["source_text"]
            self.assertTrue(source.startswith("def test_trim_spaces():"), source)
            self.assertIn("assert normalize(\"  x  \") == \"y\"", source)
            self.assertIn("for got, want in cases:", source)
            # 安全约束：同文件别的测试一个字都不许带进来。
            self.assertNotIn("def test_other_marker", source)
            self.assertNotIn("test_other_marker", te["failure_excerpt"])
            # 断言失败段：pytest 的 E 段在，且只属于这一条测试。
            self.assertIn("AssertionError", te["failure_excerpt"])
            self.assertLessEqual(len(te["failure_excerpt"].splitlines()), 40)

    def test_excerpt_belongs_to_injected_test(self):
        """多测试同时红时，注入的源码与摘录必须说同一个测试（批 12 修正）。"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "test").mkdir()
            (root / "test" / "test_two.py").write_text(
                "def test_alpha():\n"
                "    assert 1 == 2\n"
                "\n"
                "\n"
                "def test_beta():\n"
                "    assert 3 == 4\n",
                encoding="utf-8")
            frames = [
                {"path": "test/test_two.py", "symbol": "test_alpha", "lineno": 2,
                 "selectable": False},
                {"path": "test/test_two.py", "symbol": "test_beta", "lineno": 6,
                 "selectable": False},
            ]
            # 摘录里只有 beta 的块（模拟「第一条失败块被裁掉」的真实情形）。
            excerpt = ("______________________ test_beta ______________________\n"
                       "    def test_beta():\n"
                       ">       assert 3 == 4\n"
                       "E       assert 3 == 4\n")
            te = extract_test_evidence(root, frames, excerpt)
            self.assertEqual(te["symbol"], "test_beta")
            self.assertIn("assert 3 == 4", te["source_text"])
            self.assertIn("test_beta", te["failure_excerpt"])
            self.assertNotIn("test_alpha", te["failure_excerpt"])

    def test_no_failing_test_frame_is_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_repo(Path(tmp), passing=True)
            result = preflight(repo)
            self.assertTrue(result["passed"])
            self.assertEqual(result["test_evidence"], {})
            # 纯静态入口同样不许崩，且空帧回空表。
            self.assertEqual(extract_test_evidence(repo, []), {})
            self.assertEqual(extract_test_evidence(repo, [{"path": "pkg/mod.py",
                                                           "lineno": 2,
                                                           "selectable": True}]),
                             {})


class _CaptureProvider:
    """不收工具、直接交卷：只为把装配后的 request 抓下来。"""

    CAPTURED: list[dict] = []

    def complete(self, request: dict) -> dict:
        _CaptureProvider.CAPTURED.append(request)
        return _final("交卷")


PROVIDERS["test-b12-capture"] = _CaptureProvider


def _write_policy(tmp: Path) -> tuple[Path, Path]:
    agents = tmp / "agents.toml"
    agents.write_text(
        "[agent.preflight]\n"
        'charter = "零模型预检工"\n'
        'provider = "scripted-writer"\n'
        'model = "demo"\n'
        'tools = ["preflight"]\n'
        "budget = { calls = 2, tokens = 100, context_tokens = 1000 }\n"
        "max_turns = 1\n\n"
        "[agent.writer]\n"
        'charter = "写手：按失败测试与定位卡调查。"\n'
        'provider = "test-b12-capture"\n'
        'model = "demo"\n'
        'tools = ["read_file"]\n'
        "budget = { calls = 5, tokens = 10000, context_tokens = 8000 }\n"
        "max_turns = 1\n",
        encoding="utf-8")
    plan = tmp / "plan.toml"
    plan.write_text(
        "[plan.p]\n"
        'description = "批 12 测试证据链路"\n\n'
        "[[plan.p.step]]\n"
        'id = "preflight"\n'
        'agent = "preflight"\n'
        'tool = "preflight"\n'
        "needs = []\n\n"
        "[[plan.p.step]]\n"
        'id = "investigate"\n'
        'agent = "writer"\n'
        'needs = ["preflight"]\n',
        encoding="utf-8")
    return agents, plan


def _of(sess, kind: str) -> list[dict]:
    return [e["payload"] for e in sess.ledger.events if e["type"] == kind]


class EngineTestEvidenceInject(unittest.TestCase):
    def _run(self, tmp: Path, repo: Path, ctx: bool) -> tuple[Engine, str]:
        agents, plan = _write_policy(tmp)
        _CaptureProvider.CAPTURED.clear()
        eng = Engine(tmp / "run", agents_path=agents, plans_path=plan,
                     demo_src=repo)
        sid = eng.create("修 normalize 的空格处理", plan_id="p", arm="C", ctx=ctx)
        return eng, sid

    def test_open_arm_gets_tool_result_section_with_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sid = self._run(tmp, _make_repo(tmp), ctx=True)
            st = eng.state(sid)
            sess = eng.session(sid)
            self.assertEqual(st["done"], "completed")

            # 账上只留引用：{path, symbol, span, artifact}，正文进物件库。
            required = _of(sess, "evidence.required")[0]
            te = required["test_evidence"]
            self.assertEqual(set(te), {"path", "symbol", "span", "artifact"})
            self.assertEqual(te["symbol"], "test_trim_spaces")
            self.assertTrue(te["artifact"].startswith("artifact:"))

            # 装配单（plan 原文）里的小节：kind=tool-result、source=preflight:run_tests。
            ctx_ev = _of(sess, "context.assembled")[0]
            plan_obj = sess.artifacts.get(ctx_ev["plan_ref"])
            secs = [s for s in plan_obj["section"]
                    if s.get("kind") == "tool-result"
                    and s.get("source") == "preflight:run_tests"]
            self.assertEqual(len(secs), 1, plan_obj["section"])
            sec = secs[0]
            self.assertEqual(sec["id"], "test:test_trim_spaces")
            self.assertEqual(sec["serves"], "task")
            text = json.loads(sec["content"])
            self.assertIn("def test_trim_spaces():", text)
            self.assertIn("assert normalize", text)
            self.assertIn("AssertionError", text)
            self.assertNotIn("def test_other_marker", text)
            self.assertLessEqual(len(text), ctxmod.TEST_EVIDENCE_LIMIT)

            # 装配结果里真的装了这一节（没被丢）。
            blob = sess.artifacts.get(ctx_ev["ctx_ref"])
            kept = [s for s in blob["sections"] if s["id"] == "test:test_trim_spaces"]
            self.assertEqual(len(kept), 1, blob["sections"])
            self.assertEqual(kept[0]["kind"], "tool-result")

            # 模型侧：证据以工具结果的形进了请求（渲染器只认 history）。
            req = _CaptureProvider.CAPTURED[-1]
            self.assertEqual(req["test_evidence"]["symbol"], "test_trim_spaces")
            self.assertEqual(req["test_evidence"]["artifact"], te["artifact"])
            last = req["history"][-1]
            self.assertEqual(last["tool"], "preflight:run_tests")
            self.assertIn("def test_trim_spaces():", last["result"]["text"])
            self.assertIn("AssertionError", last["result"]["text"])
            self.assertTrue(eng.replay(sid)["ok"], eng.replay(sid)["problems"])

    def test_closed_arm_has_no_test_section(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sid = self._run(tmp, _make_repo(tmp), ctx=False)
            sess = eng.session(sid)
            self.assertEqual(_of(sess, "evidence.required")[0]["test_evidence"]["symbol"],
                             "test_trim_spaces")
            self.assertEqual(_of(sess, "context.assembled"), [])
            req = _CaptureProvider.CAPTURED[-1]
            self.assertNotIn("test_evidence", req)
            self.assertFalse(any(h.get("tool") == "preflight:run_tests"
                                 for h in req.get("history", [])))
            self.assertEqual(eng.state(sid)["done"], "completed")

    def test_passing_tests_inject_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sid = self._run(tmp, _make_repo(tmp, passing=True), ctx=True)
            st = eng.state(sid)
            sess = eng.session(sid)
            self.assertEqual(st["done"], "completed")
            self.assertEqual(_of(sess, "evidence.required")[0]["test_evidence"], {})

            ctx_ev = _of(sess, "context.assembled")[0]
            plan_obj = sess.artifacts.get(ctx_ev["plan_ref"])
            self.assertFalse([s for s in plan_obj["section"]
                              if s.get("kind") == "tool-result"])
            req = _CaptureProvider.CAPTURED[-1]
            self.assertNotIn("test_evidence", req)
            self.assertTrue(eng.replay(sid)["ok"], eng.replay(sid)["problems"])


if __name__ == "__main__":
    unittest.main()

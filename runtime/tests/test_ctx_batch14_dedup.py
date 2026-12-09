"""批 14（止血）：重复读判重——同一 path＋span 且文件没变，不再回全文。

覆盖六件事：
  一 同 path＋span 读两次 → 第二次是短提示（不含正文第一行代码），账上
     `evidence.read{repeated:true}`、`tool.returned.summary.repeated:true`；
  二 同一 span 但两次之间文件被改（sha 变）→ 第二次仍给全文；
  三 不同 span → 全文；
  四 短提示 token 数 ≤120（`context.section_tokens` 同口径估计）；
  五 首次读的行为一字不变（全文、不带 repeated）；
  六 夹具仓上完整跑 preflight→写手→交卷，定位卡与测试证据注入照旧。
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime import context as ctxmod  # noqa: E402
from sihruntime.engine import Engine  # noqa: E402
from sihruntime.providers import PROVIDERS, _final, _tool  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

SOURCE = (
    "def value():\n"            # 1
    "    raise ValueError('boom')\n"  # 2
    "\n"                        # 3
    "def helper():\n"           # 4
    "    return 1\n"             # 5
    "\n"                        # 6
    "CONSTANT = 7\n"            # 7
    "\n"                        # 8
    "def tail():\n"             # 9
    "    return CONSTANT\n"     # 10
)

CHANGED_SOURCE = SOURCE.replace("raise ValueError('boom')",
                                "return 0  # 改过了")


def _make_repo(tmp: Path) -> Path:
    repo = tmp / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "x.py").write_text(SOURCE, encoding="utf-8")
    return repo


def _make_preflight_repo(tmp: Path) -> Path:
    """预检用的失败仓：pytest 真跑，失败帧指向 test/test_x.py。"""
    repo = tmp / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "test").mkdir()
    (repo / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (repo / "pkg" / "mod.py").write_text(
        "def normalize(text):\n    return text.strip()\n", encoding="utf-8")
    (repo / "test" / "test_x.py").write_text(
        "from pkg.mod import normalize\n"
        "\n"
        "\n"
        "def test_trim_spaces():\n"
        "    assert normalize(' x ') == 'y'\n",
        encoding="utf-8")
    return repo


def _write_policy(tmp: Path, provider: str, with_preflight: bool = False) -> tuple[Path, Path]:
    rows = []
    plan_steps = []
    if with_preflight:
        rows.append(
            "[agent.preflight]\n"
            'charter = "零模型预检工"\n'
            'provider = "scripted-writer"\n'
            'model = "demo"\n'
            'tools = ["preflight"]\n'
            "budget = { calls = 2, tokens = 100, context_tokens = 1000 }\n"
            "max_turns = 1\n")
        plan_steps.append(
            "[[plan.p.step]]\n"
            'id = "preflight"\n'
            'agent = "preflight"\n'
            'tool = "preflight"\n'
            "needs = []\n")
    rows.append(
        "[agent.writer]\n"
        'charter = "测试写手：读材料、交卷。"\n'
        f'provider = "{provider}"\n'
        'model = "demo"\n'
        'tools = ["read_file"]\n'
        "budget = { calls = 12, tokens = 200000, context_tokens = 32000 }\n"
        "max_turns = 6\n")
    plan_steps.append(
        "[[plan.p.step]]\n"
        'id = "investigate"\n'
        'agent = "writer"\n'
        + ('needs = ["preflight"]\n' if with_preflight else "needs = []\n"))
    agents = tmp / "agents.toml"
    agents.write_text("\n".join(rows), encoding="utf-8")
    plan = tmp / "plan.toml"
    plan.write_text(
        "[plan.p]\n"
        'description = "批 14 判重夹具"\n\n' + "\n".join(plan_steps),
        encoding="utf-8")
    return agents, plan


def _evidence_reads(sess) -> list[dict]:
    return [e["payload"] for e in sess.ledger.events
            if e["type"] == "evidence.read"]


def _tool_returned(sess) -> list[dict]:
    return [e["payload"] for e in sess.ledger.events
            if e["type"] == "tool.returned"]


class _RepeatReader:
    """同一 path＋span 连读两次，然后交卷。"""

    def complete(self, request: dict) -> dict:
        reads = [h for h in (request.get("history") or [])
                 if h.get("tool") == "read_file"]
        if len(reads) < 2:
            return _tool("read_file", {"path": "src/x.py", "start": 1, "end": 5})
        return _final("读过了，交卷")


class _ChangedReader:
    """第一次读后把文件改掉，第二次读同一段 → 必须看到新全文。"""

    WORK: Path | None = None

    def complete(self, request: dict) -> dict:
        reads = [h for h in (request.get("history") or [])
                 if h.get("tool") == "read_file"]
        if not reads:
            return _tool("read_file", {"path": "src/x.py", "start": 1, "end": 5})
        if len(reads) == 1:
            assert self.WORK is not None
            (self.WORK / "src" / "x.py").write_text(CHANGED_SOURCE, encoding="utf-8")
            return _tool("read_file", {"path": "src/x.py", "start": 1, "end": 5})
        return _final("改过之后看的是新内容")


class _OtherSpanReader:
    """第二次换一段（6-9）→ 必须给全文。"""

    def complete(self, request: dict) -> dict:
        reads = [h for h in (request.get("history") or [])
                 if h.get("tool") == "read_file"]
        if not reads:
            return _tool("read_file", {"path": "src/x.py", "start": 1, "end": 5})
        if len(reads) == 1:
            return _tool("read_file", {"path": "src/x.py", "start": 6, "end": 9})
        return _final("换段读过，交卷")


PROVIDERS["test-b14-repeat"] = _RepeatReader
PROVIDERS["test-b14-changed"] = _ChangedReader
PROVIDERS["test-b14-other-span"] = _OtherSpanReader


class _WorkPathEngine(Engine):
    """把会话工作树在每轮推进前交给 _ChangedReader（改文件用）。"""

    def advance(self, sid: str, max_steps: int = 40) -> dict:
        _ChangedReader.WORK = self.session(sid).work
        return super().advance(sid, max_steps)


class DedupRead(unittest.TestCase):
    def test_same_span_twice_returns_short_notice(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            repo = _make_repo(tmp)
            agents, plan = _write_policy(tmp, "test-b14-repeat")
            eng = Engine(tmp / "run", agents_path=agents, plans_path=plan,
                         demo_src=repo)
            sid = eng.create("修 src/x.py", plan_id="p", arm="C", ctx=False)
            st = eng.state(sid)
            sess = eng.session(sid)
            self.assertEqual(st["done"], "completed")
            self.assertEqual([e["payload"] for e in sess.ledger.events
                              if e["type"] == "task.failed"], [])

            reads = _evidence_reads(sess)
            self.assertEqual(len(reads), 2, reads)
            self.assertFalse(reads[0].get("repeated"), reads[0])
            self.assertTrue(reads[1].get("repeated"), reads[1])

            returned = _tool_returned(sess)
            self.assertEqual(len(returned), 2, returned)
            self.assertTrue(returned[1]["summary"].get("repeated"))
            self.assertEqual(returned[1]["summary"]["path"], "src/x.py")
            self.assertLess(returned[1]["summary"]["bytes"], 400)

            second = sess.artifacts.get(returned[1]["out_hash"])
            self.assertIn("【已读过】src/x.py 1-5", second["text"])
            self.assertIn("文件未改", second["text"])
            self.assertNotIn("raise ValueError", second["text"])
            self.assertNotIn("def value():", second["text"])
            # 短提示 token 数 ≤120（同装配器口径：4 字≈1 token）。
            self.assertLessEqual(ctxmod.section_tokens(second["text"]), 120)
            self.assertLessEqual(ctxmod.section_tokens(second["text"]),
                                 ctxmod.est_tokens(second["text"]))
            # 首次读行为一字不变：全文仍在。
            first = sess.artifacts.get(returned[0]["out_hash"])
            self.assertIn("raise ValueError", first["text"])

    def test_changed_file_gives_full_text_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            repo = _make_repo(tmp)
            agents, plan = _write_policy(tmp, "test-b14-changed")
            eng = _WorkPathEngine(tmp / "run", agents_path=agents, plans_path=plan,
                                  demo_src=repo)
            sid = eng.create("修 src/x.py", plan_id="p", arm="C", ctx=False)
            sess = eng.session(sid)
            st = eng.state(sid)
            self.assertEqual(st["done"], "completed")
            reads = _evidence_reads(sess)
            self.assertEqual(len(reads), 2, reads)
            self.assertFalse(reads[1].get("repeated"), reads[1])
            returned = _tool_returned(sess)
            second = sess.artifacts.get(returned[1]["out_hash"])
            self.assertIn("改过了", second["text"])
            self.assertNotIn("【已读过】", second["text"])

    def test_different_span_gives_full_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            repo = _make_repo(tmp)
            agents, plan = _write_policy(tmp, "test-b14-other-span")
            eng = Engine(tmp / "run", agents_path=agents, plans_path=plan,
                         demo_src=repo)
            sid = eng.create("修 src/x.py", plan_id="p", arm="C", ctx=False)
            sess = eng.session(sid)
            self.assertEqual(eng.state(sid)["done"], "completed")
            reads = _evidence_reads(sess)
            self.assertEqual(len(reads), 2, reads)
            self.assertFalse(reads[1].get("repeated"), reads[1])
            returned = _tool_returned(sess)
            second = sess.artifacts.get(returned[1]["out_hash"])
            self.assertIn("CONSTANT = 7", second["text"])   # 6-9 段
            self.assertNotIn("def value():", second["text"])  # 1-5 段不再重复
            self.assertNotIn("【已读过】", second["text"])

    def test_notice_budget_under_120_tokens(self):
        """最坏形状（长路径）：短提示仍 ≤120 token。"""
        notice = Engine._repeat_notice("a/" + "x" * 70 + ".py", 240, 310,
                                       {"turn": 7}, "0123456789abcdef")
        self.assertLessEqual(ctxmod.section_tokens(notice), 120)


class _CardReader:
    """预检后按定位卡读一次，然后交卷（不重复读）。"""

    CAPTURED: list[dict] = []

    def complete(self, request: dict) -> dict:
        hist = request.get("history") or []
        _CardReader.CAPTURED.append({
            "locator": request.get("locator"),
            "tools": [h.get("tool") for h in hist],
            "test_evidence": request.get("test_evidence"),
            "test_text": next((str((h.get("result") or {}).get("text", ""))
                               for h in hist
                               if h.get("tool") == "preflight:run_tests"), ""),
        })
        reads = [h for h in hist if h.get("tool") == "read_file"]
        if not reads:
            text = (request.get("locator") or {}).get("text", "")
            path = text.split(":", 1)[0] if ":" in text else "test/test_x.py"
            return _tool("read_file", {"path": path, "start": 1, "end": 5})
        return _final("按卡读完，交卷")


PROVIDERS["test-b14-card"] = _CardReader


class PreflightStillIntact(unittest.TestCase):
    def test_full_pipeline_card_and_test_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            repo = _make_preflight_repo(tmp)
            agents, plan = _write_policy(tmp, "test-b14-card", with_preflight=True)
            _CardReader.CAPTURED.clear()
            eng = Engine(tmp / "run", agents_path=agents, plans_path=plan,
                         demo_src=repo)
            sid = eng.create("修 normalize", plan_id="p", arm="C", ctx=True)
            st = eng.state(sid)
            sess = eng.session(sid)
            self.assertEqual(st["done"], "completed")
            self.assertEqual([e["payload"] for e in sess.ledger.events
                              if e["type"] == "task.failed"], [])
            self.assertEqual([e["payload"] for e in sess.ledger.events
                              if e["type"] == "final.rejected"], [])

            # 判重不许误伤：这条链路全是首次读，账上不该有 repeated。
            reads = _evidence_reads(sess)
            self.assertTrue(reads)
            self.assertFalse(any(p.get("repeated") for p in reads), reads)

            ctx_ev = [e["payload"] for e in sess.ledger.events
                      if e["type"] == "context.assembled"][0]
            blob = sess.artifacts.get(ctx_ev["ctx_ref"])
            kinds = [s["kind"] for s in blob["sections"]]
            self.assertIn("locator", kinds)
            test_secs = [s for s in blob["sections"]
                         if s["kind"] == "tool-result"
                         and str(s.get("id", "")).startswith("test:")]
            self.assertTrue(test_secs, blob["sections"])
            # 测试证据真的进了写手请求（同一节被装配时）。
            injected = [r for r in _CardReader.CAPTURED if r["test_text"]]
            self.assertTrue(injected, _CardReader.CAPTURED)
            self.assertIn("test_trim_spaces", injected[-1]["test_text"])
            self.assertIn("normalize(' x ')", injected[-1]["test_text"])
            # 写手真的拿到了定位卡。
            self.assertTrue([r for r in _CardReader.CAPTURED if r["locator"]])


if __name__ == "__main__":
    unittest.main()

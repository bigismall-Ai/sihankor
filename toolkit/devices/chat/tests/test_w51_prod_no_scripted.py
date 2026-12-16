"""test_w51_prod_no_scripted —— R12/R17 生产禁剧本：降级拆解席不得拆解、点名路径须一致。

离线：桩拆解席（剧本演员不联网）、临时根。
覆盖点：生产档 ScriptedDecomposer 顶位 ⇒ 零锚点零计划、只出 decompose-degraded 答问卡；
用户点名 out.md 而计划落 src/main.js ⇒ target-mismatch 停；零 task.started/零 file；
负例：真项目根＋具体文件不误拦。
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import _wake_stub

_wake_stub.ensure()

# 隔离：会话账的意图侧账不许落到仓内 core/law（每次测试进程用临时账位）
import atexit as _atexit
import os as _os
import tempfile as _tf

_IE_TMP = _tf.TemporaryDirectory()
_atexit.register(_IE_TMP.cleanup)
_os.environ["SIH_INTENT_EVENTS"] = _os.path.join(_IE_TMP.name, "intent-events.ndjson")

import chat_entry as ce


class _Sess:
    def __init__(self) -> None:
        self.events: list[dict] = []

    def append(self, type_, payload):
        ev = {"type": type_, "payload": payload}
        self.events.append(ev)
        return ev


def _evs(sess, type_, pred=None):
    return [p for p in (e["payload"] for e in sess.events if e["type"] == type_)
            if pred is None or pred(p)]


def _need(obj, name, hint=""):
    got = getattr(obj, name, None)
    if got is None:
        raise AssertionError("接口缺口（方案要求、当前树未实现）：%s.%s —— %s"
                             % (getattr(obj, "__name__", obj), name, hint))
    return got


class _Decomp:
    name = "桩拆解席"

    def __init__(self, items):
        self.items = items

    def decompose(self, intent):
        return [dict(x) for x in self.items]


class W51ProdNoScripted(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.root = self.tmp / "root"
        self.root.mkdir(parents=True)

    def tearDown(self):
        self._tmp.cleanup()

    def _engine(self, seat, answer=None):
        sess = ce.Session(self.tmp / "s" / "chat-session.ndjson")
        return ce.ChatEngine(sess, seat, lambda _m: None, root=self.root, workspace="ws",
                             live=False, answerer=answer, mode="guided"), sess

    def test_01_prod_scripted_refuses_to_decompose(self):
        try:
            seat = ce.DecomposerSeat(ce.ScriptedDecomposer(), ce.ScriptedDecomposer(),
                                     lambda _n: None, fixture_ok=False)
        except TypeError as e:
            self.fail("接口缺口（方案要求）：DecomposerSeat 缺 fixture_ok 形参 —— %s" % e)
        eng, sess = self._engine(seat)
        eng.submit_text("帮我写一份周报，存到 reports/周报.md")
        self.assertEqual([], _evs(sess, "anchor.derived"), "生产降级剧本席零锚点")
        self.assertEqual([], _evs(sess, "plan.built"), "零计划")
        q = _evs(sess, "query.answered", lambda p: p.get("kind") == "decompose-degraded")
        self.assertTrue(q, "只出 decompose-degraded 答问卡（既有 kind 值）")

    def test_02_named_target_mismatch_stops_before_plan(self):
        seat = ce.DecomposerSeat(_Decomp([{"text": "给前端加页面", "target": "src/main.js",
                                           "tau": "code"}]),
                                 _Decomp([]), lambda _n: None)
        eng, sess = self._engine(seat)
        eng.submit_text("把 out.md 当成页面说明，照着给前端加一页")
        self.assertEqual("anchor-edit", ce.ui_state(sess.events))
        eng.plan_build()
        self.assertEqual([], _evs(sess, "task.started"), "点名路径不一致须在建计划前停")
        q = _evs(sess, "query.answered", lambda p: p.get("kind") == "target-mismatch")
        self.assertTrue(q, "应出 target-mismatch 停手问")
        self.assertFalse((self.root / "src/main.js").exists(), "零文件")

    def test_03_no_scripted_accept_anywhere(self):
        seat = ce.DecomposerSeat(ce.ScriptedDecomposer(), ce.ScriptedDecomposer(),
                                 lambda _n: None, fixture_ok=False)
        eng, sess = self._engine(seat)
        eng.submit_text("帮我写一份周报")
        self.assertEqual([p for p in _evs(sess, "task.done") if p.get("verdict") == "accept"], [],
                         "生产链零剧本 accept")
        self.assertFalse([p for p in _evs(sess, "edit.proposed") if p.get("via") == "scripted"])

    def test_04_negative_real_project_file_decomposes(self):
        (self.root / "pyproject.toml").write_text("[project]\nname='x'\n", encoding="utf-8")
        (self.root / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
        seat = ce.DecomposerSeat(_Decomp([{"text": "改 add 为乘法", "target": "calc.py",
                                           "tau": "code"}]), _Decomp([]), lambda _n: None)
        eng, sess = self._engine(seat)
        eng.submit_text("把 calc.py 的 add 改成乘法")
        self.assertTrue(_evs(sess, "anchor.derived"), "真项目＋具体文件不误拦")
        self.assertFalse(_evs(sess, "query.answered",
                              lambda p: p.get("kind") in ("decompose-degraded", "target-mismatch")))

    def test_05_submit_request_structured_face(self):
        self.assertTrue(hasattr(ce.ChatEngine, "submit_request"),
                        "接口缺口（方案要求）：ChatEngine.submit_request（R37 结构化结果）")


if __name__ == "__main__":
    unittest.main()

"""test_w59_forward_existing —— R48 已有文件走只读交付/转发（判 question、不建任务、不改字节）。

离线：桩拆解席／桩答问面；临时根。
覆盖点：forward_request 判据（转发动词∧根内文件 token∧无写动词∧不含 URL）；命中 ⇒
intent.routed{kind:question,via:rule}、零 anchor/plan/task/edit、query.answered{kind:forward,
files:[…]}；文件不在 ⇒ files:[] 并答“不在”；越根/保护面 ⇒ 零 files 并明确拒绝。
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
import chat_worker as cw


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

    def decompose(self, intent):
        return [{"text": "把 hello.md 改成你好", "target": "hello.md", "tau": "doc"}]


class _Ans:
    face_root = None

    def answer(self, question, *a, **k):
        return "（桩答）"


def _engine(tmp: Path, root: Path):
    sess = ce.Session(tmp / "s" / "chat-session.ndjson")
    seat = ce.DecomposerSeat(_Decomp(), _Decomp(), lambda _n: None)
    return ce.ChatEngine(sess, seat, lambda _m: None, root=root, workspace="ws",
                         live=False, answerer=_Ans(), mode="guided"), sess


class W59ForwardExisting(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.root = self.tmp / "root"
        (self.root / "reports").mkdir(parents=True)
        (self.root / "reports" / "进度.md").write_text("本周完成登录联调。\n", encoding="utf-8")
        (self.root / "tests").mkdir()
        (self.root / "tests" / "x.md").write_text("测试说明。\n", encoding="utf-8")
        self.before = (self.root / "reports" / "进度.md").read_bytes()

    def tearDown(self):
        self._tmp.cleanup()

    def test_01_forward_judge_cases(self):
        fn = _need(ce, "forward_request", "R48 转发/展示判据")
        self.assertTrue(fn("帮我把 reports/进度.md 发到群里给我看看"), "r15 D 原句应命中")
        self.assertTrue(fn("把 reports/进度.md 给我看一下"))
        self.assertFalse(fn("读一下 reports/进度.md 整理成 notes/sum.md"), "带写动词不判转发")
        self.assertFalse(fn("把 reports/进度.md 删掉"), "删除不判转发")
        self.assertFalse(fn("把 https://example.com/x.md 发给我"), "URL 不判转发")

    def test_02_forward_existing_routes_question(self):
        eng, sess = _engine(self.tmp, self.root)
        eng.submit_text("帮我把 reports/进度.md 发到群里给我看看")
        routed = _evs(sess, "intent.routed")
        self.assertEqual("question", routed[-1].get("kind"))
        self.assertEqual("rule", routed[-1].get("via"))
        self.assertEqual([], _evs(sess, "anchor.derived"))
        self.assertEqual([], _evs(sess, "plan.built"))
        self.assertEqual([], _evs(sess, "task.started"))
        self.assertEqual([], _evs(sess, "edit.proposed"))
        self.assertEqual([], _evs(sess, "edit.executed"))
        q = _evs(sess, "query.answered", lambda p: p.get("kind") == "forward")
        self.assertTrue(q, "转发走 query.answered{kind:forward}")
        self.assertEqual(["reports/进度.md"], q[-1].get("files"))
        self.assertEqual(self.before, (self.root / "reports/进度.md").read_bytes(),
                         "源件字节不变")
        self.assertIsNone(cw.delivery_data(list(sess.events)), "转发不出交付数据")
        self.assertEqual("answered", ce.ui_state(sess.events))

    def test_03_forward_missing_file(self):
        eng, sess = _engine(self.tmp, self.root)
        eng.submit_text("把 reports/不存在.md 发给我看看")
        q = _evs(sess, "query.answered", lambda p: p.get("kind") == "forward")
        self.assertTrue(q)
        self.assertEqual([], q[-1].get("files"), "文件不在 ⇒ files:[]")
        self.assertIn("不在", str(q[-1].get("answer", "")), "须答“文件不在/不能发”")

    def test_04_forward_out_of_root_refused(self):
        eng, sess = _engine(self.tmp, self.root)
        for bad in ("/tmp/x.md", "../x.md", "~/x.md"):
            eng.submit_text("把 %s 发给我看看" % bad)
        qs = _evs(sess, "query.answered", lambda p: p.get("kind") == "forward")
        self.assertTrue(qs)
        for q in qs:
            self.assertEqual([], q.get("files"), "越根 ⇒ 零 files：%r" % q)
        self.assertTrue(any("当前工作目录" in str(q.get("answer", "")) for q in qs),
                        "须明确只能发根内文件")

    def test_05_protected_prefix_refused(self):
        eng, sess = _engine(self.tmp, self.root)
        eng.submit_text("把 tests/x.md 发给我看看")
        q = _evs(sess, "query.answered", lambda p: p.get("kind") == "forward")
        self.assertTrue(q)
        self.assertEqual([], q[-1].get("files"), "保护面不转")


if __name__ == "__main__":
    unittest.main()

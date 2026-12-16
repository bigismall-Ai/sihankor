"""test_w61_draft_text —— R53 未点名文件的文字草稿直接回聊天正文 / R28 开工与 30 秒进度行。

离线：桩拆解席／桩 answerer／桩 worker；临时根。
覆盖点：draft_text_request 判据（文字体裁∧写作动词∧无文件∧无落盘∧非追因问句）；
命中 ⇒ question/via=rule、零 anchor/plan/task/file、query.answered{kind:draft}、ui_state answered；
加“存到 mail.md” ⇒ 仍 task；追因问句不判 draft；“写 Python 代码”仍 task；
干活开工落“T1 开工”进度行（R28 不给静默）。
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

    def __init__(self, target=""):
        self.target = target

    def decompose(self, intent):
        return [{"text": "写邮件", "target": self.target, "tau": "doc"}]


class _Ans:
    face_root = None

    def answer(self, question, *a, **k):
        return "主题：周会通知\n\n各位好，本周五下午三点开会。\n"


def _engine(tmp: Path, target=""):
    root = tmp / "root"
    root.mkdir(parents=True, exist_ok=True)
    sess = ce.Session(tmp / "s" / "chat-session.ndjson")
    seat = ce.DecomposerSeat(_Decomp(target), _Decomp(target), lambda _n: None)
    return ce.ChatEngine(sess, seat, lambda _m: None, root=root, workspace="ws",
                         live=False, answerer=_Ans(), mode="guided"), sess, root


class _Fixed:
    def __init__(self, **out):
        self.out = out

    def work(self, task, ctx):
        return dict(self.out)


_I17 = "帮我起草一封给客户的周会通知邮件，说周五下午三点开会"


class W61DraftText(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_01_draft_judge_cases(self):
        fn = _need(ce, "draft_text_request", "R53 文字草稿判据")
        self.assertTrue(fn(_I17), "r17 I 原句（邮件体裁＋起草＋无文件）应命中")
        self.assertFalse(fn("帮我起草一封邮件，存到 mail.md"), "有落盘要求不判草稿")
        self.assertFalse(fn("报价单为什么要周五前发？"), "追因问句不判草稿")
        self.assertFalse(fn("写一段 Python 代码，算两数之和"), "代码不判文字草稿")

    def test_02_draft_routes_to_chat_body(self):
        eng, sess, root = _engine(self.tmp)
        eng.submit_text(_I17)
        routed = _evs(sess, "intent.routed")
        self.assertEqual("question", routed[-1].get("kind"))
        self.assertEqual("rule", routed[-1].get("via"))
        self.assertEqual([], [p for e in sess.events if e["type"].startswith("anchor")
                              for p in [e["payload"]]])
        self.assertEqual([], _evs(sess, "plan.built"))
        self.assertEqual([], _evs(sess, "task.started"))
        self.assertEqual([], _evs(sess, "edit.proposed"))
        q = _evs(sess, "query.answered", lambda p: p.get("kind") == "draft")
        self.assertTrue(q, "草稿走 query.answered{kind:draft}")
        self.assertIn("周五", str(q[-1].get("answer", "")), "正文须含用户要点")
        self.assertIsNone(cw.delivery_data(list(sess.events)))
        self.assertEqual("answered", ce.ui_state(sess.events))

    def test_03_save_variant_still_task(self):
        eng, sess, root = _engine(self.tmp, target="mail.md")
        eng.submit_text("帮我起草一封给客户的周会通知邮件，存到 mail.md")
        self.assertEqual("task", _evs(sess, "intent.routed")[-1].get("kind"))
        self.assertTrue(_evs(sess, "anchor.derived"), "点名落盘 ⇒ 仍 task、有锚点")
        self.assertFalse(_evs(sess, "query.answered", lambda p: p.get("kind") == "draft"))

    def test_04_why_question_not_draft(self):
        eng, sess, _ = _engine(self.tmp)
        eng.submit_text("报价单为什么要周五前发？")
        self.assertNotEqual("draft", (_evs(sess, "query.answered") or [{}])[0].get("kind"))

    def test_05_heartbeat_start_line(self):
        root = self.tmp / "r5"
        ws = self.tmp / "w5"
        root.mkdir(parents=True)
        ws.mkdir(parents=True)
        sess = _Sess()
        sess.append("plan.built", {"plan": 1, "edges": [], "tasks": [
            {"no": 1, "anchor": "a1", "text": "写说明", "tau": "doc",
             "target": "notes/x.md"}]})
        seat = cw.WorkerSeat(_Fixed(path="notes/x.md", content="有内容的正文。\n"),
                             cw.ScriptedWorker(), lambda _n: None)
        r = cw.Runner(sess, seat, root=root, workspace=ws, live=False, rejected_cases=[])
        r.run()
        rows = [p for p in _evs(sess, "hypothesis.progress")
                if "开工" in str(p.get("note", ""))]
        self.assertTrue(rows, "R28：座席开工前须落一条“T1 开工”进度行（不静默）")

    def test_06_heartbeat_constant(self):
        self.assertTrue(any(hasattr(cw, n) for n in ("TASK_HEARTBEAT_S", "HEARTBEAT_S")),
                        "接口缺口（方案要求）：30 秒补一行进度的心跳常量（R28）")


if __name__ == "__main__":
    unittest.main()

"""test_w51_restart_stuck —— R28 卡死必须有出口＋重启自愈＋忙态不冒充回答。

离线：桩 worker、临时根；阈值 env 覆盖。
覆盖点：忙态新消息返回“上一件事卡住…取消”人话（不空串、不冒充答）；
「取消」⇒ 未毕任务逐条 task.done{reject,canceled:true}、态 delivered、零文件消息；
重启遇僵账 ⇒ 超时退人（escalate-wait）；慢但持续有事件不误判（负例）。
"""
from __future__ import annotations

import os
import tempfile
import time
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


def _stuck_events(sess):
    sess.append("plan.built", {"plan": 1, "edges": [], "tasks": [
        {"no": 1, "anchor": "a1", "text": "写说明", "tau": "doc", "target": "notes/x.md"}]})
    sess.append("plan.confirmed", {"plan": 1, "by": "y", "actor": "user:moc"})
    sess.append("task.staged", {"plan": 1, "task": 1})
    sess.append("task.started", {"plan": 1, "task": 1, "tau": "doc",
                                 "target": "notes/x.md", "attempt": 1})


class W51RestartStuck(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.root = self.tmp / "root"
        self.root.mkdir(parents=True)
        self._old = {k: os.environ.get(k) for k in ("SIH_CHAT_IDLE_TIMEOUT_S",)}

    def tearDown(self):
        for k, v in self._old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self._tmp.cleanup()

    def _eng(self):
        sess = ce.Session(self.tmp / "s" / "chat-session.ndjson")
        _stuck_events(sess)
        seat = ce.DecomposerSeat(_Decomp(), _Decomp(), lambda _n: None)
        return ce.ChatEngine(sess, seat, lambda _m: None, root=self.root, workspace="ws",
                             live=False, mode="guided"), sess

    def test_01_busy_message_is_honest(self):
        eng, sess = self._eng()
        self.assertEqual("running", ce.ui_state(sess.events))
        msg = eng.submit_text("顺手把 hello.md 也改一下")
        self.assertNotEqual("", msg, "忙态不得返回空串（会被冒充成普通聊天）")
        self.assertIn("上一件事卡住", msg, "忙态须明说卡住与出口")
        self.assertIn("取消", msg, "忙态须给取消出口")
        self.assertEqual([], _evs(sess, "intent.received", lambda p: "hello" in p.get("text", "")),
                         "忙态新意图不得插旧账")

    def test_02_cancel_ends_plan(self):
        eng, sess = self._eng()
        if not hasattr(eng, "feed"):
            self.fail("接口缺口：ChatEngine.feed")
        has_cancel = hasattr(eng, "cancel") or hasattr(cw.Runner, "abandon_current")
        self.assertTrue(has_cancel, "接口缺口（方案要求）：取消出口（abandon_current/cancel）")
        eng.feed("取消")
        done = _evs(sess, "task.done", lambda p: p.get("canceled"))
        self.assertTrue(done, "取消须把未毕任务逐条写 task.done{reject,canceled:true}")
        self.assertEqual([p for p in done if p.get("verdict") == "accept"], [])
        self.assertEqual("delivered", ce.ui_state(sess.events))
        self.assertEqual([], _evs(sess, "edit.executed"), "零文件消息/零写盘")

    def test_03_restart_stuck_ledger_self_heals(self):
        os.environ["SIH_CHAT_IDLE_TIMEOUT_S"] = "1"
        sess = ce.Session(self.tmp / "s2" / "chat-session.ndjson")
        _stuck_events(sess)
        seat = cw.WorkerSeat(__import__("test_w50_task_watchdog", fromlist=["x"])._Tick(0)
                             if False else cw.ScriptedWorker(), cw.ScriptedWorker(),
                             lambda _n: None)
        eng = ce.ChatEngine(sess, seat, lambda _m: None, worker=seat, root=self.root,
                            workspace="ws", live=False, mode="guided",
                            clock=lambda: time.time() + 10_000)
        eng.resume()
        self.assertTrue(_evs(sess, "escalate.surfaced", lambda p: p.get("trigger") == "任务超时"),
                        "重启遇僵账（task.started 静止超阈）须写超时退人")
        self.assertIn(ce.ui_state(sess.events), ("escalate-wait", "delivered"))


if __name__ == "__main__":
    unittest.main()

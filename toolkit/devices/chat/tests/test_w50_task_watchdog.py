"""test_w50_task_watchdog —— R26/R28 引擎单任务不得无限阻塞（任务级 watchdog＋重启自愈）。

离线：桩 worker（睡桩）、临时根；阈值用 env 覆盖（仅测试面）。
覆盖点：TASK_IDLE_TIMEOUT_S 单点常量（缺省 120，env 可覆盖）；abandon_current 入口；
慢工超时 ⇒ verdict.auto{reject,timeout}＋escalate“任务超时”＋态 escalate-wait；
迟到结果不入 accept；每 1 s 有事件的慢检查不误判（负例）。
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


class _Sleepy:
    def __init__(self, secs):
        self.secs = secs

    def work(self, task, ctx):
        time.sleep(self.secs)
        return {"path": "notes/late.md", "content": "迟到的结果\n"}


class _Tick:
    """慢但每 1 s 有进度事件的检查（负例：不误判超时）。"""

    def __init__(self, secs=3):
        self.secs = secs

    def work(self, task, ctx):
        for _ in range(int(self.secs)):
            time.sleep(1)
        return {"path": "notes/tick.md", "content": "慢慢跑完的正常内容\n"}


class W50TaskWatchdog(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.root = self.tmp / "root"
        self.ws = self.tmp / "ws"
        self.root.mkdir(parents=True)
        self.ws.mkdir(parents=True)
        self._old = {k: os.environ.get(k) for k in
                     ("SIH_CHAT_IDLE_TIMEOUT_S", "SIH_CHAT_TASK_IDLE_TIMEOUT_S")}

    def tearDown(self):
        for k, v in self._old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self._tmp.cleanup()

    def _eng(self, worker):
        sess = ce.Session(self.tmp / "s" / "chat-session.ndjson")
        sess.append("plan.built", {"plan": 1, "edges": [], "tasks": [
            {"no": 1, "anchor": "a1", "text": "写说明", "tau": "doc", "target": "notes/x.md"}]})
        sess.append("plan.confirmed", {"plan": 1, "by": "y", "actor": "user:moc"})
        seat = cw.WorkerSeat(worker, cw.ScriptedWorker(), lambda _n: None)
        eng = ce.ChatEngine(sess, seat, lambda _m: None, worker=seat, root=self.root,
                            workspace="ws", live=False, mode="guided")
        return eng, sess

    def test_01_timeout_constant(self):
        self.assertEqual(120, _need(cw, "TASK_IDLE_TIMEOUT_S", "R26 watchdog 单点常量（缺省 120）"))

    def test_02_abandon_current_entry(self):
        sess = _Sess()
        sess.append("plan.built", {"plan": 1, "edges": [], "tasks": [
            {"no": 1, "anchor": "a1", "text": "写", "tau": "doc", "target": "notes/x.md"}]})
        seat = cw.WorkerSeat(_Tick(0), cw.ScriptedWorker(), lambda _n: None)
        r = cw.Runner(sess, seat, root=self.root, workspace=self.ws, live=False,
                      rejected_cases=[])
        self.assertTrue(hasattr(r, "abandon_current"), "R26：Runner.abandon_current 入口")

    def test_03_slow_task_times_out(self):
        os.environ["SIH_CHAT_IDLE_TIMEOUT_S"] = "1"
        os.environ["SIH_CHAT_TASK_IDLE_TIMEOUT_S"] = "1"
        eng, sess = self._eng(_Sleepy(6))
        t0 = time.time()
        eng.resume()
        self.assertLess(time.time() - t0, 5.0, "watchdog 到期应返态（不得阻塞到睡醒）")
        self.assertTrue(_evs(sess, "verdict.auto", lambda p: p.get("timeout")),
                        "超时须落 verdict.auto{timeout:true}")
        esc = _evs(sess, "escalate.surfaced", lambda p: p.get("trigger") == "任务超时")
        self.assertTrue(esc, "须出“任务超时”退人卡（abandoned:true）")
        self.assertEqual("escalate-wait", ce.ui_state(sess.events))
        self.assertEqual([], [p for p in _evs(sess, "task.done") if p.get("verdict") == "accept"],
                         "迟到孤儿结果不入 accept")

    def test_04_ticking_check_not_timeout(self):
        os.environ["SIH_CHAT_IDLE_TIMEOUT_S"] = "1"
        os.environ["SIH_CHAT_TASK_IDLE_TIMEOUT_S"] = "1"
        eng, sess = self._eng(_Tick(3))
        eng.resume()
        self.assertFalse(_evs(sess, "escalate.surfaced", lambda p: p.get("trigger") == "任务超时"),
                         "有持续推进的慢检查不得误判超时（负例）")

    def test_05_restart_recovers_stuck_ledger(self):
        # 旧账停在 task.started 超过阈值 ⇒ 开面/续跑自愈写超时
        sess = ce.Session(self.tmp / "s2" / "chat-session.ndjson")
        sess.append("plan.built", {"plan": 1, "edges": [], "tasks": [
            {"no": 1, "anchor": "a1", "text": "写", "tau": "doc", "target": "notes/x.md"}]})
        sess.append("plan.confirmed", {"plan": 1, "by": "y", "actor": "user:moc"})
        sess.append("task.started", {"plan": 1, "task": 1, "tau": "doc",
                                     "target": "notes/x.md", "attempt": 1})
        # 把账内时间戳做旧（clock 面）：用 session_legacy 恒真不依赖真时钟
        seat = cw.WorkerSeat(_Tick(0), cw.ScriptedWorker(), lambda _n: None)
        eng = ce.ChatEngine(sess, seat, lambda _m: None, worker=seat, root=self.root,
                            workspace="ws", live=False, mode="guided",
                            clock=lambda: time.time() + 10_000)
        eng.resume()
        self.assertTrue(_evs(sess, "verdict.auto", lambda p: p.get("timeout")
                             or p.get("recovered_on_restart")),
                        "重启遇僵账须自愈写超时（recovered_on_restart 如实记）")


if __name__ == "__main__":
    unittest.main()

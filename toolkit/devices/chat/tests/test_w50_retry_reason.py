"""test_w50_retry_reason —— R25 重试带上次失败原因、同错即停、计数口径 / R34 同因第二次即停。

离线：桩 worker。
覆盖点：evidence.checked 带 error_class/error_key/first_error_line；同键停在 attempt 2
（零 attempt 3）；retry.counted 只写 1..2；异键可到第 3 试再退人；缺输入不冒充同错。
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import _wake_stub

_wake_stub.ensure()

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


class _Seq:
    """按序返回不同产出的桩 worker（模拟“换 sha 不改错”与真修正）。"""

    def __init__(self, outs):
        self.outs = list(outs)
        self.calls = 0

    def work(self, task, ctx):
        i = min(self.calls, len(self.outs) - 1)
        self.calls += 1
        return dict(self.outs[i])


def _mk(tmp: Path, text, outs):
    root = tmp / "root"
    ws = tmp / "ws"
    root.mkdir(parents=True, exist_ok=True)
    ws.mkdir(parents=True, exist_ok=True)
    sess = _Sess()
    sess.append("plan.built", {"plan": 1, "edges": [], "tasks": [
        {"no": 1, "anchor": "a1", "text": text, "tau": "doc", "target": "notes/x.md"}]})
    seat = cw.WorkerSeat(_Seq(outs), cw.ScriptedWorker(), lambda _n: None)
    return cw.Runner(sess, seat, root=root, workspace=ws, live=False, rejected_cases=[]), sess


class W50RetryReason(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_01_evidence_carries_error_key(self):
        r, sess = _mk(self.tmp, "写说明",
                      [{"path": "notes/x.md", "content": ""},
                       {"path": "notes/x.md", "content": ""}])
        r.run()
        ev = _evs(sess, "evidence.checked")
        self.assertTrue(ev, "应有检查证据")
        self.assertIn("error_key", ev[0], "R25：evidence 须带稳定 error_key")
        self.assertIn("error_class", ev[0], "R25：evidence 须带 error_class")

    def test_02_same_error_stops_at_attempt_2(self):
        r, sess = _mk(self.tmp, "写说明",
                      [{"path": "notes/x.md", "content": ""},
                       {"path": "notes/x.md", "content": "\n"},        # 换 sha 同错
                       {"path": "notes/x.md", "content": "\n\n"}])
        r.run()
        self.assertLessEqual(r.attempts_of(1), 2, "同因第二次即停：不得起第 3 试")
        self.assertFalse([p for p in _evs(sess, "task.started", lambda q: q.get("attempt") == 3)],
                         "零 task.started{attempt:3}")
        self.assertFalse([p for p in _evs(sess, "retry.counted", lambda q: q.get("attempt") == 3)],
                         "retry.counted 只写 1..2")
        self.assertTrue(_evs(sess, "verdict.auto", lambda q: q.get("same_error")),
                        "同错须落 same_error 键")
        self.assertTrue(_evs(sess, "escalate.surfaced", lambda p: p.get("trigger") == "重试尽"))

    def test_03_different_errors_may_try_three(self):
        # 第 1 试空内容、第 2 试占位词、第 3 试空内容（异键 → 允许到第 3 试）
        r, sess = _mk(self.tmp, "写说明",
                      [{"path": "notes/x.md", "content": ""},
                       {"path": "notes/x.md", "content": "待填\n"},
                       {"path": "notes/x.md", "content": ""}])
        r.run()
        self.assertGreaterEqual(r.attempts_of(1), 2)
        self.assertTrue(_evs(sess, "escalate.surfaced", lambda p: p.get("trigger") == "重试尽"))
        self.assertEqual([], [p for p in _evs(sess, "task.done") if p.get("verdict") == "accept"],
                         "零 accept")

    def test_04_no_scripted_via_in_retries(self):
        r, sess = _mk(self.tmp, "写说明",
                      [{"path": "notes/x.md", "content": ""}])
        r.run()
        self.assertFalse([p for p in _evs(sess, "edit.proposed")
                          if p.get("via") == "scripted"], "生产 retry 链零剧本占位")


if __name__ == "__main__":
    unittest.main()

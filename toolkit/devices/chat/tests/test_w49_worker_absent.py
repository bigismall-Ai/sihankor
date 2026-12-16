"""test_w49_worker_absent —— R20 干活人席缺席进引擎账，且禁静默剧本收口 / A5 无 actor 不落账。

离线：桩 worker（抛/返固定），零网络。
覆盖点：死 sink（不进账）下引擎账仍有结构化记录；无 actor 自动 y 不收且态 escalate-wait；
有 actor 的软证落地 y 只隔离/退回不 accept；重试尽 y 无真工件不收；note 文本逐字不变。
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


class _Absent:
    def work(self, task, ctx):
        raise cw.ProposerAbsent("端点不可达")


class _Fixed:
    def __init__(self, **out):
        self.out = out

    def work(self, task, ctx):
        return dict(self.out)


def _run(tmp: Path, out, *, seat=None):
    root = tmp / "root"
    ws = tmp / "ws"
    root.mkdir(parents=True, exist_ok=True)
    ws.mkdir(parents=True, exist_ok=True)
    sess = _Sess()
    sess.append("plan.built", {"plan": 1, "edges": [], "tasks": [
        {"no": 1, "anchor": "a1", "text": "写一份说明", "tau": "doc",
         "target": "notes/说明.md"}]})
    seat = seat or cw.WorkerSeat(_Fixed(**out), cw.ScriptedWorker(), lambda _n: None)
    return cw.Runner(sess, seat, root=root, workspace=ws, live=False, rejected_cases=[]), sess


class W49WorkerAbsent(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_01_dead_sink_still_ledgered(self):
        ledger = _Sess()
        try:
            seat = cw.WorkerSeat(_Absent(), cw.ScriptedWorker(), lambda _n: None,
                                 ledger=ledger.append, fixture_ok=True)
        except TypeError as e:
            self.fail("接口缺口（方案要求）：WorkerSeat 缺 ledger/fixture_ok 形参 —— %s" % e)
        r, sess = _run(self.tmp, {}, seat=seat)
        r.run()
        rows = [p for p in _evs(ledger, "hypothesis.progress") if p.get("seat_absent")]
        self.assertTrue(rows, "死 sink（不进账）下引擎账仍须有结构化缺席记录")

    def test_02_no_actor_y_not_landed(self):
        r, sess = _run(self.tmp, {"path": "notes/说明.md", "content": "剧本", "via": "scripted"})
        r.run()
        self.assertTrue(_evs(sess, "escalate.surfaced"), "应停在退人卡")
        if not hasattr(r, "answer") or "actor" not in r.answer.__code__.co_varnames:
            self.fail("接口缺口（方案要求）：Runner.answer 须收 actor（A5）")
        r.answer("y")                                  # 无 actor
        self.assertEqual([], _evs(sess, "escalate.answered"),
                         "无 actor 的 y 不落账，保持退人待答")
        self.assertEqual([], _evs(sess, "task.done"), "剧本占位不得 accept")

    def test_03_actor_y_scripted_still_not_accepted(self):
        r, sess = _run(self.tmp, {"path": "notes/说明.md", "content": "剧本", "via": "scripted"})
        r.run()
        if "actor" not in getattr(r.answer, "__code__", type("x", (), {"co_varnames": ()})()).co_varnames:
            self.fail("接口缺口（方案要求）：Runner.answer 须收 actor（A5）")
        r.answer("y", actor="user:moc", actor_source="tui")
        acc = [p for p in _evs(sess, "task.done") if p.get("verdict") == "accept"]
        self.assertEqual([], acc, "有 actor 也须真工件/硬证；剧本占位不得 accept")

    def test_04_retry_exhausted_y_without_real_artifact(self):
        r, sess = _run(self.tmp, {"path": "notes/说明.md", "content": "", "note": "空"})
        r.run()
        self.assertTrue(_evs(sess, "escalate.surfaced",
                             lambda p: p.get("trigger") == "重试尽"), "应退人重试尽")
        if "actor" not in getattr(r.answer, "__code__", type("x", (), {"co_varnames": ()})()).co_varnames:
            self.fail("接口缺口（方案要求）：Runner.answer 须收 actor（A5）")
        r.answer("y", actor="user:moc", actor_source="tui")
        self.assertEqual([], [p for p in _evs(sess, "task.done")
                              if p.get("verdict") == "accept"],
                         "重试尽 y 无真 pass 证不得 accept")

    def test_05_note_text_verbatim(self):
        notes: list[str] = []
        seat = cw.WorkerSeat(_Absent(), cw.ScriptedWorker(), notes.append, fixture_ok=True)
        r, sess = _run(self.tmp, {}, seat=seat)
        r.run()
        self.assertTrue(any("干活人缺席（原因：端点不可达）" in n for n in notes),
                        "缺席 note 文本逐字保留（旧断言不破）")


if __name__ == "__main__":
    unittest.main()

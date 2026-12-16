"""test_w48_prod_no_scripted —— R17 生产不许静默兜底到剧本演员（两生产入口 fixture_ok 缺省 False）。

离线：桩传输、零网络；夹具档与生产档都只构造对象、不发网络请求。
覆盖点：
  · make_worker_seat('llm', fixture_ok=False) 不挂 ScriptedWorker（生产）；
  · DecomposerSeat(fixture_ok=False) 回退链不含 ScriptedDecomposer（生产）；
  · 生产档干活人缺席 ⇒ 重试尽卡且零产物、零 via=scripted accept；
  · 夹具档（fixture_ok=True）仍保留旧降级行为（稳定自测）。
"""
from __future__ import annotations

import json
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


class _Boom:
    """缺勤干活人：任何工作都抛 ProposerAbsent（端点不可达）。"""

    def work(self, task, ctx):
        raise cw.ProposerAbsent("端点不可达")


class _FixedWorker:
    def __init__(self, **out):
        self.out = out

    def work(self, task, ctx):
        return dict(self.out)


class W48ProdNoScripted(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_01_make_worker_seat_no_fixture_has_no_scripted_fallback(self):
        fn = _need(cw, "make_worker_seat", "R17 生产装配入口")
        try:
            seat = fn("llm", lambda _n: None, fixture_ok=False)
        except TypeError as e:
            self.fail("接口缺口（方案要求）：make_worker_seat 缺 fixture_ok 形参 —— %s" % e)
        self.assertIsNone(getattr(seat, "fallback", "缺失"), "生产档不许挂剧本演员兜底")

    def test_02_decomposer_chain_has_no_scripted_in_prod(self):
        try:
            seat = ce.DecomposerSeat(ce.ScriptedDecomposer(), ce.ScriptedDecomposer(),
                                     lambda _n: None, fixture_ok=False)
        except TypeError as e:
            self.fail("接口缺口（方案要求）：DecomposerSeat 缺 fixture_ok 形参 —— %s" % e)
        chain = seat._chain()
        self.assertNotIn(ce.ScriptedDecomposer, [type(s) for s in chain],
                         "生产回退链不含剧本演员")
        self.assertIn(seat.primary, chain)

    def test_03_prod_worker_absent_surfaces_without_products(self):
        root = self.tmp / "root"
        ws = self.tmp / "ws"
        root.mkdir(parents=True)
        ws.mkdir(parents=True)
        sess = _Sess()
        sess.append("plan.built", {"plan": 1, "edges": [], "tasks": [
            {"no": 1, "anchor": "a1", "text": "写一份说明", "tau": "doc",
             "target": "notes/说明.md"}]})
        try:
            seat = cw.WorkerSeat(_Boom(), None, lambda _n: None, fixture_ok=False)
        except TypeError as e:
            self.fail("接口缺口（方案要求）：WorkerSeat 缺 fixture_ok 形参 —— %s" % e)
        r = cw.Runner(sess, seat, root=root, workspace=ws, live=False, rejected_cases=[])
        r.run()
        self.assertTrue(_evs(sess, "escalate.surfaced", lambda p: p.get("trigger") == "重试尽"),
                        "生产档缺席应退人“重试尽”，不静默回退")
        self.assertEqual([], _evs(sess, "edit.executed"), "零写盘")
        self.assertEqual([], _evs(sess, "edit.vetted"), "零收表")
        self.assertEqual([], _evs(sess, "task.done"), "零 accept")
        self.assertNotIn('"warning": "scripted"', json.dumps(sess.events))
        self.assertEqual([], _evs(sess, "edit.proposed", lambda p: p.get("via") == "scripted"))

    def test_04_fixture_mode_keeps_old_degrade(self):
        root = self.tmp / "root"
        ws = self.tmp / "ws"
        root.mkdir(parents=True)
        ws.mkdir(parents=True)
        sess = _Sess()
        sess.append("plan.built", {"plan": 1, "edges": [], "tasks": [
            {"no": 1, "anchor": "a1", "text": "写一份说明", "tau": "doc",
             "target": "notes/说明.md"}]})
        try:
            seat = cw.WorkerSeat(_Boom(), cw.ScriptedWorker(), lambda _n: None, fixture_ok=True)
        except TypeError as e:
            self.fail("接口缺口（方案要求）：WorkerSeat 缺 fixture_ok 形参 —— %s" % e)
        r = cw.Runner(sess, seat, root=root, workspace=ws, live=False, rejected_cases=[])
        r.run()
        self.assertTrue(_evs(sess, "edit.proposed", lambda p: p.get("via") == "scripted"),
                        "夹具档旧降级行为保留（只降级不交付）")
        self.assertEqual([], _evs(sess, "task.done"), "剧本占位即便夹具档也不得 accept")


if __name__ == "__main__":
    unittest.main()

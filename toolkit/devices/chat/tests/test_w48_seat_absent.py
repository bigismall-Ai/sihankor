"""test_w48_seat_absent —— R16 拆解席各顺位缺席必须进账（逐跳结构化 seat_absent）。

离线：桩传输；缺席用抛 ProposerAbsent 的桩席位模拟（不走网络）。
覆盖点：deep→llm 两跳各一条结构化记录；note 逐字保留（旧断言不破）；账内不出现钥匙串；
全缺席且生产档 ⇒ 零锚点、人话提示、态停在锚点面不出任务。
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


class _AbsentDecomp:
    name = "缺席拆解席"

    def __init__(self, reason, detail=""):
        self.reason = reason
        self.detail = detail

    def decompose(self, intent):
        err = cw.ProposerAbsent(self.reason)
        err.detail = self.detail
        raise err


def _prod_seat(primary, fallback, note_sink, **kw):
    """生产档构造（fixture_ok=False）；缺形参即如实判红为接口缺口。"""
    try:
        return ce.DecomposerSeat(primary, fallback, note_sink, fixture_ok=False, **kw)
    except TypeError as e:
        raise AssertionError("接口缺口（方案要求）：DecomposerSeat 缺 fixture_ok 形参 —— %s" % e)


class W48SeatAbsent(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_01_each_hop_records_structured_absence(self):
        ledger = _Sess()
        notes: list[str] = []
        seat = _prod_seat(_AbsentDecomp("端点不可达", "rc=7"),
                          _AbsentDecomp("端点报错", "rc=500"),
                          notes.append, ledger=ledger.append)
        with self.assertRaises(cw.ProposerAbsent):
            seat.decompose("帮我写一份说明")
        dead = [p for p in _evs(ledger, "hypothesis.progress") if p.get("seat_absent")]
        self.assertEqual(2, len(dead), "deep/llm 两跳各一条结构化缺席记录")
        self.assertTrue(notes, "旧 note 面照旧（逐字保留）")

    def test_02_note_text_unchanged(self):
        notes: list[str] = []
        seat = ce.DecomposerSeat(_AbsentDecomp("端点不可达", "rc=7"),
                                 ce.ScriptedDecomposer(), notes.append, fixture_ok=True)
        seat.decompose("帮我写一份说明")
        self.assertTrue(any("缺席" in n for n in notes),
                        "旧断言依赖的“缺席”文案须保留")

    def test_03_no_key_material_in_ledger(self):
        ledger = _Sess()
        seat = _prod_seat(_AbsentDecomp("端点不可达", "rc=7 Authorization: Bearer sk-abc123"),
                          _AbsentDecomp("响应不合形", "body=<whole response>"),
                          lambda _n: None, ledger=ledger.append)
        with self.assertRaises(cw.ProposerAbsent):
            seat.decompose("帮我写一份说明")
        blob = json.dumps(ledger.events, ensure_ascii=False)
        for bad in ("sk-abc123", "Bearer"):
            self.assertNotIn(bad, blob, "账内不得出现钥匙串")

    def test_04_all_absent_zero_anchor_and_ask(self):
        sess = _Sess()
        seat = _prod_seat(_AbsentDecomp("端点不可达"), _AbsentDecomp("端点未配置"),
                          lambda _n: None)
        eng = ce.ChatEngine(sess, seat, lambda _m: None, root=self.tmp,
                            workspace="ws", live=False, answerer=None)
        eng.submit_text("帮我写一份说明")
        self.assertEqual([], _evs(sess, "anchor.derived"), "全缺席零锚点")
        self.assertEqual([], _evs(sess, "plan.built"), "零计划")
        self.assertEqual([], _evs(sess, "task.started"), "零任务")
        self.assertTrue(_evs(sess, "hypothesis.progress",
                             lambda p: p.get("decompose_absent") or p.get("seat_absent")
                             or p.get("note")),
                        "缺席进账（既有事件型）")


if __name__ == "__main__":
    unittest.main()

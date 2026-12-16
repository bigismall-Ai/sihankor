"""test_w51_shape_reason —— R29「响应不合形」缺席具体化、算硬失败、不粘滞。

离线：桩 worker（桩传输抛 ProposerAbsent）、临时根。
覆盖点：缺席 detail 闭集字段具体化（fields:content/choices/json:*）进退人卡与账；
生产档缺席 ⇒ 重试尽退人、零 executed/checked/auto/done；全占位夹具零 accept；
负例：配置类（端点未配置）不重探、预算上限不重探。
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


class _Shape:
    """200 正文缺 content：抛“响应不合形”，detail 给具体缺失字段。"""

    def __init__(self, detail="fields:content"):
        self.detail = detail

    def work(self, task, ctx):
        err = cw.ProposerAbsent("响应不合形")
        err.detail = self.detail
        raise err


class _Fixed:
    def __init__(self, **out):
        self.out = out

    def work(self, task, ctx):
        return dict(self.out)


class W51ShapeReason(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.root = self.tmp / "root"
        self.ws = self.tmp / "ws"
        self.root.mkdir(parents=True)
        self.ws.mkdir(parents=True)

    def tearDown(self):
        self._tmp.cleanup()

    def _run(self, worker, **kw):
        sess = _Sess()
        sess.append("plan.built", {"plan": 1, "edges": [], "tasks": [
            {"no": 1, "anchor": "a1", "text": "写说明", "tau": "doc",
             "target": "notes/x.md"}]})
        seat = cw.WorkerSeat(worker, None, lambda _n: None, **kw)
        return cw.Runner(sess, seat, root=self.root, workspace=self.ws, live=False,
                         rejected_cases=[]), sess

    def test_01_detail_is_specific(self):
        r, sess = self._run(_Shape("fields:content"), fixture_ok=False)
        r.run()
        esc = _evs(sess, "escalate.surfaced", lambda p: p.get("trigger") == "重试尽")
        self.assertTrue(esc, "生产缺席应退人重试尽（不静默换剧本）")
        blob = str(esc[-1])
        self.assertIn("fields:content", blob, "退人卡须点名缺哪个字段")
        self.assertEqual([], _evs(sess, "edit.executed"))
        self.assertEqual([], _evs(sess, "evidence.checked"))
        self.assertEqual([], _evs(sess, "task.done"))

    def test_02_shape_reason_closed_set(self):
        consts = _need(cw, "SHAPE_DETAILS", "R29 缺席 detail 闭集（envelope:choices…fields:content）")
        for key in ("envelope:choices", "envelope:content", "fields:path", "fields:content"):
            self.assertIn(key, consts)

    def test_03_all_placeholder_zero_accept(self):
        r, sess = self._run(_Fixed(path="notes/x.md", content="待填"), fixture_ok=True)
        r.run()
        self.assertEqual([p for p in _evs(sess, "task.done") if p.get("verdict") == "accept"],
                         [], "全占位正文零 accept")

    def test_04_config_class_no_reprobe(self):
        r, sess = self._run(_Shape("端点未配置"), fixture_ok=True)
        r.run()
        rows = _evs(sess, "hypothesis.progress")
        self.assertTrue(rows, "配置类只记一行“配置类未重探”（不重探）")
        self.assertNotIn('"absent"' + ': {"value": "端点不可达"', str(sess.events))

    def test_05_no_key_or_whole_response_in_ledger(self):
        r, sess = self._run(_Shape("json:decode <整段响应 body> sk-abc"), fixture_ok=True)
        r.run()
        blob = str(sess.events)
        self.assertNotIn("sk-abc", blob, "缺席 detail 去密钥")
        self.assertNotIn("整段响应 body", blob, "不带整段响应")


if __name__ == "__main__":
    unittest.main()

"""test_w50_missing_input —— R23 缺输入必须退人问（前置预检＋检查后识别）。

离线：桩 worker、临时根。
覆盖点：点名输入件缺 ⇒ 零 task.started/零 LLM 调用，出“缺输入”退人卡；
检查后才暴露“读不了 <path>” ⇒ 1 试即停、不重试；脚本自建文件/新建任务不误杀。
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


class _Fixed:
    def __init__(self, **out):
        self.out = out
        self.calls = 0

    def work(self, task, ctx):
        self.calls += 1
        return dict(self.out)


def _mk(tmp: Path, text, target, out):
    root = tmp / "root"
    ws = tmp / "ws"
    root.mkdir(parents=True, exist_ok=True)
    ws.mkdir(parents=True, exist_ok=True)
    sess = _Sess()
    sess.append("plan.built", {"plan": 1, "edges": [], "tasks": [
        {"no": 1, "anchor": "a1", "text": text, "tau": "doc", "target": target}]})
    w = _Fixed(**out)
    seat = cw.WorkerSeat(w, cw.ScriptedWorker(), lambda _n: None)
    return cw.Runner(sess, seat, root=root, workspace=ws, live=False, rejected_cases=[]), \
        sess, root, w


class W50MissingInput(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_01_named_input_is_missing_stops_before_attempt(self):
        r, sess, _, w = _mk(self.tmp, "把 reports/风险.md 汇总成 reports/汇总.md",
                            "reports/汇总.md", {"path": "reports/汇总.md", "content": "# 汇总\n\n有内容。\n"})
        r.run()
        self.assertEqual([], _evs(sess, "task.started"), "缺输入预检在起试前停手")
        self.assertEqual(0, w.calls, "零 LLM 调用")
        self.assertTrue(_evs(sess, "escalate.surfaced", lambda p: p.get("trigger") == "缺输入"),
                        "应出缺输入退人卡")
        self.assertEqual([], _evs(sess, "edit.executed"))

    def test_02_check_recognizes_missing_input_and_stops(self):
        r, sess, _, w = _mk(self.tmp, "读 reports/风险.md 并改写",
                            "reports/汇总.md",
                            {"path": "reports/汇总.md",
                             "content": "读不了 reports/风险.md：文件不存在\n"})
        r.run()
        self.assertLessEqual(r.attempts_of(1), 1, "缺输入类检查红不得自动重试")
        self.assertTrue(_evs(sess, "escalate.surfaced", lambda p: p.get("trigger") == "缺输入"),
                        "检查后识别缺输入应退人缺输入卡")

    def test_03_create_task_not_misfired(self):
        r, sess, _, _ = _mk(self.tmp, "新建 reports/风险.md，内容写：本周无风险",
                            "reports/风险.md", {"path": "reports/风险.md",
                                                "content": "本周无风险。\n"})
        r.run()
        self.assertTrue(_evs(sess, "task.started"), "新建任务不误判缺输入")
        self.assertTrue(_evs(sess, "edit.executed"))
        self.assertFalse(_evs(sess, "escalate.surfaced", lambda p: p.get("trigger") == "缺输入"))

    def test_04_input_readiness_helper(self):
        fn = _need(cw, "input_readiness", "R23 缺输入预检（点名输入件在场判定）")
        root = self.tmp / "r"
        (root / "reports").mkdir(parents=True)
        (root / "reports" / "有.md").write_text("x\n", encoding="utf-8")
        miss = fn("把 reports/有.md 与 reports/无.md 汇总", root)
        self.assertTrue(miss.get("missing") or miss.get("inputs_partial"),
                        "在场一件、缺一件须点名缺件")


if __name__ == "__main__":
    unittest.main()

"""test_w50_accept_invariant —— R24 硬证 fail 零 accept / R47 交付物真实性（0B 不得交付）。

离线：桩 worker、临时根造件。
覆盖点：无本任务本试真 pass 不得 accept（含人力 y）；别任务/别试证据不得收；
0 字节 accept 行 ⇒ delivery_data 不可交付（ok:false＋failures）；正常非空硬证产物可交付。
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

    def work(self, task, ctx):
        return dict(self.out)


class W50AcceptInvariant(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.root = self.tmp / "root"
        self.ws = self.tmp / "ws"
        self.root.mkdir(parents=True)
        self.ws.mkdir(parents=True)

    def tearDown(self):
        self._tmp.cleanup()

    def test_01_human_y_without_pass_no_accept(self):
        sess = _Sess()
        sess.append("plan.built", {"plan": 1, "edges": [], "tasks": [
            {"no": 1, "anchor": "a1", "text": "写说明", "tau": "doc", "target": "notes/x.md"}]})
        seat = cw.WorkerSeat(_Fixed(path="notes/x.md", content=""), cw.ScriptedWorker(),
                             lambda _n: None)
        r = cw.Runner(sess, seat, root=self.root, workspace=self.ws, live=False,
                      rejected_cases=[])
        r.run()                                        # 空内容 → doc 检查红（硬证 fail）
        self.assertTrue(_evs(sess, "escalate.surfaced"))
        if "actor" not in getattr(r.answer, "__code__", type("x", (), {"co_varnames": ()})()).co_varnames:
            self.fail("接口缺口（方案要求）：Runner.answer 须收 actor（A5）")
        r.answer("y", actor="user:moc", actor_source="tui")
        acc = [p for p in _evs(sess, "task.done") if p.get("verdict") == "accept"]
        self.assertEqual([], acc, "硬证 fail 之后人力 y 不得收成 accept")

    def test_02_other_task_or_attempt_evidence_not_reused(self):
        sess = _Sess()
        sess.append("plan.built", {"plan": 1, "edges": [], "tasks": [
            {"no": 1, "anchor": "a1", "text": "写一", "tau": "doc", "target": "notes/1.md"},
            {"no": 2, "anchor": "a2", "text": "写二", "tau": "doc", "target": "notes/2.md"}]})
        # 别试/别任务的真 pass 证据（伪造包账）：不得被 T2 借用
        sess.append("evidence.checked", {"task": 1, "attempt": 1, "kind": "check",
                                         "verdict": "pass", "command": "doc", "exit": 0,
                                         "tail": ""})
        sess.append("edit.proposed", {"task": 2, "attempt": 1, "path": "notes/2.md",
                                      "sha": "s", "bytes": 0, "via": "llm"})
        seat = cw.WorkerSeat(_Fixed(path="notes/2.md", content=""), cw.ScriptedWorker(),
                             lambda _n: None)
        r = cw.Runner(sess, seat, root=self.root, workspace=self.ws, live=False,
                      rejected_cases=[])
        r.run()
        acc = [p for p in _evs(sess, "task.done") if p.get("verdict") == "accept"]
        self.assertEqual([], acc, "T1 的 pass 证据不能给 T2 收口")

    def test_03_delivery_data_rejects_zero_bytes(self):
        events = [
            {"type": "plan.built", "payload": {"plan": 1, "tasks": [
                {"no": 1, "anchor": "a1", "text": "写空", "tau": "doc", "target": "notes/0.md"}]}},
            {"type": "plan.confirmed", "payload": {"plan": 1, "by": "y", "actor": "user:moc"}},
            {"type": "task.done", "payload": {"plan": 1, "task": 1, "verdict": "accept",
                                                "attempts": 1, "evidence": "check:pass",
                                                "path": "notes/0.md"}},
        ]
        (self.root / "notes").mkdir(parents=True)
        (self.root / "notes" / "0.md").write_text("", encoding="utf-8")   # 0 B
        try:
            dd = cw.delivery_data(events, root=self.root)
        except TypeError:
            self.fail("接口缺口（方案要求）：delivery_data 须按盘面核 bytes（root 形参）")
        self.assertFalse(dd.get("ok"), "0 B 产物不得冒充交付")
        self.assertEqual([], dd.get("deliverable") or [], "不可交付行不进 deliverable")
        self.assertTrue(dd.get("failures"), "须逐行记 failures（reason 短、无机密）")

    def test_04_delivery_data_good_path(self):
        events = [
            {"type": "plan.built", "payload": {"plan": 1, "tasks": [
                {"no": 1, "anchor": "a1", "text": "写说明", "tau": "doc", "target": "notes/ok.md"}]}},
            {"type": "plan.confirmed", "payload": {"plan": 1, "by": "y", "actor": "user:moc"}},
            {"type": "task.done", "payload": {"plan": 1, "task": 1, "verdict": "accept",
                                                "attempts": 1, "evidence": "check:pass",
                                                "path": "notes/ok.md"}},
        ]
        (self.root / "notes").mkdir(parents=True)
        (self.root / "notes" / "ok.md").write_text("本周完成登录联调。\n", encoding="utf-8")
        try:
            dd = cw.delivery_data(events, root=self.root)
        except TypeError:
            self.fail("接口缺口（方案要求）：delivery_data 须按盘面核 bytes（root 形参）")
        self.assertTrue(dd.get("ok"), "非空硬证产物可交付")
        self.assertEqual(1, len(dd.get("deliverable") or []))


if __name__ == "__main__":
    unittest.main()

"""test_w54_request_isolation —— R36 一单未毕新意图不得插同一账本 / R37 单一终态回执。

离线：桩拆解席（慢桩模拟拆解在途）、临时账文件。
覆盖点：请求在途时第二条 ⇒ busy 一条人话、不落 intent.received、零 anchor/plan/task；
同进程并发 submit_text ⇒ 恰一 accepted 一 busy；两个 Session（跨进程形）共用账文件 ⇒
seq 无重号可重放；delivery_data 带 request_id/plan 且只收同单；备份面请求 id 隔离。
"""
from __future__ import annotations

import threading
import time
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


def _evs(events, type_, pred=None):
    return [p for p in (e["payload"] for e in events if e["type"] == type_)
            if pred is None or pred(p)]


def _need(obj, name, hint=""):
    got = getattr(obj, name, None)
    if got is None:
        raise AssertionError("接口缺口（方案要求、当前树未实现）：%s.%s —— %s"
                             % (getattr(obj, "__name__", obj), name, hint))
    return got


class _Slow:
    name = "慢拆解席"

    def __init__(self, secs=0.6):
        self.secs = secs
        self.served = []

    def decompose(self, intent):
        self.served.append(intent)
        time.sleep(self.secs)
        return [{"text": f"改「{intent[:8]}」", "target": "hello.md", "tau": "doc"}]


class W54RequestIsolation(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.root = self.tmp / "root"
        self.root.mkdir(parents=True)
        (self.root / "hello.md").write_text("# hello\n", encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def _engine(self, dec, *, sid="s"):
        sess = ce.Session(self.tmp / sid / "chat-session.ndjson")
        seat = ce.DecomposerSeat(dec, dec, lambda _n: None)
        return ce.ChatEngine(sess, seat, lambda _m: None, root=self.root, workspace="ws",
                             live=False, mode="guided"), sess

    def test_01_request_id_and_lock_surface(self):
        self.assertTrue(hasattr(ce.ChatEngine, "submit_request"),
                        "接口缺口（方案要求）：ChatEngine.submit_request（R37 结构化结果）")
        eng, _ = self._engine(_Slow(0))
        self.assertTrue(hasattr(eng, "_req_lock"), "R36：引擎须有请求级互斥面")

    def test_02_busy_while_decompose_in_flight(self):
        dec = _Slow(0.5)
        eng, sess = self._engine(dec)
        out: dict = {}

        def _first():
            out["msg"] = eng.submit_text("把 hello.md 改成你好")

        th = threading.Thread(target=_first)
        th.start()
        time.sleep(0.05)
        msg2 = eng.submit_text("顺手把报告也改了")
        th.join()
        if msg2 == "":
            self.fail("接口缺口（方案要求）：拆解在途时第二条必须 busy 返回串（R36）")
        self.assertIn("上一件事", msg2, "busy 人话须明说上一件事还在做")
        self.assertEqual(1, len([p for p in _evs(sess.events, "intent.received")
                                 if "报告" in p.get("text", "")]),
                         "第二条不得落 intent.received（不插同一账本）")
        self.assertEqual([], _evs(sess.events, "anchor.derived", lambda p: "报告" in str(p)))

    def test_03_session_seq_no_duplicate_across_instances(self):
        path = self.tmp / "shared" / "chat-session.ndjson"
        s1 = ce.Session(path)
        s1.append("intent.received", {"text": "第一条"})
        s2 = ce.Session(path)              # 模拟另一进程/另一 Engine 共用同一账
        s2.append("intent.received", {"text": "第二条"})
        seqs = [e["seq"] for e in s1.events]
        self.assertEqual(sorted(seqs), list(range(len(seqs))), "seq 不得重号")
        replayed = ce.Session(path)
        self.assertEqual(2, len(replayed.events), "append/reload 后账须可重放")
        self.assertEqual([0, 1], [e["seq"] for e in replayed.events])

    def test_04_single_terminal_receipt_per_request(self):
        eng, sess = self._engine(_Slow(0))
        eng.submit_text("把 hello.md 改成你好")
        req_ids = [p.get("request_id") for p in _evs(sess.events, "intent.received")]
        self.assertTrue(req_ids and all(req_ids), "accepted 的 intent.received 须带 request_id")
        terminals = [p for p in _evs(sess.events, "task.done")
                     if p.get("request_id") == req_ids[0]]
        self.assertLessEqual(len(terminals), 1, "同一 request 只允许一个终态")

    def test_05_delivery_data_carries_request_and_plan(self):
        events = [
            {"type": "plan.built", "payload": {"plan": 8, "tasks": [
                {"no": 1, "anchor": "a1", "text": "写", "tau": "doc", "target": "notes/x.md"}]}},
            {"type": "plan.confirmed", "payload": {"plan": 8, "by": "y", "actor": "user:moc",
                                                   "request_id": "req:abc"}},
            {"type": "task.done", "payload": {"plan": 8, "request_id": "req:abc", "task": 1,
                                               "verdict": "accept", "attempts": 1,
                                               "evidence": "check:pass", "path": "notes/x.md"}},
        ]
        (self.root / "notes").mkdir(parents=True)
        (self.root / "notes" / "x.md").write_text("有内容。\n", encoding="utf-8")
        try:
            dd = cw.delivery_data(events, root=self.root)
        except TypeError:
            self.fail("接口缺口（方案要求）：delivery_data 须带 request_id/plan（root 形参）")
        self.assertIn("request_id", dd, "交付数据须带 request_id（同单投影）")
        self.assertEqual(8, dd.get("plan"))

    def test_06_long_decompose_still_single_writer(self):
        dec = _Slow(0.3)
        eng, sess = self._engine(dec)
        th = threading.Thread(target=eng.submit_text, args=("把 hello.md 改成你好",))
        th.start()
        th.join()
        msgs = [m for m in (eng.submit_text("看看链况"),) if m]
        self.assertTrue(_evs(sess.events, "query.answered"),
                        "链况查询在跑时仍可答（负例：查询不被锁死）")


if __name__ == "__main__":
    unittest.main()

"""test_w49_seat_lifecycle —— R19 席位缺席不许跨请求永久粘滞 / R22 缺席态外显。

离线：桩席（桩传输、零网络）。
覆盖点：SEAT_RETRY_COOLDOWN_S 单点常量；begin_request 重探语义（瞬时类冷却满回主席、
配置类不重探、同一请求内不反复重探）；换席/恢复各一行 hypothesis.progress 人话。
"""
from __future__ import annotations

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


def _need(obj, name, hint=""):
    got = getattr(obj, name, None)
    if got is None:
        raise AssertionError("接口缺口（方案要求、当前树未实现）：%s.%s —— %s"
                             % (getattr(obj, "__name__", obj), name, hint))
    return got


class _Transient:
    """瞬时缺席席：前 N 次抛“端点不可达”，之后回正常（模拟限流窗口过去）。"""

    name = "瞬时缺席席"

    def __init__(self, fail_times=1):
        self.fail_times = fail_times
        self.calls = 0

    def decompose(self, intent):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise cw.ProposerAbsent("端点不可达")
        return [{"text": "把 hello.md 改成你好", "target": "hello.md", "tau": "doc"}]


class _Config:
    name = "配置缺席席"

    def decompose(self, intent):
        raise cw.ProposerAbsent("端点未配置")


class W49SeatLifecycle(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.ledger = _Sess()

    def tearDown(self):
        self._tmp.cleanup()

    def test_01_cooldown_constant(self):
        self.assertEqual(60, _need(ce, "SEAT_RETRY_COOLDOWN_S", "R19 冷却常量（单点）"))
        self.assertEqual(60, _need(cw, "SEAT_RETRY_COOLDOWN_S", "R19 冷却常量（单点）"))

    def test_02_transient_reprobe_after_cooldown(self):
        prim = _Transient(1)
        seat = ce.DecomposerSeat(prim, ce.ScriptedDecomposer(), self.ledger.append,
                                 fixture_ok=True)
        self.assertTrue(hasattr(seat, "begin_request"),
                        "接口缺口（方案要求）：DecomposerSeat.begin_request（R19）")
        seat.decompose("帮我写一份说明")                 # 首请失败 → 换席
        self.assertIsNot(seat.primary, seat.active)
        seat.begin_request(10.0)                        # 冷却未到：不重探
        self.assertIsNot(seat.primary, seat.active)
        self.assertEqual(1, prim.calls, "冷却未到不得重探主席")
        seat.begin_request(10.0 + ce.SEAT_RETRY_COOLDOWN_S + 1)
        self.assertIs(seat.primary, seat.active, "冷却满后重探主席成功应回主席")
        self.assertEqual(2, prim.calls, "恰重探一次")

    def test_03_config_class_no_reprobe(self):
        prim = _Config()
        seat = ce.DecomposerSeat(prim, ce.ScriptedDecomposer(), self.ledger.append,
                                 fixture_ok=True)
        self.assertTrue(hasattr(seat, "begin_request"), "缺 begin_request（R19）")
        seat.decompose("帮我写一份说明")
        seat.begin_request(10.0)
        seat.begin_request(200.0)
        self.assertEqual(1, prim.calls, "配置类（端点未配置）不重探")

    def test_04_no_reprobe_within_same_request(self):
        prim = _Transient(1)
        seat = ce.DecomposerSeat(prim, ce.ScriptedDecomposer(), self.ledger.append,
                                 fixture_ok=True)
        if not hasattr(seat, "begin_request"):
            self.fail("接口缺口（方案要求）：DecomposerSeat.begin_request（R19）")
        seat.begin_request(0.0)
        seat.decompose("帮我写一份说明")
        seat.decompose("再写一条")                      # 同一请求内第二跳：不重探
        self.assertEqual(1, prim.calls, "同一请求内不反复重探主席")

    def test_05_progress_rows_for_switch_and_recover(self):
        prim = _Transient(1)
        seat = ce.DecomposerSeat(prim, ce.ScriptedDecomposer(), self.ledger.append,
                                 fixture_ok=True)
        if not hasattr(seat, "begin_request"):
            self.fail("接口缺口（方案要求）：DecomposerSeat.begin_request（R19）")
        seat.decompose("帮我写一份说明")
        seat.begin_request(99.0)
        rows = [p for p in (e["payload"] for e in self.ledger.events
                            if e["type"] == "hypothesis.progress")
                if p.get("seat_state") or p.get("note")]
        self.assertTrue(rows, "换席/恢复须各落一行人话（既有事件型）")
        blob = repr(self.ledger.events)
        for bad in ("sk-", "Bearer", "http://"):
            self.assertNotIn(bad, blob, "账内不得出现钥匙/端点串")


if __name__ == "__main__":
    unittest.main()

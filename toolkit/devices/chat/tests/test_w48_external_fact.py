"""test_w48_external_fact —— R18 外部事实请求入流即判（无仓内来源就不拆解、不出任务）。

离线：桩拆解席／桩传输，零网络、不读密钥。
覆盖点：判据正负例表（r4 原句命中；本地查询/写说明/官网单字/最新版本无动词不命中）
＋ 入流行为（命中后零 anchor.derived / 零 plan.built / 零 task.started）。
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


class _Decomp:
    name = "桩拆解席"

    def decompose(self, intent):
        return [{"text": "查一下最新版本并写成说明", "target": "notes/latest.md", "tau": "doc"}]


class _Ans:
    def __init__(self, text="（桩答）"):
        self.text = text
        self.face_root = None

    def answer(self, question, *a, **k):
        return self.text


def _engine(tmp: Path, root: Path):
    sess = ce.Session(tmp / "s" / "chat-session.ndjson")
    seat = ce.DecomposerSeat(_Decomp(), _Decomp(), lambda _n: None)
    eng = ce.ChatEngine(sess, seat, lambda _m: None, root=root, workspace="ws",
                        live=False, answerer=_Ans(), mode="guided")
    return eng, sess


class W48ExternalFact(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.root = self.tmp / "root"
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / "calc.py").write_text("def compute():\n    return 1\n", encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def test_01_judge_positive_and_negatives(self):
        fn = _need(ce, "external_fact_request", "R18 外部事实请求判据")
        self.assertTrue(fn("帮我写一份限流说明，引用最新的官方文档和版本号并做对比"),
                        "r4 原句（外部来源诉求）应命中")
        self.assertTrue(fn("帮我写一份限流说明（引用最新的官方文档），结论写进 notes/限流.md"),
                        "剥写盘子句后仍应命中外部来源诉求")
        self.assertFalse(fn("看一下 calc.py 里 compute 函数怎么写的"), "本地查询不命中")
        self.assertFalse(fn("写一份限流说明"), "一般写作不命中")
        self.assertFalse(fn("最新版本"), "无动词/非问句单字不命中")
        self.assertFalse(fn("官网"), "单字“官网”不命中")

    def test_02_feed_external_fact_stops_before_decompose(self):
        eng, sess = _engine(self.tmp, self.root)
        eng.submit_text("帮我写一份限流说明，引用最新的官方文档和版本号并做对比")
        self.assertEqual([], _evs(sess, "anchor.derived"), "外部事实请求不得拆出锚点")
        self.assertEqual([], _evs(sess, "plan.built"), "不得建计划")
        self.assertEqual([], _evs(sess, "task.started"), "不得起任务")
        self.assertTrue(_evs(sess, "hypothesis.progress",
                             lambda p: (p.get("needs_human") or {}).get("kind") == "external-fact"),
                        "应落 needs_human{external-fact} 一行（既有事件型）")

    def test_03_local_query_still_decomposes(self):
        eng, sess = _engine(self.tmp, self.root)
        eng.submit_text("读一下 calc.py，把 compute 函数改名为 calc_sum")
        self.assertTrue(_evs(sess, "anchor.derived"), "本地代码改动不受外部事实闸影响（好路径）")


if __name__ == "__main__":
    unittest.main()

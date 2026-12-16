"""test_w60_internal_markers —— R49 内部任务编号不得进对外交付物（注释/其他文本类）。

离线：桩 worker；临时根。
覆盖点：DOC_INTERNAL_PATTERNS 闭集在场（T3/task T3/T3（锚 a27）等）；
交付正文含内部编号 ⇒ evidence.internal 记命中、零 check:pass/零 accept/零文件；
无内部编号的正常正文不误杀（好路径）；.py 注释同样命中（写前核）。
"""
from __future__ import annotations

import re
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


def _mk(tmp: Path, text, target, content):
    root = tmp / "root"
    ws = tmp / "ws"
    root.mkdir(parents=True, exist_ok=True)
    ws.mkdir(parents=True, exist_ok=True)
    sess = _Sess()
    sess.append("plan.built", {"plan": 1, "edges": [], "tasks": [
        {"no": 1, "anchor": "a1", "text": text, "tau": "doc", "target": target}]})
    seat = cw.WorkerSeat(_Fixed(path=target, content=content), cw.ScriptedWorker(),
                         lambda _n: None)
    return cw.Runner(sess, seat, root=root, workspace=ws, live=False, rejected_cases=[]), \
        sess, root


class W60InternalMarkers(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_01_patterns_closed_set(self):
        pats = _need(cw, "DOC_INTERNAL_PATTERNS", "R49 内部编号词表（有限闭集）")
        for text in ("task T3 完成", "T3（锚 a27）", "T12：选笔规则", "T2 创建"):
            self.assertTrue(any(re.search(p, text) for p in pats),
                            "闭集须命中内部编号形：%r" % text)
        for text in ("本周完成登录联调。", "第三章 说明", "T恤"):
            self.assertFalse(any(re.search(p, text) for p in pats),
                             "普通正文不误命中：%r" % text)

    def test_02_doc_with_internal_marker_fails(self):
        r, sess, root = _mk(self.tmp, "写一份开发说明，存到 docs/说明.md", "docs/说明.md",
                            "# 说明\n\nT3（锚 a27）按选笔规则产出，白名单范围内。\n")
        r.run()
        ev = _evs(sess, "evidence.checked")
        hit = [p for p in ev if p.get("internal")]
        self.assertTrue(hit, "交付正文含内部编号 ⇒ evidence.internal 命中")
        self.assertFalse([p for p in ev if p.get("verdict") == "pass"], "零 check:pass")
        self.assertEqual([], [p for p in _evs(sess, "task.done") if p.get("verdict") == "accept"])
        self.assertFalse((root / "docs/说明.md").exists(), "零文件")

    def test_03_clean_text_passes(self):
        r, sess, root = _mk(self.tmp, "写一份开发说明，存到 docs/说明.md", "docs/说明.md",
                            "# 说明\n\n本周完成登录联调，接口已上线。\n")
        r.run()
        self.assertFalse(any(p.get("internal") for p in _evs(sess, "evidence.checked")),
                         "无内部编号不误杀")
        self.assertTrue([p for p in _evs(sess, "task.done") if p.get("verdict") == "accept"])
        self.assertTrue((root / "docs/说明.md").is_file())

    def test_04_code_comment_marker_caught(self):
        r, sess, root = _mk(self.tmp, "写一个求和脚本", "calc.py",
                            "def add(a, b):\n    # T3 创建：按选笔规则\n    return a + b\n")
        r.run()
        self.assertTrue(any(p.get("internal") for p in _evs(sess, "evidence.checked")),
                        "源码注释同样不得带内部编号（写前/检查面命中）")

    def test_05_placeholder_word_still_blocked(self):
        # 既有 E1 占位词与 R49 内部编号各管一段，不合并
        r, sess, _ = _mk(self.tmp, "写说明", "docs/说明.md", "待填\n")
        r.run()
        self.assertEqual([p for p in _evs(sess, "task.done") if p.get("verdict") == "accept"], [],
                         "占位词仍走既有占位闸（零 accept）")


if __name__ == "__main__":
    unittest.main()

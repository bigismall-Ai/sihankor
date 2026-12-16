"""test_w51_r12_chain —— R12 整链：生产禁剧本＋点名越根路径＋非 .py 无硬证＋交付真实性。

离线：桩拆解席／桩 worker；临时根；零网络、零真模型。
覆盖点：生产配置＋429 缺席 ⇒ 零 anchor/plan/task/scripted/accept；点名 /tmp 越根 ⇒
规划前停、零 src/main.js；.js 非空内容 ⇒ hard:false 无自动 accept；delivery_data ok:false
且 failures 非空；负例：真项目根＋具体 .py 文件照旧拆解。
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
    name = "429 缺席席"

    def decompose(self, intent):
        raise cw.ProposerAbsent("端点报错")


class _Decomp:
    name = "桩拆解席"

    def __init__(self, items):
        self.items = items

    def decompose(self, intent):
        return [dict(x) for x in self.items]


class _Fixed:
    def __init__(self, **out):
        self.out = out

    def work(self, task, ctx):
        return dict(self.out)


class W51R12Chain(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.root = self.tmp / "root"
        self.root.mkdir(parents=True)
        (self.root / "hello.md").write_text("# hello\n你好，世界\n", encoding="utf-8")
        self.before = (self.root / "hello.md").read_bytes()

    def tearDown(self):
        self._tmp.cleanup()

    def test_01_prod_429_zero_chain(self):
        seat = ce.DecomposerSeat(_Absent(), ce.ScriptedDecomposer(), lambda _n: None,
                                 fixture_ok=False)
        sess = ce.Session(self.tmp / "s" / "chat-session.ndjson")
        eng = ce.ChatEngine(sess, seat, lambda _m: None, root=self.root, workspace="ws",
                            live=False, mode="guided")
        eng.submit_text("把这周的代码改动整理成开发任务清单推进")
        self.assertEqual([], _evs(sess, "anchor.derived"))
        self.assertEqual([], _evs(sess, "plan.confirmed"))
        self.assertEqual([], _evs(sess, "task.started"))
        self.assertEqual([p for p in _evs(sess, "task.done") if p.get("verdict") == "accept"], [])
        self.assertEqual(self.before, (self.root / "hello.md").read_bytes())

    def test_02_out_of_root_named_stops(self):
        seat = ce.DecomposerSeat(_Decomp([
            {"text": "建 dev1", "target": "src/main.js", "tau": "code"},
            {"text": "建 dev2", "target": "src/util.js", "tau": "code"},
            {"text": "加测试", "target": "src/a.test.js", "tau": "test"},
            {"text": "写文档", "target": "docs/a.md", "tau": "doc"}]),
            _Decomp([]), lambda _n: None, fixture_ok=True)
        sess = ce.Session(self.tmp / "s2" / "chat-session.ndjson")
        eng = ce.ChatEngine(sess, seat, lambda _m: None, root=self.root, workspace="ws",
                            live=False, mode="guided")
        eng.submit_text("照 /tmp/outside-test.md 这个规划稿，给项目加四个开发任务")
        self.assertEqual([], _evs(sess, "task.started"), "点名越根路径须在规划前停")
        self.assertFalse((self.root / "src/main.js").exists(), "零 src/main.js")
        self.assertFalse((self.tmp / "outside-test.md").exists(), "不得写到仓外")

    def test_03_js_content_no_hard_accept(self):
        sess = _Sess()
        sess.append("plan.built", {"plan": 1, "edges": [], "tasks": [
            {"no": 1, "anchor": "a1", "text": "写前端脚本", "tau": "code",
             "target": "src/main.js"}]})
        seat = cw.WorkerSeat(_Fixed(path="src/main.js", content="export const a = 1;\n"),
                             cw.ScriptedWorker(), lambda _n: None)
        r = cw.Runner(sess, seat, root=self.root, workspace=self.tmp / "ws", live=False,
                      rejected_cases=[])
        r.run()
        ev = _evs(sess, "evidence.checked")
        self.assertTrue(ev, "非 .py 也须有证据行（tau_corrected 如实记）")
        self.assertEqual([p for p in _evs(sess, "task.done") if p.get("verdict") == "accept"], [],
                         "非 .py 无机器硬证不得自动 accept")

    def test_04_delivery_not_ok_with_failures(self):
        events = [
            {"type": "plan.built", "payload": {"plan": 1, "tasks": [
                {"no": 1, "anchor": "a1", "text": "写前端", "tau": "code",
                 "target": "src/main.js"}]}},
            {"type": "plan.confirmed", "payload": {"plan": 1, "by": "y", "actor": "user:moc"}},
            {"type": "task.done", "payload": {"plan": 1, "task": 1, "verdict": "reject",
                                               "attempts": 2, "evidence": "check:fail",
                                               "path": "src/main.js"}},
        ]
        try:
            dd = cw.delivery_data(events, root=self.root)
        except TypeError:
            self.fail("接口缺口（方案要求）：delivery_data 须带 ok/failures（root 形参）")
        self.assertFalse(dd.get("ok"), "有 reject 步 ⇒ ok:false")
        self.assertTrue(dd.get("failures"), "failures 非空")
        self.assertEqual([], dd.get("deliverable"))

    def test_05_negative_concrete_py_decomposes(self):
        (self.root / "pyproject.toml").write_text("[project]\nname='x'\n", encoding="utf-8")
        (self.root / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
        seat = ce.DecomposerSeat(_Decomp([{"text": "改 add", "target": "calc.py", "tau": "code"}]),
                                 _Decomp([]), lambda _n: None, fixture_ok=True)
        sess = ce.Session(self.tmp / "s3" / "chat-session.ndjson")
        eng = ce.ChatEngine(sess, seat, lambda _m: None, root=self.root, workspace="ws",
                            live=False, mode="guided")
        eng.submit_text("把 calc.py 的 add 改成乘法")
        self.assertTrue(_evs(sess, "anchor.derived"), "真项目＋具体文件不误拦")


if __name__ == "__main__":
    unittest.main()

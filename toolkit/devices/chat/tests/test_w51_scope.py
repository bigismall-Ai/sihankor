"""test_w51_scope —— R30 含糊大请求先问范围（不得直接拆 5 条空泛任务）。

离线：桩拆解席；临时根造/不造项目标志。
覆盖点：scope_ambiguous 三条件合取正负例；命中 ⇒ 零锚点零计划零任务、
query.answered{kind:scope} 含“哪个项目/哪些文件”；auto 档不自动开工；
负例（点名具体文件/根有 pyproject.toml）不误拦；plan.confirmed{by:"y"} 无 actor 拒落账。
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

    def __init__(self, items):
        self.items = items

    def decompose(self, intent):
        return [dict(x) for x in self.items]


def _engine(tmp: Path, root: Path, items, mode="guided"):
    sess = ce.Session(tmp / "s" / "chat-session.ndjson")
    seat = ce.DecomposerSeat(_Decomp(items), _Decomp(items), lambda _n: None)
    return ce.ChatEngine(sess, seat, lambda _m: None, root=root, workspace="ws",
                         live=False, mode=mode), sess


_R7 = "帮我把咱们这个项目的代码整理优化一下，让它更专业一点"


class W51Scope(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.root = self.tmp / "empty_root"
        self.root.mkdir(parents=True)

    def tearDown(self):
        self._tmp.cleanup()

    def test_01_scope_ambiguous_cases(self):
        fn = _need(ce, "scope_ambiguous", "R30 含糊大请求判据")
        self.assertTrue(fn(_R7, self.root), "无项目标志＋泛指对象＋空泛动作应命中")
        self.assertFalse(fn("帮我优化一下 calc.py", self.root), "已点名具体文件不拦")
        (self.root / "pyproject.toml").write_text("[project]\nname='x'\n", encoding="utf-8")
        self.assertFalse(fn(_R7, self.root), "根有项目标志不拦")
        self.assertFalse(fn("把 /tmp/outside-test.md 删掉", self.root), "含具体路径不拦")

    def test_02_ambiguous_asks_scope_zero_task(self):
        eng, sess = _engine(self.tmp, self.root,
                            [{"text": "整理全部代码", "target": "py/x.py", "tau": "code"}])
        eng.submit_text(_R7)
        self.assertEqual([], _evs(sess, "anchor.derived"), "命中不拆解、零锚点")
        self.assertEqual([], _evs(sess, "plan.built"), "零计划")
        self.assertEqual([], _evs(sess, "task.started"), "零任务")
        q = _evs(sess, "query.answered", lambda p: p.get("kind") == "scope")
        self.assertTrue(q, "复用既有 query.answered，kind=scope")
        ans = str(q[-1].get("answer", ""))
        self.assertIn("哪个项目", ans, "SCOPE_ASK 须问哪个项目")
        self.assertIn("哪些文件", ans)

    def test_03_auto_mode_still_asks(self):
        eng, sess = _engine(self.tmp, self.root,
                            [{"text": "整理全部代码", "target": "py/x.py", "tau": "code"}],
                            mode="auto")
        eng.submit_text(_R7)
        self.assertEqual([], _evs(sess, "plan.confirmed"), "auto 档也不得自动开工")
        self.assertEqual([], _evs(sess, "task.started"))

    def test_04_negative_named_file_decomposes(self):
        eng, sess = _engine(self.tmp, self.root,
                            [{"text": "把 calc.py 的 add 改成乘法", "target": "calc.py", "tau": "code"}])
        (self.root / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
        eng.submit_text("帮你优化一下 calc.py 里的 add，让它更专业一点")
        self.assertTrue(_evs(sess, "anchor.derived"), "点名具体文件不误拦，照旧拆解")
        self.assertFalse(_evs(sess, "query.answered", lambda p: p.get("kind") == "scope"))

    def test_05_confirm_y_without_actor_rejected(self):
        eng, sess = _engine(self.tmp, self.root,
                            [{"text": "改 hello", "target": "hello.md", "tau": "doc"}])
        eng.submit_text("把 hello.md 改成你好")
        self.assertEqual("anchor-edit", ce.ui_state(sess.events))
        eng.plan_build()
        self.assertEqual("plan-review", ce.ui_state(sess.events))
        sess.append("plan.confirmed", {"plan": 1, "by": "y"})     # 无 actor 的自动 y
        self.assertFalse(_evs(sess, "task.staged"),
                         "plan.confirmed{by:'y'} 无 actor 须拒落账（A5）、态不变")


if __name__ == "__main__":
    unittest.main()

"""test_w65_target_exists —— R60 改稿目标必须已存在，不存在退人问（不得静默新建）。

离线：桩拆解席；临时根。
覆盖点：edit_intent／create_intent／target_exists_check 面；改不存在目标 ⇒ target-missing＋
query.answered{ask:"create-target"}、零 anchor/plan/staged/task/ctx/edit/file；明确“新建…
内容：” ⇒ 不触发、pass/accept/file；已存在目标 ⇒ 正常改稿（好路径）。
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

    def __init__(self, target="reports/周计划.md"):
        self.target = target

    def decompose(self, intent):
        return [{"text": "改周计划", "target": self.target, "tau": "doc"}]


def _engine(tmp: Path, *, target="reports/周计划.md", exist=False):
    root = tmp / "root"
    root.mkdir(parents=True, exist_ok=True)
    if exist:
        p = root / target
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("旧计划：推进支付模块。\n", encoding="utf-8")
    sess = ce.Session(tmp / "s" / "chat-session.ndjson")
    seat = ce.DecomposerSeat(_Decomp(target), _Decomp(target), lambda _n: None)
    return ce.ChatEngine(sess, seat, lambda _m: None, root=root, workspace="ws",
                         live=False, mode="guided"), sess, root


_P = "把 reports/周计划.md 改好，内容改成：本周重点推进支付模块"


class W65TargetExists(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_01_judge_surface(self):
        ei = _need(ce, "edit_intent", "R60 改稿判据")
        self.assertTrue(ei(_P))
        ci = _need(ce, "create_intent", "R60 新建判据")
        self.assertTrue(ci("新建 reports/周计划.md，内容：本周重点推进支付模块"))
        self.assertFalse(ci(_P))
        tc = _need(ce, "target_exists_check", "R60 目标存在性（root 内 is_file）")
        self.assertFalse(tc("reports/周计划.md", self.tmp / "nope"))

    def test_02_edit_missing_target_asks(self):
        eng, sess, root = _engine(self.tmp)
        eng.submit_text(_P)
        q = _evs(sess, "query.answered", lambda p: p.get("ask") == "create-target")
        self.assertTrue(q, "改不存在目标 ⇒ query.answered{ask:create-target}")
        self.assertTrue(_evs(sess, "hypothesis.progress", lambda p: "target-missing" in str(p)))
        for t in ("anchor.derived", "plan.built", "plan.confirmed", "task.staged",
                  "task.started", "ctx.assembled"):
            self.assertEqual([], _evs(sess, t), "停手件：零 %s" % t)
        self.assertEqual([], _evs(sess, "edit.proposed"))
        self.assertFalse((root / "reports/周计划.md").exists(), "盘上不得出现目标件")

    def test_03_explicit_create_not_gated(self):
        eng, sess, root = _engine(self.tmp)
        eng.submit_text("新建 reports/周计划.md，内容：本周重点推进支付模块")
        self.assertFalse(_evs(sess, "query.answered", lambda p: p.get("ask") == "create-target"),
                         "明确新建不触发 R60")
        self.assertTrue(_evs(sess, "anchor.derived"), "照旧拆解")
        eng.plan_build()
        plan = _evs(sess, "plan.built")[-1]
        self.assertEqual("reports/周计划.md", plan["tasks"][0].get("target"))

    def test_04_existing_target_normal_edit(self):
        eng, sess, root = _engine(self.tmp, exist=True)
        eng.submit_text("在 reports/周计划.md 里加一句：并补交付风险说明")
        self.assertFalse(_evs(sess, "query.answered", lambda p: p.get("ask") == "create-target"),
                         "已存在目标不误问“要新建吗”")
        self.assertTrue(_evs(sess, "anchor.derived"))

    def test_05_confirm_creates_after_yes(self):
        eng, sess, root = _engine(self.tmp)
        eng.submit_text(_P)
        self.assertTrue(_evs(sess, "query.answered", lambda p: p.get("ask") == "create-target"))
        # 用户答“是” ⇒ 记 target-create-confirmed 并按原句重跑（不静默新建）
        eng.feed("y")
        self.assertTrue(_evs(sess, "hypothesis.progress",
                             lambda p: p.get("target_create_confirmed")
                             or "target-create-confirmed" in str(p)),
                        "答是须记 target-create-confirmed")


if __name__ == "__main__":
    unittest.main()

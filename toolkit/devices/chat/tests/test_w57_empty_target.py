"""test_w57_empty_target —— R44 改稿 target 空串：唯一解析或停手问（不得静默猜/静默新建）。

离线：桩拆解席（target 空）、临时根＋临时账。
覆盖点：本会话唯一已收 doc 产物 ⇒ anchor.edited 填 target＋progress 落账、计划 target 非空；
零产物 ⇒ 零 plan/task＋问句含“改哪个文件”；多产物 ⇒ 停手问并列候选；
点名但不在场 ⇒ 停手问、不拿最近产物顶替；非改稿任务空 target 不走本闸。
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

    def __init__(self, target=""):
        self.target = target

    def decompose(self, intent):
        return [{"text": "把报告润色一下", "target": self.target, "tau": "doc"}]


def _engine(tmp: Path, *, prior=(), target=""):
    root = tmp / "root"
    root.mkdir(parents=True, exist_ok=True)
    sess = ce.Session(tmp / "s" / "chat-session.ndjson")
    for t, p in prior:
        sess.append(t, p)
    seat = ce.DecomposerSeat(_Decomp(target), _Decomp(target), lambda _n: None)
    return ce.ChatEngine(sess, seat, lambda _m: None, root=root, workspace="ws",
                         live=False, mode="guided"), sess, root


def _accept_prior(path: str):
    return [("plan.built", {"plan": 1, "edges": [], "tasks": [
        {"no": 1, "anchor": "q1", "text": "写报告", "tau": "doc", "target": path}]}),
        ("plan.confirmed", {"plan": 1, "by": "y", "actor": "user:moc"}),
        ("task.done", {"plan": 1, "task": 1, "verdict": "accept", "attempts": 1,
                       "evidence": "check:pass", "path": path})]


class W57EmptyTarget(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_01_unique_resolve_fills_target(self):
        (self.tmp / "root").mkdir(parents=True, exist_ok=True)
        (self.tmp / "root" / "reports").mkdir()
        (self.tmp / "root" / "reports" / "weekly_report.md").write_text(
            "第一周完成联调。\n", encoding="utf-8")
        eng, sess, _ = _engine(self.tmp, prior=_accept_prior("reports/weekly_report.md"))
        eng.submit_text("把刚才那份报告润色一下，更正式一点")
        ae = _evs(sess, "anchor.edited")
        self.assertTrue(ae, "空 target＋唯一已收产物 ⇒ anchor.edited 填 target")
        self.assertEqual("reports/weekly_report.md", ae[-1].get("target"))
        self.assertTrue(_evs(sess, "hypothesis.progress",
                             lambda p: "改稿落点唯一解析" in str(p.get("note", ""))),
                        "解析须落一行人话进账（不静默）")
        eng.plan_build()
        plan = _evs(sess, "plan.built")[-1]
        self.assertEqual("reports/weekly_report.md", plan["tasks"][0].get("target"))

    def test_02_no_product_asks(self):
        eng, sess, _ = _engine(self.tmp)
        eng.submit_text("把刚才那份报告润色一下，更正式一点")
        self.assertEqual([], _evs(sess, "plan.built"), "零已收产物 ⇒ 不建计划")
        self.assertEqual([], _evs(sess, "task.started"))
        blob = str(_evs(sess, "hypothesis.progress"))
        self.assertIn("改哪个文件", blob, "停手问须问“改哪个文件”")

    def test_03_multiple_products_ask_with_candidates(self):
        prior = _accept_prior("reports/a.md") + [
            ("task.done", {"plan": 1, "task": 2, "verdict": "accept", "attempts": 1,
                           "evidence": "check:pass", "path": "reports/b.md"})]
        for name in ("a.md", "b.md"):
            (self.tmp / "root" / "reports").mkdir(parents=True, exist_ok=True)
            (self.tmp / "root" / "reports" / name).write_text("正文。\n", encoding="utf-8")
        eng, sess, _ = _engine(self.tmp, prior=prior)
        eng.submit_text("把那份报告润色一下")
        self.assertEqual(1, len(_evs(sess, "plan.built")),
                         "多产物 ⇒ 停手问（不新建计划；种子 plan 1 只追加不可删）")
        self.assertIn("reports/a.md", str(_evs(sess, "hypothesis.progress")),
                      "候选须列本会话已收 doc 路径")

    def test_04_named_but_absent_asks(self):
        eng, sess, root = _engine(self.tmp, target="reports/不存在.md",
                                  prior=_accept_prior("reports/weekly_report.md"))
        eng.submit_text("把 reports/不存在.md 润色一下")
        self.assertEqual(1, len(_evs(sess, "plan.built")),
                         "点名不在场 ⇒ 停手问，不得用最近产物顶替（不新建计划；种子 plan 1 只追加不可删）")
        self.assertNotEqual("reports/weekly_report.md",
                            (_evs(sess, "anchor.edited") or [{}])[-1].get("target"))

    def test_05_non_edit_task_not_gated(self):
        eng, sess, _ = _engine(self.tmp)
        eng.submit_text("帮我写一份新的周报")
        self.assertEqual([], _evs(sess, "hypothesis.progress",
                                  lambda p: "改稿落点" in str(p.get("note", ""))),
                         "非改稿任务空 target 不走 R44")

    def test_06_edit_intent_judge(self):
        fn = _need(ce, "edit_intent", "R44/R60 改稿判据")
        self.assertTrue(fn("把 reports/a.md 第二句改一下"))
        self.assertFalse(fn("新建 reports/a.md，内容写 hello"))


if __name__ == "__main__":
    unittest.main()

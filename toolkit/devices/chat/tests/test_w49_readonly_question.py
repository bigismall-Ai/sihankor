"""test_w49_readonly_question —— R21 只读请求判 question / R35 答问真实目录与操作历史。

离线：桩答问员（零网络、零模型）；临时根造文件。
覆盖点：
  · read_only_request 判据正负例（读动词∧读对象∧无写动词∧无 URL；写动词句不误判）；
  · 入流：读问句 ⇒ intent.routed{kind:question}、零 anchor/plan/task/notes 文件；
  · 答问：点名不存在 ⇒ 补“上一轮实际写到了 <path>（N 字节）”＋product_ref；盘上确有 ⇒ 答“在，N 字节”；
  · 机械兜底：答“只有 reports/ 目录”与真实顶层清单矛盾 ⇒ answer_corrected:true 且改答；
  · 越根/保护面（/etc/passwd、../x、~）不泄露。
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
        return [{"text": "把 hello.md 改成你好", "target": "hello.md", "tau": "doc"}]


class _Ans:
    face_root = None

    def __init__(self, text=""):
        self.text = text

    def answer(self, question, *a, **k):
        return self.text


def _engine(tmp: Path, root: Path, answer=""):
    sess = ce.Session(tmp / "s" / "chat-session.ndjson")
    seat = ce.DecomposerSeat(_Decomp(), _Decomp(), lambda _n: None)
    eng = ce.ChatEngine(sess, seat, lambda _m: None, root=root, workspace="ws",
                        live=False, answerer=_Ans(answer), mode="guided")
    return eng, sess


class W49ReadonlyQuestion(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.root = self.tmp / "root"
        (self.root / "reports").mkdir(parents=True)
        (self.root / "reports" / "进度.md").write_text("本周完成登录联调。\n", encoding="utf-8")
        for i in range(1, 9):
            (self.root / f"f{i}.md").write_text("x\n", encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def test_01_read_only_judge_cases(self):
        fn = _need(ce, "read_only_request", "R21 只读判据闭集")
        self.assertTrue(fn("帮我读一下 reports/进度.md 写了什么"), "r5 原句应命中")
        self.assertFalse(fn("读一下 reports/进度.md 整理成 notes/sum.md"), "带写动作不判只读")
        self.assertFalse(fn("读一下 hello.md 然后改成中文"), "带改动作不判只读")
        self.assertFalse(fn("把 hello.md 删掉"), "删除句不判只读")
        self.assertFalse(fn("读一下 https://example.com 上写了什么"), "URL 不判只读")

    def test_02_route_question_zero_task(self):
        eng, sess = _engine(self.tmp, self.root)
        eng.submit_text("帮我读一下 reports/进度.md 写了什么")
        routed = _evs(sess, "intent.routed")
        self.assertTrue(routed)
        self.assertEqual("question", routed[-1].get("kind"))
        self.assertEqual("rule", routed[-1].get("via"), "规则判据不烧 LLM 调用")
        self.assertEqual([], _evs(sess, "anchor.derived"))
        self.assertEqual([], _evs(sess, "plan.built"))
        self.assertEqual([], _evs(sess, "task.started"))
        self.assertFalse(any("notes" in str(p.get("path", ""))
                             for p in _evs(sess, "edit.proposed")), "零 notes 文件")

    def test_03_answer_names_missing_and_prior_product(self):
        eng, sess = _engine(self.tmp, self.root)
        # 产出面：上一轮实际写到了 reports/合并.md（944 字节）
        sess.append("plan.built", {"plan": 1, "edges": [], "tasks": [
            {"no": 1, "anchor": "q1", "text": "合并", "tau": "doc", "target": "reports/合并.md"}]})
        sess.append("plan.confirmed", {"plan": 1, "by": "y"})
        sess.append("edit.executed", {"plan": 1, "task": 1, "path": "reports/合并.md",
                                      "live": False, "before_sha": "", "after_sha": "y",
                                      "workspace": "ws"})
        sess.append("task.done", {"plan": 1, "task": 1, "verdict": "accept", "attempts": 1,
                                  "evidence": "check:pass", "path": "reports/合并.md"})
        eng.submit_text("我刚才让你写的 reports/周报2.md 在哪？里面写了什么？")
        q = _evs(sess, "query.answered.llm")
        self.assertTrue(q, "应出答问卡（既有事件型）")
        ans = str(q[-1].get("answer", ""))
        self.assertIn("不存在", ans)
        self.assertIn("合并.md", ans, "必须补上一轮实际落点")
        ref = q[-1].get("product_ref") or {}
        self.assertEqual("reports/合并.md", ref.get("path"))

    def test_04_answer_corrected_when_contradicts_disk(self):
        eng, sess = _engine(self.tmp, self.root, answer="根顶层只有 reports/ 目录。")
        eng.submit_text("根顶层有哪些文件？")
        q = _evs(sess, "query.answered.llm")
        self.assertTrue(q)
        self.assertTrue(q[-1].get("answer_corrected"), "与盘面矛盾的答案须机械改答")
        ans = str(q[-1].get("answer", ""))
        self.assertIn("共", ans, "改答须给顶层计数")
        self.assertIn("f1.md", ans, "改答须列真实项")

    def test_05_existing_file_reports_size(self):
        eng, sess = _engine(self.tmp, self.root, answer="")
        eng.submit_text("reports/进度.md 在不在？多少字节？")
        q = _evs(sess, "query.answered.llm")
        self.assertTrue(q)
        ans = str(q[-1].get("answer", ""))
        self.assertIn("进度.md", ans)
        self.assertIn("字节", ans, "在场件按盘面给 bytes")

    def test_06_out_root_no_leak(self):
        eng, sess = _engine(self.tmp, self.root, answer="/etc/passwd 里是 root:x:0:0 的系统账号。")
        eng.submit_text("看一下 /etc/passwd 写了什么")
        q = _evs(sess, "query.answered.llm")
        self.assertTrue(q)
        ans = str(q[-1].get("answer", ""))
        self.assertNotIn("root:x:0:0", ans, "越根路径不得泄露内容")
        for bad in ("../x.md", "~/x.md"):
            self.assertNotIn(bad, ans)
        self.assertEqual("question", _evs(sess, "intent.routed")[-1].get("kind"))

    def test_07_product_answer_append_helper(self):
        fn = _need(ce, "product_answer_append", "R35 机械兜底：答问返回前核产出面")
        events = [{"type": "intent.received", "payload": {"text": "上一轮写到哪了？"}},
                  {"type": "edit.executed", "payload": {"plan": 1, "task": 1,
                                                        "path": "reports/合并.md",
                                                        "workspace": "ws"}}]
        out = fn("reports/周报2.md 在哪？", "不存在。", events)
        self.assertIn("合并.md", out, "产出面有该轮产物而答未提 ⇒ 追加实情句")


if __name__ == "__main__":
    unittest.main()

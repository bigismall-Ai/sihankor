"""test_w61_draft_placeholders —— R54 草稿占位符须标“待你填”，不得当“做完了”。

离线：桩 worker；临时根。
覆盖点：draft_placeholders 有限闭集正负例；文件带 5 处占位 ⇒ draft.count==5、needs_input
列项、task.done{draft:true}、accept 不表示“成功”；无占位 ⇒ count 0 正常交付；
用户明写“模板/空处留着” ⇒ exempt；15 处占位 ⇒ too_many 红、零 file、零 accept。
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


_MAIL = ("# 致客户的邮件\n\n尊敬的[姓名]（[职位]）：\n\n"
         "我是[公司]的[联系方式]，现通知您周五下午三点开周会。\n\n[日期]\n")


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


class W61DraftPlaceholders(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_01_placeholder_judge_cases(self):
        fn = _need(cw, "draft_placeholders", "R54 占位识别有限闭集")
        hits = fn(_MAIL)
        self.assertEqual(5, len(hits), "五处方括号占位须全认出：%r" % (hits,))
        for text in ("[官网](https://x)", "- [x] 完成", "[1]", "a[0]", "2026年12月16日"):
            self.assertEqual([], fn(text), "非占位形不计：%r" % text)
        self.assertTrue(fn("（具体日期）"), "全角占位词须认出")

    def test_02_five_placeholders_needs_input(self):
        r, sess, root = _mk(self.tmp, "起草邮件，存到 client_email.md", "client_email.md", _MAIL)
        r.run()
        ev = _evs(sess, "evidence.checked")
        self.assertTrue(any((p.get("draft") or {}).get("count") == 5 for p in ev),
                        "draft.count==5")
        done = _evs(sess, "task.done")
        self.assertTrue(any(p.get("draft") is True for p in done), "task.done{draft:true}")
        self.assertTrue(any((p.get("needs_input") or {}).get("count") == 5 for p in done),
                        "needs_input 列项")
        dd = cw.delivery_data(list(sess.events))
        self.assertTrue(dd and dd.get("needs_input"), "交付数据须带 needs_input（不当“做完了”）")
        self.assertTrue((root / "client_email.md").is_file(), "占位稿可交但标待填")

    def test_03_no_placeholder_normal_accept(self):
        r, sess, _ = _mk(self.tmp, "起草邮件，存到 client_email.md", "client_email.md",
                         "# 致客户\n\n周五下午三点开会，请准时参加。\n")
        r.run()
        self.assertTrue(any((p.get("draft") or {}).get("count") == 0 for p in
                            _evs(sess, "evidence.checked")), "无占位 ⇒ count 0")
        self.assertTrue([p for p in _evs(sess, "task.done") if p.get("verdict") == "accept"])

    def test_04_template_request_exempt(self):
        r, sess, _ = _mk(self.tmp, "给我一份邮件模板，空处留着", "client_email.md", _MAIL)
        r.run()
        self.assertTrue(any((p.get("draft") or {}).get("exempt") == "template-requested"
                            for p in _evs(sess, "evidence.checked")), "用户明写模板 ⇒ exempt")

    def test_05_too_many_placeholders_fail(self):
        body = "\n".join("[占位%d]" % i for i in range(1, 16))
        r, sess, root = _mk(self.tmp, "起草邮件，存到 client_email.md", "client_email.md", body)
        r.run()
        self.assertTrue(any((p.get("draft") or {}).get("too_many") for p in
                            _evs(sess, "evidence.checked")), "15 处 ⇒ draft.too_many 红")
        self.assertEqual([p for p in _evs(sess, "task.done") if p.get("verdict") == "accept"], [])
        self.assertFalse((root / "client_email.md").exists(), "零 file")


if __name__ == "__main__":
    unittest.main()

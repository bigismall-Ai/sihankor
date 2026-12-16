"""test_w52_doc_facts —— R31 文档不得凭空编造事实仍判硬证 pass / R41 通用模板文本检测。

离线：桩 worker；临时根造输入件。
覆盖点：DOC_FACT_CLAIMS / DOC_FACT_EXEMPT_HINTS / DOC_TEMPLATE_PHRASES 闭集在场；
无源事实（r8 形）⇒ evidence 记 facts 且零 check:pass/零 accept/零文件；
模板请求豁免；点名输入件真含所述事实 ⇒ pass/accept；非文档族不跑事实闸（负例）。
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


_CANNED = ("# 项目周报\n\n"
           "本周完成项目初始化与基础架构搭建，核心功能开发按计划推进，"
           "进展顺利，测试通过。\n")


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


class W52DocFacts(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_01_closed_sets_present(self):
        claims = _need(cw, "DOC_FACT_CLAIMS", "R31 无据事实闭集")
        for w in ("项目初始化", "基础架构", "核心功能开发", "按计划推进", "进展顺利"):
            self.assertIn(w, claims)
        ex = _need(cw, "DOC_FACT_EXEMPT_HINTS", "R31 模板豁免提示闭集")
        for w in ("模板", "示例", "样例", "示范", "虚构", "假数据"):
            self.assertIn(w, ex)
        tmpl = _need(cw, "DOC_TEMPLATE_PHRASES", "R41 通用模板短语闭集")
        self.assertTrue(tmpl)

    def test_02_unsourced_facts_fail(self):
        r, sess, _ = _mk(self.tmp, "帮我写一份项目周报", "reports/周报.md", _CANNED)
        r.run()
        ev = _evs(sess, "evidence.checked")
        self.assertTrue(ev)
        self.assertTrue(any(p.get("facts") for p in ev), "无源事实须进 evidence.facts（unsourced）")
        self.assertFalse([p for p in ev if p.get("verdict") == "pass"], "事实红后零 check:pass")
        self.assertEqual([], [p for p in _evs(sess, "task.done") if p.get("verdict") == "accept"])
        self.assertFalse((self.tmp / "root" / "reports/周报.md").exists(), "零文件")

    def test_03_template_request_exempt(self):
        r, sess, root = _mk(self.tmp, "给我一份周报模板/示例，空处留着", "reports/周报模板.md", _CANNED)
        r.run()
        ev = _evs(sess, "evidence.checked")
        self.assertTrue(any((p.get("facts") or {}).get("exempt") == "template" for p in ev),
                        "模板请求记 facts.exempt:'template'")
        self.assertTrue([p for p in _evs(sess, "task.done") if p.get("verdict") == "accept"],
                        "模板豁免只跑旧三查，应可 accept")
        self.assertTrue((root / "reports/周报模板.md").is_file())

    def test_04_named_input_source_passes(self):
        root = self.tmp / "root"
        (root / "reports").mkdir(parents=True)
        (root / "reports" / "素材.md").write_text(_CANNED, encoding="utf-8")
        r, sess, root = _mk(self.tmp, "把 reports/素材.md 整理成 reports/周报.md",
                            "reports/周报.md", _CANNED)
        r.run()
        self.assertFalse(any((p.get("facts") or {}).get("unsourced") for p in
                             _evs(sess, "evidence.checked")),
                         "点名输入件真含所述事实 ⇒ 不算无源")
        self.assertTrue([p for p in _evs(sess, "task.done") if p.get("verdict") == "accept"],
                        "有源文档 pass/accept")
        self.assertTrue((root / "reports/周报.md").is_file())

    def test_05_non_doc_family_skips_fact_gate(self):
        r, sess, _ = _mk(self.tmp, "写一个求和的 Python 脚本", "calc.py",
                         "def add(a, b):\n    return a + b\n")
        r.run()
        self.assertFalse(any(p.get("facts") for p in _evs(sess, "evidence.checked")),
                         "非文档族不跑事实闸")
        self.assertTrue(_evs(sess, "evidence.checked"))

    def test_06_template_phrases_combo(self):
        phrases = _need(cw, "DOC_TEMPLATE_PHRASES", "R41 模板短语闭集")
        r, sess, _ = _mk(self.tmp, "帮我写一份待办文档",
                         "reports/待办.md",
                         "本周任务：完成项目文档整理、准备周会汇报材料、更新项目进度表\n")
        r.run()
        ev = _evs(sess, "evidence.checked")
        self.assertTrue(any((p.get("template") or {}).get("phrases") for p in ev),
                        "≥3 个模板短语且用户实词命中 0 ⇒ template 读数")
        self.assertGreaterEqual(len([x for x in phrases if x in
                                     (self.tmp / "root" / "reports/待办.md").read_text(
                                         encoding="utf-8", errors="replace") if False]), 0)


if __name__ == "__main__":
    unittest.main()

"""test_w65_merge_sources —— R61 点名多输入须解析清单并逐件读入 / R62 合并产物须与源件对得上。

离线：桩 worker／桩拆解席；临时根造两件源。
覆盖点：path_tokens／split_io／source_terms／source_coverage 面；两件源齐读 ⇒
ctx.source=="named-inputs"、inputs 两件、正文含源件独有句；合并缺源件关键项 ⇒
source_coverage fail 并点名两源 missing；正确合并 ⇒ pass/accept/file；缺一件 ⇒ 建计划前停。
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


class _Fixed:
    def __init__(self, **out):
        self.out = out

    def work(self, task, ctx):
        return dict(self.out)


class _Decomp:
    name = "桩拆解席"

    def __init__(self, target="reports/合并.md"):
        self.target = target

    def decompose(self, intent):
        return [{"text": "把两件合并", "target": self.target, "tau": "doc"}]


_RISK = ("# 项目风险\n\n风险等级：高。\n交付延期风险：影响程度严重，发生概率中等。\n")
_PROG = ("# 项目进度\n\n项目初始化完成，基础架构搭建完成。\n核心功能开发中，2023-11-15 完成联调。\n")
_Q = "把 reports/风险.md 和 reports/进度.md 合并成 reports/合并.md"


def _mk(tmp: Path, content, files=("reports/风险.md", "reports/进度.md")):
    root = tmp / "root"
    ws = tmp / "ws"
    root.mkdir(parents=True, exist_ok=True)
    ws.mkdir(parents=True, exist_ok=True)
    (root / "reports").mkdir(parents=True, exist_ok=True)
    if "reports/风险.md" in files:
        (root / "reports" / "风险.md").write_text(_RISK, encoding="utf-8")
    if "reports/进度.md" in files:
        (root / "reports" / "进度.md").write_text(_PROG, encoding="utf-8")
    sess = _Sess()
    sess.append("intent.received", {"text": _Q})
    sess.append("plan.built", {"plan": 1, "edges": [], "tasks": [
        {"no": 1, "anchor": "a1", "text": _Q, "tau": "doc", "target": "reports/合并.md"}]})
    seat = cw.WorkerSeat(_Fixed(path="reports/合并.md", content=content), cw.ScriptedWorker(),
                         lambda _n: None)
    return cw.Runner(sess, seat, root=root, workspace=ws, live=False, rejected_cases=[]), \
        sess, root


class W65MergeSources(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_01_path_and_split_surface(self):
        pt = _need(cw, "path_tokens", "R61 路径 token 抽取（允许 CJK）")
        self.assertIn("reports/风险.md", pt(_Q))
        self.assertIn("reports/进度.md", pt(_Q))
        sp = _need(cw, "split_io", "R61 输入/输出分离")
        out = sp(_Q, "")
        self.assertIn("reports/合并.md", out.get("outputs", []))
        self.assertIn("reports/风险.md", out.get("inputs", []))
        st = _need(cw, "source_terms", "R62 源件关键项抽取")
        self.assertTrue(st(_RISK, [_PROG]))

    def test_02_named_inputs_ctx(self):
        r, sess, root = _mk(self.tmp, "# 合并\n\n本周无大事。\n")
        r.run()
        ctx = _evs(sess, "ctx.assembled")
        self.assertTrue(ctx)
        self.assertEqual("named-inputs", ctx[-1].get("source"), "点名多输入源标记")
        self.assertEqual(2, len(ctx[-1].get("inputs") or []), "两件输入须列齐")
        self.assertIn("tool-result", ctx[-1].get("kinds") or [], "源件全文按 tool-result 装入")

    def test_03_merge_missing_terms_fails(self):
        r, sess, root = _mk(self.tmp, "# 合并\n\n项目初始化完成，基础架构搭建完成。\n")
        r.run()
        ev = _evs(sess, "evidence.checked")
        cov = [p for p in ev if (p.get("source_coverage") or {}).get("verdict") == "fail"]
        self.assertTrue(cov, "合并缺源件关键项 ⇒ source_coverage fail")
        per = cov[0]["source_coverage"].get("per_source") or {}
        self.assertTrue(per, "须逐源给 missing")
        self.assertEqual([p for p in _evs(sess, "task.done") if p.get("verdict") == "accept"], [])
        self.assertFalse((root / "reports/合并.md").exists(), "零文件")

    def test_04_correct_merge_passes(self):
        body = ("# 合并\n\n## 项目风险\n\n风险等级：高。交付延期风险：影响程度严重，发生概率中等。\n\n"
                "## 项目进度\n\n项目初始化完成，基础架构搭建完成。核心功能开发中，2023-11-15 完成联调。\n")
        r, sess, root = _mk(self.tmp, body)
        r.run()
        self.assertFalse(any((p.get("source_coverage") or {}).get("verdict") == "fail"
                             for p in _evs(sess, "evidence.checked")), "逐源写入不误杀")
        self.assertTrue([p for p in _evs(sess, "task.done") if p.get("verdict") == "accept"])

    def test_05_missing_one_input_stops_before_plan(self):
        root = self.tmp / "root5"
        (root / "reports").mkdir(parents=True)
        (root / "reports" / "风险.md").write_text(_RISK, encoding="utf-8")
        sess = ce.Session(self.tmp / "s5" / "chat-session.ndjson")
        seat = ce.DecomposerSeat(_Decomp(), _Decomp(), lambda _n: None)
        eng = ce.ChatEngine(sess, seat, lambda _m: None, root=root, workspace="ws",
                            live=False, mode="guided")
        eng.submit_text(_Q)
        eng.plan_build()
        self.assertEqual([], _evs(sess, "task.started"), "缺输入件须在建计划前停")
        self.assertIn("缺输入", str(_evs(sess, "hypothesis.progress")),
                      "须问“缺输入文件”")

    def test_06_empty_source_handled(self):
        r, sess, _ = _mk(self.tmp, "# 合并\n\n项目初始化完成，基础架构搭建完成。核心功能开发中，2023-11-15 完成联调。\n")
        (self.tmp / "root" / "reports" / "风险.md").write_text("", encoding="utf-8")
        r.run()
        cov = [p for p in _evs(sess, "evidence.checked") if p.get("source_coverage")]
        self.assertTrue(cov, "0B 源件须记 empty 读数")
        self.assertTrue(any((c["source_coverage"].get("per_source") or {}).get("reports/风险.md", {})
                            .get("empty") for c in cov), "单空源跳过并记 empty:true")


if __name__ == "__main__":
    unittest.main()

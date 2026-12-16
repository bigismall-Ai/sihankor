"""test_w61_dir_aggregate —— R52 目录/多文件只读汇总须扫目录并装入源文件内容。

离线：桩 worker；临时根造目录源件。
覆盖点：aggregate_request／source_spec／scan_sources 面；ctx.source=="directory-scan" 且
正文含各源件独有句；模板正文 ⇒ aggregate.missing 点名、零 accept/零文件；逐件引用 ⇒
pass/accept/file；空目录 ⇒ 规划前问“没找到”（零 plan/task）。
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


_SRC = {
    "a.md": "# 项目进度\n\n项目初始化完成。\n",
    "b.md": "# 基础架构\n\n基础架构搭建完成。\n",
    "c.md": "# 核心功能\n\n核心功能开发中。\n",
    "d.md": "# 风险\n\n交付延期风险：影响程度高，发生概率中。\n",
    "e.md": "# 资源\n\n人力缺口两个。\n",
    "f.md": "# 里程碑\n\n2023-11-15 完成联调。\n",
    "g.md": "# 备注\n\n风险等级：中。\n",
}


def _mk(tmp: Path, text, target, content, files=None):
    root = tmp / "root"
    ws = tmp / "ws"
    root.mkdir(parents=True, exist_ok=True)
    ws.mkdir(parents=True, exist_ok=True)
    (root / "reports").mkdir(exist_ok=True)
    for name, body in (files or _SRC).items():
        (root / "reports" / name).write_text(body, encoding="utf-8")
    sess = _Sess()
    sess.append("plan.built", {"plan": 1, "edges": [], "tasks": [
        {"no": 1, "anchor": "a1", "text": text, "tau": "doc", "target": target}]})
    seat = cw.WorkerSeat(_Fixed(path=target, content=content), cw.ScriptedWorker(),
                         lambda _n: None)
    return cw.Runner(sess, seat, root=root, workspace=ws, live=False, rejected_cases=[]), \
        sess, root


_TASK = "把 reports 目录下所有 md 文件汇总成 reports/汇总.md"


class W61DirAggregate(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_01_judge_and_scan_surface(self):
        agg = _need(cw, "aggregate_request", "R52 目录汇总请求判据")
        self.assertTrue(agg(_TASK, _TASK))
        self.assertFalse(agg("写一份 reports/汇总.md", "写一份 reports/汇总.md"),
                         "无目录/所有限定不触发")
        spec = _need(cw, "source_spec", "R52 源目录/扩展名抽取")
        out = spec(_TASK, self.tmp)
        self.assertEqual("reports", out.get("dir"))
        self.assertIn("md", out.get("exts"))

    def test_02_directory_scan_ctx(self):
        r, sess, root = _mk(self.tmp, _TASK, "reports/汇总.md", "（模板占位正文）\n")
        r.run()
        ctx = _evs(sess, "ctx.assembled")
        self.assertTrue(ctx, "应有上下文装配账")
        self.assertEqual("directory-scan", ctx[-1].get("source"), "目录扫描源标记")
        self.assertEqual(7, len(ctx[-1].get("sources") or []), "七件源件须列齐")
        self.assertIn("tool-result", ctx[-1].get("kinds") or [], "源件正文按 tool-result 装入")

    def test_03_template_body_missing_items(self):
        r, sess, root = _mk(self.tmp, _TASK, "reports/汇总.md",
                            "# 汇总\n\n本周完成任务汇总如下（模板占位）。\n")
        r.run()
        ev = _evs(sess, "evidence.checked")
        agg = [p for p in ev if (p.get("aggregate") or {}).get("missing")]
        self.assertTrue(agg, "模板正文 ⇒ aggregate.missing 点名源件关键项")
        self.assertGreaterEqual(len(agg[0]["aggregate"]["missing"]), 5)
        self.assertEqual([p for p in _evs(sess, "task.done") if p.get("verdict") == "accept"], [])
        self.assertFalse((root / "reports/汇总.md").exists(), "零文件")

    def test_04_true_aggregate_passes(self):
        body = ("# 汇总\n\n- 项目初始化完成；\n- 基础架构搭建完成；\n- 核心功能开发中；\n"
                "- 风险：交付延期风险，影响程度高，发生概率中，风险等级中；\n"
                "- 人力缺口两个；\n- 2023-11-15 完成联调。\n")
        r, sess, root = _mk(self.tmp, _TASK, "reports/汇总.md", body)
        r.run()
        self.assertFalse(any((p.get("aggregate") or {}).get("missing") for p in
                             _evs(sess, "evidence.checked")), "逐件引用不误杀")
        self.assertTrue([p for p in _evs(sess, "task.done") if p.get("verdict") == "accept"])

    def test_05_empty_dir_asks(self):
        root = self.tmp / "root5"
        (root / "reports").mkdir(parents=True)
        sess = ce.Session(self.tmp / "s5" / "chat-session.ndjson")

        class _D:
            name = "桩"

            def decompose(self, intent):
                return [{"text": "汇总目录", "target": "reports/汇总.md", "tau": "doc"}]

        seat = ce.DecomposerSeat(_D(), _D(), lambda _n: None)
        eng = ce.ChatEngine(sess, seat, lambda _m: None, root=root, workspace="ws",
                            live=False, mode="guided")
        eng.submit_text(_TASK)
        eng.plan_build()
        self.assertEqual([], _evs(sess, "task.started"), "空目录不得开工")
        self.assertIn("没找到", str(_evs(sess, "hypothesis.progress")),
                      "空目录须规划前问“没找到”")

    def test_06_many_files_capped(self):
        files = {f"{i:02d}.md": f"# 件{i}\n\n第 {i} 件内容。\n" for i in range(1, 26)}
        r, sess, _ = _mk(self.tmp, _TASK, "reports/汇总.md", "（模板）\n", files=files)
        r.run()
        ctx = _evs(sess, "ctx.assembled")[-1]
        self.assertEqual(20, len(ctx.get("sources") or []), "上限 20 件")
        self.assertEqual(5, (ctx.get("source_spec") or {}).get("truncated"), "截断数如实记")


if __name__ == "__main__":
    unittest.main()

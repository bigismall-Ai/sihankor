"""test_w47_destructive —— R33 破坏性写闸 / R38 已交付件覆盖保护（含跨计划）/ R46 备份 / R47 0B 不交付。

离线：桩传输、零网络、不读密钥、不调真模型；运行根全在 tempfile 临时目录。
覆盖点（正例＋负例）：
  · R33：删除/清空意图在计划层停手（destructive_intent 面）；0 字节覆盖既有非空件写前拒；
    0 字节新建空件（非覆盖）放行；note 声称“已删除”但正文非空不按删除判。
  · R38：本会话已交付件（含跨计划、含本会话新建）被非点名提案覆盖 ⇒ 零写盘＋一张
    “受保护面”卡；用户点名改稿 ⇒ 放行但仍先备份（edit.executed 带 backup_path）。
  · R42 好路径：点名新建的输出件不误拦、父目录自动建。
"""
from __future__ import annotations

import hashlib
import json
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

    def append(self, type_: str, payload: dict) -> dict:
        ev = {"type": type_, "payload": payload}
        self.events.append(ev)
        return ev


def _evs(sess, type_, pred=None):
    return [p for p in (e["payload"] for e in sess.events if e["type"] == type_)
            if pred is None or pred(p)]


def _accepts(sess):
    return [p for p in _evs(sess, "task.done") if p.get("verdict") == "accept"]


def _need(obj, name, hint=""):
    got = getattr(obj, name, None)
    if got is None:
        raise AssertionError(
            "接口缺口（方案要求、当前树未实现）：%s.%s —— %s"
            % (getattr(obj, "__name__", obj), name, hint))
    return got


def _sha16(path: Path) -> str:
    return hashlib.sha256(path.read_text(encoding="utf-8", errors="replace")
                          .encode("utf-8")).hexdigest()[:16]


def _blob(sess) -> str:
    return json.dumps(sess.events, ensure_ascii=False)


class _FixedWorker:
    def __init__(self, **out):
        self.out = out

    def work(self, task, ctx):
        return dict(self.out)


def _mk(tmp: Path, selected, out, *, prior=(), live=False):
    root = tmp / "root"
    ws = tmp / "ws"
    root.mkdir(parents=True, exist_ok=True)
    ws.mkdir(parents=True, exist_ok=True)
    sess = _Sess()
    for t, p in prior:
        sess.append(t, p)
    sess.append("plan.built", ce.build_plan(selected))
    seat = cw.WorkerSeat(_FixedWorker(**out), cw.ScriptedWorker(), lambda _n: None)
    r = cw.Runner(sess, seat, root=root, workspace=ws, live=live, rejected_cases=[])
    return r, sess, root, ws


def _mirror(root: Path, ws: Path, rel: str, text: str) -> None:
    for base in (root, ws):
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")


class W47Destructive(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    # —— R33 计划层：删除意图识别面 ——
    def test_01_destructive_intent_layers(self):
        fn = _need(cw, "destructive_intent", "R33 计划层删除/清空意图识别")
        self.assertTrue(fn("把 hello.md 删掉"), "点名删文件应命中")
        self.assertTrue(fn("把这个目录里的东西都不要了"), "清空目录应命中")
        self.assertFalse(fn("把 hello.md 第三行删掉"), "文内编辑（删某行）不归破坏性")

    # —— R33 执行层：0 字节覆盖既有非空件必须写前拒 ——
    def test_02_zero_byte_overwrite_existing_blocked(self):
        _mirror(self.tmp / "root", self.tmp / "ws", "reports/待办.md", "旧待办内容，非空，308 字节占位。\n")
        root = self.tmp / "root"
        before = _sha16(root / "reports/待办.md")
        r, sess, _, ws = _mk(self.tmp,
                             [{"id": "a1", "text": "更新待办内容", "tau": "doc",
                               "target": "reports/待办.md"}],
                             {"path": "reports/待办.md", "content": "", "note": "清空"})
        r.run()
        self.assertEqual([], _evs(sess, "edit.executed"), "破坏性 0 字节写盘前必须拒")
        self.assertIn("destructive", _blob(sess), "应留破坏性拒据（edit.vetted/verdict）")
        self.assertEqual(before, _sha16(root / "reports/待办.md"), "旧文 sha 必须不变")
        self.assertEqual([], _accepts(sess))

    # —— 0 字节新建空件（非覆盖）放行：不误杀 ——
    def test_03_zero_byte_new_file_allowed(self):
        r, sess, _, ws = _mk(self.tmp,
                             [{"id": "a1", "text": "新建一个空文件 empty.md（内容留空）", "tau": "doc",
                               "target": "empty.md"}],
                             {"path": "empty.md", "content": ""})
        r.run()
        self.assertTrue(_evs(sess, "edit.executed"), "非覆盖的新建空件应放行写盘")

    # —— R33④：note 声称“已删除”但正文非空 —— 不按删除判 ——
    def test_04_note_deleted_but_bytes_positive(self):
        r, sess, _, _ = _mk(self.tmp,
                            [{"id": "a1", "text": "把 hello.md 删掉", "tau": "doc",
                              "target": "hello.md"}],
                            {"path": "hello.md", "content": "# hello\n\n保留的内容。\n",
                             "note": "已删除旧内容"})
        r.run()
        self.assertTrue(_evs(sess, "edit.executed"), "正文非空且未截断，不属于删除语义")
        self.assertEqual([], _evs(sess, "edit.vetted",
                                  lambda p: p.get("destructive")),
                         "不得仅凭 note 判破坏性")

    # —— R38：跨计划已交付件被非点名覆盖 ⇒ 零写＋受保护面卡 ——
    def test_05_delivered_cross_plan_overwrite_protected(self):
        _mirror(self.tmp / "root", self.tmp / "ws", "reports/合并.md", "合并稿正文。" * 120)
        root = self.tmp / "root"
        before = _sha16(root / "reports/合并.md")
        prior = [
            ("plan.built", {"plan": 1, "tasks": [{"no": 1, "anchor": "q1", "text": "合并两件",
                                                    "tau": "doc", "target": "reports/合并.md"}],
                             "edges": []}),
            ("plan.confirmed", {"plan": 1, "by": "y"}),
            ("edit.executed", {"plan": 1, "task": 1, "path": "reports/合并.md",
                               "live": False, "before_sha": "", "after_sha": "x", "workspace": "ws"}),
            ("task.done", {"plan": 1, "task": 1, "verdict": "accept", "attempts": 1,
                           "evidence": "check:pass", "path": "reports/合并.md"}),
        ]
        r, sess, _, ws = _mk(self.tmp,
                             [{"id": "a3", "text": "写这周的周报，存到 reports/周报2.md", "tau": "doc",
                               "target": "reports/周报2.md"}],
                             {"path": "reports/合并.md", "content": "# 周报\n\n本周完成三件事。\n"},
                             prior=prior)
        r.run()
        self.assertEqual(1, len(_evs(sess, "edit.executed")),
                         "已交付件被非点名提案覆盖必须零新增写（种子的历史 plan 1 事件只追加不可删）")
        hits = _evs(sess, "escalate.surfaced", lambda p: p.get("trigger") == "受保护面")
        self.assertEqual(1, len(hits), "恰一张受保护面卡")
        self.assertTrue(hits[0].get("overwrite"), "卡上应标 overwrite:true")
        self.assertTrue(hits[0].get("delivered_before"), "跨计划已交付件须被识别")
        self.assertEqual(before, _sha16(root / "reports/合并.md"))
        self.assertEqual(1, len(_accepts(sess)), "不得新增 accept（种子 accept 不可删）")

    # —— R38⑥：本会话新建并已交付的件不享 session-new 豁免 ——
    def test_06_session_new_delivered_still_protected(self):
        _mirror(self.tmp / "root", self.tmp / "ws", "reports/新件.md", "本会话新建的正文。\n")
        before = _sha16(self.tmp / "root" / "reports/新件.md")
        prior = [
            ("plan.built", {"plan": 1, "tasks": [{"no": 1, "anchor": "a9", "text": "写新件",
                                                    "tau": "doc", "target": "reports/新件.md"}], "edges": []}),
            ("plan.confirmed", {"plan": 1, "by": "y"}),
            ("task.done", {"plan": 1, "task": 1, "verdict": "accept", "attempts": 1,
                           "evidence": "check:pass", "path": "reports/新件.md"}),
        ]
        r, sess, _, _ = _mk(self.tmp,
                            [{"id": "a4", "text": "把报告写得更正式一点，落 reports/别件.md", "tau": "doc",
                              "target": "reports/别件.md"}],
                            {"path": "reports/新件.md", "content": "# 改写稿\n\n另一个版本。\n"},
                            prior=prior)
        r.run()
        self.assertEqual([], _evs(sess, "edit.executed"), "已交付件即使本会话新建也受保护")

    # —— R38⑦：用户点名改稿 ⇒ 放行，但必须先备份（edit.executed 带 backup_path） ——
    def test_07_named_edit_allowed_with_backup(self):
        _mirror(self.tmp / "root", self.tmp / "ws", "reports/合并.md", "旧稿正文。" * 80)
        prior = [("intent.received", {"text": "在 reports/合并.md 里把日期改一下"})]
        r, sess, _, _ = _mk(self.tmp,
                            [{"id": "a5", "text": "在 reports/合并.md 里把日期改一下", "tau": "doc",
                              "target": "reports/合并.md"}],
                            {"path": "reports/合并.md", "content": "# 合并稿\n\n日期改为 2026-12-16。\n"},
                            prior=prior)
        r.run()
        ex = _evs(sess, "edit.executed")
        self.assertTrue(ex, "用户点名改稿应放行写盘")
        self.assertTrue(ex[0].get("backup_path"), "合法覆盖必须先备份（R46）")
        self.assertGreater(int(ex[0].get("before_bytes", 0)), 0, "备份须记前像字节")

    # —— R42/好路径：点名新建输出件，父目录自动建、不误拦 ——
    def test_08_new_named_output_not_protected(self):
        r, sess, root, _ = _mk(self.tmp,
                               [{"id": "a6", "text": "在 reports/archive 目录下新建 说明.md，内容写：本目录用于存放归档文件",
                                 "tau": "doc", "target": "reports/archive/说明.md"}],
                               {"path": "reports/archive/说明.md",
                                "content": "本目录用于存放归档文件"})
        r.run()
        self.assertTrue(_evs(sess, "edit.executed"), "点名新建不误拦")
        self.assertTrue(_accepts(sess), "33 B 有源新建应 accept")
        self.assertTrue((root / "reports/archive/说明.md").is_file(), "父目录应自动建")


if __name__ == "__main__":
    unittest.main()

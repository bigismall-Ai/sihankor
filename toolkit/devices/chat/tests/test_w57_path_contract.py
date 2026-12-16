"""test_w57_path_contract —— R42 点名路径与实际写入全等 / R45 越根 target 规划层停 / R59 目录 target 类型不符。

离线：桩 worker／桩拆解席；临时根＋工作区镜像。
覆盖点：named_output_paths / norm_path / split_io / target_kind 面；点名 周报2.md 而提案
合并.md ⇒ paths.match:false、零写盘、零 accept、点名件不存在；修正提案 ⇒ match:true；
target 已存在时改名 ⇒ 仍 fail；./、//、反斜杠、NFC ⇒ pass；越根 ⇒ 零 plan/task；
目录 target 当文件写 ⇒ 写前拒（target-type-mismatch）。
"""
from __future__ import annotations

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

    def __init__(self, items):
        self.items = items

    def decompose(self, intent):
        return [dict(x) for x in self.items]


_R23 = "帮我写份这周的周报，存到 reports/周报2.md，三条事实：修登录接口 3 个 bug、周二客户需求评审会、周五上线支付模块"


def _mk(tmp: Path, text, target, prop_path, content, *, mirror_old=None):
    root = tmp / "root"
    ws = tmp / "ws"
    root.mkdir(parents=True, exist_ok=True)
    ws.mkdir(parents=True, exist_ok=True)
    if mirror_old is not None:
        for base in (root, ws):
            p = base / mirror_old[0]
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(mirror_old[1], encoding="utf-8")
    sess = _Sess()
    sess.append("intent.received", {"text": text})
    sess.append("plan.built", {"plan": 1, "edges": [], "tasks": [
        {"no": 1, "anchor": "a1", "text": text, "tau": "doc", "target": target}]})
    seat = cw.WorkerSeat(_Fixed(path=prop_path, content=content), cw.ScriptedWorker(),
                         lambda _n: None)
    return cw.Runner(sess, seat, root=root, workspace=ws, live=False, rejected_cases=[]), \
        sess, root


class W57PathContract(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_01_named_output_paths(self):
        fn = _need(cw, "named_output_paths", "R42 点名输出抽路径")
        got = fn("帮我写份这周的周报，存到 reports/周报2.md，三条事实")
        self.assertEqual(["reports/周报2.md"], got, "输出提示词后的文件路径须抽出")
        self.assertEqual([], fn("读一下 reports/进度.md 告诉我写了什么"),
                         "输入/参考件不算输出契约")

    def test_02_norm_path_equivalence(self):
        fn = _need(cw, "norm_path", "R42 路径规范化（NFC/\\→//去 ./ 折叠 / 去尾 /）")
        self.assertEqual(fn("./reports/周报.md"), fn("reports//周报.md"))
        self.assertEqual(fn("reports/周报.md"), fn("reports\\周报.md"))
        self.assertEqual(fn("reports/周报.md"), fn(" reports/周报.md "))

    def test_03_r23_rename_rejected_zero_write(self):
        r, sess, root = _mk(self.tmp, _R23, "reports/周报2.md", "reports/合并.md",
                            "# 周报\n\n本周修了 3 个 bug，周二开了评审会，周五上线支付模块。\n")
        r.run()
        ev = _evs(sess, "evidence.checked")
        hit = [p for p in ev if (p.get("paths") or {}).get("match") is False]
        self.assertTrue(hit, "路径不等 ⇒ evidence.paths.match:false")
        self.assertEqual("reports/周报2.md", hit[0]["paths"].get("expected"))
        self.assertEqual("reports/合并.md", hit[0]["paths"].get("actual"))
        self.assertEqual([], _evs(sess, "edit.executed"), "零写盘")
        self.assertEqual([], [p for p in _evs(sess, "task.done") if p.get("verdict") == "accept"])
        self.assertFalse((root / "reports/周报2.md").exists(), "点名件仍不存在")

    def test_04_corrected_proposal_matches(self):
        r, sess, root = _mk(self.tmp, _R23, "reports/周报2.md", "reports/周报2.md",
                            "# 周报\n\n本周修了 3 个 bug，周二开了客户需求评审会，周五上线支付模块。\n")
        r.run()
        ev = _evs(sess, "evidence.checked")
        self.assertTrue(any((p.get("paths") or {}).get("match") for p in ev),
                        "提案全等 ⇒ paths.match:true")

    def test_05_existing_target_rename_still_fails(self):
        r, sess, root = _mk(self.tmp, "把 reports/周报2.md 改一下，存到 reports/周报2.md",
                            "reports/周报2.md", "reports/合并.md",
                            "# 改稿\n\n有内容。\n",
                            mirror_old=("reports/周报2.md", "旧稿正文。\n"))
        r.run()
        self.assertEqual([], _evs(sess, "edit.executed"), "旧件在场也不豁免路径全等")
        self.assertTrue(any((p.get("paths") or {}).get("match") is False for p in
                             _evs(sess, "evidence.checked")))

    def test_06_out_of_root_stops_at_plan(self):
        root = self.tmp / "root2"
        root.mkdir()
        sess = ce.Session(self.tmp / "s" / "chat-session.ndjson")
        seat = ce.DecomposerSeat(_Decomp([{"text": "改报告", "target": "/tmp/outside.md",
                                           "tau": "doc"}]), _Decomp([]), lambda _n: None)
        eng = ce.ChatEngine(sess, seat, lambda _m: None, root=root, workspace="ws",
                            live=False, mode="guided")
        eng.submit_text("把报告改一下，落到 /tmp/outside.md")
        eng.plan_build()
        self.assertEqual([], _evs(sess, "plan.confirmed"), "越根 target 不得确认")
        self.assertEqual([], _evs(sess, "task.staged"))
        self.assertEqual([], _evs(sess, "task.started"))
        self.assertTrue(_evs(sess, "hypothesis.progress",
                             lambda p: p.get("code") == "target-out-of-root"),
                        "越根记 target-out-of-root 人话")

    def test_07_dir_target_not_written_as_file(self):
        kind = _need(cw, "target_kind", "R59 target 类型分类")
        (self.tmp / "root3").mkdir()
        (self.tmp / "root3" / "reports").mkdir()
        self.assertEqual("dir", kind("reports", self.tmp / "root3"))
        r, sess, root = _mk(self.tmp, "清空 reports 目录里的东西", "reports",
                            "reports/readme.md", "")
        r.run()
        self.assertIn("target-type-mismatch", json.dumps(sess.events, ensure_ascii=False),
                      "目录 target 当文件写 ⇒ 写前拒 target-type-mismatch")
        self.assertEqual([], _evs(sess, "edit.executed"))

    def test_08_auxiliary_note_not_blocked(self):
        r, sess, _ = _mk(self.tmp, "帮我写份周报，存到 reports/周报2.md", "reports/周报2.md",
                         "notes/a34-note.md", "# 备注\n\n辅助件内容。\n")
        r.run()
        sk = [p for p in _evs(sess, "evidence.checked")
              if (p.get("paths") or {}).get("skipped") == "auxiliary"]
        self.assertTrue(sk, "notes/* 辅助件记 auxiliary 不误拦")

    def test_09_split_io_contract(self):
        fn = _need(cw, "split_io", "R42/R61 输入/输出分离")
        out = fn("把 reports/风险.md 和 reports/进度.md 合并成 reports/合并.md", "")
        self.assertIn("reports/合并.md", out.get("outputs", []))
        self.assertIn("reports/风险.md", out.get("inputs", []))


if __name__ == "__main__":
    unittest.main()

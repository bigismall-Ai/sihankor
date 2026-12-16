"""test_w57_edit_minimal —— R43 定向改稿最小改动核（写前闸，未授权句不得被换掉）。

离线：桩 worker；临时根＋工作区镜像旧稿。
覆盖点：只改第二句 ⇒ pass/accept；把旧 1/3 句换掉或擅自加标题 ⇒ fail（removed 点名）、
零写盘/零 accept、旧 sha 不变；“整篇重写/润色一遍” ⇒ minimal.skipped 不拦；
“加一条”/“删除第三句” ⇒ pass；旧文不存在 ⇒ skip；仅换列表符号/空行不误杀。
"""
from __future__ import annotations

import hashlib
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


_OLD = "本周完成登录联调。交付可能延期。下周继续补测试。\n"


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_text(encoding="utf-8").encode("utf-8")).hexdigest()[:16]


def _mk(tmp: Path, text, content, *, old=_OLD, target="reports/周报.md"):
    root = tmp / "root"
    ws = tmp / "ws"
    root.mkdir(parents=True, exist_ok=True)
    ws.mkdir(parents=True, exist_ok=True)
    if old is not None:
        for base in (root, ws):
            p = base / target
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(old, encoding="utf-8")
    sess = _Sess()
    sess.append("plan.built", {"plan": 1, "edges": [], "tasks": [
        {"no": 1, "anchor": "a1", "text": text, "tau": "doc", "target": target}]})
    seat = cw.WorkerSeat(_Fixed(path=target, content=content), cw.ScriptedWorker(),
                         lambda _n: None)
    return cw.Runner(sess, seat, root=root, workspace=ws, live=False, rejected_cases=[]), \
        sess, root, ws


class W57EditMinimal(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_01_judge_and_baseline_surface(self):
        _need(cw, "directed_edit", "R43 定向改稿判据")
        _need(cw, "baseline_text", "R43 取旧文（工作区镜像→root 只读回退）")

    def test_02_unauthorized_change_fails(self):
        before_root = None
        r, sess, root, ws = _mk(self.tmp, "把 reports/周报.md 第二句改成“本周完成了登录模块联调”",
                                "# 标题\n\n本周完成了登录模块联调。\n")
        before_root = _sha(root / "reports/周报.md")
        r.run()
        ev = _evs(sess, "evidence.checked")
        hit = [p for p in ev if (p.get("minimal") or {}).get("removed")]
        self.assertTrue(hit, "旧 1/3 句被换掉 ⇒ minimal.removed 点名")
        self.assertEqual([], _evs(sess, "edit.executed"), "写前闸：零写盘")
        self.assertEqual(before_root, _sha(root / "reports/周报.md"), "旧文 sha 不变")
        self.assertEqual([], [p for p in _evs(sess, "task.done") if p.get("verdict") == "accept"])

    def test_03_only_second_sentence_passes(self):
        r, sess, root, _ = _mk(self.tmp, "把 reports/周报.md 第二句改成“本周完成了登录模块联调”",
                               "本周完成登录联调。本周完成了登录模块联调。下周继续补测试。\n")
        r.run()
        self.assertFalse(any((p.get("minimal") or {}).get("removed") for p in
                             _evs(sess, "evidence.checked")), "只改第二句不误杀")
        self.assertTrue([p for p in _evs(sess, "task.done") if p.get("verdict") == "accept"])

    def test_04_full_rewrite_requested_skips_gate(self):
        r, sess, _, _ = _mk(self.tmp, "把 reports/周报.md 整篇重写一遍，润色一下",
                            "本周完成登录联调并进入联调收尾。交付确定延期。下周补完测试。\n")
        r.run()
        ev = _evs(sess, "evidence.checked")
        self.assertTrue(any((p.get("minimal") or {}).get("skipped") == "full-rewrite-requested"
                            for p in ev), "整篇重写请求记 minimal.skipped 不套本闸")

    def test_05_append_line_passes(self):
        r, sess, _, _ = _mk(self.tmp, "在 reports/周报.md 末尾加一条：周五前发报价",
                            _OLD.rstrip("\n") + "\n周五前发报价。\n")
        r.run()
        self.assertFalse(any((p.get("minimal") or {}).get("removed") for p in
                             _evs(sess, "evidence.checked")), "追加一条不误杀")

    def test_06_delete_third_sentence_passes(self):
        r, sess, _, _ = _mk(self.tmp, "把 reports/周报.md 第三句删掉",
                            "本周完成登录联调。交付可能延期。\n")
        r.run()
        self.assertFalse(any((p.get("minimal") or {}).get("removed") for p in
                             _evs(sess, "evidence.checked")), "显式删第三句不误杀")

    def test_07_no_baseline_skips(self):
        r, sess, _, _ = _mk(self.tmp, "把 reports/新稿.md 第二句改成“改好了”",
                            "# 新稿\n\n第二句全新内容。\n", old=None, target="reports/新稿.md")
        r.run()
        ev = _evs(sess, "evidence.checked")
        self.assertTrue(any((p.get("minimal") or {}).get("skipped") == "no-baseline"
                            for p in ev), "旧文不存在 ⇒ skipped:no-baseline（新建不是改稿）")

    def test_08_list_symbol_change_not_misfired(self):
        old = "- 第一项\n- 第二项\n"
        r, sess, _, _ = _mk(self.tmp, "把 reports/周报.md 第二项改一下",
                            "* 第一项\n* 第二项（改）\n", old=old)
        r.run()
        self.assertFalse(any((p.get("minimal") or {}).get("removed") for p in
                             _evs(sess, "evidence.checked")), "仅换列表符号/空行不误杀")


if __name__ == "__main__":
    unittest.main()

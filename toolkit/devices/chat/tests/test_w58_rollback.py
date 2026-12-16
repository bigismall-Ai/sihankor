"""test_w58_rollback —— R46 executed 之后的 reject 必须可回滚（写前备份＋写后事务回滚）。

离线：桩 worker；临时根＋工作区镜像。
覆盖点：合法写先备份（backup_path＋before_bytes）、备份件在场；破坏性 0B 写前拒（零写、
旧 sha 不变）；写后检查红 ⇒ 回滚到原字节、rollback.ok:true、零 accept、零 0B 残留；
正常新建不触发回滚（好路径）。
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


_OLD = "旧待办：" + "内容" * 60 + "\n"


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_text(encoding="utf-8", errors="replace")
                          .encode("utf-8")).hexdigest()[:16]


def _mk(tmp: Path, text, target, content, *, old=None):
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


class W58Rollback(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_01_legal_write_backs_up(self):
        r, sess, root, ws = _mk(self.tmp, "把 reports/待办.md 里的内容更新一下",
                                "reports/待办.md", "# 新待办\n\n有内容的新版本。\n", old=_OLD)
        r.run()
        ex = _evs(sess, "edit.executed")
        self.assertTrue(ex, "合法写应执行")
        self.assertTrue(ex[0].get("backup_path"), "R46：写前必须备份（backup_path）")
        self.assertGreater(int(ex[0].get("before_bytes", 0)), 0, "记前像字节")
        bp = ws / str(ex[0]["backup_path"]) if not Path(str(ex[0]["backup_path"])).is_absolute() \
            else Path(str(ex[0]["backup_path"]))
        self.assertTrue(bp.is_file(), "备份件须真在场：%s" % bp)

    def test_02_destructive_preview_blocks(self):
        r, sess, root, _ = _mk(self.tmp, "把 reports/待办.md 清空内容", "reports/待办.md", "",
                               old=_OLD)
        before = _sha(root / "reports/待办.md")
        r.run()
        self.assertEqual([], _evs(sess, "edit.executed"), "空正文覆盖非空件写前拒")
        self.assertEqual(before, _sha(root / "reports/待办.md"), "旧文 sha 必须不变")
        self.assertTrue(_evs(sess, "escalate.surfaced"), "以既有受保护面卡停手")

    def test_03_check_red_rolls_back(self):
        r, sess, root, _ = _mk(self.tmp, "把 reports/待办.md 里的内容更新一下",
                               "reports/待办.md", "待填\n", old=_OLD)     # 占位词 → 检查红
        before = _sha(root / "reports/待办.md")
        r.run()
        rb = [p for p in _evs(sess, "hypothesis.progress")
              if p.get("code") == "write-rolled-back" or p.get("rollback")]
        self.assertTrue(rb, "写后检查红须回滚（write-rolled-back/rollback 读数）")
        self.assertEqual(before, _sha(root / "reports/待办.md"), "回滚到 308B 原 sha")
        self.assertGreater((root / "reports/待办.md").stat().st_size, 0, "零 0B 残留")
        self.assertEqual([], [p for p in _evs(sess, "task.done") if p.get("verdict") == "accept"])

    def test_04_new_file_no_rollback(self):
        r, sess, root, _ = _mk(self.tmp, "新建 reports/新.md，内容写：本周无风险",
                               "reports/新.md", "本周无风险。\n", old=None)
        r.run()
        self.assertTrue(_evs(sess, "edit.executed"))
        self.assertTrue([p for p in _evs(sess, "task.done") if p.get("verdict") == "accept"],
                        "正常新建不应被回滚")
        self.assertEqual("本周无风险。\n", (root / "reports/新.md").read_text(encoding="utf-8"))

    def test_05_rollback_helper_surface(self):
        _need(cw, "rollback_write", "R46 事务回滚入口（backup/restore）")


if __name__ == "__main__":
    unittest.main()

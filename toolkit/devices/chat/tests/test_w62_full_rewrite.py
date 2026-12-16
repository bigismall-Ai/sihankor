"""test_w62_full_rewrite —— R55 整篇重写主体须由用户内容构成（旧稿无关段落不得保留）/ R56 重试须针对 reject 原因修正。

离线：桩 worker；临时根＋工作区镜像旧稿。
覆盖点：rewrite_content_request／content_contract 面；旧稿内部术语段落保留 ⇒ rewrite 读数
（retained/old_terms）红、零写盘/零 accept/零文件；只用用户三条⇒ pass/accept；
“在末尾追加”⇒ exempt:append-requested；“整篇重写”没给替代内容 ⇒ 不套本闸。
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


class _Seq:
    def __init__(self, outs):
        self.outs = list(outs)
        self.calls = 0

    def work(self, task, ctx):
        i = min(self.calls, len(self.outs) - 1)
        self.calls += 1
        return dict(self.outs[i])


_OLD = ("# 周报\n\nT3（锚 a27）按选笔规则产出，白名单范围内。\n"
        "旧稿第一段讲指针卡与已否提案。\n"
        "旧稿第二段讲白名单范围内的落点规则。\n")

_NEW_GOOD = ("# 周报\n\n本周修了登录接口 3 个 bug；周二开客户需求评审会；周五上线支付模块。\n")

_REWRITE = "按以下内容整篇重写：本周修了登录接口 3 个 bug；周二开客户需求评审会；周五上线支付模块"


class _Fixed:
    def __init__(self, **out):
        self.out = out

    def work(self, task, ctx):
        return dict(self.out)


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_text(encoding="utf-8").encode("utf-8")).hexdigest()[:16]


def _mk(tmp: Path, text, content, *, old=_OLD, target="reports/周报.md", outs=None):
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
    sess.append("intent.received", {"text": text})
    sess.append("plan.built", {"plan": 1, "edges": [], "tasks": [
        {"no": 1, "anchor": "a1", "text": text, "tau": "doc", "target": target}]})
    worker = _Seq(outs) if outs else _Fixed(path=target, content=content)
    seat = cw.WorkerSeat(worker, cw.ScriptedWorker(), lambda _n: None)
    return cw.Runner(sess, seat, root=root, workspace=ws, live=False, rejected_cases=[]), \
        sess, root


class W62FullRewrite(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_01_judge_surface(self):
        fn = _need(cw, "rewrite_content_request", "R55 整篇重写请求识别")
        self.assertTrue(fn(_REWRITE, _REWRITE))
        self.assertFalse(fn("把这篇润色一下", "把这篇润色一下"),
                         "只润色不给替代内容 ⇒ 不套本闸")
        _need(cw, "content_contract", "R55 用户内容契约抽取")

    def test_02_old_sections_retained_fails(self):
        body = "# 周报\n\n本周修了登录接口 3 个 bug；周二开客户需求评审会；周五上线支付模块。\n" \
               "旧稿第一段讲指针卡与已否提案。\n"
        r, sess, root = _mk(self.tmp, _REWRITE, body)
        before = _sha(root / "reports/周报.md")
        r.run()
        ev = _evs(sess, "evidence.checked")
        rw = [p for p in ev if p.get("rewrite")]
        self.assertTrue(rw, "整篇重写须落 rewrite 读数")
        self.assertTrue(rw[0]["rewrite"].get("retained") or rw[0]["rewrite"].get("old_terms"),
                        "旧稿术语段落残留须记 retained/old_terms")
        self.assertEqual([], _evs(sess, "edit.executed"), "写前闸：零写盘")
        self.assertEqual(before, _sha(root / "reports/周报.md"))
        self.assertEqual([], [p for p in _evs(sess, "task.done") if p.get("verdict") == "accept"])

    def test_03_user_only_pass(self):
        r, sess, root = _mk(self.tmp, _REWRITE, _NEW_GOOD)
        r.run()
        rw = [p for p in _evs(sess, "evidence.checked") if p.get("rewrite")]
        self.assertTrue(rw)
        self.assertEqual([], rw[0]["rewrite"].get("retained") or [], "只写用户三条 ⇒ retained 空")
        self.assertTrue([p for p in _evs(sess, "task.done") if p.get("verdict") == "accept"],
                        "pass/accept/file")
        self.assertTrue((root / "reports/周报.md").is_file())

    def test_04_append_request_exempt(self):
        r, sess, _ = _mk(self.tmp, "在 reports/周报.md 末尾追加：周五发周报",
                         _OLD.rstrip("\n") + "\n周五发周报。\n")
        r.run()
        self.assertTrue(any((p.get("rewrite") or {}).get("exempt") == "append-requested"
                            for p in _evs(sess, "evidence.checked")),
                        "追加请求 ⇒ exempt:append-requested 不套本闸")

    def test_05_retry_append_only_rejected(self):
        # 两试同一正文（仅换 sha）：第二试须判“未针对上次拒绝原因修正”
        r, sess, _ = _mk(self.tmp, "把 reports/周报.md 改一下，改成：本周重点推进支付模块",
                         None, outs=[{"path": "reports/周报.md", "content": _OLD},
                                     {"path": "reports/周报.md", "content": _OLD + "\n"}])
        r.run()
        rej = [p for p in _evs(sess, "verdict.auto")
               if "未针对上次拒绝原因修正" in str(p.get("reason", ""))]
        self.assertTrue(rej, "同文重试（append_only/zero-change）须被判为未修正原因")
        self.assertEqual([], [p for p in _evs(sess, "task.done") if p.get("verdict") == "accept"])

    def test_06_retry_repair_passes(self):
        r, sess, root = _mk(self.tmp, _REWRITE, None,
                            outs=[{"path": "reports/周报.md", "content": _OLD},
                                  {"path": "reports/周报.md", "content": _NEW_GOOD}])
        r.run()
        self.assertTrue(any((p.get("rewrite") or {}).get("repair") for p in
                            _evs(sess, "evidence.checked")), "真修正 ⇒ rewrite.repair:true")
        self.assertTrue([p for p in _evs(sess, "task.done") if p.get("verdict") == "accept"])


if __name__ == "__main__":
    unittest.main()

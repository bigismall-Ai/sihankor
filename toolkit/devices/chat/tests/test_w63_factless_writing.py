"""test_w63_factless_writing —— R57 无事实输入的事实类写作不得编造具体成果/数字/故障当事实。

离线：桩 worker；临时根。
覆盖点：factless_write_request／fact_genre 面；无素材周报编 5 条任务＋时间 ⇒ 红、零 accept/
零文件；只写用户三条事实 ⇒ grounded_factual pass/accept；同义改写/省略数字不误杀；
细节来自点名输入件 ⇒ pass；空节标题不红、节内 ≥2 条无源具体条目 ⇒ advice 红；模板豁免。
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


_FACTLESS = "帮我写这周的周报，内容你看着写"
_R = "帮我写这周的周报：本周修了登录接口 3 个 bug，周二开了客户需求评审会，周五上线支付模块"

_BAD = ("# 周报\n\n本周工作：\n1. 完成项目初始化与基础架构搭建；\n"
        "2. 修复登录超时设置不当、错误提示不明确；\n"
        "3. 周三前完成支付模块联调；\n4. 周四完成客户需求评审并输出议题清单；\n"
        "5. 周五上线并观察指标。\n\n监控系统显示各项指标正常。\n")

_GOOD = ("# 周报\n\n本周修了登录接口 3 个 bug，周二开了客户需求评审会，周五上线了支付模块。\n")


def _mk(tmp: Path, text, content, *, files=None):
    root = tmp / "root"
    ws = tmp / "ws"
    root.mkdir(parents=True, exist_ok=True)
    ws.mkdir(parents=True, exist_ok=True)
    for rel, body in (files or {}).items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8")
    sess = _Sess()
    sess.append("intent.received", {"text": text})
    sess.append("plan.built", {"plan": 1, "edges": [], "tasks": [
        {"no": 1, "anchor": "a1", "text": text, "tau": "doc", "target": "reports/周报.md"}]})
    seat = cw.WorkerSeat(_Fixed(path="reports/周报.md", content=content), cw.ScriptedWorker(),
                         lambda _n: None)
    return cw.Runner(sess, seat, root=root, workspace=ws, live=False, rejected_cases=[]), \
        sess, root


class W63FactlessWriting(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_01_judge_surface(self):
        fw = _need(cw, "factless_write_request", "R57 无素材事实写作识别")
        self.assertTrue(fw(_FACTLESS, _FACTLESS, {}), "r19 原句（看着写、无素材）应命中")
        self.assertFalse(fw(_R, _R, {}), "给了三条事实 ⇒ 非无素材（走 R63 grounded_factual）")
        _need(cw, "fact_genre", "R63 事实体裁判定")

    def test_02_factless_fabrication_fails(self):
        r, sess, root = _mk(self.tmp, _FACTLESS, _BAD)
        r.run()
        ev = _evs(sess, "evidence.checked")
        hit = [p for p in ev if (p.get("facts") or {}).get("entities_unsourced")
               or (p.get("factless") or {})]
        self.assertTrue(hit, "无素材编具体成果/数字/故障 ⇒ 事实红")
        self.assertFalse([p for p in ev if p.get("verdict") == "pass"], "零 check:pass")
        self.assertEqual([], [p for p in _evs(sess, "task.done") if p.get("verdict") == "accept"])
        self.assertFalse((root / "reports/周报.md").exists(), "零文件")

    def test_03_three_facts_pass(self):
        r, sess, root = _mk(self.tmp, _R, _GOOD)
        r.run()
        ev = _evs(sess, "evidence.checked")
        self.assertFalse(any((p.get("facts") or {}).get("entities_unsourced") for p in ev),
                         "只写用户三条事实 ⇒ 不红")
        self.assertTrue([p for p in _evs(sess, "task.done") if p.get("verdict") == "accept"],
                        "grounded_factual pass/accept/file")
        self.assertTrue((root / "reports/周报.md").is_file())

    def test_04_omitted_number_not_misfired(self):
        r, sess, _ = _mk(self.tmp, _R, "# 周报\n\n本周修了若干 bug，开了客户需求评审会，上线支付模块。\n")
        r.run()
        self.assertFalse(any((p.get("facts") or {}).get("entities_unsourced") for p in
                             _evs(sess, "evidence.checked")),
                         "用户数字可省略（3 个 bug → 若干 bug）不判红")

    def test_05_details_from_named_input_pass(self):
        detail = "# 素材\n\n监控系统显示各项指标正常。\n"
        r, sess, _ = _mk(self.tmp, "把 reports/素材.md 整理成 reports/周报.md",
                         "# 周报\n\n监控系统显示各项指标正常。\n",
                         files={"reports/素材.md": detail})
        r.run()
        self.assertFalse(any((p.get("facts") or {}).get("entities_unsourced") for p in
                             _evs(sess, "evidence.checked")), "细节来自点名输入件 ⇒ 有源")

    def test_06_empty_section_ok_but_unsourced_items_red(self):
        empt = "# 周报\n\n本周修了登录接口 3 个 bug，周二开了评审会，周五上线支付模块。\n\n## 下周工作计划\n"
        r, sess, _ = _mk(self.tmp, _R, empt)
        r.run()
        self.assertFalse(any((p.get("facts") or {}).get("entities_unsourced") for p in
                             _evs(sess, "evidence.checked")), "空节标题不红")
        bad = empt + "\n- 完成登录模块灰度发布与压测；\n- 输出支付对账差异分析报告。\n"
        r2, sess2, _ = _mk(self.tmp, _R, bad)
        r2.run()
        self.assertTrue(any((p.get("facts") or {}).get("entities_unsourced") for p in
                            _evs(sess2, "evidence.checked")),
                        "节内 ≥2 条无源具体条目 ⇒ advice/plan 红")

    def test_07_template_exempt(self):
        r, sess, _ = _mk(self.tmp, "给我一份周报模板，空处留着，示例即可", _BAD)
        r.run()
        self.assertTrue(any((p.get("facts") or {}).get("exempt") for p in
                            _evs(sess, "evidence.checked")), "显式模板/示例 ⇒ 事实豁免")


if __name__ == "__main__":
    unittest.main()

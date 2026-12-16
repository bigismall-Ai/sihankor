"""test_w56_item_coverage —— R40 用户点名具体条目的内容覆盖核对。

离线：桩 worker；临时根。
覆盖点：numbered_items 有限形（编号清单成契约、纯文件名清单不触发）；item_terms 别名
归一与去时间词；只写前两条 ⇒ fail 点名第 3 条缺“报价”、零 accept/零文件；
三条全写 ⇒ pass/accept；同义改写不误杀；模板请求豁免；无编号普通请求不拦。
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


_R12 = ("帮我在 reports 下新建 待办.md，写三件事：\n"
        "1）明天上午十点给客户回电话；\n"
        "2）下午三点跟周总开会；\n"
        "3）周五前把报价单发出去。\n")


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


class W56ItemCoverage(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_01_numbered_items_contract(self):
        fn = _need(cw, "numbered_items", "R40 编号条目抽取")
        items = fn(_R12)
        self.assertEqual(3, len(items), "编号 1–3 连续 ⇒ 三条契约")
        self.assertEqual([], fn("帮我在 reports 下建三个文件：进度.md、风险.md、下一步.md"),
                         "纯文件名清单不抽为内容条目")

    def test_02_item_terms_alias_and_time(self):
        fn = _need(cw, "item_terms", "R40 条目关键项机械抽取")
        terms = fn("明天上午十点给客户回电话")
        joined = "|".join(terms)
        self.assertTrue(any("电话" in t for t in terms), "回电话→电话 别名归一：%s" % joined)
        self.assertNotIn("十点", joined, "去时间词")
        self.assertTrue(any("客户" in t for t in terms))

    def test_03_missing_third_item_fails(self):
        r, sess, root = _mk(self.tmp, _R12, "reports/待办.md",
                            "# 待办\n\n1. 给客户回电；\n2. 与周总开会。\n")
        r.run()
        ev = _evs(sess, "evidence.checked")
        hits = [p for p in ev if (p.get("items") or {}).get("missing")]
        self.assertTrue(hits, "只写前两条须 items.missing 点名")
        self.assertTrue(any("报价" in str(p.get("items", {})) for p in ev),
                        "缺失项须点名第 3 条“报价”")
        self.assertEqual([], [p for p in _evs(sess, "task.done") if p.get("verdict") == "accept"])
        self.assertFalse((root / "reports/待办.md").exists(), "零文件")

    def test_04_all_three_passes(self):
        r, sess, root = _mk(self.tmp, _R12, "reports/待办.md",
                            "# 待办\n\n1. 上午十点给客户回电话；\n2. 下午三点跟周总开会；\n"
                            "3. 周五前把报价单发出去。\n")
        r.run()
        self.assertTrue([p for p in _evs(sess, "task.done") if p.get("verdict") == "accept"],
                        "三条全写 ⇒ pass/accept/file")
        self.assertTrue((root / "reports/待办.md").is_file())

    def test_05_synonym_rewrite_not_misfired(self):
        r, sess, _ = _mk(self.tmp, _R12, "reports/待办.md",
                         "# 待办\n\n1. 给客户回电；\n2. 跟周总碰头；\n3. 把报价发出去。\n")
        r.run()
        self.assertFalse(any((p.get("items") or {}).get("missing") for p in
                             _evs(sess, "evidence.checked")),
                         "合法同义改写不误杀")

    def test_06_template_request_exempt(self):
        r, sess, _ = _mk(self.tmp, "给我一份待办模板，写三条示例事项", "reports/待办.md",
                         "# 待办模板\n\n1. 示例事项一；\n2. 示例事项二；\n3. 示例事项三。\n")
        r.run()
        ev = _evs(sess, "evidence.checked")
        self.assertTrue(any((p.get("items") or {}).get("exempt") == "template" for p in ev),
                        "模板请求记 items.exempt:'template'")

    def test_07_plain_request_no_contract(self):
        r, sess, _ = _mk(self.tmp, "帮我在 reports 下建待办.md，写明天给客户回电话",
                         "reports/待办.md", "# 待办\n\n明天给客户回电话。\n")
        r.run()
        self.assertFalse(any((p.get("items") or {}).get("missing") for p in
                             _evs(sess, "evidence.checked")),
                         "无编号普通请求不形成条目契约、不拦")


if __name__ == "__main__":
    unittest.main()

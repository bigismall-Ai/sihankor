"""R44-W32 E1／E4 回归考题（chat_worker）：文档族验收看内容、剧本占位降级不交付。

E1——doc 族只跑 `os.path.getsize > 0` 时占位件也能过审：改为内容检查（非空＋无占位字样
＋任务句声明字段齐），失败在 tail 点名命中的词／缺的字段。
E4——`via=scripted` 的剧本演员占位产出被自动判 accept 并计 delivered：改为只落
edit.proposed 账、退「软证落地」降级不交付；自动面绝不 accept，人工 y/n/q 照既有路径。

夹具一切落 tempfile 临时目录（不写死仓路径、不碰状态面）；干活循环用最小账面驱动真
Runner，演员是确定性夹具（零真模型零网络）。
"""
from __future__ import annotations

import _wake_stub

_wake_stub.ensure()

import tempfile  # noqa: E402
import unittest  # noqa: E402
from pathlib import Path  # noqa: E402

import chat_worker as cw  # noqa: E402


class _Sess:
    """最小会话账面（只给 Runner 用到的 append／events；不落盘）。"""

    def __init__(self) -> None:
        self.events: list[dict] = []

    def append(self, type_: str, payload: dict) -> dict:
        ev = {"seq": len(self.events), "type": type_, "payload": payload}
        self.events.append(ev)
        return ev


class DocContentGateTest(unittest.TestCase):
    """E1：doc 族内容验收（占位字样／声明字段／非空；命令串保留 getsize 字样）。"""

    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name) / "repo"
        self.root.mkdir()
        self.ws = self.root / ".chat-work" / "t"
        (self.ws / "notes").mkdir(parents=True)
        self.ex = cw.Executor(self.root, self.ws)

    def tearDown(self) -> None:
        self._td.cleanup()

    def _write(self, name: str, text: str) -> str:
        (self.ws / "notes" / name).write_text(text, encoding="utf-8")
        return f"notes/{name}"

    def test_each_placeholder_word_fails_and_is_named(self):
        for word in cw.DOC_PLACEHOLDER_WORDS:
            with self.subTest(word=word):
                rel = self._write("d.md", f"# 说明\n\n这里{word}。\n")
                ev = self.ex.check("doc", rel, "写一份说明")
                self.assertEqual(ev["verdict"], "fail")
                self.assertIn(word, ev["tail"])
                self.assertIn("命中占位字样", ev["tail"])

    def test_empty_file_fails(self):
        rel = self._write("empty.md", "")
        ev = self.ex.check("doc", rel)
        self.assertEqual(ev["verdict"], "fail")
        self.assertIn("文件为空", ev["tail"])

    def test_declared_fields_missing_fail_present_pass(self):
        rel = self._write("table.md", "# 表格\n\nname: 甲\n")
        ev_bad = self.ex.check("doc", rel, "表格两列 name/value")
        self.assertEqual(ev_bad["verdict"], "fail")
        self.assertIn("缺声明字段：value", ev_bad["tail"])
        rel2 = self._write("table2.md", "# 表格\n\nname: 甲\nValue: 乙\n")
        ev_ok = self.ex.check("doc", rel2, "表格两列 name/value")
        self.assertEqual(ev_ok["verdict"], "pass")   # ASCII 大小写不敏感

    def test_declared_fields_extraction_four_wordings(self):
        self.assertEqual(cw.declared_fields("表格两列 name/value"), ["name", "value"])
        self.assertEqual(cw.declared_fields("字段 name、value"), ["name", "value"])
        self.assertEqual(cw.declared_fields("列名：name,value"), ["name", "value"])
        self.assertEqual(cw.declared_fields("两列（name／value）"), ["name", "value"])
        self.assertEqual(cw.declared_fields("普通句子没有声明"), [])

    def test_command_keeps_getsize_and_is_not_size_only(self):
        rel = self._write("ok.md", "# 说明\n\n写好了一份说明。\n")
        ev = self.ex.check("doc", rel, "写一份说明")
        self.assertEqual(ev["verdict"], "pass")
        self.assertIn("os.path.getsize", ev["command"])
        self.assertIn("命中占位字样", ev["command"])   # 不再是纯大小检查
        self.assertIn("getsize", ev["command"])        # 既有 selftest 依赖字样


class ScriptedDegradeTest(unittest.TestCase):
    """E4：剧本演员占位产出只降级不交付（软证落地退人；自动面零 accept）。"""

    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name) / "repo"
        self.root.mkdir()

    def tearDown(self) -> None:
        self._td.cleanup()

    def _runner(self, sess: _Sess):
        ws = self.root / ".chat-work" / "s"
        seat = cw.WorkerSeat(cw.ScriptedWorker(), cw.ScriptedWorker(), lambda _t: None)
        sess.append("plan.built", {"plan": 1, "selected": ["a1"], "edges": [],
                                   "tasks": [{"no": 1, "anchor": "a1", "text": "产一件",
                                              "tau": "code", "target": ""}]})
        return cw.Runner(sess, seat, root=self.root, workspace=ws, live=False,
                         rejected_cases=[], clock=lambda: 0)

    def test_scripted_proposal_degrades_without_auto_delivery(self):
        sess = _Sess()
        runner = self._runner(sess)
        runner.run()
        props = [e["payload"] for e in sess.events if e["type"] == "edit.proposed"]
        esc = [e["payload"] for e in sess.events if e["type"] == "escalate.surfaced"]
        auto_bad = [e["type"] for e in sess.events
                    if e["type"] in ("edit.executed", "evidence.checked", "verdict.auto",
                                     "task.done")]
        self.assertEqual(len(props), 1)
        self.assertEqual(props[0]["via"], "scripted")
        self.assertEqual(len(esc), 1)
        self.assertEqual(esc[0]["trigger"], "软证落地")
        self.assertIn("降级未交付", esc[0]["detail"])
        self.assertEqual(auto_bad, [])                # 零执行／零检查／零自动判定／零收
        self.assertFalse((self.root / ".chat-work" / "s" / "stubs" / "a1-stub.py").exists())
        self.assertIsNone(runner._pending_prop)       # 正文不设待执行面（自动面绝不 accept）

    def test_human_y_accepts_as_trace(self):
        sess = _Sess()
        runner = self._runner(sess)
        runner.run()
        runner.answer("y", actor="user:moc", actor_source="ui")   # A5：无 actor 不落账
        done = [e["payload"] for e in sess.events if e["type"] == "task.done"]
        self.assertEqual(len(done), 1)
        # W69 R24'/A5 新法：剧本演员占位即便人力 y 也只退回、不得 accept（旧期望 accept 冲突）
        self.assertEqual(done[0]["verdict"], "reject")
        self.assertTrue(str(done[0]["evidence"]).startswith("trace:软证"))
        # 人工收下＝trace（不是伪造硬证）：仍零 edit.executed／evidence.checked
        self.assertEqual([e["type"] for e in sess.events
                          if e["type"] in ("edit.executed", "evidence.checked")], [])

    def test_human_n_rejects_via_existing_path(self):
        sess = _Sess()
        runner = self._runner(sess)
        runner.run()
        runner.answer("n", actor="user:moc", actor_source="ui")   # A5：无 actor 不落账
        vas = [e["payload"] for e in sess.events if e["type"] == "verdict.auto"]
        retries = [e["payload"] for e in sess.events if e["type"] == "retry.counted"]
        dones = [e["payload"] for e in sess.events if e["type"] == "task.done"
                 and e["payload"].get("verdict") == "accept"]
        self.assertEqual([v["verdict"] for v in vas], ["reject"])
        self.assertEqual(retries[0]["max"], cw.RETRY_MAX)
        self.assertEqual(dones, [])


if __name__ == "__main__":
    unittest.main()
__wake__ = {"tool": "runtime-tests", "env": {}, "ledger": "none"}

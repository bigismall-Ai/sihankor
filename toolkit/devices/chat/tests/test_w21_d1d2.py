"""chat（chat_worker D1/D2）回归考题（R42-W21）：前序成功任务产出内容进上下文＋
落点撞自家读入源文件写前拦。

跑法（以设备卡 acceptance_cmd 为准，cwd＝仓根）：
    python3 -m unittest discover -s toolkit/devices/chat/tests

夹具一切落 tempfile 临时目录（不写死仓路径、不读真仓、不碰状态面）；干活循环用
最小账面（append/events 两件）驱动真 Runner，演员是确定性夹具（零真模型零网络）。
"""
from __future__ import annotations

import _wake_stub

_wake_stub.ensure()

import tempfile  # noqa: E402
import tomllib  # noqa: E402
import unittest  # noqa: E402
from pathlib import Path  # noqa: E402

import chat_worker as cw  # noqa: E402
import desk_wake  # noqa: E402 唤醒面取位（真面或最小桩，由 _wake_stub 定）


def _dropped_why() -> set[str]:
    """逐出 why 闭集现读法源（测试不抄闭集字面量；位置按键取）。"""
    law = desk_wake.path_join("core_law", "context-kinds.toml")
    return set(tomllib.loads(law.read_text(encoding="utf-8"))["dropped_why"]["closed"])


class _Sess:
    """最小会话账面（只给 Runner 用到的 append／events；不落盘）。"""

    def __init__(self) -> None:
        self.events: list[dict] = []

    def append(self, type_: str, payload: dict) -> dict:
        ev = {"seq": len(self.events), "type": type_, "payload": payload}
        self.events.append(ev)
        return ev


class _Worker:
    """确定性夹具演员：按任务句里给的路径与内容原样提案。"""

    def __init__(self, path: str, content) -> None:
        self.path = path
        self.content = content

    def work(self, task: dict, ctx: dict) -> dict:
        content = self.content(ctx) if callable(self.content) else self.content
        return {"path": self.path, "content": content, "note": "夹具演员", "via": "fixture"}


def _done(task_no: int, verdict: str = "accept", path: str = "") -> list[dict]:
    return [{"type": "edit.proposed",
             "payload": {"task": task_no, "attempt": 1, "path": path}},
            {"type": "task.done",
             "payload": {"task": task_no, "verdict": verdict, "path": path}}]


def _plan(*rows: tuple[int, str, str, str]) -> dict:
    """rows＝(no, tau, target, text)。"""
    return {"plan": 1, "selected": [f"a{r[0]}" for r in rows],
            "tasks": [{"no": r[0], "anchor": f"a{r[0]}", "tau": r[1], "target": r[2],
                       "text": r[3]} for r in rows],
            "edges": []}


class PriorOutputContextTest(unittest.TestCase):
    """①跨 τ 前序成功任务落点产出全文进上下文（含截断／只取 accept／路径安全）。"""

    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name) / "repo"
        self.root.mkdir()

    def tearDown(self) -> None:
        self._td.cleanup()

    def _ctx(self, task: dict, events: list[dict], plan: dict) -> dict:
        return cw.assemble_context(task, events=events, plan=plan, rejected_cases=[],
                                   root=self.root, out_root=self.root / ".chat-work" / "t")

    def test_cross_tau_prior_output_content_in_ctx(self):
        """τ=code 的前序成功产出，进 τ=doc 后续任务上下文（不限 τ），带来源标注。"""
        (self.root / "out1.md").write_text("alpha 1.0\nbeta 2.0\n", encoding="utf-8")
        plan = _plan((1, "code", "out1.md", "先抄出三行数据"),
                     (2, "doc", "second.md", "再把数据做成表格"))
        ctx = self._ctx(plan["tasks"][1], _done(1, path="out1.md"), plan)
        self.assertIn("alpha 1.0", ctx["text"])
        self.assertIn("beta 2.0", ctx["text"])
        self.assertIn("来源 T1", ctx["text"])
        self.assertIn("out1.md", ctx["text"])
        self.assertEqual(ctx["prior_paths"], ["out1.md"])
        self.assertFalse(ctx["prior_truncated"])

    def test_prior_output_over_unit_becomes_pointer_and_drops(self):
        """单个超大前序产出：整份材料留指针卡（ref＋preview）、超份额的候选段
        由装配器真实逐出并留合法 why；不再走旧行截断。"""
        big = "\n".join(f"row{i:05d} " + "x" * 23 for i in range(2000)) + "\n"
        (self.root / "big.md").write_text(big, encoding="utf-8")
        plan = _plan((1, "code", "big.md", "先落大件"),
                     (2, "doc", "second.md", "再用大件"))
        ctx = self._ctx(plan["tasks"][1], _done(1, path="big.md"), plan)
        closed = _dropped_why()
        self.assertTrue(ctx["truncated"])
        self.assertTrue(ctx["prior_truncated"])
        self.assertLessEqual(ctx["tokens"], ctx["budget"])
        self.assertTrue(ctx["dropped"])
        self.assertTrue(all(d["why"] in closed for d in ctx["dropped"]))
        self.assertIn("artifact:", ctx["text"])
        self.assertNotIn("…（截断）上下文超过", ctx["text"])
        self.assertNotIn("…（截断）", ctx["text"])
        self.assertEqual(ctx["prior_paths"], ["big.md"])
        ref = next(x for x in ctx["text"].splitlines() if x.startswith("artifact:"))
        digest = ref.split("artifact:", 1)[1].split(".json", 1)[0]
        art = Path(ctx["artifacts_dir"]) / f"{digest}.json"
        self.assertTrue(art.is_file() and art.stat().st_size > 0)

    def test_prior_output_total_budget_across_tasks(self):
        """多份超大前序产出：总预算守 min(份额×预算) 与总额，逐出有闭集 why 留痕。"""
        chunk = "\n".join(f"a{i:05d} " + "x" * 23 for i in range(1200)) + "\n"
        (self.root / "a.md").write_text(chunk, encoding="utf-8")
        (self.root / "b.md").write_text(chunk.replace("a", "b"), encoding="utf-8")
        plan = _plan((1, "code", "a.md", "甲件"),
                     (2, "config", "b.md", "乙件"),
                     (3, "doc", "third.md", "并用甲乙"))
        events = _done(1, path="a.md") + _done(2, path="b.md")
        ctx = self._ctx(plan["tasks"][2], events, plan)
        closed = _dropped_why()
        self.assertEqual(ctx["prior_paths"], ["a.md", "b.md"])
        self.assertTrue(ctx["prior_truncated"])
        self.assertLessEqual(ctx["tokens"], ctx["budget"])
        self.assertTrue(ctx["dropped"])
        self.assertTrue(all(d["why"] in closed for d in ctx["dropped"]))
        self.assertIn("artifact:", ctx["text"])
        self.assertNotIn("…（截断）上下文超过", ctx["text"])

    def test_only_accepted_prior_tasks_feed_content(self):
        """只取 task.done verdict=accept：拒／隔离的前序产出不进（连摘要也算已否面）。"""
        (self.root / "ok.md").write_text("收下的内容\n", encoding="utf-8")
        (self.root / "bad.md").write_text("不该进上下文的内容\n", encoding="utf-8")
        (self.root / "hold.md").write_text("隔离的也不进\n", encoding="utf-8")
        plan = _plan((1, "code", "ok.md", "收下的一件"),
                     (2, "code", "bad.md", "被拒的一件"),
                     (3, "doc", "hold.md", "被隔离的一件"),
                     (4, "doc", "four.md", "当前这件"))
        events = _done(1, path="ok.md") + _done(2, verdict="reject", path="bad.md") \
            + _done(3, verdict="quarantined", path="hold.md")
        ctx = self._ctx(plan["tasks"][3], events, plan)
        self.assertEqual(ctx["prior_paths"], ["ok.md"])
        self.assertIn("收下的内容", ctx["text"])
        self.assertNotIn("不该进上下文的内容", ctx["text"])
        self.assertNotIn("隔离的也不进", ctx["text"])

    def test_prior_path_safety_skips_absolute_and_parent(self):
        """路径安全：前序落点是绝对路径或越级（..）——如实跳过，不读 root 外文件。"""
        outside = Path(self._td.name) / "outside.md"
        outside.write_text("root 外的内容\n", encoding="utf-8")
        (self.root / ".." / "outside.md").write_text("root 外的内容\n", encoding="utf-8")
        plan = _plan((1, "code", str(outside), "绝对路径落点"),
                     (2, "code", "../outside.md", "越级落点"),
                     (3, "doc", "third.md", "当前这件"))
        events = _done(1, path=str(outside)) + _done(2, path="../outside.md")
        ctx = self._ctx(plan["tasks"][2], events, plan)
        self.assertEqual(ctx["prior_paths"], [])
        self.assertNotIn("root 外的内容", ctx["text"])
        self.assertIn("不可读入", ctx["text"])


class SameNameCollisionTest(unittest.TestCase):
    """③ D2：落点撞自家读入源文件——写前拦（不落盘）；不同名照写通过。"""

    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name) / "repo"
        self.root.mkdir()
        self.note = "alpha 1.0\nbeta 2.0\ngamma 3.0\n"
        (self.root / "note.txt").write_text(self.note, encoding="utf-8")
        self.ws = self.root / ".chat-work" / "t"

    def tearDown(self) -> None:
        self._td.cleanup()

    def _run(self, tasks: list[dict], worker, *, live: bool = False):
        sess = _Sess()
        sess.append("plan.built", {"plan": 1, "selected": [t["anchor"] for t in tasks],
                                   "tasks": tasks, "edges": []})
        seat = cw.WorkerSeat(worker, cw.ScriptedWorker(), lambda _t: None)
        runner = cw.Runner(sess, seat, root=self.root, workspace=self.ws, live=live,
                           rejected_cases=[], clock=lambda: 0)
        runner.run()
        return sess

    def test_probe_source_collision_blocked_no_write(self):
        """任务句探针读入 note.txt，落点却打 note.txt（内容不同也拦）——隔离面不落盘。"""
        task = {"no": 1, "anchor": "a1", "tau": "doc",
                "text": "把 note.txt 里的数据整理成说明，落点 notes/summary.md",
                "target": "notes/summary.md"}
        sess = self._run([task], _Worker("note.txt", "污染写入：这条不该落盘\n"))
        reasons = [e["payload"].get("reason", "") for e in sess.events
                   if e["type"] == "verdict.auto"]
        self.assertIn("落点是任务输入源文件本身", reasons[0])
        self.assertIn("拒绝覆写", reasons[0])
        self.assertFalse(any(e["type"] == "edit.executed" for e in sess.events))
        self.assertFalse((self.ws / "note.txt").exists())
        self.assertEqual((self.root / "note.txt").read_text(encoding="utf-8"), self.note)
        self.assertTrue(any(e["type"] == "escalate.surfaced"
                            and e["payload"].get("trigger") == "重试尽" for e in sess.events))

    def test_own_target_echo_blocked_live_no_overwrite(self):
        """落点自己原文原样回写（零改动覆写）——--live 也拦，真仓原件一字不动。"""
        task = {"no": 1, "anchor": "a1", "tau": "doc",
                "text": "读 note.txt 并把内容确认一遍", "target": "note.txt"}
        sess = self._run([task], _Worker("note.txt", lambda ctx: ctx["original"]), live=True)
        reasons = [e["payload"].get("reason", "") for e in sess.events
                   if e["type"] == "verdict.auto"]
        self.assertIn("零改动回写", reasons[0])
        self.assertFalse(any(e["type"] == "edit.executed" for e in sess.events))
        self.assertEqual((self.root / "note.txt").read_text(encoding="utf-8"), self.note)

    def test_distinct_path_write_passes(self):
        """不同名落点照写：硬证绿、收下，文件落在工作区。"""
        task = {"no": 1, "anchor": "a1", "tau": "doc",
                "text": "把 note.txt 里的数据做成表，落点 table.md", "target": "table.md"}
        sess = self._run([task], _Worker("table.md", "| alpha | 1.0 |\n"))
        done = [e["payload"] for e in sess.events if e["type"] == "task.done"]
        self.assertEqual(done[0]["verdict"], "accept")
        self.assertEqual((self.ws / "table.md").read_text(encoding="utf-8"),
                         "| alpha | 1.0 |\n")
        self.assertEqual((self.root / "note.txt").read_text(encoding="utf-8"), self.note)


if __name__ == "__main__":
    unittest.main()
__wake__ = {"tool": "runtime-tests", "env": {}, "ledger": "none"}

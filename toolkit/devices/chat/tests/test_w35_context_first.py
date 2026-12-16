"""R45-W35 回归考题（chat_worker）：上下文接入法源 context-kinds 真装配。

覆盖公开行为契约：
  a) 普通任务返回 kinds／tokens／budget／dropped；charter/task/tool-def/project-rule
     真接线（有计划边时含后置条款正文）；tokens==sum(sections tokens)<=budget；
     Runner 的 ctx.assembled payload 四字段齐全。
  b) 59K 夹具：tokens<=budget、整份材料指针卡（ref 可取回、preview 非空）、dropped
     非空且 why ∈ 法源闭集、ctx.text 不含旧「…（截断）上下文超过」字样。
  c) kinds 接线：evidence.checked→verify-result；memory 命中→memory；session_legacy
     →session-legacy；前序 note／脚本 stdout→history/tool-result 且正文可见。
  d) fail-closed：budget≤0 抛错含 CTX-；真注册表缺件抛错（不返回空上下文）。
  e) E2/E3/E4 既有行为：note/stdout 进上下文、超时 .detail、scripted 降级不交付。

夹具一切落 tempfile；法源闭集现读 core/law/context-kinds.toml（测试不抄字面量）。
跑法（设备卡 acceptance_cmd，cwd＝仓根）：
    env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=toolkit/devices/chat/src python3 \
        -m unittest discover -s toolkit/devices/chat/tests
"""
from __future__ import annotations

import _wake_stub

_wake_stub.ensure()

import os  # noqa: E402
import tempfile  # noqa: E402
import tomllib  # noqa: E402
import unittest  # noqa: E402
from pathlib import Path  # noqa: E402

import chat_worker as cw  # noqa: E402
import desk_wake  # noqa: E402 唤醒面取位（真面或最小桩，由 _wake_stub 定）


def _closed_whys() -> set[str]:
    law = desk_wake.path_join("core_law", "context-kinds.toml")
    return set(tomllib.loads(law.read_text(encoding="utf-8"))["dropped_why"]["closed"])


class _Sess:
    """最小会话账面（append／events 两件；不落盘）。"""

    def __init__(self) -> None:
        self.events: list[dict] = []

    def append(self, type_: str, payload: dict) -> dict:
        ev = {"seq": len(self.events), "type": type_, "payload": payload}
        self.events.append(ev)
        return ev


class _Worker:
    def __init__(self, path: str, content: str) -> None:
        self.path = path
        self.content = content

    def work(self, task: dict, ctx: dict) -> dict:
        return {"path": self.path, "content": self.content,
                "note": "夹具演员", "via": "fixture"}


def _done(task_no: int, note: str = "", path: str = "") -> list[dict]:
    return [{"type": "edit.proposed",
             "payload": {"task": task_no, "attempt": 1, "path": path, "note": note}},
            {"type": "task.done",
             "payload": {"task": task_no, "verdict": "accept", "path": path}}]


def _plan(*rows: tuple[int, str, str, str], edges: list[dict] | None = None) -> dict:
    return {"plan": 1, "selected": [f"a{r[0]}" for r in rows],
            "tasks": [{"no": r[0], "anchor": f"a{r[0]}", "tau": r[1], "target": r[2],
                       "text": r[3]} for r in rows],
            "edges": list(edges or [])}


def _task(no: int, tau: str, target: str, text: str) -> dict:
    return {"no": no, "anchor": f"a{no}", "tau": tau, "target": target, "text": text}


class ContextContractTest(unittest.TestCase):
    """a) 四字段与 kinds 接线、Runner 事件面。"""

    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name) / "repo"
        self.root.mkdir()
        (self.root / "app.py").write_text("x = 1\n", encoding="utf-8")

    def tearDown(self) -> None:
        self._td.cleanup()

    def test_fields_kinds_and_edge_rule(self):
        task = _task(1, "code", "app.py", "把 app.py 改值")
        plan = _plan((1, "code", "app.py", "把 app.py 改值"),
                     edges=[{"from": 0, "to": 1, "pair": "code→code",
                             "pre": "前置：—", "post": "后置：本项改动对应测试绿"}])
        ctx = cw.assemble_context(task, events=[], plan=plan, rejected_cases=[],
                                  root=self.root)
        self.assertLessEqual(set(ctx["kinds"]),
                             {"charter", "task", "tool-def", "project-rule",
                              "tool-result", "history"})
        for kind in ("charter", "task", "tool-def", "project-rule"):
            self.assertIn(kind, ctx["kinds"])
        self.assertNotIn("后置：本项改动对应测试绿", ctx["text"])
        self.assertIn("干活工人规矩", ctx["text"])
        self.assertLessEqual(ctx["tokens"], ctx["budget"])
        self.assertEqual(ctx["tokens"], sum(s["tokens"] for s in ctx["sections"]))
        self.assertTrue(all(d["why"] in _closed_whys() for d in ctx["dropped"]))

    def test_runner_ctx_assembled_has_four_fields(self):
        task = _task(1, "code", "app.py", "把 app.py 改值")
        plan = _plan((1, "code", "app.py", "把 app.py 改值"))
        sess = _Sess()
        sess.append("plan.built", plan)
        ws = self.root / ".chat-work" / "s"
        ws.mkdir(parents=True, exist_ok=True)
        seat = cw.WorkerSeat(_Worker("app.py", "x = 2\n"), cw.ScriptedWorker(),
                             lambda _t: None)
        runner = cw.Runner(sess, seat, root=self.root, workspace=ws, live=False,
                           rejected_cases=[], clock=lambda: 0)
        ctx = runner._ensure_ctx(task, 1)
        ev = [e["payload"] for e in sess.events if e["type"] == "ctx.assembled"][-1]
        self.assertEqual(set(("kinds", "tokens", "budget", "dropped")) - set(ev), set())
        self.assertEqual(ev["kinds"], ctx["kinds"])
        self.assertEqual(ev["tokens"], ctx["tokens"])
        self.assertEqual(ev["budget"], ctx["budget"])
        self.assertEqual(ev["dropped"], ctx["dropped"])
        self.assertIsInstance(ev["tokens"], int)
        self.assertIsInstance(ev["budget"], int)
        self.assertTrue(all(d["why"] in _closed_whys() for d in ev["dropped"]))


class BigMaterialTest(unittest.TestCase):
    """b) 59K 夹具：token 预算／整份指针卡／逐出留痕／无旧截断字样。"""

    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name) / "repo"
        self.root.mkdir()

    def tearDown(self) -> None:
        self._td.cleanup()

    def test_59k_material_pointer_and_drop(self):
        lines = [f"row{i:05d} " + "x" * 23 for i in range(2000)]
        (self.root / "big.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        task = _task(1, "doc", "big.txt", "读 big.txt")
        art = self.root / "artifacts"
        ctx = cw.assemble_context(task, events=[], plan=None, rejected_cases=[],
                                  root=self.root, artifacts_dir=art)
        self.assertLessEqual(ctx["tokens"], ctx["budget"])
        self.assertIn("artifact:", ctx["text"])
        self.assertTrue(ctx["dropped"])
        self.assertTrue(all(d["why"] in _closed_whys() for d in ctx["dropped"]))
        self.assertNotIn("…（截断）上下文超过", ctx["text"])
        refs = [ln for ln in ctx["text"].splitlines() if ln.startswith("artifact:")]
        self.assertTrue(refs)
        sizes = []
        for ref in refs:
            digest = ref.split("artifact:", 1)[1].split(".json", 1)[0]
            pointed = art / f"{digest}.json"
            self.assertTrue(pointed.is_file() and pointed.stat().st_size > 0)
            sizes.append(pointed.stat().st_size)
        self.assertTrue(max(sizes) >= 50000)          # 整份材料指针可取回
        self.assertTrue(ctx["text"].split(refs[0], 1)[1].strip())   # preview 非空


class KindWiringTest(unittest.TestCase):
    """c) verify-result／memory／session-legacy／history 真接线。"""

    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name) / "repo"
        self.root.mkdir()

    def tearDown(self) -> None:
        self._td.cleanup()

    def _asm(self, task, **kw) -> dict:
        return cw.assemble_context(task, events=kw.pop("events", []),
                                   plan=kw.pop("plan", None), rejected_cases=[],
                                   root=self.root, **kw)

    def test_verify_result_from_evidence(self):
        task = _task(1, "code", "", "跑脚本")
        payload = {"task": 1, "attempt": 1, "kind": "check", "verdict": "fail",
                   "command": "python -m unittest", "exit": 1, "tail": "FAILED",
                   "run_command": "python sum.py", "run_exit": 1,
                   "run_stdout": "650"}
        ctx = self._asm(task, events=[{"type": "evidence.checked", "payload": payload}])
        self.assertIn("verify-result", ctx["kinds"])
        self.assertIn("# 验收结果 T1", ctx["text"])
        self.assertIn("退出码：1", ctx["text"])
        self.assertIn("FAILED", ctx["text"])

    def test_memory_hit_section(self):
        task = _task(1, "doc", "", "修 dag 拓扑缓存")
        mem = [{"id": "h1", "text": "dag 拓扑缓存先查环再落盘", "target": "",
                "verdict": "accept"}]
        ctx = self._asm(task, memory_entries=mem)
        self.assertIn("memory", ctx["kinds"])
        self.assertIn("dag 拓扑缓存先查环再落盘", ctx["text"])
        row = next(s for s in ctx["sections"] if s["kind"] == "memory")
        self.assertEqual(row.get("match"), "hit")

    def test_memory_miss_no_section(self):
        task = _task(1, "doc", "", "完全无关的一句话")
        mem = [{"id": "h1", "text": "dag 拓扑缓存", "target": ""}]
        ctx = self._asm(task, memory_entries=mem)
        self.assertNotIn("memory", ctx["kinds"])

    def test_session_legacy_section(self):
        task = _task(1, "doc", "", "接着上轮干")
        legacy = {"from_sid": "sess-1", "best_ref": "artifact:0123456789abcdef.json",
                  "best_n": 3, "f_traj": [{"face": "red", "n": 2, "digest": "abc"}],
                  "conclusions": "上轮结论原文"}
        ctx = self._asm(task, session_legacy=legacy)
        self.assertIn("session-legacy", ctx["kinds"])
        self.assertIn("上轮遗产", ctx["text"])
        self.assertIn("上轮结论原文", ctx["text"])

    def test_history_note_and_stdout(self):
        (self.root / "out1.md").write_text("alpha 1.0\n", encoding="utf-8")
        plan = _plan((1, "code", "out1.md", "先抄出三行数据"),
                     (2, "doc", "second.md", "再把数据做成表格"))
        events = _done(1, note="自检：650 已核对", path="out1.md")
        events.append({"type": "evidence.checked",
                       "payload": {"task": 1, "attempt": 1, "kind": "check",
                                   "verdict": "pass", "command": "python sum.py",
                                   "exit": 0, "tail": "650", "run_command": "python sum.py",
                                   "run_exit": 0, "run_stdout": "650"}})
        ctx = self._asm(plan["tasks"][1], events=events, plan=plan)
        self.assertIn("history", ctx["kinds"])
        self.assertIn("tool-result", ctx["kinds"])
        self.assertIn("· 自述：自检：650 已核对", ctx["text"])
        self.assertIn("# 前序脚本运行输出（T1，exit=0）", ctx["text"])
        self.assertIn("650", ctx["text"])


class FailClosedTest(unittest.TestCase):
    """d) 预算非法与法源缺件一律拒装（不返回空上下文）。"""

    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name) / "repo"
        self.root.mkdir()

    def tearDown(self) -> None:
        self._td.cleanup()

    def _asm(self, budget, **kw):
        return cw.assemble_context(_task(1, "doc", "", "干一件"),
                                   events=[], plan=None, rejected_cases=[],
                                   root=self.root, budget=budget, **kw)

    def test_budget_zero_and_negative_rejected(self):
        for budget in (0, -1):
            with self.assertRaises(cw.WorkerError) as cm:
                self._asm(budget)
            self.assertIn("CTX-", str(cm.exception))

    def test_missing_registry_rejected(self):
        old = os.environ.get("SIH_CONTEXT_KINDS")
        try:
            os.environ["SIH_CONTEXT_KINDS"] = str(self.root / "nope" / "context-kinds.toml")
            with self.assertRaises(cw.WorkerError) as cm:
                self._asm(1000)
            self.assertIn("CTX-", str(cm.exception))
        finally:
            if old is None:
                os.environ.pop("SIH_CONTEXT_KINDS", None)
            else:
                os.environ["SIH_CONTEXT_KINDS"] = old


class ExistingBehaviorTest(unittest.TestCase):
    """e) E2/E3/E4 既有行为不被破坏。"""

    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name) / "repo"
        self.root.mkdir()

    def tearDown(self) -> None:
        self._td.cleanup()

    def test_timeout_detail(self):
        def _timeout(url, headers, payload, timeout):
            raise TimeoutError("fixture：端点不回")
        w = cw.LlmWorker(policy_llm={"budget_calls": 4, "budget_tokens": 8000,
                                     "timeout_seconds": 1},
                         transport=_timeout, recordings_dir=Path(self._td.name) / "rec")
        with self.assertRaises(cw.ProposerAbsent) as cm:
            w.work(_task(1, "code", "", "t"), {"text": "ctx"})
        self.assertEqual(cm.exception.reason, "端点不可达")
        self.assertEqual(cm.exception.detail, "超时/无返回")

    def test_scripted_degrade_not_delivered(self):
        sess = _Sess()
        sess.append("plan.built", _plan((1, "code", "", "产一件")))
        seat = cw.WorkerSeat(cw.ScriptedWorker(), cw.ScriptedWorker(), lambda _t: None)
        ws = self.root / ".chat-work" / "s"
        runner = cw.Runner(sess, seat, root=self.root, workspace=ws, live=False,
                           rejected_cases=[], clock=lambda: 0)
        runner.run()
        esc = [e["payload"] for e in sess.events if e["type"] == "escalate.surfaced"]
        self.assertTrue(esc and esc[-1]["trigger"] == "软证落地")
        self.assertIn("降级未交付", esc[-1]["detail"])
        self.assertEqual([e["type"] for e in sess.events
                          if e["type"] in ("edit.executed", "evidence.checked",
                                           "verdict.auto", "task.done")], [])


if __name__ == "__main__":
    unittest.main()
__wake__ = {"tool": "runtime-tests", "env": {}, "ledger": "none"}

"""R44-W32 E2／E3 回归考题（chat_worker）：前序自述与脚本 stdout 进上下文、超大
材料走 token 预算／指针卡／逐出留痕、超时如实。

E2——D1 只传前序落点文件内容，`edit.proposed.note`（自检说明）里的答案不传、执行脚本
的 stdout 不传给下游：两者都进上下文（自述行／前序脚本运行输出段），code 族 τ=code
的非测试脚本真跑一次并把 run_command/run_exit/run_stdout 写进 evidence.checked。
E3——59K 字符一次硬塞导致无返回：R45-W35 起改由法源装配器按 token 预算执法——整份
材料留指针卡（ref＋preview）、超份额候选段真实逐出并留闭集 why；旧 20K 头尾硬截断
与「…（截断）上下文超过」字样退役。超时/无返回如实进缺席播报（「超时/无返回」），
不误报业务校验。

夹具一切落 tempfile 临时目录（不写死仓路径、不碰状态面）；干活循环用最小账面驱动真
Runner，演员是确定性夹具（零真模型零网络）。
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
    """确定性夹具演员：按给定路径与内容原样提案（via=fixture，非剧本占位）。"""

    def __init__(self, path: str, content: str) -> None:
        self.path = path
        self.content = content

    def work(self, task: dict, ctx: dict) -> dict:
        return {"path": self.path, "content": self.content, "note": "夹具演员",
                "via": "fixture"}


def _done(task_no: int, note: str = "", path: str = "") -> list[dict]:
    return [{"type": "edit.proposed",
             "payload": {"task": task_no, "attempt": 1, "path": path, "note": note}},
            {"type": "task.done",
             "payload": {"task": task_no, "verdict": "accept", "path": path}}]


def _plan(*rows: tuple[int, str, str, str]) -> dict:
    """rows＝(no, tau, target, text)。"""
    return {"plan": 1, "selected": [f"a{r[0]}" for r in rows],
            "tasks": [{"no": r[0], "anchor": f"a{r[0]}", "tau": r[1], "target": r[2],
                       "text": r[3]} for r in rows],
            "edges": []}


class PriorFactContextTest(unittest.TestCase):
    """E2：前序任务自述（note）与前序脚本 stdout 进下游上下文。"""

    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name) / "repo"
        self.root.mkdir()
        self.ws = self.root / ".chat-work" / "t"
        self.ws.mkdir(parents=True)

    def tearDown(self) -> None:
        self._td.cleanup()

    def _ctx(self, task: dict, events: list[dict], plan: dict) -> dict:
        return cw.assemble_context(task, events=events, plan=plan, rejected_cases=[],
                                   root=self.root, out_root=self.ws)

    def test_prior_note_in_cross_tau_context(self):
        (self.root / "out1.md").write_text("alpha\n", encoding="utf-8")
        plan = _plan((1, "code", "out1.md", "先抄出数据"),
                     (2, "doc", "second.md", "再把数据做成说明"))
        ctx = self._ctx(plan["tasks"][1],
                        _done(1, note="自检：已核对 alpha 共 1 行", path="out1.md"), plan)
        self.assertIn("· 自述：自检：已核对 alpha 共 1 行", ctx["text"])

    def test_prior_note_in_same_tau_summary(self):
        plan = _plan((1, "doc", "", "先写甲说明"),
                     (2, "doc", "", "再写乙说明"))
        ctx = self._ctx(plan["tasks"][1], _done(1, note="自检：甲已写好", path="a1.md"), plan)
        self.assertIn("# 同 τ 前序任务产出（摘要）", ctx["text"])
        self.assertIn("· 自述：自检：甲已写好", ctx["text"])

    def test_long_note_truncated_at_1000(self):
        plan = _plan((1, "doc", "", "先写甲说明"),
                     (2, "doc", "", "再写乙说明"))
        note = "甲" * 1200
        ctx = self._ctx(plan["tasks"][1], _done(1, note=note, path="a1.md"), plan)
        self.assertIn("· 自述：" + "甲" * 1000 + "…", ctx["text"])
        self.assertNotIn("甲" * 1001, ctx["text"])

    def test_code_tau_script_run_stdout_in_evidence_and_context(self):
        (self.ws / "sum.py").write_text("print(650)\n", encoding="utf-8")
        ex = cw.Executor(self.root, self.ws)
        ev = ex.check("code", "sum.py", "跑 sum.py")
        self.assertEqual(ev["verdict"], "pass")
        self.assertEqual(ev["run_exit"], 0)
        self.assertEqual(ev["run_stdout"], "650")
        self.assertIn("sum.py", ev["run_command"])
        payload = {"task": 1, "attempt": 1, "kind": ev["kind"], "verdict": ev["verdict"],
                   "command": ev["command"], "exit": ev["exit"], "tail": ev["tail"],
                   "run_command": ev["run_command"], "run_exit": ev["run_exit"],
                   "run_stdout": ev["run_stdout"]}
        plan = _plan((1, "code", "sum.py", "跑 sum.py"),
                     (2, "doc", "second.md", "据输出写说明"))
        events = _done(1, path="sum.py") + [{"type": "evidence.checked", "payload": payload}]
        ctx = self._ctx(plan["tasks"][1], events, plan)
        self.assertIn("# 前序脚本运行输出（T1，exit=0）", ctx["text"])
        self.assertIn("650", ctx["text"])

    def test_runner_records_run_stdout_in_evidence(self):
        sess = _Sess()
        sess.append("plan.built", {"plan": 1, "selected": ["a1"], "edges": [],
                                   "tasks": [{"no": 1, "anchor": "a1", "text": "跑脚本",
                                              "tau": "code", "target": "stubs/sum.py"}]})
        seat = cw.WorkerSeat(_Worker("stubs/sum.py", "print(650)\n"), cw.ScriptedWorker(),
                             lambda _t: None)
        runner = cw.Runner(sess, seat, root=self.root,
                           workspace=self.root / ".chat-work" / "s", live=False,
                           rejected_cases=[], clock=lambda: 0)
        runner.run()
        ev = [e["payload"] for e in sess.events if e["type"] == "evidence.checked"]
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0]["verdict"], "pass")
        self.assertEqual(ev[0]["run_exit"], 0)
        self.assertEqual(ev[0]["run_stdout"], "650")
        self.assertIn("stubs/sum.py", ev[0]["run_command"])


class CharCapTest(unittest.TestCase):
    """E3：上下文字符上限 20000（59K 级内容被头尾截断，短内容不触发）。"""

    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name) / "repo"
        self.root.mkdir()

    def tearDown(self) -> None:
        self._td.cleanup()

    def test_59k_content_token_budget_pointer_and_drop(self):
        lines = [f"row{i:05d} " + "x" * 23 for i in range(2000)]   # 2000 行×约 30 字符
        (self.root / "big.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        task = {"no": 1, "anchor": "a1", "text": "读 big.txt", "tau": "doc",
                "target": "big.txt"}
        art = self.root / "artifacts"
        ctx = cw.assemble_context(task, events=[], plan=None, rejected_cases=[],
                                  root=self.root, artifacts_dir=art)
        closed = _dropped_why()
        self.assertLessEqual(ctx["tokens"], ctx["budget"])
        self.assertIs(ctx["truncated"], True)
        self.assertIn("artifact:", ctx["text"])
        self.assertTrue(ctx["dropped"])
        self.assertTrue(all(d["why"] in closed for d in ctx["dropped"]))
        self.assertNotIn("…（截断）上下文超过", ctx["text"])
        self.assertEqual(ctx["chars"], len(ctx["text"]))
        ref = next(x for x in ctx["text"].splitlines() if x.startswith("artifact:"))
        digest = ref.split("artifact:", 1)[1].split(".json", 1)[0]
        pointed = art / f"{digest}.json"
        self.assertTrue(pointed.is_file() and pointed.stat().st_size > 0)
        after = ctx["text"].split(ref, 1)[1].strip()
        self.assertTrue(after)

    def test_short_content_no_truncation(self):
        (self.root / "small.txt").write_text("一小段\n", encoding="utf-8")
        task = {"no": 1, "anchor": "a1", "text": "读 small.txt", "tau": "doc",
                "target": "small.txt"}
        ctx = cw.assemble_context(task, events=[], plan=None, rejected_cases=[],
                                  root=self.root)
        self.assertIs(ctx["truncated"], False)
        self.assertIs(ctx["char_truncated"], False)
        self.assertNotIn("中段省略", ctx["text"])
        self.assertNotIn("…（截断）上下文超过", ctx["text"])


class TimeoutDetailTest(unittest.TestCase):
    """E3：LlmWorker 超时→缺席带「超时/无返回」；剧本占位只降级不交付。"""

    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name) / "repo"
        self.root.mkdir()

    def tearDown(self) -> None:
        self._td.cleanup()

    def test_llm_worker_timeout_absent_detail(self):
        def _timeout_transport(url, headers, payload, timeout):
            raise TimeoutError("fixture：端点不回")
        w = cw.LlmWorker(policy_llm={"budget_calls": 4, "budget_tokens": 8000,
                                     "timeout_seconds": 1},
                         transport=_timeout_transport,
                         recordings_dir=Path(self._td.name) / "rec")
        with self.assertRaises(cw.ProposerAbsent) as cm:
            w.work({"no": 1, "tau": "code", "anchor": "a1", "text": "t", "target": ""},
                   {"text": "ctx"})
        self.assertEqual(cm.exception.reason, "端点不可达")
        self.assertEqual(cm.exception.detail, "超时/无返回")

    def test_worker_seat_note_and_scripted_degrade(self):
        notes: list[str] = []
        sess = _Sess()

        def _timeout_transport(url, headers, payload, timeout):
            raise TimeoutError("fixture：端点不回")
        seat = cw.WorkerSeat(
            cw.LlmWorker(policy_llm={"budget_calls": 4, "budget_tokens": 8000,
                                     "timeout_seconds": 1},
                         transport=_timeout_transport,
                         recordings_dir=Path(self._td.name) / "rec"),
            cw.ScriptedWorker(), notes.append, fixture_ok=True)
        sess.append("plan.built", {"plan": 1, "selected": ["a1"], "edges": [],
                                   "tasks": [{"no": 1, "anchor": "a1", "text": "产一件",
                                              "tau": "code", "target": ""}]})
        runner = cw.Runner(sess, seat, root=self.root,
                           workspace=self.root / ".chat-work" / "s", live=False,
                           rejected_cases=[], clock=lambda: 0)
        runner.run()
        self.assertEqual(len(notes), 1)
        self.assertIn("超时/无返回", notes[0])
        self.assertIn("端点不可达", notes[0])
        esc = [e["payload"] for e in sess.events if e["type"] == "escalate.surfaced"]
        self.assertEqual(esc[-1]["trigger"], "软证落地")
        self.assertIn("降级未交付", esc[-1]["detail"])
        self.assertEqual([e["type"] for e in sess.events
                          if e["type"] in ("edit.executed", "evidence.checked",
                                           "verdict.auto", "task.done")], [])


if __name__ == "__main__":
    unittest.main()
__wake__ = {"tool": "runtime-tests", "env": {}, "ledger": "none"}

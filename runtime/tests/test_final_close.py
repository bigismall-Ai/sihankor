import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import test_selfhost_bridge as B  # noqa: E402  夹具族同源复用
from sihruntime.engine import Engine  # noqa: E402

TASKS_STAMP = """\
[task."task.construction"]
description = "收口自动交卷夹具"
plan    = "recreate_loop"
profile = "long_horizon_bugfix"
gate    = "command"
command = "true"
wo_targets_open = true
render_cmds = ["cp out.txt stamp.txt"]
"""


class _FinalNoDeliver:
    """夹具工（考题①）：落盘改动后用 final 结束本步——全程不 present／task_done。

    cageq3 实证形（2026-11-15）：Q 席 27 轮写完实现＋考题后 final 收口零声明，
    build 步翻页进 verify，verify 撞钳三连拒，_finish 撞 MOD-06 交付等式判死
    整单。收口自动交卷＝此形唯一活路。"""

    name = "selfhost-final-no-deliver@1"

    def complete(self, request: dict) -> dict:
        history = request.get("history") or []
        written = [(h.get("args") or {}).get("path") for h in history
                   if h.get("tool") == "write_file"]
        if "deliver.txt" not in written:
            return B._tool("write_file", {"path": "deliver.txt", "content": "货\n"})
        return {"action": "final", "text": "写完了", "unc": 0.0}


class _FinalEmpty:
    """夹具工（考题②）：零改动直接 final——空卷不冒充交付，照旧语义判死。"""

    name = "selfhost-final-empty@1"

    def complete(self, request: dict) -> dict:
        return {"action": "final", "text": "没啥可干的", "unc": 0.0}


class TestFinalClose(unittest.TestCase):
    """收口自动交卷（cageq3 姊妹批，2026-11-15）：交付型步模型 final 结束本步
    却不 task_done——机械补交付并照常验收，MOD-06 不再冤杀「活干完了只漏声明」
    的单；零改动空卷照旧不接手（空卷不冒充交付）。"""

    def _rig(self, provider_cls):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.repo = B._repo(self.tmp)
        self.intents = self.tmp / "intent-events.ndjson"
        B._seed_intents(self.intents)
        B._Env(self, SIH_INTENT_EVENTS=str(self.intents),
               SIH_TASK=None, SIH_PLAN=None, SIH_TEST_SELECTOR=None)
        B._register(provider_cls.name, provider_cls)
        agents = self.tmp / "agents.toml"
        agents.write_text(B.AGENTS.format(provider=provider_cls.name, max_turns=5),
                          encoding="utf-8")
        plan = self.tmp / "plan.toml"
        plan.write_text(B.PLAN.format(retry_line=""), encoding="utf-8")
        tasks = self.tmp / "tasks.toml"
        tasks.write_text(TASKS_STAMP, encoding="utf-8")
        return Engine(self.tmp / "run", agents_path=agents, plans_path=plan,
                      tasks_path=tasks, demo_src=self.repo)

    def _create(self, eng: Engine):
        return eng.create("自举二批夹具单", source=self.repo,
                          task_class="task.construction",
                          workorder=B._wo(cmds=[{"cmd": "true",
                                                 "provenance": B._prov("user")}]))

    def test_final_with_changes_gets_mechanical_close(self):
        """考题①：final 零声明＋树有实改 → 机械 present＋task_done（auto=true）
        → render 盖章＋包线验收 → completed。"""
        eng = self._rig(_FinalNoDeliver)
        sid = self._create(eng)
        st = eng.advance(sid)
        s = eng.session(sid)
        evs = s.ledger.events
        invoked = [(e["payload"].get("tool"),
                    bool(e["payload"].get("auto")))
                   for e in evs if e["type"] == "tool.invoked"]
        self.assertIn(("present", True), invoked, "机械 present 必须落账 auto=true")
        self.assertIn(("task_done", True), invoked, "机械 task_done 必须落账 auto=true")
        self.assertTrue([e for e in evs if e["type"] == "render.mechanical"],
                        "收口后必须照常盖章")
        self.assertTrue([e for e in evs if e["type"] == "batch.judged"],
                        "收口后必须照常验收")
        self.assertEqual(st["done"], "completed", st)
        self.assertTrue((s.work / "stamp.txt").is_file())

    def test_final_without_changes_not_taken_over(self):
        """考题②：零改动 final → 不接手（空卷不冒充交付）→ MOD-06 诚实判死。"""
        eng = self._rig(_FinalEmpty)
        sid = self._create(eng)
        st = eng.advance(sid)
        s = eng.session(sid)
        evs = s.ledger.events
        self.assertFalse([e for e in evs if e["type"] == "render.mechanical"],
                         "零改动不得触发机械交付")
        self.assertFalse([e for e in evs if e["type"] == "batch.judged"],
                         "零改动不得进验收")
        self.assertEqual(st["done"], "failed")
        failed = next(e["payload"] for e in evs if e["type"] == "task.failed")
        self.assertEqual(failed.get("rule"), "MOD-06")
        self.assertIn("task_done", str(failed.get("reason", "")))


if __name__ == "__main__":
    unittest.main()


class TestRunTestsTimeoutPin(unittest.TestCase):
    """铭牌 timeout（纯字面量，handbook ast 契约）与子进程常量同值钉——防两本账。"""

    def test_plate_equals_subprocess_constant(self):
        from sihruntime import devices
        self.assertEqual(devices.PLATES["run_tests"]["timeout"],
                         devices.RUN_TESTS_TIMEOUT_S)
        self.assertGreaterEqual(devices.RUN_TESTS_TIMEOUT_S, 300)


class TestProviderGenCap(unittest.TestCase):
    """工位卡生成顶钉（cageq3 二次实证：思维链跑飞烧到 900s 超时）——
    max_tokens 住卡、进请求体；不声明的卡请求体不加键（字节不变）。"""

    def test_card_max_tokens_reaches_payload(self):
        from sihruntime.providers import render_request
        out = render_request({"task": "t", "history": [], "charter": "c",
                              "tools": [], "agent": "builder", "turn": 0,
                              "max_tokens": 16384}, model="m")
        self.assertEqual(out["payload"]["max_tokens"], 16384)
        plain = render_request({"task": "t", "history": [], "charter": "c",
                                "tools": [], "agent": "builder", "turn": 0}, model="m")
        self.assertNotIn("max_tokens", plain["payload"])

    def test_qwen_card_declares_cap(self):
        import tomllib
        doc = tomllib.loads((Path(__file__).resolve().parents[1]
                             / "agents" / "providers.toml").read_text(encoding="utf-8"))
        row = doc["provider"]["local-qwen"]
        self.assertEqual(row["max_tokens"], 16384)
        self.assertEqual(row["timeout_s"], 900)

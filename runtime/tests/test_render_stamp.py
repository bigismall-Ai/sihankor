import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import test_selfhost_bridge as B  # noqa: E402  夹具族同源复用
from sihruntime.engine import Engine  # noqa: E402

TASKS_WITH_STAMP = """\
[task."task.construction"]
description = "盖章批夹具"
plan    = "recreate_loop"
profile = "long_horizon_bugfix"
gate    = "command"
command = "true"
wo_targets_open = true
render_cmds = ["cp out.txt stamp.txt"]

[task."task.construction_plain"]
description = "无 render_cmds 对照（旧类形）"
plan    = "recreate_loop"
profile = "long_horizon_bugfix"
gate    = "command"
command = "true"
wo_targets_open = true
"""


class TestRenderStamp(unittest.TestCase):
    """盖章批（law/construction-render，2026-11-15 用户裁定意旨「盖章的活本身
    就是机械的，不应该给 LLM」）三题。

    三局实证（cage1g／cageq1／cageq2）：投影重渲写给章程、写给任务文④，模型
    转化均为 0 次——此活必须机器做。修法＝验收执行面在包线验收**之前**逐条
    机械执行 render_cmds（判据住 tasks.toml 数据件），账上 render.mechanical 带
    auto=true（「模型亲手」与「引擎代执行」分得开）；渲失败不拦验收——套件里
    投影新鲜度测试就是这一步的判官（渲坏了它红，诚实点名）。
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.repo = B._repo(self.tmp)
        self.intents = self.tmp / "intent-events.ndjson"
        B._seed_intents(self.intents)
        B._Env(self, SIH_INTENT_EVENTS=str(self.intents),
               SIH_TASK=None, SIH_PLAN=None, SIH_TEST_SELECTOR=None)
        self.provider = B._NeverDeliver
        B._register(self.provider.name, self.provider)

    def _eng(self, tasks_text: str) -> Engine:
        agents = self.tmp / "agents.toml"
        agents.write_text(B.AGENTS.format(provider=self.provider.name, max_turns=3),
                          encoding="utf-8")
        plan = self.tmp / "plan.toml"
        plan.write_text(B.PLAN.format(retry_line=""), encoding="utf-8")
        tasks = self.tmp / "tasks.toml"
        tasks.write_text(tasks_text, encoding="utf-8")
        return Engine(self.tmp / "run", agents_path=agents, plans_path=plan,
                      tasks_path=tasks, demo_src=self.repo)

    def _create_advance(self, eng: Engine, task_class: str = "task.construction") -> str:
        sid = eng.create("自举二批夹具单", source=self.repo,
                         task_class=task_class,
                         workorder=B._wo(cmds=[{"cmd": "true",
                                                "provenance": B._prov("user")}]))
        eng.advance(sid)
        return sid

    def test_render_runs_before_judge_and_stamps(self):
        """考题①：render_cmds 生效——render.mechanical（auto=true）先于
        batch.judged 落账；stamp.txt 真落会话工作树（引擎代执行，模型 0 调用）。"""
        eng = self._eng(TASKS_WITH_STAMP)
        sid = self._create_advance(eng)
        s = eng.session(sid)
        evs = s.ledger.events
        renders = [(i, e["payload"]) for i, e in enumerate(evs)
                   if e["type"] == "render.mechanical"]
        judged = [i for i, e in enumerate(evs) if e["type"] == "batch.judged"]
        self.assertTrue(renders, "render.mechanical 必须落账")
        self.assertTrue(all(p.get("auto") for _, p in renders))
        self.assertTrue(judged and max(judged) > max(i for i, _ in renders),
                        "渲染必须在包线验收之前")
        self.assertTrue((s.work / "stamp.txt").is_file(), "渲染物必须真落工作树")

    def test_render_failure_does_not_block_acceptance(self):
        """考题②：渲失败（命令不存在）不拦验收——batch.judged 照落，终局照判。"""
        eng = self._eng(TASKS_WITH_STAMP.replace(
            '"cp out.txt stamp.txt"', '"python3 不存在的渲染器.py"'))
        sid = self._create_advance(eng)
        evs = eng.session(sid).ledger.events
        renders = [e for e in evs if e["type"] == "render.mechanical"]
        judged = [e for e in evs if e["type"] == "batch.judged"]
        self.assertTrue(renders and renders[0]["payload"]["exit_code"] != 0,
                        "渲失败要如实落账（exit_code 非 0）")
        self.assertTrue(judged, "渲失败不拦验收（套件新鲜度测试才是判官）")

    def test_class_without_cmds_unchanged(self):
        """考题③：无 render_cmds 的类别零渲染（旧行为逐字节不变）。"""
        eng = self._eng(TASKS_WITH_STAMP)
        sid = self._create_advance(eng, task_class="task.construction_plain")
        evs = eng.session(sid).ledger.events
        self.assertFalse([e for e in evs if e["type"] == "render.mechanical"],
                         "无 render_cmds＝零渲染")


if __name__ == "__main__":
    unittest.main()

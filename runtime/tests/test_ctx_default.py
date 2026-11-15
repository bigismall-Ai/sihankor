import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import test_selfhost_bridge as B  # noqa: E402  夹具族同源复用（考卷／意图链／剧本端口）
from sihruntime.engine import Engine  # noqa: E402


class TestCtxDefault(unittest.TestCase):
    """装配默认开（2026-11-15 用户裁定原话「默认应该开」）三题。

    自举工单①重跑三局实证：ctx_schema=none＝旧路四件套裸奔——冷面回读（CTX-24）／
    记忆节（批 65）／定位卡与失败测试源码（批 12）全程缺席，第三幕的解释器游猎
    无人拦。本批把默认开进计划册数据件（顶层 ctx_default），engine.create 不显式
    给 ctx 时按它走；键缺＝false（旧夹具面逐字节不翻）；显式 ctx 压过开关。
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
        B._register("scripted-writer", B._NeverDeliver())

    def _eng(self, plan_text: str) -> Engine:
        agents = self.tmp / f"agents-{abs(hash(plan_text))}.toml"
        agents.write_text(B.AGENTS.format(provider="scripted-writer", max_turns=3),
                          encoding="utf-8")
        plan = self.tmp / f"plan-{abs(hash(plan_text))}.toml"
        plan.write_text(plan_text, encoding="utf-8")
        return Engine(self.tmp / "run", agents_path=agents, plans_path=plan,
                      tasks_path=B.DEFAULT_TASKS, demo_src=self.repo)

    def _create(self, eng: Engine, **kw):
        return eng.create("自举二批夹具单", source=self.repo,
                          task_class="task.construction",
                          workorder=B._wo(cmds=[{"cmd": "true",
                                                 "provenance": B._prov("user")}]),
                          **kw)

    def test_default_on(self):
        """考题一：计划册 ctx_default=true → create 不给 ctx＝ctx@2 开工，
        推进即落 context.assembled（装配器每轮介入）。"""
        eng = self._eng("ctx_default = true\n\n" + B.PLAN.format(retry_line=""))
        sid = self._create(eng)
        self.assertEqual(eng.state(sid)["ctx_schema"], "ctx@2")
        eng.advance(sid)
        kinds = [e["type"] for e in eng.session(sid).ledger.events]
        self.assertIn("context.assembled", kinds)

    def test_key_missing_off(self):
        """考题二：键缺＝false——旧夹具面逐字节不翻（none＋旧路，无装配事件）。"""
        eng = self._eng(B.PLAN.format(retry_line=""))
        sid = self._create(eng)
        self.assertEqual(eng.state(sid)["ctx_schema"], "none")
        eng.advance(sid)
        kinds = [e["type"] for e in eng.session(sid).ledger.events]
        self.assertNotIn("context.assembled", kinds)

    def test_explicit_false_wins(self):
        """考题三：显式 create(ctx=False) 压过数据件 true（--no-ctx 同形）。"""
        eng = self._eng("ctx_default = true\n\n" + B.PLAN.format(retry_line=""))
        sid = self._create(eng, ctx=False)
        self.assertEqual(eng.state(sid)["ctx_schema"], "none")


if __name__ == "__main__":
    unittest.main()

"""批87补二 考题——目标跳过不得冒充全绿（smoke9 补一遗留反例）。

工单（补二，只堵**一个**已实测反例）：

  批87补一把 `face_of` 改成「有注册目标且目标有结论 ⇒ 按目标自己的结论判」，
  但**漏了一条边**：目标被 **SKIPPED**（skipped／xfail／状态不明）时，
  `target_outcome` 三档里目标落在 **unknown**——补一的写法在
  「failed 空、passed 空」时**落回旧口径** `liveness.result_green(result)`，
  于是 `passed=True`／`acceptance_green=True` 的**可见套件绿**把
  「目标压根没过」放行成 **green**。

  实测反例：目标 SKIPPED ＋ passed=True／acceptance_green=True
  ⇒ 旧 `face_of` 返回 **green**。

治法（**不加阈值、不加提醒、不改提示词**）：
  ① 有注册目标且目标落 **unknown**（skipped／xfail／状态不明）⇒ 判 **gap**
     ——**不得落回可见套件绿**；「别的测试绿了」≠「目标过了」。
  ② 目标 **failed** 仍判 **fail**；目标全 **passed** 仍判 **green**；
     **无注册目标**旧路径逐字节不变。
  ③ 加生产端到端考卷：SKIPPED 目标 ⇒ 判据面 gap ＋ **不许 task.completed**
     （会话收不了口）；not_found／未执行仍 gap（**不回红**——不因
     「没跑」而误判失败）。

判据集中在 `convergence.face_of`／`convergence.target_outcome` 一处——
镜面／F 轨迹／best／gate 四者同读 ⇒ 同口径。
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
for p in (str(REPO / "py"), str(REPO / "runtime"), str(REPO / "runtime" / "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime import convergence as convmod  # noqa: E402


TARGET = "tests/test_utils.py::test_from_iso_datetime"

#: 目标被 SKIPPED，但**别的**测试全绿 ⇒ 可见套件绿（passed=True／
#: acceptance_green=True）——这就是漏口本身。
RESULT_SKIPPED = {
    "passed": True,
    "returncode": 0,
    "acceptance_green": True,
    "summary": [
        "SKIPPED tests/test_utils.py::test_from_iso_datetime",
        "PASSED tests/test_utils.py::test_other",
        "================= 1 passed, 1 skipped in 0.10s ==================",
    ],
}

#: 目标真过（补一 1252 形）——回归护栏：补二不许把这条打红。
RESULT_PASSED = {
    "passed": True,
    "returncode": 0,
    "acceptance_green": True,
    "summary": [
        "PASSED tests/test_utils.py::test_from_iso_datetime",
        "================= 1 passed, 1 skipped in 0.10s ==================",
    ],
}

#: 目标真败——回归护栏：补二不许把这条打绿。
RESULT_FAILED = {
    "passed": False,
    "returncode": 1,
    "summary": [
        "FAILED tests/test_utils.py::test_from_iso_datetime",
        "================= 1 failed in 0.10s ==================",
    ],
}


class SkippedTargetExams(unittest.TestCase):
    """① 判据面：skipped 不得冒充全绿。"""

    def test_30_skipped_target_is_gap(self):
        """**目标 SKIPPED ⇒ gap**——不许被可见套件绿放行成 green。"""
        face = convmod.face_of(dict(RESULT_SKIPPED), [TARGET])
        self.assertEqual(face, "gap",
                         "目标被跳过却判成 green（可见套件绿冒充全绿）")

    def test_31_skipped_outcome_unknown(self):
        """目标结论三档：skipped ⇒ **unknown**（不是 passed）。"""
        out = convmod.target_outcome(dict(RESULT_SKIPPED), [TARGET])
        self.assertEqual(out["passed"], [])
        self.assertEqual(out["failed"], [])
        self.assertEqual(out["unknown"], [TARGET],
                         "skipped 目标该落 unknown 档")

    def test_32_failed_target_still_fail(self):
        """**目标真败仍 fail**（补二不许把红的洗成绿）。"""
        self.assertEqual(convmod.face_of(dict(RESULT_FAILED), [TARGET]), "fail")

    def test_33_passed_target_still_green(self):
        """**目标真过仍 green**（补一 1252 形回归护栏）。"""
        self.assertEqual(convmod.face_of(dict(RESULT_PASSED), [TARGET]), "green")

    def test_34_no_target_old_path_unchanged(self):
        """**无注册目标 ⇒ 旧路径逐字节不变**：`acceptance_green` 优先于 `passed`。"""
        self.assertEqual(convmod.face_of(dict(RESULT_SKIPPED), None), "green")
        narrow = dict(RESULT_SKIPPED)
        narrow["acceptance_green"] = False
        self.assertEqual(convmod.face_of(narrow, None), "fail")

    def test_35_not_found_still_gap_not_red(self):
        """**not_found／未执行仍 gap**（不回红——「没跑」不是「跑挂了」）。"""
        result = {
            "passed": True, "returncode": 0, "acceptance_green": True,
            "summary": ["PASSED tests/test_utils.py::test_other",
                        "1 passed, 1 deselected in 0.10s"],
            "target_results": [{"id": TARGET, "status": "not_found"}],
        }
        self.assertEqual(convmod.face_of(result, [TARGET]), "gap")

    def test_36_model_self_report_not_criterion(self):
        """**模型自报不参与判定**：带不带 `report_verdict` 结论一模一样。"""
        plain = convmod.face_of(dict(RESULT_SKIPPED), [TARGET])
        self_reported = dict(RESULT_SKIPPED)
        self_reported["report_verdict"] = "pass"
        self.assertEqual(convmod.face_of(self_reported, [TARGET]), plain)


class ProductionSkippedExams(unittest.TestCase):
    """② 生产面：目标被跳过 ⇒ 收不了口（不许 task.completed）。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="b87c-"))
        self.addCleanup(self._rmtree)
        for key in ("SIH_TASK", "SIH_PLAN", "SIH_TEST_SELECTOR"):
            os.environ.pop(key, None)

    def _rmtree(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_37_skipped_target_cannot_complete(self):
        """**目标 SKIPPED ⇒ 会话不许 task.completed**（不许拿可见套件绿收口）。

        走真引擎：注册目标真跑过但被 **skip** ⇒ 判据面 gap ⇒ 收口判据
        不成立 ⇒ 终态不是 completed。
        """
        from sihruntime.engine import Engine, fold
        from sihruntime import providers as providersmod

        repo = self.tmp / "repo"
        repo.mkdir(parents=True, exist_ok=True)
        (repo / "test_calc.py").write_text(
            "import unittest\n\n"
            "class TestAdd(unittest.TestCase):\n"
            "    @unittest.skip('批87补二夹具：目标被跳过')\n"
            "    def test_add(self):\n"
            "        self.assertEqual(1, 1)\n\n"
            "if __name__ == '__main__':\n    unittest.main()\n",
            encoding="utf-8")

        agents = self.tmp / "agents.toml"
        agents.write_text(
            "[agent.builder]\n"
            "charter = \"构建工。\"\n"
            "provider = \"b87c-builder\"\n"
            "model = \"demo\"\n"
            "tools = [\"read_file\", \"present\", \"task_done\", \"run_tests\"]\n"
            "budget = { calls = 6, tokens = 4000, context_tokens = 2000 }\n"
            "max_turns = 4\n\n"
            "[agent.writer]\n"
            "charter = \"占位写手。\"\n"
            "provider = \"b87c-builder\"\n"
            "model = \"demo\"\n"
            "tools = [\"read_file\"]\n"
            "budget = { calls = 2, tokens = 1000, context_tokens = 1000 }\n"
            "max_turns = 1\n",
            encoding="utf-8")
        plan = self.tmp / "plan.toml"
        plan.write_text(
            "[plan.recreate_loop]\n"
            "description = \"批87补二夹具\"\n"
            "profile = \"long_horizon_bugfix\"\n\n"
            "[[plan.recreate_loop.step]]\n"
            "id = \"build\"\n"
            "agent = \"builder\"\n"
            "needs = []\n",
            encoding="utf-8")

        class _Provider:
            def complete(self, request: dict) -> dict:
                history = request.get("history") or []
                tools = [h.get("tool") for h in history]
                if "run_tests" not in tools:
                    return {"action": "tool", "tool": "run_tests",
                            "args": {}, "unc": 0.0}
                if "present" not in tools:
                    return {"action": "tool", "tool": "present",
                            "args": {"files": [{"path": "test_calc.py"}],
                                     "note": "交付"}, "unc": 0.0}
                if "task_done" not in tools:
                    return {"action": "tool", "tool": "task_done",
                            "args": {"summary": "已跑测"}, "unc": 0.0}
                return {"action": "final", "text": "完成", "unc": 0.0}

        providersmod.PROVIDERS.setdefault("b87c-builder", _Provider)
        eng = Engine(self.tmp / "run", agents_path=agents, plans_path=plan,
                     demo_src=repo)
        sid = eng.create("跑一次验收目标", plan_id="recreate_loop",
                         source=repo, ctx=False,
                         verify_targets=[TARGET])
        types = [ev["type"] for ev in eng.session(sid).ledger.events]
        st = fold(eng.session(sid))
        self.assertNotEqual(st.get("done"), "completed",
                            "目标被跳过却收了 completed（可见套件绿冒充全绿）")
        self.assertNotIn("task.completed", types,
                         f"目标被跳过却落了 task.completed（{types[-6:]}）")

    def test_38_no_new_threshold(self):
        """**本补二不加新阈值**：判据面不许夹带新数字阈值常量。"""
        src = Path(convmod.__file__).read_text(encoding="utf-8")
        for token in ("_THRESHOLD", "MAX_ROUNDS", "ROUND_LIMIT", "RETRY_LIMIT"):
            self.assertNotIn(token, src, f"判据面夹带新阈值常量：{token}")

    def test_39_judge_zero_llm(self):
        """**判卷零 LLM**：判据面不许混进 LLM／网络调用。"""
        src = Path(convmod.__file__).read_text(encoding="utf-8")
        for banned in ("import openai", "requests.post", "httpx", "anthropic"):
            self.assertNotIn(banned, src, f"判据面混进了 LLM／网络调用：{banned}")


if __name__ == "__main__":
    unittest.main()

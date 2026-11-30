"""批87补一 考题——目标全过直接判绿并合法收口（smoke9 实测根因批）。

工单（补一，只修**正常收口的最后漏口**，不扩展新功能）：

  smoke9 实测读数（1252 工件）：`target_evidence` 读数
  **covered=True／missing=[]／deselected=34**——目标**真跑过且 PASSED**，
  但 `convergence.face_of` 仍返回 **fail**：容器侧因工人给了 `-k` 选择器而标
  `acceptance_green=False`（narrowed），`liveness.result_green` 优先取它 ⇒
  判成 fail ⇒ 会话**永远收不了口**（380 轮反复跑测），最后靠 529 后的 best
  快照侥幸 pass，**终态是 task.failed 而非 task.completed**。

  治法（**不加阈值、不加提醒、不改提示词**）：
  ① `face_of` 在**有注册目标且目标有结论**时，按**目标自己的结论**判
     green/fail——不得再被与目标无关的 `acceptance_green`／`narrowed` 卡住；
     目标**缺证**仍判 gap（无有效证据）；**无注册目标**的旧路径逐字节不变。
  ② 生产端到端考卷：目标 PASSED ＋ 其他节点 deselected ⇒ face=green ＋
     **真实引擎 task.completed**（不是 task.failed）；1252 形
     （4 passed, 34 deselected）必须过；905 形（目标未执行）仍 gap；
     模型自报（`report_verdict`）**不参与**判定。

三根病根的**判据集中在一处**（`convergence.target_evidence` ／
`convergence.target_outcome`）——镜面／F 轨迹／best／gate 四者同读 ⇒ 同口径。
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
for p in (str(REPO / "py"), str(REPO / "runtime"), str(REPO / "runtime" / "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime import convergence as convmod            # noqa: E402
from sihruntime import providers as providersmod          # noqa: E402
from sihruntime.canon import sha16                       # noqa: E402
from sihruntime.engine import Engine, fold                # noqa: E402


# ══════════════════════════════════════════════════════════════════════
# ① 判据面：有注册目标时按目标结论判 green/fail（不被无关标志卡住）
# ══════════════════════════════════════════════════════════════════════

class TargetOutcomeExams(unittest.TestCase):
    """① `face_of` 的目标口径（机械判据；真工件逐字形态）。"""

    #: smoke9 1252 工件逐字（真跑测回执）：目标 PASSED ＋ 其他节点 deselected。
    RESULT_1252 = {
        "passed": True,
        "returncode": 0,
        # 容器侧因工人给了 -k 选择器而标 False（narrowed）——**与目标过没过无关**。
        "acceptance_green": False,
        "summary": [
            "PASSED tests/test_utils.py::test_from_iso_datetime[timezone1-True]",
            "PASSED tests/test_utils.py::test_from_iso_datetime[timezone1-False]",
            "================= 4 passed, 34 deselected, 1 warning in <t>s ==================",
        ],
    }
    TARGET_1252 = "tests/test_utils.py::test_from_iso_datetime[timezone1-False]"

    #: smoke8 905 工件逐字：目标被 deselect（跑的是**别的**同名族节点）。
    RESULT_905 = {
        "passed": True,
        "returncode": 0,
        "acceptance_green": False,
        "summary": [
            "PASSED test/api/simple_test.py::test__api__fix_string_specific",
            "======================= 2 passed, 5 deselected in <t>s ========================",
        ],
    }
    TARGET_905 = "test/api/simple_test.py::test__api__fix_string"

    def test_10_target_passed_is_green(self):
        """**目标真跑过且 PASSED ⇒ green**——不被 `acceptance_green=False`
        （narrowed／与目标无关）卡住（smoke9 1252 实测读数）。"""
        face = convmod.face_of(dict(self.RESULT_1252), [self.TARGET_1252])
        self.assertEqual(face, "green",
                         "目标已 PASSED 却不是 green（1252 收口漏口未除）")
        ev = convmod.target_evidence(dict(self.RESULT_1252), [self.TARGET_1252])
        self.assertTrue(ev["covered"], "目标证据读数与 face 不一致")
        self.assertEqual(ev["missing"], [], "目标被判缺证（但它真跑过）")

    def test_11_target_failed_is_fail(self):
        """**目标真败仍判 fail**（不许被绿色标志掩盖）。"""
        result = {"passed": False, "returncode": 1, "acceptance_green": False,
                  "summary": [f"FAILED {self.TARGET_905}",
                              "======================= 1 failed in <t>s ========================"]}
        face = convmod.face_of(result, [self.TARGET_905])
        self.assertEqual(face, "fail", "目标真败却判成非 fail")

    def test_12_target_missing_still_gap(self):
        """**905 形：目标未执行仍 gap**（无有效证据，不许假绿）。"""
        face = convmod.face_of(dict(self.RESULT_905), [self.TARGET_905])
        self.assertEqual(face, "gap",
                         "目标未执行却不是 gap（905 病根回潮）")
        ev = convmod.target_evidence(dict(self.RESULT_905), [self.TARGET_905])
        self.assertFalse(ev["covered"], "目标缺证却判 covered")
        self.assertTrue(ev["missing"], "目标缺证却报 missing=[]")

    def test_13_no_target_old_path_unchanged(self):
        """**无注册目标 ⇒ 旧路径逐字节不变**：`acceptance_green` 优先于 `passed`
        （批⑪第①件口径在位），不因本批改动而漂移。"""
        result = {"passed": True, "returncode": 0, "acceptance_green": False,
                  "summary": ["1 passed"]}
        self.assertEqual(convmod.face_of(dict(result)), "fail",
                         "无目标旧路径变了（acceptance_green 优先口径被破坏）")
        result2 = {"passed": True, "returncode": 0, "summary": ["1 passed"]}
        self.assertEqual(convmod.face_of(dict(result2)), "green",
                         "无目标旧路径变了（passed 口径被破坏）")

    def test_14_model_self_report_not_criterion(self):
        """**模型自报不参与判定**：带不带 `report_verdict`，结论必须一模一样。"""
        plain = convmod.face_of(dict(self.RESULT_1252), [self.TARGET_1252])
        claimed = convmod.face_of(
            dict(self.RESULT_1252, report_verdict="全部通过"), [self.TARGET_1252])
        self.assertEqual(plain, claimed, "模型自报改变了判定（自报成了判据）")

    def test_15_target_outcome_partition(self):
        """**目标结论三档**（passed／failed／unknown）机械可判。"""
        out = convmod.target_outcome(dict(self.RESULT_1252), [self.TARGET_1252])
        self.assertEqual(out["passed"], [self.TARGET_1252])
        self.assertEqual(out["failed"], [])
        self.assertEqual(out["unknown"], [])
        out905 = convmod.target_outcome(dict(self.RESULT_905), [self.TARGET_905])
        self.assertEqual(out905["passed"], [])
        self.assertEqual(out905["failed"], [])
        self.assertEqual(out905["unknown"], [self.TARGET_905],
                         "905 形的目标该是 unknown（没结论），不是 passed")


# ══════════════════════════════════════════════════════════════════════
# ② 生产端到端：真实引擎 task.completed（不是 task.failed）
# ══════════════════════════════════════════════════════════════════════

BASE_FILE = "def add(a, b):\n    return a + b\n"
BASE_OUT = "old content\n"
TEST_FILE = (
    "import unittest\n\n"
    "from calc import add\n\n\n"
    "class TestAdd(unittest.TestCase):\n"
    "    def test_add(self):\n"
    "        self.assertEqual(add(2, 3), 5)\n\n\n"
    "if __name__ == '__main__':\n    unittest.main()\n"
)

AGENTS = """\
[agent.builder]
charter = "构建工：改文件、present、task_done。"
provider = "b87-builder"
model = "demo"
tools = ["apply_patch", "present", "task_done", "run_tests"]
budget = { calls = 20, tokens = 10000, context_tokens = 8000 }
max_turns = 8

[agent.writer]
charter = "占位写手。"
provider = "b87-builder"
model = "demo"
tools = ["read_file"]
budget = { calls = 2, tokens = 1000, context_tokens = 1000 }
max_turns = 1
"""

PLAN = """\
[plan.recreate_loop]
description = "批87补一夹具：目标全过后合法收口"
profile = "long_horizon_bugfix"

[[plan.recreate_loop.step]]
id = "build"
agent = "builder"
needs = []
"""


class _BuilderProvider:
    """真跑一遍：apply_patch 改文件 → present → task_done → 收尾。

    **不跑 run_tests**（跑测面由引擎的判据闸自己跑——这里要验的是
    「目标全过 ⇒ 引擎按注册判据收口」，不是模型自跑测）。
    """

    name = "b87-builder"

    def complete(self, request: dict) -> dict:
        history = request.get("history") or []
        tools = [h.get("tool") for h in history]
        if "apply_patch" not in tools:
            return {"action": "tool", "tool": "apply_patch",
                    "args": {"path": "out.txt",
                             "expected_old_sha": sha16(BASE_OUT),
                             "new_content": "new content\n"},
                    "unc": 0.0}
        if "present" not in tools:
            return {"action": "tool", "tool": "present",
                    "args": {"files": [{"path": "out.txt"}], "note": "交付 out.txt"},
                    "unc": 0.0}
        if "task_done" not in tools:
            return {"action": "tool", "tool": "task_done",
                    "args": {"summary": "out.txt 已重建"}, "unc": 0.0}
        return {"action": "final", "text": "已完成", "unc": 0.0}


class ProductionClosureExams(unittest.TestCase):
    """② 真引擎（生产路径）走到 task.completed。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="b87b-e2e-"))
        self.addCleanup(self._rmtree)
        for key in ("SIH_TASK", "SIH_PLAN", "SIH_TEST_SELECTOR"):
            os.environ.pop(key, None)

    def _rmtree(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _repo(self) -> Path:
        repo = self.tmp / "repo"
        repo.mkdir(parents=True, exist_ok=True)
        proc = subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo,
                              capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr)
        subprocess.run(["git", "config", "user.name", "fixture"], cwd=repo,
                       capture_output=True, text=True)
        subprocess.run(["git", "config", "user.email", "fixture@localhost"],
                       cwd=repo, capture_output=True, text=True)
        (repo / "calc.py").write_text(BASE_FILE, encoding="utf-8")
        (repo / "test_calc.py").write_text(TEST_FILE, encoding="utf-8")
        (repo / "out.txt").write_text(BASE_OUT, encoding="utf-8")
        subprocess.run(["git", "add", "-A"], cwd=repo, capture_output=True, text=True)
        subprocess.run(["git", "commit", "-q", "-m", "初始版本"], cwd=repo,
                       capture_output=True, text=True)
        return repo

    def _engine(self, repo: Path, selector: str) -> Engine:
        agents = self.tmp / "agents.toml"
        agents.write_text(AGENTS, encoding="utf-8")
        plan = self.tmp / "plan.toml"
        plan.write_text(PLAN, encoding="utf-8")
        providersmod.PROVIDERS.setdefault("b87-builder", _BuilderProvider)
        eng = Engine(self.tmp / "run", agents_path=agents, plans_path=plan,
                     demo_src=repo)
        return eng

    def test_20_target_passed_closes_completed(self):
        """**目标全过 ⇒ 真实引擎 task.completed**（不是 task.failed）——
        1252 形（目标 PASSED ＋ 其他节点 deselected）必须过。"""
        repo = self._repo()
        eng = self._engine(repo, "test_calc.py::TestAdd::test_add")
        sid = eng.create("重建 out.txt", plan_id="recreate_loop",
                         source=repo, ctx=False,
                         verify_targets=["test_calc.py::TestAdd::test_add"])
        types = [ev["type"] for ev in eng.session(sid).ledger.events]
        self.assertIn("task.completed", types,
                      f"目标全过却没收成 completed（终态 {types[-6:]}）")
        self.assertNotIn("task.failed", types,
                         f"目标全过却落了 task.failed（{types[-6:]}）")
        st = fold(eng.session(sid))
        self.assertEqual(st["done"], "completed",
                         f"会话终态不是 completed（{st['done']}）")

    def test_21_face_reading_on_real_run(self):
        """**生产面的 face 读数**：注册目标真跑过且 PASSED ⇒ face=green
        （跑测回执按真工件形态喂进去：目标 PASSED ＋ 其他节点 deselected）。"""
        result = {
            "passed": True, "returncode": 0, "acceptance_green": False,
            "summary": [
                "PASSED test_calc.py::TestAdd::test_add",
                "================= 1 passed, 4 deselected in <t>s ==================",
            ],
        }
        face = convmod.face_of(result, ["test_calc.py::TestAdd::test_add"])
        self.assertEqual(face, "green",
                         "生产面读数：目标全过却不是 green（收口漏口未除）")

    def test_22_target_missing_still_gap_on_real_shape(self):
        """**905 形在生产面仍 gap**：目标未执行（被 deselect）⇒ 无有效证据。"""
        result = {
            "passed": True, "returncode": 0, "acceptance_green": False,
            "summary": [
                "PASSED test_calc.py::TestAdd::test_add_specific",
                "================= 2 passed, 5 deselected in <t>s ==================",
            ],
        }
        face = convmod.face_of(result, ["test_calc.py::TestAdd::test_add"])
        self.assertEqual(face, "gap",
                         "生产面读数：目标未执行却不是 gap（905 病根回潮）")

    def test_23_no_new_threshold(self):
        """**本补一不加新阈值**：判据面不许夹带新数字阈值常量。"""
        src = Path(convmod.__file__).read_text(encoding="utf-8")
        for token in ("_THRESHOLD", "MAX_ROUNDS", "ROUND_LIMIT", "RETRY_LIMIT"):
            self.assertNotIn(token, src, f"判据面夹带新阈值常量：{token}")

    def test_24_judge_zero_llm(self):
        """**判卷零 LLM**：判据面不许混进 LLM／网络调用。"""
        src = Path(convmod.__file__).read_text(encoding="utf-8")
        for banned in ("import openai", "requests.post", "httpx", "anthropic"):
            self.assertNotIn(banned, src, f"判据面混进了 LLM／网络调用：{banned}")


if __name__ == "__main__":
    unittest.main()

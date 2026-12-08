"""批87补三 考题——自报判定不再重置全绿交卷计数（smoke10 1252 根因批）。

工单（补三，只修**全绿计数被 verdict 自报重置**这一条）：

  smoke10 实测（1252 工件）：工人每轮「`run_tests` 全绿 → `report_verdict`
  → `run_tests` 全绿」，会话已 40+ 轮跑测仍不收卷。
  病根＝`core/law/liveness-policy.toml` 的
  `[nonconvergence].green_stall_submit_tools` 把 **`report_verdict`**
  列进了「交卷了」集合——`green_stall_streak` 遇到交卷工具即**断段归零** ⇒
  全绿计数每轮被自报清零 ⇒ nudge（N）／close（N+M）**永不触发**。

  治法（**只动判据面一个集合；不加新阈值；不改 task_done／present 语义**）：
  ① `report_verdict` 移出「交卷」集合——**自报判定 ≠ 任务交卷**
     （自报只答「模型认为结论是什么」，交卷答「补丁与结论已交付」）；
  ② `task_done`／`present` 的真实完成语义**一字不动**（仍断段）；
  ③ 加生产端到端考卷：多轮 `run_tests` 绿 ＋ `report_verdict` 穿插 ⇒
     `green_stall_streak` 连续计数**不被自报清零**，既有 nudge／close
     仍按原 N／M 触发；真正 `task_done`／`present` 才断段。

判据源＝法源侧数据件（`core/law/liveness-policy.toml`）；码里零字面量。
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))
for p in (str(REPO / "py"), str(REPO / "runtime"), str(REPO / "runtime" / "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime import liveness  # noqa: E402
from sihruntime.engine import Engine, Session  # noqa: E402
from sihruntime.artifacts import Artifacts  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

POLICY = PATHS.get("core_law") / "liveness-policy.toml"


def _hist(rows):
    """工具历史：`(工具名, 是否全绿, 输出哈希)` → 引擎认的 history 行。"""
    out = []
    for tool, green, out_hash in rows:
        out.append({
            "tool": tool,
            "args": {},
            "result": {"passed": bool(green), "returncode": 0 if green else 1,
                       "summary": []},
            "out_hash": out_hash,
        })
    return out


class SubmitSetExams(unittest.TestCase):
    """① 判据源：交卷集合的现读读数。"""

    def test_40_self_report_not_submit(self):
        """**`report_verdict` 不在交卷集合里**（自报判定 ≠ 任务交卷）。"""
        subs = liveness.nc_green_submit_tools()
        self.assertNotIn("report_verdict", subs,
                         "自报判定仍在交卷集合里（全绿计数会被清零）")

    def test_41_real_submit_tools_kept(self):
        """**真实交卷语义一字不动**：`task_done`／`present` 仍在集合里。"""
        subs = liveness.nc_green_submit_tools()
        self.assertIn("task_done", subs, "task_done 交卷语义被动了")
        self.assertIn("present", subs, "present 交卷语义被动了")

    def test_42_set_read_from_policy_file(self):
        """集合**现读法源侧数据件**（码里零字面量；改判据＝改本件）。"""
        text = POLICY.read_text(encoding="utf-8")
        line = [ln for ln in text.splitlines()
                if ln.strip().startswith("green_stall_submit_tools")]
        self.assertTrue(line, "法源件里没有 green_stall_submit_tools")
        self.assertNotIn("report_verdict", line[0],
                         "法源件里 report_verdict 还在交卷集合里")


class StreakCountingExams(unittest.TestCase):
    """② 计数面：自报不再清零，真交卷才断段。"""

    def test_43_self_report_does_not_reset(self):
        """**多轮绿 ＋ 自报穿插 ⇒ 连续计数不被清零**（smoke10 病根）。"""
        hist = _hist([
            ("run_tests", True, "h1"),
            ("report_verdict", True, "h2"),
            ("run_tests", True, "h3"),
            ("report_verdict", True, "h4"),
            ("run_tests", True, "h5"),
        ])
        count, anchor = liveness.green_stall_streak(
            hist, ("run_tests",), liveness.nc_green_submit_tools())
        self.assertEqual(count, 3,
                         "自报判定把全绿计数清零了（收口闸永不触发）")
        self.assertTrue(anchor, "全绿段锚缺失")

    def test_44_real_submit_still_breaks(self):
        """**真交卷仍断段**：`task_done`／`present` 归零。"""
        for submit in ("task_done", "present"):
            hist = _hist([("run_tests", True, "h1"), (submit, True, "h2")])
            count, _ = liveness.green_stall_streak(
                hist, ("run_tests",), liveness.nc_green_submit_tools())
            self.assertEqual(count, 0, f"{submit} 交卷后计数没归零")

    def test_45_not_green_still_resets(self):
        """全绿状态一变（不再全绿）→ 归零（语义不动）。"""
        hist = _hist([("run_tests", True, "h1"), ("run_tests", True, "h2"),
                      ("run_tests", False, "h3")])
        count, _ = liveness.green_stall_streak(
            hist, ("run_tests",), liveness.nc_green_submit_tools())
        self.assertEqual(count, 0)


class ProductionGateExams(unittest.TestCase):
    """③ 生产面：既有 nudge／close 按原 N／M 触发（自报穿插也触发）。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="b87d-"))
        self.addCleanup(self._rmtree)
        os.environ["SIH_NONCONV_PROBE"] = "1"
        self.addCleanup(os.environ.pop, "SIH_NONCONV_PROBE", None)

    def _rmtree(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _engine(self) -> Engine:
        return Engine.__new__(Engine)      # 免全量初始化（只测闸判定面）

    def _session(self) -> Session:
        sdir = self.tmp / "s"
        return Session(sdir, Artifacts(sdir / "artifacts"))

    @staticmethod
    def _st(history):
        return {"history": {"v": history}}

    def test_46_nudge_fires_with_self_report_interleaved(self):
        """**自报穿插 ⇒ nudge 照常触发**（原 N，现读法源件）。"""
        eng = self._engine()
        s = self._session()
        hist = _hist([("run_tests", True, "h1"), ("report_verdict", True, "h2"),
                      ("run_tests", True, "h3")])
        st = self._st(hist)
        notice = eng._green_stall_notice(s, st, {"id": "v"})
        self.assertIsNotNone(notice, "自报穿插后强催交没投出（收不了口）")
        row = eng._probe_take()["nonconv_probe"][-1]
        self.assertEqual(row["gate"], "green_stall_nudge")
        self.assertTrue(row["hit"], f"nudge 未命中：{row}")

    def test_47_close_fires_with_self_report_interleaved(self):
        """**自报穿插 ⇒ close 照常触发**（原 N+M；须强催交已投过）。"""
        eng = self._engine()
        s = self._session()
        hist = _hist([("run_tests", True, f"h{i}") for i in range(5)])
        st = self._st(hist)
        # 先投一次强催交（投递标记落账——照引擎既有投递形状）。
        anchor = eng._green_streak(st, {"id": "v"})[1]
        s.ledger.append("model.requested", {"green_stall_nudge": True,
                                            "green_stall_anchor": anchor})
        closed = eng._check_green_stall(s, st, {"id": "v"})
        self.assertTrue(closed, "自报穿插后强制收口没触发（收不了口）")
        types = [ev["type"] for ev in s.ledger.events]
        self.assertIn("task.failed", types, "强制收口没落 task.failed")
        failed = [ev for ev in s.ledger.events if ev["type"] == "task.failed"][-1]
        self.assertEqual(failed["payload"]["rule"], "LIV-04")
        self.assertGreaterEqual(failed["payload"]["green_count"], 5,
                                "收口时的全绿计数被自报压低了")

    def test_48_no_new_threshold(self):
        """**本补三不加新阈值**：N／M 仍现读法源件（值未变）。"""
        self.assertEqual(liveness.nc_green_nudge_after(), 2)
        self.assertEqual(liveness.nc_green_close_after(), 3)
        src = Path(liveness.__file__).read_text(encoding="utf-8")
        for token in ("_THRESHOLD", "MAX_ROUNDS", "ROUND_LIMIT", "RETRY_LIMIT"):
            self.assertNotIn(token, src, f"判据面夹带新阈值常量：{token}")

    def test_49_judge_zero_llm(self):
        """**判卷零 LLM**：判据面不许混进 LLM／网络调用。"""
        src = Path(liveness.__file__).read_text(encoding="utf-8")
        for banned in ("import openai", "requests.post", "httpx", "anthropic"):
            self.assertNotIn(banned, src, f"判据面混进了 LLM／网络调用：{banned}")


if __name__ == "__main__":
    unittest.main()

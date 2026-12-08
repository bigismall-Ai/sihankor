"""批87补五 考题——其他工具不再打断重复失败序列（smoke11 1252 根因批）。

工单（补五，只修**重复失败序列被其他工具打断**这一条）：

  smoke11 实测（1252 工件）：同一失败 `out_hash` 已连续 **131 次**，会话仍
  不收卷。
  病根＝`runtime/sihruntime/liveness.py::repeat_run` 的尾部连续段扫描：
  遇**非监测工具**（`report_verdict`／`read_file` 等）直接 `break` ⇒ 工人每轮
  「run_tests 失败 → 夹一个别的工具 → run_tests 失败」就把连续段打断 ⇒
  每次只剩 1 次 ⇒ 强提醒（N）／收口（N+M）**永不触发**。

  治法（**判据集中一处；不加阈值；不放宽任何证据口径**）：
  ① 非监测工具 **continue**——**不参与计数、也不打断**目标序列
     （口径说清：不参与 ≠ 打断）；
  ② 监测目标的**输出哈希一变仍立即重置**（段口径不变）；空哈希／坏行照旧
     失败关闭（读不出证据就不给证据）；
  ③ **真实交付**（`task_done`／`present`）**仍断段**——与批87补三的绿色
     计数**同源**（交卷＝这段结束；自报判定 `report_verdict` 不是交付）。

判据源＝法源侧数据件（`core/law/liveness-policy.toml`
`[nonconvergence].nonconv_submit_tools`）；码里零字面量。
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
    """工具历史：`(工具名, 输出哈希)` → 引擎认的 history 行。"""
    return [{"tool": t, "out_hash": h, "args": {}, "result": {}}
            for t, h in rows]


class RepeatSequenceExams(unittest.TestCase):
    """① 判据面：非监测工具不打断目标序列。"""

    def test_50_other_tool_does_not_break(self):
        """**run_tests h1 → report_verdict → run_tests h1 ⇒ count=2**。

        病根形（smoke11 1252）：非监测工具夹在目标序列中间就把段打断。
        """
        hist = _hist([("run_tests", "h1"), ("report_verdict", "v1"),
                      ("run_tests", "h1")])
        count, digest, tool = liveness.repeat_run(
            hist, ("run_tests",), liveness.nc_nonconv_submit_tools())
        self.assertEqual(count, 2,
                         "非监测工具把目标序列打断了（不参与 ≠ 打断）")
        self.assertEqual(digest, "h1")
        self.assertEqual(tool, "run_tests")

    def test_51_read_file_also_does_not_break(self):
        """`read_file` 同样不打断（非监测工具一视同仁）。"""
        hist = _hist([("run_tests", "h1"), ("read_file", "r1"),
                      ("run_tests", "h1"), ("read_file", "r2")])
        count, _digest, _tool = liveness.repeat_run(
            hist, ("run_tests",), liveness.nc_nonconv_submit_tools())
        self.assertEqual(count, 2, "read_file 把目标序列打断了")

    def test_52_hash_change_still_resets(self):
        """**监测目标哈希一变仍立即重置**（段口径不动）。"""
        hist = _hist([("run_tests", "h1"), ("report_verdict", "v1"),
                      ("run_tests", "h2"), ("run_tests", "h2")])
        count, digest, _tool = liveness.repeat_run(
            hist, ("run_tests",), liveness.nc_nonconv_submit_tools())
        self.assertEqual(count, 2)
        self.assertEqual(digest, "h2", "哈希一变没重置（段口径被放宽了）")

    def test_53_real_submit_still_breaks(self):
        """**真实交付仍断段**（与补三绿色计数同源）：`task_done`／`present`。"""
        for submit in ("task_done", "present"):
            # 交付在尾部 ⇒ 计数归零（交付＝这段结束）。
            hist = _hist([("run_tests", "h1"), (submit, "d1")])
            count, _digest, _tool = liveness.repeat_run(
                hist, ("run_tests",), liveness.nc_nonconv_submit_tools())
            self.assertEqual(count, 0, f"{submit} 交付后没断段")
            # 交付**之后**又跑的段照走（交付前的历史不算这段）。
            hist2 = _hist([("run_tests", "h1"), (submit, "d1"),
                           ("run_tests", "h2"), ("run_tests", "h2")])
            count2, digest2, _t2 = liveness.repeat_run(
                hist2, ("run_tests",), liveness.nc_nonconv_submit_tools())
            self.assertEqual(count2, 2, f"{submit} 交付后新段没照走")
            self.assertEqual(digest2, "h2")

    def test_54_empty_hash_still_fail_closed(self):
        """**空哈希／坏行照旧失败关闭**（读不出证据就不给证据）。"""
        hist = _hist([("run_tests", "h1"), ("run_tests", ""), ("run_tests", "h1")])
        count, digest, _tool = liveness.repeat_run(
            hist, ("run_tests",), liveness.nc_nonconv_submit_tools())
        # 空哈希那行**不算一次**（读不出证据就不给证据），且它**截断**序列
        # （坏行照旧失败关闭）：只认尾部那段合法证据。
        self.assertEqual(count, 1, "空哈希被当成了有效证据")
        self.assertEqual(digest, "h1")

    def test_55_submit_set_read_from_policy(self):
        """交付集合**现读法源侧数据件**（码里零字面量）。"""
        subs = liveness.nc_nonconv_submit_tools()
        self.assertIn("task_done", subs)
        self.assertIn("present", subs)
        self.assertNotIn("report_verdict", subs,
                         "自报判定被当成交付了（与补三口径不一致）")
        text = POLICY.read_text(encoding="utf-8")
        self.assertIn("nonconv_submit_tools", text)


class ProductionCloseExams(unittest.TestCase):
    """② 生产面：131 次同失败形 ⇒ 真收口（沿用原 N＋M，不加阈值）。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="b87e-"))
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

    def test_56_131_same_failure_closes(self):
        """**131 次同一失败 out_hash（含非监测工具穿插）⇒ 真收口**。

        smoke11 1252 真形：工人每轮夹一个 `report_verdict`／`read_file`。
        旧口径每次只剩 1 次 ⇒ 永不触发；新口径连续计数照走 ⇒ 按原 N＋M 收口。
        """
        eng = self._engine()
        s = self._session()
        rows = []
        for i in range(131):
            rows.append(("run_tests", "bad-hash"))
            rows.append(("report_verdict", f"v{i}"))
        hist = _hist(rows)
        st = {"history": {"v": hist}}
        count, digest, _tool = eng._nonconv_repeat(hist)
        self.assertEqual(count, 131,
                         f"131 次同失败序列被算成 {count} 次（其他工具打断了）")
        self.assertEqual(digest, "bad-hash")
        # 强提醒已投过（投递标记落账——照引擎既有投递形状）。
        s.ledger.append("model.requested", {"nonconv_nudge": True,
                                            "nonconv_hash": digest})
        closed = eng._check_nonconvergence(s, st, {"id": "v"}, hist)
        self.assertTrue(closed, "131 次同失败仍没收口（收卷闸失灵）")
        types = [ev["type"] for ev in s.ledger.events]
        self.assertIn("task.failed", types, "强制收口没落 task.failed")
        failed = [ev for ev in s.ledger.events if ev["type"] == "task.failed"][-1]
        self.assertEqual(failed["payload"]["rule"], "LIV-02")
        self.assertEqual(failed["payload"]["repeat_count"], 131)
        self.assertEqual(failed["payload"]["out_hash"], "bad-hash")

    def test_57_threshold_unchanged(self):
        """**阈值未变**（沿用原 N／M；补五不加阈值）。"""
        self.assertEqual(liveness.nc_nudge_after(), 6)
        self.assertEqual(liveness.nc_close_after(), 4)
        src = Path(liveness.__file__).read_text(encoding="utf-8")
        for token in ("_THRESHOLD", "MAX_ROUNDS", "ROUND_LIMIT", "RETRY_LIMIT"):
            self.assertNotIn(token, src, f"判据面夹带新阈值常量：{token}")

    def test_58_judge_zero_llm(self):
        """**判卷零 LLM**：判据面不许混进 LLM／网络调用。"""
        src = Path(liveness.__file__).read_text(encoding="utf-8")
        for banned in ("import openai", "requests.post", "httpx", "anthropic"):
            self.assertNotIn(banned, src, f"判据面混进了 LLM／网络调用：{banned}")


if __name__ == "__main__":
    unittest.main()

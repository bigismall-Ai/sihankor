"""批51 考题：墙钟检查**饿死**修复（LIV-05 到点强制交卷在宏步骤内部也生效）。

病根（SR 154 实战确诊 2026-11-26，监工 sr3；全文 `_sup-sr3/RUN-META.md`）：
墙钟检查住在**宏步边界**（`bench/runner.py` 工位层循环头），而
`eng.advance(max_steps=1)` 是**宏步骤**——一次调用内部跑多个模型轮（无缓冲
探针实测 ADVANCE#1=0.5s、ADVANCE#2 ≥99s 内含 8 轮）→ 检查只在宏步边界轮到，
长会话整段饿死：astropy-17642 attempt1 自闭判 fail @11769s（超墙 63%）；R2
同题 @8101s 走外层 SIGTERM 取消通道——`--wall-budget 7200` 的「到点强制交卷」
（LIV-05）两次**均未触发**（三重探针 45/40/30 秒预算全不触发，会话 258/246/
100+ 秒被外层杀；现场 6 车道 3.5 小时无一强制交卷）。

旗链本身是通的（cli.py:262 → run_real_iterative 算 wall_deadline → 每 attempt
传剩余值 → `_run_real_inner` 实收 29/39/45，monkeypatch 三次留痕）——**不是旗子
未接线，是检查点饿死**。

四考题：
  ① **饿死复现**（红臂→绿臂）：宏步骤长会话＋短墙钟 → 修复前姿态**墙外**才落行
     （饿死＝红臂证据），修复后**墙内**出 judged 行；
  ② **旗链回归**：剩余值 29/39/45 实收语义保持（cli → run_real_iterative →
     run_real → `_run_real_inner` 一路传的是「剩余秒数」，不多不少）；
  ③ **到点交卷行 judged 口径复验**：judged 终态／`abort_kind=null`／reason 带
     `rule=LIV-05` 与墙钟秒数／收卷方式＝forced_submit；
  ④ **负例**：没配预算＝旧路径逐字节不变；显式取消仍走 external_cancel
     （**不**冒充强制交卷）。

全 mock：零真模型调用、零真端口、零真容器（剧本端口注册进 `providers.PROVIDERS`，
跑批走既有 `run_real` 全链：引擎→工位→判卷→成绩行）。

跑法：
  cd runtime && env PYTHONPATH=.. python3 -m pytest tests/test_b51_wall_starvation.py -q
"""
from __future__ import annotations

import ast
import contextlib
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
sys.path.insert(0, str(REPO / "py"))
for _p in (str(RUNTIME), str(RUNTIME.parent)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
sys.path.insert(0, str(RUNTIME / "tests"))

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime import engine as enginemod                      # noqa: E402
from sihruntime import liveness                                 # noqa: E402
from sihruntime import providers                                # noqa: E402

from bench import bank as bankmod                               # noqa: E402
# 待开口：bench 的函数级读面（runner／bank／judge／semantic_gate／local_bridges 等）
# 无命令口——CLI 注册表「bench」行只有 list／prepare／selfcheck／gate／run／
# scorecard／report 七口（题库与跑批级），给不出模块级函数；待设备开口
# 「可指定模块与夹具的分命令口」。
from bench import runner as runnermod                           # noqa: E402

from test_b42_liveness_e2e import _make_range, _write_mini_bank  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

#: 墙钟余量（秒）：模型轮边界检出到点后，收尾（判卷＋落行）允许的额外耗时。
SLACK_S = 4.0
#: 墙钟预算（秒）：比预检步长、比「宏步骤（写手整步）」短——墙钟必然落在
#: **宏步骤内部**（写手那一步的模型轮之间）。
WALL_BUDGET_S = 4
#: 剧本端口每轮睡多久（秒）——一个模型轮的长度。
ROUND_S = 0.5
#: 剧本端口连读几次才交卷（＝宏步骤内的模型轮数＝READS＋1）。
READS = 12
#: 一个宏步骤（写手整步）跑满时的模型轮数。
FULL_ROUNDS = READS + 1


class _MacroStepProvider:
    """宏步骤长会话端口：每轮睡 0.5 秒，连读 12 次才交卷。

    形状＝SR 154 那个饿死现场：一个 `advance(max_steps=1)` 调用（宏步骤）内部
    跑十几个模型轮——墙钟检查若只住宏步边界，这整段**没人查墙钟**。
    """

    name = "b51-macro@1"

    def complete(self, request: dict) -> dict:
        time.sleep(ROUND_S)
        history = request.get("history") or []
        reads = [(h.get("args") or {}).get("path") for h in history
                 if h.get("tool") == "read_file"]
        if len(reads) >= READS:
            return {"action": "final", "text": "看完了。", "unc": 0.0}
        return {"action": "tool", "tool": "read_file",
                "args": {"path": "calc.py"}, "unc": 0.0}


class _FakeClock:
    """假墙钟：第一次 `monotonic()` 给基准，其后一律给「基准＋偏移」。

    偏移＝`budget - target`：迭代档算剩余值时读到「基准＋偏移」，于是
    `int(deadline - now) == target`——旗链剩余值可**钉死**（不靠真等）。
    其余属性（`time.time` 等）走真模块。
    """

    def __init__(self, base: float, offset: float):
        self._base = float(base)
        self._offset = float(offset)
        self._calls = 0

    def monotonic(self) -> float:
        self._calls += 1
        return self._base if self._calls == 1 else self._base + self._offset

    def __getattr__(self, name):        # 其余 time.* 走真模块
        return getattr(time, name)


@contextlib.contextmanager
def _engine_without_round_guard():
    """把引擎侧「模型轮边界交卷钩子」摘掉＝**修复前姿态**（红臂）。

    修法＝引擎在**模型轮边界**问一次「要不要现在交卷」（`round_guard` 钩子）。
    摘掉这个钩子＝回到修复前：墙钟检查只住宏步边界（工位层循环头）→ 长宏步骤
    整段饿死。
    """
    real_init = enginemod.Engine.__init__

    def _init(self, *args, **kwargs):
        kwargs.pop("round_guard", None)
        return real_init(self, *args, **kwargs)

    with mock.patch.object(enginemod.Engine, "__init__", _init):
        yield


class BenchCase(unittest.TestCase):
    """跑批级基类：临时靶场 ＋ 临时册子 ＋ 剧本端口登记。"""

    def setUp(self):
        self.tmp2 = Path(tempfile.mkdtemp(prefix="b51-wall-"))
        self.addCleanup(shutil.rmtree, self.tmp2, ignore_errors=True)
        self.bench_root = self.tmp2 / "bench"
        self.bench_root.mkdir(parents=True, exist_ok=True)
        old = os.environ.get("SIH_BENCH_ROOT")
        os.environ["SIH_BENCH_ROOT"] = str(self.bench_root)

        def _restore():
            if old is None:
                os.environ.pop("SIH_BENCH_ROOT", None)
            else:
                os.environ["SIH_BENCH_ROOT"] = old
        self.addCleanup(_restore)
        self.bank_path = _write_mini_bank(self.tmp2)
        self.bank = bankmod.load_bank(self.bank_path)
        self.qid = "probe/mini"
        _make_range(self.bench_root, self.qid)
        providers.PROVIDERS.setdefault("b51-macro", _MacroStepProvider)
        runnermod.clear_probe_cache()
        runnermod.clear_probe_ttl_cache()

    def _rows(self) -> list[dict]:
        path = self.bench_root / "scorecard.ndjson"
        if not path.is_file():
            return []
        return [json.loads(line) for line in
                path.read_text(encoding="utf-8").splitlines() if line.strip()]


class TestStarvation(BenchCase):
    """① 饿死复现考题：宏步骤长会话＋短墙钟。

    判别器＝**会话账**：修复后墙钟到点在宏步骤内部被检出 → 引擎侧落一条
    `task.failed{rule=LIV-05}`（账上有）；修复前墙钟检查只住宏步边界 → 账上
    **没有**那一条（工位层只是 break，不落账）→ 模型轮一直跑到宏步骤跑满。
    """

    def test_wall_expiry_inside_macro_step_gives_judged_row_in_wall(self):
        """**绿臂**：墙钟到点在**宏步骤内部**（模型轮边界）被检出 → 墙内落行。"""
        out = runnermod.run_real(self.bank, self.qid, provider="b51-macro",
                                 wall_budget_s=WALL_BUDGET_S)
        rows = self._rows()
        self.assertTrue(rows, "成绩行照旧落")
        row = rows[-1]
        self.assertNotEqual(row["verdict"], "aborted", row)
        self.assertIsNone(row["abort_kind"], row)
        self.assertIn("rule=LIV-05", str(row.get("reason") or ""), row)
        self.assertIn("到点强制交卷", str(row.get("reason") or ""), row)
        self.assertIn(f"墙钟 {WALL_BUDGET_S} 秒", str(row.get("reason") or ""), row)
        self.assertTrue((out.get("judged") or {}).get("forced_submit"), out)
        # 判别器①：会话账上**有**那枚落账（＝检查在宏步骤内部被检出）。
        fired = runnermod.session_forced_submit(out.get("session_dir") or "")
        self.assertTrue(fired.get("reason"), fired)
        self.assertIn("宏步骤内部", str(fired.get("reason") or ""), fired)
        # 判别器②：宏步骤**没跑满**（模型轮数少于跑满时的轮数）——检查到点即停。
        self.assertLess(int(out.get("model_calls") or 0), FULL_ROUNDS, out)
        # 判别器③：**墙内**交卷（修复前这行落在墙外——检查被宏步骤饿死）。
        self.assertLess(float(out.get("wall_seconds") or 0),
                        WALL_BUDGET_S + SLACK_S, out)

    def test_pre_fix_posture_starves_the_wall_check(self):
        """**红臂证据**：修复前姿态（墙钟检查只住宏步边界）→ 宏步骤跑满才落行。

        这条是「饿死」的正面读数：同一个场景、同一份预算，只把引擎侧的
        「模型轮边界交卷钩子」摘掉（＝修复前），墙钟到点后整段宏步骤没人查墙钟
        → 模型轮一路跑满（真实考场里这段就被外层 SIGTERM 切掉 → 空账）。
        """
        with _engine_without_round_guard():
            out = runnermod.run_real(self.bank, self.qid, provider="b51-macro",
                                     wall_budget_s=WALL_BUDGET_S)
        rows = self._rows()
        self.assertTrue(rows, "成绩行照旧落（修复前：晚落，不是空账）")
        row = rows[-1]
        self.assertIn("rule=LIV-05", str(row.get("reason") or ""), row)
        # 判别器①：会话账上**没有**那枚落账（＝检查没在宏步骤内部被检出）。
        fired = runnermod.session_forced_submit(out.get("session_dir") or "")
        self.assertFalse(fired.get("reason"), fired)
        # 判别器②：宏步骤**跑满**（墙钟到点后模型轮照跑——饿死）。
        self.assertEqual(int(out.get("model_calls") or 0), FULL_ROUNDS, out)
        # 判别器③：落行时刻**超墙**（整段宏步骤都跑完了才落行）。
        self.assertGreaterEqual(float(out.get("wall_seconds") or 0),
                                FULL_ROUNDS * ROUND_S, out)


class TestForcedSubmitRow(BenchCase):
    """③ 到点交卷行 judged 口径复验（＋④ 负例）。"""

    def test_judged_row_shape(self):
        """到点交卷＝**judged 终态**（不是 aborted 空账）＋口径可辨识。"""
        out = runnermod.run_real(self.bank, self.qid, provider="b51-macro",
                                 wall_budget_s=WALL_BUDGET_S)
        row = self._rows()[-1]
        reason = str(row.get("reason") or "")
        self.assertNotEqual(row["verdict"], "aborted", row)
        self.assertIsNone(row["abort_kind"], row)
        self.assertIn("rule=LIV-05", reason, row)
        self.assertIn("到点强制交卷", reason, row)
        self.assertIn(f"墙钟 {WALL_BUDGET_S} 秒", reason, row)
        self.assertEqual(runnermod.closeout_class(row), "forced_submit", row)
        self.assertNotEqual(out.get("abort_kind"), "external_cancel", out)

    def test_no_budget_keeps_old_path(self):
        """**负例**：没配预算 → 旧路径逐字节不变（不触发强制交卷）。"""
        out = runnermod.run_real(self.bank, self.qid, provider="b51-macro")
        reason = str(out.get("reason") or "")
        self.assertNotIn("到点强制交卷", reason)
        self.assertNotIn("rule=LIV-05", reason)

    def test_explicit_cancel_still_external_cancel(self):
        """**关键负例**：显式取消仍走 external_cancel（**不**冒充强制交卷）。"""
        liveness.write_cancel_marker()
        try:
            out = runnermod.run_real(self.bank, self.qid, provider="b51-macro",
                                     wall_budget_s=WALL_BUDGET_S)
        finally:
            liveness.clear_cancel_marker()
        self.assertEqual(out.get("abort_kind"), "external_cancel", out)
        self.assertNotIn("到点强制交卷", str(out.get("reason") or ""), out)
        row = self._rows()[-1]
        self.assertEqual(row["abort_kind"], "external_cancel", row)


class TestFlagChain(BenchCase):
    """② 旗链回归：剩余值 29/39/45 实收语义保持。"""

    def _received(self, target: int, budget: int = 7200) -> list:
        """跑一遍迭代档，记下 `_run_real_inner` **实收**的剩余秒数。"""
        seen: list = []

        def _fake_inner(bank, qid, **kwargs):
            seen.append(kwargs.get("wall_budget_s"))
            return {"id": qid, "status": "failed", "verdict": "fail",
                    "reason": "假判（旗链夹具）", "diff": "", "judged": {},
                    "session_dir": "", "terminal": ""}

        clock = _FakeClock(1000.0, budget - target)
        with mock.patch.object(runnermod, "_run_real_inner", _fake_inner), \
                mock.patch.object(runnermod, "time", clock):
            runnermod.run_real_iterative(self.bank, self.qid,
                                         provider="b51-none",
                                         wall_budget_s=budget)
        return seen

    def test_remaining_value_29(self):
        """SR 154 实跑留痕之一：剩余 29 秒实收 29。"""
        self.assertEqual(self._received(29), [29])

    def test_remaining_value_39(self):
        """留痕之二：剩余 39 秒实收 39。"""
        self.assertEqual(self._received(39), [39])

    def test_remaining_value_45(self):
        """留痕之三：剩余 45 秒实收 45。"""
        self.assertEqual(self._received(45), [45])

    def test_cli_wires_wall_budget_flag(self):
        """旗链头段：CLI 旗 `--wall-budget` → `run_real_iterative(wall_budget_s=…)`。"""
        source = (PATHS.get("runtime_bench") / "cli.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        found = False
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            name = getattr(func, "attr", "") or getattr(func, "id", "")
            if name != "run_real_iterative":
                continue
            for kw in node.keywords:
                if kw.arg == "wall_budget_s":
                    src = ast.unparse(kw.value)
                    self.assertIn("wall_budget", src, src)
                    found = True
        self.assertTrue(found, "CLI 没把 --wall-budget 接到迭代档（旗链断头）")


if __name__ == "__main__":
    unittest.main()

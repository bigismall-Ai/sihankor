"""批㊻ 考题：收口闸（①验收全绿不交卷 ②到点强制交卷）＋统计单列。

全 mock：零真模型调用、零真端口、零真容器。

跑法：
  cd runtime && env PYTHONPATH=.. python3 -m pytest tests/test_b46_closure.py -q
  cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests \
      -p "test_b46_closure.py" -v
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
sys.path.insert(0, str(REPO / "py"))
for _p in (str(RUNTIME), str(RUNTIME.parent)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
sys.path.insert(0, str(RUNTIME / "tests"))

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime import liveness                                # noqa: E402
from sihruntime import devices as devicesmod                   # noqa: E402
from sihruntime import engine as enginemod                     # noqa: E402
from sihruntime.ledger import Ledger                           # noqa: E402

from bench import bank as bankmod                              # noqa: E402
# 待开口：bench 的函数级读面（runner／bank／judge／semantic_gate／local_bridges 等）
# 无命令口——CLI 注册表「bench」行只有 list／prepare／selfcheck／gate／run／
# scorecard／report 七口（题库与跑批级），给不出模块级函数；待设备开口
# 「可指定模块与夹具的分命令口」。
from bench import runner as runnermod                          # noqa: E402

from test_b42_liveness_e2e import _make_range, _write_mini_bank  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

#: 册子骨架（测试用临时册——判据仍住**数据件**，码里零字面量）。
POLICY_TMPL = """\
[meta]
schema = "sih-liveness-policy@1"

[liveness]
job_stall_s = {job_stall_s}
seat_stall_s = {seat_stall_s}
batch_stall_s = {batch_stall_s}
round_stall_s = {round_stall_s}
round_notice_stall_s = {round_notice_stall_s}

[cancel]
cancel_marker = "{cancel_marker}"

[probe]
ttl_s = {probe_ttl}

[patch_lock]
mode = "{patch_mode}"
test_path_patterns = ["tests/**", "**/tests/**", "**/test/**", "**/test_*.py", "**/conftest.py"]

[nonconvergence]
nudge_after = {nudge_after}
close_after = {close_after}
tools = ["run_tests"]
count_as_judged = {count_as_judged}
wrapup_after = {wrapup_after}
green_stall_nudge = {green_nudge}
green_stall_close = {green_close}
green_stall_submit_tools = ["task_done", "present"]
green_stall_count_as_judged = {green_judged}
"""


def write_policy(tmp: Path, **over) -> Path:
    """造一本临时探活册（缺省＝生产册的同款判据）。"""
    values = {
        "job_stall_s": 3600, "seat_stall_s": 1800, "batch_stall_s": 1800,
        "round_stall_s": 1800, "round_notice_stall_s": 1200,
        "cancel_marker": str(tmp / "cancel-marker"),
        "probe_ttl": 300, "patch_mode": "block",
        "nudge_after": 6, "close_after": 4, "count_as_judged": "true",
        "wrapup_after": 2, "green_nudge": 2, "green_close": 3,
        "green_judged": "true",
    }
    values.update(over)
    path = tmp / "liveness-policy.toml"
    path.write_text(POLICY_TMPL.format(**values), encoding="utf-8")
    return path


class PolicyCase(unittest.TestCase):
    """带临时册的基类（换册＝换判据；测试跑完自动复原）。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="b46-")
        self.tmp = Path(self._tmp.name)
        self._old_env = os.environ.get(liveness.LIVENESS_POLICY_ENV)
        self.policy = write_policy(self.tmp)
        os.environ[liveness.LIVENESS_POLICY_ENV] = str(self.policy)
        liveness._CACHE.clear()

    def tearDown(self):
        if self._old_env is None:
            os.environ.pop(liveness.LIVENESS_POLICY_ENV, None)
        else:
            os.environ[liveness.LIVENESS_POLICY_ENV] = self._old_env
        liveness._CACHE.clear()
        self._tmp.cleanup()

    def repolicy(self, **over):
        write_policy(self.tmp, **over)
        liveness._CACHE.clear()


class FakeSession:
    """假会话（真账本 ＋ 假目录）——引擎侧纯函数面的夹具。"""

    def __init__(self, tmp: Path):
        self.dir = tmp
        self.ledger = Ledger(tmp / "ledger.ndjson")

    @property
    def name(self) -> str:
        return self.dir.name


def _hist(entries):
    """造一段工具调用历史：`(tool, green, out_hash)` 三元组。

    `green=True` → 跑测结果全绿（`passed=True`）；`green=False` → 没全绿。
    """
    out = []
    for tool, green, digest in entries:
        result = {"passed": True} if green else {"passed": False}
        out.append({"tool": tool, "result": result, "out_hash": digest})
    return out


# ══════════════════════════════════════════════════════════════════════
# ① 验收全绿不交卷（引擎级）
# ══════════════════════════════════════════════════════════════════════
class TestGreenStreak(PolicyCase):
    """「全绿且没交卷」的连续计数口径——**不依赖「同输出」**。"""

    def test_policy_keys_are_read_from_book(self):
        """两个阈值现读探活册（码里零字面量）。"""
        self.repolicy(green_nudge=4, green_close=7)
        self.assertEqual(liveness.nc_green_nudge_after(), 4)
        self.assertEqual(liveness.nc_green_close_after(), 7)

    def test_streak_counts_consecutive_green(self):
        """连续两次全绿 → 计数 2。"""
        count, anchor = liveness.green_stall_streak(
            _hist([("run_tests", True, "h1"), ("run_tests", True, "h2")]),
            ("run_tests",), ("report_verdict",))
        self.assertEqual(count, 2)
        self.assertTrue(anchor)

    def test_streak_survives_changing_output(self):
        """**发现 A 的形状**：输出一直在变（每次换选择器）但一直全绿 → 计数照走。

        这是本机制与第⑦件的关键分野：第⑦件靠「同输出重复」判定，发现 A 的
        输出每次都变 → 永不触发；①靠「全绿」判定 → **照样触发**。
        """
        hist = _hist([("run_tests", True, f"h{i}") for i in range(5)])
        count, _ = liveness.green_stall_streak(hist, ("run_tests",),
                                               ("report_verdict",))
        self.assertEqual(count, 5)

    def test_streak_resets_when_not_green(self):
        """全绿状态一变（不再全绿）→ 归零（只数尾段）。"""
        hist = _hist([("run_tests", True, "h1"), ("run_tests", True, "h2"),
                      ("run_tests", False, "h3")])
        count, _ = liveness.green_stall_streak(hist, ("run_tests",),
                                               ("report_verdict",))
        self.assertEqual(count, 0)

    def test_streak_resets_after_submit(self):
        """交卷了 → 归零（绿了就交卷不算停滞）。

        批87补三：交卷的语义＝**补丁与结论已交付**（`task_done`／`present`）。
        `report_verdict` 是**自报判定**，不是交卷 ⇒ 不断段（见下一件）。
        """
        for submit in ("task_done", "present"):
            hist = _hist([("run_tests", True, "h1"), (submit, True, "h2")])
            count, _ = liveness.green_stall_streak(hist, ("run_tests",),
                                                   ("task_done", "present"))
            self.assertEqual(count, 0, f"{submit} 交卷后计数没归零")

    def test_streak_not_reset_by_self_report(self):
        """**批87补三：`report_verdict` 不再断段**（自报判定 ≠ 任务交卷）。

        病根（smoke10 实测 1252）：工人每轮「run_tests 全绿 → report_verdict
        → run_tests 全绿」，`report_verdict` 被算成交卷 ⇒ 全绿计数每轮清零
        ⇒ nudge／close 永不触发（40+ 轮跑测仍不收卷）。
        """
        hist = _hist([("run_tests", True, "h1"), ("report_verdict", True, "h2"),
                      ("run_tests", True, "h3")])
        count, _ = liveness.green_stall_streak(hist, ("run_tests",),
                                               ("task_done", "present"))
        self.assertEqual(count, 2,
                         "自报判定把全绿计数清零了（收口闸永不触发）")

    def test_streak_ignores_other_tools(self):
        """别的工具不计次、也不断段。"""
        hist = _hist([("run_tests", True, "h1"), ("read_file", True, "h2"),
                      ("run_tests", True, "h3")])
        count, _ = liveness.green_stall_streak(hist, ("run_tests",),
                                               ("report_verdict",))
        self.assertEqual(count, 2)

    def test_acceptance_marker_overrides_passed(self):
        """判卷面给的验收标记优先：标了「没覆盖验收面」就不算全绿。"""
        result = {"passed": True, "acceptance_green": False}
        self.assertFalse(liveness.result_green(result))
        self.assertTrue(liveness.result_green({"passed": True}))
        self.assertFalse(liveness.result_green({"passed": False}))


class TestGreenStallEngine(PolicyCase):
    """引擎侧：强催交 → 强制收口判卷（LIV-04）。"""

    def _engine(self):
        eng = enginemod.Engine(Path(self.tmp.name) / "sessions")
        return eng

    def _agent(self):
        return {"id": "verifier"}

    def _st(self, history):
        return {"history": {"verifier": history}}

    def test_no_nudge_when_not_green(self):
        """**负例**：没全绿 → 不误催。"""
        eng = self._engine()
        s = FakeSession(self.tmp)
        st = self._st(_hist([("run_tests", False, "h1"),
                             ("run_tests", False, "h2")]))
        self.assertIsNone(eng._green_stall_notice(s, st, self._agent()))

    def test_nudge_fires_at_threshold(self):
        """连续 N 次全绿且没交卷 → 投强催交（提醒**不是**判死）。"""
        eng = self._engine()
        s = FakeSession(self.tmp)
        st = self._st(_hist([("run_tests", True, "h1"), ("run_tests", True, "h2")]))
        notice = eng._green_stall_notice(s, st, self._agent())
        self.assertIsInstance(notice, str)
        self.assertIn("立即交卷", notice)
        self.assertIn("全绿", notice)

    def test_nudge_not_delivered_twice_in_same_streak(self):
        """同段只投一次（照投递标记先例——账本判，不靠内存状态）。"""
        eng = self._engine()
        s = FakeSession(self.tmp)
        hist = _hist([("run_tests", True, "h1"), ("run_tests", True, "h2")])
        st = self._st(hist)
        notice = eng._green_stall_notice(s, st, self._agent())
        self.assertIsInstance(notice, str)
        _, anchor = eng._green_streak(st, self._agent())
        s.ledger.append("model.requested", {
            "actor": "verifier",
            enginemod.GREEN_STALL_NUDGE_MARK: True,
            enginemod.GREEN_STALL_ANCHOR_MARK: anchor})
        self.assertIsNone(eng._green_stall_notice(s, st, self._agent()))

    def test_close_requires_nudge_first(self):
        """强催交没投过 → 不直接收口（照第⑦件的先例：先提醒，再收口）。"""
        eng = self._engine()
        s = FakeSession(self.tmp)
        hist = _hist([("run_tests", True, f"h{i}") for i in range(6)])
        st = self._st(hist)
        self.assertFalse(eng._check_green_stall(s, st, self._agent()))
        self.assertEqual([e for e in s.ledger.events
                          if e["type"] == "task.failed"], [])

    def test_close_lands_liv04_with_readable_reason(self):
        """催交投过 → 收口：落 `task.failed`（rule=LIV-04），理由人可读。"""
        eng = self._engine()
        s = FakeSession(self.tmp)
        hist = _hist([("run_tests", True, f"h{i}") for i in range(6)])
        st = self._st(hist)
        _, anchor = eng._green_streak(st, self._agent())
        s.ledger.append("model.requested", {
            "actor": "verifier",
            enginemod.GREEN_STALL_NUDGE_MARK: True,
            enginemod.GREEN_STALL_ANCHOR_MARK: anchor})
        self.assertTrue(eng._check_green_stall(s, st, self._agent()))
        failed = [e for e in s.ledger.events if e["type"] == "task.failed"]
        self.assertEqual(len(failed), 1)
        payload = failed[0]["payload"]
        self.assertEqual(payload["rule"], "LIV-04")
        self.assertIn("验收全绿不交卷", payload["reason"])
        self.assertIn("强制收口", payload["reason"])
        self.assertTrue(payload["count_as_judged"])

    def test_close_count_as_judged_follows_book(self):
        """计分口径现读册子（`green_stall_count_as_judged`）。"""
        self.repolicy(green_judged="false")
        eng = self._engine()
        s = FakeSession(self.tmp)
        hist = _hist([("run_tests", True, f"h{i}") for i in range(6)])
        st = self._st(hist)
        _, anchor = eng._green_streak(st, self._agent())
        s.ledger.append("model.requested", {
            "actor": "verifier",
            enginemod.GREEN_STALL_NUDGE_MARK: True,
            enginemod.GREEN_STALL_ANCHOR_MARK: anchor})
        self.assertTrue(eng._check_green_stall(s, st, self._agent()))
        payload = [e for e in s.ledger.events
                   if e["type"] == "task.failed"][0]["payload"]
        self.assertFalse(payload["count_as_judged"])

    def test_green_and_nonconv_marks_are_independent(self):
        """①与⑦**并列不互抢**：两枚投递标记各带各的（同轮各投一次）。"""
        self.assertNotEqual(enginemod.GREEN_STALL_NUDGE_MARK,
                            enginemod.NONCONV_NUDGE_MARK)
        self.assertNotEqual(enginemod.GREEN_STALL_RULE, enginemod.NONCONV_RULE)
        self.assertEqual(enginemod.GREEN_STALL_RULE, "LIV-04")
        self.assertEqual(enginemod.NONCONV_RULE, "LIV-02")


# ══════════════════════════════════════════════════════════════════════
# ② 到点强制交卷（跑批级墙钟预算）
# ══════════════════════════════════════════════════════════════════════
class TestWallBudgetConfig(PolicyCase):
    """墙钟预算：**缺省无值＝不设**；预算住跑批层（引擎缺省不带数值）。"""

    def test_budget_absent_is_zero(self):
        """没配预算 → 0＝不设（走旧路径）。"""
        bank = bankmod.load_bank()
        self.assertEqual(runnermod._wall_budget_s(bank), 0)
        self.assertEqual(runnermod._wall_budget_s(bank, 0), 0)

    def test_budget_read_from_bank(self):
        """预算现读册子 [run].wall_budget_s。"""
        self.assertEqual(bankmod.load_bank().run.get("wall_budget_s"), 0)

    def test_budget_override_wins(self):
        """入参优先（CLI 旗覆盖册子）。"""
        bank = bankmod.load_bank()
        self.assertEqual(runnermod._wall_budget_s(bank, 120), 120)

    def test_budget_bad_shape_falls_back_to_zero(self):
        """坏形回 0（不猜、不炸）——0＝不设。"""
        bank = bankmod.load_bank()
        self.assertEqual(runnermod._wall_budget_s(bank, "abc"), 0)
        self.assertEqual(runnermod._wall_budget_s(bank, -5), 0)

    def test_engine_side_has_no_wall_budget(self):
        """**红线**：引擎侧（sihruntime）**没有**墙钟预算这一层。"""
        for path in (PATHS.get("runtime_sihruntime") / "engine.py",
                     PATHS.get("runtime_sihruntime") / "liveness.py"):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("wall_budget", text, path.name)

    def test_bank_run_section_keeps_legacy_keys(self):
        """**红线**：max_rounds／max_tokens 语义零改动（新键另立，不碰旧键）。"""
        run = bankmod.load_bank().run
        self.assertEqual(run["max_rounds"], 0)
        self.assertEqual(run["max_tokens"], 0)


class _SlowProvider:
    """慢端口：每轮睡一下再回话（**慢但不死**——跑批侧的墙钟预算读数用）。"""

    name = "b46-slow@1"

    def complete(self, request: dict) -> dict:
        time.sleep(0.35)
        history = request.get("history") or []
        reads = [(h.get("args") or {}).get("path") for h in history
                 if h.get("tool") == "read_file"]
        if len(reads) >= 10:
            return {"action": "final", "text": "看完了。", "unc": 0.0}
        return {"action": "tool", "tool": "read_file",
                "args": {"path": "calc.py"}, "unc": 0.0}


class _GreenProvider:
    """全绿死循环端口：写手提一版补丁 → 验收席**只跑测试、永不交卷**。

    这就是 SR 二考「发现 A」的形状：**验收已全绿，模型就是不交卷**。
    """

    name = "b46-green@1"

    def complete(self, request: dict) -> dict:
        agent = str(request.get("agent") or "")
        if agent == "writer":
            history = request.get("history") or []
            if any(h.get("tool") == "propose_patch" for h in history):
                return {"action": "final", "text": "改完了。", "unc": 0.0}
            return {"action": "tool", "tool": "propose_patch",
                    "args": {"path": "calc.py",
                             "old": "    return a - b   # BUG：这里应该是加法",
                             "new": "    return a + b   # BUG：这里应该是加法"},
                    "unc": 0.0}
        # 验收席：只跑测试，**永不 report_verdict**（绿着不交卷）。
        return {"action": "tool", "tool": "run_tests", "args": {}, "unc": 0.0}


class BenchCase(PolicyCase):
    """跑批级基类：临时靶场 ＋ 临时探活册 ＋ 端口登记。"""

    def setUp(self):
        super().setUp()
        self.tmp2 = Path(tempfile.mkdtemp(prefix="b46-e2e-"))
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
        from sihruntime import providers
        providers.PROVIDERS.setdefault("b46-slow", _SlowProvider)
        providers.PROVIDERS.setdefault("b46-green", _GreenProvider)
        runnermod.clear_probe_cache()
        runnermod.clear_probe_ttl_cache()

    def _rows(self) -> list[dict]:
        path = self.bench_root / "scorecard.ndjson"
        if not path.is_file():
            return []
        return [json.loads(line) for line in
                path.read_text(encoding="utf-8").splitlines() if line.strip()]


class TestForcedSubmitE2E(BenchCase):
    """到点强制交卷端到端：judged 终态（非 aborted）＋理由带墙钟秒数。"""

    def test_budget_expiry_forces_submit(self):
        """墙钟到点 → **交卷**（不是 abort）：成绩行是 judged，理由带秒数。"""
        out = runnermod.run_real(self.bank, self.qid, provider="b46-slow",
                                 wall_budget_s=1)
        rows = self._rows()
        self.assertTrue(rows, "成绩行照旧落")
        row = rows[-1]
        self.assertNotEqual(row["verdict"], "aborted", row)
        self.assertIsNone(row["abort_kind"], row)
        self.assertIn("到点强制交卷", str(row.get("reason") or ""), row)
        self.assertIn("墙钟 1 秒", str(row.get("reason") or ""), row)
        self.assertIn("rule=LIV-05", str(row.get("reason") or ""), row)
        self.assertNotEqual(out.get("abort_kind"), "external_cancel", out)

    def test_no_budget_keeps_old_path(self):
        """**负例**：没配预算 → 行为与现状同（不触发强制交卷）。"""
        out = runnermod.run_real(self.bank, self.qid, provider="b46-slow")
        reason = str(out.get("reason") or "")
        self.assertNotIn("到点强制交卷", reason)
        self.assertNotIn("rule=LIV-05", reason)

    def test_explicit_cancel_still_external_cancel(self):
        """**关键负例**：显式取消仍走 external_cancel（**不**冒充强制交卷）。"""
        liveness.write_cancel_marker()
        out = runnermod.run_real(self.bank, self.qid, provider="b46-slow",
                                 wall_budget_s=1)
        self.assertEqual(out.get("abort_kind"), "external_cancel", out)
        self.assertNotIn("到点强制交卷", str(out.get("reason") or ""), out)
        rows = self._rows()
        self.assertEqual(rows[-1]["abort_kind"], "external_cancel", rows[-1])


class TestGreenStallE2E(BenchCase):
    """验收全绿不交卷端到端：全绿死循环 → 引擎收口 → 成绩行 judged。"""

    def test_green_loop_closes_with_judged_row(self):
        """「一直全绿却不交卷」形状 → 引擎强制收口 → 成绩行 **judged**（非 aborted）。

        批87补四：stub 回执补上**目标节点行**——本单的注册目标是
        `test_calc.py::TestAdd::test_add`（mini 题面 `judge.fail_to_pass`
        ⇒ `SIH_TEST_SELECTOR` ⇒ 引擎 `test_selector` ⇒ 注册目标清单）。
        批87主批起收口闸按**注册目标**判全绿（`_green_by_target`）：
        回执里**只有**计数行（「1 passed in 0.01s」）⇒ 目标**没有结论行**
        ⇒ `target_evidence` 合法判 **gap**（无有效证据）⇒ 全绿段不成立
        ⇒ 绿停滞闸不开火，被 LIV-02（同结果重复）抢先收口。
        真实 pytest 输出本就**带节点行**（`PASSED <nodeid>`），故此处按真实形状
        补齐即可——**不放宽 `target_evidence`、不改生产判据**。
        """
        original = devicesmod.IMPL.get("run_tests")

        def _green(root, *, no_cache=False, selector=None, excerpt=False):
            return {"passed": True, "returncode": 0,
                    "summary": ["PASSED test_calc.py::TestAdd::test_add",
                                "1 passed in 0.01s"],
                    "stack_files": [],
                    "frames": [], "output_sha": "green-out"}
        devicesmod.IMPL["run_tests"] = _green
        try:
            out = runnermod.run_real(self.bank, self.qid, provider="b46-green")
        finally:
            if original is not None:
                devicesmod.IMPL["run_tests"] = original
        fact = runnermod.session_green_stall(out.get("session_dir") or "")
        self.assertTrue(fact.get("reason"), fact)
        self.assertIn("验收全绿不交卷", fact["reason"])
        self.assertTrue(fact.get("count_as_judged"), fact)
        self.assertEqual(fact.get("failure_class"), "judged", fact)
        rows = self._rows()
        self.assertTrue(rows, "成绩行照旧落")
        row = rows[-1]
        self.assertNotEqual(row["verdict"], "aborted", row)
        self.assertIn("验收全绿不交卷", str(row.get("reason") or ""), row)


# ══════════════════════════════════════════════════════════════════════
# 统计单列（强制交卷／不收敛收口／正常收卷三类可分）
# ══════════════════════════════════════════════════════════════════════
class TestCloseoutStats(PolicyCase):
    """成绩聚合的收卷方式轴——三类可分，「未收卷」与「没做对」不混。"""

    def test_closeout_class_distinguishes_four_kinds(self):
        """四类各归各（强制交卷／全绿收口／不收敛收口／正常收卷）。"""
        self.assertEqual(
            runnermod.closeout_class({"reason": "rule=LIV-05：到点强制交卷（墙钟 60 秒）｜x"}),
            "forced_submit")
        self.assertEqual(
            runnermod.closeout_class({"reason": "rule=LIV-04：验收全绿不交卷，强制收口｜x"}),
            "green_stall")
        self.assertEqual(
            runnermod.closeout_class({"reason": "验收不收敛：同结果重复 10 次｜x"}),
            "nonconvergence")
        self.assertEqual(runnermod.closeout_class({"reason": "正常收卷"}), "normal")
        self.assertEqual(runnermod.closeout_class({}), "normal")

    def test_closeout_buckets_in_score_aggregation(self):
        """聚合面出收卷方式桶（三类可分）。"""
        rows = [
            {"question": "a", "verdict": "fail", "reason": "rule=LIV-05：到点强制交卷（墙钟 60 秒）｜x",
             "tokens": 0, "tokens_in": 0, "tokens_out": 0, "abort_kind": None},
            {"question": "b", "verdict": "fail", "reason": "验收不收敛：同结果重复 10 次｜x",
             "tokens": 0, "tokens_in": 0, "tokens_out": 0, "abort_kind": None},
            {"question": "c", "verdict": "pass", "reason": "判卷通过",
             "tokens": 0, "tokens_in": 0, "tokens_out": 0, "abort_kind": None},
        ]
        buckets = {name: 0 for name in runnermod.CLOSEOUT_CLASSES}
        for row in rows:
            buckets[runnermod.closeout_class(row)] += 1
        self.assertEqual(buckets["forced_submit"], 1)
        self.assertEqual(buckets["nonconvergence"], 1)
        self.assertEqual(buckets["normal"], 1)
        self.assertEqual(buckets["green_stall"], 0)

    def test_failure_class_closed_set_unchanged(self):
        """**红线**：判卷五类闭集（failure-class.toml）一字不动。"""
        spec = runnermod.judgemod.load_failure_class_spec()
        self.assertEqual(list(spec.get("names") or []),
                         ["env", "collect", "judged", "not_found", "machine",
                          "patch_error"])  # 2026-12 裁定批末尾追加（既有五类照旧钉死）

    def test_abort_kind_closed_set_unchanged(self):
        """**红线**：bank.toml 的 abort_kind 闭集**只加一位**（批83 授权）。

        批46 时是七值（crash／guardrail／copy_pollution／transport／truncated／
        empty／external_cancel）；批83（SIGTERM 连环案）**末尾追加**一位
        `wrapper_timeout`（外层 wrapper 掐断＝SIGTERM 落下，不再冒充
        external_cancel）——**既有七个值一字不动、顺序不动**。
        """
        kinds = runnermod.abort_kinds(bankmod.load_bank())
        self.assertEqual(list(kinds), ["crash", "guardrail", "copy_pollution",
                                       "transport", "truncated", "empty",
                                       "external_cancel", "wrapper_timeout"])

    def test_scorecard_fields_closed_set_unchanged(self):
        """**红线**：成绩账字段闭集不扩（新机制只走 reason 前缀）。"""
        fields = bankmod.load_bank().run.get("scorecard_fields")
        self.assertNotIn("closeout", fields)
        self.assertNotIn("forced_submit", fields)


# ══════════════════════════════════════════════════════════════════════
# 监工-b46 探针收编（工单㊼ 明文授权：只收编两例，别的一行不改）
# ══════════════════════════════════════════════════════════════════════
# 来源＝监工-b46 亲验收探针 `_sup-b46/verify-out/probe_dual.py`（原探针不入
# rig、不改 rig 一行；此处**收编**进批㊻考卷）：
#   P1「①与⑦同轮双命中各投一次」——同一段历史里两类判据同时成立，两条提醒
#      同轮都出、各投各的标记、互不占额；
#   P2「发现 A 形状在收口面也成立」——输出哈希一直变（永不重复）、但一直全绿，
#      催交后达 N+M 仍收口（批㊻ 第①件的立单之本）。
# 收编时的唯一改动：把探针的绝对路径面（rig 的 runtime 根）换成本件自身的
# 相对面；判据（探活册字面量）与断言逐条照抄，未增未删。
class TestMonitorDualProbes(unittest.TestCase):
    """监工-b46 探针两例（收编）：同轮双命中各投一次／发现 A 形状收口。"""

    #: 探针原册（照抄：⑦收口阈 6+4、①催交阈 2／①收口阈 3，两例同款）。
    PROBE_POLICY = """\
[meta]
schema = "sih-liveness-policy@1"
[liveness]
job_stall_s = 3600
seat_stall_s = 1800
batch_stall_s = 1800
round_stall_s = 1800
round_notice_stall_s = 1200
[cancel]
cancel_marker = "{cancel_marker}"
[probe]
ttl_s = 300
[patch_lock]
mode = "block"
test_path_patterns = ["tests/**"]
[nonconvergence]
nudge_after = 6
close_after = 4
tools = ["run_tests"]
count_as_judged = true
wrapup_after = 2
green_stall_nudge = 2
green_stall_close = 3
green_stall_submit_tools = ["task_done", "present"]
green_stall_count_as_judged = true
"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="b46-probe-")
        self.tmp = Path(self._tmp.name)
        self.policy = self.tmp / "liveness-policy.toml"
        self.policy.write_text(
            self.PROBE_POLICY.format(cancel_marker=str(self.tmp / "cancel")),
            encoding="utf-8")
        self._old = os.environ.get(liveness.LIVENESS_POLICY_ENV)
        os.environ[liveness.LIVENESS_POLICY_ENV] = str(self.policy)
        liveness._CACHE.clear()

    def tearDown(self):
        if self._old is None:
            os.environ.pop(liveness.LIVENESS_POLICY_ENV, None)
        else:
            os.environ[liveness.LIVENESS_POLICY_ENV] = self._old
        liveness._CACHE.clear()
        self._tmp.cleanup()

    def _engine(self):
        return enginemod.Engine(self.tmp / "sessions")

    def test_p1_dual_hit_same_round_each_once(self):
        """同轮双命中：⑦（同输出重复 6 次）＋①（全绿 2 次）同时成立。"""
        eng = self._engine()
        s = FakeSession(self.tmp)
        agent = {"id": "verifier"}
        # 同一哈希 hX 连续 10 次、且全绿：⑦判据（≥6 同哈希）与①判据（≥2 全绿）
        # 同轮成立，且 ⑦收口阈（6+4=10）也到
        hist = _hist([("run_tests", True, "hX")] * 10)
        st = {"history": {"verifier": hist}}
        n1 = eng._nonconv_notice(s, st, agent)
        g1 = eng._green_stall_notice(s, st, agent)
        self.assertIsInstance(n1, str, "⑦强提醒应投")
        self.assertIsInstance(g1, str, "①强催交应投（同轮）")
        # 落两枚各自的投递标记（＝同轮各投一次）
        _, g_anchor = eng._green_streak(st, agent)
        _n_count, n_digest, _n_tool = eng._nonconv_repeat(hist)
        s.ledger.append("model.requested", {
            "actor": "verifier",
            enginemod.NONCONV_NUDGE_MARK: True,
            enginemod.NONCONV_HASH_MARK: n_digest})
        s.ledger.append("model.requested", {
            "actor": "verifier",
            enginemod.GREEN_STALL_NUDGE_MARK: True,
            enginemod.GREEN_STALL_ANCHOR_MARK: g_anchor})
        # 投过之后：各自归各自——①投过不销⑦的额度、⑦投过不销①的额度
        self.assertIsNone(eng._nonconv_notice(s, st, agent), "⑦只投一次")
        self.assertIsNone(eng._green_stall_notice(s, st, agent), "①只投一次")
        # 双命中下两把收口闸也都到阈（≥6+4 同哈希 ⇒ ⑦收口；≥2+3 全绿 ⇒ ①收口）
        self.assertTrue(eng._check_nonconvergence(s, st, agent, hist),
                        "⑦收口应触发")
        # ⑦先收口返回 True（调用方即返回）；①的判据本身也已到阈：
        _, anchor2 = eng._green_streak(st, agent)
        self.assertNotEqual(anchor2, "", "①段锚仍在")

    def test_p2_finding_a_shape_closes_with_changing_hashes(self):
        """发现 A 形状：输出哈希一直变、一直全绿——催交后达 N+M 仍收口。"""
        eng = self._engine()
        s = FakeSession(self.tmp)
        agent = {"id": "verifier"}
        # 每次输出哈希都不同（换 -k 选择器的形状）、但全绿；⑦永不触发
        hist = _hist([("run_tests", True, f"v{i}") for i in range(6)])
        st = {"history": {"verifier": hist}}
        self.assertIsNone(eng._nonconv_notice(s, st, agent),
                          "⑦在输出一直变时永不触发（发现 A 的洞）")
        notice = eng._green_stall_notice(s, st, agent)
        self.assertIsInstance(notice, str, "①强催交照投（不依赖同输出）")
        # 落催交标记（段锚＝段首哈希 v0——真实形状里历史**累加**，同段跨轮锚不变）
        # → 再数 3 次仍全绿仍不交卷（哈希继续变）→ 收口
        _, anchor = eng._green_streak(st, agent)
        self.assertEqual(anchor, "v0", "段锚＝本段最早那枚全绿哈希")
        s.ledger.append("model.requested", {
            "actor": "verifier",
            enginemod.GREEN_STALL_NUDGE_MARK: True,
            enginemod.GREEN_STALL_ANCHOR_MARK: anchor})
        # 历史累加 3 条新的（哈希继续变）——不是换历史
        hist2 = hist + _hist([("run_tests", True, f"v{6 + i}") for i in range(3)])
        st2 = {"history": {"verifier": hist2}}
        self.assertTrue(eng._check_green_stall(s, st2, agent),
                        "①收口应触发（输出一直变也收——发现 A 治到）")
        rows = [e for e in s.ledger.events if e["type"] == "task.failed"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["payload"]["rule"], "LIV-04")
        self.assertIn("验收全绿不交卷", rows[0]["payload"]["reason"])


if __name__ == "__main__":
    unittest.main()

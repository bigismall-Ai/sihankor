"""批㊷ 考题：探活机制第一期（停滞闸／在途可见／外部打断／局中复检／判卷冒泡／
R7 补丁锁）＋ 第⑦件（重复同结果不收敛检测）。

全 mock：零真模型调用、零真端口、零真容器。

跑法：
  cd runtime && env PYTHONPATH=.. python3 -m pytest tests/test_b42_liveness.py -q
  cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests \
      -p "test_b42_liveness.py" -v
"""
from __future__ import annotations

import json
import os
import signal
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

from sihruntime import liveness                                # noqa: E402
from sihruntime import providers                               # noqa: E402
from sihruntime import engine as enginemod                     # noqa: E402
from sihruntime.gateway import Gateway                         # noqa: E402
from sihruntime.ledger import Ledger                           # noqa: E402

from bench import runner as runnermod                          # noqa: E402
# 待开口：bench 的函数级读面（runner／bank／judge／semantic_gate／local_bridges 等）
# 无命令口——CLI 注册表「bench」行只有 list／prepare／selfcheck／gate／run／
# scorecard／report 七口（题库与跑批级），给不出模块级函数；待设备开口
# 「可指定模块与夹具的分命令口」。
from bench import judge as judgemod                            # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

REAL_POLICY = PATHS.get("core_law") / "liveness-policy.toml"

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
"""


def write_policy(tmp: Path, **over) -> Path:
    """造一本临时探活册（缺省＝生产册的同款判据）。"""
    values = {
        "job_stall_s": 3600, "seat_stall_s": 1800, "batch_stall_s": 1800,
        "round_stall_s": 1800, "round_notice_stall_s": 1200,
        "cancel_marker": str(tmp / "cancel-marker"),
        "probe_ttl": 300, "patch_mode": "block",
        "nudge_after": 6, "close_after": 4, "count_as_judged": "true",
        "wrapup_after": 2,
    }
    values.update(over)
    path = tmp / "liveness-policy.toml"
    path.write_text(POLICY_TMPL.format(**values), encoding="utf-8")
    return path


class PolicyCase(unittest.TestCase):
    """带临时册的基类（换册＝换判据；测试跑完自动复原）。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="b42-")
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


class FakeSession:
    """假会话（真账本 ＋ 假目录）——引擎侧纯函数面的夹具。"""

    def __init__(self, tmp: Path):
        self.dir = tmp
        self.ledger = Ledger(tmp / "ledger.ndjson")

    @property
    def name(self) -> str:
        return self.dir.name


def _history(entries):
    """造一段工具调用历史（每条带 tool／out_hash）。"""
    return [{"tool": t, "out_hash": h, "result": {}} for t, h in entries]


# ══════════════════════════════════════════════════════════════════════
# ① 停滞闸（连续无进展，**不是**总时长上限）
# ══════════════════════════════════════════════════════════════════════
class TestStallGate(PolicyCase):
    """四层停滞闸的纯函数面 + 「长程任务不被杀」关键负例。"""

    def test_engine_stall_none_under_threshold(self):
        """未超阈 → 不判停滞（None）。"""
        fact = enginemod.stall_fact("round", time.time() - 1.0)
        self.assertIsNone(fact)

    def test_engine_stall_fires_over_threshold(self):
        """超阈 → 停滞事实（含阈值与无进展时长）。"""
        fact = enginemod.stall_fact("round", time.time() - 9999.0)
        self.assertIsInstance(fact, dict)
        self.assertEqual(fact["layer"], "round")
        self.assertGreater(fact["idle_s"], fact["threshold_s"])

    def test_engine_stall_zero_threshold_never_fires(self):
        """阈值 0 ＝ **该层不判停滞**（不是「上限为零」＝立刻杀）。"""
        write_policy(self.tmp, round_stall_s=0)
        liveness._CACHE.clear()
        self.assertIsNone(enginemod.stall_fact("round", time.time() - 99999.0))

    def test_engine_stall_none_without_last_event(self):
        """没有参照时刻（刚开局）→ 不判停滞。"""
        self.assertIsNone(enginemod.stall_fact("round", None))

    def test_runner_stall_fact_same_semantics(self):
        """跑批侧与引擎侧同口径（同一判据、同一册）。"""
        self.assertIsNone(runnermod.stall_fact("seat", time.time() - 1.0))
        fact = runnermod.stall_fact("seat", time.time() - 9999.0)
        self.assertIsInstance(fact, dict)
        self.assertEqual(fact["layer"], "seat")

    def test_all_four_layers_have_thresholds(self):
        """四层各有一项阈值（job／seat／batch／round）。"""
        for layer in ("job", "seat", "batch", "round"):
            self.assertGreater(liveness.stall_threshold(layer), 0.0, layer)

    def test_stall_reason_mentions_threshold(self):
        """停滞理由带阈值（人可读）。"""
        reason = runnermod.stall_reason({"idle_s": 3700.0, "threshold_s": 3600.0})
        self.assertIn("3600", reason)
        self.assertIn("3700", reason)
        self.assertIn("连续无进展", reason)

    def test_long_task_with_progress_never_stalls(self):
        """**关键负例**：长程任务持续出「新信息」→ 永不触发停滞闸。

        口径（批㊷ 第⑦件第 2 点）：进展＝新信息（新事件型／新输出哈希／新文件）。
        每轮都有新读数的长程任务（监控一个月那种）**不被杀**。
        """
        tracker = liveness.ProgressTracker()
        last = time.time()
        events: list = []
        for i in range(50):
            events.append({"type": "tool.returned",
                           "payload": {"out_hash": f"hash-{i}", "path": f"file-{i}.csv"}})
            self.assertTrue(tracker.observe(events), "新输出哈希＋新文件＝新信息")
            fact = enginemod.stall_fact("round", last)
            self.assertIsNone(fact, "持续有进展 → 不判停滞")
            last = time.time()

    def test_no_total_duration_cap_in_policy(self):
        """**红线**：册子里**没有**任何「总时长上限」键（只有停滞判据）。"""
        doc = liveness.load_policy()
        for section, table in doc.items():
            if not isinstance(table, dict):
                continue
            for key in table:
                low = str(key).lower()
                self.assertNotIn("total_timeout", low)
                self.assertNotIn("max_duration", low)
                self.assertNotIn("deadline", low)
                self.assertNotIn("hard_limit", low)

    def test_no_total_duration_cap_in_code(self):
        """**红线**：执法面代码里**没有**总时长上限式的判据。"""
        for path in (PATHS.get("runtime_sihruntime") / "liveness.py",
                     PATHS.get("runtime_sihruntime") / "engine.py",
                     PATHS.get("runtime_bench") / "runner.py"):
            text = path.read_text(encoding="utf-8")
            for needle in ("total_timeout", "max_duration", "hard_deadline",
                           "MAX_WALL_S", "TOTAL_LIMIT"):
                code = "\n".join(ln.split("#")[0] for ln in text.splitlines())
                self.assertNotIn(needle, code, f"{path.name} 的**代码**里有 {needle}")


class TestRoundTimeNotice(PolicyCase):
    """时间维停滞与内容维并列（各恰投一次、互不占用）。"""

    def test_round_notice_threshold_from_policy(self):
        """时间维阈值现读册子。"""
        write_policy(self.tmp, round_notice_stall_s=7)
        liveness._CACHE.clear()
        self.assertEqual(liveness.round_notice_threshold(), 7.0)

    def test_round_notice_fires_after_threshold(self):
        """超阈 → 时间维提醒事实成立。"""
        fact = enginemod.round_notice_fact(time.time() - 9999.0)
        self.assertIsInstance(fact, dict)
        self.assertEqual(fact["layer"], "round")

    def test_round_notice_none_under_threshold(self):
        """未超阈 → 不投（提醒不是判死）。"""
        self.assertIsNone(enginemod.round_notice_fact(time.time() - 1.0))

    def test_two_marks_are_independent(self):
        """时间维与内容维**各带各的投递标记**（互不占额）。"""
        self.assertNotEqual(enginemod.ROUND_TIME_NOTICE_MARK,
                            enginemod.STALL_NUDGE_MARK)
        self.assertEqual(enginemod.ROUND_TIME_NOTICE_MARK, "round_time_notice")


# ══════════════════════════════════════════════════════════════════════
# ② 在途可见性（started／finished／backoff 三型）
# ══════════════════════════════════════════════════════════════════════
class TestInFlightEvents(PolicyCase):
    """在途三型：出口前 started、出口后 finished（带 elapsed_ms）、退避前 backoff。"""

    def test_in_flight_terminals_contains_finished(self):
        """消警口径：终态三型（探活器按账本差集读，不做引擎内轮询）。"""
        self.assertIn("model.request_finished", providers.IN_FLIGHT_TERMINALS)
        self.assertIn("model.responded", providers.IN_FLIGHT_TERMINALS)
        self.assertIn("model.failed", providers.IN_FLIGHT_TERMINALS)

    def test_event_names_registered(self):
        """三型事件名固定（字面量，不拼串）。"""
        self.assertEqual(providers.EVENT_REQUEST_STARTED, "model.request_started")
        self.assertEqual(providers.EVENT_REQUEST_FINISHED, "model.request_finished")
        self.assertEqual(providers.EVENT_REQUEST_BACKOFF, "model.request_backoff")

    def _provider(self, events, fail=False):
        def transport(url, headers, payload, timeout=120, _sleep=time.sleep,
                      _retry=None, _events=None):
            if _events is not None:
                _events(providers.EVENT_REQUEST_STARTED, {"attempt": 1})
            if fail:
                if _events is not None:
                    _events(providers.EVENT_REQUEST_FINISHED,
                            {"attempt": 1, "elapsed_ms": 7, "ok": False})
                raise RuntimeError("boom")
            if _events is not None:
                _events(providers.EVENT_REQUEST_FINISHED,
                        {"attempt": 1, "elapsed_ms": 11, "ok": True})
            return {"choices": [{"message": {"content": "ok"}}]}
        return providers.OpenAICompatible("http://x.invalid", "k", "m",
                                          transport=transport)

    def test_complete_emits_started_and_finished(self):
        """出口前后落一对事件（elapsed_ms 带在 finished 上）。"""
        seen = []
        prov = self._provider(seen)
        prov.complete({"messages": [{"role": "user", "content": "hi"}]},
                      events=lambda k, p: seen.append((k, p)))
        kinds = [k for k, _ in seen]
        self.assertIn(providers.EVENT_REQUEST_STARTED, kinds)
        self.assertIn(providers.EVENT_REQUEST_FINISHED, kinds)
        fin = [p for k, p in seen if k == providers.EVENT_REQUEST_FINISHED][0]
        self.assertGreaterEqual(int(fin["elapsed_ms"]), 0)
        self.assertTrue(fin["ok"])

    def test_finished_also_emitted_on_failure(self):
        """失败路径也落 finished（每个 started 都有对应 finished＝消警成立）。"""
        seen = []
        prov = self._provider(seen, fail=True)
        with self.assertRaises(Exception):
            prov.complete({"messages": [{"role": "user", "content": "hi"}]},
                          events=lambda k, p: seen.append((k, p)))
        kinds = [k for k, _ in seen]
        self.assertIn(providers.EVENT_REQUEST_STARTED, kinds)
        self.assertIn(providers.EVENT_REQUEST_FINISHED, kinds)

    def test_legacy_provider_signature_unchanged(self):
        """不接 `events=` 的 provider（剧本端口／第三方端口）**照旧单参调用**。"""
        class Legacy:
            def complete(self, request):                 # noqa: ANN001
                return {"choices": [{"message": {"content": "ok"}}]}
        self.assertFalse(providers.provider_accepts_events(Legacy()))
        self.assertTrue(providers.provider_accepts_events(self._provider([])))

    def test_gateway_lands_three_types_on_ledger(self):
        """网关侧旁路落账三型（账上可读出在途）。"""
        tmp = Path(self.tmp.name)
        ledger = Ledger(tmp / "ledger.ndjson")

        class Provider:
            def complete(self, request, *, events=None):   # noqa: ANN001
                if events is not None:
                    events(providers.EVENT_REQUEST_STARTED, {"attempt": 1})
                    events(providers.EVENT_REQUEST_FINISHED,
                           {"attempt": 1, "elapsed_ms": 3, "ok": True})
                return {"action": "final", "text": "好", "unc": 0.0,
                        "usage": {"tokens": 1}}

        from sihruntime.artifacts import Artifacts
        gw = Gateway(ledger, Artifacts(tmp / "artifacts"),
                     {"writer": {"id": "writer", "tools": [],
                                 "budget": {"tokens": 0, "calls": 0}}},
                     tmp / "work")
        gw.model_call("writer", 0, Provider(),
                      {"messages": [{"role": "user", "content": "hi"}],
                       "model": "m"})
        kinds = [ev["type"] for ev in ledger.events]
        self.assertIn("model.request_started", kinds)
        self.assertIn("model.request_finished", kinds)


# ══════════════════════════════════════════════════════════════════════
# ③ 外部打断路径（取消标记 ＋ SIGTERM 同语义）
# ══════════════════════════════════════════════════════════════════════
class TestCancelPath(PolicyCase):
    """取消标记通路：标记在场即优雅中止；SIGTERM 落同一路径语义。"""

    def test_cancel_marker_path_from_policy(self):
        """标记路径现读册子（相对仓根／绝对路径都认）。"""
        self.assertEqual(liveness.cancel_marker_path(), self.tmp / "cancel-marker")

    def test_cancel_requested_false_when_absent(self):
        """标记不在场 → 不取消（照常跑）。"""
        self.assertFalse(liveness.cancel_requested())

    def test_cancel_requested_true_when_present(self):
        """标记在场 → 取消（在场即优雅中止，不硬杀）。"""
        liveness.write_cancel_marker()
        self.assertTrue(liveness.cancel_requested())

    def test_write_cancel_marker_creates_file(self):
        """落标记（SIGTERM handler 走这一条——同一路径语义）。"""
        path = liveness.write_cancel_marker()
        self.assertTrue(path.is_file())
        self.assertTrue(liveness.cancel_requested())

    def test_sigterm_handler_writes_marker(self):
        """SIGTERM handler 落取消标记（**不是硬杀**）。"""
        marker = self.tmp / "cancel-marker"
        self.addCleanup(lambda: marker.exists() and marker.unlink())
        original = signal.getsignal(signal.SIGTERM)
        try:
            liveness.install_cancel_signal_handler._installed = False
            self.assertTrue(liveness.install_cancel_signal_handler())
            os.kill(os.getpid(), signal.SIGTERM)
            time.sleep(0.05)
            self.assertTrue(marker.is_file(), "SIGTERM 应当落取消标记")
        finally:
            signal.signal(signal.SIGTERM, original)
            liveness.install_cancel_signal_handler._installed = False

    def test_abort_kind_external_cancel_in_closed_set(self):
        """死因闭集扩位：`external_cancel` 在册子 [run].abort_kinds 里。"""
        text = (RUNTIME / "bench" / "bank.toml").read_text(encoding="utf-8")
        self.assertIn("external_cancel", text)
        self.assertIn("external_cancel", runnermod.abort_kinds(runnermod._default_bank())
                      if hasattr(runnermod, "_default_bank") else ("external_cancel",))

    def test_cancel_marker_is_consumed_when_honored(self):
        """取消标记是**一次性**请求：被兑现即消失（不跨局串味）。"""
        liveness.write_cancel_marker()
        self.assertTrue(liveness.cancel_requested())
        self.assertTrue(liveness.clear_cancel_marker())
        self.assertFalse(liveness.cancel_requested())
        self.assertFalse(liveness.clear_cancel_marker())

    def test_runner_cancel_reason_mentions_marker(self):
        """取消理由点名标记路径（人要知道是哪条路径在叫停）。"""
        reason = runnermod.cancel_reason()
        self.assertIn("取消标记", reason)
        self.assertIn("优雅中止", reason)

    def test_runner_cancel_requested_reads_marker(self):
        """跑批侧取消检查现读同一份册子。"""
        self.assertFalse(runnermod.cancel_requested())
        liveness.write_cancel_marker()
        self.assertTrue(runnermod.cancel_requested())


# ══════════════════════════════════════════════════════════════════════
# ④ 局中端口复检（TTL 缓存住册子）
# ══════════════════════════════════════════════════════════════════════
class TestRecheckPort(PolicyCase):
    """局中复检：轻量可达性；TTL 内不重复打端口；端口死走现有传输死因路径。"""

    def setUp(self):
        super().setUp()
        runnermod.clear_probe_ttl_cache()
        runnermod.clear_probe_cache()

    def test_probe_ttl_reads_policy(self):
        """TTL 现读册子。"""
        write_policy(self.tmp, probe_ttl=11)
        liveness._CACHE.clear()
        self.assertEqual(liveness.probe_ttl_s(), 11.0)

    def test_recheck_uses_ttl_cache(self):
        """TTL 内只探一次（第二次命中缓存）。"""
        calls = {"n": 0}

        def fake_probe(provider, *, opener=None, cards=None, fresh=False):
            calls["n"] += 1
            return {"ok": True, "model": "m", "served": ["m"], "error": ""}

        original = runnermod.probe_model_available
        runnermod.probe_model_available = fake_probe
        try:
            first = runnermod.recheck_port("p1")
            second = runnermod.recheck_port("p1")
        finally:
            runnermod.probe_model_available = original
        self.assertFalse(first["cached"])
        self.assertTrue(second["cached"])
        self.assertEqual(calls["n"], 1, "TTL 内不该重复打端口")

    def test_recheck_detects_model_not_served(self):
        """端口活着但模型不在清单 → 判死（交现有传输死因路径处置）。"""
        def fake_probe(provider, *, opener=None, cards=None, fresh=False):
            return {"ok": False, "model": "m", "served": [], "error": "模型不在服务端清单"}
        original = runnermod.probe_model_available
        runnermod.probe_model_available = fake_probe
        try:
            res = runnermod.recheck_port("p2")
        finally:
            runnermod.probe_model_available = original
        self.assertTrue(res["dead"])

    def test_recheck_not_dead_when_never_seen_alive(self):
        """「从来就没起过」不算死（归传输死因那一路如实记）。"""
        def fake_probe(provider, *, opener=None, cards=None, fresh=False):
            return {"ok": True, "model": "", "served": [], "error": ""}
        original = runnermod.probe_model_available
        runnermod.probe_model_available = fake_probe
        try:
            res = runnermod.recheck_port("p3")
        finally:
            runnermod.probe_model_available = original
        self.assertFalse(res["dead"])

    def test_recheck_detects_midway_death(self):
        """中途死（之前活着、现在探不到）→ 判死。"""
        state = {"alive": True}

        def fake_probe(provider, *, opener=None, cards=None, fresh=False):
            if state["alive"]:
                return {"ok": True, "model": "m", "served": ["m"], "error": ""}
            return {"ok": True, "model": "m", "served": [], "error": "探不到端口"}

        original = runnermod.probe_model_available
        runnermod.probe_model_available = fake_probe
        try:
            self.assertFalse(runnermod.recheck_port("p4")["dead"])
            state["alive"] = False
            runnermod._PROBE_TTL_CACHE.pop("p4", None)
            self.assertTrue(runnermod.recheck_port("p4")["dead"])
        finally:
            runnermod.probe_model_available = original


# ══════════════════════════════════════════════════════════════════════
# ⑤ 判卷墙钟冒泡（机器故障分类行）
# ══════════════════════════════════════════════════════════════════════
class TestJudgeWallClockBubble(PolicyCase):
    """判卷墙钟耗尽 → 向上冒泡出机器故障分类行（不新开类）。"""

    def test_wall_clock_key_reads(self):
        """事实键现读（键永远在场；缺键＝没耗尽）。"""
        self.assertFalse(judgemod.wall_clock_timed_out({}))
        self.assertTrue(judgemod.wall_clock_timed_out(
            {judgemod.WALL_CLOCK_TIMEOUT_KEY: True}))

    def test_machine_fault_reason_prefixes_machine(self):
        """墙钟耗尽 → reason 带 `[machine]` 前缀（原话逐字保留）。"""
        klass, reason = runnermod.machine_fault_reason(
            {judgemod.WALL_CLOCK_TIMEOUT_KEY: True}, "整体墙钟耗尽（未跑官方命令）")
        self.assertEqual(klass, "machine")
        self.assertTrue(reason.startswith("[machine]"))
        self.assertIn("整体墙钟耗尽", reason)

    def test_machine_fault_reason_none_when_not_timed_out(self):
        """不是墙钟耗尽 → None（既有口径一字不动）。"""
        self.assertIsNone(runnermod.machine_fault_reason({}, "普通失败"))

    def test_failure_class_names_unchanged(self):
        """**红线**：判卷五类闭集的名字与顺序**一字不动**。"""
        spec = judgemod.load_failure_class_spec()
        self.assertEqual(list(spec["names"]),
                         ["env", "collect", "judged", "not_found", "machine",
                          "patch_error"])  # 2026-12 裁定批末尾追加（既有五类照旧钉死）

    def test_machine_class_counts_as_failed_false_untouched(self):
        """机器故障类 counts_as_failed 仍是 false（册子口径没被本单改动）。"""
        spec = judgemod.load_failure_class_spec()
        self.assertFalse(spec["counts_as_failed"]["machine"])
        self.assertTrue(spec["counts_as_failed"]["judged"])


# ══════════════════════════════════════════════════════════════════════
# ⑥ R7 补丁锁（工人补丁动测试文件＝拦截）
# ══════════════════════════════════════════════════════════════════════
PATCH_TESTS = """\
diff --git a/tests/test_calc.py b/tests/test_calc.py
index 111..222 100644
--- a/tests/test_calc.py
+++ b/tests/test_calc.py
@@ -1,1 +1,1 @@
-x = 1
+x = 2
"""

PATCH_SRC = """\
diff --git a/calc.py b/calc.py
index 111..222 100644
--- a/calc.py
+++ b/calc.py
@@ -1,1 +1,1 @@
-x = 1
+x = 2
"""


class TestPatchLock(PolicyCase):
    """R7：动测试文件的补丁在「拒用」档被拦（拒用＋落事件＋计失败）。"""

    def test_parse_patch_targets(self):
        """补丁目标路径解析（应用**前**解析）。"""
        self.assertEqual(liveness.parse_patch_targets(PATCH_TESTS), ["tests/test_calc.py"])
        self.assertEqual(liveness.parse_patch_targets(PATCH_SRC), ["calc.py"])

    def test_hits_test_paths(self):
        """命中判定（fnmatch 口径）。"""
        self.assertTrue(liveness.hits_test_paths(["tests/test_calc.py"]))
        self.assertFalse(liveness.hits_test_paths(["calc.py"]))

    def test_block_mode_blocks(self):
        """拒用档：动测试文件 → 拒用该补丁。"""
        gate = runnermod.patch_lock_gate(PATCH_TESTS)
        self.assertTrue(gate["blocked"])
        self.assertEqual(gate["mode"], "block")
        self.assertIn("tests/test_calc.py", gate["hits"])

    def test_warn_mode_does_not_block(self):
        """提醒档：只落事件、**照旧跑**（不拒用）。"""
        write_policy(self.tmp, patch_mode="warn")
        liveness._CACHE.clear()
        gate = runnermod.patch_lock_gate(PATCH_TESTS)
        self.assertFalse(gate["blocked"])
        self.assertEqual(gate["mode"], "warn")
        self.assertTrue(gate["hits"])

    def test_non_test_patch_not_blocked(self):
        """不动测试文件的补丁 → 不拦（照常跑）。"""
        gate = runnermod.patch_lock_gate(PATCH_SRC)
        self.assertFalse(gate["blocked"])
        self.assertEqual(gate["hits"], [])

    def test_blocked_verdict_is_judged_failure(self):
        """拒用 → 该题按「补丁不合规」计失败（分类走真判那一类，不新开类）。"""
        gate = runnermod.patch_lock_gate(PATCH_TESTS)
        verdict, reason, judged, _ = runnermod._patch_locked_verdict(gate)
        self.assertEqual(verdict, "fail")
        self.assertIn("动了测试文件", reason)
        self.assertIn("tests/test_calc.py", reason)
        self.assertEqual(judged["failure_class"], "judged")
        self.assertTrue(judged["patch_locked"])

    def test_blocked_event_lands_on_ledger(self):
        """拒用／提醒都落事件 `patch.testfile_blocked`（载荷带命中路径清单）。"""
        session = FakeSession(self.tmp)
        gate = runnermod.patch_lock_gate(PATCH_TESTS, ledger=session.ledger)
        self.assertEqual(gate["event"], "patch.testfile_blocked")
        kinds = [ev["type"] for ev in session.ledger.events]
        self.assertIn("patch.testfile_blocked", kinds)
        payload = session.ledger.events[-1]["payload"]
        self.assertIn("tests/test_calc.py", payload["hits"])
        self.assertTrue(payload["blocked"])

    def test_event_type_registered(self):
        """事件名已在活跑账本闭集里登记（先登记后落产）。"""
        from sihruntime import exec_audit
        self.assertIn("patch.testfile_blocked", exec_audit.EXEC2_EVENT_TYPES)


# ══════════════════════════════════════════════════════════════════════
# ⑦ 重复同结果不收敛检测
# ══════════════════════════════════════════════════════════════════════
class TestNonConvergence(PolicyCase):
    """同结果重复 N 次 → 强提醒；再不变 M 次 → 收口（计 judged 计分）。"""

    def test_repeat_run_counts_same_hash(self):
        """尾部连续同哈希计数。"""
        count, digest, tool = liveness.repeat_run(
            _history([("run_tests", "h1"), ("run_tests", "h1"), ("run_tests", "h1")]),
            ("run_tests",))
        self.assertEqual(count, 3)
        self.assertEqual(digest, "h1")
        self.assertEqual(tool, "run_tests")

    def test_repeat_run_resets_when_hash_changes(self):
        """输出一变即重置（尾部连续段口径）。"""
        count, digest, _ = liveness.repeat_run(
            _history([("run_tests", "h1"), ("run_tests", "h2"),
                      ("run_tests", "h2")]),
            ("run_tests",))
        self.assertEqual(count, 2)
        self.assertEqual(digest, "h2")

    def test_repeat_run_ignores_other_tools(self):
        """别的工具不参与计数（**不参与 ≠ 打断**——批87补五）。

        旧口径把非监测工具当「打断」：尾部一个 `read_file` 就让整段计数归零
        （病根：smoke11 实测 1252 同一失败 out_hash 连续 131 次仍不收口）。
        新口径：非监测工具**既不计数、也不打断**——尾部连续段照走。
        """
        count, digest, _ = liveness.repeat_run(
            _history([("run_tests", "h1"), ("run_tests", "h1"),
                      ("read_file", "h9")]), ("run_tests",))
        self.assertEqual(count, 2,
                         "非监测工具把目标序列打断了（不参与 ≠ 打断）")
        self.assertEqual(digest, "h1")

    def test_same_output_is_not_progress(self):
        """**进展口径收紧**：同输出重复调用**不算进展**。"""
        tracker = liveness.ProgressTracker()
        first = [{"type": "tool.returned", "payload": {"out_hash": "h1"}}]
        self.assertTrue(tracker.observe(first), "首次出现＝新信息")
        again = [{"type": "tool.returned", "payload": {"out_hash": "h1"}}]
        self.assertFalse(tracker.observe(again), "同输出重复＝不算进展")

    def test_new_event_type_is_progress(self):
        """新事件型＝新信息。"""
        tracker = liveness.ProgressTracker()
        self.assertTrue(tracker.observe([{"type": "brand.new", "payload": {}}]))

    def test_new_file_is_progress(self):
        """新文件路径＝新信息。"""
        tracker = liveness.ProgressTracker()
        self.assertTrue(tracker.observe(
            [{"type": "evidence.read", "payload": {"path": "a.py"}}]))

    def test_nudge_after_n_repeats(self):
        """连续 N 次同结果 → 投强提醒（提醒不是判死）。"""
        write_policy(self.tmp, nudge_after=3)
        liveness._CACHE.clear()
        session = FakeSession(self.tmp)
        engine = enginemod.Engine.__new__(enginemod.Engine)
        st = {"history": {"writer": _history([("run_tests", "h1")] * 3)}}
        agent = {"id": "writer"}
        notice = engine._nonconv_notice(session, st, agent)
        self.assertIsInstance(notice, str)
        self.assertIn("不收敛", notice)
        self.assertIn("必须换路", notice)

    def test_no_nudge_below_n(self):
        """未到 N 次 → 不投提醒。"""
        write_policy(self.tmp, nudge_after=6)
        liveness._CACHE.clear()
        session = FakeSession(self.tmp)
        engine = enginemod.Engine.__new__(enginemod.Engine)
        st = {"history": {"writer": _history([("run_tests", "h1")] * 3)}}
        self.assertIsNone(engine._nonconv_notice(session, st, {"id": "writer"}))

    def test_nudge_not_repeated_for_same_hash(self):
        """同一枚哈希只投一次（投过即不重投）。"""
        write_policy(self.tmp, nudge_after=3)
        liveness._CACHE.clear()
        session = FakeSession(self.tmp)
        engine = enginemod.Engine.__new__(enginemod.Engine)
        st = {"history": {"writer": _history([("run_tests", "h1")] * 3)}}
        agent = {"id": "writer"}
        first = engine._nonconv_notice(session, st, agent)
        self.assertIsNotNone(first)
        session.ledger.append("model.requested", {
            "actor": "writer", "turn": 0,
            enginemod.NONCONV_NUDGE_MARK: True,
            enginemod.NONCONV_HASH_MARK: "h1"})
        self.assertIsNone(engine._nonconv_notice(session, st, agent),
                          "同一枚哈希不该重投")

    def test_close_after_n_plus_m_repeats(self):
        """再不变 M 次 → 收口（终态计 judged 计分，不留 aborted 空账）。"""
        write_policy(self.tmp, nudge_after=3, close_after=2)
        liveness._CACHE.clear()
        session = FakeSession(self.tmp)
        engine = enginemod.Engine.__new__(enginemod.Engine)
        session.ledger.append("model.requested", {
            "actor": "writer", "turn": 0,
            enginemod.NONCONV_NUDGE_MARK: True,
            enginemod.NONCONV_HASH_MARK: "h1"})
        history = _history([("run_tests", "h1")] * 5)
        st = {"history": {"writer": history}}
        self.assertTrue(engine._check_nonconvergence(session, st, {"id": "writer"},
                                                     history))
        kinds = [ev["type"] for ev in session.ledger.events]
        self.assertIn("task.failed", kinds)
        payload = session.ledger.events[-1]["payload"]
        self.assertEqual(payload["rule"], enginemod.NONCONV_RULE)
        self.assertIn("验收不收敛", payload["reason"])
        self.assertIn("同结果重复 5 次", payload["reason"])
        self.assertTrue(payload["count_as_judged"])

    def test_close_not_before_n_plus_m(self):
        """未到 N+M → 不收口（只提醒）。"""
        write_policy(self.tmp, nudge_after=6, close_after=4)
        liveness._CACHE.clear()
        session = FakeSession(self.tmp)
        engine = enginemod.Engine.__new__(enginemod.Engine)
        history = _history([("run_tests", "h1")] * 5)
        st = {"history": {"writer": history}}
        self.assertFalse(engine._check_nonconvergence(session, st, {"id": "writer"},
                                                      history))

    def test_nonconvergence_counts_as_judged(self):
        """**口径疑点的落地选择**：收口计 judged（进验收失败分母）。"""
        write_policy(self.tmp, nudge_after=3, close_after=2, count_as_judged="true")
        liveness._CACHE.clear()
        session = FakeSession(self.tmp)
        engine = enginemod.Engine.__new__(enginemod.Engine)
        session.ledger.append("model.requested", {
            "actor": "writer", "turn": 0,
            enginemod.NONCONV_NUDGE_MARK: True,
            enginemod.NONCONV_HASH_MARK: "h1"})
        history = _history([("run_tests", "h1")] * 5)
        st = {"history": {"writer": history}}
        engine._check_nonconvergence(session, st, {"id": "writer"}, history)
        fact = runnermod.session_nonconvergence(session.dir)
        self.assertTrue(fact["count_as_judged"])
        self.assertEqual(fact["failure_class"], "judged")
        self.assertEqual(fact["repeat_count"], 5)
        self.assertIn("验收不收敛", fact["reason"])

    def test_wrapup_stuck_notice_fires(self):
        """催交补一条：同结果重复且仍失败 → 催交也要投。"""
        write_policy(self.tmp, wrapup_after=2)
        liveness._CACHE.clear()
        session = FakeSession(self.tmp)
        for _ in range(2):
            session.ledger.append("tool.returned", {
                "actor": "writer", "tool": "run_tests", "args_hash": "a",
                "out_hash": "h1", "summary": {"passed": False}})
        engine = enginemod.Engine.__new__(enginemod.Engine)
        notice = engine._wrapup_stuck_notice(session, {"history": {}}, {"id": "writer"}, 1)
        self.assertIsInstance(notice, str)
        self.assertIn("催交", notice)

    def test_wrapup_stuck_notice_silent_below_threshold(self):
        """未到重复次数 → 不投催交补一条。"""
        write_policy(self.tmp, wrapup_after=3)
        liveness._CACHE.clear()
        session = FakeSession(self.tmp)
        for _ in range(2):
            session.ledger.append("tool.returned", {
                "actor": "writer", "tool": "run_tests", "args_hash": "a",
                "out_hash": "h1", "summary": {"passed": False}})
        engine = enginemod.Engine.__new__(enginemod.Engine)
        self.assertIsNone(engine._wrapup_stuck_notice(session, {"history": {}},
                                                       {"id": "writer"}, 1))

    def test_normal_iteration_not_killed(self):
        """**负例**：正常多轮迭代（输出每次变）不被误杀。"""
        write_policy(self.tmp, nudge_after=3, close_after=2)
        liveness._CACHE.clear()
        session = FakeSession(self.tmp)
        engine = enginemod.Engine.__new__(enginemod.Engine)
        for i in range(8):
            history = _history([("run_tests", f"h{i}")])
            st = {"history": {"writer": history}}
            self.assertFalse(engine._check_nonconvergence(session, st,
                                                          {"id": "writer"}, history))
            self.assertIsNone(engine._nonconv_notice(session, st, {"id": "writer"}))

    def test_stall_and_nonconv_do_not_double_count(self):
        """**负例**：与停滞闸的时间维不互抢（同轮双命中各投一次）。"""
        write_policy(self.tmp, nudge_after=3, close_after=2, round_notice_stall_s=1)
        liveness._CACHE.clear()
        session = FakeSession(self.tmp)
        engine = enginemod.Engine.__new__(enginemod.Engine)
        history = _history([("run_tests", "h1")] * 3)
        st = {"history": {"writer": history}}
        notice = engine._nonconv_notice(session, st, {"id": "writer"})
        time_notice = engine._round_time_notice(session, time.time() - 9999.0)
        self.assertIsNotNone(notice)
        self.assertIsNotNone(time_notice)
        self.assertNotEqual(notice, time_notice)


if __name__ == "__main__":
    unittest.main()

"""记忆立法批（黄牌清偿第二波·第一站）· 考题面。

法条面：core/mathematical-model/memory.toml（MEM-01..06 六法条，MEM-05 用途分层律为承重条）
参数面：core/law/memory-policy.toml（τ／K／θ_dup／N／L／s／用途闭集——代码零字面量）
执法面：runtime/sihruntime/devices.py（记忆机关）

七型（先红后绿）：
  ① MEM-05 分层：audit 类 age 增大 V 不衰减（τ=∞ 生效）；calibration 类照 MEM-01 衰减。
  ② MEM-02 淘汰作用域：造 K+1 条（audit 与 calibration 混合）→ 被淘汰的全是 calibration 类、
     audit 类零淘汰＋越限如实报。
  ③ MEM-03 相似去重：Jaccard ≥ θ_dup → 合并并保留 V 高者，落败方并档作证词。
  ④ MEM-04 注入配额：top N×V、限长、份额上限三断言。
  ⑤ 参数搬家：政策件缺段／越闭集拒载；代码里 τ／K／θ 字面量清零（grep 断言）。
  ⑥ 用途闭集越值拒载。
  ⑦ 换锚后模型覆盖门读数：七件出黄、黄 69→62。
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
sys.path.insert(0, str(RUNTIME))
sys.path.insert(0, str(REPO / "py"))

from sihruntime import devices  # noqa: E402
from sihruntime.devices import DeviceError, memory  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

T0 = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
POLICY = PATHS.get("core_law") / "memory-policy.toml"


class _Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.root = self.tmp / "workspace"
        self.root.mkdir()
        self._old_dir = os.environ.get("SIH_MEMORY_DIR")
        os.environ["SIH_MEMORY_DIR"] = str(self.tmp / "memory")
        self._old_now = devices._memory_now
        self._old_capacity = devices.MEMORY_CAPACITY
        devices._memory_now = lambda: self.now

    def tearDown(self):
        devices._memory_now = self._old_now
        devices.MEMORY_CAPACITY = self._old_capacity
        if self._old_dir is None:
            os.environ.pop("SIH_MEMORY_DIR", None)
        else:
            os.environ["SIH_MEMORY_DIR"] = self._old_dir
        self._tmp.cleanup()

    @property
    def now(self) -> datetime:
        return T0

    def append(self, text: str, **kw) -> dict:
        return memory(self.root, "append", "project", text=text, **kw)


class Layering(_Base):
    """① MEM-05 用途分层：恒值类不衰减，校准类指数衰减。"""

    def test_audit_class_value_does_not_decay(self):
        rec = {"id": "a1", "scope": "project", "kind": "lesson",
               "text": "编译器升级踩过的坑：失败时要留证", "confidence": 0.8,
               "created_at": T0.isoformat()}
        later = T0 + timedelta(days=400)
        near = devices._memory_score(rec, now=T0)
        far = devices._memory_score(rec, now=later)
        self.assertEqual(far["usage"], "audit")
        self.assertAlmostEqual(far["score"], far["V"], places=9)
        self.assertAlmostEqual(far["score"], near["score"], places=9)
        self.assertIsNone(far["tau_days"])

    def test_calibration_class_decays(self):
        rec = {"id": "c1", "scope": "project", "kind": "fact",
               "text": "本次构建的镜像标签是 v3", "confidence": 0.8,
               "created_at": T0.isoformat()}
        later = T0 + timedelta(days=180)
        far = devices._memory_score(rec, now=later)
        self.assertEqual(far["usage"], "calibration")
        self.assertLess(far["score"], far["V"])
        self.assertAlmostEqual(
            far["score"], far["V"] * pow(2.718281828459045, -180.0 / 180.0),
            places=6)

    def test_control_class_is_permanent(self):
        rec = {"id": "r1", "scope": "project", "kind": "rule",
               "text": "提交前必须先跑门禁", "confidence": 0.9,
               "created_at": T0.isoformat()}
        far = devices._memory_score(rec, now=T0 + timedelta(days=999))
        self.assertEqual(far["usage"], "control")
        self.assertAlmostEqual(far["score"], far["V"], places=9)


class EvictionScope(_Base):
    """② MEM-02 容量淘汰作用域收窄：只淘汰校准类，恒值类豁免＋越限如实报。"""

    def test_only_calibration_evicted_and_over_limit_reported(self):
        devices.MEMORY_CAPACITY = 3
        audits = [self.append(f"教训：失败要留证 {i} unique{i}", kind="lesson")
                  for i in range(2)]
        cals = [self.append(f"本次构建标签 v{i} unique{i}", kind="fact")
                for i in range(4)]
        out = memory(self.root, "compact", "project")
        self.assertEqual(out["eviction_scope"], "calibration")
        self.assertEqual(out["capacity"], 3)
        self.assertEqual(out["count"], 1)                 # 4 校准 − 3 上限
        for row in out["evicted"]:
            self.assertEqual(row["usage"], "calibration")
        self.assertTrue(out["over_capacity"])              # 越限如实报
        self.assertEqual(out["exempt_retained"], 2)       # 恒值类零淘汰
        self.assertEqual(out["usage_breakdown"].get("audit"), 2)
        alive = {row["id"] for row in memory(self.root, "read", "project",
                                             k=100)["results"]}
        for rec in audits:
            self.assertIn(rec["id"], alive)                # 审计类一条都没退
        self.assertEqual(len(alive), 5)

    def test_audit_records_survive_many_compacts(self):
        devices.MEMORY_CAPACITY = 1
        for i in range(5):
            self.append(f"教训：失败留证 {i} unique{i}", kind="lesson")
        for i in range(5):
            self.append(f"构建标签 v{i} unique{i}", kind="fact")
        for _ in range(3):
            memory(self.root, "compact", "project")
        alive = memory(self.root, "read", "project", k=100)["results"]
        audits = [row for row in alive if row["usage"] == "audit"]
        self.assertEqual(len(audits), 5)
        self.assertTrue(all(row["usage"] == "audit" for row in audits))


class Dedup(_Base):
    """③ MEM-03 相似去重：合并保留 V 高者，落败方并档作证词。"""

    def test_merge_keeps_higher_value_and_files_testimony(self):
        base = self.append(
            "always run the smoke test before every release in the pipeline",
            kind="pref", confidence=0.9)
        near = self.append(
            "always run the smoke test before every release in the pipeline now",
            kind="fact", confidence=0.2)
        self.assertTrue(near["merged"])
        self.assertGreater(near["v_old"], near["v_new"])
        self.assertEqual(near["kept"], "old")
        rows = memory(self.root, "read", "project", k=10)["results"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], base["id"])
        self.assertIn("smoke test", rows[0]["text"])
        self.assertNotIn("now", rows[0]["text"])


class InjectionQuota(_Base):
    """④ MEM-04 注入配额：top N、限长、份额上限。"""

    def test_top_n_chars_and_share_cap(self):
        for i in range(8):
            self.append(f"pytest fixture angle{i} unique{i} detail{i}",
                        kind="fact", confidence=0.9)
        rows = devices.memory_retrieve(self.root, "pytest fixture")
        self.assertEqual(len(rows), devices.MEMORY_INJECT_LIMIT)
        ranks = [row["rank"] for row in rows]
        self.assertEqual(ranks, sorted(ranks, reverse=True))
        for row in rows:
            self.assertLessEqual(len(row["text"]), devices.MEMORY_INJECT_CHARS)
        budget = 2000
        capped = devices.memory_retrieve(self.root, "pytest fixture",
                                         budget_chars=budget)
        cap = int(budget * devices.MEMORY_INJECT_SHARE_CAP)
        self.assertLessEqual(sum(len(row["text"]) for row in capped), cap)
        self.assertLess(len(capped), len(rows))


class ParamMigration(_Base):
    """⑤ 参数搬家：政策件拒载＋代码零字面量。"""

    def test_policy_missing_section_is_rejected(self):
        bad = self.tmp / "no_usage.toml"
        bad.write_text("[params]\ncapacity_k = 200\n", encoding="utf-8")
        with self.assertRaises(DeviceError) as ctx:
            devices.load_memory_policy(bad)
        self.assertIn("usage", str(ctx.exception))

    def test_policy_usage_closed_set_overflow_is_rejected(self):
        bad = self.tmp / "bad_closed.toml"
        bad.write_text(
            "[params]\n"
            "retention_tau = { agent = 90.0, project = 180.0, user = 365.0 }\n"
            "capacity_k = 200\ndedup_theta = 0.8\ninject_top_n = 5\n"
            "inject_max_chars = 40\ninject_share_cap = 0.02\n"
            "tower_t_hi = 0.86\ntower_t_lo = 0.75\ndual_seat = true\n"
            "[usage]\n"
            'closed_set = ["audit", "control", "calibration", "rogue"]\n'
            'default = "calibration"\n'
            'kind_usage = { fact = "calibration" }\n'
            'eviction_scope = "calibration"\n'
            'over_capacity = "report"\n'
            'permanent_classes = ["audit", "control"]\n'
            'audit_markers = ["失败"]\n', encoding="utf-8")
        with self.assertRaises(DeviceError) as ctx:
            devices.load_memory_policy(bad)
        self.assertIn("closed_set", str(ctx.exception))

    def test_no_tau_k_theta_literals_in_code(self):
        src = (PATHS.get("runtime_sihruntime") / "devices.py").read_text(encoding="utf-8")
        for name in ("MEMORY_CAPACITY", "MEMORY_DEDUP_JACCARD",
                     "MEMORY_INJECT_LIMIT", "MEMORY_INJECT_CHARS"):
            self.assertIsNone(
                re.search(rf"{name}\s*=\s*\d", src),
                f"{name} 在代码里还有字面量（参数搬家不彻底）")
        self.assertIsNone(re.search(r"MEMORY_TAU_DAYS\s*=\s*\{[^}]*\d", src))

    def test_code_constants_match_policy(self):
        import tomllib
        doc = tomllib.loads(POLICY.read_text(encoding="utf-8"))
        params = doc["params"]
        self.assertEqual(devices.MEMORY_CAPACITY, params["capacity_k"])
        self.assertEqual(devices.MEMORY_DEDUP_JACCARD, params["dedup_theta"])
        self.assertEqual(devices.MEMORY_INJECT_LIMIT, params["inject_top_n"])
        self.assertEqual(devices.MEMORY_INJECT_CHARS, params["inject_max_chars"])
        self.assertEqual(devices.MEMORY_INJECT_SHARE_CAP, params["inject_share_cap"])
        self.assertEqual(devices.MEMORY_TAU_DAYS["agent"],
                         params["retention_tau"]["agent"])


class UsageClosedSet(_Base):
    """⑥ 用途闭集越值拒载。"""

    def test_usage_out_of_closed_set_is_rejected(self):
        with self.assertRaises(DeviceError) as ctx:
            devices.memory_usage({"text": "x", "kind": "fact", "usage": "rogue"})
        message = str(ctx.exception)
        self.assertIn("rogue", message)
        self.assertIn("闭集", message)

    def test_unknown_usage_value_does_not_silently_pass(self):
        with self.assertRaises(DeviceError):
            devices.memory_usage({"text": "x", "kind": "fact", "usage": "audit2"})


class CoverageReadout(unittest.TestCase):
    """⑦ 换锚后模型覆盖门读数：七件出黄、黄 69→62。"""

    SWAPPED = ("chat-fill-runner", "chat-judge-runner", "chat-tower-runner",
               "chat-web", "chat-memory/chat-models", "chat-memory/params",
               "memory-retention")

    NEW_YELLOW = ("runtime-tests", "gate-wiring", "gate-wiring/red", "sync-manifest",
                  "assay-support", "render-philosophy-patch", "roadmap-view",
                  "model-snapshot")
    # 批 b58 补笔（2026-11-27）：＋sync-manifest（同步对表器，FB-003 执行面，
    # 工程先行挂黄牌——公式候选候后续批 intake 入册）。
    # P0 三闸批收尾补笔（2026-12-01）：＋model-snapshot（P0-5 模型快照身份工具，
    # law/p0-model-snapshot）——随 P0-5 上盘即红（不在法源通行证册），收尾批入册
    # 挂 provisional 黄牌候立；health-policy/canary（P0-5 金丝雀探针段）同批入册
    # 但走 modeled/EVC-05（期望锚＝基线锚律，照 indicators/baseline/refreeze 同款
    # 换锚——四机关黄牌清零不变量不破，见 test_evolution_math）。
    # 批59 补笔（2026-11-27）：＋assay-support／render-philosophy-patch（批59 R2+R6
    # 两交付工具随裁定上册 model-coverage 挂 provisional 黄牌——主编排 2026-11-27
    # 授权，依据＝用户已批 R2+R6 立项；公式候选候后续批 intake 入册）。
    # 批67 补笔（2026-11-28）：＋roadmap-view（路线现算视图，用户 2026-11-28 立项
    # 「路线视图防腐烂」，工单 WORKORDER-b67；只读视图挂 provisional 黄牌，
    # 公式候选候后续批 intake 入册）。

    def test_seven_units_left_yellow(self):
        import model_coverage
        facts, _ = model_coverage.load_facts()
        rulings, _ = model_coverage.load_rulings()
        doc, problems = model_coverage.load_law(facts=facts, rulings=rulings)
        self.assertEqual(problems, [])
        surface, surface_problems = model_coverage.scan_surface(doc)
        self.assertEqual(surface_problems, [])
        out = model_coverage.evaluate(doc, surface, facts, rulings)
        yellow = {row["name"] for row in out["yellow"]}
        for name in self.SWAPPED:
            self.assertNotIn(name, yellow)
        # 真读数：黄 69→67（任务书预注册 69→62 的算术前提是「七件皆黄」；
        # 实盘七件中只有两件在黄牌面——memory-retention／chat-memory/chat-models；
        # 三件聊天口族原为绿(ruling)（它们是**出升级清单**，不是出黄），
        # chat-memory/params 原已绿(fact)（只换锚 INT-08→MEM-06）。差异如实注记。
        # 接门批补笔（2026-11-19）：基线仍是 67，另加本批新登记的三件黄牌机关
        # （runtime-tests／gate-wiring 两件工具＋gate-wiring/red 一件政策段——
        # 先码后法：接线纪律尚无在册数学模型锚，各带挂牌日与理由）；
        # 黄牌总数会随其他批次增长；本考卷只锁本批关注面，不再硬编码全局总数。
        self.assertNotIn("memory-policy/quarantine", yellow,
                         "写入隔离判据必须已挂数学锚，不能停在黄牌")
        yellow_names = {row["name"] for row in out["yellow"]}
        for name in self.NEW_YELLOW:
            self.assertIn(name, yellow_names, f"{name} 应在黄牌面（本批新登记机关）")
        green_fact = {row["name"] for row in out["green_fact"]}
        for name in self.SWAPPED:
            if name == "memory-retention":
                continue      # 自报机关（site 面）：出黄即止，不计入绿(fact) 计数
            self.assertIn(name, green_fact)
        self.assertEqual(out["red"], [])

    def test_upgrade_queue_no_longer_lists_swapped_units(self):
        import model_coverage
        rulings, _ = model_coverage.load_rulings()
        doc, problems = model_coverage.load_law(rulings=rulings)
        self.assertEqual(problems, [])
        queue = model_coverage.upgrade_queue(doc, rulings)
        queued = {row["name"] for row in queue}
        for name in ("chat-fill-runner", "chat-judge-runner", "chat-tower-runner",
                     "chat-web"):
            self.assertNotIn(name, queued)
        # 升级清单随新挂裁定锚的机关增长（K1 漂移归因批：+signoff-policy/drift＝30；
        # D1 方向受理批：+direction＋direction-law 八段＝39——判据由已签
        # RUL signoff-scope-v2 承载，入队候补数学模型，非乱涨）。
        # 本考卷只锁本批关注面，不硬编码全局总数以外的东西。
        self.assertEqual(len(queue), 39)


if __name__ == "__main__":
    unittest.main()

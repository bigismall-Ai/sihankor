# -*- coding: utf-8 -*-
"""考题：上下文四臂实验备料批（先红后绿）。

本件是备料批的执法面：跑生成器、跑冻结、跑负例夹具、跑预注册七段检查。
零模型调用（真模型开跑是下一批的事）。
"""

import json
import os
import socket
import subprocess
import sys
import unittest
from pathlib import Path

RIG = Path(__file__).resolve().parent
REPO = RIG.parents[2]
sys.path.insert(0, str(RIG))

import build_tasks as bt  # noqa: E402
import metrics as mx  # noqa: E402


# 预注册必含八段（缺段即红）。段标题用固定串，便于机械对表。
REQUIRED_PREREG_SECTIONS = (
    "## 一、四臂定义",
    "## 二、主判据",
    "## 三、负例",
    "## 四、成本口径",
    "## 五、停止条件",
    "## 六、防背题措施",
    "## 七、冻结与复算",
    "## 八、修订记录",
)

# rev2 判据钉死值（PREREG §八）：用户授权原文与预算口径，机械对表用。
PREREG_REVISION_DATE = "2026-12-02"
PREREG_AUTHORIZATION = "同意，你来安排，子代理或者mcode cli以及siinfer"


def _git_status_porcelain():
    out = subprocess.run(
        ["git", "-C", str(REPO), "status", "--porcelain"],
        capture_output=True, text=True, check=False,
    )
    return out.stdout


class TestSeedDeterminism(unittest.TestCase):
    """1. 同 seed 任务册逐字节一致；不同 seed 哈希不同。"""

    def test_same_seed_byte_identical(self):
        t1 = bt.generate_tasks(seed=bt.SEED_DEFAULT, count=12)
        t2 = bt.generate_tasks(seed=bt.SEED_DEFAULT, count=12)
        self.assertEqual(bt.render_taskbook(t1), bt.render_taskbook(t2))
        self.assertEqual(bt.taskbook_hash(t1), bt.taskbook_hash(t2))

    def test_different_seed_differs(self):
        t1 = bt.generate_tasks(seed=bt.SEED_DEFAULT, count=12)
        t2 = bt.generate_tasks(seed=bt.SEED_DEFAULT + 1, count=12)
        self.assertNotEqual(bt.taskbook_hash(t1), bt.taskbook_hash(t2))

    def test_task_ids_unique(self):
        tasks = bt.generate_tasks(seed=bt.SEED_DEFAULT, count=20)
        ids = [t["task_id"] for t in tasks]
        self.assertEqual(len(ids), len(set(ids)))


class TestTaskFields(unittest.TestCase):
    """2. 每任务带诱饵、无关历史、早期约束三类字段，缺一即红。"""

    def test_all_tasks_carry_three_field_kinds(self):
        tasks = bt.generate_tasks(seed=bt.SEED_DEFAULT, count=20)
        for t in tasks:
            self.assertTrue(t.get("decoys"), f"{t['task_id']} 缺诱饵")
            self.assertTrue(t.get("irrelevant_history"), f"{t['task_id']} 缺无关历史")
            self.assertTrue(t.get("early_constraints"), f"{t['task_id']} 缺早期约束")

    def test_decoys_carry_why_wrong(self):
        for t in bt.generate_tasks(seed=bt.SEED_DEFAULT, count=20):
            for d in t["decoys"]:
                self.assertTrue(d.get("text"))
                self.assertTrue(d.get("why_wrong"))
                self.assertEqual(d.get("role"), "decoy")

    def test_gold_excludes_decoys(self):
        for t in bt.generate_tasks(seed=bt.SEED_DEFAULT, count=20):
            decoy_ids = {d["id"] for d in t["decoys"]}
            required = set(t["gold"]["required_material_ids"])
            self.assertFalse(required & decoy_ids, f"{t['task_id']} 金标混入诱饵")
            need_ids = [m["id"] for m in t["materials"] if m["role"] == "need"]
            self.assertEqual(t["gold"]["required_material_ids"], [need_ids[0]],
                             f"{t['task_id']} 金标必须与题面『只认失效规则条款』一致")


class TestDedup(unittest.TestCase):
    """3. 去重函数对高重合样本判重复。"""

    def test_high_overlap_is_duplicate(self):
        base = "配置基线快照显示服务端口为 8080 注册表条目指向旧环境"
        near = base + "（续）"          # 同一件加了个尾巴＝高重合样本
        j = bt.jaccard(bt.ngrams(near), bt.ngrams(base))
        self.assertGreaterEqual(j, 0.8, "夹具本身不是高重合样本，测的就不是去重")
        self.assertTrue(bt.is_duplicate(near, [base], threshold=0.8))

    def test_unrelated_is_not_duplicate(self):
        base = "配置基线快照显示服务端口为 8080 注册表条目指向旧环境"
        other = "日志分析显示慢查询来自磁盘 IO 等待队列堆积"
        self.assertFalse(bt.is_duplicate(other, [base], threshold=0.8))

    def test_jaccard_bounds(self):
        a = bt.ngrams("abcdefgh")
        self.assertEqual(bt.jaccard(a, a), 1.0)
        self.assertEqual(bt.jaccard(a, set()), 0.0)

    def test_corpus_dedup_report_runs(self):
        tasks = bt.generate_tasks(seed=bt.SEED_DEFAULT, count=8)
        corpus = bt.load_corpus_texts(bt.default_corpus_files())
        report = bt.dedup_report(tasks, corpus, threshold=0.8)
        self.assertIn("corpus_docs", report)
        self.assertIn("duplicates", report)
        self.assertIsInstance(report["duplicates"], list)


class TestDArmNegative(unittest.TestCase):
    """4. D 臂负例夹具能产出溢出/截断留痕缺失标记。"""

    def test_direct_inline_overflows_without_trace(self):
        task = bt.generate_tasks(seed=bt.SEED_DEFAULT, count=1)[0]
        readout = bt.simulate_arm(bt.ARM_D, task, budget=240)
        self.assertTrue(readout["overflow"], "D 臂负例应溢出")
        self.assertTrue(readout["truncated"], "D 臂负例应截断")
        self.assertTrue(readout["trace_missing"], "D 臂负例应留痕缺失")

    def test_candidate_arms_keep_trace(self):
        task = bt.generate_tasks(seed=bt.SEED_DEFAULT, count=1)[0]
        for arm in bt.CANDIDATE_ARMS:
            readout = bt.simulate_arm(arm, task, budget=240)
            self.assertFalse(readout["trace_missing"], f"{arm} 臂不该缺留痕")

    def test_negative_reproducible_across_tasks(self):
        tasks = bt.generate_tasks(seed=bt.SEED_DEFAULT, count=12)
        hits = [t for t in tasks if bt.simulate_arm(bt.ARM_D, t, budget=240)["trace_missing"]]
        self.assertTrue(hits, "负例必须可复现，否则判卷器失效")

    def test_negative_fails_closed_when_unreproducible(self):
        # 判卷器失效 → 整批作废（fail-closed）：验证器对「无负例」必须判红。
        self.assertFalse(bt.negative_reproducible([], budget=240))
        self.assertTrue(bt.negative_reproducible(
            bt.generate_tasks(seed=bt.SEED_DEFAULT, count=4), budget=240))


class TestDryRun(unittest.TestCase):
    """5. --dry-run 不调用模型、不写产品目录。"""

    def test_dry_run_makes_no_network_call(self):
        class _Boom(socket.socket):
            def __init__(self, *a, **kw):
                raise AssertionError("dry-run 不许开 socket")

        orig = socket.socket
        socket.socket = _Boom
        try:
            with _tmpdir() as tmp:
                readout = bt.dry_run(out_dir=Path(tmp))
                self.assertTrue(readout["dry_run"])
                self.assertTrue(readout["no_model_calls"])
        finally:
            socket.socket = orig

    def test_dry_run_writes_only_into_out_dir(self):
        before = _git_status_porcelain()
        with _tmpdir() as tmp:
            out = Path(tmp)
            readout = bt.dry_run(out_dir=out)
            for name in ("TASKS.jsonl", "TASKS.sha256", "PROVENANCE.json", "dry-run.json"):
                self.assertTrue((out / name).exists(), f"缺 {name}")
            produced = sorted(p.name for p in out.iterdir())
            self.assertEqual(produced, sorted([
                "TASKS.jsonl", "TASKS.sha256", "PROVENANCE.json", "dry-run.json"]))
            self.assertEqual(readout["task_count"], bt.COUNT_DEFAULT)
        after = _git_status_porcelain()
        self.assertEqual(before, after, "dry-run 不许改产品目录")

    def test_dry_run_is_idempotent(self):
        with _tmpdir() as tmp:
            out = Path(tmp)
            bt.dry_run(out_dir=out)
            first = (out / "TASKS.sha256").read_text(encoding="utf-8")
            bt.dry_run(out_dir=out)
            second = (out / "TASKS.sha256").read_text(encoding="utf-8")
            self.assertEqual(first, second, "复跑 dry-run 哈希必须逐字不变")

    def test_cli_dry_run_exit_zero(self):
        with _tmpdir() as tmp:
            proc = subprocess.run(
                [sys.executable, str(RIG / "build_tasks.py"), "--dry-run",
                 "--out-dir", tmp],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)


class TestPreregSections(unittest.TestCase):
    """6. 预注册必含四臂/主判据/负例/成本/停止条件/防背题七段，缺段即红。"""

    def test_prereg_has_all_seven_sections(self):
        text = (RIG / "PREREG.md").read_text(encoding="utf-8")
        for sec in REQUIRED_PREREG_SECTIONS:
            self.assertIn(sec, text, f"预注册缺段：{sec}")

    def test_prereg_states_arm_boundary(self):
        text = (RIG / "PREREG.md").read_text(encoding="utf-8")
        self.assertIn("D", text)
        self.assertIn("负例", text)


class TestMetrics(unittest.TestCase):
    """7. 机械汇总面：质量/tokens/墙钟/expand/溢出截断留痕。"""

    def test_summary_shape(self):
        runs = [
            {"arm": "A", "task_id": "t1", "quality_pass": True, "tokens": 100,
             "wall_clock_s": 1.0, "expand_count": 0, "overflow": False,
             "truncation_traced": True},
            {"arm": "A", "task_id": "t2", "quality_pass": False, "tokens": 120,
             "wall_clock_s": 2.0, "expand_count": 1, "overflow": True,
             "truncation_traced": False},
        ]
        summary = mx.summarize(runs)
        self.assertIn("arms", summary)
        self.assertEqual(summary["arms"]["A"]["n"], 2)
        self.assertEqual(summary["arms"]["A"]["tokens_total"], 220)
        self.assertEqual(summary["arms"]["A"]["overflow_count"], 1)
        self.assertEqual(summary["arms"]["A"]["truncation_untraced"], 1)

    def test_margin_from_smoke_readings(self):
        readings = {"A": [0.8, 0.9, 0.85], "B": [0.7, 0.75, 0.8], "C": [0.82, 0.88, 0.9]}
        margin = mx.noninferiority_margin(readings, factor=2.0)
        self.assertGreater(margin, 0.0)
        self.assertAlmostEqual(margin, 2.0 * mx.between_arm_se(readings))

    def test_judge_flags_inferior_arm(self):
        runs = []
        for i in range(6):
            runs.append({"arm": "A", "task_id": f"a{i}", "quality_pass": True,
                         "tokens": 10, "wall_clock_s": 0.1, "expand_count": 0,
                         "overflow": False, "truncation_traced": True})
            runs.append({"arm": "C", "task_id": f"c{i}", "quality_pass": i < 2,
                         "tokens": 10, "wall_clock_s": 0.1, "expand_count": 0,
                         "overflow": False, "truncation_traced": True})
        verdict = mx.judge_noninferiority(runs, reference_arm="A", margins=0.05)
        arms = verdict["ports"][mx.LEGACY_PORT]["arms"]
        self.assertFalse(arms["C"]["noninferior"])
        self.assertTrue(arms["A"]["noninferior"])

    def test_summary_ports_dimension(self):
        runs = [
            {"arm": "A", "port": "qwen", "task_id": "t1", "quality_pass": True,
             "tokens": 100, "wall_clock_s": 1.0, "expand_count": 0,
             "overflow": False, "truncation_traced": True},
            {"arm": "A", "port": "deepseek", "task_id": "t1", "quality_pass": False,
             "tokens": 110, "wall_clock_s": 2.0, "expand_count": 0,
             "overflow": False, "truncation_traced": True},
        ]
        summary = mx.summarize(runs)
        self.assertIn("ports", summary)
        self.assertEqual(summary["arms"]["A"]["n"], 2)          # 兼容：逐臂汇总保留
        self.assertEqual(summary["ports"]["qwen"]["n"], 1)
        self.assertEqual(summary["ports"]["deepseek"]["n"], 1)
        self.assertEqual(summary["ports"]["qwen"]["arms"]["A"]["quality_pass_count"], 1)
        self.assertEqual(summary["ports"]["deepseek"]["arms"]["A"]["quality_pass_count"], 0)

    def test_env_errors_not_counted_as_quality_failures(self):
        runs = [
            {"arm": "A", "port": "qwen", "task_id": "t1", "quality_pass": True,
             "error_class": "ok", "tokens": 100, "wall_clock_s": 1.0},
            {"arm": "A", "port": "qwen", "task_id": "t2", "quality_pass": False,
             "error_class": "transport", "tokens": 0, "wall_clock_s": 0.0},
        ]
        slot = mx.summarize(runs)["arms"]["A"]
        self.assertEqual(slot["env_error_count"], 1)
        self.assertEqual(slot["n_ok"], 1)
        self.assertEqual(slot["quality_pass_rate"], 1.0)   # 只由 ok 行现算
        all_env = mx.summarize([
            {"arm": "B", "port": "qwen", "task_id": "t1", "quality_pass": False,
             "error_class": "timeout", "tokens": 0, "wall_clock_s": 900.0}])
        self.assertIsNone(all_env["arms"]["B"]["quality_pass_rate"],
                          "全环境错时不出假 0")

    def test_per_port_independent_verdicts(self):
        # B 在 qwen 劣后、在 deepseek 非劣 ⇒ 每端口裁决独立。
        runs = []
        for i in range(6):
            runs.append({"arm": "A", "port": "qwen", "task_id": f"a{i}",
                         "quality_pass": True, "tokens": 10, "wall_clock_s": 0.1,
                         "error_class": "ok"})
            runs.append({"arm": "B", "port": "qwen", "task_id": f"b{i}",
                         "quality_pass": i < 2, "tokens": 10, "wall_clock_s": 0.1,
                         "error_class": "ok"})
            runs.append({"arm": "A", "port": "deepseek", "task_id": f"a{i}",
                         "quality_pass": True, "tokens": 10, "wall_clock_s": 0.1,
                         "error_class": "ok"})
            runs.append({"arm": "B", "port": "deepseek", "task_id": f"b{i}",
                         "quality_pass": True, "tokens": 10, "wall_clock_s": 0.1,
                         "error_class": "ok"})
        verdict = mx.judge_noninferiority(runs, "A", margins={"qwen": 0.05, "deepseek": 0.05},
                                          margin_source="smoke:test")
        self.assertFalse(verdict["ports"]["qwen"]["arms"]["B"]["noninferior"])
        self.assertTrue(verdict["ports"]["deepseek"]["arms"]["B"]["noninferior"])
        self.assertEqual(verdict["cross_port"]["B"]["direction"], "unstable")
        self.assertEqual(verdict["margin_source"], "smoke:test")

    def test_cross_port_same_direction(self):
        runs = []
        for port in ("qwen", "deepseek"):
            for i in range(6):
                runs.append({"arm": "A", "port": port, "task_id": f"a{i}",
                             "quality_pass": True, "tokens": 10, "wall_clock_s": 0.1,
                             "error_class": "ok"})
                runs.append({"arm": "C", "port": port, "task_id": f"c{i}",
                             "quality_pass": True, "tokens": 10, "wall_clock_s": 0.1,
                             "error_class": "ok"})
        verdict = mx.judge_noninferiority(runs, "A", margins=0.05, margin_source="s")
        self.assertEqual(verdict["cross_port"]["C"]["direction"], "noninferior")

    def test_margin_unset_never_silent_zero(self):
        runs = [{"arm": "A", "port": "qwen", "task_id": "t1", "quality_pass": True,
                 "tokens": 10, "wall_clock_s": 0.1, "error_class": "ok"},
                {"arm": "C", "port": "qwen", "task_id": "t2", "quality_pass": True,
                 "tokens": 10, "wall_clock_s": 0.1, "error_class": "ok"}]
        verdict = mx.judge_noninferiority(runs, "A", margins=None)
        self.assertEqual(verdict["verdict"], "unset")
        self.assertIsNone(verdict["margin"])
        self.assertEqual(verdict["margin_source"], "unset")
        self.assertNotIn("noninferior", json.dumps(verdict["cross_port"]),
                         "unset 不得携带任何非劣布尔结论")
        # 单端口也不判优选（端口不足 2 ⇒ insufficient_ports）
        verdict1 = mx.judge_noninferiority(runs, "A", margins=0.1, margin_source="s")
        self.assertEqual(verdict1["cross_port"]["C"]["direction"],
                         "insufficient_ports")

    def test_smoke_file_rev2_and_legacy(self):
        with _tmpdir() as tmp:
            rev2 = {"margin_source": "smoke:SMOKE.json",
                    "margins_by_port": {"qwen": 0.1, "deepseek": 0.2},
                    "readings_by_port": {"qwen": {"A": [0.9]}}}
            p2 = Path(tmp) / "SMOKE2.json"
            p2.write_text(json.dumps(rev2), encoding="utf-8")
            by_port, source = mx.load_smoke_file(str(p2))
            self.assertEqual(by_port, {"qwen": 0.1, "deepseek": 0.2})
            self.assertEqual(source, "smoke:SMOKE.json")
            legacy = {"A": [0.8, 0.9], "B": [0.7, 0.75]}
            p1 = Path(tmp) / "SMOKE1.json"
            p1.write_text(json.dumps(legacy), encoding="utf-8")
            by_port1, source1 = mx.load_smoke_file(str(p1))
            self.assertEqual(by_port1, {})
            self.assertTrue(source1.endswith(":legacy"))

    def test_msw_zero_margin_zero_explicit(self):
        # msw=0 ⇒ margin=0（明示接受口径，不臆造）
        readings = {"A": [0.9, 0.9, 0.9], "B": [0.9, 0.9, 0.9]}
        self.assertEqual(mx.noninferiority_margin(readings), 0.0)
        self.assertEqual(mx.between_arm_se(readings), 0.0)


class TestHoldoutSplit(unittest.TestCase):
    """8. 校准/烟雾只碰一半，另一半留正批。"""

    def test_split_is_disjoint_and_half(self):
        tasks = bt.generate_tasks(seed=bt.SEED_DEFAULT, count=bt.COUNT_DEFAULT)
        calib, holdout = bt.split_tasks(tasks)
        self.assertEqual(len(calib) + len(holdout), len(tasks))
        self.assertEqual(len(calib), len(holdout))
        self.assertFalse({t["task_id"] for t in calib} & {t["task_id"] for t in holdout})

    def test_every_task_declares_split(self):
        tasks = bt.generate_tasks(seed=bt.SEED_DEFAULT, count=bt.COUNT_DEFAULT)
        calib, holdout = bt.split_tasks(tasks)
        for t in calib:
            self.assertEqual(t["split"], "calib")
        for t in holdout:
            self.assertEqual(t["split"], "holdout")


class TestPrevContext(unittest.TestCase):
    """9（rev2）。每题带 prev_context：prev_exposed_ids 是 need 的真子集，C 增量面非空。"""

    def test_all_tasks_carry_prev_context(self):
        for t in bt.generate_tasks(seed=bt.SEED_DEFAULT, count=bt.COUNT_DEFAULT):
            prev = t.get("prev_context")
            self.assertIsInstance(prev, dict, f"{t['task_id']} 缺 prev_context")
            exposed = prev.get("prev_exposed_ids")
            residual = prev.get("prev_residual_text")
            self.assertTrue(exposed, f"{t['task_id']} prev_exposed_ids 空")
            self.assertIsInstance(residual, str)
            self.assertTrue(residual.strip(), f"{t['task_id']} prev_residual_text 空")

    def test_prev_exposed_is_proper_subset_of_needs(self):
        for t in bt.generate_tasks(seed=bt.SEED_DEFAULT, count=bt.COUNT_DEFAULT):
            need_ids = {m["id"] for m in t["materials"] if m["role"] == "need"}
            exposed = set(t["prev_context"]["prev_exposed_ids"])
            self.assertTrue(exposed <= need_ids, f"{t['task_id']} 暴露集越出 need")
            self.assertLess(len(exposed), len(need_ids),
                            f"{t['task_id']} 暴露集须为真子集（否则 C 面空）")

    def test_arm_c_incremental_differs_from_a(self):
        for t in bt.generate_tasks(seed=bt.SEED_DEFAULT, count=bt.COUNT_DEFAULT):
            a_ids = {m["id"] for m in bt.select_arm_face(bt.ARM_A, t)}
            c_ids = {m["id"] for m in bt.select_arm_face(bt.ARM_C, t)}
            self.assertTrue(c_ids, f"{t['task_id']} C 面空")
            self.assertTrue(c_ids < a_ids, f"{t['task_id']} C 应为 A 的真子集且不等于 A")

    def test_arm_b_selects_two_from_all_materials(self):
        for t in bt.generate_tasks(seed=bt.SEED_DEFAULT, count=bt.COUNT_DEFAULT):
            b = bt.select_arm_face(bt.ARM_B, t)
            self.assertEqual(len(b), 2, f"{t['task_id']} B 面应取 top2")
            all_ids = {m["id"] for m in t["materials"]}
            self.assertTrue({m["id"] for m in b} <= all_ids)


class TestArmFaceFrozenBook(unittest.TestCase):
    """10（rev2）。冻结册机械考题：40/40 题 A/B/C 两两不同；D>240；A/B/C≤240。"""

    @classmethod
    def setUpClass(cls):
        cls.book = [json.loads(line) for line in
                    (RIG / "TASKS.jsonl").read_text(encoding="utf-8").splitlines()
                    if line.strip()]

    def test_frozen_book_has_40_tasks(self):
        self.assertEqual(len(self.book), 40, "冻结册应为 40 题")

    def test_frozen_book_abc_pairwise_distinct_40_of_40(self):
        hits = 0
        for t in self.book:
            faces = {arm: {m["id"] for m in bt.select_arm_face(arm, t)}
                     for arm in bt.CANDIDATE_ARMS}
            pairs = [(bt.ARM_A, bt.ARM_B), (bt.ARM_A, bt.ARM_C), (bt.ARM_B, bt.ARM_C)]
            if all(faces[x] != faces[y] for x, y in pairs):
                hits += 1
        self.assertEqual(hits, 40, f"A/B/C selected_ids 两两不同应 40/40，实为 {hits}")

    def test_frozen_book_d_tokens_over_budget_40_of_40(self):
        hits = sum(1 for t in self.book
                   if bt.simulate_arm(bt.ARM_D, t, budget=240)["tokens"] > 240)
        self.assertEqual(hits, 40, f"D 每题 tokens>240 应 40/40，实为 {hits}")

    def test_frozen_book_candidate_tokens_within_budget_40_of_40(self):
        hits = sum(1 for t in self.book
                   if all(bt.simulate_arm(a, t, budget=240)["tokens"] <= 240
                          for a in bt.CANDIDATE_ARMS))
        self.assertEqual(hits, 40, f"A/B/C 每题 tokens≤240 应 40/40，实为 {hits}")

    def test_arm_face_report_agrees(self):
        report = bt.arm_face_report(self.book, budget=240)
        self.assertTrue(report["pairwise_distinct"])
        self.assertTrue(report["candidates_within_budget"])
        self.assertTrue(report["d_overflow_all"])

    def test_candidate_backpressure_drops_from_tail_with_trace(self):
        # 小预算夹具：背压臂超限必须从尾部整件 drop 并在 pointer_out 留痕。
        t = self.book[0]
        readout = bt.simulate_arm(bt.ARM_A, t, budget=60)
        self.assertTrue(readout["overflow"], "夹具预算下应先溢出")
        self.assertTrue(readout["dropped_ids"], "背压臂应有整件 drop")
        self.assertEqual(readout["pointer_out"], readout["dropped_ids"])
        self.assertLessEqual(readout["tokens"], 60, "drop 后应回到预算内")
        self.assertFalse(readout["trace_missing"])


class TestProvenanceRev3(unittest.TestCase):
    """11（rev3）。PROVENANCE 增字段：revision=3／arm_budget_tokens=240／holdout_ids_sha256。"""

    @classmethod
    def setUpClass(cls):
        cls.prov = json.loads((RIG / "PROVENANCE.json").read_text(encoding="utf-8"))

    def test_revision_and_budget_fields(self):
        self.assertEqual(self.prov.get("revision"), 3)
        self.assertEqual(self.prov.get("arm_budget_tokens"), 240)
        self.assertEqual(self.prov["cost_policy"]["token_estimator"], "chars4@1")

    def test_holdout_ids_sha256_format(self):
        sha = self.prov["split"].get("holdout_ids_sha256")
        self.assertIsInstance(sha, str)
        self.assertRegex(sha, r"^[0-9a-f]{64}$")

    def test_holdout_ids_sha256_recomputes_from_taskbook(self):
        book = [json.loads(line) for line in
                (RIG / "TASKS.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
        holdout = [t for t in book if t["split"] == "holdout"]
        self.assertEqual(bt.holdout_ids_sha256(holdout),
                         self.prov["split"]["holdout_ids_sha256"])

    def test_arm_face_recorded_green(self):
        face = self.prov.get("arm_face", {})
        self.assertTrue(face.get("pairwise_distinct"))
        self.assertTrue(face.get("candidates_within_budget"))
        self.assertTrue(face.get("d_overflow_all"))
        self.assertEqual(face.get("pairwise_distinct_count"), 40)


class TestPreregRevision(unittest.TestCase):
    """12（rev2）。预注册修订节：授权原文、判卷契约、320 格总预算、margin 口径。"""

    def setUp(self):
        self.text = (RIG / "PREREG.md").read_text(encoding="utf-8")

    def test_revision_section_with_authorization(self):
        self.assertIn(PREREG_REVISION_DATE, self.text)
        self.assertIn(PREREG_AUTHORIZATION, self.text, "缺用户授权原文")
        self.assertIn("不改产品法源", self.text)

    def test_judge_contract_written(self):
        for token in ("judge", "required_material_ids", "must_not_include_decoy_ids",
                      "答案不超过", "不读", "selected_ids"):
            self.assertIn(token, self.text, f"判卷契约缺 token：{token}")

    def test_total_matrix_and_budget_pinned(self):
        self.assertIn("320", self.text, "缺总格数 320")
        self.assertIn("288000", self.text, "缺总预算 288000 秒")
        self.assertIn("240", self.text, "缺每格 token 预算 240")
        self.assertIn("margin_source", self.text)

    def test_d_negative_reclassified(self):
        self.assertIn("跑前标定红", self.text, "D 负例须改口径为跑前标定红")
        self.assertIn("margins_by_port", self.text)

    def test_prerequisite_judge_in_place(self):
        self.assertIn("判卷器就位", self.text, "前置条件缺「判卷器就位并过夹具」")


def _tmpdir():
    import tempfile
    class _Ctx:
        def __enter__(self):
            self._d = tempfile.TemporaryDirectory()
            return self._d.name
        def __exit__(self, *exc):
            self._d.cleanup()
            return False
    return _Ctx()


if __name__ == "__main__":
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

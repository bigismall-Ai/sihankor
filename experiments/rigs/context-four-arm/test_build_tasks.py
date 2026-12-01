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


# 预注册必含七段（缺段即红）。段标题用固定串，便于机械对表。
REQUIRED_PREREG_SECTIONS = (
    "## 一、四臂定义",
    "## 二、主判据",
    "## 三、负例",
    "## 四、成本口径",
    "## 五、停止条件",
    "## 六、防背题措施",
    "## 七、冻结与复算",
)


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
        corpus = bt.load_corpus_texts(bt.DEFAULT_CORPUS_FILES)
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
        verdict = mx.judge_noninferiority(runs, reference_arm="A", margin=0.05)
        self.assertFalse(verdict["arms"]["C"]["noninferior"])
        self.assertTrue(verdict["arms"]["A"]["noninferior"])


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

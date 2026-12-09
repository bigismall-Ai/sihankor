"""冻笔自动拆批循环（exp-freeze-split）考题桩——骨架布景先行（红），施工目标＝全绿。

口径（experiments/exp-freeze-split/SPEC-dispatch.md 定死）：
①切块 ②上限尾并 ③空表 ④顺序保持 ⑤冻笔触发拆批（分组点名＋judge_nodes）
⑥微局空补丁不中断 ⑦补丁累积 ⑧全节点终判 ⑨非冻笔等价 ⑩开关关闭不拆 ⑪判据面三键 ⑫语义卡 pass 累积 ⑬语义卡 fail 打回本叶 ⑭缺席卡照常累积。

循环面考题全部缝在 runnermod.run_real／_judge_model_patch 替身上（零真模型调用）。
python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import test_bench_real as BR          # 夹具族同源复用（mini bank＋迷你靶场＋scorecard）
from bench import bank as bankmod     # noqa: E402
from bench import runner as runnermod  # noqa: E402
from bench.splitter import split_units  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")



class TestSplitUnits(unittest.TestCase):
    """机械拆分器：纯函数、零 LLM、零私设数字。"""

    def test_1_chunk_seven_by_three(self):
        """7 节点 unit=3 → [3,3,1] 三块。"""
        nodes = [f"node-{i}" for i in range(7)]
        self.assertEqual(split_units(nodes, 3, 6),
                         [["node-0", "node-1", "node-2"],
                          ["node-3", "node-4", "node-5"],
                          ["node-6"]])

    def test_2_tail_merge_under_cap(self):
        """块数超上限 → 尾差并进末块（7 节点 unit=2 上限 3 → [2,2,3]）。"""
        nodes = [f"node-{i}" for i in range(7)]
        self.assertEqual(split_units(nodes, 2, 3),
                         [["node-0", "node-1"],
                          ["node-2", "node-3"],
                          ["node-4", "node-5", "node-6"]])

    def test_3_empty_nodes_empty_units(self):
        """空表回空表。"""
        self.assertEqual(split_units([], 3, 6), [])

    def test_4_order_preserved(self):
        """节点顺序保持（拍平后与输入逐项相等）。"""
        nodes = list("abcdef")
        units = split_units(nodes, 2, 5)
        self.assertEqual([n for u in units for n in u], nodes)


def _new_file_diff(name: str, content: str) -> str:
    """一注新文件补丁（git apply 直接可贴——累积考题用）。"""
    return (f"diff --git a/{name} b/{name}\n"
            "new file mode 100644\n"
            "--- /dev/null\n"
            f"+++ b/{name}\n"
            "@@ -0,0 +1 @@\n"
            f"+{content}\n")


class _FakeRun:
    """run_real 替身：按剧本回 outs；记录每次调用的关键字（判点名与 judge_nodes）。"""

    def __init__(self, outs):
        self.outs = list(outs)
        self.calls: list[dict] = []

    def __call__(self, bank, qid, **kw):
        self.calls.append(kw)
        return self.outs.pop(0) if self.outs else {
            "verdict": "fail", "status": "ok", "diff": ""}


class FreezeSplitLoop(BR.BenchRealBase):
    """循环壳：缝在 run_real／_judge_model_patch 替身上验机关（零真模型调用）。

    题面扩成双节点（mini bank 原生单节点拆不出组）——直接改载入后的题面数据
    （dataclass 字段原地改，不碰夹具件本体）。
    """

    def setUp(self):
        super().setUp()
        q = self.bank.question(self.qid)
        js = dict(getattr(q, "judge", None) or {})
        js["fail_to_pass"] = ["node-a", "node-b"]
        q.judge = js

    def _nodes(self) -> list[str]:
        q = self.bank.question(self.qid)
        js = getattr(q, "judge", None)
        if js is None and isinstance(q, dict):
            js = q.get("judge") or {}
        return [str(n) for n in ((js or {}).get("fail_to_pass") or [])]

    def _patch(self, name: str, content: str) -> str:
        p = self.tmp / f"{name}.patch"
        p.write_text(_new_file_diff(name, content), encoding="utf-8")
        return str(p)

    def test_5_freeze_triggers_units_in_order(self):
        """首局空补丁（冻笔）→ 按组逐局派工：extra_task 带分组点名＋judge_nodes=本组。"""
        nodes = self._nodes()
        units = split_units(nodes, 1, 6)          # 每组 1 节点，组数受上限收
        fake = _FakeRun([{"verdict": "fail", "status": "ok", "diff": ""}] * 20)
        orig = runnermod.run_real
        runnermod.run_real = fake
        try:
            out = runnermod.run_real_freeze_split(
                self.bank, self.qid, provider="scripted-writer",
                split=True, unit_max_nodes=1, max_units=6)
        finally:
            runnermod.run_real = orig
        self.assertEqual(len(fake.calls), 1 + len(units),
                         f"应 1 首局＋{len(units)} 微局，实得 {len(fake.calls)}")
        for i, kw in enumerate(fake.calls[1:]):
            self.assertIn("【拆批局", str(kw.get("extra_task")))
            self.assertIn(units[i][0], str(kw.get("extra_task")))
            self.assertEqual(list(kw.get("judge_nodes") or []), units[i])
        self.assertTrue(out.get("split"))

    def test_6_empty_unit_does_not_stop(self):
        """微局空补丁＝记零产、继续下局（流水不中断）。"""
        fake = _FakeRun([
            {"verdict": "fail", "status": "ok", "diff": ""},              # 首局冻笔
            {"verdict": "fail", "status": "ok", "diff": ""},              # 微局 1 零产
            {"verdict": "fail", "status": "ok",
             "diff": self._patch("note_keep", "kept")},                   # 微局 2 有产
        ])
        orig = runnermod.run_real
        runnermod.run_real = fake
        try:
            runnermod.run_real_freeze_split(
                self.bank, self.qid, provider="scripted-writer",
                split=True, unit_max_nodes=1, max_units=6)
        finally:
            runnermod.run_real = orig
        self.assertGreaterEqual(len(fake.calls), 3, "微局 1 零产不得中断流水")

    def test_7_unit_patches_accumulate(self):
        """微局补丁逐局 apply 进靶场仓（base 逐局增长）。"""
        fake = _FakeRun([
            {"verdict": "fail", "status": "ok", "diff": ""},
            {"verdict": "fail", "status": "ok",
             "diff": self._patch("note_a.txt", "unit-a")},
            {"verdict": "fail", "status": "ok",
             "diff": self._patch("note_b.txt", "unit-b")},
        ])
        orig = runnermod.run_real
        runnermod.run_real = fake
        try:
            runnermod.run_real_freeze_split(
                self.bank, self.qid, provider="scripted-writer",
                split=True, unit_max_nodes=1, max_units=6)
        finally:
            runnermod.run_real = orig
        self.assertTrue((self.repo / "note_a.txt").is_file(), "微局 1 补丁未累积")
        self.assertTrue((self.repo / "note_b.txt").is_file(), "微局 2 补丁未累积")


    def test_12_semantic_card_pass_accumulates(self):
        """语义改动卡 pass → 照常累积（再过一遍只加对照不夺权）。"""
        import json as _json

        def _fake_recheck(step_report, diff_summary, acceptance_cmd, nodes, *, seat=None):
            return {"claims_changed": [], "verdict_per_node": {},
                    "leftover": [], "pass": True}

        fake = _FakeRun([
            {"verdict": "fail", "status": "ok", "diff": ""},
            {"verdict": "fail", "status": "ok",
             "diff": self._patch("note_sem_a.txt", "sem-a")},
        ])
        orig_run, orig_recheck = runnermod.run_real, runnermod.recheck_step
        runnermod.run_real, runnermod.recheck_step = fake, _fake_recheck
        try:
            runnermod.run_real_freeze_split(
                self.bank, self.qid, provider="scripted-writer",
                split=True, unit_max_nodes=1, max_units=6)
        finally:
            runnermod.run_real, runnermod.recheck_step = orig_run, orig_recheck
        self.assertTrue((self.repo / "note_sem_a.txt").is_file(), "卡 pass 应照常累积")

    def test_13_semantic_card_fail_rejects_unit(self):
        """语义改动卡 fail → 打回本叶不累积、流水继续下叶。"""
        calls = {"n": 0}

        def _fake_recheck(step_report, diff_summary, acceptance_cmd, nodes, *, seat=None):
            calls["n"] += 1
            return {"claims_changed": [], "verdict_per_node": {},
                    "leftover": ["宣称改了但 diff 无据"], "pass": calls["n"] > 1}

        fake = _FakeRun([
            {"verdict": "fail", "status": "ok", "diff": ""},
            {"verdict": "fail", "status": "ok",
             "diff": self._patch("note_rej.txt", "rejected")},
            {"verdict": "fail", "status": "ok",
             "diff": self._patch("note_ok.txt", "kept")},
        ])
        orig_run, orig_recheck = runnermod.run_real, runnermod.recheck_step
        runnermod.run_real, runnermod.recheck_step = fake, _fake_recheck
        try:
            runnermod.run_real_freeze_split(
                self.bank, self.qid, provider="scripted-writer",
                split=True, unit_max_nodes=1, max_units=6)
        finally:
            runnermod.run_real, runnermod.recheck_step = orig_run, orig_recheck
        self.assertFalse((self.repo / "note_rej.txt").is_file(),
                         "卡 fail 的微局不得累积")
        self.assertTrue((self.repo / "note_ok.txt").is_file(),
                        "卡 fail 只打回本叶，流水继续下叶")

    def test_14_semantic_gate_absent_accumulates(self):
        """对照缺席卡（gate_absent）→ 照常累积（机械判卷说了算）。"""
        def _fake_recheck(step_report, diff_summary, acceptance_cmd, nodes, *, seat=None):
            return {"pass": True, "gate_absent": True}

        fake = _FakeRun([
            {"verdict": "fail", "status": "ok", "diff": ""},
            {"verdict": "fail", "status": "ok",
             "diff": self._patch("note_absent.txt", "absent-gate")},
        ])
        orig_run, orig_recheck = runnermod.run_real, runnermod.recheck_step
        runnermod.run_real, runnermod.recheck_step = fake, _fake_recheck
        try:
            runnermod.run_real_freeze_split(
                self.bank, self.qid, provider="scripted-writer",
                split=True, unit_max_nodes=1, max_units=6)
        finally:
            runnermod.run_real, runnermod.recheck_step = orig_run, orig_recheck
        self.assertTrue((self.repo / "note_absent.txt").is_file(), "缺席卡照常累积")


    def test_8_final_full_node_judgement(self):
        """全部微局完 → 按全节点终判一行（终判 verdict 决定返回值）。"""
        fake = _FakeRun([
            {"verdict": "fail", "status": "ok", "diff": ""},
            {"verdict": "fail", "status": "ok",
             "diff": self._patch("note_final_a", "fin-a")},
            {"verdict": "fail", "status": "ok",
             "diff": self._patch("note_final_b", "fin-b")},
        ])
        judge_calls = []

        def _fake_judge(*a, **k):
            judge_calls.append(k)
            return "pass", "全节点终判替身", [], None

        orig_run, orig_judge = runnermod.run_real, runnermod._judge_model_patch
        runnermod.run_real, runnermod._judge_model_patch = fake, _fake_judge
        try:
            out = runnermod.run_real_freeze_split(
                self.bank, self.qid, provider="scripted-writer",
                split=True, unit_max_nodes=1, max_units=6)
        finally:
            runnermod.run_real, runnermod._judge_model_patch = orig_run, orig_judge
        self.assertEqual(out.get("verdict"), "pass", "终判替身 pass 须如实返回")
        self.assertTrue(judge_calls, "终判须真走判卷机器（全节点）")

    def test_9_no_freeze_is_iterative_equivalent(self):
        """首局 pass → 不拆批：run_real 恰一次、返回即该局、终判机器零调用。"""
        fake = _FakeRun([{"verdict": "pass", "status": "ok", "diff": ""}])
        judge_calls = []

        def _fake_judge(*a, **k):
            judge_calls.append(k)
            return "pass", "不该被调", [], None

        orig_run, orig_judge = runnermod.run_real, runnermod._judge_model_patch
        runnermod.run_real, runnermod._judge_model_patch = fake, _fake_judge
        try:
            out = runnermod.run_real_freeze_split(
                self.bank, self.qid, provider="scripted-writer",
                split=True, unit_max_nodes=1, max_units=6)
        finally:
            runnermod.run_real, runnermod._judge_model_patch = orig_run, orig_judge
        self.assertEqual(len(fake.calls), 1)
        self.assertEqual(out.get("verdict"), "pass")
        self.assertFalse(out.get("split"))
        self.assertEqual(judge_calls, [])

    def test_10_switch_off_does_not_split(self):
        """开关关闭（split=False）→ 首局空补丁照旧如实停（不拆批）。"""
        fake = _FakeRun([{"verdict": "fail", "status": "ok", "diff": ""}])
        orig = runnermod.run_real
        runnermod.run_real = fake
        try:
            out = runnermod.run_real_freeze_split(
                self.bank, self.qid, provider="scripted-writer",
                split=False, unit_max_nodes=1, max_units=6)
        finally:
            runnermod.run_real = orig
        self.assertEqual(len(fake.calls), 1)
        self.assertEqual(out.get("verdict"), "fail")
        self.assertFalse(out.get("split"))


class BankPlate(BR.BenchRealBase):
    """判据面：三键住真册 bank.toml [run]（缺省值如设计——数据件是唯一出处）。"""

    def test_11_plate_keys(self):
        caps = getattr(bankmod.load_bank(REPO / "runtime" / "bench" / "bank.toml"),
                       "run", {}) or {}
        self.assertEqual(caps.get("freeze_split"), False)
        self.assertEqual(caps.get("freeze_split_unit_nodes"), 3)
        self.assertEqual(caps.get("freeze_split_max_units"), 6)




class IntentLoopPlateAndRounds(FreezeSplitLoop):
    """意图循环判据面（三键住真册）＋门次消费器（打回重跑真生效）。"""

    def test_15_intent_plate_keys(self):
        """三键住真册 bank.toml [run]：seat 空串＝缺席／gate_rounds 1／fallback True。"""
        caps = getattr(bankmod.load_bank(REPO / "runtime" / "bench" / "bank.toml"),
                       "run", {}) or {}
        self.assertEqual(caps.get("intent_loop_seat"), "")
        self.assertEqual(caps.get("intent_loop_gate_rounds"), 1)
        self.assertEqual(caps.get("intent_loop_fallback"), True)

    def test_16_gate_rounds_retry_consumed(self):
        """gate_rounds=2：卡 fail 打回重跑本叶，重跑局卡 pass → 累积（消费器真消费）。"""
        gate_calls = {"n": 0}

        def _fake_recheck(step_report, diff_summary, acceptance_cmd, nodes, *, seat=None):
            gate_calls["n"] += 1
            return {"claims_changed": [], "verdict_per_node": {},
                    "leftover": ["宣称改了但 diff 无据"], "pass": gate_calls["n"] > 1}

        fake = _FakeRun([
            {"verdict": "fail", "status": "ok", "diff": ""},                 # 首局冻笔
            {"verdict": "fail", "status": "ok",
             "diff": self._patch("note_g1.txt", "g1")},                      # 叶1 第 1 局（卡 fail）
            {"verdict": "fail", "status": "ok",
             "diff": self._patch("note_g1.txt", "g2")},                      # 叶1 打回重跑（卡 pass）
        ])
        orig_run, orig_recheck = runnermod.run_real, runnermod.recheck_step
        runnermod.run_real, runnermod.recheck_step = fake, _fake_recheck
        try:
            out = runnermod.run_real_freeze_split(
                self.bank, self.qid, provider="scripted-writer",
                split=True, unit_max_nodes=1, max_units=6, gate_rounds=2)
        finally:
            runnermod.run_real, runnermod.recheck_step = orig_run, orig_recheck
        self.assertTrue((self.repo / "note_g1.txt").is_file(), "打回重跑卡 pass 应累积")
        self.assertEqual(gate_calls["n"], 2, "门次消费器应真消费 gate_rounds")
        units = out.get("unit_records") or []
        self.assertTrue(any(u.get("outcome") == "semantic_reject" for u in units),
                        "打回局应如实记 semantic_reject 行")


if __name__ == "__main__":
    unittest.main()

"""意图拆解席适配层（exp-intent-loop）考题桩——骨架布景先行（红），施工目标＝全绿。

口径（experiments/exp-intent-loop/SPEC-dispatch.md 定死）：
①入口合规叶组 ②越形回退机械 ③缺席回退机械 ④再过形合格卡 ⑤再过形越形抛红
⑥输入红线（签名只收人话/LLM 内容/验收节点三源）⑦内置适配器工厂缺席即抛。
考题面全部夹具化（fake seat 注入，零真模型调用）。
python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import inspect
import json
import unittest

from bench import splitter as splitmod
from bench.intent_seat import (
    IntentSeatError, decompose_entry, make_builtin_seat, recheck_step,
)

NODES = [f"node-{i}" for i in range(4)]

GOOD_LEAVES = [
    {"leaf_id": "leaf-1", "nodes": ["node-0", "node-1"],
     "acceptance_cmd": "python3 -m pytest tests/test_x.py::test_a",
     "rationale": "两节点同域，一组施工"},
    {"leaf_id": "leaf-2", "nodes": ["node-2", "node-3"],
     "acceptance_cmd": "python3 -m pytest tests/test_x.py::test_b",
     "rationale": "另一域独立验收"},
]


def _seat_from(payload):
    """夹具席：任意 payload → 回 JSON 原文的可调用。"""

    class _S:
        def __call__(self, request):
            return json.dumps(payload, ensure_ascii=False)

    return _S()


GOOD_CARD = {"claims_changed": ["calc.py"],
             "verdict_per_node": {"node-a": "符合", "node-b": "符合"},
             "leftover": [], "pass": True}


class TestDecomposeEntry(unittest.TestCase):
    """入口形：人话＋验收节点 → 意图叶组；越形/缺席回退机械。"""

    def test_1_good_leaves(self):
        """合规叶组原样返回：结构齐＋nodes 并集恰为全节点＋fallback=False。"""
        out = decompose_entry("任务文（人话）", NODES,
                              seat=_seat_from({"leaves": GOOD_LEAVES}))
        self.assertFalse(out["fallback"])
        self.assertEqual(out["leaves"], GOOD_LEAVES)
        merged = [n for leaf in out["leaves"] for n in leaf["nodes"]]
        self.assertEqual(sorted(merged), sorted(NODES))

    def test_2_malformed_falls_back_to_mechanical(self):
        """越形（叶缺 acceptance_cmd）→ IntentSeatError 被回退：fallback=True、
        leaves＝机械切块（与 splitter.split_units 同构）。"""
        bad = [{"leaf_id": "leaf-1", "nodes": NODES}]      # 缺 acceptance_cmd
        out = decompose_entry("任务文", NODES,
                              seat=_seat_from({"leaves": bad}),
                              unit_max_nodes=2)
        self.assertTrue(out["fallback"])
        self.assertEqual(out["leaves"], splitmod.split_units(NODES, 2, 6))
        for leaf in out["leaves"]:
            self.assertEqual(leaf.get("acceptance_cmd", ""), "")

    def test_3_seat_absent_falls_back(self):
        """拆解席缺席（seat=None）→ 机械回退（增强缺席不瘫痪）。"""
        out = decompose_entry("任务文", NODES, seat=None, unit_max_nodes=2)
        self.assertTrue(out["fallback"])
        self.assertEqual(len(out["leaves"]),
                         len(splitmod.split_units(NODES, 2, 6)))

    def test_4_non_json_falls_back(self):
        """席回非 JSON → 回退机械（不许编造）。"""
        class _S:
            def __call__(self, request):
                return "我觉得应该这么拆（非 JSON 散文）"
        out = decompose_entry("任务文", NODES, seat=_S())
        self.assertTrue(out["fallback"])


class TestRecheckStep(unittest.TestCase):
    """再过形：本局输出＋diff 概要＋本叶验收 → 改动卡。"""

    def test_5_good_card(self):
        """合规改动卡原样返回：verdict_per_node 在场。"""
        card = recheck_step("本局改了 calc.py", "diff：calc.py ±3 行",
                            "python3 -m pytest tests/test_x.py::test_a",
                            ["node-a", "node-b"],
                            seat=_seat_from(GOOD_CARD))
        self.assertTrue(card["pass"])
        self.assertEqual(card["verdict_per_node"]["node-a"], "符合")

    def test_6_malformed_card_raises(self):
        """越形改动卡（缺 verdict_per_node）→ IntentSeatError（调用方打回本叶）。"""
        bad = {"claims_changed": ["calc.py"], "pass": True}
        with self.assertRaises(IntentSeatError):
            recheck_step("本局报告", "diff 概要", "验收命令",
                         ["node-a"], seat=_seat_from(bad))

    def test_7_seat_absent_gate_card(self):
        """对照缺席（seat=None）→ pass=True 缺席卡带 gate_absent=True
        （机械判卷说了算，如实记缺席，不静默冒充）。"""
        card = recheck_step("本局报告", "diff 概要", "验收命令",
                            ["node-a"], seat=None)
        self.assertTrue(card["pass"])
        self.assertTrue(card.get("gate_absent"))


class TestInputRedLine(unittest.TestCase):
    """⑥输入红线：公共入口签名只收「人话＋LLM 内容＋验收节点」三源
    （裁定原话——除此之外零输入，防过拟合的结构保证）。"""

    def test_entry_signature_sources_only(self):
        sig = inspect.signature(decompose_entry)
        allowed = {"task_text", "nodes", "seat", "unit_max_nodes"}
        self.assertTrue(set(sig.parameters) <= allowed,
                        f"入口签名越红线：{set(sig.parameters) - allowed}")

    def test_recheck_signature_sources_only(self):
        sig = inspect.signature(recheck_step)
        allowed = {"step_report", "diff_summary", "acceptance_cmd",
                   "nodes", "seat"}
        self.assertTrue(set(sig.parameters) <= allowed,
                        f"再过签名越红线：{set(sig.parameters) - allowed}")

    def test_builtin_factory_absent_provider_raises(self):
        """内置适配器工厂：provider 名不存在 → IntentSeatError（调用方回退机械）。"""
        with self.assertRaises(IntentSeatError):
            make_builtin_seat("no-such-provider")


if __name__ == "__main__":
    unittest.main()

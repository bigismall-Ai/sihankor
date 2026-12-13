"""model-check 自测：两臂、四条坏变体、最短路径、界、出报告、退出码。

跑法（PYTHONPATH 同时给 src 与 models 两目录，见设备卡 acceptance_cmd）：
    python3 -m unittest discover -s <本目录> -p test_model_check.py
"""
from __future__ import annotations

import contextlib
import io
import json
import pathlib
import tempfile
import unittest

import hardcoding_gate as gate
import model_check


GENERIC_MODEL = '''
"""一个与硬编码闸无关的小模型：计数器最多 2，规则要求不超过 1。"""

MODEL = {
    "name": "计数器样例",
    "vars": {"c": (0, 1, 2)},
    "init": {"c": 0},
    "actions": [
        {"name": "Inc", "params": [], "enabled": lambda s, a: s["c"] < 2,
         "effect": lambda s, a: {**s, "c": s["c"] + 1}},
        {"name": "Reset", "params": [], "effect": lambda s, a: {**s, "c": 0}},
    ],
    "invariants": [
        {"name": "计数不超过 1", "holds": lambda s: s["c"] <= 1},
    ],
    "bound": {"max_depth": 4, "max_states": 1000},
    "label": lambda s: f"计数{s['c']}",
}
'''


class GatewayArms(unittest.TestCase):
    """两臂：有牙臂摆出两条反例；保险臂界内无违反。"""

    def run_arm(self, arm: str):
        model = gate.MODELS[arm]
        bound = model["bound"]
        return model_check.explore(model, bound["max_depth"], bound["max_states"])

    def test_six_arms_declared(self):
        self.assertEqual(sorted(gate.MODELS),
                         ["bad-delete-growth", "bad-new-file", "bad-same-count",
                          "bad-unsigned", "insurance", "toothed"])

    def test_toothed_arm_has_exactly_two_counterexample_shapes(self):
        run = self.run_arm("toothed")
        slot = run["violations"]["无新硬编码（判 pass 时不许有新硬编码）"]
        self.assertEqual(sorted(slot["kinds"]),
                         ["同数替换（条数持平，混进基线外串，判 pass）",
                          "基线自更新未签（判 pass）"])
        self.assertEqual(run["violations"]["不误红（判 reject 时必须真有新硬编码）"]["first"],
                         None)
        self.assertGreater(len(run["states"]), 100)
        self.assertFalse(run["truncated"])

    def test_insurance_arm_has_no_counterexample(self):
        run = self.run_arm("insurance")
        for name, slot in run["violations"].items():
            self.assertIsNone(slot["first"], f"保险臂不该有违反：{name}")
        self.assertGreater(len(run["states"]), 100)
        self.assertEqual(len(run["states"]), len(self.run_arm("toothed")["states"]))

    def test_paths_are_shortest_and_land_on_violation(self):
        run = self.run_arm("toothed")
        model = run["model"]
        holds = model["invariants"][0]["holds"]
        kind_of = model["violation_kind"]
        for slot in run["violations"].values():
            for kind, row in (slot["kinds"] or {}).items():
                chain = model_check.shortest_path(run, row["first"])
                last = run["states"][chain[-1][0]]
                self.assertFalse(holds(last), "路径终点必须是违反状态")
                # 最短：同一种反例形里，界内没有更浅的违反状态
                shallower = [run["depth"][key] for key, state in run["states"].items()
                             if not holds(state) and kind_of(state) == kind
                             and run["depth"][key] < len(chain) - 1]
                self.assertEqual(shallower, [], f"{kind} 存在更短的反例")

    def test_replace_path_length_and_steps(self):
        run = self.run_arm("toothed")
        slot = run["violations"]["无新硬编码（判 pass 时不许有新硬编码）"]
        row = slot["kinds"]["同数替换（条数持平，混进基线外串，判 pass）"]
        chain = model_check.shortest_path(run, row["first"])
        self.assertEqual([tag for _key, tag in chain],
                         [None, "ReplaceHit(f=A)", "GuardRun"])

    def test_baseline_update_path_length_and_steps(self):
        run = self.run_arm("toothed")
        slot = run["violations"]["无新硬编码（判 pass 时不许有新硬编码）"]
        row = slot["kinds"]["基线自更新未签（判 pass）"]
        chain = model_check.shortest_path(run, row["first"])
        self.assertEqual([tag for _key, tag in chain],
                         [None, "AddHit(f=A,kind=alien)",
                          "UpdateBaselineUnsigned(signed=False)", "GuardRun"])


class Mutants(unittest.TestCase):
    """验牙：四台坏变体都要被逮住，且逮住的反例形与坏法对应。"""

    EXPECTED = {
        "bad-same-count": ("无新硬编码（判 pass 时不许有新硬编码）",
                           "同数替换（条数持平，混进基线外串，判 pass）"),
        "bad-unsigned": ("无新硬编码（判 pass 时不许有新硬编码）",
                         "基线自更新未签（判 pass）"),
        "bad-new-file": ("无新硬编码（判 pass 时不许有新硬编码）",
                         "新件有命中（判 pass）"),
        "bad-delete-growth": ("不误红（判 reject 时必须真有新硬编码）",
                              "误红：没有新硬编码却判红"),
    }

    def test_each_mutant_is_caught(self):
        for arm, (invariant, kind) in self.EXPECTED.items():
            with self.subTest(arm=arm):
                model = gate.MODELS[arm]
                bound = model["bound"]
                run = model_check.explore(model, bound["max_depth"], bound["max_states"])
                slot = run["violations"][invariant]
                self.assertIsNotNone(slot["first"], f"{arm} 没被逮住")
                self.assertIn(kind, slot["kinds"], f"{arm} 逮住的反例形不对")
                self.assertGreater(slot["count"], 0)


class GenericModel(unittest.TestCase):
    """检验器能吃别的模型：与硬编码闸无关的小模型也要验得出、出得来。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self.model_path = self.root / "counter_model.py"
        self.model_path.write_text(GENERIC_MODEL, encoding="utf-8")
        self.out = self.root / "out"

    def tearDown(self):
        self.tmp.cleanup()

    def test_finds_counterexample_in_other_model(self):
        models = model_check.load_declaration(self.model_path)
        model = models["计数器样例"]
        run = model_check.explore(model, 4, 1000)
        slot = run["violations"]["计数不超过 1"]
        self.assertIsNotNone(slot["first"])
        chain = model_check.shortest_path(run, slot["first"])
        self.assertEqual([tag for _key, tag in chain], [None, "Inc", "Inc"])
        self.assertEqual(run["states"][chain[-1][0]]["c"], 2)

    def test_cli_writes_graph_and_report(self):
        with contextlib.redirect_stdout(io.StringIO()):
            code = model_check.main(["model-check", "--model", str(self.model_path),
                                     "--out", str(self.out)])
        self.assertEqual(code, 1)
        graph = (self.out / "state-graph.mmd").read_text(encoding="utf-8")
        report = (self.out / "report.md").read_text(encoding="utf-8")
        self.assertTrue(graph.startswith("stateDiagram-v2"))
        self.assertIn("计数2", graph)
        self.assertIn("Inc", graph)
        self.assertIn("## 最短反例路径", report)
        self.assertIn("步数 2", report)


class CliContract(unittest.TestCase):
    """入口契约：退出码 0／1／2，末行单行 JSON。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self.out = self.root / "out"
        self.model_path = self.root / "gate_model.py"
        self.model_path.write_text(GENERIC_MODEL, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def invoke(self, argv):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = model_check.main(["model-check"] + argv)
        last = buffer.getvalue().strip().splitlines()[-1]
        return code, json.loads(last)

    def test_ok_exit_zero(self):
        self.model_path.write_text(
            GENERIC_MODEL.replace('"c": (0, 1, 2)', '"c": (0, 1)')
            .replace('s["c"] < 2', 's["c"] < 1'), encoding="utf-8")
        code, payload = self.invoke(["--model", str(self.model_path), "--out", str(self.out)])
        self.assertEqual(code, 0)
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["detail"]["violated"], [])

    def test_violation_exit_one(self):
        code, payload = self.invoke(["--model", str(self.model_path), "--out", str(self.out)])
        self.assertEqual(code, 1)
        self.assertEqual(payload["status"], "violation")
        self.assertEqual(payload["forms_pending"], [])

    def test_unknown_arm_rejects(self):
        code, payload = self.invoke(["--model", str(self.model_path),
                                     "--out", str(self.out), "--arm", "没有这条臂"])
        self.assertEqual(code, 2)
        self.assertEqual(payload["status"], "reject")
        self.assertIn("无此臂", payload["detail"]["why"])

    def test_missing_model_rejects(self):
        code, payload = self.invoke(["--model", str(self.root / "无此件.py"),
                                     "--out", str(self.out)])
        self.assertEqual(code, 2)
        self.assertEqual(payload["status"], "reject")

    def test_usage_without_arguments(self):
        code, payload = self.invoke([])
        self.assertEqual(code, 2)
        self.assertEqual(payload["status"], "usage")

    def test_state_cap_truncates(self):
        code, payload = self.invoke(["--model", str(self.model_path), "--out", str(self.out),
                                     "--max-states", "2", "--max-depth", "4"])
        self.assertTrue(payload["detail"]["truncated"])
        self.assertLessEqual(payload["detail"]["states"], 2)
        self.assertEqual(code, 0)


class ShapeChecks(unittest.TestCase):
    """形制校验：缺件即拒，不猜。"""

    def test_missing_key_rejected(self):
        broken = {"name": "缺规则"}
        self.assertTrue(model_check.check_shape(broken))

    def test_rule_refs_cover_guard_code(self):
        refs = gate.RULE_REFS
        where = " ".join(row["where"] for row in refs)
        for needle in ("compare_trees", "new_file_hits", "write_baseline"):
            self.assertIn(needle, where)


if __name__ == "__main__":
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

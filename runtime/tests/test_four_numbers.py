"""P6-B 四数报账（four-numbers）· 考题面。

考题四型（每型红得起来——断言「数对不上就红」，不是「跑过就算」）：
  ① 双向见证负例：只有正例的假公式目录（内存料）不进计数；
  ② 负例自证入口：`four_numbers --selftest` 退出 0 且两条自证都 PASS；
  ③ 现算对表：`--md` 与末行 JSON 同源，形状／双向见证与独立扫源一致；
  ④ 四数口径：第四数拆两档——公式级只认「证书带链接件且语句与公式对上」；
     只有定理名＋证明的证书算模型级；引了已证公理但无自身定理的假公式两档都不算。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tomllib
import unittest
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import four_numbers as fn  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)


def _run(*args: str) -> tuple[int, list[str]]:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(PATHS.get("toolkit_devices")) + os.pathsep + env.get("PYTHONPATH", "")
    proc = subprocess.run([sys.executable, str(PATHS.get("file_py_four_numbers_py")), *args],
                          cwd=str(REPO), capture_output=True, text=True, timeout=600,
                          env=env)
    return proc.returncode, (proc.stdout + proc.stderr).strip().splitlines()


def _json_tail(lines: list[str]) -> dict:
    for line in reversed(lines):
        if line.startswith("{"):
            return json.loads(line)
    raise AssertionError("末行没有 JSON")


class WitnessNegative(unittest.TestCase):
    def test_positive_only_fake_dir_not_counted(self):
        fake = [{"id": "F-1", "fact": "FAKE-ONLY-POS", "expected": True},
                {"id": "F-2", "fact": "FAKE-BOTH", "expected": True},
                {"id": "F-3", "fact": "FAKE-BOTH", "expected": False}]
        stats = fn.witness_stats(fake)
        self.assertNotIn("FAKE-ONLY-POS", stats["both_ids"])
        self.assertIn("FAKE-BOTH", stats["both_ids"])
        self.assertEqual(stats["positive_only"], ["FAKE-ONLY-POS"])


class FormulaTheoremNegative(unittest.TestCase):
    def test_proved_axioms_do_not_make_a_formula_a_theorem(self):
        formulas = [{"fact_id": "FAKE-ASSUMED-ONLY", "axiom_context": ["AX-OK"]}]
        result = fn.classify_formulas(formulas, {"AX-OK"}, {}, set())
        self.assertEqual(result["base_covered"], ["FAKE-ASSUMED-ONLY"])
        self.assertEqual(result["formula_level"], set())
        self.assertEqual(result["model_level"], set())

    def test_no_link_is_model_level_not_formula_level(self):
        formulas = [{"fact_id": "FAKE-MODEL", "axiom_context": []}]
        scopes = {"FAKE-MODEL": {"scope": "model"}}
        result = fn.classify_formulas(formulas, set(), scopes, set())
        self.assertEqual(result["model_level"], {"FAKE-MODEL"})
        self.assertEqual(result["formula_level"], set())

    def test_broken_link_counts_in_neither_tier(self):
        formulas = [{"fact_id": "FAKE-BROKEN", "axiom_context": []}]
        scopes = {"FAKE-BROKEN": {"scope": "broken"}}
        result = fn.classify_formulas(formulas, set(), scopes, set())
        self.assertEqual(result["broken"], {"FAKE-BROKEN"})
        self.assertEqual(result["formula_level"], set())
        self.assertEqual(result["model_level"], set())


class SelftestCli(unittest.TestCase):
    def test_selftest_exit_zero_and_both_pass(self):
        code, lines = _run("--selftest")
        self.assertEqual(code, 0, "\n".join(lines))
        payload = _json_tail(lines)
        self.assertEqual(payload["status"], "ok")
        checks = payload["detail"]["selftest"]
        self.assertEqual(len(checks), 5)
        self.assertTrue(all(check["ok"] for check in checks))


class LiveReport(unittest.TestCase):
    def test_md_and_json_share_same_numbers(self):
        code, lines = _run("--md")
        self.assertEqual(code, 0, "\n".join(lines))
        payload = _json_tail(lines)
        detail = payload["detail"]

        formulas = 0
        for path in sorted((PATHS.path("core_mathematical_model")).glob("*.toml")):
            formulas += len(tomllib.loads(path.read_text(encoding="utf-8")).get("formula", []))
        both: dict[str, set[bool]] = defaultdict(set)
        for path in sorted((PATHS.path("witness_fixtures")).glob("*.toml")):
            for case in tomllib.loads(path.read_text(encoding="utf-8")).get("case", []):
                both[case["fact"]].add(bool(case["expected"]))
        double = sum(1 for expected in both.values() if expected == {True, False})

        self.assertEqual(detail["shape"]["formulas"], formulas)
        self.assertEqual(detail["shape"]["green_formulas"], formulas)
        self.assertEqual(detail["witness"]["facts"], formulas)
        self.assertEqual(detail["witness"]["both"], double)
        self.assertEqual(detail["derive"]["red"], 0)
        self.assertEqual(sum(detail["proof"]["tiers"].values()), detail["proof"]["axioms"])
        self.assertGreaterEqual(detail["proof"]["axiom_base"]["covered"],
                                detail["proof"]["formula_theorems"]["model"])

        table = "\n".join(lines[:-1])
        self.assertIn("## 四数报账", table)
        self.assertIn(f"{detail['shape']['green_formulas']}/{detail['shape']['formulas']}", table)
        self.assertIn(f"{detail['witness']['both']}/{detail['witness']['facts']}", table)
        self.assertIn(str(detail["derive"]["edges"]), table)
        self.assertIn("| 公式级有定理 |", table)
        self.assertIn("| 模型级定理 |", table)
        self.assertIn(f"{detail['proof']['formula_theorems']['formula']}/"
                      f"{detail['proof']['formulas']}", table)
        self.assertIn(f"{detail['proof']['formula_theorems']['model']}/"
                      f"{detail['proof']['formulas']}", table)
        self.assertIn("公理底座齐全 {}/".format(detail["proof"]["axiom_base"]["covered"]),
                      table)
        self.assertIn("不等于公式成立", table)


if __name__ == "__main__":
    unittest.main()

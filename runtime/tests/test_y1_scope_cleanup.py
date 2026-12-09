#!/usr/bin/env python3
"""Y1 作用域清理回归考题：固定常量不可换绑、参数按公式限定、两处改名落地。

跑法：
  python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import re
import sys
import tomllib
import unittest
from pathlib import Path


import lean_sketch as ls  # noqa: E402
import witness as wit  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")
NEGATIVE_DIR = PATHS.get("toolkit_devices") / "py" / "type_negatives" / "py" / "type_negatives" / "constants"

CONSTANT_NAMES = (
    "pass", "fail", "unknown", "real", "audit", "control", "calibration",
    "deny", "ask", "allow", "artifact_types", "sign_policy_set", "forms",
    "scopes", "pre_approval_ports",
)


class TestY1ScopeCleanup(unittest.TestCase):
    def test_fixed_constants_have_negative_and_reject_rebinding(self) -> None:
        constants = wit.load_constants()
        for name in CONSTANT_NAMES:
            with self.subTest(constant=name):
                self.assertIn(name, constants)
                path = NEGATIVE_DIR / f"{name}.toml"
                self.assertTrue(path.is_file(), f"缺 {name} 的换绑负例")
                with self.assertRaises(wit.EvalError):
                    wit.load_cases(path, constants)

    def test_scoped_freevars_do_not_leak_across_books(self) -> None:
        registry = ls.load_free_var_types(ls.load_sorts())
        self.assertIn("B", registry.for_fact("ONT-26"))
        self.assertNotIn("B", registry.for_fact("EVC-07"))
        self.assertIn("K", registry.for_fact("INT-02"))
        self.assertNotIn("K", registry.for_fact("MEM-02"))
        self.assertIn("S", registry.for_fact("INT-09"))
        self.assertIn("S", registry.for_fact("INT-10"))
        self.assertIn("S", registry.for_fact("INT-12"))
        for name in ("A", "B", "K", "S", "call_state_set", "GC", "impl_min", "impl_max"):
            self.assertNotIn(name, registry)

    def test_renamed_variables_are_in_formulas(self) -> None:
        agent = tomllib.loads((REPO / "core/mathematical-model/agent-runtime.toml").read_text())
        memory = tomllib.loads((REPO / "core/mathematical-model/memory.toml").read_text())
        agt40 = next(f["expression"] for f in agent["formula"] if f["fact_id"] == "AGT-40")
        mem08 = next(f["expression"] for f in memory["formula"] if f["fact_id"] == "MEM-08")
        self.assertIn("b_id", agt40)
        self.assertIn("b_content", agt40)
        self.assertNotIn("score(b)", agt40)
        self.assertIn("multiplier", mem08)
        self.assertNotRegex(mem08, r"req_count\(q\) \* m(?![A-Za-z_])")


if __name__ == "__main__":
    unittest.main()

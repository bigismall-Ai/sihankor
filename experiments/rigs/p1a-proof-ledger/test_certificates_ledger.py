#!/usr/bin/env python3
"""P1-A 证明账本批考题：证书门新增三查的机械验收面。

覆盖（先红后绿口径）：
  · #print axioms 解析：零依赖行／有依赖行认得，认不出的行记 bad（不猜、不默认空集）；
    证明文件列了而输出没有 → collect_axioms_used 记 unparsed 且出问题（闸可杀）。
  · sorry 禁令：临时 Lean 文件造 `by sorry` / `by admit` 必红；合法符号名
    `intent.judge.admit`、`admitFoo`、`admit'` 与注释／字符串／嵌套块注释内的
    sorry／admit 必绿。
  · 红因分离：工具链缺件记 env_missing（detail 明标环境缺件），`false` 记 check_failed。
  · TSV 渲染：零依赖写 '-'、解析不到写 unparsed。
  · 仓内现状：core/law/axioms/*.lean 与 generated/lean/*.lean 零 sorry/admit 关键字。

跑法（仓根）：
  python3 -m unittest discover -s experiments/rigs/p1a-proof-ledger -p "test_certificates_ledger.py"
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "py"))
import certificates as certs  # noqa: E402


class SorryBanTest(unittest.TestCase):
    def _hits(self, body: str) -> list[tuple[int, int, str]]:
        with tempfile.TemporaryDirectory() as tmp:
            probe = Path(tmp) / "probe.lean"
            probe.write_text(body, encoding="utf-8")
            return certs.lean_keyword_hits(probe.read_text(encoding="utf-8"))

    def test_sorry_keyword_is_red(self):
        self.assertTrue(self._hits("theorem t : 1 = 1 := by\n  sorry\n"))

    def test_admit_keyword_is_red(self):
        self.assertTrue(self._hits("theorem t : 1 = 1 := by\n  admit\n"))

    def test_admit_as_symbol_is_green(self):
        body = ("axiom intent.judge.admit : Nat → Nat → Prop\n"
                "def admitFoo : Nat := 1\n"
                "def admit' : Nat := 2\n"
                "def mySorry : Nat := 3\n"
                "def x := intent.judge.admit\n")
        self.assertEqual(self._hits(body), [])

    def test_comments_and_strings_are_green(self):
        body = ('-- sorry admit\n'
                '/- sorry admit -/\n'
                'def s : String := "sorry admit"\n'
                'def x : Nat := 1\n')
        self.assertEqual(self._hits(body), [])

    def test_nested_block_comment_is_green(self):
        self.assertEqual(self._hits("/- outer /- inner sorry -/ admit -/\ndef x := 1\n"), [])

    def test_repo_lean_files_have_no_sorry(self):
        self.assertEqual(certs.scan_sorry(), [])


class PrintAxiomsTest(unittest.TestCase):
    def test_parse_zero_and_dependent(self):
        deps, bad = certs.parse_print_axioms(
            "'a' does not depend on any axioms\n"
            "'b' depends on axioms: [propext, Quot.sound]\n")
        self.assertEqual(deps["a"], [])
        self.assertEqual(deps["b"], ["propext", "Quot.sound"])
        self.assertEqual(bad, [])

    def test_unrecognized_line_is_recorded_not_guessed(self):
        deps, bad = certs.parse_print_axioms("'c' depends on axioms: ???\n")
        self.assertEqual(deps, {})
        self.assertEqual(len(bad), 1)

    def test_missing_output_marks_unparsed(self):
        proof = ROOT / "core" / "law" / "axioms" / "AX-REP.lean"
        rows, problems = certs.collect_axioms_used("AX-REP", proof, "no print axioms here")
        self.assertTrue(rows)
        self.assertTrue(all(row["deps"] is None for row in rows))
        self.assertTrue(problems)

    def test_render_formats(self):
        lines = certs.render_axioms_used([
            {"axiom_id": "AX-A", "theorem": "t", "deps": [], "sha": "aa"},
            {"axiom_id": "AX-A", "theorem": "u", "deps": ["propext"], "sha": "aa"},
            {"axiom_id": "AX-A", "theorem": "v", "deps": None, "sha": "aa"},
        ])
        self.assertEqual(lines[0], "AX-A\tt\t-\taa")
        self.assertEqual(lines[1], "AX-A\tu\tpropext\taa")
        self.assertEqual(lines[2], "AX-A\tv\tunparsed\taa")


class RedCauseTest(unittest.TestCase):
    def test_missing_toolchain_is_env_missing(self):
        status, detail, output = certs.run_check("no-such-toolchain-binary-xyz")
        self.assertEqual(status, certs.ENV_MISSING)
        self.assertIn("环境缺件，非证明失败", detail)
        self.assertEqual(output, "")

    def test_failed_command_is_check_failed(self):
        status, _, _ = certs.run_check("false")
        self.assertEqual(status, certs.CHECK_FAILED)


if __name__ == "__main__":
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

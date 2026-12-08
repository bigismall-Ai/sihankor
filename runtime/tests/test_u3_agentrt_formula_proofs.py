#!/usr/bin/env python3
"""U3 agent-runtime 批·五条公式级证明的回归考题（2026-12-04）。

一句话：把「AGT-25／29／32／38／43 已入公式级」这件事钉成可重跑的考题——
证书带链接件、链接件与证明文件对得上、同一棵 AST 渲染的定理类型真被 Lean 接受。

为什么有本件：本批只动 Lean 定义层／证明／链接件与证书，没动 runtime 实现；
close 的考题面按 `runtime/tests/test_*.py` 找卷，故把「定理类型＝公式类型」
这条本批新增的保证写成机械回归，后续谁改坏链接件或证明文件都会当场红。

跑法：
  cd runtime && env PYTHONPATH=.. python3 -m unittest tests.test_u3_agentrt_formula_proofs -v
"""
from __future__ import annotations

import sys
import tomllib
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
sys.path.insert(0, str(REPO / "py"))

import formula_link as fl  # noqa: E402  语句链接闸（本批新增保证的唯一判据）
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

BOOK = PATHS.get("core_mathematical_model") / "agent-runtime.toml"
FACTS = ("AGT-25", "AGT-29", "AGT-32", "AGT-38", "AGT-43")


def _certificates() -> dict[str, dict]:
    doc = tomllib.loads(BOOK.read_text(encoding="utf-8"))
    return {str(c.get("fact_id", "")): c for c in doc.get("formula_certificate", [])}


class TestU3AgentRuntimeFormulaProofs(unittest.TestCase):
    """五条公式级证书的机械回归（先是证书面，再是真跑 Lean 的语句链接面）。"""

    def test_certificates_have_links_and_checks(self) -> None:
        certs = _certificates()
        for fact in FACTS:
            with self.subTest(fact=fact):
                cert = certs.get(fact)
                self.assertIsNotNone(cert, f"{fact} 缺公式级证书")
                assert cert is not None
                self.assertTrue(str(cert.get("link", "")).strip(),
                                f"{fact} 证书缺链接件")
                self.assertIn(f"--check {fact}", str(cert.get("check", "")),
                              f"{fact} 的 check 没走 formula_link")
                self.assertTrue((REPO / str(cert.get("proof", ""))).is_file(),
                                f"{fact} 证明文件不在场")

    def test_statement_links_true(self) -> None:
        if fl.lean_binary() is None:
            self.skipTest("环境缺件：lean 不在 PATH，也不在 ~/.elan/bin（未验，非证明失败）")
        for fact in FACTS:
            with self.subTest(fact=fact):
                ok, why, output = fl.check_fact(fact)
                self.assertTrue(ok, why)
                self.assertNotIn("sorryAx", output, f"{fact} 证明含 sorryAx")
                self.assertNotIn("sorry", output.split(), f"{fact} 证明含 sorry")


if __name__ == "__main__":
    unittest.main()

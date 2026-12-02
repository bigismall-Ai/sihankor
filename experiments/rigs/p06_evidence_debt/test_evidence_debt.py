# -*- coding: utf-8 -*-
"""P0.6 公理证据欠账批·考卷（实验考卷面：experiments/rigs/**/test_*.py）。

跑法（仓根）：
    python3 -m unittest discover -s experiments/rigs/p06_evidence_debt -p 'test_*.py'

五题：
  1) 现算基线：8 条公理＝6 proof＋2 none，欠账恰为 AX-GLOSS／AX-LEX（不改数据凑数）；
  2) 一条有 proof 的公理 → 不进欠账；
  3) 一条无证据的公理 → 进欠账且提醒行点名；
  4) 一条只有反例搜索的公理 → 档位记 counterexample 且仍算欠账；
  5) 真跑 py/certificates.py：退出码 0，欠账提醒是最后一行；py/guide.py 自报面同句在场。
"""
from __future__ import annotations

import os
import subprocess
import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "py"))

import certificates as cert  # noqa: E402

TODAY = date(2026, 12, 2)
BASE = {"issued": "2026-10-21", "age_source": "首见提交", "age_days": 42, "crossings": 3}


class EvidenceTierTest(unittest.TestCase):
    def test_baseline_computed_not_hand_maintained(self):
        """现算基线：8 条公理、6 proof、2 none；欠账恰为 AX-GLOSS／AX-LEX。"""
        rows = cert.evidence_rows(today=TODAY)
        self.assertEqual(len(rows), 8)
        tiers = {r["axiom_id"]: r["tier"] for r in rows}
        self.assertEqual(sum(1 for t in tiers.values() if t == cert.TIER_PROOF), 6)
        self.assertEqual(sorted(a for a, t in tiers.items() if t == cert.TIER_NONE),
                         ["AX-GLOSS", "AX-LEX"])
        self.assertEqual(sorted(r["axiom_id"] for r in cert.debt_rows(rows)),
                         ["AX-GLOSS", "AX-LEX"])
        for r in rows:
            self.assertEqual(r["age_source"], "首见提交")
            self.assertIsNotNone(r["age_days"])

    def test_proof_axiom_not_in_debt(self):
        axiom = {"axiom_id": "AX-T-PROOF",
                 "provenance": {"certificate": {"prover": "lean4"}}}
        self.assertEqual(cert.evidence_tier(axiom), cert.TIER_PROOF)
        rows = [{**BASE, "axiom_id": "AX-T-PROOF", "tier": cert.TIER_PROOF}]
        self.assertEqual(cert.debt_rows(rows), [])
        self.assertNotIn("AX-T-PROOF", cert.format_debt_line(rows))

    def test_no_evidence_axiom_in_debt_and_reminded(self):
        axiom = {"axiom_id": "AX-T-NONE"}
        self.assertEqual(cert.evidence_tier(axiom), cert.TIER_NONE)
        rows = [{**BASE, "axiom_id": "AX-T-NONE", "tier": cert.TIER_NONE}]
        self.assertEqual([r["axiom_id"] for r in cert.debt_rows(rows)], ["AX-T-NONE"])
        line = cert.format_debt_line(rows)
        self.assertIn(cert.DEBT_MARK, line)
        self.assertIn("AX-T-NONE 无证据", line)

    def test_counterexample_scan_is_tier_but_still_debt(self):
        axiom = {"axiom_id": "AX-T-SCAN"}
        tier = cert.evidence_tier(axiom, {"AX-T-SCAN": "no_counterexample"})
        self.assertEqual(tier, cert.TIER_COUNTEREXAMPLE)
        rows = [{**BASE, "axiom_id": "AX-T-SCAN", "tier": tier}]
        self.assertEqual([r["axiom_id"] for r in cert.debt_rows(rows)], ["AX-T-SCAN"])
        self.assertIn("AX-T-SCAN 反例搜索", cert.format_debt_line(rows))

    def test_gate_last_line_reminder_and_exit_unchanged(self):
        """真跑门：退出码 0（欠账不阻塞），末行是黄提醒；guide 自报面同句在场。"""
        env = dict(os.environ)
        env["PYTHONPATH"] = str(ROOT / "py")
        elan = Path.home() / ".elan" / "bin"
        if elan.is_dir():
            env["PATH"] = f"{elan}{os.pathsep}{env.get('PATH', '')}"

        gate = subprocess.run([sys.executable, str(ROOT / "py" / "certificates.py")],
                              cwd=ROOT, env=env, capture_output=True, text=True, timeout=1800)
        self.assertEqual(gate.returncode, 0, gate.stdout[-800:] + gate.stderr[-800:])
        lines = [ln for ln in gate.stdout.strip().splitlines() if ln.strip()]
        self.assertTrue(lines[-1].startswith(cert.DEBT_MARK), lines[-1])
        self.assertIn("AX-GLOSS", lines[-1])
        self.assertIn("AX-LEX", lines[-1])
        self.assertTrue(lines[-2].startswith("{"), lines[-2])

        guide = subprocess.run([sys.executable, str(ROOT / "py" / "guide.py")],
                               cwd=ROOT, env=env, capture_output=True, text=True, timeout=600)
        self.assertEqual(guide.returncode, 0, guide.stderr[-800:])
        glines = [ln for ln in guide.stdout.strip().splitlines() if ln.strip()]
        self.assertTrue(any(ln.startswith(cert.DEBT_MARK) for ln in glines), glines[-3:])


if __name__ == "__main__":
    unittest.main()

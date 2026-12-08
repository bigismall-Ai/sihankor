#!/usr/bin/env python3
"""批88 数学治理补批：覆盖率闸与意图工单桥入公式册/执法登记（AGT-40、INT-27）。

一句话：把**已落地**的判卷覆盖率闸与批88a 意图工单桥补进既有公式册和执法登记，
挂回既有公理；不改产品行为。

五组考题（先红后绿）：

  ① 两条公式在册、公理挂靠正确（AGT-40→AX-CANON-SUBSET＋AX-APPEND；
     INT-27→AX-HASH＋AX-CANON-SUBSET）；
  ② 执法登记两条**恰一行**、status=enforced、enforcer／test／runned_by 齐；
  ③ 机械扫描读数：formulas=245、hit=245、每条公式恰一行登记；
  ④ 旧公式 ID／表达式逐字节不变（只允许尾部新增——前缀 sha256 钉死基线读数）；
  ⑤ 既有 coverage 考卷与 b88a 桥考卷零回红（两个既有考卷真跑）。

跑法：
  cd runtime && env PYTHONPATH=.. python3 -m unittest tests.test_math_governance_b88 -v
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import tomllib
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
sys.path.insert(0, str(REPO / "py"))

import enforcement_registry as er        # noqa: E402  执法登记扫描器（机械读数用）
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

#: 当前模型书公式总数（主仓 255＋活页账规矩册批 PGL-01..03/04/06/09/13/14 七条）。
FORMULA_TOTAL = 262

#: 旧公式逐字节基线：两册「尾部新增标记之前」的前缀 sha256。
#: 钉死＝本批只许在尾部追加，不许改写任何既有公式的 ID／表达式／挂靠。
#: 例外（锚随法改，逐次留痕）：N1 agent-runtime 收口批授权重写 AGT-19 取证来源
#: （ev(c) → ev(refs(c))，见 core/law/rebases/n1-agt19-evidence-source.toml）；
#: S3 五条假公式修复批授权把 AGT-24 的 task 改为 task_of(t)
#: （见 core/law/rebases/s3-fivefix-agt24.toml），故 agent-runtime 前缀钉值再次更新；
#: intent.toml 钉值未动。
PREFIX_SHA256 = {
    "core/mathematical-model/agent-runtime.toml": (
        "\n# ── AGT-40 ", "dd57000a800587613c5e9950c6f432469e1376b1a87a05837bc624f7de2caa6b"),
    "core/mathematical-model/intent.toml": (
        "\n# ── INT-27 ", "7ef775d307141a41dc306f54fea67fa170873414fa13cd2dd9acd0c0b9ea7e08"),
}

#: 两条新公式的公理挂靠（设计定死）。
AXIOM_CONTEXT = {
    "AGT-40": {"AX-CANON-SUBSET", "AX-APPEND"},
    "INT-27": {"AX-HASH", "AX-CANON-SUBSET"},
}

#: 两条新公式的册位。
BOOK_OF = {"AGT-40": "agent-runtime.toml", "INT-27": "intent.toml"}

#: 既有考卷（零回红面）——真跑，不许只看文件在场。
EXISTING_SUITES = ("test_judge_coverage_gate.py", "test_b88a_intent_workorder_bridge.py")


def load_formulas() -> dict[str, dict]:
    """两册公式按 fact_id 收集（真读 TOML，不抄快照）。"""
    out: dict[str, dict] = {}
    model = PATHS.path("core_mathematical_model")
    for book in sorted(model.glob("*.toml")):
        doc = tomllib.loads(book.read_text(encoding="utf-8"))
        for f in doc.get("formula", []):
            out[f["fact_id"]] = dict(f, book=book.name)
    return out


def registry_entries() -> list[dict]:
    doc = tomllib.loads((PATHS.get("core_law") / "enforcement-registry.toml").read_text(encoding="utf-8"))
    return list(doc.get("entry", []))


class FormulaBook(unittest.TestCase):
    """① 两条公式在册、公理挂靠正确。"""

    def setUp(self):
        self.formulas = load_formulas()

    def test_both_formulas_exist(self):
        self.assertIn("AGT-40", self.formulas)
        self.assertIn("INT-27", self.formulas)

    def test_axiom_context_pinned(self):
        for fid, want in AXIOM_CONTEXT.items():
            got = set(self.formulas[fid].get("axiom_context") or [])
            self.assertEqual(got, want, f"{fid} 公理挂靠不合")

    def test_book_and_semantics(self):
        self.assertEqual(self.formulas["AGT-40"]["book"], BOOK_OF["AGT-40"])
        self.assertEqual(self.formulas["INT-27"]["book"], BOOK_OF["INT-27"])
        self.assertEqual(self.formulas["AGT-40"]["semantic_label"], "判卷分数定义域")
        self.assertEqual(self.formulas["INT-27"]["semantic_label"], "意图树与工单同会话绑定")

    def test_gloss_mentions_both_lanes(self):
        gloss = self.formulas["INT-27"].get("gloss", "")
        self.assertIn("chat", gloss)
        self.assertIn("bench", gloss)
        self.assertIn("封口", gloss)

    def test_expressions_are_witness_evaluable(self):
        """两条表达式的符号在见证符号表内（法源侧表达式闭集可解析）。"""
        for fid in ("AGT-40", "INT-27"):
            tier, _ = __import__("tide_poc").canonical(self.formulas[fid]["expression"])
            self.assertEqual(tier, "alpha_normalized", f"{fid} 式子解析不了")


class EnforcementEntry(unittest.TestCase):
    """② 执法登记两条恰一行、status=enforced、enforcer／test／runned_by 齐。"""

    def setUp(self):
        self.entries = registry_entries()

    def rows(self, fid: str) -> list[dict]:
        return [e for e in self.entries if e.get("fact_id") == fid]

    def test_exactly_one_row_each(self):
        for fid in ("AGT-40", "INT-27"):
            self.assertEqual(len(self.rows(fid)), 1, f"{fid} 登记行数不合（须恰一行）")

    def test_status_enforced(self):
        for fid in ("AGT-40", "INT-27"):
            row = self.rows(fid)[0]
            self.assertEqual(row.get("status"), "enforced", f"{fid} status 不合")
            self.assertEqual(row.get("book"), BOOK_OF[fid])

    def test_enforcers_present(self):
        for fid in ("AGT-40", "INT-27"):
            row = self.rows(fid)[0]
            self.assertTrue(row.get("enforcers"), f"{fid} 缺执法点")
            self.assertEqual(er.enforcer_problems(row, root=REPO), [], f"{fid} 执法点不在场")

    def test_tests_and_runned_by(self):
        for fid in ("AGT-40", "INT-27"):
            row = self.rows(fid)[0]
            tests = row.get("tests") or []
            self.assertTrue(tests, f"{fid} 缺行为钉")
            for t in tests:
                self.assertIn(t.get("type"), ("gate-selftest", "claim-check"))
                self.assertTrue((REPO / str(t.get("ref", "")).split("::")[0]).is_file(),
                                f"{fid} 行为钉件不在盘：{t.get('ref')}")
                self.assertEqual(t.get("runned_by"), "真机运行时")

    def test_expected_enforcers(self):
        want = {
            "AGT-40": ["runtime/bench/runner.py:coverage_spec",
                       "runtime/bench/runner.py:append_coverage",
                       "runtime/bench/runner.py:judge_coverage",
                       "runtime/bench/runner.py:replay_score"],
            "INT-27": ["runtime/sihruntime/workorder.py:validate_envelope",
                       "py/chat_entry.py:ChatEngine"],
        }
        for fid, refs in want.items():
            self.assertEqual(self.rows(fid)[0].get("enforcers"), refs, f"{fid} 执法点清单不合")


class ScanReading(unittest.TestCase):
    """③ 机械扫描读数：formulas=245、hit=245、每条公式恰一行登记。"""

    def test_scan_counts(self):
        books, stats = er.scan_formulas()
        self.assertEqual(len(books), FORMULA_TOTAL)
        hit = sum(1 for s in stats.values() if s["hits"] > 0)
        self.assertEqual(hit, FORMULA_TOTAL, "有公式在码面零命中（＝无消费者）")

    def test_every_formula_has_exactly_one_entry(self):
        books, _ = er.scan_formulas()
        rows = registry_entries()
        ids = [e.get("fact_id") for e in rows]
        self.assertEqual(len(ids), len(set(ids)), "登记册有重复行")
        self.assertEqual(sorted(ids), sorted(books), "登记册与公式册不同形（双向覆盖破口）")


class AppendOnly(unittest.TestCase):
    """④ 旧公式逐字节不变（只允许尾部新增）。"""

    def test_prefix_digests_pinned(self):
        for rel, (marker, want) in PREFIX_SHA256.items():
            text = (REPO / rel).read_text(encoding="utf-8")
            self.assertIn(marker, text, f"{rel} 缺尾部新增标记")
            prefix = text.split(marker)[0]
            got = hashlib.sha256(prefix.encode("utf-8")).hexdigest()
            self.assertEqual(got, want, f"{rel} 既有内容被改写（旧公式字节漂移）")


class NoRegression(unittest.TestCase):
    """⑤ 既有 coverage 考卷与 b88a 桥考卷零回红（真跑）。"""

    def test_existing_suites_green(self):
        env = dict(os.environ)
        env["PYTHONPATH"] = str(REPO)
        for name in EXISTING_SUITES:
            with self.subTest(suite=name):
                proc = subprocess.run(
                    [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", name],
                    cwd=str(RUNTIME), env=env, capture_output=True, text=True, timeout=600)
                tail = (proc.stdout + proc.stderr).strip().splitlines()
                self.assertEqual(proc.returncode, 0,
                                 f"{name} 回红：{tail[-1] if tail else '(无输出)'}")


if __name__ == "__main__":
    unittest.main()

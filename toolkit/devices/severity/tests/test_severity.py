"""严酷检验台账（severity）自测：真跑严酷度求值、状态现算、哈希链与追加闸。

导入面：卡上 acceptance_cmd 只给本设备 src，故本件按 cwd（从仓根跑）把 py 喂进
导入面，经 boot／desk_wake 唤醒后由 boot.import_surface_dirs 取装配好的导入面；
不写仓内位置字面。政策面按政策件的形制在内存造（不动法源件），账本落 tempfile。
"""
from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest
from pathlib import Path

_ROOT = pathlib.Path.cwd()
sys.path.insert(0, str(_ROOT.joinpath("py")))

import boot
import desk_wake

if not desk_wake.is_awake():
    desk_wake.wake(project_dir=boot.repo_root(), paths=boot.paths(boot.repo_root()))
sys.path[:0] = boot.import_surface_dirs(_ROOT)

import severity

_POLICY = {
    "policy": {"kind": "empirical", "outcomes": ["support", "falsified", "boundary", "inconclusive"],
               "mutation_min": 0.8},
    "levels": [
        {"id": "S1", "requires": []},
        {"id": "S2", "requires": ["control_arm", "prereg_sha", "criteria_sha"]},
        {"id": "S3", "requires": ["blind"]},
    ],
    "rules": {"preliminary_max_severity": "S1", "require_scope": ["已知边界"]},
}
_GOOD_EV = {"control_arm": True, "prereg_sha": "a" * 64, "criteria_sha": "b" * 64}
_ROW = {"test_id": "T-1", "claim": "F-1", "statement": "夹具命题", "kind": "empirical",
        "arm": "on vs off", "would_concede": "掉超过 10pp 即认输", "severity": "S2",
        "evidence": _GOOD_EV, "outcome": "support", "scope": "夹具题型", "by": "selftest"}


class EarnedAndRowTest(unittest.TestCase):
    def test_evidence_earns_s2_and_names_what_s3_lacks(self):
        self.assertEqual(severity.earned(_GOOD_EV, _POLICY), ("S2", ["blind"]))

    def test_good_row_has_no_problem(self):
        self.assertEqual(severity.row_problems(dict(_ROW), _POLICY, {"F-1"}), [])

    def test_overclaimed_severity_is_red(self):
        problems = severity.row_problems(dict(_ROW, severity="S3"), _POLICY, {"F-1"})
        self.assertTrue(any("只支撑" in p for p in problems), problems)

    def test_underclaimed_severity_is_red(self):
        problems = severity.row_problems(dict(_ROW, severity="S1"), _POLICY, {"F-1"})
        self.assertTrue(any("只支撑" in p for p in problems), problems)

    def test_missing_concede_condition_is_red(self):
        row = dict(_ROW)
        row.pop("would_concede")
        problems = severity.row_problems(row, _POLICY, {"F-1"})
        self.assertTrue(any("缺字段" in p for p in problems), problems)

    def test_claim_not_in_model_book_is_red(self):
        problems = severity.row_problems(dict(_ROW, claim="NOPE-99"), _POLICY, {"F-1"})
        self.assertTrue(any("不在模型书" in p for p in problems), problems)

    def test_outcome_outside_closed_set_is_red(self):
        problems = severity.row_problems(dict(_ROW, outcome="win"), _POLICY, {"F-1"})
        self.assertTrue(any("闭集" in p for p in problems), problems)

    def test_non_dict_evidence_is_red(self):
        problems = severity.row_problems(dict(_ROW, evidence="一句话"), _POLICY, {"F-1"})
        self.assertTrue(any("须为对象" in p for p in problems), problems)


class StateTest(unittest.TestCase):
    def test_falsified_is_killed(self):
        self.assertEqual(severity.state_of("S2", "falsified", "", _POLICY), "已杀死")

    def test_low_severity_support_is_preliminary(self):
        self.assertEqual(severity.state_of("S1", "support", "x", _POLICY), "初步")

    def test_boundary_without_scope_is_inconclusive(self):
        self.assertEqual(severity.state_of("S2", "boundary", "", _POLICY), "无结论")

    def test_boundary_with_scope_is_known_boundary(self):
        self.assertEqual(severity.state_of("S2", "boundary", "夹具题型", _POLICY), "已知边界")

    def test_summary_counts_latest_row_per_claim(self):
        by_state, by_sev = severity.summary(
            [dict(_ROW), dict(_ROW, test_id="T-2", outcome="falsified")], _POLICY)
        self.assertEqual(by_state, {"已杀死": 1})
        self.assertEqual(by_sev, {"S2": 2})


class ChainTest(unittest.TestCase):
    def _chained(self, test_id, prev, **over):
        body = dict(_ROW, test_id=test_id, **over)
        body["prev"] = prev
        body["hash"] = severity.row_hash(body, prev)
        return body

    def test_two_row_chain_is_clean(self):
        first = self._chained("T-1", severity.GENESIS)
        second = self._chained("T-2", first["hash"])
        self.assertEqual(severity.chain_problems([first, second]), [])

    def test_tampered_row_breaks_hash(self):
        first = self._chained("T-1", severity.GENESIS)
        second = self._chained("T-2", first["hash"])
        second["statement"] = "被改过了"
        problems = severity.chain_problems([first, second])
        self.assertTrue(any("hash 对不上" in p for p in problems), problems)

    def test_broken_prev_link_is_red(self):
        first = self._chained("T-1", severity.GENESIS)
        second = self._chained("T-2", severity.GENESIS)
        problems = severity.chain_problems([first, second])
        self.assertTrue(any("prev 链断" in p for p in problems), problems)

    def test_duplicate_test_id_is_red(self):
        first = self._chained("T-1", severity.GENESIS)
        second = self._chained("T-1", first["hash"])
        problems = severity.chain_problems([first, second])
        self.assertTrue(any("重复" in p for p in problems), problems)

    def test_append_rejects_incomplete_row(self):
        with tempfile.TemporaryDirectory() as td:
            ledger = Path(td) / "ledger.jsonl"
            ledger.write_text("", encoding="utf-8")
            with self.assertRaises(ValueError):
                severity.append_row({"test_id": "T-9"}, ledger, _POLICY)

#: 跑测器子进程的账本语境自述（本件不碰账本：ledger=none）。
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'none'}


if __name__ == "__main__":
    unittest.main()

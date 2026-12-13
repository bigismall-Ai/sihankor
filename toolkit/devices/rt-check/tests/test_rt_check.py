"""合拢门禁（rt_check）自测：真跑四检纯函数，正例一次绿、负例逐条必红。

导入面：卡上 acceptance_cmd 只给本设备 src，故本件按 cwd（从仓根跑）把 py 喂进
导入面，经 boot／desk_wake 唤醒后由 boot.import_surface_dirs 取装配好的导入面；
不写仓内位置字面。索引文本与断言行全在内存造，不读生成物、不写盘。
"""
from __future__ import annotations

import pathlib
import sys
import unittest

_ROOT = pathlib.Path.cwd()
sys.path.insert(0, str(_ROOT.joinpath("py")))

import boot
import desk_wake

if not desk_wake.is_awake():
    desk_wake.wake(project_dir=boot.repo_root(), paths=boot.paths(boot.repo_root()))
sys.path[:0] = boot.import_surface_dirs(_ROOT)

import rt_check

_INDEX = "- P-1｜人话一｜count(c) ≥ 0｜回指：←M-001\n- P-2｜人话二｜plan(c) ∧ param(c)｜回指：←∅\n"
_CLAIMS = [{"id": "M-001", "text": "断言", "terms": [], "disposition": "derived", "derived_to": ["P-1"]}]
_TERMS = frozenset({"闸"})
_FORMULAS = frozenset({"P-1", "P-2"})


class RtCheckTest(unittest.TestCase):
    def test_consistent_index_is_green_and_counts_backrefs(self):
        problems, stats = rt_check.rt_check(_INDEX, _CLAIMS, _TERMS, _FORMULAS)
        self.assertEqual(problems, [])
        self.assertEqual(stats["index_lines"], 2)
        self.assertEqual(stats["backrefs"], 1)
        self.assertEqual(stats["derived"], 1)

    def test_same_input_gives_byte_identical_result(self):
        first = rt_check.rt_check(_INDEX, _CLAIMS, _TERMS, _FORMULAS)
        second = rt_check.rt_check(_INDEX, _CLAIMS, _TERMS, _FORMULAS)
        self.assertEqual(first, second)

    def test_backref_to_unknown_claim_is_red(self):
        index = _INDEX.replace("←M-001", "←M-999")
        problems, _ = rt_check.rt_check(index, _CLAIMS, _TERMS, _FORMULAS)
        self.assertTrue(any("RT-04" in p and "指空" in p for p in problems), problems)

    def test_backref_to_non_derived_claim_is_red(self):
        claims = [{"id": "M-001", "terms": [], "disposition": "pending", "derived_to": ["P-1"]}]
        problems, _ = rt_check.rt_check(_INDEX, claims, _TERMS, _FORMULAS)
        self.assertTrue(any("RT-04" in p and "非 derived" in p for p in problems), problems)

    def test_backref_whose_derived_to_lacks_the_formula_is_red(self):
        claims = [{"id": "M-001", "terms": [], "disposition": "derived", "derived_to": ["P-2"]}]
        problems, _ = rt_check.rt_check(_INDEX, claims, _TERMS, _FORMULAS)
        self.assertTrue(any("RT-04" in p and "对不上号" in p for p in problems), problems)

    def test_index_line_without_backref_column_is_red(self):
        index = "- P-1｜人话一｜count(c) ≥ 0\n- P-2｜人话二｜plan(c)｜回指：←∅\n"
        problems, _ = rt_check.rt_check(index, _CLAIMS, _TERMS, _FORMULAS)
        self.assertTrue(any("RT-04" in p and "缺回指列" in p for p in problems), problems)

    def test_derived_claim_without_target_is_red(self):
        claims = [{"id": "M-002", "terms": [], "disposition": "derived", "derived_to": []}]
        problems, _ = rt_check.rt_check(_INDEX, claims, _TERMS, _FORMULAS)
        self.assertTrue(any("RT-02" in p and "M-002" in p and "无落点" in p for p in problems), problems)

    def test_derived_claim_never_echoed_is_red(self):
        claims = [{"id": "M-001", "terms": [], "disposition": "derived", "derived_to": ["P-1"]},
                  {"id": "M-003", "terms": [], "disposition": "derived", "derived_to": ["P-2"]}]
        problems, _ = rt_check.rt_check(_INDEX, claims, _TERMS, _FORMULAS)
        self.assertTrue(any("RT-02" in p and "M-003" in p and "无回声" in p for p in problems), problems)

    def test_term_outside_vocabulary_is_red(self):
        claims = [{"id": "M-001", "terms": ["没在册的词"], "disposition": "derived", "derived_to": ["P-1"]}]
        problems, _ = rt_check.rt_check(_INDEX, claims, _TERMS, _FORMULAS)
        self.assertTrue(any("RT-03" in p and "没在册的词" in p for p in problems), problems)

    def test_dangling_derived_to_is_red(self):
        claims = [{"id": "M-004", "terms": [], "disposition": "derived", "derived_to": ["GONE-9"]}]
        problems, _ = rt_check.rt_check(_INDEX, claims, _TERMS, _FORMULAS)
        self.assertTrue(any("RT-05" in p and "GONE-9" in p for p in problems), problems)

    def test_duplicate_claim_id_is_red(self):
        claims = [dict(_CLAIMS[0]), dict(_CLAIMS[0])]
        problems, _ = rt_check.rt_check(_INDEX, claims, _TERMS, _FORMULAS)
        self.assertTrue(any("RT-04" in p and "断言 id 重复" in p for p in problems), problems)

    def test_usage_with_extra_argument_returns_2(self):
        self.assertEqual(rt_check.main(["--bogus"]), 2)

#: 跑测器子进程的账本语境自述（本件不碰账本：ledger=none）。
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'none'}


if __name__ == "__main__":
    unittest.main()

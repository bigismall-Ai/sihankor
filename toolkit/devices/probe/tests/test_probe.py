"""近邻探针（probe）自测：真跑骨架指纹、语料拼串与草稿分件识别。

导入面：卡上 acceptance_cmd 只给本设备 src，故本件按 cwd（从仓根跑）把 py 喂进
导入面，经 boot／desk_wake 唤醒后由 boot.import_surface_dirs 取装配好的导入面；
不写仓内位置字面。面与草稿全在内存造，不建全册面、不读真草稿、不调眼睛端点。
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

import probe


class ShapeTest(unittest.TestCase):
    def test_rename_of_predicate_and_function_keeps_same_shape(self):
        first = probe.shape_of("count(c) ≥ 0")
        second = probe.shape_of("tally(z) ≥ 0")
        self.assertEqual(first[0], "alpha_normalized")
        self.assertEqual(first, second)

    def test_structural_change_changes_shape(self):
        one = probe.shape_of("count(c) ≥ 0")
        two = probe.shape_of("count(c) ≥ 0 ∧ gate(c)")
        self.assertNotEqual(one, two)

    def test_bound_variable_renaming_keeps_shape(self):
        self.assertEqual(probe.shape_of("∀ u ∈ D . P(u)"), probe.shape_of("∀ v ∈ D . P(v)"))

    def test_unparseable_expression_is_unsupported(self):
        self.assertEqual(probe.shape_of("count( "), ("unsupported", None))

    def test_shape_is_deterministic(self):
        self.assertEqual(probe.shape_of("plan(c) ∧ param(c)"), probe.shape_of("plan(c) ∧ param(c)"))


class CorpusTest(unittest.TestCase):
    def test_corpus_joins_claims_then_label_then_gloss(self):
        self.assertEqual(probe.corpus_text("标签", "人话", ["断言乙", "断言甲"]),
                         "断言乙·断言甲·标签·人话")

    def test_corpus_drops_empty_parts(self):
        self.assertEqual(probe.corpus_text("", "人话", []), "人话")

    def test_one_line_takes_first_corpus_segment(self):
        face = {"by_fid": {"F-1": {"corpus": "第一条·第二条"}}}
        self.assertEqual(probe.one_line(face, "F-1"), "第一条")

    def test_one_line_of_unknown_fact_is_empty(self):
        self.assertEqual(probe.one_line({"by_fid": {}}, "NOPE-9"), "")


class DraftRecordsTest(unittest.TestCase):
    def test_book_document_yields_its_formula_list(self):
        rows = [{"fact_id": "F-1", "expression": "a = a"}]
        self.assertEqual(probe._draft_records({"formula": rows}), rows)

    def test_single_draft_document_is_itself(self):
        doc = {"fact_id": "F-2", "expression": "b = b"}
        self.assertEqual(probe._draft_records(doc), [doc])

    def test_document_without_formula_or_expression_yields_nothing(self):
        self.assertEqual(probe._draft_records({"note": "空草稿"}), [])

#: 跑测器子进程的账本语境自述（本件不碰账本：ledger=none）。
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'none'}


if __name__ == "__main__":
    unittest.main()

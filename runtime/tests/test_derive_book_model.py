"""整册单一有限模型（P5-C）的回归考题。

考题面只碰 py/derive_check.py 的公开函数与 py/witness/book-model/ 的夹具，不改法源：
  一、三本整册模型在场、且各自让全册公式在同一模型下同真；
  二、三本书的每条推导边都被整册模型判成「已判定」且无反例；
  三、闸可杀：把模型里子公式的解释改坏，边必须判红（模型不是护身符）；
  四、加载器 fail-closed：kind 不对、解释表同键多值，一律拒收。
"""
import tempfile
import unittest
from pathlib import Path

import sys


import derive_check as dc  # noqa: E402
import witness as wit  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
ROOT = boot.repo_root(Path(__file__))
# 待开口：witness 的函数级读面（eval_formula／load_formulas／load_cases／
# EvalError 等）无命令口——CLI 注册表「witness」行只有 --list／--selftest／
# --fact／--model-dir／--fixture 六参，给不出单式单案求值；待设备开口
# 「可传单式单案的求值命令口」。

BOOKS = ("agent-runtime", "context", "tide-transaction")


class TestBookModel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.books, cls.source = dc.load_books(dc.MODEL_DIR)
        cls.cases = dc.load_cases(dc.WITNESS_DIR)
        cls.models = dc.load_book_models(dc.BOOK_MODEL_DIR)
        cls.by_fact = {}
        for case in cls.cases:
            cls.by_fact.setdefault(case["fact"], []).append(case)

    def facts_of(self, book):
        return sorted(f for f, b in self.source.items()
                      if b == book and f in self.books)

    def test_three_models_present(self):
        for book in BOOKS:
            self.assertIn(book, self.models)
            self.assertEqual(self.models[book]["book"], book)
            self.assertTrue(self.models[book]["fn"], f"{book} 解释表为空")

    def test_models_make_all_formulas_true(self):
        for book in BOOKS:
            res = dc.check_book(book, self.facts_of(book), self.books,
                                self.by_fact, {}, {}, self.models[book])
            self.assertEqual(res["verdict"], "ok", (book, res))

    def test_edges_decided_by_book_model(self):
        for book in BOOKS:
            for fid in self.facts_of(book):
                for parent in self.books[fid].get("derived_from", []):
                    seed = dc.model_case(self.models[book], fid)
                    res = dc.check_edge(fid, self.books[fid], self.books,
                                        self.by_fact, model_seed=seed)
                    self.assertIsNone(res["counterexample"], (fid, parent))
                    self.assertGreater(res["model_decided"], 0,
                                       (fid, parent, res["missing"]))

    def test_gate_can_kill_bad_model(self):
        """模型里子假 → 边必红：整册模型不是「逢边判绿」的护身符。"""
        parent = {"fact_id": "T-P", "expression": "p(x) = 1"}
        child = {"fact_id": "T-C", "expression": "q(x) = 1",
                 "derived_from": ["T-P"]}
        model = {"book": "T", "id": "BOOK-T", "assign": {"x": "x1"},
                 "domains": {},
                 "fn": [{"name": "p", "args": ["x1"], "value": 1},
                        {"name": "q", "args": ["x1"], "value": 2}]}
        by_id = {r["fact_id"]: r for r in (parent, child)}
        res = dc.check_edge("T-C", child, by_id, {}, model_seed=dc.model_case(model, "T-C"))
        self.assertEqual(res["verdict"], "red")
        self.assertIsNotNone(res["counterexample"])

    def test_loader_rejects_bad_kind(self):
        with tempfile.TemporaryDirectory() as td:
            Path(td, "bad.toml").write_text(
                '[model]\nbook = "x"\nkind = "single-case"\n[assign]\n',
                encoding="utf-8")
            with self.assertRaises(wit.EvalError):
                dc.load_book_models(Path(td))

    def test_loader_rejects_multi_value(self):
        with tempfile.TemporaryDirectory() as td:
            Path(td, "bad.toml").write_text(
                '[model]\nbook = "y"\nkind = "whole-book"\n[assign]\n'
                '[[fn]]\nname = "p"\nargs = ["a"]\nvalue = true\n'
                '[[fn]]\nname = "p"\nargs = ["a"]\nvalue = false\n',
                encoding="utf-8")
            with self.assertRaises(wit.EvalError):
                dc.load_book_models(Path(td))


if __name__ == "__main__":
    unittest.main()

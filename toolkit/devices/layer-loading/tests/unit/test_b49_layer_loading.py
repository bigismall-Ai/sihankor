"""ONT-03 装载对表（册↔码机器对表，判卷零 LLM）——批㊾ 第一件。

对象：core/mathematical-model/layer-boundary.toml 的 ONT-03「总台独拼」
（compose(c) = gateway(plan.of(c)) ∧ plan.of(c) ⊆ D）对 runtime/sihruntime/gateway.py
的拼装结构做机械对表。判据住 core/law/layer-boundary-loading.toml，闸在
py/layer_loading.py（只验不改：网关运行时行为一字不动）。

正例（册码相符）绿＋人为偏离红（两臂都有牙）：
  一 正例：真盘（册＋码＋见证册）过闸——符号面／结构面／见证面全绿。
  二 册改：把册里 ONT-03 的组合声明改一个字（⊆ D → ⊆ E）→ 闸必红。
  三 码改：把码里的唯一拼装调用拆掉（IMPL[tool] → RUN[tool]）→ 闸必红。
  四 码改二：把网关的拼装面改名（invoke → assemble）→ 闸必红（总台独拼破）。
  五 见证缺臂：见证册抽掉负臂（假夹具）→ 闸必红。
  六 闸可杀不自证：闸自带的负例自证（--selftest 三型）必须绿。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path


import layer_loading as ll  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")


class Ont03LoadingCrossCheckTest(unittest.TestCase):
    """ONT-03 册↔码对表闸：正例绿＋四型偏离红。"""

    def setUp(self):
        self.law, law_problems = ll.load_law()
        self.assertEqual(law_problems, [], "装载对表册自身有红——判据面没了")
        self.book_text = (REPO / str(self.law["book"]["path"])).read_text(encoding="utf-8")
        self.witness_text = (REPO / str(self.law["witness_book"]["path"])).read_text(encoding="utf-8")
        self.code_rel = next(str(r["code"]) for r in self.law["rule"]
                             if isinstance(r, dict) and r.get("code"))
        self.code_text = (REPO / self.code_rel).read_text(encoding="utf-8")

    def _check(self, **kw):
        return ll.check_loading(REPO, law=self.law, **kw)

    # 一 正例：真盘过闸
    def test_real_repo_green(self):
        problems = self._check()
        self.assertEqual(problems, [], f"真盘本应无红：{problems}")

    # 二 册改：组合声明改一个字 → 红
    def test_book_mutation_red(self):
        mutated = self.book_text.replace("⊆ D", "⊆ E", 1)
        self.assertNotEqual(mutated, self.book_text, "册里找不到可改的组合声明")
        problems = self._check(book_text=mutated)
        self.assertTrue(problems, "册改而闸不红＝闸没牙")
        self.assertTrue(any("符号面偏离" in p for p in problems), problems)

    # 三 码改：唯一拼装调用被拆 → 红
    def test_code_compose_path_removed_red(self):
        mutated = self.code_text.replace("IMPL[tool]", "RUN[tool]")
        self.assertNotEqual(mutated, self.code_text, "码里找不到可改的拼装调用")
        problems = self._check(code_text=mutated)
        self.assertTrue(problems, "码改而闸不红＝闸没牙")

    # 四 码改二：拼装面改名 → 红（总台独拼破）
    def test_code_compose_entry_renamed_red(self):
        mutated = self.code_text.replace("def invoke(self, actor: str, tool: str",
                                         "def assemble(self, actor: str, tool: str")
        self.assertNotEqual(mutated, self.code_text, "码里找不到可改的拼装面")
        problems = self._check(code_text=mutated)
        self.assertTrue(problems, "拼装面改名而闸不红＝闸没牙")

    # 五 见证缺臂：假夹具 → 红
    def test_witness_without_negative_arm_red(self):
        mutated = "\n".join(line for line in self.witness_text.splitlines()
                            if not line.strip().startswith("expected = false"))
        self.assertNotEqual(mutated, self.witness_text, "见证册里找不到负臂可抽")
        problems = self._check(witness_text=mutated)
        self.assertTrue(problems, "见证缺负臂而闸不红＝闸没牙")

    # 六 闸可杀不自证：自带负例自证必须绿
    def test_gate_selftest_green(self):
        problems = ll.selftest(REPO)
        self.assertEqual(problems, [], f"负例自证有红：{problems}")

    # 七 符号面：册里 ONT-03 的符号集与册声明一致（机械抽，非手抄）
    def test_symbols_extracted_from_book(self):
        expression = ll.book_expression(self.book_text, "ONT-03")
        self.assertIsNotNone(expression, "模型书里没有 ONT-03")
        got = ll.extract_symbols(expression)
        rule = next(r for r in self.law["rule"] if r.get("fact_id") == "ONT-03")
        self.assertEqual(got, sorted(set(rule["symbols"])))


if __name__ == "__main__":
    unittest.main()

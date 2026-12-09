"""批⑳甲（法册 context-kinds@7 裁定，用户签核 2026-11-21）：单元闸生效上限＝min(单元, 份额×本轮预算)。

用户裁定原话：「比例和绝对值都要设置，取最小值运行。正常的窗口上下文的窗口推荐是 512K，
可以调节到 1M 或者 256K。」——本件只钉**形制**（min() 是形制语义，零题目知识）：
  ① 大箱（预算 200k）：份额值 .16×200000＝32000 > 单元 12000 → min 选**单元** → 单份
     15000 token 转指针；
  ② 小箱（预算 32k）：份额值 .16×32000＝5120 < 单元 12000 → min 选**份额** → 单份
     8000 token **单份即转指针**（旧口径：按单元放行，等合计超限时由份额闸丢弃兜底）；
  ③ tool-result 8000 token（>旧 4000，≤新 12000）在大箱里**全文在场**（不再转指针）——
     这是本次治病的直证；
  ④ 份额闸（该类合计超 share×budget → drop 留痕 why=over-share）逐字照旧（回归）；
  ⑤ 指针卡回归：preview 逐字出自 ref 原文、ref 在场、kind 不换装；
  ⑥ share_overrides 路径同享 min() 语义（覆盖后的份额代入上式）。
"""
from __future__ import annotations
import desk_wake as _wake
import math
import sys
import tempfile
import unittest
from pathlib import Path
import context_assembler as ca
from sihruntime import context as ctxmod
from sihruntime.artifacts import Artifacts
from sihruntime.canon import canonical_json
REPO = _wake.project_dir(Path(__file__))
RUNTIME = _wake.path('engine_runtime')
TOOL_RESULT_UNIT = 12000
TOOL_RESULT_SHARE = 0.16

class MinUnitTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.art_dir = Path(cls.tmp.name) / 'artifacts'
        cls.art_dir.mkdir()
        cls.store = Artifacts(cls.art_dir)
        cls.reg = ca.load_registry()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def _tool_result(self, cid: str, tokens: int) -> dict:
        """造一节 tool-result：原文长度按 tokens 反推（content 全量在卡上）。

        原文经运行时物件库落盘（`artifact:<sha16>.json`，含 inode 登记）——
        指针卡的 ref 就指它；preview 逐字截自那份原文。
        """
        nchars = max(4, (tokens - 4) * 4)
        original = 'x' * nchars
        digest = self.store.put(original)
        ref = f'artifact:{digest}.json'
        body = self.store.get(digest)
        return {'id': cid, 'kind': 'tool-result', 'tokens': tokens, 'mode': 'auto', 'source': 'tool:fixture', 'content': original, 'filtered_from': ref, 'ref': ref, 'preview': body[:600], 'version': 'v1'}

    def _plan(self, budget: int, cards: list[dict]) -> dict:
        return {'task': {'budget': budget, 'agent': 'fixture'}, 'section': [{'id': 'charter', 'kind': 'charter', 'tokens': 15, 'source': '章程', 'content': '你是夹具写手。'}] + cards}

    def _assemble(self, budget: int, cards: list[dict], **kw) -> dict:
        plan = ca.declare_slots(self._plan(budget, cards), self.reg)
        return ca.assemble(plan, self.reg, self.art_dir, allow_foreign=True, **kw)

    def _tool_cards(self, res: dict) -> list[dict]:
        return [c for c in res['sections'] if c['kind'] == 'tool-result']

    def test_big_box_unit_binds_and_card_becomes_pointer(self):
        """>12000 token 的单份材料：大箱里 min 选单元 → 转指针卡。"""
        card = self._tool_result('tr:01', 15000)
        res = self._assemble(200000, [card])
        trs = self._tool_cards(res)
        self.assertEqual(len(trs), 1)
        self.assertEqual(trs[0]['mode'], 'pointer')
        self.assertEqual(trs[0]['ref'], card['ref'])
        self.assertEqual(min(TOOL_RESULT_UNIT, int(math.floor(200000 * TOOL_RESULT_SHARE))), TOOL_RESULT_UNIT)

    def test_small_box_share_binds_and_card_becomes_pointer(self):
        """8000 token（≤单元 12000）在 32k 箱里按份额值 5120 即转指针——单份就转，不等合计超限。"""
        card = self._tool_result('tr:01', 8000)
        res = self._assemble(32000, [card])
        trs = self._tool_cards(res)
        self.assertEqual(len(trs), 1)
        self.assertEqual(trs[0]['mode'], 'pointer')
        self.assertEqual(min(TOOL_RESULT_UNIT, int(math.floor(32000 * TOOL_RESULT_SHARE))), 5120)
        self.assertFalse(any((d['id'] == 'tr:01' for d in res['dropped'])), res['dropped'])

    def test_8k_tool_result_stays_inline_in_big_box(self):
        """大箱里 8000 token 的工具输出**不再**转指针：全文在场（这正是本次要治的病）。"""
        card = self._tool_result('tr:01', 8000)
        res = self._assemble(200000, [card])
        trs = self._tool_cards(res)
        self.assertEqual(len(trs), 1)
        self.assertEqual(trs[0]['mode'], 'inline')
        self.assertEqual(trs[0]['content'], card['content'])
        self.assertEqual(trs[0]['tokens'], 8000)

    def test_share_gate_still_drops_and_records_why(self):
        """两节 4000 token（各 ≤ 5120 生效上限）合计 8000 > cap 5120 → 后一节逐出留痕。"""
        res = self._assemble(32000, [self._tool_result('tr:01', 4000), self._tool_result('tr:02', 4000)])
        kept = self._tool_cards(res)
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0]['id'], 'tr:01')
        dropped = [d for d in res['dropped'] if d['id'] == 'tr:02']
        self.assertEqual(len(dropped), 1)
        self.assertEqual(dropped[0]['why'], 'over-share')
        self.assertEqual(dropped[0]['policy'], 'summarize')

    def test_pointer_card_keeps_ref_preview_and_kind(self):
        card = self._tool_result('tr:01', 15000)
        res = self._assemble(200000, [card])
        ptr = self._tool_cards(res)[0]
        self.assertEqual(ptr['mode'], 'pointer')
        self.assertEqual(ptr['kind'], 'tool-result')
        self.assertTrue(ptr['ref'].startswith('artifact:'))
        body = canonical_json('x' * (15000 * 4))
        self.assertIn(ptr['preview'], body)
        self.assertLessEqual(len(ptr['preview']), self.reg['kinds']['tool-result']['pointer_preview_tokens'] * 4)

    def test_share_overrides_share_the_min_semantics(self):
        """覆盖 tool-result→.05（cap 1600）时 2000 token 的单份即转指针；不覆盖则同一节内联。"""
        card = self._tool_result('tr:01', 2000)
        plain = self._assemble(32000, [card])
        self.assertEqual(self._tool_cards(plain)[0]['mode'], 'inline')
        over = self._assemble(32000, [self._tool_result('tr:01', 2000)], share_overrides={'tool-result': 0.05})
        self.assertEqual(self._tool_cards(over)[0]['mode'], 'pointer')
        self.assertEqual(over['share_overrides'], {'tool-result': 0.05})

class LawAndRuntimeTest(unittest.TestCase):
    """法册与运行时的定标值（读原件，不自造数）。"""

    def test_law_unit_is_12000(self):
        reg = ca.load_registry()
        self.assertEqual(reg['kinds']['tool-result']['unit_budget_tokens'], TOOL_RESULT_UNIT)

    def test_law_header_records_the_ruling(self):
        text = (_wake.path('core_law') / 'context-kinds.toml').read_text(encoding='utf-8')
        self.assertIn('min(unit_budget_tokens, budget_share × 本轮装配预算)', text)
        self.assertIn('512K', text)
        self.assertIn('1M', text)
        self.assertIn('256K', text)
        self.assertIn('2026-11-21', text)

    def test_runtime_long_text_matches_unit(self):
        """runtime 的 LONG_TEXT＝单元上限×4 字符（12000×4＝48000）。"""
        self.assertEqual(ctxmod.LONG_TEXT, TOOL_RESULT_UNIT * 4)
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'target': 'engine/runtime/tests/unit/test_ctx_batch20_min_unit.py', 'env': {}, 'ledger': 'sandbox'}

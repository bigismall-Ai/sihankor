"""context-assembler 自测：指针形、id／source 规范形、单元闸 min() 语义、陈旧与交接。

跑法（以设备卡 acceptance_cmd 为准，cwd＝仓根）：
    python3 -m unittest discover -s toolkit/devices/context-assembler/tests

纯函数面：不动物件库、不写账、不读真册（注册表用内存最小表）。
"""
from __future__ import annotations

import _wake_stub

_wake_stub.ensure()

import unittest  # noqa: E402

import context_assembler as ca  # noqa: E402

REG = {'kinds': {'snippet': {'unit_budget_tokens': 50, 'budget_share': 0.4}}}


class ParseRefTest(unittest.TestCase):
    """指针两种形：artifact:<路径> 与 file:<路径>#L<a>-L<b>。"""

    def test_artifact_ref(self):
        self.assertEqual(ca.parse_ref('artifact:logs/a.json'), ('logs/a.json', None, None))

    def test_file_ref_with_line_span(self):
        self.assertEqual(ca.parse_ref('file:notes.md#L3-L9'), ('notes.md', 3, 9))

    def test_empty_ref_rejected(self):
        with self.assertRaises(ca.AssembleError):
            ca.parse_ref('   ')

    def test_bad_scheme_rejected(self):
        with self.assertRaises(ca.AssembleError):
            ca.parse_ref('blob:x')

    def test_file_ref_without_span_rejected(self):
        with self.assertRaises(ca.AssembleError):
            ca.parse_ref('file:notes.md')

    def test_reversed_span_rejected(self):
        with self.assertRaises(ca.AssembleError):
            ca.parse_ref('file:notes.md#L9-L3')

    def test_zero_line_rejected(self):
        with self.assertRaises(ca.AssembleError):
            ca.parse_ref('file:notes.md#L0-L3')


class CanonicalIdTest(unittest.TestCase):
    """id 规范形：ASCII 白名单；中文／零宽／首尾空白一律拒（只拒不改写）。"""

    def test_plain_id_accepted(self):
        self.assertEqual(ca.canonical_id('sect.1:tag#L2'), 'sect.1:tag#L2')

    def test_leading_space_rejected(self):
        with self.assertRaises(ca.AssembleError):
            ca.canonical_id(' sect')

    def test_zero_width_rejected(self):
        with self.assertRaises(ca.AssembleError):
            ca.canonical_id('sect\u200b')

    def test_chinese_rejected(self):
        with self.assertRaises(ca.AssembleError):
            ca.canonical_id('小节')


class CanonicalSourceTest(unittest.TestCase):
    """source 规范化：全角与零宽归到 tool: 前缀；缺／非串／空即拒。"""

    def test_fullwidth_prefix_normalized(self):
        self.assertEqual(ca.canonical_source({'source': 'ｔｏｏｌ:x'}, 's1'), 'tool:x')

    def test_zero_width_prefix_normalized(self):
        self.assertEqual(ca.canonical_source({'source': '\u200btool:x'}, 's1'), 'tool:x')

    def test_missing_source_rejected(self):
        with self.assertRaises(ca.AssembleError):
            ca.canonical_source({}, 's1')

    def test_non_string_source_rejected(self):
        with self.assertRaises(ca.AssembleError):
            ca.canonical_source({'source': 3}, 's1')

    def test_blank_source_rejected(self):
        with self.assertRaises(ca.AssembleError):
            ca.canonical_source({'source': '   '}, 's1')


class UnitGateTest(unittest.TestCase):
    """单元闸生效上限＝min(单元预算, 份额×本轮预算)；覆盖表同享。"""

    def test_share_cap_wins_when_smaller(self):
        gate = ca._unit_gate(REG, 'snippet', 100)
        self.assertEqual((gate['unit'], gate['share_cap'], gate['limit']), (50, 40, 40))

    def test_unit_wins_when_budget_is_large(self):
        self.assertEqual(ca._unit_gate(REG, 'snippet', 1000)['limit'], 50)

    def test_override_share_applies(self):
        gate = ca._unit_gate(REG, 'snippet', 200, {'snippet': 0.1})
        self.assertEqual((gate['share_cap'], gate['limit']), (20, 20))

    def test_no_budget_keeps_unit_only(self):
        self.assertEqual(ca._unit_gate(REG, 'snippet', None)['limit'], 50)


class StaleAndHandoffTest(unittest.TestCase):
    """陈旧传播与交接越权（子 ⊆ 父 ∪ 明借）。"""

    def test_version_bump_marks_stale(self):
        cards = [{'id': 'a', 'version': 'v1'}, {'id': 'b', 'version': 'v2'}]
        self.assertEqual(ca.stale(cards, {'a': 'v1', 'b': 'v3'}), ['b'])

    def test_unknown_id_is_not_stale(self):
        self.assertEqual(ca.stale([{'id': 'a', 'version': 'v1'}], {'other': 'v9'}), [])

    def test_handoff_within_parent_and_shared_passes(self):
        ca.check_handoff([{'id': 'a'}], [{'id': 'a'}, {'id': 'b'}], ['b'])

    def test_handoff_extra_card_rejected(self):
        with self.assertRaises(ca.AssembleError):
            ca.check_handoff([{'id': 'a'}], [{'id': 'a'}, {'id': 'b'}], [])


if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'none'}

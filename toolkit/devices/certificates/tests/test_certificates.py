"""certificates 自测：sorry／admit 词法扫描、#print axioms 解析、定理声明与语句取文。

跑法（以设备卡 acceptance_cmd 为准，cwd＝仓根）：
    python3 -m unittest discover -s toolkit/devices/certificates/tests

只测纯 Python 面（不跑 Lean、不读仓内证据件）：夹具一律落 tempfile 临时目录。
"""
from __future__ import annotations

import _wake_stub

_wake_stub.ensure()

import hashlib  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from pathlib import Path  # noqa: E402

import certificates  # noqa: E402

PROOF = """theorem foo (x : Nat) : x = x := rfl
lemma bar : True := trivial
#print axioms foo
#print axioms bar
"""


class LeanKeywordScanTest(unittest.TestCase):
    """sorry／admit 词法：注释、字符串、«引号标识符»、符号名邻接都不算。"""

    def test_bare_keyword_hit(self):
        self.assertEqual(certificates.lean_keyword_hits('admit'), [(1, 1, 'admit')])

    def test_keyword_on_second_line_with_column(self):
        self.assertEqual(certificates.lean_keyword_hits('example : True := by\n  sorry'),
                         [(2, 3, 'sorry')])

    def test_line_comment_ignored(self):
        self.assertEqual(certificates.lean_keyword_hits('-- sorry\n'), [])

    def test_nested_block_comment_ignored(self):
        self.assertEqual(certificates.lean_keyword_hits('/- outer /- inner -/ sorry -/'), [])

    def test_string_literal_ignored(self):
        self.assertEqual(certificates.lean_keyword_hits('def s := "sorry"'), [])

    def test_quoted_identifier_ignored(self):
        self.assertEqual(certificates.lean_keyword_hits('«sorry»'), [])

    def test_identifier_adjacency_ignored(self):
        self.assertEqual(certificates.lean_keyword_hits('intent.judge.admit'), [])
        self.assertEqual(certificates.lean_keyword_hits('admitFoo'), [])
        self.assertEqual(certificates.lean_keyword_hits('sorry_thing'), [])

    def test_multiple_hits_reported_in_order(self):
        hits = certificates.lean_keyword_hits('sorry\nadmit\n')
        self.assertEqual([w for _l, _c, w in hits], ['sorry', 'admit'])
        self.assertEqual([l for l, _c, _w in hits], [1, 2])


class PrintAxiomsParseTest(unittest.TestCase):
    """#print axioms 输出解析：零依赖、依赖表、认不出行三态。"""

    def test_zero_dependency(self):
        deps, bad = certificates.parse_print_axioms("'T' does not depend on any axioms")
        self.assertEqual(deps, {'T': []})
        self.assertEqual(bad, [])

    def test_dependency_list(self):
        deps, bad = certificates.parse_print_axioms(
            "'T' depends on axioms: [a, b]")
        self.assertEqual(deps, {'T': ['a', 'b']})
        self.assertEqual(bad, [])

    def test_unparsable_line_kept(self):
        deps, bad = certificates.parse_print_axioms(
            "'T' depends on axioms: [a")
        self.assertEqual(deps, {})
        self.assertEqual(len(bad), 1)

    def test_unrelated_lines_skipped(self):
        deps, bad = certificates.parse_print_axioms('info: build ok\nlean 4.36.0')
        self.assertEqual((deps, bad), ({}, []))


class AxiomsUsedRowsTest(unittest.TestCase):
    """证明文件 → axioms-used 行：deps 与 sha 真算，缺输出记 unparsed 并报红。"""

    def setUp(self):
        self.td = tempfile.mkdtemp()
        self.proof = Path(self.td) / 'AX-T.lean'
        self.proof.write_text(PROOF, encoding='utf-8')

    def test_rows_carry_real_sha_and_deps(self):
        rows, problems = certificates.collect_axioms_used(
            'AX-T', self.proof,
            "'foo' depends on axioms: [a]\n'bar' does not depend on any axioms")
        self.assertEqual(problems, [])
        self.assertEqual([r['theorem'] for r in rows], ['foo', 'bar'])
        self.assertEqual(rows[0]['deps'], ['a'])
        self.assertEqual(rows[1]['deps'], [])
        expected = hashlib.sha256(self.proof.read_bytes()).hexdigest()
        self.assertEqual({r['sha'] for r in rows}, {expected})
        lines = certificates.render_axioms_used(rows)
        self.assertEqual(lines[0].split('\t')[2], 'a')
        self.assertEqual(lines[1].split('\t')[2], '-')

    def test_missing_output_marks_unparsed(self):
        rows, problems = certificates.collect_axioms_used('AX-T', self.proof, '')
        self.assertTrue(problems)
        self.assertIn('解析不到', problems[0])
        self.assertIsNone(rows[0]['deps'])
        self.assertIn('\tunparsed\t', certificates.render_axioms_used(rows)[0])

    def test_proof_without_print_lines_is_red(self):
        bare = Path(self.td) / 'AX-BARE.lean'
        bare.write_text('theorem foo : True := trivial\n', encoding='utf-8')
        _rows, problems = certificates.collect_axioms_used('AX-BARE', bare, '')
        self.assertTrue(any('没有 #print axioms' in p for p in problems), problems)


class TheoremLookupTest(unittest.TestCase):
    """定理声明与语句取文：带不带命名空间前缀都认，取不到返回 None。"""

    def setUp(self):
        self.td = tempfile.mkdtemp()
        self.proof = Path(self.td) / 'TH.lean'
        self.proof.write_text(PROOF, encoding='utf-8')

    def test_declared_short_and_prefixed(self):
        self.assertTrue(certificates.theorem_declared(self.proof, 'foo'))
        self.assertTrue(certificates.theorem_declared(self.proof, 'ns.bar'))
        self.assertFalse(certificates.theorem_declared(self.proof, 'baz'))

    def test_type_text_normalized(self):
        self.assertEqual(certificates.theorem_type_text(self.proof, 'foo'),
                         '(x : Nat) : x = x')
        self.assertIsNone(certificates.theorem_type_text(self.proof, 'baz'))

    def test_normalize_statement_collapses_whitespace(self):
        self.assertEqual(certificates.normalize_statement('a\n  b\tc'), 'a b c')


class HelpUsageTest(unittest.TestCase):
    """--help／-h（唯一一个参数）：只回用法文本，不跑证书闸、不写任何生成件。"""

    def _run(self, flag: str) -> tuple[int, str]:
        import contextlib
        import io
        from unittest import mock

        def _boom(*_a, **_k):
            raise AssertionError('问用法时起了业务动作')

        buf = io.StringIO()
        with mock.patch.object(certificates, 'load_certificates', _boom), \
                mock.patch.object(certificates, 'load_formula_certificates', _boom), \
                mock.patch.object(certificates, 'selftest', _boom), \
                mock.patch.object(certificates, 'scan_sorry', _boom), \
                mock.patch.object(certificates, 'write_axioms_used', _boom), \
                contextlib.redirect_stdout(buf):
            rc = certificates.main([flag])
        return rc, buf.getvalue()

    def test_help_prints_usage_and_skips_gate(self):
        for flag in ('--help', '-h'):
            rc, out = self._run(flag)
            self.assertEqual(rc, 2, flag)
            self.assertIn('用法：', out, flag)
            self.assertIn('--selftest', out, flag)


if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'none'}

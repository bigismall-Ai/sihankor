"""formal（make_run_copy）自测：两条机械规则（去 [] ( 包裹、插注记块）与对表退出码。

跑法（以设备卡 acceptance_cmd 为准，cwd＝仓根）：
    python3 -m unittest discover -s toolkit/devices/formal/tests

只喂内存／tempfile 的 spec 文本，不读仓本位的 TLA 件。
"""
from __future__ import annotations

import _wake_stub

_wake_stub.ensure()

import contextlib  # noqa: E402
import io  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from pathlib import Path  # noqa: E402

import make_run_copy as mrc  # noqa: E402

SPEC = '''---- MODULE ClosureGate ----
EXTENDS Naturals

VARIABLES x

TypeOK == x \\in {0, 1}

Safety == [] (x = 0)
RuleMatchesTerminal == [] (x = 1)
ForcedSubmitCarriesSubmit == [] (x = 0 \\/ x = 1)
Foo == [] (x # 2)
Bar == [] (x # 3)

====
'''


class ModuleNameTest(unittest.TestCase):
    """模块名从 MODULE 头注读，读不出即 fail-closed。"""

    def test_reads_module_name(self):
        self.assertEqual(mrc.module_name(SPEC), 'ClosureGate')

    def test_missing_header_raises(self):
        with self.assertRaises(mrc.TransformError):
            mrc.module_name('EXTENDS Naturals\n')


class StripWrapperTest(unittest.TestCase):
    """规则①：只动 TypeOK 之后的性质行，命中处数必须恰为 5。"""

    def test_strips_exactly_five(self):
        text, hits = mrc.strip_temporal_wrapper(SPEC)
        self.assertEqual(hits, 5)
        self.assertNotIn('[] (', text)
        self.assertIn('TypeOK == x \\in {0, 1}', text)
        self.assertIn('Safety == (x = 0)', text)

    def test_wrapper_before_typeok_rejected(self):
        bad = SPEC.replace('TypeOK == x \\in {0, 1}', 'Safety0 == [] (x = 0)\nTypeOK == x \\in {0, 1}')
        with self.assertRaises(mrc.TransformError):
            mrc.strip_temporal_wrapper(bad)

    def test_wrong_hit_count_rejected(self):
        bad = SPEC.replace('Bar == [] (x # 3)\n', '')
        with self.assertRaises(mrc.TransformError):
            mrc.strip_temporal_wrapper(bad)

    def test_missing_typeok_rejected(self):
        with self.assertRaises(mrc.TransformError):
            mrc.strip_temporal_wrapper('Safety == [] (x = 0)\n')


class NoteBlockTest(unittest.TestCase):
    """规则②：注记块插在头部注释块之后（首个顶层声明行之前），逐字复用。"""

    def test_note_block_inserted_before_extends(self):
        out = mrc.insert_note_block(SPEC)
        self.assertTrue(out.startswith('---- MODULE ClosureGate ----\n'))
        self.assertIn(mrc.NOTE_BLOCK, out)
        self.assertLess(out.index(mrc.NOTE_BLOCK), out.index('EXTENDS Naturals'))

    def test_missing_top_level_line_rejected(self):
        with self.assertRaises(mrc.TransformError):
            mrc.insert_note_block('---- MODULE X ----\n(* only comment *)\n')


class BuildAndMainTest(unittest.TestCase):
    """整件与命令行：生成、落盘、对表绿／红、坏 spec 退 2。"""

    def setUp(self):
        self.td = tempfile.mkdtemp()
        self.spec = Path(self.td) / 'closure-gate.tla'
        self.spec.write_text(SPEC, encoding='utf-8')
        self.out = Path(self.td) / 'run-copy.tla'

    def test_build_applies_both_rules(self):
        built = mrc.build_run_copy(SPEC)
        stripped, hits = mrc.strip_temporal_wrapper(SPEC)
        self.assertEqual(mrc.module_name(SPEC), 'ClosureGate')
        self.assertEqual(hits, 5)
        self.assertNotIn('[] (', stripped)
        self.assertFalse([ln for ln in built.splitlines() if ln.startswith('Safety == [] (')])
        self.assertIn(mrc.NOTE_BLOCK, built)

    def test_main_writes_and_checks_green(self):
        expected = Path(self.td) / 'expected.tla'
        expected.write_text(mrc.build_run_copy(SPEC), encoding='utf-8')
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = mrc.main(['--spec', str(self.spec), '--out', str(self.out),
                             '--check', str(expected)])
        self.assertEqual(code, 0)
        self.assertEqual(self.out.read_text(encoding='utf-8'),
                         expected.read_text(encoding='utf-8'))
        self.assertIn('对表绿', out.getvalue())

    def test_main_check_mismatch_red(self):
        other = Path(self.td) / 'other.tla'
        other.write_text('not the run copy\n', encoding='utf-8')
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = mrc.main(['--spec', str(self.spec), '--check', str(other)])
        self.assertEqual(code, 1)
        self.assertIn('对表红', err.getvalue())

    def test_main_bad_spec_exit_two(self):
        bad = Path(self.td) / 'bad.tla'
        bad.write_text('EXTENDS Naturals\n', encoding='utf-8')
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = mrc.main(['--spec', str(bad), '--out', str(self.out)])
        self.assertEqual(code, 2)
        self.assertIn('生成失败', err.getvalue())


if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'none'}

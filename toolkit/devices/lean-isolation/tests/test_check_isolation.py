"""lean-isolation 自测：注释剥离、包外禁 mathlib、包内禁 sorry／一把梭、根目录参数三态。

跑法（以设备卡 acceptance_cmd 为准，cwd＝仓根）：
    python3 -m unittest discover -s toolkit/devices/lean-isolation/tests

夹具仓落 tempfile：造 lean/analysis 两个落点与包外件，逐件真扫。
"""
from __future__ import annotations

import _wake_stub

_wake_stub.ensure()

import contextlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from pathlib import Path  # noqa: E402

import check_isolation as ci  # noqa: E402


class StripCommentsTest(unittest.TestCase):
    """注释剥离保留换行；块注释可嵌套。"""

    def test_line_comment_removed(self):
        self.assertEqual(ci.strip_comments('a -- b\nc'), 'a \nc')

    def test_nested_block_comment_removed(self):
        self.assertEqual(ci.strip_comments('x /- c /- d -/ e -/ y'), 'x  y')

    def test_keeps_newlines_for_line_numbers(self):
        self.assertEqual(ci.strip_comments('/- a\nb -/'), '\n')


class ScanFileTest(unittest.TestCase):
    """单件扫描：包外 mathlib 与包内 sorry／一把梭各自命中，注释里的不算。"""

    def setUp(self):
        self.td = tempfile.mkdtemp()
        self.root = Path(self.td)
        self.pkg = Path(self.td, 'lean', 'analysis')
        self.pkg.mkdir(parents=True)

    def _write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
        return path

    def test_outside_mathlib_import_is_red(self):
        path = self._write('Core.lean', 'import Mathlib\n')
        hits = ci.scan_file(path, self.root)
        self.assertEqual(len(hits), 1)
        self.assertIn('包外文件 import mathlib', hits[0])

    def test_outside_mathlib_module_import_is_red(self):
        path = self._write('Core2.lean', 'import Mathlib.Tactic\n')
        self.assertEqual(len(ci.scan_file(path, self.root)), 1)

    def test_outside_plain_import_is_fine(self):
        path = self._write('Core3.lean', 'import Nat\n')
        self.assertEqual(ci.scan_file(path, self.root), [])

    def test_inside_sorry_is_red(self):
        path = self.pkg / 'A.lean'
        path.write_text('theorem t : True := by\n  sorry\n', encoding='utf-8')
        hits = ci.scan_file(path, self.root)
        self.assertEqual(len(hits), 1)
        self.assertIn('禁 `sorry`', hits[0])

    def test_inside_blunt_mathlib_is_red(self):
        path = self.pkg / 'B.lean'
        path.write_text('import Mathlib\n', encoding='utf-8')
        hits = ci.scan_file(path, self.root)
        self.assertEqual(len(hits), 1)
        self.assertIn('一把梭', hits[0])

    def test_inside_specific_mathlib_module_is_fine(self):
        path = self.pkg / 'C.lean'
        path.write_text('import Mathlib.Tactic\n', encoding='utf-8')
        self.assertEqual(ci.scan_file(path, self.root), [])

    def test_comment_sorry_not_counted(self):
        path = self.pkg / 'D.lean'
        path.write_text('-- sorry\n/- admit -/\ntheorem t : True := trivial\n', encoding='utf-8')
        self.assertEqual(ci.scan_file(path, self.root), [])


class MainTest(unittest.TestCase):
    """入口三态：全绿 0、有违例 1、根下没有 lean/analysis 2。"""

    def _run(self, root):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer), contextlib.redirect_stderr(io.StringIO()):
            code = ci.main(['--root', str(root)])
        return code, buffer.getvalue()

    def test_green_root_exits_zero(self):
        td = tempfile.mkdtemp()
        root = Path(td)
        pkg = root / 'lean' / 'analysis'
        pkg.mkdir(parents=True)
        (pkg / 'Ok.lean').write_text('theorem t : True := trivial\n', encoding='utf-8')
        code, out = self._run(root)
        self.assertEqual(code, 0)
        payload = json.loads(out.strip().splitlines()[-1])
        self.assertEqual(payload['status'], 'ok')
        self.assertEqual(payload['inside'], 1)
        self.assertEqual(payload['outside'], 0)

    def test_violation_exits_one(self):
        td = tempfile.mkdtemp()
        root = Path(td)
        (root / 'lean' / 'analysis').mkdir(parents=True)
        (root / 'Bad.lean').write_text('import Mathlib\n', encoding='utf-8')
        code, out = self._run(root)
        self.assertEqual(code, 1)
        payload = json.loads(out.strip().splitlines()[-1])
        self.assertEqual(payload['status'], 'fail')
        self.assertEqual(len(payload['violations']), 1)

    def test_missing_package_dir_exits_two(self):
        code, _out = self._run(Path(tempfile.mkdtemp()))
        self.assertEqual(code, 2)


if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'none'}

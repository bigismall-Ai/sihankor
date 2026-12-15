"""R43-W30 回归件——检索三件的返回面（search／glob_paths／symbol_search）。

覆盖口径（改仓单第二节，RET-01／RET-02）：
  一 **count 不混义**：三函数 ``count`` 一律＝本次返回条数，``count == len(返回列表)`` 逐一对表；
  二 **search 截断留痕**：``total``＝全部命中数、``truncated == total > count``、``matches`` 仍只取前 20；
  三 **非法正则退回显式声明**（RET-02）：合法正则 ``form == "regex"``／``fallback is False``，
     非法正则退回字面 ``form == "literal"``／``fallback is True``（并仍按字面子串命中）；
  四 **每命中指纹**：search 与 symbol_search 的 ``sha16`` 都等于该文件内容（UTF-8 文本）的 sha16；
  五 **glob_paths 截断留痕**：``total``＝截断前总数、``omitted == total - count``，旧字段（paths／limit／base／truncated）原样；
  六 **symbol_search 行文**：``line_text`` 与源文件该行去首尾空白后一致；``k`` 截断时 ``count == k``、``total > count``。

全部离线、临时目录夹具；不经网络、不碰生产页根。
"""
from __future__ import annotations
import desk_wake as _wake
import tempfile
import unittest
from pathlib import Path
from sihruntime.canon import sha16
from sihruntime.devices import glob_paths, search, symbol_search

NEEDLE = 'needle_marker'


class _TmpCase(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
        return path


class CountSemantics(_TmpCase):

    def test_search_count_is_returned_rows(self):
        for i in range(3):
            self.write(f'm{i}.py', f'{NEEDLE}\n')
        out = search(self.root, NEEDLE)
        self.assertEqual(out['count'], len(out['matches']))

    def test_glob_count_is_returned_rows(self):
        for i in range(3):
            self.write(f'g{i}.py', 'x\n')
        out = glob_paths(self.root, '**/*.py')
        self.assertEqual(out['count'], len(out['paths']))

    def test_symbol_count_is_returned_rows(self):
        self.write('pkg/syms.py', 'def alpha():\n    return 1\n')
        out = symbol_search(self.root, 'alpha', kind='def')
        self.assertEqual(out['count'], len(out['results']))


class SearchTruncation(_TmpCase):

    def test_over_twenty_hits_marks_truncated(self):
        for i in range(25):
            self.write(f'f{i:02d}.py', f'value = {i}  # {NEEDLE}\n')
        out = search(self.root, NEEDLE)
        self.assertGreater(out['total'], 20)
        self.assertEqual(out['count'], 20)
        self.assertIs(out['truncated'], True)
        self.assertEqual(len(out['matches']), 20)
        self.assertEqual(out['count'], len(out['matches']))
        for row in out['matches']:
            text = (self.root / row['path']).read_text(encoding='utf-8')
            self.assertEqual(row['sha16'], sha16(text))

    def test_under_twenty_hits_not_truncated(self):
        for i in range(3):
            self.write(f'f{i}.py', f'{NEEDLE}\n')
        out = search(self.root, NEEDLE)
        self.assertIs(out['truncated'], False)
        self.assertEqual(out['total'], out['count'])


class SearchForm(_TmpCase):

    def test_valid_regex_declares_regex(self):
        self.write('a.py', 'def alpha():\n    return 1\n')
        out = search(self.root, r'def \w+')
        self.assertEqual(out['form'], 'regex')
        self.assertIs(out['fallback'], False)
        self.assertTrue(out['matches'])

    def test_invalid_regex_falls_back_to_literal(self):
        self.write('b.py', 'items = [1, 2]\n')
        out = search(self.root, '[')
        self.assertEqual(out['form'], 'literal')
        self.assertIs(out['fallback'], True)
        self.assertTrue(out['matches'], '退回字面后应仍按子串命中')
        self.assertIn('[', out['matches'][0]['text'])


class GlobTruncation(_TmpCase):

    def test_limit_truncates_with_total_and_omitted(self):
        for i in range(5):
            self.write(f'g{i}.py', 'x\n')
        out = glob_paths(self.root, '**/*.py', limit=2)
        self.assertGreater(out['total'], 2)
        self.assertEqual(out['count'], 2)
        self.assertEqual(out['omitted'], out['total'] - out['count'])
        self.assertIs(out['truncated'], True)
        self.assertEqual(out['limit'], 2)
        self.assertEqual(out['count'], len(out['paths']))

    def test_no_truncation_zero_omitted(self):
        for i in range(5):
            self.write(f'g{i}.py', 'x\n')
        out = glob_paths(self.root, '**/*.py')
        self.assertEqual(out['omitted'], 0)
        self.assertIs(out['truncated'], False)


class SymbolLineAndFingerprint(_TmpCase):

    def test_line_text_and_sha16_match_source(self):
        src = 'def alpha():\n    return 1\n'
        self.write('pkg/syms.py', src)
        out = symbol_search(self.root, 'alpha', kind='def')
        self.assertTrue(out['results'])
        row = out['results'][0]
        self.assertEqual(row['line_text'], 'def alpha():')
        self.assertEqual(row['sha16'], sha16(src))
        self.assertEqual(row['line_text'], src.splitlines()[row['lineno'] - 1].strip())

    def test_k_truncation_counts(self):
        self.write('syms.py', 'def alpha():\n    return 1\n\ndef alphabet():\n    return 2\n\ndef myalpha():\n    return 3\n')
        out = symbol_search(self.root, 'alpha', kind='def', k=1)
        self.assertEqual(out['count'], 1)
        self.assertGreater(out['total'], out['count'])
        self.assertIs(out['truncated'], True)
        self.assertEqual(out['count'], len(out['results']))
        self.assertEqual(out['results'][0]['line_text'], 'def alpha():')


if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

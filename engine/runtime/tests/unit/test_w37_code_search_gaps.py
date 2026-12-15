"""R46-W37 回归件——本地代码检索三件的扫描面与检索单元四元组。

覆盖口径（改仓单第二节，RET-01／W27 P1-2）：
  一 ``search`` 扫描面跳过目录与 ``SYMBOL_SKIP_DIRS`` 同集合
     （``.git``／``node_modules``／``.venv``／``__pycache__``／``build``／``dist``）；
  二 ``search`` 读工作树根 ``.gitignore`` 的**简单规则**（目录规则与无斜杠文件规则；
     否定与通配不支持——遇即跳过）；
  三 ``search`` 每命中四元组：``path``／``line_span``／``file_sha``／``sha``；
     ``file_sha``＝``sha16``＝整文件指纹，``line_span``＝单行闭区间，
     ``sha``＝完整原行（含行首缩进）的 ``sha16``（不是 strip 后哈希）；
  四 ``symbol_search`` 的 def／ref／call 命中同样补齐 ``file_sha``／``line_span``／``sha``，
     且 ``sha`` 取截 200 之前的完整原行——``line_text`` 的截断不影响 ``sha``；
  五 旧字段（``pattern/form/fallback/count/total/truncated/matches``、
     ``results/line_text/sha16``）不丢、``count == len(返回列表)`` 保持；
  六 同一输入连跑两次 ``search`` 结果逐字节同（确定性）。

全部离线、临时目录夹具；不经网络、不碰生产页根。
"""
from __future__ import annotations
import desk_wake as _wake
import json
import tempfile
import unittest
from pathlib import Path
from sihruntime.canon import sha16
from sihruntime.devices import search, symbol_search

NEEDLE = 'needle_marker_w37'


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


class SearchSkipDirs(_TmpCase):

    def test_skips_symbol_skip_dirs(self):
        self.write('keep.py', f'x = "{NEEDLE}"\n')
        for name in ('node_modules', '.venv', 'build', 'dist', '__pycache__', '.git'):
            self.write(f'{name}/noise.py', f'x = "{NEEDLE}"\n')
        out = search(self.root, NEEDLE)
        paths = {row['path'] for row in out['matches']}
        self.assertEqual(paths, {'keep.py'})
        self.assertEqual(out['count'], 1)


class SearchGitignore(_TmpCase):

    def test_dir_and_no_slash_file_rules(self):
        self.write('.gitignore', '# comment\n\nignored_dir/\nignored.py\n')
        self.write('ignored_dir/a.py', f'x = "{NEEDLE}"\n')
        self.write('ignored.py', f'x = "{NEEDLE}"\n')
        self.write('keep.py', f'x = "{NEEDLE}"\n')
        out = search(self.root, NEEDLE)
        paths = {row['path'] for row in out['matches']}
        self.assertEqual(paths, {'keep.py'})

    def test_negation_and_wildcard_not_supported(self):
        self.write('.gitignore', '!keep.py\n*.log\n')
        self.write('keep.py', f'x = "{NEEDLE}"\n')
        self.write('noise.log', f'x = "{NEEDLE}"\n')
        py = search(self.root, NEEDLE)
        self.assertIn('keep.py', {row['path'] for row in py['matches']})
        logs = search(self.root, NEEDLE, '*.log')
        self.assertIn('noise.log', {row['path'] for row in logs['matches']})


class SearchUnitTuple(_TmpCase):

    def test_each_hit_has_unit_tuple(self):
        line1 = 'x = 0'
        line2 = f'    marker = "{NEEDLE}"'
        src = line1 + '\n' + line2 + '\n'
        self.write('unit.py', src)
        out = search(self.root, NEEDLE)
        row = out['matches'][0]
        self.assertEqual(row['line'], 2)
        self.assertEqual(row['file_sha'], sha16(src))
        self.assertEqual(row['sha16'], sha16(src))
        self.assertEqual(row['file_sha'], row['sha16'])
        self.assertEqual(row['line_span'], {'start': 2, 'end': 2})
        self.assertEqual(row['sha'], sha16(line2))
        self.assertEqual(row['text'], line2.strip())
        self.assertNotEqual(row['sha'], sha16(line2.strip()), 'sha 必须是含缩进的完整原行哈希')


class SymbolUnitTuple(_TmpCase):

    SRC = 'def alpha():\n    beta = alpha + "' + ('x' * 320) + '"\n    alpha()\n'

    def setUp(self):
        super().setUp()
        self.write('syms.py', self.SRC)

    def _rows(self, kind):
        return symbol_search(self.root, 'alpha', kind=kind)['results']

    def test_def_carries_unit_tuple(self):
        row = [r for r in self._rows('def') if r['lineno'] == 1][0]
        self.assertEqual(row['file_sha'], sha16(self.SRC))
        self.assertEqual(row['sha16'], sha16(self.SRC))
        self.assertEqual(row['file_sha'], row['sha16'])
        self.assertEqual(row['line_span'], {'start': 1, 'end': 1})
        self.assertEqual(row['sha'], sha16('def alpha():'))
        self.assertEqual(row['line_text'], 'def alpha():')

    def test_ref_sha_uses_full_line_before_truncation(self):
        row = [r for r in self._rows('ref') if r['lineno'] == 2][0]
        full = self.SRC.splitlines()[1]
        self.assertEqual(row['line_span'], {'start': 2, 'end': 2})
        self.assertEqual(row['sha'], sha16(full), 'sha 取截 200 之前的完整原行')
        self.assertEqual(row['line_text'], full.strip()[:200])
        self.assertEqual(len(row['line_text']), 200)

    def test_call_carries_unit_tuple(self):
        row = [r for r in self._rows('call') if r['lineno'] == 3][0]
        self.assertEqual(row['line_span'], {'start': 3, 'end': 3})
        self.assertEqual(row['sha'], sha16('    alpha()'))
        self.assertEqual(row['line_text'], 'alpha()')


class OldFieldsPreserved(_TmpCase):

    def test_search_old_fields_and_count(self):
        for i in range(3):
            self.write(f'f{i}.py', f'x = "{NEEDLE}"\n')
        out = search(self.root, NEEDLE)
        for key in ('pattern', 'form', 'fallback', 'count', 'total', 'truncated', 'matches'):
            self.assertIn(key, out)
        self.assertEqual(out['count'], len(out['matches']))
        for row in out['matches']:
            for key in ('path', 'line', 'text', 'sha16', 'file_sha', 'line_span', 'sha'):
                self.assertIn(key, row)

    def test_symbol_old_fields_and_count(self):
        self.write('syms.py', 'def alpha():\n    return 1\n')
        out = symbol_search(self.root, 'alpha', kind='def')
        for key in ('query', 'kind', 'results', 'count', 'total', 'truncated'):
            self.assertIn(key, out)
        self.assertEqual(out['count'], len(out['results']))
        for row in out['results']:
            for key in ('path', 'symbol', 'lineno', 'kind', 'score', 'line_text', 'sha16', 'file_sha', 'line_span', 'sha'):
                self.assertIn(key, row)


class SearchDeterminism(_TmpCase):

    def test_two_runs_byte_identical(self):
        self.write('b/a.py', f'x = "{NEEDLE}"\n{NEEDLE}\n')
        self.write('a.py', f'x = "{NEEDLE}"\n')
        self.write('c/x.py', f'x = "{NEEDLE}"\n')
        first = search(self.root, NEEDLE)
        second = search(self.root, NEEDLE)
        self.assertEqual(
            json.dumps(first, ensure_ascii=False, sort_keys=True),
            json.dumps(second, ensure_ascii=False, sort_keys=True),
        )


if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

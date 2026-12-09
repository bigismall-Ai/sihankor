"""推导边反例搜索开口考题面（test_derive_check_openings）——开口四面的自测。

四型（P4-B12·K-P2·derive-check）：
  一、books（读面）：模型书清单（册名／每册在册公式数／整册模型在场与否／夹具条数）。
  二、edges（读面）：推导边清单（子←父）＋悬空父指针。
  三、book（读面）：整册同书一致性（与门禁面同源的 `check_book`）。
  四、case（读面）：整册模型转成的种子 case（`model_case`）。

跑法（导入环境由命令/runner 给，本文件不改 sys.path）：
    python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）


全件只读：不写任何盘面（跑完断言盘面无新件）。
"""
from __future__ import annotations
import desk_wake as _wake
import json
import os
import sys
import unittest
from pathlib import Path
import desk_gateway as _desk
REPO = _wake.project_dir(Path(__file__))
TOOL = 'derive-check'
READ_ONLY_DIRS = (_wake.rel('core_mathematical_model'), _wake.rel('witness_fixtures'), str(Path(_wake.rel('generated')) / 'model'))

def _last_json(stdout: str) -> dict:
    for line in reversed(stdout.splitlines()):
        text = line.strip()
        if not text:
            continue
        return json.loads(text)
    raise AssertionError(f'命令无回执行：stdout={stdout!r}')

def _run(*argv: str) -> dict:
    """经总台跑 derive-check；回执＝末行 JSON＋exit＋stdout＋stderr。"""
    env = dict(os.environ) if None is None else dict(None)
    res = _desk.call({'tool': TOOL, 'face': 'cli',
                      'payload': {'project_dir': str(_wake.project_dir()),
                                  'return_streams': True},
                      'cli': {'argv': [str(a) for a in argv], 'env': env}})
    out = (res.get('streams') or {}).get('stdout', '') or ''
    err = (res.get('streams') or {}).get('stderr', '') or ''
    return {'exit': res.get('device_exit_code'), 'json': _last_json(out),
            'stdout': out, 'stderr': err, 'envelope': res}

def _snapshot() -> list[str]:
    out: list[str] = []
    for rel in READ_ONLY_DIRS:
        base = REPO.joinpath(*rel.split('/'))
        if not base.exists():
            continue
        out.extend((f'{rel}/{p.relative_to(base)}' for p in base.rglob('*') if p.is_file()))
    return sorted(out)

class BooksFaceTest(unittest.TestCase):
    """型一：books 读面。"""

    def test_10_books_lists_books_and_counts(self):
        res = _run('books')
        self.assertEqual(res['exit'], 0, res['stdout'])
        self.assertEqual(res['json']['status'], 'ok')
        detail = res['json']['detail']
        self.assertEqual(detail['count'], len(detail['books']))
        self.assertGreater(detail['facts'], 0, '模型书零条公式＝读面坏了')
        self.assertGreater(detail['cases'], 0, '夹具零条＝读面坏了')
        self.assertTrue(detail['books'], '册名清单空了')
        self.assertEqual(sum(detail['facts_per_book'].values()), detail['facts'])

    def test_11_books_rejects_extra_argument(self):
        """负例：books 是零参命令——多给参数即用法错（退 2）。"""
        res = _run('books', '多余')
        self.assertEqual(res['exit'], 2, res['stdout'])
        self.assertEqual(res['json']['status'], 'usage')

class EdgesFaceTest(unittest.TestCase):
    """型二：edges 读面。"""

    def test_20_edges_lists_child_parent_pairs(self):
        res = _run('edges')
        self.assertEqual(res['exit'], 0, res['stdout'])
        detail = res['json']['detail']
        self.assertEqual(detail['count'], len(detail['edges']))
        self.assertGreater(detail['count'], 0, '推导边清单空了')
        for row in detail['edges'][:20]:
            self.assertIn('child', row)
            self.assertIn('parent', row)
        self.assertIsInstance(detail['dangling'], list)

    def test_21_edges_rejects_extra_argument(self):
        """负例：edges 是零参命令——多给参数即用法错（退 2）。"""
        res = _run('edges', '多余')
        self.assertEqual(res['exit'], 2, res['stdout'])
        self.assertEqual(res['json']['status'], 'usage')

class BookFaceTest(unittest.TestCase):
    """型三：book 读面（整册同书一致性）。"""

    def test_30_book_reports_consistency_verdict(self):
        res = _run('book', '--book', 'tide-transaction')
        self.assertEqual(res['exit'], 0, res['stdout'])
        self.assertEqual(res['json']['status'], 'ok')
        detail = res['json']['detail']
        self.assertEqual(detail['book'], 'tide-transaction')
        self.assertGreater(detail['facts'], 0)
        self.assertIn(detail['verdict'], ('ok', 'yellow'))

    def test_31_book_rejects_unknown_book(self):
        """负例：册名不在册即用法错（退 2）——不许当空册读。"""
        res = _run('book', '--book', 'no-such-book')
        self.assertEqual(res['exit'], 2, res['stdout'])
        self.assertEqual(res['json']['status'], 'usage')

    def test_32_book_requires_book_argument(self):
        """负例：缺 --book 即用法错（退 2）。"""
        res = _run('book')
        self.assertEqual(res['exit'], 2, res['stdout'])
        self.assertEqual(res['json']['status'], 'usage')

class CaseFaceTest(unittest.TestCase):
    """型四：case 读面（整册模型的种子 case）。"""

    def test_40_case_returns_seed_for_fact(self):
        res = _run('case', '--book', 'tide-transaction', '--fact', 'TID-01')
        self.assertEqual(res['exit'], 0, res['stdout'])
        self.assertEqual(res['json']['status'], 'ok')
        detail = res['json']['detail']
        self.assertEqual(detail['fact'], 'TID-01')
        seed = detail['case']
        self.assertEqual(seed['fact'], 'TID-01')
        self.assertTrue(seed['expected'], '种子 case 的期望值应是真')
        self.assertIn('assign', seed)
        self.assertIn('fn', seed)

    def test_41_case_rejects_unknown_fact(self):
        """负例：公式不在册即用法错（退 2）——不许凭空造种子。"""
        res = _run('case', '--book', 'tide-transaction', '--fact', 'NOPE-1')
        self.assertEqual(res['exit'], 2, res['stdout'])
        self.assertEqual(res['json']['status'], 'usage')

    def test_42_case_rejects_unknown_book(self):
        """负例：整册模型不在场即用法错（退 2）——不许拿别的册的模型冒充。"""
        res = _run('case', '--book', 'no-such-book', '--fact', 'TID-01')
        self.assertEqual(res['exit'], 2, res['stdout'])
        self.assertEqual(res['json']['status'], 'usage')

    def test_43_case_requires_both_arguments(self):
        """负例：缺 --fact 即用法错（退 2）。"""
        res = _run('case', '--book', 'tide-transaction')
        self.assertEqual(res['exit'], 2, res['stdout'])
        self.assertEqual(res['json']['status'], 'usage')

class ReadOnlyTest(unittest.TestCase):
    """只读面不许落件（四个面各跑一遍，盘面无新件）。"""

    def test_50_openings_never_write(self):
        before = _snapshot()
        _run('books')
        _run('edges')
        _run('book', '--book', 'tide-transaction')
        _run('case', '--book', 'tide-transaction', '--fact', 'TID-01')
        self.assertEqual(before, _snapshot(), '只读面竟在盘上落了件')
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

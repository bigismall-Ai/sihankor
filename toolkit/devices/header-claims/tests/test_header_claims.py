"""header-claims 自测：声明↔检查对表（键闭集、锚点、检查真跑、无人引用、todo 形制）。

跑法（以设备卡 acceptance_cmd 为准，cwd＝仓根）：
    python3 -m unittest discover -s toolkit/devices/header-claims/tests
"""
from __future__ import annotations

import _wake_stub

_wake_stub.ensure()

import copy  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from pathlib import Path  # noqa: E402

import header_claims as hc  # noqa: E402

ANCHOR = '装载即验'


def _doc():
    return {'meta': {'schema': 't', 'ruling': 't'},
            'claim': [{'id': 'H1', 'where': 'law.md', 'anchor': ANCHOR,
                       'claim': '装载即验未知 kind', 'check': 'c1',
                       'status': 'implemented'}],
            'todo': []}


def _checks():
    return {'c1': ('装载检查', lambda: (True, 'ok'))}


class EvaluateTest(unittest.TestCase):
    """正常面：锚点在、检查登记且真跑通过，整表无红。"""

    def setUp(self):
        self.td = tempfile.mkdtemp()
        self.root = Path(self.td)
        (self.root / 'law.md').write_text(f'前文 {ANCHOR} 后文', encoding='utf-8')

    def test_well_formed_doc_passes(self):
        self.assertEqual(hc.evaluate(_doc(), _checks(), self.root), [])

    def test_check_is_really_run(self):
        calls = []

        def probe():
            calls.append(1)
            return (True, 'ok')

        hc.evaluate(_doc(), {'c1': ('探针', probe)}, self.root)
        self.assertEqual(calls, [1])


class EvaluateNegativeTest(unittest.TestCase):
    """坏料逐型：每型必须照样红（闸可杀）。"""

    def setUp(self):
        self.td = tempfile.mkdtemp()
        self.root = Path(self.td)
        (self.root / 'law.md').write_text(f'前文 {ANCHOR} 后文', encoding='utf-8')

    def test_missing_check_key(self):
        doc = _doc()
        doc['claim'][0].pop('check')
        self.assertTrue(any('缺键' in p for p in hc.evaluate(doc, _checks(), self.root)))

    def test_extra_key_rejected(self):
        doc = _doc()
        doc['claim'][0]['smuggled'] = 'x'
        self.assertTrue(any('多键' in p for p in hc.evaluate(doc, _checks(), self.root)))

    def test_duplicate_id(self):
        doc = _doc()
        doc['claim'].append(copy.deepcopy(doc['claim'][0]))
        self.assertTrue(any('id 重复' in p for p in hc.evaluate(doc, _checks(), self.root)))

    def test_bad_status(self):
        doc = _doc()
        doc['claim'][0]['status'] = 'promised'
        self.assertTrue(any('status 不在' in p for p in hc.evaluate(doc, _checks(), self.root)))

    def test_anchor_drift_is_red(self):
        doc = _doc()
        doc['claim'][0]['anchor'] = '法册里没有这句'
        self.assertTrue(any('锚点不在' in p for p in hc.evaluate(doc, _checks(), self.root)))

    def test_where_missing_on_disk(self):
        doc = _doc()
        doc['claim'][0]['where'] = 'gone.md'
        self.assertTrue(any('不在场' in p for p in hc.evaluate(doc, _checks(), self.root)))

    def test_unregistered_check(self):
        doc = _doc()
        doc['claim'][0]['check'] = 'ghost'
        self.assertTrue(any('未在声明检查件' in p for p in hc.evaluate(doc, _checks(), self.root)))

    def test_failing_check_is_red(self):
        problems = hc.evaluate(_doc(), {'c1': ('坏', lambda: (False, '没通过'))}, self.root)
        self.assertTrue(any('未通过' in p for p in problems), problems)

    def test_raising_check_is_red(self):
        def boom():
            raise RuntimeError('炸了')

        problems = hc.evaluate(_doc(), {'c1': ('炸', boom)}, self.root)
        self.assertTrue(any('抛异常' in p for p in problems), problems)

    def test_bad_result_shape(self):
        problems = hc.evaluate(_doc(), {'c1': ('形坏', lambda: True)}, self.root)
        self.assertTrue(any('返回形不合' in p for p in problems), problems)

    def test_unreferenced_check_is_red(self):
        table = _checks()
        table['dead'] = ('白写的检查', lambda: (True, 'ok'))
        problems = hc.evaluate(_doc(), table, self.root)
        self.assertTrue(any('无人引用' in p for p in problems), problems)

    def test_todo_missing_keys(self):
        doc = _doc()
        doc['todo'] = [{'id': 'T1', 'what': '没做'}]
        problems = hc.evaluate(doc, _checks(), self.root)
        self.assertTrue(any('候办也要说清' in p for p in problems), problems)


if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'none'}

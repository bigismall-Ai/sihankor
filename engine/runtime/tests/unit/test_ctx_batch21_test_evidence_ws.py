"""批 21：测试证据以空白结尾时，装配不得拒装（CTX-05 子串校验的真实 bug）。

SWE-bench 的 pylint-7277 与 pytest-8399 两单开臂**模型 0 调用**就整单失败：
`test_evidence_section` 对正文做了 `.strip()`，而物件库里的原文（规范 JSON）
保留了末尾空白；装配器按 CTX-05 校验「content 逐字出自 filtered_from 原文」，
strip 之后不再成子串，直接拒装。确定性 bug，不是模型问题。
"""
import json
import tempfile
import unittest
from pathlib import Path
from sihruntime import context as ctxmod
from sihruntime.context import test_evidence_section

class _Store:

    def __init__(self):
        self.objs = {}

    def put(self, obj):
        key = f'artifact:{len(self.objs):016x}.json'
        self.objs[key] = json.dumps(obj, ensure_ascii=False, sort_keys=True)
        return key

    def get(self, ref):
        return json.loads(self.objs[ref])

class TestEvidenceWhitespaceTest(unittest.TestCase):

    def _evidence(self, text, store):
        result = {'test_evidence': {'source_text': text}}
        ref = store.put(result)
        return {'text': text, 'artifact': ref, 'symbol': 'test_x'}

    def test_trailing_spaces_keep_substring(self):
        store = _Store()
        text = 'def test_x():\n    assert 1 == 1\n' + ' ' * 9
        ev = self._evidence(text, store)
        sec = test_evidence_section(ev, store)
        self.assertIsNotNone(sec)
        self.assertIn(sec['content'], store.objs[ev['artifact']])

    def test_trailing_newline_and_marker(self):
        store = _Store()
        text = 'def test_y():\n    assert 2 == 2\nE   '
        ev = self._evidence(text, store)
        sec = test_evidence_section(ev, store)
        self.assertIn(sec['content'], store.objs[ev['artifact']])

    def test_blank_text_still_skipped(self):
        store = _Store()
        ev = self._evidence('   \n  ', store)
        self.assertIsNone(test_evidence_section(ev, store))
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'target': 'engine/runtime/tests/unit/test_ctx_batch21_test_evidence_ws.py', 'env': {}, 'ledger': 'sandbox'}

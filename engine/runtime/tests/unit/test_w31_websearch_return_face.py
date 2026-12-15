"""W31：websearch 回执补 total_seen／truncated，账本摘要同步新返回字段。

全部离线：出网件走假 transport；不联网、不碰真实索引与 HOME。

覆盖（10 例）：
  一 后端返 12 条、k=8：count=8／total_seen=12／truncated=True，行仍带旧归一字段；
  二 后端返 5 条、k=8：count=5／total_seen=5／truncated=False；
  三 无 url 的行按旧口径先滤掉、不进 total_seen；
  四 缺配置仍抛错（search_backends 抛 SearchBackendError，设备面抛 DeviceError），
    不静默返回空；
  五 摘要 search：pattern／form／fallback／count／total／truncated 逐一断言；
  六 摘要 glob：旧三键＋total／omitted；
  七 摘要 symbol_search：保持旧五键不变；
  八 摘要 websearch：旧五键＋total_seen／truncated；
  九 空／缺字段的模拟结果喂摘要不抛错（缺 total_seen 给 0、缺 truncated 给 False）；
  十 packs 分支补 total_seen／truncated（上游截断前总数不回传，不臆造截断标记）。
"""
from __future__ import annotations
import desk_wake as _wake
import json
import os
import unittest
from pathlib import Path
from unittest import mock
from sihruntime import domainpacks, search_backends
from sihruntime.canon import sha16
from sihruntime.devices import DeviceError, websearch
from sihruntime.tools import Tools
REPO = _wake.project_dir(Path(__file__))
RUNTIME = _wake.path('engine_runtime')
ENV_KEYS = ('SIH_SEARCH_URL', 'SIH_SEARCH_BACKEND', 'SIH_SEARCH_RERANK')

def _resp(doc, status: int=200) -> dict:
    return {'status': status, 'headers': {'Content-Type': 'application/json'}, 'body': json.dumps(doc).encode('utf-8')}

def _rows(count: int) -> list[dict]:
    return [{'title': f'R{index}', 'url': f'https://r.example/{index}', 'content': f'snip {index}', 'publishedDate': '2026-11-01'} for index in range(count)]

class ReturnFace(unittest.TestCase):
    """返回面：`total_seen` 记录「url 过滤后、cap 切片前」的条数。"""

    def setUp(self):
        self._saved = {key: os.environ.get(key) for key in ENV_KEYS}
        for key in ENV_KEYS:
            os.environ.pop(key, None)
        os.environ['SIH_SEARCH_URL'] = 'http://localhost:8080'

    def tearDown(self):
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def _fake(self, doc: dict):

        def transport(method, url, headers=None, body=None, timeout=None):
            return _resp(doc)
        return transport

    def test_12_seen_8_kept_is_truncated(self):
        out = search_backends.search('alpha', k=8, backend='searxng', transport=self._fake({'results': _rows(12)}))
        self.assertEqual(out['count'], 8)
        self.assertEqual(len(out['results']), 8)
        self.assertEqual(out['total_seen'], 12)
        self.assertIs(out['truncated'], True)
        self.assertEqual(out['k'], 8)
        for row in out['results']:
            self.assertEqual(set(row), {'title', 'url', 'snippet', 'published', 'engine', 'snippet_sha16'})
            self.assertTrue(row['url'].startswith('https://r.example/'))
            self.assertEqual(row['published'], '2026-11-01')
            self.assertEqual(row['snippet_sha16'], sha16(row['snippet']))

    def test_5_seen_8_kept_is_not_truncated(self):
        out = search_backends.search('alpha', k=8, backend='searxng', transport=self._fake({'results': _rows(5)}))
        self.assertEqual(out['count'], 5)
        self.assertEqual(len(out['results']), 5)
        self.assertEqual(out['total_seen'], 5)
        self.assertIs(out['truncated'], False)

    def test_rows_without_url_are_filtered_before_total_seen(self):
        doc = {'results': _rows(3) + [{'title': 'no-url', 'content': 'x'}] * 2}
        out = search_backends.search('alpha', k=8, backend='searxng', transport=self._fake(doc))
        self.assertEqual(out['count'], 3)
        self.assertEqual(out['total_seen'], 3, '无 url 的行按旧口径先滤掉，不进 total_seen')
        self.assertIs(out['truncated'], False)

    def test_packs_branch_carries_total_seen_and_no_truncation(self):
        stub = {'query': 'alpha', 'packs': ['pp'], 'results': [{'url': 'https://p.example/1'}, {'url': 'https://p.example/2'}], 'count': 2, 'k': 5, 'engine': 'local', 'partial': True, 'missing_leaves': ['pp/xx'], 'no_stats': [], 'status': 'degraded'}
        with mock.patch.object(domainpacks, 'search_packs', return_value=dict(stub)):
            out = search_backends.search('alpha', k=5, packs=['pp'])
        self.assertEqual(out['backend'], 'local')
        self.assertTrue(out['partial'], '旧降级键照旧保留')
        self.assertEqual(out['missing_leaves'], ['pp/xx'])
        self.assertEqual(out['total_seen'], len(out['results']))
        self.assertIs(out['truncated'], False, 'packs 上游截断前总数不回传，本回执不臆造截断标记')

    def test_missing_config_fails_loud(self):
        os.environ.pop('SIH_SEARCH_URL', None)
        with self.assertRaises(search_backends.SearchBackendError) as caught:
            search_backends.search('alpha', backend='searxng', transport=self._fake({'results': _rows(1)}))
        self.assertIn('SIH_SEARCH_URL', str(caught.exception))
        with self.assertRaises(DeviceError) as device:
            websearch(Path('.'), 'alpha', backend='searxng', transport=self._fake({'results': _rows(1)}))
        self.assertIn('SIH_SEARCH_URL', str(device.exception))

class SummaryFace(unittest.TestCase):
    """账本摘要（`Tools._summary`）与本单新返回字段同步，缺字段不抛 KeyError。"""

    def test_search_summary_has_form_fallback_total_truncated(self):
        summary = Tools._summary('search', {'pattern': 'needle', 'form': 'regex', 'fallback': True, 'count': 3, 'total': 9, 'truncated': True})
        self.assertEqual(summary, {'pattern': 'needle', 'form': 'regex', 'fallback': True, 'count': 3, 'total': 9, 'truncated': True})

    def test_glob_summary_keeps_old_keys_and_adds_total_omitted(self):
        summary = Tools._summary('glob', {'pattern': '**/*.py', 'count': 2, 'truncated': True, 'total': 7, 'omitted': 5})
        self.assertEqual(summary, {'pattern': '**/*.py', 'count': 2, 'truncated': True, 'total': 7, 'omitted': 5})

    def test_symbol_search_summary_is_unchanged(self):
        summary = Tools._summary('symbol_search', {'query': 'parse', 'kind': 'def', 'count': 2, 'total': 5, 'truncated': True})
        self.assertEqual(summary, {'query': 'parse', 'kind': 'def', 'count': 2, 'total': 5, 'truncated': True})

    def test_websearch_summary_adds_total_seen_and_truncated(self):
        rows = [{'url': 'https://a.example/1', 'snippet': 'x'}, {'url': 'https://a.example/2', 'snippet': 'y'}]
        summary = Tools._summary('websearch', {'backend': 'local', 'status': 'ok', 'results': rows, 'count': 2, 'total_seen': 12, 'truncated': True})
        self.assertEqual(summary['url'], 'https://a.example/1')
        self.assertEqual(summary['status'], 'ok')
        self.assertEqual(len(summary['sha16']), 16)
        self.assertEqual(summary['backend'], 'local')
        self.assertEqual(summary['count'], 2)
        self.assertEqual(summary['total_seen'], 12)
        self.assertIs(summary['truncated'], True)

    def test_missing_fields_do_not_raise(self):
        for tool in ('search', 'glob', 'symbol_search', 'websearch'):
            summary = Tools._summary(tool, {})
            self.assertIsInstance(summary, dict, tool)
        websearch_summary = Tools._summary('websearch', {})
        self.assertEqual(websearch_summary['total_seen'], 0, 'mock 结果没有 total_seen 时给 0')
        self.assertIs(websearch_summary['truncated'], False)
        self.assertEqual(websearch_summary['count'], 0)
        self.assertEqual(websearch_summary['url'], '')
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

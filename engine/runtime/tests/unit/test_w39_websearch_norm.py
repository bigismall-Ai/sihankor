"""W39：检索面补确定性（RET-02 规范形／RET-04 同分兜底／RET-06 单元唯一）。

全部离线：出网件走假 transport；packs 分支 mock `domainpacks.search_packs`；
不联网、不碰真实索引与 HOME。

覆盖（13 例）：
  一 canon_query 幂等（连续两次相等）；
  二 前后／中间多空白折叠（全角空格按 Python `\\s` 一并折叠）；
  三 中文与大小写不被改写；
  四 search() 走 searxng 假 transport，q 参数与返回体 query 均为规范形；
  五 重复 URL（大小写／utm_／fragment 归一后相同）只留首次；
  六 去重后可见条数 > k：total_seen／truncated 如实报；
  七 去重后可见条数 <= k：truncated False；
  八 score_rows 同分按 url 升序（输入顺序置换不变）；
  九 score_rows 同 url 同分按 title 升序；
  十 score_rows 同 url／title／同分按 snippet_sha16 升序；
  十一 旧返回键与行键仍齐（dropped_duplicates 为增量）；
  十二 packs 分支按规范化 URL 去重，非 URL 行保留；
  十三 空 query／非法 k 旧报错保持。
"""
from __future__ import annotations

import json
import os
import unittest
import urllib.parse
from unittest import mock

from sihruntime import domainpacks, search_backends
from sihruntime.canon import sha16

ENV_KEYS = ('SIH_SEARCH_URL', 'SIH_SEARCH_BACKEND', 'SIH_SEARCH_RERANK')


def _resp(doc: dict, status: int = 200) -> dict:
    return {'status': status, 'headers': {'Content-Type': 'application/json'},
            'body': json.dumps(doc).encode('utf-8')}


def _row(title: str, url: str, content: str = 'snip',
         published: str = '2026-11-01') -> dict:
    return {'title': title, 'url': url, 'content': content,
            'publishedDate': published}


def _plain(title: str, url: str, snippet: str, published=None) -> dict:
    return {'title': title, 'url': url, 'snippet': snippet,
            'published': published, 'engine': 't',
            'snippet_sha16': sha16(snippet)}


class _EnvCase(unittest.TestCase):
    """隔离检索环境变量：setUp 全清，tearDown 还原。"""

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


class CanonQueryTests(unittest.TestCase):

    def test_idempotent(self):
        for text in ('  alpha   beta  ', '检索\t模型 书', 'A\nB\r\nC', '', '   '):
            once = search_backends.canon_query(text)
            self.assertEqual(search_backends.canon_query(once), once, text)

    def test_folds_whitespace_and_fullwidth(self):
        self.assertEqual(search_backends.canon_query('  alpha \t\n  beta   gamma '),
                         'alpha beta gamma')
        # Python `\s` 对 str 也含全角空格（U+3000），折叠成单个 ASCII 空格。
        self.assertEqual(search_backends.canon_query('检索　模型\t书'), '检索 模型 书')
        self.assertEqual(search_backends.canon_query('   '), '')
        self.assertEqual(search_backends.canon_query(None), '')

    def test_preserves_case_and_script(self):
        self.assertEqual(search_backends.canon_query('Hello   WORLD'), 'Hello WORLD')
        self.assertEqual(search_backends.canon_query('中文  检索'), '中文 检索')


class SearchCanonQueryTests(_EnvCase):

    def test_search_uses_canonical_query_in_request_and_return(self):
        seen = {}

        def transport(method, url, headers=None, body=None, timeout=None):
            seen['url'] = url
            return _resp({'results': [_row('R1', 'https://r.example/1')]})

        out = search_backends.search('  alpha \t\n beta  ', k=5,
                                     backend='searxng', transport=transport)
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(seen['url']).query)
        self.assertEqual(query['q'][0], 'alpha beta')
        self.assertEqual(out['query'], 'alpha beta')


class DedupeTests(_EnvCase):

    def test_duplicate_urls_keep_first_only(self):
        doc = {'results': [
            _row('first', 'https://x.example/a'),
            _row('case', 'https://X.Example/a#frag'),
            _row('utm', 'https://x.example/a?utm_source=t'),
            _row('other', 'https://x.example/b'),
        ]}
        out = search_backends.search('alpha', k=8, backend='searxng',
                                     transport=self._fake(doc))
        self.assertEqual([row['url'] for row in out['results']],
                         ['https://x.example/a', 'https://x.example/b'])
        self.assertEqual(out['results'][0]['title'], 'first', '保留首次出现')
        self.assertEqual(out['count'], 2)
        self.assertEqual(out['total_seen'], 2, '去重后的有效行数即截断前总数')
        self.assertIs(out['truncated'], False)
        self.assertEqual(out['dropped_duplicates'], 2)

    def test_truncated_after_dedupe_when_unique_rows_exceed_k(self):
        doc = {'results': [_row(f'R{i}', f'https://u.example/{i}')
                           for i in range(6)] + [
            _row('dup0', 'https://U.example/0#x'),
            _row('dup1', 'https://u.example/1?utm_medium=y'),
        ]}
        out = search_backends.search('alpha', k=3, backend='searxng',
                                     transport=self._fake(doc))
        self.assertEqual(out['count'], 3)
        self.assertEqual(len(out['results']), 3)
        self.assertEqual(out['total_seen'], 6)
        self.assertIs(out['truncated'], True)
        self.assertEqual(out['dropped_duplicates'], 2)

    def test_not_truncated_when_unique_rows_within_k(self):
        doc = {'results': [
            _row('a', 'https://v.example/a'),
            _row('dup', 'https://V.example/a#frag'),
            _row('b', 'https://v.example/b'),
        ]}
        out = search_backends.search('alpha', k=8, backend='searxng',
                                     transport=self._fake(doc))
        self.assertEqual(out['count'], 2)
        self.assertEqual(out['total_seen'], 2)
        self.assertIs(out['truncated'], False)
        self.assertEqual(out['dropped_duplicates'], 1)


class ScoreRowsTieBreakTests(unittest.TestCase):

    def test_tie_breaks_by_url_and_permutation_invariant(self):
        a = _plain('same', 'https://a.example/1', 'same snip')
        b = _plain('same', 'https://b.example/2', 'same snip')
        left = search_backends.score_rows('zzz', [dict(b), dict(a)])
        right = search_backends.score_rows('zzz', [dict(a), dict(b)])
        self.assertEqual(left[0]['rerank_score'], left[1]['rerank_score'])
        self.assertEqual([row['url'] for row in left],
                         ['https://a.example/1', 'https://b.example/2'])
        self.assertEqual([row['url'] for row in left],
                         [row['url'] for row in right])

    def test_tie_breaks_by_title_when_url_equal(self):
        a = _plain('alpha', 'https://t.example/x', 'same snip')
        b = _plain('beta', 'https://t.example/x', 'same snip')
        for rows in ([dict(b), dict(a)], [dict(a), dict(b)]):
            out = search_backends.score_rows('zzz', rows)
            self.assertEqual([row['title'] for row in out], ['alpha', 'beta'])

    def test_tie_breaks_by_snippet_sha16(self):
        a = _plain('same', 'https://t.example/x', 'snip A')
        b = _plain('same', 'https://t.example/x', 'snip B')
        expected = sorted([a['snippet_sha16'], b['snippet_sha16']])
        for rows in ([dict(b), dict(a)], [dict(a), dict(b)]):
            out = search_backends.score_rows('zzz', rows)
            self.assertEqual([row['snippet_sha16'] for row in out], expected)


class ReturnFaceTests(_EnvCase):

    def test_old_top_level_and_row_keys_remain(self):
        out = search_backends.search('alpha', k=5, backend='searxng',
                                     transport=self._fake({'results': [
                                         _row('R1', 'https://r.example/1')]}))
        for key in ('backend', 'query', 'fetched_at', 'results', 'count', 'k',
                    'reranked', 'status', 'total_seen', 'truncated'):
            self.assertIn(key, out)
        self.assertEqual(out['dropped_duplicates'], 0)
        for row in out['results']:
            for key in ('title', 'url', 'snippet', 'published', 'engine',
                        'snippet_sha16'):
                self.assertIn(key, row)
        self.assertEqual(out['results'][0]['snippet_sha16'],
                         sha16(out['results'][0]['snippet']))


class ErrorsTests(_EnvCase):

    def test_empty_query_rejected(self):
        for empty in (None, '', '   ', '\t\n '):
            with self.assertRaises(search_backends.SearchBackendError) as caught:
                search_backends.search(empty, k=5, backend='searxng',
                                       transport=self._fake({'results': []}))
            self.assertIn('websearch 缺 query（搜索词不能为空）',
                          str(caught.exception))

    def test_bad_k_rejected(self):
        with self.assertRaises(search_backends.SearchBackendError) as caught:
            search_backends.search('alpha', k=0, backend='searxng')
        self.assertIn('1..50', str(caught.exception))
        with self.assertRaises(search_backends.SearchBackendError) as caught:
            search_backends.search('alpha', k='x', backend='searxng')
        self.assertIn('必须是整数', str(caught.exception))


class PacksDedupeTests(_EnvCase):

    def test_packs_branch_dedupes_urls_and_keeps_non_url_rows(self):
        stub = {
            'query': '  alpha  beta ', 'packs': ['pp'],
            'results': [
                {'url': 'https://p.example/1', 'title': 'first'},
                {'url': 'https://P.example/1#frag', 'title': 'dup'},
                {'url': 'https://p.example/2', 'title': 'other'},
                {'title': 'no-url', 'snippet': 'x'},
            ],
            'count': 4, 'k': 5, 'engine': 'local', 'partial': False,
            'missing_leaves': [], 'no_stats': [], 'status': 'ok',
        }
        with mock.patch.object(domainpacks, 'search_packs', return_value=dict(stub)):
            out = search_backends.search('  alpha \t beta  ', k=5, packs=['pp'])
        self.assertEqual([row.get('url') for row in out['results']],
                         ['https://p.example/1', 'https://p.example/2', None])
        self.assertEqual(out['count'], 3)
        self.assertEqual(out['total_seen'], 3)
        self.assertIs(out['truncated'], False)
        self.assertEqual(out['dropped_duplicates'], 1)
        self.assertEqual(out['query'], 'alpha beta')


if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

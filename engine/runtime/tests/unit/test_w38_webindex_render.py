"""R46-W38：自研索引的「可重渲」投影与防手改校验（RET-07 webindex 侧）。

判据 `project(index) ∧ idempotent(index) ∧ ¬in_repo(index) ∧
(hand_edited(out(index)) → hash(out(index)) ≠ hash(render(index)))`：

  投影    `render_index` 从 docs 行＋blobstore 正文重算倒排，给逻辑指纹；
  幂等    同一卷两次 `render_index` 返回同一 `render_sha16`；
  不进仓  卷路径任一祖先含 `.git` → `in_repo=True`、`verify_index.ok=False`；
  人改    docs 字段／`docs_fts` 倒排被手改 → `actual_sha16 ≠ rendered_sha16`。

全部离线：卷、blobstore、词表都在临时目录；不抓网、不碰用户目录。
"""
from __future__ import annotations
import desk_wake as _wake
import contextlib
import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from sihruntime import webindex
from sihruntime.canon import sha16
from sihruntime.cli import build_parser
REPO = _wake.project_dir(Path(__file__))
RUNTIME = _wake.path('engine_runtime')
DOCS = [('https://render.example/a', '合同与刑法', '本合同自签订之日起生效。刑法第二百六十四条规定盗窃罪的量刑。'), ('https://render.example/b', '刑法修正案', '中华人民共和国刑法修正案对相关条文作了修改；合同条款照旧有效。'), ('https://render.example/c', '算法说明', 'graph traversal algorithm and quick_sort implementation notes。')]


def _digest(title: str, body: str) -> str:
    return sha16(f'{title}\n{body}')


def _last_json(text: str) -> dict:
    lines = [line for line in text.splitlines() if line.strip()]
    return json.loads(lines[-1])


class _Volume(unittest.TestCase):
    """临时卷：直接走 `_connect`／`_index_doc` 落语料（不抓网）。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.db = self.root / 'webindex-r46w38.sqlite'

    def tearDown(self):
        self._tmp.cleanup()

    def build(self, docs=DOCS, *, finalize: bool = True) -> Path:
        conn, _path = webindex._connect(self.db, tokenizer='unicode61')
        try:
            with conn:
                for url, title, body in docs:
                    webindex._index_doc(conn, 1, url, title, body,
                                        _digest(title, body),
                                        '2026-01-01T00:00:00Z')
        finally:
            conn.close()
        if finalize:
            webindex.rebuild_terms(self.db)
        return self.db

    def write(self, sql: str, params=()) -> None:
        conn = sqlite3.connect(str(self.db))
        try:
            with conn:
                conn.execute(sql, params)
        finally:
            conn.close()


class RenderProjection(_Volume):

    def test_01_render_twice_same_fingerprint(self):
        self.build()
        first = webindex.render_index(self.db)
        second = webindex.render_index(self.db)
        self.assertEqual(first['render_sha16'], second['render_sha16'])
        self.assertEqual(first['docs'], 3)
        self.assertEqual(first['tokenizer'], 'unicode61')
        self.assertGreater(first['terms'], 0)
        self.assertGreater(first['fts_terms'], 0)
        self.assertEqual(first['path'], str(self.db))
        print(f"\n[r46w38] render×2 同指纹：{first['render_sha16']}"
              f"（docs={first['docs']} terms={first['terms']}"
              f" fts_terms={first['fts_terms']}）")

    def test_02_clean_volume_verifies(self):
        self.build()
        report = webindex.verify_index(self.db)
        self.assertTrue(report['ok'])
        self.assertFalse(report['in_repo'])
        self.assertEqual(report['actual_sha16'], report['rendered_sha16'])
        self.assertEqual(report['docs'], 3)
        print(f"\n[r46w38] 干净卷 verify ok：actual={report['actual_sha16']}"
              f" rendered={report['rendered_sha16']} in_repo={report['in_repo']}")

    def test_03_legacy_volume_without_terms_verifies(self):
        """旧卷（无词表、FTS 不编码）在同一口径下仍可核：ok=True。"""
        self.build(finalize=False)
        report = webindex.verify_index(self.db)
        self.assertTrue(report['ok'])
        self.assertEqual(report['terms'], 0)
        self.assertEqual(report['terms_sha16'], '')


class HandEdit(_Volume):

    def setUp(self):
        super().setUp()
        self.build()

    def test_04_title_edit_mismatches(self):
        self.write("UPDATE docs SET title=? WHERE url=?",
                   ('被手改的标题 (hand edited)', 'https://render.example/a'))
        report = webindex.verify_index(self.db)
        self.assertFalse(report['ok'])
        self.assertNotEqual(report['actual_sha16'], report['rendered_sha16'])
        print(f"\n[r46w38] 手改 docs.title：actual={report['actual_sha16']}"
              f" rendered={report['rendered_sha16']} ok={report['ok']}")

    def test_05_fts_insert_mismatches(self):
        """contentless FTS 手插一行：倒排多出词项，现存≠重渲。"""
        self.write("INSERT INTO docs_fts(rowid,title,body) VALUES(?,?,?)",
                   (987654, '盗插的倒排行', 'smuggled inverted row token'))
        report = webindex.verify_index(self.db)
        self.assertFalse(report['ok'])
        self.assertNotEqual(report['actual_sha16'], report['rendered_sha16'])
        print(f"\n[r46w38] 手插 docs_fts：actual={report['actual_sha16']}"
              f" rendered={report['rendered_sha16']} ok={report['ok']}")

    def test_06_fts_delete_mismatches(self):
        """contentless FTS 删一行（contentless_delete=1 的普通 DELETE）：现存≠重渲。"""
        rowid = self._rowid('https://render.example/b')
        self.write("DELETE FROM docs_fts WHERE rowid=?", (rowid,))
        report = webindex.verify_index(self.db)
        self.assertFalse(report['ok'])
        self.assertNotEqual(report['actual_sha16'], report['rendered_sha16'])
        print(f"\n[r46w38] 手删 docs_fts(rowid={rowid})：actual={report['actual_sha16']}"
              f" rendered={report['rendered_sha16']} ok={report['ok']}")

    def _rowid(self, url: str) -> int:
        conn = sqlite3.connect(str(self.db))
        try:
            return int(conn.execute("SELECT id FROM docs WHERE url=?", (url,))
                       .fetchone()[0])
        finally:
            conn.close()


class RepoGuard(_Volume):

    def test_07_volume_inside_git_is_not_ok(self):
        repo = self.root / 'fake-repo'
        repo.mkdir()
        (repo / '.git').mkdir()
        self.db = repo / 'webindex.sqlite'
        self.build()
        report = webindex.verify_index(self.db)
        self.assertTrue(report['in_repo'])
        self.assertFalse(report['ok'])
        self.assertEqual(report['in_repo_root'], str(repo.resolve()))
        self.assertEqual(report['actual_sha16'], report['rendered_sha16'])
        print(f"\n[r46w38] 卷在仓内：in_repo={report['in_repo']}"
              f" root={report['in_repo_root']} ok={report['ok']}")


class RenderOut(_Volume):

    def test_08_render_out_writes_new_volume(self):
        self.build()
        before = webindex.render_index(self.db)
        out = self.root / 'rendered.sqlite'
        report = webindex.render_index(self.db, out=out)
        self.assertEqual(report['render_sha16'], before['render_sha16'])
        self.assertTrue(Path(report['out']).is_file())
        fresh = webindex.verify_index(out)
        self.assertTrue(fresh['ok'])
        self.assertEqual(fresh['actual_sha16'], before['render_sha16'])
        self.assertEqual(fresh['docs'], before['docs'])
        after = webindex.render_index(self.db)
        self.assertEqual(after['render_sha16'], before['render_sha16'])
        with self.assertRaises(webindex.WebIndexError):
            webindex.render_index(self.db, out=self.db)


class CliSurface(_Volume):

    def _run(self, argv: list[str]) -> tuple[int, str]:
        parser = build_parser()
        args = parser.parse_args(argv)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = args.func(args)
        return code, buf.getvalue()

    def test_09_render_index_cli(self):
        self.build()
        code, text = self._run(['webindex', 'render-index', '--path', str(self.db)])
        self.assertEqual(code, 0)
        payload = _last_json(text)
        self.assertEqual(payload['status'], 'ok')
        detail = payload['detail']
        self.assertEqual(detail['op'], 'render-index')
        self.assertIn('render_sha16', detail)
        self.assertEqual(detail['docs'], 3)

    def test_10_verify_index_cli_exit_codes(self):
        self.build()
        code, text = self._run(['webindex', 'verify-index', '--path', str(self.db)])
        self.assertEqual(code, 0)
        detail = _last_json(text)['detail']
        self.assertTrue(detail['ok'])
        self.assertFalse(detail['in_repo'])
        self.write("UPDATE docs SET title=? WHERE url=?",
                   ('被手改的标题', 'https://render.example/c'))
        code, text = self._run(['webindex', 'verify-index', '--path', str(self.db)])
        self.assertEqual(code, 1)
        payload = _last_json(text)
        self.assertEqual(payload['status'], 'red')
        self.assertFalse(payload['detail']['ok'])
        self.assertNotEqual(payload['detail']['actual_sha16'],
                            payload['detail']['rendered_sha16'])


class LegacyBehavior(_Volume):

    def test_11_search_and_stats_still_work(self):
        self.build()
        rows = webindex.local_search('traversal', k=10, path=self.db)
        self.assertTrue(rows)
        self.assertTrue(all(row['terms'] == 'present' for row in rows))
        report = webindex.stats(path=self.db)
        self.assertEqual(report['docs'], 3)
        self.assertGreater(report['terms'], 0)


if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

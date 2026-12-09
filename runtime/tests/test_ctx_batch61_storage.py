"""批 61：索引存储结构改造（正文进 blobstore／FTS contentless／链接图压缩）。

全部离线：卷与 blobstore 都落临时目录；需要网页的两例只起本机
`127.0.0.1` 临时 HTTP 服务，不抓外网、不碰用户目录。

覆盖（11 例）：
  一  写入→按 rowid 取正文逐字节一致，body_sha16 与 blobstore 键对上；
  二  snippet 正常（从 blobstore 回查正文再截）；
  三  MATCH 行为不变（命中／不命中／标题+正文都能查）；
  四  blob 缺失 → 明确报错（失败关闭），不返回空正文；
  五  链接图重建后邻接与改造前一致（固定小语料对照＋幂等）；
  六  增量 crawl 连续两轮体积不异常膨胀；
  七  空库边界：stats／search／rebuild-links／migrate；
  八  单文档边界＋导出（zstd；有 brotli 时另测 brotli-11）；
  九  schema：docs 无 body 列、FTS 是 contentless、page_links 已不存在；
  十  同内容两 URL 只留一篇（正文 blob 也只一份）；
  十一 老卷迁移：docs.body→blobstore、FTS 去影子副本、链接图压缩。
"""
from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import threading
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock


from sihruntime import blobstore, webindex  # noqa: E402
from sihruntime.canon import sha16  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")


class _Handler(BaseHTTPRequestHandler):
    routes: dict = {}

    def do_GET(self):  # noqa: N802
        path = urllib.parse.urlsplit(self.path).path
        route = type(self).routes.get(path)
        if route is None:
            data = b"not found"
            self.send_response(404)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        data = route.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def _page(title: str, links=(), text: str = "") -> str:
    anchors = "".join(f"<a href='{href}'>{href}</a>" for href in links)
    return (f"<html><head><title>{title}</title></head><body>"
            f"<h1>{title}</h1><p>{text}</p>{anchors}</body></html>")


class _Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.db = self.tmp / "index.sqlite"
        self._env = {key: os.environ.get(key) for key in
                     ("SIH_WEBINDEX_PATH", "SIH_WEBINDEX_DIR", "HOME",
                      blobstore.ENV_DIR)}
        os.environ["SIH_WEBINDEX_PATH"] = str(self.db)
        os.environ["HOME"] = str(self.tmp / "home")
        os.environ.pop("SIH_WEBINDEX_DIR", None)
        os.environ.pop(blobstore.ENV_DIR, None)
        webindex._STORES.clear()

    def tearDown(self):
        for store in getattr(webindex, "_STORES", {}).values():
            try:
                store.close()
            except Exception:  # noqa: BLE001
                pass
        webindex._STORES.clear()
        for key, value in self._env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self._tmp.cleanup()

    # ---- 小工具 -------------------------------------------------------
    def insert(self, url: str, title: str, body: str,
               source_id: int = 1, when: str | None = None) -> str:
        conn, _ = webindex._connect(self.db)
        try:
            with conn:
                webindex._index_doc(conn, source_id, url, title, body,
                                    sha16(title + "\n" + body),
                                    when or webindex._now())
        finally:
            conn.close()
        return sha16(title + "\n" + body)

    def blob_db(self) -> Path:
        return self.db.with_name(self.db.name + ".blobs") / "blobs.sqlite"

    def body_sha(self, url: str) -> str:
        conn = sqlite3.connect(self.db)
        try:
            return str(conn.execute(
                "SELECT body_sha16 FROM docs WHERE url=?", (url,)).fetchone()[0])
        finally:
            conn.close()

    def volume_bytes(self) -> int:
        total = 0
        for path in (self.db, self.db.with_name(self.db.name + "-wal"),
                     self.blob_db(),
                     self.blob_db().with_name("blobs.sqlite-wal")):
            if path.is_file():
                total += path.stat().st_size
        return total


# ---------------------------------------------------------------------------
# 一～三：正文回环、snippet、MATCH
# ---------------------------------------------------------------------------
class BodyAndMatch(_Base):
    def test_body_roundtrip_by_rowid(self):
        body = "python asyncio event loop\n第二行：中文正文"
        digest = self.insert("https://docs.example/a", "Asyncio",
                             body)
        conn = sqlite3.connect(self.db)
        try:
            row = conn.execute(
                "SELECT id, body_sha16 FROM docs WHERE url=?",
                ("https://docs.example/a",)).fetchone()
            fts = conn.execute(
                "SELECT rowid FROM docs_fts WHERE rowid=?", (row[0],)).fetchone()
        finally:
            conn.close()
        self.assertEqual(fts[0], row[0], "FTS rowid 必须等于 docs.id")
        self.assertEqual(row[1], sha16(body))
        self.assertEqual(row[1], self.body_sha("https://docs.example/a"))
        self.assertEqual(digest, sha16("Asyncio\n" + body))
        # 正文不在 docs 里出现第二份：库里只能经 blobstore 取回
        conn = sqlite3.connect(self.db)
        try:
            columns = {r[1] for r in conn.execute("PRAGMA table_info(docs)")}
        finally:
            conn.close()
        self.assertNotIn("body", columns)
        self.assertIn("body_sha16", columns)

    def test_snippet_comes_back_from_blobstore(self):
        self.insert("https://docs.example/snippet", "Event loop",
                    "the asyncio event loop schedules callbacks in order")
        rows = webindex.local_search("asyncio", path=self.db, k=3)
        self.assertEqual(len(rows), 1, rows)
        self.assertIn("asyncio", rows[0]["snippet"])
        self.assertIn("event loop", rows[0]["snippet"])
        self.assertEqual(rows[0]["engine"], "local")

    def test_match_behavior_unchanged(self):
        self.insert("https://docs.example/a", "Asyncio Guide",
                    "asyncio tutorial for beginners")
        self.insert("https://docs.example/b", "Requests Guide",
                    "requests tutorial for beginners")
        self.assertEqual([r["url"] for r in webindex.local_search(
            "asyncio", path=self.db, k=5)], ["https://docs.example/a"])
        self.assertEqual(sorted(r["url"] for r in webindex.local_search(
            "tutorial", path=self.db, k=5)),
            ["https://docs.example/a", "https://docs.example/b"])
        self.assertEqual(webindex.local_search("nonexistentterm", path=self.db),
                         [])
        # 标题列也进 MATCH（contentless 里 title 仍被索引）
        self.assertEqual([r["url"] for r in webindex.local_search(
            "Requests", path=self.db, k=5)], ["https://docs.example/b"])


# ---------------------------------------------------------------------------
# 四：blob 缺失 → 失败关闭
# ---------------------------------------------------------------------------
class BlobFailure(_Base):
    def test_missing_blob_raises_clear_error(self):
        self.insert("https://docs.example/x", "X", "needle asyncio body")
        sha = self.body_sha("https://docs.example/x")
        self.assertTrue(sha)
        conn = sqlite3.connect(str(self.blob_db()))
        try:
            with conn:
                conn.execute("DELETE FROM blobs WHERE sha16=?", (sha,))
        finally:
            conn.close()
        with self.assertRaises(webindex.WebIndexError) as ctx:
            webindex.local_search("asyncio", path=self.db)
        self.assertIn("正文 blob 缺失或损坏", str(ctx.exception))
        with self.assertRaises(webindex.WebIndexError):
            webindex._load_body(sha)


# ---------------------------------------------------------------------------
# 五：链接图重建与改造前一致
# ---------------------------------------------------------------------------
class LinkGraph(_Base):
    def test_rebuild_links_matches_baseline_and_is_idempotent(self):
        self.insert("https://docs.example/", "Home", "root")
        self.insert("https://docs.example/a", "A", "leaf a")
        self.insert("https://docs.example/b", "B", "leaf b")
        baseline = {
            (1, "https://docs.example/"): [
                "https://docs.example/a", "https://docs.example/b"],
            (1, "https://docs.example/a"): ["https://docs.example/b"],
        }
        conn = sqlite3.connect(self.db)
        try:
            conn.execute(
                "CREATE TABLE page_links(source_id INTEGER NOT NULL DEFAULT 0,"
                "from_url TEXT NOT NULL,to_url TEXT NOT NULL,seen_at TEXT NOT NULL,"
                "PRIMARY KEY(source_id,from_url,to_url))")
            with conn:
                for (sid, src), targets in baseline.items():
                    for target in targets:
                        conn.execute(
                            "INSERT INTO page_links VALUES(?,?,?,?)",
                            (sid, src, target, webindex._now()))
        finally:
            conn.close()

        first = webindex.rebuild_links(path=self.db, vacuum=True)
        self.assertEqual(first["pages"], 2)
        self.assertEqual(first["edges"], 3)

        conn, _ = webindex._connect(self.db)
        try:
            self.assertIsNone(conn.execute(
                "SELECT name FROM sqlite_master WHERE name='page_links'"
            ).fetchone(), "老 page_links 表必须被删除")
            stored = {}
            for row in conn.execute(
                    "SELECT source_id, from_url, targets FROM doc_links"):
                stored[(row["source_id"], row["from_url"])] = \
                    webindex._unpack_targets(row["targets"])
            crawler = webindex._Crawler(conn, max_pages=10, depth=2)
            for key, targets in baseline.items():
                self.assertEqual(stored[key], targets)
                self.assertEqual(
                    crawler.stored_links(key[0], key[1]), targets,
                    "BFS 扩散读到的边必须与改造前一致")
        finally:
            conn.close()

        second = webindex.rebuild_links(path=self.db)
        self.assertEqual((second["pages"], second["edges"]), (2, 3),
                         "重建必须幂等")


# ---------------------------------------------------------------------------
# 六～八：增量、空库、单文档＋导出
# ---------------------------------------------------------------------------
class VolumeLifecycle(_Base):
    def setUp(self):
        super().setUp()
        self.site = {
            "/": _page("Home", ["/a", "/b"], "root asyncio"),
            "/a": _page("A", text="alpha asyncio"),
            "/b": _page("B", text="bravo asyncio"),
        }
        _Handler.routes = self.site
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)
        _Handler.routes = {}
        super().tearDown()

    def test_incremental_crawl_does_not_bloat(self):
        webindex.add(seed=[self.base + "/"])
        with mock.patch.object(webindex, "_sleep", lambda *_: None):
            first = webindex.crawl(depth=1, max_pages=10, revisit_days=30)
        self.assertEqual(first["docs"] if "docs" in first else first["indexed"],
                         3, first)
        size1 = self.volume_bytes()
        with mock.patch.object(webindex, "_sleep", lambda *_: None):
            second = webindex.crawl(depth=1, max_pages=10, revisit_days=30)
        size2 = self.volume_bytes()
        self.assertEqual(second["indexed"], 0, second)
        self.assertGreaterEqual(second["skipped_fresh"], 3, second)
        self.assertLess(size2 - size1, 80_000,
                        f"连续两轮增量涨了 {size2 - size1} B（异常膨胀）")
        self.assertEqual(webindex.stats(path=self.db)["docs"], 3)

    def test_empty_db_boundaries(self):
        conn, _ = webindex._connect(self.db)
        try:
            with conn:
                pass
        finally:
            conn.close()
        self.assertEqual(webindex.stats(path=self.db)["docs"], 0)
        with self.assertRaises(webindex.WebIndexError):
            webindex.local_search("anything", path=self.db)
        self.assertEqual(webindex.rebuild_links(path=self.db)["edges"], 0)
        migrated = webindex.migrate(path=self.db)
        self.assertEqual(webindex.stats(path=self.db)["docs"], 0)
        self.assertEqual(migrated["fts"], "contentless")

    def test_single_doc_and_export_zstd(self):
        self.insert("https://docs.example/only", "Only",
                    "single document asyncio boundary")
        rows = webindex.local_search("asyncio", path=self.db)
        self.assertEqual(len(rows), 1)
        self.assertGreater(webindex.stats(path=self.db)["terms"], 0)
        out = self.tmp / "cold.zst"
        info = webindex.export(path=self.db, out=out, codec="zstd")
        self.assertEqual(info["codec"], "zstd")
        self.assertGreater(info["bytes_out"], 0)
        self.assertTrue(out.is_file())
        backend = blobstore.zstd_backend()
        self.assertEqual(backend.decompress(out.read_bytes(), None),
                         self.db.read_bytes())

    def test_export_brotli_when_available(self):
        self.insert("https://docs.example/only", "Only", "brotli body")
        out = self.tmp / "cold.br"
        try:
            import brotli  # type: ignore  # noqa: F401
        except ImportError:
            # 本机没装 brotli：用桩验管线（quality=11 要真的传下去）
            import types
            calls = {}

            def _compress(data, quality=11):
                calls["quality"] = quality
                return b"BR" + bytes([quality]) + data

            stub = types.SimpleNamespace(compress=_compress)
            with mock.patch.dict(sys.modules, {"brotli": stub}):
                info = webindex.export(path=self.db, out=out, codec="brotli")
            self.assertEqual(calls["quality"], 11)
        else:
            info = webindex.export(path=self.db, out=out, codec="brotli")
        self.assertEqual(info["codec"], "brotli")
        self.assertTrue(out.is_file())


# ---------------------------------------------------------------------------
# 九～十一：schema、去重、老卷迁移
# ---------------------------------------------------------------------------
class SchemaAndMigration(_Base):
    def test_schema_is_contentless_and_links_are_compact(self):
        self.insert("https://docs.example/a", "A", "hello world")
        conn = sqlite3.connect(self.db)
        try:
            fts_sql = conn.execute(
                "SELECT sql FROM sqlite_master WHERE name='docs_fts'"
            ).fetchone()[0]
            shadow = conn.execute(
                "SELECT name FROM sqlite_master "
                "WHERE name='docs_fts_content'").fetchone()
            page_links = conn.execute(
                "SELECT name FROM sqlite_master WHERE name='page_links'"
            ).fetchone()
            doc_links = conn.execute(
                "SELECT name FROM sqlite_master WHERE name='doc_links'"
            ).fetchone()
        finally:
            conn.close()
        self.assertIn("content=''", fts_sql)
        self.assertIn("contentless_delete=1", fts_sql)
        self.assertIsNone(shadow, "FTS 不许再存正文影子副本")
        self.assertIsNone(page_links)
        self.assertIsNotNone(doc_links)

    def test_same_content_two_urls_keeps_one_doc_and_one_blob(self):
        self.insert("https://docs.example/one", "Same", "duplicate marker")
        self.insert("https://docs.example/two", "Same", "duplicate marker")
        stats = webindex.stats(path=self.db)
        self.assertEqual(stats["docs"], 1)
        store_conn = sqlite3.connect(str(self.blob_db()))
        try:
            entries = store_conn.execute(
                "SELECT count(*) FROM blobs").fetchone()[0]
        finally:
            store_conn.close()
        self.assertEqual(entries, 1, "同内容正文只落一份")

    def test_legacy_volume_migrates_to_new_storage(self):
        conn, _ = webindex._connect(self.db)
        try:
            conn.execute("ALTER TABLE docs ADD COLUMN body TEXT NOT NULL "
                         "DEFAULT ''")
            with conn:
                conn.execute(
                    "INSERT INTO docs(source_id,url,domain,title,body,"
                    "content_sha16,lang,pack,fetched_at) "
                    "VALUES(1,?,?,?,?,?,'','',?)",
                    ("https://legacy.example/a", "legacy.example", "Legacy",
                     "legacy body asyncio text",
                     sha16("Legacy\nlegacy body asyncio text"),
                     webindex._now()))
                doc_id = conn.execute(
                    "SELECT id FROM docs WHERE url=?",
                    ("https://legacy.example/a",)).fetchone()[0]
                conn.execute("DROP TABLE docs_fts")
                conn.execute("DROP TABLE docs_vocab")
                conn.execute(
                    "CREATE VIRTUAL TABLE docs_fts USING fts5("
                    "doc_id UNINDEXED, title, body, tokenize='unicode61')")
                conn.execute(
                    "INSERT INTO docs_fts(doc_id,title,body) VALUES(?,?,?)",
                    (doc_id, "Legacy", "legacy body asyncio text"))
                conn.execute(
                    "CREATE VIRTUAL TABLE docs_vocab USING "
                    "fts5vocab(docs_fts,'row')")
                conn.execute(
                    "CREATE TABLE page_links(source_id INTEGER NOT NULL "
                    "DEFAULT 0,from_url TEXT NOT NULL,to_url TEXT NOT NULL,"
                    "seen_at TEXT NOT NULL,"
                    "PRIMARY KEY(source_id,from_url,to_url))")
                conn.execute("INSERT INTO page_links VALUES(1,?,?,?)",
                             ("https://legacy.example/a",
                              "https://legacy.example/b", webindex._now()))
        finally:
            conn.close()
        before = self.db.stat().st_size + self.blob_db().stat().st_size \
            if self.blob_db().is_file() else self.db.stat().st_size

        out = webindex.migrate(path=self.db, vacuum=True)
        self.assertGreaterEqual(out["bodies_moved"], 1)
        conn = sqlite3.connect(self.db)
        try:
            columns = {r[1] for r in conn.execute("PRAGMA table_info(docs)")}
            fts_sql = conn.execute(
                "SELECT sql FROM sqlite_master WHERE name='docs_fts'"
            ).fetchone()[0]
            page_links = conn.execute(
                "SELECT name FROM sqlite_master WHERE name='page_links'"
            ).fetchone()
        finally:
            conn.close()
        self.assertNotIn("body", columns, "迁移后正文列必须消失")
        self.assertIn("body_sha16", columns)
        self.assertIn("content=''", fts_sql)
        self.assertIsNone(page_links)
        self.assertEqual([r["url"] for r in webindex.local_search(
            "asyncio", path=self.db)], ["https://legacy.example/a"])
        self.assertGreater(out["bytes_after"], 0)
        self.assertEqual(out["links"]["pages"], 1)
        self.assertEqual(out["links"]["edges"], 1)


if __name__ == "__main__":
    unittest.main()

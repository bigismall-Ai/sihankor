"""批 75：标题降权（排序侧）＋深度／sitemap 截断（数据侧）。

覆盖（8 例，全部离线）：
  一  title_penalty 生效：同等相关度下，标题命中规则的页被 ×factor 排后；
  二  未配置 title_penalty 时行为不变（回归）；
  三  source.toml 能读 title_penalty（字符串／表两种写法）；
  四  非法 title_penalty 正则失败关闭；
  五  sitemap 先按 include 过滤再截断（过滤不吃名额）；
  六  sitemap 按 lastmod 倒序取前 N；
  七  seeds[].max_depth 覆盖 crawl.max_depth（真实本地站点）；
  八  无 seed 覆盖时沿用 crawl.max_depth（对照）。
"""
from __future__ import annotations

import os
import re
import sqlite3
import sys
import tempfile
import threading
import unittest
import urllib.parse
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock


from sihruntime import domainpacks, webindex  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")


TASK_TOML = """
id = "self-task"
question = "这条自测任务问什么？请说明判据。"
task_class = "task.recreate"
gate = "command"
standard = "silver"
confidence = "high"
provenance = ["https://example.test/source"]

[gate_params]
command = 'test -f answer.md && grep -qF "自测" answer.md'
"""


def _source_toml(name: str, seed: str, *, crawl_depth: int = 0,
                 seed_depth: int | None = None,
                 rank: str = "") -> str:
    depth_line = "" if seed_depth is None else f"max_depth = {seed_depth}\n"
    return f"""
schema_version = 2
kind = "web"
name = "{name}"
description = "批 75 测试源"
language = "en"
license = "test"

[[seeds]]
type = "seed"
value = "{seed}"
include = "^http://127\\\\.0\\\\.0\\\\.1"
{depth_line}
[crawl]
max_pages = 10
max_depth = {crawl_depth}
per_domain_delay_s = 1.0
obey_robots = true

{rank}
"""


def _leaf_toml(name: str, source: str) -> str:
    return f"""
schema_version = 2
kind = "leaf"
name = "{name}"
description = "批 75 测试叶"
language = "en"

uses = [
  {{ source = "{source}", weight = 1.0, half_life_days = 30 }},
]

tools = ["read_file", "websearch"]
tasks = ["self-task"]

[gates.command]
"""


def _make_pack(root: Path, name: str, seed: str, **kwargs) -> None:
    (root / "sources" / name).mkdir(parents=True, exist_ok=True)
    pack_dir = root / "domains" / name
    (pack_dir / "tasks").mkdir(parents=True, exist_ok=True)
    (root / "sources" / name / "source.toml").write_text(
        _source_toml(name, seed, **kwargs), encoding="utf-8")
    (pack_dir / "domain.toml").write_text(
        _leaf_toml(name, name), encoding="utf-8")
    (pack_dir / "tasks" / "self-task.toml").write_text(
        TASK_TOML, encoding="utf-8")


def _make_volume(path: Path, docs) -> Path:
    """docs = [(url, title, body)]；同一抓取时刻，保证只有标题规则带来差异。"""
    conn, _ = webindex._connect(path, tokenizer="unicode61", pack="t",
                                score_kind="bm25", schema_version=2)
    when = "2026-11-10T00:00:00Z"
    try:
        with conn:
            for url, title, body in docs:
                digest = webindex.sha16(title + "\n" + body)
                webindex._index_doc(conn, 1, url, title, body, digest, when,
                                    lang="en", pack="t")
    finally:
        conn.close()
    return path


class TitlePenaltyTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.db = _make_volume(self.tmp / "idx.sqlite", [
            ("https://x.test/notes", "Alpha Release Notes", "alpha beta gamma"),
            ("https://x.test/guide", "Alpha Guide Page", "alpha beta gamma"),
            ("https://x.test/manual", "Alpha Manual Text", "alpha beta gamma"),
        ])

    def tearDown(self):
        self._tmp.cleanup()

    def _search(self, rank=None):
        return webindex.local_search(
            "alpha", k=5, path=self.db, rank=rank or {})

    def test_01_title_penalty_pushes_matching_title_down(self):
        rows = self._search({"title_penalty": {
            "pattern": r"(?i)release notes|changelog", "factor": 0.6}})
        urls = [row["url"] for row in rows]
        self.assertEqual(urls[-1], "https://x.test/notes")
        notes = next(row for row in rows if row["url"].endswith("/notes"))
        guide = next(row for row in rows if row["url"].endswith("/guide"))
        self.assertAlmostEqual(notes["score"], guide["score"] * 0.6, places=6)
        self.assertEqual(notes["title_penalty"], 0.6)

    def test_02_no_penalty_is_unchanged(self):
        rows = self._search()
        self.assertTrue(all(row["title_penalty"] == 1.0 for row in rows))
        notes = next(row for row in rows if row["url"].endswith("/notes"))
        guide = next(row for row in rows if row["url"].endswith("/guide"))
        self.assertAlmostEqual(notes["score"], guide["score"], places=9)

    def test_03_source_toml_reads_string_and_table_forms(self):
        root = self.tmp / "packs"
        for name, rank in {
                "str": '[rank]\ntitle_penalty = "(?i)changelog"\n',
                "tbl": ('[rank]\ntitle_penalty = '
                        '{ pattern = "(?i)release notes", factor = 0.6 }\n'),
        }.items():
            (root / "sources" / name).mkdir(parents=True, exist_ok=True)
            (root / "sources" / name / "source.toml").write_text(
                _source_toml(name, "https://example.test/x", rank=rank),
                encoding="utf-8")
        base = domainpacks.load_source("str", root)
        self.assertEqual(base.rank["title_penalty"],
                         {"pattern": "(?i)changelog", "factor": 0.6})
        table = domainpacks.load_source("tbl", root)
        self.assertEqual(table.rank["title_penalty"],
                         {"pattern": "(?i)release notes", "factor": 0.6})

    def test_04_bad_penalty_regex_fails_closed(self):
        root = self.tmp / "bad"
        (root / "sources" / "aa").mkdir(parents=True, exist_ok=True)
        (root / "sources" / "aa" / "source.toml").write_text(
            _source_toml("aa", "https://example.test/x",
                         rank='[rank]\ntitle_penalty = "(["\n'),
            encoding="utf-8")
        with self.assertRaises(domainpacks.DomainPackError) as caught:
            domainpacks.load_source("aa", root)
        self.assertEqual(caught.exception.code, "bad_regex")


class SitemapTests(unittest.TestCase):
    def _fetch(self, entries):
        body = ("<?xml version='1.0' encoding='UTF-8'?><urlset>"
                + "".join(
                    f"<url><loc>{url}</loc>"
                    + (f"<lastmod>{when}</lastmod>" if when else "")
                    + "</url>" for url, when in entries)
                + "</urlset>").encode("utf-8")

        def fake(url, timeout=webindex.FETCH_TIMEOUT):
            return {"status": 200, "headers": {}, "body": body,
                    "final_url": url, "error": ""}

        return mock.patch.object(webindex, "_fetch", fake)

    def test_05_include_filter_runs_before_truncation(self):
        entries = [(f"https://docs.test/no/{i}", "2026-01-0%d" % (i + 1))
                   for i in range(8)]
        entries += [(f"https://docs.test/keep/{i}", "2025-01-0%d" % (i + 1))
                    for i in range(2)]
        with self._fetch(entries):
            urls = webindex._sitemap_urls(
                "https://docs.test/sitemap.xml", 2,
                include=re.compile(r"/keep/"))
        self.assertEqual(urls, ["https://docs.test/keep/1",
                                "https://docs.test/keep/0"])

    def test_06_lastmod_desc_then_truncate(self):
        entries = [
            ("https://docs.test/old", "2024-01-01"),
            ("https://docs.test/newest", "2026-05-01"),
            ("https://docs.test/mid", "2025-03-01"),
            ("https://docs.test/none", None),
        ]
        with self._fetch(entries):
            urls = webindex._sitemap_urls(
                "https://docs.test/sitemap.xml", 3)
        self.assertEqual(urls, ["https://docs.test/newest",
                                "https://docs.test/mid",
                                "https://docs.test/old"])


class _Handler(BaseHTTPRequestHandler):
    site = None

    def do_GET(self):  # noqa: N802 —— BaseHTTPRequestHandler 的约定名
        path = urllib.parse.urlsplit(self.path).path
        site = type(self).site
        if path == "/robots.txt":
            self._send(200, "text/plain", "")
            return
        body = site["routes"].get(path)
        if body is None:
            self._send(404, "text/plain", "not found")
            return
        self._send(200, "text/html", body)

    def _send(self, status: int, ctype: str, body: str) -> None:
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", f"{ctype}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def _page(title: str, links=()) -> str:
    anchors = "".join(f'<a href="{href}">{href}</a>' for href in links)
    return (f"<html><head><title>{title}</title></head><body>"
            f"<h1>{title}</h1>{anchors}</body></html>")


class MaxDepthTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.root = self.tmp / "packs"
        self.volumes = self.tmp / "volumes"
        self._saved = {key: os.environ.get(key) for key in
                       ("SIH_DOMAIN_ROOT", "SIH_WEBINDEX_DIR")}
        os.environ["SIH_DOMAIN_ROOT"] = str(self.root)
        os.environ["SIH_WEBINDEX_DIR"] = str(self.volumes)
        self.site = {"routes": {}}
        _Handler.site = self.site
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        self.route("/", _page("root", ["/a"]))
        self.route("/a", _page("a", ["/b"]))
        self.route("/b", _page("b", ["/c"]))
        self.route("/c", _page("c"))

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)
        _Handler.site = None
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self._tmp.cleanup()

    def route(self, path, body):
        self.site["routes"][path] = body

    def _crawl(self, name: str, **kwargs):
        _make_pack(self.root, name, self.base + "/", **kwargs)
        with mock.patch.object(webindex, "_sleep", lambda seconds: None):
            webindex.add(pack=name)
            return webindex.crawl(pack=name, max_pages=10)

    def test_07_seed_max_depth_overrides_crawl_depth(self):
        result = self._crawl("deep", crawl_depth=0, seed_depth=2)
        conn, _ = webindex._connect(
            self.volumes / "webindex-src-deep.sqlite")
        try:
            urls = sorted(row[0] for row in conn.execute("SELECT url FROM docs"))
        finally:
            conn.close()
        self.assertEqual(len(urls), 3, (result, urls))

    def test_08_without_override_uses_crawl_depth(self):
        result = self._crawl("shallow", crawl_depth=0)
        conn, _ = webindex._connect(
            self.volumes / "webindex-src-shallow.sqlite")
        try:
            urls = [row[0] for row in conn.execute("SELECT url FROM docs")]
        finally:
            conn.close()
        self.assertEqual(len(urls), 1, (result, urls))


if __name__ == "__main__":
    unittest.main()

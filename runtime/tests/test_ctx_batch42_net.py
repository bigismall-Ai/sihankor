"""批 42（P0 工具面）：glob／webfetch／websearch＋自研索引 webindex。

全部离线：出网件走假 transport；自研索引用本机临时 HTTP 服务（127.0.0.1 随机
端口）造页面与 robots.txt，测试结束即关。索引一律落临时目录，不碰真实 HOME。

覆盖（≥10 例）：
  一 glob 命中／截断／越界拒绝／默认跳过 .git 等目录；
  二 webfetch 拒 file:／ftp:／环回／私网地址（解析后校验 IP 段）；
  三 webfetch 正常路径：sha16 对得上、max_chars 真截、markdown 去 script/style；
  四 爬虫遵守 robots.txt（禁抓路径不进索引，crawl_log 留 robots-denied）；
  五 同内容 sha16 去重；URL 规范化（去 fragment／utm_*）；
  六 local 后端按 BM25 命中，返回 engine:"local"；
  七 新鲜度衰减：只差时间的两篇，新者排前；
  八 webindex stats 数目正确，drop 后查不到；
  九 缺 SIH_WEBINDEX_PATH 时用默认路径（临时 HOME 断言）；
  十 商业后端缺 key／searxng 缺 URL → 明确报错点名变量；
  十一 searxng＋四个商业后端归一成同一结构；
  十二 SIH_SEARCH_RERANK=1 时带分数且降序（local 保留原 score）；
  十三 接线：PLATES／IMPL／TOOL_SCHEMAS 在册，挂 builder 工牌（fix_bug* 未动）；
  十四 账本摘要：webfetch／websearch 都带 url／status／sha16。
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
import threading
import time
import tomllib
import unittest
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock


from sihruntime import search_backends, webindex  # noqa: E402
from sihruntime.canon import sha16  # noqa: E402
from sihruntime.devices import (  # noqa: E402
    IMPL, PLATES, DeviceError, glob_paths, webindex as webindex_device, websearch,
    webfetch,
)
from sihruntime.gateway import Gateway  # noqa: E402
from sihruntime.providers import ENGINE_ONLY_TOOLS, TOOL_SCHEMAS  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

ENV_KEYS = ("SIH_SEARCH_URL", "SIH_SEARCH_BACKEND", "SIH_SEARCH_RERANK",
            "TAVILY_API_KEY", "BRAVE_API_KEY", "EXA_API_KEY", "SERPER_API_KEY",
            "SIH_WEBINDEX_PATH", "SIH_WEBINDEX_TRUST", "HOME")


class _EnvCase(unittest.TestCase):
    """每个用例从「搜索相关环境变量全空」起步，结束原样还原。"""

    def setUp(self):
        self._saved = {key: os.environ.get(key) for key in ENV_KEYS}
        for key in ENV_KEYS:
            os.environ.pop(key, None)

    def tearDown(self):
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _resp(doc, status: int = 200) -> dict:
    return {"status": status, "headers": {"Content-Type": "application/json"},
            "body": json.dumps(doc).encode("utf-8")}


# ---------------------------------------------------------------------------
# 一 glob
# ---------------------------------------------------------------------------
class GlobDevice(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "a.py").write_text("a", encoding="utf-8")
        (self.root / "b.py").write_text("bb", encoding="utf-8")
        (self.root / "sub").mkdir()
        (self.root / "sub" / "c.py").write_text("ccc", encoding="utf-8")
        for hidden in (".git", "node_modules", ".venv", "__pycache__"):
            d = self.root / hidden
            d.mkdir(exist_ok=True)
            (d / "hidden.py").write_text("x", encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def test_hit_sorted_and_sized(self):
        out = glob_paths(self.root, "*.py")
        self.assertEqual([row["path"] for row in out["paths"]], ["a.py", "b.py"])
        self.assertEqual(out["paths"][1]["size"], 2)
        self.assertFalse(out["truncated"])
        self.assertIsInstance(out["paths"][0]["mtime"], int)

    def test_recursive_skips_default_dirs(self):
        out = glob_paths(self.root, "**/*.py")
        paths = [row["path"] for row in out["paths"]]
        self.assertEqual(paths, ["a.py", "b.py", "sub/c.py"])
        for path in paths:
            self.assertNotIn(".git", path)
            self.assertNotIn("node_modules", path)
            self.assertNotIn("__pycache__", path)

    def test_limit_truncates(self):
        out = glob_paths(self.root, "**/*.py", limit=2)
        self.assertEqual(out["count"], 2)
        self.assertTrue(out["truncated"])
        self.assertEqual(out["limit"], 2)

    def test_escape_rejected(self):
        with self.assertRaises(DeviceError):
            glob_paths(self.root, "../*.py")
        with self.assertRaises(DeviceError):
            glob_paths(self.root, "/etc/passwd")
        with self.assertRaises(DeviceError):
            glob_paths(self.root, "*.py", base="..")


# ---------------------------------------------------------------------------
# 二／三 webfetch
# ---------------------------------------------------------------------------
class WebFetchDevice(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_rejects_non_http_schemes(self):
        for url in ("file:///etc/passwd", "ftp://example.com/x"):
            with self.assertRaises(DeviceError):
                webfetch(self.root, url, transport=lambda *a, **k: self.fail("不该出网"))

    def test_rejects_loopback_and_private_ip(self):
        private_ip = ".".join(str(n) for n in (10, 0, 0, 5))
        for url in (f"http://127.0.0.1/{private_ip}",
                    f"http://{private_ip}/"):
            with self.assertRaises(DeviceError) as ctx:
                webfetch(self.root, url, transport=lambda *a, **k: self.fail("不该出网"))
            self.assertIn("拒绝", str(ctx.exception))

    def test_markdown_strips_scripts_and_hashes_content(self):
        page = ("<html><head><style>body{color:red}</style>"
                "<script>var secret=1;</script></head><body>"
                "<h1>Title</h1><p>Hello world</p>"
                "<ul><li>One</li><li>Two</li></ul>"
                "<a href=\"/x\">Link text</a></body></html>")

        def fake(url, timeout):
            return {"status": 200,
                    "headers": {"Content-Type": "text/html; charset=utf-8"},
                    "body": page.encode("utf-8")}

        out = webfetch(self.root, "http://8.8.8.8/page", transport=fake)
        self.assertEqual(out["status"], 200)
        self.assertEqual(out["final_url"], "http://8.8.8.8/page")
        self.assertIn("Title", out["content"])
        self.assertIn("Hello world", out["content"])
        self.assertIn("- One", out["content"])
        self.assertIn("Link text", out["content"])
        self.assertNotIn("secret", out["content"])
        self.assertNotIn("color:red", out["content"])
        self.assertEqual(out["sha16"], sha16(out["content"]))
        self.assertFalse(out["truncated"])

    def test_max_chars_truncates_and_rehashes(self):
        def fake(url, timeout):
            return {"status": 200, "headers": {},
                    "body": b"<p>" + b"a" * 1000 + b"</p>"}

        out = webfetch(self.root, "http://8.8.8.8/", max_chars=10,
                       format="text", transport=fake)
        self.assertEqual(len(out["content"]), 10)
        self.assertTrue(out["truncated"])
        self.assertEqual(out["sha16"], sha16(out["content"]))

    def test_redirect_is_followed_with_revalidation(self):
        calls = []

        def fake(url, timeout):
            calls.append(url)
            if len(calls) == 1:
                return {"status": 302, "headers": {"Location": "http://8.8.8.8/next"},
                        "body": b""}
            return {"status": 200, "headers": {}, "body": b"ok"}

        out = webfetch(self.root, "http://8.8.8.8/start", format="text", transport=fake)
        self.assertEqual(out["final_url"], "http://8.8.8.8/next")
        self.assertEqual(out["content"], "ok")


# ---------------------------------------------------------------------------
# 自研索引：本机 HTTP 服务 ＋ 临时索引
# ---------------------------------------------------------------------------
class _Handler(BaseHTTPRequestHandler):
    docs: dict[str, tuple[str, str]] = {}
    robots = ""
    seen: list[str] = []

    def do_GET(self):  # noqa: N802
        path = self.path.split("?", 1)[0]
        type(self).seen.append(path)
        if path == "/robots.txt":
            body = self.robots.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if path in self.docs:
            ctype, body = self.docs[path]
            raw = body.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", ctype + "; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        self.send_response(404)
        self.end_headers()

    def log_message(self, *args):
        pass


class LocalIndex(_EnvCase):
    def setUp(self):
        super().setUp()
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.db = self.tmp / "index.sqlite"
        os.environ["SIH_WEBINDEX_PATH"] = str(self.db)
        os.environ["HOME"] = str(self.tmp / "home")
        _Handler.seen = []
        _Handler.robots = "User-agent: *\nDisallow: /private\nCrawl-delay: 1\n"
        _Handler.docs = {
            "/": ("text/html",
                  "<title>Home</title><h1>Home</h1>"
                  "<a href='/a'>a</a><a href='/b'>b</a>"
                  "<a href='/dup1'>dup1</a><a href='/dup2'>dup2</a>"
                  "<a href='/fresh1'>f1</a><a href='/fresh2'>f2</a>"
                  "<a href='/private/secret'>secret</a>"),
            "/a": ("text/html",
                   "<title>Asyncio Guide</title>"
                   "<p>python asyncio tutorial for beginners</p>"),
            "/b": ("text/html",
                   "<title>Brave Things</title>"
                   "<p>python requests tutorial for beginners</p>"),
            "/dup1": ("text/html",
                      "<title>Duplicate</title><p>duplicate content marker</p>"),
            "/dup2": ("text/html",
                      "<title>Duplicate</title><p>duplicate content marker</p>"),
            "/fresh1": ("text/html",
                        "<title>Freshness</title><p>freshmarker alpha</p>"),
            "/fresh2": ("text/html",
                        "<title>Freshness</title><p>freshmarker bravo</p>"),
            "/private/secret": ("text/html",
                                "<title>Secret</title><p>private asyncio secret</p>"),
        }
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)
        self._tmp.cleanup()
        super().tearDown()

    def _build(self, depth: int = 1):
        webindex.add(seed=[self.base + "/"])
        with mock.patch.object(webindex, "_sleep", lambda seconds: None):
            return webindex.crawl(depth=depth, max_pages=50)

    # ---- 爬虫红线 ----
    def test_robots_is_respected(self):
        self._build()
        conn = sqlite3.connect(self.db)
        try:
            urls = [row[0] for row in conn.execute("SELECT url FROM docs")]
            outcomes = [row[0] for row in conn.execute(
                "SELECT outcome FROM crawl_log WHERE url LIKE '%/private/%'")]
        finally:
            conn.close()
        self.assertFalse(any("/private/" in url for url in urls), urls)
        self.assertIn("robots-denied", outcomes)

    def test_duplicate_content_is_deduped(self):
        self._build()
        conn = sqlite3.connect(self.db)
        try:
            docs = conn.execute("SELECT count(*) FROM docs").fetchone()[0]
            dup = conn.execute(
                "SELECT count(*) FROM docs WHERE url LIKE '%/dup%'").fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(dup, 1, "同内容只留一篇")
        self.assertEqual(docs, 6, "home＋a＋b＋dup＋fresh1＋fresh2")

    def test_url_normalization(self):
        self.assertEqual(
            webindex.normalize_url(
                "HTTP://Example.COM:80/a?utm_source=x&b=2#frag"),
            "http://example.com/a?b=2")
        self.assertEqual(webindex.normalize_url("ftp://example.com/a"), "")
        self.assertEqual(webindex.normalize_url("https://e.com/x?utm_medium=y"),
                         "https://e.com/x")

    def test_crawl_log_has_required_fields(self):
        self._build()
        conn = sqlite3.connect(self.db)
        try:
            row = conn.execute(
                "SELECT url,status,bytes,sha16,at,outcome FROM crawl_log "
                "WHERE outcome='indexed' LIMIT 1").fetchone()
        finally:
            conn.close()
        self.assertIsNotNone(row)
        self.assertTrue(row[0].startswith("http://127.0.0.1"))
        self.assertEqual(row[1], 200)
        self.assertGreater(row[2], 0)
        self.assertEqual(len(row[4]), 20)
        self.assertEqual(len(row[3]), 16)

    # ---- 检索与排序 ----
    def test_local_search_hits_with_bm25(self):
        self._build()
        out = websearch(Path("."), "asyncio", backend="local")
        self.assertEqual(out["backend"], "local")
        self.assertTrue(out["results"])
        top = out["results"][0]
        self.assertTrue(top["url"].endswith("/a"), top)
        self.assertEqual(top["engine"], "local")
        self.assertIn("score", top)
        self.assertEqual(top["sha16"], sha16("Asyncio Guide\n"
                                             "python asyncio tutorial for beginners"))

    def test_default_backend_is_local(self):
        self._build()
        out = websearch(Path("."), "asyncio")
        self.assertEqual(out["backend"], "local")

    def test_freshness_decay_prefers_new(self):
        self._build()
        old = (datetime.now(timezone.utc) - timedelta(days=400)).strftime(
            "%Y-%m-%dT%H:%M:%SZ")
        new = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        conn = sqlite3.connect(self.db)
        try:
            conn.execute("UPDATE docs SET fetched_at=? WHERE url LIKE '%/fresh1'",
                         (old,))
            conn.execute("UPDATE docs SET fetched_at=? WHERE url LIKE '%/fresh2'",
                         (new,))
            conn.commit()
        finally:
            conn.close()
        out = websearch(Path("."), "freshmarker", backend="local")
        urls = [row["url"] for row in out["results"]]
        self.assertTrue(urls[0].endswith("/fresh2"), urls)
        self.assertGreater(out["results"][0]["score"],
                           out["results"][1]["score"])

    def test_stats_and_drop(self):
        self._build()
        stats = webindex.stats()
        self.assertEqual(stats["docs"], 6)
        self.assertGreater(stats["terms"], 0)
        self.assertGreater(stats["bytes"], 0)
        self.assertTrue(stats["latest"])
        webindex.drop(url=self.base + "/a")
        stats = webindex.stats()
        self.assertEqual(stats["docs"], 5)
        out = websearch(Path("."), "asyncio", backend="local")
        self.assertEqual(out["results"], [])

    def test_default_index_path_uses_home(self):
        os.environ.pop("SIH_WEBINDEX_PATH", None)
        os.environ["HOME"] = str(self.tmp / "fakehome")
        expected = Path(self.tmp / "fakehome") / ".local" / "share" / "sih" / "webindex.sqlite"
        self.assertEqual(webindex.index_path(), expected)

    def test_local_missing_index_is_loud(self):
        os.environ["SIH_WEBINDEX_PATH"] = str(self.tmp / "nope.sqlite")
        with self.assertRaises(DeviceError) as ctx:
            websearch(Path("."), "hello")
        self.assertIn("webindex add", str(ctx.exception))
        self.assertIn("SIH_WEBINDEX_PATH", str(ctx.exception))

    def test_webindex_device_add_crawl_stats(self):
        added = webindex_device(Path("."), "add", seed=[self.base + "/"])
        self.assertTrue(added["added"])
        with mock.patch.object(webindex, "_sleep", lambda seconds: None):
            result = webindex_device(Path("."), "crawl", depth=1, max_pages=10)
        self.assertGreater(result["indexed"], 0)
        stats = webindex_device(Path("."), "stats")
        self.assertEqual(stats["docs"], 6)


# ---------------------------------------------------------------------------
# 四／五 外部后端配置失败关闭
# ---------------------------------------------------------------------------
class SearchConfigFailures(_EnvCase):
    def test_searxng_requires_url(self):
        with self.assertRaises(DeviceError) as ctx:
            websearch(Path("."), "hello", backend="searxng")
        self.assertIn("SIH_SEARCH_URL", str(ctx.exception))

    def test_tavily_requires_key(self):
        with self.assertRaises(DeviceError) as ctx:
            websearch(Path("."), "hello", backend="tavily")
        self.assertIn("TAVILY_API_KEY", str(ctx.exception))

    def test_unknown_backend_rejected(self):
        with self.assertRaises(DeviceError) as ctx:
            websearch(Path("."), "hello", backend="nope")
        self.assertIn("未知搜索后端", str(ctx.exception))


# ---------------------------------------------------------------------------
# 六 外部五后端归一
# ---------------------------------------------------------------------------
class ExternalBackendsNormalize(_EnvCase):
    def _fake(self, method, url, headers=None, body=None, timeout=None):
        host = (url.split("://", 1)[-1].split("/", 1)[0]).split(":")[0]
        payloads = {
            "localhost": {"results": [{"title": "S1", "url": "https://s.example/1",
                                       "content": "snip one", "engine": "ddg"}]},
            "api.tavily.com": {"results": [{"title": "T1", "url": "https://t.example/1",
                                            "content": "snip two",
                                            "published_date": "2026-11-01"}]},
            "api.search.brave.com": {"web": {"results": [
                {"title": "B1", "url": "https://b.example/1",
                 "description": "snip three", "page_age": "2026-11-02T00:00:00Z"}]}},
            "api.exa.ai": {"results": [{"title": "E1", "url": "https://e.example/1",
                                        "text": "snip four",
                                        "publishedDate": "2026-11-03"}]},
            "google.serper.dev": {"organic": [{"title": "P1",
                                               "link": "https://p.example/1",
                                               "snippet": "snip five",
                                               "date": "Nov 4, 2026"}]},
        }
        return _resp(payloads[host])

    def _config(self):
        os.environ["SIH_SEARCH_URL"] = "http://localhost:8080"
        os.environ["TAVILY_API_KEY"] = "tvly-test"
        os.environ["BRAVE_API_KEY"] = "brave-test"
        os.environ["EXA_API_KEY"] = "exa-test"
        os.environ["SERPER_API_KEY"] = "serper-test"

    def test_all_external_backends_share_one_shape(self):
        self._config()
        shapes = set()
        for backend in ("searxng", "tavily", "brave", "exa", "serper"):
            out = search_backends.search("query", k=5, backend=backend,
                                         transport=self._fake)
            self.assertEqual(out["backend"], backend)
            self.assertEqual(out["query"], "query")
            self.assertEqual(out["count"], 1)
            self.assertIn("fetched_at", out)
            row = out["results"][0]
            shapes.add(tuple(sorted(row)))
            self.assertTrue(row["url"].startswith("https://"))
            self.assertEqual(row["snippet_sha16"], sha16(row["snippet"]))
        self.assertEqual(len(shapes), 1, shapes)

    def test_env_selects_backend(self):
        self._config()
        os.environ["SIH_SEARCH_BACKEND"] = "exa"
        out = search_backends.search("q", transport=self._fake)
        self.assertEqual(out["backend"], "exa")


# ---------------------------------------------------------------------------
# 七 重排
# ---------------------------------------------------------------------------
class Rerank(_EnvCase):
    def test_scores_and_descending(self):
        os.environ["SIH_SEARCH_URL"] = "http://localhost:8080"
        os.environ["SIH_SEARCH_RERANK"] = "1"
        recent = (datetime.now(timezone.utc) - timedelta(days=1)).strftime(
            "%Y-%m-%dT%H:%M:%SZ")
        old = (datetime.now(timezone.utc) - timedelta(days=400)).strftime(
            "%Y-%m-%dT%H:%M:%SZ")

        def fake(method, url, headers=None, body=None, timeout=None):
            return _resp({"results": [
                {"title": "unrelated", "url": "https://x.example/" + "z" * 200,
                 "content": "nothing here", "publishedDate": old},
                {"title": "python asyncio tutorial",
                 "url": "https://a.example/py", "content": "python asyncio guide",
                 "publishedDate": recent},
                {"title": "python asyncio", "url": "https://b.example/" + "y" * 120,
                 "content": "asyncio", "publishedDate": old},
            ]})

        out = search_backends.search("python asyncio", k=5, backend="searxng",
                                     transport=fake)
        self.assertTrue(out["reranked"])
        scores = [row["score"] for row in out["results"]]
        self.assertEqual(scores, sorted(scores, reverse=True))
        for row in out["results"]:
            self.assertIn("rerank_score", row)
        self.assertEqual(out["results"][0]["title"], "python asyncio tutorial")

    def test_local_rerank_keeps_bm25_score(self):
        # 直接跑 local_search 的重排口径：score 保留，rerank_score 另存。
        rows = [{"title": "a", "url": "https://a.example/1", "snippet": "x",
                 "published": None, "score": 9.0},
                {"title": "b", "url": "https://b.example/" + "y" * 100,
                 "snippet": "x", "published": None, "score": 8.0}]
        out = search_backends.score_rows("x", [dict(row) for row in rows])
        self.assertEqual([row["score"] for row in out], [9.0, 8.0])
        self.assertIn("rerank_score", out[0])
        self.assertEqual(out[0]["rerank_score"],
                         max(row["rerank_score"] for row in out))


# ---------------------------------------------------------------------------
# 八／九 接线与账本
# ---------------------------------------------------------------------------
class Wiring(unittest.TestCase):
    NEW = ("glob", "webfetch", "websearch", "webindex")

    def test_registered_everywhere(self):
        for name in self.NEW:
            self.assertIn(name, PLATES)
            self.assertIn(name, IMPL)
            self.assertIn(name, TOOL_SCHEMAS)
        self.assertIs(IMPL["glob"], glob_paths)
        self.assertEqual(set(PLATES), set(TOOL_SCHEMAS) | set(ENGINE_ONLY_TOOLS))

    def test_builder_badge_only(self):
        doc = tomllib.loads((RUNTIME / "agents" / "agents.toml").read_text(
            encoding="utf-8"))
        builder = doc["agent"]["builder"]["tools"]
        for name in self.NEW:
            self.assertIn(name, builder)
        # fix_bug 系工牌不许被本批顺手扩权。
        for agent in ("writer", "writer_self", "verifier", "applier"):
            tools = doc["agent"][agent]["tools"]
            for name in self.NEW:
                self.assertNotIn(name, tools)

    def test_task_recreate_points_at_builder_plan(self):
        doc = tomllib.loads((RUNTIME / "agents" / "tasks.toml").read_text(
            encoding="utf-8"))
        self.assertEqual(doc["task"]["task.recreate"]["plan"], "recreate_loop")

    def test_ledger_summary_has_url_status_sha16(self):
        fetch = Gateway._summary("webfetch", {
            "url": "http://start/", "final_url": "http://final/",
            "status": 200, "sha16": "abc123", "truncated": False})
        self.assertEqual(fetch["url"], "http://final/")
        self.assertEqual(fetch["status"], 200)
        self.assertEqual(fetch["sha16"], "abc123")
        rows = [{"url": "https://a.example/1", "snippet": "x"},
                {"url": "https://a.example/2", "snippet": "y"}]
        search = Gateway._summary("websearch", {
            "backend": "local", "status": "ok", "results": rows})
        self.assertEqual(search["url"], "https://a.example/1")
        self.assertEqual(search["status"], "ok")
        self.assertIn("sha16", search)
        self.assertEqual(len(search["sha16"]), 16)


if __name__ == "__main__":
    unittest.main()

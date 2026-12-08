"""批 49：抓取面（链接扩散／增量）与排序参数接线。

全部离线：本地 `http.server` 现造站点；排序用例直接写卷（不抓网）。

覆盖（13 例）：
  一  BFS：首页 → 3 子页 → 每子页 2 孙页（含父级回链），深度上限／页数上限
  二  同域限制：指向另一主机名的链接不跟、不落文档
  三  URL 规范化去重（fragment／utm_*）＋内容 sha16 二次去重
  四  robots 禁抓路径跳过并留痕；Crawl-delay 真的产生等待
  五  增量：第二跳只抓“过期且改动”的 1 页＋它新链出的 1 页（共 2 页）
  六  include／exclude 正则生效
  七  sitemap 型种子也按正文链接扩散（批 48-B 的 0/6 根因）
  八  rank.trust 进打分（同一内容，trust 域排前）
  九  rank.half_life_days 进打分（同域，新文档排前）
  十  代码标识符加权（查 `__exit__` 时含该标识符的页排前）
  十一 webindex stats 数字正确
  十二 CLI `sih webindex add/crawl/stats/drop --pack` 出单行 JSON
  十三 页面链接集合落 doc_links（压缩邻接；增量沿旧边扩散的依据）
"""
from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.parse
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

RUNTIME = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RUNTIME))

from sihruntime import webindex  # noqa: E402
from sihruntime.canon import sha16  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)


class _Handler(BaseHTTPRequestHandler):
    site = None

    def do_GET(self):  # noqa: N802 —— BaseHTTPRequestHandler 的约定名
        path = urllib.parse.urlsplit(self.path).path
        site = type(self).site
        site["hits"].append(self.path)
        if path == "/robots.txt":
            self._send(200, "text/plain", str(site.get("robots", "")))
            return
        route = site["routes"].get(path)
        if route is None:
            self._send(404, "text/plain", "not found")
            return
        ctype, body = route
        self._send(200, ctype, body)

    def _send(self, status: int, ctype: str, body: str) -> None:
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", f"{ctype}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):  # 不往测试输出里喷访问日志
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
        self.env_backup = {key: os.environ.get(key) for key in
                           ("SIH_WEBINDEX_PATH", "SIH_WEBINDEX_DIR", "HOME")}
        os.environ["SIH_WEBINDEX_PATH"] = str(self.db)
        os.environ.setdefault("HOME", str(self.tmp / "home"))
        os.environ.pop("SIH_WEBINDEX_DIR", None)
        self.site = {"routes": {}, "hits": [], "robots": ""}
        _Handler.site = self.site
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)
        _Handler.site = None
        for key, value in self.env_backup.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self._tmp.cleanup()

    def route(self, path: str, body: str, ctype="text/html") -> None:
        self.site["routes"][path] = (ctype, body)

    def crawl(self, *, record_sleeps: list | None = None, **kwargs):
        def _fake_sleep(seconds):
            if record_sleeps is not None:
                record_sleeps.append(seconds)

        with mock.patch.object(webindex, "_sleep", _fake_sleep):
            return webindex.crawl(**kwargs)

    def urls(self) -> list[str]:
        conn = sqlite3.connect(self.db)
        try:
            return [row[0] for row in conn.execute("SELECT url FROM docs")]
        finally:
            conn.close()

    def log_rows(self, like: str = "%") -> list[tuple]:
        conn = sqlite3.connect(self.db)
        try:
            return conn.execute(
                "SELECT url, status, outcome, note FROM crawl_log "
                "WHERE url LIKE ?", (like,)).fetchall()
        finally:
            conn.close()


# ---------------------------------------------------------------------------
# 一～三 链接扩散／同域／去重
# ---------------------------------------------------------------------------
class Spread(_Base):
    def _three_by_two(self) -> None:
        self.route("/", _page("Home", ["/a", "/b", "/c"], "home body"))
        for child in ("a", "b", "c"):
            self.route(f"/{child}", _page(
                f"Child {child}", ["/", f"/{child}1", f"/{child}2"], "child"))
            for grand in ("1", "2"):
                self.route(f"/{child}{grand}", _page(
                    f"Grand {child}{grand}", ["/"]))

    def test_bfs_depth_limit(self):
        self._three_by_two()
        webindex.add(seed=[self.base + "/"])
        result = self.crawl(depth=1, max_pages=50)
        self.assertEqual(result["pages"], 4, "首页＋3 子页（回链不重复抓）")
        self.assertEqual(result["stats"]["docs"], 4)

        os.environ["SIH_WEBINDEX_PATH"] = str(self.tmp / "depth2.sqlite")
        webindex.add(seed=[self.base + "/"])
        result = self.crawl(depth=2, max_pages=50)
        self.assertEqual(result["pages"], 10, "4 ＋ 3×2 个孙页")
        self.assertEqual(result["stats"]["docs"], 10)

    def test_bfs_page_cap(self):
        self._three_by_two()
        webindex.add(seed=[self.base + "/"])
        result = self.crawl(depth=2, max_pages=5)
        self.assertEqual(result["pages"], 5, "页数上限是硬顶")
        self.assertEqual(result["stats"]["docs"], 5)

    def test_same_domain_only(self):
        other = f"http://localhost:{self.server.server_port}/off"
        self.route("/", _page("Home", ["/a", other]))
        self.route("/a", _page("A", text="inside"))
        self.route("/off", _page("Off", text="should not be crawled"))
        webindex.add(seed=[self.base + "/"])
        self.crawl(depth=1, max_pages=20)
        urls = self.urls()
        self.assertTrue(any(url.endswith("/a") for url in urls), urls)
        self.assertFalse(any("/off" in url for url in urls), urls)
        self.assertFalse(any("/off" in row[0]
                             for row in self.log_rows("%/off%")))

    def test_dedup_fragment_utm_and_content(self):
        self.route("/", _page("Home", [
            "/d1", "/d1#frag", "/d1?utm_source=x", "/d2"]))
        same = _page("Same", text="identical payload marker")
        self.route("/d1", same)
        self.route("/d2", same)
        webindex.add(seed=[self.base + "/"])
        self.crawl(depth=1, max_pages=20)
        urls = self.urls()
        self.assertEqual(len(urls), 2, urls)  # 首页＋一篇（同内容只留一）
        self.assertFalse(any("#" in url or "utm_" in url for url in urls), urls)
        outcomes = [row[2] for row in self.log_rows("%/d2")]
        self.assertEqual(outcomes, ["duplicate"], outcomes)


# ---------------------------------------------------------------------------
# 四  robots／Crawl-delay
# ---------------------------------------------------------------------------
class Robots(_Base):
    def test_robots_denied_and_delay(self):
        self.site["robots"] = ("User-agent: *\nDisallow: /private\n"
                               "Crawl-delay: 1\n")
        self.route("/", _page("Home", ["/a", "/private/secret"]))
        self.route("/a", _page("A", text="public"))
        self.route("/private/secret", _page("Secret", text="private"))
        webindex.add(seed=[self.base + "/"])
        sleeps: list[float] = []
        self.crawl(depth=1, max_pages=20, record_sleeps=sleeps)
        urls = self.urls()
        self.assertFalse(any("/private/" in url for url in urls), urls)
        outcomes = [row[2] for row in self.log_rows("%/private/%")]
        self.assertIn("robots-denied", outcomes)
        self.assertTrue(any(float(value) >= 0.9 for value in sleeps), sleeps)


# ---------------------------------------------------------------------------
# 五～七  增量／过滤／sitemap 扩散
# ---------------------------------------------------------------------------
class Incremental(_Base):
    def test_second_crawl_fetches_only_changed_and_new(self):
        self.route("/", _page("Home", ["/a", "/b"], "root"))
        self.route("/a", _page("A", ["/g1", "/g2"], "alpha"))
        self.route("/b", _page("B", text="bravo"))
        self.route("/g1", _page("G1", text="g one"))
        self.route("/g2", _page("G2", text="g two"))
        webindex.add(seed=[self.base + "/", ])
        first = self.crawl(depth=2, max_pages=50)
        self.assertEqual(first["pages"], 5, first)

        # 改一页（a：正文变＋新链 /new）＋加一个新页
        self.route("/a", _page("A", ["/g1", "/g2", "/new"], "alpha changed"))
        self.route("/new", _page("New", text="brand new page"))
        old = (datetime.now(timezone.utc) - timedelta(days=30)).strftime(
            "%Y-%m-%dT%H:%M:%SZ")
        conn = sqlite3.connect(self.db)
        try:
            conn.execute("UPDATE crawl_log SET at=?, visited_at=? WHERE url=?",
                         (old, old, self.base + "/a"))
            conn.commit()
        finally:
            conn.close()

        second = self.crawl(depth=2, max_pages=50)
        self.assertEqual(second["pages"], 2,
                         f"只抓 a（过期且改）＋ /new（新链）: {second}")
        self.assertEqual(second["indexed"], 2, second)
        self.assertGreaterEqual(second["skipped_fresh"], 4, second)
        self.assertIn(self.base + "/new", self.urls())
        conn = sqlite3.connect(self.db)
        try:
            row = conn.execute(
                "SELECT body_sha16 FROM docs WHERE url=?",
                (self.base + "/a",)).fetchone()
            body = webindex._load_body(row[0], conn)
        finally:
            conn.close()
        self.assertIn("changed", body)

    def test_page_links_persisted(self):
        self.route("/", _page("Home", ["/a"], "root"))
        self.route("/a", _page("A", text="leaf"))
        webindex.add(seed=[self.base + "/"])
        self.crawl(depth=1, max_pages=10)
        conn = sqlite3.connect(self.db)
        try:
            rows = []
            for row in conn.execute(
                    "SELECT source_id, from_url, targets FROM doc_links"):
                for to_url in webindex._unpack_targets(row[2]):
                    rows.append((row[1], to_url))
        finally:
            conn.close()
        self.assertIn((self.base + "/", self.base + "/a"), rows)


class Filters(_Base):
    def test_include_and_exclude(self):
        self.route("/", _page("Home", ["/a", "/b", "/skip"]))
        self.route("/a", _page("A", text="alpha"))
        self.route("/b", _page("B", text="bravo"))
        self.route("/skip", _page("Skip", text="skip me"))
        webindex.add(seed=[self.base + "/"],
                     include=r"/(|a|b|skip)$", exclude="skip")
        self.crawl(depth=1, max_pages=10)
        urls = self.urls()
        self.assertEqual(len(urls), 3, urls)
        self.assertFalse(any(url.endswith("/skip") for url in urls), urls)
        outcomes = [row[2] for row in self.log_rows("%/skip")]
        self.assertIn("filtered-out", outcomes)
        notes = [row[3] for row in self.log_rows("%/skip")]
        self.assertIn("exclude", notes)


class SitemapSpread(_Base):
    def test_sitemap_seed_expands_links(self):
        self.route("/", _page("Home", ["/a", "/b", "/c"]))
        for child in ("a", "b", "c"):
            self.route(f"/{child}", _page(f"Page {child}", text=child))
        sitemap = (f"<?xml version='1.0' encoding='UTF-8'?><urlset>"
                   f"<url><loc>{self.base}/</loc></url></urlset>")
        self.route("/sitemap.xml", sitemap, "application/xml")
        webindex.add(sitemap=self.base + "/sitemap.xml")
        result = self.crawl(depth=1, max_pages=20)
        self.assertEqual(result["pages"], 4, result)
        self.assertEqual(result["stats"]["docs"], 4)


# ---------------------------------------------------------------------------
# 八～十一 排序接线
# ---------------------------------------------------------------------------
class Ranking(_Base):
    def _insert(self, url: str, title: str, body: str,
                fetched_at: str | None = None) -> None:
        conn, _ = webindex._connect(self.db)
        try:
            with conn:
                webindex._index_doc(conn, 1, url, title, body,
                                    sha16(title + "\n" + body),
                                    fetched_at or webindex._now())
            if fetched_at:
                conn.execute("UPDATE docs SET fetched_at=? WHERE url=?",
                             (fetched_at, url))
                conn.commit()
        finally:
            conn.close()

    def test_trust_param_reorders(self):
        self._insert("https://trusted.example/a", "Python",
                     "python tutorial alpha")
        self._insert("https://other.example/b", "Python",
                     "python tutorial bravo")
        plain = webindex.local_search(
            "python", path=self.db, rank={"trust": [], "half_life_days": 30})
        boosted = webindex.local_search(
            "python", path=self.db,
            rank={"trust": ["trusted.example"], "trust_boost": 0.2,
                  "half_life_days": 30})
        self.assertFalse(any(row["trust_hit"] for row in plain), plain)
        self.assertTrue(boosted[0]["url"].startswith("https://trusted."),
                        boosted)
        self.assertTrue(boosted[0]["trust_hit"])
        self.assertGreater(boosted[0]["score"], plain[0]["score"])

    def test_half_life_param_reorders(self):
        old = (datetime.now(timezone.utc) - timedelta(days=400)).strftime(
            "%Y-%m-%dT%H:%M:%SZ")
        new = webindex._now()
        self._insert("https://docs.example/old", "Python", "python old", old)
        self._insert("https://docs.example/new", "Python", "python new", new)
        short = webindex.local_search(
            "python", path=self.db,
            rank={"trust": [], "half_life_days": 30})
        self.assertTrue(short[0]["url"].endswith("/new"), short)
        self.assertGreater(short[0]["freshness"], short[1]["freshness"])
        # 半衰期拉到 10 年：旧文档的新鲜度惩罚几乎消失，两篇差距收窄
        long = webindex.local_search(
            "python", path=self.db,
            rank={"trust": [], "half_life_days": 3650})
        gap_short = abs(short[0]["freshness"] - short[1]["freshness"])
        gap_long = abs(long[0]["freshness"] - long[1]["freshness"])
        self.assertGreater(gap_short, 0.8, short)
        self.assertLess(gap_long, 0.2, long)

    def test_identifier_weighting(self):
        # 批 48-B 失败题形态：中文题面里只有一个真标识符 `__exit__`。
        self._insert(
            "https://docs.python.org/3/reference/compound_stmts.html",
            "With statement", "__exit__ order nested context managers")
        self._insert(
            "https://docs.python.org/3/reference/expressions.html",
            "Order", "order order order with as order order")
        query = "在 `with` 中 `__exit__` 的调用顺序是什么？order"
        rows = webindex.local_search(query, path=self.db, k=5)
        self.assertGreaterEqual(len(rows), 2, rows)
        self.assertIn("compound_stmts", rows[0]["url"], rows)
        self.assertGreater(rows[0]["coverage"], rows[1]["coverage"])

    def test_stats_numbers(self):
        self.route("/", _page("Home", ["/a", "/b"], "body words here"))
        self.route("/a", _page("A", text="alpha words"))
        self.route("/b", _page("B", text="bravo words"))
        webindex.add(seed=[self.base + "/"])
        self.crawl(depth=1, max_pages=10)
        stats = webindex.stats(path=self.db)
        self.assertEqual(stats["docs"], 3)
        self.assertEqual(stats["sources"], 1)
        self.assertGreater(stats["terms"], 0)
        self.assertGreater(stats["bytes"], 0)
        self.assertEqual(stats["crawl_log"], 3)


# ---------------------------------------------------------------------------
# 十二 CLI：sih webindex add/crawl/stats/drop --pack
# ---------------------------------------------------------------------------
TASK_TOML = """
id = "self-task"
question = "这条自测任务问什么？请说明判据。"
task_class = "task.recreate"
gate = "command"
standard = "silver"
confidence = "high"
provenance = ["https://example.test/source"]

[gate_params]
command = 'test -f answer.md'
"""


class Cli(_Base):
    def _make_pack(self, base: str) -> Path:
        root = self.tmp / "packs"
        pack = root / "demo"
        (pack / "tasks").mkdir(parents=True)
        (pack / "tasks" / "self-task.toml").write_text(
            TASK_TOML, encoding="utf-8")
        source = root / "sources" / "demo"
        source.mkdir(parents=True)
        (source / "source.toml").write_text(f"""
schema_version = 2
kind = "web"
name = "demo"
description = "测试源"
language = "en"
license = "test"

[[seeds]]
type = "url"
value = "{base}/a"

[crawl]
max_pages = 10
max_depth = 0
per_domain_delay_s = 1.0

[rank]
trust = ["127.0.0.1"]
""", encoding="utf-8")
        (pack / "domain.toml").write_text("""
schema_version = 2
kind = "leaf"
name = "demo"
description = "测试叶"
language = "en"

uses = [
  { source = "demo", weight = 1.0, half_life_days = 180 },
]

tools = ["webindex"]
tasks = ["self-task"]

[gates.command]
""", encoding="utf-8")
        return root

    def _sih(self, *args: str, root: Path) -> dict:
        env = dict(os.environ)
        env["SIH_WEBINDEX_DIR"] = str(self.tmp / "sih")
        env.pop("SIH_WEBINDEX_PATH", None)
        proc = subprocess.run(
            [sys.executable, str(PATHS.get("file_runtime_bin_sih")), "webindex",
             *args, "--root", str(root)],
            capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        lines = [line for line in proc.stdout.strip().splitlines() if line]
        payload = json.loads(lines[-1])
        self.assertEqual(payload["tool"], "sih")
        self.assertEqual(payload["status"], "ok")
        return payload["detail"]

    def test_cli_roundtrip(self):
        self.route("/a", _page("A", text="cli page"))
        root = self._make_pack(self.base)
        added = self._sih("add", "--pack", "demo", root=root)
        self.assertEqual(added["pack"], "demo")
        crawled = self._sih("crawl", "--pack", "demo", root=root)
        self.assertEqual(crawled["stats"]["docs"], 1, crawled)
        stats = self._sih("stats", "--pack", "demo", root=root)
        self.assertEqual(stats["docs"], 1)
        dropped = self._sih("drop", "--pack", "demo", "--source-id",
                            "1", root=root)
        self.assertGreaterEqual(dropped["dropped_sources"], 1, dropped)


if __name__ == "__main__":
    unittest.main()

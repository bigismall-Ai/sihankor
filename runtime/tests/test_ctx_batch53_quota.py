"""批 53：爬虫预算改「每源配额＋公平调度」（round-robin）。

背景（批 52 实测）：`max_pages` 是单次总上限而不是每源配额，多源包里第一个
源会吃光预算，排在其后的源只拿到根页；本批把调度改成轮转，并给每源配额、
每源深度覆盖、每源统计。

全部离线：目录种子用临时文件现造；HTTP 用例走本地 `http.server`；
包用例在临时目录现造 leaf（只读本机，不抓外网）。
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
command = 'test -f answer.md'
"""


def _source_toml(name: str, seeds: str, crawl: str = "") -> str:
    crawl = crawl or ("[crawl]\nmax_pages = 200\nmax_depth = 2\n"
                      "per_domain_delay_s = 1.0\nobey_robots = true")
    return f"""
schema_version = 2
kind = "web"
name = "{name}"
description = "批 53 测试源"
language = "en"
license = "test"

{seeds}

{crawl}

[rank]
trust = []
"""


def _leaf_toml(name: str, source: str) -> str:
    return f"""
schema_version = 2
kind = "leaf"
name = "{name}"
description = "批 53 测试叶"
language = "en"

uses = [
  {{ source = "{source}", weight = 1.0, half_life_days = 30 }},
]

tools = ["webindex"]
tasks = ["self-task"]

[gates.command]
"""


def _make_leaf(root: Path, name: str, seeds: str, crawl: str = "") -> Path:
    pack = root / name
    (pack / "tasks").mkdir(parents=True, exist_ok=True)
    source_dir = root / "sources" / name
    source_dir.mkdir(parents=True, exist_ok=True)
    (source_dir / "source.toml").write_text(
        _source_toml(name, seeds, crawl), encoding="utf-8")
    (pack / "domain.toml").write_text(_leaf_toml(name, name),
                                      encoding="utf-8")
    (pack / "tasks" / "self-task.toml").write_text(TASK_TOML, encoding="utf-8")
    return pack


class _Handler(BaseHTTPRequestHandler):
    site = None

    def do_GET(self):  # noqa: N802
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
        self.env_backup = {key: os.environ.get(key) for key in
                           ("SIH_WEBINDEX_PATH", "SIH_WEBINDEX_DIR", "HOME")}
        os.environ["SIH_WEBINDEX_PATH"] = str(self.db)
        os.environ["HOME"] = str(self.tmp / "home")
        os.environ.pop("SIH_WEBINDEX_DIR", None)
        self.site = {"routes": {}, "hits": [], "robots": ""}
        _Handler.site = self.site
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        self.alt = f"http://localhost:{self.server.server_port}"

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

    def make_dir(self, name: str, count: int) -> Path:
        folder = self.tmp / name
        folder.mkdir(parents=True, exist_ok=True)
        for index in range(count):
            (folder / f"{name}-{index}.md").write_text(
                f"# {name} page {index}\n\nbody {name} {index}\n",
                encoding="utf-8")
        return folder

    def crawl(self, **kwargs):
        with mock.patch.object(webindex, "_sleep", lambda seconds: None):
            return webindex.crawl(**kwargs)

    def by_source_pages(self, result) -> list[int]:
        return [int(item["pages"]) for item in result["by_source"]]


# ---------------------------------------------------------------------------
# 一～二  轮转与每源配额
# ---------------------------------------------------------------------------
class RoundRobin(_Base):
    def test_two_sources_split_total_budget_evenly(self):
        """总预算 6 页、两个源：轮转应为 3/3，不是 6/0。"""
        left = self.make_dir("left", 5)
        right = self.make_dir("right", 5)
        webindex.add(dir=str(left))
        webindex.add(dir=str(right))
        result = self.crawl(depth=0, max_pages=6)
        self.assertEqual(result["per_source_max_pages"], 3)
        self.assertEqual(result["pages"], 6)
        self.assertEqual(self.by_source_pages(result), [3, 3],
                         f"轮转失效：{result['by_source']}")
        self.assertEqual(result["stats"]["docs"], 6)

    def test_one_source_quota_pause_does_not_starve_other(self):
        """单源配额用尽（2 页）后，另一个源仍能拿到自己的 2 页。"""
        left = self.make_dir("left", 10)
        right = self.make_dir("right", 10)
        webindex.add(dir=str(left))
        webindex.add(dir=str(right))
        result = self.crawl(depth=0, max_pages=100,
                            per_source_max_pages=2)
        self.assertEqual(result["pages"], 4)
        self.assertEqual(self.by_source_pages(result), [2, 2],
                         f"配额失效：{result['by_source']}")

    def test_source_with_no_work_lets_other_finish_quota(self):
        """一个源只有 1 页先干完，另一个源继续跑到自己的配额。"""
        tiny = self.make_dir("tiny", 1)
        big = self.make_dir("big", 10)
        webindex.add(dir=str(tiny))
        webindex.add(dir=str(big))
        result = self.crawl(depth=0, max_pages=100,
                            per_source_max_pages=3)
        self.assertEqual(self.by_source_pages(result), [1, 3],
                         f"调度没有继续：{result['by_source']}")

    def test_total_budget_still_caps_without_explicit_quota(self):
        """旧行为：不配 per_source_max_pages 时，总量仍受 max_pages 约束。"""
        left = self.make_dir("left", 10)
        right = self.make_dir("right", 10)
        webindex.add(dir=str(left))
        webindex.add(dir=str(right))
        result = self.crawl(depth=0, max_pages=5)
        self.assertEqual(result["pages"], 5, result)
        self.assertLessEqual(sum(self.by_source_pages(result)), 5)
        self.assertEqual(result["stats"]["docs"], 5)


# ---------------------------------------------------------------------------
# 三  每源深度覆盖
# ---------------------------------------------------------------------------
class PerSourceDepth(_Base):
    def test_seed_max_depth_overrides_global(self):
        """两个源同一台上不同主机名；一个 max_depth=0，一个=2。"""
        self.route("/r0", _page("Root zero", ["/c0"], "root zero"))
        self.route("/c0", _page("Child zero", text="child zero"))
        self.route("/r2", _page("Root two", ["/c1"], "root two"))
        self.route("/c1", _page("Child two", ["/g1"], "child two"))
        self.route("/g1", _page("Grand two", text="grand two"))
        webindex.add(seed=[self.base + "/r0"])
        webindex.add(seed=[self.alt + "/r2"])
        conn, _ = webindex._connect(self.db)
        try:
            with conn:
                conn.execute("UPDATE sources SET max_depth=? WHERE id=1", (0,))
                conn.execute("UPDATE sources SET max_depth=? WHERE id=2", (2,))
        finally:
            conn.close()
        result = self.crawl(depth=2, max_pages=50,
                            per_source_max_pages=20)
        self.assertEqual(self.by_source_pages(result), [1, 3],
                         f"每源深度没生效：{result['by_source']}")
        docs = [row[0] for row in sqlite3.connect(self.db).execute(
            "SELECT url FROM docs").fetchall()]
        self.assertIn(self.base + "/r0", docs)
        self.assertIn(self.alt + "/r2", docs)
        self.assertIn(self.alt + "/c1", docs)
        self.assertIn(self.alt + "/g1", docs)
        self.assertNotIn(self.base + "/c0", docs)

    def test_pack_seed_max_depth_loaded_and_persisted(self):
        pack_root = self.tmp / "packs"
        seeds = (f'[[seeds]]\ntype = "seed"\nvalue = "{self.base}/r0"\n'
                 f'max_depth = 0\n\n'
                 f'[[seeds]]\ntype = "seed"\nvalue = "{self.alt}/r2"\n'
                 f'max_depth = 2\n')
        _make_leaf(pack_root, "qd", seeds)
        os.environ["SIH_WEBINDEX_DIR"] = str(self.tmp / "volumes")
        added = webindex.add(pack="qd", root=str(pack_root))
        self.assertEqual(added["added"], 2)
        conn, db = webindex._connect(Path(os.environ["SIH_WEBINDEX_DIR"])
                                     / "webindex-src-qd.sqlite")
        try:
            depths = [row[0] for row in conn.execute(
                "SELECT max_depth FROM sources ORDER BY id").fetchall()]
        finally:
            conn.close()
        self.assertEqual(depths, [0, 2])
        leaf = domainpacks.load_leaf("qd", str(pack_root))
        self.assertEqual([seed.max_depth for seed in leaf.seeds], [0, 2])


# ---------------------------------------------------------------------------
# 四  每源统计（stats.by_source）
# ---------------------------------------------------------------------------
class SourceStats(_Base):
    def test_stats_reports_per_source_counts(self):
        left = self.make_dir("left", 4)
        right = self.make_dir("right", 4)
        webindex.add(dir=str(left))
        webindex.add(dir=str(right))
        self.crawl(depth=0, max_pages=4, per_source_max_pages=2)
        stats = webindex.stats(path=self.db)
        self.assertEqual(len(stats["by_source"]), 2)
        for item, locator in zip(stats["by_source"], (left, right)):
            self.assertEqual(item["locator"], str(locator.resolve()))
            self.assertEqual(item["pages"], 2)
            self.assertEqual(item["indexed"], 2)
            self.assertEqual(item["duplicates"], 0)
            self.assertIn("skipped_fresh", item)
            self.assertIn("skipped_robots", item)
            self.assertIn("skipped_exclude", item)

    def test_fresh_robots_exclude_breakdown(self):
        self.site["robots"] = "User-agent: *\nDisallow: /private\n"
        self.route("/", _page("Home", ["/a", "/skip", "/private/x"]))
        self.route("/a", _page("A", text="alpha"))
        self.route("/skip", _page("Skip", text="skip me"))
        self.route("/private/x", _page("Private", text="private"))
        webindex.add(seed=[self.base + "/"], exclude="skip")
        self.crawl(depth=1, max_pages=10)
        second = self.crawl(depth=1, max_pages=10)
        self.assertGreaterEqual(second["skipped_fresh"], 2, second)
        item = webindex.stats(path=self.db)["by_source"][0]
        self.assertGreaterEqual(item["skipped_robots"], 1, item)
        self.assertGreaterEqual(item["skipped_exclude"], 1, item)
        self.assertGreaterEqual(item["skipped_fresh"], 2, item)
        self.assertEqual(item["indexed"], 2, item)


# ---------------------------------------------------------------------------
# 五  包配置 per_source_max_pages
# ---------------------------------------------------------------------------
class PackQuota(_Base):
    def test_pack_explicit_quota_limits_each_source(self):
        left = self.make_dir("left", 6)
        right = self.make_dir("right", 6)
        pack_root = self.tmp / "packs"
        seeds = (f'[[seeds]]\ntype = "dir"\nvalue = "{left}"\n\n'
                 f'[[seeds]]\ntype = "dir"\nvalue = "{right}"\n')
        crawl = "[crawl]\nmax_pages = 100\nmax_depth = 1\n" \
                "per_source_max_pages = 2\n"
        _make_leaf(pack_root, "qq", seeds, crawl)
        os.environ["SIH_WEBINDEX_DIR"] = str(self.tmp / "volumes")
        webindex.add(pack="qq", root=str(pack_root))
        leaf = domainpacks.load_leaf("qq", str(pack_root))
        self.assertEqual(leaf.crawl["per_source_max_pages"], 2)
        result = self.crawl(pack="qq", root=str(pack_root))
        self.assertEqual(result["per_source_max_pages"], 2)
        self.assertEqual(self.by_source_pages(result), [2, 2],
                         f"包配额没生效：{result['by_source']}")
        self.assertEqual(result["pages"], 4)


if __name__ == "__main__":
    unittest.main()

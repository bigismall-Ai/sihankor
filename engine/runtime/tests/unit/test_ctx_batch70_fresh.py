"""批 70：知识包新鲜度——清单版本、TTL 探活、增量更新、法规确认闸。

全部离线：包与卷都在临时目录；探活／抓取一律用假 transport 计数，
不抓外网、不碰用户目录。

覆盖（13 例）：
  一  TTL 过期 → stale；未过期 → fresh；
  二  探活失败 → unknown（不猜）；
  三  抽样只探 5%（100 篇 → 5 次 HEAD）；
  四  ETag 变了 → stale／changed；
  五  增量更新只抓变化页（改 1 页＋新增 1 页 → changed_docs=2，只 GET 2 次）；
  六  未变页跳过（全 304 → changed_docs=0，GET 0 次）；
  七  法规包无确认 → 拒更新；有确认 → 通过（落 pack.confirmed）；
  八  旧包（无 etag）→ unknown，且可全量重建不崩；
  九  检索回执四字段齐全；
  十  search_packs 结果与包级回执都带版本／新鲜度；
  十一 清单版本＝sha16(manifest)，更新前后版本必变；
  十二 非法 refresh 配置拒载；
  十三 update 落 pack.updated 事件（字段齐全）。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path


from sihruntime import domainpacks, freshpack, webindex  # noqa: E402
from sihruntime.canon import sha16  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")


def _ts(days_ago: float = 0.0) -> str:
    when = datetime.now(timezone.utc) - timedelta(days=days_ago)
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def _digest(title: str, body: str) -> str:
    return sha16(f"{title}\n{body}")


def _doc(title: str, body: str, *, etag: str = "", last_modified: str = "",
         fetched_at: str | None = None) -> dict:
    return {
        "etag": etag,
        "last_modified": last_modified,
        "sha16": _digest(title, body),
        "fetched_at": fetched_at or _ts(),
    }


class _FakeTransport:
    """假探活／抓取：记录 head/get 调用；页面正文由测试给定。"""

    def __init__(self, pages: dict, *, fail: bool = False):
        self.pages = dict(pages)
        self.fail = fail
        self.head_calls: list[str] = []
        self.get_calls: list[str] = []

    def head(self, url, etag=None, last_modified=None):
        self.head_calls.append(url)
        if self.fail:
            return {"status": 0, "etag": "", "last_modified": "",
                    "error": "probe failed"}
        page = self.pages.get(url)
        if page is None:
            return {"status": 404, "etag": "", "last_modified": "",
                    "error": "not found"}
        if etag and page.get("etag") == etag:
            return {"status": 304, "etag": page.get("etag", ""),
                    "last_modified": page.get("last_modified", ""), "error": ""}
        if last_modified and page.get("last_modified") == last_modified:
            return {"status": 304, "etag": page.get("etag", ""),
                    "last_modified": page.get("last_modified", ""), "error": ""}
        return {"status": 200, "etag": page.get("etag", ""),
                "last_modified": page.get("last_modified", ""), "error": ""}

    def get(self, url):
        self.get_calls.append(url)
        page = self.pages.get(url)
        if page is None:
            return {"status": 404, "body": b"", "error": "not found"}
        return {"status": 200, "body": page["body"], "etag": page.get("etag", ""),
                "last_modified": page.get("last_modified", ""), "error": ""}

    def urls(self, source):
        return sorted(self.pages)


class _Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.root = self.tmp / "data"
        (self.root / "domains").mkdir(parents=True)
        (self.root / "sources").mkdir(parents=True)
        self.volumes = self.tmp / "volumes"
        self.volumes.mkdir()
        self._env = {key: os.environ.get(key) for key in
                     ("SIH_DOMAIN_ROOT", "SIH_SOURCE_ROOT",
                      "SIH_WEBINDEX_DIR")}
        os.environ["SIH_DOMAIN_ROOT"] = str(self.root / "domains")
        os.environ["SIH_SOURCE_ROOT"] = str(self.root / "sources")
        os.environ["SIH_WEBINDEX_DIR"] = str(self.volumes)
        webindex._STORES.clear()

    def tearDown(self):
        for store in list(getattr(webindex, "_STORES", {}).values()):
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

    def source(self, name: str = "docs", *, ttl: float = 7,
               requires_confirmation: bool = False,
               mode: str = "etag") -> domainpacks.Source:
        directory = self.root / "sources" / name
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "source.toml").write_text(f"""
schema_version = 2
kind = "web"
name = "{name}"
description = "批70 测试源"
language = "en"
license = "test"

[refresh]
ttl_days = {ttl}
check_mode = "{mode}"
sample_rate = 0.05
requires_confirmation = {str(requires_confirmation).lower()}

[[seeds]]
type = "url"
value = "https://example.test/{name}/seed"

[crawl]
max_pages = 10
max_depth = 0
per_domain_delay_s = 1.0
obey_robots = true
""", encoding="utf-8")
        return domainpacks.load_source(name, self.root)

    def save(self, source, docs: dict, *, built_at: str | None = None) -> dict:
        manifest = freshpack.build_manifest(
            source, docs, built_at=built_at or _ts())
        freshpack.save_manifest(source, manifest)
        return manifest

    # 造一张真卷，供检索回执集成用。
    def index_docs(self, source, docs: list[tuple[str, str, str]]):
        conn, _ = webindex._connect(
            source.volume_path(), tokenizer=source.tokenizer,
            pack=source.name, score_kind=source.score_kind,
            schema_version=2)
        try:
            with conn:
                for url, title, body in docs:
                    webindex._index_doc(conn, 1, url, title, body,
                                        _digest(title, body), _ts(),
                                        lang=source.language, pack=source.name)
        finally:
            conn.close()


class TtlTests(_Base):
    def test_ttl_expired_is_stale(self):
        source = self.source(ttl=7)
        self.save(source, {"https://example.test/a": _doc("a", "alpha", etag="v1")},
                  built_at=_ts(days_ago=10))
        row = freshpack.status(source)
        self.assertEqual(row["verdict"], "stale")
        self.assertGreater(row["age_days"], 7)
        self.assertFalse(row["sampled"])

    def test_ttl_fresh_is_fresh(self):
        source = self.source(ttl=7)
        self.save(source, {"https://example.test/a": _doc("a", "alpha", etag="v1")},
                  built_at=_ts())
        row = freshpack.status(source)
        self.assertEqual(row["verdict"], "fresh")
        self.assertLessEqual(row["age_days"], 7)

    def test_probe_failure_is_unknown(self):
        source = self.source(ttl=7)
        self.save(source, {"https://example.test/a": _doc("a", "alpha", etag="v1")})
        transport = _FakeTransport({}, fail=True)
        row = freshpack.status(source, transport=transport)
        self.assertEqual(row["verdict"], "unknown")
        self.assertTrue(row["errors"])

    def test_sample_rate_only_probes_five_percent(self):
        source = self.source(ttl=7)
        docs = {}
        pages = {}
        for index in range(100):
            url = f"https://example.test/doc{index}"
            docs[url] = _doc(f"doc {index}", f"alpha {index}", etag="v1")
            pages[url] = {"body": f"<title>doc {index}</title><p>alpha</p>",
                          "etag": "v1", "last_modified": ""}
        self.save(source, docs)
        transport = _FakeTransport(pages)
        row = freshpack.status(source, transport=transport)
        self.assertEqual(len(transport.head_calls), 5)
        self.assertEqual(row["sampled_docs"], 5)
        self.assertTrue(row["sampled"])
        self.assertEqual(row["verdict"], "fresh")

    def test_changed_etag_is_stale(self):
        source = self.source(ttl=30)
        url = "https://example.test/a"
        self.save(source, {url: _doc("a", "alpha", etag="v1")})
        transport = _FakeTransport(
            {url: {"body": "<title>a</title><p>alpha</p>", "etag": "v2",
                   "last_modified": ""}})
        row = freshpack.status(source, transport=transport)
        self.assertEqual(row["verdict"], "stale")
        self.assertTrue(row["changed"])
        self.assertEqual(row["changed_docs"], 1)


class UpdateTests(_Base):
    def test_incremental_only_fetches_changed_and_added(self):
        source = self.source()
        a, b, c, d = (f"https://example.test/{name}" for name in "abcd")
        self.save(source, {
            a: _doc("a", "alpha", etag="a1"),
            b: _doc("b", "bravo", etag="b1"),
            c: _doc("c", "charlie", etag="c1"),
        })
        transport = _FakeTransport({
            a: {"body": "<title>a</title><p>alpha</p>", "etag": "a1",
                "last_modified": ""},
            b: {"body": "<title>b</title><p>bravo changed</p>", "etag": "b2",
                "last_modified": ""},
            c: {"body": "<title>c</title><p>charlie</p>", "etag": "c1",
                "last_modified": ""},
            d: {"body": "<title>d</title><p>delta new</p>", "etag": "d1",
                "last_modified": ""},
        })
        before = freshpack.load_manifest(source)["pack_version"]
        event = freshpack.update(source, transport=transport,
                                 index=lambda items, removed: len(items))
        self.assertEqual(event["type"], "pack.updated")
        self.assertEqual(event["changed_docs"], 2)   # b 改 + d 新增
        self.assertEqual(event["added"], 1)
        self.assertEqual(sorted(transport.get_calls), [b, d])
        self.assertNotEqual(event["before_version"], event["after_version"])
        self.assertEqual(event["before_version"], before)
        self.assertEqual(event["reindexed"], 2)

    def test_unchanged_pages_are_skipped(self):
        source = self.source()
        a = "https://example.test/a"
        self.save(source, {a: _doc("a", "alpha", etag="a1")})
        transport = _FakeTransport({
            a: {"body": "<title>a</title><p>alpha</p>", "etag": "a1",
                "last_modified": ""}})
        event = freshpack.update(source, transport=transport,
                                 index=lambda items, removed: len(items))
        self.assertEqual(event["changed_docs"], 0)
        self.assertEqual(transport.get_calls, [])

    def test_legal_pack_without_confirmation_is_rejected(self):
        source = self.source(name="legal", requires_confirmation=True)
        a = "https://example.test/law"
        self.save(source, {a: _doc("law", "条文", etag="v1")})
        transport = _FakeTransport({
            a: {"body": "<title>law</title><p>条文</p>", "etag": "v2",
                "last_modified": ""}})
        with self.assertRaises(freshpack.FreshpackError) as caught:
            freshpack.update(source, transport=transport,
                             index=lambda items, removed: len(items))
        self.assertEqual(caught.exception.code, "confirmation_required")
        self.assertEqual(transport.get_calls, [])

    def test_legal_pack_after_confirmation_updates(self):
        source = self.source(name="legal", requires_confirmation=True)
        a = "https://example.test/law"
        self.save(source, {a: _doc("law", "条文", etag="v1")})
        event = freshpack.confirm(source, "moc", "批量更新法规", now=_ts())
        self.assertEqual(event["type"], "pack.confirmed")
        transport = _FakeTransport({
            a: {"body": "<title>law</title><p>条文</p>", "etag": "v2",
                "last_modified": ""}})
        update = freshpack.update(source, transport=transport,
                                  index=lambda items, removed: len(items))
        self.assertEqual(update["changed_docs"], 1)
        lines = [json.loads(line) for line in
                 freshpack.events_path(source).read_text(
                     encoding="utf-8").splitlines()]
        self.assertEqual([line["type"] for line in lines],
                         ["pack.confirmed", "pack.updated"])

    def test_old_pack_without_etag_is_unknown_and_rebuilds(self):
        source = self.source()
        a = "https://example.test/a"
        b = "https://example.test/b"
        self.save(source, {
            a: _doc("a", "alpha", etag=""),
            b: _doc("b", "bravo", etag=""),
        })
        self.assertEqual(freshpack.status(source)["verdict"], "unknown")
        transport = _FakeTransport({
            a: {"body": "<title>a</title><p>alpha</p>", "etag": "a1",
                "last_modified": ""},
            b: {"body": "<title>b</title><p>bravo</p>", "etag": "b1",
                "last_modified": ""},
        })
        event = freshpack.update(source, transport=transport,
                                 index=lambda items, removed: len(items))
        self.assertEqual(event["changed_docs"], 2)
        self.assertEqual(sorted(transport.get_calls), [a, b])
        self.assertEqual(freshpack.status(source)["verdict"], "fresh")


class ReceiptTests(_Base):
    def test_receipt_fields(self):
        source = self.source(ttl=7)
        self.save(source, {"https://example.test/a": _doc("a", "alpha", etag="v1")},
                  built_at=_ts())
        receipt = freshpack.receipt(source)
        self.assertEqual(set(receipt), {"pack_version", "built_at", "stale",
                                        "age_days"})
        self.assertFalse(receipt["stale"])
        self.assertIsInstance(receipt["age_days"], float)

    def test_search_packs_result_carries_freshness(self):
        source = self.source(name="docs", ttl=7)
        url = "https://example.test/alpha"
        self.index_docs(source, [(url, "alpha doc", "alpha alpha body")])
        manifest = self.save(
            source, {url: _doc("alpha doc", "alpha alpha body", etag="v1")})
        leaf_dir = self.root / "domains" / "pack"
        (leaf_dir / "tasks").mkdir(parents=True)
        (leaf_dir / "domain.toml").write_text("""
schema_version = 2
kind = "leaf"
name = "pack"
description = "批70 检索回执"
language = "en"
uses = [{ source = "docs", weight = 1.0, half_life_days = 30 }]
tools = ["websearch"]
tasks = ["tw"]

[gates.command]
""", encoding="utf-8")
        (leaf_dir / "tasks" / "tw.toml").write_text("""
id = "tw"
question = "这条自测任务问什么？请说明判据。"
task_class = "task.recreate"
gate = "command"
standard = "silver"
confidence = "high"
provenance = ["https://example.test/source"]

[gate_params]
command = 'test -f answer.md'
""", encoding="utf-8")
        out = domainpacks.search_packs("alpha", ["pack"], k=5,
                                       root=self.root)
        self.assertTrue(out["results"])
        row = out["results"][0]
        for key in ("pack_version", "built_at", "stale", "age_days"):
            self.assertIn(key, row)
        self.assertEqual(row["pack_version"], manifest["pack_version"])
        self.assertEqual(out["freshness"]["docs"]["pack_version"],
                         manifest["pack_version"])
        self.assertFalse(out["stale"])


class ConfigTests(_Base):
    def test_manifest_version_is_sha16_of_manifest(self):
        source = self.source()
        manifest = self.save(
            source, {"https://example.test/a": _doc("a", "alpha")})
        payload = {
            "schema": manifest["schema"],
            "pack": manifest["pack"],
            "built_at": manifest["built_at"],
            "refresh": manifest["refresh"],
            "docs": manifest["docs"],
        }
        from sihruntime.canon import canonical_json
        self.assertEqual(manifest["pack_version"],
                         sha16(canonical_json(payload)))
        self.assertEqual(freshpack.manifest_version(manifest),
                         manifest["pack_version"])

    def test_bad_refresh_is_rejected(self):
        directory = self.root / "sources" / "bad"
        directory.mkdir(parents=True)
        (directory / "source.toml").write_text("""
schema_version = 2
kind = "web"
name = "bad"
description = "坏配置"
language = "en"
license = "test"
[refresh]
ttl_days = 7
check_mode = "guess"
[[seeds]]
type = "url"
value = "https://example.test/bad"
""", encoding="utf-8")
        with self.assertRaises(domainpacks.DomainPackError) as caught:
            domainpacks.load_source("bad", self.root)
        self.assertEqual(caught.exception.code, "bad_check_mode")

    def test_update_writes_pack_updated_event(self):
        source = self.source()
        a = "https://example.test/a"
        self.save(source, {a: _doc("a", "alpha", etag="a1")})
        transport = _FakeTransport({
            a: {"body": "<title>a</title><p>alpha</p>", "etag": "a1",
                "last_modified": ""}})
        freshpack.update(source, transport=transport,
                         index=lambda items, removed: len(items))
        events = [json.loads(line) for line in
                  freshpack.events_path(source).read_text(
                      encoding="utf-8").splitlines()]
        self.assertEqual(len(events), 1)
        event = events[0]
        for key in ("pack", "before_version", "after_version", "changed_docs",
                    "added", "removed", "elapsed_s"):
            self.assertIn(key, event)


if __name__ == "__main__":
    unittest.main()

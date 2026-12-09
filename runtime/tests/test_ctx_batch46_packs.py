"""批 46：行业包（domain pack）接进运行时——加载、建卷、跨包检索合并。

全部离线：包用临时目录现造（另有两条读真实 `experiments/domainpacks` 的
用例，只读不抓网）；卷用临时 SQLite 现造；出网件一律 `mock.patch(_fetch)`。

覆盖（15 例）：
  一  leaf 加载成功（真实 py 包）／bundle 加载成功（真实 coding 包，18 条任务）；
  二  未知字段、非法 seeds.type、分词器闭集／语言不配 → 各自拒载；
  三  bundle 缺成员、嵌套 bundle、score_kind 混用 → 各自拒载；
  四  两卷合并：URL 归一去重、sha16 去重、z-score 归一后排序正确；
  五  统计不足（n<5）→ no_stats＋z=0.0，不报错；
  六  单卷缺失 → partial／missing_leaves，不报错；全缺 → no_usable_volume；
  七  lang 过滤在 SQL 层（一个词只存在于 en 文档，查 zh 必空）；
  八  rights.import_only_hosts 在 sitemap 展开时机械拦截＋crawl_log 留痕；
  九  gzip sitemap（.xml.gz 与根索引里的 gz 子图）能解压解析；
  十  代码里不出现行业名（coding／legal 只在数据里）。
"""
from __future__ import annotations

import gzip
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


from sihruntime import domainpacks, search_backends, webindex  # noqa: E402
from sihruntime.canon import sha16  # noqa: E402
from sihruntime.devices import PLATES, websearch  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

# 外部真实数据件根（siinfer 部署批 2026-11-16）：默认 Mac 工作区位，SIH_REAL_ROOT 可指到别处（服务器考场）；缺席＝相关考题如实跳过（环境缺席，不冒充绿）。
REAL_ROOT = Path(os.environ.get("SIH_REAL_ROOT",
                                "/Users/moc/workspaces/SiAgent/experiments/domainpacks"))

TASK_TOML = """
id = "{id}"
question = "这条自测任务问什么？请说明判据。"
task_class = "task.recreate"
gate = "command"
standard = "silver"
confidence = "high"
provenance = ["https://example.test/source"]

[gate_params]
command = 'test -f answer.md && grep -qF "自测" answer.md'
"""


def _source_toml(name: str, *, language="en", seeds="", rights="") -> str:
    return f"""
schema_version = 2
kind = "web"
name = "{name}"
description = "测试源"
language = "{language}"
license = "test"

{seeds}
{rights}

[crawl]
max_pages = 100
max_depth = 2
per_domain_delay_s = 1.0
obey_robots = true

[rank]
trust = []
"""


def _leaf_toml(name: str, *, source: str, description="测试叶") -> str:
    return f"""
schema_version = 2
kind = "leaf"
name = "{name}"
description = "{description}"
language = "en"

uses = [
  {{ source = "{source}", weight = 1.0, half_life_days = 30 }},
]

tools = ["read_file", "websearch"]
tasks = ["self-task"]

[gates.command]
"""


def _make_leaf(root: Path, name: str, *, parent: str = "", seeds="",
               rights="", language="en", tokenizer=None, score_kind=None,
               description="测试叶", **kwargs) -> Path:
    pack_dir = root / parent / name if parent else root / name
    (pack_dir / "tasks").mkdir(parents=True, exist_ok=True)
    if not seeds:
        # 没有别的种子时给一条绝对 URL 种子（源必须有 seeds）
        seeds = ('[[seeds]]\ntype = "url"\n'
                 f'value = "https://example.test/{name}/seed"\n')
    source_language = "zh" if (tokenizer in ("trigram", "jieba")
                               or score_kind == "bm25-trigram") else language
    source_dir = root.parent / "sources" / name
    source_dir.mkdir(parents=True, exist_ok=True)
    (source_dir / "source.toml").write_text(
        _source_toml(name, language=source_language, seeds=seeds,
                     rights=rights), encoding="utf-8")
    (pack_dir / "domain.toml").write_text(
        _leaf_toml(name, source=name, description=description),
        encoding="utf-8")
    (pack_dir / "tasks" / "self-task.toml").write_text(
        TASK_TOML.format(id="self-task"), encoding="utf-8")
    return pack_dir


def _make_bundle(root: Path, name: str, includes, merge="", *,
                 parent: str = "") -> Path:
    pack_dir = root / parent / name if parent else root / name
    pack_dir.mkdir(parents=True, exist_ok=True)
    body = "\n".join(f'  "{inc}",' for inc in includes)
    (pack_dir / "bundle.toml").write_text(f"""
schema_version = 2
kind = "bundle"
name = "{name}"
description = "测试 bundle"
includes = [
{body}
]

[index]
mode = "per-leaf"

[merge]
{merge}
""", encoding="utf-8")
    return pack_dir


def _make_volume(path: Path, docs, *, pack="a", lang="en",
                 tokenizer="unicode61", score_kind="bm25") -> Path:
    """造一个包卷：docs = [(url, title, body, doc_lang), ...]。

    抓取时间按 0.5 天等差铺开（真实爬取跨几天）；全部同一时刻会让新鲜度项
    成常数，卷内 σ 只剩 bm25 的 1e-7 量级，按 SPEC 默认 sigma_floor=1e-6
    会判「无分布」——那是测试夹具不真实，不是合并逻辑的问题。
    """
    from datetime import datetime, timedelta, timezone
    conn, _ = webindex._connect(path, tokenizer=tokenizer, pack=pack,
                               score_kind=score_kind, schema_version=2)
    try:
        with conn:
            for index, (url, title, body, doc_lang) in enumerate(docs):
                digest = webindex.sha16(title + "\n" + body)
                when = (datetime.now(timezone.utc)
                        - timedelta(days=index * 0.5)).strftime(
                            "%Y-%m-%dT%H:%M:%SZ")
                webindex._index_doc(conn, 1, url, title, body, digest,
                                    when, lang=doc_lang, pack=pack)
    finally:
        conn.close()
    return path


def _docs(prefix: str, counts, *, lang="en", title=None):
    out = []
    for index, count in enumerate(counts, start=1):
        out.append((f"https://{prefix}.test/doc{index}",
                    title or f"doc {index}",
                    ("alpha " * count).strip(), lang))
    return out


class _Env(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sih-pack46-"))
        self.root = self.tmp / "domains"
        self.root.mkdir()
        self.volumes = self.tmp / "volumes"
        self.volumes.mkdir()
        self._saved = {key: os.environ.get(key) for key in
                       ("SIH_DOMAIN_ROOT", "SIH_WEBINDEX_DIR",
                        "SIH_WEBINDEX_PATH")}
        os.environ["SIH_DOMAIN_ROOT"] = str(self.root)
        os.environ["SIH_WEBINDEX_DIR"] = str(self.volumes)
        os.environ.pop("SIH_WEBINDEX_PATH", None)

    def tearDown(self):
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


class LoadTests(_Env):
    def test_leaf_and_bundle_load_from_real_packs(self):
        if not REAL_ROOT.is_dir():
            self.skipTest("外部真实数据件不在场（SIH_REAL_ROOT 未指）——环境缺席如实跳过")
        self.assertTrue(REAL_ROOT.is_dir())
        leaf = domainpacks.load_pack("coding/py", REAL_ROOT)
        self.assertIsInstance(leaf, domainpacks.Leaf)
        self.assertEqual(leaf.name, "py")
        self.assertEqual(leaf.language, "en")
        self.assertEqual(len(leaf.tasks), 6)
        self.assertEqual([use.source for use in leaf.uses],
                         ["local-repo", "python-docs", "pytest-docs",
                          "packaging-spec"])
        self.assertTrue(str(leaf.volume_path()).endswith(
            "webindex-src-local-repo.sqlite"))
        self.assertEqual([seed.type for seed in leaf.seeds],
                         ["dir", "dir", "sitemap", "sitemap", "sitemap"])
        bundle = domainpacks.load_pack("coding", REAL_ROOT)
        self.assertIsInstance(bundle, domainpacks.Bundle)
        self.assertEqual([item.name for item in bundle.leaves],
                         ["py", "js", "go", "rust"])
        self.assertEqual(bundle.merge["normalize"], "zscore")
        self.assertEqual(len(bundle.tasks), 18)
        self.assertIn("docs.python.org", bundle.trust)
        legal = domainpacks.load_pack("legal", REAL_ROOT)
        self.assertEqual(legal.leaves[0].tokenizer, "trigram")
        flk = domainpacks.load_source("flk-corpus", REAL_ROOT)
        self.assertEqual(flk.kind, "corpus")
        self.assertEqual(flk.rights["import_only_hosts"], ["flk.npc.gov.cn"])
        # 人工导入占位种子：目录不存在是合法的
        placeholder = [seed for seed in flk.seeds
                       if seed.requires_authorization]
        self.assertEqual(len(placeholder), 1)
        self.assertEqual(placeholder[0].type, "dir")
        # 同一份 court-spp 卷被 cn-interp 与 cn-case 共用（只建一份）
        shared = {str(use.resolved.volume_path())
                  for leaf in legal.leaves[1:]
                  for use in leaf.uses}
        self.assertEqual(shared, {str(
            domainpacks.load_source("court-spp", REAL_ROOT).volume_path())})

    def test_unknown_field_rejected(self):
        pack_dir = _make_leaf(self.root, "aa", seeds="")
        text = (pack_dir / "domain.toml").read_text(encoding="utf-8")
        (pack_dir / "domain.toml").write_text(
            text.replace('description = "测试叶"',
                         'description = "测试叶"\nprofile = "long_horizon_bugfix"'),
            encoding="utf-8")
        with self.assertRaises(domainpacks.DomainPackError) as ctx:
            domainpacks.load_pack("aa")
        self.assertEqual(ctx.exception.code, "unknown_field")

    def test_bad_seed_type_rejected(self):
        _make_leaf(self.root, "aa", seeds=(
            '[[seeds]]\ntype = "ftp"\nvalue = "ftp://example.test/x"\n'))
        with self.assertRaises(domainpacks.DomainPackError) as ctx:
            domainpacks.load_pack("aa")
        self.assertEqual(ctx.exception.code, "bad_seed_type")

    def test_source_language_drives_tokenizer(self):
        # 批 57：分词器不再是行业配置，由源语言决定（zh→trigram，en→unicode61）。
        _make_leaf(self.root, "aa", tokenizer="trigram",
                   score_kind="bm25-trigram")
        leaf = domainpacks.load_pack("aa")
        source = leaf.uses[0].resolved
        self.assertEqual(source.language, "zh")
        self.assertEqual(source.tokenizer, "trigram")
        self.assertEqual(source.score_kind, "bm25-trigram")
        _make_leaf(self.root, "bb")
        source_file = (self.tmp / "sources" / "bb" / "source.toml")
        source_file.write_text(source_file.read_text(encoding="utf-8").replace(
            'language = "en"', 'language = "fr"'), encoding="utf-8")
        with self.assertRaises(domainpacks.DomainPackError) as ctx:
            domainpacks.load_pack("bb")
        self.assertEqual(ctx.exception.code, "bad_language")

    def test_bundle_missing_member_rejected(self):
        _make_leaf(self.root, "aa", parent="bb")
        _make_bundle(self.root, "bb", ["bb/aa", "bb/nope"])
        with self.assertRaises(domainpacks.DomainPackError) as ctx:
            domainpacks.load_pack("bb")
        self.assertEqual(ctx.exception.code, "missing_member")

    def test_nested_bundle_rejected(self):
        _make_leaf(self.root, "aa", parent="cc")
        _make_bundle(self.root, "cc", ["cc/aa"], parent="bb")
        _make_bundle(self.root, "bb", ["bb/cc"])
        with self.assertRaises(domainpacks.DomainPackError) as ctx:
            domainpacks.load_pack("bb")
        self.assertEqual(ctx.exception.code, "nested_bundle")

    def test_mixed_score_kind_rejected(self):
        _make_leaf(self.root, "aa", parent="cc", score_kind="bm25")
        _make_leaf(self.root, "bb", parent="cc", tokenizer="trigram",
                   score_kind="bm25-trigram")
        _make_bundle(self.root, "cc", ["cc/aa", "cc/bb"])
        with self.assertRaises(domainpacks.DomainPackError) as ctx:
            domainpacks.load_pack("cc")
        self.assertEqual(ctx.exception.code, "score_kind_mismatch")
        # 显式放开才允许
        _make_bundle(self.root, "cc", ["cc/aa", "cc/bb"],
                     merge="allow_mixed_scores = true")
        bundle = domainpacks.load_pack("cc")
        self.assertTrue(bundle.merge["allow_mixed_scores"])

    def test_no_industry_names_in_code(self):
        source = Path(domainpacks.__file__).read_text(encoding="utf-8")
        for banned in ("coding", "legal"):
            self.assertIsNone(re.search(rf"\b{banned}\b", source.lower()))


def _build_two_volumes(root: Path, volumes: Path):
    """aa 卷与 bb 卷：内含同 URL／同正文、以及同正文不同 URL 的两组重复。"""
    _make_leaf(root, "aa", parent="bundle")
    _make_leaf(root, "bb", parent="bundle")
    _make_bundle(root, "bundle", ["bundle/aa", "bundle/bb"])
    docs_a = _docs("a", [1, 2, 3, 4, 5, 6])
    docs_a.append(("https://shared.test/doc", "shared",
                   "alpha alpha alpha alpha alpha", "en"))
    docs_a.append(("https://a2.test/copy-alias", "copied",
                   "alpha alpha alpha alpha", "en"))
    docs_b = _docs("b", [2, 2, 3, 3, 4, 4])
    docs_b.append(("https://shared.test/doc/", "shared",
                   "alpha alpha alpha alpha alpha", "en"))
    docs_b.append(("https://b.test/copy", "copied",
                   "alpha alpha alpha alpha", "en"))
    _make_volume(volumes / "webindex-src-aa.sqlite", docs_a, pack="aa")
    _make_volume(volumes / "webindex-src-bb.sqlite", docs_b, pack="bb")
    return docs_a, docs_b


class MergeTests(_Env):
    def _two_volumes(self):
        return _build_two_volumes(self.root, self.volumes)

    def test_zscore_unit(self):
        rows = [{"score_raw": float(value)} for value in (1, 2, 3, 4, 5)]
        self.assertTrue(domainpacks._zscore(rows, 5, 1e-6))
        self.assertAlmostEqual(rows[0]["z"], -2 ** 0.5, places=9)
        self.assertAlmostEqual(rows[2]["z"], 0.0, places=9)
        self.assertAlmostEqual(rows[4]["z"], 2 ** 0.5, places=9)
        few = [{"score_raw": 1.0}, {"score_raw": 2.0}]
        self.assertFalse(domainpacks._zscore(few, 5, 1e-6))
        self.assertEqual([row["z"] for row in few], [0.0, 0.0])
        flat = [{"score_raw": 1.0} for _ in range(6)]
        self.assertFalse(domainpacks._zscore(flat, 5, 1e-6))

    def test_merge_dedup_and_order(self):
        self._two_volumes()
        out = domainpacks.search_packs("alpha", ["bundle"], k=20)
        self.assertEqual(out["status"], "ok")
        self.assertFalse(out["partial"])
        self.assertFalse(out["mixed_scores"])
        urls = [item["url"] for item in out["results"]]
        keys = [domainpacks.normalize_url_key(url) for url in urls]
        self.assertEqual(len(keys), len(set(keys)), "URL 归一后仍有重复")
        shared = [item for item in out["results"]
                  if "shared.test" in item["url"]]
        self.assertEqual(len(shared), 1, "同 URL／同正文没有折叠成一条")
        self.assertEqual(sorted(shared[0]["hits"]), ["aa", "bb"])
        self.assertTrue(shared[0]["duplicates"], "被折叠的 URL 没有记录")
        # 同正文不同 URL（sha16 相同）也要折叠
        copied = [item for item in out["results"]
                  if item["sha16"] == sha16("copied\n" + "alpha alpha alpha alpha")]
        self.assertEqual(len(copied), 1)
        scores = [item["score"] for item in out["results"]]
        self.assertEqual(scores, sorted(scores, reverse=True))
        for item in out["results"]:
            self.assertEqual(item["engine"], "local")
            self.assertIn(item["leaf"], ("aa", "bb"))
            self.assertIsInstance(item["score_raw"], float)
        # z 归一：a2.test 的副本与 b.test 的同正文条目必须并成一条
        aliases = [item for item in out["results"]
                   if "a2.test/copy-alias" in item["url"]
                   or "b.test/copy" in item["url"]]
        self.assertEqual(len(aliases), 1)
        self.assertEqual(sorted(aliases[0]["hits"]), ["aa", "bb"])

    def test_low_stats_marked_not_error(self):
        _make_leaf(self.root, "aa", parent="bundle")
        _make_leaf(self.root, "bb", parent="bundle")
        _make_bundle(self.root, "bundle", ["bundle/aa", "bundle/bb"])
        _make_volume(self.volumes / "webindex-src-aa.sqlite",
                     _docs("a", [1, 2, 3, 4, 5, 6]), pack="aa")
        # bb 只有 2 条 → n<5，统计不足
        _make_volume(self.volumes / "webindex-src-bb.sqlite",
                     _docs("b", [3, 4]), pack="bb")
        out = domainpacks.search_packs("alpha", ["bundle"], k=20)
        self.assertTrue(out["partial"])
        self.assertIn("bundle/bb", out["no_stats"])
        self.assertTrue(out["normalize_degraded"])
        flagged = [item for item in out["results"] if item["leaf"] == "bb"]
        self.assertTrue(flagged)
        for item in flagged:
            self.assertEqual(item["score"], 0.0)
            self.assertIn("no_stats", item["flags"])

    def test_missing_volume_partial(self):
        _make_leaf(self.root, "aa", parent="bundle")
        _make_leaf(self.root, "bb", parent="bundle")
        _make_bundle(self.root, "bundle", ["bundle/aa", "bundle/bb"])
        _make_volume(self.volumes / "webindex-src-aa.sqlite",
                     _docs("a", [1, 2, 3, 4, 5, 6]), pack="aa")
        out = domainpacks.search_packs("alpha", ["bundle"], k=10)
        self.assertTrue(out["partial"])
        self.assertEqual(out["missing_leaves"], ["bundle/bb"])
        self.assertEqual(out["degraded_leaves"], [{
            "leaf": "bundle/bb", "source": "bb",
            "reason": "volume_missing"}])
        self.assertTrue(out["results"])

    def test_all_volumes_missing_fails_closed(self):
        _make_leaf(self.root, "aa", parent="bundle")
        _make_leaf(self.root, "bb", parent="bundle")
        _make_bundle(self.root, "bundle", ["bundle/aa", "bundle/bb"])
        with self.assertRaises(domainpacks.DomainPackError) as ctx:
            domainpacks.search_packs("alpha", ["bundle"])
        self.assertEqual(ctx.exception.code, "no_usable_volume")

    def test_lang_filter_is_in_sql(self):
        _make_leaf(self.root, "aa")
        _make_volume(self.volumes / "webindex-src-aa.sqlite", [
            ("https://a.test/en", "english", "alpha onlyenglish", "en"),
            ("https://a.test/zh", "中文", "alpha 只有中文", "zh"),
        ], pack="aa")
        hits = webindex.local_search("alpha", path=self.volumes /
                                     "webindex-src-aa.sqlite", lang="zh")
        self.assertEqual([item["url"] for item in hits],
                         ["https://a.test/zh"])
        self.assertTrue(hits[0]["lang"] == "zh")
        none = webindex.local_search("onlyenglish", path=self.volumes /
                                     "webindex-src-aa.sqlite", lang="zh")
        self.assertEqual(none, [])
        via_pack = webindex.local_search(
            "alpha", path=self.volumes / "webindex-src-aa.sqlite",
            pack="aa", lang="en")
        self.assertEqual([item["url"] for item in via_pack],
                         ["https://a.test/en"])


class WiringTests(_Env):
    def test_device_and_backend_wiring(self):
        _build_two_volumes(self.root, self.volumes)
        out = search_backends.search("alpha", k=5, packs=["bundle"])
        self.assertEqual(out["backend"], "local")
        self.assertEqual(out["engine"], "local")
        self.assertEqual(out["results"][0]["engine"], "local")
        out2 = websearch(Path("."), "alpha", k=5, packs=["bundle"], lang="en")
        self.assertEqual(out2["count"], 5)
        with self.assertRaises(search_backends.SearchBackendError):
            search_backends.search("alpha", packs=["bundle"], backend="tavily")
        self.assertIn("packs", PLATES["websearch"]["sig"])
        self.assertIn("pack", PLATES["webindex"]["sig"])


class CrawlGuardTests(_Env):
    def _sitemap_pack(self):
        seeds = ('[[seeds]]\ntype = "sitemap"\n'
                 'value = "https://index.test/sitemap.xml"\n'
                 "include = '^https://'\n")
        rights = ('[rights]\nimport_only_hosts = ["blocked.test"]\n')
        _make_leaf(self.root, "aa", seeds=seeds, rights=rights)

    def test_import_only_host_blocked_and_logged(self):
        self._sitemap_pack()
        sitemap = (
            '<?xml version="1.0"?><urlset>'
            "<url><loc>https://blocked.test/a</loc></url>"
            "<url><loc>https://open.test/b</loc></url>"
            "</urlset>").encode("utf-8")

        def fake_fetch(url, timeout=webindex.FETCH_TIMEOUT):
            if url.endswith("/sitemap.xml"):
                return {"status": 200, "headers": {}, "body": sitemap,
                        "final_url": url, "error": ""}
            if url.endswith("/robots.txt"):
                return {"status": 404, "headers": {}, "body": b"",
                        "final_url": url, "error": ""}
            return {"status": 200,
                    "headers": {"content-type": "text/html; charset=utf-8"},
                    "body": b"<html><title>open</title><p>alpha open</p></html>",
                    "final_url": url, "error": ""}

        with mock.patch.object(webindex, "_fetch", fake_fetch), \
                mock.patch.object(webindex, "_sleep", lambda seconds: None):
            added = webindex.add(pack="aa")
            self.assertEqual(added["added"], 1)
            result = webindex.crawl(pack="aa", max_pages=10)
        self.assertEqual(result["indexed"], 1)
        conn, _ = webindex._connect(self.volumes / "webindex-src-aa.sqlite")
        try:
            urls = [row[0] for row in conn.execute("SELECT url FROM docs")]
            log = conn.execute(
                "SELECT url, outcome FROM crawl_log "
                "WHERE outcome='rights-import-only'").fetchall()
        finally:
            conn.close()
        self.assertEqual(urls, ["https://open.test/b"])
        self.assertEqual([row[0] for row in log], ["https://blocked.test/a"])

    def test_one_sitemap_failure_does_not_abort(self):
        seeds = ('[[seeds]]\ntype = "sitemap"\n'
                 'value = "https://dead.test/sitemap.xml"\n'
                 '[[seeds]]\ntype = "sitemap"\n'
                 'value = "https://alive.test/sitemap.xml"\n')
        _make_leaf(self.root, "aa", seeds=seeds)
        good = ("<?xml version='1.0'?><urlset>"
                "<url><loc>https://alive.test/p</loc></url></urlset>").encode()

        def fake_fetch(url, timeout=webindex.FETCH_TIMEOUT):
            if "dead.test" in url:
                return {"status": 0, "headers": {}, "body": b"",
                        "final_url": url, "error": "dns"}
            if url.endswith("/sitemap.xml"):
                return {"status": 200, "headers": {}, "body": good,
                        "final_url": url, "error": ""}
            if url.endswith("/robots.txt"):
                return {"status": 404, "headers": {}, "body": b"",
                        "final_url": url, "error": ""}
            return {"status": 200,
                    "headers": {"content-type": "text/html"},
                    "body": b"<html><p>alpha</p></html>",
                    "final_url": url, "error": ""}

        webindex.add(pack="aa")
        with mock.patch.object(webindex, "_fetch", fake_fetch), \
                mock.patch.object(webindex, "_sleep", lambda seconds: None):
            result = webindex.crawl(pack="aa", max_pages=10)
        self.assertFalse(result["ok"])
        self.assertEqual(len(result["failures"]), 1)
        self.assertEqual(result["indexed"], 1)

    def test_requires_authorization_seed_skipped(self):
        seeds = ('[[seeds]]\ntype = "dir"\nvalue = "./corpus/manual"\n'
                 'include = "(md)$"\nrequires_authorization = true\n')
        _make_leaf(self.root, "aa", seeds=seeds)
        added = webindex.add(pack="aa")
        self.assertEqual(added["added"], 1)

        def fake_fetch(url, timeout=webindex.FETCH_TIMEOUT):
            raise AssertionError(f"人工导入种子不该出网：{url}")

        with mock.patch.object(webindex, "_fetch", fake_fetch):
            result = webindex.crawl(pack="aa", max_pages=5)
        self.assertEqual(result["indexed"], 0)
        conn, _ = webindex._connect(self.volumes / "webindex-src-aa.sqlite")
        try:
            log = conn.execute(
                "SELECT outcome FROM crawl_log").fetchall()
        finally:
            conn.close()
        self.assertEqual([row[0] for row in log], ["import-only"])


class SitemapTests(_Env):
    def test_gzip_sitemap_and_gzip_child(self):
        index_xml = (b'<?xml version="1.0"?><sitemapindex>'
                     b"<sitemap><loc>https://docs.test/map.xml.gz</loc></sitemap>"
                     b"</sitemapindex>")
        child = ("<?xml version='1.0'?><urlset>"
                 "<url><loc>https://docs.test/a</loc></url>"
                 "<url><loc>https://docs.test/b</loc></url>"
                 "</urlset>").encode("utf-8")

        def fake_fetch(url, timeout=webindex.FETCH_TIMEOUT):
            body = index_xml if url.endswith("sitemap.xml") else gzip.compress(child)
            return {"status": 200, "headers": {}, "body": body,
                    "final_url": url, "error": ""}

        with mock.patch.object(webindex, "_fetch", fake_fetch):
            urls = webindex._sitemap_urls("https://docs.test/sitemap.xml")
        self.assertEqual(urls, ["https://docs.test/a", "https://docs.test/b"])

        # 直接给 .xml.gz 也要能解
        def gz_only(url, timeout=webindex.FETCH_TIMEOUT):
            return {"status": 200, "headers": {}, "body": gzip.compress(child),
                    "final_url": url, "error": ""}
        with mock.patch.object(webindex, "_fetch", gz_only):
            urls = webindex._sitemap_urls("https://docs.test/map.xml.gz")
        self.assertEqual(urls, ["https://docs.test/a", "https://docs.test/b"])


if __name__ == "__main__":
    unittest.main()

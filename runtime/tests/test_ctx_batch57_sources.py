"""批 57：把「源（source）」从「行业包（domain）」里拆出来。

全部离线：源/行业/哨符包在临时目录现造；卷用临时 SQLite 现造。
覆盖（11 例）：
  一  source.toml 字段与 fetch／health 校验（非法值拒载）；
  二  domain 的 uses 展开到源卷，卷名 webindex-src-<source>；
  三  同一源被两个行业引用 → 只建一份卷、检索只打开一个卷；
  四  cn-interp 与 cn-case 共用 court-spp，filter 不同 → 结果集不同；
  五  源权重生效（同文档在两个行业得分不同）；
  六  旧 seeds 写法 → legacy_seeds＋迁移提示；
  七  未知源 → unknown_source；
  八  循环引用 → source_cycle；
  九  bundle → domains → sources 三层解析＋结果带 source/weight；
  十  真实 legal 数据：两行业共源、filter 不同；
  十一 真实 coding 数据：源字段迁移完整。
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


from sihruntime import domainpacks, search_backends, webindex  # noqa: E402
from sihruntime.devices import websearch  # noqa: E402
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
command = 'test -f answer.md'
"""


def _source_toml(name: str, *, language="en", kind="web", seeds="",
                 crawl="", fetch="", health="", rank="", rights="") -> str:
    seeds = seeds or ('[[seeds]]\ntype = "url"\n'
                      f'value = "https://example.test/{name}/seed"\n')
    crawl = crawl or ("[crawl]\nmax_pages = 100\nmax_depth = 2\n"
                      "per_domain_delay_s = 1.0\nobey_robots = true\n")
    return f"""
schema_version = 2
kind = "{kind}"
name = "{name}"
description = "批 57 测试源"
language = "{language}"
license = "test-license"

{seeds}
{crawl}
{fetch}
{health}
{rank}
{rights}
"""


def _domain_toml(name: str, uses: list[str], *, language="en") -> str:
    body = "\n".join(f"  {use}," for use in uses)
    return f"""
schema_version = 2
kind = "leaf"
name = "{name}"
description = "批 57 测试行业"
language = "{language}"

uses = [
{body}
]

tools = ["websearch"]
tasks = ["self-task"]

[gates.command]
"""


def _bundle_toml(name: str, includes: list[str]) -> str:
    body = "\n".join(f'  "{inc}",' for inc in includes)
    return f"""
schema_version = 2
kind = "bundle"
name = "{name}"
description = "批 57 测试哨符包"

includes = [
{body}
]

[index]
mode = "per-leaf"

[merge]
dedup_by = "url|sha16"
order = "score-desc"
normalize = "zscore"
per_leaf_k = 50
min_results_for_stats = 5
sigma_floor = 1e-6
allow_mixed_scores = false
"""


class _Env(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sih-src57-"))
        self.root = self.tmp / "root"
        self.domains = self.root / "domains"
        self.sources = self.root / "sources"
        self.volumes = self.tmp / "volumes"
        for path in (self.domains, self.sources, self.volumes):
            path.mkdir(parents=True)
        self._saved = {key: os.environ.get(key) for key in
                       ("SIH_DOMAIN_ROOT", "SIH_SOURCE_ROOT",
                        "SIH_WEBINDEX_DIR", "SIH_WEBINDEX_PATH")}
        os.environ["SIH_DOMAIN_ROOT"] = str(self.root)
        os.environ["SIH_WEBINDEX_DIR"] = str(self.volumes)
        os.environ.pop("SIH_SOURCE_ROOT", None)
        os.environ.pop("SIH_WEBINDEX_PATH", None)

    def tearDown(self):
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    # ---- 现造数据件 ---------------------------------------------------
    def source(self, name: str, **kwargs) -> Path:
        folder = self.sources / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "source.toml").write_text(_source_toml(name, **kwargs),
                                            encoding="utf-8")
        return folder

    def domain(self, group: str, name: str, uses: list[str], **kwargs) -> Path:
        folder = self.domains / group / name
        (folder / "tasks").mkdir(parents=True, exist_ok=True)
        (folder / "domain.toml").write_text(
            _domain_toml(name, uses, **kwargs), encoding="utf-8")
        (folder / "tasks" / "self-task.toml").write_text(
            TASK_TOML.format(id="self-task"), encoding="utf-8")
        return folder

    def bundle(self, group: str, name: str, includes: list[str]) -> Path:
        folder = self.domains / group / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "bundle.toml").write_text(
            _bundle_toml(name, includes), encoding="utf-8")
        return folder

    def volume(self, source: str, docs, *, lang="en") -> Path:
        external = self.volumes / f"webindex-src-{source}.sqlite"
        return _make_volume(external, docs, pack=source, lang=lang)


def _docs(prefix: str, counts, *, lang="en"):
    out = []
    for index, count in enumerate(counts, start=1):
        out.append((f"https://{prefix}.test/doc{index}",
                    f"doc {index}",
                    ("alpha " * count).strip(), lang))
    return out


def _make_volume(path: Path, docs, *, pack="a", lang="en") -> Path:
    from datetime import datetime, timedelta, timezone
    tokenizer = "trigram" if lang == "zh" else "unicode61"
    score_kind = "bm25-trigram" if lang == "zh" else "bm25"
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


# ---------------------------------------------------------------------------
# 一  源字段与 fetch／health 校验
# ---------------------------------------------------------------------------
class SourceLoadTests(_Env):
    def test_source_fields_loaded(self):
        self.source("docs-a", language="zh", kind="corpus",
                    fetch="[fetch]\ntimeout_s = 30\nretries = 3\n"
                          "backoff_s = 2.5\nrespect_retry_after = true\n"
                          "user_agent = \"sih-test/2\"\n"
                          "proxy_env = \"HTTPS_PROXY\"\n",
                    health="[health]\nfailure_threshold = 5\n"
                           "cooldown_s = 120\n",
                    rank="[rank]\ntrust = [\"docs-a.test\"]\n")
        source = domainpacks.load_source("docs-a")
        self.assertEqual(source.kind, "corpus")
        self.assertEqual(source.language, "zh")
        self.assertEqual(source.license, "test-license")
        self.assertEqual(source.tokenizer, "trigram")
        self.assertEqual(source.score_kind, "bm25-trigram")
        self.assertEqual(source.fetch["timeout_s"], 30)
        self.assertEqual(source.fetch["retries"], 3)
        self.assertEqual(source.fetch["backoff_s"], 2.5)
        self.assertEqual(source.fetch["user_agent"], "sih-test/2")
        self.assertEqual(source.health, {"failure_threshold": 5,
                                         "cooldown_s": 120})
        self.assertEqual(source.rank["trust"], ["docs-a.test"])

    def test_fetch_and_health_fail_closed(self):
        self.source("bad-fetch", fetch="[fetch]\nretries = -1\n")
        with self.assertRaises(domainpacks.DomainPackError) as ctx:
            domainpacks.load_source("bad-fetch")
        self.assertEqual(ctx.exception.code, "bad_range")
        self.source("bad-fetch2", fetch="[fetch]\nunknown = 1\n")
        with self.assertRaises(domainpacks.DomainPackError) as ctx:
            domainpacks.load_source("bad-fetch2")
        self.assertEqual(ctx.exception.code, "unknown_field")
        self.source("bad-health", health="[health]\nfailure_threshold = 0\n")
        with self.assertRaises(domainpacks.DomainPackError) as ctx:
            domainpacks.load_source("bad-health")
        self.assertEqual(ctx.exception.code, "bad_range")
        self.source("bad-proxy", fetch="[fetch]\nproxy_env = \"https_proxy\"\n")
        with self.assertRaises(domainpacks.DomainPackError) as ctx:
            domainpacks.load_source("bad-proxy")
        self.assertEqual(ctx.exception.code, "bad_fetch")


# ---------------------------------------------------------------------------
# 二～三  uses 展开、卷名、共源只建一份
# ---------------------------------------------------------------------------
class UseExpansionTests(_Env):
    def test_uses_expand_to_source_volumes(self):
        self.source("one")
        self.source("two")
        self.domain("g", "aa", [
            '{ source = "one", weight = 0.9, half_life_days = 180 }',
            '{ source = "two", weight = 0.4, half_life_days = 30 }',
        ])
        leaf = domainpacks.load_pack("g/aa")
        self.assertEqual([use.source for use in leaf.uses], ["one", "two"])
        self.assertEqual([use.weight for use in leaf.uses], [0.9, 0.4])
        self.assertEqual([use.half_life_days for use in leaf.uses],
                         [180.0, 30.0])
        self.assertEqual([source.name for source in leaf.sources],
                         ["one", "two"])
        volumes = sorted(str(use.resolved.volume_path()) for use in leaf.uses)
        self.assertEqual(volumes, sorted([
            str(self.volumes / "webindex-src-one.sqlite"),
            str(self.volumes / "webindex-src-two.sqlite")]))

    def test_shared_source_only_one_volume(self):
        self.source("shared")
        self.domain("g", "aa", [
            '{ source = "shared", weight = 0.8, half_life_days = 180 }'])
        self.domain("g", "bb", [
            '{ source = "shared", weight = 0.8, half_life_days = 180 }'])
        self.bundle("g", "both", ["g/aa", "g/bb"])
        self.volume("shared", _docs("shared", [1, 2, 3, 4, 5, 6]))
        opened: list[str] = []
        real = webindex.local_search

        def spy(*args, **kwargs):
            opened.append(str(kwargs.get("path")))
            return real(*args, **kwargs)

        with mock.patch.object(webindex, "local_search", spy):
            out = domainpacks.search_packs("alpha", ["g/both"], k=5)
        self.assertEqual(len(set(opened)), 1, opened)
        self.assertEqual(set(opened), {
            str(self.volumes / "webindex-src-shared.sqlite")})
        self.assertTrue(out["results"])
        self.assertEqual([item["source"] for item in out["results"]],
                         ["shared"] * len(out["results"]))
        files = sorted(path.name for path in self.volumes.glob("*.sqlite"))
        self.assertEqual(files, ["webindex-src-shared.sqlite"])


# ---------------------------------------------------------------------------
# 四  filter 区分同一源里的两个栏目
# ---------------------------------------------------------------------------
class FilterTests(_Env):
    def _setup(self):
        self.source("court-spp")
        self.domain("g", "interp", [
            '{ source = "court-spp", weight = 1.0, half_life_days = 365, '
            'filter = \'^https://interp\\.test/\' }'])
        self.domain("g", "case", [
            '{ source = "court-spp", weight = 1.0, half_life_days = 730, '
            'filter = \'^https://case\\.test/\' }'])
        self.bundle("g", "legal", ["g/interp", "g/case"])
        docs = []
        for index, count in enumerate([1, 2, 3, 4, 5, 6], start=1):
            docs.append((f"https://interp.test/i{index}", f"解释 {index}",
                         ("alpha " * count).strip(), "en"))
            docs.append((f"https://case.test/c{index}", f"案例 {index}",
                         ("alpha " * count).strip(), "en"))
        self.volume("court-spp", docs)

    def test_filters_split_results(self):
        self._setup()
        interp = domainpacks.search_packs("alpha", ["g/interp"], k=20)
        case = domainpacks.search_packs("alpha", ["g/case"], k=20)
        interp_urls = {item["url"] for item in interp["results"]}
        case_urls = {item["url"] for item in case["results"]}
        self.assertTrue(interp_urls)
        self.assertTrue(case_urls)
        self.assertTrue(all(url.startswith("https://interp.test/")
                            for url in interp_urls))
        self.assertTrue(all(url.startswith("https://case.test/")
                            for url in case_urls))
        self.assertFalse(interp_urls & case_urls)
        # 同一个源卷，两个行业看到的是不同的子集
        self.assertEqual(interp["sources"], ["court-spp"])
        self.assertEqual(case["sources"], ["court-spp"])


# ---------------------------------------------------------------------------
# 五  权重进得分
# ---------------------------------------------------------------------------
class WeightTests(_Env):
    def test_weight_changes_score(self):
        self.source("shared")
        self.domain("g", "low", [
            '{ source = "shared", weight = 0.5, half_life_days = 180 }'])
        self.domain("g", "high", [
            '{ source = "shared", weight = 1.0, half_life_days = 180 }'])
        self.volume("shared", _docs("shared", [1, 2, 3, 4, 5, 6]))
        low = domainpacks.search_packs("alpha", ["g/low"], k=20)
        high = domainpacks.search_packs("alpha", ["g/high"], k=20)
        best_low = max(low["results"], key=lambda row: row["score"])
        best_high = max(high["results"], key=lambda row: row["score"])
        self.assertEqual(best_low["url"], best_high["url"])
        self.assertEqual(best_low["weight"], 0.5)
        self.assertEqual(best_high["weight"], 1.0)
        self.assertAlmostEqual(best_high["score"], best_low["score"] * 2,
                               places=4)
        self.assertNotEqual(best_low["score"], best_high["score"])


# ---------------------------------------------------------------------------
# 六～八  旧写法、未知源、循环引用
# ---------------------------------------------------------------------------
class RejectTests(_Env):
    def test_legacy_seeds_rejected_with_hint(self):
        folder = self.domains / "g" / "aa"
        folder.mkdir(parents=True)
        (folder / "domain.toml").write_text(
            _domain_toml("aa", [
                '{ source = "one", weight = 1.0, half_life_days = 30 }'])
            + '\n[[seeds]]\ntype = "url"\nvalue = "https://a.test/x"\n',
            encoding="utf-8")
        self.assertIn("[[seeds]]",
                      (folder / "domain.toml").read_text(encoding="utf-8"))
        with self.assertRaises(domainpacks.DomainPackError) as ctx:
            domainpacks.load_pack("g/aa")
        self.assertEqual(ctx.exception.code, "legacy_seeds")
        message = str(ctx.exception)
        self.assertIn("sources/<source>/source.toml", message)
        self.assertIn("uses", message)

    def test_unknown_source_rejected(self):
        self.domain("g", "aa", [
            '{ source = "nope", weight = 1.0, half_life_days = 30 }'])
        with self.assertRaises(domainpacks.DomainPackError) as ctx:
            domainpacks.load_pack("g/aa")
        self.assertEqual(ctx.exception.code, "unknown_source")
        self.assertIn("source.toml", str(ctx.exception))

    def test_cycle_rejected(self):
        self.bundle("g", "loop", ["g/loop"])
        with self.assertRaises(domainpacks.DomainPackError) as ctx:
            domainpacks.load_pack("g/loop")
        self.assertEqual(ctx.exception.code, "source_cycle")


# ---------------------------------------------------------------------------
# 九  bundle → domains → sources 三层＋回执字段
# ---------------------------------------------------------------------------
class BundleSearchTests(_Env):
    def test_bundle_expands_and_marks_source_weight(self):
        self.source("one")
        self.source("two")
        self.domain("g", "aa", [
            '{ source = "one", weight = 0.9, half_life_days = 180 }'])
        self.domain("g", "bb", [
            '{ source = "two", weight = 0.7, half_life_days = 30 }'])
        self.bundle("g", "both", ["g/aa", "g/bb"])
        self.volume("one", _docs("one", [1, 2, 3, 4, 5, 6]))
        self.volume("two", _docs("two", [2, 3, 4, 5, 6, 7]))
        out = websearch(Path("."), "alpha", k=8, packs=["g/both"])
        self.assertEqual(out["status"], "ok")
        self.assertEqual(sorted(out["packs"]), ["g/aa", "g/bb"])
        self.assertEqual(sorted(out["sources"]), ["one", "two"])
        for row in out["results"]:
            self.assertIn(row["source"], ("one", "two"))
            self.assertIn(row["weight"], (0.9, 0.7))
            self.assertIn(row["leaf"], ("aa", "bb"))
        # search_backends 的直接入口也走同一条展开路径
        direct = search_backends.search("alpha", k=5, packs=["g/both"])
        self.assertEqual(direct["backend"], "local")
        self.assertTrue(direct["results"])


# ---------------------------------------------------------------------------
# 十～十一  真实数据迁移检查
# ---------------------------------------------------------------------------
class RealDataTests(unittest.TestCase):
    def test_real_legal_shared_source_and_filters(self):
        if not REAL_ROOT.is_dir():
            self.skipTest("外部真实数据件不在场（SIH_REAL_ROOT 未指）——环境缺席如实跳过")
        bundle = domainpacks.load_pack("legal", REAL_ROOT)
        by_name = {leaf.name: leaf for leaf in bundle.leaves}
        interp = by_name["cn-interp"].uses[0]
        case = by_name["cn-case"].uses[0]
        self.assertEqual(interp.source, "court-spp")
        self.assertEqual(case.source, "court-spp")
        self.assertEqual(str(interp.resolved.volume_path()),
                         str(case.resolved.volume_path()))
        self.assertTrue(str(interp.resolved.volume_path()).endswith(
            "webindex-src-court-spp.sqlite"))
        self.assertNotEqual(interp.filter, case.filter)
        self.assertTrue(interp.matches(
            "https://www.court.gov.cn/fabu/xiangqing/436481.html"))
        self.assertFalse(interp.matches(
            "https://www.court.gov.cn/shenpan/xiangqing/490521.html"))
        self.assertTrue(case.matches(
            "https://www.court.gov.cn/shenpan/xiangqing/490521.html"))
        self.assertFalse(case.matches(
            "https://www.court.gov.cn/fabu/xiangqing/436481.html"))

    def test_real_coding_sources_complete(self):
        if not REAL_ROOT.is_dir():
            self.skipTest("外部真实数据件不在场（SIH_REAL_ROOT 未指）——环境缺席如实跳过")
        leaf = domainpacks.load_pack("coding/py", REAL_ROOT)
        self.assertEqual([use.source for use in leaf.uses],
                         ["local-repo", "python-docs", "pytest-docs",
                          "packaging-spec"])
        for use in leaf.uses:
            source = use.resolved
            self.assertTrue(source.name)
            self.assertTrue(source.license)
            self.assertIsInstance(source.fetch, dict)
            self.assertIsInstance(source.health, dict)
            self.assertTrue(source.seeds)
        local = domainpacks.load_source("local-repo", REAL_ROOT)
        self.assertEqual(local.kind, "corpus")
        self.assertEqual(len(local.seeds), 2)


if __name__ == "__main__":
    unittest.main()

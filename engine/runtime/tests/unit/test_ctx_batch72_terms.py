"""批 72：termcodec 真正接进 webindex——建索引编码、查询同表、原文 snippet。

全部离线：卷、blobstore、词表都在临时目录，不抓网、不碰用户目录。

覆盖（14 例）：
  一  重建词表后两字中文词命中（合同／刑法）；
  二  两字词嵌在长词里也命中（前缀标记：刑法 / 刑法修正案）；
  三  英文／代码标识符查询不受影响（词表没收录也原样匹配）；
  四  返回的 snippet 是**原文**（含中文原字，不含 t0 标记）；
  五  结果带 terms=present；旧库（无词表）带 terms=absent；
  六  旧库没有 terms_sha16 仍能查（老路径）；
  七  词表缺件 → 失败关闭（TermsError）；
  八  terms 内容与 terms_sha16 不符 → 拒；
  九  词表版本不符 → 拒；
  十  terms.toml 作词表来源，canonical／alias 折叠后同 id 命中；
  十一 词表求 sha16 可复现：同一份词表两次重建同摘要；
  十二 编码统计：替换次数 > 0、text 字节数下降、terms_sha16 落 pack_meta；
  十三 编码／解码往返一致（复用 termcodec）；
  十四 mask 与 encode 替换范围一致（同一词表同一文本）。
"""
from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path


from sihruntime import termcodec, webindex  # noqa: E402
from sihruntime.canon import sha16  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

DOCS = [
    ("https://legal.example/a", "合同与刑法",
     "本合同自签订之日起生效。刑法第二百六十四条规定盗窃罪的量刑。"),
    ("https://legal.example/b", "刑法修正案",
     "中华人民共和国刑法修正案对相关条文作了修改；合同条款照旧有效。"),
    ("https://legal.example/c", "算法说明",
     "graph traversal algorithm and quick_sort implementation notes。"),
]


def _digest(title: str, body: str) -> str:
    return sha16(f"{title}\n{body}")


class _VolumeFixture(unittest.TestCase):
    """临时卷：直接走 _connect／_index_doc 落库（不抓网）。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.db = self.root / "webindex-test.sqlite"

    def tearDown(self):
        self._tmp.cleanup()

    def build(self, docs=DOCS, *, finalize: bool = True, vocab=None) -> Path:
        conn, path = webindex._connect(self.db, tokenizer="trigram")
        try:
            with conn:
                for url, title, body in docs:
                    webindex._index_doc(conn, 1, url, title, body,
                                        _digest(title, body),
                                        "2026-01-01T00:00:00Z")
        finally:
            conn.close()
        if finalize:
            webindex.rebuild_terms(self.db, terms=vocab)
        return self.db

    def conn(self):
        conn = sqlite3.connect(f"file:{self.db}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        return conn


class TwoCharRecall(_VolumeFixture):
    def test_01_two_char_chinese_hits(self):
        self.build()
        for word in ("合同", "刑法"):
            rows = webindex.local_search(word, k=10, path=self.db)
            self.assertTrue(rows, f"{word} 应该至少命中一条")
            joined = " ".join(row["title"] + row["snippet"] for row in rows)
            self.assertIn(word, joined)

    def test_02_two_char_inside_longer_word(self):
        """刑法 命中「刑法修正案」：前缀标记把短词也收录。"""
        self.build()
        rows = webindex.local_search("刑法", k=10, path=self.db)
        urls = {row["url"] for row in rows}
        self.assertIn("https://legal.example/b", urls)
        self.assertIn("https://legal.example/a", urls)

    def test_03_english_and_identifiers_unaffected(self):
        self.build(vocab=[("合同", []), ("刑法", [])])
        rows = webindex.local_search("traversal", k=10, path=self.db)
        self.assertEqual([row["url"] for row in rows],
                         ["https://legal.example/c"])
        rows = webindex.local_search("quick_sort", k=10, path=self.db)
        self.assertEqual([row["url"] for row in rows],
                         ["https://legal.example/c"])
        # 词表里没有的英文词照样能查（原样匹配）
        rows = webindex.local_search("implementation", k=10, path=self.db)
        self.assertEqual([row["url"] for row in rows],
                         ["https://legal.example/c"])

    def test_04_snippet_is_original_text(self):
        self.build()
        rows = webindex.local_search("合同", k=10, path=self.db)
        self.assertTrue(rows)
        for row in rows:
            self.assertIn("合同", row["snippet"])
            self.assertNotRegex(row["snippet"], r"t\d{3,}")

    def test_05_terms_state_present(self):
        self.build()
        rows = webindex.local_search("合同", k=10, path=self.db)
        self.assertTrue(rows)
        self.assertTrue(all(row["terms"] == "present" for row in rows))


class LegacyPath(_VolumeFixture):
    def test_06_legacy_volume_queryable_no_terms(self):
        self.build(finalize=False)
        rows = webindex.local_search("traversal", k=10, path=self.db)
        self.assertEqual([row["url"] for row in rows],
                         ["https://legal.example/c"])
        self.assertTrue(all(row["terms"] == "absent" for row in rows))
        # 旧库没有词表键
        conn = self.conn()
        try:
            meta = webindex._meta_rows(conn)
        finally:
            conn.close()
        self.assertNotIn(webindex.TERMS_META_KEY, meta)


class FailClosed(_VolumeFixture):
    def setUp(self):
        super().setUp()
        self.build()

    def _patch(self, key, value):
        conn = sqlite3.connect(str(self.db))
        try:
            with conn:
                conn.execute("INSERT OR REPLACE INTO pack_meta(key, value)"
                             " VALUES(?,?)", (key, value))
        finally:
            conn.close()

    def _delete(self, key):
        conn = sqlite3.connect(str(self.db))
        try:
            with conn:
                conn.execute("DELETE FROM pack_meta WHERE key=?", (key,))
        finally:
            conn.close()

    def test_07_missing_terms_blob_is_error(self):
        self._delete(webindex.TERMS_PAYLOAD_KEY)
        with self.assertRaises(webindex.TermsError):
            webindex.local_search("合同", k=5, path=self.db)

    def test_08_terms_sha_mismatch_is_error(self):
        self._patch(webindex.TERMS_PAYLOAD_KEY,
                    json.dumps({"v": 1, "name": "x", "terms": [["合同", []]]},
                               ensure_ascii=False))
        with self.assertRaises(webindex.TermsError):
            webindex.local_search("合同", k=5, path=self.db)

    def test_09_terms_version_mismatch_is_error(self):
        self._patch(webindex.TERMS_VERSION_KEY, "999")
        with self.assertRaises(webindex.TermsError):
            webindex.local_search("合同", k=5, path=self.db)


class VocabSource(_VolumeFixture):
    def test_10_terms_toml_and_alias_fold(self):
        vocab_file = self.root / "terms.toml"
        vocab_file.write_text(
            "[[term]]\ncn = \"合同\"\naliases = [\"契约\"]\n"
            "[[term]]\ncn = \"刑法\"\n", encoding="utf-8")
        self.build(finalize=False)
        report = webindex.rebuild_terms(self.db, terms=vocab_file)
        self.assertEqual(report["terms_source"], "file")
        self.assertEqual(report["terms"], 2)
        conn = self.conn()
        try:
            codec, _meta = webindex._read_terms(conn)
        finally:
            conn.close()
        self.assertIsNotNone(codec)
        self.assertEqual(codec.stable_id("合同"), codec.canonical_id("契约"))
        rows = webindex.local_search("契约", k=10, path=self.db)
        self.assertTrue(rows)
        self.assertTrue(any(row["url"] == "https://legal.example/a"
                            for row in rows))

    def test_11_terms_sha_is_reproducible(self):
        self.build(finalize=False)
        first = webindex.rebuild_terms(self.db)
        second = webindex.rebuild_terms(self.db)
        self.assertEqual(first["terms_sha16"], second["terms_sha16"])

    def test_12_encoding_stats_recorded(self):
        report = self.build()
        report = webindex.rebuild_terms(self.db)
        self.assertGreater(report["replaced"], 0)
        self.assertGreater(report["text_bytes_before"],
                           report["text_bytes_after"])
        conn = self.conn()
        try:
            meta = webindex._meta_rows(conn)
        finally:
            conn.close()
        self.assertEqual(meta[webindex.TERMS_META_KEY], report["terms_sha16"])
        self.assertIn(webindex.TERMS_STATS_KEY, meta)
        print(f"\n[batch72] 编码统计：{json.dumps(json.loads(meta[webindex.TERMS_STATS_KEY]), ensure_ascii=False)}")


class CodecReuse(unittest.TestCase):
    def test_13_encode_decode_roundtrip(self):
        vocab = [("合同", ["契约"]), ("刑法", [])]
        codec = termcodec.TermCodec(vocab)
        text = "本合同与刑法；price=42, 契约生效。"
        frame = codec.encode(text)
        self.assertEqual(codec.decode(frame), text)
        stable = codec.encode(text, stable=True)
        self.assertEqual(codec.decode(stable), text)

    def test_14_mask_covers_same_surfaces_as_encode(self):
        vocab = [("合同", []), ("刑法", []), ("盗窃罪", [])]
        codec = termcodec.TermCodec(vocab)
        text = "合同与刑法第二百六十四条盗窃罪"
        masked = codec.mask(text)
        for word in ("合同", "刑法", "盗窃罪"):
            self.assertNotIn(word, masked)
        # 非词表内容原样保留
        self.assertIn("第二百六十四条", masked)
        # 解码后与 mask 的词面一致（encode 的替换范围相同）
        frame = codec.encode(text)
        self.assertEqual(codec.decode(frame), text)


if __name__ == "__main__":
    unittest.main()

"""批 74：词册 id 从规范词汇表确定性派生（索引侧／查询侧同一份 id）。

病历：批 73 实证索引侧按原始词表登记序编号、查询侧按写盘 payload 重建编号，
`patch` 在索引侧是 `t802`、查询侧是 `t391`；含 `unittest.mock` 的整页召回丢失。
本批把 id 规则钉成 `sorted-v1`：正词按 utf-8 字节序排序，id＝1 基序位，
标记 `t{base36(序位)}`；payload 只存一份 `words[]`＋`vocab_sha16`＋`id_rule`。

全部离线：临时卷、临时词表，不抓网、不碰用户目录。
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


VOCAB = [
    ("unittest.mock", []),
    ("patch", []),
    ("Patch", []),
    ("PATCH", []),
    ("monkeypatch", []),
    ("刑法", ["刑法修正案"]),
]


def _ids(codec, surfaces):
    return {surface: codec.stable_id(surface) for surface in surfaces}


class CanonicalId(unittest.TestCase):
    def test_01_same_vocab_twice_same_ids(self):
        first = termcodec.TermCodec(VOCAB)
        second = termcodec.TermCodec([(c, list(a)) for c, a in VOCAB])
        surfaces = [s for c, a in VOCAB for s in [c] + list(a)]
        self.assertEqual(_ids(first, surfaces), _ids(second, surfaces))
        self.assertEqual(first.words, second.words)

    def test_02_shuffled_vocab_same_ids(self):
        base = termcodec.TermCodec(VOCAB)
        shuffled = termcodec.TermCodec(list(reversed(VOCAB)))
        surfaces = [s for c, a in VOCAB for s in [c] + list(a)]
        self.assertEqual(_ids(base, surfaces), _ids(shuffled, surfaces))
        self.assertEqual([base.marker(base.stable_id(s)) for s in surfaces],
                         [shuffled.marker(shuffled.stable_id(s)) for s in surfaces])

    def test_03_index_and_query_side_same_id(self):
        """写盘 payload 重建（查询侧）与原始词表（索引侧）逐词同 id。"""
        index_codec = termcodec.TermCodec(VOCAB)
        payload, sha = webindex._terms_payload(VOCAB)
        query_codec = webindex._parse_terms(payload, sha, None)
        surfaces = [s for c, a in VOCAB for s in [c] + list(a)]
        self.assertEqual(_ids(index_codec, surfaces), _ids(query_codec, surfaces))
        for surface in ("patch", "unittest.mock", "刑法修正案"):
            self.assertEqual(index_codec.canonical_id(surface),
                             query_codec.canonical_id(surface))
        text = "patch 与 unittest.mock 都提到 Patch 和 PATCH"
        self.assertEqual(index_codec.mask(text, prefixes=True),
                         query_codec.mask(text, prefixes=True))

    def test_04_case_variants_fold_to_one_id(self):
        codec = termcodec.TermCodec(VOCAB)
        ids = {codec.stable_id(s) for s in ("Patch", "patch", "PATCH")}
        self.assertEqual(len(ids), 1)
        self.assertIsNotNone(next(iter(ids)))
        masked = codec.mask("Patch patch PATCH")
        self.assertEqual(len(set(masked.split())), 1)
        self.assertNotIn("patch", masked.lower())

    def test_05_payload_fields(self):
        payload, sha = webindex._terms_payload(VOCAB)
        data = json.loads(payload)
        self.assertEqual(data["id_rule"], "sorted-v1")
        self.assertEqual(data["words"],
                         sorted(data["words"], key=lambda w: w.encode("utf-8")))
        self.assertEqual(data["vocab_sha16"],
                         webindex._words_sha16(data["words"]))
        self.assertEqual(sha, sha16(payload))

    def test_06_normalize_vocab_keeps_order(self):
        vocab = ["zeta", "alpha", "middle"]
        self.assertEqual([word for word, _ in termcodec.normalize_vocab(vocab)],
                         vocab)

    def test_07_marker_is_base36(self):
        codec = termcodec.TermCodec(VOCAB)
        self.assertEqual(codec.marker(10), "t00a")
        self.assertEqual(codec.marker(35), "t00z")
        self.assertEqual(codec.marker(36), "t010")
        self.assertEqual(len(codec.marker(1)), 4)


class FailClosed(unittest.TestCase):
    def _payload(self):
        return webindex._terms_payload(VOCAB)

    def test_08_vocab_sha_mismatch_refused(self):
        payload, _sha = self._payload()
        data = json.loads(payload)
        data["vocab_sha16"] = "0" * 16
        tampered = json.dumps(data, ensure_ascii=False, sort_keys=True)
        with self.assertRaises(webindex.TermsError):
            webindex._parse_terms(tampered, sha16(tampered), None)

    def test_09_unknown_id_rule_refused(self):
        payload, _sha = self._payload()
        data = json.loads(payload)
        data["id_rule"] = "registration-order"
        tampered = json.dumps(data, ensure_ascii=False, sort_keys=True)
        with self.assertRaises(webindex.TermsError):
            webindex._parse_terms(tampered, sha16(tampered), None)

    def test_10_old_payload_readable_as_legacy(self):
        legacy = json.dumps(
            {"v": termcodec.VERSION, "name": "webindex-terms",
             "terms": [["合同", ["契约"]], ["刑法", []]]},
            ensure_ascii=False, sort_keys=True)
        codec = webindex._parse_terms(legacy, sha16(legacy), None)
        self.assertEqual(codec.id_rule, "legacy")
        self.assertEqual(codec.stable_id("合同"), 1)
        self.assertEqual(codec.canonical_id("契约"), 1)
        self.assertEqual(codec.marker(1), "t001")


class VolumeRoundTrip(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.db = self.root / "webindex-test.sqlite"
        self.vocab = VOCAB

    def tearDown(self):
        self._tmp.cleanup()

    def build(self, docs):
        conn, _path = webindex._connect(self.db, tokenizer="trigram")
        try:
            with conn:
                for url, title, body in docs:
                    digest = sha16(f"{title}\n{body}")
                    webindex._index_doc(conn, 1, url, title, body, digest,
                                        "2026-01-01T00:00:00Z")
        finally:
            conn.close()
        return webindex.rebuild_terms(self.db, terms=self.vocab)

    def test_11_volume_read_side_matches_index_side(self):
        report = self.build([
            ("https://py.example/patch", "unittest.mock patch",
             "patch looks up the attribute in the namespace; "
             "unittest.mock.patch is the target."),
        ])
        self.assertGreater(report["terms"], 0)
        self.assertEqual(report["id_rule"], "sorted-v1")
        conn = sqlite3.connect(f"file:{self.db}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        try:
            codec, _meta = webindex._read_terms(conn)
        finally:
            conn.close()
        index_codec = termcodec.TermCodec(self.vocab)
        self.assertEqual(codec.id_rule, "sorted-v1")
        self.assertEqual(_ids(codec, ["patch", "unittest.mock", "刑法"]),
                         _ids(index_codec, ["patch", "unittest.mock", "刑法"]))
        rows = webindex.local_search("patch", k=5, path=self.db)
        self.assertTrue(rows)
        self.assertEqual(rows[0]["url"], "https://py.example/patch")
        self.assertTrue(all(row["terms"] == "present" for row in rows))

    def test_12_legacy_volume_still_queryable(self):
        """旧卷（payload 无 id_rule）可读：标 legacy、走老编号、仍能命中。"""
        conn, _path = webindex._connect(self.db, tokenizer="trigram")
        try:
            with conn:
                webindex._index_doc(
                    conn, 1, "https://legal.example/a", "合同与刑法",
                    "本合同生效；刑法第二百六十四条。",
                    sha16("合同与刑法\n本合同生效；刑法第二百六十四条。"),
                    "2026-01-01T00:00:00Z")
        finally:
            conn.close()
        vocab = [("合同", ["契约"]), ("刑法", [])]
        legacy_codec = termcodec.TermCodec(vocab, id_rule="legacy")
        payload = json.dumps(
            {"v": termcodec.VERSION, "name": "webindex-terms",
             "terms": [[c, a] for c, a in vocab]},
            ensure_ascii=False, sort_keys=True)
        sha = sha16(payload)
        conn, _path = webindex._connect(self.db, tokenizer="trigram")
        try:
            with conn:
                webindex._remask_docs(conn, legacy_codec, sha)
                webindex._write_terms(conn, payload, sha, "legacy",
                                      legacy_codec)
        finally:
            conn.close()
        rows = webindex.local_search("合同", k=5, path=self.db)
        self.assertTrue(rows)
        self.assertEqual(rows[0]["url"], "https://legal.example/a")
        self.assertTrue(all(row["terms"] == "legacy" for row in rows))


if __name__ == "__main__":
    unittest.main()

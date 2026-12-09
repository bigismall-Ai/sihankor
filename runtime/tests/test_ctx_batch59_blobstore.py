"""批 59：共享压缩存储（blobstore）／词册无损替换（termcodec）／SDD 文档层（docstore）。

全部离线：库落在临时目录，语料现造，不抓网、不碰用户目录。

覆盖（18 例）：
  一  逐字节回环：文本、全 0..255 二进制、空文件；
  二  去重：同内容两次只占一行，命中计数＋1；
  三  字典：训练→用字典压→解压一致，dict_sha16 入账；
  四  字典缺失 → 拒绝解压（失败关闭）；
  五  词册：编码→解码逐字节一致（中文两字词、代码标识符、字面 NUL）；
  六  词册表被改／版本不符／id 不在表 → 拒绝解码；
  七  expand_terms 把 id 换回原词面；
  八  docstore：put/get/list/diff/manifest 各一，kind 闭集；
  九  无 zstd 库时的 gzip 回退路径（codec_fallback 亮）。
"""
from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


from sihruntime import blobstore, docstore, termcodec  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")


class BlobStoreTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.store = blobstore.BlobStore(self.root)

    def tearDown(self):
        self.store.close()
        self._tmp.cleanup()

    def test_text_roundtrip_byte_exact(self):
        data = ("合同与刑法：中华人民共和国合同法\n"
                "def test_pytest_monkeypatch():\n    pass\n").encode() * 50
        rec = self.store.put(data)
        self.assertEqual(self.store.get(rec["sha16"]), data)
        self.assertEqual(rec["bytes_in"], len(data))
        self.assertGreater(rec["bytes_out"], 0)

    def test_binary_roundtrip_all_bytes(self):
        data = bytes(range(256)) * 40
        rec = self.store.put(data, kind="binary")
        self.assertEqual(self.store.get(rec["sha16"]), data)
        self.assertEqual(self.store.meta(rec["sha16"])["kind"], "binary")

    def test_empty_file_roundtrip(self):
        rec = self.store.put(b"", kind="text")
        self.assertEqual(rec["bytes_in"], 0)
        self.assertEqual(self.store.get(rec["sha16"]), b"")

    def test_dedupe_same_content_only_once(self):
        data = b"same block " * 100
        first = self.store.put(data, kind="text")
        second = self.store.put(data, kind="text")
        self.assertFalse(first["dedup"])
        self.assertTrue(second["dedup"])
        self.assertEqual(first["sha16"], second["sha16"])
        stat = self.store.stats()
        self.assertEqual(stat["entries"], 1)
        self.assertEqual(stat["dedup_hits"], 1)
        self.assertEqual(stat["bytes_in"], len(data))

    def test_stats_by_kind(self):
        self.store.put(b"alpha" * 10, kind="text")
        self.store.put(b"beta" * 10, kind="binary")
        stat = self.store.stats()
        self.assertEqual(set(stat["kinds"]), {"text", "binary"})
        self.assertEqual(stat["kinds"]["text"]["entries"], 1)
        self.assertFalse(stat["codec_fallback"])

    def test_dictionary_roundtrip(self):
        samples = [("第%d条 合同 刑法 中华人民共和国合同法\n" % i).encode() * 4
                   for i in range(200)]
        dict_sha = self.store.train_dict(samples, size=4096)
        self.assertTrue(self.store.has_dict(dict_sha))
        rec = self.store.put(samples[0], codec="auto", dict_sha16=dict_sha)
        self.assertEqual(rec["codec"], "zstd+dict")
        self.assertEqual(rec["dict_sha16"], dict_sha)
        self.assertEqual(self.store.get(rec["sha16"]), samples[0])
        self.assertEqual(self.store.stats()["dicts"], 1)

    def test_missing_dictionary_fails_closed(self):
        samples = [(b"dictionary sample number %d " % i) * 8 for i in range(100)]
        dict_sha = self.store.train_dict(samples, size=2048)
        rec = self.store.put(samples[0], codec="zstd+dict", dict_sha16=dict_sha)
        with sqlite3.connect(self.store.db_path) as conn:
            conn.execute("DELETE FROM dicts WHERE sha16=?", (dict_sha,))
        with self.assertRaises(blobstore.BlobStoreError):
            self.store.get(rec["sha16"])

    def test_unknown_sha_fails_closed(self):
        with self.assertRaises(blobstore.BlobStoreError):
            self.store.get("0000000000000000")

    def test_gzip_fallback_when_zstd_disabled(self):
        with mock.patch.dict(os.environ, {blobstore.ENV_NO_ZSTD: "1"}):
            store = blobstore.BlobStore(self.root / "fallback")
            try:
                data = b"fallback path " * 50
                rec = store.put(data)
                self.assertEqual(rec["codec"], "gzip")
                self.assertEqual(store.get(rec["sha16"]), data)
                stat = store.stats()
                self.assertTrue(stat["codec_fallback"])
                self.assertEqual(stat["codec"], "gzip")
                with self.assertRaises(blobstore.BlobStoreError):
                    store.train_dict([b"x" * 100] * 10)
            finally:
                store.close()

    def test_zstd_available_false_when_backend_absent(self):
        """zstd 后端缺席 ⇒ zstd_available() 如实 false（真机制：ENV_NO_ZSTD 环境位）。

        这条是**存储面自己的**契约（后端在不在，如实说）——门那侧（真机运行时门
        报 zstd 两格）只管如实转述环境读数，转述面在
        runtime/tests/test_runtime_tests_gate.py。
        """
        with mock.patch.dict(os.environ, {blobstore.ENV_NO_ZSTD: "1"}):
            self.assertIsNone(blobstore.zstd_backend())
            self.assertFalse(blobstore.zstd_available())


class TermCodecTests(unittest.TestCase):
    def setUp(self):
        self.vocab = [
            ("合同", ["合同法", "contract"]),
            ("刑法", ["criminal-law"]),
            ("pytest", ["monkeypatch"]),
        ]
        self.codec = termcodec.TermCodec(self.vocab)

    def test_roundtrip_chinese_and_identifiers(self):
        text = "合同与刑法都提到合同法；pytest 的 monkeypatch 不是 contract。"
        frame = self.codec.encode(text)
        self.assertEqual(self.codec.decode(frame), text)
        self.assertEqual(self.codec.decode(self.codec.encode(text, stable=True)), text)

    def test_roundtrip_literal_nul_and_empty(self):
        self.assertEqual(self.codec.decode(self.codec.encode("")), "")
        text = "a\x00b合同\x00"
        self.assertEqual(self.codec.decode(self.codec.encode(text)), text)

    def test_encoding_actually_shrinks_chinese(self):
        text = "合同 刑法 合同 刑法 合同 刑法 " * 20
        frame = self.codec.encode(text)
        self.assertLess(len(frame) - len(self.codec.table_json()), len(text.encode()))

    def test_table_tamper_refused(self):
        frame = bytearray(self.codec.encode("合同"))
        table_len = int.from_bytes(frame[21:25], "big")
        self.assertGreater(table_len, 0)
        frame[25] ^= 0x01  # 改表里的一个字节 → 表指纹不符
        with self.assertRaises(termcodec.TermCodecError):
            self.codec.decode(bytes(frame))

    def test_version_mismatch_refused(self):
        frame = self.codec.encode("合同")
        newer = termcodec.TermCodec(self.vocab, version=2)
        with self.assertRaises(termcodec.TermCodecError):
            newer.decode(frame)

    def test_unknown_id_refused(self):
        with self.assertRaises(termcodec.TermCodecError):
            termcodec.expand_terms(b"\x00\x7f", {})

    def test_expand_terms_restores_surface(self):
        encoded = self.codec.encode_body("合同和刑法", stable=True)
        table = self.codec.global_table()
        self.assertEqual(termcodec.expand_terms(encoded, table), "合同和刑法")
        self.assertEqual(self.codec.expand_text(encoded), "合同和刑法")

    def test_tokenize_gives_stable_tokens(self):
        self.assertEqual(self.codec.tokenize("合同"),
                         [self.codec.marker(self.codec.stable_id("合同"))])
        self.assertEqual(self.codec.tokenize("合同 刑法"),
                         [self.codec.marker(self.codec.stable_id("合同")),
                          self.codec.marker(self.codec.stable_id("刑法"))])
        self.assertEqual(self.codec.tokenize("无关词"), [])

    def test_learn_vocab_keeps_seeds(self):
        texts = ["合同 刑法 中华人民共和国合同法 " * 30,
                 "def helper_function(): pass " * 30]
        vocab = termcodec.learn_vocab(texts, limit=30, seeds=["合同"])
        top = [canonical for canonical, _ in vocab]
        self.assertEqual(top[0], "合同")
        self.assertIn("helper_function", top)
        self.assertIn("刑法", top)


class DocStoreTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.store = docstore.DocStore(self.root)

    def tearDown(self):
        self.store.close()
        self._tmp.cleanup()

    def test_put_get_roundtrip_with_meta(self):
        rec = self.store.put_doc("# spec v1\n合同\n", kind="spec",
                                 meta={"version": "1.0", "source": "a.md",
                                       "author": "d"})
        got = self.store.get_doc(rec["sha16"])
        self.assertEqual(got["text"], "# spec v1\n合同\n")
        self.assertEqual(got["kind"], "spec")
        self.assertEqual(got["meta"]["version"], "1.0")

    def test_list_docs_by_kind(self):
        self.store.put_doc("spec body", kind="spec")
        self.store.put_doc("adr body", kind="adr")
        specs = self.store.list_docs("spec")
        self.assertEqual(len(specs), 1)
        self.assertEqual(specs[0]["kind"], "spec")
        self.assertEqual(len(self.store.list_docs()), 2)

    def test_diff_docs_line_level(self):
        a = self.store.put_doc("alpha\n合同\n", kind="spec")
        b = self.store.put_doc("alpha\n刑法\n", kind="spec")
        diff = self.store.diff_docs(a["sha16"], b["sha16"])
        self.assertIn("-合同", diff)
        self.assertIn("+刑法", diff)
        self.assertEqual(self.store.diff_docs(a["sha16"], a["sha16"]), "")

    def test_manifest_pins_versions(self):
        a = self.store.put_doc("spec a", kind="spec", meta={"version": "1.0"})
        b = self.store.put_doc("adr b", kind="adr", meta={"version": "2.0"})
        man = self.store.manifest([a["sha16"], b["sha16"]])
        self.assertEqual(len(man["docs"]), 2)
        self.assertEqual(len(man["sha16"]), 16)
        self.assertEqual(self.store.manifest([b["sha16"], a["sha16"]])["sha16"],
                         man["sha16"])
        versions = {d["sha16"]: d["version"] for d in man["docs"]}
        self.assertEqual(versions[a["sha16"]], "1.0")
        self.assertEqual(versions[b["sha16"]], "2.0")

    def test_manifest_missing_doc_refused(self):
        with self.assertRaises(docstore.DocStoreError):
            self.store.manifest(["0000000000000000"])

    def test_unknown_kind_refused(self):
        with self.assertRaises(docstore.DocStoreError):
            self.store.put_doc("x", kind="readme")

    def test_same_text_two_kinds_one_blob(self):
        a = self.store.put_doc("same body", kind="spec")
        b = self.store.put_doc("same body", kind="wiki")
        self.assertEqual(a["sha16"], b["sha16"])
        self.assertTrue(b["dedup"])
        self.assertEqual(self.store.blobs.stats()["entries"], 1)
        self.assertEqual(len(self.store.list_docs()), 2)


if __name__ == "__main__":
    unittest.main()

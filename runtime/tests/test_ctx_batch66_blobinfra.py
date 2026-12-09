"""批 66：blobstore 基础设施化——四条不变量＋单一写径＋artifacts 全走 blobstore。

全部离线：库与物件目录都在临时目录，不碰用户目录、不抓网。

覆盖（16 例）：
  一  BLOB-01 随机字节往返逐字节一致；
  二  BLOB-02 同内容同键、异内容异键；
  三  BLOB-03 重复 put 同内容＝幂等命中（条目数不变）；
  四  BLOB-03 同键不同内容＝拒（碰撞／篡改不洗白）；
  五  BLOB-04 回收只删无引用块，且每条删除都落四格账；
  六  verify() 四项全 ok；
  七  artifacts.put 的块真在 blobstore 里；
  八  artifacts.get 可直接读 blobstore 块（无镜像承诺时）；
  九  老 artifacts/*.json 仍可读（回退读老路径＋legacy 登记一次）；
  十  migrate() 把老文件灌进 blobstore，原文件保留；
  十一 migrate() 重跑幂等，条目不重复增长；
  十二 migrate() 后新写老读都通；
  十三 缺块＝明确报错（失败关闭）；
  十四 字典缺失＝明确报错（失败关闭）；
  十五 artifact 引用两种形状（裸 sha16／artifact:…json）都可解析；
  十六 已登记镜像被删＝失败关闭（批 2B 负例口径不破）。
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


from sihruntime import blobstore  # noqa: E402
from sihruntime.artifacts import ArtifactError, Artifacts  # noqa: E402
from sihruntime.canon import canonical_json, sha16  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")


class _StoreFixture(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.store = blobstore.BlobStore(self.root / "blobs")

    def tearDown(self):
        self.store.close()
        self._tmp.cleanup()


class BlobInvariants(_StoreFixture):
    """四条不变量：往返、寻址、不可变、回收可审。"""

    def test_blob01_roundtrip_random_bytes(self):
        data = os.urandom(4096)
        rec = self.store.put(data, kind="selftest")
        self.assertEqual(self.store.get(rec["sha16"]), data)

    def test_blob02_content_addressing_same_and_different(self):
        a = b"same-content" * 100
        b = b"other-content" * 100
        ra1 = self.store.put(a)
        ra2 = self.store.put(a)
        rb = self.store.put(b)
        self.assertEqual(ra1["sha16"], ra2["sha16"])
        self.assertNotEqual(ra1["sha16"], rb["sha16"])
        self.assertTrue(ra2["dedup"])
        self.assertFalse(rb["dedup"])

    def test_blob03_repeat_same_is_idempotent(self):
        data = b"repeat-me" * 50
        first = self.store.put(data)
        before = self.store.stats()["entries"]
        second = self.store.put(data)
        after = self.store.stats()["entries"]
        self.assertTrue(second["dedup"])
        self.assertEqual(before, after)
        self.assertEqual(self.store.get(first["sha16"]), data)

    def test_blob03_same_key_different_content_rejected(self):
        data = b"original-block"
        rec = self.store.put(data)
        # 模拟「库里同键但全宽摘要不同」的破坏：put 必须拒，不许静默换内容。
        with self.store._lock, self.store._conn:
            self.store._conn.execute(
                "UPDATE blobs SET sha256=? WHERE sha16=?",
                ("0" * 64, rec["sha16"]))
        with self.assertRaises(blobstore.BlobStoreError):
            self.store.put(data)

    def test_blob04_collect_only_unreferenced_and_logs(self):
        keep = self.store.put(b"keep-me")
        drop1 = self.store.put(b"drop-one")
        drop2 = self.store.put(b"drop-two")
        report = self.store.collect({keep["sha16"]}, reason="test-gc")
        self.assertEqual(report["kept"], 1)
        self.assertEqual({r["id"] for r in report["deleted"]},
                         {drop1["sha16"], drop2["sha16"]})
        for row in report["deleted"]:
            self.assertEqual(set(row), {"id", "bytes", "reason", "refs_checked"})
            self.assertEqual(row["reason"], "test-gc")
            self.assertEqual(row["refs_checked"], 1)
        self.assertTrue(self.store.has(keep["sha16"]))
        self.assertFalse(self.store.has(drop1["sha16"]))
        self.assertEqual(self.store.stats()["gc_records"], 2)

    def test_verify_all_four_ok(self):
        report = blobstore.verify()
        self.assertTrue(report["ok"], report)
        self.assertEqual(len(report["checks"]), 4)
        self.assertTrue(all(c["ok"] for c in report["checks"]), report)


class ArtifactWiring(unittest.TestCase):
    """artifacts.put/get 全走 blobstore，老文件与迁移不破。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "artifacts"
        self.art = Artifacts(self.root)

    def tearDown(self):
        self.art.close()
        self._tmp.cleanup()

    def test_put_writes_blobstore_block(self):
        obj = {"kind": "answer", "text": "留档必须过 blobstore"}
        digest = self.art.put(obj)
        self.assertTrue(self.art.store.has(digest))
        self.assertEqual(self.art.store.get(digest),
                         canonical_json(obj).encode("utf-8"))
        self.assertEqual(self.art.get(digest), obj)

    def test_get_reads_blobstore_without_mirror(self):
        obj = {"direct": True}
        digest = sha16(canonical_json(obj))
        self.art.store.put(canonical_json(obj).encode("utf-8"), kind="artifact")
        # 直接灌块、没走 put：无镜像承诺，按块读。
        self.assertEqual(self.art.get(digest), obj)

    def test_legacy_file_still_readable(self):
        obj = {"legacy": "old-dir"}
        body = canonical_json(obj)
        digest = sha16(body)
        self.root.mkdir(parents=True)
        (self.root / f"{digest}.json").write_text(body, encoding="utf-8")
        meta: dict = {}
        self.assertEqual(self.art.get(digest, meta=meta), obj)
        self.assertTrue(meta["legacy"])
        self.assertFalse(self.art.store.has(digest))

    def test_migrate_moves_old_files_and_keeps_them(self):
        old = []
        self.root.mkdir(parents=True)
        for i in range(3):
            obj = {"old": i}
            body = canonical_json(obj)
            digest = sha16(body)
            path = self.root / f"{digest}.json"
            path.write_text(body, encoding="utf-8")
            old.append((digest, obj, path))
        before = self.art.store.stats()["entries"]
        report = self.art.migrate()
        self.assertEqual(before, 0)
        self.assertEqual(report["scanned"], 3)
        self.assertEqual(report["migrated"], 3)
        self.assertEqual(report["bad"], [])
        self.assertEqual(report["entries_after"], 3)
        for digest, obj, path in old:
            self.assertTrue(path.exists(), "迁移不许删原文件")
            self.assertTrue(self.art.store.has(digest))
            self.assertEqual(self.art.get(digest), obj)

    def test_migrate_is_idempotent(self):
        self.root.mkdir(parents=True)
        obj = {"same": "file"}
        body = canonical_json(obj)
        (self.root / f"{sha16(body)}.json").write_text(body, encoding="utf-8")
        self.art.migrate()
        report = self.art.migrate()
        self.assertEqual(report["migrated"], 0)
        self.assertEqual(report["already"], 1)
        self.assertEqual(report["entries_after"], 1)

    def test_migrate_then_new_and_old_both_read(self):
        self.root.mkdir(parents=True)
        old_obj = {"old": 1}
        old_body = canonical_json(old_obj)
        old_digest = sha16(old_body)
        (self.root / f"{old_digest}.json").write_text(old_body, encoding="utf-8")
        self.art.migrate()
        new_obj = {"new": 2}
        new_digest = self.art.put(new_obj)
        self.assertEqual(self.art.get(old_digest), old_obj)
        self.assertEqual(self.art.get(new_digest), new_obj)
        self.assertEqual(self.art.store.stats()["entries"], 2)

    def test_missing_block_fails_closed(self):
        with self.assertRaises(ArtifactError):
            self.art.get("0" * 16)

    @unittest.skipUnless(blobstore.zstd_available(), "需要 zstd 后端")
    def test_missing_dictionary_fails_closed(self):
        samples = [(b"dictionary sample %d " % i) * 8 for i in range(100)]
        dict_sha = self.art.store.train_dict(samples, size=2048)
        rec = self.art.store.put(samples[0], codec="zstd+dict",
                                 dict_sha16=dict_sha)
        with sqlite3.connect(self.art.store.db_path) as conn:
            conn.execute("DELETE FROM dicts WHERE sha16=?", (dict_sha,))
        with self.assertRaises(blobstore.BlobStoreError):
            self.art.store.get(rec["sha16"])

    def test_reference_forms_both_resolve(self):
        obj = {"ref": "shape"}
        digest = self.art.put(obj)
        self.assertEqual(self.art.get(digest), obj)
        self.assertEqual(self.art.get(f"artifact:{digest}.json"), obj)

    def test_deleted_registered_mirror_fails_closed(self):
        digest = self.art.put({"mirror": "committed"})
        (self.root / f"{digest}.json").unlink()
        with self.assertRaises(ArtifactError):
            self.art.get(digest)


if __name__ == "__main__":
    unittest.main()

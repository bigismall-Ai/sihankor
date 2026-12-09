"""页存储读写路径防御考题（A32／A35）。

写入面：符号链接页、符号链接临时件、目录目标必须拒绝；合法页仍按原语义
原子写入并可按原读面装载。读面：符号链接页、目录页与读取中换链接必须拒绝，
合法普通页照常通过。临时目录由验收命令的 TMPDIR 隔离。
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


from page_ledger.canon import canonical_json  # noqa: E402
from page_ledger.errors import PageLedgerError  # noqa: E402
from page_ledger.page import build_page  # noqa: E402
from page_ledger.policy import load_policy  # noqa: E402
from page_ledger.store import PageStore  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))

POLICY = load_policy()
TS = "2026-12-06T00:00:00Z"
AR = "ar:" + "a" * 64


def genesis_page() -> dict:
    return build_page(
        policy=POLICY,
        kind="genesis",
        entity_key=AR,
        semantic_key={"archive_root": AR},
        decision={"archive_root": AR, "archive_page_count": 0},
        public={"archive_root": AR, "archive_page_count": 0,
                "ledger_version": "page-v1", "created_at": TS},
        commitment=None,
        content_ref=None,
        refs=(f"archive:{AR}",),
        parents=(),
        by="moc",
        via="migrate.py",
        ts=TS,
        batch_id="batch:control",
    )


class TestPageStoreWritePathFence(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="a32-store-fence-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "ledger"
        self.store = PageStore(self.root, policy=POLICY)
        self.page = genesis_page()
        self.target = self.root / "pages" / f"pg-{self.page['page_id'][3:]}.json"

    def test_symlink_page_file_is_rejected(self) -> None:
        outside = Path(self.tmp.name) / "outside.json"
        outside.write_bytes(b"outside-must-not-change")
        self.target.parent.mkdir(parents=True)
        self.target.symlink_to(outside)

        with self.assertRaises(PageLedgerError):
            self.store.write(self.page)

        self.assertTrue(self.target.is_symlink())
        self.assertEqual(outside.read_bytes(), b"outside-must-not-change")

    def test_symlink_atomic_temp_is_rejected(self) -> None:
        outside = Path(self.tmp.name) / "outside-temp"
        outside.write_bytes(b"outside-must-not-change")
        real_mkstemp = tempfile.mkstemp

        def planted_symlink(*args, **kwargs):
            fd, name = real_mkstemp(*args, **kwargs)
            os.unlink(name)
            os.symlink(outside, name)
            return fd, name

        with mock.patch("page_ledger.store.tempfile.mkstemp",
                        side_effect=planted_symlink):
            with self.assertRaises(PageLedgerError):
                self.store.write(self.page)

        self.assertEqual(outside.read_bytes(), b"outside-must-not-change")
        self.assertFalse(self.target.exists())
        self.assertEqual(list(self.target.parent.iterdir()), [], "失败后残留临时件")

    def test_directory_target_is_rejected(self) -> None:
        self.target.mkdir(parents=True)

        with self.assertRaises(PageLedgerError):
            self.store.write(self.page)

        self.assertTrue(self.target.is_dir())

    def test_regular_page_write_and_read_roundtrip(self) -> None:
        written = self.store.write(self.page)

        self.assertEqual(written, self.target)
        self.assertEqual(written.read_bytes(), canonical_json(self.page).encode("utf-8"))
        self.assertEqual(self.store.read(self.page["page_id"]), self.page)
        self.assertEqual(sorted(p.name for p in written.parent.iterdir()), [written.name])


class TestPageStoreReadPathFence(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="a35-store-read-fence-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "ledger"
        self.store = PageStore(self.root, policy=POLICY)
        self.page = genesis_page()
        self.target = self.root / "pages" / f"pg-{self.page['page_id'][3:]}.json"

    def test_symlink_page_read_is_rejected(self) -> None:
        outside = Path(self.tmp.name) / "outside.json"
        outside.write_bytes(canonical_json(self.page).encode("utf-8"))
        self.target.parent.mkdir(parents=True)
        self.target.symlink_to(outside)

        with self.assertRaises(PageLedgerError) as caught:
            self.store.read(self.page["page_id"])

        self.assertIn("普通文件", str(caught.exception))
        self.assertTrue(self.target.is_symlink())
        self.assertEqual(outside.read_bytes(), canonical_json(self.page).encode("utf-8"))

    def test_directory_page_read_is_rejected(self) -> None:
        self.target.mkdir(parents=True)

        with self.assertRaises(PageLedgerError) as caught:
            self.store.read(self.page["page_id"])

        self.assertIn("普通文件", str(caught.exception))
        self.assertTrue(self.target.is_dir())

    def test_regular_page_read_passes(self) -> None:
        self.store.write(self.page)

        self.assertEqual(self.store.read(self.page["page_id"]), self.page)
        self.assertEqual(list(self.store.iter_pages()), [self.page])

    def test_replacement_with_symlink_during_read_is_rejected(self) -> None:
        self.store.write(self.page)
        outside = Path(self.tmp.name) / "outside-during-read.json"
        outside.write_bytes(canonical_json(self.page).encode("utf-8"))
        real_read = os.read
        swapped = False

        def replace_after_read(fd: int, size: int) -> bytes:
            nonlocal swapped
            chunk = real_read(fd, size)
            if not swapped:
                self.target.unlink()
                self.target.symlink_to(outside)
                swapped = True
            return chunk

        with mock.patch("page_ledger.store.os.read", side_effect=replace_after_read):
            with self.assertRaises(PageLedgerError) as caught:
                self.store.read(self.page["page_id"])

        self.assertTrue(swapped)
        self.assertIn("读取期间", str(caught.exception))
        self.assertTrue(self.target.is_symlink())
        self.assertEqual(outside.read_bytes(), canonical_json(self.page).encode("utf-8"))


class TestPageStoreResourceBounds(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="a72-store-bounds-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "ledger"
        self.store = PageStore(self.root, policy=POLICY)
        self.page = genesis_page()

    def test_directory_entry_limit_rejects_before_page_load(self) -> None:
        self.store.write(self.page)
        pages_dir = self.store.path_for(self.page["page_id"]).parent
        for index in range(2):
            (pages_dir / f"unrelated-{index}").write_bytes(b"x")

        with mock.patch("page_ledger.store.PAGES_DIR_MAX_ENTRIES", 2), \
                mock.patch.object(self.store, "_load_bytes") as load_bytes:
            with self.assertRaisesRegex(PageLedgerError, "页目录项数超限"):
                next(self.store.iter_pages())
            load_bytes.assert_not_called()
        self.assertEqual(self.store.read(self.page["page_id"]), self.page)

    def test_oversized_page_file_is_rejected(self) -> None:
        target = self.store.path_for(self.page["page_id"])
        target.parent.mkdir(parents=True)
        target.write_bytes(canonical_json(self.page).encode("utf-8"))
        limit = target.stat().st_size - 1

        with mock.patch("page_ledger.store.PAGE_FILE_MAX_BYTES", limit):
            with self.assertRaisesRegex(PageLedgerError, "页文件字节数超限"):
                self.store.read(self.page["page_id"])
            with self.assertRaisesRegex(PageLedgerError, "页文件字节数超限"):
                next(self.store.iter_pages())

    def test_limits_are_inclusive_for_legal_page(self) -> None:
        self.store.write(self.page)
        target = self.store.path_for(self.page["page_id"])
        size = target.stat().st_size

        with mock.patch("page_ledger.store.PAGES_DIR_MAX_ENTRIES", 1), \
                mock.patch("page_ledger.store.PAGE_FILE_MAX_BYTES", size):
            self.assertEqual(self.store.read(self.page["page_id"]), self.page)
            self.assertEqual(list(self.store.iter_pages()), [self.page])


if __name__ == "__main__":
    unittest.main()

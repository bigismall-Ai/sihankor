"""档案写入路径防御考题（A37）。

只测 _write_archive：档案符号链接、目录／特殊文件目标、父目录符号链接、临时件
符号链接都必须拒绝；合法档案仍按原字节原子落盘，同字节复用且异字节拒覆盖。
所有临时环境限在 final-audit/fix-tmp/A37/ 下，串行单进程运行。
"""
from __future__ import annotations

import hashlib
import os
import shutil
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


from page_ledger.errors import PageLedgerError  # noqa: E402
from page_ledger.migrate import _archive_body, _write_archive  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))

DEFAULT_FIX_TMP = (REPO.parent / "experiments" / "rigs" / "ledger-migration-rehearsal"
                   / "final-audit" / "fix-tmp" / "A37")
FIX_TMP = Path(os.environ.get("SIH_TEST_TMP_ROOT", DEFAULT_FIX_TMP)).expanduser().resolve()
TS = "2026-12-06T00:00:00Z"


class ArchiveWritePathFence(unittest.TestCase):
    def setUp(self) -> None:
        FIX_TMP.mkdir(parents=True, exist_ok=True)
        self.tmp = Path(tempfile.mkdtemp(prefix="a37-archive-fence-", dir=FIX_TMP))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.tmpdir = self.tmp / "tmp"
        self.tmpdir.mkdir()
        env_patch = mock.patch.dict(os.environ, {
            "SIH_LEDGER_DB": str(self.tmp / "ledger.sqlite"),
            "SIH_LEDGER_HOME": str(self.tmp / "home"),
            "HOME": str(self.tmp / "home"),
            "TMPDIR": str(self.tmpdir),
        })
        env_patch.start()
        self.addCleanup(env_patch.stop)
        old_tempdir = tempfile.tempdir
        tempfile.tempdir = str(self.tmpdir)
        self.addCleanup(setattr, tempfile, "tempdir", old_tempdir)

        self.archive = self.tmp / "archive" / "epoch.ndjson"
        self.rows = [{
            "seq": 1,
            "ts": TS,
            "stream": "gate",
            "kind": "gate_run",
            "entity_key": "c1",
            "payload": {"ts": TS, "commit": "c1", "dirty": False,
                        "gates": {"自检": "ok"}, "gates_sha": "gs1"},
            "prev_hash": "0" * 64,
            "hash": "1" * 64,
            "origin": "new",
            "legacy_line": 0,
            "dedup_key": "gate:gate_run:c1",
        }]

    def test_symlink_archive_target_is_rejected(self) -> None:
        outside = self.tmp / "outside.ndjson"
        outside.write_bytes(b"outside-must-not-change")
        self.archive.parent.mkdir(parents=True)
        self.archive.symlink_to(outside)

        with self.assertRaises(PageLedgerError) as caught:
            _write_archive(self.archive, self.rows)

        self.assertIn("符号链接", str(caught.exception))
        self.assertTrue(self.archive.is_symlink())
        self.assertEqual(outside.read_bytes(), b"outside-must-not-change")

    def test_directory_archive_target_is_rejected(self) -> None:
        self.archive.mkdir(parents=True)

        with self.assertRaises(PageLedgerError) as caught:
            _write_archive(self.archive, self.rows)

        self.assertIn("不是普通文件", str(caught.exception))
        self.assertTrue(self.archive.is_dir())
        self.assertEqual(list(self.archive.iterdir()), [])

    def test_special_archive_target_is_rejected_without_opening(self) -> None:
        self.archive.parent.mkdir(parents=True)
        os.mkfifo(self.archive)

        with self.assertRaises(PageLedgerError) as caught:
            _write_archive(self.archive, self.rows)

        self.assertIn("不是普通文件", str(caught.exception))
        self.assertTrue(stat.S_ISFIFO(self.archive.lstat().st_mode))

    def test_parent_directory_symlink_is_rejected(self) -> None:
        outside = self.tmp / "outside"
        outside.mkdir()
        link = self.tmp / "archive-link"
        link.symlink_to(outside, target_is_directory=True)
        archive = link / "nested" / "epoch.ndjson"

        with self.assertRaises(PageLedgerError) as caught:
            _write_archive(archive, self.rows)

        self.assertIn("符号链接或非目录", str(caught.exception))
        self.assertTrue(link.is_symlink())
        self.assertEqual(list(outside.iterdir()), [], "符号链接父目录外发生写入")

    def test_symlink_atomic_temp_is_rejected(self) -> None:
        outside = self.tmp / "outside-temp"
        outside.write_bytes(b"outside-must-not-change")
        real_mkstemp = tempfile.mkstemp

        def planted_symlink(*args, **kwargs):
            fd, name = real_mkstemp(*args, **kwargs)
            os.unlink(name)
            os.symlink(outside, name)
            return fd, name

        with mock.patch("page_ledger.migrate.tempfile.mkstemp",
                        side_effect=planted_symlink):
            with self.assertRaises(PageLedgerError) as caught:
                _write_archive(self.archive, self.rows)

        self.assertIn("临时文件不是普通文件", str(caught.exception))
        self.assertEqual(outside.read_bytes(), b"outside-must-not-change")
        self.assertFalse(self.archive.exists())
        self.assertEqual(list(self.archive.parent.iterdir()), [], "失败后残留临时件")

    def test_regular_archive_write_and_idempotent_reuse(self) -> None:
        expected = _archive_body(self.rows)
        written, archive_root = _write_archive(self.archive, self.rows)

        self.assertEqual(written, self.archive)
        self.assertFalse(written.is_symlink())
        self.assertTrue(stat.S_ISREG(written.lstat().st_mode))
        self.assertEqual(written.read_bytes(), expected)
        self.assertEqual(archive_root, "ar:" + hashlib.sha256(expected).hexdigest())
        before = written.stat()

        written_again, archive_root_again = _write_archive(self.archive, self.rows)
        after = written_again.stat()

        self.assertEqual(written_again, written)
        self.assertEqual(archive_root_again, archive_root)
        self.assertEqual(written_again.read_bytes(), expected)
        self.assertEqual((after.st_dev, after.st_ino, after.st_mtime_ns),
                         (before.st_dev, before.st_ino, before.st_mtime_ns),
                         "同字节复用改写了合法档案")
        self.assertEqual(sorted(p.name for p in written.parent.iterdir()),
                         [written.name])

    def test_conflicting_archive_bytes_are_refused(self) -> None:
        self.archive.parent.mkdir(parents=True)
        self.archive.write_bytes(b"different-archive\n")

        with self.assertRaises(PageLedgerError) as caught:
            _write_archive(self.archive, self.rows)

        self.assertIn("档案已存在且字节不同", str(caught.exception))
        self.assertEqual(self.archive.read_bytes(), b"different-archive\n")


if __name__ == "__main__":
    unittest.main()

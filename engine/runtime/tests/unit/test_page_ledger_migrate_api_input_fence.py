#!/usr/bin/env python3
"""直接调用 migrate/freeze 的旧库输入护栏考题（A46）。

旧库必须是普通文件：符号链接、目录、FIFO 一律拒绝；父目录含符号链接也拒绝。
合法普通旧库仍按原只读语义完成迁移与冻结。所有夹具优先落 SIH_TEST_TMP_ROOT
指定的隔离目录，缺省才落 A46。
"""
from __future__ import annotations

import hashlib
import os
import shutil
import sys
import unittest
from pathlib import Path
from unittest import mock


import ledgerdb  # noqa: E402
from page_ledger.errors import PageLedgerError  # noqa: E402
from page_ledger.migrate import MIGRATED_STREAMS, freeze, migrate  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))

DEFAULT_FIX_TMP = (REPO.parent / "experiments" / "rigs" / "ledger-migration-rehearsal"
                   / "final-audit" / "fix-tmp" / "A46")
FIX_TMP = Path(os.environ.get("SIH_TEST_TMP_ROOT", DEFAULT_FIX_TMP)).expanduser().resolve()
TS = "2026-12-06T00:00:00Z"
FREEZE_TS = "2026-12-06T00:00:01Z"


class MigrateApiInputFence(unittest.TestCase):
    def setUp(self) -> None:
        FIX_TMP.mkdir(parents=True, exist_ok=True)
        self.tmp = FIX_TMP / f"case-{self.id().rsplit('.', 1)[-1]}"
        if self.tmp.exists():
            shutil.rmtree(self.tmp)
        self.tmp.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = self.tmp / "home"
        self.tmpdir = self.tmp / "tmp"
        self.home.mkdir()
        self.tmpdir.mkdir()
        env_patch = mock.patch.dict(os.environ, {
            "SIH_LEDGER_DB": str(self.tmp / "isolated.sqlite"),
            "SIH_LEDGER_HOME": str(self.home),
            "HOME": str(self.home),
            "TMPDIR": str(self.tmpdir),
            "SIH_LEDGER_WRITE_AUTHORIZED": "0",
            "SIH_LEDGER_CUTOVER_AUTHORIZED": "1",
        })
        env_patch.start()
        self.addCleanup(env_patch.stop)
        self.policy = ledgerdb.load_policy()

    def seed_db(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with mock.patch.dict(os.environ, {"SIH_LEDGER_WRITE_AUTHORIZED": "1"}):
            conn = ledgerdb.connect(path, self.policy)
            try:
                ledgerdb.init_db(conn)
                ledgerdb.append_event(
                    conn, "gate", "gate_run", "c1",
                    {"ts": TS, "commit": "c1", "dirty": False,
                     "gates": {"自检": "ok"}, "gates_sha": "gs1"},
                    ts=TS, policy=self.policy)
                ledgerdb.append_event(
                    conn, "lease", "sealed", "ls1",
                    {"ts": TS, "lease_id": "ls1", "event": "sealed"},
                    ts=TS, policy=self.policy)
                ledgerdb.append_event(
                    conn, "taskbook-runs", "dispatched", "r1",
                    {"ts": TS, "run_id": "r1", "event": "dispatched"},
                    ts=TS, policy=self.policy)
            finally:
                conn.close()

    def assert_migrate_rejects(self, db: Path, needle: str) -> None:
        root = self.tmp / "root-migrate-reject"
        archive = self.tmp / "migrate-reject.ndjson"
        with self.assertRaisesRegex(PageLedgerError, needle):
            migrate(db_path=db, root=root, archive_path=archive, ts=TS)
        self.assertFalse(root.joinpath("pages").exists(), "拒迁不应落页")
        self.assertFalse(archive.exists(), "拒迁不应落档案")

    def assert_freeze_rejects(self, db: Path, needle: str) -> None:
        valid = self.tmp / "valid-for-freeze.sqlite"
        self.seed_db(valid)
        root = self.tmp / "root-freeze-reject"
        migrate(db_path=valid, root=root,
                archive_path=self.tmp / "valid-for-freeze.ndjson", ts=TS)
        pages = root / "pages"
        before = sorted(path.name for path in pages.iterdir())
        archive = self.tmp / "freeze-reject.ndjson"
        with self.assertRaisesRegex(PageLedgerError, needle):
            freeze(db_path=db, root=root, archive_path=archive, ts=FREEZE_TS)
        self.assertEqual(sorted(path.name for path in pages.iterdir()), before,
                         "拒冻不应叠页")
        self.assertFalse(archive.exists(), "拒冻不应落档案")

    def assert_both_apis_reject(self, db: Path, needle: str) -> None:
        self.assert_migrate_rejects(db, needle)
        self.assert_freeze_rejects(db, needle)

    def test_symlink_old_db_is_rejected(self) -> None:
        real = self.tmp / "real.sqlite"
        self.seed_db(real)
        link = self.tmp / "old.sqlite"
        link.symlink_to(real)
        self.assert_both_apis_reject(link, "符号链接")

    def test_directory_old_db_is_rejected(self) -> None:
        directory = self.tmp / "old.sqlite"
        directory.mkdir()
        self.assert_both_apis_reject(directory, "不是普通文件")

    def test_symlink_parent_is_rejected(self) -> None:
        real_dir = self.tmp / "real-dir"
        self.seed_db(real_dir / "old.sqlite")
        link_dir = self.tmp / "link-dir"
        link_dir.symlink_to(real_dir, target_is_directory=True)
        self.assert_both_apis_reject(link_dir / "old.sqlite", "父目录含符号链接")

    def test_fifo_old_db_is_rejected_without_blocking(self) -> None:
        fifo = self.tmp / "old.sqlite"
        os.mkfifo(fifo)
        self.assert_both_apis_reject(fifo, "不是普通文件")

    def test_old_db_replaced_after_read_is_rejected(self) -> None:
        old_db = self.tmp / "old.sqlite"
        replacement = self.tmp / "replacement.sqlite"
        self.seed_db(old_db)
        self.seed_db(replacement)
        original_iter_events = ledgerdb.iter_events
        replaced = False

        def replace_after_last_stream(conn, stream, **kwargs):
            nonlocal replaced
            rows = list(original_iter_events(conn, stream, **kwargs))
            if stream == MIGRATED_STREAMS[-1] and not replaced:
                old_db.unlink()
                old_db.symlink_to(replacement)
                replaced = True
            return iter(rows)

        with mock.patch.object(ledgerdb, "iter_events",
                               side_effect=replace_after_last_stream):
            self.assert_migrate_rejects(old_db, "读取期间被替换")
        self.assertTrue(replaced)

    def test_regular_old_db_passes_migrate_and_freeze(self) -> None:
        old_db = self.tmp / "old.sqlite"
        self.seed_db(old_db)
        before = old_db.read_bytes()
        root = self.tmp / "root-legal"
        archive = self.tmp / "legal.ndjson"

        migrated = migrate(db_path=old_db, root=root,
                           archive_path=archive, ts=TS)
        self.assertEqual(migrated["rows"], 3)
        self.assertEqual(migrated["streams"],
                         {"gate": 1, "lease": 1, "taskbook-runs": 1})
        archive_bytes = archive.read_bytes()
        self.assertEqual(migrated["archive_root"],
                         "ar:" + hashlib.sha256(archive_bytes).hexdigest())
        self.assertEqual(old_db.read_bytes(), before, "迁移改写了合法旧库")

        freeze_archive = self.tmp / "legal-freeze.ndjson"
        frozen = freeze(db_path=old_db, root=root,
                        archive_path=freeze_archive, ts=FREEZE_TS)
        self.assertFalse(frozen["reused"])
        self.assertEqual(frozen["archive_page_count"], 3)
        self.assertEqual(frozen["watermarks"]["gate"]["rows"], 1)
        self.assertEqual(frozen["watermarks"]["lease"]["rows"], 1)
        self.assertEqual(frozen["watermarks"]["taskbook-runs"]["rows"], 1)
        self.assertEqual(old_db.read_bytes(), before, "冻结改写了合法旧库")


if __name__ == "__main__":
    unittest.main()

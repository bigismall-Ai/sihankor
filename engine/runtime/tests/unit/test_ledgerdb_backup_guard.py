#!/usr/bin/env python3
"""backup 撤销授权守卫考题（test_ledgerdb_backup_guard）。

四类主验收：授权成功、progress 中撤销中止、缺省库作只读源不受影响、
非缺省目标不受影响；另补 backup 前拒绝、自定义授权变量与目标路径护栏。
全部临时物、HOME、TMPDIR、SIH_LEDGER_DB、SIH_LEDGER_HOME 均隔离在
final-audit/fix-tmp/A36/。
"""
from __future__ import annotations

import json
import os
import sqlite3
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


import ledgerdb  # noqa: E402
from ledgerdb import LedgerError  # noqa: E402
from ledgerdb_backup_guard import (  # noqa: E402
    BACKUP_AUTH_ERROR, DEFAULT_AUTH_ENV, authorized_backup,
)
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))

DEFAULT_FIX_TMP = (REPO.parent / "experiments" / "rigs" / "ledger-migration-rehearsal"
                   / "final-audit" / "fix-tmp" / "A36")
FIX_TMP = Path(os.environ.get("SIH_TEST_TMP_ROOT", DEFAULT_FIX_TMP)).expanduser().resolve()
PATH_FENCE_ERROR = "backup 目标路径不安全"


class BackupAuthorizationGuardTest(unittest.TestCase):
    def setUp(self) -> None:
        FIX_TMP.mkdir(parents=True, exist_ok=True)
        self.tmp_ctx = tempfile.TemporaryDirectory(prefix="backup-auth-", dir=FIX_TMP)
        self.addCleanup(self.tmp_ctx.cleanup)
        self.tmp = Path(self.tmp_ctx.name)
        home = self.tmp / "home"
        tmpdir = self.tmp / "tmp"
        home.mkdir()
        tmpdir.mkdir()
        env_patch = patch.dict(os.environ, {
            "SIH_LEDGER_DB": str(self.tmp / "env-ledger" / "ledger.sqlite"),
            "SIH_LEDGER_HOME": str(self.tmp / "ledger-home"),
            "HOME": str(home),
            "TMPDIR": str(tmpdir),
        }, clear=False)
        env_patch.start()
        self.addCleanup(env_patch.stop)
        os.environ.pop(DEFAULT_AUTH_ENV, None)

    def _connect(self, path: Path | str, **kwargs) -> sqlite3.Connection:
        conn = sqlite3.connect(str(path), **kwargs)
        self.addCleanup(conn.close)
        return conn

    def _source_file(self, *, name: str = "source.sqlite", rows: int = 4,
                     payload_size: int = 16) -> Path:
        path = self.tmp / name
        conn = sqlite3.connect(str(path))
        try:
            conn.execute("CREATE TABLE marker(value TEXT)")
            conn.executemany(
                "INSERT INTO marker(value) VALUES (?)",
                [(f"row-{i:04d}-" + "x" * payload_size,) for i in range(rows)],
            )
            conn.commit()
        finally:
            conn.close()
        return path

    def _source(self, *, rows: int = 4, payload_size: int = 16) -> sqlite3.Connection:
        return self._connect(self._source_file(rows=rows, payload_size=payload_size))

    @staticmethod
    def _values(conn: sqlite3.Connection) -> list[str]:
        return [row[0] for row in conn.execute("SELECT value FROM marker ORDER BY value")]

    def test_01_default_target_requires_authorization_before_backup(self) -> None:
        source = self._source()
        target = self._connect(":memory:")

        with self.assertRaisesRegex(LedgerError, BACKUP_AUTH_ERROR):
            authorized_backup(source, target, is_default_target=True)

        self.assertEqual(target.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='marker'"
        ).fetchone()[0], 0)

    def test_02_authorized_default_target_backup_succeeds(self) -> None:
        os.environ[DEFAULT_AUTH_ENV] = "1"
        source = self._source()
        target = self._connect(self.tmp / "authorized-target.sqlite")
        progress_calls = []

        def progress(status, remaining, total):
            progress_calls.append((status, remaining, total))
            return None

        authorized_backup(source, target, is_default_target=True, progress=progress)

        self.assertEqual(self._values(target), self._values(source))
        self.assertTrue(progress_calls)

    def test_03_custom_authorization_environment_is_honored(self) -> None:
        custom_env = "A30_BACKUP_AUTH"
        os.environ[custom_env] = "1"
        source = self._source()
        target = self._connect(self.tmp / "custom-auth-target.sqlite")

        authorized_backup(source, target, is_default_target=True, auth_env=custom_env)

        self.assertEqual(self._values(target), self._values(source))

    def test_04_revocation_inside_progress_aborts_before_next_batch(self) -> None:
        os.environ[DEFAULT_AUTH_ENV] = "1"
        source = self._source(rows=256, payload_size=4096)
        target = self._connect(self.tmp / "revoked-target.sqlite")
        progress_calls = []

        def revoke(status, remaining, total):
            progress_calls.append((status, remaining, total))
            os.environ.pop(DEFAULT_AUTH_ENV, None)
            return None

        with self.assertRaisesRegex(LedgerError, BACKUP_AUTH_ERROR):
            authorized_backup(source, target, is_default_target=True,
                              pages=1, progress=revoke)

        self.assertTrue(progress_calls)
        self.assertNotIn(DEFAULT_AUTH_ENV, os.environ)
        try:
            copied = target.execute("SELECT COUNT(*) FROM marker").fetchone()[0]
        except sqlite3.OperationalError:
            copied = 0
        self.assertLess(copied, 256)

    def test_05_default_database_as_readonly_source_is_unaffected(self) -> None:
        source_path = self._source_file(name="default-readonly-source.sqlite")
        os.environ["SIH_LEDGER_DB"] = str(source_path)
        source = self._connect(source_path.as_uri() + "?mode=ro", uri=True)
        target = self._connect(self.tmp / "readonly-source-target.sqlite")

        authorized_backup(source, target, is_default_target=False)

        self.assertEqual(self._values(target), self._values(source))

    def test_06_nondefault_target_behavior_is_unchanged(self) -> None:
        source = self._source()
        target = self._connect(self.tmp / "nondefault-target.sqlite")
        progress_calls = []

        def progress(status, remaining, total):
            progress_calls.append((status, remaining, total))
            return None

        authorized_backup(source, target, is_default_target=False, progress=progress)

        self.assertEqual(self._values(target), self._values(source))
        self.assertTrue(progress_calls)

    def test_07_real_ledgerdb_default_readonly_source_is_unaffected(self) -> None:
        source_path = self._source_file(name="real-default-readonly-source.sqlite")
        legacy = self.tmp / "legacy.ndjson"
        legacy.write_text("", encoding="utf-8")
        policy_path = self.tmp / "ledger-policy.toml"
        policy_path.write_text(
            "[db]\n"
            'path_env = "SIH_LEDGER_DB"\n'
            f'default_path = "{source_path}"\n'
            'journal_mode = "delete"\n'
            "busy_timeout_ms = 5000\n\n"
            "[chain]\n"
            'genesis = "GENESIS-LEDGER"\n'
            'algorithm = "sha256"\n\n'
            "[streams.gate]\n"
            f"legacy_path = {json.dumps(str(legacy))}\n"
            'kind_key = ""\n'
            'default_kind = "gate_run"\n'
            'entity_key = "commit"\n',
            encoding="utf-8",
        )
        os.environ["SIH_LEDGER_DB"] = str(source_path)
        policy = ledgerdb.load_policy(policy_path)
        source = ledgerdb.connect(None, policy, read_only=True)
        self.addCleanup(source.close)
        target = self._connect(self.tmp / "real-readonly-source-target.sqlite")

        source.backup(target)

        self.assertEqual(self._values(target), self._values(source))
        self.assertNotIn(DEFAULT_AUTH_ENV, os.environ)

    def test_08_symlink_target_refused_and_original_bytes_unchanged(self) -> None:
        source = self._source()
        original = self.tmp / "original-target.bin"
        original_bytes = b"user-owned-target\x00must-not-change\n"
        original.write_bytes(original_bytes)
        link = self.tmp / "symlink-target.sqlite"
        link.symlink_to(original)
        target = self._connect(link)

        with self.assertRaisesRegex(LedgerError, PATH_FENCE_ERROR):
            source.backup(target)

        self.assertTrue(link.is_symlink())
        self.assertEqual(original.read_bytes(), original_bytes)

    def test_09_directory_target_refused(self) -> None:
        source = self._source()
        target_path = self.tmp / "directory-target.sqlite"
        target = self._connect(target_path)
        target_path.unlink()
        target_path.mkdir()

        with self.assertRaisesRegex(LedgerError, PATH_FENCE_ERROR):
            source.backup(target)

        self.assertTrue(target_path.is_dir())
        self.assertEqual(list(target_path.iterdir()), [])

    def test_10_symlink_parent_refused_and_outside_bytes_unchanged(self) -> None:
        source = self._source()
        outside = self.tmp / "outside"
        outside.mkdir()
        parent_link = self.tmp / "parent-link"
        parent_link.symlink_to(outside, target_is_directory=True)
        target_path = parent_link / "target.sqlite"
        target = self._connect(target_path)
        outside_target = outside / "target.sqlite"
        before = outside_target.read_bytes()

        with self.assertRaisesRegex(LedgerError, PATH_FENCE_ERROR):
            source.backup(target)

        self.assertTrue(parent_link.is_symlink())
        self.assertEqual(outside_target.read_bytes(), before)

    def test_11_special_file_target_refused_without_opening_it(self) -> None:
        source = self._source()
        target_path = self.tmp / "fifo-target.sqlite"
        target = self._connect(target_path)
        target_path.unlink()
        os.mkfifo(target_path)

        with self.assertRaisesRegex(LedgerError, PATH_FENCE_ERROR):
            source.backup(target)

        self.assertTrue(stat.S_ISFIFO(os.lstat(target_path).st_mode))

    def test_12_regular_temporary_target_backup_succeeds(self) -> None:
        source = self._source(rows=3)
        real_dir = self.tmp / "real-temp-dir"
        real_dir.mkdir()
        target = self._connect(real_dir / "valid-target.sqlite")

        source.backup(target)

        self.assertEqual(self._values(target), self._values(source))

    def test_13_memory_target_backup_succeeds(self) -> None:
        source = self._source(rows=3)
        target = self._connect(":memory:")

        source.backup(target)

        self.assertEqual(self._values(target), self._values(source))

    def test_14_missing_target_under_real_parent_is_allowed_without_creation(self) -> None:
        real_dir = self.tmp / "real-parent"
        real_dir.mkdir()
        missing = real_dir / "missing.sqlite"

        ledgerdb._validate_backup_target_path(missing)

        self.assertFalse(missing.exists())

    def test_15_missing_target_under_symlink_parent_is_refused_without_creation(self) -> None:
        outside = self.tmp / "outside-missing"
        outside.mkdir()
        parent_link = self.tmp / "missing-parent-link"
        parent_link.symlink_to(outside, target_is_directory=True)
        missing = parent_link / "missing.sqlite"

        with self.assertRaisesRegex(LedgerError, PATH_FENCE_ERROR):
            ledgerdb._validate_backup_target_path(missing)

        self.assertTrue(parent_link.is_symlink())
        self.assertFalse((outside / "missing.sqlite").exists())


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""ledgerdb 只读连接输入路径围栏：普通文件、父目录 nofollow、连接后复核。"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


import ledgerdb  # noqa: E402
from ledgerdb import (  # noqa: E402
    LedgerError,
    append_event,
    connect,
    count_events,
    init_db,
    load_policy,
)
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))

DEFAULT_ISOLATED_ROOT = (
    REPO.parent / "experiments" / "rigs" / "ledger-migration-rehearsal"
    / "final-audit" / "fix-tmp" / "A48"
)
ISOLATED_ROOT = Path(os.environ.get(
    "SIH_TEST_TMP_ROOT", DEFAULT_ISOLATED_ROOT,
)).expanduser().resolve()


class ReadOnlyPathFenceTests(unittest.TestCase):
    def setUp(self) -> None:
        ISOLATED_ROOT.mkdir(parents=True, exist_ok=True)
        env_patch = patch.dict(os.environ, {
            "SIH_LEDGER_DB": str(ISOLATED_ROOT / "ledger.sqlite"),
            "SIH_LEDGER_HOME": str(ISOLATED_ROOT),
            "HOME": str(ISOLATED_ROOT),
            "TMPDIR": str(ISOLATED_ROOT),
            "SIH_LEDGER_WRITE_AUTHORIZED": "1",
        })
        env_patch.start()
        self.addCleanup(env_patch.stop)
        tmp_ctx = tempfile.TemporaryDirectory(prefix="a48-", dir=ISOLATED_ROOT)
        self.addCleanup(tmp_ctx.cleanup)
        self.tmp = Path(tmp_ctx.name)
        self.db = self.tmp / "ledger.sqlite"
        self.legacy = self.tmp / "legacy.ndjson"
        self.legacy.write_text("", encoding="utf-8")
        self.policy_path = self.tmp / "policy.toml"
        self.policy_path.write_text(
            "[db]\n"
            'path_env = "SIH_LEDGER_DB"\n'
            f"default_path = {json.dumps(str(self.db))}\n"
            'journal_mode = "wal"\n'
            "busy_timeout_ms = 5000\n\n"
            "[chain]\n"
            'genesis = "GENESIS-LEDGER"\n'
            'algorithm = "sha256"\n\n'
            "[streams.gate]\n"
            f"legacy_path = {json.dumps(str(self.legacy))}\n"
            'kind_key = ""\n'
            'default_kind = "gate_run"\n'
            'entity_key = "commit"\n',
            encoding="utf-8",
        )
        self.policy = load_policy(self.policy_path)
        seed = connect(self.db, self.policy)
        try:
            init_db(seed)
            append_event(seed, "gate", "gate_run", "seed", {"seed": True},
                         ts="2026-12-06T00:00:00Z", policy=self.policy)
        finally:
            seed.close()

    def test_symlink_database_rejected(self) -> None:
        link = self.tmp / "ledger-link.sqlite"
        link.symlink_to(self.db)
        before = self.db.read_bytes()
        with self.assertRaisesRegex(LedgerError, "符号链接"):
            connect(link, self.policy, read_only=True)
        self.assertEqual(self.db.read_bytes(), before)

    def test_directory_database_rejected(self) -> None:
        with self.assertRaisesRegex(LedgerError, "不是普通文件"):
            connect(self.tmp, self.policy, read_only=True)

    def test_parent_directory_symlink_rejected(self) -> None:
        real_dir = self.tmp / "real"
        real_dir.mkdir()
        shutil.copyfile(self.db, real_dir / "ledger.sqlite")
        link_dir = self.tmp / "linked"
        link_dir.symlink_to(real_dir, target_is_directory=True)
        with self.assertRaisesRegex(LedgerError, "父目录"):
            connect(link_dir / "ledger.sqlite", self.policy, read_only=True)

    def test_fifo_database_rejected_without_blocking(self) -> None:
        fifo = self.tmp / "ledger.fifo"
        os.mkfifo(fifo)
        with self.assertRaisesRegex(LedgerError, "不是普通文件"):
            connect(fifo, self.policy, read_only=True)
        self.assertTrue(stat.S_ISFIFO(os.lstat(fifo).st_mode))

    def test_regular_read_only_connection_preserves_query_only(self) -> None:
        before = self.db.read_bytes()
        conn = connect(self.db, self.policy, read_only=True)
        try:
            self.assertEqual(conn.execute("PRAGMA query_only").fetchone()[0], 1)
            self.assertEqual(count_events(conn, "gate"), 1)
            with self.assertRaises(LedgerError):
                append_event(conn, "gate", "gate_run", "blocked", {"blocked": True},
                             policy=self.policy)
        finally:
            conn.close()
        self.assertEqual(self.db.read_bytes(), before)

    def test_missing_table_still_fails_closed_without_creation(self) -> None:
        empty = self.tmp / "empty.sqlite"
        empty.write_bytes(b"")
        conn = connect(empty, self.policy, read_only=True)
        try:
            with self.assertRaises(sqlite3.OperationalError):
                count_events(conn, "gate")
        finally:
            conn.close()
        self.assertEqual(empty.read_bytes(), b"")

    def test_post_connect_fstat_recheck_rejects_non_regular_file(self) -> None:
        real_fstat = os.fstat
        calls = 0

        def fstat_then_fifo(fd):
            nonlocal calls
            calls += 1
            if calls == 1:
                return real_fstat(fd)
            return SimpleNamespace(st_mode=stat.S_IFIFO)

        with patch.object(ledgerdb.os, "fstat", side_effect=fstat_then_fifo):
            with self.assertRaisesRegex(LedgerError, "连接后句柄"):
                connect(self.db, self.policy, read_only=True)
        self.assertEqual(calls, 2)


if __name__ == "__main__":
    unittest.main()

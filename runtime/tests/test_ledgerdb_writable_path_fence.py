#!/usr/bin/env python3
"""ledgerdb 可写连接路径围栏考题（test_ledgerdb_writable_path_fence）。

只验可写连接：既有目标必须是普通文件，父目录不得经符号链接逃逸，新库只许在
真实普通目录下创建；合法新库与已有库仍可正常追加。全部临时物与环境变量隔离在
final-audit/fix-tmp/A50/。
"""
from __future__ import annotations

import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


import ledgerdb  # noqa: E402
from ledgerdb import (  # noqa: E402
    LedgerError,
    append_event,
    connect,
    count_events,
    init_db,
    load_policy,
    verify_chain,
)
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))

DEFAULT_ISOLATED_ROOT = (
    REPO.parent / "experiments" / "rigs" / "ledger-migration-rehearsal"
    / "final-audit" / "fix-tmp" / "A50"
)
ISOLATED_ROOT = Path(os.environ.get(
    "SIH_TEST_TMP_ROOT", DEFAULT_ISOLATED_ROOT,
)).expanduser().resolve()
PATH_FENCE_ERROR = "可写库路径不安全"


class WritablePathFenceTests(unittest.TestCase):
    def setUp(self) -> None:
        ISOLATED_ROOT.mkdir(parents=True, exist_ok=True)
        tmp_ctx = tempfile.TemporaryDirectory(prefix="a50-", dir=ISOLATED_ROOT)
        self.addCleanup(tmp_ctx.cleanup)
        self.tmp = Path(tmp_ctx.name)
        home = self.tmp / "home"
        tmpdir = self.tmp / "tmp"
        home.mkdir()
        tmpdir.mkdir()
        env_patch = patch.dict(os.environ, {
            "SIH_LEDGER_DB": str(self.tmp / "env-ledger" / "ledger.sqlite"),
            "SIH_LEDGER_HOME": str(self.tmp / "ledger-home"),
            "HOME": str(home),
            "TMPDIR": str(tmpdir),
            "SIH_LEDGER_WRITE_AUTHORIZED": "1",
        }, clear=False)
        env_patch.start()
        self.addCleanup(env_patch.stop)

        self.default_db = self.tmp / "production" / "ledger.sqlite"
        self.legacy = self.tmp / "legacy.ndjson"
        self.legacy.write_text("", encoding="utf-8")
        self.policy_path = self.tmp / "policy.toml"
        self.policy_path.write_text(
            "[db]\n"
            'path_env = "SIH_LEDGER_DB"\n'
            f"default_path = {json.dumps(str(self.default_db))}\n"
            'journal_mode = "delete"\n'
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

    @staticmethod
    def _native_file(path: Path) -> bytes:
        """独立造一个普通 SQLite 文件，避免待测连接护栏参与夹具准备。"""
        conn = ledgerdb._NATIVE_CONNECT(str(path))
        try:
            conn.execute("CREATE TABLE marker(value TEXT)")
            conn.execute("INSERT INTO marker(value) VALUES ('unchanged')")
            conn.commit()
        finally:
            conn.close()
        return path.read_bytes()

    def test_symlink_target_refused_and_original_bytes_unchanged(self) -> None:
        original = self.tmp / "original.sqlite"
        before = self._native_file(original)
        link = self.tmp / "linked.sqlite"
        link.symlink_to(original)

        with self.assertRaisesRegex(LedgerError, PATH_FENCE_ERROR + ".*符号链接"):
            connect(link, self.policy)

        self.assertTrue(link.is_symlink())
        self.assertEqual(original.read_bytes(), before)

    def test_directory_target_refused(self) -> None:
        target = self.tmp / "directory.sqlite"
        target.mkdir()

        with self.assertRaisesRegex(LedgerError, PATH_FENCE_ERROR + ".*不是普通文件"):
            connect(target, self.policy)

        self.assertTrue(target.is_dir())
        self.assertEqual(list(target.iterdir()), [])

    def test_fifo_target_refused_without_opening_it(self) -> None:
        target = self.tmp / "fifo.sqlite"
        os.mkfifo(target)

        with self.assertRaisesRegex(LedgerError, PATH_FENCE_ERROR + ".*不是普通文件"):
            connect(target, self.policy)

        self.assertTrue(stat.S_ISFIFO(os.lstat(target).st_mode))

    def test_parent_directory_symlink_refused_and_outside_unchanged(self) -> None:
        outside = self.tmp / "outside"
        outside.mkdir()
        outside_db = outside / "ledger.sqlite"
        before = self._native_file(outside_db)
        parent_link = self.tmp / "parent-link"
        parent_link.symlink_to(outside, target_is_directory=True)

        with self.assertRaisesRegex(LedgerError, PATH_FENCE_ERROR + ".*父目录"):
            connect(parent_link / "ledger.sqlite", self.policy)

        self.assertTrue(parent_link.is_symlink())
        self.assertEqual(outside_db.read_bytes(), before)

    def test_new_database_under_symlink_parent_not_created(self) -> None:
        outside = self.tmp / "outside-new"
        outside.mkdir()
        parent_link = self.tmp / "new-parent-link"
        parent_link.symlink_to(outside, target_is_directory=True)

        with self.assertRaisesRegex(LedgerError, PATH_FENCE_ERROR + ".*父目录"):
            connect(parent_link / "new.sqlite", self.policy)

        self.assertFalse((outside / "new.sqlite").exists())

    def test_regular_new_database_passes_and_remains_writable(self) -> None:
        target = self.tmp / "real-parent" / "nested" / "new.sqlite"
        conn = connect(target, self.policy)
        try:
            self.assertTrue(stat.S_ISREG(os.lstat(target).st_mode))
            init_db(conn)
            append_event(conn, "gate", "gate_run", "new", {"new": True},
                         ts="2026-12-06T00:00:00Z", policy=self.policy)
            self.assertEqual(count_events(conn, "gate"), 1)
            self.assertEqual(verify_chain(conn, "gate", self.policy), [])
        finally:
            conn.close()

    def test_regular_existing_database_passes_and_preserves_rows(self) -> None:
        target = self.tmp / "existing.sqlite"
        first = connect(target, self.policy)
        try:
            init_db(first)
            append_event(first, "gate", "gate_run", "existing", {"existing": True},
                         ts="2026-12-06T00:00:01Z", policy=self.policy)
        finally:
            first.close()
        before = target.read_bytes()

        second = connect(target, self.policy)
        try:
            self.assertEqual(count_events(second, "gate"), 1)
            self.assertEqual(verify_chain(second, "gate", self.policy), [])
        finally:
            second.close()
        self.assertEqual(target.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()

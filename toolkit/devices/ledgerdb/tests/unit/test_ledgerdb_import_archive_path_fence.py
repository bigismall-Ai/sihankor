#!/usr/bin/env python3
"""import_archive 输入路径围栏：普通文件、逐级父目录 nofollow、读后复核。"""
from __future__ import annotations

import json
import os
import shutil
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
    connect,
    count_events,
    import_archive,
    init_db,
    iter_events,
    load_policy,
    verify_chain,
)
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))

DEFAULT_ISOLATED_ROOT = (
    REPO.parent / "experiments" / "rigs" / "ledger-migration-rehearsal"
    / "final-audit" / "fix-tmp" / "A45"
)
ISOLATED_ROOT = Path(os.environ.get(
    "SIH_TEST_TMP_ROOT", DEFAULT_ISOLATED_ROOT,
)).expanduser().resolve()
TS = "2026-12-06T00:00:00Z"


class ArchivePathFenceTests(unittest.TestCase):
    def setUp(self) -> None:
        ISOLATED_ROOT.mkdir(parents=True, exist_ok=True)
        env_patch = patch.dict(os.environ, {
            "SIH_LEDGER_DB": str(ISOLATED_ROOT / "ledger.sqlite"),
            "SIH_LEDGER_HOME": str(ISOLATED_ROOT),
            "HOME": str(ISOLATED_ROOT),
            "TMPDIR": str(ISOLATED_ROOT),
            "SIH_TEST_TMP_ROOT": str(ISOLATED_ROOT),
            "SIH_LEDGER_WRITE_AUTHORIZED": "1",
        })
        env_patch.start()
        self.addCleanup(env_patch.stop)
        tmp_ctx = tempfile.TemporaryDirectory(prefix="a45-", dir=ISOLATED_ROOT)
        self.addCleanup(tmp_ctx.cleanup)
        self.tmp = Path(tmp_ctx.name)
        self.db = self.tmp / "ledger.sqlite"
        self.policy_path = self.tmp / "policy.toml"
        self.legacy = self.tmp / "legacy.ndjson"
        self.legacy.write_text("", encoding="utf-8")
        self.archive = self.tmp / "archive.ndjson"
        self._write_valid_archive()
        self.policy_path.write_text(
            "[db]\n"
            'path_env = "SIH_LEDGER_DB"\n'
            f"default_path = {json.dumps(str(self.db))}\n"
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
        self.conn = connect(self.db, self.policy)
        self.addCleanup(self.conn.close)
        init_db(self.conn)

    def _write_valid_archive(self) -> None:
        payload = {"archive": True, "n": 1}
        payload_text = ledgerdb.canonical_json(payload)
        chain_row = {
            "stream": "gate",
            "kind": "gate_run",
            "entity_key": "archive-1",
            "payload": payload_text,
            "ts": TS,
            "origin": "archive",
            "legacy_line": None,
        }
        row = {
            "seq": 41,
            "ts": TS,
            "stream": "gate",
            "kind": "gate_run",
            "entity_key": "archive-1",
            "payload": payload,
            "prev_hash": "GENESIS-LEDGER",
            "hash": ledgerdb.compute_hash("GENESIS-LEDGER", chain_row, "sha256"),
            "origin": "archive",
            "legacy_line": None,
            "dedup_key": "archive:41",
            "recovery_generation": 3,
        }
        self.archive.write_text(ledgerdb.canonical_json(row) + "\n", encoding="utf-8")

    def assert_rejected_without_write(self, path: Path) -> None:
        before = ledgerdb._read_state(self.conn)
        with self.assertRaises(LedgerError):
            import_archive(self.conn, path, self.policy)
        self.assertEqual(count_events(self.conn), 0)
        self.assertEqual(ledgerdb._read_state(self.conn), before)

    def test_symlink_archive_rejected(self) -> None:
        link = self.tmp / "archive-link.ndjson"
        link.symlink_to(self.archive)
        self.assert_rejected_without_write(link)

    def test_directory_archive_rejected(self) -> None:
        directory = self.tmp / "archive-dir"
        directory.mkdir()
        self.assert_rejected_without_write(directory)

    def test_parent_directory_symlink_rejected(self) -> None:
        real_dir = self.tmp / "real"
        real_dir.mkdir()
        shutil.copyfile(self.archive, real_dir / "archive.ndjson")
        link_dir = self.tmp / "linked"
        link_dir.symlink_to(real_dir, target_is_directory=True)
        self.assert_rejected_without_write(link_dir / "archive.ndjson")

    def test_fifo_archive_rejected_without_blocking(self) -> None:
        fifo = self.tmp / "archive.fifo"
        os.mkfifo(fifo)
        self.assert_rejected_without_write(fifo)

    def test_regular_archive_imports_with_same_seq_generation_and_high_water(self) -> None:
        archive_before = self.archive.read_bytes()
        result = import_archive(self.conn, self.archive, self.policy)
        self.assertEqual(
            (result["lines"], result["imported"], result["max_seq"],
             result["current_generation"], result["seq_high_water"]),
            (1, 1, 41, 3, 41),
        )
        rows = list(iter_events(self.conn, "gate", include_generation=True))
        self.assertEqual(len(rows), 1)
        self.assertEqual(
            (rows[0]["seq"], rows[0]["recovery_generation"], rows[0]["event_uid"]),
            (41, 3, "g3:s41"),
        )
        self.assertEqual(rows[0]["payload"], {"archive": True, "n": 1})
        self.assertEqual(verify_chain(self.conn, "gate", self.policy), [])
        self.assertEqual(self.archive.read_bytes(), archive_before)

    def test_post_read_type_recheck_rejects(self) -> None:
        real_fstat = os.fstat
        calls = 0

        def fstat_then_fifo(fd):
            nonlocal calls
            calls += 1
            if calls == 1:
                return real_fstat(fd)
            return SimpleNamespace(st_mode=stat.S_IFIFO)

        with patch.object(ledgerdb.os, "fstat", side_effect=fstat_then_fifo):
            self.assert_rejected_without_write(self.archive)
        self.assertEqual(calls, 2)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""import_legacy 输入路径围栏：普通文件、逐级父目录 nofollow、读后复核。"""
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
from ledgerdb import LedgerError, connect, count_events, import_legacy, init_db, load_policy  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))

DEFAULT_ISOLATED_ROOT = (
    REPO.parent / "experiments" / "rigs" / "ledger-migration-rehearsal"
    / "final-audit" / "fix-tmp" / "A42"
)
ISOLATED_ROOT = Path(os.environ.get(
    "SIH_TEST_TMP_ROOT", DEFAULT_ISOLATED_ROOT,
)).expanduser().resolve()


class LegacyPathFenceTests(unittest.TestCase):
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
        self.tmp = Path(tempfile.mkdtemp(prefix="a42-", dir=ISOLATED_ROOT))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.db = self.tmp / "ledger.sqlite"
        self.policy_path = self.tmp / "policy.toml"
        self.legacy = self.tmp / "legacy.ndjson"
        self.legacy.write_text(json.dumps({"commit": "abc"}) + "\n", encoding="utf-8")
        self.policy_path.write_text(
            "[db]\n"
            'path_env = "SIH_LEDGER_DB"\n'
            f'default_path = "{self.db}"\n'
            'journal_mode = "wal"\n'
            "busy_timeout_ms = 5000\n\n"
            "[chain]\n"
            'genesis = "GENESIS-LEDGER"\n'
            'algorithm = "sha256"\n\n'
            "[streams.gate]\n"
            f'legacy_path = "{self.legacy}"\n'
            'kind_key = ""\n'
            'default_kind = "gate_run"\n'
            'entity_key = "commit"\n',
            encoding="utf-8",
        )
        self.policy = load_policy(self.policy_path)
        self.conn = connect(self.db, self.policy)
        self.addCleanup(self.conn.close)
        init_db(self.conn)

    def assert_rejected_without_write(self, path: Path) -> None:
        with self.assertRaises(LedgerError):
            import_legacy(self.conn, "gate", path, self.policy)
        self.assertEqual(count_events(self.conn, "gate"), 0)

    def test_symlink_input_rejected(self) -> None:
        link = self.tmp / "link.ndjson"
        link.symlink_to(self.legacy)
        self.assert_rejected_without_write(link)

    def test_directory_input_rejected(self) -> None:
        self.assert_rejected_without_write(self.tmp)

    def test_parent_directory_symlink_rejected(self) -> None:
        real_dir = self.tmp / "real"
        real_dir.mkdir()
        shutil.copyfile(self.legacy, real_dir / "legacy.ndjson")
        link_dir = self.tmp / "linked"
        link_dir.symlink_to(real_dir, target_is_directory=True)
        self.assert_rejected_without_write(link_dir / "legacy.ndjson")

    def test_fifo_input_rejected_without_blocking(self) -> None:
        fifo = self.tmp / "legacy.fifo"
        os.mkfifo(fifo)
        self.assert_rejected_without_write(fifo)

    def test_regular_input_imports_and_reuses(self) -> None:
        first = import_legacy(self.conn, "gate", self.legacy, self.policy)
        second = import_legacy(self.conn, "gate", self.legacy, self.policy)
        self.assertEqual((first["imported"], first["reused"], first["lines"]), (1, 0, 1))
        self.assertEqual((second["imported"], second["reused"], second["total"]), (0, 1, 1))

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
            self.assert_rejected_without_write(self.legacy)
        self.assertEqual(calls, 2)


if __name__ == "__main__":
    unittest.main()

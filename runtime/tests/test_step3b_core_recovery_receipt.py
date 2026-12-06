#!/usr/bin/env python3
"""Committed switch faults halt conservatively without losing commit evidence."""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
WORKSPACE = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "py"))

import governance_recovery.protocol as rp  # noqa: E402
from governance_recovery import markers  # noqa: E402
from tests import test_step3b_core_w4 as w4  # noqa: E402


FIX_TMP = (
    WORKSPACE
    / "experiments"
    / "rigs"
    / "redesign-2026-12-05"
    / "fix-tmp"
    / "R14-hygiene"
    / "test_step3b_core_recovery_receipt.py"
)


class Step3BCoreRecoveryReceiptTests(unittest.TestCase):
    def setUp(self) -> None:
        root = Path(
            os.environ.get(
                "SIH_LEDGER_HOME",
                str(FIX_TMP / "A-F1"),
            )
        )
        root.mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(prefix="core-receipt-", dir=root)
        self.addCleanup(self.tmp.cleanup)
        self.fixture = w4.Step3BCoreW4RecoveryTests()
        self.fixture.tmp = self.tmp
        self.fixture.root = Path(self.tmp.name)
        source = self.fixture.root / "generations" / "g0"
        for relative in ("pages", "index", "locks", "markers"):
            (source / relative).mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(source / "main.db")
        conn.execute("CREATE TABLE governance (id INTEGER PRIMARY KEY, value TEXT)")
        conn.execute("INSERT INTO governance(value) VALUES ('kept')")
        conn.commit()
        conn.close()
        (source / "pages" / "p1.ndjson").write_text(
            json.dumps({"page_id": "p1", "parents": [], "value": "kept"}) + "\n",
            encoding="utf-8",
        )
        conn = sqlite3.connect(source / "index" / "index.db")
        conn.execute("CREATE TABLE projection (id INTEGER PRIMARY KEY)")
        conn.commit()
        conn.close()
        (source / "locks" / "lock.json").write_text(
            json.dumps({"state": "released", "holder": None}) + "\n",
            encoding="utf-8",
        )
        (source / "markers" / "old.ndjson").write_text(
            json.dumps({"seq": 1, "state": "OLD", "actor": "archive"}) + "\n",
            encoding="utf-8",
        )
        (self.fixture.root / "ACTIVE").write_text(
            "generations/g0\n", encoding="utf-8"
        )
        self.old_scene = {
            path.relative_to(source): path.read_bytes()
            for path in source.rglob("*")
            if path.is_file()
        }

    def assert_committed_receipt(self, result) -> None:
        self.assertFalse(result.ok)
        self.assertEqual(result.state, rp.HALTED)
        self.assertTrue(result.committed)
        self.assertFalse(result.uncertain)
        self.assertEqual(result.active, "generations/r1-candidate")
        self.assertEqual(result.marker_head, 7)
        self.assertEqual(rp.read_active(self.fixture.root), result.active)
        records, errors = markers.load_markers(self.fixture.root, "r1")
        self.assertFalse(errors)
        self.assertEqual(
            [record["state"] for record in records[-2:]],
            [rp.SWITCH_COMMITTED, rp.HALTED],
        )
        source = self.fixture.root / "generations" / "g0"
        self.assertEqual(
            {
                path.relative_to(source): path.read_bytes()
                for path in source.rglob("*")
                if path.is_file()
            },
            self.old_scene,
        )

    def test_switch_receipt_after_post_write_marker_exception(self) -> None:
        protocol = self.fixture.advance_to_auth()
        original = rp.append_marker

        def fail_after_commit(*args, **kwargs):
            marker = original(*args, **kwargs)
            state = args[2] if len(args) > 2 else kwargs.get("state")
            if state == rp.SWITCH_COMMITTED:
                raise OSError("injected post-write failure")
            return marker

        with patch.object(rp, "append_marker", side_effect=fail_after_commit):
            result = protocol.switch("r1")
        self.assert_committed_receipt(result)

    def test_switch_receipt_after_committed_marker_readback_failure(self) -> None:
        protocol = self.fixture.advance_to_auth()
        original_write = markers.os.write
        original_open = Path.open
        committed_written = False
        readback_failed = False

        def write_then_mark(fd, payload):
            nonlocal committed_written
            written = original_write(fd, payload)
            if b"SWITCH_COMMITTED" in payload:
                committed_written = True
            return written

        def fail_committed_readback(path, *args, **kwargs):
            nonlocal readback_failed
            if (
                committed_written
                and not readback_failed
                and path.name == "r1.ndjson"
                and args
                and "r" in args[0]
            ):
                readback_failed = True
                raise OSError("injected marker read-back failure")
            return original_open(path, *args, **kwargs)

        with patch.object(markers.os, "write", side_effect=write_then_mark), patch.object(
            Path, "open", new=fail_committed_readback
        ):
            result = protocol.switch("r1")
        self.assert_committed_receipt(result)


if __name__ == "__main__":
    unittest.main()

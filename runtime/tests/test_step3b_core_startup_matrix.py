#!/usr/bin/env python3
"""R20 startup matrix regressions for the governance ledger."""
from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
WORKSPACE = Path(__file__).resolve().parents[3]
PY_DIR = REPO / "py"
for path in (REPO, PY_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from _shared_lock import shared_test_lock  # noqa: E402
from governance_ledger import AppendRequest, Ledger, LedgerError  # noqa: E402
from governance_ledger.store import SCHEMA as V1_SCHEMA  # noqa: E402


ISOLATED_ROOT = Path(
    os.environ.get(
        "SIH_LEDGER_HOME",
        str(
            WORKSPACE
            / "experiments"
            / "rigs"
            / "redesign-2026-12-05"
            / "fix-tmp"
            / "A-R3-r20"
        ),
    )
)


class Step3BCoreStartupMatrixTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        ISOLATED_ROOT.mkdir(parents=True, exist_ok=True)
        cls._lock_cm = shared_test_lock()
        cls._lock_cm.__enter__()
        cls.addClassCleanup(cls._lock_cm.__exit__, None, None, None)

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="startup-matrix-", dir=ISOLATED_ROOT)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.db = self.root / "ledger.sqlite"

    def make_v1(self, *, add_step3b_columns: bool = False) -> None:
        conn = sqlite3.connect(self.db)
        try:
            conn.executescript(V1_SCHEMA)
            conn.execute("PRAGMA user_version = 1")
            conn.execute(
                """
                INSERT INTO events (
                    stream, seq, op_id, actor, device, auth_ref,
                    expected_version, content, content_type, parents, class,
                    time, object_key, state, external, target_op_id
                ) VALUES (
                    'stream-A', 1, 'op-1', 'actor-A', 'device-A', NULL,
                    NULL, X'7061796c6f6164', 'bytes', '[]', 'synthetic',
                    '2026-12-06T00:00:00Z', NULL, 'COMMITTED', 0, NULL
                )
                """
            )
            if add_step3b_columns:
                conn.execute(
                    "ALTER TABLE events ADD COLUMN event_type TEXT NOT NULL "
                    "DEFAULT 'legacy.append'"
                )
                conn.execute("ALTER TABLE events ADD COLUMN local_seq INTEGER")
                conn.execute(
                    "CREATE UNIQUE INDEX idx_governance_events_local_seq "
                    "ON events(local_seq)"
                )
            conn.commit()
        finally:
            conn.close()

    def snapshot(self) -> tuple[object, ...]:
        conn = sqlite3.connect(self.db)
        try:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            schema = conn.execute(
                "SELECT type, name, tbl_name, sql FROM sqlite_master "
                "ORDER BY type, name, tbl_name"
            ).fetchall()
            events = conn.execute("SELECT * FROM events ORDER BY id").fetchall()
            return version, schema, events
        finally:
            conn.close()

    def open_empty_v3(self, writer_id: str = "device-A") -> Ledger:
        ledger = Ledger(self.db, writer_id=writer_id, stream_id="stream-A")
        self.addCleanup(ledger.close)
        return ledger

    def append_external(self, ledger: Ledger) -> None:
        result = ledger.append(
            AppendRequest(
                op_id="external-1",
                actor="actor-A",
                content=b"payload",
                device="device-A",
                stream="stream-A",
                event_class="quarantine",
                event_type="test.external",
                state="APPLYING",
                external=True,
                time="2026-12-06T00:00:00Z",
            )
        )
        self.assertTrue(result.created, result.reason_code)

    def test_v1_startup_requires_explicit_migration_without_writes(self) -> None:
        self.make_v1()
        before = self.snapshot()

        with self.assertRaises(LedgerError) as caught:
            Ledger(self.db, writer_id="device-A", stream_id="stream-A")

        self.assertIn("schema_upgrade_required", str(caught.exception))
        self.assertEqual(self.snapshot(), before)

    def test_v1_with_step3b_columns_startup_requires_explicit_migration_without_writes(self) -> None:
        self.make_v1(add_step3b_columns=True)
        before = self.snapshot()

        with self.assertRaises(LedgerError) as caught:
            Ledger(self.db, writer_id="device-A", stream_id="stream-A")

        self.assertIn("schema_upgrade_required", str(caught.exception))
        self.assertEqual(self.snapshot(), before)

    def test_empty_startup_initializes_v3_and_device_bind(self) -> None:
        self.db.touch()

        ledger = self.open_empty_v3()

        conn = sqlite3.connect(self.db)
        conn.row_factory = sqlite3.Row
        try:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 3)
            event_info = {
                row["name"]: row for row in conn.execute("PRAGMA table_info(events)")
            }
            self.assertEqual(event_info["event_type"]["notnull"], 1)
            self.assertIsNone(event_info["event_type"]["dflt_value"])
            control = conn.execute("SELECT * FROM ledger_control").fetchone()
            self.assertEqual(control["control_seq"], 1)
            self.assertEqual(control["action"], "device_bind")
            self.assertEqual(control["device_id"], "device-A")
            self.assertEqual(control["event_head_id"], 0)
            self.assertEqual(control["state_after"], "active")
        finally:
            conn.close()
        self.assertEqual(ledger.integrity(), [])

    def test_version_zero_with_tables_is_rejected_without_writes(self) -> None:
        self.make_v1()
        conn = sqlite3.connect(self.db)
        conn.execute("PRAGMA user_version = 0")
        conn.close()
        before = self.snapshot()

        with self.assertRaises(LedgerError) as caught:
            Ledger(self.db, writer_id="device-A", stream_id="stream-A")

        self.assertIn("ABNORMAL_VERSION_ZERO", str(caught.exception))
        self.assertEqual(self.snapshot(), before)

    def test_future_version_is_rejected_without_writes(self) -> None:
        self.make_v1()
        conn = sqlite3.connect(self.db)
        conn.execute("PRAGMA user_version = 4")
        conn.close()
        before = self.snapshot()

        with self.assertRaises(LedgerError) as caught:
            Ledger(self.db, writer_id="device-A", stream_id="stream-A")

        self.assertIn("unsupported_user_version", str(caught.exception))
        self.assertEqual(self.snapshot(), before)

    def test_v3_writer_mismatch_fails_before_recovery(self) -> None:
        ledger = self.open_empty_v3()
        self.append_external(ledger)
        ledger.close()
        before = self.snapshot()

        with self.assertRaises(LedgerError) as caught:
            Ledger(self.db, writer_id="device-B", stream_id="stream-A")

        self.assertIn("writer_id", str(caught.exception))
        self.assertEqual(self.snapshot(), before)

    def test_v3_matching_writer_recovers_once(self) -> None:
        ledger = self.open_empty_v3()
        self.append_external(ledger)
        ledger.close()

        reopened = Ledger(self.db, writer_id="device-A", stream_id="stream-A")
        self.addCleanup(reopened.close)

        self.assertEqual(reopened.external_state("external-1"), "UNKNOWN")
        conn = sqlite3.connect(self.db)
        try:
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM events").fetchone()[0], 2
            )
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()

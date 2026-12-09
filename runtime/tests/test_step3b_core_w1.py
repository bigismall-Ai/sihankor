#!/usr/bin/env python3
"""W1 step3B core-ledger field and transaction tests (scratch DBs only)."""
from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[3]

from _shared_lock import shared_test_lock  # noqa: E402
from governance_ledger import AppendRequest, Ledger, LedgerError  # noqa: E402
from governance_ledger.contracts import (  # noqa: E402
    DEFAULT_EVENT_TYPE,
    EXTERNAL_RESOLUTION_EVENT_TYPE,
    coerce_request,
)
from governance_ledger.store import SCHEMA, connect  # noqa: E402
from governance_replica.freeze import LedgerControlLedger  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
PY_DIR = PATHS.get("toolkit_devices")


FIX_TMP = (
    WORKSPACE
    / "experiments"
    / "rigs"
    / "redesign-2026-12-05"
    / "fix-tmp"
    / "A-R3-r20-align"
    / "test_step3b_core_w1.py"
)


class Step3BCoreW1Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._lock_cm = shared_test_lock()
        cls._lock_cm.__enter__()
        cls.addClassCleanup(cls._lock_cm.__exit__, None, None, None)

    def setUp(self) -> None:
        root = Path(
            os.environ.get(
                "SIH_LEDGER_HOME",
                str(FIX_TMP / "W1"),
            )
        )
        root.mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(prefix="core-w1-", dir=root)
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "ledger.sqlite"
        self.ledger = Ledger(self.db, writer_id="device-A", stream_id="stream-A")
        self.addCleanup(self.ledger.close)

    def request(self, op_id: str, **extra):
        value = {"op_id": op_id, "actor": "actor-A", "content": {"op": op_id}}
        value.update(extra)
        return value

    def test_request_event_type_explicit_default_and_mapping(self) -> None:
        legacy = AppendRequest(op_id="legacy", actor="actor-A", content=b"x")
        explicit = AppendRequest(
            op_id="explicit", actor="actor-A", content=b"x", event_type="test.event"
        )
        mapped = coerce_request(self.request("mapped", event_type="test.mapped"))
        self.assertEqual(legacy.event_type, DEFAULT_EVENT_TYPE)
        self.assertEqual(explicit.event_type, "test.event")
        self.assertEqual(mapped.event_type, "test.mapped")

    def test_event_type_and_device_ids_are_stable_across_reads_and_replay(self) -> None:
        first = self.ledger.append(self.request("one", event_type="test.one"))
        second = self.ledger.append(
            self.request("two", event_type="test.two", stream="stream-B")
        )
        replay = self.ledger.append(self.request("one", event_type="test.one"))
        self.assertTrue(first.created)
        self.assertEqual(
            (first.event.event_type, first.event.events_id, first.event.local_seq),
            ("test.one", 1, 1),
        )
        self.assertEqual(
            (second.event.event_type, second.event.events_id, second.event.local_seq),
            ("test.two", 2, 2),
        )
        self.assertEqual((second.event.stream, second.event.seq), ("stream-B", 1))
        self.assertFalse(replay.created)
        self.assertEqual(replay.event, first.event)
        self.assertEqual(self.ledger.read(), [first.event, second.event])
        self.assertEqual(self.ledger.read(stream="stream-B"), [second.event])

    def test_legacy_request_gets_explicit_stable_default_type(self) -> None:
        result = self.ledger.append(self.request("legacy"))
        self.assertTrue(result.created)
        self.assertEqual(result.event.event_type, DEFAULT_EVENT_TYPE)
        self.assertEqual(self.ledger.read()[0].event_type, DEFAULT_EVENT_TYPE)

    def test_invalid_or_reused_event_type_is_rejected_without_consuming_ids(self) -> None:
        invalid = self.ledger.append(self.request("bad", event_type=""))
        self.assertEqual(invalid.reason_code, "invalid_request")
        first = self.ledger.append(self.request("same", event_type="test.first"))
        reused = self.ledger.append(self.request("same", event_type="test.other"))
        self.assertEqual(reused.reason_code, "op_id_reuse")
        second = self.ledger.append(self.request("next", event_type="test.next"))
        self.assertEqual((first.event.local_seq, second.event.local_seq), (1, 2))

    def test_transaction_commits_business_and_caller_rows_together(self) -> None:
        with self.ledger.transaction() as conn:
            self.assertTrue(conn.in_transaction)
            conn.execute("CREATE TABLE auth_consumption (op_id TEXT PRIMARY KEY)")
            conn.execute("INSERT INTO auth_consumption VALUES ('atomic')")
            result = self.ledger.append(self.request("atomic", event_type="test.atomic"))
            self.assertTrue(result.created)
            self.assertEqual(self.ledger.read()[0].op_id, "atomic")
        self.assertEqual([event.op_id for event in self.ledger.read()], ["atomic"])
        check = self.ledger.connect_readonly()
        try:
            self.assertEqual(
                check.execute("SELECT COUNT(*) FROM auth_consumption").fetchone()[0], 1
            )
        finally:
            check.close()

    def test_transaction_rolls_back_business_and_caller_rows_together(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "abort"):
            with self.ledger.transaction() as conn:
                conn.execute("CREATE TABLE auth_consumption (op_id TEXT PRIMARY KEY)")
                conn.execute("INSERT INTO auth_consumption VALUES ('atomic')")
                self.ledger.append(self.request("rolled-back", event_type="test.rollback"))
                raise RuntimeError("abort")
        self.assertEqual(self.ledger.read(), [])
        self.assertEqual(self.ledger.integrity(), [])

    def test_nested_transaction_uses_savepoint(self) -> None:
        with self.ledger.transaction():
            self.ledger.append(self.request("outer", event_type="test.outer"))
            with self.assertRaisesRegex(RuntimeError, "inner-abort"):
                with self.ledger.transaction():
                    self.ledger.append(self.request("inner", event_type="test.inner"))
                    raise RuntimeError("inner-abort")
        self.assertEqual([event.op_id for event in self.ledger.read()], ["outer"])
        self.assertEqual(self.ledger.read()[0].local_seq, 1)

    def test_v1_database_requires_explicit_migration_without_writes(self) -> None:
        self.ledger.close()
        v1_db = Path(self.tmp.name) / "v1.sqlite"
        conn = connect(v1_db)
        try:
            conn.executescript(SCHEMA)
            conn.execute("PRAGMA user_version = 1")
            conn.execute(
                """
                INSERT INTO events (
                    stream, seq, op_id, actor, device, content, content_type,
                    parents, class, time, state
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "stream-A",
                    1,
                    "old-row",
                    "actor-A",
                    "device-A",
                    b"{}",
                    "json",
                    "[]",
                    "synthetic",
                    "2026-12-06T00:00:00Z",
                    "COMMITTED",
                ),
            )
            before = (
                conn.execute("PRAGMA user_version").fetchone()[0],
                [
                    tuple(row)
                    for row in conn.execute(
                        "SELECT type, name, tbl_name, sql FROM sqlite_master "
                        "ORDER BY type, name, tbl_name"
                    ).fetchall()
                ],
                [
                    tuple(row)
                    for row in conn.execute("SELECT * FROM events ORDER BY id").fetchall()
                ],
            )
        finally:
            conn.close()

        with self.assertRaisesRegex(LedgerError, "schema_upgrade_required"):
            Ledger(v1_db, writer_id="device-A", stream_id="stream-A")

        check = sqlite3.connect(v1_db.as_uri() + "?mode=ro", uri=True)
        try:
            after = (
                check.execute("PRAGMA user_version").fetchone()[0],
                check.execute(
                    "SELECT type, name, tbl_name, sql FROM sqlite_master "
                    "ORDER BY type, name, tbl_name"
                ).fetchall(),
                check.execute("SELECT * FROM events ORDER BY id").fetchall(),
            )
        finally:
            check.close()
        self.assertEqual(after, before)

    def test_control_user_version_survives_ledger_reopen(self) -> None:
        LedgerControlLedger(self.ledger)
        self.ledger.close()
        reopened = Ledger(self.db, writer_id="device-A", stream_id="stream-A")
        self.addCleanup(reopened.close)
        conn = reopened.connect_readonly()
        try:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 3)
            controls = conn.execute(
                "SELECT control_seq, action, device_id FROM ledger_control "
                "ORDER BY control_seq"
            ).fetchall()
            self.assertEqual(
                [tuple(row) for row in controls],
                [(1, "device_bind", "device-A")],
            )
        finally:
            conn.close()
        LedgerControlLedger(reopened)
        conn = reopened.connect_readonly()
        try:
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM ledger_control").fetchone()[0], 1
            )
        finally:
            conn.close()

    def test_empty_v1_database_requires_explicit_migration(self) -> None:
        self.ledger.close()
        v1_db = Path(self.tmp.name) / "empty-v1.sqlite"
        conn = connect(v1_db)
        try:
            conn.executescript(SCHEMA)
            conn.execute("PRAGMA user_version = 1")
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 1)
            before = [
                tuple(row)
                for row in conn.execute(
                    "SELECT type, name, tbl_name, sql FROM sqlite_master "
                    "ORDER BY type, name, tbl_name"
                ).fetchall()
            ]
        finally:
            conn.close()

        with self.assertRaisesRegex(LedgerError, "schema_upgrade_required"):
            Ledger(v1_db, writer_id="device-A", stream_id="stream-A")

        check = sqlite3.connect(v1_db.as_uri() + "?mode=ro", uri=True)
        try:
            self.assertEqual(check.execute("PRAGMA user_version").fetchone()[0], 1)
            self.assertEqual(
                check.execute(
                    "SELECT type, name, tbl_name, sql FROM sqlite_master "
                    "ORDER BY type, name, tbl_name"
                ).fetchall(),
                before,
            )
            self.assertIsNone(
                check.execute(
                    "SELECT 1 FROM sqlite_master "
                    "WHERE type='table' AND name='ledger_control'"
                ).fetchone()
            )
        finally:
            check.close()

    def test_newer_user_version_is_rejected_without_writes(self) -> None:
        self.ledger.close()
        conn = connect(self.db)
        try:
            conn.execute("PRAGMA user_version = 4")
            before = [
                tuple(row)
                for row in conn.execute(
                    "SELECT type, name, tbl_name, sql FROM sqlite_master "
                    "ORDER BY type, name, tbl_name"
                ).fetchall()
            ]
        finally:
            conn.close()

        with self.assertRaisesRegex(LedgerError, "unsupported_user_version"):
            Ledger(self.db, writer_id="device-A", stream_id="stream-A")

        check = sqlite3.connect(self.db.as_uri() + "?mode=ro", uri=True)
        try:
            self.assertEqual(check.execute("PRAGMA user_version").fetchone()[0], 4)
            self.assertEqual(
                check.execute(
                    "SELECT type, name, tbl_name, sql FROM sqlite_master "
                    "ORDER BY type, name, tbl_name"
                ).fetchall(),
                before,
            )
        finally:
            check.close()

    def test_external_resolution_has_explicit_type_and_stable_ids(self) -> None:
        self.ledger.append(
            self.request(
                "external",
                event_type="test.external",
                external=True,
                state="APPLYING",
            )
        )
        resolved = self.ledger.resolve_external("external", "ABORTED", auth_ref="grant-1")
        self.assertTrue(resolved.created)
        self.assertEqual(resolved.event.event_type, EXTERNAL_RESOLUTION_EVENT_TYPE)
        self.assertEqual((resolved.event.events_id, resolved.event.local_seq), (2, 2))
        self.assertEqual(self.ledger.read()[-1], resolved.event)

    def test_preview_is_read_only_and_does_not_reserve_local_seq(self) -> None:
        self.assertEqual(
            self.ledger.preview_next_ref("stream-A"),
            {"device_id": "device-A", "local_seq": 1},
        )
        self.assertEqual(self.ledger.preview_next_ref("stream-A", offset=2)["local_seq"], 3)
        self.assertEqual(self.ledger.read(), [])
        appended = self.ledger.append(self.request("one", event_type="test.one"))
        self.assertEqual(appended.event.local_seq, 1)


if __name__ == "__main__":
    unittest.main()

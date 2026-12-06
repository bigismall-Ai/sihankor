#!/usr/bin/env python3
"""A-R2: six runtime control writes share one I1 database, lock, and transaction."""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

REPO = Path(__file__).resolve().parents[2]
WORKSPACE = Path(__file__).resolve().parents[3]
PY_DIR = REPO / "py"
for path in (REPO, PY_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
TEST_DIR = Path(__file__).resolve().parent
if str(TEST_DIR) not in sys.path:
    sys.path.insert(0, str(TEST_DIR))

from _shared_lock import shared_test_lock  # noqa: E402
from governance_auth.contracts import PersistentGrantStore  # noqa: E402
from governance_integration.contracts import PRODUCTION_UNFREEZE_ENABLED  # noqa: E402
from governance_ledger import Ledger  # noqa: E402
from governance_ledger.contracts import WriterLocked  # noqa: E402
from governance_replica.freeze import CHECKPOINT_SCOPE, LedgerControlLedger  # noqa: E402


FIX_TMP = (
    WORKSPACE
    / "experiments"
    / "rigs"
    / "redesign-2026-12-05"
    / "fix-tmp"
    / "R14-hygiene"
    / "test_step3b_core_a_r2.py"
)
CASE_ROOT = FIX_TMP / "A-R2"
TRIGGER_CASE_ROOT = FIX_TMP / "A-R2-trigger"


class TrackingLedger(Ledger):
    """Real Ledger with observations only; no substitute transaction or lock."""

    def __init__(self, path: Path, *, writer_id: str, stream_id: str) -> None:
        self.transaction_connections: list[int] = []
        self.transaction_databases: list[str] = []
        self.lock_fds: list[int] = []
        super().__init__(path, writer_id=writer_id, stream_id=stream_id)

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        if self._lock_fd is None:
            raise AssertionError("control transaction started without the writer lock")
        self.lock_fds.append(self._lock_fd)
        with super().transaction() as conn:
            self.transaction_connections.append(id(conn))
            row = conn.execute("PRAGMA database_list").fetchone()
            self.transaction_databases.append(str(Path(row["file"]).resolve()))
            yield conn


@dataclass(frozen=True)
class ControlRecord:
    control_ref: Any
    device_id: str
    operation_id: str
    attempt: int
    actor: str | None = None
    reason: str | None = None
    reason_code: str = "a-r2"

    @property
    def canonical_bytes(self) -> bytes:
        return json.dumps(
            {
                "control_ref": {
                    "copy_id": self.control_ref.copy_id,
                    "source_id": self.control_ref.source_id,
                    "local_id": self.control_ref.local_id,
                },
                "device_id": self.device_id,
                "operation_id": self.operation_id,
                "attempt": self.attempt,
                "actor": self.actor,
                "reason": self.reason,
                "reason_code": self.reason_code,
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")


class Step3BCoreAR2Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        CASE_ROOT.mkdir(parents=True, exist_ok=True)
        cls._lock_cm = shared_test_lock()
        cls._lock_cm.__enter__()
        cls.addClassCleanup(cls._lock_cm.__exit__, None, None, None)

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="case-", dir=CASE_ROOT)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.db = self.root / "ledger.sqlite"
        self.ledger = TrackingLedger(
            self.db, writer_id="device-A", stream_id="stream-A"
        )
        self.addCleanup(self.ledger.close)
        self.control = LedgerControlLedger(self.ledger)
        self.store = PersistentGrantStore(ledger=self.ledger)
        self.addCleanup(self.store.close)
        self._reset_observations()

    def _reset_observations(self) -> None:
        self.ledger.transaction_connections.clear()
        self.ledger.transaction_databases.clear()
        self.ledger.lock_fds.clear()

    def _assert_shared_write_discipline(self) -> None:
        self.assertEqual(len(self.ledger.transaction_connections), 1)
        self.assertEqual(len(self.ledger.transaction_databases), 1)
        self.assertEqual(self.ledger.transaction_databases, [str(self.db.resolve())])
        self.assertEqual(len(self.ledger.lock_fds), 1)
        self.assertIsNotNone(self.ledger._lock_fd)
        self.assertEqual(self.ledger.lock_fds, [self.ledger._lock_fd])

    def _assert_rollback(self, action: str, control_id: str) -> None:
        conn = self.ledger.connect_readonly()
        try:
            self.assertEqual(
                conn.execute(
                    "SELECT COUNT(*) FROM ledger_control WHERE action = ? AND control_id = ?",
                    (action, control_id),
                ).fetchone()[0],
                0,
            )
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM events").fetchone()[0], 0)
        finally:
            conn.close()

    def _control_request(
        self,
        control_id: str,
        action: str,
        *,
        authorization_ref: str | None = None,
    ) -> dict[str, object]:
        return {
            "schema_version": "ledger-control-request/v1",
            "control_id": control_id,
            "device_id": "device-A",
            "action": action,
            "actor": "a-r2-test",
            "reason": "a-r2 transaction probe",
            "authorization_ref": authorization_ref,
            "event_refs": [],
            "decision_slots": [],
            "scope": None,
            "through_local_seq": None,
            "inventory_ref": None,
            "checkpoint_ref": None,
        }

    def _checkpoint(self, local_id: str = "cp-a-r2") -> dict[str, object]:
        return {
            "checkpoint_ref": {
                "copy_id": "copy-A",
                "source_id": "device-A",
                "local_id": local_id,
            },
            "device_id": "device-A",
            "scope": CHECKPOINT_SCOPE,
            "through_local_seq": 0,
            "inventory_ref": {
                "copy_id": "copy-A",
                "source_id": "device-A",
                "local_id": "inventory-a-r2",
            },
        }

    def _record(self, kind: str, operation_id: str = "op-a-r2") -> ControlRecord:
        return ControlRecord(
            control_ref=type(
                "Ref",
                (),
                {
                    "copy_id": "copy-A",
                    "source_id": "device-A",
                    "local_id": f"{kind}:{operation_id}",
                },
            )(),
            device_id="device-A",
            operation_id=operation_id,
            attempt=1,
        )

    def _assert_writer_lock_excludes_second_writer(self) -> None:
        with self.assertRaises(WriterLocked):
            Ledger(self.db, writer_id="device-A", stream_id="stream-A")

    def test_freeze_uses_shared_database_writer_lock_and_transaction(self) -> None:
        request = self._control_request("freeze-a-r2", "freeze")
        with self.assertRaisesRegex(RuntimeError, "rollback-a-r2"):
            with self.ledger.transaction() as conn:
                self._reset_observations()
                self._assert_writer_lock_excludes_second_writer()
                receipt = self.control.append_control(request)
                self.assertTrue(receipt["accepted"])
                self.assertEqual(
                    conn.execute(
                        "SELECT state_after FROM ledger_control WHERE control_id = ?",
                        ("freeze-a-r2",),
                    ).fetchone()[0],
                    "frozen",
                )
                self._assert_shared_write_discipline()
                raise RuntimeError("rollback-a-r2")
        self._assert_rollback("freeze", "freeze-a-r2")
        self.assertEqual(self.control.read_control_state("device-A"), {"frozen": False})

    def test_unfreeze_uses_shared_database_writer_lock_and_transaction(self) -> None:
        self.assertTrue(
            self.control.append_control(self._control_request("freeze-a-r2", "freeze"))[
                "accepted"
            ]
        )
        self._reset_observations()
        request = self._control_request(
            "unfreeze-a-r2", "unfreeze", authorization_ref="grant-a-r2"
        )
        with self.assertRaisesRegex(RuntimeError, "rollback-a-r2"):
            with self.ledger.transaction() as conn:
                self._reset_observations()
                self._assert_writer_lock_excludes_second_writer()
                receipt = self.control.append_control(request)
                self.assertTrue(receipt["accepted"])
                self.assertEqual(
                    conn.execute(
                        "SELECT state_after FROM ledger_control WHERE control_id = ?",
                        ("unfreeze-a-r2",),
                    ).fetchone()[0],
                    "active",
                )
                self._assert_shared_write_discipline()
                raise RuntimeError("rollback-a-r2")
        self._assert_rollback("unfreeze", "unfreeze-a-r2")
        self.assertEqual(self.control.read_control_state("device-A"), {"frozen": True})
        self.assertIs(PRODUCTION_UNFREEZE_ENABLED, False)

    def test_checkpoint_uses_shared_database_writer_lock_and_transaction(self) -> None:
        self.assertTrue(
            self.control.append_control(self._control_request("freeze-a-r2", "freeze"))[
                "accepted"
            ]
        )
        self._reset_observations()
        checkpoint = self._checkpoint()
        with self.assertRaisesRegex(RuntimeError, "rollback-a-r2"):
            with self.ledger.transaction() as conn:
                self._reset_observations()
                self._assert_writer_lock_excludes_second_writer()
                receipt = self.control.append_checkpoint(checkpoint)
                self.assertTrue(receipt["accepted"])
                self.assertEqual(
                    conn.execute(
                        "SELECT COUNT(*) FROM ledger_control WHERE action = 'checkpoint'"
                    ).fetchone()[0],
                    1,
                )
                self._assert_shared_write_discipline()
                raise RuntimeError("rollback-a-r2")
        conn = self.ledger.connect_readonly()
        try:
            self.assertEqual(
                conn.execute(
                    "SELECT COUNT(*) FROM ledger_control WHERE action = 'checkpoint'"
                ).fetchone()[0],
                0,
            )
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM events").fetchone()[0], 0)
        finally:
            conn.close()
        self.assertEqual(self.control.read_control_state("device-A"), {"frozen": True})

    def test_z4_intent_uses_shared_database_writer_lock_and_transaction(self) -> None:
        record = self._record("intent")
        with self.assertRaisesRegex(RuntimeError, "rollback-a-r2"):
            with self.ledger.transaction() as conn:
                self._reset_observations()
                self._assert_writer_lock_excludes_second_writer()
                receipt = self.store.append_intent(record)
                self.assertTrue(receipt["accepted"])
                self.assertEqual(
                    conn.execute(
                        "SELECT COUNT(*) FROM ledger_control "
                        "WHERE action = 'authorization.consume.intent'"
                    ).fetchone()[0],
                    1,
                )
                self._assert_shared_write_discipline()
                raise RuntimeError("rollback-a-r2")
        self._assert_rollback("authorization.consume.intent", "intent:op-a-r2")

    def test_z4_result_uses_shared_database_writer_lock_and_transaction(self) -> None:
        record = self._record("result")
        with self.assertRaisesRegex(RuntimeError, "rollback-a-r2"):
            with self.ledger.transaction() as conn:
                self._reset_observations()
                self._assert_writer_lock_excludes_second_writer()
                receipt = self.store.append_result(record)
                self.assertTrue(receipt["accepted"])
                self.assertEqual(
                    conn.execute(
                        "SELECT COUNT(*) FROM ledger_control "
                        "WHERE action = 'authorization.consume.result'"
                    ).fetchone()[0],
                    1,
                )
                self._assert_shared_write_discipline()
                raise RuntimeError("rollback-a-r2")
        self._assert_rollback("authorization.consume.result", "result:op-a-r2")

    def test_z4_compensation_uses_shared_database_writer_lock_and_transaction(self) -> None:
        record = self._record("compensation")
        with self.assertRaisesRegex(RuntimeError, "rollback-a-r2"):
            with self.ledger.transaction() as conn:
                self._reset_observations()
                self._assert_writer_lock_excludes_second_writer()
                receipt = self.store.append_compensation(record)
                self.assertTrue(receipt["accepted"])
                self.assertEqual(
                    conn.execute(
                        "SELECT COUNT(*) FROM ledger_control "
                        "WHERE action = 'authorization.consume.compensation'"
                    ).fetchone()[0],
                    1,
                )
                self._assert_shared_write_discipline()
                raise RuntimeError("rollback-a-r2")
        self._assert_rollback(
            "authorization.consume.compensation", "compensation:op-a-r2"
        )


class Step3BCoreAR2TriggerTest(unittest.TestCase):
    """Native SQL probes for the two database-level business-write guards."""

    @classmethod
    def setUpClass(cls) -> None:
        TRIGGER_CASE_ROOT.mkdir(parents=True, exist_ok=True)
        cls._lock_cm = shared_test_lock()
        cls._lock_cm.__enter__()
        cls.addClassCleanup(cls._lock_cm.__exit__, None, None, None)

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="case-", dir=TRIGGER_CASE_ROOT)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    @staticmethod
    def _event_values(device_id: str, op_id: str) -> tuple[object, ...]:
        return (
            "stream-A",
            1,
            op_id,
            "a-r2-trigger-test",
            device_id,
            b"native-payload",
            "bytes",
            "[]",
            "synthetic",
            "2026-12-06T00:00:00Z",
            "COMMITTED",
            0,
            None,
            "test.native",
            1,
        )

    @classmethod
    def _native_insert(
        cls, conn: sqlite3.Connection, device_id: str, op_id: str
    ) -> None:
        conn.execute(
            """
            INSERT INTO events (
                stream, seq, op_id, actor, device, content, content_type,
                parents, class, time, state, external, target_op_id,
                event_type, local_seq
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            cls._event_values(device_id, op_id),
        )

    @staticmethod
    def _event_count(conn: sqlite3.Connection) -> int:
        return int(conn.execute("SELECT COUNT(*) FROM events").fetchone()[0])

    def _assert_native_insert_blocked(
        self, db: Path, device_id: str, op_id: str
    ) -> None:
        conn = sqlite3.connect(db)
        try:
            before = self._event_count(conn)
            with self.assertRaises(sqlite3.IntegrityError):
                self._native_insert(conn, device_id, op_id)
            conn.rollback()
            self.assertEqual(self._event_count(conn), before)
        finally:
            conn.close()

    @staticmethod
    def _trigger_sql(db: Path, trigger_name: str) -> str:
        conn = sqlite3.connect(db)
        try:
            row = conn.execute(
                "SELECT sql FROM sqlite_master WHERE type = 'trigger' AND name = ?",
                (trigger_name,),
            ).fetchone()
        finally:
            conn.close()
        if row is None or not row[0]:
            raise AssertionError(f"required trigger is absent: {trigger_name}")
        return str(row[0])

    def _assert_trigger_dependency(
        self,
        source_db: Path,
        trigger_name: str,
        device_id: str,
        label: str,
    ) -> None:
        trigger_sql = self._trigger_sql(source_db, trigger_name)

        baseline = self.root / f"{label}-baseline.sqlite"
        shutil.copy2(source_db, baseline)
        self._assert_native_insert_blocked(baseline, device_id, f"{label}-baseline")

        dropped = self.root / f"{label}-dropped.sqlite"
        shutil.copy2(source_db, dropped)
        conn = sqlite3.connect(dropped)
        try:
            conn.execute(f"DROP TRIGGER {trigger_name}")
            conn.commit()
        finally:
            conn.close()
        with self.assertRaises(AssertionError):
            self._assert_native_insert_blocked(dropped, device_id, f"{label}-dropped")
        conn = sqlite3.connect(dropped)
        try:
            before = self._event_count(conn)
            self._native_insert(conn, device_id, f"{label}-dropped")
            conn.commit()
            self.assertEqual(self._event_count(conn), before + 1)
        finally:
            conn.close()

        restored = self.root / f"{label}-restored.sqlite"
        shutil.copy2(source_db, restored)
        conn = sqlite3.connect(restored)
        try:
            conn.execute(f"DROP TRIGGER {trigger_name}")
            conn.execute(trigger_sql)
            conn.commit()
        finally:
            conn.close()
        self._assert_native_insert_blocked(restored, device_id, f"{label}-restored")

    @staticmethod
    def _freeze_request() -> dict[str, object]:
        return {
            "schema_version": "ledger-control-request/v1",
            "control_id": "freeze-trigger-a-r2",
            "device_id": "device-A",
            "action": "freeze",
            "actor": "a-r2-trigger-test",
            "reason": "native freeze guard probe",
            "authorization_ref": None,
            "event_refs": [],
            "decision_slots": [],
            "scope": None,
            "through_local_seq": None,
            "inventory_ref": None,
            "checkpoint_ref": None,
        }

    def test_native_insert_is_blocked_by_freeze_trigger(self) -> None:
        db = self.root / "frozen.sqlite"
        ledger = Ledger(db, writer_id="device-A", stream_id="stream-A")
        self.addCleanup(ledger.close)
        control = LedgerControlLedger(ledger)
        self.assertTrue(control.append_control(self._freeze_request())["accepted"])
        ledger.close()

        self._assert_trigger_dependency(
            db,
            "trg_governance_events_freeze_guard",
            "device-A",
            "freeze",
        )

    def test_native_insert_requires_device_binding_trigger(self) -> None:
        bound_db = self.root / "bound.sqlite"
        ledger = Ledger(bound_db, writer_id="device-A", stream_id="stream-A")
        self.addCleanup(ledger.close)
        LedgerControlLedger(ledger)
        ledger.close()

        self._assert_trigger_dependency(
            bound_db,
            "trg_governance_events_device_guard",
            "device-B",
            "wrong-device",
        )

        unbound_db = self.root / "unbound.sqlite"
        shutil.copy2(bound_db, unbound_db)
        no_delete_sql = self._trigger_sql(unbound_db, "trg_ledger_control_no_delete")
        conn = sqlite3.connect(unbound_db)
        try:
            conn.execute("DROP TRIGGER trg_ledger_control_no_delete")
            conn.execute("DELETE FROM ledger_control")
            conn.execute(no_delete_sql)
            conn.commit()
        finally:
            conn.close()
        self._assert_trigger_dependency(
            unbound_db,
            "trg_governance_events_device_guard",
            "device-A",
            "unbound",
        )


if __name__ == "__main__":
    unittest.main()

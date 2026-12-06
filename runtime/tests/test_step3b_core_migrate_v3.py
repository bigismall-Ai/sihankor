#!/usr/bin/env python3
"""A-R3 core regressions for the explicit nine-step v1-to-v3 migration."""
from __future__ import annotations

import fcntl
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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
from governance_ledger.store import SCHEMA as V1_SCHEMA, integrity_problems  # noqa: E402
from governance_ledger.migrate_v3 import (  # noqa: E402
    CONTROL_TABLE_SQL,
    MigrationFailure,
    migrate_v3,
)


FIX_TMP = (
    WORKSPACE
    / "experiments"
    / "rigs"
    / "redesign-2026-12-05"
    / "fix-tmp"
    / "R14-hygiene"
    / "test_step3b_core_migrate_v3.py"
)
ISOLATED_ROOT = Path(os.environ.get("SIH_LEDGER_HOME", str(FIX_TMP / "A-R3-zero-digest")))


class Step3BCoreMigrateV3Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        ISOLATED_ROOT.mkdir(parents=True, exist_ok=True)
        cls._lock_cm = shared_test_lock()
        cls._lock_cm.__enter__()
        cls.addClassCleanup(cls._lock_cm.__exit__, None, None, None)

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="migrate-v3-", dir=ISOLATED_ROOT)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.db = self.root / "ledger.sqlite"
        self.backup_dir = self.root / "backups"
        self.map_path = self.root / "event-type-map.json"
        self.registration_path = self.root / "event-type-map.registration.json"

    def make_v1(self, *, devices: tuple[str, ...] = ("device-A",)) -> list[dict[str, object]]:
        conn = sqlite3.connect(self.db)
        try:
            conn.executescript(V1_SCHEMA)
            conn.execute("PRAGMA user_version = 1")
            rows: list[dict[str, object]] = []
            for index, device in enumerate(devices, start=1):
                row = {
                    "id": index,
                    "stream": "stream-A",
                    "seq": index,
                    "op_id": f"op-{index}",
                    "actor": "actor-A",
                    "device": device,
                    "auth_ref": None,
                    "expected_version": None,
                    "content": b"payload",
                    "content_type": "bytes",
                    "parents": "[]",
                    "class": "synthetic",
                    "time": "2026-12-06T00:00:00Z",
                    "object_key": None,
                    "state": "COMMITTED",
                    "external": 0,
                    "target_op_id": None,
                }
                conn.execute(
                    """
                    INSERT INTO events (
                        id, stream, seq, op_id, actor, device, auth_ref,
                        expected_version, content, content_type, parents, class,
                        time, object_key, state, external, target_op_id
                    ) VALUES (
                        :id, :stream, :seq, :op_id, :actor, :device, :auth_ref,
                        :expected_version, :content, :content_type, :parents, :class,
                        :time, :object_key, :state, :external, :target_op_id
                    )
                    """,
                    row,
                )
                rows.append(row)
            conn.commit()
            return rows
        finally:
            conn.close()

    def write_map(
        self,
        rows: list[dict[str, object]],
        *,
        authorized: bool = True,
        omit_last: bool = False,
    ) -> dict[str, object]:
        entries = [
            {
                "source_events_id": row["id"],
                "source_stream": row["stream"],
                "source_seq": row["seq"],
                "source_op_id": row["op_id"],
                "target_event_type": f"legacy.row-{row['id']}",
                "reason_code": "reviewed_legacy_row",
                "reviewed_by": "mcode CLI",
            }
            for row in rows
        ]
        if omit_last:
            entries = entries[:-1]
        signoff_ref = "signoff-package-A-R3:42"
        value = {
            "schema_version": "legacy-event-type-map/v1",
            "map_id": "map-A-R3",
            "source_device_id": "device-A",
            "source_schema_version": 1,
            "target_schema_version": 2,
            "approval_mode": "human-single-approval",
            "required_approvals": 1,
            "second_human_approver_required": False,
            "approver": "用户身份",
            "independent_acceptor": "mcode CLI",
            "approval_context": {
                "approval_mode": "human-single-approval",
                "required_approvals": 1,
                "second_human_approver_required": False,
                "acceptor": "mcode CLI",
                "approvals": [
                    {
                        "approval_id": signoff_ref,
                        "approver": "用户身份",
                        "scope": "map-A-R3",
                        "source_device_id": "device-A",
                        "consumed": False,
                        "expires_at": "2999-01-01T00:00:00Z",
                    }
                ],
            },
            "scope": "migration-A-R3",
            "authorized_for_migration": authorized,
            "signoff_status": "zcode_signed" if authorized else "pending_zcode_signoff",
            "signoff_ref": signoff_ref if authorized else None,
            "entries": entries,
        }
        raw = (
            json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
        ).encode("utf-8")
        self.map_path.write_bytes(raw)
        self.registration_path.write_bytes(raw)
        return value

    def run_migration(
        self,
        *,
        map_path: Path | None = None,
        registration_path: Path | None = None,
    ):
        return migrate_v3(
            self.db,
            writer_id="device-A",
            event_type_map_path=map_path or self.map_path,
            event_type_map_registration_path=registration_path or self.registration_path,
            backup_dir=self.backup_dir,
            authorization_ref="signoff-package-A-R3:42",
        )

    def connect(self):
        conn = sqlite3.connect(self.db)
        conn.row_factory = sqlite3.Row
        return conn

    def assert_freeze_and_device_triggers(self, db_path: Path) -> None:
        conn = sqlite3.connect(db_path)
        try:
            names = {
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='trigger'"
                )
            }
            self.assertIn("trg_governance_events_freeze_guard", names)
            self.assertIn("trg_governance_events_device_guard", names)
        finally:
            conn.close()

    def assert_v1_unchanged(
        self,
        expected_rows: int,
        *,
        version: int = 1,
        allow_control: bool = False,
    ) -> None:
        conn = self.connect()
        try:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], version)
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(events)")}
            self.assertNotIn("event_type", columns)
            control = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='ledger_control'"
            ).fetchone()
            if allow_control:
                self.assertIsNotNone(control)
            else:
                self.assertIsNone(control)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM events").fetchone()[0], expected_rows)
        finally:
            conn.close()

    def test_success_migrates_nine_steps_and_records_backup_and_mapping_audit(self) -> None:
        rows = self.make_v1()
        self.write_map(rows)

        result = self.run_migration()

        self.assertEqual(result.status, "DELIVERED", result.problems)
        self.assertEqual(result.step, 9)
        self.assertEqual(result.reason_code, "MIGRATION_DELIVERED")
        self.assertEqual(result.problems, ())
        self.assertIsNotNone(result.backup_path)
        self.assertTrue(result.backup_path.is_file())
        self.assertTrue(result.backup_metadata_path.is_file())
        metadata = json.loads(result.backup_metadata_path.read_text(encoding="utf-8"))
        self.assertEqual(metadata["source_snapshot"]["events_count"], 1)
        self.assertEqual(metadata["source_snapshot"]["events_max_id"], 1)
        self.assertEqual(metadata["backup_bytes"], result.backup_path.stat().st_size)
        self.assertNotIn("backup_sha256", metadata)
        self.assertNotIn("schema_sha256", metadata["source_snapshot"])
        self.assertFalse(hasattr(result, "backup_sha256"))
        module_source = (PY_DIR / "governance_ledger" / "migrate_v3.py").read_text(
            encoding="utf-8"
        )
        self.assertNotIn("hashlib", module_source)
        self.assertNotIn("sha256", module_source)
        self.assertNotIn("hexdigest", module_source)

        conn = self.connect()
        try:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 3)
            event = conn.execute("SELECT * FROM events").fetchone()
            self.assertEqual(event["event_type"], "legacy.row-1")
            self.assertEqual(event["op_id"], "op-1")
            control_columns = [row["name"] for row in conn.execute("PRAGMA table_info(ledger_control)")]
            self.assertEqual(len(control_columns), 20)
            control = conn.execute("SELECT * FROM ledger_control").fetchone()
            self.assertEqual(control["control_seq"], 1)
            self.assertEqual(control["action"], "device_bind")
            self.assertEqual(control["device_id"], "device-A")
            self.assertEqual(control["event_head_id"], 1)
            self.assertEqual(control["state_after"], "active")
            request = json.loads(bytes(control["request_bytes"]).decode("utf-8"))
            self.assertEqual(request["schema_version"], "control-request/v1")
            audit = json.loads(control["reason"])
            self.assertEqual(audit["map_id"], "map-A-R3")
            self.assertEqual(audit["mapped_rows"], 1)
            self.assertEqual(audit["mappings"][0]["source_events_id"], 1)
            self.assertEqual(audit["mappings"][0]["target_event_type"], "legacy.row-1")
            self.assertEqual(audit["signoff_package_no"], "signoff-package-A-R3")
            self.assertEqual(audit["signoff_event_line_no"], 42)
            self.assertNotIn("mapping_sha256", audit)
            trigger_names = {
                row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='trigger'")
            }
            self.assertIn("trg_ledger_control_first_row_bind", trigger_names)
            self.assertIn("trg_governance_events_device_guard", trigger_names)
        finally:
            conn.close()

    def test_migration_backfills_null_local_seq_in_events_id_order(self) -> None:
        rows = self.make_v1(devices=("device-A", "device-A"))
        conn = self.connect()
        try:
            conn.execute("ALTER TABLE events ADD COLUMN local_seq INTEGER")
            conn.execute(
                "CREATE UNIQUE INDEX idx_governance_events_local_seq "
                "ON events(local_seq)"
            )
            conn.commit()
        finally:
            conn.close()
        self.write_map(rows)

        result = self.run_migration()

        self.assertEqual(result.status, "DELIVERED", result.problems)
        conn = self.connect()
        try:
            local_seqs = [
                tuple(row)
                for row in conn.execute(
                    "SELECT id, local_seq FROM events ORDER BY id"
                ).fetchall()
            ]
            self.assertEqual(local_seqs, [(1, 1), (2, 2)])
            self.assertEqual(
                conn.execute(
                    "SELECT COUNT(*) FROM events WHERE local_seq IS NULL"
                ).fetchone()[0],
                0,
            )
            self.assertEqual(integrity_problems(conn), [])
        finally:
            conn.close()

    def test_migrated_database_has_freeze_and_device_guard_triggers(self) -> None:
        rows = self.make_v1()
        self.write_map(rows)

        result = self.run_migration()
        self.assertEqual(result.status, "DELIVERED", result.problems)
        self.assert_freeze_and_device_triggers(self.db)

        mutated = self.root / "trigger-mutation.sqlite"
        shutil.copy2(self.db, mutated)
        conn = sqlite3.connect(mutated)
        try:
            conn.execute("DROP TRIGGER trg_governance_events_freeze_guard")
            conn.execute("DROP TRIGGER trg_governance_events_device_guard")
            conn.commit()
        finally:
            conn.close()
        with self.assertRaises(AssertionError):
            self.assert_freeze_and_device_triggers(mutated)

        self.assert_freeze_and_device_triggers(self.db)

    def test_true_empty_file_initializes_v3_atomically(self) -> None:
        self.db.touch()
        self.write_map([])

        result = self.run_migration()

        self.assertEqual(result.status, "DELIVERED", result.problems)
        conn = self.connect()
        try:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 3)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM events").fetchone()[0], 0)
            control = conn.execute("SELECT * FROM ledger_control").fetchone()
            self.assertEqual(control["event_head_id"], 0)
        finally:
            conn.close()

    def test_abnormal_version_zero_with_tables_is_rejected_without_writes(self) -> None:
        self.make_v1()
        conn = self.connect()
        conn.execute("PRAGMA user_version = 0")
        conn.close()
        self.write_map([])

        result = self.run_migration()

        self.assertEqual((result.status, result.step, result.reason_code), ("FAILED", 1, "ABNORMAL_VERSION_ZERO"))
        self.assert_v1_unchanged(1, version=0)

    def test_unknown_user_version_is_rejected_without_writes(self) -> None:
        self.make_v1()
        conn = self.connect()
        conn.execute("PRAGMA user_version = 2")
        conn.close()
        self.write_map([])

        result = self.run_migration()

        self.assertEqual(result.reason_code, "UNKNOWN_SCHEMA_VERSION")
        self.assertEqual(result.step, 1)
        conn = self.connect()
        try:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 2)
            self.assertNotIn("event_type", {row["name"] for row in conn.execute("PRAGMA table_info(events)")})
        finally:
            conn.close()

    def test_multiple_devices_are_rejected_and_rolled_back(self) -> None:
        self.make_v1(devices=("device-A", "device-B"))
        self.write_map([])

        result = self.run_migration()

        self.assertEqual((result.status, result.step, result.reason_code), ("FAILED", 4, "MULTIPLE_DEVICES"))
        self.assert_v1_unchanged(2)

    def test_missing_mapping_is_rejected_and_rolled_back(self) -> None:
        self.make_v1()

        result = self.run_migration(map_path=self.root / "missing-map.json")

        self.assertEqual((result.status, result.step, result.reason_code), ("FAILED", 4, "EVENT_TYPE_MAPPING_MISSING"))
        self.assert_v1_unchanged(1)

    def test_incomplete_mapping_is_rejected_and_rolled_back(self) -> None:
        rows = self.make_v1(devices=("device-A", "device-A"))
        self.write_map(rows, omit_last=True)

        result = self.run_migration()

        self.assertEqual(result.reason_code, "EVENT_TYPE_MAPPING_INCOMPLETE")
        self.assertEqual(result.step, 4)
        self.assert_v1_unchanged(2)

    def test_nonempty_v1_integrity_problems_are_rejected_and_rolled_back(self) -> None:
        self.make_v1()
        self.write_map([])
        conn = self.connect()
        conn.execute("DROP TRIGGER trg_governance_events_no_update")
        conn.close()

        result = self.run_migration()

        self.assertEqual(result.reason_code, "INTEGRITY_NONEMPTY")
        self.assertEqual(result.step, 4)
        self.assert_v1_unchanged(1)

    def test_mapping_registration_byte_mismatch_is_rejected_and_rolled_back(self) -> None:
        rows = self.make_v1()
        self.write_map(rows)
        self.registration_path.write_bytes(self.map_path.read_bytes() + b"\n")

        result = self.run_migration()

        self.assertEqual(result.reason_code, "EVENT_TYPE_MAPPING_REGISTRATION_MISMATCH")
        self.assertEqual(result.step, 4)
        self.assert_v1_unchanged(1)

    def test_writer_lock_conflict_stops_at_step_two(self) -> None:
        self.make_v1()
        self.write_map([])
        lock_path = Path(str(self.db) + ".writer.lock")
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = self.run_migration()
        finally:
            os.close(fd)

        self.assertEqual((result.status, result.step, result.reason_code), ("FAILED", 2, "WRITER_LOCKED"))
        self.assert_v1_unchanged(1)

    def test_step_five_failure_rolls_back_event_type_rebuild(self) -> None:
        rows = self.make_v1()
        self.write_map(rows)

        with mock.patch(
            "governance_ledger.migrate_v3._rebuild_events_with_mapping",
            side_effect=MigrationFailure(5, "EVENT_TYPE_INVALID", ["forced step-5 failure"]),
        ):
            result = self.run_migration()

        self.assertEqual((result.status, result.step, result.reason_code), ("FAILED", 5, "EVENT_TYPE_INVALID"))
        self.assert_v1_unchanged(1)

    def test_step_six_failure_rolls_back_control_schema(self) -> None:
        rows = self.make_v1()
        self.write_map(rows)

        with mock.patch(
            "governance_ledger.migrate_v3._install_control_schema",
            side_effect=MigrationFailure(6, "CONTROL_SCHEMA_MISMATCH", ["forced step-6 failure"]),
        ):
            result = self.run_migration()

        self.assertEqual(result.reason_code, "CONTROL_SCHEMA_MISMATCH")
        self.assertEqual(result.step, 6)
        self.assert_v1_unchanged(1)

    def test_step_seven_existing_control_row_rolls_back_all_changes(self) -> None:
        rows = self.make_v1()
        self.write_map(rows)
        conn = self.connect()
        conn.execute(CONTROL_TABLE_SQL)
        conn.execute(
            """
            INSERT INTO ledger_control (
                control_seq, control_id, device_id, action, actor, reason,
                authorization_ref, event_refs_json, decision_slots_json,
                scope, through_local_seq, inventory_ref_json, checkpoint_ref_json,
                request_bytes, receipt_bytes, previous_control_seq, event_head_id,
                state_after, schema_version, created_at
            ) VALUES (
                1, 'device_bind:device-A', 'device-A', 'device_bind', 'actor', 'existing',
                NULL, '[]', '[]', NULL, NULL, NULL, NULL, X'7B7D', NULL,
                NULL, 1, 'active', 2, '2026-12-06T00:00:00Z'
            )
            """
        )
        conn.commit()
        conn.close()

        result = self.run_migration()

        self.assertEqual((result.status, result.step, result.reason_code), ("FAILED", 7, "DEVICE_BIND_CONFLICT"))
        self.assert_v1_unchanged(1, allow_control=True)
        conn = self.connect()
        try:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM ledger_control").fetchone()[0], 1)
        finally:
            conn.close()

    def test_step_eight_integrity_failure_rolls_back_version_and_schema(self) -> None:
        rows = self.make_v1()
        self.write_map(rows)

        with mock.patch(
            "governance_ledger.migrate_v3._verify_migrated_database",
            return_value=["forced step-8 integrity problem"],
        ):
            result = self.run_migration()

        self.assertEqual((result.status, result.step, result.reason_code), ("FAILED", 8, "INTEGRITY_NONEMPTY"))
        self.assert_v1_unchanged(1)

    def test_step_nine_verify_failure_does_not_rollback_or_restore(self) -> None:
        rows = self.make_v1()
        self.write_map(rows)

        with mock.patch(
            "governance_ledger.migrate_v3._verify_committed",
            return_value=["forced post-commit verification problem"],
        ):
            result = self.run_migration()

        self.assertEqual((result.status, result.step, result.reason_code), ("MIGRATION_VERIFY_FAILED", 9, "MIGRATION_VERIFY_FAILED"))
        conn = self.connect()
        try:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 3)
            self.assertIn("event_type", {row["name"] for row in conn.execute("PRAGMA table_info(events)")})
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM ledger_control").fetchone()[0], 1)
        finally:
            conn.close()
        self.assertTrue(result.backup_path.is_file())

    def test_step_nine_verify_failure_does_not_start_writer(self) -> None:
        rows = self.make_v1()
        self.write_map(rows)

        with mock.patch(
            "governance_ledger.migrate_v3._verify_committed",
            return_value=["forced post-commit verification problem"],
        ):
            with mock.patch(
                "governance_ledger.writer.Ledger.__init__",
                side_effect=AssertionError("writer must not start after step-9 failure"),
            ) as writer_init:
                with mock.patch(
                    "governance_ledger.writer.Ledger._recover_unknown_external_operations"
                ) as recovery:
                    result = self.run_migration()

        self.assertEqual(
            (result.status, result.step, result.reason_code),
            ("MIGRATION_VERIFY_FAILED", 9, "MIGRATION_VERIFY_FAILED"),
        )
        self.assertFalse(result.delivered)
        writer_init.assert_not_called()
        recovery.assert_not_called()

    def test_step_nine_verify_failure_preserves_backup_bytes_and_metadata(self) -> None:
        rows = self.make_v1()
        self.write_map(rows)
        captured: dict[str, object] = {}

        def fail_after_capturing_backup(*_args, **_kwargs):
            backups = list(self.backup_dir.glob("*.sqlite"))
            metadata_files = list(self.backup_dir.glob("*.metadata.json"))
            self.assertEqual(len(backups), 1)
            self.assertEqual(len(metadata_files), 1)
            backup = backups[0]
            metadata = metadata_files[0]
            captured["backup_bytes"] = backup.read_bytes()
            captured["backup_mtime_ns"] = backup.stat().st_mtime_ns
            captured["metadata_bytes"] = metadata.read_bytes()
            captured["metadata_mtime_ns"] = metadata.stat().st_mtime_ns
            return ["forced post-commit verification problem"]

        with mock.patch(
            "governance_ledger.migrate_v3._verify_committed",
            side_effect=fail_after_capturing_backup,
        ):
            result = self.run_migration()

        self.assertEqual(
            (result.status, result.step, result.reason_code),
            ("MIGRATION_VERIFY_FAILED", 9, "MIGRATION_VERIFY_FAILED"),
        )
        self.assertFalse(result.delivered)
        self.assertIsNotNone(result.backup_path)
        self.assertIsNotNone(result.backup_metadata_path)
        self.assertEqual(result.backup_path.read_bytes(), captured["backup_bytes"])
        self.assertEqual(result.backup_path.stat().st_mtime_ns, captured["backup_mtime_ns"])
        self.assertEqual(
            result.backup_metadata_path.read_bytes(), captured["metadata_bytes"]
        )
        self.assertEqual(
            result.backup_metadata_path.stat().st_mtime_ns,
            captured["metadata_mtime_ns"],
        )


if __name__ == "__main__":
    unittest.main()

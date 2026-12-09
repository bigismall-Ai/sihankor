#!/usr/bin/env python3
"""W3 real I1 control-ledger tests (isolated scratch databases only)."""
from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[3]

from governance_integration.contracts import (  # noqa: E402
    LEDGER_CONTROL_AUTHORITY,
    PRODUCTION_UNFREEZE_ENABLED,
    CheckpointRequest,
    ControlRejectionReceipt,
    DeviceEventRef,
    FreezeRequest,
    OpaqueRef,
)
from governance_integration.device_controller import (  # noqa: E402
    CheckpointAuthorityAdapter,
    DeviceControllerAdapter,
)
from governance_ledger import Ledger  # noqa: E402
from governance_replica.freeze import (  # noqa: E402
    CONTROL_DB_VERSION,
    CHECKPOINT_SCOPE,
    ControlLedgerError,
    LedgerControlLedger,
)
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
    / "R14-hygiene"
    / "test_step3b_core_w3.py"
)


class Step3BCoreW3Test(unittest.TestCase):
    def setUp(self) -> None:
        root = Path(
            os.environ.get(
                "SIH_LEDGER_HOME",
                str(FIX_TMP / "W3"),
            )
        )
        root.mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(prefix="core-w3-", dir=root)
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "ledger.sqlite"
        self.ledger = Ledger(self.db, writer_id="device-A", stream_id="stream-A")
        self.addCleanup(self.ledger.close)
        self.control = LedgerControlLedger(self.ledger)

    def control_request(
        self,
        control_id: str = "freeze-1",
        action: str = "freeze",
        *,
        schema_version: str = "ledger-control-request/v1",
        **extra,
    ) -> dict[str, object]:
        value: dict[str, object] = {
            "schema_version": schema_version,
            "control_id": control_id,
            "device_id": "device-A",
            "action": action,
            "actor": "w3-test",
            "reason": "w3-test",
            "authorization_ref": "grant-1" if action == "unfreeze" else None,
            "event_refs": [],
            "decision_slots": [],
            "scope": None,
            "through_local_seq": None,
            "inventory_ref": None,
            "checkpoint_ref": None,
        }
        value.update(extra)
        return value

    def checkpoint_value(self, *, local_id: str = "cp-1", through: int = 7):
        return {
            "checkpoint_ref": {
                "local_id": local_id,
                "source_id": "device-A",
                "copy_id": "copy-A",
            },
            "device_id": "device-A",
            "scope": CHECKPOINT_SCOPE,
            "through_local_seq": through,
            "inventory_ref": {
                "local_id": "inventory-1",
                "source_id": "device-A",
                "copy_id": "copy-A",
            },
        }

    def row_count(self) -> int:
        conn = self.ledger.connect_readonly()
        try:
            return int(conn.execute("SELECT COUNT(*) FROM ledger_control").fetchone()[0])
        finally:
            conn.close()

    def event_count(self) -> int:
        conn = self.ledger.connect_readonly()
        try:
            return int(conn.execute("SELECT COUNT(*) FROM events").fetchone()[0])
        finally:
            conn.close()

    def test_initializes_single_device_binding_and_v3_schema(self) -> None:
        self.assertEqual(self.control.read_control_state("device-A"), {"frozen": False})
        conn = self.ledger.connect_readonly()
        try:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], CONTROL_DB_VERSION)
            columns = [row["name"] for row in conn.execute("PRAGMA table_info(ledger_control)")]
            self.assertEqual(len(columns), 20)
            rows = conn.execute(
                "SELECT control_seq, action, state_after, previous_control_seq "
                "FROM ledger_control ORDER BY control_seq"
            ).fetchall()
            self.assertEqual(len(rows), 1)
            self.assertEqual(
                tuple(rows[0]), (1, "device_bind", "active", None)
            )
        finally:
            conn.close()

    def test_freeze_replay_and_conflict_use_real_control_sequence(self) -> None:
        request = self.control_request()
        first = self.control.append_control(request)
        self.assertTrue(first["accepted"])
        self.assertEqual(first["control_seq"], 2)
        self.assertEqual(first["state"], "frozen")
        self.assertEqual(self.control.read_control_state("device-A"), {"frozen": True})

        replay = self.control.append_control(request)
        self.assertEqual(replay["reason_code"], "idempotent_replay")
        self.assertEqual(replay["control_seq"], first["control_seq"])
        self.assertEqual(replay["created_at"], first["created_at"])
        self.assertEqual(self.row_count(), 2)

        conflict = self.control.append_control(
            self.control_request(reason="changed")
        )
        self.assertIs(conflict["accepted"], False)
        self.assertEqual(conflict["reason_code"], "control_id_reuse")
        self.assertEqual(
            set(conflict),
            {
                "schema_version",
                "control_id",
                "action",
                "device_id",
                "reason_code",
                "created_at",
                "accepted",
            },
        )
        self.assertEqual(self.row_count(), 2)

    def test_unfreeze_changes_state_and_business_guard_is_real(self) -> None:
        self.control.append_control(self.control_request())
        blocked = self.ledger.append(
            {
                "op_id": "blocked",
                "actor": "w3-test",
                "content": b"blocked",
                "event_type": "test.blocked",
            }
        )
        self.assertFalse(blocked.created)
        self.assertEqual(blocked.reason_code, "ledger_frozen")
        self.assertEqual(self.event_count(), 0)

        unfreeze = self.control.append_control(
            self.control_request("unfreeze-1", "unfreeze")
        )
        self.assertEqual(unfreeze["state"], "active")
        self.assertEqual(unfreeze["control_seq"], 3)
        self.assertEqual(self.control.read_control_state("device-A"), {"frozen": False})
        appended = self.ledger.append(
            {
                "op_id": "allowed",
                "actor": "w3-test",
                "content": b"allowed",
                "event_type": "test.allowed",
            }
        )
        self.assertTrue(appended.created)
        self.assertEqual(self.event_count(), 1)

        rejected = self.control.append_control(
            self.control_request("unfreeze-2", "unfreeze")
        )
        self.assertIs(rejected["accepted"], False)
        self.assertEqual(rejected["reason_code"], "invalid_request")
        self.assertEqual(self.row_count(), 3)

    def test_checkpoint_while_frozen_is_single_authority_and_idempotent(self) -> None:
        self.control.append_control(self.control_request())
        checkpoint = self.checkpoint_value()
        receipt = self.control.append_checkpoint(checkpoint)
        self.assertTrue(receipt["accepted"])
        self.assertEqual(receipt["control_seq"], 3)
        self.assertEqual(self.event_count(), 0)
        self.assertEqual(self.control.read_control_state("device-A"), {"frozen": True})

        replay = self.control.append_checkpoint(checkpoint)
        self.assertEqual(replay["reason_code"], "idempotent_replay")
        self.assertEqual(replay["control_seq"], 3)
        self.assertEqual(self.row_count(), 3)

        conflict = self.control.append_checkpoint(
            self.checkpoint_value(through=8)
        )
        self.assertIs(conflict["accepted"], False)
        self.assertEqual(conflict["reason_code"], "checkpoint_ref_conflict")
        self.assertEqual(conflict["control_id"], "checkpoint:cp-1")
        self.assertEqual(self.row_count(), 3)

        stored = self.control.read_checkpoint(checkpoint["checkpoint_ref"], "device-A")
        self.assertEqual(stored["schema_version"], "i1-checkpoint-control/v1")
        self.assertEqual(stored["through_local_seq"], 7)
        self.assertEqual(stored["control_seq"], receipt["control_seq"])
        self.assertEqual(stored["created_at"], receipt["created_at"])

    def test_checkpoint_rejects_wrong_device_and_missing_ref(self) -> None:
        checkpoint = self.checkpoint_value()
        self.control.append_checkpoint(checkpoint)
        with self.assertRaises(ControlLedgerError):
            self.control.read_checkpoint(checkpoint["checkpoint_ref"], "device-B")
        with self.assertRaises(ControlLedgerError):
            self.control.read_checkpoint(
                self.checkpoint_value(local_id="missing")["checkpoint_ref"],
                "device-A",
            )

    def test_invalid_requests_append_nothing(self) -> None:
        invalid = self.control_request("bad", "unfreeze", authorization_ref=None)
        rejected = self.control.append_control(invalid)
        self.assertIs(rejected["accepted"], False)
        self.assertEqual(rejected["reason_code"], "authorization_required")
        self.assertEqual(self.row_count(), 1)

        wrong_device = self.control_request(device_id="device-B")
        rejected = self.control.append_control(wrong_device)
        self.assertEqual(rejected["reason_code"], "device_mismatch")
        self.assertEqual(self.row_count(), 1)

        bad_checkpoint = self.checkpoint_value()
        bad_checkpoint["inventory_ref"]["copy_id"] = "other-copy"
        rejected = self.control.append_checkpoint(bad_checkpoint)
        self.assertEqual(rejected["reason_code"], "invalid_request")
        self.assertEqual(self.row_count(), 1)

    def test_corrupt_control_chain_fails_closed(self) -> None:
        self.control.append_control(self.control_request())
        conn = self.ledger.connect()
        try:
            conn.execute("DROP TRIGGER trg_ledger_control_no_update")
            conn.execute("DROP TRIGGER trg_ledger_control_valid_transition")
            conn.execute(
                "UPDATE ledger_control SET state_after = 'active' WHERE action = 'freeze'"
            )
        finally:
            conn.close()
        with self.assertRaises(ControlLedgerError):
            self.control.read_control_state("device-A")

    def test_b29_adapters_work_against_real_control_ledger(self) -> None:
        self.ledger.close()
        self.ledger = Ledger(
            Path(self.tmp.name) / "adapter-ledger.sqlite",
            writer_id=LEDGER_CONTROL_AUTHORITY,
            stream_id="stream-A",
        )
        self.addCleanup(self.ledger.close)
        self.control = LedgerControlLedger(self.ledger)
        controller = DeviceControllerAdapter(self.control)
        authority = CheckpointAuthorityAdapter(self.control)
        request = FreezeRequest(
            control_id="freeze-adapter",
            device_id=LEDGER_CONTROL_AUTHORITY,
            action="freeze",
            actor="w3-test",
            reason="adapter-real-core",
            event_refs=(DeviceEventRef(device_id="device-A", local_seq=1),),
            decision_slots=(b'{"slot":"opaque"}',),
        )
        receipt = controller.freeze(request)
        self.assertTrue(receipt.accepted)
        self.assertEqual(receipt.control_seq, 2)
        self.assertTrue(controller.is_frozen())

        checkpoint_request = CheckpointRequest(
            checkpoint_ref=OpaqueRef(
                copy_id="copy-A", source_id="device-A", local_id="cp-adapter"
            ),
            device_id=LEDGER_CONTROL_AUTHORITY,
            through_local_seq=7,
            inventory_ref=OpaqueRef(
                copy_id="copy-A", source_id="device-A", local_id="inv-adapter"
            ),
        )
        checkpoint_receipt = authority.write_checkpoint(checkpoint_request)
        self.assertTrue(checkpoint_receipt.accepted)
        stored = authority.read_checkpoint(
            checkpoint_request.checkpoint_ref, checkpoint_request.device_id
        )
        self.assertEqual(stored.control_seq, checkpoint_receipt.control_seq)

        before = self.row_count()
        self.assertIs(PRODUCTION_UNFREEZE_ENABLED, False)
        rejected = controller.unfreeze(
            FreezeRequest(
                control_id="unfreeze-adapter",
                device_id=LEDGER_CONTROL_AUTHORITY,
                action="unfreeze",
                actor="w3-test",
                authorization_ref="grant-1",
            )
        )
        self.assertIsInstance(rejected, ControlRejectionReceipt)
        self.assertEqual(rejected.reason_code, "authorization_required")
        self.assertEqual(self.row_count(), before)


if __name__ == "__main__":
    unittest.main()

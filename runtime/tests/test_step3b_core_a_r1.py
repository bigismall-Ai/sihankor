#!/usr/bin/env python3
"""A-R1 core regressions: full-envelope replay and frozen fail-closed paths."""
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
TEST_DIR = Path(__file__).resolve().parent
if str(TEST_DIR) not in sys.path:
    sys.path.insert(0, str(TEST_DIR))

from _shared_lock import shared_test_lock  # noqa: E402
from governance_ledger import AppendRequest, Ledger, LedgerError  # noqa: E402
from governance_replica.freeze import LedgerControlLedger  # noqa: E402


FIX_TMP = (
    WORKSPACE
    / "experiments"
    / "rigs"
    / "redesign-2026-12-05"
    / "fix-tmp"
    / "R14-hygiene"
    / "test_step3b_core_a_r1.py"
)


class Step3BCoreAR1Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._lock_cm = shared_test_lock()
        cls._lock_cm.__enter__()
        cls.addClassCleanup(cls._lock_cm.__exit__, None, None, None)

    def setUp(self) -> None:
        root = Path(
            os.environ.get(
                "SIH_LEDGER_HOME",
                str(FIX_TMP / "A-R1" / "ledger"),
            )
        )
        root.mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(prefix="core-a-r1-", dir=root)
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "ledger.sqlite"
        self.ledger = Ledger(self.db, writer_id="device-A", stream_id="stream-A")
        self.addCleanup(self.ledger.close)
        self.control = LedgerControlLedger(self.ledger)

    def request(self, op_id: str, **overrides) -> AppendRequest:
        values = {
            "op_id": op_id,
            "actor": "actor-A",
            "content": b"payload",
            "device": "device-A",
            "stream": "stream-A",
            "object_key": None,
            "expected_version": None,
            "parents": (),
            "event_class": "synthetic",
            "time": "2026-12-06T00:00:00Z",
            "state": "COMMITTED",
            "external": False,
            "auth_ref": None,
            "event_type": "test.a-r1",
        }
        values.update(overrides)
        return AppendRequest(**values)

    def freeze(self, control_id: str = "freeze-a-r1") -> None:
        receipt = self.control.append_control(
            {
                "schema_version": "ledger-control-request/v1",
                "control_id": control_id,
                "device_id": "device-A",
                "action": "freeze",
                "actor": "a-r1-test",
                "reason": "a-r1 frozen regression",
                "authorization_ref": None,
                "event_refs": [],
                "decision_slots": [],
                "scope": None,
                "through_local_seq": None,
                "inventory_ref": None,
                "checkpoint_ref": None,
            }
        )
        self.assertTrue(receipt["accepted"], receipt)

    def readonly_rows(self) -> list[tuple[object, ...]]:
        conn = sqlite3.connect(self.db.as_uri() + "?mode=ro", uri=True)
        try:
            return list(
                conn.execute(
                    "SELECT op_id, state, external, target_op_id "
                    "FROM events ORDER BY id"
                )
            )
        finally:
            conn.close()

    def test_same_op_same_complete_envelope_returns_first_receipt(self) -> None:
        request = self.request("same-envelope")
        first = self.ledger.append(request)
        replay = self.ledger.append(request)

        self.assertTrue(first.created)
        self.assertFalse(replay.created)
        self.assertEqual(replay.reason_code, "idempotent_replay")
        self.assertEqual(replay.state, first.state)
        self.assertEqual(replay.event, first.event)
        self.assertEqual(len(self.readonly_rows()), 1)

    def test_same_op_changed_complete_envelope_returns_op_id_reuse(self) -> None:
        cases = [
            ("actor", {}, {"actor": "actor-B"}),
            ("content", {}, {"content": b"changed"}),
            ("content-type", {}, {"content": "payload"}),
            ("stream", {}, {"stream": "stream-B"}),
            (
                "object-key",
                {},
                {"object_key": "object-A", "expected_version": 0},
            ),
            (
                "expected-version",
                {"object_key": "object-A", "expected_version": 0},
                {"object_key": "object-A", "expected_version": 1},
            ),
            ("parents", {}, {"parents": ("stream-A:1",)}),
            ("event-class", {}, {"event_class": "quarantine"}),
            ("time", {}, {"time": "2026-12-06T00:00:01Z"}),
            ("state-external", {}, {"state": "APPLYING", "external": True}),
            ("auth-ref", {}, {"auth_ref": "grant-B"}),
            ("event-type", {}, {"event_type": "test.changed"}),
        ]
        for label, first_overrides, changed_overrides in cases:
            with self.subTest(field=label):
                op_id = f"changed-{label}"
                first = self.ledger.append(
                    self.request(op_id, **first_overrides)
                )
                self.assertTrue(first.created, first.reason_code)
                reused = self.ledger.append(
                    self.request(op_id, **changed_overrides)
                )
                self.assertFalse(reused.created)
                self.assertEqual(reused.reason_code, "op_id_reuse")

    def test_same_op_changed_auth_ref_keyword_returns_op_id_reuse(self) -> None:
        request = self.request("auth-keyword")
        first = self.ledger.append(request, auth_ref="grant-A")
        replay = self.ledger.append(request, auth_ref="grant-A")
        reused = self.ledger.append(request, auth_ref="grant-B")

        self.assertTrue(first.created)
        self.assertEqual(replay.event, first.event)
        self.assertEqual(reused.reason_code, "op_id_reuse")

    def test_explicit_device_mismatch_is_rejected_without_new_event(self) -> None:
        result = self.ledger.append(
            self.request("device-mismatch", device="device-B")
        )

        self.assertFalse(result.created)
        self.assertEqual(result.reason_code, "device_mismatch")
        self.assertEqual(result.state, "REJECTED")
        self.assertIsNone(result.event)
        self.assertEqual(self.readonly_rows(), [])

    def test_default_device_uses_writer_id(self) -> None:
        result = self.ledger.append(self.request("default-device", device=None))

        self.assertTrue(result.created, result.reason_code)
        self.assertEqual(result.event.device, "device-A")
        self.assertEqual(len(self.readonly_rows()), 1)

    def test_frozen_append_replays_same_and_rejects_changed_and_new(self) -> None:
        original = self.request("frozen-replay")
        first = self.ledger.append(original)
        self.freeze()

        replay = self.ledger.append(original)
        reused = self.ledger.append(
            self.request("frozen-replay", content=b"different")
        )
        new_op = self.ledger.append(self.request("frozen-new"))

        self.assertEqual(replay.event, first.event)
        self.assertEqual(replay.reason_code, "idempotent_replay")
        self.assertEqual(reused.reason_code, "op_id_reuse")
        self.assertEqual(new_op.reason_code, "ledger_frozen")
        self.assertFalse(new_op.created)
        self.assertIsNone(new_op.event)
        self.assertEqual(len(self.readonly_rows()), 1)

    def test_resolve_external_while_frozen_returns_ledger_frozen(self) -> None:
        self.ledger.append(
            self.request(
                "frozen-external",
                state="APPLYING",
                external=True,
            )
        )
        self.freeze()
        before = self.readonly_rows()

        result = self.ledger.resolve_external(
            "frozen-external",
            "COMMITTED",
            auth_ref="grant-resolution",
        )

        self.assertEqual(result.reason_code, "ledger_frozen")
        self.assertEqual(result.state, "REJECTED")
        self.assertFalse(result.created)
        self.assertIsNone(result.event)
        self.assertEqual(self.readonly_rows(), before)

    def test_resolve_external_replay_while_frozen_returns_ledger_frozen_without_new_event(self) -> None:
        self.ledger.append(
            self.request(
                "resolved-before-freeze",
                state="APPLYING",
                external=True,
            )
        )
        first = self.ledger.resolve_external(
            "resolved-before-freeze",
            "ABORTED",
            auth_ref="grant-resolution",
            time="2026-12-06T00:00:01Z",
        )
        self.assertTrue(first.created, first.reason_code)
        self.freeze()
        before = self.readonly_rows()

        replay = self.ledger.resolve_external(
            "resolved-before-freeze",
            "ABORTED",
            auth_ref="grant-resolution",
            time="2026-12-06T00:00:01Z",
        )

        self.assertFalse(replay.created)
        self.assertEqual(replay.reason_code, "ledger_frozen")
        self.assertEqual(replay.state, "REJECTED")
        self.assertIsNone(replay.event)
        self.assertEqual(self.readonly_rows(), before)

    def test_frozen_startup_recovery_fails_closed_without_unknown(self) -> None:
        self.ledger.append(
            self.request(
                "startup-frozen-external",
                state="APPLYING",
                external=True,
            )
        )
        self.freeze("freeze-startup-a-r1")
        self.ledger.close()

        with self.assertRaises(LedgerError) as caught:
            Ledger(self.db, writer_id="device-A", stream_id="stream-A")

        self.assertIn("ledger_frozen", str(caught.exception))
        rows = self.readonly_rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][0], "startup-frozen-external")
        self.assertEqual(rows[0][1], "APPLYING")
        self.assertNotIn("UNKNOWN", {row[1] for row in rows})

    def test_active_startup_recovery_writes_unknown_once(self) -> None:
        self.ledger.append(
            self.request(
                "startup-active-external",
                state="APPLYING",
                external=True,
            )
        )
        self.ledger.close()

        reopened = Ledger(self.db, writer_id="device-A", stream_id="stream-A")
        self.addCleanup(reopened.close)
        self.assertEqual(reopened.external_state("startup-active-external"), "UNKNOWN")
        first_rows = self.readonly_rows()
        self.assertEqual(len(first_rows), 2)
        reopened.close()

        reopened_again = Ledger(self.db, writer_id="device-A", stream_id="stream-A")
        self.addCleanup(reopened_again.close)
        self.assertEqual(reopened_again.external_state("startup-active-external"), "UNKNOWN")
        self.assertEqual(self.readonly_rows(), first_rows)

    def test_external_same_payload_different_actor_returns_op_id_reuse_without_new_event(self) -> None:
        self.ledger.append(
            self.request(
                "external-crash-replay",
                actor="executor",
                event_class="production",
                auth_ref="grant-external-crash",
                state="APPLYING",
                external=True,
            )
        )
        self.ledger.close()

        recovered = Ledger(self.db, writer_id="device-A", stream_id="stream-A")
        self.addCleanup(recovered.close)
        before = self.readonly_rows()
        self.assertEqual(recovered.external_state("external-crash-replay"), "UNKNOWN")

        different_actor = self.request(
            "external-crash-replay",
            actor="actor-A",
            event_class="production",
            auth_ref="grant-external-crash",
            state="APPLYING",
            external=True,
        )
        reused = recovered.append(different_actor)
        self.assertFalse(reused.created)
        self.assertEqual(reused.reason_code, "op_id_reuse")
        self.assertIsNone(reused.event)
        self.assertEqual(self.readonly_rows(), before)

        same_actor = self.request(
            "external-crash-replay",
            actor="executor",
            event_class="production",
            auth_ref="grant-external-crash",
            state="APPLYING",
            external=True,
        )
        replay = recovered.append(same_actor)
        self.assertFalse(replay.created)
        self.assertEqual(replay.state, "UNKNOWN")
        self.assertEqual(replay.reason_code, "unknown_requires_manual_resolution")
        self.assertEqual(self.readonly_rows(), before)

    def test_frozen_startup_without_pending_recovery_opens(self) -> None:
        self.ledger.append(self.request("frozen-committed"))
        self.freeze("freeze-no-pending-a-r1")
        self.ledger.close()

        reopened = Ledger(self.db, writer_id="device-A", stream_id="stream-A")
        self.addCleanup(reopened.close)

        self.assertEqual([event.op_id for event in reopened.read()], ["frozen-committed"])
        self.assertEqual(len(self.readonly_rows()), 1)


if __name__ == "__main__":
    unittest.main()

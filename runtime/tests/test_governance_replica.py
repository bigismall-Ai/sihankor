#!/usr/bin/env python3
"""I2 acceptance tests using real I1 ledgers and real page-byte comparison."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

# The shared OS-fence runner inserts its own code tree first.  These two paths
# deliberately take precedence so this test always exercises this worktree.

from governance_ledger import Ledger  # noqa: E402
from governance_replica import (  # noqa: E402
    ByteReconciler,
    DecisionClaim,
    DecisionSlot,
    EventRef,
    FreezeFailed,
    FreezeReceipt,
    LedgerPackageExporter,
    ReconcileRequest,
    ReconcileState,
    ReplicaFreezer,
    ReplicaFrozen,
    decode_event_page,
    serialize_event_page,
)
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
PY_DIR = PATHS.get("toolkit_devices")


class RejectingFreezer:
    """Failure injection only: it never invents a reconciliation result."""

    def ensure_active(self) -> None:
        return None

    def freeze(self, request):
        return FreezeReceipt(
            freeze_id="freeze-denied",
            accepted=False,
            reason="freeze rejected by test controller",
        )


class GovernanceReplicaTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(prefix="governance-replica-i2-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.freezer = ReplicaFreezer(self.root / "freeze-state")

    def make_ledger(self, name: str, *, stream: str = "governance") -> Ledger:
        ledger = Ledger(
            self.root / f"{name}.sqlite",
            writer_id="replica-device",
            stream_id=stream,
        )
        self.addCleanup(ledger.close)
        return ledger

    def append(
        self,
        ledger: Ledger,
        op_id: str,
        content,
        **extra,
    ):
        request = {
            "op_id": op_id,
            "actor": "actor-A",
            "device": ledger.writer_id,
            "stream": ledger.stream_id,
            "time": "2026-12-05T00:00:00+00:00",
            "content": content,
        }
        request.update(extra)
        result = ledger.append(request)
        self.assertTrue(result.created, result.reason_code)
        return result.event

    def export(self, ledger: Ledger, package_ref: str, **kwargs):
        return LedgerPackageExporter(ledger, self.freezer).export(
            package_ref, **kwargs
        )

    def reconcile(self, left, right):
        return ByteReconciler().reconcile(
            ReconcileRequest(packages=(left, right)), self.freezer
        )

    def test_identical_real_ledger_exports_are_clean_and_not_frozen(self) -> None:
        left_ledger = self.make_ledger("writer-left")
        right_ledger = self.make_ledger("writer-right")
        self.append(left_ledger, "op-1", {"value": 1})
        self.append(right_ledger, "op-1", {"value": 1})

        left = self.export(left_ledger, "package-left")
        right = self.export(right_ledger, "package-right")
        self.assertEqual(left.records[0].ref, EventRef("governance", 1))
        self.assertEqual(left.records[0].page_bytes, right.records[0].page_bytes)

        report = self.reconcile(left, right)

        self.assertEqual(report.state, ReconcileState.IDENTICAL_REPLICA)
        self.assertFalse(report.frozen)
        self.assertIsNone(report.freeze_receipt)
        self.assertEqual(report.findings, ())
        self.assertFalse(self.freezer.marker_path.exists())
        self.assertFalse(self.freezer.is_frozen())

    def test_same_identity_different_real_page_bytes_forks_and_freezes(self) -> None:
        left_ledger = self.make_ledger("writer-left")
        right_ledger = self.make_ledger("writer-right")
        self.append(left_ledger, "op-1", {"value": "left"})
        self.append(right_ledger, "op-1", {"value": "right"})
        left = self.export(left_ledger, "package-left")
        right = self.export(right_ledger, "package-right")
        self.assertNotEqual(left.records[0].page_bytes, right.records[0].page_bytes)

        report = self.reconcile(left, right)

        self.assertEqual(
            report.state, ReconcileState.FORK_SAME_ID_DIFFERENT_BYTES
        )
        self.assertTrue(report.frozen)
        self.assertTrue(report.freeze_receipt.accepted)
        self.assertIn("package-left", report.findings[0].detail)
        self.assertIn("package-right", report.findings[0].detail)
        self.assertTrue(self.freezer.marker_path.is_file())

    def test_missing_real_parent_freezes_without_repair(self) -> None:
        left_ledger = self.make_ledger("writer-left")
        right_ledger = self.make_ledger("writer-right")
        self.append(
            left_ledger,
            "op-child",
            {"value": 1},
            parents=("governance:99",),
        )
        self.append(
            right_ledger,
            "op-child",
            {"value": 1},
            parents=("governance:99",),
        )
        left = self.export(left_ledger, "package-left")
        right = self.export(right_ledger, "package-right")

        report = self.reconcile(left, right)

        self.assertEqual(report.state, ReconcileState.MISSING_PARENT)
        self.assertTrue(report.frozen)
        self.assertIn(EventRef("governance", 99), report.findings[0].event_refs)
        self.assertEqual(len(left_ledger.read()), 1)
        self.assertEqual(len(right_ledger.read()), 1)

    def test_incomplete_package_freezes_before_any_deep_verdict(self) -> None:
        left_ledger = self.make_ledger("writer-left")
        right_ledger = self.make_ledger("writer-right")
        self.append(left_ledger, "op-1", {"value": 1})
        self.append(right_ledger, "op-1", {"value": 1})
        left = self.export(left_ledger, "package-left")
        right = self.export(right_ledger, "package-right")
        incomplete = replace(left, complete=False)

        report = self.reconcile(incomplete, right)

        self.assertEqual(report.state, ReconcileState.INCOMPLETE_PACKAGE)
        self.assertTrue(report.frozen)
        self.assertEqual(len(report.findings), 1)
        self.assertIn("not declared complete", report.findings[0].detail)

    def test_inventory_byte_length_mismatch_is_incomplete_and_frozen(self) -> None:
        left_ledger = self.make_ledger("writer-left")
        right_ledger = self.make_ledger("writer-right")
        self.append(left_ledger, "op-1", {"value": 1})
        self.append(right_ledger, "op-1", {"value": 1})
        left = self.export(left_ledger, "package-left")
        right = self.export(right_ledger, "package-right")
        entry = left.inventory.entries[0]
        damaged_inventory = replace(
            left.inventory,
            entries=(replace(entry, byte_length=entry.byte_length + 1),),
        )
        damaged = replace(left, inventory=damaged_inventory)

        report = self.reconcile(damaged, right)

        self.assertEqual(report.state, ReconcileState.INCOMPLETE_PACKAGE)
        self.assertTrue(report.frozen)
        self.assertIn("byte_length", report.findings[0].detail)

    def test_same_decision_slot_different_conclusion_bytes_freezes_entity(self) -> None:
        left_ledger = self.make_ledger("writer-left", stream="orders")
        right_ledger = self.make_ledger("writer-right", stream="orders-replica")
        self.append(left_ledger, "order-42", {"order": 42})
        self.append(right_ledger, "order-42", {"order": 42})
        slot = DecisionSlot("order", "order-42", "disposition")
        left = self.export(
            left_ledger,
            "package-left",
            decision_claims={EventRef("orders", 1): (DecisionClaim(slot, b"accept"),)},
        )
        right = self.export(
            right_ledger,
            "package-right",
            decision_claims={
                EventRef("orders-replica", 1): (DecisionClaim(slot, b"reject"),)
            },
        )

        report = self.reconcile(left, right)

        self.assertEqual(report.state, ReconcileState.DECISION_SLOT_CONFLICT)
        self.assertTrue(report.frozen)
        self.assertEqual(report.findings[0].decision_slots, (slot,))
        marker = json.loads(self.freezer.marker_path.read_text(encoding="utf-8"))
        self.assertEqual(marker["scope"]["scope_type"], "entity")
        self.assertEqual(marker["scope"]["scope_id"], "order:order-42")

    def test_frozen_marker_rejects_later_export_and_reconciliation(self) -> None:
        left_ledger = self.make_ledger("writer-left")
        right_ledger = self.make_ledger("writer-right")
        self.append(left_ledger, "op-1", {"value": "left"})
        self.append(right_ledger, "op-1", {"value": "right"})
        left = self.export(left_ledger, "package-left")
        right = self.export(right_ledger, "package-right")
        self.reconcile(left, right)
        marker_bytes = self.freezer.marker_path.read_bytes()

        with self.assertRaises(ReplicaFrozen):
            self.export(left_ledger, "package-after-freeze")
        with self.assertRaises(ReplicaFrozen):
            self.reconcile(left, right)
        self.assertEqual(self.freezer.marker_path.read_bytes(), marker_bytes)

    def test_freeze_rejection_raises_instead_of_returning_a_report(self) -> None:
        left_ledger = self.make_ledger("writer-left")
        right_ledger = self.make_ledger("writer-right")
        self.append(left_ledger, "op-1", {"value": "left"})
        self.append(right_ledger, "op-1", {"value": "right"})
        left = self.export(left_ledger, "package-left")
        right = self.export(right_ledger, "package-right")

        with self.assertRaises(FreezeFailed):
            ByteReconciler().reconcile(
                ReconcileRequest(packages=(left, right)), RejectingFreezer()
            )

    def test_event_page_serialization_is_deterministic_and_embeds_raw_payload(self) -> None:
        ledger = self.make_ledger("writer-left")
        payload = b"\x00\xffexact\x00payload"
        event = self.append(ledger, "binary-op", payload)
        first = serialize_event_page(event)
        second = serialize_event_page(event)
        self.assertEqual(first, second)
        decoded = decode_event_page(first)
        self.assertEqual(decoded["payload_bytes"], payload)
        self.assertEqual(decoded["header"]["payload_length"], len(payload))
        self.assertEqual(decoded["header"]["op_id"], "binary-op")
        self.assertNotIn("sha256", decoded["header"])
        self.assertNotIn("signature", decoded["header"])

        package = self.export(ledger, "binary-package")
        self.assertEqual(package.records[0].payload_bytes, payload)
        self.assertEqual(package.records[0].page_bytes, first)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""B-F5 tests for the neutral adjudication envelope and I2 receipt mapping."""
from __future__ import annotations

import unittest
from typing import Any

from governance_integration.adjudication import (
    ADJUDICATION_APPEND_EVENT_TYPE,
    AdjudicationAppendRequest,
    AdjudicationError,
    AdjudicationLedgerSink,
    adjudication_request_from_verdict,
)
from governance_integration.ledger_appender import LedgerEventAppender
from governance_replica.contracts import (
    ADJUDICATION_SCHEMA,
    AdjudicationReceipt,
    AdjudicationRecord,
    ConflictEvidence,
    DeviceVote,
    EventRef,
    HumanVote,
    QuorumVerdict,
    ReconcileState,
)
from tests.test_step3b_ledger_appender_adapter import FakeLedger, FakeRequest


def record() -> AdjudicationRecord:
    conflicts = (
        ConflictEvidence("evidence-A", EventRef("stream-A", 1), "package-A"),
        ConflictEvidence("evidence-B", EventRef("stream-B", 2), "package-B"),
    )
    return AdjudicationRecord(
        schema_version=ADJUDICATION_SCHEMA,
        adjudication_id="adj-1",
        round_id=1,
        finding_state=ReconcileState.FORK_SAME_ID_DIFFERENT_BYTES,
        conflicts=conflicts,
        chosen_evidence_ref="evidence-A",
        reason="retain the independently verified side",
        evidence_refs=("evidence-A", "evidence-B"),
        coordinator_human_id="human-coordinator",
        device_votes=(
            DeviceVote("device-A", "evidence-A", "evidence-A"),
            DeviceVote("device-B", "evidence-A", "evidence-A"),
        ),
        human_votes=(
            HumanVote("human-1", "evidence-A", "evidence-A"),
            HumanVote("human-2", "evidence-A", "evidence-A"),
        ),
    )


def verdict(*, valid: bool = True) -> QuorumVerdict:
    return QuorumVerdict(
        valid=valid,
        reason="quorum met" if valid else "quorum missing",
        required_device_votes=2,
        actual_device_votes=2 if valid else 1,
        required_human_votes=2,
        actual_human_votes=2 if valid else 1,
    )


def request_mapping(**overrides: Any) -> dict[str, Any]:
    value = adjudication_request_from_verdict(
        record(),
        verdict(),
        auth_ref=None,
        event_class="synthetic",
        stream="adjudication",
        parents=("stream-A:1",),
    ).to_mapping()
    value.update(overrides)
    return value


class AdjudicationRequestTests(unittest.TestCase):
    def test_valid_quorum_builds_closed_neutral_request(self) -> None:
        value = adjudication_request_from_verdict(
            record(),
            verdict(),
            auth_ref=None,
            event_class="synthetic",
            stream="adjudication",
            parents=("stream-A:1",),
        )
        self.assertIsInstance(value, AdjudicationAppendRequest)
        self.assertEqual(value.op_id, "adjudication:adj-1")
        self.assertEqual(value.actor, "human-coordinator")
        self.assertIsNone(value.auth_ref)
        self.assertEqual(value.event_class, "synthetic")
        self.assertEqual(value.parents, ("stream-A:1",))
        self.assertEqual(set(value.content), {"record", "verdict"})
        self.assertEqual(value.content["record"]["adjudication_id"], "adj-1")
        self.assertEqual(value.content["record"]["finding_state"], "fork_same_id_different_bytes")
        self.assertTrue(value.content["verdict"]["valid"])
        self.assertEqual(value.to_mapping()["parents"], ["stream-A:1"])
        self.assertIsInstance(value.canonical_bytes, bytes)

    def test_non_allow_verdict_cannot_build_an_append_request(self) -> None:
        with self.assertRaises(AdjudicationError) as caught:
            adjudication_request_from_verdict(
                record(),
                verdict(valid=False),
                auth_ref="must-not-be-used",
                event_class="production",
                stream="adjudication",
            )
        self.assertEqual(caught.exception.reason_code, "quorum_not_valid")

    def test_unknown_fields_are_rejected_at_every_closed_boundary(self) -> None:
        cases = (
            (request_mapping(grant_ref="forged"), "unknown_request_field"),
            (request_mapping(content={"record": {}, "verdict": {}, "grant_ref": "x"}),
             "unknown_content_field"),
        )
        for value, reason in cases:
            with self.subTest(reason=reason):
                with self.assertRaises(AdjudicationError) as caught:
                    AdjudicationAppendRequest.from_mapping(value)
                self.assertEqual(caught.exception.reason_code, reason)

        nested = request_mapping()
        nested["content"]["verdict"]["grant_ref"] = "forged"
        with self.assertRaises(AdjudicationError) as caught:
            AdjudicationAppendRequest.from_mapping(nested)
        self.assertEqual(caught.exception.reason_code, "unknown_verdict_field")

    def test_missing_required_field_is_rejected(self) -> None:
        value = request_mapping()
        del value["auth_ref"]
        with self.assertRaises(AdjudicationError) as caught:
            AdjudicationAppendRequest.from_mapping(value)
        self.assertEqual(caught.exception.reason_code, "missing_request_field")

    def test_production_auth_ref_rules_are_fail_closed(self) -> None:
        with self.assertRaises(AdjudicationError) as missing:
            AdjudicationAppendRequest.from_mapping(
                request_mapping(event_class="production", auth_ref=None)
            )
        self.assertEqual(missing.exception.reason_code, "invalid_auth_ref")

        with self.assertRaises(AdjudicationError) as forged:
            AdjudicationAppendRequest.from_mapping(
                request_mapping(event_class="synthetic", auth_ref="forged-grant")
            )
        self.assertEqual(forged.exception.reason_code, "invalid_auth_ref")

        accepted = AdjudicationAppendRequest.from_mapping(
            request_mapping(event_class="production", auth_ref="grant-1")
        )
        self.assertEqual(accepted.auth_ref, "grant-1")


class AdjudicationSinkTests(unittest.TestCase):
    def setUp(self) -> None:
        self.core = FakeLedger()
        self.appender = LedgerEventAppender(self.core, request_type=FakeRequest)

    def test_i2_receipt_constructor_must_be_injected(self) -> None:
        with self.assertRaises(AdjudicationError) as caught:
            AdjudicationLedgerSink(self.appender, stream="adjudication")
        self.assertEqual(caught.exception.reason_code, "receipt_type_required")

    def test_valid_quorum_maps_through_envelope_to_i2_receipt(self) -> None:
        sink = AdjudicationLedgerSink(
            self.appender,
            stream="adjudication",
            auth_ref=None,
            event_class="synthetic",
            parents=("stream-A:1",),
            receipt_type=AdjudicationReceipt,
        )
        selected_verdict = verdict()
        receipt = sink.append(record(), selected_verdict)
        self.assertTrue(receipt.accepted)
        self.assertEqual(receipt.adjudication_ref, "adjudication:1")
        self.assertEqual(receipt.reason, "ok")
        self.assertIs(receipt.verdict, selected_verdict)
        self.assertEqual(self.core.transaction_entries, 1)
        self.assertEqual(self.core.transaction_exits, 1)
        self.assertEqual(len(self.core.requests), 1)
        request = self.core.requests[0]
        self.assertEqual(request.event_type, ADJUDICATION_APPEND_EVENT_TYPE)
        self.assertEqual(request.op_id, "adjudication:adj-1")
        self.assertEqual(request.actor, "human-coordinator")
        self.assertEqual(request.event_class, "synthetic")
        self.assertIsNone(request.auth_ref)
        self.assertEqual(request.parents, ("stream-A:1",))
        self.assertEqual(set(request.content), {"record", "verdict"})
        self.assertEqual(request.content["record"]["adjudication_id"], "adj-1")
        self.assertTrue(request.content["verdict"]["valid"])

    def test_non_allow_verdict_never_fabricates_append_or_auth_ref(self) -> None:
        sink = AdjudicationLedgerSink(
            self.appender,
            stream="adjudication",
            auth_ref="configured-grant",
            event_class="production",
            receipt_type=AdjudicationReceipt,
        )
        selected_verdict = verdict(valid=False)
        receipt = sink.append(record(), selected_verdict)
        self.assertFalse(receipt.accepted)
        self.assertIsNone(receipt.adjudication_ref)
        self.assertEqual(receipt.reason, "quorum missing")
        self.assertIs(receipt.verdict, selected_verdict)
        self.assertEqual(self.core.requests, [])
        self.assertEqual(self.core.events, [])
        self.assertEqual(self.core.transaction_entries, 0)

    def test_same_adjudication_replay_returns_first_location(self) -> None:
        sink = AdjudicationLedgerSink(
            self.appender,
            stream="adjudication",
            receipt_type=AdjudicationReceipt,
        )
        first = sink.append(record(), verdict())
        second = sink.append(record(), verdict())
        self.assertTrue(first.accepted)
        self.assertTrue(second.accepted)
        self.assertEqual(second.adjudication_ref, first.adjudication_ref)
        self.assertEqual(second.reason, "idempotent_replay")
        self.assertEqual(len(self.core.events), 1)

    def test_core_rejection_never_returns_a_success_receipt(self) -> None:
        self.core.reject_reason = "ledger_frozen"
        sink = AdjudicationLedgerSink(
            self.appender,
            stream="adjudication",
            receipt_type=AdjudicationReceipt,
        )
        with self.assertRaises(Exception) as caught:
            sink.append(record(), verdict())
        self.assertEqual(getattr(caught.exception, "reason_code", None), "ledger_frozen")
        self.assertEqual(self.core.events, [])


if __name__ == "__main__":
    unittest.main()

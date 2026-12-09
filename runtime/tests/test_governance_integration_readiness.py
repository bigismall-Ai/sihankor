"""Contract tests for the Team B v0.4 adapter-preparation seam.

These tests use only in-memory fakes and temporary artifact directories.  They
do not import a Team A v0.4 API and do not touch production storage.
"""
from __future__ import annotations

import ast
import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path


from governance_integration import (  # noqa: E402
    ACCEPTOR_IDENTITY,
    APPEND_ENVELOPE_SCHEMA,
    APPROVER_IDENTITY,
    CHECKPOINT_REF_SCOPE,
    CONTROL_REJECTION_RECEIPT_SCHEMA,
    DECISION_CLAIM_SCHEMA,
    FINAL_WIRING_STATUS,
    HIGH_RISK_APPROVALS,
    HUMAN_AUTHORIZATION_MODE,
    INDEPENDENT_ACCEPTANCE_MODEL,
    LEDGER_CONTROL_AUTHORITY,
    PACKAGE_REF_SCOPE,
    PRODUCTION_UNFREEZE_ENABLED,
    READY_FOR_V04_WIRING,
    REQUESTER_IDENTITY,
    REQUIRED_APPROVALS,
    RESUME_EVIDENCE_SCHEMA,
    SECOND_HUMAN_APPROVAL_REQUIRED,
    V04_SCOPE,
    AppendEnvelope,
    AppendError,
    AuthorizationRequest,
    BlockedAcceptanceFact,
    CheckpointAuthority,
    CheckpointControlRef,
    CheckpointBinding,
    CheckpointReceipt,
    CheckpointRequest,
    CommittedProjectionSource,
    CompensationRecord,
    ConsumeResult,
    ConsumptionControlStore,
    ConsumptionCoordinator,
    ConsumptionError,
    ControlRejectionReceipt,
    ContractError,
    DecisionClaimError,
    DecisionClaimGate,
    DecisionClaimTransport,
    DecisionClaimUnavailable,
    DecisionClaimV2,
    DeviceController,
    DeviceEventRef,
    FlowResult,
    FreezeReceipt,
    FreezeRequest,
    FreezeStateUnavailable,
    Grant,
    GrantConsumer,
    HumanApprovalPolicy,
    LedgerEventAppender,
    LightSnapshot,
    OpaqueRef,
    ProjectionError,
    ProjectionExportRequest,
    RawEventRow,
    ReadinessError,
    RecoverySwitch,
    ResumeAuthorizationEvidence,
    SwitchReceipt,
    TransportReceipt,
    UnfreezeAuthorizationProof,
    UnfreezeAuthorizer,
    UnfreezeCoordinator,
    V04Signoff,
    WriteAssertions,
    WriteDelta,
    assess_readiness,
    assess_resume_authorization,
    decode_decision_claim,
    encode_decision_claim,
    project_committed,
    required_artifacts,
    require_ready,
    run_callable_probe,
    verify_readiness,
)
from governance_integration.fake_adapters import (  # noqa: E402
    FakeCheckpointAuthority,
    FakeConsumptionControlStore,
    FakeDecisionClaimTransport,
    FakeDeviceController,
    FakeGrantConsumer,
    FakeHumanApprovalProvider,
    FakeLedgerAppender,
    FakeProjectionSource,
    FakeRecoverySwitch,
    FakeUnfreezeAuthorizer,
)
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
PY_DIR = PATHS.get("toolkit_devices")


def opaque(local_id: str, *, copy_id: str = "copy-A", source_id: str = "device-A") -> OpaqueRef:
    return OpaqueRef(copy_id, source_id, local_id)


def envelope(op_id: str = "op-1", **overrides) -> AppendEnvelope:
    values = {
        "op_id": op_id,
        "actor": "executor",
        "event_type": "test.event",
        "event_class": "production",
        "device": "device-A",
        "stream": "stream-A",
        "auth_ref": "grant-1",
        "time": "2026-12-05T00:00:00Z",
        "content_type": "bytes",
        "content": b"payload",
    }
    values.update(overrides)
    return AppendEnvelope(**values)


def grant(*, attempt: int = 1, manual_consume=None, manual_rollback=None) -> Grant:
    return Grant(
        grant_ref="grant-1",
        work_order_id="WO-1",
        version=1,
        target="prod",
        operation="write",
        scope="file:x",
        expected_state_version=1,
        risk="low",
        requester="alice",
        expires_at="2026-12-05T01:00:00Z",
        provider_id="provider-1",
        provider_version="1",
        attempt=attempt,
        manual_consume=manual_consume,
        manual_rollback=manual_rollback,
    )


def request() -> AuthorizationRequest:
    return AuthorizationRequest(
        work_order_id="WO-1",
        version=1,
        target="prod",
        operation="write",
        scope="file:x",
        expected_state_version=1,
        risk="low",
        requester="alice",
        expires_at="2026-12-05T01:00:00Z",
        operation_id="op-1",
        executor="executor",
    )


def consume_result(*, status: str = "CONSUMED", consumed: bool = True, attempt: int = 1) -> ConsumeResult:
    return ConsumeResult(
        consumed=consumed,
        grant_ref="grant-1",
        work_order_id="WO-1",
        operation_id="op-1",
        attempt=attempt,
        status=status,
        reason="" if status == "CONSUMED" else status.lower(),
    )


def raw_row(
    events_id: int,
    seq: int,
    op_id: str,
    *,
    state: str = "COMMITTED",
    external: bool = False,
    target_op_id: str | None = None,
    content: bytes = b"payload",
    content_type: str = "bytes",
    parents: tuple[str, ...] = (),
) -> RawEventRow:
    return RawEventRow(
        events_id=events_id,
        stream="stream-A",
        seq=seq,
        op_id=op_id,
        actor="tester",
        device="device-A",
        auth_ref=None,
        expected_version=None,
        content=content,
        content_type=content_type,
        parents=parents,
        event_class="synthetic",
        time="2026-12-05T00:00:00Z",
        object_key=None,
        state=state,
        external=external,
        target_op_id=target_op_id,
        event_type="test.event",
    )


def projection_request(*, control_refs=()) -> ProjectionExportRequest:
    return ProjectionExportRequest(
        device_id="device-A",
        package_ref=opaque("package-1"),
        inventory_ref=opaque("inventory-1"),
        control_refs=tuple(control_refs),
    )


def checkpoint_request(*, through: int = 0) -> CheckpointRequest:
    return CheckpointRequest(
        checkpoint_ref=opaque("checkpoint-1"),
        device_id="device-A",
        scope=V04_SCOPE,
        through_local_seq=through,
        inventory_ref=opaque("inventory-1"),
    )


def freeze_request(*, control_id: str = "freeze-1", device_id: str = "device-A") -> FreezeRequest:
    return FreezeRequest(
        control_id=control_id,
        device_id=device_id,
        action="freeze",
        actor="tester",
        reason="test freeze",
    )


def unfreeze_request(*, control_id: str = "unfreeze-1") -> FreezeRequest:
    return FreezeRequest(
        control_id=control_id,
        device_id="device-A",
        action="unfreeze",
        actor="tester",
        reason="test unfreeze",
        authorization_ref="grant-1",
    )


def decision_claim() -> DecisionClaimV2:
    return DecisionClaimV2(
        schema_version=DECISION_CLAIM_SCHEMA,
        claim_id="claim-1",
        device_id="device-A",
        slot="acceptance.conclusion",
        conclusion_bytes=b'{"state":"accepted"}',
        supersedes=DeviceEventRef("device-A", 1),
        source_event_ref=DeviceEventRef("device-A", 2),
        created_at="2026-12-05T00:00:00Z",
    )


class ProtocolContractTests(unittest.TestCase):
    def test_protocols_are_runtime_checkable(self) -> None:
        protocols = (
            CommittedProjectionSource,
            DeviceController,
            CheckpointAuthority,
            LedgerEventAppender,
            GrantConsumer,
            ConsumptionControlStore,
            RecoverySwitch,
            DecisionClaimTransport,
            UnfreezeAuthorizer,
        )
        for protocol in protocols:
            with self.subTest(protocol=protocol.__name__):
                self.assertTrue(getattr(protocol, "_is_protocol", False))
                self.assertTrue(getattr(protocol, "_is_runtime_protocol", False))

    def test_fake_adapters_satisfy_real_protocols(self) -> None:
        controller = FakeDeviceController("device-A")
        control_store = FakeConsumptionControlStore()
        appender = FakeLedgerAppender(device_controller=controller, control_store=control_store)
        consumer = FakeGrantConsumer(consume_result())
        switch = FakeRecoverySwitch(
            SwitchReceipt(
                round_id="r1",
                committed=True,
                uncertain=False,
                active="generations/g1",
                marker_head=1,
            )
        )
        authorizer = FakeUnfreezeAuthorizer(
            UnfreezeAuthorizationProof(
                kind="manual_approval",
                principal="approver",
                device_id="device-A",
                control_seq=1,
                expires_at="2026-12-05T01:00:00Z",
                reference="grant-1",
                verified=True,
            )
        )
        self.assertIsInstance(FakeProjectionSource([]), CommittedProjectionSource)
        self.assertIsInstance(controller, DeviceController)
        self.assertIsInstance(FakeCheckpointAuthority(controller), CheckpointAuthority)
        self.assertIsInstance(appender, LedgerEventAppender)
        self.assertIsInstance(consumer, GrantConsumer)
        self.assertIsInstance(control_store, ConsumptionControlStore)
        self.assertIsInstance(switch, RecoverySwitch)
        self.assertIsInstance(FakeDecisionClaimTransport(), DecisionClaimTransport)
        self.assertIsInstance(authorizer, UnfreezeAuthorizer)


class ProjectionTests(unittest.TestCase):
    def test_native_and_external_committed_projection_is_stable(self) -> None:
        rows = (
            raw_row(10, 1, "native-1"),
            raw_row(
                20,
                2,
                "external-1",
                state="APPLYING",
                external=True,
                content=b"business-payload",
            ),
            raw_row(
                30,
                3,
                "external-1::external::COMMITTED",
                target_op_id="external-1",
                content_type="json",
                content=b'{"external_resolution":"COMMITTED","target_op_id":"external-1"}',
            ),
        )
        source = FakeProjectionSource(rows)
        first = source.export_package(projection_request())
        second = source.export_package(projection_request())

        self.assertEqual(first.canonical_bytes, second.canonical_bytes)
        self.assertEqual([record.local_seq for record in first.records], [1, 2])
        self.assertEqual([record.op_id for record in first.records], ["native-1", "external-1"])
        projected = first.records[1]
        self.assertEqual(projected.content, b"business-payload")
        self.assertEqual(projected.page_schema, "i2-projected-event-page/v2")
        framed = projected.page_bytes.split(b"\x00", 1)[1]
        header_length = struct.unpack(">Q", framed[:8])[0]
        page_header = json.loads(framed[8 : 8 + header_length])
        self.assertEqual(page_header["source_anchor"]["events_id"], 20)
        self.assertEqual(page_header["resolution"]["events_id"], 30)
        self.assertEqual(len(first.records), 2)

    def test_aborted_external_is_excluded_without_sequence_gap(self) -> None:
        rows = (
            raw_row(10, 1, "native-1"),
            raw_row(20, 2, "external-abort", state="APPLYING", external=True),
            raw_row(
                30,
                3,
                "external-abort::external::ABORTED",
                state="ABORTED",
                target_op_id="external-abort",
                content_type="json",
                content=b'{"external_resolution":"ABORTED","target_op_id":"external-abort"}',
            ),
            raw_row(40, 4, "native-2"),
        )
        package = project_committed(rows, projection_request())
        self.assertEqual([record.op_id for record in package.records], ["native-1", "native-2"])
        self.assertEqual([record.local_seq for record in package.records], [1, 2])

    def test_unknown_and_pending_external_fail_closed(self) -> None:
        pending = (raw_row(20, 2, "external-pending", state="APPLYING", external=True),)
        with self.assertRaises(ProjectionError) as caught:
            project_committed(pending, projection_request())
        self.assertEqual(caught.exception.reason_code, "unresolved_external_operation")

        unknown = (
            raw_row(20, 2, "external-unknown", state="APPLYING", external=True),
            raw_row(
                30,
                3,
                "external-unknown::external::UNKNOWN",
                state="UNKNOWN",
                target_op_id="external-unknown",
                content_type="json",
                content=b'{"external_resolution":"UNKNOWN","target_op_id":"external-unknown"}',
            ),
        )
        with self.assertRaises(ProjectionError) as caught:
            project_committed(unknown, projection_request())
        self.assertEqual(caught.exception.reason_code, "unresolved_external_unknown")

    def test_unknown_to_terminal_requires_manual_confirmation_reference(self) -> None:
        def rows(final_state: str, confirmation: str | None = None):
            original = raw_row(20, 2, "external-1", state="APPLYING", external=True)
            unknown_payload = {
                "external_resolution": "UNKNOWN",
                "target_op_id": "external-1",
            }
            terminal_payload = {
                "external_resolution": final_state,
                "target_op_id": "external-1",
            }
            if confirmation is not None:
                terminal_payload["manual_confirmation"] = confirmation
            unknown = raw_row(
                30,
                3,
                "external-1::external::UNKNOWN",
                state="UNKNOWN",
                target_op_id="external-1",
                content_type="json",
                content=json.dumps(unknown_payload).encode("utf-8"),
            )
            terminal = raw_row(
                40,
                4,
                f"external-1::external::{final_state}",
                state=final_state,
                target_op_id="external-1",
                content_type="json",
                content=json.dumps(terminal_payload).encode("utf-8"),
            )
            return original, unknown, terminal

        for final_state in ("COMMITTED", "ABORTED"):
            for confirmation in (None, ""):
                with self.subTest(final_state=final_state, confirmation=confirmation):
                    with self.assertRaises(ProjectionError) as caught:
                        project_committed(rows(final_state, confirmation), projection_request())
                    self.assertEqual(caught.exception.reason_code, "manual_confirmation_required")

        committed = project_committed(
            rows("COMMITTED", "user-approval-1"),
            projection_request(),
        )
        self.assertEqual([record.op_id for record in committed.records], ["external-1"])
        aborted = project_committed(
            rows("ABORTED", "user-approval-1"),
            projection_request(),
        )
        self.assertEqual(aborted.records, ())

    def test_parent_closure_and_duplicate_parent_policy(self) -> None:
        rows = (
            raw_row(10, 1, "parent"),
            raw_row(20, 2, "child", parents=("stream-A:1",)),
        )
        package = project_committed(rows, projection_request())
        parent = package.records[1].parent_refs[0]
        self.assertEqual((parent.device_id, parent.local_seq, parent.stream, parent.seq), ("device-A", 1, "stream-A", 1))

        duplicate = (
            raw_row(10, 1, "parent"),
            raw_row(20, 2, "child", parents=("stream-A:1", "stream-A:1")),
        )
        with self.assertRaises(ProjectionError) as caught:
            project_committed(duplicate, projection_request())
        self.assertEqual(caught.exception.reason_code, "duplicate_parent_ref")

    def test_wrong_row_type_is_rejected(self) -> None:
        with self.assertRaises(ProjectionError) as caught:
            project_committed(({"events_id": 1},), projection_request())
        self.assertEqual(caught.exception.reason_code, "invalid_row_type")


class CheckpointAndFreezeTests(unittest.TestCase):
    def test_checkpoint_ref_is_persistent_unique_and_idempotent(self) -> None:
        authority = FakeCheckpointAuthority()
        req = checkpoint_request()
        first = authority.write_checkpoint(req)
        replay = authority.write_checkpoint(req)
        self.assertIsInstance(first, CheckpointReceipt)
        self.assertIsInstance(replay, CheckpointReceipt)
        self.assertEqual(first.reason_code, "ok")
        self.assertEqual(replay.reason_code, "idempotent_replay")
        self.assertEqual(authority.control_count, 1)
        self.assertEqual(CHECKPOINT_REF_SCOPE, "single_i1_device_database")
        self.assertEqual(PACKAGE_REF_SCOPE, "single_reconcile_request")

        conflict = authority.write_checkpoint(replace(req, through_local_seq=1))
        self.assertIsInstance(conflict, ControlRejectionReceipt)
        self.assertEqual(conflict.reason_code, "checkpoint_ref_conflict")
        self.assertEqual(authority.control_count, 1)
        self.assertEqual(authority.read_checkpoint(req.checkpoint_ref, "device-A").through_local_seq, 0)

    def test_frozen_checkpoint_is_allowed_with_control_delta_only(self) -> None:
        controller = FakeDeviceController("device-A")
        appender = FakeLedgerAppender(device_controller=controller)
        authority = FakeCheckpointAuthority(controller)
        appender.append(envelope("before-freeze"))
        frozen = controller.freeze(freeze_request())
        self.assertIsInstance(frozen, FreezeReceipt)

        before_business = len(appender.events)
        before_controls = authority.control_count
        receipt = authority.write_checkpoint(checkpoint_request())
        self.assertIsInstance(receipt, CheckpointReceipt)
        self.assertTrue(controller.is_frozen())
        self.assertEqual(len(appender.events), before_business)
        self.assertEqual(authority.control_count - before_controls, 1)
        self.assertEqual(WriteDelta(business=0, controls=1, files=0), WriteDelta(0, 1, 0))

    def test_checkpoint_control_ref_is_not_a_business_record(self) -> None:
        authority = FakeCheckpointAuthority()
        accepted = authority.write_checkpoint(checkpoint_request())
        self.assertIsInstance(accepted, CheckpointReceipt)
        checkpoint = authority.read_checkpoint(checkpoint_request().checkpoint_ref, "device-A")
        control_ref = CheckpointControlRef(
            control_type="checkpoint",
            control_ref=checkpoint.checkpoint_ref,
            binding=CheckpointBinding(
                device_id=checkpoint.device_id,
                scope=checkpoint.scope,
                through_local_seq=checkpoint.through_local_seq,
                inventory_ref=checkpoint.inventory_ref,
            ),
        )
        package = project_committed((), projection_request(control_refs=(control_ref,)))
        self.assertEqual(package.records, ())
        self.assertEqual(package.inventory.entries, ())
        self.assertEqual(package.control_refs, (control_ref,))
        self.assertEqual(package.to_dict()["control_refs"][0]["control_type"], "checkpoint")

    def test_append_receipt_freeze_replay_and_conflicts(self) -> None:
        controller = FakeDeviceController("device-A")
        appender = FakeLedgerAppender(device_controller=controller)
        original = envelope("stable")
        first = appender.append(original)
        self.assertTrue(first.accepted)
        self.assertTrue(first.created)
        self.assertEqual(APPEND_ENVELOPE_SCHEMA, "append-envelope/v1")

        self.assertIsInstance(controller.freeze(freeze_request()), FreezeReceipt)
        replay = appender.append(original)
        self.assertTrue(replay.accepted)
        self.assertFalse(replay.created)
        self.assertEqual(replay.reason_code, "idempotent_replay")
        self.assertEqual(replay.first_receipt_bytes, first.first_receipt_bytes)

        changed = appender.append(envelope("stable", content=b"different"))
        self.assertFalse(changed.accepted)
        self.assertEqual(changed.reason_code, "op_id_reuse")
        new_op = appender.append(envelope("new-op"))
        self.assertFalse(new_op.accepted)
        self.assertEqual(new_op.reason_code, "ledger_frozen")
        wrong_device = appender.append(envelope("wrong-device", device="device-B"))
        self.assertFalse(wrong_device.accepted)
        self.assertEqual(wrong_device.reason_code, "device_mismatch")

    def test_freeze_state_unavailable_raises(self) -> None:
        controller = FakeDeviceController("device-A")
        controller.fail_reads = True
        with self.assertRaises(FreezeStateUnavailable):
            controller.is_frozen()

    def test_rejected_control_uses_independent_receipt_shape(self) -> None:
        controller = FakeDeviceController("device-A")
        rejected = controller.freeze(freeze_request(device_id="device-B"))
        self.assertIsInstance(rejected, ControlRejectionReceipt)
        self.assertNotIsInstance(rejected, FreezeReceipt)
        self.assertEqual(rejected.schema_version, CONTROL_REJECTION_RECEIPT_SCHEMA)
        self.assertEqual(rejected.reason_code, "invalid_request")
        self.assertEqual(rejected.action, "freeze")

    def test_wrong_envelope_type_and_missing_production_auth_fail_closed(self) -> None:
        with self.assertRaises(ContractError):
            envelope("bad-production", auth_ref=None)
        appender = FakeLedgerAppender()
        with self.assertRaises(AppendError):
            appender.append({"op_id": "not-an-envelope"})  # type: ignore[arg-type]


class UnfreezeAuthorizationTests(unittest.TestCase):
    def _proof(self, **overrides) -> UnfreezeAuthorizationProof:
        values = {
            "kind": "manual_approval",
            "principal": "approver",
            "device_id": "device-A",
            "control_seq": 1,
            "expires_at": "2026-12-05T01:00:00Z",
            "reference": "grant-1",
            "verified": True,
        }
        values.update(overrides)
        return UnfreezeAuthorizationProof(**values)

    def test_unknown_authorizer_result_never_reaches_i1(self) -> None:
        controller = FakeDeviceController("device-A")
        frozen = controller.freeze(freeze_request())
        self.assertIsInstance(frozen, FreezeReceipt)
        authorizer = FakeUnfreezeAuthorizer(object())  # type: ignore[arg-type]
        coordinator = UnfreezeCoordinator(controller=controller, authorizer=authorizer)
        receipt = coordinator.unfreeze(unfreeze_request(), current_control_seq=frozen.control_seq)
        self.assertIsInstance(receipt, ControlRejectionReceipt)
        self.assertEqual(receipt.reason_code, "authorization_required")
        self.assertTrue(controller.is_frozen())

    def test_valid_integration_authorization_allows_unfreeze(self) -> None:
        controller = FakeDeviceController("device-A")
        frozen = controller.freeze(freeze_request())
        self.assertIsInstance(frozen, FreezeReceipt)
        authorizer = FakeUnfreezeAuthorizer(self._proof(control_seq=frozen.control_seq))
        coordinator = UnfreezeCoordinator(controller=controller, authorizer=authorizer)
        receipt = coordinator.unfreeze(unfreeze_request(), current_control_seq=frozen.control_seq)
        self.assertIsInstance(receipt, FreezeReceipt)
        self.assertTrue(receipt.accepted)
        self.assertFalse(controller.is_frozen())
        self.assertEqual(authorizer.calls, 1)
        self.assertFalse(PRODUCTION_UNFREEZE_ENABLED)

    def test_false_unknown_expired_or_mismatched_proof_never_reaches_i1(self) -> None:
        bad_proofs = (
            self._proof(verified=False),
            self._proof(expires_at="2026-12-04T00:00:00Z"),
            self._proof(control_seq=2),
            self._proof(reference="other-grant"),
        )
        for proof in bad_proofs:
            with self.subTest(proof=proof):
                controller = FakeDeviceController("device-A")
                frozen = controller.freeze(freeze_request())
                self.assertIsInstance(frozen, FreezeReceipt)
                authorizer = FakeUnfreezeAuthorizer(proof)
                coordinator = UnfreezeCoordinator(controller=controller, authorizer=authorizer)
                receipt = coordinator.unfreeze(unfreeze_request(), current_control_seq=frozen.control_seq)
                self.assertIsInstance(receipt, ControlRejectionReceipt)
                self.assertEqual(receipt.reason_code, "authorization_required")
                self.assertTrue(controller.is_frozen())


class GrantConsumerFlowTests(unittest.TestCase):
    def _coordinator(self, *, result=None, rollback_result=False, consumer=None):
        control_store = FakeConsumptionControlStore()
        controller = FakeDeviceController("device-A")
        appender = FakeLedgerAppender(device_controller=controller, control_store=control_store)
        selected_consumer = consumer or FakeGrantConsumer(result or consume_result(), rollback_result)
        coordinator = ConsumptionCoordinator(
            appender=appender,
            control_store=control_store,
            consumer=selected_consumer,
        )
        return coordinator, appender, control_store, selected_consumer

    def test_ledger_write_success_orders_control_and_business_writes(self) -> None:
        coordinator, appender, control_store, consumer = self._coordinator()
        result = coordinator.run_ledger_write(
            grant=grant(),
            request=request(),
            business_envelope=envelope("op-1"),
        )
        self.assertEqual(result.state, "COMMITTED")
        self.assertEqual(consumer.consume_calls, 1)
        self.assertEqual(consumer.rollback_calls, 0)
        self.assertEqual(control_store.operation_log, [("intent", "op-1"), ("result", "op-1")])
        self.assertEqual([item[0] for item in appender.operation_log], ["append", "append"])
        self.assertEqual([item[1] for item in appender.operation_log], ["op-1::authorization.consumed", "op-1"])
        self.assertEqual(result.result.authorization_event_ref, appender.events[0][1].event_ref)
        self.assertEqual(result.result.business_event_ref, appender.events[1][1].event_ref)
        self.assertEqual(result.business_event_ref, appender.events[1][1].event_ref)
        self.assertEqual(control_store.authority, LEDGER_CONTROL_AUTHORITY)
        self.assertEqual(
            [receipt.action for receipt in control_store.receipts],
            ["authorization.consume.intent", "authorization.consume.result"],
        )
        self.assertTrue(all(receipt.authority == LEDGER_CONTROL_AUTHORITY for receipt in control_store.receipts))

    def test_injected_and_manual_consumers_are_mutually_exclusive(self) -> None:
        coordinator, _, control_store, consumer = self._coordinator()
        with self.assertRaises(ConsumptionError) as caught:
            coordinator.run_ledger_write(
                grant=grant(manual_consume=lambda op: consume_result(), manual_rollback=lambda op: True),
                request=request(),
                business_envelope=envelope("op-1"),
            )
        self.assertEqual(str(caught.exception), "dual_consumer")
        self.assertEqual(control_store.intents, ())
        self.assertEqual(consumer.consume_calls, 0)

    def test_manual_flow_uses_only_manual_callbacks(self) -> None:
        calls = {"consume": 0, "rollback": 0}

        def manual_consume(operation_id):
            calls["consume"] += 1
            return consume_result()

        def manual_rollback(operation_id):
            calls["rollback"] += 1
            return True

        coordinator, appender, control_store, _ = self._coordinator(consumer=None)
        # Rebuild without an injected consumer; the helper's default is external.
        coordinator = ConsumptionCoordinator(appender=appender, control_store=control_store, consumer=None)
        result = coordinator.run_ledger_write(
            grant=grant(attempt=0, manual_consume=manual_consume, manual_rollback=manual_rollback),
            request=request(),
            business_envelope=envelope("op-1"),
        )
        self.assertEqual(result.state, "COMMITTED")
        self.assertEqual(calls, {"consume": 1, "rollback": 0})
        self.assertEqual(control_store.intents[0].consumer_mode, "manual")

    def test_rejected_result_has_no_business_event_and_no_compensation(self) -> None:
        coordinator, appender, control_store, consumer = self._coordinator(
            result=consume_result(status="REJECTED", consumed=False)
        )
        result = coordinator.run_ledger_write(
            grant=grant(),
            request=request(),
            business_envelope=envelope("op-1"),
        )
        self.assertEqual(result.state, "REJECTED")
        self.assertEqual(appender.events, ())
        self.assertEqual(consumer.rollback_calls, 0)
        self.assertEqual(control_store.results[0].status, "REJECTED")

    def test_recovery_switch_commits_active_before_consume_and_never_rolls_back(self) -> None:
        control_store = FakeConsumptionControlStore()
        controller = FakeDeviceController("device-A")
        appender = FakeLedgerAppender(device_controller=controller, control_store=control_store)
        consumer = FakeGrantConsumer(consume_result(), rollback_result=True)
        switch = FakeRecoverySwitch(
            SwitchReceipt(
                round_id="r1",
                committed=True,
                uncertain=False,
                active="generations/g1",
                marker_head=1,
            )
        )
        coordinator = ConsumptionCoordinator(
            appender=appender,
            control_store=control_store,
            consumer=consumer,
            recovery_switch=switch,
        )
        result = coordinator.run_recovery_switch(
            grant=grant(),
            request=request(),
            round_id="r1",
            gen_id="g1",
            source_active="generations/g0",
            target_active="generations/g1",
            marker_head=1,
        )
        self.assertEqual(result.state, "SWITCH_CONSUMED")
        self.assertEqual(switch.calls, 1)
        self.assertEqual(consumer.consume_calls, 1)
        self.assertEqual(consumer.rollback_calls, 0)
        self.assertEqual(control_store.intents[0].flow, "recovery_switch")
        self.assertEqual(control_store.intents[0].source_active, "generations/g0")
        self.assertEqual(control_store.intents[0].target_active, "generations/g1")

    def test_recovery_switch_failure_halts_without_retry_or_rollback(self) -> None:
        control_store = FakeConsumptionControlStore()
        controller = FakeDeviceController("device-A")
        appender = FakeLedgerAppender(device_controller=controller, control_store=control_store)
        consumer = FakeGrantConsumer(consume_result(), rollback_result=True)
        consumer.consume_error = RuntimeError("provider failed")
        switch = FakeRecoverySwitch(
            SwitchReceipt(
                round_id="r1",
                committed=True,
                uncertain=False,
                active="generations/g1",
                marker_head=1,
            )
        )
        coordinator = ConsumptionCoordinator(
            appender=appender,
            control_store=control_store,
            consumer=consumer,
            recovery_switch=switch,
        )
        result = coordinator.run_recovery_switch(
            grant=grant(),
            request=request(),
            round_id="r1",
            gen_id="g1",
            source_active="generations/g0",
            target_active="generations/g1",
            marker_head=1,
        )
        self.assertEqual(result.state, "HALTED")
        self.assertEqual(result.reason_code, "switch_consume_uncertain")
        self.assertEqual(consumer.consume_calls, 1)
        self.assertEqual(consumer.rollback_calls, 0)

    def test_compensation_false_is_unknown(self) -> None:
        coordinator, appender, control_store, consumer = self._coordinator(rollback_result=False)
        appender.fail_append_op_ids.add("op-1")
        result = coordinator.run_ledger_write(
            grant=grant(),
            request=request(),
            business_envelope=envelope("op-1"),
        )
        self.assertEqual(result.state, "COMPENSATION_UNKNOWN")
        self.assertEqual(result.reason_code, "compensation_unknown")
        self.assertIsInstance(result.compensation, CompensationRecord)
        self.assertFalse(result.compensation.confirmed)
        self.assertEqual(consumer.rollback_calls, 1)
        self.assertEqual(appender.events, ())
        self.assertEqual(control_store.results, ())

    def test_compensation_true_is_confirmed_only_with_control_record(self) -> None:
        coordinator, appender, control_store, consumer = self._coordinator(rollback_result=True)
        appender.fail_append_op_ids.add("op-1")
        result = coordinator.run_ledger_write(
            grant=grant(),
            request=request(),
            business_envelope=envelope("op-1"),
        )
        self.assertEqual(result.state, "COMPENSATED")
        self.assertTrue(result.compensation.confirmed)
        self.assertEqual(consumer.rollback_calls, 1)
        self.assertEqual(appender.events, ())
        self.assertEqual(control_store.compensations, (result.compensation,))

    def test_compensation_exception_is_unknown(self) -> None:
        coordinator, appender, _, consumer = self._coordinator(rollback_result=True)
        appender.fail_append_op_ids.add("op-1")
        consumer.rollback_error = RuntimeError("rollback failed")
        result = coordinator.run_ledger_write(
            grant=grant(),
            request=request(),
            business_envelope=envelope("op-1"),
        )
        self.assertEqual(result.state, "COMPENSATION_UNKNOWN")
        self.assertEqual(result.compensation.rollback_outcome, "error")

    def test_malformed_consume_result_and_replay_fail_closed(self) -> None:
        coordinator, _, _, consumer = self._coordinator(rollback_result=False)
        consumer.result = {"consumed": True}
        malformed = coordinator.run_ledger_write(
            grant=grant(),
            request=request(),
            business_envelope=envelope("op-1"),
        )
        self.assertEqual(malformed.state, "COMPENSATION_UNKNOWN")

        coordinator, _, _, consumer = self._coordinator(
            result=consume_result(status="REPLAY", consumed=False)
        )
        replay = coordinator.run_ledger_write(
            grant=grant(),
            request=request(),
            business_envelope=envelope("op-1"),
        )
        self.assertEqual(replay.state, "UNCERTAIN")
        self.assertEqual(replay.reason_code, "operation_replay_conflict")
        self.assertEqual(consumer.rollback_calls, 0)

    def test_missing_transaction_fails_before_intent_or_consumption(self) -> None:
        class NoTransactionAppender:
            writer_id = "device-A"

            def append(self, envelope):
                raise AssertionError("must not append")

            def preview_next_ref(self, stream, *, offset=0):
                return DeviceEventRef("device-A", offset + 1)

        with self.assertRaises(ConsumptionError) as caught:
            ConsumptionCoordinator(
                appender=NoTransactionAppender(),
                control_store=FakeConsumptionControlStore(),
                consumer=FakeGrantConsumer(consume_result()),
            )
        self.assertEqual(str(caught.exception), "transaction_required")

    def test_allow_blocked_is_quarantine_and_all_lights_are_false(self) -> None:
        fact = BlockedAcceptanceFact(
            request_id="request-1",
            decision_status="ALLOW",
            event_class="quarantine",
            auth_ref=None,
            reason_code="evidence_not_ready",
        )
        lights = fact.lights()
        self.assertEqual(lights.production_gate, "BLOCKED")
        self.assertFalse(lights.authorized)
        self.assertFalse(lights.executed)
        self.assertFalse(lights.accepted)


class DecisionClaimTests(unittest.TestCase):
    def _gate(self, root: Path) -> DecisionClaimGate:
        schema = root / "decision-claim-v2.schema.json"
        golden = root / "decision-claim-v2.golden.json"
        schema.write_text(json.dumps({"$id": "urn:sihankor:decision-claim-v2"}), encoding="utf-8")
        golden.write_text(
            json.dumps({"schema_version": DECISION_CLAIM_SCHEMA, "vectors": [{}]}),
            encoding="utf-8",
        )
        return DecisionClaimGate(schema_path=schema, golden_path=golden)

    def test_v2_roundtrip_and_transport_preserve_exact_bytes(self) -> None:
        claim = decision_claim()
        raw = encode_decision_claim(claim)
        self.assertEqual(decode_decision_claim(raw), claim)
        transport = FakeDecisionClaimTransport()
        receipt = transport.transport(claim)
        self.assertTrue(receipt.accepted)
        self.assertEqual(receipt.transported_bytes, raw)

    def test_v1_supersedes_alias_is_rejected(self) -> None:
        with self.assertRaises(ContractError):
            DecisionClaimV2(
                schema_version=DECISION_CLAIM_SCHEMA,
                claim_id="claim-1",
                device_id="device-A",
                slot="acceptance.conclusion",
                conclusion_bytes=b"{}",
                supersedes="device-A:1",  # type: ignore[arg-type]
                source_event_ref=DeviceEventRef("device-A", 2),
                created_at="2026-12-05T00:00:00Z",
            )

    def test_gate_fails_closed_without_schema_or_golden(self) -> None:
        gate = DecisionClaimGate(schema_path=None, golden_path=None)
        with self.assertRaises(DecisionClaimUnavailable):
            gate.validate(decision_claim())

    def test_gate_and_transport_with_complete_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            gate = self._gate(Path(tmp))
            receipt = gate.transport(FakeDecisionClaimTransport(), decision_claim())
            self.assertTrue(receipt.accepted)
            self.assertEqual(receipt.transported_bytes, encode_decision_claim(decision_claim()))

    def test_transport_cannot_change_claim_bytes(self) -> None:
        class ChangingTransport:
            def transport(self, claim):
                return TransportReceipt(
                    transport_ref=opaque("transport-1"),
                    accepted=True,
                    reason_code="ok",
                    claim_id=claim.claim_id,
                    transported_bytes=b"changed",
                )

        with tempfile.TemporaryDirectory() as tmp:
            gate = self._gate(Path(tmp))
            with self.assertRaises(DecisionClaimError):
                gate.transport(ChangingTransport(), decision_claim())


class ReadinessTests(unittest.TestCase):
    def _complete_root(self, root: Path) -> None:
        for relative in required_artifacts():
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.suffix == ".json":
                path.write_text("{}\n", encoding="utf-8")
            elif path.suffix == ".py":
                path.write_text("pass\n", encoding="utf-8")
            else:
                path.write_text("v0.4 artifact\n", encoding="utf-8")

    def _signoff(self) -> V04Signoff:
        return V04Signoff(
            team_a=True,
            team_b=True,
            zcode=True,
            team_a_evidence="team-a-signoff",
            team_b_evidence="team-b-signoff",
            zcode_evidence="zcode-signoff",
        )

    def test_default_readiness_is_blocked(self) -> None:
        report = assess_readiness(None)
        self.assertFalse(report.ready)
        self.assertEqual(report.status, FINAL_WIRING_STATUS)
        self.assertEqual(report.final_wiring_status, "BLOCKED_PENDING_V04_SIGNOFF")
        self.assertIn("artifact_root", report.missing)
        self.assertIn("signoff.team_a", report.missing)
        with self.assertRaises(ReadinessError):
            require_ready(report)

    def test_complete_signed_artifacts_unlock_adapter_wiring_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._complete_root(root)
            report = assess_readiness(root, signoff=self._signoff())
            self.assertTrue(report.ready)
            self.assertEqual(report.status, READY_FOR_V04_WIRING)
            self.assertEqual(report.final_wiring_status, FINAL_WIRING_STATUS)
            require_ready(report)

    def test_missing_artifact_blocks_readiness(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._complete_root(root)
            (root / "schemas" / "decision-claim-v2.schema.json").unlink()
            report = assess_readiness(root, signoff=self._signoff())
            self.assertFalse(report.ready)
            self.assertIn("schemas/decision-claim-v2.schema.json", report.missing)

    def test_malformed_artifact_and_wrong_signoff_type_block_readiness(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._complete_root(root)
            (root / "golden-vectors.json").write_text("not-json", encoding="utf-8")
            report = assess_readiness(root, signoff=self._signoff())
            self.assertFalse(report.ready)
            self.assertTrue(any(item.startswith("golden-vectors.json:") for item in report.invalid))

            report = assess_readiness(root, signoff={"team_a": True})  # type: ignore[arg-type]
            self.assertFalse(report.ready)
            self.assertIn("signoff:type", report.invalid)

    def test_required_artifacts_cover_supplemental_ruling(self) -> None:
        required = set(required_artifacts())
        self.assertIn("CCR-ZCODE-SUPPLEMENTAL-RULING-001.md", required)
        self.assertIn("CCR-ZCODE-DIRECTION-CORRECTION-002.md", required)
        self.assertIn("event-type-registry-v1.json", required)
        self.assertIn("legacy-event-type-map-v1.json", required)
        self.assertIn("schemas/event-type-registry-v1.schema.json", required)
        self.assertIn("schemas/legacy-event-type-map-v1.schema.json", required)
        self.assertNotIn("event-type-migration-map.json", required)
        self.assertNotIn("schemas/i1-authorization-control-v1.schema.json", required)
        self.assertIn("schemas/control-rejection-receipt-v1.schema.json", required)
        self.assertIn("provider-v0.4-contract.md", required)
        self.assertIn("provider-v0.4-golden.json", required)
        self.assertIn("z7-target-manifest.json", required)
        self.assertIn("z7-dependency-manifest.txt", required)
        self.assertIn("z7-five-layer-gate.py", required)
        self.assertIn("redtest-harness-v0.4.json", required)


class ResumeAuthorizationTests(unittest.TestCase):
    """Production resume requires independent acceptance/closure and every preflight."""

    def _evidence(self, **overrides) -> ResumeAuthorizationEvidence:
        values = {
            "schema_version": RESUME_EVIDENCE_SCHEMA,
            "acceptance_model": "minimax-m3.1-flash",
            "independent_acceptance": True,
            "independent_closure": True,
            "acceptance_ref": "mcode-acceptance-1",
            "closure_ref": "mcode-closure-1",
            "human_approval_ref": "user-single-approval-1",
            "window_ref": "stop-write-window-1",
            "scope_ref": "production-scope-1",
            "v1_v2_green": True,
            "v04_signoff": True,
            "production_sentinel": True,
            "writer_lock": True,
            "db_holder_clear": True,
            "page_ledger": True,
            "master_precheck": True,
        }
        values.update(overrides)
        return ResumeAuthorizationEvidence(**values)

    def test_resume_positive_control_then_each_preflight_failure_blocks(self) -> None:
        evidence = self._evidence()
        positive = assess_resume_authorization(evidence)
        self.assertTrue(positive["authorized"])
        self.assertEqual(positive["status"], "RESUME_AUTHORIZED")
        self.assertFalse(positive["second_human_approval_required"])
        for field in (
            "production_sentinel",
            "writer_lock",
            "db_holder_clear",
            "page_ledger",
            "master_precheck",
        ):
            with self.subTest(field=field):
                negative = assess_resume_authorization(replace(evidence, **{field: False}))
                self.assertFalse(negative["authorized"])
                self.assertEqual(negative["status"], "RESUME_BLOCKED")
                self.assertIn(field, negative["missing"])

    def test_resume_requires_acceptance_closure_window_scope_and_original_approval(self) -> None:
        evidence = self._evidence()
        self.assertTrue(assess_resume_authorization(evidence)["authorized"])
        for field in (
            "independent_acceptance",
            "independent_closure",
            "acceptance_ref",
            "closure_ref",
            "human_approval_ref",
            "window_ref",
            "scope_ref",
            "v1_v2_green",
            "v04_signoff",
        ):
            with self.subTest(field=field):
                value = False if isinstance(getattr(evidence, field), bool) else ""
                negative = assess_resume_authorization(replace(evidence, **{field: value}))
                self.assertFalse(negative["authorized"])
                self.assertIn(field, negative["missing"])

    def test_resume_evidence_uses_mcode_model_and_no_second_human_approval(self) -> None:
        self.assertFalse(SECOND_HUMAN_APPROVAL_REQUIRED)
        with self.assertRaises(ValueError):
            self._evidence(acceptance_model="other-model")


class HumanApprovalPolicyTests(unittest.TestCase):
    """Direction correction 002: one user approval, independent machine acceptance."""

    ZERO = WriteAssertions()

    def _assert_probe(self, case_id: str, operation, *, state: str, reason: str) -> None:
        result = run_callable_probe(
            case_id,
            operation,
            snapshot=lambda: {},
            expected_state=state,
            expected_reason=reason,
            write_assertions=self.ZERO,
        )
        self.assertTrue(result.passed, result.to_dict())

    def test_policy_is_single_user_approval_with_independent_acceptance(self) -> None:
        policy = HumanApprovalPolicy()
        self.assertEqual(policy.required_approvals, 1)
        self.assertEqual(policy.high_risk_approvals, 1)
        self.assertEqual(policy.mode, "human-single-approval")
        self.assertEqual(policy.requester, "OpenCode")
        self.assertEqual(policy.approver, "用户")
        self.assertEqual(policy.acceptor, "mcode CLI")
        self.assertNotEqual(policy.acceptor, policy.approver)
        self.assertEqual(INDEPENDENT_ACCEPTANCE_MODEL, "minimax-m3.1-flash")
        with self.assertRaises(ValueError):
            HumanApprovalPolicy(required_approvals=2)
        with self.assertRaises(ValueError):
            HumanApprovalPolicy(acceptor=APPROVER_IDENTITY)

    def test_fake_single_approval_positive_then_repeat_scope_expiry_negatives(self) -> None:
        provider = FakeHumanApprovalProvider()
        description = provider.describe()
        self.assertEqual(description["required_approvals"], 1)
        self.assertEqual(description["high_risk_approvals"], 1)
        self.assertEqual(description["mode"], "human-single-approval")
        self.assertEqual(description["requester"], REQUESTER_IDENTITY)
        self.assertEqual(description["approver"], APPROVER_IDENTITY)
        self.assertNotEqual(description["acceptor"], description["approver"])

        issued = provider.issue(
            approval_ref="approval-1",
            scope="work-order:WO-1",
            expires_at="2026-12-05T01:00:00Z",
        )
        self.assertTrue(issued.accepted)
        self._assert_probe(
            "single-approval-consume-positive",
            lambda: provider.consume("approval-1", scope="work-order:WO-1"),
            state="ACCEPTED",
            reason="consumed",
        )
        self._assert_probe(
            "single-approval-repeat-negative",
            lambda: provider.consume("approval-1", scope="work-order:WO-1"),
            state="REJECTED",
            reason="approval_already_consumed",
        )

        provider.issue(
            approval_ref="approval-2",
            scope="work-order:WO-1",
            expires_at="2026-12-05T01:00:00Z",
        )
        self._assert_probe(
            "single-approval-scope-negative",
            lambda: provider.consume("approval-2", scope="work-order:WO-2"),
            state="REJECTED",
            reason="scope_mismatch",
        )
        self._assert_probe(
            "single-approval-expiry-negative",
            lambda: provider.issue(
                approval_ref="approval-expired",
                scope="work-order:WO-1",
                expires_at="2026-12-04T23:59:59Z",
            ),
            state="REJECTED",
            reason="approval_expired",
        )
        self._assert_probe(
            "single-approval-acceptor-negative",
            lambda: provider.issue(
                approval_ref="approval-bad-acceptor",
                scope="work-order:WO-1",
                expires_at="2026-12-05T01:00:00Z",
                acceptor=APPROVER_IDENTITY,
            ),
            state="REJECTED",
            reason="acceptor_must_differ",
        )


class StructuredProbeTests(unittest.TestCase):
    """Every negative probe is preceded by a same-fixture positive control."""

    ZERO = WriteAssertions()

    def _assert_probe(
        self,
        case_id: str,
        operation,
        snapshot,
        *,
        expected_state: str,
        expected_reason: str,
        writes: WriteAssertions = ZERO,
    ):
        result = run_callable_probe(
            case_id,
            operation,
            snapshot=snapshot,
            expected_state=expected_state,
            expected_reason=expected_reason,
            write_assertions=writes,
        )
        self.assertTrue(result.passed, result.to_dict())
        return result

    def _complete_root(self, root: Path) -> None:
        for relative in required_artifacts():
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.suffix == ".json":
                path.write_text("{}\n", encoding="utf-8")
            elif path.suffix == ".py":
                path.write_text("pass\n", encoding="utf-8")
            else:
                path.write_text("v0.4 artifact\n", encoding="utf-8")

    def _signoff(self) -> V04Signoff:
        return V04Signoff(
            team_a=True,
            team_b=True,
            zcode=True,
            team_a_evidence="team-a-signoff",
            team_b_evidence="team-b-signoff",
            zcode_evidence="zcode-signoff",
        )

    def test_schema_and_golden_positive_control_then_missing_blocks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            schema = root / "decision-claim-v2.schema.json"
            golden = root / "decision-claim-v2.golden.json"
            schema.write_text(json.dumps({"$id": "urn:sihankor:decision-claim-v2"}), encoding="utf-8")
            golden.write_text(
                json.dumps({"schema_version": DECISION_CLAIM_SCHEMA, "vectors": [{}]}),
                encoding="utf-8",
            )
            gate = DecisionClaimGate(schema_path=schema, golden_path=golden)
            self._assert_probe(
                "schema-golden-positive",
                lambda: gate.validate(decision_claim()),
                lambda: {},
                expected_state="RETURNED",
                expected_reason="ok",
            )
            schema.unlink()
            golden.unlink()
            self._assert_probe(
                "schema-golden-missing",
                lambda: gate.validate(decision_claim()),
                lambda: {},
                expected_state="RAISED",
                expected_reason="DecisionClaim schema/golden missing",
            )

    def test_signoff_positive_control_then_missing_blocks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._complete_root(root)
            self._assert_probe(
                "signoff-positive",
                lambda: assess_readiness(root, signoff=self._signoff()),
                lambda: {},
                expected_state="READY_FOR_V04_WIRING",
                expected_reason="ok",
            )
            self._assert_probe(
                "signoff-missing",
                lambda: assess_readiness(root, signoff=None),
                lambda: {},
                expected_state="BLOCKED_PENDING_V04_SIGNOFF",
                expected_reason="signoff.team_a",
            )

    def test_wrong_type_positive_control_then_wrong_type_blocks(self) -> None:
        appender = FakeLedgerAppender()
        snapshot = lambda: {"business": len(appender.events), "controls": 0, "files": 0, "production": 0}
        self._assert_probe(
            "append-type-positive",
            lambda: appender.append(envelope("op-1")),
            snapshot,
            expected_state="ACCEPTED",
            expected_reason="ok",
            writes=WriteAssertions(business=1),
        )
        self._assert_probe(
            "append-type-negative",
            lambda: appender.append({"op_id": "not-an-envelope"}),  # type: ignore[arg-type]
            snapshot,
            expected_state="RAISED",
            expected_reason="invalid_envelope_type",
        )

    def test_unknown_positive_control_then_unknown_blocks(self) -> None:
        def rows(final_state: str):
            original = raw_row(20, 2, "external-1", state="APPLYING", external=True)
            resolution = raw_row(
                30,
                3,
                f"external-1::external::{final_state}",
                state=final_state,
                target_op_id="external-1",
                content_type="json",
                content=json.dumps(
                    {"external_resolution": final_state, "target_op_id": "external-1"}
                ).encode("utf-8"),
            )
            return original, resolution

        self._assert_probe(
            "external-committed-positive",
            lambda: project_committed(rows("COMMITTED"), projection_request()),
            lambda: {},
            expected_state="COMMITTED",
            expected_reason="ok",
        )
        self._assert_probe(
            "external-unknown-negative",
            lambda: project_committed(rows("UNKNOWN"), projection_request()),
            lambda: {},
            expected_state="RAISED",
            expected_reason="unresolved_external_unknown",
        )

    def test_unknown_to_committed_positive_then_missing_confirmation_blocks(self) -> None:
        def rows(confirmation: str | None):
            original = raw_row(20, 2, "external-1", state="APPLYING", external=True)
            unknown = raw_row(
                30,
                3,
                "external-1::external::UNKNOWN",
                state="UNKNOWN",
                target_op_id="external-1",
                content_type="json",
                content=b'{"external_resolution":"UNKNOWN","target_op_id":"external-1"}',
            )
            payload = {
                "external_resolution": "COMMITTED",
                "target_op_id": "external-1",
            }
            if confirmation is not None:
                payload["manual_confirmation"] = confirmation
            committed = raw_row(
                40,
                4,
                "external-1::external::COMMITTED",
                state="COMMITTED",
                target_op_id="external-1",
                content_type="json",
                content=json.dumps(payload).encode("utf-8"),
            )
            return original, unknown, committed

        self._assert_probe(
            "unknown-committed-confirmed-positive",
            lambda: project_committed(rows("user-approval-1"), projection_request()),
            lambda: {},
            expected_state="COMMITTED",
            expected_reason="ok",
        )
        self._assert_probe(
            "unknown-committed-unconfirmed-negative",
            lambda: project_committed(rows(None), projection_request()),
            lambda: {},
            expected_state="RAISED",
            expected_reason="manual_confirmation_required",
        )

    def test_compensation_positive_control_then_compensation_unknown_blocks(self) -> None:
        def build(*, fail_append: bool, rollback_result: bool):
            control_store = FakeConsumptionControlStore()
            controller = FakeDeviceController("device-A")
            appender = FakeLedgerAppender(device_controller=controller, control_store=control_store)
            if fail_append:
                appender.fail_append_op_ids.add("op-1")
            consumer = FakeGrantConsumer(consume_result(), rollback_result)
            coordinator = ConsumptionCoordinator(
                appender=appender,
                control_store=control_store,
                consumer=consumer,
            )
            snapshot = lambda: {
                "business": len(appender.events),
                "controls": control_store.control_count,
                "files": 0,
                "production": 0,
            }
            return coordinator, snapshot

        coordinator, snapshot = build(fail_append=False, rollback_result=False)
        self._assert_probe(
            "consumption-committed-positive",
            lambda: coordinator.run_ledger_write(
                grant=grant(), request=request(), business_envelope=envelope("op-1")
            ),
            snapshot,
            expected_state="COMMITTED",
            expected_reason="ok",
            writes=WriteAssertions(business=2, controls=2),
        )

        coordinator, snapshot = build(fail_append=True, rollback_result=False)
        self._assert_probe(
            "compensation-unknown-negative",
            lambda: coordinator.run_ledger_write(
                grant=grant(), request=request(), business_envelope=envelope("op-1")
            ),
            snapshot,
            expected_state="COMPENSATION_UNKNOWN",
            expected_reason="compensation_unknown",
            writes=WriteAssertions(business=0, controls=2),
        )

    def test_allow_positive_control_then_allow_blocked_is_dark(self) -> None:
        self._assert_probe(
            "allow-open-positive",
            lambda: LightSnapshot(
                request_id="request-1",
                authorized=True,
                executed=True,
                accepted=True,
                production_gate="OPEN",
                reason_code="ok",
            ),
            lambda: {},
            expected_state="OPEN",
            expected_reason="ok",
        )
        self._assert_probe(
            "allow-blocked-negative",
            lambda: BlockedAcceptanceFact(
                request_id="request-1",
                decision_status="ALLOW",
                event_class="quarantine",
                auth_ref=None,
                reason_code="evidence_not_ready",
            ).lights(),
            lambda: {},
            expected_state="BLOCKED",
            expected_reason="evidence_not_ready",
        )

    def test_checkpoint_frozen_positive_control_then_business_write_blocks(self) -> None:
        controller = FakeDeviceController("device-A")
        appender = FakeLedgerAppender(device_controller=controller)
        authority = FakeCheckpointAuthority(controller)
        appender.append(envelope("before-freeze"))
        self.assertIsInstance(controller.freeze(freeze_request()), FreezeReceipt)
        snapshot = lambda: {
            "business": len(appender.events),
            "controls": authority.control_count,
            "files": 0,
            "production": 0,
        }
        self._assert_probe(
            "frozen-checkpoint-positive",
            lambda: authority.write_checkpoint(checkpoint_request()),
            snapshot,
            expected_state="ACCEPTED",
            expected_reason="ok",
            writes=WriteAssertions(business=0, controls=1),
        )
        self._assert_probe(
            "frozen-business-write-negative",
            lambda: appender.append(envelope("after-freeze")),
            snapshot,
            expected_state="REJECTED",
            expected_reason="ledger_frozen",
        )

    def test_event_type_positive_control_then_missing_blocks(self) -> None:
        row = raw_row(10, 1, "op-1")
        self._assert_probe(
            "event-type-positive",
            lambda: row,
            lambda: {},
            expected_state="RETURNED",
            expected_reason="ok",
        )
        self._assert_probe(
            "event-type-missing-negative",
            lambda: replace(row, event_type=None),
            lambda: {},
            expected_state="RAISED",
            expected_reason="event_type must be a non-empty string",
        )

    def test_duplicate_identity_and_op_id_positive_control_then_duplicates_block(self) -> None:
        unique = (raw_row(10, 1, "op-1"), raw_row(20, 2, "op-2"))
        self._assert_probe(
            "unique-identity-positive",
            lambda: project_committed(unique, projection_request()),
            lambda: {},
            expected_state="COMMITTED",
            expected_reason="ok",
        )
        self._assert_probe(
            "duplicate-stream-seq-negative",
            lambda: project_committed(
                (raw_row(10, 1, "op-1"), raw_row(20, 1, "op-2")),
                projection_request(),
            ),
            lambda: {},
            expected_state="RAISED",
            expected_reason="duplicate_stream_seq",
        )
        self._assert_probe(
            "duplicate-op-id-negative",
            lambda: project_committed(
                (raw_row(10, 1, "op-1"), raw_row(20, 2, "op-1")),
                projection_request(),
            ),
            lambda: {},
            expected_state="RAISED",
            expected_reason="duplicate_op_id",
        )


class VerifyReadinessCliTests(unittest.TestCase):
    """Exercise the real CLI, including fake-implementation and zero-write gates."""

    def _complete_root(self, root: Path, *, implementation_kind: str = "real") -> None:
        for relative in required_artifacts():
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            if relative == "golden-vectors.json":
                value = {"ref_scope": PACKAGE_REF_SCOPE, "digest_mode": "forbidden"}
            elif relative == "z2-control-golden.json":
                value = {
                    "checkpoint_ref_scope": CHECKPOINT_REF_SCOPE,
                    "package_inventory_ref_scope": PACKAGE_REF_SCOPE,
                    "digest_mode": "forbidden",
                }
            elif relative == "event-type-registry-v1.json":
                value = {"inference": "forbidden", "physical_column": "events.event_type TEXT NOT NULL"}
            elif relative == "decision-claim-v2.golden.json":
                value = {"schema_version": DECISION_CLAIM_SCHEMA, "vectors": [{}]}
            elif path.suffix == ".json":
                value = {}
            elif path.suffix == ".py":
                path.write_text("pass\n", encoding="utf-8")
                continue
            else:
                path.write_text("v0.4 artifact\n", encoding="utf-8")
                continue
            path.write_text(json.dumps(value) + "\n", encoding="utf-8")

        command_identity = {
            "case_id": "positive-control",
            "argv": [sys.executable, "probe_command.py"],
            "cwd": ".",
            "implementation_kind": implementation_kind,
            "implementation_evidence": "independent-probe",
        }
        (root / "probe_command.py").write_text(
            "import json\n"
            "print(json.dumps({"
            "'state':'PASS','reason_code':'ok',"
            "'write_assertions':{'business':0,'controls':0,'files':0,'production':0},"
            f"'command_identity':{command_identity!r}"
            "}))\n",
            encoding="utf-8",
        )
        manifest = {
            "schema_version": "redtest-harness/v0.4",
            "implementation_kind": implementation_kind,
            "implementation_evidence": "independent-probe",
            "commands": [
                {
                    "id": "positive-control",
                    "argv": [sys.executable, "probe_command.py"],
                    "cwd": ".",
                    "expected_state": "PASS",
                    "expected_reason": "ok",
                    "expected_exit_code": 0,
                    "write_assertions": {
                        "business": 0,
                        "controls": 0,
                        "files": 0,
                        "production": 0,
                    },
                    "timeout": 10,
                }
            ],
        }
        (root / "redtest-harness-v0.4.json").write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
        )
        (root / "signoff.json").write_text(
            json.dumps(
                {
                    "team_a": True,
                    "team_b": True,
                    "zcode": True,
                    "team_a_evidence": "team-a-signoff",
                    "team_b_evidence": "team-b-signoff",
                    "zcode_evidence": "zcode-signoff",
                }
            )
            + "\n",
            encoding="utf-8",
        )

    def _git_repo(self, root: Path) -> str:
        def git(*args: str) -> subprocess.CompletedProcess:
            return subprocess.run(
                ["git", *args],
                cwd=root,
                check=True,
                capture_output=True,
                text=True,
            )

        git("init", "-q")
        git("config", "user.email", "probe@example.invalid")
        git("config", "user.name", "Probe")
        (root / "tracked.txt").write_text("baseline\n", encoding="utf-8")
        git("add", "tracked.txt")
        git("commit", "-qm", "baseline")
        return git("rev-parse", "HEAD").stdout.strip()

    def _run_cli(
        self,
        root: Path,
        repo: Path,
        *,
        with_signoff: bool = True,
        with_resume: bool = False,
    ):
        command = [
            sys.executable,
            "-m",
            "governance_integration.verify_readiness",
            "--artifact-root",
            str(root),
            "--repo-root",
            str(repo),
        ]
        if with_signoff:
            command.extend(["--signoff", str(root / "signoff.json")])
        if with_resume:
            command.extend(["--resume-evidence", str(root / "resume-evidence.json")])
        env = os.environ.copy()
        env["PYTHONPATH"] = str(PY_DIR)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        completed = subprocess.run(
            command,
            cwd=REPO,
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        self.assertTrue(completed.stdout.strip(), completed.stderr)
        return completed, json.loads(completed.stdout)

    def _write_resume_evidence(self, root: Path, **overrides) -> None:
        values = {
            "schema_version": RESUME_EVIDENCE_SCHEMA,
            "acceptance_model": "minimax-m3.1-flash",
            "independent_acceptance": True,
            "independent_closure": True,
            "acceptance_ref": "mcode-acceptance-1",
            "closure_ref": "mcode-closure-1",
            "human_approval_ref": "user-single-approval-1",
            "window_ref": "stop-write-window-1",
            "scope_ref": "production-scope-1",
            "v1_v2_green": True,
            "v04_signoff": True,
            "production_sentinel": True,
            "writer_lock": True,
            "db_holder_clear": True,
            "page_ledger": True,
            "master_precheck": True,
        }
        values.update(overrides)
        (root / "resume-evidence.json").write_text(
            json.dumps(values, indent=2) + "\n", encoding="utf-8"
        )

    def _assert_positive_then(self, root: Path, repo: Path):
        completed, report = self._run_cli(root, repo)
        self.assertEqual(completed.returncode, 0, report)
        self.assertTrue(report["ready"], report)
        self.assertEqual(report["status"], "READY_FOR_V04_WIRING")
        self.assertEqual(report["final_wiring_status"], "BLOCKED_PENDING_V04_SIGNOFF")
        self.assertTrue(report["independent_zero_write"]["zero_write"], report)
        self.assertEqual(report["head"]["before"], report["head"]["after"])
        return report

    def test_cli_positive_control_then_missing_signoff_blocks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "artifacts"
            repo = base / "repo"
            root.mkdir()
            repo.mkdir()
            self._git_repo(repo)
            self._complete_root(root)
            self._assert_positive_then(root, repo)
            (root / "signoff.json").unlink()
            completed, report = self._run_cli(root, repo, with_signoff=False)
            self.assertNotEqual(completed.returncode, 0)
            self.assertFalse(report["ready"])
            self.assertEqual(report["expected_state"], "BLOCKED_PENDING_V04_SIGNOFF")
            self.assertEqual(report["actual_state"], "BLOCKED_PENDING_V04_SIGNOFF")
            self.assertIn("signoff.team_a", report["artifact_status"]["missing"])
            self.assertEqual(report["exit_code"], 1)

    def test_cli_positive_control_then_missing_schema_and_golden_blocks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "artifacts"
            repo = base / "repo"
            root.mkdir()
            repo.mkdir()
            self._git_repo(repo)
            self._complete_root(root)
            self._assert_positive_then(root, repo)
            (root / "schemas" / "decision-claim-v2.schema.json").unlink()
            (root / "decision-claim-v2.golden.json").unlink()
            completed, report = self._run_cli(root, repo)
            self.assertNotEqual(completed.returncode, 0)
            self.assertIn(
                "schemas/decision-claim-v2.schema.json",
                report["artifact_status"]["missing"],
            )
            self.assertIn("decision-claim-v2.golden.json", report["artifact_status"]["missing"])

    def test_cli_fake_implementation_never_passes_after_positive_control(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "artifacts"
            repo = base / "repo"
            root.mkdir()
            repo.mkdir()
            self._git_repo(repo)
            self._complete_root(root)
            self._assert_positive_then(root, repo)
            self._complete_root(root, implementation_kind="fake")
            completed, report = self._run_cli(root, repo)
            self.assertNotEqual(completed.returncode, 0)
            self.assertFalse(report["ready"])
            self.assertEqual(report["actual_state"], "BLOCKED_FAKE_IMPLEMENTATION")
            self.assertEqual(report["actual_reason"], "fake_implementation_not_evidence")
            self.assertFalse(report["real_execution"]["all_executed"])

    def test_cli_print_only_expected_json_is_not_real_command_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "artifacts"
            repo = base / "repo"
            root.mkdir()
            repo.mkdir()
            self._git_repo(repo)
            self._complete_root(root)
            self._assert_positive_then(root, repo)
            (root / "probe_command.py").write_text(
                "import json\n"
                "print(json.dumps({"
                "'state':'PASS','reason_code':'ok',"
                "'write_assertions':{'business':0,'controls':0,'files':0,'production':0}"
                "}))\n",
                encoding="utf-8",
            )
            completed, report = self._run_cli(root, repo)
            self.assertNotEqual(completed.returncode, 0)
            self.assertFalse(report["ready"])
            self.assertEqual(report["actual_state"], "READINESS_PROBE_FAILED")
            self.assertFalse(report["commands"][0]["command_identity_match"])
            self.assertFalse(report["command_identity"]["all_match"])
            self.assertIn("command_identity", report["commands"][0]["detail"])

    def test_cli_structured_mismatch_fails_even_with_exit_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "artifacts"
            repo = base / "repo"
            root.mkdir()
            repo.mkdir()
            self._git_repo(repo)
            self._complete_root(root)
            self._assert_positive_then(root, repo)
            command_identity = {
                "case_id": "positive-control",
                "argv": [sys.executable, "probe_command.py"],
                "cwd": ".",
                "implementation_kind": "real",
                "implementation_evidence": "independent-probe",
            }
            (root / "probe_command.py").write_text(
                "import json\n"
                "print(json.dumps({"
                "'state':'WRONG','reason_code':'wrong_reason',"
                "'write_assertions':{'business':0,'controls':0,'files':0,'production':0},"
                f"'command_identity':{command_identity!r}"
                "}))\n",
                encoding="utf-8",
            )
            completed, report = self._run_cli(root, repo)
            self.assertNotEqual(completed.returncode, 0)
            self.assertEqual(report["exit_codes"]["positive-control"], 0)
            self.assertEqual(report["commands"][0]["actual_state"], "WRONG")
            self.assertFalse(report["commands"][0]["passed"])
            self.assertEqual(report["actual_state"], "READINESS_PROBE_FAILED")

    def test_cli_missing_command_is_not_real_execution(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "artifacts"
            repo = base / "repo"
            root.mkdir()
            repo.mkdir()
            self._git_repo(repo)
            self._complete_root(root)
            self._assert_positive_then(root, repo)
            manifest_path = root / "redtest-harness-v0.4.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["commands"][0]["argv"] = ["missing-readiness-command"]
            manifest_path.write_text(json.dumps(manifest) + "\n", encoding="utf-8")
            completed, report = self._run_cli(root, repo)
            self.assertNotEqual(completed.returncode, 0)
            self.assertFalse(report["command_existence"]["all_exist"])
            self.assertFalse(report["real_execution"]["all_executed"])
            self.assertIsNone(report["exit_codes"]["positive-control"])

    def test_cli_independent_zero_write_detects_protected_write(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "artifacts"
            repo = base / "repo"
            root.mkdir()
            repo.mkdir()
            self._git_repo(repo)
            self._complete_root(root)
            self._assert_positive_then(root, repo)
            sentinel = repo / "unauthorized.txt"
            command_identity = {
                "case_id": "positive-control",
                "argv": [sys.executable, "probe_command.py"],
                "cwd": ".",
                "implementation_kind": "real",
                "implementation_evidence": "independent-probe",
            }
            (root / "probe_command.py").write_text(
                "import json\n"
                "from pathlib import Path\n"
                f"Path({str(sentinel)!r}).write_text('unauthorized\\n', encoding='utf-8')\n"
                "print(json.dumps({"
                "'state':'PASS','reason_code':'ok',"
                "'write_assertions':{'business':0,'controls':0,'files':0,'production':0},"
                f"'command_identity':{command_identity!r}"
                "}))\n",
                encoding="utf-8",
            )
            completed, report = self._run_cli(root, repo)
            self.assertNotEqual(completed.returncode, 0)
            self.assertTrue(report["commands"][0]["passed"])
            self.assertFalse(report["independent_zero_write"]["zero_write"])
            self.assertIn(
                str(sentinel.resolve()),
                report["independent_zero_write"]["created_files"],
            )
            self.assertEqual(report["actual_reason"], "independent_zero_write_failed")

    def test_cli_independent_zero_write_detects_same_size_same_mtime_change(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "artifacts"
            repo = base / "repo"
            root.mkdir()
            repo.mkdir()
            self._git_repo(repo)
            self._complete_root(root)
            self._assert_positive_then(root, repo)
            sentinel = repo / "same-metadata.txt"
            sentinel.write_bytes(b"AAAA\n")
            command_identity = {
                "case_id": "positive-control",
                "argv": [sys.executable, "probe_command.py"],
                "cwd": ".",
                "implementation_kind": "real",
                "implementation_evidence": "independent-probe",
            }
            (root / "probe_command.py").write_text(
                "import json, os\n"
                "from pathlib import Path\n"
                f"path=Path({str(sentinel)!r})\n"
                "before=path.stat()\n"
                "path.write_bytes(b'BBBB\\n')\n"
                "os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))\n"
                "print(json.dumps({"
                "'state':'PASS','reason_code':'ok',"
                "'write_assertions':{'business':0,'controls':0,'files':0,'production':0},"
                f"'command_identity':{command_identity!r}"
                "}))\n",
                encoding="utf-8",
            )
            completed, report = self._run_cli(root, repo)
            self.assertNotEqual(completed.returncode, 0)
            self.assertEqual(sentinel.read_bytes(), b"BBBB\n")
            self.assertTrue(report["commands"][0]["passed"])
            self.assertFalse(report["independent_zero_write"]["zero_write"])
            self.assertIn(
                str(sentinel.resolve()),
                report["independent_zero_write"]["changed_files"],
            )
            self.assertEqual(report["actual_reason"], "independent_zero_write_failed")

    def test_cli_ref_scope_mix_is_rejected_after_positive_control(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "artifacts"
            repo = base / "repo"
            root.mkdir()
            repo.mkdir()
            self._git_repo(repo)
            self._complete_root(root)
            self._assert_positive_then(root, repo)
            controls_path = root / "z2-control-golden.json"
            controls = json.loads(controls_path.read_text(encoding="utf-8"))
            controls["checkpoint_ref_scope"] = PACKAGE_REF_SCOPE
            controls["package_inventory_ref_scope"] = CHECKPOINT_REF_SCOPE
            controls_path.write_text(json.dumps(controls) + "\n", encoding="utf-8")
            completed, report = self._run_cli(root, repo)
            self.assertNotEqual(completed.returncode, 0)
            self.assertFalse(report["artifact_status"]["ready"])
            self.assertIn(
                "z2-control-golden.json:checkpoint_ref_scope",
                report["artifact_status"]["invalid"],
            )
            self.assertIn(
                "z2-control-golden.json:package_inventory_ref_scope",
                report["artifact_status"]["invalid"],
            )

    def test_cli_resume_authorized_positive_then_preflight_failure_blocks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "artifacts"
            repo = base / "repo"
            root.mkdir()
            repo.mkdir()
            self._git_repo(repo)
            self._complete_root(root)
            self._write_resume_evidence(root)
            completed, report = self._run_cli(root, repo, with_resume=True)
            self.assertEqual(completed.returncode, 0, report)
            self.assertTrue(report["ready"])
            self.assertTrue(report["resume_authorized"])
            self.assertEqual(report["resume_authorization"]["status"], "RESUME_AUTHORIZED")
            self.assertFalse(
                report["resume_authorization"]["second_human_approval_required"]
            )

            self._write_resume_evidence(root, production_sentinel=False)
            completed, report = self._run_cli(root, repo, with_resume=True)
            self.assertNotEqual(completed.returncode, 0)
            self.assertFalse(report["ready"])
            self.assertFalse(report["resume_authorized"])
            self.assertEqual(report["actual_state"], "RESUME_BLOCKED")
            self.assertEqual(report["actual_reason"], "production_sentinel")
            self.assertIn(
                "production_sentinel",
                report["resume_authorization"]["missing"],
            )

    def test_cli_resume_is_subordinate_to_blocked_readiness(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "artifacts"
            repo = base / "repo"
            root.mkdir()
            repo.mkdir()
            self._git_repo(repo)
            self._complete_root(root)
            self._write_resume_evidence(root)
            completed, report = self._run_cli(root, repo, with_resume=True)
            self.assertEqual(completed.returncode, 0, report)
            self.assertTrue(report["resume_authorized"])

            (root / "signoff.json").unlink()
            completed, report = self._run_cli(
                root,
                repo,
                with_signoff=False,
                with_resume=True,
            )
            self.assertNotEqual(completed.returncode, 0)
            self.assertFalse(report["ready"])
            self.assertEqual(report["actual_state"], "BLOCKED_PENDING_V04_SIGNOFF")
            self.assertFalse(report["resume_authorized"])
            self.assertEqual(report["resume_authorization"]["status"], "RESUME_BLOCKED")
            self.assertIn(
                "readiness:BLOCKED_PENDING_V04_SIGNOFF",
                report["resume_authorization"]["missing"],
            )

    def test_cli_machine_json_contains_required_evidence_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "artifacts"
            repo = base / "repo"
            root.mkdir()
            repo.mkdir()
            head = self._git_repo(repo)
            self._complete_root(root)
            report = self._assert_positive_then(root, repo)
            required = {
                "artifact_status",
                "human_approval_policy",
                "resume_authorized",
                "resume_authorization",
                "expected_state",
                "expected_reason",
                "write_assertions",
                "command_identity",
                "command_existence",
                "real_execution",
                "exit_codes",
                "head",
                "snapshots",
                "independent_zero_write",
            }
            self.assertTrue(required <= set(report))
            self.assertEqual(report["head"]["before"], head)
            self.assertEqual(report["human_approval_policy"]["required_approvals"], 1)
            self.assertEqual(report["human_approval_policy"]["mode"], "human-single-approval")
            self.assertFalse(report["resume_authorized"])
            self.assertEqual(report["resume_authorization"]["status"], "RESUME_BLOCKED")
            self.assertNotEqual(
                report["human_approval_policy"]["acceptor"],
                report["human_approval_policy"]["approver"],
            )
            self.assertEqual(report["real_execution"]["probe_child_process_count"], 1)
            self.assertTrue(report["real_execution"]["all_identity_matched"])
            self.assertTrue(report["command_identity"]["all_match"])
            self.assertEqual(report["exit_codes"], {"positive-control": 0})


class BoundaryTests(unittest.TestCase):
    def test_package_has_no_team_a_or_cryptography_imports(self) -> None:
        package = PY_DIR / "governance_integration"
        forbidden_roots = {
            "governance_ledger",
            "governance_auth",
            "governance_recovery",
            "governance_replica",
            "governance_acceptance",
            "governance_provider_adapter",
            "hashlib",
            "hmac",
            "cryptography",
            "Crypto",
            "Cryptodome",
            "nacl",
            "ssl",
            "jwt",
        }
        for path in package.glob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertNotIn(alias.name.split(".")[0], forbidden_roots, path)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertNotIn(node.module.split(".")[0], forbidden_roots, path)

    def test_final_wiring_remains_explicitly_blocked(self) -> None:
        self.assertEqual(FINAL_WIRING_STATUS, "BLOCKED_PENDING_V04_SIGNOFF")
        self.assertFalse(PRODUCTION_UNFREEZE_ENABLED)
        self.assertEqual(REQUIRED_APPROVALS, 1)
        self.assertEqual(HIGH_RISK_APPROVALS, 1)
        self.assertEqual(HUMAN_AUTHORIZATION_MODE, "human-single-approval")
        self.assertEqual(REQUESTER_IDENTITY, "OpenCode")
        self.assertEqual(APPROVER_IDENTITY, "用户")
        self.assertEqual(ACCEPTOR_IDENTITY, "mcode CLI")
        self.assertNotEqual(ACCEPTOR_IDENTITY, APPROVER_IDENTITY)


if __name__ == "__main__":
    unittest.main()

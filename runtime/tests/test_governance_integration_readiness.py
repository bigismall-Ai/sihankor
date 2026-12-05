"""Contract tests for the Team B v0.4 adapter-preparation seam.

These tests use only in-memory fakes and temporary artifact directories.  They
do not import a Team A v0.4 API and do not touch production storage.
"""
from __future__ import annotations

import ast
import json
import struct
import sys
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PY_DIR = REPO / "py"
sys.path.insert(0, str(PY_DIR))

from governance_integration import (  # noqa: E402
    APPEND_ENVELOPE_SCHEMA,
    CHECKPOINT_REF_SCOPE,
    CONTROL_REJECTION_RECEIPT_SCHEMA,
    DECISION_CLAIM_SCHEMA,
    FINAL_WIRING_STATUS,
    HALT_PRODUCTION_WRITES,
    HIGH_RISK_APPROVALS,
    HUMAN_APPROVAL_MODE,
    LEDGER_CONTROL_AUTHORITY,
    MCODE_ACCEPTOR,
    MCODE_ACCEPTOR_MODEL,
    OPENCODE_REQUESTER,
    PACKAGE_REF_SCOPE,
    PRODUCTION_UNFREEZE_ENABLED,
    READY_FOR_V04_WIRING,
    REQUIRED_APPROVALS,
    RESTORE_PRODUCTION_WRITES,
    SECOND_HUMAN_APPROVAL_REQUIRED,
    USER_APPROVER,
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
    HumanSingleApprovalPolicy,
    LedgerEventAppender,
    OpaqueRef,
    ProductionWriteRecoveryPrecheck,
    ProjectionError,
    ProjectionExportRequest,
    RawEventRow,
    ReadinessError,
    RecoverySwitch,
    SwitchReceipt,
    TransportReceipt,
    UnfreezeAuthorizationProof,
    UnfreezeAuthorizer,
    UnfreezeCoordinator,
    V04Signoff,
    WriteDelta,
    assess_readiness,
    decode_decision_claim,
    encode_decision_claim,
    project_committed,
    required_artifacts,
    require_ready,
)
from governance_integration.fake_adapters import (  # noqa: E402
    FakeCheckpointAuthority,
    FakeConsumptionControlStore,
    FakeDecisionClaimTransport,
    FakeDeviceController,
    FakeGrantConsumer,
    FakeLedgerAppender,
    FakeProjectionSource,
    FakeRecoverySwitch,
    FakeUnfreezeAuthorizer,
)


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


class HumanSingleApprovalTests(unittest.TestCase):
    def setUp(self) -> None:
        self.policy = HumanSingleApprovalPolicy()
        self.now = datetime(2026, 12, 5, 0, 0, tzinfo=timezone.utc)
        self.grant = Grant(
            grant_ref="grant-single-human",
            work_order_id="WO-DC2",
            version=1,
            target="prod",
            operation="write",
            scope="file:x",
            expected_state_version=1,
            risk="high",
            requester=OPENCODE_REQUESTER,
            expires_at="2026-12-05T01:00:00Z",
            provider_id="manual",
            provider_version="1",
            approved_by=(USER_APPROVER,),
            operation_id="op-dc2",
            attempt=1,
        )
        self.request = AuthorizationRequest(
            work_order_id="WO-DC2",
            version=1,
            target="prod",
            operation="write",
            scope="file:x",
            expected_state_version=1,
            risk="high",
            requester=OPENCODE_REQUESTER,
            expires_at="2026-12-05T01:00:00Z",
            operation_id="op-dc2",
            executor=OPENCODE_REQUESTER,
        )

    def test_direction_correction_002_contract_is_single_human(self) -> None:
        self.assertEqual(REQUIRED_APPROVALS, 1)
        self.assertEqual(HIGH_RISK_APPROVALS, 1)
        self.assertEqual(HUMAN_APPROVAL_MODE, "human-single-approval")
        self.assertEqual(self.policy.requester, "OpenCode")
        self.assertEqual(self.policy.approver, "user")
        self.assertEqual(self.policy.acceptor, "mcode")
        self.assertEqual(self.policy.acceptor_model, "minimax-m3.1-flash")
        self.assertNotEqual(self.policy.acceptor, self.policy.approver)

    def test_single_user_approval_passes_without_second_human(self) -> None:
        self.policy.validate_grant(self.grant, self.request, now=self.now)

    def test_second_human_approval_is_rejected(self) -> None:
        with self.assertRaises(ContractError) as caught:
            self.policy.validate_grant(
                replace(self.grant, approved_by=(USER_APPROVER, "second-human")),
                self.request,
                now=self.now,
            )
        self.assertEqual(str(caught.exception), "HUMAN_APPROVAL_COUNT_INVALID")

    def test_acceptor_cannot_be_the_approver(self) -> None:
        with self.assertRaises(ContractError) as caught:
            replace(self.policy, acceptor=USER_APPROVER)
        self.assertEqual(str(caught.exception), "ACCEPTOR_MUST_DIFFER_FROM_APPROVER")

    def test_unauthorized_requester_or_approver_is_rejected(self) -> None:
        for grant, request, reason in (
            (replace(self.grant, requester="other"), self.request, "HUMAN_REQUESTER_UNAUTHORIZED"),
            (self.grant, replace(self.request, requester="other"), "HUMAN_REQUESTER_UNAUTHORIZED"),
            (replace(self.grant, approved_by=("other",)), self.request, "HUMAN_APPROVER_UNAUTHORIZED"),
        ):
            with self.subTest(reason=reason):
                with self.assertRaises(ContractError) as caught:
                    self.policy.validate_grant(grant, request, now=self.now)
                self.assertEqual(str(caught.exception), reason)

    def test_consumed_expired_and_scope_mismatch_fail_closed(self) -> None:
        cases = (
            (replace(self.grant, consumed=True), self.request, "HUMAN_APPROVAL_ALREADY_CONSUMED"),
            (
                replace(self.grant, expires_at="2026-12-04T23:59:59Z"),
                self.request,
                "HUMAN_APPROVAL_EXPIRED",
            ),
            (
                replace(self.grant, scope="file:other"),
                self.request,
                "HUMAN_APPROVAL_SCOPE_MISMATCH",
            ),
        )
        for grant, request, reason in cases:
            with self.subTest(reason=reason):
                with self.assertRaises(ContractError) as caught:
                    self.policy.validate_grant(grant, request, now=self.now)
                self.assertEqual(str(caught.exception), reason)


class ProductionWriteRecoveryTests(unittest.TestCase):
    def precheck(self, **overrides: bool) -> ProductionWriteRecoveryPrecheck:
        values = {
            "acceptance_passed": True,
            "close_passed": True,
            "within_authorized_window": True,
            "within_authorized_scope": True,
            "production_sentinel_passed": True,
            "writer_lock_passed": True,
            "db_holder_passed": True,
            "page_ledger_passed": True,
            "master_precheck_passed": True,
        }
        values.update(overrides)
        return ProductionWriteRecoveryPrecheck(**values)

    def test_acceptance_and_close_restore_without_second_human_approval(self) -> None:
        self.assertFalse(SECOND_HUMAN_APPROVAL_REQUIRED)
        result = self.precheck()
        self.assertEqual(result.decision, RESTORE_PRODUCTION_WRITES)
        self.assertEqual(result.reason_code, "PRODUCTION_RECOVERY_READY")
        result.require_restore()

    def test_any_acceptance_close_or_precheck_failure_halts(self) -> None:
        for name in (
            "acceptance_passed",
            "close_passed",
            "within_authorized_window",
            "within_authorized_scope",
            "production_sentinel_passed",
            "writer_lock_passed",
            "db_holder_passed",
            "page_ledger_passed",
            "master_precheck_passed",
        ):
            with self.subTest(name=name):
                result = self.precheck(**{name: False})
                self.assertEqual(result.decision, HALT_PRODUCTION_WRITES)
                self.assertEqual(
                    result.reason_code,
                    f"PRODUCTION_RECOVERY_{name.upper()}",
                )
                with self.assertRaises(ContractError):
                    result.require_restore()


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
            raw_row(30, 3, "external-abort::external::ABORTED", state="ABORTED", target_op_id="external-abort"),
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
            raw_row(30, 3, "external-unknown::external::UNKNOWN", state="UNKNOWN", target_op_id="external-unknown"),
        )
        with self.assertRaises(ProjectionError) as caught:
            project_committed(unknown, projection_request())
        self.assertEqual(caught.exception.reason_code, "unresolved_external_unknown")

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
        self.assertIn("event-type-migration-map.json", required)
        self.assertIn("schemas/control-rejection-receipt-v1.schema.json", required)
        self.assertIn("provider-v0.4-contract.md", required)
        self.assertIn("provider-v0.4-golden.json", required)
        self.assertIn("z7-target-manifest.json", required)
        self.assertIn("z7-dependency-manifest.txt", required)
        self.assertIn("z7-five-layer-gate.py", required)
        self.assertIn("redtest-harness-v0.4.json", required)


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


if __name__ == "__main__":
    unittest.main()

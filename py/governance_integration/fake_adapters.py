"""In-memory fake adapters for the future Team A v0.4 protocols.

These fakes are contract fixtures, not production implementations and not proof
that Team A v0.4 exists.
"""
from __future__ import annotations

import threading
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Iterator

from .canonical import canonical_json_bytes
from .contracts import (
    AppendEnvelope,
    AppendError,
    AppendReceipt,
    AuthorizationRequest,
    Checkpoint,
    CheckpointError,
    CheckpointReceipt,
    CheckpointRequest,
    CommitUncertain,
    CompensationRecord,
    ConsumeIntent,
    ControlRejectionReceipt,
    ConsumeResult,
    ConsumeResultRecord,
    ConsumptionError,
    ControlReceipt,
    DecisionClaimError,
    DecisionClaimTransport,
    DecisionClaimV2,
    DeviceEventRef,
    FlowResult,
    FreezeError,
    FreezeReceipt,
    FreezeRequest,
    FreezeStateUnavailable,
    Grant,
    GrantConsumer,
    LEDGER_CONTROL_AUTHORITY,
    LedgerEventAppender,
    OpaqueRef,
    ProjectionExportRequest,
    RecoverySwitch,
    SwitchReceipt,
    TransportReceipt,
    UnfreezeAuthorizationProof,
)
from .projection import project_committed
from .readiness import HumanApprovalPolicy


@dataclass(frozen=True)
class FakeHumanApprovalReceipt:
    approval_ref: str
    requester: str
    approver: str
    acceptor: str
    scope: str
    expires_at: str
    accepted: bool
    reason_code: str
    consumed: bool = False


class FakeHumanApprovalProvider:
    """Test fixture for the corrected one-user approval policy.

    This fake is never readiness evidence.  It models the retained controls:
    one-time issuance, scope binding, expiry, one consumption, independent
    acceptance, and fail-closed rejection.
    """

    def __init__(
        self,
        policy: HumanApprovalPolicy | None = None,
        *,
        now: str = "2026-12-05T00:00:00Z",
    ) -> None:
        self.policy = policy or HumanApprovalPolicy()
        self.now = now
        self._receipts: dict[str, FakeHumanApprovalReceipt] = {}

    @staticmethod
    def _utc(value: str) -> datetime:
        candidate = value[:-1] + "+00:00" if value.endswith("Z") else value
        return datetime.fromisoformat(candidate)

    def describe(self) -> dict[str, object]:
        return {"provider": "fake-human-single-approval", **self.policy.to_dict()}

    def _rejected(self, approval_ref: str, reason_code: str) -> FakeHumanApprovalReceipt:
        return FakeHumanApprovalReceipt(
            approval_ref=approval_ref,
            requester=self.policy.requester,
            approver=self.policy.approver,
            acceptor=self.policy.acceptor,
            scope="",
            expires_at=self.now,
            accepted=False,
            reason_code=reason_code,
        )

    def issue(
        self,
        *,
        approval_ref: str,
        scope: str,
        expires_at: str,
        acceptor: str | None = None,
    ) -> FakeHumanApprovalReceipt:
        if not approval_ref.strip() or not scope.strip():
            return self._rejected(approval_ref, "invalid_request")
        selected_acceptor = acceptor or self.policy.acceptor
        if selected_acceptor == self.policy.approver:
            return self._rejected(approval_ref, "acceptor_must_differ")
        if self._utc(expires_at) <= self._utc(self.now):
            return self._rejected(approval_ref, "approval_expired")
        previous = self._receipts.get(approval_ref)
        if previous is not None:
            if (
                previous.scope,
                previous.expires_at,
                previous.acceptor,
            ) == (scope, expires_at, selected_acceptor):
                return replace(previous, reason_code="idempotent_replay")
            return self._rejected(approval_ref, "approval_ref_conflict")
        receipt = FakeHumanApprovalReceipt(
            approval_ref=approval_ref,
            requester=self.policy.requester,
            approver=self.policy.approver,
            acceptor=selected_acceptor,
            scope=scope,
            expires_at=expires_at,
            accepted=True,
            reason_code="ok",
        )
        self._receipts[approval_ref] = receipt
        return receipt

    def consume(self, approval_ref: str, *, scope: str) -> FakeHumanApprovalReceipt:
        previous = self._receipts.get(approval_ref)
        if previous is None:
            return self._rejected(approval_ref, "approval_not_found")
        if previous.consumed:
            return self._rejected(approval_ref, "approval_already_consumed")
        if previous.scope != scope:
            return self._rejected(approval_ref, "scope_mismatch")
        if self._utc(previous.expires_at) <= self._utc(self.now):
            return self._rejected(approval_ref, "approval_expired")
        receipt = replace(previous, consumed=True, reason_code="consumed")
        self._receipts[approval_ref] = receipt
        return receipt


class FakeProjectionSource:
    def __init__(self, rows) -> None:
        self.rows = tuple(rows)

    def export_package(self, request: ProjectionExportRequest):
        return project_committed(self.rows, request)


class FakeDeviceController:
    def __init__(self, writer_id: str) -> None:
        self.writer_id = writer_id
        self._lock = threading.RLock()
        self._frozen = False
        self._control_seq = 0
        self._receipts: dict[str, tuple[bytes, FreezeReceipt]] = {}
        self.fail_reads = False

    def is_frozen(self) -> bool:
        with self._lock:
            if self.fail_reads:
                raise FreezeStateUnavailable("freeze state unavailable")
            return self._frozen

    def _rejected(self, request: FreezeRequest, reason_code: str) -> ControlRejectionReceipt:
        return ControlRejectionReceipt(
            schema_version="control-rejection-receipt/v1",
            control_id=request.control_id,
            action=request.action,
            device_id=request.device_id,
            reason_code=reason_code,
            created_at="2026-12-05T00:00:00Z",
        )

    def _accepted(self, request: FreezeRequest, reason_code: str) -> FreezeReceipt:
        self._control_seq += 1
        state = "frozen" if request.action == "freeze" else "active"
        return FreezeReceipt(
            schema_version="freeze-receipt/v1",
            freeze_id=request.control_id,
            device_id=request.device_id,
            action=request.action,
            authorization_ref=request.authorization_ref,
            reason=request.reason,
            accepted=True,
            state=state,
            reason_code=reason_code,
            control_seq=self._control_seq,
            created_at="2026-12-05T00:00:00Z",
        )

    def freeze(self, request: FreezeRequest) -> FreezeReceipt | ControlRejectionReceipt:
        if type(request) is not FreezeRequest:
            raise FreezeError("invalid_request_type")
        with self._lock:
            if request.action != "freeze":
                return self._rejected(request, "invalid_request")
            if request.device_id != self.writer_id:
                return self._rejected(request, "invalid_request")
            previous = self._receipts.get(request.control_id)
            if previous is not None:
                request_bytes, receipt = previous
                if request_bytes != request.canonical_bytes:
                    return self._rejected(request, "invalid_request")
                return replace(receipt, reason_code="idempotent_replay")
            if self._frozen:
                return self._rejected(request, "ledger_frozen")
            receipt = self._accepted(request, "ok")
            self._receipts[request.control_id] = (request.canonical_bytes, receipt)
            self._frozen = True
            return receipt

    def unfreeze(self, request: FreezeRequest) -> FreezeReceipt | ControlRejectionReceipt:
        if type(request) is not FreezeRequest:
            raise FreezeError("invalid_request_type")
        with self._lock:
            if request.action != "unfreeze":
                return self._rejected(request, "invalid_request")
            if request.device_id != self.writer_id:
                return self._rejected(request, "invalid_request")
            if request.authorization_ref is None:
                return self._rejected(request, "authorization_required")
            previous = self._receipts.get(request.control_id)
            if previous is not None:
                request_bytes, receipt = previous
                if request_bytes != request.canonical_bytes:
                    return self._rejected(request, "invalid_request")
                return replace(receipt, reason_code="idempotent_replay")
            if not self._frozen:
                return self._rejected(request, "invalid_request")
            receipt = self._accepted(request, "ok")
            self._receipts[request.control_id] = (request.canonical_bytes, receipt)
            self._frozen = False
            return receipt


class FakeUnfreezeAuthorizer:
    def __init__(self, proof: UnfreezeAuthorizationProof) -> None:
        self.proof = proof
        self.calls = 0

    def authorize(self, request: FreezeRequest, current_control_seq: int) -> UnfreezeAuthorizationProof:
        self.calls += 1
        return self.proof


class FakeCheckpointAuthority:
    def __init__(self, device_controller: FakeDeviceController | None = None) -> None:
        self.device_controller = device_controller
        self._checkpoints: dict[OpaqueRef, Checkpoint] = {}
        self._lock = threading.RLock()
        self._control_seq = 0

    def write_checkpoint(self, request: CheckpointRequest) -> CheckpointReceipt | ControlRejectionReceipt:
        if type(request) is not CheckpointRequest:
            raise CheckpointError("invalid_request_type")
        if self.device_controller is not None and request.device_id != self.device_controller.writer_id:
            raise CheckpointError("device_mismatch")
        with self._lock:
            previous = self._checkpoints.get(request.checkpoint_ref)
            if previous is not None:
                if (
                    previous.device_id,
                    previous.scope,
                    previous.through_local_seq,
                    previous.inventory_ref,
                ) == (
                    request.device_id,
                    request.scope,
                    request.through_local_seq,
                    request.inventory_ref,
                ):
                    return CheckpointReceipt(
                        schema_version="checkpoint-receipt/v1",
                        checkpoint_ref=request.checkpoint_ref,
                        device_id=request.device_id,
                        scope=request.scope,
                        through_local_seq=request.through_local_seq,
                        inventory_ref=request.inventory_ref,
                        accepted=True,
                        reason_code="idempotent_replay",
                        control_seq=previous.control_seq,
                        created_at=previous.created_at,
                    )
                return ControlRejectionReceipt(
                    schema_version="control-rejection-receipt/v1",
                    control_id=f"checkpoint:{request.checkpoint_ref.local_id}",
                    action="checkpoint",
                    device_id=request.device_id,
                    reason_code="checkpoint_ref_conflict",
                    created_at="2026-12-05T00:00:00Z",
                )
            self._control_seq += 1
            checkpoint = Checkpoint(
                schema_version="i1-checkpoint-control/v1",
                checkpoint_ref=request.checkpoint_ref,
                device_id=request.device_id,
                scope=request.scope,
                through_local_seq=request.through_local_seq,
                inventory_ref=request.inventory_ref,
                control_seq=self._control_seq,
                created_at="2026-12-05T00:00:00Z",
            )
            self._checkpoints[request.checkpoint_ref] = checkpoint
            return CheckpointReceipt(
                schema_version="checkpoint-receipt/v1",
                checkpoint_ref=request.checkpoint_ref,
                device_id=request.device_id,
                scope=request.scope,
                through_local_seq=request.through_local_seq,
                inventory_ref=request.inventory_ref,
                accepted=True,
                reason_code="ok",
                control_seq=checkpoint.control_seq,
                created_at=checkpoint.created_at,
            )

    @property
    def control_count(self) -> int:
        return self._control_seq

    def read_checkpoint(self, checkpoint_ref: OpaqueRef, expected_device_id: str) -> Checkpoint:
        if type(checkpoint_ref) is not OpaqueRef:
            raise CheckpointError("invalid_ref_type")
        with self._lock:
            checkpoint = self._checkpoints.get(checkpoint_ref)
            if checkpoint is None:
                raise CheckpointError("checkpoint_not_found")
            if checkpoint.device_id != expected_device_id:
                raise CheckpointError("device_mismatch")
            return checkpoint


class FakeConsumptionControlStore:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._intents: dict[tuple[str, str, str], tuple[bytes, ConsumeIntent]] = {}
        self._results: list[ConsumeResultRecord] = []
        self._compensations: list[CompensationRecord] = []
        self._control_seq = 0
        self.fail_result_commit = False
        self.fail_compensation_commit = False
        self.operation_log: list[tuple[str, str]] = []
        self.receipts: list[ControlReceipt] = []

    def _next_ref(self, kind: str) -> OpaqueRef:
        self._control_seq += 1
        return OpaqueRef("copy-A", "device-A", f"{kind}:{self._control_seq}")

    def append_intent(self, intent: ConsumeIntent) -> ControlReceipt:
        if type(intent) is not ConsumeIntent:
            raise ConsumptionError("invalid_intent_type")
        with self._lock:
            previous = self._intents.get(intent.key)
            if previous is not None:
                previous_bytes, previous_intent = previous
                if previous_bytes != intent.canonical_bytes:
                    raise ConsumptionError("consumption_key_conflict")
                self.operation_log.append(("intent_replay", intent.operation_id))
                receipt = ControlReceipt(
                    intent.control_ref,
                    "authorization.consume.intent",
                    LEDGER_CONTROL_AUTHORITY,
                    True,
                    "idempotent_replay",
                    1,
                )
                self.receipts.append(receipt)
                return receipt
            self._intents[intent.key] = (intent.canonical_bytes, intent)
            self.operation_log.append(("intent", intent.operation_id))
            receipt = ControlReceipt(
                intent.control_ref,
                "authorization.consume.intent",
                LEDGER_CONTROL_AUTHORITY,
                True,
                "ok",
                1,
            )
            self.receipts.append(receipt)
            return receipt

    def append_result(self, result: ConsumeResultRecord) -> ControlReceipt:
        if type(result) is not ConsumeResultRecord:
            raise ConsumptionError("invalid_result_type")
        with self._lock:
            if self.fail_result_commit:
                raise ConsumptionError("result_commit_failed")
            self._results.append(result)
            self.operation_log.append(("result", result.operation_id))
            receipt = ControlReceipt(
                result.control_ref,
                "authorization.consume.result",
                LEDGER_CONTROL_AUTHORITY,
                True,
                "ok",
                1,
            )
            self.receipts.append(receipt)
            return receipt

    def append_compensation(self, compensation: CompensationRecord) -> ControlReceipt:
        if type(compensation) is not CompensationRecord:
            raise ConsumptionError("invalid_compensation_type")
        with self._lock:
            if self.fail_compensation_commit:
                raise ConsumptionError("compensation_commit_failed")
            self._compensations.append(compensation)
            self.operation_log.append(("compensation", compensation.operation_id))
            receipt = ControlReceipt(
                compensation.control_ref,
                "authorization.consume.compensation",
                LEDGER_CONTROL_AUTHORITY,
                True,
                "ok",
                1,
            )
            self.receipts.append(receipt)
            return receipt

    @property
    def authority(self) -> str:
        return LEDGER_CONTROL_AUTHORITY

    @property
    def control_count(self) -> int:
        return len(self._intents) + len(self._results) + len(self._compensations)

    @property
    def intents(self) -> tuple[ConsumeIntent, ...]:
        return tuple(value[1] for value in self._intents.values())

    @property
    def results(self) -> tuple[ConsumeResultRecord, ...]:
        return tuple(self._results)

    @property
    def compensations(self) -> tuple[CompensationRecord, ...]:
        return tuple(self._compensations)

    def snapshot(self):
        return (
            dict(self._intents),
            list(self._results),
            list(self._compensations),
            self._control_seq,
            list(self.operation_log),
            list(self.receipts),
        )

    def restore(self, snapshot) -> None:
        intents, results, compensations, control_seq, operation_log, receipts = snapshot
        self._intents = dict(intents)
        self._results = list(results)
        self._compensations = list(compensations)
        self._control_seq = control_seq
        self.operation_log = list(operation_log)
        self.receipts = list(receipts)


class FakeLedgerAppender:
    def __init__(
        self,
        writer_id: str = "device-A",
        device_controller: FakeDeviceController | None = None,
        control_store: FakeConsumptionControlStore | None = None,
    ) -> None:
        self.writer_id = writer_id
        self.device_controller = device_controller or FakeDeviceController(writer_id)
        self.control_store = control_store
        self._lock = threading.RLock()
        self._events: list[tuple[AppendEnvelope, AppendReceipt]] = []
        self._by_op: dict[str, tuple[AppendEnvelope, AppendReceipt]] = {}
        self._stream_seq: dict[str, int] = {}
        self._local_seq = 0
        self.fail_append_op_ids: set[str] = set()
        self.uncertain_commit = False
        self.operation_log: list[tuple[str, str]] = []

    @property
    def events(self) -> tuple[tuple[AppendEnvelope, AppendReceipt], ...]:
        return tuple(self._events)

    @staticmethod
    def _receipt_bytes(receipt: AppendReceipt) -> bytes:
        return canonical_json_bytes(
            {
                "schema_version": receipt.schema_version,
                "op_id": receipt.op_id,
                "device_id": receipt.device_id,
                "accepted": receipt.accepted,
                "state": receipt.state,
                "reason_code": receipt.reason_code,
                "created": receipt.created,
                "event_ref": receipt.event_ref.to_dict() if receipt.event_ref else None,
                "stream": receipt.stream,
                "seq": receipt.seq,
            }
        )

    def _rejected(self, envelope: AppendEnvelope, reason_code: str) -> AppendReceipt:
        receipt = AppendReceipt(
            schema_version="append-receipt/v1",
            op_id=envelope.op_id,
            device_id=envelope.device,
            accepted=False,
            state="REJECTED",
            reason_code=reason_code,
            created=False,
            event_ref=None,
            stream=None,
            seq=None,
            first_receipt_bytes=b"",
        )
        return replace(receipt, first_receipt_bytes=self._receipt_bytes(receipt))

    def append(self, envelope: AppendEnvelope) -> AppendReceipt:
        if type(envelope) is not AppendEnvelope:
            raise AppendError("invalid_envelope_type")
        with self._lock:
            if envelope.device != self.writer_id:
                return self._rejected(envelope, "device_mismatch")
            previous = self._by_op.get(envelope.op_id)
            if previous is not None:
                previous_envelope, previous_receipt = previous
                if previous_envelope.canonical_bytes != envelope.canonical_bytes:
                    return self._rejected(envelope, "op_id_reuse")
                self.operation_log.append(("append_replay", envelope.op_id))
                return replace(previous_receipt, created=False, reason_code="idempotent_replay")
            if self.device_controller.is_frozen():
                return self._rejected(envelope, "ledger_frozen")
            if envelope.op_id in self.fail_append_op_ids:
                raise AppendError("append_failed")
            self._stream_seq[envelope.stream] = self._stream_seq.get(envelope.stream, 0) + 1
            self._local_seq += 1
            seq = self._stream_seq[envelope.stream]
            event_ref = DeviceEventRef(self.writer_id, self._local_seq)
            receipt = AppendReceipt(
                schema_version="append-receipt/v1",
                op_id=envelope.op_id,
                device_id=self.writer_id,
                accepted=True,
                state=envelope.state,
                reason_code="ok",
                created=True,
                event_ref=event_ref,
                stream=envelope.stream,
                seq=seq,
                first_receipt_bytes=b"",
            )
            receipt = replace(receipt, first_receipt_bytes=self._receipt_bytes(receipt))
            self._events.append((envelope, receipt))
            self._by_op[envelope.op_id] = (envelope, receipt)
            self.operation_log.append(("append", envelope.op_id))
            return receipt

    def preview_next_ref(self, stream: str, *, offset: int = 0) -> DeviceEventRef:
        if not isinstance(stream, str) or not stream:
            raise AppendError("invalid_stream")
        if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
            raise AppendError("invalid_offset")
        with self._lock:
            return DeviceEventRef(self.writer_id, self._local_seq + offset + 1)

    @contextmanager
    def transaction(self) -> Iterator[None]:
        with self._lock:
            events_snapshot = list(self._events)
            by_op_snapshot = dict(self._by_op)
            stream_seq_snapshot = dict(self._stream_seq)
            local_seq_snapshot = self._local_seq
            log_snapshot = list(self.operation_log)
            control_snapshot = self.control_store.snapshot() if self.control_store else None
            try:
                yield
            except BaseException:
                self._events = events_snapshot
                self._by_op = by_op_snapshot
                self._stream_seq = stream_seq_snapshot
                self._local_seq = local_seq_snapshot
                self.operation_log = log_snapshot
                if self.control_store and control_snapshot is not None:
                    self.control_store.restore(control_snapshot)
                raise
            if self.uncertain_commit:
                raise CommitUncertain("commit outcome unknown")


class FakeGrantConsumer:
    def __init__(self, result: ConsumeResult, rollback_result: object = False) -> None:
        self.result = result
        self.rollback_result = rollback_result
        self.consume_calls = 0
        self.rollback_calls = 0
        self.consume_error: BaseException | None = None
        self.rollback_error: BaseException | None = None

    def consume(self, grant: Grant, request: AuthorizationRequest) -> ConsumeResult:
        self.consume_calls += 1
        if self.consume_error is not None:
            raise self.consume_error
        return self.result

    def rollback(self, grant: Grant, request: AuthorizationRequest, *, attempt: int) -> bool:
        self.rollback_calls += 1
        if self.rollback_error is not None:
            raise self.rollback_error
        return self.rollback_result


class FakeRecoverySwitch:
    def __init__(self, receipt: SwitchReceipt) -> None:
        self.receipt = receipt
        self.calls = 0
        self.error: BaseException | None = None

    def commit_active(
        self,
        *,
        round_id: str,
        gen_id: str,
        source_active: str,
        target_active: str,
    ) -> SwitchReceipt:
        self.calls += 1
        if self.error is not None:
            raise self.error
        return self.receipt


class FakeDecisionClaimTransport:
    def __init__(self) -> None:
        self._claims: dict[str, bytes] = {}
        self.receipts: list[TransportReceipt] = []

    def transport(self, claim: DecisionClaimV2) -> TransportReceipt:
        if type(claim) is not DecisionClaimV2:
            raise DecisionClaimError("invalid_claim_type")
        previous = self._claims.get(claim.claim_id)
        if previous is not None and previous != claim.canonical_bytes:
            receipt = TransportReceipt(
                transport_ref=OpaqueRef("copy-A", "device-A", f"transport:{claim.claim_id}"),
                accepted=False,
                reason_code="claim_id_conflict",
                claim_id=claim.claim_id,
                transported_bytes=b"",
            )
            self.receipts.append(receipt)
            return receipt
        self._claims[claim.claim_id] = claim.canonical_bytes
        receipt = TransportReceipt(
            transport_ref=OpaqueRef("copy-A", "device-A", f"transport:{claim.claim_id}"),
            accepted=True,
            reason_code="ok",
            claim_id=claim.claim_id,
            transported_bytes=claim.canonical_bytes,
        )
        self.receipts.append(receipt)
        return receipt


__all__ = [
    "FakeCheckpointAuthority",
    "FakeHumanApprovalProvider",
    "FakeHumanApprovalReceipt",
    "FakeConsumptionControlStore",
    "FakeDecisionClaimTransport",
    "FakeDeviceController",
    "FakeGrantConsumer",
    "FakeLedgerAppender",
    "FakeProjectionSource",
    "FakeRecoverySwitch",
    "FakeUnfreezeAuthorizer",
]

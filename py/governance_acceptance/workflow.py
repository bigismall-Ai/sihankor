"""Independent acceptance workflow backed by the real I1 append-only Ledger."""
from __future__ import annotations

from dataclasses import replace
from typing import Any, Mapping

from governance_auth import AuthorizationError, Lights
from governance_ledger import AppendRequest, Event, Ledger

from .contracts import (
    ACCEPTANCE_STREAM,
    CONCLUSION_EVENT,
    REQUEST_EVENT,
    TERMINAL_STATES,
    AcceptanceConclusion,
    AcceptanceError,
    AcceptanceNotReady,
    AcceptanceRequest,
    AcceptanceState,
    AppendReceipt,
    AuthorizationBinding,
    BuilderPermissionViolation,
    CheckResult,
    CheckStatus,
    CommandRecord,
    ContractViolation,
    CopyReconciliation,
    DecisionStatus,
    DuplicateConclusionConflict,
    EvidenceFace,
    EvidenceKind,
    EvidenceMissing,
    EvidenceRef,
    ExecutionBinding,
    ExecutionLight,
    IndependenceViolation,
    InvalidTransition,
    LightState,
    Principal,
    ReadOnlyViolation,
    RiskLevel,
    ReconciliationStatus,
    Role,
    TerminalStateViolation,
    WorkflowState,
    current_workflow_state,
    utc_now,
)
from .evidence import EvidenceView

_REQUIRED_KINDS = frozenset({
    EvidenceKind.AUTHORIZATION_RECORD,
    EvidenceKind.EXECUTION_RECEIPT,
    EvidenceKind.COMMAND_RECORD,
    EvidenceKind.STATE_OBSERVATION,
    EvidenceKind.COPY_MANIFEST,
    EvidenceKind.RECONCILIATION_REPORT,
})


def _request_op(request_id: str) -> str:
    return f"acceptance-request:{request_id}"


def _conclusion_op(conclusion_id: str) -> str:
    return f"acceptance-conclusion:{conclusion_id}"


def _pending_id(request_id: str) -> str:
    return f"{request_id}:builder:pending"


def _receipt(event: Event, record_id: str) -> AppendReceipt:
    return AppendReceipt(event.stream, event.seq, record_id, event.time)


def _conclusion_from_event(event: Event) -> AcceptanceConclusion:
    content = event.content
    if not isinstance(content, Mapping) or content.get("event_type") != CONCLUSION_EVENT:
        raise ContractViolation("not an acceptance conclusion event")
    return _decode_conclusion(content["payload"])


def _decode_conclusion(value: Any) -> AcceptanceConclusion:
    if not isinstance(value, Mapping):
        raise ContractViolation("conclusion payload must be a mapping")
    data = dict(value)
    for name in ("actor",):
        data[name] = Principal(**data[name])
    data["evidence_face_id"] = data.get("evidence_face_id")
    data["state"] = AcceptanceState(data["state"])
    data["actor_role"] = Role(data["actor_role"])
    data["risk"] = data.get("risk")
    data["evidence_refs"] = tuple(_decode_evidence_ref(item) for item in data.get("evidence_refs", ()))
    checks = []
    for item in data.get("checks", ()):
        check = dict(item)
        check["status"] = CheckStatus(check["status"])
        checks.append(CheckResult(**check))
    data["checks"] = tuple(checks)
    commands = []
    for item in data.get("command_records", ()):
        command = dict(item)
        command["actor"] = Principal(**command["actor"])
        command["argv"] = tuple(command["argv"])
        commands.append(CommandRecord(**command))
    data["command_records"] = tuple(commands)
    reconciliations = []
    for item in data.get("reconciliations", ()):
        reconciliation = dict(item)
        reconciliation["status"] = ReconciliationStatus(reconciliation["status"])
        reconciliations.append(CopyReconciliation(**reconciliation))
    data["reconciliations"] = tuple(reconciliations)
    allowed = set(AcceptanceConclusion.__dataclass_fields__)
    return AcceptanceConclusion(**{key: item for key, item in data.items() if key in allowed})


def _decode_evidence_ref(value: Any) -> EvidenceRef:
    item = dict(value)
    item["kind"] = EvidenceKind(item["kind"])
    return EvidenceRef(**item)


def _request_from_event(event: Event) -> AcceptanceRequest:
    content = event.content
    if not isinstance(content, Mapping) or content.get("event_type") != REQUEST_EVENT:
        raise ContractViolation("not an acceptance request event")
    data = dict(content["payload"])
    data["builder"] = Principal(**data["builder"])
    data["executor"] = Principal(**data["executor"])
    data["evidence_face"] = EvidenceFace(**data["evidence_face"])
    data["evidence_refs"] = tuple(_decode_evidence_ref(item) for item in data["evidence_refs"])
    authorization = dict(data["authorization"])
    authorization["status"] = DecisionStatus(authorization["status"])
    authorization["risk"] = RiskLevel(authorization["risk"])
    data["authorization"] = AuthorizationBinding(**authorization)
    execution = dict(data["execution"])
    execution["state"] = ExecutionLight(execution["state"])
    data["execution"] = ExecutionBinding(**execution)
    data["risk"] = RiskLevel(data["risk"])
    return AcceptanceRequest(**data)


class AcceptanceWorkflow:
    """Submit, independently review, and conclude using only I1 events.

    ``ledger`` must be a real :class:`governance_ledger.Ledger`.  There is no
    fake sink, in-memory conclusion store, signature, key, or nonce path.
    """

    def __init__(self, ledger: Ledger, evidence_view: EvidenceView):
        if not isinstance(ledger, Ledger):
            raise ContractViolation("AcceptanceWorkflow requires a real I1 Ledger")
        if not isinstance(evidence_view, EvidenceView):
            raise ContractViolation("AcceptanceWorkflow requires a real EvidenceView")
        self.ledger = ledger
        self.evidence = evidence_view
        self.lights = Lights()

    def _append(self, op_id: str, actor: str, event_type: str, payload: Any,
                parents: tuple[str, ...] = ()) -> AppendReceipt:
        result = self.ledger.append(AppendRequest(
            op_id=op_id, actor=actor, content={"event_type": event_type, "payload": payload},
            stream=ACCEPTANCE_STREAM, parents=parents, event_class="synthetic",
        ))
        if result.event is None:
            if result.reason_code == "op_id_reuse":
                raise DuplicateConclusionConflict(f"append identity {op_id!r} has different content")
            raise AcceptanceError(f"I1 ledger refused acceptance append: {result.reason_code}")
        return _receipt(result.event, op_id)

    def events(self) -> tuple[Event, ...]:
        return tuple(self.ledger.read(stream=ACCEPTANCE_STREAM))

    def conclusions(self, request_id: str | None = None) -> tuple[AcceptanceConclusion, ...]:
        records = tuple(
            _conclusion_from_event(event) for event in self.events()
            if isinstance(event.content, Mapping)
            and event.content.get("event_type") == CONCLUSION_EVENT
        )
        if request_id is None:
            return records
        return tuple(record for record in records if record.request_id == request_id)

    def requests(self) -> tuple[AcceptanceRequest, ...]:
        return tuple(
            _request_from_event(event) for event in self.events()
            if isinstance(event.content, Mapping)
            and event.content.get("event_type") == REQUEST_EVENT
        )

    def get_request(self, request_id: str) -> AcceptanceRequest:
        for request in self.requests():
            if request.request_id == request_id:
                return request
        raise KeyError(request_id)

    def workflow_state(self, request_id: str) -> WorkflowState:
        return current_workflow_state(self.conclusions(request_id))

    def light_state(self, request_id: str) -> LightState:
        request = self.get_request(request_id)
        return replace(self.lights.snapshot(request_id), work_order_id=request.work_order_id)

    def submit(self, request: AcceptanceRequest) -> AppendReceipt:
        """Persist the exact request and at most one pending builder note."""
        if not isinstance(request, AcceptanceRequest):
            raise ContractViolation("submit requires AcceptanceRequest")
        prior = None
        if request.prior_request_id is not None:
            try:
                prior = self.get_request(request.prior_request_id)
            except KeyError as exc:
                raise InvalidTransition("prior_request_id does not exist") from exc
            if current_workflow_state(self.conclusions(prior.request_id)) not in TERMINAL_STATES:
                raise TerminalStateViolation("a reversal requires a terminal prior request")
        existing = next((item for item in self.requests() if item.request_id == request.request_id), None)
        if existing is not None:
            if existing != request:
                raise DuplicateConclusionConflict("request_id reused with different content")
            pending = self.conclusions(request.request_id)
            return _receipt(next(event for event in self.events()
                                 if event.op_id == _conclusion_op(_pending_id(request.request_id))),
                            _pending_id(request.request_id))
        self._append(_request_op(request.request_id), request.builder.principal_id,
                     REQUEST_EVENT, request.to_dict())
        pending = AcceptanceConclusion(
            schema_version=request.schema_version, conclusion_id=_pending_id(request.request_id),
            request_id=request.request_id, work_order_id=request.work_order_id,
            work_order_version=request.work_order_version,
            operation_id=request.authorization.operation_id,
            execution_attempt=request.execution.attempt, execution_ref=request.execution.execution_ref,
            actor=request.builder, actor_role=Role.BUILDER, state=AcceptanceState.PENDING,
            reason="submitted; awaiting independent acceptance", created_at=request.submitted_at,
            evidence_face_id=request.evidence_face.face_id, evidence_refs=request.evidence_refs,
        )
        receipt = self._append(_conclusion_op(pending.conclusion_id), request.builder.principal_id,
                               CONCLUSION_EVENT, pending.to_dict(),
                               parents=(f"{ACCEPTANCE_STREAM}:{self.events()[-1].seq}",))
        receipt = replace(receipt, record_id=pending.conclusion_id)
        # These are separate facts, never a combined GREEN state.
        if request.authorization.status is DecisionStatus.ALLOW:
            self.lights.authorized(request.authorization.authorization_ref,
                                   work_order_id=request.request_id)
        if (request.authorization.status is DecisionStatus.ALLOW
                and request.execution.state is ExecutionLight.EXECUTED):
            self.lights.executed(request.execution.execution_ref,
                                 work_order_id=request.request_id,
                                 executor=request.executor.principal_id)
        return receipt

    def _assert_independent(self, request: AcceptanceRequest, principal: Principal) -> None:
        if not isinstance(principal, Principal):
            raise ContractViolation("acceptor must be a Principal")
        for other in (request.builder, request.executor):
            if (principal.principal_id == other.principal_id
                    or principal.account_id == other.account_id
                    or principal.process_id == other.process_id):
                raise IndependenceViolation("acceptor needs independent principal/account/process")
        if principal.principal_id in request.authorization.approved_by:
            raise IndependenceViolation("an authorizer may not accept the same work order")
        face = self.evidence.descriptor
        if face != request.evidence_face:
            raise ContractViolation("evidence view does not exactly match the request face")
        if (face.account_id, face.process_id, face.device_id) != (
            principal.account_id, principal.process_id, principal.device_id,
        ):
            raise IndependenceViolation("evidence face must be bound to the acceptor")
        if face.account_id == request.executor.account_id or face.process_id == request.executor.process_id:
            raise IndependenceViolation("evidence face is not independent of executor")

    def _new_conclusion(self, request: AcceptanceRequest, principal: Principal,
                        state: AcceptanceState, reason: str, conclusion_id: str | None,
                        created_at: str | None, **payloads: Any) -> AcceptanceConclusion:
        if not isinstance(reason, str) or not reason.strip():
            raise ContractViolation("reason must be non-empty")
        selected_id = conclusion_id or f"{request.request_id}:{state.value}"
        return AcceptanceConclusion(
            schema_version=request.schema_version, conclusion_id=selected_id,
            request_id=request.request_id, work_order_id=request.work_order_id,
            work_order_version=request.work_order_version,
            operation_id=request.authorization.operation_id,
            execution_attempt=request.execution.attempt, execution_ref=request.execution.execution_ref,
            actor=principal, actor_role=Role.ACCEPTOR, state=state, reason=reason,
            created_at=created_at or utc_now(), evidence_face_id=request.evidence_face.face_id,
            evidence_refs=payloads.get("evidence_refs", request.evidence_refs),
            checks=payloads.get("checks", ()), command_records=payloads.get("command_records", ()),
            reconciliations=payloads.get("reconciliations", ()),
        )

    def start_review(self, request_id: str, reason: str, *, principal: Principal,
                     conclusion_id: str | None = None,
                     created_at: str | None = None) -> AppendReceipt:
        request = self.get_request(request_id)
        self._assert_independent(request, principal)
        records = self.conclusions(request_id)
        if any(record.state in TERMINAL_STATES for record in records):
            raise TerminalStateViolation("request already has a terminal conclusion")
        for record in records:
            if record.state is AcceptanceState.INDEPENDENT_REVIEW:
                if record.actor == principal:
                    candidate = self._new_conclusion(
                        request, principal, AcceptanceState.INDEPENDENT_REVIEW, reason,
                        record.conclusion_id, record.created_at,
                    )
                    if candidate != record:
                        raise DuplicateConclusionConflict("review conclusion_id reused with different content")
                    return _receipt(next(event for event in self.events()
                                         if event.op_id == _conclusion_op(record.conclusion_id)),
                                    record.conclusion_id)
                raise InvalidTransition("independent review already started by another acceptor")
        conclusion = self._new_conclusion(
            request, principal, AcceptanceState.INDEPENDENT_REVIEW, reason,
            conclusion_id, created_at,
        )
        return self._append_conclusion(conclusion)

    def _append_conclusion(self, conclusion: AcceptanceConclusion) -> AppendReceipt:
        existing = next((item for item in self.conclusions()
                         if item.conclusion_id == conclusion.conclusion_id), None)
        if existing is not None:
            if existing != conclusion:
                raise DuplicateConclusionConflict(
                    f"conclusion_id {conclusion.conclusion_id!r} already has different content"
                )
            return _receipt(next(event for event in self.events()
                                 if event.op_id == _conclusion_op(existing.conclusion_id)),
                            existing.conclusion_id)
        result = self._append(_conclusion_op(conclusion.conclusion_id), conclusion.actor.principal_id,
                              CONCLUSION_EVENT, conclusion.to_dict(),
                              parents=(f"{ACCEPTANCE_STREAM}:{self.events()[-1].seq}",))
        result = replace(result, record_id=conclusion.conclusion_id)
        if conclusion.state is AcceptanceState.ACCEPTED:
            self.lights.accepted(conclusion.conclusion_id,
                                 work_order_id=conclusion.request_id,
                                 execution_ref=conclusion.execution_ref,
                                 acceptor=conclusion.actor.principal_id)
        return result

    def conclude(
        self, request_id: str, state: AcceptanceState, reason: str, *, principal: Principal,
        checks: tuple[CheckResult, ...] = (), command_records: tuple[CommandRecord, ...] = (),
        reconciliations: tuple[CopyReconciliation, ...] = (),
        evidence_refs: tuple[EvidenceRef, ...] | None = None,
        conclusion_id: str | None = None, created_at: str | None = None,
    ) -> AppendReceipt:
        if state not in TERMINAL_STATES:
            raise InvalidTransition("conclude requires accepted, rejected, or blocked")
        request = self.get_request(request_id)
        self._assert_independent(request, principal)
        records = self.conclusions(request_id)
        # Exact conclusion replay is checked before the terminal-state guard.
        selected_id = conclusion_id or f"{request_id}:{state.value}"
        prior = next((item for item in records if item.conclusion_id == selected_id), None)
        if prior is not None:
            candidate = self._new_conclusion(
                request, principal, state, reason, conclusion_id, created_at,
                checks=checks, command_records=command_records, reconciliations=reconciliations,
                evidence_refs=request.evidence_refs if evidence_refs is None else evidence_refs,
            )
            if candidate != prior:
                raise DuplicateConclusionConflict("conclusion_id reused with different content")
            return _receipt(next(event for event in self.events()
                                 if event.op_id == _conclusion_op(prior.conclusion_id)),
                            prior.conclusion_id)
        if any(record.state in TERMINAL_STATES for record in records):
            raise TerminalStateViolation("terminal conclusions are immutable; open a new request")
        if not any(record.state is AcceptanceState.INDEPENDENT_REVIEW for record in records):
            raise InvalidTransition("independent_review must precede conclusion")
        conclusion = self._new_conclusion(
            request, principal, state, reason, conclusion_id, created_at,
            checks=checks, command_records=command_records, reconciliations=reconciliations,
            evidence_refs=request.evidence_refs if evidence_refs is None else evidence_refs,
        )
        if state is AcceptanceState.ACCEPTED:
            self._validate_acceptance(request, conclusion)
        return self._append_conclusion(conclusion)

    def _validate_acceptance(self, request: AcceptanceRequest,
                             conclusion: AcceptanceConclusion) -> None:
        if request.authorization.status is not DecisionStatus.ALLOW:
            raise AcceptanceNotReady("I3 decision is not ALLOW")
        if request.execution.state is not ExecutionLight.EXECUTED:
            raise AcceptanceNotReady("execution is not EXECUTED")
        self.evidence.assert_read_only()
        refs = {ref.evidence_id: ref for ref in conclusion.evidence_refs}
        required_ids = {ref.evidence_id for ref in request.evidence_refs if ref.required}
        missing = required_ids - set(refs)
        if missing:
            raise EvidenceMissing(f"required evidence omitted: {sorted(missing)}")
        for ref in request.evidence_refs:
            if ref.copy_id not in request.evidence_face.copy_ids:
                raise ContractViolation("evidence copy is outside the face")
            if ref.required:
                self.evidence.read_bytes(ref)
        present_required_kinds = {ref.kind for ref in conclusion.evidence_refs if ref.required}
        missing_kinds = _REQUIRED_KINDS - present_required_kinds
        if missing_kinds:
            raise AcceptanceNotReady(f"missing evidence kinds: {sorted(k.value for k in missing_kinds)}")
        for ref in conclusion.evidence_refs:
            self.evidence.read_bytes(ref)
        if request.execution.execution_ref not in refs:
            raise EvidenceMissing("execution receipt is not among the evidence refs")

        checks = {check.check_id: check for check in conclusion.checks}
        missing_checks = set(request.required_check_ids) - set(checks)
        if missing_checks:
            raise AcceptanceNotReady(f"missing required checks: {sorted(missing_checks)}")
        if any(check.status.value != "pass" for check in conclusion.checks):
            raise AcceptanceNotReady("every check must PASS")

        def cite(evidence_id: str) -> None:
            if evidence_id not in refs:
                raise EvidenceMissing(f"unknown cited evidence: {evidence_id}")
            self.evidence.read_bytes(refs[evidence_id])

        for check in conclusion.checks:
            for evidence_id in check.evidence_refs:
                cite(evidence_id)
        if not conclusion.command_records:
            raise AcceptanceNotReady("command records are required")
        for command in conclusion.command_records:
            if command.actor != request.executor or command.exit_code != 0:
                raise AcceptanceNotReady("command actor/exit code does not match successful execution")
            for evidence_id in (command.stdout_ref, command.stderr_ref,
                                command.before_ref, command.after_ref):
                cite(evidence_id)
        if not conclusion.reconciliations:
            raise AcceptanceNotReady("copy reconciliation is required")
        reconciled: set[str] = set()
        for reconciliation in conclusion.reconciliations:
            if reconciliation.status.value != "match":
                raise AcceptanceNotReady("every copy reconciliation must be MATCH")
            if set(reconciliation.copy_ids) != set(request.evidence_face.copy_ids):
                raise AcceptanceNotReady("reconciliation must cover exactly every declared copy")
            cite(reconciliation.report_ref)
            reconciled.update(reconciliation.copy_ids)
        if reconciled != set(request.evidence_face.copy_ids):
            raise AcceptanceNotReady("reconciliation does not cover every evidence copy")


__all__ = ["AcceptanceWorkflow", "EvidenceView"]

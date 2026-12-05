"""Independent acceptance workflow backed by the real I1 append-only Ledger."""
from __future__ import annotations

from dataclasses import replace
from typing import Any, Mapping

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
    NonAllowAuthorizationBinding,
    Principal,
    QuarantineRecord,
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
    binding_type = (
        AuthorizationBinding
        if authorization["status"] is DecisionStatus.ALLOW
        else NonAllowAuthorizationBinding
    )
    data["authorization"] = binding_type(**authorization)
    execution = dict(data["execution"])
    execution["state"] = ExecutionLight(execution["state"])
    data["execution"] = ExecutionBinding(**execution)
    data["risk"] = RiskLevel(data["risk"])
    return AcceptanceRequest(**data)


class AcceptanceWorkflow:
    """Submit, independently review, and conclude using only I1 events.

    ``ledger`` must be a real :class:`governance_ledger.Ledger`.  There is no
    fake sink, in-memory conclusion store, signature, key, or nonce path.
    Events are synthetic by default; ``production_opt_in=True`` promotes only
    ALLOW request/review/accepted facts to production.  BLOCKED facts always
    use quarantine and are overlaid during light recovery.
    """

    def __init__(self, ledger: Ledger, evidence_view: EvidenceView, *,
                 production_opt_in: bool = False):
        if not isinstance(ledger, Ledger):
            raise ContractViolation("AcceptanceWorkflow requires a real I1 Ledger")
        if not isinstance(evidence_view, EvidenceView):
            raise ContractViolation("AcceptanceWorkflow requires a real EvidenceView")
        if not isinstance(production_opt_in, bool):
            raise ContractViolation("production_opt_in must be boolean")
        self.ledger = ledger
        self.evidence = evidence_view
        self.production_opt_in = production_opt_in

    def _append(self, op_id: str, actor: str, event_type: str, payload: Any,
                parents: tuple[str, ...] = (), *, event_class: str = "synthetic",
                auth_ref: str | None = None) -> AppendReceipt:
        result = self.ledger.append(AppendRequest(
            op_id=op_id, actor=actor, content={"event_type": event_type, "payload": payload},
            stream=ACCEPTANCE_STREAM, parents=parents, event_class=event_class,
            auth_ref=auth_ref,
        ))
        if result.event is None:
            if result.reason_code == "op_id_reuse":
                raise DuplicateConclusionConflict(f"append identity {op_id!r} has different content")
            raise AcceptanceError(f"I1 ledger refused acceptance append: {result.reason_code}")
        return _receipt(result.event, op_id)

    def events(self) -> tuple[Event, ...]:
        return tuple(self.ledger.read(stream=ACCEPTANCE_STREAM))

    def _event_by_op_id(self, op_id: str) -> Event | None:
        return next((event for event in self.events() if event.op_id == op_id), None)

    def _request_events(self, request_id: str) -> tuple[Event, ...]:
        selected = []
        for event in self.events():
            content = event.content
            if not isinstance(content, Mapping):
                continue
            event_type = content.get("event_type")
            payload = content.get("payload")
            if not isinstance(payload, Mapping):
                continue
            if event_type == REQUEST_EVENT and payload.get("request_id") == request_id:
                selected.append(event)
            elif event_type == CONCLUSION_EVENT and payload.get("request_id") == request_id:
                selected.append(event)
        return tuple(selected)

    def _event_class(self, request: AcceptanceRequest, state: AcceptanceState) -> str:
        if state is AcceptanceState.BLOCKED:
            return "quarantine"
        if (self.production_opt_in
                and isinstance(request.authorization, AuthorizationBinding)
                and state in (AcceptanceState.PENDING, AcceptanceState.INDEPENDENT_REVIEW,
                              AcceptanceState.ACCEPTED)):
            return "production"
        return "synthetic"

    @staticmethod
    def _auth_ref(request: AcceptanceRequest) -> str | None:
        if isinstance(request.authorization, AuthorizationBinding):
            return request.authorization.authorization_ref
        return None

    @staticmethod
    def _pending(request: AcceptanceRequest) -> AcceptanceConclusion:
        return AcceptanceConclusion(
            schema_version=request.schema_version, conclusion_id=_pending_id(request.request_id),
            request_id=request.request_id, work_order_id=request.work_order_id,
            work_order_version=request.work_order_version,
            operation_id=request.authorization.operation_id,
            execution_attempt=request.execution.attempt, execution_ref=request.execution.execution_ref,
            actor=request.builder, actor_role=Role.BUILDER, state=AcceptanceState.PENDING,
            reason="submitted; awaiting independent acceptance", created_at=request.submitted_at,
            evidence_face_id=request.evidence_face.face_id, evidence_refs=request.evidence_refs,
        )

    def _append_request_and_pending(self, request: AcceptanceRequest,
                                    pending: AcceptanceConclusion) -> AppendReceipt:
        """Write request and its fixed-ID pending fact in one I1 transaction."""
        conn = self.ledger.connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            request_result = self.ledger.append_in_transaction(conn, AppendRequest(
                op_id=_request_op(request.request_id), actor=request.builder.principal_id,
                content={"event_type": REQUEST_EVENT, "payload": request.to_dict()},
                stream=ACCEPTANCE_STREAM, parents=(),
                event_class=self._event_class(request, AcceptanceState.PENDING),
                auth_ref=self._auth_ref(request),
            ))
            if request_result.event is None:
                if request_result.reason_code == "op_id_reuse":
                    raise DuplicateConclusionConflict("request_id reused with different content")
                raise AcceptanceError(
                    f"I1 ledger refused acceptance request: {request_result.reason_code}"
                )
            pending_result = self.ledger.append_in_transaction(conn, AppendRequest(
                op_id=_conclusion_op(pending.conclusion_id), actor=request.builder.principal_id,
                content={"event_type": CONCLUSION_EVENT, "payload": pending.to_dict()},
                stream=ACCEPTANCE_STREAM,
                parents=(f"{request_result.event.stream}:{request_result.event.seq}",),
                event_class=self._event_class(request, AcceptanceState.PENDING),
                auth_ref=self._auth_ref(request),
            ))
            if pending_result.event is None:
                if pending_result.reason_code == "op_id_reuse":
                    raise DuplicateConclusionConflict(
                        f"append identity {pending.conclusion_id!r} has different content"
                    )
                raise AcceptanceError(
                    f"I1 ledger refused acceptance pending: {pending_result.reason_code}"
                )
            conn.commit()
            return replace(_receipt(pending_result.event, pending.conclusion_id),
                           record_id=pending.conclusion_id)
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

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

    def quarantine_records(self, request_id: str | None = None) -> tuple[QuarantineRecord, ...]:
        records = []
        for event in self.events():
            if event.event_class != "quarantine":
                continue
            content = event.content
            if not isinstance(content, Mapping) or content.get("event_type") != CONCLUSION_EVENT:
                continue
            conclusion = _conclusion_from_event(event)
            if conclusion.state is not AcceptanceState.BLOCKED:
                continue
            if request_id is not None and conclusion.request_id != request_id:
                continue
            records.append(QuarantineRecord(
                request_id=conclusion.request_id, conclusion_id=conclusion.conclusion_id,
                event_ref=f"{event.stream}:{event.seq}", reason=conclusion.reason,
                created_at=conclusion.created_at,
            ))
        return tuple(records)

    def _production_light_state(self, request_id: str) -> LightState:
        request = self.get_request(request_id)
        request_event = self._event_by_op_id(_request_op(request_id))
        if (request_event is None or request_event.event_class != "production"
                or not isinstance(request.authorization, AuthorizationBinding)
                or request_event.auth_ref != request.authorization.authorization_ref):
            return LightState(work_order_id=request.work_order_id)
        if request.execution.state is not ExecutionLight.EXECUTED:
            return LightState(
                authorized=True, executed=False, accepted=False,
                work_order_id=request.work_order_id,
                authorization_ref=request.authorization.authorization_ref,
            )
        state = LightState(
            authorized=True, executed=True, accepted=False,
            work_order_id=request.work_order_id,
            authorization_ref=request.authorization.authorization_ref,
            execution_ref=request.execution.execution_ref, executor=request.executor.principal_id,
        )
        review = None
        accepted = None
        for event in self._request_events(request_id):
            if event.event_class != "production":
                continue
            if event.auth_ref != request.authorization.authorization_ref:
                continue
            content = event.content
            if not isinstance(content, Mapping) or content.get("event_type") != CONCLUSION_EVENT:
                continue
            conclusion = _conclusion_from_event(event)
            if (conclusion.work_order_id != request.work_order_id
                    or conclusion.work_order_version != request.work_order_version
                    or conclusion.operation_id != request.authorization.operation_id
                    or conclusion.execution_attempt != request.execution.attempt
                    or conclusion.execution_ref != request.execution.execution_ref):
                continue
            if conclusion.state is AcceptanceState.INDEPENDENT_REVIEW:
                review = conclusion
            elif conclusion.state is AcceptanceState.ACCEPTED:
                accepted = conclusion
        if review is None or accepted is None:
            return state
        for actor in (review.actor, accepted.actor):
            if (actor.principal_id in (request.builder.principal_id, request.executor.principal_id)
                    or actor.account_id in (request.builder.account_id, request.executor.account_id)
                    or actor.process_id in (request.builder.process_id, request.executor.process_id)):
                return state
            if (actor.principal_id in request.authorization.approved_by
                    and not request.allow_authorizer_as_acceptor):
                return state
        return replace(
            state, accepted=True, acceptance_ref=accepted.conclusion_id,
            acceptor=accepted.actor.principal_id,
        )

    def light_state(self, request_id: str, *, include_quarantine: bool = True) -> LightState:
        """Recover production lights and explicitly overlay quarantine blocks.

        Production positives are the only source of true lights.  A quarantine
        BLOCKED fact is authoritative for this request and forces all three
        lights false, even when earlier production facts exist.
        """
        if not include_quarantine:
            raise ContractViolation("light recovery must explicitly include quarantine")
        request = self.get_request(request_id)
        quarantined = self.quarantine_records(request_id)
        if quarantined:
            return LightState(
                authorized=False, executed=False, accepted=False,
                work_order_id=request.work_order_id, blocked=True,
                quarantine_refs=tuple(record.event_ref for record in quarantined),
            )
        return self._production_light_state(request_id)

    def recover(self, request_id: str, *, include_quarantine: bool) -> LightState:
        """Explicit recovery entry point; callers must include quarantine."""
        return self.light_state(request_id, include_quarantine=include_quarantine)

    def recover_light_state(self, request_id: str, *, include_quarantine: bool) -> LightState:
        return self.recover(request_id, include_quarantine=include_quarantine)

    def submit(self, request: AcceptanceRequest) -> AppendReceipt:
        """Persist the exact request and at most one fixed-ID pending note.

        New submissions write both facts in one real I1 transaction.  If an
        older/crashed writer left only the request, the pending fact is repaired
        with its fixed op_id and an exact parent reference to that request event.
        """
        if not isinstance(request, AcceptanceRequest):
            raise ContractViolation("submit requires AcceptanceRequest")
        if request.prior_request_id is not None:
            try:
                prior = self.get_request(request.prior_request_id)
            except KeyError as exc:
                raise InvalidTransition("prior_request_id does not exist") from exc
            if current_workflow_state(self.conclusions(prior.request_id)) not in TERMINAL_STATES:
                raise TerminalStateViolation("a reversal requires a terminal prior request")
        pending = self._pending(request)
        existing = next((item for item in self.requests() if item.request_id == request.request_id), None)
        if existing is not None:
            if existing != request:
                raise DuplicateConclusionConflict("request_id reused with different content")
            pending_event = self._event_by_op_id(_conclusion_op(pending.conclusion_id))
            if pending_event is not None:
                if _conclusion_from_event(pending_event) != pending:
                    raise DuplicateConclusionConflict(
                        "fixed pending op_id reused with different content"
                    )
                return replace(_receipt(pending_event, pending.conclusion_id),
                               record_id=pending.conclusion_id)
            request_event = self._event_by_op_id(_request_op(request.request_id))
            if request_event is None:
                raise AcceptanceError("request exists without its stable request event")
            receipt = self._append(
                _conclusion_op(pending.conclusion_id), request.builder.principal_id,
                CONCLUSION_EVENT, pending.to_dict(),
                parents=(f"{request_event.stream}:{request_event.seq}",),
                event_class=request_event.event_class, auth_ref=request_event.auth_ref,
            )
            return replace(receipt, record_id=pending.conclusion_id)
        return self._append_request_and_pending(request, pending)

    def _assert_independent(self, request: AcceptanceRequest, principal: Principal) -> None:
        if not isinstance(principal, Principal):
            raise ContractViolation("acceptor must be a Principal")
        for other in (request.builder, request.executor):
            if (principal.principal_id == other.principal_id
                    or principal.account_id == other.account_id
                    or principal.process_id == other.process_id):
                raise IndependenceViolation("acceptor needs independent principal/account/process")
        if (isinstance(request.authorization, AuthorizationBinding)
                and principal.principal_id in request.authorization.approved_by
                and not request.allow_authorizer_as_acceptor):
            raise IndependenceViolation("an authorizer may not accept the same work order by default")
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
            event = self._event_by_op_id(_conclusion_op(existing.conclusion_id))
            if event is None:
                raise AcceptanceError("conclusion exists without its stable ledger event")
            return replace(_receipt(event, existing.conclusion_id), record_id=existing.conclusion_id)
        request = self.get_request(conclusion.request_id)
        request_events = self._request_events(conclusion.request_id)
        if not request_events:
            raise AcceptanceError("cannot append a conclusion without its request event")
        parent = max(request_events, key=lambda event: event.seq)
        result = self._append(
            _conclusion_op(conclusion.conclusion_id), conclusion.actor.principal_id,
            CONCLUSION_EVENT, conclusion.to_dict(),
            parents=(f"{parent.stream}:{parent.seq}",),
            event_class=self._event_class(request, conclusion.state),
            auth_ref=self._auth_ref(request),
        )
        return replace(result, record_id=conclusion.conclusion_id)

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
        if not isinstance(request.authorization, AuthorizationBinding):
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

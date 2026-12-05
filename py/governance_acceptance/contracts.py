"""Plain-data contracts for independent acceptance (zero cryptography).

The workflow consumes a frozen I3 ALLOW Decision/Grant snapshot or a typed
non-ALLOW decision fact, plus an execution receipt.  It never calls an
authorization provider or retries an execution.
"""
from __future__ import annotations

from dataclasses import dataclass, fields, is_dataclass
from datetime import datetime, timezone
from enum import Enum
import os
from pathlib import Path
from typing import Any

from governance_auth import AuthorizationRequest, Decision, Grant, RiskLevel

SCHEMA_VERSION = "i4.acceptance.v1"
ACCEPTANCE_STREAM = "governance-acceptance"
REQUEST_EVENT = "acceptance.request"
CONCLUSION_EVENT = "acceptance.conclusion"


class AcceptanceError(RuntimeError):
    """Base acceptance failure."""


class ContractViolation(AcceptanceError, ValueError):
    """Malformed or inconsistent contract data."""


class BuilderPermissionViolation(AcceptanceError):
    """A builder attempted to advance beyond pending."""


class IndependenceViolation(AcceptanceError):
    """The acceptor shares identity, account, or process with another role."""


class EvidenceMissing(AcceptanceError):
    """Required evidence cannot be read."""


class ReadOnlyViolation(AcceptanceError):
    """The evidence tree is writable or contains an unsafe path."""


class InvalidTransition(AcceptanceError):
    """The requested transition violates append-only workflow order."""


class TerminalStateViolation(AcceptanceError):
    """A terminal request cannot be reopened or rewritten in place."""


class DuplicateConclusionConflict(AcceptanceError):
    """A conclusion identity was reused with different content."""


class AcceptanceNotReady(AcceptanceError):
    """One or more acceptance conditions failed."""


class Role(str, Enum):
    BUILDER = "builder"
    EXECUTOR = "executor"
    AUTHORIZER = "authorizer"
    ACCEPTOR = "acceptor"
    CUSTODIAN = "custodian"
    RECONCILER = "reconciler"


class EvidenceKind(str, Enum):
    AUTHORIZATION_RECORD = "authorization_record"
    EXECUTION_RECEIPT = "execution_receipt"
    COMMAND_RECORD = "command_record"
    COMMAND_OUTPUT = "command_output"
    STATE_OBSERVATION = "state_observation"
    COPY_MANIFEST = "copy_manifest"
    RECONCILIATION_REPORT = "reconciliation_report"
    OTHER = "other"


class DecisionStatus(str, Enum):
    ALLOW = "ALLOW"
    DENY = "DENY"
    UNKNOWN = "UNKNOWN"


class ExecutionLight(str, Enum):
    EXECUTED = "executed"
    FAILED = "failed"
    UNKNOWN = "unknown"


class AcceptanceState(str, Enum):
    PENDING = "pending"
    INDEPENDENT_REVIEW = "independent_review"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    BLOCKED = "blocked"


class WorkflowState(str, Enum):
    SUBMITTED = "submitted"
    INDEPENDENT_REVIEW = "independent_review"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    BLOCKED = "blocked"


class CheckStatus(str, Enum):
    PASS = "pass"
    FAIL = "fail"
    BLOCKED = "blocked"


class ReconciliationStatus(str, Enum):
    MATCH = "match"
    DIVERGED = "diverged"
    MISSING = "missing"
    UNKNOWN = "unknown"


TERMINAL_STATES = frozenset({
    AcceptanceState.ACCEPTED, AcceptanceState.REJECTED, AcceptanceState.BLOCKED,
})


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _text(value: Any, name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ContractViolation(f"{name} must be a non-empty string")


def _relative_path_parts(value: str) -> tuple[str, ...]:
    """Return canonical relative components or fail closed.

    ``Path`` normalizes repeated separators and ``.`` before exposing ``parts``.
    Evidence references must instead name one unambiguous component per level,
    so inspect the original string as well as the parsed path.
    """
    if not isinstance(value, str) or not value.strip():
        raise ContractViolation("relative_path must be a non-empty string")
    if "\x00" in value:
        raise ContractViolation("relative_path must not contain NUL")
    path = Path(value)
    if path.is_absolute() or not path.parts:
        raise ContractViolation("relative_path must be a contained relative path")
    normalized = value
    if os.altsep:
        normalized = normalized.replace(os.altsep, os.sep)
    parts = tuple(normalized.split(os.sep))
    if any(part in ("", ".", "..") for part in parts):
        raise ContractViolation("relative_path must contain only canonical relative components")
    return parts


def _positive(value: Any, name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ContractViolation(f"{name} must be a positive integer")


def _unique(values: tuple[str, ...], name: str) -> None:
    if len(values) != len(set(values)):
        raise ContractViolation(f"{name} must not contain duplicates")


def _jsonable(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        return value.isoformat()
    if is_dataclass(value):
        return {f.name: _jsonable(getattr(value, f.name)) for f in fields(value)}
    if isinstance(value, (tuple, list)):
        return [_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    return value


class _JsonMixin:
    def to_dict(self) -> dict[str, Any]:
        return _jsonable(self)


@dataclass(frozen=True)
class Principal(_JsonMixin):
    principal_id: str
    account_id: str
    process_id: str
    device_id: str

    def __post_init__(self) -> None:
        for name in ("principal_id", "account_id", "process_id", "device_id"):
            _text(getattr(self, name), name)


@dataclass(frozen=True)
class EvidenceRef(_JsonMixin):
    evidence_id: str
    kind: EvidenceKind
    relative_path: str
    producer_id: str
    captured_at: str
    copy_id: str
    required: bool = True

    def __post_init__(self) -> None:
        for name in ("evidence_id", "relative_path", "producer_id", "captured_at", "copy_id"):
            _text(getattr(self, name), name)
        if not isinstance(self.kind, EvidenceKind):
            raise ContractViolation("kind must be EvidenceKind")
        _relative_path_parts(self.relative_path)
        if not isinstance(self.required, bool):
            raise ContractViolation("required must be boolean")


@dataclass(frozen=True)
class EvidenceFace(_JsonMixin):
    face_id: str
    root: str
    account_id: str
    process_id: str
    device_id: str
    copy_ids: tuple[str, ...]
    read_only: bool

    def __post_init__(self) -> None:
        for name in ("face_id", "root", "account_id", "process_id", "device_id"):
            _text(getattr(self, name), name)
        object.__setattr__(self, "copy_ids", tuple(self.copy_ids))
        if len(self.copy_ids) < 2:
            raise ContractViolation("at least two evidence copies are required")
        for copy_id in self.copy_ids:
            _text(copy_id, "copy_id")
        _unique(self.copy_ids, "copy_ids")
        if not isinstance(self.read_only, bool):
            raise ContractViolation("read_only must be boolean")


@dataclass(frozen=True)
class AuthorizationBinding(_JsonMixin):
    """Exact I3 ALLOW decision/grant fields needed for independent checking.

    This type is deliberately ALLOW-only.  A denied or unknown decision has no
    Grant and must use :class:`NonAllowAuthorizationBinding`; reusing this type
    with a non-ALLOW status would manufacture an authorization-shaped object.
    """

    authorization_ref: str
    status: DecisionStatus
    provider_id: str
    provider_version: str
    work_order_id: str
    work_order_version: int
    operation_id: str
    target: str
    operation: str
    scope: str
    expected_state_version: int | str
    risk: RiskLevel
    requester_id: str
    approved_by: tuple[str, ...]
    evidence_ref: str | None
    issued_at: str
    expires_at: str

    def __post_init__(self) -> None:
        if not isinstance(self.status, DecisionStatus):
            raise ContractViolation("status must be DecisionStatus")
        if self.status is not DecisionStatus.ALLOW:
            raise ContractViolation("AuthorizationBinding is ALLOW-only; use NonAllowAuthorizationBinding")
        for name in ("authorization_ref", "provider_id", "provider_version", "work_order_id",
                     "operation_id", "target", "operation", "scope", "requester_id",
                     "issued_at", "expires_at"):
            _text(getattr(self, name), name)
        _positive(self.work_order_version, "work_order_version")
        if self.expected_state_version is None or self.expected_state_version == "":
            raise ContractViolation("expected_state_version is required")
        if not isinstance(self.risk, RiskLevel):
            raise ContractViolation("risk must be I3 RiskLevel")
        object.__setattr__(self, "approved_by", tuple(self.approved_by))
        for approver in self.approved_by:
            _text(approver, "approver")
        _unique(self.approved_by, "approved_by")
        if self.evidence_ref is not None:
            _text(self.evidence_ref, "evidence_ref")

    @classmethod
    def from_decision(
        cls, decision: Decision, request: AuthorizationRequest, *, executor_id: str,
    ) -> "AuthorizationBinding":
        """Copy an actual I3 ALLOW result, rejecting a missing/loose Grant."""
        if not isinstance(decision, Decision):
            raise ContractViolation("decision must be an I3 Decision")
        if decision.status.value != DecisionStatus.ALLOW.value:
            raise ContractViolation("non-ALLOW decisions require NonAllowAuthorizationBinding")
        grant = decision.grant
        if not isinstance(grant, Grant):
            raise ContractViolation("ALLOW acceptance requires the exact I3 Grant")
        checks = {
            "work_order_id": grant.work_order_id, "version": grant.version,
            "target": grant.target, "operation": grant.operation, "scope": grant.scope,
            "expected_state_version": grant.expected_state_version,
            "risk": grant.risk, "requester": grant.requester,
        }
        for field, expected in checks.items():
            if expected != getattr(request, field):
                raise ContractViolation(f"I3 grant/request {field} mismatch")
        if grant.operation_id is not None and grant.operation_id != request.operation_id:
            raise ContractViolation("I3 grant operation_id mismatch")
        if request.executor is not None and request.executor != executor_id:
            raise ContractViolation("I3 request executor mismatch")
        if executor_id in grant.approved_by:
            raise ContractViolation("executor must not approve their own work order")
        return cls(
            authorization_ref=grant.grant_ref, status=DecisionStatus.ALLOW,
            provider_id=decision.provider_id, provider_version=decision.provider_version,
            work_order_id=grant.work_order_id, work_order_version=grant.version,
            operation_id=request.operation_id, target=grant.target, operation=grant.operation,
            scope=grant.scope, expected_state_version=grant.expected_state_version,
            risk=grant.risk, requester_id=grant.requester,
            approved_by=grant.approved_by, evidence_ref=grant.evidence_ref,
            issued_at=grant.issued_at.isoformat(), expires_at=grant.expires_at.isoformat(),
        )


@dataclass(frozen=True)
class NonAllowAuthorizationBinding(_JsonMixin):
    """Typed I3 DENY/UNKNOWN fact with no Grant or authorization reference."""

    status: DecisionStatus
    provider_id: str
    provider_version: str
    work_order_id: str
    work_order_version: int
    operation_id: str
    target: str
    operation: str
    scope: str
    expected_state_version: int | str
    risk: RiskLevel
    requester_id: str
    reason: str
    decided_at: str
    evidence_ref: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.status, DecisionStatus):
            raise ContractViolation("status must be DecisionStatus")
        if self.status not in (DecisionStatus.DENY, DecisionStatus.UNKNOWN):
            raise ContractViolation("NonAllowAuthorizationBinding accepts only DENY or UNKNOWN")
        for name in ("provider_id", "provider_version", "work_order_id", "operation_id",
                     "target", "operation", "scope", "requester_id", "reason", "decided_at"):
            _text(getattr(self, name), name)
        _positive(self.work_order_version, "work_order_version")
        if self.expected_state_version is None or self.expected_state_version == "":
            raise ContractViolation("expected_state_version is required")
        if not isinstance(self.risk, RiskLevel):
            raise ContractViolation("risk must be I3 RiskLevel")
        if self.evidence_ref is not None:
            _text(self.evidence_ref, "evidence_ref")

    @classmethod
    def from_decision(
        cls, decision: Decision, request: AuthorizationRequest, *, decided_at: str,
    ) -> "NonAllowAuthorizationBinding":
        """Copy a real non-ALLOW I3 decision without inventing a Grant."""
        if not isinstance(decision, Decision):
            raise ContractViolation("decision must be an I3 Decision")
        if decision.status.value not in (DecisionStatus.DENY.value, DecisionStatus.UNKNOWN.value):
            raise ContractViolation("NonAllowAuthorizationBinding requires DENY or UNKNOWN")
        if decision.grant is not None:
            raise ContractViolation("non-ALLOW decisions must not carry a Grant")
        if not isinstance(request, AuthorizationRequest):
            raise ContractViolation("request must be an I3 AuthorizationRequest")
        return cls(
            status=DecisionStatus(decision.status.value), provider_id=decision.provider_id,
            provider_version=decision.provider_version, work_order_id=request.work_order_id,
            work_order_version=request.version, operation_id=request.operation_id,
            target=request.target, operation=request.operation, scope=request.scope,
            expected_state_version=request.expected_state_version, risk=request.risk,
            requester_id=request.requester,
            reason=decision.reason if decision.reason and decision.reason.strip() else decision.status.value,
            decided_at=decided_at, evidence_ref=decision.evidence_ref,
        )


# A concise alias for callers that already know the surrounding type is an
# authorization binding.  The canonical exported name remains explicit.
NonAllowBinding = NonAllowAuthorizationBinding


@dataclass(frozen=True)
class ExecutionBinding(_JsonMixin):
    execution_ref: str
    operation_id: str
    attempt: int
    executor_id: str
    state: ExecutionLight
    finished_at: str

    def __post_init__(self) -> None:
        for name in ("execution_ref", "operation_id", "executor_id", "finished_at"):
            _text(getattr(self, name), name)
        _positive(self.attempt, "attempt")
        if not isinstance(self.state, ExecutionLight):
            raise ContractViolation("state must be ExecutionLight")


@dataclass(frozen=True)
class AcceptanceRequest(_JsonMixin):
    schema_version: str
    request_id: str
    work_order_id: str
    work_order_version: int
    target: str
    operation: str
    scope: str
    expected_state_version: int | str
    risk: RiskLevel
    requester_id: str
    builder: Principal
    executor: Principal
    submitted_at: str
    evidence_face: EvidenceFace
    evidence_refs: tuple[EvidenceRef, ...]
    required_check_ids: tuple[str, ...]
    authorization: AuthorizationBinding | NonAllowAuthorizationBinding
    execution: ExecutionBinding
    prior_request_id: str | None = None
    allow_authorizer_as_acceptor: bool = False
    acceptor_policy_ref: str | None = None

    def __post_init__(self) -> None:
        if self.schema_version != SCHEMA_VERSION:
            raise ContractViolation(f"schema_version must be {SCHEMA_VERSION}")
        for name in ("request_id", "work_order_id", "target", "operation", "scope",
                     "requester_id", "submitted_at"):
            _text(getattr(self, name), name)
        _positive(self.work_order_version, "work_order_version")
        if not isinstance(self.risk, RiskLevel):
            raise ContractViolation("risk must be I3 RiskLevel")
        if self.expected_state_version is None or self.expected_state_version == "":
            raise ContractViolation("expected_state_version is required")
        if not isinstance(self.builder, Principal) or not isinstance(self.executor, Principal):
            raise ContractViolation("builder and executor must be Principal")
        if not isinstance(self.evidence_face, EvidenceFace):
            raise ContractViolation("evidence_face must be EvidenceFace")
        object.__setattr__(self, "evidence_refs", tuple(self.evidence_refs))
        object.__setattr__(self, "required_check_ids", tuple(self.required_check_ids))
        if not self.evidence_refs or not self.required_check_ids:
            raise ContractViolation("evidence_refs and required_check_ids are required")
        if any(not isinstance(ref, EvidenceRef) for ref in self.evidence_refs):
            raise ContractViolation("evidence_refs must contain EvidenceRef values")
        _unique(tuple(ref.evidence_id for ref in self.evidence_refs), "evidence_ids")
        for ref in self.evidence_refs:
            if ref.copy_id not in self.evidence_face.copy_ids:
                raise ContractViolation("evidence copy is not declared by the face")
        for check_id in self.required_check_ids:
            _text(check_id, "required check id")
        _unique(self.required_check_ids, "required_check_ids")
        if not isinstance(self.authorization, (AuthorizationBinding, NonAllowAuthorizationBinding)):
            raise ContractViolation(
                "authorization must be AuthorizationBinding or NonAllowAuthorizationBinding"
            )
        if not isinstance(self.execution, ExecutionBinding):
            raise ContractViolation("execution must be ExecutionBinding")
        if not isinstance(self.allow_authorizer_as_acceptor, bool):
            raise ContractViolation("allow_authorizer_as_acceptor must be boolean")
        if self.allow_authorizer_as_acceptor:
            _text(self.acceptor_policy_ref, "acceptor_policy_ref")
        elif self.acceptor_policy_ref is not None:
            raise ContractViolation("acceptor_policy_ref requires allow_authorizer_as_acceptor")
        checks = {
            "work_order_id": self.work_order_id, "work_order_version": self.work_order_version,
            "target": self.target, "operation": self.operation, "scope": self.scope,
            "expected_state_version": self.expected_state_version, "risk": self.risk,
            "requester_id": self.requester_id,
        }
        for name, expected in checks.items():
            if getattr(self.authorization, name) != expected:
                raise ContractViolation(f"I3 authorization {name} does not match request")
        if self.execution.operation_id != self.authorization.operation_id:
            raise ContractViolation("execution operation does not match authorization")
        if self.execution.executor_id != self.executor.principal_id:
            raise ContractViolation("execution executor does not match request")
        if (isinstance(self.authorization, AuthorizationBinding)
                and self.executor.principal_id in self.authorization.approved_by):
            raise ContractViolation("executor must not approve own work order")
        if self.prior_request_id is not None:
            _text(self.prior_request_id, "prior_request_id")


@dataclass(frozen=True)
class CommandRecord(_JsonMixin):
    command_id: str
    argv: tuple[str, ...]
    cwd: str
    actor: Principal
    started_at: str
    ended_at: str
    exit_code: int
    stdout_ref: str
    stderr_ref: str
    before_ref: str
    after_ref: str

    def __post_init__(self) -> None:
        for name in ("command_id", "cwd", "started_at", "ended_at", "stdout_ref",
                     "stderr_ref", "before_ref", "after_ref"):
            _text(getattr(self, name), name)
        object.__setattr__(self, "argv", tuple(self.argv))
        if not self.argv or any(not isinstance(arg, str) or not arg for arg in self.argv):
            raise ContractViolation("argv must contain non-empty strings")
        if not isinstance(self.actor, Principal):
            raise ContractViolation("actor must be Principal")
        if isinstance(self.exit_code, bool) or not isinstance(self.exit_code, int):
            raise ContractViolation("exit_code must be integer")


@dataclass(frozen=True)
class CheckResult(_JsonMixin):
    check_id: str
    status: CheckStatus
    evidence_refs: tuple[str, ...]
    detail: str

    def __post_init__(self) -> None:
        for name in ("check_id", "detail"):
            _text(getattr(self, name), name)
        if not isinstance(self.status, CheckStatus):
            raise ContractViolation("status must be CheckStatus")
        object.__setattr__(self, "evidence_refs", tuple(self.evidence_refs))
        if not self.evidence_refs:
            raise ContractViolation("check evidence_refs are required")
        for ref in self.evidence_refs:
            _text(ref, "check evidence ref")
        _unique(self.evidence_refs, "check evidence_refs")


@dataclass(frozen=True)
class CopyReconciliation(_JsonMixin):
    reconciliation_id: str
    report_ref: str
    copy_ids: tuple[str, ...]
    status: ReconciliationStatus
    reconciler_id: str
    checked_at: str
    divergence_refs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for name in ("reconciliation_id", "report_ref", "reconciler_id", "checked_at"):
            _text(getattr(self, name), name)
        object.__setattr__(self, "copy_ids", tuple(self.copy_ids))
        object.__setattr__(self, "divergence_refs", tuple(self.divergence_refs))
        if len(self.copy_ids) < 2:
            raise ContractViolation("reconciliation needs at least two copies")
        for copy_id in self.copy_ids:
            _text(copy_id, "reconciliation copy id")
        _unique(self.copy_ids, "reconciliation copy_ids")
        if not isinstance(self.status, ReconciliationStatus):
            raise ContractViolation("status must be ReconciliationStatus")
        for ref in self.divergence_refs:
            _text(ref, "divergence ref")
        _unique(self.divergence_refs, "divergence_refs")
        if self.status is ReconciliationStatus.MATCH and self.divergence_refs:
            raise ContractViolation("MATCH cannot cite divergences")


@dataclass(frozen=True)
class AcceptanceConclusion(_JsonMixin):
    schema_version: str
    conclusion_id: str
    request_id: str
    work_order_id: str
    work_order_version: int
    operation_id: str
    execution_attempt: int
    execution_ref: str
    actor: Principal
    actor_role: Role
    state: AcceptanceState
    reason: str
    created_at: str
    evidence_face_id: str
    checks: tuple[CheckResult, ...] = ()
    command_records: tuple[CommandRecord, ...] = ()
    reconciliations: tuple[CopyReconciliation, ...] = ()
    evidence_refs: tuple[EvidenceRef, ...] = ()

    def __post_init__(self) -> None:
        if self.schema_version != SCHEMA_VERSION:
            raise ContractViolation(f"schema_version must be {SCHEMA_VERSION}")
        for name in ("conclusion_id", "request_id", "work_order_id", "operation_id",
                     "execution_ref", "reason", "created_at", "evidence_face_id"):
            _text(getattr(self, name), name)
        _positive(self.work_order_version, "work_order_version")
        _positive(self.execution_attempt, "execution_attempt")
        if not isinstance(self.actor, Principal):
            raise ContractViolation("actor must be Principal")
        if not isinstance(self.actor_role, Role) or not isinstance(self.state, AcceptanceState):
            raise ContractViolation("actor_role/state have wrong type")
        if self.state is AcceptanceState.PENDING and self.actor_role is not Role.BUILDER:
            raise ContractViolation("only builder may write pending")
        if self.state is not AcceptanceState.PENDING and self.actor_role is not Role.ACCEPTOR:
            raise ContractViolation("only acceptor may advance review")
        _unique(tuple(c.check_id for c in self.checks), "check_ids")
        _unique(tuple(c.command_id for c in self.command_records), "command_ids")
        _unique(tuple(r.reconciliation_id for r in self.reconciliations), "reconciliation_ids")
        _unique(tuple(ref.evidence_id for ref in self.evidence_refs), "evidence_ids")
        if self.state is AcceptanceState.ACCEPTED and not (
            self.checks and self.command_records and self.reconciliations and self.evidence_refs
        ):
            raise ContractViolation("ACCEPTED requires checks, commands, reconciliation, evidence")


@dataclass(frozen=True)
class AppendReceipt(_JsonMixin):
    stream: str
    seq: int
    record_id: str
    recorded_at: str

    def __post_init__(self) -> None:
        _text(self.stream, "stream")
        _positive(self.seq, "seq")
        _text(self.record_id, "record_id")
        _text(self.recorded_at, "recorded_at")


@dataclass(frozen=True)
class LightState(_JsonMixin):
    authorized: bool = False
    executed: bool = False
    accepted: bool = False
    work_order_id: str | None = None
    authorization_ref: str | None = None
    execution_ref: str | None = None
    acceptance_ref: str | None = None
    executor: str | None = None
    acceptor: str | None = None
    blocked: bool = False
    quarantine_refs: tuple[str, ...] = ()
    recovery_complete: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(self, "quarantine_refs", tuple(self.quarantine_refs))
        for ref in self.quarantine_refs:
            _text(ref, "quarantine ref")
        _unique(self.quarantine_refs, "quarantine_refs")
        if not isinstance(self.blocked, bool) or not isinstance(self.recovery_complete, bool):
            raise ContractViolation("blocked/recovery_complete must be boolean")
        if self.blocked and (self.authorized or self.executed or self.accepted):
            raise ContractViolation("blocked recovery state cannot have production lights")

    @property
    def lights(self) -> dict[str, bool]:
        return {"AUTHORIZED": self.authorized, "EXECUTED": self.executed,
                "ACCEPTED": self.accepted}

    def as_dict(self) -> dict[str, Any]:
        return self.to_dict()


@dataclass(frozen=True)
class QuarantineRecord(_JsonMixin):
    """A blocked acceptance fact recovered from the quarantine event class."""

    request_id: str
    conclusion_id: str
    event_ref: str
    reason: str
    created_at: str

    def __post_init__(self) -> None:
        for name in ("request_id", "conclusion_id", "event_ref", "reason", "created_at"):
            _text(getattr(self, name), name)


def current_workflow_state(conclusions: tuple[AcceptanceConclusion, ...]) -> WorkflowState:
    for conclusion in conclusions:
        if conclusion.state in TERMINAL_STATES:
            return WorkflowState(conclusion.state.value)
    if any(c.state is AcceptanceState.INDEPENDENT_REVIEW for c in conclusions):
        return WorkflowState.INDEPENDENT_REVIEW
    return WorkflowState.SUBMITTED


__all__ = [name for name, value in list(globals().items())
           if not name.startswith("_") and getattr(value, "__module__", None) == __name__]

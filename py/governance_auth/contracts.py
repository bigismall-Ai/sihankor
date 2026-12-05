"""Contracts for the cryptography-free governance authorization boundary.

The types in this module are deliberately plain data.  They describe who asked
for what, what an authorization source decided, and which references were
recorded.  They do not verify signatures, hold keys, or interpret opaque
provider evidence.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Callable, Mapping, Protocol, runtime_checkable


class AuthorizationError(ValueError):
    """Raised when a governance invariant would be violated."""


def utc_now() -> datetime:
    """Return an aware UTC timestamp (kept injectable for deterministic tests)."""

    return datetime.now(timezone.utc)


def as_utc(value: datetime | str | int | float, *, field_name: str = "time") -> datetime:
    """Normalize a timestamp to aware UTC.

    Naive datetimes are interpreted as UTC.  ISO-8601 strings and epoch
    seconds are accepted so callers do not need to depend on one clock type.
    """

    if isinstance(value, datetime):
        result = value
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            raise ValueError(f"{field_name} must not be empty")
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        result = datetime.fromisoformat(text)
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        result = datetime.fromtimestamp(value, tz=timezone.utc)
    else:
        raise TypeError(f"{field_name} must be a datetime, ISO-8601 string, or epoch seconds")
    if result.tzinfo is None:
        result = result.replace(tzinfo=timezone.utc)
    return result.astimezone(timezone.utc)


def _text(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")
    return value.strip()


class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"

    @classmethod
    def parse(cls, value: RiskLevel | str) -> "RiskLevel":
        if isinstance(value, cls):
            return value
        if isinstance(value, str):
            normalized = value.strip().lower()
            for item in cls:
                if item.value == normalized or item.name.lower() == normalized:
                    return item
        raise ValueError(f"unknown risk level: {value!r}")


class DecisionStatus(str, Enum):
    ALLOW = "ALLOW"
    DENY = "DENY"
    UNKNOWN = "UNKNOWN"

    @classmethod
    def parse(cls, value: DecisionStatus | str) -> "DecisionStatus":
        if isinstance(value, cls):
            return value
        if isinstance(value, str):
            normalized = value.strip().upper()
            for item in cls:
                if item.value == normalized:
                    return item
        raise ValueError(f"unknown decision status: {value!r}")


class WorkOrderStatus(str, Enum):
    DRAFT = "DRAFT"
    APPROVED = "APPROVED"
    AUTHORIZED = "AUTHORIZED"
    CONSUMED = "CONSUMED"
    EXPIRED = "EXPIRED"
    REVOKED = "REVOKED"


class ConsumeStatus(str, Enum):
    CONSUMED = "CONSUMED"
    REPLAY = "REPLAY"
    REJECTED = "REJECTED"


class WriteZone(str, Enum):
    AUTHORIZATION = "authorization"
    EXECUTION = "execution"
    ACCEPTANCE = "acceptance"


@dataclass(frozen=True)
class WorkOrder:
    """A single-use, versioned request for one production operation."""

    work_order_id: str
    version: int
    target: str
    operation: str
    scope: str
    expected_state_version: int | str
    risk: RiskLevel
    expires_at: datetime
    requester: str
    required_approvals: int = 2
    production: bool = True
    created_at: datetime = field(default_factory=utc_now)
    status: WorkOrderStatus = WorkOrderStatus.DRAFT

    def __post_init__(self) -> None:
        object.__setattr__(self, "work_order_id", _text(self.work_order_id, "work_order_id"))
        if isinstance(self.version, bool) or not isinstance(self.version, int) or self.version < 1:
            raise ValueError("version must be a positive integer")
        object.__setattr__(self, "target", _text(self.target, "target"))
        object.__setattr__(self, "operation", _text(self.operation, "operation"))
        object.__setattr__(self, "scope", _text(self.scope, "scope"))
        if self.expected_state_version is None or self.expected_state_version == "":
            raise ValueError("expected_state_version must not be empty")
        object.__setattr__(self, "risk", RiskLevel.parse(self.risk))
        object.__setattr__(self, "expires_at", as_utc(self.expires_at, field_name="expires_at"))
        object.__setattr__(self, "requester", _text(self.requester, "requester"))
        if isinstance(self.required_approvals, bool) or not isinstance(self.required_approvals, int):
            raise ValueError("required_approvals must be an integer")
        if self.required_approvals < 1:
            raise ValueError("required_approvals must be at least one")
        if not isinstance(self.production, bool):
            raise ValueError("production must be a boolean")
        object.__setattr__(self, "created_at", as_utc(self.created_at, field_name="created_at"))
        object.__setattr__(self, "status", WorkOrderStatus(self.status))

    @property
    def id(self) -> str:
        return self.work_order_id

    @property
    def requested_by(self) -> str:
        return self.requester

    @property
    def valid_until(self) -> datetime:
        return self.expires_at

    def expired(self, at: datetime | str | int | float | None = None) -> bool:
        return self.expires_at <= as_utc(at if at is not None else utc_now(), field_name="at")


@dataclass(frozen=True)
class Approval:
    approval_ref: str
    work_order_id: str
    work_order_version: int
    principal: str
    evidence_ref: str
    approved_at: datetime

    def __post_init__(self) -> None:
        object.__setattr__(self, "approval_ref", _text(self.approval_ref, "approval_ref"))
        object.__setattr__(self, "work_order_id", _text(self.work_order_id, "work_order_id"))
        object.__setattr__(self, "principal", _text(self.principal, "principal"))
        object.__setattr__(self, "evidence_ref", _text(self.evidence_ref, "evidence_ref"))
        object.__setattr__(self, "approved_at", as_utc(self.approved_at, field_name="approved_at"))

    @property
    def ref(self) -> str:
        return self.approval_ref

    @property
    def approver(self) -> str:
        return self.principal


@dataclass(frozen=True)
class ConsumeResult:
    consumed: bool
    grant_ref: str
    work_order_id: str
    operation_id: str
    attempt: int
    status: ConsumeStatus
    reason: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "status", ConsumeStatus(self.status))

    @property
    def ok(self) -> bool:
        return self.consumed


@dataclass(frozen=True)
class Grant:
    """An authorization reference that can be consumed at most once.

    ``_consume`` and ``_rollback`` are private integration callbacks used by the
    manual provider.  They are not serialized and carry no cryptographic
    material.
    """

    grant_ref: str
    work_order_id: str
    version: int
    target: str
    operation: str
    scope: str
    expected_state_version: int | str
    risk: RiskLevel
    requester: str
    expires_at: datetime
    provider_id: str
    provider_version: str
    approved_by: tuple[str, ...] = ()
    evidence_ref: str | None = None
    issued_at: datetime = field(default_factory=utc_now)
    consumed: bool = False
    operation_id: str | None = None
    attempt: int = 0
    _consume: Callable[[str], ConsumeResult] | None = field(default=None, repr=False, compare=False)
    _rollback: Callable[[str], None] | None = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "grant_ref", _text(self.grant_ref, "grant_ref"))
        object.__setattr__(self, "work_order_id", _text(self.work_order_id, "work_order_id"))
        object.__setattr__(self, "target", _text(self.target, "target"))
        object.__setattr__(self, "operation", _text(self.operation, "operation"))
        object.__setattr__(self, "scope", _text(self.scope, "scope"))
        object.__setattr__(self, "risk", RiskLevel.parse(self.risk))
        object.__setattr__(self, "requester", _text(self.requester, "requester"))
        object.__setattr__(self, "expires_at", as_utc(self.expires_at, field_name="expires_at"))
        object.__setattr__(self, "provider_id", _text(self.provider_id, "provider_id"))
        object.__setattr__(self, "provider_version", _text(self.provider_version, "provider_version"))
        object.__setattr__(self, "issued_at", as_utc(self.issued_at, field_name="issued_at"))
        object.__setattr__(self, "approved_by", tuple(str(x) for x in self.approved_by))

    @property
    def ref(self) -> str:
        return self.grant_ref

    @property
    def authorization_ref(self) -> str:
        return self.grant_ref

    def expired(self, at: datetime | str | int | float | None = None) -> bool:
        return self.expires_at <= as_utc(at if at is not None else utc_now(), field_name="at")

    def consume(self, operation_id: str) -> ConsumeResult:
        operation_id = _text(operation_id, "operation_id")
        if self._consume is None:
            raise AuthorizationError("grant has no consumer; integration must provide one")
        return self._consume(operation_id)

    def rollback(self, operation_id: str) -> None:
        if self._rollback is not None:
            self._rollback(operation_id)


@dataclass(frozen=True, init=False)
class AuthorizationRequest:
    """The exact operation presented to an authorization source.

    The constructor accepts either a :class:`WorkOrder` plus ``operation_id`` or
    the individual frozen fields.  This keeps the provider contract explicit
    while making manual call sites concise.
    """

    work_order_id: str
    version: int
    target: str
    operation: str
    scope: str
    expected_state_version: int | str
    risk: RiskLevel
    requester: str
    expires_at: datetime
    operation_id: str
    executor: str | None = None
    context_ref: str | None = None

    def __init__(
        self,
        work_order: WorkOrder | str | None = None,
        operation_id: str | None = None,
        *,
        work_order_id: str | None = None,
        version: int | None = None,
        target: str | None = None,
        operation: str | None = None,
        scope: str | None = None,
        expected_state_version: int | str | None = None,
        risk: RiskLevel | str | None = None,
        requester: str | None = None,
        expires_at: datetime | str | int | float | None = None,
        executor: str | None = None,
        context_ref: str | None = None,
    ) -> None:
        if isinstance(work_order, WorkOrder):
            explicit = {
                "work_order_id": work_order_id,
                "version": version,
                "target": target,
                "operation": operation,
                "scope": scope,
                "expected_state_version": expected_state_version,
                "risk": risk,
                "requester": requester,
                "expires_at": expires_at,
            }
            if any(value is not None for value in explicit.values()):
                raise TypeError("pass either work_order or individual request fields, not both")
            work_order_id = work_order.work_order_id
            version = work_order.version
            target = work_order.target
            operation = work_order.operation
            scope = work_order.scope
            expected_state_version = work_order.expected_state_version
            risk = work_order.risk
            requester = work_order.requester
            expires_at = work_order.expires_at
        elif isinstance(work_order, str):
            if work_order_id is not None:
                raise TypeError("work_order_id was provided twice")
            work_order_id = work_order

        missing = [
            name
            for name, value in (
                ("work_order_id", work_order_id),
                ("version", version),
                ("target", target),
                ("operation", operation),
                ("scope", scope),
                ("expected_state_version", expected_state_version),
                ("risk", risk),
                ("requester", requester),
                ("expires_at", expires_at),
                ("operation_id", operation_id),
            )
            if value is None
        ]
        if missing:
            raise TypeError("missing authorization request fields: " + ", ".join(missing))

        object.__setattr__(self, "work_order_id", _text(work_order_id, "work_order_id"))
        if isinstance(version, bool) or not isinstance(version, int) or version < 1:
            raise ValueError("version must be a positive integer")
        object.__setattr__(self, "version", version)
        object.__setattr__(self, "target", _text(target, "target"))
        object.__setattr__(self, "operation", _text(operation, "operation"))
        object.__setattr__(self, "scope", _text(scope, "scope"))
        if expected_state_version == "":
            raise ValueError("expected_state_version must not be empty")
        object.__setattr__(self, "expected_state_version", expected_state_version)
        object.__setattr__(self, "risk", RiskLevel.parse(risk))
        object.__setattr__(self, "requester", _text(requester, "requester"))
        object.__setattr__(self, "expires_at", as_utc(expires_at, field_name="expires_at"))
        object.__setattr__(self, "operation_id", _text(operation_id, "operation_id"))
        object.__setattr__(
            self,
            "executor",
            _text(executor, "executor") if executor is not None else None,
        )
        object.__setattr__(
            self,
            "context_ref",
            _text(context_ref, "context_ref") if context_ref is not None else None,
        )

    @classmethod
    def from_work_order(cls, work_order: WorkOrder, operation_id: str, **kwargs: Any) -> "AuthorizationRequest":
        return cls(work_order, operation_id, **kwargs)

    @property
    def id(self) -> str:
        return self.work_order_id


@dataclass(frozen=True)
class Decision:
    status: DecisionStatus
    provider_id: str
    provider_version: str
    reason: str = ""
    grant: Grant | None = None
    authorization_ref: str | None = None
    approved_by: tuple[str, ...] = ()
    approved_scope: str | None = None
    issued_at: datetime | None = None
    expires_at: datetime | None = None
    evidence_ref: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "status", DecisionStatus.parse(self.status))
        object.__setattr__(self, "provider_id", _text(self.provider_id, "provider_id"))
        object.__setattr__(self, "provider_version", _text(self.provider_version, "provider_version"))
        object.__setattr__(self, "approved_by", tuple(str(x) for x in self.approved_by))
        if self.issued_at is not None:
            object.__setattr__(self, "issued_at", as_utc(self.issued_at, field_name="issued_at"))
        if self.expires_at is not None:
            object.__setattr__(self, "expires_at", as_utc(self.expires_at, field_name="expires_at"))

    @property
    def allowed(self) -> bool:
        return self.status is DecisionStatus.ALLOW

    @property
    def is_allowed(self) -> bool:
        return self.allowed

    @property
    def grant_ref(self) -> str | None:
        if self.grant is not None:
            return self.grant.grant_ref
        return self.authorization_ref

    @property
    def scope(self) -> str | None:
        if self.grant is not None:
            return self.grant.scope
        return self.approved_scope


@dataclass(frozen=True)
class ProviderDescription:
    provider_id: str
    version: str
    mode: str = "external"
    assurance: str = "opaque-provider-decision"
    available: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(self, "provider_id", _text(self.provider_id, "provider_id"))
        object.__setattr__(self, "version", _text(self.version, "version"))
        object.__setattr__(self, "mode", _text(self.mode, "mode"))
        object.__setattr__(self, "assurance", _text(self.assurance, "assurance"))
        if not isinstance(self.available, bool):
            raise ValueError("available must be a boolean")

    @property
    def provider_version(self) -> str:
        return self.version


@dataclass(frozen=True)
class LightState:
    authorized: bool = False
    executed: bool = False
    accepted: bool = False
    work_order_id: str | None = None
    authorization_ref: str | None = None
    execution_ref: str | None = None
    acceptance_ref: str | None = None
    executor: str | None = None
    acceptor: str | None = None

    @property
    def lights(self) -> dict[str, bool]:
        return {
            "AUTHORIZED": self.authorized,
            "EXECUTED": self.executed,
            "ACCEPTED": self.accepted,
        }

    def as_dict(self) -> dict[str, Any]:
        return {
            "authorized": self.authorized,
            "executed": self.executed,
            "accepted": self.accepted,
            "work_order_id": self.work_order_id,
            "authorization_ref": self.authorization_ref,
            "execution_ref": self.execution_ref,
            "acceptance_ref": self.acceptance_ref,
            "executor": self.executor,
            "acceptor": self.acceptor,
        }


@dataclass(frozen=True)
class AppendResult:
    appended: bool
    event_ref: Any
    grant_ref: str
    operation_id: str
    attempt: int
    work_order_id: str


@runtime_checkable
class EventAppender(Protocol):
    """Minimal append-only event sink supplied by the I1 integration layer."""

    def append(self, event_type: str, payload: Mapping[str, Any]) -> Any:
        """Append one event and return its opaque local reference."""


class ExternalProvider(Protocol):
    """Abstract external authorization source; no SDK or key material."""

    def describe(self) -> ProviderDescription:
        """Return provider identity, version, mode, assurance, and availability."""

    def authorize(self, request: AuthorizationRequest) -> Decision:
        """Return ALLOW, DENY, or UNKNOWN for one exact request."""


def coerce_request(value: AuthorizationRequest | WorkOrder | Mapping[str, Any], *, operation_id: str | None = None) -> AuthorizationRequest:
    """Convert supported request shapes without weakening field checks."""

    if isinstance(value, AuthorizationRequest):
        return value
    if isinstance(value, WorkOrder):
        if not operation_id:
            raise AuthorizationError("operation_id is required when authorizing a work order")
        return AuthorizationRequest.from_work_order(value, operation_id)
    if isinstance(value, Mapping):
        data = dict(value)
        if "work_order" in data and isinstance(data["work_order"], WorkOrder):
            return AuthorizationRequest(data.pop("work_order"), data.pop("operation_id", operation_id), **data)
        data.setdefault("operation_id", operation_id)
        try:
            return AuthorizationRequest(**data)
        except TypeError as exc:
            raise AuthorizationError(f"malformed authorization request: {exc}") from exc
    raise AuthorizationError("request must be AuthorizationRequest, WorkOrder, or a mapping")

"""Contracts for the cryptography-free governance authorization boundary.

The types in this module are deliberately plain data.  They describe who asked
for what, what an authorization source decided, and which references were
recorded.  They do not verify signatures, hold keys, or interpret opaque
provider evidence.
"""
from __future__ import annotations

import base64
import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, is_dataclass
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping, Protocol, runtime_checkable

from governance_ledger import Ledger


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
    required_approvals: int = 1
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


def _json_value(value: Any) -> Any:
    """Return a deterministic JSON-compatible representation."""

    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        return as_utc(value).isoformat()
    if isinstance(value, bytes):
        return {"__bytes__": base64.b64encode(value).decode("ascii")}
    if is_dataclass(value) and not isinstance(value, type):
        data = asdict(value)
        return _json_value(
            {
                key: item
                for key, item in data.items()
                if not key.startswith("_")
                and key not in {"manual_consume", "manual_rollback"}
            }
        )
    if isinstance(value, Mapping):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_json_value(item) for item in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if hasattr(value, "__dict__"):
        return _json_value(
            {
                key: item
                for key, item in vars(value).items()
                if not key.startswith("_") and not callable(item)
            }
        )
    raise TypeError(f"unsupported persistent grant value: {type(value).__name__}")


def _canonical_bytes(value: Any) -> bytes:
    return json.dumps(
        _json_value(value),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _field_value(value: Any, name: str, default: Any = None) -> Any:
    if isinstance(value, Mapping):
        return value.get(name, default)
    return getattr(value, name, default)


def _record_bytes(value: Any) -> bytes:
    canonical = getattr(value, "canonical_bytes", None)
    if isinstance(canonical, bytes):
        return canonical
    return _canonical_bytes(value)


class PersistentGrantStore:
    """Durable exactly-once grant consumption and Z4 control records.

    When a :class:`governance_ledger.Ledger` is supplied, consumption and all
    intent/result/compensation controls use that ledger's database, writer lock,
    and transaction context.  A path-only store remains available for the
    consumption table, but Z4 control writes fail closed because they require
    the shared I1 ledger transaction.  Replaying the same consumption key
    returns the first persisted result only when both the complete request and
    complete grant bytes match; otherwise it fails closed.
    """

    AUTHORITY = "i1.ledger_control"
    _SCHEMA = """
        CREATE TABLE IF NOT EXISTS grant_consumptions (
            consumption_id INTEGER PRIMARY KEY AUTOINCREMENT,
            grant_ref TEXT NOT NULL CHECK (length(trim(grant_ref)) > 0),
            work_order_id TEXT NOT NULL CHECK (length(trim(work_order_id)) > 0),
            operation_id TEXT NOT NULL CHECK (length(trim(operation_id)) > 0),
            attempt INTEGER NOT NULL CHECK (attempt >= 1),
            request_bytes BLOB NOT NULL CHECK (length(request_bytes) > 0),
            grant_bytes BLOB NOT NULL CHECK (length(grant_bytes) > 0),
            consumed INTEGER NOT NULL CHECK (consumed IN (0, 1)),
            status TEXT NOT NULL CHECK (status IN ('CONSUMED', 'REPLAY', 'REJECTED')),
            reason TEXT NOT NULL,
            rolled_back INTEGER NOT NULL DEFAULT 0 CHECK (rolled_back IN (0, 1)),
            created_at TEXT NOT NULL,
            rolled_back_at TEXT,
            UNIQUE (grant_ref, work_order_id, operation_id, attempt)
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_grant_consumptions_grant_attempt
            ON grant_consumptions(grant_ref, attempt);
        CREATE INDEX IF NOT EXISTS idx_grant_consumptions_grant
            ON grant_consumptions(grant_ref, consumption_id);
    """

    def __init__(
        self,
        path: str | os.PathLike[str] | Ledger | None = None,
        *,
        ledger: Ledger | None = None,
        clock: Callable[[], datetime] = utc_now,
        timeout: float = 5.0,
    ) -> None:
        if isinstance(path, Ledger):
            if ledger is not None:
                raise TypeError("pass a Ledger either positionally or as ledger=, not both")
            ledger = path
            path = None
        if ledger is not None and not isinstance(ledger, Ledger):
            raise TypeError("ledger must be a governance_ledger.Ledger")
        if ledger is not None:
            ledger_path = ledger.path.expanduser().resolve()
            if path is None:
                path = ledger_path
            elif Path(path).expanduser().resolve() != ledger_path:
                raise AuthorizationError("grant store path does not match the shared Ledger")
        if path is None:
            configured = os.environ.get("SIH_LEDGER_DB", "").strip()
            if configured:
                path = configured
            else:
                home = os.environ.get("SIH_LEDGER_HOME", "").strip()
                if not home:
                    raise AuthorizationError(
                        "persistent grant store requires an explicit path or SIH_LEDGER_DB/SIH_LEDGER_HOME"
                    )
                path = Path(home) / "grant-consumer.sqlite"
        raw_path = str(path)
        if raw_path == ":memory:":
            raise AuthorizationError("persistent grant store cannot use :memory:")
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0:
            raise ValueError("timeout must be a positive number")
        self.path = Path(raw_path).expanduser().resolve()
        self._clock = clock
        self._timeout = float(timeout)
        self._mutex = threading.RLock()
        self._closed = False
        self._transaction_conn: sqlite3.Connection | None = None
        self._ledger = ledger
        self._control_ledger: Any | None = None
        if self._ledger is not None:
            from governance_replica.freeze import LedgerControlLedger

            self._control_ledger = LedgerControlLedger(self._ledger)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = self._connect()
        conn.close()

    @property
    def connection(self) -> sqlite3.Connection:
        if self._closed:
            raise AuthorizationError("persistent grant store is closed")
        if self._transaction_conn is not None:
            return self._transaction_conn
        if self._ledger is not None:
            active = getattr(self._ledger, "_transaction_conn", None)
            if active is not None:
                return active
        return self._connect()

    @property
    def closed(self) -> bool:
        return self._closed

    @property
    def authority(self) -> str:
        return self.AUTHORITY

    @property
    def control_count(self) -> int:
        if self._ledger is None:
            raise AuthorizationError("Z4 control records require a shared Ledger")
        conn = self.connect_readonly()
        try:
            return int(
                conn.execute(
                    "SELECT COUNT(*) FROM ledger_control WHERE action IN ("
                    "'authorization.consume.intent', "
                    "'authorization.consume.result', "
                    "'authorization.consume.compensation')"
                ).fetchone()[0]
            )
        finally:
            conn.close()

    def close(self) -> None:
        with self._mutex:
            self._closed = True

    def __enter__(self) -> "PersistentGrantStore":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def _connect(self) -> sqlite3.Connection:
        if self._closed:
            raise AuthorizationError("persistent grant store is closed")
        if self._ledger is not None:
            conn = self._ledger.connect()
        else:
            conn = sqlite3.connect(
                self.path,
                timeout=self._timeout,
                isolation_level=None,
            )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA synchronous = FULL")
        conn.execute("PRAGMA busy_timeout = %d" % int(self._timeout * 1000))
        if self._ledger is not None:
            for statement in self._SCHEMA.split(";"):
                if statement.strip():
                    conn.execute(statement)
        else:
            conn.executescript(self._SCHEMA)
        return conn

    def connect_readonly(self) -> sqlite3.Connection:
        if self._closed:
            raise AuthorizationError("persistent grant store is closed")
        if self._ledger is not None:
            conn = self._ledger.connect_readonly()
        else:
            conn = sqlite3.connect(
                self.path.as_uri() + "?mode=ro",
                uri=True,
                timeout=self._timeout,
                isolation_level=None,
            )
        conn.row_factory = sqlite3.Row
        return conn

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Yield the shared connection for one atomic local transaction."""

        if self._closed:
            raise AuthorizationError("persistent grant store is closed")
        if self._ledger is not None:
            with self._ledger.transaction() as conn:
                yield conn
            return
        with self._mutex:
            active = self._transaction_conn
            if active is not None:
                active.execute("SAVEPOINT persistent_grant_store_transaction")
                try:
                    yield active
                except BaseException:
                    active.execute("ROLLBACK TO SAVEPOINT persistent_grant_store_transaction")
                    active.execute("RELEASE SAVEPOINT persistent_grant_store_transaction")
                    raise
                else:
                    active.execute("RELEASE SAVEPOINT persistent_grant_store_transaction")
                return

            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
            except BaseException:
                conn.close()
                raise
            self._transaction_conn = conn
            try:
                yield conn
                conn.commit()
            except BaseException:
                conn.rollback()
                raise
            finally:
                self._transaction_conn = None
                conn.close()

    @contextmanager
    def _write_transaction(self) -> Iterator[sqlite3.Connection]:
        if self._closed:
            raise AuthorizationError("persistent grant store is closed")
        if self._ledger is not None:
            with self._ledger.transaction() as conn:
                yield conn
            return
        with self._mutex:
            if self._transaction_conn is not None:
                yield self._transaction_conn
                return
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                yield conn
                conn.commit()
            except BaseException:
                conn.rollback()
                raise
            finally:
                conn.close()

    def _binding(self, grant: Grant, request: AuthorizationRequest) -> dict[str, Any]:
        if grant is None or request is None:
            raise AuthorizationError("grant and request are required")
        checks = (
            ("work_order_id", "work_order_id"),
            ("version", "version"),
            ("target", "target"),
            ("operation", "operation"),
            ("scope", "scope"),
            ("expected_state_version", "expected_state_version"),
            ("requester", "requester"),
        )
        normalized: dict[str, Any] = {}
        for grant_name, request_name in checks:
            grant_value = _field_value(grant, grant_name)
            request_value = _field_value(request, request_name)
            if grant_name == "requester":
                grant_value = _text(grant_value, grant_name)
                request_value = _text(request_value, request_name)
            if grant_value != request_value:
                raise AuthorizationError(f"grant/request {grant_name} mismatch")
            normalized[grant_name] = grant_value

        grant_risk = _field_value(grant, "risk")
        request_risk = _field_value(request, "risk")
        if isinstance(grant_risk, Enum):
            grant_risk = grant_risk.value
        if isinstance(request_risk, Enum):
            request_risk = request_risk.value
        if str(grant_risk).strip().lower() != str(request_risk).strip().lower():
            raise AuthorizationError("grant/request risk mismatch")
        normalized["risk"] = str(grant_risk).strip().lower()

        grant_expires = as_utc(_field_value(grant, "expires_at"), field_name="grant.expires_at")
        request_expires = as_utc(_field_value(request, "expires_at"), field_name="request.expires_at")
        if grant_expires > request_expires:
            raise AuthorizationError("grant outlives the request")
        normalized["grant_expires_at"] = grant_expires
        normalized["request_expires_at"] = request_expires

        grant_ref = _text(_field_value(grant, "grant_ref"), "grant_ref")
        operation_id = _text(_field_value(request, "operation_id"), "operation_id")
        attempt = _field_value(grant, "attempt")
        if isinstance(attempt, bool) or not isinstance(attempt, int) or attempt < 1:
            raise AuthorizationError("grant.attempt must be a positive integer")
        if _field_value(grant, "consumed", False) is not False:
            raise AuthorizationError("grant is already consumed")
        bound_operation = _field_value(grant, "operation_id")
        if bound_operation is not None and bound_operation != operation_id:
            raise AuthorizationError("grant/request operation_id mismatch")
        normalized.update(
            grant_ref=grant_ref,
            work_order_id=_text(_field_value(grant, "work_order_id"), "work_order_id"),
            operation_id=operation_id,
            attempt=attempt,
        )
        return normalized

    @staticmethod
    def _result_from_row(row: sqlite3.Row, *, replay: bool = False) -> ConsumeResult:
        return ConsumeResult(
            consumed=False if replay else bool(row["consumed"]),
            grant_ref=str(row["grant_ref"]),
            work_order_id=str(row["work_order_id"]),
            operation_id=str(row["operation_id"]),
            attempt=int(row["attempt"]),
            status=ConsumeStatus.REPLAY if replay else ConsumeStatus(row["status"]),
            reason="ROLLED_BACK" if replay else str(row["reason"]),
        )

    def _consume(self, conn: sqlite3.Connection, grant: Grant, request: AuthorizationRequest) -> ConsumeResult:
        binding = self._binding(grant, request)
        request_bytes = _record_bytes(request)
        grant_bytes = _record_bytes(grant)
        key = (
            binding["grant_ref"],
            binding["work_order_id"],
            binding["operation_id"],
            binding["attempt"],
        )
        existing = conn.execute(
            "SELECT * FROM grant_consumptions WHERE grant_ref = ? AND work_order_id = ? "
            "AND operation_id = ? AND attempt = ?",
            key,
        ).fetchone()
        if existing is not None:
            if (
                bytes(existing["request_bytes"]) != request_bytes
                or bytes(existing["grant_bytes"]) != grant_bytes
            ):
                raise AuthorizationError("grant consumption key conflict")
            if existing["rolled_back"]:
                return self._result_from_row(existing, replay=True)
            return self._result_from_row(existing)

        active = conn.execute(
            "SELECT * FROM grant_consumptions WHERE grant_ref = ? AND rolled_back = 0 "
            "ORDER BY consumption_id DESC LIMIT 1",
            (binding["grant_ref"],),
        ).fetchone()
        if active is not None:
            return ConsumeResult(
                False,
                binding["grant_ref"],
                binding["work_order_id"],
                binding["operation_id"],
                binding["attempt"],
                ConsumeStatus.REPLAY,
                "ALREADY_CONSUMED",
            )

        now = as_utc(self._clock(), field_name="clock result")
        expired = binding["grant_expires_at"] <= now or binding["request_expires_at"] <= now
        status = ConsumeStatus.REJECTED if expired else ConsumeStatus.CONSUMED
        reason = "EXPIRED" if expired else ""
        conn.execute(
            "INSERT INTO grant_consumptions "
            "(grant_ref, work_order_id, operation_id, attempt, request_bytes, grant_bytes, "
            " consumed, status, reason, rolled_back, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)",
            (
                binding["grant_ref"],
                binding["work_order_id"],
                binding["operation_id"],
                binding["attempt"],
                request_bytes,
                grant_bytes,
                int(status is ConsumeStatus.CONSUMED),
                status.value,
                reason,
                now.isoformat(),
            ),
        )
        return ConsumeResult(
            status is ConsumeStatus.CONSUMED,
            binding["grant_ref"],
            binding["work_order_id"],
            binding["operation_id"],
            binding["attempt"],
            status,
            reason,
        )

    def consume(self, grant: Grant, request: AuthorizationRequest) -> ConsumeResult:
        """Persist one consumption, or return the first result for an exact replay."""

        with self._write_transaction() as conn:
            return self._consume(conn, grant, request)

    def rollback(self, grant: Grant, request: AuthorizationRequest, *, attempt: int) -> bool:
        """Durably and idempotently compensate one exact persisted consumption."""

        binding = self._binding(grant, request)
        if isinstance(attempt, bool) or not isinstance(attempt, int) or attempt != binding["attempt"]:
            raise AuthorizationError("rollback attempt does not match grant")
        if self._transaction_conn is not None or (
            self._ledger is not None
            and getattr(self._ledger, "_transaction_conn", None) is not None
        ):
            raise AuthorizationError("rollback requires its own durable transaction")
        request_bytes = _record_bytes(request)
        grant_bytes = _record_bytes(grant)
        with self._write_transaction() as conn:
            row = conn.execute(
                "SELECT * FROM grant_consumptions WHERE grant_ref = ? AND work_order_id = ? "
                "AND operation_id = ? AND attempt = ?",
                (
                    binding["grant_ref"],
                    binding["work_order_id"],
                    binding["operation_id"],
                    binding["attempt"],
                ),
            ).fetchone()
            if row is None:
                return False
            if (
                bytes(row["request_bytes"]) != request_bytes
                or bytes(row["grant_bytes"]) != grant_bytes
            ):
                raise AuthorizationError("grant consumption key conflict")
            if row["rolled_back"]:
                return True
            if row["status"] != ConsumeStatus.CONSUMED.value or not row["consumed"]:
                return False
            conn.execute(
                "UPDATE grant_consumptions SET rolled_back = 1, rolled_back_at = ? "
                "WHERE consumption_id = ? AND rolled_back = 0",
                (as_utc(self._clock(), field_name="clock result").isoformat(), row["consumption_id"]),
            )
            return True

    def _append_control(self, action: str, record: Any) -> dict[str, Any]:
        if action not in {
            "authorization.consume.intent",
            "authorization.consume.result",
            "authorization.consume.compensation",
        }:
            raise AuthorizationError("unsupported Z4 control action")
        control_ref = _field_value(record, "control_ref")
        control_id = _text(
            _field_value(control_ref, "local_id"), "control_ref.local_id"
        )
        _text(_field_value(record, "device_id"), "device_id")
        _text(_field_value(record, "operation_id"), "operation_id")
        attempt = _field_value(record, "attempt")
        if isinstance(attempt, bool) or not isinstance(attempt, int) or attempt < 1:
            raise AuthorizationError("control attempt must be a positive integer")
        if self._control_ledger is None:
            raise AuthorizationError("Z4 control records require a shared Ledger")
        record_bytes = _record_bytes(record)
        created_at = as_utc(self._clock(), field_name="clock result").isoformat()
        from governance_replica.freeze import ControlLedgerError

        try:
            return self._control_ledger.append_authorization_control(
                action,
                record,
                request_bytes=record_bytes,
                created_at=created_at,
            )
        except ControlLedgerError as exc:
            raise AuthorizationError(str(exc)) from exc

    def append_intent(self, intent: Any) -> dict[str, Any]:
        return self._append_control("authorization.consume.intent", intent)

    def append_result(self, result: Any) -> dict[str, Any]:
        return self._append_control("authorization.consume.result", result)

    def append_compensation(self, compensation: Any) -> dict[str, Any]:
        return self._append_control("authorization.consume.compensation", compensation)


# The shorter name is kept as a convenience for core callers; the B33 protocol
# name remains ``PersistentGrantStore``.
GrantStore = PersistentGrantStore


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

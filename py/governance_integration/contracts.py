"""Team B contracts for the future Team A v0.4 public surface.

Nothing in this module imports a Team A package.  The protocols below are the
seam that a signed v0.4 implementation must satisfy; the fake adapters in this
package exist only to test the seam.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Callable, Protocol, runtime_checkable

from .canonical import (
    canonical_base64,
    canonical_json_bytes,
    decode_canonical_base64,
    strict_json_object,
)

V04_SCOPE = "effective_committed_projection_v1"
FINAL_WIRING_STATUS = "BLOCKED_PENDING_V04_SIGNOFF"
APPEND_ENVELOPE_SCHEMA = "append-envelope/v1"
DECISION_CLAIM_SCHEMA = "sihankor.decision-claim/v2"
NATIVE_PAGE_SCHEMA = "i2-event-page/v2"
PROJECTED_PAGE_SCHEMA = "i2-projected-event-page/v2"
PACKAGE_SCHEMA = "i2-event-package/v2"
CHECKPOINT_SCHEMA = "i1-checkpoint-control/v1"
FREEZE_RECEIPT_SCHEMA = "freeze-receipt/v1"
CHECKPOINT_RECEIPT_SCHEMA = "checkpoint-receipt/v1"
CONTROL_REJECTION_RECEIPT_SCHEMA = "control-rejection-receipt/v1"
CHECKPOINT_REF_SCOPE = "single_i1_device_database"
PACKAGE_REF_SCOPE = "single_reconcile_request"
PRODUCTION_UNFREEZE_ENABLED = False
LEDGER_CONTROL_AUTHORITY = "i1.ledger_control"


class IntegrationError(RuntimeError):
    """Base error for integration contract failures."""


class ContractError(ValueError):
    """A value does not satisfy a frozen data contract."""


class ProjectionError(IntegrationError):
    """An effective COMMITTED projection cannot be produced safely."""

    def __init__(self, reason_code: str, detail: str = "") -> None:
        self.reason_code = reason_code
        super().__init__(f"{reason_code}: {detail}" if detail else reason_code)


class FreezeError(IntegrationError):
    """A device freeze operation failed or its state is unavailable."""


class FreezeStateUnavailable(FreezeError):
    """The authoritative freeze state cannot be read."""


class CheckpointError(IntegrationError):
    """A Checkpoint operation violated the I1 single-authority rule."""


class AppendError(IntegrationError):
    """An AppendEnvelope could not be accepted."""


class CommitUncertain(AppendError):
    """A local transaction committed, but the outcome cannot be proven."""


class ConsumptionError(IntegrationError):
    """A GrantConsumer flow failed closed."""


class DecisionClaimError(IntegrationError):
    """A DecisionClaim v2 value or transport failed closed."""


class DecisionClaimUnavailable(DecisionClaimError):
    """The Team B DecisionClaim schema/golden are not both available."""


class EventClass(str, Enum):
    PRODUCTION = "production"
    SYNTHETIC = "synthetic"
    QUARANTINE = "quarantine"


class EventState(str, Enum):
    COMMITTED = "COMMITTED"
    APPLYING = "APPLYING"
    ABORTED = "ABORTED"
    UNKNOWN = "UNKNOWN"
    REJECTED = "REJECTED"


class ContentType(str, Enum):
    BYTES = "bytes"
    TEXT = "text"
    JSON = "json"


class ConsumeStatus(str, Enum):
    CONSUMED = "CONSUMED"
    REPLAY = "REPLAY"
    REJECTED = "REJECTED"


class ConsumptionFlow(str, Enum):
    LEDGER_WRITE = "ledger_write"
    RECOVERY_SWITCH = "recovery_switch"


class ConsumerMode(str, Enum):
    EXTERNAL = "external"
    MANUAL = "manual"


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ContractError(f"{name} must be a non-empty string")
    return value


def _optional_text(value: object, name: str) -> str | None:
    if value is None:
        return None
    return _text(value, name)


def _integer(value: object, name: str, *, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ContractError(f"{name} must be an integer >= {minimum}")
    return value


def _boolean(value: object, name: str) -> bool:
    if not isinstance(value, bool):
        raise ContractError(f"{name} must be a bool")
    return value


def _byte_string(value: object, name: str) -> bytes:
    if not isinstance(value, bytes):
        raise ContractError(f"{name} must be bytes")
    return value


def _rfc3339(value: object, name: str) -> str:
    text = _text(value, name)
    candidate = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError as exc:
        raise ContractError(f"{name} must be RFC 3339") from exc
    if parsed.tzinfo is None:
        raise ContractError(f"{name} must include a timezone")
    return text


def _tuple(value: object, name: str) -> tuple:
    if not isinstance(value, (tuple, list)):
        raise ContractError(f"{name} must be a tuple or list")
    return tuple(value)


@dataclass(frozen=True)
class OpaqueRef:
    copy_id: str
    source_id: str
    local_id: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "copy_id", _text(self.copy_id, "copy_id"))
        object.__setattr__(self, "source_id", _text(self.source_id, "source_id"))
        object.__setattr__(self, "local_id", _text(self.local_id, "local_id"))

    def to_dict(self) -> dict[str, object]:
        return {
            "copy_id": self.copy_id,
            "source_id": self.source_id,
            "local_id": self.local_id,
        }


@dataclass(frozen=True)
class DeviceEventRef:
    device_id: str
    local_seq: int

    def __post_init__(self) -> None:
        object.__setattr__(self, "device_id", _text(self.device_id, "device_id"))
        object.__setattr__(self, "local_seq", _integer(self.local_seq, "local_seq", minimum=1))

    def to_dict(self) -> dict[str, object]:
        return {"device_id": self.device_id, "local_seq": self.local_seq}


@dataclass(frozen=True)
class ParentRef:
    device_id: str
    local_seq: int
    stream: str
    seq: int

    def __post_init__(self) -> None:
        object.__setattr__(self, "device_id", _text(self.device_id, "device_id"))
        object.__setattr__(self, "local_seq", _integer(self.local_seq, "local_seq", minimum=1))
        object.__setattr__(self, "stream", _text(self.stream, "stream"))
        object.__setattr__(self, "seq", _integer(self.seq, "seq", minimum=1))

    def to_dict(self) -> dict[str, object]:
        return {
            "device_id": self.device_id,
            "local_seq": self.local_seq,
            "stream": self.stream,
            "seq": self.seq,
        }


@dataclass(frozen=True, kw_only=True)
class AppendEnvelope:
    schema_version: str = APPEND_ENVELOPE_SCHEMA
    op_id: str
    actor: str
    event_type: str
    event_class: str = EventClass.SYNTHETIC.value
    device: str
    stream: str
    object_key: str | None = None
    expected_version: int | None = None
    parents: tuple[ParentRef, ...] = ()
    external: bool = False
    state: str = EventState.COMMITTED.value
    auth_ref: str | None = None
    time: str
    content_type: str = ContentType.BYTES.value
    content: bytes = b""

    def __post_init__(self) -> None:
        if self.schema_version != APPEND_ENVELOPE_SCHEMA:
            raise ContractError("unsupported AppendEnvelope schema_version")
        object.__setattr__(self, "op_id", _text(self.op_id, "op_id"))
        object.__setattr__(self, "actor", _text(self.actor, "actor"))
        object.__setattr__(self, "event_type", _text(self.event_type, "event_type"))
        object.__setattr__(self, "device", _text(self.device, "device"))
        object.__setattr__(self, "stream", _text(self.stream, "stream"))
        object.__setattr__(self, "object_key", _optional_text(self.object_key, "object_key"))
        if self.expected_version is not None:
            object.__setattr__(
                self,
                "expected_version",
                _integer(self.expected_version, "expected_version", minimum=0),
            )
        if self.object_key is None and self.expected_version is not None:
            raise ContractError("expected_version requires object_key")
        if self.object_key is not None and self.expected_version is None:
            raise ContractError("object_key requires expected_version")
        parents = _tuple(self.parents, "parents")
        if any(type(parent) is not ParentRef for parent in parents):
            raise ContractError("parents must contain ParentRef values")
        if len(set(parents)) != len(parents):
            raise ContractError("parents must be unique")
        object.__setattr__(self, "parents", parents)
        object.__setattr__(self, "external", _boolean(self.external, "external"))
        try:
            event_class = EventClass(self.event_class)
            state = EventState(self.state)
            content_type = ContentType(self.content_type)
        except ValueError as exc:
            raise ContractError(f"invalid AppendEnvelope enum: {exc}") from exc
        object.__setattr__(self, "event_class", event_class.value)
        object.__setattr__(self, "state", state.value)
        object.__setattr__(self, "content_type", content_type.value)
        if not self.external and self.state != EventState.COMMITTED.value:
            raise ContractError("non-external AppendEnvelope state must be COMMITTED")
        object.__setattr__(self, "auth_ref", _optional_text(self.auth_ref, "auth_ref"))
        if self.event_class == EventClass.PRODUCTION.value and self.auth_ref is None:
            raise ContractError("production AppendEnvelope requires auth_ref")
        if self.event_class != EventClass.PRODUCTION.value and self.auth_ref is not None:
            raise ContractError("non-production AppendEnvelope must have auth_ref=null")
        object.__setattr__(self, "time", _rfc3339(self.time, "time"))
        object.__setattr__(self, "content", _byte_string(self.content, "content"))

    @property
    def content_base64(self) -> str:
        return canonical_base64(self.content)

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "op_id": self.op_id,
            "actor": self.actor,
            "event_type": self.event_type,
            "event_class": self.event_class,
            "device": self.device,
            "stream": self.stream,
            "object_key": self.object_key,
            "expected_version": self.expected_version,
            "parents": [parent.to_dict() for parent in self.parents],
            "external": self.external,
            "state": self.state,
            "auth_ref": self.auth_ref,
            "time": self.time,
            "content_type": self.content_type,
            "content_base64": self.content_base64,
        }

    @property
    def canonical_bytes(self) -> bytes:
        return canonical_json_bytes(self.to_dict())


@dataclass(frozen=True)
class AppendReceipt:
    schema_version: str
    op_id: str
    device_id: str
    accepted: bool
    state: str
    reason_code: str
    created: bool
    event_ref: DeviceEventRef | None
    stream: str | None
    seq: int | None
    first_receipt_bytes: bytes

    def __post_init__(self) -> None:
        object.__setattr__(self, "schema_version", _text(self.schema_version, "schema_version"))
        object.__setattr__(self, "op_id", _text(self.op_id, "op_id"))
        object.__setattr__(self, "device_id", _text(self.device_id, "device_id"))
        object.__setattr__(self, "accepted", _boolean(self.accepted, "accepted"))
        object.__setattr__(self, "state", _text(self.state, "state"))
        object.__setattr__(self, "reason_code", _text(self.reason_code, "reason_code"))
        object.__setattr__(self, "created", _boolean(self.created, "created"))
        object.__setattr__(self, "stream", _optional_text(self.stream, "stream"))
        if self.seq is not None:
            object.__setattr__(self, "seq", _integer(self.seq, "seq", minimum=1))
        object.__setattr__(self, "first_receipt_bytes", _byte_string(self.first_receipt_bytes, "first_receipt_bytes"))
        if self.accepted:
            if type(self.event_ref) is not DeviceEventRef or self.stream is None or self.seq is None:
                raise ContractError("accepted AppendReceipt requires event_ref/stream/seq")
        elif self.event_ref is not None or self.stream is not None or self.seq is not None:
            raise ContractError("rejected AppendReceipt cannot carry an event location")


@dataclass(frozen=True, kw_only=True)
class ProjectionExportRequest:
    device_id: str
    package_ref: OpaqueRef
    inventory_ref: OpaqueRef
    through_local_seq: int | None = None
    control_refs: tuple["CheckpointControlRef", ...] = ()


@dataclass(frozen=True, kw_only=True)
class FreezeRequest:
    schema_version: str = "ledger-control-request/v1"
    control_id: str
    device_id: str
    action: str
    actor: str
    reason: str = ""
    authorization_ref: str | None = None
    event_refs: tuple[DeviceEventRef, ...] = ()
    decision_slots: tuple[bytes, ...] = ()
    scope: str | None = None
    through_local_seq: int | None = None
    inventory_ref: OpaqueRef | None = None
    checkpoint_ref: OpaqueRef | None = None

    def __post_init__(self) -> None:
        if self.schema_version != "ledger-control-request/v1":
            raise ContractError("unsupported control-request schema_version")
        object.__setattr__(self, "control_id", _text(self.control_id, "control_id"))
        object.__setattr__(self, "device_id", _text(self.device_id, "device_id"))
        if self.action not in {
            "device_bind",
            "freeze",
            "unfreeze",
            "checkpoint",
            "authorization.consume.intent",
            "authorization.consume.result",
            "authorization.consume.compensation",
        }:
            raise ContractError("invalid control action")
        object.__setattr__(self, "actor", _text(self.actor, "actor"))
        if not isinstance(self.reason, str):
            raise ContractError("reason must be a string")
        object.__setattr__(self, "authorization_ref", _optional_text(self.authorization_ref, "authorization_ref"))
        refs = _tuple(self.event_refs, "event_refs")
        if any(type(ref) is not DeviceEventRef for ref in refs):
            raise ContractError("event_refs must contain DeviceEventRef values")
        object.__setattr__(self, "event_refs", refs)
        slots = _tuple(self.decision_slots, "decision_slots")
        object.__setattr__(self, "decision_slots", tuple(_byte_string(slot, "decision slot") for slot in slots))
        object.__setattr__(self, "scope", _optional_text(self.scope, "scope"))
        if self.through_local_seq is not None:
            object.__setattr__(
                self,
                "through_local_seq",
                _integer(self.through_local_seq, "through_local_seq", minimum=0),
            )
        for name in ("inventory_ref", "checkpoint_ref"):
            value = getattr(self, name)
            if value is not None and type(value) is not OpaqueRef:
                raise ContractError(f"{name} must be OpaqueRef")
        if self.action == "unfreeze":
            if self.authorization_ref is None:
                raise ContractError("unfreeze requires authorization_ref")
        elif self.authorization_ref is not None:
            raise ContractError("only unfreeze may carry authorization_ref")
        if self.action == "checkpoint":
            if (
                self.scope != V04_SCOPE
                or self.through_local_seq is None
                or self.inventory_ref is None
                or self.checkpoint_ref is None
            ):
                raise ContractError("checkpoint requires scope/through/inventory/checkpoint bindings")
        elif any(
            value is not None
            for value in (self.scope, self.through_local_seq, self.inventory_ref, self.checkpoint_ref)
        ):
            raise ContractError("only checkpoint may carry checkpoint bindings")

    @property
    def canonical_bytes(self) -> bytes:
        return canonical_json_bytes(
            {
                "schema_version": self.schema_version,
                "control_id": self.control_id,
                "device_id": self.device_id,
                "action": self.action,
                "actor": self.actor,
                "reason": self.reason,
                "authorization_ref": self.authorization_ref,
                "event_refs": [ref.to_dict() for ref in self.event_refs],
                "decision_slots": [canonical_base64(slot) for slot in self.decision_slots],
                "scope": self.scope,
                "through_local_seq": self.through_local_seq,
                "inventory_ref": self.inventory_ref.to_dict() if self.inventory_ref else None,
                "checkpoint_ref": self.checkpoint_ref.to_dict() if self.checkpoint_ref else None,
            }
        )


@dataclass(frozen=True)
class ControlRejectionReceipt:
    schema_version: str
    control_id: str
    action: str
    device_id: str
    reason_code: str
    created_at: str

    def __post_init__(self) -> None:
        if self.schema_version != CONTROL_REJECTION_RECEIPT_SCHEMA:
            raise ContractError("unsupported control rejection receipt schema_version")
        object.__setattr__(self, "control_id", _text(self.control_id, "control_id"))
        if self.action not in {
            "device_bind",
            "freeze",
            "unfreeze",
            "checkpoint",
            "authorization.consume.intent",
            "authorization.consume.result",
            "authorization.consume.compensation",
        }:
            raise ContractError("invalid control rejection action")
        object.__setattr__(self, "device_id", _text(self.device_id, "device_id"))
        if self.reason_code not in {
            "ledger_frozen",
            "authorization_required",
            "invalid_request",
            "freeze_unconfirmed",
            "checkpoint_ref_conflict",
            "checkpoint_unconfirmed",
            "control_unconfirmed",
            "timeout",
        }:
            raise ContractError("invalid control rejection reason_code")
        object.__setattr__(self, "created_at", _rfc3339(self.created_at, "created_at"))


@dataclass(frozen=True)
class FreezeReceipt:
    schema_version: str
    freeze_id: str
    device_id: str
    action: str
    authorization_ref: str | None
    reason: str
    accepted: bool
    state: str | None
    reason_code: str
    control_seq: int | None
    created_at: str | None

    def __post_init__(self) -> None:
        if self.schema_version != FREEZE_RECEIPT_SCHEMA:
            raise ContractError("unsupported FreezeReceipt schema_version")
        object.__setattr__(self, "freeze_id", _text(self.freeze_id, "freeze_id"))
        object.__setattr__(self, "device_id", _text(self.device_id, "device_id"))
        if self.action not in {"freeze", "unfreeze"}:
            raise ContractError("invalid freeze action")
        object.__setattr__(self, "authorization_ref", _optional_text(self.authorization_ref, "authorization_ref"))
        if not isinstance(self.reason, str):
            raise ContractError("reason must be a string")
        object.__setattr__(self, "accepted", _boolean(self.accepted, "accepted"))
        object.__setattr__(self, "state", _optional_text(self.state, "state"))
        object.__setattr__(self, "reason_code", _text(self.reason_code, "reason_code"))
        if self.control_seq is not None:
            object.__setattr__(self, "control_seq", _integer(self.control_seq, "control_seq", minimum=1))
        object.__setattr__(self, "created_at", _optional_text(self.created_at, "created_at"))
        if self.created_at is not None:
            object.__setattr__(self, "created_at", _rfc3339(self.created_at, "created_at"))
        if self.accepted:
            if self.control_seq is None or self.created_at is None or self.state is None:
                raise ContractError("accepted FreezeReceipt requires state/control_seq/created_at")
            if self.reason_code not in {"ok", "idempotent_replay"}:
                raise ContractError("accepted FreezeReceipt has invalid reason_code")
            expected_state = "frozen" if self.action == "freeze" else "active"
            if self.state != expected_state:
                raise ContractError("accepted FreezeReceipt state does not match action")
            if self.action == "unfreeze" and self.authorization_ref is None:
                raise ContractError("accepted unfreeze requires authorization_ref")
        else:
            raise ContractError("FreezeReceipt is accepted-only; use ControlRejectionReceipt")


@dataclass(frozen=True, kw_only=True)
class CheckpointRequest:
    checkpoint_ref: OpaqueRef
    device_id: str
    scope: str = V04_SCOPE
    through_local_seq: int
    inventory_ref: OpaqueRef


@dataclass(frozen=True)
class Checkpoint:
    schema_version: str
    checkpoint_ref: OpaqueRef
    device_id: str
    scope: str
    through_local_seq: int
    inventory_ref: OpaqueRef
    control_seq: int
    created_at: str

    def __post_init__(self) -> None:
        if self.schema_version != CHECKPOINT_SCHEMA:
            raise ContractError("unsupported Checkpoint schema_version")
        if type(self.checkpoint_ref) is not OpaqueRef or type(self.inventory_ref) is not OpaqueRef:
            raise ContractError("Checkpoint refs must be OpaqueRef values")
        object.__setattr__(self, "device_id", _text(self.device_id, "device_id"))
        if self.scope != V04_SCOPE:
            raise ContractError("Checkpoint scope must be effective_committed_projection_v1")
        object.__setattr__(
            self,
            "through_local_seq",
            _integer(self.through_local_seq, "through_local_seq", minimum=0),
        )
        object.__setattr__(self, "control_seq", _integer(self.control_seq, "control_seq", minimum=1))
        object.__setattr__(self, "created_at", _rfc3339(self.created_at, "created_at"))
        if (
            self.checkpoint_ref.copy_id,
            self.checkpoint_ref.source_id,
        ) != (
            self.inventory_ref.copy_id,
            self.inventory_ref.source_id,
        ):
            raise ContractError("Checkpoint and Inventory copy/source identity must match")

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "checkpoint_ref": self.checkpoint_ref.to_dict(),
            "device_id": self.device_id,
            "scope": self.scope,
            "through_local_seq": self.through_local_seq,
            "inventory_ref": self.inventory_ref.to_dict(),
            "control_seq": self.control_seq,
            "created_at": self.created_at,
        }

    @property
    def canonical_bytes(self) -> bytes:
        return canonical_json_bytes(self.to_dict())


@dataclass(frozen=True)
class CheckpointBinding:
    device_id: str
    scope: str
    through_local_seq: int
    inventory_ref: OpaqueRef

    def __post_init__(self) -> None:
        object.__setattr__(self, "device_id", _text(self.device_id, "device_id"))
        if self.scope != V04_SCOPE:
            raise ContractError("CheckpointBinding scope must be effective_committed_projection_v1")
        object.__setattr__(
            self,
            "through_local_seq",
            _integer(self.through_local_seq, "through_local_seq", minimum=0),
        )
        if type(self.inventory_ref) is not OpaqueRef:
            raise ContractError("CheckpointBinding inventory_ref must be OpaqueRef")


@dataclass(frozen=True)
class CheckpointControlRef:
    control_type: str
    control_ref: OpaqueRef
    binding: CheckpointBinding

    def __post_init__(self) -> None:
        if self.control_type != "checkpoint":
            raise ContractError("CheckpointControlRef control_type must be checkpoint")
        if type(self.control_ref) is not OpaqueRef or type(self.binding) is not CheckpointBinding:
            raise ContractError("invalid CheckpointControlRef value")
        if (
            self.control_ref.copy_id,
            self.control_ref.source_id,
        ) != (
            self.binding.inventory_ref.copy_id,
            self.binding.inventory_ref.source_id,
        ):
            raise ContractError("CheckpointControlRef copy/source identity mismatch")


@dataclass(frozen=True)
class CheckpointReceipt:
    schema_version: str
    checkpoint_ref: OpaqueRef
    device_id: str
    scope: str
    through_local_seq: int
    inventory_ref: OpaqueRef
    accepted: bool
    reason_code: str
    control_seq: int | None
    created_at: str | None

    def __post_init__(self) -> None:
        if self.schema_version != CHECKPOINT_RECEIPT_SCHEMA:
            raise ContractError("unsupported CheckpointReceipt schema_version")
        if type(self.checkpoint_ref) is not OpaqueRef or type(self.inventory_ref) is not OpaqueRef:
            raise ContractError("CheckpointReceipt refs must be OpaqueRef values")
        object.__setattr__(self, "device_id", _text(self.device_id, "device_id"))
        if self.scope != V04_SCOPE:
            raise ContractError("CheckpointReceipt scope must be effective_committed_projection_v1")
        object.__setattr__(
            self,
            "through_local_seq",
            _integer(self.through_local_seq, "through_local_seq", minimum=0),
        )
        object.__setattr__(self, "accepted", _boolean(self.accepted, "accepted"))
        object.__setattr__(self, "reason_code", _text(self.reason_code, "reason_code"))
        if self.control_seq is not None:
            object.__setattr__(self, "control_seq", _integer(self.control_seq, "control_seq", minimum=1))
        object.__setattr__(self, "created_at", _optional_text(self.created_at, "created_at"))
        if self.created_at is not None:
            object.__setattr__(self, "created_at", _rfc3339(self.created_at, "created_at"))
        if self.accepted:
            if self.reason_code not in {"ok", "idempotent_replay"}:
                raise ContractError("accepted CheckpointReceipt has invalid reason_code")
            if self.control_seq is None or self.created_at is None:
                raise ContractError("accepted CheckpointReceipt requires control_seq/created_at")
        else:
            raise ContractError("CheckpointReceipt is accepted-only; use ControlRejectionReceipt")


@dataclass(frozen=True)
class RawEventRow:
    events_id: int
    stream: str
    seq: int
    op_id: str
    actor: str
    device: str
    auth_ref: str | None
    expected_version: int | None
    content: bytes
    content_type: str
    parents: tuple[str, ...]
    event_class: str
    time: str
    object_key: str | None
    state: str
    external: bool
    target_op_id: str | None
    event_type: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "events_id", _integer(self.events_id, "events_id", minimum=1))
        object.__setattr__(self, "stream", _text(self.stream, "stream"))
        object.__setattr__(self, "seq", _integer(self.seq, "seq", minimum=1))
        object.__setattr__(self, "op_id", _text(self.op_id, "op_id"))
        object.__setattr__(self, "actor", _text(self.actor, "actor"))
        object.__setattr__(self, "device", _text(self.device, "device"))
        object.__setattr__(self, "auth_ref", _optional_text(self.auth_ref, "auth_ref"))
        if self.expected_version is not None:
            object.__setattr__(
                self,
                "expected_version",
                _integer(self.expected_version, "expected_version", minimum=0),
            )
        object.__setattr__(self, "content", _byte_string(self.content, "content"))
        try:
            content_type = ContentType(self.content_type)
            event_class = EventClass(self.event_class)
            state = EventState(self.state)
        except ValueError as exc:
            raise ContractError(f"invalid RawEventRow enum: {exc}") from exc
        object.__setattr__(self, "content_type", content_type.value)
        object.__setattr__(self, "event_class", event_class.value)
        object.__setattr__(self, "state", state.value)
        parents = _tuple(self.parents, "parents")
        if any(not isinstance(parent, str) or not parent for parent in parents):
            raise ContractError("RawEventRow parents must be non-empty strings")
        object.__setattr__(self, "parents", parents)
        object.__setattr__(self, "time", _rfc3339(self.time, "time"))
        object.__setattr__(self, "object_key", _optional_text(self.object_key, "object_key"))
        object.__setattr__(self, "external", _boolean(self.external, "external"))
        object.__setattr__(self, "target_op_id", _optional_text(self.target_op_id, "target_op_id"))
        object.__setattr__(self, "event_type", _text(self.event_type, "event_type"))
        if self.event_class == EventClass.PRODUCTION.value and self.auth_ref is None:
            raise ContractError("production RawEventRow requires auth_ref")
        if self.event_class != EventClass.PRODUCTION.value and self.auth_ref is not None:
            raise ContractError("non-production RawEventRow must have auth_ref=null")


@dataclass(frozen=True)
class SourceAnchor:
    device_id: str
    events_id: int
    stream: str
    seq: int
    op_id: str
    state: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "device_id", _text(self.device_id, "device_id"))
        object.__setattr__(self, "events_id", _integer(self.events_id, "events_id", minimum=1))
        object.__setattr__(self, "stream", _text(self.stream, "stream"))
        object.__setattr__(self, "seq", _integer(self.seq, "seq", minimum=1))
        object.__setattr__(self, "op_id", _text(self.op_id, "op_id"))
        if self.state != "APPLYING":
            raise ContractError("SourceAnchor state must be APPLYING")

    def to_dict(self) -> dict[str, object]:
        return {
            "device_id": self.device_id,
            "events_id": self.events_id,
            "stream": self.stream,
            "seq": self.seq,
            "op_id": self.op_id,
            "state": self.state,
        }


@dataclass(frozen=True)
class ResolutionEvidence:
    device_id: str
    events_id: int
    stream: str
    seq: int
    op_id: str
    state: str
    actor: str
    auth_ref: str | None
    time: str
    content_type: str
    content_length: int
    content_base64: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "device_id", _text(self.device_id, "device_id"))
        object.__setattr__(self, "events_id", _integer(self.events_id, "events_id", minimum=1))
        object.__setattr__(self, "stream", _text(self.stream, "stream"))
        object.__setattr__(self, "seq", _integer(self.seq, "seq", minimum=1))
        object.__setattr__(self, "op_id", _text(self.op_id, "op_id"))
        if self.state != "COMMITTED":
            raise ContractError("ResolutionEvidence state must be COMMITTED")
        object.__setattr__(self, "actor", _text(self.actor, "actor"))
        object.__setattr__(self, "auth_ref", _optional_text(self.auth_ref, "auth_ref"))
        object.__setattr__(self, "time", _rfc3339(self.time, "time"))
        try:
            content_type = ContentType(self.content_type)
        except ValueError as exc:
            raise ContractError("invalid ResolutionEvidence content_type") from exc
        object.__setattr__(self, "content_type", content_type.value)
        object.__setattr__(
            self,
            "content_length",
            _integer(self.content_length, "content_length", minimum=0),
        )
        decoded = decode_canonical_base64(self.content_base64)
        if len(decoded) != self.content_length:
            raise ContractError("ResolutionEvidence content_length does not match bytes")

    def to_dict(self) -> dict[str, object]:
        return {
            "device_id": self.device_id,
            "events_id": self.events_id,
            "stream": self.stream,
            "seq": self.seq,
            "op_id": self.op_id,
            "state": self.state,
            "actor": self.actor,
            "auth_ref": self.auth_ref,
            "time": self.time,
            "content_type": self.content_type,
            "content_length": self.content_length,
            "content_base64": self.content_base64,
        }


@dataclass(frozen=True)
class CommittedPage:
    schema_version: str
    device_id: str
    local_seq: int
    stream: str
    seq: int
    op_id: str
    event_type: str
    actor: str
    event_class: str
    auth_ref: str | None
    expected_version: int | None
    parents: tuple[ParentRef, ...]
    time: str
    object_key: str | None
    state: str
    external: bool
    target_op_id: str | None
    source_anchor: SourceAnchor | None
    resolution: ResolutionEvidence | None
    content_type: str
    content: bytes

    def __post_init__(self) -> None:
        if self.schema_version not in {NATIVE_PAGE_SCHEMA, PROJECTED_PAGE_SCHEMA}:
            raise ContractError("unsupported CommittedPage schema_version")
        object.__setattr__(self, "device_id", _text(self.device_id, "device_id"))
        object.__setattr__(self, "local_seq", _integer(self.local_seq, "local_seq", minimum=1))
        object.__setattr__(self, "stream", _text(self.stream, "stream"))
        object.__setattr__(self, "seq", _integer(self.seq, "seq", minimum=1))
        object.__setattr__(self, "op_id", _text(self.op_id, "op_id"))
        object.__setattr__(self, "event_type", _text(self.event_type, "event_type"))
        object.__setattr__(self, "actor", _text(self.actor, "actor"))
        try:
            event_class = EventClass(self.event_class)
            content_type = ContentType(self.content_type)
        except ValueError as exc:
            raise ContractError(f"invalid CommittedPage enum: {exc}") from exc
        object.__setattr__(self, "event_class", event_class.value)
        object.__setattr__(self, "content_type", content_type.value)
        object.__setattr__(self, "auth_ref", _optional_text(self.auth_ref, "auth_ref"))
        if self.expected_version is not None:
            object.__setattr__(
                self,
                "expected_version",
                _integer(self.expected_version, "expected_version", minimum=0),
            )
        parents = _tuple(self.parents, "parents")
        if any(type(parent) is not ParentRef for parent in parents):
            raise ContractError("CommittedPage parents must contain ParentRef values")
        object.__setattr__(self, "parents", parents)
        object.__setattr__(self, "time", _rfc3339(self.time, "time"))
        object.__setattr__(self, "object_key", _optional_text(self.object_key, "object_key"))
        if self.state != "COMMITTED" or self.target_op_id is not None:
            raise ContractError("CommittedPage state must be COMMITTED and target_op_id null")
        object.__setattr__(self, "external", _boolean(self.external, "external"))
        object.__setattr__(self, "content", _byte_string(self.content, "content"))
        if self.schema_version == NATIVE_PAGE_SCHEMA:
            if self.external or self.source_anchor is not None or self.resolution is not None:
                raise ContractError("native CommittedPage cannot carry external projection evidence")
        else:
            if not self.external or type(self.source_anchor) is not SourceAnchor:
                raise ContractError("projected CommittedPage requires external=true and source_anchor")
            if type(self.resolution) is not ResolutionEvidence:
                raise ContractError("projected CommittedPage requires resolution evidence")
            if self.source_anchor.device_id != self.device_id or self.resolution.device_id != self.device_id:
                raise ContractError("projected CommittedPage evidence must use the page device")
            if self.resolution.events_id <= self.source_anchor.events_id:
                raise ContractError("resolution must be later than source anchor")

    @property
    def content_length(self) -> int:
        return len(self.content)

    def header_dict(self) -> dict[str, object]:
        common: dict[str, object] = {
            "schema_version": self.schema_version,
            "device_id": self.device_id,
            "local_seq": self.local_seq,
            "stream": self.stream,
            "seq": self.seq,
            "op_id": self.op_id,
            "event_type": self.event_type,
            "actor": self.actor,
            "event_class": self.event_class,
            "auth_ref": self.auth_ref,
            "expected_version": self.expected_version,
            "parents": [parent.to_dict() for parent in self.parents],
            "time": self.time,
            "object_key": self.object_key,
            "state": self.state,
            "external": self.external,
            "target_op_id": self.target_op_id,
        }
        if self.schema_version == PROJECTED_PAGE_SCHEMA:
            common["source_anchor"] = self.source_anchor.to_dict() if self.source_anchor else None
            common["resolution"] = self.resolution.to_dict() if self.resolution else None
        common["content_type"] = self.content_type
        common["content_length"] = self.content_length
        return common

    @property
    def page_bytes(self) -> bytes:
        magic = (
            b"sihankor-event-page/v2\x00"
            if self.schema_version == NATIVE_PAGE_SCHEMA
            else b"sihankor-projected-event-page/v2\x00"
        )
        header = canonical_json_bytes(self.header_dict())
        return magic + struct.pack(">Q", len(header)) + header + self.content


@dataclass(frozen=True)
class EventRecord:
    device_id: str
    local_seq: int
    stream: str
    seq: int
    op_id: str
    event_type: str
    page_schema: str
    event_class: str
    state: str
    external: bool
    target_op_id: str | None
    parent_refs: tuple[ParentRef, ...]
    content_type: str
    content: bytes
    page_bytes: bytes
    page_byte_length: int

    def __post_init__(self) -> None:
        object.__setattr__(self, "device_id", _text(self.device_id, "device_id"))
        object.__setattr__(self, "local_seq", _integer(self.local_seq, "local_seq", minimum=1))
        object.__setattr__(self, "stream", _text(self.stream, "stream"))
        object.__setattr__(self, "seq", _integer(self.seq, "seq", minimum=1))
        object.__setattr__(self, "op_id", _text(self.op_id, "op_id"))
        object.__setattr__(self, "event_type", _text(self.event_type, "event_type"))
        if self.page_schema not in {NATIVE_PAGE_SCHEMA, PROJECTED_PAGE_SCHEMA}:
            raise ContractError("invalid EventRecord page_schema")
        try:
            EventClass(self.event_class)
            ContentType(self.content_type)
        except ValueError as exc:
            raise ContractError(f"invalid EventRecord enum: {exc}") from exc
        if self.state != "COMMITTED" or self.target_op_id is not None:
            raise ContractError("EventRecord must be COMMITTED with null target_op_id")
        object.__setattr__(self, "external", _boolean(self.external, "external"))
        if self.external != (self.page_schema == PROJECTED_PAGE_SCHEMA):
            raise ContractError("EventRecord external flag does not match page_schema")
        parents = _tuple(self.parent_refs, "parent_refs")
        if any(type(parent) is not ParentRef for parent in parents):
            raise ContractError("EventRecord parent_refs must contain ParentRef values")
        object.__setattr__(self, "parent_refs", parents)
        object.__setattr__(self, "content", _byte_string(self.content, "content"))
        object.__setattr__(self, "page_bytes", _byte_string(self.page_bytes, "page_bytes"))
        object.__setattr__(
            self,
            "page_byte_length",
            _integer(self.page_byte_length, "page_byte_length", minimum=1),
        )
        if len(self.page_bytes) != self.page_byte_length:
            raise ContractError("EventRecord page_byte_length does not match page_bytes")

    @property
    def content_base64(self) -> str:
        return canonical_base64(self.content)

    @property
    def page_base64(self) -> str:
        return canonical_base64(self.page_bytes)

    def to_dict(self) -> dict[str, object]:
        return {
            "device_id": self.device_id,
            "local_seq": self.local_seq,
            "stream": self.stream,
            "seq": self.seq,
            "op_id": self.op_id,
            "event_type": self.event_type,
            "page_schema": self.page_schema,
            "event_class": self.event_class,
            "state": self.state,
            "external": self.external,
            "target_op_id": self.target_op_id,
            "parent_refs": [parent.to_dict() for parent in self.parent_refs],
            "content_type": self.content_type,
            "content_base64": self.content_base64,
            "page_base64": self.page_base64,
            "page_byte_length": self.page_byte_length,
        }


@dataclass(frozen=True)
class InventoryEntry:
    device_id: str
    local_seq: int
    stream: str
    seq: int
    page_byte_length: int
    parent_refs: tuple[ParentRef, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "device_id", _text(self.device_id, "device_id"))
        object.__setattr__(self, "local_seq", _integer(self.local_seq, "local_seq", minimum=1))
        object.__setattr__(self, "stream", _text(self.stream, "stream"))
        object.__setattr__(self, "seq", _integer(self.seq, "seq", minimum=1))
        object.__setattr__(
            self,
            "page_byte_length",
            _integer(self.page_byte_length, "page_byte_length", minimum=1),
        )
        parents = _tuple(self.parent_refs, "parent_refs")
        if any(type(parent) is not ParentRef for parent in parents):
            raise ContractError("InventoryEntry parent_refs must contain ParentRef values")
        object.__setattr__(self, "parent_refs", parents)

    def to_dict(self) -> dict[str, object]:
        return {
            "device_id": self.device_id,
            "local_seq": self.local_seq,
            "stream": self.stream,
            "seq": self.seq,
            "page_byte_length": self.page_byte_length,
            "parent_refs": [parent.to_dict() for parent in self.parent_refs],
        }


@dataclass(frozen=True)
class Inventory:
    inventory_ref: OpaqueRef
    device_id: str
    scope: str
    through_local_seq: int
    record_count: int
    total_page_bytes: int
    entries: tuple[InventoryEntry, ...]
    complete: bool

    def __post_init__(self) -> None:
        if type(self.inventory_ref) is not OpaqueRef:
            raise ContractError("Inventory inventory_ref must be OpaqueRef")
        object.__setattr__(self, "device_id", _text(self.device_id, "device_id"))
        if self.scope != V04_SCOPE:
            raise ContractError("Inventory scope must be effective_committed_projection_v1")
        object.__setattr__(
            self,
            "through_local_seq",
            _integer(self.through_local_seq, "through_local_seq", minimum=0),
        )
        object.__setattr__(self, "record_count", _integer(self.record_count, "record_count", minimum=0))
        object.__setattr__(
            self,
            "total_page_bytes",
            _integer(self.total_page_bytes, "total_page_bytes", minimum=0),
        )
        entries = _tuple(self.entries, "entries")
        if any(type(entry) is not InventoryEntry for entry in entries):
            raise ContractError("Inventory entries must contain InventoryEntry values")
        object.__setattr__(self, "entries", entries)
        object.__setattr__(self, "complete", _boolean(self.complete, "complete"))
        if not self.complete:
            raise ContractError("Inventory must be complete")
        if self.record_count != len(self.entries) or self.through_local_seq != len(self.entries):
            raise ContractError("Inventory counts must match entries and through_local_seq")
        if self.total_page_bytes != sum(entry.page_byte_length for entry in self.entries):
            raise ContractError("Inventory total_page_bytes does not match entries")
        if [entry.local_seq for entry in self.entries] != list(range(1, len(self.entries) + 1)):
            raise ContractError("Inventory entries must cover 1..through_local_seq")
        if any(entry.device_id != self.device_id for entry in self.entries):
            raise ContractError("Inventory entry device mismatch")

    def to_dict(self) -> dict[str, object]:
        return {
            "inventory_ref": self.inventory_ref.to_dict(),
            "device_id": self.device_id,
            "scope": self.scope,
            "through_local_seq": self.through_local_seq,
            "record_count": self.record_count,
            "total_page_bytes": self.total_page_bytes,
            "entries": [entry.to_dict() for entry in self.entries],
            "complete": self.complete,
        }


@dataclass(frozen=True)
class EventPackage:
    schema_version: str
    package_ref: OpaqueRef
    device_id: str
    scope: str
    through_local_seq: int
    inventory: Inventory
    control_refs: tuple[CheckpointControlRef, ...]
    records: tuple[EventRecord, ...]
    complete: bool

    def __post_init__(self) -> None:
        if self.schema_version != PACKAGE_SCHEMA:
            raise ContractError("unsupported EventPackage schema_version")
        if type(self.package_ref) is not OpaqueRef or type(self.inventory) is not Inventory:
            raise ContractError("EventPackage requires OpaqueRef and Inventory")
        object.__setattr__(self, "device_id", _text(self.device_id, "device_id"))
        if self.scope != V04_SCOPE:
            raise ContractError("EventPackage scope must be effective_committed_projection_v1")
        object.__setattr__(
            self,
            "through_local_seq",
            _integer(self.through_local_seq, "through_local_seq", minimum=0),
        )
        controls = _tuple(self.control_refs, "control_refs")
        if any(type(control) is not CheckpointControlRef for control in controls):
            raise ContractError("EventPackage control_refs must contain CheckpointControlRef values")
        object.__setattr__(self, "control_refs", controls)
        records = _tuple(self.records, "records")
        if any(type(record) is not EventRecord for record in records):
            raise ContractError("EventPackage records must contain EventRecord values")
        object.__setattr__(self, "records", records)
        object.__setattr__(self, "complete", _boolean(self.complete, "complete"))
        if not self.complete:
            raise ContractError("EventPackage must be complete")
        if self.through_local_seq != len(self.records):
            raise ContractError("EventPackage through_local_seq must equal record count")
        if [record.local_seq for record in self.records] != list(range(1, len(self.records) + 1)):
            raise ContractError("EventPackage records must cover 1..through_local_seq")
        if self.inventory.device_id != self.device_id or self.inventory.through_local_seq != self.through_local_seq:
            raise ContractError("EventPackage/Inventory device or boundary mismatch")
        if (
            self.package_ref.copy_id,
            self.package_ref.source_id,
        ) != (
            self.inventory.inventory_ref.copy_id,
            self.inventory.inventory_ref.source_id,
        ):
            raise ContractError("package_ref and inventory_ref copy/source identity must match")
        by_ref = {(record.device_id, record.local_seq): record for record in self.records}
        for record, entry in zip(self.records, self.inventory.entries):
            if record.device_id != self.device_id:
                raise ContractError("EventPackage record device mismatch")
            if (
                record.local_seq,
                record.stream,
                record.seq,
                record.page_byte_length,
                record.parent_refs,
            ) != (
                entry.local_seq,
                entry.stream,
                entry.seq,
                entry.page_byte_length,
                entry.parent_refs,
            ):
                raise ContractError("EventRecord and InventoryEntry disagree")
            for parent in record.parent_refs:
                parent_record = by_ref.get((parent.device_id, parent.local_seq))
                if parent_record is None:
                    raise ContractError("EventPackage parent is not closed in the package")
                if parent.local_seq >= record.local_seq:
                    raise ContractError("EventPackage parent must precede child")
                if (parent_record.stream, parent_record.seq) != (parent.stream, parent.seq):
                    raise ContractError("EventPackage parent stream/seq mismatch")
        for control in self.control_refs:
            if control.binding.device_id != self.device_id:
                raise ContractError("Checkpoint control ref device mismatch")
            if control.binding.inventory_ref != self.inventory.inventory_ref:
                raise ContractError("Checkpoint control ref Inventory mismatch")
            if control.binding.through_local_seq != self.through_local_seq:
                raise ContractError("Checkpoint control ref boundary mismatch")

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "package_ref": self.package_ref.to_dict(),
            "device_id": self.device_id,
            "scope": self.scope,
            "through_local_seq": self.through_local_seq,
            "inventory": self.inventory.to_dict(),
            "control_refs": [
                {
                    "control_type": control.control_type,
                    "control_ref": control.control_ref.to_dict(),
                    "binding": {
                        "device_id": control.binding.device_id,
                        "scope": control.binding.scope,
                        "through_local_seq": control.binding.through_local_seq,
                        "inventory_ref": control.binding.inventory_ref.to_dict(),
                    },
                }
                for control in self.control_refs
            ],
            "records": [record.to_dict() for record in self.records],
            "complete": self.complete,
        }

    @property
    def canonical_bytes(self) -> bytes:
        return canonical_json_bytes(self.to_dict())


@dataclass(frozen=True)
class Grant:
    grant_ref: str
    work_order_id: str
    version: int
    target: str
    operation: str
    scope: str
    expected_state_version: int | str
    risk: str
    requester: str
    expires_at: str
    provider_id: str
    provider_version: str
    approved_by: tuple[str, ...] = ()
    evidence_ref: str | None = None
    issued_at: str = "2026-12-05T00:00:00Z"
    consumed: bool = False
    operation_id: str | None = None
    attempt: int = 0
    manual_consume: Callable[[str], "ConsumeResult"] | None = field(default=None, repr=False, compare=False)
    manual_rollback: Callable[[str], object] | None = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        for name in (
            "grant_ref",
            "work_order_id",
            "target",
            "operation",
            "scope",
            "risk",
            "requester",
            "provider_id",
            "provider_version",
        ):
            object.__setattr__(self, name, _text(getattr(self, name), name))
        object.__setattr__(self, "version", _integer(self.version, "version", minimum=1))
        if self.expected_state_version is None or self.expected_state_version == "":
            raise ContractError("expected_state_version must not be empty")
        object.__setattr__(self, "expires_at", _rfc3339(self.expires_at, "expires_at"))
        object.__setattr__(self, "issued_at", _rfc3339(self.issued_at, "issued_at"))
        object.__setattr__(self, "evidence_ref", _optional_text(self.evidence_ref, "evidence_ref"))
        approved = _tuple(self.approved_by, "approved_by")
        object.__setattr__(self, "approved_by", tuple(_text(item, "approved_by") for item in approved))
        object.__setattr__(self, "consumed", _boolean(self.consumed, "consumed"))
        object.__setattr__(self, "operation_id", _optional_text(self.operation_id, "operation_id"))
        object.__setattr__(self, "attempt", _integer(self.attempt, "attempt", minimum=0))


@dataclass(frozen=True)
class AuthorizationRequest:
    work_order_id: str
    version: int
    target: str
    operation: str
    scope: str
    expected_state_version: int | str
    risk: str
    requester: str
    expires_at: str
    operation_id: str
    executor: str | None = None
    context_ref: str | None = None

    def __post_init__(self) -> None:
        for name in (
            "work_order_id",
            "target",
            "operation",
            "scope",
            "risk",
            "requester",
            "operation_id",
        ):
            object.__setattr__(self, name, _text(getattr(self, name), name))
        object.__setattr__(self, "version", _integer(self.version, "version", minimum=1))
        if self.expected_state_version is None or self.expected_state_version == "":
            raise ContractError("expected_state_version must not be empty")
        object.__setattr__(self, "expires_at", _rfc3339(self.expires_at, "expires_at"))
        object.__setattr__(self, "executor", _optional_text(self.executor, "executor"))
        object.__setattr__(self, "context_ref", _optional_text(self.context_ref, "context_ref"))


@dataclass(frozen=True)
class ConsumeResult:
    consumed: bool
    grant_ref: str
    work_order_id: str
    operation_id: str
    attempt: int
    status: str
    reason: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "consumed", _boolean(self.consumed, "consumed"))
        for name in ("grant_ref", "work_order_id", "operation_id", "status"):
            object.__setattr__(self, name, _text(getattr(self, name), name))
        object.__setattr__(self, "attempt", _integer(self.attempt, "attempt", minimum=1))
        try:
            status = ConsumeStatus(self.status)
        except ValueError as exc:
            raise ContractError("invalid ConsumeResult status") from exc
        object.__setattr__(self, "status", status.value)
        if not isinstance(self.reason, str):
            raise ContractError("ConsumeResult reason must be a string")


@dataclass(frozen=True)
class ConsumeIntent:
    schema_version: str
    control_ref: OpaqueRef
    device_id: str
    flow: str
    grant_ref: str
    operation_id: str
    attempt: int
    consumer_mode: str
    consumer_id: str
    actor: str
    business_op_id: str
    business_envelope: AppendEnvelope
    business_event_class: str
    business_auth_ref: str | None
    business_parent_refs: tuple[ParentRef, ...]
    request_binding: AuthorizationRequest
    source_active: str | None
    target_active: str | None
    marker_head: int | None
    created_at: str

    def __post_init__(self) -> None:
        if self.schema_version != "authorization.consume.intent/v1":
            raise ContractError("unsupported ConsumeIntent schema_version")
        if type(self.control_ref) is not OpaqueRef:
            raise ContractError("ConsumeIntent control_ref must be OpaqueRef")
        object.__setattr__(self, "device_id", _text(self.device_id, "device_id"))
        try:
            flow = ConsumptionFlow(self.flow)
            mode = ConsumerMode(self.consumer_mode)
            EventClass(self.business_event_class)
        except ValueError as exc:
            raise ContractError(f"invalid ConsumeIntent enum: {exc}") from exc
        object.__setattr__(self, "flow", flow.value)
        object.__setattr__(self, "consumer_mode", mode.value)
        for name in ("grant_ref", "operation_id", "consumer_id", "actor", "business_op_id"):
            object.__setattr__(self, name, _text(getattr(self, name), name))
        object.__setattr__(self, "attempt", _integer(self.attempt, "attempt", minimum=0))
        if mode is ConsumerMode.EXTERNAL and self.attempt < 1:
            raise ContractError("external consumer intent requires attempt >= 1")
        if type(self.business_envelope) is not AppendEnvelope:
            raise ContractError("ConsumeIntent business_envelope must be AppendEnvelope")
        if type(self.request_binding) is not AuthorizationRequest:
            raise ContractError("ConsumeIntent request_binding must be AuthorizationRequest")
        object.__setattr__(self, "business_auth_ref", _optional_text(self.business_auth_ref, "business_auth_ref"))
        parents = _tuple(self.business_parent_refs, "business_parent_refs")
        if any(type(parent) is not ParentRef for parent in parents):
            raise ContractError("business_parent_refs must contain ParentRef values")
        object.__setattr__(self, "business_parent_refs", parents)
        object.__setattr__(self, "source_active", _optional_text(self.source_active, "source_active"))
        object.__setattr__(self, "target_active", _optional_text(self.target_active, "target_active"))
        if self.marker_head is not None:
            object.__setattr__(self, "marker_head", _integer(self.marker_head, "marker_head", minimum=0))
        if flow is ConsumptionFlow.RECOVERY_SWITCH:
            if self.source_active is None or self.target_active is None or self.marker_head is None:
                raise ContractError("recovery_switch intent requires source/target/marker_head")
        elif any(value is not None for value in (self.source_active, self.target_active, self.marker_head)):
            raise ContractError("ledger_write intent cannot carry recovery switch bindings")
        object.__setattr__(self, "created_at", _rfc3339(self.created_at, "created_at"))

    @property
    def key(self) -> tuple[str, str, str]:
        return (self.device_id, self.grant_ref, self.operation_id)

    @property
    def canonical_bytes(self) -> bytes:
        return canonical_json_bytes(
            {
                "schema_version": self.schema_version,
                "control_ref": self.control_ref.to_dict(),
                "device_id": self.device_id,
                "flow": self.flow,
                "grant_ref": self.grant_ref,
                "operation_id": self.operation_id,
                "attempt": self.attempt,
                "consumer_mode": self.consumer_mode,
                "consumer_id": self.consumer_id,
                "actor": self.actor,
                "business_op_id": self.business_op_id,
                "business_envelope_base64": canonical_base64(self.business_envelope.canonical_bytes),
                "business_event_class": self.business_event_class,
                "business_auth_ref": self.business_auth_ref,
                "business_parent_refs": [parent.to_dict() for parent in self.business_parent_refs],
                "request_binding": {
                    "work_order_id": self.request_binding.work_order_id,
                    "version": self.request_binding.version,
                    "target": self.request_binding.target,
                    "operation": self.request_binding.operation,
                    "scope": self.request_binding.scope,
                    "expected_state_version": self.request_binding.expected_state_version,
                    "risk": self.request_binding.risk,
                    "requester": self.request_binding.requester,
                    "expires_at": self.request_binding.expires_at,
                    "operation_id": self.request_binding.operation_id,
                    "executor": self.request_binding.executor,
                    "context_ref": self.request_binding.context_ref,
                },
                "source_active": self.source_active,
                "target_active": self.target_active,
                "marker_head": self.marker_head,
                "created_at": self.created_at,
            }
        )


@dataclass(frozen=True)
class ConsumeResultRecord:
    schema_version: str
    control_ref: OpaqueRef
    device_id: str
    intent_control_ref: OpaqueRef
    grant_ref: str
    work_order_id: str
    operation_id: str
    attempt: int
    status: str
    consumed: bool
    reason: str
    authorization_event_ref: DeviceEventRef | None
    business_event_ref: DeviceEventRef | None
    committed: bool
    created_at: str

    def __post_init__(self) -> None:
        if self.schema_version != "authorization.consume.result/v1":
            raise ContractError("unsupported ConsumeResultRecord schema_version")
        if type(self.control_ref) is not OpaqueRef or type(self.intent_control_ref) is not OpaqueRef:
            raise ContractError("ConsumeResultRecord refs must be OpaqueRef")
        object.__setattr__(self, "device_id", _text(self.device_id, "device_id"))
        for name in ("grant_ref", "work_order_id", "operation_id", "status"):
            object.__setattr__(self, name, _text(getattr(self, name), name))
        if not isinstance(self.reason, str):
            raise ContractError("ConsumeResultRecord reason must be a string")
        object.__setattr__(self, "attempt", _integer(self.attempt, "attempt", minimum=1))
        object.__setattr__(self, "consumed", _boolean(self.consumed, "consumed"))
        object.__setattr__(self, "committed", _boolean(self.committed, "committed"))
        for name in ("authorization_event_ref", "business_event_ref"):
            value = getattr(self, name)
            if value is not None and type(value) is not DeviceEventRef:
                raise ContractError(f"{name} must be DeviceEventRef or null")
        object.__setattr__(self, "created_at", _rfc3339(self.created_at, "created_at"))
        if self.status == ConsumeStatus.CONSUMED.value:
            if not self.consumed or not self.committed:
                raise ContractError("CONSUMED result must be consumed and committed")
            if self.authorization_event_ref is None or self.business_event_ref is None:
                raise ContractError("CONSUMED result requires both event refs")
        elif self.status == ConsumeStatus.REJECTED.value:
            if self.consumed or not self.committed:
                raise ContractError("REJECTED result must be unconsumed and committed")
            if self.authorization_event_ref is not None or self.business_event_ref is not None:
                raise ContractError("REJECTED result cannot carry event refs")
        else:
            raise ContractError("ConsumeResultRecord status must be CONSUMED or REJECTED")


@dataclass(frozen=True)
class CompensationRecord:
    schema_version: str
    control_ref: OpaqueRef
    device_id: str
    intent_control_ref: OpaqueRef
    grant_ref: str
    operation_id: str
    attempt: int
    rollback_outcome: str
    confirmed: bool
    reason_code: str
    created_at: str

    def __post_init__(self) -> None:
        if self.schema_version != "authorization.consume.compensation/v1":
            raise ContractError("unsupported CompensationRecord schema_version")
        if type(self.control_ref) is not OpaqueRef or type(self.intent_control_ref) is not OpaqueRef:
            raise ContractError("CompensationRecord refs must be OpaqueRef")
        object.__setattr__(self, "device_id", _text(self.device_id, "device_id"))
        for name in ("grant_ref", "operation_id", "reason_code"):
            object.__setattr__(self, name, _text(getattr(self, name), name))
        object.__setattr__(self, "attempt", _integer(self.attempt, "attempt", minimum=1))
        if self.rollback_outcome not in {"true", "false", "none", "error", "timeout"}:
            raise ContractError("invalid rollback_outcome")
        object.__setattr__(self, "confirmed", _boolean(self.confirmed, "confirmed"))
        object.__setattr__(self, "created_at", _rfc3339(self.created_at, "created_at"))
        if self.confirmed != (self.rollback_outcome == "true"):
            raise ContractError("compensation confirmed only when rollback_outcome=true")
        expected_reason = "compensation_confirmed" if self.confirmed else "compensation_unknown"
        if self.reason_code != expected_reason:
            raise ContractError("compensation reason_code does not match confirmed state")


@dataclass(frozen=True)
class ControlReceipt:
    control_ref: OpaqueRef
    action: str
    authority: str
    accepted: bool
    reason_code: str
    control_seq: int

    def __post_init__(self) -> None:
        if type(self.control_ref) is not OpaqueRef:
            raise ContractError("ControlReceipt control_ref must be OpaqueRef")
        object.__setattr__(self, "action", _text(self.action, "action"))
        if self.authority != LEDGER_CONTROL_AUTHORITY:
            raise ContractError("ControlReceipt authority must be i1.ledger_control")
        object.__setattr__(self, "accepted", _boolean(self.accepted, "accepted"))
        object.__setattr__(self, "reason_code", _text(self.reason_code, "reason_code"))
        object.__setattr__(self, "control_seq", _integer(self.control_seq, "control_seq", minimum=1))


@dataclass(frozen=True)
class SwitchReceipt:
    round_id: str
    committed: bool
    uncertain: bool
    active: str | None
    marker_head: int

    def __post_init__(self) -> None:
        object.__setattr__(self, "round_id", _text(self.round_id, "round_id"))
        object.__setattr__(self, "committed", _boolean(self.committed, "committed"))
        object.__setattr__(self, "uncertain", _boolean(self.uncertain, "uncertain"))
        object.__setattr__(self, "active", _optional_text(self.active, "active"))
        object.__setattr__(self, "marker_head", _integer(self.marker_head, "marker_head", minimum=0))
        if self.committed and self.uncertain:
            raise ContractError("SwitchReceipt cannot be both committed and uncertain")


@dataclass(frozen=True)
class FlowResult:
    state: str
    reason_code: str
    intent: ConsumeIntent | None = None
    result: ConsumeResultRecord | None = None
    compensation: CompensationRecord | None = None
    business_event_ref: DeviceEventRef | None = None
    switch: SwitchReceipt | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "state", _text(self.state, "state"))
        object.__setattr__(self, "reason_code", _text(self.reason_code, "reason_code"))
        if self.result is not None and type(self.result) is not ConsumeResultRecord:
            raise ContractError("FlowResult result must be ConsumeResultRecord")
        if self.compensation is not None and type(self.compensation) is not CompensationRecord:
            raise ContractError("FlowResult compensation must be CompensationRecord")
        if self.business_event_ref is not None and type(self.business_event_ref) is not DeviceEventRef:
            raise ContractError("FlowResult business_event_ref must be DeviceEventRef")
        if self.switch is not None and type(self.switch) is not SwitchReceipt:
            raise ContractError("FlowResult switch must be SwitchReceipt")


@dataclass(frozen=True)
class DecisionClaimV2:
    schema_version: str
    claim_id: str
    device_id: str
    slot: str
    conclusion_bytes: bytes
    supersedes: DeviceEventRef | None
    source_event_ref: DeviceEventRef
    created_at: str

    def __post_init__(self) -> None:
        if self.schema_version != DECISION_CLAIM_SCHEMA:
            raise ContractError("unsupported DecisionClaim schema_version")
        for name in ("claim_id", "device_id", "slot"):
            object.__setattr__(self, name, _text(getattr(self, name), name))
        object.__setattr__(self, "conclusion_bytes", _byte_string(self.conclusion_bytes, "conclusion_bytes"))
        if self.supersedes is not None and type(self.supersedes) is not DeviceEventRef:
            raise ContractError("supersedes must be v2 DeviceEventRef; v1 aliases are forbidden")
        if type(self.source_event_ref) is not DeviceEventRef:
            raise ContractError("source_event_ref must be v2 DeviceEventRef")
        object.__setattr__(self, "created_at", _rfc3339(self.created_at, "created_at"))

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "claim_id": self.claim_id,
            "device_id": self.device_id,
            "slot": self.slot,
            "conclusion_base64": canonical_base64(self.conclusion_bytes),
            "supersedes": self.supersedes.to_dict() if self.supersedes else None,
            "source_event_ref": self.source_event_ref.to_dict(),
            "created_at": self.created_at,
        }

    @property
    def canonical_bytes(self) -> bytes:
        return canonical_json_bytes(self.to_dict())


@dataclass(frozen=True)
class TransportReceipt:
    transport_ref: OpaqueRef
    accepted: bool
    reason_code: str
    claim_id: str
    transported_bytes: bytes

    def __post_init__(self) -> None:
        if type(self.transport_ref) is not OpaqueRef:
            raise ContractError("TransportReceipt transport_ref must be OpaqueRef")
        object.__setattr__(self, "accepted", _boolean(self.accepted, "accepted"))
        object.__setattr__(self, "reason_code", _text(self.reason_code, "reason_code"))
        object.__setattr__(self, "claim_id", _text(self.claim_id, "claim_id"))
        object.__setattr__(self, "transported_bytes", _byte_string(self.transported_bytes, "transported_bytes"))
        if not self.accepted and self.transported_bytes:
            raise ContractError("rejected transport receipt cannot carry bytes")


@dataclass(frozen=True)
class UnfreezeAuthorizationProof:
    kind: str
    principal: str
    device_id: str
    control_seq: int
    expires_at: str
    reference: str
    verified: bool

    def __post_init__(self) -> None:
        if self.kind not in {"i3_grant", "manual_approval"}:
            raise ContractError("unfreeze proof kind must be i3_grant or manual_approval")
        for name in ("principal", "device_id", "reference"):
            object.__setattr__(self, name, _text(getattr(self, name), name))
        object.__setattr__(self, "control_seq", _integer(self.control_seq, "control_seq", minimum=1))
        object.__setattr__(self, "expires_at", _rfc3339(self.expires_at, "expires_at"))
        object.__setattr__(self, "verified", _boolean(self.verified, "verified"))


@dataclass(frozen=True)
class LightSnapshot:
    request_id: str
    authorized: bool
    executed: bool
    accepted: bool
    production_gate: str
    reason_code: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "request_id", _text(self.request_id, "request_id"))
        for name in ("authorized", "executed", "accepted"):
            object.__setattr__(self, name, _boolean(getattr(self, name), name))
        object.__setattr__(self, "production_gate", _text(self.production_gate, "production_gate"))
        object.__setattr__(self, "reason_code", _text(self.reason_code, "reason_code"))
        if self.accepted and not (self.authorized and self.executed):
            raise ContractError("accepted light requires authorized and executed")
        if self.executed and not self.authorized:
            raise ContractError("executed light requires authorized")


@dataclass(frozen=True)
class BlockedAcceptanceFact:
    request_id: str
    decision_status: str
    event_class: str
    auth_ref: str | None
    reason_code: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "request_id", _text(self.request_id, "request_id"))
        if self.decision_status != "ALLOW":
            raise ContractError("BlockedAcceptanceFact is the ALLOW x blocked case")
        if self.event_class != "quarantine" or self.auth_ref is not None:
            raise ContractError("ALLOW x blocked must be quarantine with auth_ref=null")
        object.__setattr__(self, "reason_code", _text(self.reason_code, "reason_code"))

    def lights(self) -> LightSnapshot:
        return LightSnapshot(
            request_id=self.request_id,
            authorized=False,
            executed=False,
            accepted=False,
            production_gate="BLOCKED",
            reason_code=self.reason_code,
        )


@dataclass(frozen=True)
class WriteDelta:
    business: int
    controls: int
    files: int

    def __post_init__(self) -> None:
        for name in ("business", "controls", "files"):
            object.__setattr__(self, name, _integer(getattr(self, name), name, minimum=0))


@runtime_checkable
class UnfreezeAuthorizer(Protocol):
    def authorize(self, request: FreezeRequest, current_control_seq: int) -> UnfreezeAuthorizationProof:
        """Verify a real I3 Grant or explicit manual approval before I1 unfreeze."""


@runtime_checkable
class CommittedProjectionSource(Protocol):
    def export_package(self, request: ProjectionExportRequest) -> EventPackage:
        """Export one complete effective COMMITTED projection package."""


@runtime_checkable
class DeviceController(Protocol):
    writer_id: str

    def freeze(self, request: FreezeRequest) -> FreezeReceipt | ControlRejectionReceipt:
        """Freeze one device and return the authoritative receipt."""

    def unfreeze(self, request: FreezeRequest) -> FreezeReceipt | ControlRejectionReceipt:
        """Unfreeze one device with an explicit authorization reference."""

    def is_frozen(self) -> bool:
        """Return authoritative state or raise FreezeStateUnavailable."""


@runtime_checkable
class CheckpointAuthority(Protocol):
    def write_checkpoint(self, request: CheckpointRequest) -> CheckpointReceipt | ControlRejectionReceipt:
        """Write a Checkpoint through the I1 single authority."""

    def read_checkpoint(self, checkpoint_ref: OpaqueRef, expected_device_id: str) -> Checkpoint:
        """Read a Checkpoint only from the I1 authority."""


@runtime_checkable
class LedgerEventAppender(Protocol):
    writer_id: str

    def append(self, envelope: AppendEnvelope) -> AppendReceipt:
        """Append one complete envelope or return its first receipt."""

    def preview_next_ref(self, stream: str, *, offset: int = 0) -> DeviceEventRef:
        """Preview the next stable event ref without reserving or writing it."""

    def transaction(self):
        """Return a real context manager for an atomic local transaction."""


@runtime_checkable
class GrantConsumer(Protocol):
    def consume(self, grant: Grant, request: AuthorizationRequest) -> ConsumeResult:
        """Consume the exact grant/request binding once."""

    def rollback(self, grant: Grant, request: AuthorizationRequest, *, attempt: int) -> bool:
        """Return True only when compensation is confirmed."""


@runtime_checkable
class ConsumptionControlStore(Protocol):
    def append_intent(self, intent: ConsumeIntent) -> ControlReceipt:
        """Append and commit one intent control record."""

    def append_result(self, result: ConsumeResultRecord) -> ControlReceipt:
        """Append one result control record in the caller's transaction."""

    def append_compensation(self, compensation: CompensationRecord) -> ControlReceipt:
        """Append one compensation control record."""


@runtime_checkable
class RecoverySwitch(Protocol):
    def commit_active(
        self,
        *,
        round_id: str,
        gen_id: str,
        source_active: str,
        target_active: str,
    ) -> SwitchReceipt:
        """Atomically commit ACTIVE before any provider consumption."""


@runtime_checkable
class DecisionClaimTransport(Protocol):
    def transport(self, claim: DecisionClaimV2) -> TransportReceipt:
        """Transport Team B canonical bytes without interpreting them."""


__all__ = [
    "APPEND_ENVELOPE_SCHEMA",
    "CHECKPOINT_RECEIPT_SCHEMA",
    "CHECKPOINT_REF_SCOPE",
    "CHECKPOINT_SCHEMA",
    "CONTROL_REJECTION_RECEIPT_SCHEMA",
    "DECISION_CLAIM_SCHEMA",
    "FINAL_WIRING_STATUS",
    "FREEZE_RECEIPT_SCHEMA",
    "LEDGER_CONTROL_AUTHORITY",
    "NATIVE_PAGE_SCHEMA",
    "PACKAGE_SCHEMA",
    "PACKAGE_REF_SCOPE",
    "PRODUCTION_UNFREEZE_ENABLED",
    "PROJECTED_PAGE_SCHEMA",
    "V04_SCOPE",
    "AppendEnvelope",
    "AppendError",
    "AppendReceipt",
    "AuthorizationRequest",
    "BlockedAcceptanceFact",
    "Checkpoint",
    "CheckpointAuthority",
    "CheckpointBinding",
    "CheckpointControlRef",
    "CheckpointError",
    "CheckpointReceipt",
    "CheckpointRequest",
    "CommitUncertain",
    "CommittedPage",
    "CommittedProjectionSource",
    "CompensationRecord",
    "ConsumeIntent",
    "ConsumeResult",
    "ConsumeResultRecord",
    "ConsumeStatus",
    "ConsumptionControlStore",
    "ConsumptionError",
    "ConsumptionFlow",
    "ConsumerMode",
    "ContentType",
    "ContractError",
    "ControlReceipt",
    "ControlRejectionReceipt",
    "DecisionClaimError",
    "DecisionClaimTransport",
    "DecisionClaimUnavailable",
    "DecisionClaimV2",
    "DeviceController",
    "DeviceEventRef",
    "EventClass",
    "EventPackage",
    "EventRecord",
    "EventState",
    "FlowResult",
    "FreezeError",
    "FreezeReceipt",
    "FreezeRequest",
    "FreezeStateUnavailable",
    "Grant",
    "GrantConsumer",
    "IntegrationError",
    "Inventory",
    "InventoryEntry",
    "LedgerEventAppender",
    "LightSnapshot",
    "OpaqueRef",
    "ParentRef",
    "ProjectionError",
    "ProjectionExportRequest",
    "RawEventRow",
    "RecoverySwitch",
    "ResolutionEvidence",
    "SourceAnchor",
    "SwitchReceipt",
    "TransportReceipt",
    "UnfreezeAuthorizationProof",
    "UnfreezeAuthorizer",
    "WriteDelta",
]

"""Public contracts for cryptography-free replica reconciliation.

The types in this module are ordinary data containers.  They do not authenticate
peers, sign pages, or hide content behind a digest.  ``page_bytes`` is the exact
byte string compared by the reconciler.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Protocol


EVENT_PACKAGE_SCHEMA = "i2-event-package/v1"
ADJUDICATION_SCHEMA = "i2-adjudication/v1"


class EventCategory(str, Enum):
    PRODUCTION = "production"
    SYNTHETIC = "synthetic"
    QUARANTINE = "quarantine"


class ReconcileState(str, Enum):
    """Closed set of reconciliation outcomes.

    Every value except ``IDENTICAL_REPLICA`` is fail-closed and must be frozen
    before a report is returned.
    """

    IDENTICAL_REPLICA = "identical_replica"
    FORK_SAME_ID_DIFFERENT_BYTES = "fork_same_id_different_bytes"
    MISSING_PARENT = "missing_parent"
    INCOMPLETE_PACKAGE = "incomplete_package"
    DECISION_SLOT_CONFLICT = "decision_slot_conflict"


@dataclass(frozen=True, init=False)
class EventRef:
    """Stable event identity ``(stream, seq)`` from the I1 ledger.

    ``device_id`` and ``local_seq`` are read-only compatibility aliases for the
    earlier scaffold vocabulary.  New code should use ``stream`` and ``seq``.
    """

    stream: str
    seq: int

    def __init__(
        self,
        stream: str | None = None,
        seq: int | None = None,
        *,
        device_id: str | None = None,
        local_seq: int | None = None,
    ) -> None:
        if stream is None:
            stream = device_id
        elif device_id is not None and device_id != stream:
            raise ValueError("stream and device_id disagree")
        if seq is None:
            seq = local_seq
        elif local_seq is not None and local_seq != seq:
            raise ValueError("seq and local_seq disagree")
        if not isinstance(stream, str) or not stream:
            raise ValueError("stream must be a non-empty string")
        if isinstance(seq, bool) or not isinstance(seq, int):
            raise TypeError("seq must be an integer")
        if seq < 1:
            raise ValueError("seq must be positive")
        object.__setattr__(self, "stream", stream)
        object.__setattr__(self, "seq", seq)

    @property
    def device_id(self) -> str:
        return self.stream

    @property
    def local_seq(self) -> int:
        return self.seq


@dataclass(frozen=True)
class DecisionSlot:
    entity_kind: str
    entity_id: str
    slot_name: str

    def __post_init__(self) -> None:
        for field_name in ("entity_kind", "entity_id", "slot_name"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value:
                raise ValueError(f"{field_name} must be a non-empty string")


@dataclass(frozen=True)
class DecisionClaim:
    slot: DecisionSlot
    conclusion_bytes: bytes
    supersedes: EventRef | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.slot, DecisionSlot):
            raise TypeError("slot must be a DecisionSlot")
        if not isinstance(self.conclusion_bytes, bytes):
            raise TypeError("conclusion_bytes must be immutable bytes")
        if self.supersedes is not None and not isinstance(self.supersedes, EventRef):
            raise TypeError("supersedes must be an EventRef or None")


@dataclass(frozen=True, init=False)
class EventRecord:
    """One immutable I1 event page as exposed to I2.

    ``page_bytes`` is authoritative for replica comparison.  ``payload_bytes``
    is the exact business payload embedded in those page bytes.  Neither field
    is a hash.  ``device_id`` and ``local_seq`` are compatibility aliases for
    ``stream`` and ``seq``.
    """

    stream: str
    seq: int
    op_id: str
    category: EventCategory
    parent_refs: tuple[EventRef, ...]
    payload_bytes: bytes
    page_bytes: bytes
    decision_claims: tuple[DecisionClaim, ...]

    def __init__(
        self,
        stream: str | None = None,
        seq: int | None = None,
        op_id: str | None = None,
        category: EventCategory | str | None = None,
        parent_refs: tuple[EventRef, ...] = (),
        payload_bytes: bytes | None = None,
        page_bytes: bytes | None = None,
        decision_claims: tuple[DecisionClaim, ...] = (),
        *,
        device_id: str | None = None,
        local_seq: int | None = None,
    ) -> None:
        if stream is None:
            stream = device_id
        elif device_id is not None and device_id != stream:
            raise ValueError("stream and device_id disagree")
        if seq is None:
            seq = local_seq
        elif local_seq is not None and local_seq != seq:
            raise ValueError("seq and local_seq disagree")
        if not isinstance(stream, str) or not stream:
            raise ValueError("stream must be a non-empty string")
        if isinstance(seq, bool) or not isinstance(seq, int):
            raise TypeError("seq must be an integer")
        if seq < 1:
            raise ValueError("seq must be positive")
        if not isinstance(op_id, str) or not op_id:
            raise ValueError("op_id must be a non-empty string")
        if not isinstance(category, EventCategory):
            category = EventCategory(category)
        if not isinstance(parent_refs, tuple) or any(
            not isinstance(ref, EventRef) for ref in parent_refs
        ):
            raise TypeError("parent_refs must be a tuple of EventRef values")
        if not isinstance(decision_claims, tuple) or any(
            not isinstance(claim, DecisionClaim) for claim in decision_claims
        ):
            raise TypeError("decision_claims must be a tuple of DecisionClaim values")
        if not isinstance(payload_bytes, bytes):
            raise TypeError("payload_bytes must be immutable bytes")
        if not isinstance(page_bytes, bytes):
            raise TypeError("page_bytes must be immutable bytes")
        object.__setattr__(self, "stream", stream)
        object.__setattr__(self, "seq", seq)
        object.__setattr__(self, "op_id", op_id)
        object.__setattr__(self, "category", category)
        object.__setattr__(self, "parent_refs", parent_refs)
        object.__setattr__(self, "payload_bytes", payload_bytes)
        object.__setattr__(self, "page_bytes", page_bytes)
        object.__setattr__(self, "decision_claims", decision_claims)

    @property
    def ref(self) -> EventRef:
        return EventRef(self.stream, self.seq)

    @property
    def device_id(self) -> str:
        return self.stream

    @property
    def local_seq(self) -> int:
        return self.seq


@dataclass(frozen=True)
class InventoryEntry:
    event_ref: EventRef
    byte_length: int
    parent_refs: tuple[EventRef, ...]
    locator: str | None = None
    source_generation: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.event_ref, EventRef):
            raise TypeError("event_ref must be an EventRef")
        if isinstance(self.byte_length, bool) or not isinstance(self.byte_length, int):
            raise TypeError("byte_length must be an integer")
        if self.byte_length < 0:
            raise ValueError("byte_length must be non-negative")
        if not isinstance(self.parent_refs, tuple) or any(
            not isinstance(ref, EventRef) for ref in self.parent_refs
        ):
            raise TypeError("parent_refs must be a tuple of EventRef values")


@dataclass(frozen=True)
class Inventory:
    inventory_ref: str
    device_id: str
    entries: tuple[InventoryEntry, ...]
    complete: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.inventory_ref, str) or not self.inventory_ref:
            raise ValueError("inventory_ref must be a non-empty string")
        if not isinstance(self.device_id, str) or not self.device_id:
            raise ValueError("device_id must be a non-empty string")
        if not isinstance(self.entries, tuple) or any(
            not isinstance(entry, InventoryEntry) for entry in self.entries
        ):
            raise TypeError("entries must be a tuple of InventoryEntry values")
        if not isinstance(self.complete, bool):
            raise TypeError("complete must be a bool")


@dataclass(frozen=True)
class Checkpoint:
    """A previously accepted boundary, not a proof of truth."""

    checkpoint_ref: str
    device_id: str
    through_local_seq: int
    inventory_ref: str

    def __post_init__(self) -> None:
        if not isinstance(self.checkpoint_ref, str) or not self.checkpoint_ref:
            raise ValueError("checkpoint_ref must be a non-empty string")
        if not isinstance(self.device_id, str) or not self.device_id:
            raise ValueError("device_id must be a non-empty string")
        if isinstance(self.through_local_seq, bool) or not isinstance(
            self.through_local_seq, int
        ):
            raise TypeError("through_local_seq must be an integer")
        if self.through_local_seq < 0:
            raise ValueError("through_local_seq must be non-negative")
        if not isinstance(self.inventory_ref, str) or not self.inventory_ref:
            raise ValueError("inventory_ref must be a non-empty string")


@dataclass(frozen=True)
class EventPackage:
    """Transport-independent package envelope produced by an I1 adapter."""

    schema_version: str
    package_ref: str
    device_id: str
    inventory: Inventory
    records: tuple[EventRecord, ...]
    checkpoint: Checkpoint | None = None
    complete: bool = True

    def __post_init__(self) -> None:
        if self.schema_version != EVENT_PACKAGE_SCHEMA:
            raise ValueError(f"schema_version must be {EVENT_PACKAGE_SCHEMA!r}")
        if not isinstance(self.package_ref, str) or not self.package_ref:
            raise ValueError("package_ref must be a non-empty string")
        if not isinstance(self.device_id, str) or not self.device_id:
            raise ValueError("device_id must be a non-empty string")
        if not isinstance(self.inventory, Inventory):
            raise TypeError("inventory must be an Inventory")
        if not isinstance(self.records, tuple) or any(
            not isinstance(record, EventRecord) for record in self.records
        ):
            raise TypeError("records must be a tuple of EventRecord values")
        if self.checkpoint is not None and not isinstance(self.checkpoint, Checkpoint):
            raise TypeError("checkpoint must be a Checkpoint or None")
        if not isinstance(self.complete, bool):
            raise TypeError("complete must be a bool")


@dataclass(frozen=True)
class Roster:
    """Plain registered identities; this is not an authentication mechanism."""

    device_ids: tuple[str, ...]
    human_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.device_ids, tuple) or not isinstance(
            self.human_ids, tuple
        ):
            raise TypeError("roster entries must be tuples")
        if len(set(self.device_ids)) != len(self.device_ids):
            raise ValueError("device_ids must be distinct")
        if len(set(self.human_ids)) != len(self.human_ids):
            raise ValueError("human_ids must be distinct")
        if any(not isinstance(item, str) or not item for item in self.device_ids):
            raise ValueError("device_ids must contain non-empty strings")
        if any(not isinstance(item, str) or not item for item in self.human_ids):
            raise ValueError("human_ids must contain non-empty strings")


@dataclass(frozen=True)
class ReconcileRequest:
    packages: tuple[EventPackage, ...]
    checkpoints: tuple[Checkpoint, ...] = ()
    checkpoint_inventories: tuple[Inventory, ...] = ()
    roster: Roster | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.packages, tuple) or any(
            not isinstance(package, EventPackage) for package in self.packages
        ):
            raise TypeError("packages must be a tuple of EventPackage values")
        if len(self.packages) < 2:
            raise ValueError("at least two independent packages are required")
        if not isinstance(self.checkpoints, tuple) or any(
            not isinstance(checkpoint, Checkpoint) for checkpoint in self.checkpoints
        ):
            raise TypeError("checkpoints must be a tuple of Checkpoint values")
        if not isinstance(self.checkpoint_inventories, tuple) or any(
            not isinstance(inventory, Inventory)
            for inventory in self.checkpoint_inventories
        ):
            raise TypeError(
                "checkpoint_inventories must be a tuple of Inventory values"
            )


class PackageSource(Protocol):
    def load(self, package_ref: str) -> EventPackage: ...


@dataclass(frozen=True)
class FreezeScope:
    scope_type: str
    scope_id: str

    def __post_init__(self) -> None:
        if self.scope_type not in {"device", "package", "entity"}:
            raise ValueError("scope_type must be device, package, or entity")
        if not isinstance(self.scope_id, str) or not self.scope_id:
            raise ValueError("scope_id must be a non-empty string")


@dataclass(frozen=True)
class FreezeRequest:
    state: ReconcileState
    scope: FreezeScope
    event_refs: tuple[EventRef, ...] = ()
    decision_slots: tuple[DecisionSlot, ...] = ()
    reason: str = ""

    def __post_init__(self) -> None:
        if self.state == ReconcileState.IDENTICAL_REPLICA:
            raise ValueError("a clean state must not be frozen")
        if not isinstance(self.scope, FreezeScope):
            raise TypeError("scope must be a FreezeScope")
        if not isinstance(self.event_refs, tuple) or any(
            not isinstance(ref, EventRef) for ref in self.event_refs
        ):
            raise TypeError("event_refs must be a tuple of EventRef values")
        if not isinstance(self.decision_slots, tuple) or any(
            not isinstance(slot, DecisionSlot) for slot in self.decision_slots
        ):
            raise TypeError("decision_slots must be a tuple of DecisionSlot values")


@dataclass(frozen=True)
class FreezeReceipt:
    freeze_id: str
    accepted: bool
    reason: str = ""
    marker_path: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.freeze_id, str) or not self.freeze_id:
            raise ValueError("freeze_id must be a non-empty string")
        if not isinstance(self.accepted, bool):
            raise TypeError("accepted must be a bool")


class FreezeController(Protocol):
    def freeze(self, request: FreezeRequest) -> FreezeReceipt: ...


class FreezeFailed(RuntimeError):
    """A required freeze was rejected or could not be confirmed."""


class ReplicaFrozen(RuntimeError):
    """An export or reconciliation was attempted after a confirmed freeze."""


@dataclass(frozen=True)
class Finding:
    state: ReconcileState
    event_refs: tuple[EventRef, ...] = ()
    decision_slots: tuple[DecisionSlot, ...] = ()
    detail: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.state, ReconcileState):
            raise TypeError("state must be a ReconcileState")
        if not isinstance(self.event_refs, tuple) or any(
            not isinstance(ref, EventRef) for ref in self.event_refs
        ):
            raise TypeError("event_refs must be a tuple of EventRef values")
        if not isinstance(self.decision_slots, tuple) or any(
            not isinstance(slot, DecisionSlot) for slot in self.decision_slots
        ):
            raise TypeError("decision_slots must be a tuple of DecisionSlot values")


@dataclass(frozen=True)
class ReconciliationReport:
    state: ReconcileState
    frozen: bool
    findings: tuple[Finding, ...] = ()
    freeze_receipt: FreezeReceipt | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.state, ReconcileState):
            raise TypeError("state must be a ReconcileState")
        expected_frozen = self.state != ReconcileState.IDENTICAL_REPLICA
        if self.frozen != expected_frozen:
            raise ValueError("frozen must be true for every non-clean state")
        if expected_frozen and self.freeze_receipt is None:
            raise ValueError("a frozen report requires a freeze receipt")
        if expected_frozen and not self.freeze_receipt.accepted:
            raise ValueError("a frozen report requires an accepted freeze receipt")
        if not expected_frozen and self.freeze_receipt is not None:
            raise ValueError("a clean report must not carry a freeze receipt")
        if not isinstance(self.findings, tuple) or any(
            not isinstance(finding, Finding) for finding in self.findings
        ):
            raise TypeError("findings must be a tuple of Finding values")


class Reconciler(Protocol):
    def reconcile(
        self, request: ReconcileRequest, freezer: FreezeController
    ) -> ReconciliationReport: ...


@dataclass(frozen=True)
class ConflictEvidence:
    evidence_ref: str
    event_ref: EventRef
    package_ref: str

    def __post_init__(self) -> None:
        if not isinstance(self.evidence_ref, str) or not self.evidence_ref:
            raise ValueError("evidence_ref must be a non-empty string")
        if not isinstance(self.event_ref, EventRef):
            raise TypeError("event_ref must be an EventRef")
        if not isinstance(self.package_ref, str) or not self.package_ref:
            raise ValueError("package_ref must be a non-empty string")


@dataclass(frozen=True)
class DeviceVote:
    device_id: str
    chosen_evidence_ref: str
    evidence_ref: str

    def __post_init__(self) -> None:
        if not self.device_id or not self.chosen_evidence_ref or not self.evidence_ref:
            raise ValueError("device vote fields must be non-empty")


@dataclass(frozen=True)
class HumanVote:
    human_id: str
    chosen_evidence_ref: str
    evidence_ref: str

    def __post_init__(self) -> None:
        if not self.human_id or not self.chosen_evidence_ref or not self.evidence_ref:
            raise ValueError("human vote fields must be non-empty")


@dataclass(frozen=True)
class QuorumPolicy:
    minimum_humans: int = 2
    require_device_majority: bool = True

    def __post_init__(self) -> None:
        if isinstance(self.minimum_humans, bool) or not isinstance(
            self.minimum_humans, int
        ):
            raise TypeError("minimum_humans must be an integer")
        if self.minimum_humans < 2:
            raise ValueError("minimum_humans must be at least two")
        if not isinstance(self.require_device_majority, bool):
            raise TypeError("require_device_majority must be a bool")

    def required_device_votes(self, registered_device_count: int) -> int:
        if not self.require_device_majority:
            return 0
        if registered_device_count < 1:
            raise ValueError("registered_device_count must be positive")
        return registered_device_count // 2 + 1


@dataclass(frozen=True)
class AdjudicationRecord:
    schema_version: str
    adjudication_id: str
    round_id: int
    finding_state: ReconcileState
    conflicts: tuple[ConflictEvidence, ...]
    chosen_evidence_ref: str
    reason: str
    evidence_refs: tuple[str, ...]
    coordinator_human_id: str
    device_votes: tuple[DeviceVote, ...]
    human_votes: tuple[HumanVote, ...]
    decision_slot: DecisionSlot | None = None
    supersedes_adjudication_id: str | None = None

    def __post_init__(self) -> None:
        if self.schema_version != ADJUDICATION_SCHEMA:
            raise ValueError(f"schema_version must be {ADJUDICATION_SCHEMA!r}")
        if not isinstance(self.adjudication_id, str) or not self.adjudication_id:
            raise ValueError("adjudication_id must be a non-empty string")
        if isinstance(self.round_id, bool) or not isinstance(self.round_id, int):
            raise TypeError("round_id must be an integer")
        if self.round_id < 1:
            raise ValueError("round_id must be positive")
        if self.finding_state not in {
            ReconcileState.FORK_SAME_ID_DIFFERENT_BYTES,
            ReconcileState.DECISION_SLOT_CONFLICT,
        }:
            raise ValueError("only fork and decision-slot conflicts are adjudicable")
        if not isinstance(self.conflicts, tuple) or len(self.conflicts) < 2:
            raise ValueError("conflicts must retain at least two evidence sides")
        evidence_refs = [item.evidence_ref for item in self.conflicts]
        if len(set(evidence_refs)) != len(evidence_refs):
            raise ValueError("conflict evidence_ref values must be distinct")
        if self.chosen_evidence_ref not in evidence_refs:
            raise ValueError("chosen_evidence_ref must identify a retained side")
        if not isinstance(self.reason, str) or not self.reason:
            raise ValueError("reason must be non-empty")
        if not isinstance(self.evidence_refs, tuple):
            raise TypeError("evidence_refs must be a tuple")
        if not isinstance(self.coordinator_human_id, str) or not self.coordinator_human_id:
            raise ValueError("coordinator_human_id must be a non-empty string")
        if not isinstance(self.device_votes, tuple) or not isinstance(
            self.human_votes, tuple
        ):
            raise TypeError("votes must be tuples")
        if self.finding_state == ReconcileState.DECISION_SLOT_CONFLICT:
            if self.decision_slot is None:
                raise ValueError("decision-slot adjudication requires decision_slot")
        elif self.decision_slot is not None:
            raise ValueError("fork adjudication must not set decision_slot")


@dataclass(frozen=True)
class QuorumVerdict:
    valid: bool
    reason: str
    required_device_votes: int
    actual_device_votes: int
    required_human_votes: int
    actual_human_votes: int


class QuorumVerifier(Protocol):
    def verify(
        self, record: AdjudicationRecord, roster: Roster, policy: QuorumPolicy
    ) -> QuorumVerdict: ...


@dataclass(frozen=True)
class AdjudicationReceipt:
    accepted: bool
    adjudication_ref: str | None
    reason: str
    verdict: QuorumVerdict


class AdjudicationSink(Protocol):
    def append(
        self, record: AdjudicationRecord, verdict: QuorumVerdict
    ) -> AdjudicationReceipt: ...


class Adjudicator(Protocol):
    def adjudicate(
        self,
        record: AdjudicationRecord,
        roster: Roster,
        policy: QuorumPolicy,
        sink: AdjudicationSink,
    ) -> AdjudicationReceipt: ...

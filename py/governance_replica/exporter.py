"""Export real I1 ledger events as immutable I2 event packages.

V2-capable ledger events are exported as ``i2-event-package/v2`` values with
explicit ``event_type`` and stable device-local ``local_seq`` fields.  Legacy
events, including the core's stable ``legacy.append`` default, retain the
original v1 read path unless v2 is explicitly requested; mixed or partially
upgraded event sets fail closed rather than guessing a mapping.
"""
from __future__ import annotations

import base64
import json
import re
import sqlite3
import struct
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from governance_ledger import Event, Ledger
from governance_ledger.contracts import DEFAULT_EVENT_TYPE
from governance_ledger.store import connect as connect_ledger
from governance_ledger.store import iter_event_rows

from .contracts import (
    Checkpoint,
    DecisionClaim,
    EventCategory,
    EventPackage as V1EventPackage,
    EventRecord,
    EventRef,
    Inventory,
    InventoryEntry,
)
from .freeze import ControlLedgerError, LedgerControlLedger, ensure_active
from .pages import event_payload, serialize_event_page
from .page_v2 import (
    EVENT_PAGE_V2_MAGIC,
    EVENT_PAGE_V2_SCHEMA,
    HEADER_KEYS,
    PARENT_KEYS,
    PROJECTED_EVENT_PAGE_V2_MAGIC,
    PROJECTED_EVENT_PAGE_V2_SCHEMA,
    PROJECTED_HEADER_KEYS,
)


EVENT_PACKAGE_SCHEMA_V2 = "i2-event-package/v2"
V2_PACKAGE_SCOPE = "effective_committed_projection_v1"
_CONTROL_EVENT_TYPES = frozenset(
    {
        "freeze",
        "unfreeze",
        "checkpoint",
        "authorization.consume.intent",
        "authorization.consume.result",
        "authorization.consume.compensation",
        "external.resolution",
    }
)
_EVENT_TYPE_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]*$")


DecisionClaims = (
    Mapping[EventRef | tuple[str, int], Sequence[DecisionClaim]]
    | Callable[[Event], Sequence[DecisionClaim]]
)


class ExportError(ValueError):
    """A package cannot be exported without inventing or dropping evidence."""

    def __init__(self, reason_code: str, detail: str = "") -> None:
        self.reason_code = reason_code
        super().__init__(f"{reason_code}: {detail}" if detail else reason_code)


@dataclass(frozen=True)
class V2ParentRef:
    device_id: str
    local_seq: int
    stream: str
    seq: int

    def to_dict(self) -> dict[str, object]:
        return {
            "device_id": self.device_id,
            "local_seq": self.local_seq,
            "stream": self.stream,
            "seq": self.seq,
        }


@dataclass(frozen=True)
class V2EventRecord:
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
    parent_refs: tuple[V2ParentRef, ...]
    content_type: str
    content_bytes: bytes
    page_bytes: bytes
    page_byte_length: int

    @property
    def content(self) -> bytes:
        """Compatibility alias for the pre-contract field name."""

        return self.content_bytes


@dataclass(frozen=True)
class V2InventoryEntry:
    device_id: str
    local_seq: int
    stream: str
    seq: int
    page_byte_length: int
    parent_refs: tuple[V2ParentRef, ...]


@dataclass(frozen=True)
class V2Inventory:
    inventory_ref: str
    device_id: str
    scope: str
    through_local_seq: int
    record_count: int
    total_page_bytes: int
    entries: tuple[V2InventoryEntry, ...]
    complete: bool


@dataclass(frozen=True)
class EventPackage:
    schema: str
    package_ref: str
    device_id: str
    scope: str
    inventory: V2Inventory
    records: tuple[V2EventRecord, ...]
    control_refs: tuple[Any, ...]
    complete: bool

    @property
    def schema_version(self) -> str:
        """Compatibility alias for the pre-contract field name."""

        return self.schema

    @property
    def through_local_seq(self) -> int:
        return self.inventory.through_local_seq


V2EventPackage = EventPackage


@dataclass
class _ProjectionCandidate:
    row: Any
    anchor: int
    local_seq: int
    resolution: Any | None = None


def _claims_for_event(
    event: Event,
    ref: EventRef,
    decision_claims: DecisionClaims | None,
) -> tuple[DecisionClaim, ...]:
    if decision_claims is None:
        return ()
    if callable(decision_claims):
        selected = decision_claims(event)
    else:
        selected = decision_claims.get(
            ref, decision_claims.get((ref.stream, ref.seq), ())
        )
    claims = tuple(selected)
    if any(not isinstance(claim, DecisionClaim) for claim in claims):
        raise TypeError("decision claim projection must return DecisionClaim values")
    return claims


def _positive_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 1


def _event_schema_state(event: Event) -> str:
    event_type = getattr(event, "event_type", None)
    local_seq = getattr(event, "local_seq", None)
    # The core's stable default marks callers that predate explicit event types.
    # They keep the v1 read path unless the caller explicitly forces v2.
    if event_type == DEFAULT_EVENT_TYPE:
        return "legacy"
    if event_type is None and local_seq is None:
        return "legacy"
    return "v2"


def _validate_event_type(value: object) -> str:
    if not isinstance(value, str) or not value:
        raise ExportError("event_type_required", "v2 events require explicit event_type")
    if len(value) > 128 or _EVENT_TYPE_PATTERN.fullmatch(value) is None:
        raise ExportError("event_type_invalid", repr(value))
    return value


def _validate_time(value: object) -> str:
    if not isinstance(value, str) or not value:
        raise ExportError("time_required", "v2 events require an RFC3339 time")
    candidate = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError as exc:
        raise ExportError("time_invalid", repr(value)) from exc
    if parsed.tzinfo is None:
        raise ExportError("time_invalid", "time must include a timezone")
    return value


def _parsed_time(value: object) -> datetime:
    _validate_time(value)
    candidate = value[:-1] + "+00:00" if value.endswith("Z") else value
    return datetime.fromisoformat(candidate).astimezone(timezone.utc)


def _normalized_time(value: object) -> str:
    return _parsed_time(value).isoformat().replace("+00:00", "Z")


def _row_value(row: Any, key: str, default: Any = None) -> Any:
    try:
        return row[key]
    except (IndexError, KeyError, TypeError):
        return default


def _event_row(event: Event, index: int) -> dict[str, object]:
    content, content_type = event_payload(event)
    anchor = getattr(event, "events_id", None)
    if not _positive_int(anchor):
        anchor = getattr(event, "local_seq", None)
    if not _positive_int(anchor):
        anchor = index
    return {
        "id": anchor,
        "stream": event.stream,
        "seq": event.seq,
        "op_id": event.op_id,
        "actor": event.actor,
        "device": event.device,
        "auth_ref": event.auth_ref,
        "expected_version": event.expected_version,
        "content": content,
        "content_type": getattr(event, "content_type", None) or content_type,
        "parents": json.dumps(list(event.parents), ensure_ascii=False, separators=(",", ":")),
        "class": event.event_class,
        "time": event.time,
        "object_key": event.object_key,
        "state": event.state,
        "external": int(bool(event.external)),
        "target_op_id": event.target_op_id,
        "event_type": getattr(event, "event_type", None),
        "local_seq": getattr(event, "local_seq", None),
    }


def _validate_content_bytes(content: bytes, content_type: str, op_id: str) -> None:
    if content_type not in {"bytes", "text", "json"}:
        raise ExportError("content_type_invalid", repr(op_id))
    if content_type == "text":
        try:
            content.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ExportError("content_invalid", f"{op_id!r} is not UTF-8 text") from exc
    elif content_type == "json":
        try:
            json.loads(content.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ExportError("content_invalid", f"{op_id!r} is not JSON") from exc


def _serialize_event_page_v2(
    *,
    device_id: str,
    local_seq: int,
    stream: str,
    seq: int,
    op_id: str,
    event_type: str,
    actor: str,
    event_class: str,
    auth_ref: str | None,
    expected_version: int | None,
    parents: tuple[V2ParentRef, ...],
    time: str,
    object_key: str | None,
    content_type: str,
    content: bytes,
) -> bytes:
    header = {
        "schema_version": EVENT_PAGE_V2_SCHEMA,
        "device_id": device_id,
        "local_seq": local_seq,
        "stream": stream,
        "seq": seq,
        "op_id": op_id,
        "event_type": event_type,
        "actor": actor,
        "event_class": event_class,
        "auth_ref": auth_ref,
        "expected_version": expected_version,
        "parents": [
            {key: parent.to_dict()[key] for key in PARENT_KEYS} for parent in parents
        ],
        "time": _normalized_time(time),
        "object_key": object_key,
        "state": "COMMITTED",
        "external": False,
        "target_op_id": None,
        "content_type": content_type,
        "content_length": len(content),
    }
    ordered_header = {key: header[key] for key in HEADER_KEYS}
    header_bytes = json.dumps(
        ordered_header,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return (
        EVENT_PAGE_V2_MAGIC
        + struct.pack(">Q", len(header_bytes))
        + header_bytes
        + content
    )


def _serialize_projected_event_page_v2(
    *,
    device_id: str,
    local_seq: int,
    stream: str,
    seq: int,
    op_id: str,
    event_type: str,
    actor: str,
    event_class: str,
    auth_ref: str | None,
    expected_version: int | None,
    parents: tuple[V2ParentRef, ...],
    time: str,
    object_key: str | None,
    source_anchor: Mapping[str, object],
    resolution: Mapping[str, object],
    content_type: str,
    content: bytes,
) -> bytes:
    header = {
        "schema_version": PROJECTED_EVENT_PAGE_V2_SCHEMA,
        "device_id": device_id,
        "local_seq": local_seq,
        "stream": stream,
        "seq": seq,
        "op_id": op_id,
        "event_type": event_type,
        "actor": actor,
        "event_class": event_class,
        "auth_ref": auth_ref,
        "expected_version": expected_version,
        "parents": [
            {key: parent.to_dict()[key] for key in PARENT_KEYS} for parent in parents
        ],
        "time": _normalized_time(time),
        "object_key": object_key,
        "state": "COMMITTED",
        "external": True,
        "target_op_id": None,
        "source_anchor": dict(source_anchor),
        "resolution": dict(resolution),
        "content_type": content_type,
        "content_length": len(content),
    }
    ordered_header = {key: header[key] for key in PROJECTED_HEADER_KEYS}
    header_bytes = json.dumps(
        ordered_header,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return (
        PROJECTED_EVENT_PAGE_V2_MAGIC
        + struct.pack(">Q", len(header_bytes))
        + header_bytes
        + content
    )


class LedgerPackageExporter:
    """Read-only adapter from ``governance_ledger.Ledger`` to I2 packages.

    ``schema_version`` may explicitly select ``"v1"`` or ``"v2"``.  When it is
    omitted, v2 is preferred for empty or v2-capable reads, while an all-legacy
    read keeps the stable v1 package shape.  A mixed or partially upgraded read
    is rejected because no field mapping can be inferred safely.
    """

    def __init__(self, ledger: Ledger, freezer: object) -> None:
        self.ledger = ledger
        self.freezer = freezer

    def export(
        self,
        package_ref: str,
        *,
        stream: str | None = None,
        after_seq: int = 0,
        checkpoint: Checkpoint | None = None,
        decision_claims: DecisionClaims | None = None,
        schema_version: str | None = None,
    ) -> V1EventPackage | EventPackage:
        """Export ``Ledger.read`` results using deterministic page bytes."""

        if not isinstance(package_ref, str) or not package_ref:
            raise ValueError("package_ref must be a non-empty string")
        if schema_version not in {None, "v1", "v2"}:
            raise ValueError("schema_version must be 'v1', 'v2', or None")
        ensure_active(self.freezer)
        events = self.ledger.read(stream=stream, after_seq=after_seq)
        states = {_event_schema_state(event) for event in events}
        if schema_version == "v1":
            use_v2 = False
        elif schema_version == "v2":
            use_v2 = True
        else:
            use_v2 = not events or "v2" in states
        if use_v2 and len(states) > 1:
            raise ExportError(
                "mixed_event_schemas",
                "legacy and v2 events cannot share one package",
            )
        if use_v2 and (checkpoint is not None or decision_claims is not None):
            raise ExportError(
                "v2_attachment_unsupported",
                "v2 packages carry checkpoint controls and decision claims separately",
            )
        if use_v2 and getattr(self.ledger, "path", None) is not None and (
            stream is not None or after_seq != 0
        ):
            raise ExportError(
                "v2_filter_unsupported",
                "v2 packages require a complete device-local snapshot",
            )
        if use_v2:
            package = self._export_v2(package_ref, events)
        else:
            package = self._export_v1(
                package_ref,
                events,
                checkpoint=checkpoint,
                decision_claims=decision_claims,
            )
        # A freeze that won the race while the read was in progress must not be
        # followed by a successful export.
        ensure_active(self.freezer)
        return package

    def export_event_package(
        self,
        device_id: str,
        through_local_seq: int,
        *,
        package_ref: str,
    ) -> V2EventPackage:
        """Materialize one CCR v0.4 §2.1 package from a single read snapshot."""

        if not isinstance(package_ref, str) or not package_ref:
            raise ValueError("package_ref must be a non-empty string")
        if not isinstance(device_id, str) or not device_id:
            raise ExportError("device_id_required", "device_id must be non-empty")
        if (
            isinstance(through_local_seq, bool)
            or not isinstance(through_local_seq, int)
            or through_local_seq < 0
        ):
            raise ExportError("through_local_seq_invalid", "boundary must be non-negative")
        if device_id != self.ledger.writer_id:
            raise ExportError(
                "device_mismatch",
                f"requested device {device_id!r} is not ledger device {self.ledger.writer_id!r}",
            )
        ensure_active(self.freezer)
        rows, controls = self._read_raw_snapshot(device_id)
        package = self._export_v2_rows(
            package_ref,
            rows,
            controls=controls,
            device_id=device_id,
            through_local_seq=through_local_seq,
        )
        ensure_active(self.freezer)
        return package

    def _read_raw_snapshot(
        self, device_id: str
    ) -> tuple[list[Any], list[Any]]:
        path = getattr(self.ledger, "path", None)
        if path is None:
            raise ExportError("ledger_path_required", "a real ledger path is required")
        conn = connect_ledger(path, readonly=True)
        try:
            conn.execute("BEGIN")
            rows = list(iter_event_rows(conn))
            table = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'ledger_control'"
            ).fetchone()
            controls: list[Any] = []
            if table is not None:
                controls = LedgerControlLedger._read_control_rows(conn, device_id)
            conn.commit()
            return rows, controls
        except ControlLedgerError as exc:
            conn.rollback()
            raise ExportError("control_ledger_invalid", str(exc)) from exc
        except (sqlite3.Error, OSError, TypeError, ValueError) as exc:
            conn.rollback()
            raise ExportError("ledger_read_failed", str(exc)) from exc
        finally:
            conn.close()

    def _export_v1(
        self,
        package_ref: str,
        events: Sequence[Event],
        *,
        checkpoint: Checkpoint | None,
        decision_claims: DecisionClaims | None,
    ) -> V1EventPackage:
        records: list[EventRecord] = []
        for event in events:
            ref = EventRef(event.stream, event.seq)
            records.append(
                EventRecord(
                    stream=event.stream,
                    seq=event.seq,
                    op_id=event.op_id,
                    category=EventCategory(event.event_class),
                    parent_refs=tuple(
                        EventRef(*self._split_parent(parent))
                        for parent in event.parents
                    ),
                    payload_bytes=self._payload_bytes(event),
                    page_bytes=serialize_event_page(event),
                    decision_claims=_claims_for_event(
                        event, ref, decision_claims
                    ),
                )
            )
        inventory = Inventory(
            inventory_ref=f"inventory:{package_ref}",
            device_id=self.ledger.writer_id,
            entries=tuple(
                InventoryEntry(
                    event_ref=record.ref,
                    byte_length=len(record.page_bytes),
                    parent_refs=record.parent_refs,
                    locator=f"records/{record.stream}/{record.seq}.bin",
                )
                for record in records
            ),
            complete=True,
        )
        return V1EventPackage(
            schema_version="i2-event-package/v1",
            package_ref=package_ref,
            device_id=self.ledger.writer_id,
            inventory=inventory,
            records=tuple(records),
            checkpoint=checkpoint,
            complete=True,
        )

    def _export_v2(
        self,
        package_ref: str,
        events: Sequence[Event],
    ) -> V2EventPackage:
        if getattr(self.ledger, "path", None) is not None:
            rows, controls = self._read_raw_snapshot(self.ledger.writer_id)
            return self._export_v2_rows(
                package_ref,
                rows,
                controls=controls,
                device_id=self.ledger.writer_id,
                through_local_seq=None,
            )
        if any(
            getattr(event, "external", False)
            or getattr(event, "target_op_id", None) is not None
            for event in events
        ):
            rows = [_event_row(event, index) for index, event in enumerate(events, 1)]
            return self._export_v2_rows(
                package_ref,
                rows,
                controls=(),
                device_id=self.ledger.writer_id,
                through_local_seq=None,
                allow_legacy_default=True,
            )
        if any(
            getattr(event, "event_type", None) is None
            and getattr(event, "local_seq", None) is None
            for event in events
        ):
            raise ExportError(
                "v2_fields_required",
                "v2 events require explicit event_type and local_seq",
            )
        device_id = self.ledger.writer_id
        if not isinstance(device_id, str) or not device_id:
            raise ExportError("device_id_required", "ledger writer_id is missing")

        validated: list[tuple[Event, str, int]] = []
        seen_local_seq: set[int] = set()
        seen_stream_seq: set[tuple[str, int]] = set()
        seen_op_ids: set[str] = set()
        for event in events:
            event_type = _validate_event_type(getattr(event, "event_type", None))
            local_seq = getattr(event, "local_seq", None)
            if not _positive_int(local_seq):
                raise ExportError(
                    "local_seq_required",
                    "v2 events require a positive stable local_seq",
                )
            if getattr(event, "device", None) != device_id:
                raise ExportError(
                    "device_mismatch",
                    f"event {event.op_id!r} is not on ledger device {device_id!r}",
                )
            if getattr(event, "state", None) != "COMMITTED":
                raise ExportError(
                    "uncommitted_event",
                    f"event {event.op_id!r} is not COMMITTED",
                )
            if getattr(event, "external", False) or getattr(event, "target_op_id", None) is not None:
                raise ExportError(
                    "projection_required",
                    f"event {event.op_id!r} requires effective-COMMITTED projection",
                )
            stream = getattr(event, "stream", None)
            seq = getattr(event, "seq", None)
            op_id = getattr(event, "op_id", None)
            if not isinstance(stream, str) or not stream or not _positive_int(seq):
                raise ExportError("event_identity_invalid", repr(op_id))
            if not isinstance(op_id, str) or not op_id:
                raise ExportError("op_id_required", "v2 events require op_id")
            if local_seq in seen_local_seq:
                raise ExportError("duplicate_local_seq", str(local_seq))
            if (stream, seq) in seen_stream_seq:
                raise ExportError("duplicate_stream_seq", f"{stream}:{seq}")
            if op_id in seen_op_ids:
                raise ExportError("duplicate_op_id", op_id)
            if getattr(event, "event_class", None) not in {
                "production",
                "synthetic",
                "quarantine",
            }:
                raise ExportError("event_class_invalid", repr(op_id))
            _validate_time(getattr(event, "time", None))
            seen_local_seq.add(local_seq)
            seen_stream_seq.add((stream, seq))
            seen_op_ids.add(op_id)
            validated.append((event, event_type, local_seq))

        validated.sort(key=lambda item: item[2])
        if [item[2] for item in validated] != list(range(1, len(validated) + 1)):
            raise ExportError(
                "local_seq_not_contiguous",
                "v2 packages must cover stable local_seq 1..through_local_seq",
            )

        by_stream_seq = {
            (event.stream, event.seq): (event, local_seq)
            for event, _event_type, local_seq in validated
        }
        records: list[V2EventRecord] = []
        for event, event_type, local_seq in validated:
            raw_parents = getattr(event, "parents", ())
            if not isinstance(raw_parents, (tuple, list)):
                raise ExportError("parents_invalid", repr(event.op_id))
            if len(set(raw_parents)) != len(raw_parents):
                raise ExportError("duplicate_parent_ref", repr(event.op_id))
            parents: list[V2ParentRef] = []
            for raw_parent in raw_parents:
                parent_stream, parent_seq = self._split_parent(raw_parent)
                parent = by_stream_seq.get((parent_stream, parent_seq))
                if parent is None:
                    raise ExportError(
                        "parent_not_closed",
                        f"parent {raw_parent!r} is absent from the package",
                    )
                parent_event, parent_local_seq = parent
                if parent_local_seq >= local_seq:
                    raise ExportError(
                        "parent_order_invalid",
                        f"parent {raw_parent!r} must precede {event.op_id!r}",
                    )
                parents.append(
                    V2ParentRef(
                        device_id=parent_event.device,
                        local_seq=parent_local_seq,
                        stream=parent_stream,
                        seq=parent_seq,
                    )
                )
            parent_refs = tuple(parents)
            content, content_type = event_payload(event)
            declared_content_type = getattr(event, "content_type", None)
            if declared_content_type is not None and declared_content_type != content_type:
                raise ExportError(
                    "content_type_mismatch",
                    f"event {event.op_id!r} content_type differs from its bytes",
                )
            page_bytes = _serialize_event_page_v2(
                device_id=device_id,
                local_seq=local_seq,
                stream=event.stream,
                seq=event.seq,
                op_id=event.op_id,
                event_type=event_type,
                actor=event.actor,
                event_class=event.event_class,
                auth_ref=event.auth_ref,
                expected_version=event.expected_version,
                parents=parent_refs,
                time=event.time,
                object_key=event.object_key,
                content_type=content_type,
                content=content,
            )
            records.append(
                V2EventRecord(
                    device_id=device_id,
                    local_seq=local_seq,
                    stream=event.stream,
                    seq=event.seq,
                    op_id=event.op_id,
                    event_type=event_type,
                    page_schema=EVENT_PAGE_V2_SCHEMA,
                    event_class=event.event_class,
                    state="COMMITTED",
                    external=False,
                    target_op_id=None,
                    parent_refs=parent_refs,
                    content_type=content_type,
                    content_bytes=content,
                    page_bytes=page_bytes,
                    page_byte_length=len(page_bytes),
                )
            )

        entries = tuple(
            V2InventoryEntry(
                device_id=record.device_id,
                local_seq=record.local_seq,
                stream=record.stream,
                seq=record.seq,
                page_byte_length=record.page_byte_length,
                parent_refs=record.parent_refs,
            )
            for record in records
        )
        inventory = V2Inventory(
            inventory_ref=f"inventory:{package_ref}",
            device_id=device_id,
            scope=V2_PACKAGE_SCOPE,
            through_local_seq=len(records),
            record_count=len(records),
            total_page_bytes=sum(record.page_byte_length for record in records),
            entries=entries,
            complete=True,
        )
        return V2EventPackage(
            schema=EVENT_PACKAGE_SCHEMA_V2,
            package_ref=package_ref,
            device_id=device_id,
            scope=V2_PACKAGE_SCOPE,
            inventory=inventory,
            records=tuple(records),
            control_refs=(),
            complete=True,
        )

    def _export_v2_rows(
        self,
        package_ref: str,
        rows: Sequence[Any],
        *,
        controls: Sequence[Any],
        device_id: str,
        through_local_seq: int | None,
        allow_legacy_default: bool = False,
    ) -> V2EventPackage:
        ordered_rows = sorted(rows, key=lambda row: int(_row_value(row, "id")))
        originals: dict[str, Any] = {}
        resolutions: dict[str, list[Any]] = {}
        native_rows: list[Any] = []
        seen_ids: set[int] = set()
        for row in ordered_rows:
            events_id = _row_value(row, "id")
            if not _positive_int(events_id) or events_id in seen_ids:
                raise ExportError("events_id_invalid", repr(events_id))
            seen_ids.add(events_id)
            if _row_value(row, "device") != device_id:
                raise ExportError("device_mismatch", repr(_row_value(row, "op_id")))
            target = _row_value(row, "target_op_id")
            external = bool(_row_value(row, "external", False))
            state = _row_value(row, "state")
            if target is not None:
                resolutions.setdefault(target, []).append(row)
                continue
            if external:
                if state != "APPLYING":
                    raise ExportError(
                        "invalid_external_original",
                        f"external operation {_row_value(row, 'op_id')!r} is not APPLYING",
                    )
                originals[_row_value(row, "op_id")] = row
            elif state == "COMMITTED":
                native_rows.append(row)
            else:
                raise ExportError(
                    "uncommitted_event",
                    f"event {_row_value(row, 'op_id')!r} is not COMMITTED",
                )

        for target in resolutions:
            if target not in originals:
                raise ExportError("orphan_resolution", repr(target))

        candidates: list[_ProjectionCandidate] = [
            _ProjectionCandidate(row=row, anchor=int(_row_value(row, "id")), local_seq=0)
            for row in native_rows
        ]
        for op_id, original in originals.items():
            chain = resolutions.get(op_id, [])
            if not chain:
                raise ExportError("unresolved_external_operation", op_id)
            previous = original
            previous_state = "APPLYING"
            for resolution in chain:
                reason = self._validate_resolution_row(
                    original, previous, previous_state, resolution
                )
                if reason is not None:
                    raise ExportError(reason, op_id)
                previous_state = _row_value(resolution, "state")
                previous = resolution
            if previous_state == "UNKNOWN":
                raise ExportError("unresolved_external_unknown", op_id)
            if previous_state == "ABORTED":
                continue
            candidates.append(
                _ProjectionCandidate(
                    row=original,
                    anchor=int(_row_value(original, "id")),
                    local_seq=0,
                    resolution=previous,
                )
            )

        candidates.sort(key=lambda candidate: candidate.anchor)
        seen_op_ids: set[str] = set()
        seen_stream_seq: set[tuple[str, int]] = set()
        for local_seq, candidate in enumerate(candidates, 1):
            row = candidate.row
            op_id = _row_value(row, "op_id")
            stream = _row_value(row, "stream")
            seq = _row_value(row, "seq")
            if not isinstance(op_id, str) or not op_id or "::external::" in op_id:
                raise ExportError("op_id_invalid", repr(op_id))
            if not isinstance(stream, str) or not stream or not _positive_int(seq):
                raise ExportError("event_identity_invalid", repr(op_id))
            if op_id in seen_op_ids:
                raise ExportError("duplicate_op_id", op_id)
            if (stream, seq) in seen_stream_seq:
                raise ExportError("duplicate_stream_seq", f"{stream}:{seq}")
            seen_op_ids.add(op_id)
            seen_stream_seq.add((stream, seq))
            candidate.local_seq = local_seq

        if through_local_seq is None:
            through_local_seq = len(candidates)
        if through_local_seq > len(candidates):
            raise ExportError(
                "through_local_seq_out_of_range",
                f"boundary {through_local_seq} exceeds {len(candidates)} candidates",
            )
        selected = candidates[:through_local_seq]
        all_by_stream_seq = {
            (_row_value(candidate.row, "stream"), _row_value(candidate.row, "seq")): candidate
            for candidate in candidates
        }

        records: list[V2EventRecord] = []
        for candidate in selected:
            row = candidate.row
            op_id = _row_value(row, "op_id")
            event_type = _validate_event_type(_row_value(row, "event_type"))
            if event_type in _CONTROL_EVENT_TYPES:
                raise ExportError("control_event_type", event_type)
            if event_type == DEFAULT_EVENT_TYPE and not allow_legacy_default:
                raise ExportError("event_type_required", "legacy event_type is not explicit")
            if _row_value(row, "class") not in {"production", "synthetic", "quarantine"}:
                raise ExportError("event_class_invalid", repr(op_id))
            if _row_value(row, "class") == "production" and not _row_value(row, "auth_ref"):
                raise ExportError("auth_ref_required", repr(op_id))
            _normalized_time(_row_value(row, "time"))
            raw_parents = json.loads(_row_value(row, "parents"))
            if not isinstance(raw_parents, list) or any(
                not isinstance(parent, str) for parent in raw_parents
            ):
                raise ExportError("parents_invalid", repr(op_id))
            if len(set(raw_parents)) != len(raw_parents):
                raise ExportError("duplicate_parent_ref", repr(op_id))
            parents: list[V2ParentRef] = []
            for raw_parent in raw_parents:
                parent_stream, parent_seq = self._split_parent(raw_parent)
                parent = all_by_stream_seq.get((parent_stream, parent_seq))
                if parent is None or parent not in selected:
                    raise ExportError("parent_not_closed", repr(raw_parent))
                if parent.local_seq >= candidate.local_seq:
                    raise ExportError("parent_order_invalid", repr(raw_parent))
                parents.append(
                    V2ParentRef(
                        device_id=device_id,
                        local_seq=parent.local_seq,
                        stream=parent_stream,
                        seq=parent_seq,
                    )
                )
            parent_refs = tuple(parents)
            content = bytes(_row_value(row, "content"))
            content_type = _row_value(row, "content_type")
            _validate_content_bytes(content, content_type, op_id)
            common = {
                "device_id": device_id,
                "local_seq": candidate.local_seq,
                "stream": _row_value(row, "stream"),
                "seq": _row_value(row, "seq"),
                "op_id": op_id,
                "event_type": event_type,
                "actor": _row_value(row, "actor"),
                "event_class": _row_value(row, "class"),
                "auth_ref": _row_value(row, "auth_ref"),
                "expected_version": _row_value(row, "expected_version"),
                "parents": parent_refs,
                "time": _row_value(row, "time"),
                "object_key": _row_value(row, "object_key"),
                "content_type": content_type,
                "content": content,
            }
            if candidate.resolution is None:
                page_bytes = _serialize_event_page_v2(**common)
                page_schema = EVENT_PAGE_V2_SCHEMA
                external = False
            else:
                resolution = candidate.resolution
                resolution_content = bytes(_row_value(resolution, "content"))
                source_anchor = {
                    "device_id": device_id,
                    "events_id": int(_row_value(row, "id")),
                    "stream": _row_value(row, "stream"),
                    "seq": _row_value(row, "seq"),
                    "op_id": op_id,
                    "state": "APPLYING",
                }
                resolution_evidence = {
                    "device_id": device_id,
                    "events_id": int(_row_value(resolution, "id")),
                    "stream": _row_value(resolution, "stream"),
                    "seq": _row_value(resolution, "seq"),
                    "op_id": _row_value(resolution, "op_id"),
                    "state": "COMMITTED",
                    "actor": _row_value(resolution, "actor"),
                    "auth_ref": _row_value(resolution, "auth_ref"),
                    "time": _normalized_time(_row_value(resolution, "time")),
                    "content_type": "json",
                    "content_length": len(resolution_content),
                    "content_base64": base64.b64encode(resolution_content).decode("ascii"),
                }
                page_bytes = _serialize_projected_event_page_v2(
                    **common,
                    source_anchor=source_anchor,
                    resolution=resolution_evidence,
                )
                page_schema = PROJECTED_EVENT_PAGE_V2_SCHEMA
                external = True
            records.append(
                V2EventRecord(
                    device_id=device_id,
                    local_seq=candidate.local_seq,
                    stream=_row_value(row, "stream"),
                    seq=_row_value(row, "seq"),
                    op_id=op_id,
                    event_type=event_type,
                    page_schema=page_schema,
                    event_class=_row_value(row, "class"),
                    state="COMMITTED",
                    external=external,
                    target_op_id=None,
                    parent_refs=parent_refs,
                    content_type=content_type,
                    content_bytes=content,
                    page_bytes=page_bytes,
                    page_byte_length=len(page_bytes),
                )
            )

        inventory_ref = f"inventory:{package_ref}"
        entries = tuple(
            V2InventoryEntry(
                device_id=record.device_id,
                local_seq=record.local_seq,
                stream=record.stream,
                seq=record.seq,
                page_byte_length=record.page_byte_length,
                parent_refs=record.parent_refs,
            )
            for record in records
        )
        inventory = V2Inventory(
            inventory_ref=inventory_ref,
            device_id=device_id,
            scope=V2_PACKAGE_SCOPE,
            through_local_seq=len(records),
            record_count=len(records),
            total_page_bytes=sum(record.page_byte_length for record in records),
            entries=entries,
            complete=True,
        )
        control_refs = self._control_refs_from_rows(
            controls,
            device_id=device_id,
            through_local_seq=len(records),
            inventory_ref=inventory_ref,
            business_op_ids={record.op_id for record in records},
        )
        return V2EventPackage(
            schema=EVENT_PACKAGE_SCHEMA_V2,
            package_ref=package_ref,
            device_id=device_id,
            scope=V2_PACKAGE_SCOPE,
            inventory=inventory,
            records=tuple(records),
            control_refs=control_refs,
            complete=True,
        )

    @staticmethod
    def _validate_resolution_row(
        original: Any,
        previous: Any,
        previous_state: str,
        resolution: Any,
    ) -> str | None:
        op_id = _row_value(original, "op_id")
        state = _row_value(resolution, "state")
        if _row_value(resolution, "target_op_id") != op_id:
            return "resolution_target_mismatch"
        if bool(_row_value(resolution, "external", False)):
            return "resolution_external_invalid"
        if _row_value(resolution, "device") != _row_value(original, "device"):
            return "resolution_device_mismatch"
        if _row_value(resolution, "stream") != _row_value(original, "stream"):
            return "resolution_stream_mismatch"
        if int(_row_value(resolution, "id")) <= int(_row_value(previous, "id")):
            return "resolution_order_invalid"
        if int(_row_value(resolution, "seq")) <= int(_row_value(previous, "seq")):
            return "resolution_order_invalid"
        if _parsed_time(_row_value(resolution, "time")) < _parsed_time(
            _row_value(previous, "time")
        ):
            return "resolution_time_invalid"
        if _row_value(resolution, "content_type") != "json":
            return "resolution_content_type_invalid"
        if _row_value(resolution, "event_type") != "external.resolution":
            return "resolution_event_type_invalid"
        if _row_value(resolution, "op_id") != f"{op_id}::external::{state}":
            return "resolution_op_id_invalid"
        try:
            content = json.loads(bytes(_row_value(resolution, "content")).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return "resolution_content_invalid"
        if (
            not isinstance(content, dict)
            or content.get("external_resolution") != state
            or content.get("target_op_id") != op_id
        ):
            return "resolution_binding_invalid"
        allowed = {
            "APPLYING": {"UNKNOWN", "COMMITTED", "ABORTED"},
            "UNKNOWN": {"COMMITTED", "ABORTED"},
        }
        if state not in allowed.get(previous_state, set()):
            return "resolution_transition_invalid"
        if previous_state == "UNKNOWN" and not (
            isinstance(content.get("manual_confirmation"), str)
            and content["manual_confirmation"].strip()
        ):
            return "manual_confirmation_required"
        return None

    @staticmethod
    def _control_refs_from_rows(
        rows: Sequence[Any],
        *,
        device_id: str,
        through_local_seq: int,
        inventory_ref: str,
        business_op_ids: set[str],
    ) -> tuple[dict[str, object], ...]:
        refs: list[dict[str, object]] = []
        intents: dict[str, Mapping[str, object]] = {}
        parsed: list[tuple[Any, Mapping[str, object]]] = []
        for row in rows:
            action = _row_value(row, "action")
            if action not in {
                "checkpoint",
                "authorization.consume.intent",
                "authorization.consume.result",
                "authorization.consume.compensation",
            }:
                continue
            try:
                request = json.loads(bytes(_row_value(row, "request_bytes")).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError, TypeError) as exc:
                raise ExportError("control_request_invalid", str(exc)) from exc
            if not isinstance(request, dict):
                raise ExportError("control_request_invalid", action)
            parsed.append((row, request))
            if action == "authorization.consume.intent":
                control_ref = request.get("control_ref")
                if isinstance(control_ref, dict):
                    intents[json.dumps(control_ref, sort_keys=True, separators=(",", ":"))] = request

        for row, request in parsed:
            action = _row_value(row, "action")
            if _row_value(row, "device_id") != device_id:
                raise ExportError("control_device_mismatch", action)
            if action == "checkpoint":
                if (
                    _row_value(row, "scope") != V2_PACKAGE_SCOPE
                    or int(_row_value(row, "through_local_seq")) != through_local_seq
                ):
                    continue
                try:
                    stored_inventory = json.loads(_row_value(row, "inventory_ref_json"))
                    checkpoint_ref = json.loads(_row_value(row, "checkpoint_ref_json"))
                except (TypeError, json.JSONDecodeError) as exc:
                    raise ExportError("control_ref_invalid", action) from exc
                if (
                    not isinstance(stored_inventory, dict)
                    or stored_inventory.get("local_id") != inventory_ref
                ):
                    continue
                refs.append(
                    {
                        "control_type": "checkpoint",
                        "control_ref": checkpoint_ref,
                        "binding": {
                            "device_id": device_id,
                            "scope": V2_PACKAGE_SCOPE,
                            "through_local_seq": through_local_seq,
                            "inventory_ref": stored_inventory,
                        },
                    }
                )
                continue

            intent = request
            if action != "authorization.consume.intent":
                intent_ref = request.get("intent_control_ref")
                key = json.dumps(intent_ref, sort_keys=True, separators=(",", ":"))
                intent = intents.get(key, {})
            business_op_id = intent.get("business_op_id")
            if business_op_id not in business_op_ids:
                continue
            binding = {
                "device_id": device_id,
                "grant_ref": intent.get("grant_ref"),
                "operation_id": intent.get("operation_id"),
                "attempt": intent.get("attempt"),
                "business_op_id": business_op_id,
            }
            if any(value is None for value in binding.values()):
                raise ExportError("control_binding_invalid", action)
            refs.append(
                {
                    "control_type": action,
                    "control_ref": request.get("control_ref"),
                    "binding": binding,
                }
            )
        return tuple(refs)

    @staticmethod
    def _split_parent(parent: str) -> tuple[str, int]:
        stream, sep, seq_text = parent.rpartition(":")
        if not sep or not stream:
            raise ValueError(f"invalid I1 parent reference: {parent!r}")
        return stream, int(seq_text)

    @staticmethod
    def _payload_bytes(event: Event) -> bytes:
        # Use the same I1-compatible content encoding as the page serializer.
        return event_payload(event)[0]


def export_event_package(
    ledger: Ledger,
    freezer: object,
    package_ref: str,
    **kwargs: Any,
) -> V1EventPackage | EventPackage:
    """Convenience wrapper around :class:`LedgerPackageExporter`."""

    return LedgerPackageExporter(ledger, freezer).export(package_ref, **kwargs)


__all__ = [
    "DecisionClaims",
    "EVENT_PACKAGE_SCHEMA_V2",
    "EventPackage",
    "ExportError",
    "LedgerPackageExporter",
    "V2EventPackage",
    "V2EventRecord",
    "V2Inventory",
    "V2InventoryEntry",
    "V2ParentRef",
    "export_event_package",
]

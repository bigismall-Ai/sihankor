"""Effective COMMITTED projection rules for the future I1 v0.4 read surface."""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Mapping

from .canonical import canonical_base64
from .contracts import (
    NATIVE_PAGE_SCHEMA,
    PACKAGE_SCHEMA,
    PROJECTED_PAGE_SCHEMA,
    V04_SCOPE,
    CommittedPage,
    EventPackage,
    EventRecord,
    Inventory,
    InventoryEntry,
    ParentRef,
    ProjectionError,
    ProjectionExportRequest,
    RawEventRow,
    ResolutionEvidence,
    SourceAnchor,
)


@dataclass(frozen=True)
class _Candidate:
    row: RawEventRow
    anchor_id: int
    resolution: RawEventRow | None

    @property
    def projected(self) -> bool:
        return self.resolution is not None


def _parse_parent(value: str) -> tuple[str, int]:
    try:
        stream, seq_text = value.rsplit(":", 1)
        seq = int(seq_text)
    except (ValueError, AttributeError) as exc:
        raise ProjectionError("invalid_parent_ref", value) from exc
    if not stream or seq < 1:
        raise ProjectionError("invalid_parent_ref", value)
    return stream, seq


def _resolution_evidence(row: RawEventRow) -> ResolutionEvidence:
    return ResolutionEvidence(
        device_id=row.device,
        events_id=row.events_id,
        stream=row.stream,
        seq=row.seq,
        op_id=row.op_id,
        state=row.state,
        actor=row.actor,
        auth_ref=row.auth_ref,
        time=row.time,
        content_type=row.content_type,
        content_length=len(row.content),
        content_base64=canonical_base64(row.content),
    )


def _resolution_payload(
    row: RawEventRow,
    target_op_id: str,
    expected_state: str,
) -> dict[str, object]:
    if row.content_type != "json":
        raise ProjectionError("invalid_resolution_binding", "resolution content_type must be json")
    try:
        payload = json.loads(row.content.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProjectionError("invalid_resolution_binding", "resolution content is not JSON") from exc
    if not isinstance(payload, dict):
        raise ProjectionError("invalid_resolution_binding", "resolution content must be an object")
    if payload.get("external_resolution") != expected_state:
        raise ProjectionError(
            "invalid_resolution_binding",
            f"resolution payload is not {expected_state}",
        )
    if payload.get("target_op_id") != target_op_id:
        raise ProjectionError("invalid_resolution_binding", "resolution target_op_id mismatch")
    return payload


def _require_manual_confirmation(
    payload: Mapping[str, object],
    target_op_id: str,
) -> None:
    confirmation = payload.get("manual_confirmation")
    if not isinstance(confirmation, str) or not confirmation.strip():
        raise ProjectionError("manual_confirmation_required", target_op_id)


def _external_candidate(
    original: RawEventRow,
    resolutions: list[RawEventRow],
) -> _Candidate | None:
    if not resolutions:
        raise ProjectionError("unresolved_external_operation", original.op_id)
    current = "APPLYING"
    previous = original
    for resolution in resolutions:
        if resolution.external:
            raise ProjectionError("invalid_resolution_chain", "resolution cannot be external")
        if resolution.device != original.device or resolution.stream != original.stream:
            raise ProjectionError("invalid_resolution_binding", "resolution device/stream mismatch")
        if resolution.target_op_id != original.op_id:
            raise ProjectionError("invalid_resolution_binding", "resolution target mismatch")
        if resolution.events_id <= previous.events_id or resolution.seq <= previous.seq:
            raise ProjectionError("invalid_resolution_order", "resolution must follow the prior row")
        allowed = {
            "APPLYING": {"UNKNOWN", "COMMITTED", "ABORTED"},
            "UNKNOWN": {"COMMITTED", "ABORTED"},
        }.get(current, set())
        if resolution.state not in allowed:
            raise ProjectionError("invalid_resolution_chain", f"illegal {current}->{resolution.state}")
        payload = _resolution_payload(resolution, original.op_id, resolution.state)
        if current == "UNKNOWN" and resolution.state in {"COMMITTED", "ABORTED"}:
            _require_manual_confirmation(payload, original.op_id)
        current = resolution.state
        previous = resolution
    if current == "UNKNOWN":
        raise ProjectionError("unresolved_external_unknown", original.op_id)
    if current == "ABORTED":
        return None
    if current != "COMMITTED":
        raise ProjectionError("invalid_resolution_chain", f"unexpected terminal state {current}")
    committed = previous
    return _Candidate(row=original, anchor_id=original.events_id, resolution=committed)


def _build_page(
    candidate: _Candidate,
    local_seq: int,
    parents: tuple[ParentRef, ...],
) -> CommittedPage:
    row = candidate.row
    projected = candidate.projected
    resolution = _resolution_evidence(candidate.resolution) if candidate.resolution else None
    source_anchor = (
        SourceAnchor(
            device_id=row.device,
            events_id=row.events_id,
            stream=row.stream,
            seq=row.seq,
            op_id=row.op_id,
            state="APPLYING",
        )
        if projected
        else None
    )
    return CommittedPage(
        schema_version=PROJECTED_PAGE_SCHEMA if projected else NATIVE_PAGE_SCHEMA,
        device_id=row.device,
        local_seq=local_seq,
        stream=row.stream,
        seq=row.seq,
        op_id=row.op_id,
        event_type=row.event_type,
        actor=row.actor,
        event_class=row.event_class,
        auth_ref=row.auth_ref,
        expected_version=row.expected_version,
        parents=parents,
        time=row.time,
        object_key=row.object_key,
        state="COMMITTED",
        external=projected,
        target_op_id=None,
        source_anchor=source_anchor,
        resolution=resolution,
        content_type=row.content_type,
        content=row.content,
    )


def project_committed(
    rows: tuple[RawEventRow, ...] | list[RawEventRow],
    request: ProjectionExportRequest,
) -> EventPackage:
    """Project raw I1 rows into one fail-closed effective COMMITTED package."""

    if type(request) is not ProjectionExportRequest:
        raise ProjectionError("invalid_request_type", "request must be ProjectionExportRequest")
    materialized = tuple(rows)
    if not materialized:
        materialized = ()
    if any(type(row) is not RawEventRow for row in materialized):
        raise ProjectionError("invalid_row_type", "rows must contain RawEventRow values")
    if request.package_ref.copy_id != request.inventory_ref.copy_id:
        raise ProjectionError("ref_identity_mismatch", "package/inventory copy_id mismatch")
    if request.package_ref.source_id != request.inventory_ref.source_id:
        raise ProjectionError("ref_identity_mismatch", "package/inventory source_id mismatch")

    ids: set[int] = set()
    stream_seq: set[tuple[str, int]] = set()
    op_ids: set[str] = set()
    for row in materialized:
        if row.device != request.device_id:
            raise ProjectionError("device_mismatch", row.op_id)
        if row.events_id in ids:
            raise ProjectionError("duplicate_event_id", str(row.events_id))
        if (row.stream, row.seq) in stream_seq:
            raise ProjectionError("duplicate_stream_seq", f"{row.stream}:{row.seq}")
        if row.op_id in op_ids:
            raise ProjectionError("duplicate_op_id", row.op_id)
        ids.add(row.events_id)
        stream_seq.add((row.stream, row.seq))
        op_ids.add(row.op_id)

    resolutions_by_target: dict[str, list[RawEventRow]] = {}
    external_originals: list[RawEventRow] = []
    native: list[RawEventRow] = []
    for row in materialized:
        if row.target_op_id is not None:
            resolutions_by_target.setdefault(row.target_op_id, []).append(row)
        elif row.external and row.state == "APPLYING":
            external_originals.append(row)
        elif not row.external and row.state == "COMMITTED":
            native.append(row)
        else:
            raise ProjectionError("ambiguous_row", row.op_id)

    original_op_ids = {row.op_id for row in external_originals}
    orphan_targets = set(resolutions_by_target) - original_op_ids
    if orphan_targets:
        raise ProjectionError("orphan_resolution", sorted(orphan_targets)[0])

    candidates: list[_Candidate] = [
        _Candidate(row=row, anchor_id=row.events_id, resolution=None) for row in native
    ]
    for original in external_originals:
        candidate = _external_candidate(
            original,
            sorted(resolutions_by_target.get(original.op_id, []), key=lambda row: row.events_id),
        )
        if candidate is not None:
            candidates.append(candidate)

    candidates.sort(key=lambda candidate: candidate.anchor_id)
    if len({candidate.anchor_id for candidate in candidates}) != len(candidates):
        raise ProjectionError("projection_anchor_mismatch", "duplicate effective anchor")

    candidate_by_stream_seq = {
        (candidate.row.stream, candidate.row.seq): candidate for candidate in candidates
    }
    pages: list[CommittedPage] = []
    for local_seq, candidate in enumerate(candidates, start=1):
        if len(set(candidate.row.parents)) != len(candidate.row.parents):
            raise ProjectionError("duplicate_parent_ref", candidate.row.op_id)
        parents: list[ParentRef] = []
        for raw_parent in candidate.row.parents:
            stream, seq = _parse_parent(raw_parent)
            parent = candidate_by_stream_seq.get((stream, seq))
            if parent is None:
                raise ProjectionError("invalid_parent_ref", raw_parent)
            parent_local_seq = candidates.index(parent) + 1
            if parent.anchor_id >= candidate.anchor_id:
                raise ProjectionError("invalid_parent_ref", raw_parent)
            parents.append(
                ParentRef(
                    device_id=request.device_id,
                    local_seq=parent_local_seq,
                    stream=stream,
                    seq=seq,
                )
            )
        pages.append(_build_page(candidate, local_seq, tuple(parents)))

    through = len(pages) if request.through_local_seq is None else request.through_local_seq
    if isinstance(through, bool) or not isinstance(through, int) or through < 0 or through > len(pages):
        raise ProjectionError("projection_sequence_invalid", "through_local_seq is outside the projection")
    pages = pages[:through]

    records = tuple(
        EventRecord(
            device_id=page.device_id,
            local_seq=page.local_seq,
            stream=page.stream,
            seq=page.seq,
            op_id=page.op_id,
            event_type=page.event_type,
            page_schema=page.schema_version,
            event_class=page.event_class,
            state=page.state,
            external=page.external,
            target_op_id=page.target_op_id,
            parent_refs=page.parents,
            content_type=page.content_type,
            content=page.content,
            page_bytes=page.page_bytes,
            page_byte_length=len(page.page_bytes),
        )
        for page in pages
    )
    entries = tuple(
        InventoryEntry(
            device_id=record.device_id,
            local_seq=record.local_seq,
            stream=record.stream,
            seq=record.seq,
            page_byte_length=record.page_byte_length,
            parent_refs=record.parent_refs,
        )
        for record in records
    )
    inventory = Inventory(
        inventory_ref=request.inventory_ref,
        device_id=request.device_id,
        scope=V04_SCOPE,
        through_local_seq=through,
        record_count=len(records),
        total_page_bytes=sum(record.page_byte_length for record in records),
        entries=entries,
        complete=True,
    )
    return EventPackage(
        schema_version=PACKAGE_SCHEMA,
        package_ref=request.package_ref,
        device_id=request.device_id,
        scope=V04_SCOPE,
        through_local_seq=through,
        inventory=inventory,
        control_refs=tuple(request.control_refs),
        records=records,
        complete=True,
    )


__all__ = ["project_committed"]

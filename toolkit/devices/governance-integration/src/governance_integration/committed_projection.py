"""Fail-closed adapter for Team A's CCR v0.4 §2.1 package exporter.

The adapter owns no ledger state and never repairs a partial package.  It calls
the landed instance method ``export_event_package(device_id, through_local_seq,
*, package_ref)`` and converts the returned byte-oriented v2 package into the
Team B contract.  Transport-only conversions stay inside this module.
"""
from __future__ import annotations

import json
import os
import struct
from collections.abc import Mapping
from dataclasses import asdict, is_dataclass
from typing import Protocol

from .canonical import (
    canonical_json_bytes,
    decode_canonical_base64,
    strict_json_object,
)
from .contracts import (
    NATIVE_PAGE_SCHEMA,
    PACKAGE_SCHEMA,
    PROJECTED_PAGE_SCHEMA,
    CheckpointBinding,
    CheckpointControlRef,
    CommittedPage,
    ContractError,
    EventPackage,
    EventRecord,
    Inventory,
    InventoryEntry,
    OpaqueRef,
    ParentRef,
    ProjectionError,
    ProjectionExportRequest,
    ResolutionEvidence,
    SourceAnchor,
)

GOVERNANCE_V04_WIRING_ENV = "SIH_GOVERNANCE_V04_WIRING"
COMMITTED_PROJECTION_ENV = GOVERNANCE_V04_WIRING_ENV
COMMITTED_PROJECTION_WIRING_ENV = GOVERNANCE_V04_WIRING_ENV
PROJECTION_WIRING_ENV = GOVERNANCE_V04_WIRING_ENV
_ENABLED_VALUES = {"1", "on", "true", "yes"}

_NATIVE_MAGIC = b"sihankor-event-page/v2\x00"
_PROJECTED_MAGIC = b"sihankor-projected-event-page/v2\x00"
_HEADER_LENGTH = struct.Struct(">Q")
_NATIVE_HEADER_ORDER = (
    "schema_version",
    "device_id",
    "local_seq",
    "stream",
    "seq",
    "op_id",
    "event_type",
    "actor",
    "event_class",
    "auth_ref",
    "expected_version",
    "parents",
    "time",
    "object_key",
    "state",
    "external",
    "target_op_id",
    "content_type",
    "content_length",
)
_PROJECTED_HEADER_ORDER = (
    *_NATIVE_HEADER_ORDER[:-2],
    "source_anchor",
    "resolution",
    *_NATIVE_HEADER_ORDER[-2:],
)
_NATIVE_HEADER_KEYS = set(_NATIVE_HEADER_ORDER)
_PROJECTED_HEADER_KEYS = set(_PROJECTED_HEADER_ORDER)
_SOURCE_ANCHOR_ORDER = ("device_id", "events_id", "stream", "seq", "op_id", "state")
_RESOLUTION_ORDER = (
    "device_id",
    "events_id",
    "stream",
    "seq",
    "op_id",
    "state",
    "actor",
    "auth_ref",
    "time",
    "content_type",
    "content_length",
    "content_base64",
)
_PACKAGE_KEYS = {
    "schema",
    "package_ref",
    "device_id",
    "scope",
    "inventory",
    "records",
    "control_refs",
    "complete",
}
_INVENTORY_KEYS = {
    "inventory_ref",
    "device_id",
    "scope",
    "through_local_seq",
    "record_count",
    "total_page_bytes",
    "entries",
    "complete",
}
_INVENTORY_ENTRY_KEYS = {
    "device_id",
    "local_seq",
    "stream",
    "seq",
    "page_byte_length",
    "parent_refs",
}
_RECORD_KEYS = {
    "device_id",
    "local_seq",
    "stream",
    "seq",
    "op_id",
    "event_type",
    "page_schema",
    "event_class",
    "state",
    "external",
    "target_op_id",
    "parent_refs",
    "content_type",
    "content_bytes",
    "page_bytes",
    "page_byte_length",
}
_PARENT_KEYS = {"device_id", "local_seq", "stream", "seq"}
_CONTROL_KEYS = {"control_type", "control_ref", "binding"}
_BINDING_KEYS = {"device_id", "scope", "through_local_seq", "inventory_ref"}
_OPAQUE_REF_KEYS = {"copy_id", "source_id", "local_id"}


def projection_wiring_enabled(environ: Mapping[str, str] | None = None) -> bool:
    """Return whether the shared governance v0.4 wiring switch is explicitly on."""

    source = os.environ if environ is None else environ
    value = source.get(GOVERNANCE_V04_WIRING_ENV, "")
    return isinstance(value, str) and value.strip().lower() in _ENABLED_VALUES


committed_projection_enabled = projection_wiring_enabled
committed_projection_wiring_enabled = projection_wiring_enabled


def map_opaque_ref(ref: OpaqueRef) -> str:
    """Map one typed opaque ref to Team A's unambiguous string reference."""

    if type(ref) is not OpaqueRef:
        raise ProjectionError("invalid_ref_type", "ref must be OpaqueRef")
    return canonical_json_bytes(ref.to_dict()).decode("utf-8")


opaque_ref_to_string = map_opaque_ref


def _a_inventory_ref(package_ref: str) -> str:
    return f"inventory:{package_ref}"


class ProjectionExporter(Protocol):
    """Minimum landed Team A CCR v0.4 §2.1 exporter surface."""

    def export_event_package(
        self,
        device_id: str,
        through_local_seq: int,
        *,
        package_ref: str,
    ) -> Mapping[str, object] | object:
        """Return one complete effective COMMITTED v2 package."""


def _failure(reason_code: str, detail: str = "") -> ProjectionError:
    return ProjectionError(reason_code, detail)


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"non-finite JSON number: {value}")


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _field(value: object, name: str) -> object:
    if isinstance(value, Mapping):
        return value.get(name)
    return getattr(value, name, None)


def _mapping(value: object, keys: set[str], name: str) -> Mapping[str, object]:
    if isinstance(value, Mapping):
        selected = value
    elif is_dataclass(value) and not isinstance(value, type):
        selected = asdict(value)
    else:
        raise _failure("exporter_v2_result_required", f"{name} must be a mapping or dataclass")
    if set(selected) != keys:
        raise _failure("exporter_v2_field_mismatch", f"{name} fields are not aligned to CCR 2.1")
    return selected


def _sequence(value: object, name: str) -> tuple[object, ...]:
    if not isinstance(value, (tuple, list)):
        raise _failure("exporter_v2_field_mismatch", f"{name} must be a sequence")
    return tuple(value)


def _decode_base64(value: object, name: str) -> bytes:
    try:
        return decode_canonical_base64(value)  # type: ignore[arg-type]
    except (TypeError, ValueError) as exc:
        raise _failure("exporter_v2_field_mismatch", f"{name} is not canonical base64") from exc


def _opaque_ref(value: object, name: str) -> OpaqueRef:
    item = _mapping(value, _OPAQUE_REF_KEYS, name)
    try:
        return OpaqueRef(
            copy_id=item["copy_id"],
            source_id=item["source_id"],
            local_id=item["local_id"],
        )
    except (KeyError, TypeError, ContractError) as exc:
        raise _failure("exporter_v2_field_mismatch", f"{name} is invalid") from exc


def _coerce_parent(value: object) -> ParentRef:
    item = _mapping(value, _PARENT_KEYS, "parent_ref")
    try:
        return ParentRef(
            device_id=item["device_id"],
            local_seq=item["local_seq"],
            stream=item["stream"],
            seq=item["seq"],
        )
    except (KeyError, TypeError, ContractError) as exc:
        raise _failure("exporter_v2_field_mismatch", "invalid parent reference") from exc


def _validate_request(request: ProjectionExportRequest) -> None:
    if type(request) is not ProjectionExportRequest:
        raise _failure("invalid_request_type", "request must be ProjectionExportRequest")
    if type(request.package_ref) is not OpaqueRef or type(request.inventory_ref) is not OpaqueRef:
        raise _failure("invalid_ref_type", "package_ref and inventory_ref must be OpaqueRef")
    if (
        request.package_ref.copy_id != request.inventory_ref.copy_id
        or request.package_ref.source_id != request.inventory_ref.source_id
    ):
        raise _failure("ref_identity_mismatch", "package/inventory copy/source identity differs")
    if not isinstance(request.device_id, str) or not request.device_id.strip():
        raise _failure("device_mismatch", "device_id must be a non-empty string")
    if request.through_local_seq is None:
        raise _failure("projection_sequence_required", "through_local_seq is required by CCR 2.1")
    if (
        isinstance(request.through_local_seq, bool)
        or not isinstance(request.through_local_seq, int)
        or request.through_local_seq < 0
    ):
        raise _failure("projection_sequence_invalid", "through_local_seq must be non-negative")
    if not isinstance(request.control_refs, tuple):
        raise _failure("invalid_control_refs", "control_refs must be a tuple")
    for control in request.control_refs:
        if type(control) is not CheckpointControlRef:
            raise _failure("invalid_control_refs", "control_refs must contain CheckpointControlRef")
        if control.binding.device_id != request.device_id:
            raise _failure("control_binding_mismatch", "control device differs from request")
        if control.binding.inventory_ref != request.inventory_ref:
            raise _failure("control_binding_mismatch", "control inventory differs from request")
        if control.binding.through_local_seq != request.through_local_seq:
            raise _failure("control_binding_mismatch", "control boundary differs from request")


def _parse_inventory(
    value: object,
    request: ProjectionExportRequest,
    expected_inventory_ref: str,
) -> Inventory:
    item = _mapping(value, _INVENTORY_KEYS, "inventory")
    if item["inventory_ref"] != expected_inventory_ref:
        raise _failure("exporter_inventory_ref_mismatch", "inventory_ref is not derived from package_ref")
    entries: list[InventoryEntry] = []
    for raw_entry in _sequence(item["entries"], "inventory entries"):
        entry = _mapping(raw_entry, _INVENTORY_ENTRY_KEYS, "inventory entry")
        try:
            entries.append(
                InventoryEntry(
                    device_id=entry["device_id"],
                    local_seq=entry["local_seq"],
                    stream=entry["stream"],
                    seq=entry["seq"],
                    page_byte_length=entry["page_byte_length"],
                    parent_refs=tuple(
                        _coerce_parent(parent)
                        for parent in _sequence(entry["parent_refs"], "entry parent_refs")
                    ),
                )
            )
        except (KeyError, TypeError, ContractError) as exc:
            raise _failure("exporter_v2_field_mismatch", "invalid inventory entry") from exc
    try:
        return Inventory(
            inventory_ref=request.inventory_ref,
            device_id=item["device_id"],
            scope=item["scope"],
            through_local_seq=item["through_local_seq"],
            record_count=item["record_count"],
            total_page_bytes=item["total_page_bytes"],
            entries=tuple(entries),
            complete=item["complete"],
        )
    except (KeyError, TypeError, ContractError) as exc:
        raise _failure("exporter_v2_field_mismatch", "invalid inventory") from exc


def _parse_record(value: object) -> EventRecord:
    if not isinstance(value, Mapping) and not is_dataclass(value):
        raise _failure("exporter_v2_result_required", "record must be a mapping or dataclass")
    if isinstance(value, Mapping) and "event_type" not in value:
        raise _failure("exporter_event_type_required", "record event_type is required")
    if isinstance(value, Mapping) and "local_seq" not in value:
        raise _failure("exporter_local_seq_required", "record local_seq is required")
    if isinstance(value, Mapping) and "content_bytes" not in value:
        raise _failure("exporter_content_bytes_required", "record content_bytes is required")
    item = _mapping(value, _RECORD_KEYS, "record")
    if item["state"] == "UNKNOWN":
        raise _failure("unresolved_external_unknown", "exporter returned an UNKNOWN record")
    if item["state"] == "APPLYING":
        raise _failure("unresolved_external_operation", "exporter returned an APPLYING record")
    if item["target_op_id"] is not None:
        raise _failure("orphan_resolution", "resolution record cannot be a business record")
    op_id = item["op_id"]
    if isinstance(op_id, str) and "::external::" in op_id:
        state_suffix = op_id.rsplit("::external::", 1)[1]
        if state_suffix in {"UNKNOWN", "APPLYING", "COMMITTED", "ABORTED"}:
            raise _failure("orphan_resolution", "resolution op_id cannot masquerade as a business record")
    parents = tuple(
        _coerce_parent(parent)
        for parent in _sequence(item["parent_refs"], "record parent_refs")
    )
    if len(set(parents)) != len(parents):
        raise _failure("duplicate_parent_ref", "exporter returned duplicate parent references")
    try:
        return EventRecord(
            device_id=item["device_id"],
            local_seq=item["local_seq"],
            stream=item["stream"],
            seq=item["seq"],
            op_id=item["op_id"],
            event_type=item["event_type"],
            page_schema=item["page_schema"],
            event_class=item["event_class"],
            state=item["state"],
            external=item["external"],
            target_op_id=item["target_op_id"],
            parent_refs=parents,
            content_type=item["content_type"],
            content=item["content_bytes"],
            page_bytes=item["page_bytes"],
            page_byte_length=item["page_byte_length"],
        )
    except (KeyError, TypeError, ContractError) as exc:
        raise _failure("exporter_v2_field_mismatch", "invalid event record") from exc


def _parse_control(
    value: object,
    request: ProjectionExportRequest,
    expected_inventory_ref: str,
) -> CheckpointControlRef:
    item = _mapping(value, _CONTROL_KEYS, "control_ref")
    if item["control_type"] != "checkpoint":
        raise _failure("unsupported_control_type", str(item["control_type"]))
    binding = _mapping(item["binding"], _BINDING_KEYS, "control binding")
    if (
        binding["device_id"] != request.device_id
        or binding["scope"] != "effective_committed_projection_v1"
        or binding["through_local_seq"] != request.through_local_seq
    ):
        raise _failure("control_binding_mismatch", "control binding differs from package")
    stored_inventory = _opaque_ref(binding["inventory_ref"], "binding inventory_ref")
    if (
        stored_inventory.copy_id != request.inventory_ref.copy_id
        or stored_inventory.source_id != request.inventory_ref.source_id
        or stored_inventory.local_id != expected_inventory_ref
    ):
        raise _failure("exporter_inventory_ref_mismatch", "control inventory_ref is not package-derived")
    try:
        return CheckpointControlRef(
            control_type="checkpoint",
            control_ref=_opaque_ref(item["control_ref"], "control_ref"),
            binding=CheckpointBinding(
                device_id=binding["device_id"],
                scope=binding["scope"],
                through_local_seq=binding["through_local_seq"],
                inventory_ref=request.inventory_ref,
            ),
        )
    except (KeyError, TypeError, ContractError) as exc:
        raise _failure("exporter_v2_field_mismatch", "invalid control reference") from exc


def _parse_package(value: object, request: ProjectionExportRequest) -> EventPackage:
    if not isinstance(value, Mapping) and not is_dataclass(value):
        schema = _field(value, "schema")
        if schema != PACKAGE_SCHEMA:
            raise _failure("exporter_v2_schema_required", "exporter did not return an i2-event-package/v2")
        raise _failure("exporter_v2_result_required", "exporter result must be a mapping or dataclass")
    item = _mapping(value, _PACKAGE_KEYS, "package")
    if item["schema"] != PACKAGE_SCHEMA:
        raise _failure("exporter_v2_schema_required", "exporter did not return an i2-event-package/v2")
    expected_package_ref = map_opaque_ref(request.package_ref)
    if item["package_ref"] != expected_package_ref:
        raise _failure("exporter_ref_mismatch", "exporter package_ref differs from request")
    expected_inventory_ref = _a_inventory_ref(expected_package_ref)
    inventory = _parse_inventory(item["inventory"], request, expected_inventory_ref)
    if inventory.through_local_seq != request.through_local_seq:
        raise _failure("projection_sequence_invalid", "exporter boundary differs from request")
    records = tuple(_parse_record(record) for record in _sequence(item["records"], "records"))
    controls = tuple(
        _parse_control(control, request, expected_inventory_ref)
        for control in _sequence(item["control_refs"], "control_refs")
    )
    if len(set(controls)) != len(controls):
        raise _failure("control_binding_mismatch", "exporter returned duplicate control refs")
    for expected in request.control_refs:
        if expected not in controls:
            raise _failure("control_binding_mismatch", "requested control ref was not read from the ledger")
    try:
        package = EventPackage(
            schema_version=PACKAGE_SCHEMA,
            package_ref=request.package_ref,
            device_id=item["device_id"],
            scope=item["scope"],
            through_local_seq=inventory.through_local_seq,
            inventory=inventory,
            control_refs=controls,
            records=records,
            complete=item["complete"],
        )
    except (KeyError, TypeError, ContractError) as exc:
        raise _failure("exporter_v2_field_mismatch", "invalid event package") from exc
    if package.device_id != request.device_id:
        raise _failure("device_mismatch", "exporter package device differs from request")
    return package


def _page_header(record: EventRecord) -> tuple[dict[str, object], bytes]:
    expected_magic = _PROJECTED_MAGIC if record.page_schema == PROJECTED_PAGE_SCHEMA else _NATIVE_MAGIC
    raw = record.page_bytes
    minimum = len(expected_magic) + _HEADER_LENGTH.size
    if len(raw) < minimum or not raw.startswith(expected_magic):
        raise _failure("exporter_page_schema_mismatch", "page magic does not match page_schema")
    header_start = len(expected_magic) + _HEADER_LENGTH.size
    header_length = _HEADER_LENGTH.unpack(raw[len(expected_magic):header_start])[0]
    header_end = header_start + header_length
    if header_end > len(raw):
        raise _failure("exporter_page_incomplete", "page header is truncated")
    header_bytes = raw[header_start:header_end]
    required = _PROJECTED_HEADER_KEYS if record.page_schema == PROJECTED_PAGE_SCHEMA else _NATIVE_HEADER_KEYS
    expected_order = _PROJECTED_HEADER_ORDER if record.page_schema == PROJECTED_PAGE_SCHEMA else _NATIVE_HEADER_ORDER
    try:
        header = strict_json_object(header_bytes, required=required)
    except (TypeError, ValueError) as exc:
        raise _failure("exporter_v2_field_mismatch", "page header is not strict v2 JSON") from exc
    if tuple(header) != expected_order:
        raise _failure("exporter_page_noncanonical", "page header fields are not in canonical order")
    try:
        canonical_header = canonical_json_bytes(header)
    except (TypeError, ValueError) as exc:
        raise _failure("exporter_v2_field_mismatch", "page header is not canonical JSON") from exc
    if canonical_header != header_bytes:
        raise _failure("exporter_page_noncanonical", "page header is not canonical JSON")
    if header["state"] == "UNKNOWN":
        raise _failure("unresolved_external_unknown", "page header is UNKNOWN")
    if header["state"] == "APPLYING":
        raise _failure("unresolved_external_operation", "page header is APPLYING")
    payload = raw[header_end:]
    if payload != record.content or header["content_length"] != len(record.content):
        raise _failure("exporter_page_content_mismatch", "page content differs from record content_bytes")
    expected_common = {
        "schema_version": record.page_schema,
        "device_id": record.device_id,
        "local_seq": record.local_seq,
        "stream": record.stream,
        "seq": record.seq,
        "op_id": record.op_id,
        "event_type": record.event_type,
        "event_class": record.event_class,
        "state": record.state,
        "external": record.external,
        "target_op_id": record.target_op_id,
        "content_type": record.content_type,
        "content_length": len(record.content),
        "parents": [parent.to_dict() for parent in record.parent_refs],
    }
    for name, expected in expected_common.items():
        if header[name] != expected:
            raise _failure("exporter_page_field_mismatch", f"page header {name} differs from record")
    try:
        page = CommittedPage(
            schema_version=header["schema_version"],
            device_id=header["device_id"],
            local_seq=header["local_seq"],
            stream=header["stream"],
            seq=header["seq"],
            op_id=header["op_id"],
            event_type=header["event_type"],
            actor=header["actor"],
            event_class=header["event_class"],
            auth_ref=header["auth_ref"],
            expected_version=header["expected_version"],
            parents=tuple(_coerce_parent(parent) for parent in header["parents"]),
            time=header["time"],
            object_key=header["object_key"],
            state=header["state"],
            external=header["external"],
            target_op_id=header["target_op_id"],
            source_anchor=(
                SourceAnchor(
                    device_id=header["source_anchor"]["device_id"],
                    events_id=header["source_anchor"]["events_id"],
                    stream=header["source_anchor"]["stream"],
                    seq=header["source_anchor"]["seq"],
                    op_id=header["source_anchor"]["op_id"],
                    state=header["source_anchor"]["state"],
                )
                if record.page_schema == PROJECTED_PAGE_SCHEMA
                else None
            ),
            resolution=(
                ResolutionEvidence(
                    device_id=header["resolution"]["device_id"],
                    events_id=header["resolution"]["events_id"],
                    stream=header["resolution"]["stream"],
                    seq=header["resolution"]["seq"],
                    op_id=header["resolution"]["op_id"],
                    state=header["resolution"]["state"],
                    actor=header["resolution"]["actor"],
                    auth_ref=header["resolution"]["auth_ref"],
                    time=header["resolution"]["time"],
                    content_type=header["resolution"]["content_type"],
                    content_length=header["resolution"]["content_length"],
                    content_base64=header["resolution"]["content_base64"],
                )
                if record.page_schema == PROJECTED_PAGE_SCHEMA
                else None
            ),
            content_type=header["content_type"],
            content=payload,
        )
    except (KeyError, TypeError, ContractError) as exc:
        raise _failure("exporter_v2_field_mismatch", "page header is not a valid v2 page") from exc
    if page.page_bytes != raw:
        raise _failure("exporter_page_noncanonical", "page bytes do not match the canonical v2 frame")
    return header, payload


def _projected_evidence(record: EventRecord, header: Mapping[str, object]) -> tuple[SourceAnchor, ResolutionEvidence]:
    source_raw = header["source_anchor"]
    resolution_raw = header["resolution"]
    if not isinstance(source_raw, Mapping) or not isinstance(resolution_raw, Mapping):
        raise _failure("invalid_resolution_binding", "projected evidence must be objects")
    if set(source_raw) != set(_SOURCE_ANCHOR_ORDER) or tuple(source_raw) != _SOURCE_ANCHOR_ORDER:
        raise _failure("invalid_resolution_binding", "source anchor fields are not aligned to v2")
    if set(resolution_raw) != set(_RESOLUTION_ORDER) or tuple(resolution_raw) != _RESOLUTION_ORDER:
        raise _failure("invalid_resolution_binding", "resolution fields are not aligned to v2")
    try:
        source = SourceAnchor(
            device_id=source_raw["device_id"],
            events_id=source_raw["events_id"],
            stream=source_raw["stream"],
            seq=source_raw["seq"],
            op_id=source_raw["op_id"],
            state=source_raw["state"],
        )
        resolution = ResolutionEvidence(
            device_id=resolution_raw["device_id"],
            events_id=resolution_raw["events_id"],
            stream=resolution_raw["stream"],
            seq=resolution_raw["seq"],
            op_id=resolution_raw["op_id"],
            state=resolution_raw["state"],
            actor=resolution_raw["actor"],
            auth_ref=resolution_raw["auth_ref"],
            time=resolution_raw["time"],
            content_type=resolution_raw["content_type"],
            content_length=resolution_raw["content_length"],
            content_base64=resolution_raw["content_base64"],
        )
    except (KeyError, TypeError, ContractError) as exc:
        raise _failure("invalid_resolution_binding", "projected evidence is malformed") from exc
    if (
        source.device_id != record.device_id
        or resolution.device_id != record.device_id
        or source.op_id != record.op_id
        or source.stream != record.stream
        or source.seq != record.seq
    ):
        raise _failure("orphan_resolution", "projected evidence has no matching source record")
    if resolution.stream != source.stream or resolution.seq <= source.seq:
        raise _failure("invalid_resolution_order", "resolution must follow its source in the same stream")
    if resolution.op_id == record.op_id:
        raise _failure("invalid_resolution_binding", "resolution cannot masquerade as its source")
    if resolution.content_type != "json":
        raise _failure("invalid_resolution_binding", "resolution content_type must be json")
    try:
        payload = json.loads(
            _decode_base64(resolution.content_base64, "resolution content_base64").decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_constant=_reject_json_constant,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise _failure("invalid_resolution_binding", "resolution content is not strict JSON") from exc
    if not isinstance(payload, dict):
        raise _failure("invalid_resolution_binding", "resolution content must be an object")
    if payload.get("external_resolution") != "COMMITTED" or payload.get("target_op_id") != record.op_id:
        raise _failure("invalid_resolution_binding", "resolution payload does not commit the source")
    return source, resolution


def _validate_pages(package: EventPackage) -> None:
    business_ids: set[tuple[str, int]] = set()
    business_op_ids: set[str] = set()
    source_ids: set[tuple[str, int]] = set()
    resolutions: list[tuple[tuple[str, str, int], str]] = []
    for record in package.records:
        identity = (record.stream, record.seq)
        if identity in business_ids or record.op_id in business_op_ids:
            raise _failure("duplicate_business_identity", "exporter returned duplicate stream/seq or op_id")
        business_ids.add(identity)
        business_op_ids.add(record.op_id)
        header, _payload = _page_header(record)
        if record.page_schema == PROJECTED_PAGE_SCHEMA:
            source, resolution = _projected_evidence(record, header)
            source_id = (source.device_id, source.events_id)
            if source_id in source_ids:
                raise _failure("projection_anchor_mismatch", "duplicate projected source anchor")
            source_ids.add(source_id)
            resolutions.append(((resolution.device_id, resolution.stream, resolution.seq), resolution.op_id))
    for identity, op_id in resolutions:
        if identity in business_ids or op_id in business_op_ids:
            raise _failure("orphan_resolution", "resolution evidence overlaps a business record")


class CommittedProjectionSourceAdapter:
    """Adapt the landed Team A §2.1 exporter to ``CommittedProjectionSource``."""

    def __init__(self, exporter: ProjectionExporter) -> None:
        if exporter is None or not callable(getattr(exporter, "export_event_package", None)):
            raise _failure("exporter_required", "a callable CCR 2.1 exporter is required")
        self.exporter = exporter

    def export_package(self, request: ProjectionExportRequest) -> EventPackage:
        """Export one package, rejecting every unresolved or misaligned result."""

        _validate_request(request)
        try:
            raw = self.exporter.export_event_package(
                request.device_id,
                request.through_local_seq,
                package_ref=map_opaque_ref(request.package_ref),
            )
        except ProjectionError:
            raise
        except TypeError as exc:
            raise _failure("exporter_v2_interface_required", "exporter does not accept the CCR 2.1 request") from exc
        except Exception as exc:
            raise _failure("exporter_failed", "exporter failed") from exc
        package = _parse_package(raw, request)
        _validate_pages(package)
        return package


CommittedProjectionAdapter = CommittedProjectionSourceAdapter


def build_committed_projection_source(
    exporter: ProjectionExporter | None,
    *,
    enabled: bool | None = None,
    environ: Mapping[str, str] | None = None,
) -> CommittedProjectionSourceAdapter | None:
    """Build the adapter only when the shared switch is explicitly on."""

    selected = projection_wiring_enabled(environ) if enabled is None else enabled
    if not isinstance(selected, bool):
        raise _failure("invalid_switch", "enabled must be a bool")
    if not selected:
        return None
    if exporter is None:
        raise _failure("exporter_required", "projection wiring requires Team A's CCR 2.1 exporter")
    return CommittedProjectionSourceAdapter(exporter)


build_committed_projection_adapter = build_committed_projection_source


__all__ = [
    "GOVERNANCE_V04_WIRING_ENV",
    "COMMITTED_PROJECTION_ENV",
    "COMMITTED_PROJECTION_WIRING_ENV",
    "PROJECTION_WIRING_ENV",
    "CheckpointBinding",
    "CommittedProjectionAdapter",
    "CommittedProjectionSourceAdapter",
    "ProjectionExporter",
    "build_committed_projection_adapter",
    "build_committed_projection_source",
    "committed_projection_enabled",
    "committed_projection_wiring_enabled",
    "map_opaque_ref",
    "opaque_ref_to_string",
    "projection_wiring_enabled",
]

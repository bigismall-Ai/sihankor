#!/usr/bin/env python3
"""Deterministically generate the 80 closed v009 object schemas and draft manifest.

Authority: S1-FIN-ADDENDUM-010-FINAL-SCHEMA-ANNEX-ZCODE-001.md
SHA-256: 55ac1d8729264470f13fed9c041a4049184d43c55790a48d72065080e64f0ba7

Only objects/ and schema_bundle_manifest.json are generated.  B1, mappings and
sidecar directories are intentionally out of scope for this generator.
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parent
OBJECTS = ROOT / "objects"
MANIFEST = ROOT / "schema_bundle_manifest.json"
SCHEMA_VERSION = "v009"
SCHEMA_ID = "s1-fin-gate"

OBJECT_IDS = [
    "gate_record",
    "row",
    "row_evidence_binding",
    "evidence_set",
    "gate_receipt_set",
    "receipt_envelope",
    "row_review_payload",
    "row_validation_payload",
    "gate_review_payload",
    "gate_validation_payload",
    "na_acceptance_payload",
    "na_record",
    "review_artifact",
    "review_entry",
    "primary_external_binding",
    "external_binding",
    "registry_root",
    "registry_root_envelope",
    "validator_root",
    "evidence_registry_entry",
    "evidence_alias",
    "assertion_catalog_entry",
    "predicate_registry_entry",
    "validator_registry_entry",
    "authority_registry_entry",
    "authority_resolution",
    "external_grant",
    "clock_policy",
    "bootstrap_identity",
    "bootstrap_allowlist",
    "ruleset_manifest",
    "r25_attestation",
    "r25_event_record",
    "pre_reread_head_check",
    "reread_record",
    "freeze_record",
    "sentinel_field_map",
    "custody_snapshot",
    "validator_snapshot",
    "dual_snapshot_binding",
    "directory_fd_identity",
    "dirfd_chain_element",
    "mount_chain",
    "mount_transition_event",
    "cross_plane_message",
    "sidecar_projection",
    "sidecar_record",
    "schema_lint_receipt",
    "final_gate_record",
    "w10_w11_mapping",
    "tuple_schema_registry",
    "schema_supersession_record",
    "freeze_root_baseline",
    "closed_object_inventory",
    "sidecar_projection_record",
    "b1_summary_record",
    "b1_id_mapping",
    "custody_inventory_member",
    "supplement_record",
    "ancestor_ordered_tuple",
    "recovery_record",
    "typed_tuple",
    "governance_target_binding",
    "schema_bundle",
    "snapshot_binding",
    "review_ref",
    "row_review_receipt",
    "row_validation_receipt",
    "gate_review_receipt",
    "gate_validation_receipt",
    "na_receipt",
    "supersession_edge",
    "conflict_record",
    "sidecar_field_projection",
    "b1_record_common",
    "supplement_graph",
    "opaque_handle",
    "custody_support_edge",
    "projection_collector_binding",
    "b1_nested_payload",
]

assert len(OBJECT_IDS) == 80
assert len(set(OBJECT_IDS)) == 80


def clone(value: Any) -> Any:
    return copy.deepcopy(value)


def string(*, enum: Iterable[Any] | None = None, nullable: bool = False,
           pattern: str | None = None, min_length: int | None = None,
           format: str | None = None, const: Any = None) -> dict[str, Any]:
    result: dict[str, Any] = {"type": ["string", "null"] if nullable else "string"}
    if enum is not None:
        result["enum"] = list(enum)
    if pattern is not None:
        result["pattern"] = pattern
    if min_length is not None:
        result["minLength"] = min_length
    if format is not None:
        result["format"] = format
    if const is not None:
        result["const"] = const
    return result


def integer(*, nullable: bool = False, minimum: int | None = None,
            const: int | None = None) -> dict[str, Any]:
    result: dict[str, Any] = {"type": ["integer", "null"] if nullable else "integer"}
    if minimum is not None:
        result["minimum"] = minimum
    if const is not None:
        result["const"] = const
    return result


def number(*, nullable: bool = False) -> dict[str, Any]:
    return {"type": ["number", "null"] if nullable else "number"}


def boolean(*, const: bool | None = None) -> dict[str, Any]:
    result: dict[str, Any] = {"type": "boolean"}
    if const is not None:
        result["const"] = const
    return result


def array(*, items: dict[str, Any], min_items: int | None = None,
          max_items: int | None = None, unique: bool = False) -> dict[str, Any]:
    result: dict[str, Any] = {"type": "array", "items": clone(items)}
    if min_items is not None:
        result["minItems"] = min_items
    if max_items is not None:
        result["maxItems"] = max_items
    if unique:
        result["uniqueItems"] = True
    return result


def closed_object(properties: dict[str, Any], required: Iterable[str] | None = None) -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "unevaluatedProperties": False,
        "properties": clone(properties),
        "required": sorted(required if required is not None else properties.keys()),
    }


def top_schema(name: str, description: str, properties: dict[str, Any],
               required: Iterable[str] | None = None, source: str | None = None) -> dict[str, Any]:
    result = closed_object(properties, required)
    result.update({
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": f"urn:sihankor:{SCHEMA_ID}:{SCHEMA_VERSION}:{name}",
        "title": name,
        "description": description,
        "x-source": source or (
            "Addendum010 exact object ID; fields derived from Addendum009/010 and "
            "inherited Addendum005-008 rules. Fields not explicitly fixed by those "
            "documents use a minimal closed set pending specialized-owner review."
        ),
    })
    if name in OBJECT_IDS[60:80]:
        result["x-discriminator"] = name
    return result


ID = string(min_length=1)
SHA = string(pattern=r"^[0-9a-f]{64}$")
TIMESTAMP = string(format="date-time")
JSON_POINTER = string(pattern=r"^(/.*)?$")
POSIX_PATH = string(pattern=r"^(?!/)(?!.*(?:^|/)\.\.(?:/|$)).*$")

FILE_IDENTITY = closed_object({
    "device_id": string(min_length=1),
    "inode": integer(minimum=0),
    "mode": integer(minimum=0),
    "size_bytes": integer(minimum=0),
    "mtime_ns": integer(minimum=0),
    "ctime_ns": integer(minimum=0),
    "nlink": integer(minimum=0),
})

ROOT_TUPLE = closed_object({
    "registry_id": ID,
    "root_id": ID,
    "head_sequence": integer(minimum=0),
    "snapshot_handle": ID,
    "file_identity": clone(FILE_IDENTITY),
})

REGISTRY_ROOT_ENVELOPE = closed_object({
    "authority_root_tuple": clone(ROOT_TUPLE),
    "validator_root_tuple": clone(ROOT_TUPLE),
    "evidence_root_tuple": clone(ROOT_TUPLE),
    "ruleset_root_tuple": clone(ROOT_TUPLE),
    "gate_window_id": ID,
})

STREAM_COUNTS = closed_object({
    "gate": integer(minimum=0),
    "lease": integer(minimum=0),
    "taskbook-runs": integer(minimum=0),
})

TARGET = closed_object({
    "plane": string(enum=["AUTHORITY", "ZERO_CRYPTO_TARGET"]),
    "artifact_type": ID,
    "artifact_id": ID,
    "b1_id": string(nullable=True),
})

RECEIPT_STATUS = string(enum=["ISSUED", "CONSUMED", "REJECTED", "SUPERSEDED", "EXPIRED", "REVOKED"])
ROW_STATUS = string(enum=["PASS", "FAIL", "UNKNOWN", "BLOCKED"])
LIFECYCLE = string(enum=["CREATED", "VERIFIED", "SEALED", "RECOVERABLE", "INVALID"])

SCHEMAS: dict[str, dict[str, Any]] = {}


def add(name: str, description: str, properties: dict[str, Any],
        required: Iterable[str] | None = None, source: str | None = None) -> None:
    if name in SCHEMAS:
        raise ValueError(f"duplicate schema id: {name}")
    schema = top_schema(name, description, properties, required, source)
    schema["x-discriminator"] = "receipt_type" if "receipt_type" in properties else "object_type"
    SCHEMAS[name] = schema


add("gate_record", "Top-level S1/FIN gate record.", {
    "gate_record_id": ID,
    "schema_id": string(const=SCHEMA_ID),
    "schema_version": string(const=SCHEMA_VERSION),
    "gate_window_id": ID,
    "status": ROW_STATUS,
    "rows": array(items=closed_object({"row_id": ID}), min_items=27, max_items=27),
    "row_count": integer(const=27),
    "gate_receipt_set_handle": ID,
    "freeze_handle": string(nullable=True),
    "created_at": TIMESTAMP,
    "authority_ref": ID,
})

add("row", "One canonical gate row with independent evidence and receipt bindings.", {
    "row_id": string(enum=[f"R{i:02d}" for i in range(1, 26)] + ["R10A", "R13A"]),
    "status": ROW_STATUS,
    "evidence_ref": ID,
    "sha256": SHA,
    "na_allowed": boolean(const=False),
    "evidence_id": ID,
    "supports_row_ids": array(items=string(enum=[f"R{i:02d}" for i in range(1, 26)] + ["R10A", "R13A"]), min_items=1, unique=True),
    "row_specific_assertion_id": ID,
    "evidence_role": ID,
    "required_evidence_ids": array(items=ID, min_items=1, unique=True),
    "primary_evidence_id": ID,
    "review_receipt_id": ID,
    "validation_receipt_id": ID,
    "na_receipt_ids": array(items=ID, unique=True),
})

add("row_evidence_binding", "Immutable binding of one row to its evidence set and snapshot.", {
    "row_evidence_binding_id": ID,
    "row_id": ID,
    "evidence_set_id": ID,
    "evidence_set_sequence": integer(minimum=0),
    "primary_evidence_id": ID,
    "required_evidence_ids": array(items=ID, min_items=1, unique=True),
    "snapshot_handle": ID,
    "external_binding_ref": ID,
    "external_binding_status": string(enum=["VALID", "INVALID", "UNKNOWN"]),
    "external_binding_registry_sequence": integer(minimum=0),
    "gate_window_id": ID,
})

add("evidence_set", "Immutable evidence-set identity.", {
    "evidence_set_id": ID,
    "evidence_set_sequence": integer(minimum=0),
    "evidence_ids": array(items=ID, min_items=1, unique=True),
    "snapshot_handle": ID,
    "gate_window_id": ID,
    "status": string(enum=["ACTIVE", "SUPERSEDED", "INVALID"]),
})

add("gate_receipt_set", "Immutable aggregate of row review and validation receipts.", {
    "gate_receipt_set_id": ID,
    "gate_receipt_set_handle": ID,
    "content_handle": ID,
    "row_review_receipt_ids": array(items=ID, min_items=27, max_items=27, unique=True),
    "row_validation_receipt_ids": array(items=ID, min_items=27, max_items=27, unique=True),
    "reviewed_row_id_set_handle": ID,
    "gate_window_id": ID,
    "status": string(enum=["ACTIVE", "SUPERSEDED", "INVALID"]),
})

add("receipt_envelope", "Common v009 receipt envelope.", {
    "receipt_id": ID,
    "receipt_type": string(enum=["ROW_REVIEW", "ROW_VALIDATION", "GATE_REVIEW", "GATE_VALIDATION", "NA_ACCEPTANCE"]),
    "tuple_schema_id": string(const=SCHEMA_ID),
    "tuple_schema_version": string(const=SCHEMA_VERSION),
    "receipt_status": string(const="CONSUMED"),
    "operation_id": ID,
    "target": ID,
    "action": ID,
    "gate_window_id": ID,
    "validator_snapshot_handle": ID,
    "custody_snapshot_handle": ID,
    "dual_snapshot_binding_handle": ID,
    "ruleset_governance_sha256": SHA,
    "authority_registry_id": ID,
    "authority_registry_sequence": integer(minimum=0),
    "authority_registry_root_handle": ID,
    "validator_registry_root_handle": ID,
    "evidence_registry_root_handle": ID,
    "ruleset_registry_root_handle": ID,
    "external_authorization_ref": ID,
    "external_consumption_ref": ID,
    "consumed_at": TIMESTAMP,
    "receipt_content_handle": ID,
})

add("row_review_payload", "Exact ROW_REVIEW payload.", {
    "row_id": ID,
    "assertion_id": ID,
    "row_evidence_binding_id": ID,
    "evidence_set_id": ID,
    "evidence_set_sequence": integer(minimum=0),
    "primary_evidence_id": ID,
    "external_binding_ref": ID,
    "external_binding_registry_sequence": integer(minimum=0),
    "reviewer_authority_entry_id": ID,
    "reviewer_subject_id": ID,
    "review_ref": ID,
    "review_content_handle": ID,
    "review_registry_entry_id": ID,
    "review_registry_root_handle": ID,
    "review_registry_sequence": integer(minimum=0),
    "review_entry_status": string(const="IMMUTABLE"),
    "governance_review_sha256": SHA,
    "review_supports_row_ids": array(items=ID, min_items=1, unique=True),
    "reviewed_at": TIMESTAMP,
})

add("row_validation_payload", "Exact ROW_VALIDATION payload.", {
    "row_id": ID,
    "assertion_id": ID,
    "row_evidence_binding_id": ID,
    "evidence_set_id": ID,
    "evidence_set_sequence": integer(minimum=0),
    "primary_evidence_id": ID,
    "external_binding_ref": ID,
    "external_binding_registry_sequence": integer(minimum=0),
    "validator_id": ID,
    "validator_version": ID,
    "validator_snapshot_handle": ID,
    "validator_file_identity": clone(FILE_IDENTITY),
    "validator_registry_sequence": integer(minimum=0),
    "validation_result": ROW_STATUS,
    "validated_at": TIMESTAMP,
})

add("gate_review_payload", "Exact GATE_REVIEW payload including immutable review entry.", {
    "gate_receipt_set_id": ID,
    "gate_receipt_set_handle": ID,
    "reviewed_row_id_set_handle": ID,
    "reviewer_authority_entry_id": ID,
    "reviewed_at": TIMESTAMP,
    "gate_review_ref": ID,
    "gate_review_registry_entry_id": ID,
    "gate_review_registry_root_handle": ID,
    "gate_review_entry_status": string(const="IMMUTABLE"),
    "governance_gate_review_sha256": SHA,
})

add("gate_validation_payload", "Exact GATE_VALIDATION payload.", {
    "gate_receipt_set_id": ID,
    "gate_receipt_set_handle": ID,
    "validator_id": ID,
    "validator_version": ID,
    "validator_snapshot_handle": ID,
    "validator_file_identity": clone(FILE_IDENTITY),
    "validator_registry_sequence": integer(minimum=0),
    "validation_result": ROW_STATUS,
    "validated_at": TIMESTAMP,
})

add("na_acceptance_payload", "Exact NA_ACCEPTANCE payload; no na_receipt_id alias.", {
    "row_id": ID,
    "assertion_id": ID,
    "row_evidence_binding_id": ID,
    "evidence_set_id": ID,
    "primary_evidence_id": ID,
    "external_binding_ref": ID,
    "external_binding_registry_sequence": integer(minimum=0),
    "na_field_path": JSON_POINTER,
    "predicate_id": ID,
    "predicate_na_dependency_set_handle": ID,
    "na_allowlist_ref": ID,
    "na_allowlist_root_handle": ID,
    "na_allowlist_snapshot_handle": ID,
    "allowlist_registry_sequence": integer(minimum=0),
    "submitter_authority_entry_id": ID,
    "acceptor_authority_entry_id": ID,
    "executor_authority_entry_id": ID,
    "row_reviewer_authority_entry_id": ID,
    "accepted_at": TIMESTAMP,
})

add("na_record", "Nested N/A declaration and acceptance record.", {
    "na_record_id": ID,
    "row_id": ID,
    "na_field_path": JSON_POINTER,
    "na_receipt_id": ID,
    "status": string(enum=["ACCEPTED", "REJECTED", "INVALID", "UNACCEPTED"]),
    "reason_code": ID,
    "mechanical_basis_ref": ID,
    "mechanical_basis_sha256": SHA,
    "independent_reviewer": ID,
    "independent_review_session_id": ID,
    "independent_review_result": string(enum=["ACCEPTED", "REJECTED"]),
    "independent_review_ref": ID,
    "independent_review_sha256": SHA,
})

add("review_artifact", "Immutable review artifact content identity.", {
    "review_ref": ID,
    "review_content_handle": ID,
    "governance_review_sha256": SHA,
    "row_id": ID,
    "assertion_id": ID,
    "row_evidence_binding_id": ID,
    "reviewer_authority_entry_id": ID,
    "snapshot_handle": ID,
    "gate_window_id": ID,
    "registry_sequence": integer(minimum=0),
    "status": string(const="IMMUTABLE"),
})

add("review_entry", "Registry entry for an immutable review artifact.", {
    "review_registry_entry_id": ID,
    "review_ref": ID,
    "review_content_handle": ID,
    "review_registry_root_handle": ID,
    "review_registry_sequence": integer(minimum=0),
    "review_entry_status": string(const="IMMUTABLE"),
    "governance_review_sha256": SHA,
    "supports_row_ids": array(items=ID, min_items=1, unique=True),
    "review_row_id": ID,
    "review_assertion_id": ID,
    "review_row_evidence_binding_id": ID,
    "review_snapshot_handle": ID,
    "review_gate_window_id": ID,
    "review_external_authorization_ref": ID,
})

add("primary_external_binding", "Primary evidence and external binding applicability record.", {
    "row_evidence_binding_id": ID,
    "evidence_set_id": ID,
    "primary_evidence_id": ID,
    "external_binding_ref": ID,
    "external_binding_registry_sequence": integer(minimum=0),
    "snapshot_handle": ID,
    "gate_window_id": ID,
    "status": string(enum=["VALID", "INVALID", "UNKNOWN"]),
})

add("external_binding", "External immutable binding resolution.", {
    "external_binding_ref": ID,
    "row_evidence_binding_id": ID,
    "evidence_set_id": ID,
    "evidence_set_sequence": integer(minimum=0),
    "snapshot_handle": ID,
    "gate_window_id": ID,
    "registry_sequence": integer(minimum=0),
    "status": string(enum=["VALID", "INVALID", "UNKNOWN"]),
})

add("registry_root", "Five-tuple registry root resolution.", {
    "registry_id": ID,
    "root_id": ID,
    "head_sequence": integer(minimum=0),
    "snapshot_handle": ID,
    "file_identity": clone(FILE_IDENTITY),
    "role": string(enum=["AUTHORITY", "VALIDATOR", "EVIDENCE", "RULESET"]),
})

add("registry_root_envelope", "Four-root envelope.", {
    "authority_registry_root": clone(ROOT_TUPLE),
    "validator_registry_root": clone(ROOT_TUPLE),
    "evidence_registry_root": clone(ROOT_TUPLE),
    "ruleset_registry_root": clone(ROOT_TUPLE),
    "gate_window_id": ID,
})

add("validator_root", "Read-only validator identity root.", {
    "validator_id": ID,
    "validator_version": ID,
    "validator_snapshot_handle": ID,
    "validator_file_identity": clone(FILE_IDENTITY),
    "validator_registry_sequence": integer(minimum=0),
    "validator_mode": string(const="READ_ONLY"),
    "validator_scan_scope": string(const="OUTSIDE_Z7_TARGET"),
    "status": string(enum=["ACTIVE", "SUPERSEDED", "REVOKED", "EXPIRED"]),
})

add("evidence_registry_entry", "Evidence registry entry.", {
    "evidence_id": ID,
    "evidence_root_id": ID,
    "evidence_ref": ID,
    "sha256": SHA,
    "evidence_role": ID,
    "artifact_kind": ID,
    "supports_row_ids": array(items=ID, unique=True),
    "evidence_authority_entry_id": ID,
    "evidence_registry_sequence": integer(minimum=0),
    "evidence_status": string(enum=["ACTIVE", "SUPERSEDED", "INVALID"]),
    "evidence_scope": ID,
})

add("evidence_alias", "Alias to one canonical evidence identity.", {
    "alias_id": ID,
    "canonical_evidence_id": ID,
    "alias_path": POSIX_PATH,
    "alias_file_identity": clone(FILE_IDENTITY),
    "status": string(enum=["ACTIVE", "SUPERSEDED", "INVALID"]),
})

add("assertion_catalog_entry", "Row-specific assertion catalog entry.", {
    "row_specific_assertion_id": ID,
    "row_id": ID,
    "predicate_id": ID,
    "parameter_hash": SHA,
    "assertion_rule_ref": ID,
    "assertion_rule_sha256": SHA,
    "required_evidence_ids": array(items=ID, min_items=1, unique=True),
    "forbidden_na_paths": array(items=JSON_POINTER, unique=True),
})

add("predicate_registry_entry", "Predicate registry entry.", {
    "predicate_id": ID,
    "predicate_version": ID,
    "rule_ref": ID,
    "rule_sha256": SHA,
    "na_dependency_set_handle": string(nullable=True),
    "status": string(enum=["ACTIVE", "SUPERSEDED", "INVALID"]),
})

add("validator_registry_entry", "Validator registry entry.", {
    "validator_id": ID,
    "validator_version": ID,
    "validator_sha256": SHA,
    "ruleset_sha256": SHA,
    "authority_entry_id": ID,
    "status": string(enum=["ACTIVE", "SUPERSEDED", "REVOKED", "EXPIRED"]),
})

add("authority_registry_entry", "Authority subject, role and scope entry.", {
    "authority_entry_id": ID,
    "subject_id": ID,
    "role": ID,
    "scope": ID,
    "status": string(enum=["ACTIVE", "REVOKED", "EXPIRED"]),
    "valid_from": TIMESTAMP,
    "valid_until": TIMESTAMP,
    "registry_sequence": integer(minimum=0),
})

add("authority_resolution", "External authority resolution result.", {
    "authority_registry_id": ID,
    "registry_sequence": integer(minimum=0),
    "snapshot_handle": ID,
    "resolution_ref": ID,
    "resolution_status": string(enum=["VALID", "UNKNOWN", "EXPIRED", "REVOKED"]),
    "resolved_role": ID,
    "resolved_scope": ID,
    "resolved_subject_id": ID,
    "gate_window_id": ID,
    "resolved_at": TIMESTAMP,
    "valid_until": TIMESTAMP,
})

add("external_grant", "External authorization grant.", {
    "grant_id": ID,
    "external_authorization_ref": ID,
    "subject_id": ID,
    "role": ID,
    "scope": ID,
    "gate_window_id": ID,
    "issued_at": TIMESTAMP,
    "expires_at": TIMESTAMP,
    "status": string(enum=["ACTIVE", "EXPIRED", "REVOKED"]),
})

add("clock_policy", "External clock and skew policy.", {
    "clock_policy_id": ID,
    "clock_source_id": ID,
    "max_clock_skew_seconds": integer(minimum=0),
    "status": string(enum=["ACTIVE", "INACTIVE"]),
})

add("bootstrap_identity", "Trusted out-of-repo bootstrap identity.", {
    "bootstrap_id": ID,
    "bootstrap_snapshot_handle": ID,
    "bootstrap_file_identity": clone(FILE_IDENTITY),
    "bootstrap_copy_id": ID,
    "bootstrap_source_id": ID,
    "bootstrap_local_id": ID,
    "bootstrap_issuer": ID,
    "bootstrap_subject_id": ID,
    "bootstrap_role": ID,
    "bootstrap_scope": ID,
    "bootstrap_registry_root_id": ID,
    "bootstrap_registry_root_handle": ID,
    "bootstrap_sequence": integer(minimum=0),
    "bootstrap_valid_from": TIMESTAMP,
    "bootstrap_valid_until": TIMESTAMP,
    "bootstrap_external_authorization_ref": ID,
    "bootstrap_resolution_status": string(const="ACTIVE"),
    "bootstrap_allowlist_ref": ID,
    "bootstrap_allowlist_root_handle": ID,
    "bootstrap_allowlist_snapshot_handle": ID,
    "bootstrap_allowlist_registry_sequence": integer(minimum=0),
})

add("bootstrap_allowlist", "Exact bootstrap allowlist with content identity.", {
    "bootstrap_allowlist_ref": ID,
    "bootstrap_allowlist_root_handle": ID,
    "bootstrap_allowlist_snapshot_handle": ID,
    "bootstrap_allowlist_registry_sequence": integer(minimum=0),
    "allowed_registry_ids": array(items=ID, unique=True),
    "allowed_resolver_ids": array(items=ID, unique=True),
    "allowed_validator_ids": array(items=ID, unique=True),
    "allowed_ruleset_ids": array(items=ID, unique=True),
    "allowed_evidence_root_ids": array(items=ID, unique=True),
    "allowed_authority_root_ids": array(items=ID, unique=True),
    "status": string(const="ACTIVE"),
})

add("ruleset_manifest", "Ruleset manifest containing tuple schema logical registry.", {
    "ruleset_manifest_id": ID,
    "ruleset_manifest_version": ID,
    "ruleset_handle": ID,
    "ruleset_registry_id": ID,
    "ruleset_registry_root_handle": ID,
    "ruleset_registry_sequence": integer(minimum=0),
    "ruleset_snapshot_handle": ID,
    "ruleset_file_identity": clone(FILE_IDENTITY),
    "ruleset_governance_sha256": SHA,
    "predicate_registry_ref": ID,
    "assertion_catalog_ref": ID,
    "validator_registry_ref": ID,
    "schema_bundle_ref": ID,
    "tuple_schema_registry_namespace": ID,
    "tuple_schema_entry_ids": array(items=ID, min_items=1, unique=True),
    "status": string(const="IMMUTABLE"),
    "created_at": TIMESTAMP,
})

add("r25_attestation", "R25 sentinel attestation with event and root-tuple bindings.", {
    "attestation_handle": ID,
    "gate_window_id": ID,
    "external_grant_ref": ID,
    "sentinel_handle": ID,
    "input_manifest_handle": ID,
    "observation_event_handle": ID,
    "evaluation_event_handle": ID,
    "freeze_event_handle": ID,
    "observation_event_seq": integer(minimum=0),
    "evaluation_event_seq": integer(minimum=0),
    "freeze_event_seq": integer(minimum=0),
    "pre_reread_head_check_seq": integer(minimum=0),
    "reread_event_seq": integer(minimum=0),
    "pre_reread_root_tuple_set_handle": ID,
    "reread_root_tuple_set_handle": ID,
    "reread_at": TIMESTAMP,
    "reread_external_now": TIMESTAMP,
    "validator_snapshot_handle": ID,
    "custody_snapshot_handle": ID,
    "dual_snapshot_binding_handle": ID,
    "production_db_sha256": SHA,
    "production_events": integer(minimum=0),
    "stream_counts": clone(STREAM_COUNTS),
    "holder": string(nullable=True),
    "master": ID,
    "production_writes_authorized": boolean(const=False),
    "production_write_calls": integer(const=0),
    "drift_count": integer(const=0),
    "max_age_seconds": integer(const=900),
    "effective_expires_at": TIMESTAMP,
    "status": string(enum=["VALID", "INVALID", "EXPIRED"]),
})

add("r25_event_record", "Single-governance-log event record.", {
    "event_seq": integer(minimum=1),
    "event_id": ID,
    "event_handle": ID,
    "event_type": ID,
    "occurred_at": TIMESTAMP,
    "authority_ref": ID,
    "payload_ref": ID,
    "payload_file_identity": clone(FILE_IDENTITY),
})

add("pre_reread_head_check", "Pre-reread authority and four-root head check.", {
    "pre_reread_head_check_seq": integer(minimum=1),
    "pre_reread_head_check_event_id": ID,
    "pre_reread_head_check_event_handle": ID,
    "pre_reread_checked_at": TIMESTAMP,
    "pre_reread_external_now": TIMESTAMP,
    "pre_reread_authorization_resolution_ref": ID,
    "pre_reread_authorization_status": string(const="VALID"),
    "pre_reread_validator_snapshot_handle": ID,
    "pre_reread_root_tuple_set_handle": ID,
    "pre_reread_result": string(const="MATCH"),
    "pre_reread_drift_count": integer(const=0),
    "gate_window_id": ID,
})

add("reread_record", "Post-freeze reread record.", {
    "reread_event_seq": integer(minimum=1),
    "reread_event_id": ID,
    "reread_event_handle": ID,
    "reread_at": TIMESTAMP,
    "reread_external_now": TIMESTAMP,
    "reread_validator_snapshot_handle": ID,
    "reread_root_tuple_set_handle": ID,
    "reread_sentinel_handle": ID,
    "reread_field_map_handle": ID,
    "reread_drift_count": integer(const=0),
    "reread_result": string(const="MATCH"),
})

add("freeze_record", "Immutable freeze record binding gate set, snapshots, ruleset and R25.", {
    "freeze_handle": ID,
    "freeze_event_seq": integer(minimum=1),
    "freeze_event_id": ID,
    "freeze_event_handle": ID,
    "freeze_at": TIMESTAMP,
    "freeze_external_now": TIMESTAMP,
    "freeze_registry_sequence": integer(minimum=0),
    "freeze_root_tuple_set_handle": ID,
    "observed_at": TIMESTAMP,
    "expires_at": TIMESTAMP,
    "clock_skew_seconds": integer(minimum=0),
    "max_age_seconds": integer(const=900),
    "effective_expires_at": TIMESTAMP,
    "validator_snapshot_handle": ID,
    "custody_snapshot_handle": ID,
    "dual_snapshot_binding_handle": ID,
    "gate_receipt_set_handle": ID,
    "gate_receipt_set_content_handle": ID,
    "ruleset_handle": ID,
    "r25_attestation_handle": ID,
    "freeze_authority_entry_id": ID,
})

add("sentinel_field_map", "Production sentinel field map.", {
    "production_db_sha256": SHA,
    "production_events": integer(minimum=0),
    "stream_counts": clone(STREAM_COUNTS),
    "holder": string(nullable=True),
    "master": ID,
    "production_writes_authorized": boolean(const=False),
    "production_write_calls": integer(const=0),
    "observed_at": TIMESTAMP,
    "drift_count": integer(const=0),
})

add("custody_snapshot", "Authority-plane custody snapshot.", {
    "snapshot_id": ID,
    "custody_snapshot_handle": ID,
    "schema_version": string(const=SCHEMA_VERSION),
    "snapshot_plane": string(const="AUTHORITY"),
    "parent_snapshot_handle": {"type": "null"},
    "snapshot_root_id": ID,
    "snapshot_registry_sequence": integer(minimum=0),
    "registry_id": ID,
    "registry_root_handle": ID,
    "registry_binding_handle": ID,
    "snapshot_member_set_handle": ID,
    "gate_window_id": ID,
    "ruleset_handle": ID,
    "validator_identity_handle": ID,
    "content_rows": array(items=closed_object({
        "path": POSIX_PATH,
        "type": ID,
        "size_bytes": integer(minimum=0),
        "sha256": SHA,
        "diff_sha256": SHA,
        "diff_bytes": integer(minimum=0),
        "mode": integer(minimum=0),
        "git_blob_sha": SHA,
    }), min_items=31, max_items=31),
    "row_count": integer(const=31),
    "fd_table": array(items=closed_object({"fd_id": ID, "file_identity": clone(FILE_IDENTITY)})),
    "governance_sha256": SHA,
    "custody_root_sha256": SHA,
    "receipt": string(nullable=True),
    "freeze_event": string(nullable=True),
    "recovery": string(nullable=True),
    "lifecycle": LIFECYCLE,
})

add("validator_snapshot", "Zero-crypto target-plane validator snapshot; no registry metadata or receipt state.", {
    "snapshot_id": ID,
    "validator_snapshot_handle": ID,
    "schema_version": string(const=SCHEMA_VERSION),
    "snapshot_plane": string(const="ZERO_CRYPTO_TARGET"),
    "parent_snapshot_handle": ID,
    "snapshot_member_set_handle": ID,
    "gate_window_id": ID,
    "ruleset_handle": ID,
    "validator_identity_handle": ID,
    "target_rows": array(items=closed_object({
        "path": POSIX_PATH,
        "content_handle": ID,
        "snapshot_member_id": ID,
        "file_identity": clone(FILE_IDENTITY),
        "byte_compare_basis": string(enum=["FROZEN_COPY_BYTE_EQ", "READ_ONLY_FD_READ"]),
    }), min_items=1),
    "fd_table": array(items=closed_object({"fd_id": ID, "file_identity": clone(FILE_IDENTITY)})),
    "lifecycle": string(enum=["FROZEN", "VALIDATING", "RESULT_ISSUED", "EXPIRED", "INVALID"]),
})

add("dual_snapshot_binding", "Binding between custody parent and validator child snapshots.", {
    "dual_snapshot_binding_handle": ID,
    "custody_snapshot_handle": ID,
    "validator_snapshot_handle": ID,
    "gate_window_id": ID,
    "status": string(enum=["ACTIVE", "SUPERSEDED", "INVALID"]),
})

add("directory_fd_identity", "Full directory and file fd identity with mount chain.", {
    "snapshot_handle": ID,
    "root_fd_dev": integer(minimum=0),
    "root_fd_ino": integer(minimum=0),
    "dirfd_chain": array(items=closed_object({
        "dir_fd_id": ID,
        "dir_dev": integer(minimum=0),
        "dir_ino": integer(minimum=0),
        "dir_mount_id": integer(minimum=0),
        "dir_nlink": integer(minimum=0),
        "dir_mtime_ns": integer(minimum=0),
        "dir_ctime_ns": integer(minimum=0),
        "snapshot_member_id": ID,
    }), min_items=1),
    "dirfd_chain_depth": integer(minimum=1),
    "parent_dir_dev": integer(minimum=0),
    "parent_dir_ino": integer(minimum=0),
    "open_dir_dev": integer(minimum=0),
    "open_dir_ino": integer(minimum=0),
    "read_start_dir_dev": integer(minimum=0),
    "read_start_dir_ino": integer(minimum=0),
    "read_start_dir_nlink": integer(minimum=0),
    "read_start_dir_mtime_ns": integer(minimum=0),
    "read_start_dir_ctime_ns": integer(minimum=0),
    "read_end_dir_dev": integer(minimum=0),
    "read_end_dir_ino": integer(minimum=0),
    "read_end_dir_nlink": integer(minimum=0),
    "read_end_dir_mtime_ns": integer(minimum=0),
    "read_end_dir_ctime_ns": integer(minimum=0),
    "path_recheck_dir_dev": integer(minimum=0),
    "path_recheck_dir_ino": integer(minimum=0),
    "snapshot_mount_id": integer(minimum=0),
    "root_fd_mount_id": integer(minimum=0),
    "parent_dir_mount_id": integer(minimum=0),
    "open_dir_mount_id": integer(minimum=0),
    "read_start_dir_mount_id": integer(minimum=0),
    "read_end_dir_mount_id": integer(minimum=0),
    "path_recheck_dir_mount_id": integer(minimum=0),
    "openat_flags": array(items=integer(minimum=0), unique=True),
    "openat_result": string(enum=["SUCCESS", "FAILURE"]),
    "file_dev": integer(minimum=0),
    "file_ino": integer(minimum=0),
    "file_nlink": integer(minimum=0),
    "file_size": integer(minimum=0),
    "file_mode": integer(minimum=0),
    "mtime_ns": integer(minimum=0),
    "ctime_ns": integer(minimum=0),
    "open_dev": integer(minimum=0),
    "open_ino": integer(minimum=0),
    "read_start_size": integer(minimum=0),
    "read_start_mtime_ns": integer(minimum=0),
    "read_start_ctime_ns": integer(minimum=0),
    "read_end_size": integer(minimum=0),
    "read_end_mtime_ns": integer(minimum=0),
    "read_end_ctime_ns": integer(minimum=0),
    "read_byte_count": integer(minimum=0),
    "path_recheck_dev": integer(minimum=0),
    "path_recheck_ino": integer(minimum=0),
    "file_mount_id": integer(minimum=0),
    "open_mount_id": integer(minimum=0),
    "path_recheck_file_mount_id": integer(minimum=0),
})

add("dirfd_chain_element", "One element of an ordered dirfd chain.", {
    "dir_fd_id": ID,
    "dir_dev": integer(minimum=0),
    "dir_ino": integer(minimum=0),
    "dir_mount_id": integer(minimum=0),
    "dir_nlink": integer(minimum=0),
    "dir_mtime_ns": integer(minimum=0),
    "dir_ctime_ns": integer(minimum=0),
    "snapshot_member_id": ID,
})

add("mount_chain", "Ordered mount chain for one snapshot.", {
    "mount_chain_id": ID,
    "snapshot_mount_id": integer(minimum=0),
    "mounts": array(items=closed_object({
        "mount_id": integer(minimum=0),
        "parent_mount_id": integer(nullable=True),
        "generation": integer(minimum=0),
    }), min_items=1),
    "status": string(enum=["ACTIVE", "INVALID"]),
})

add("mount_transition_event", "Append-only mount transition event.", {
    "transition_event_id": ID,
    "event_seq": integer(minimum=1),
    "from_mount_id": integer(minimum=0),
    "to_mount_id": integer(minimum=0),
    "from_generation": integer(minimum=0),
    "to_generation": integer(minimum=0),
    "occurred_at": TIMESTAMP,
    "status": string(enum=["ACCEPTED", "REJECTED"]),
})

add("cross_plane_message", "Closed cross-plane message with discriminator.", {
    "message_id": ID,
    "message_type": string(enum=["OPAQUE_HANDLE", "STATUS_ENUM", "VALIDATOR_RESULT"]),
    "source_snapshot_plane": string(enum=["AUTHORITY", "ZERO_CRYPTO_TARGET"]),
    "target_snapshot_plane": string(enum=["AUTHORITY", "ZERO_CRYPTO_TARGET"]),
    "source_snapshot_handle": ID,
    "target_snapshot_handle": ID,
    "payload_schema_id": ID,
    "payload_schema_version": ID,
    "payload": closed_object({
        "handle_type": string(enum=["CONTENT", "SNAPSHOT", "RULESET", "VALIDATOR_IDENTITY", "REGISTRY_BINDING"]),
        "handle_value": ID,
        "status": ROW_STATUS,
        "validator_id": ID,
        "validator_snapshot_handle": ID,
        "result": ROW_STATUS,
        "findings_handle": ID,
        "zero_write_verification_handle": ID,
    }),
})

add("sidecar_projection", "Sidecar projection policy; specialized field inventory remains out of scope.", {
    "sidecar_projection_schema_id": string(const="s1-fin-sidecar-projection"),
    "sidecar_projection_version": string(const="v010"),
    "sidecar_role": string(const="READ_ONLY_PROJECTION"),
    "sidecar_authority": boolean(const=False),
    "sidecar_fallback_allowed": boolean(const=False),
    "sidecar_target_export_allowed": boolean(const=False),
    "projection_rules": array(items=closed_object({
        "source_field_path": JSON_POINTER,
        "projection_action": string(enum=["KEEP", "NORMALIZE", "EXCLUDE"]),
        "target_field_path": JSON_POINTER,
        "array_kind": string(enum=["NONE", "SET", "ORDERED_TUPLE", "MAP"]),
        "safety_class": string(enum=["SAFETY_CRITICAL", "GOVERNANCE", "SENSITIVE", "VOLATILE", "RAW_CONTENT"]),
        "digest_participation": boolean(),
    }), min_items=1),
})

add("sidecar_record", "Closed sidecar record; dedicated sidecar directory is not generated here.", {
    "schema_id": string(const="s1-fin-governance-sidecar"),
    "schema_version": string(const="v010"),
    "sidecar_id": ID,
    "projection_id": ID,
    "projection_algorithm_id": string(const="s1-fin-sidecar-semantic"),
    "projection_algorithm_version": string(const="v010"),
    "sidecar_role": string(const="READ_ONLY_PROJECTION"),
    "sidecar_authority": boolean(const=False),
    "sidecar_fallback_allowed": boolean(const=False),
    "source_authority_ref": ID,
    "projection_status": string(enum=["VALID", "INVALID"]),
    "projection_event_seq": integer(minimum=1),
    "projection_event_handle": ID,
    "source_byte_sha256": SHA,
    "source_file_identity": clone(FILE_IDENTITY),
    "source_snapshot_handle": ID,
    "source_snapshot_member_id": ID,
    "source_canonical_path": POSIX_PATH,
    "collector_binding": closed_object({
        "collector_id": ID,
        "collector_session_id": ID,
        "collector_authority_entry_id": ID,
        "collector_script_ref": ID,
        "collector_script_sha256": SHA,
        "collected_at": TIMESTAMP,
        "collection_event_seq": integer(minimum=1),
        "collection_event_handle": ID,
    }),
    "collected_at": TIMESTAMP,
    "collection_event_seq": integer(minimum=1),
    "collection_event_handle": ID,
    "projection_policy_id": string(const="s1-fin-sidecar-projection"),
    "projection_policy_version": string(const="v010"),
    "projection_object": closed_object({"value": ID}),
    "semantic_digest": SHA,
    "source_binding_sha256": SHA,
}, source="Addendum010 §5 exact sidecar_record fields; projection_object remains a minimal closed placeholder pending dedicated sidecar owner.")

add("schema_lint_receipt", "Receipt emitted by an external schema lint collector.", {
    "receipt_id": ID,
    "schema_bundle_handle": ID,
    "result": ROW_STATUS,
    "error_count": integer(minimum=0),
    "checked_at": TIMESTAMP,
    "collector_authority_entry_id": ID,
    "status": RECEIPT_STATUS,
})

add("final_gate_record", "Machine-derived final gate result.", {
    "gate_record_id": ID,
    "status": ROW_STATUS,
    "pass_count": integer(minimum=0),
    "fail_count": integer(minimum=0),
    "unknown_count": integer(minimum=0),
    "blocked_count": integer(minimum=0),
    "all_rows_pass": boolean(),
    "evaluated_at": TIMESTAMP,
    "authority_ref": ID,
})

add("w10_w11_mapping", "Workflow-to-row mapping record.", {
    "mapping_id": ID,
    "workflow": string(enum=["W10", "W11"]),
    "row_ids": array(items=ID, unique=True),
    "status": ROW_STATUS,
    "evidence_refs": array(items=ID, unique=True),
})

add("tuple_schema_registry", "Logical tuple schema registry inside the ruleset manifest.", {
    "namespace_id": ID,
    "namespace_version": ID,
    "entries": array(items=closed_object({
        "tuple_schema_id": ID,
        "tuple_schema_version": ID,
        "receipt_type": string(enum=["ROW_REVIEW", "ROW_VALIDATION", "GATE_REVIEW", "GATE_VALIDATION", "NA_ACCEPTANCE"]),
        "payload_schema_ref": ID,
        "status": string(const="CURRENT"),
    }), min_items=5, max_items=5),
    "status": string(const="IMMUTABLE"),
})

add("schema_supersession_record", "Append-only schema supersession event.", {
    "supersession_event_seq": integer(minimum=1),
    "effective_at": TIMESTAMP,
    "old_schema_ids": array(items=ID, min_items=1, unique=True),
    "new_schema_id": string(const="s1-fin-gate/v009"),
    "status": string(const="ACTIVE"),
})

add("freeze_root_baseline", "Four-root baseline frozen with the gate.", {
    "freeze_root_baseline_handle": ID,
    "authority_root_tuple": clone(ROOT_TUPLE),
    "validator_root_tuple": clone(ROOT_TUPLE),
    "evidence_root_tuple": clone(ROOT_TUPLE),
    "ruleset_root_tuple": clone(ROOT_TUPLE),
    "gate_window_id": ID,
})

add("closed_object_inventory", "Exact immutable closed-object inventory.", {
    "inventory_id": ID,
    "source_schema_versions": array(items=string(enum=["005", "006", "007", "008", "009"]), min_items=5, max_items=5, unique=True),
    "object_schema_ids": array(items=ID, min_items=80, max_items=80, unique=True),
    "inventory_governance_sha256": SHA,
    "status": string(const="IMMUTABLE"),
})

add("sidecar_projection_record", "Binding of one sidecar projection to its source and policy.", {
    "projection_record_id": ID,
    "sidecar_id": ID,
    "source_binding_ref": ID,
    "projection_policy_id": ID,
    "projection_policy_version": ID,
    "status": string(enum=["ACTIVE", "SUPERSEDED", "INVALID"]),
})

add("b1_summary_record", "Minimal closed B1 summary record; dedicated B1 owner may strengthen.", {
    "record_id": ID,
    "status": ROW_STATUS,
    "source_ref": ID,
    "summary": closed_object({"value": ID}),
}, source="Addendum010 §6 b1_record_common exact keys; summary is a minimal closed placeholder pending dedicated B1 owner.")

add("b1_id_mapping", "B1 ID to ACTIVE summary record mapping.", {
    "mapping_id": ID,
    "b1_id": string(enum=["API-03", "API-04", "PAGE-08", "PROV-08", "CRY-01", "CRY-02", "CRY-03", "CRY-04", "CRY-05", "CRY-06", "REG-02"]),
    "b1_record_id": string(enum=["API-03", "API-04", "PAGE-08", "PROV-08", "CRY-01", "CRY-02", "CRY-03", "CRY-04", "CRY-05", "CRY-06", "REG-02"]),
    "active_summary_record_id": string(enum=["API-03", "API-04", "PAGE-08", "PROV-08", "CRY-01", "CRY-02", "CRY-03", "CRY-04", "CRY-05", "CRY-06", "REG-02"]),
    "source_sidecar_ref": ID,
    "mapping_status": string(const="ACTIVE"),
    "effective_seq": integer(minimum=1),
    "authority_ref": ID,
})

add("custody_inventory_member", "One member of the exact 31-file custody inventory.", {
    "file_id": ID,
    "path": POSIX_PATH,
    "sha256": SHA,
    "size": integer(minimum=0),
    "mode": integer(minimum=0),
    "snapshot_member_id": ID,
    "generation": integer(minimum=0),
    "supports_row_ids": array(items=ID, unique=True),
    "support_class": string(enum=["GATE_SUPPORT", "NON_GATE_SUPPORT"]),
    "support_reason_code": string(nullable=True),
    "support_binding_id": ID,
    "evidence_id": ID,
    "assertion_id": ID,
    "support_receipt_id": ID,
})

add("supplement_record", "One field-level supplement record.", {
    "supplement_record_id": ID,
    "supplement_schema_id": string(const="s1-fin-supplement/v009"),
    "operation_id": ID,
    "operation": ID,
    "target": clone(TARGET),
    "field_path": JSON_POINTER,
    "effective_seq": integer(minimum=1),
    "effective_event_handle": ID,
    "old_value_handle": string(nullable=True),
    "new_value_handle": ID,
    "value_schema_id": ID,
    "value_schema_version": ID,
    "reason_code": ID,
    "authority_ref": ID,
    "issuer": ID,
    "reviewer": ID,
    "status": string(enum=["ACTIVE", "SUPERSEDED", "REJECTED"]),
    "governance_log_id": ID,
    "effective_at": TIMESTAMP,
    "superseded_at": string(nullable=True),
    "source_byte_sha256": SHA,
    "source_file_identity": clone(FILE_IDENTITY),
    "source_snapshot_handle": ID,
})

add("ancestor_ordered_tuple", "One ordered ancestor fd tuple element.", {
    "dir_fd_id": ID,
    "dir_dev": integer(minimum=0),
    "dir_ino": integer(minimum=0),
    "mount_id": integer(minimum=0),
    "mount_generation": integer(minimum=0),
    "parent_mount_id": integer(nullable=True),
    "snapshot_member_id": ID,
})

add("recovery_record", "Append-only recovery status record.", {
    "recovery_record_id": ID,
    "operation_id": ID,
    "status": string(enum=["REQUESTED", "AUTHORIZED", "RUNNING", "COMMITTED", "ABORTED", "UNKNOWN"]),
    "authority_ref": ID,
    "evidence_refs": array(items=ID, unique=True),
    "created_at": TIMESTAMP,
})

add("typed_tuple", "Closed wrapper for a receipt envelope and typed payload.", {
    "receipt_id": ID,
    "receipt_type": string(enum=["ROW_REVIEW", "ROW_VALIDATION", "GATE_REVIEW", "GATE_VALIDATION", "NA_ACCEPTANCE"]),
    "tuple_schema_id": string(const=SCHEMA_ID),
    "tuple_schema_version": string(const=SCHEMA_VERSION),
    "envelope": closed_object({"receipt_id": ID, "receipt_status": string(const="CONSUMED")}),
    "payload": closed_object({"value": ID}),
}, source="Addendum010 typed_tuple object ID; envelope/payload are minimal closed placeholders pending specialized tuple schema binding.")

add("governance_target_binding", "Binding between authority and zero-crypto target planes.", {
    "binding_id": ID,
    "authority_plane": string(const="AUTHORITY"),
    "target_plane": string(const="ZERO_CRYPTO_TARGET"),
    "allowed_message_types": array(items=string(enum=["OPAQUE_HANDLE", "STATUS_ENUM", "VALIDATOR_RESULT"]), min_items=3, max_items=3, unique=True),
    "status": string(enum=["ACTIVE", "INVALID"]),
})

schema_bundle_member_file_identity = closed_object({
    "ctime_ns": integer(minimum=0),
    "device_id": integer(minimum=0),
    "inode": integer(minimum=0),
    "mode": integer(minimum=0),
    "mtime_ns": integer(minimum=0),
    "nlink": integer(minimum=0),
    "size_bytes": integer(minimum=0),
    "relative_path": string(min_length=1),
    "sha256": clone(SHA),
})

schema_bundle_file_identity = closed_object({
    "ctime_ns": integer(minimum=0),
    "device_id": integer(minimum=0),
    "inode": integer(minimum=0),
    "mode": integer(minimum=0),
    "mtime_ns": integer(minimum=0),
    "nlink": integer(minimum=0),
    "size_bytes": integer(minimum=0),
    "relative_path": string(min_length=1),
    "sha256": clone(SHA),
    "object_role": string(const="EXTERNALLY_REGISTERED_CANDIDATE_RELEASE_ARTIFACT"),
})

schema_bundle_member = closed_object({
    "object_type": clone(ID),
    "schema_id": string(const=SCHEMA_ID),
    "schema_version": string(const=SCHEMA_VERSION),
    "schema_file_handle": string(min_length=1, pattern=r"^objects/"),
    "schema_file_identity": {"$ref": "#/$defs/file_identity"},
    "schema_byte_sha256": clone(SHA),
    "discriminator": string(
        enum=["object_type", "receipt_type", None],
        nullable=True,
    ),
    "required_key_set": array(
        items=string(min_length=1),
        min_items=1,
        unique=True,
    ),
    "status": string(const="CURRENT"),
})

schema_bundle_external_artifact = closed_object({
    "path": string(min_length=1),
    "sha256": clone(SHA),
    "size_bytes": integer(minimum=0),
    "file_identity": {"$ref": "#/$defs/file_identity"},
})

add("schema_bundle", "Schema bundle manifest shape.", {
    "candidate_manifest_sha256": {"anyOf": [clone(SHA), {"type": "null"}]},
    "effective_at": string(nullable=True, format="date-time"),
    "external_artifacts": array(items=schema_bundle_external_artifact),
    "members": array(
        items=schema_bundle_member,
        min_items=80,
        max_items=80,
        unique=True,
    ),
    "published_event_seq": integer(nullable=True, minimum=1),
    "schema_bundle_file_identity": {
        "anyOf": [schema_bundle_file_identity, {"type": "null"}]
    },
    "schema_bundle_governance_sha256": {"anyOf": [clone(SHA), {"type": "null"}]},
    "schema_bundle_handle": string(nullable=True),
    "schema_bundle_head_sequence": integer(minimum=0),
    "schema_bundle_member_ids": array(
        items=clone(ID),
        min_items=80,
        max_items=80,
        unique=True,
    ),
    "schema_bundle_member_set_handle": string(nullable=True),
    "schema_bundle_registry_sequence": integer(nullable=True, minimum=0),
    "schema_bundle_root_id": string(nullable=True),
    "status": string(enum=[
        "PENDING_FINALIZATION",
        "CANDIDATE_NOT_AUTHORITATIVE",
        "IMMUTABLE",
    ]),
    "supersedes": array(
        items=string(enum=["v006", "v007", "v008"]),
        min_items=3,
        max_items=3,
        unique=True,
    ),
}, required=[
    "candidate_manifest_sha256",
    "effective_at",
    "members",
    "published_event_seq",
    "schema_bundle_file_identity",
    "schema_bundle_governance_sha256",
    "schema_bundle_handle",
    "schema_bundle_member_ids",
    "schema_bundle_member_set_handle",
    "schema_bundle_registry_sequence",
    "schema_bundle_root_id",
    "status",
    "supersedes",
], source="Addendum013 schema bundle manifest shape with candidate/IMMUTABLE conditional bindings.")

SCHEMAS["schema_bundle"]["$defs"] = {
    "file_identity": schema_bundle_member_file_identity,
    "bundle_file_identity": schema_bundle_file_identity,
    "member": schema_bundle_member,
    "external_artifact": schema_bundle_external_artifact,
}

schema_bundle_properties = clone(SCHEMAS["schema_bundle"]["properties"])
schema_bundle_required = list(SCHEMAS["schema_bundle"]["required"])

immutable_condition_properties = clone(schema_bundle_properties)
immutable_condition_properties["status"] = string(const="IMMUTABLE")

immutable_requirement_properties = clone(schema_bundle_properties)
immutable_requirement_properties["schema_bundle_file_identity"] = {
    "$ref": "#/$defs/bundle_file_identity"
}

SCHEMAS["schema_bundle"]["allOf"] = [
    {
        "if": closed_object(
            immutable_condition_properties,
            ["status"],
        ),
        "then": closed_object(
            immutable_requirement_properties,
            schema_bundle_required + [
                "external_artifacts",
                "schema_bundle_head_sequence",
            ],
        ),
    }
]

add("snapshot_binding", "Generic dual-snapshot binding.", {
    "snapshot_binding_id": ID,
    "custody_snapshot_handle": ID,
    "validator_snapshot_handle": ID,
    "dual_snapshot_binding_handle": ID,
    "gate_window_id": ID,
    "status": string(enum=["ACTIVE", "INVALID"]),
})

add("review_ref", "Immutable review reference registry binding.", {
    "review_ref": ID,
    "review_content_handle": ID,
    "governance_review_sha256": SHA,
    "review_registry_entry_id": ID,
    "review_registry_root_handle": ID,
    "review_registry_sequence": integer(minimum=0),
    "review_entry_status": string(const="IMMUTABLE"),
    "supports_row_ids": array(items=ID, min_items=1, unique=True),
    "review_row_id": ID,
    "review_assertion_id": ID,
    "review_row_evidence_binding_id": ID,
    "review_snapshot_handle": ID,
    "review_gate_window_id": ID,
    "review_external_authorization_ref": ID,
})

for name, receipt_type in [
    ("row_review_receipt", "ROW_REVIEW"),
    ("row_validation_receipt", "ROW_VALIDATION"),
    ("gate_review_receipt", "GATE_REVIEW"),
    ("gate_validation_receipt", "GATE_VALIDATION"),
    ("na_receipt", "NA_ACCEPTANCE"),
]:
    add(name, f"Closed {receipt_type} receipt wrapper.", {
        "receipt_id": ID,
        "receipt_type": string(const=receipt_type),
        "envelope": closed_object({"receipt_id": ID, "receipt_status": string(const="CONSUMED")}),
        "payload": closed_object({"value": ID}),
        "status": string(const="CONSUMED"),
    }, source=f"Addendum010 receipt object ID; envelope/payload are minimal closed placeholders pending specialized {receipt_type} schema binding.")

add("supersession_edge", "One supplement supersession edge.", {
    "edge_id": ID,
    "edge_type": string(enum=["DERIVED_FROM", "SUPPLEMENTS", "MAPS_TO", "BINDS_SNAPSHOT", "SUPERSEDES"]),
    "from_record_id": ID,
    "to_record_id": ID,
    "operation_id": ID,
    "target": clone(TARGET),
    "field_path": JSON_POINTER,
    "effective_seq": integer(minimum=1),
    "effective_event_handle": ID,
    "governance_log_id": ID,
    "status": string(const="ACTIVE"),
})

add("conflict_record", "Explicit supplement conflict record.", {
    "conflict_id": ID,
    "operation_id": ID,
    "target": clone(TARGET),
    "field_path": JSON_POINTER,
    "candidate_record_ids": array(items=ID, min_items=1, unique=True),
    "conflict_type": ID,
    "status": string(enum=["OPEN", "RESOLVED", "REJECTED"]),
    "resolution_record_id": string(nullable=True),
    "resolver_authority_ref": string(nullable=True),
    "resolved_at": string(nullable=True, format="date-time"),
})

add("sidecar_field_projection", "One exact source-field projection rule.", {
    "source_schema_id": ID,
    "source_object_type": ID,
    "source_field_path": JSON_POINTER,
    "projection_action": string(enum=["KEEP", "NORMALIZE", "EXCLUDE"]),
    "target_field_path": JSON_POINTER,
    "target_type": ID,
    "array_kind": string(enum=["NONE", "SET", "ORDERED_TUPLE", "MAP"]),
    "normalization_id": string(enum=["PATH_POSIX_RELATIVE", "TIME_RFC3339_UTC", "SET_CANONICAL", "HANDLE_OPAQUE", "STRING_NFC", "INT_DECIMAL", "MAP_CLOSED_KEYS", "GOVERNANCE_SHA_NAME"]),
    "safety_class": string(enum=["SAFETY_CRITICAL", "GOVERNANCE", "SENSITIVE", "VOLATILE", "RAW_CONTENT"]),
    "exclude_allowed": boolean(),
    "required": boolean(),
    "digest_participation": boolean(),
    "source_binding_ref": ID,
    "source_snapshot_handle": ID,
    "source_file_identity": clone(FILE_IDENTITY),
    "governance_log_seq": integer(minimum=1),
    "authority_plane": string(const="AUTHORITY"),
    "target_package_export": boolean(const=False),
})

add("b1_record_common", "Common closed B1 record fields.", {
    "record_id": ID,
    "status": ROW_STATUS,
    "source_ref": ID,
    "summary": closed_object({"value": ID}),
}, source="Addendum010 §6 exact b1_record_common keys; summary is a minimal closed placeholder pending dedicated B1 owner.")

add("supplement_graph", "Immutable supplement graph identity.", {
    "supplement_graph_id": ID,
    "supplement_graph_handle": ID,
    "root_supplement_id": ID,
    "node_set_handle": ID,
    "edge_set_handle": ID,
    "status": string(const="IMMUTABLE"),
})

add("opaque_handle", "Opaque handle with authority-plane resolution metadata.", {
    "handle_id": ID,
    "handle_type": string(enum=["DUAL_SNAPSHOT_BINDING", "REGISTRY_ROOT", "REGISTRY_BINDING", "CONTENT", "RULESET", "VALIDATOR_IDENTITY", "GATE_RECEIPT_SET", "FREEZE", "SIDECAR", "SUPPLEMENT", "B1_MAPPING", "CUSTODY_INVENTORY", "ROOT_TUPLE_SET", "EVENT"]),
    "handle_value": ID,
    "target_object_id": ID,
    "issuer_id": ID,
    "issue_event_seq": integer(minimum=1),
    "registry_id": ID,
    "registry_sequence": integer(minimum=0),
    "snapshot_handle": ID,
    "gate_window_id": ID,
    "file_identity": clone(FILE_IDENTITY),
    "external_authorization_ref": ID,
    "resolution_ref": ID,
    "resolved_at": TIMESTAMP,
    "status": string(enum=["ACTIVE", "SUPERSEDED", "REVOKED", "EXPIRED"]),
    "valid_from": TIMESTAMP,
    "valid_until": TIMESTAMP,
})

add("custody_support_edge", "One support edge from custody member to gate row.", {
    "support_binding_id": ID,
    "member_id": ID,
    "row_id": ID,
    "evidence_id": ID,
    "assertion_id": ID,
    "support_receipt_id": ID,
    "registry_sequence": integer(minimum=0),
    "status": string(const="ACTIVE"),
})

add("projection_collector_binding", "External collector binding for sidecar projection.", {
    "collector_id": ID,
    "collector_session_id": ID,
    "collector_authority_entry_id": ID,
    "collector_script_ref": ID,
    "collector_script_sha256": SHA,
    "collected_at": TIMESTAMP,
    "collection_event_seq": integer(minimum=1),
    "collection_event_handle": ID,
})

add("b1_nested_payload", "Minimal closed B1 nested payload placeholder.", {
    "payload_id": ID,
    "record_id": ID,
    "payload": closed_object({"value": ID}),
}, source="Addendum010 b1_nested_payload object ID; minimal closed placeholder pending dedicated B1 owner.")

assert list(SCHEMAS.keys()) == OBJECT_IDS, "schema definition order/ids differ from Addendum010"
assert set(SCHEMAS) == set(OBJECT_IDS)


def filename_for(index: int, name: str) -> str:
    return f"{index:02d}-{name.replace('_', '-')}.schema.json"


def canonical_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def write_if_changed(path: Path, data: bytes) -> bool:
    if path.exists() and path.read_bytes() == data:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return True


def generate() -> tuple[int, int]:
    OBJECTS.mkdir(parents=True, exist_ok=True)
    expected_files = {filename_for(i, name) for i, name in enumerate(OBJECT_IDS, 1)}
    for stale in OBJECTS.glob("*.schema.json"):
        if stale.name not in expected_files:
            stale.unlink()

    members = []
    changed = 0
    for index, name in enumerate(OBJECT_IDS, 1):
        schema = SCHEMAS[name]
        payload = (json.dumps(schema, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
        relative = f"objects/{filename_for(index, name)}"
        target = ROOT / relative
        changed += int(write_if_changed(target, payload))
        stat = target.stat()
        digest = hashlib.sha256(payload).hexdigest()
        properties = schema.get("properties", {})
        discriminator = "receipt_type" if "receipt_type" in properties else "object_type"
        members.append({
            "object_type": name,
            "schema_id": SCHEMA_ID,
            "schema_version": SCHEMA_VERSION,
            "schema_file_handle": relative,
            "schema_file_identity": {
                "relative_path": relative,
                "size_bytes": int(stat.st_size),
                "sha256": digest,
                "mode": int(stat.st_mode),
                "device_id": int(stat.st_dev),
                "inode": int(stat.st_ino),
                "mtime_ns": int(stat.st_mtime_ns),
                "ctime_ns": int(stat.st_ctime_ns),
                "nlink": int(stat.st_nlink),
            },
            "schema_byte_sha256": digest,
            "discriminator": discriminator,
            "required_key_set": sorted(schema.get("required", [])),
            "status": "CURRENT",
        })

    manifest = {
        "schema_bundle_handle": None,
        "schema_bundle_file_identity": None,
        "schema_bundle_root_id": None,
        "schema_bundle_registry_sequence": None,
        "schema_bundle_member_set_handle": None,
        "schema_bundle_member_ids": OBJECT_IDS,
        "schema_bundle_governance_sha256": None,
        "published_event_seq": None,
        "effective_at": None,
        "supersedes": ["v006", "v007", "v008"],
        "status": "CANDIDATE_NOT_AUTHORITATIVE",
        "members": members,
    }
    candidate_payload = {
        key: value for key, value in manifest.items()
        if key not in {"schema_bundle_governance_sha256", "candidate_manifest_sha256"}
    }
    manifest["candidate_manifest_sha256"] = hashlib.sha256(canonical_bytes(candidate_payload)).hexdigest()
    manifest_payload = (json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    changed += int(write_if_changed(MANIFEST, manifest_payload))
    return len(members), changed


if __name__ == "__main__":
    count, changed = generate()
    print(json.dumps({
        "tool": "generate_schema_bundle",
        "status": "PASS",
        "object_count": count,
        "files_changed": changed,
        "manifest": str(MANIFEST),
    }, ensure_ascii=False, sort_keys=True))

#!/usr/bin/env python3
"""Focused lint for the v009 closed schema bundle.

Checks the exact 80-object ID set, member files and hashes, JSON duplicate keys,
closed-object rules, local $ref resolution, required/type legality and manifest
shape.  Writes schema_lint_report.json and exits 0 on PASS, 1 on FAIL.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
OBJECTS = ROOT / "objects"
MANIFEST = ROOT / "schema_bundle_manifest.json"
REPORT = ROOT / "schema_lint_report.json"

EXPECTED_IDS = [
    "gate_record", "row", "row_evidence_binding", "evidence_set", "gate_receipt_set",
    "receipt_envelope", "row_review_payload", "row_validation_payload",
    "gate_review_payload", "gate_validation_payload", "na_acceptance_payload",
    "na_record", "review_artifact", "review_entry", "primary_external_binding",
    "external_binding", "registry_root", "registry_root_envelope", "validator_root",
    "evidence_registry_entry", "evidence_alias", "assertion_catalog_entry",
    "predicate_registry_entry", "validator_registry_entry", "authority_registry_entry",
    "authority_resolution", "external_grant", "clock_policy", "bootstrap_identity",
    "bootstrap_allowlist", "ruleset_manifest", "r25_attestation", "r25_event_record",
    "pre_reread_head_check", "reread_record", "freeze_record", "sentinel_field_map",
    "custody_snapshot", "validator_snapshot", "dual_snapshot_binding",
    "directory_fd_identity", "dirfd_chain_element", "mount_chain",
    "mount_transition_event", "cross_plane_message", "sidecar_projection",
    "sidecar_record", "schema_lint_receipt", "final_gate_record", "w10_w11_mapping",
    "tuple_schema_registry", "schema_supersession_record", "freeze_root_baseline",
    "closed_object_inventory", "sidecar_projection_record", "b1_summary_record",
    "b1_id_mapping", "custody_inventory_member", "supplement_record",
    "ancestor_ordered_tuple", "recovery_record", "typed_tuple",
    "governance_target_binding", "schema_bundle", "snapshot_binding", "review_ref",
    "row_review_receipt", "row_validation_receipt", "gate_review_receipt",
    "gate_validation_receipt", "na_receipt", "supersession_edge", "conflict_record",
    "sidecar_field_projection", "b1_record_common", "supplement_graph", "opaque_handle",
    "custody_support_edge", "projection_collector_binding", "b1_nested_payload",
]

VALID_TYPES = {"null", "boolean", "object", "array", "number", "string", "integer"}
MANIFEST_REQUIRED = [
    "schema_bundle_handle", "schema_bundle_file_identity", "schema_bundle_root_id",
    "schema_bundle_registry_sequence", "schema_bundle_member_set_handle",
    "schema_bundle_member_ids", "schema_bundle_governance_sha256",
    "published_event_seq", "effective_at", "supersedes", "status",
]
MEMBER_REQUIRED = [
    "object_type", "schema_id", "schema_version", "schema_file_handle",
    "schema_file_identity", "schema_byte_sha256", "discriminator",
    "required_key_set", "status",
]


class DuplicateKeyError(ValueError):
    pass


def reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise DuplicateKeyError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=reject_duplicate_keys)


def walk(value: Any, path: str = "$") -> list[tuple[str, Any]]:
    found = [(path, value)]
    if isinstance(value, dict):
        for key, child in value.items():
            found.extend(walk(child, f"{path}.{key}"))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            found.extend(walk(child, f"{path}[{index}]"))
    return found


def resolve_local_ref(root_schema: dict[str, Any], ref: str) -> bool:
    if not ref.startswith("#"):
        return False
    if ref == "#":
        return True
    if not ref.startswith("#/"):
        return False
    current: Any = root_schema
    for raw in ref[2:].split("/"):
        token = raw.replace("~1", "/").replace("~0", "~")
        if isinstance(current, dict) and token in current:
            current = current[token]
        elif isinstance(current, list) and token.isdigit() and int(token) < len(current):
            current = current[int(token)]
        else:
            return False
    return True


def lint_schema(schema: Any, schema_path: Path) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(schema, dict):
        return {"errors": ["top-level schema is not an object"], "warnings": []}

    if schema.get("$schema") != "https://json-schema.org/draft/2020-12/schema":
        errors.append("$schema is not Draft 2020-12")
    if not isinstance(schema.get("$id"), str) or not schema.get("$id"):
        errors.append("$id missing or invalid")

    for pointer, value in walk(schema):
        if not isinstance(value, dict):
            continue
        # A JSON Schema `properties` map is not itself a schema.  Its child
        # values are inspected individually below.
        if pointer.endswith(".properties"):
            continue
        if "patternProperties" in value:
            errors.append(f"{pointer}: patternProperties is forbidden")
        if "$ref" in value:
            ref = value["$ref"]
            if not isinstance(ref, str) or not resolve_local_ref(schema, ref):
                errors.append(f"{pointer}: unresolved or non-local $ref {ref!r}")
        if "type" in value:
            declared = value["type"]
            types = declared if isinstance(declared, list) else [declared]
            if not types or any(not isinstance(t, str) or t not in VALID_TYPES for t in types):
                errors.append(f"{pointer}: invalid type declaration {declared!r}")
            if isinstance(declared, list) and len(declared) != len(set(declared)):
                errors.append(f"{pointer}: duplicate type declaration")
        is_object_schema = value.get("type") == "object" or "properties" in value
        if is_object_schema:
            if value.get("additionalProperties") is not False:
                errors.append(f"{pointer}: additionalProperties must be false")
            if value.get("unevaluatedProperties") is not False:
                errors.append(f"{pointer}: unevaluatedProperties must be false")
            if "required" in value:
                required = value["required"]
                if not isinstance(required, list) or not required:
                    errors.append(f"{pointer}: required must be a non-empty array")
                else:
                    if len(required) != len(set(required)):
                        errors.append(f"{pointer}: duplicate required entries")
                    properties = value.get("properties", {})
                    if not isinstance(properties, dict):
                        errors.append(f"{pointer}: properties must be an object")
                    else:
                        for key in required:
                            if not isinstance(key, str) or key not in properties:
                                errors.append(f"{pointer}: required key {key!r} absent from properties")
            else:
                errors.append(f"{pointer}: object schema missing explicit required")

    if schema.get("additionalProperties") is not False:
        errors.append("$: top-level additionalProperties must be false")
    if schema.get("unevaluatedProperties") is not False:
        errors.append("$: top-level unevaluatedProperties must be false")
    if not isinstance(schema.get("required"), list) or not schema.get("required"):
        errors.append("$: top-level required missing or empty")

    properties = schema.get("properties", {})
    if isinstance(properties, dict):
        expected_discriminator = "receipt_type" if "receipt_type" in properties else "object_type"
        if schema.get("x-discriminator") != expected_discriminator:
            errors.append(f"$: x-discriminator must be {expected_discriminator!r}")

    return {"errors": errors, "warnings": warnings}


def main() -> int:
    errors: list[str] = []
    warnings: list[str] = []
    duplicate_keys = 0
    sha_mismatches: list[str] = []
    schema_results: list[dict[str, Any]] = []

    try:
        manifest = load_json(MANIFEST)
    except Exception as exc:
        report = {
            "tool": "schema_lint",
            "status": "FAIL",
            "linted_at": datetime.now(timezone.utc).isoformat(),
            "errors": [f"manifest load failed: {exc}"],
            "warnings": [],
        }
        REPORT.write_text(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False, sort_keys=True))
        return 1

    if not isinstance(manifest, dict):
        errors.append("manifest top-level is not an object")
        manifest = {}
    for key in MANIFEST_REQUIRED:
        if key not in manifest:
            errors.append(f"manifest missing required field: {key}")
    if manifest.get("status") not in {"PENDING_FINALIZATION", "CANDIDATE_NOT_AUTHORITATIVE", "IMMUTABLE"}:
        errors.append("manifest status is invalid")
    if manifest.get("status") == "CANDIDATE_NOT_AUTHORITATIVE":
        if manifest.get("schema_bundle_governance_sha256") is not None:
            errors.append("candidate manifest must keep schema_bundle_governance_sha256 null")
        candidate_payload = {
            key: value for key, value in manifest.items()
            if key not in {"schema_bundle_governance_sha256", "candidate_manifest_sha256"}
        }
        expected_candidate = hashlib.sha256(json.dumps(
            candidate_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")).hexdigest()
        if manifest.get("candidate_manifest_sha256") != expected_candidate:
            errors.append("candidate_manifest_sha256 mismatch")
    else:
        governance_payload = {key: value for key, value in manifest.items() if key != "schema_bundle_governance_sha256"}
        expected_governance = hashlib.sha256(json.dumps(
            governance_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")).hexdigest()
        if manifest.get("schema_bundle_governance_sha256") != expected_governance:
            errors.append("schema_bundle_governance_sha256 mismatch")

    member_ids = manifest.get("schema_bundle_member_ids")
    if not isinstance(member_ids, list):
        errors.append("schema_bundle_member_ids is not an array")
        member_ids = []
    if len(member_ids) != 80:
        errors.append(f"schema_bundle_member_ids count={len(member_ids)}, expected 80")
    if len(member_ids) != len(set(member_ids)):
        errors.append("schema_bundle_member_ids contains duplicates")
    if set(member_ids) != set(EXPECTED_IDS):
        errors.append("schema_bundle_member_ids exact set mismatch")
    if member_ids != EXPECTED_IDS:
        warnings.append("schema_bundle_member_ids order differs from lint reference; order is not normative")

    members = manifest.get("members")
    if not isinstance(members, list):
        errors.append("manifest.members is not an array")
        members = []
    if len(members) != 80:
        errors.append(f"manifest.members count={len(members)}, expected 80")

    seen_ids: list[str] = []
    seen_paths: set[str] = set()
    for index, member in enumerate(members, 1):
        if not isinstance(member, dict):
            errors.append(f"member[{index}] is not an object")
            continue
        for key in MEMBER_REQUIRED:
            if key not in member:
                errors.append(f"member[{index}] missing field: {key}")
        object_type = member.get("object_type")
        if object_type not in EXPECTED_IDS:
            errors.append(f"member[{index}] invalid object_type: {object_type!r}")
        if isinstance(object_type, str):
            seen_ids.append(object_type)
        handle = member.get("schema_file_handle")
        if not isinstance(handle, str) or not handle.startswith("objects/") or ".." in Path(handle).parts:
            errors.append(f"member[{index}] invalid schema_file_handle: {handle!r}")
            continue
        if handle in seen_paths:
            errors.append(f"duplicate member path: {handle}")
        seen_paths.add(handle)
        path = ROOT / handle
        if not path.exists():
            errors.append(f"missing schema file: {handle}")
            continue
        try:
            raw = path.read_bytes()
            schema = load_json(path)
        except DuplicateKeyError as exc:
            duplicate_keys += 1
            errors.append(f"{handle}: {exc}")
            continue
        except Exception as exc:
            errors.append(f"{handle}: JSON parse failed: {exc}")
            continue
        actual_sha = hashlib.sha256(raw).hexdigest()
        if member.get("schema_byte_sha256") != actual_sha:
            sha_mismatches.append(handle)
            errors.append(f"{handle}: schema_byte_sha256 mismatch")
        identity = member.get("schema_file_identity")
        stat = path.stat()
        expected_identity = {
            "relative_path": handle,
            "size_bytes": int(stat.st_size),
            "sha256": actual_sha,
            "mode": int(stat.st_mode),
        }
        if not isinstance(identity, dict):
            errors.append(f"{handle}: schema_file_identity must be an object")
        else:
            for key, expected in expected_identity.items():
                if identity.get(key) != expected:
                    errors.append(f"{handle}: schema_file_identity.{key} mismatch")
        properties = schema.get("properties", {}) if isinstance(schema, dict) else {}
        expected_discriminator = (
            "receipt_type" if isinstance(properties, dict) and "receipt_type" in properties else "object_type"
        )
        if member.get("discriminator") != expected_discriminator:
            errors.append(f"{handle}: member discriminator must be {expected_discriminator!r}")
        result = lint_schema(schema, path)
        schema_results.append({"object_type": object_type, "path": handle, **result})
        for message in result["errors"]:
            errors.append(f"{handle}: {message}")
        for message in result["warnings"]:
            warnings.append(f"{handle}: {message}")

    if len(seen_ids) != 80 or set(seen_ids) != set(EXPECTED_IDS):
        errors.append("manifest member object_type set is not the exact 80 IDs")
    actual_files = sorted(path.name for path in OBJECTS.glob("*.schema.json")) if OBJECTS.exists() else []
    if len(actual_files) != 80:
        errors.append(f"objects/ schema file count={len(actual_files)}, expected 80")

    pending_fields = [
        key for key in [
            "schema_bundle_handle", "schema_bundle_file_identity", "schema_bundle_root_id",
            "schema_bundle_registry_sequence", "schema_bundle_member_set_handle",
            "schema_bundle_governance_sha256", "published_event_seq", "effective_at",
        ] if manifest.get(key) is None
    ]
    if pending_fields:
        warnings.append("manifest external bindings pending finalization: " + ", ".join(pending_fields))
    if manifest.get("status") == "PENDING_FINALIZATION":
        warnings.append("manifest status is PENDING_FINALIZATION; final hash and immutable status not yet applied")

    status = "PASS" if not errors else "FAIL"
    report = {
        "tool": "schema_lint",
        "status": status,
        "linted_at": datetime.now(timezone.utc).isoformat(),
        "manifest": str(MANIFEST),
        "manifest_sha256": hashlib.sha256(MANIFEST.read_bytes()).hexdigest(),
        "expected_object_count": 80,
        "member_count": len(members),
        "object_file_count": len(actual_files),
        "exact_id_set": set(member_ids) == set(EXPECTED_IDS) and len(member_ids) == 80,
        "duplicate_json_key_count": duplicate_keys,
        "schema_sha_mismatch_count": len(sha_mismatches),
        "schema_results": schema_results,
        "errors": errors,
        "warnings": warnings,
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "tool": "schema_lint",
        "status": status,
        "object_count": len(members),
        "file_count": len(actual_files),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "report": str(REPORT),
    }, ensure_ascii=False, sort_keys=True))
    return 0 if status == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())

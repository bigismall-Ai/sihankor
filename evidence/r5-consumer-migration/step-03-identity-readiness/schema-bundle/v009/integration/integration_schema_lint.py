#!/usr/bin/env python3
"""Cross-component integration lint for the S1/FIN v009 schema bundle.

The lint is read-only. It prints one JSON report to stdout and exits 0 on PASS,
1 on FAIL. It intentionally does not import or execute any other seat's lint.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Iterator


DRAFT_2020_12 = "https://json-schema.org/draft/2020-12/schema"
ADDENDUM010_SHA256 = "55ac1d8729264470f13fed9c041a4049184d43c55790a48d72065080e64f0ba7"

EXPECTED_OBJECT_IDS = [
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

B1_RECORD_IDS = {
    "API-03", "API-04", "PAGE-08", "PROV-08",
    "CRY-01", "CRY-02", "CRY-03", "CRY-04", "CRY-05", "CRY-06",
    "REG-02",
}

B1_NESTED_FILES = {
    "b1_expected.schema.json",
    "b1_observed.schema.json",
    "b1_before_sentinel.schema.json",
    "b1_after_sentinel.schema.json",
}

SIDECAR_REQUIRED_FIELDS = {
    "schema_id", "schema_version", "sidecar_id", "projection_id",
    "projection_algorithm_id", "projection_algorithm_version", "sidecar_role",
    "sidecar_authority", "sidecar_fallback_allowed", "source_authority_ref",
    "projection_status", "projection_event_seq", "projection_event_handle",
    "source_byte_sha256", "source_file_identity", "source_snapshot_handle",
    "source_snapshot_member_id", "source_canonical_path", "collector_binding",
    "collected_at", "collection_event_seq", "collection_event_handle",
    "projection_policy_id", "projection_policy_version", "row_id", "receipt_id",
    "receipt_type", "receipt_status", "operation_id", "target", "action",
    "gate_window_id", "custody_snapshot_handle", "validator_snapshot_handle",
    "dual_snapshot_binding_handle", "evidence_id", "assertion_id",
    "primary_evidence_id", "external_binding_ref",
    "external_binding_registry_sequence", "event_seq", "status", "lifecycle",
    "counts", "command", "cwd", "exit_code", "expected", "observed", "outcomes",
    "write_probe", "measured_deltas", "write_deltas", "before_sentinel",
    "after_sentinel", "production_sentinel_unchanged", "repo_sentinel_unchanged",
    "independent_zero_write", "head_before", "head_after", "worktree_status",
    "dependency_heads", "artifact_hashes", "executor", "reviewer", "session_id",
    "started_at", "finished_at", "tuple_fields", "rows", "content_rows",
    "target_rows", "dirfd_chain", "mount_chain", "ancestor_ordered_tuple",
    "supports_row_ids", "required_evidence_ids", "na_receipt_ids",
    "review_supports_row_ids", "allowed_registry_ids", "allowed_resolver_ids",
    "allowed_validator_ids", "allowed_ruleset_ids", "allowed_evidence_root_ids",
    "allowed_authority_root_ids", "snapshot_mount_id_set", "findings",
    "file_identity", "mount_id", "mount_generation", "openat_flags",
    "openat_result", "raw_bytes", "secret", "local_absolute_path", "pid",
    "temp_dir", "wall_clock_noise", "provider_internal_fields",
}

MAPPING_ACTION_ENUM = {"RENAME", "SPLIT", "DELETE", "KEEP", "DERIVE"}
SIDECAR_ACTION_ENUM = {"KEEP", "NORMALIZE", "EXCLUDE"}
SIDECAR_ARRAY_KIND_ENUM = {"NONE", "SET", "ORDERED_TUPLE", "MAP"}

RFD_OBJECTS = [
    "custody_snapshot", "validator_snapshot", "dual_snapshot_binding",
    "receipt_envelope", "gate_receipt_set", "freeze_record", "r25_attestation",
    "pre_reread_head_check", "reread_record", "cross_plane_message",
    "sidecar_projection_record", "supplement_record", "b1_summary_record",
]

RFD_FIELDS = [
    "custody_snapshot_handle", "validator_snapshot_handle",
    "dual_snapshot_binding_handle", "registry_root_envelope",
    "registry_binding_handle", "ruleset_handle", "receipt 对象",
    "gate_receipt_set_handle", "freeze_handle", "governance_sha256",
]

MANIFEST_REQUIRED = {
    "schema_bundle_handle", "schema_bundle_file_identity", "schema_bundle_root_id",
    "schema_bundle_registry_sequence", "schema_bundle_member_set_handle",
    "schema_bundle_member_ids", "schema_bundle_governance_sha256",
    "published_event_seq", "effective_at", "supersedes", "status", "members",
}

MEMBER_REQUIRED = {
    "object_type", "schema_id", "schema_version", "schema_file_handle",
    "schema_file_identity", "schema_byte_sha256", "discriminator",
    "required_key_set", "status",
}


class DuplicateKeyError(ValueError):
    """Raised when a JSON object contains the same key more than once."""


def reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise DuplicateKeyError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def walk(value: Any, pointer: str = "$") -> Iterator[tuple[str, Any]]:
    yield pointer, value
    if isinstance(value, dict):
        for key, child in value.items():
            yield from walk(child, f"{pointer}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from walk(child, f"{pointer}[{index}]")


def resolve_pointer(document: Any, fragment: str) -> bool:
    if fragment in {"", "#"}:
        return True
    if not fragment.startswith("#/"):
        return False
    current = document
    for raw in fragment[2:].split("/"):
        token = raw.replace("~1", "/").replace("~0", "~")
        if isinstance(current, dict) and token in current:
            current = current[token]
        elif isinstance(current, list) and token.isdigit() and int(token) < len(current):
            current = current[int(token)]
        else:
            return False
    return True


def is_object_schema(node: dict[str, Any]) -> bool:
    declared = node.get("type")
    return (
        declared == "object"
        or (isinstance(declared, list) and "object" in declared)
        or "properties" in node
    )


class IntegrationSchemaLinter:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self._json_cache: dict[Path, Any] = {}
        self.duplicate_json_key_count = 0
        self.target_package_export_violation_count = 0
        self.json_files_seen = 0
        self.schema_files_seen = 0

    def load_json(self, path: Path) -> Any:
        resolved = path.resolve()
        if resolved in self._json_cache:
            return self._json_cache[resolved]
        try:
            raw = resolved.read_text(encoding="utf-8")
            value = json.loads(raw, object_pairs_hook=reject_duplicate_keys)
        except DuplicateKeyError as exc:
            self.duplicate_json_key_count += 1
            raise
        except Exception as exc:
            raise ValueError(f"JSON parse failed: {exc}") from exc
        self._json_cache[resolved] = value
        return value

    def relative(self, path: Path) -> str:
        try:
            return str(path.resolve().relative_to(self.root))
        except ValueError:
            return str(path)

    def lint_all_json(self) -> None:
        for path in sorted(self.root.rglob("*.json")):
            self.json_files_seen += 1
            try:
                value = self.load_json(path)
            except DuplicateKeyError as exc:
                self.errors.append(f"{self.relative(path)}: {exc}")
                continue
            except ValueError as exc:
                self.errors.append(f"{self.relative(path)}: {exc}")
                continue
            for pointer, node in walk(value):
                if not isinstance(node, dict):
                    continue
                # A JSON Schema `properties` map contains property names as
                # keys and schemas as values.  A property named
                # `target_package_export` is therefore a schema definition,
                # not an instance value, and must not be literal-checked here.
                # Its child schema is still visited independently by walk().
                if pointer.endswith(".properties"):
                    continue
                for key, child in node.items():
                    if key == "target_package_export" and child is not False:
                        self.target_package_export_violation_count += 1
                        self.errors.append(
                            f"{self.relative(path)}:{pointer}.{key}: target_package_export must be false"
                        )

    def lint_objects_and_manifest(self) -> tuple[int, int]:
        objects_dir = self.root / "objects"
        object_files = sorted(objects_dir.glob("*.schema.json")) if objects_dir.exists() else []
        file_ids: list[str] = []
        for path in object_files:
            match = re.match(r"^(\d{2})-(.+)\.schema\.json$", path.name)
            if not match:
                self.errors.append(f"objects/{path.name}: invalid object schema filename")
                continue
            file_ids.append(match.group(2).replace("-", "_"))
        if len(object_files) != 80:
            self.errors.append(f"objects/ schema file count={len(object_files)}, expected 80")
        if len(file_ids) != len(set(file_ids)):
            self.errors.append("objects/ contains duplicate derived object IDs")
        if set(file_ids) != set(EXPECTED_OBJECT_IDS):
            self.errors.append("objects/ derived ID set is not the exact 80-object set")

        manifest_path = self.root / "schema_bundle_manifest.json"
        try:
            manifest = self.load_json(manifest_path)
        except Exception as exc:
            self.errors.append(f"schema_bundle_manifest.json: {exc}")
            return len(object_files), 0
        if not isinstance(manifest, dict):
            self.errors.append("schema_bundle_manifest.json: top level is not an object")
            return len(object_files), 0
        for key in sorted(MANIFEST_REQUIRED):
            if key not in manifest:
                self.errors.append(f"schema_bundle_manifest.json: missing field {key}")

        member_ids = manifest.get("schema_bundle_member_ids")
        if not isinstance(member_ids, list):
            self.errors.append("schema_bundle_manifest.json: schema_bundle_member_ids is not an array")
        else:
            if len(member_ids) != 80:
                self.errors.append(f"schema_bundle_member_ids count={len(member_ids)}, expected 80")
            if len(member_ids) != len(set(member_ids)):
                self.errors.append("schema_bundle_member_ids contains duplicates")
            if set(member_ids) != set(EXPECTED_OBJECT_IDS):
                self.errors.append("schema_bundle_member_ids exact set mismatch")

        members = manifest.get("members")
        if not isinstance(members, list):
            self.errors.append("schema_bundle_manifest.json: members is not an array")
            return len(object_files), 0
        if len(members) != 80:
            self.errors.append(f"schema_bundle_manifest.json: members count={len(members)}, expected 80")

        seen_ids: list[str] = []
        seen_handles: set[str] = set()
        for index, member in enumerate(members):
            if not isinstance(member, dict):
                self.errors.append(f"manifest.members[{index}] is not an object")
                continue
            for key in sorted(MEMBER_REQUIRED):
                if key not in member:
                    self.errors.append(f"manifest.members[{index}] missing field {key}")
            object_type = member.get("object_type")
            if object_type not in EXPECTED_OBJECT_IDS:
                self.errors.append(f"manifest.members[{index}] invalid object_type {object_type!r}")
            if isinstance(object_type, str):
                seen_ids.append(object_type)
            if member.get("schema_version") != "v009":
                self.errors.append(f"manifest.members[{index}] schema_version must be v009")
            if member.get("status") != "CURRENT":
                self.errors.append(f"manifest.members[{index}] status must be CURRENT")
            handle = member.get("schema_file_handle")
            if not isinstance(handle, str) or not handle.startswith("objects/") or ".." in Path(handle).parts:
                self.errors.append(f"manifest.members[{index}] invalid schema_file_handle {handle!r}")
                continue
            if handle in seen_handles:
                self.errors.append(f"manifest.members[{index}] duplicate schema_file_handle {handle}")
            seen_handles.add(handle)
            path = self.root / handle
            if not path.exists():
                self.errors.append(f"manifest.members[{index}] missing schema file {handle}")
                continue
            match = re.match(r"^(\d{2})-(.+)\.schema\.json$", path.name)
            if match and match.group(2).replace("-", "_") != object_type:
                self.errors.append(f"manifest.members[{index}] handle/object_type mismatch: {handle}")
        if len(seen_ids) != 80 or set(seen_ids) != set(EXPECTED_OBJECT_IDS):
            self.errors.append("manifest member object_type set is not the exact 80 IDs")
        if len(seen_ids) != len(set(seen_ids)):
            self.errors.append("manifest member object_type values contain duplicates")
        return len(object_files), len(members)

    def lint_b1(self) -> tuple[int, int]:
        b1_dir = self.root / "b1"
        record_files = sorted(b1_dir.glob("record.*.schema.json")) if b1_dir.exists() else []
        record_ids: list[str] = []
        for path in record_files:
            match = re.match(r"^record\.(.+)\.schema\.json$", path.name)
            if not match:
                self.errors.append(f"b1/{path.name}: invalid B1 record filename")
                continue
            record_ids.append(match.group(1))
        if len(record_files) != 11:
            self.errors.append(f"b1/ record schema count={len(record_files)}, expected 11")
        if len(record_ids) != len(set(record_ids)):
            self.errors.append("b1/ contains duplicate record IDs")
        if set(record_ids) != B1_RECORD_IDS:
            self.errors.append("b1/ record ID set is not the exact 11-ID set")
        missing_nested = sorted(B1_NESTED_FILES - {path.name for path in b1_dir.glob("*.schema.json")})
        if missing_nested:
            self.errors.append("b1/ missing nested schemas: " + ", ".join(missing_nested))
        return len(record_files), len(B1_NESTED_FILES) - len(missing_nested)

    def lint_sidecar(self) -> int:
        inventory_path = self.root / "sidecar" / "sidecar_field_projection_inventory.v010.json"
        try:
            inventory = self.load_json(inventory_path)
        except Exception as exc:
            self.errors.append(f"sidecar inventory: {exc}")
            return 0
        if not isinstance(inventory, dict):
            self.errors.append("sidecar inventory: top level is not an object")
            return 0
        fields = inventory.get("fields")
        non_gate_fields = inventory.get("non_gate_support_fields")
        if not isinstance(fields, list):
            self.errors.append("sidecar inventory: fields is not an array")
            fields = []
        if not isinstance(non_gate_fields, list):
            self.errors.append("sidecar inventory: non_gate_support_fields is not an array")
            non_gate_fields = []
        if "field_count" in inventory and inventory["field_count"] != len(fields):
            self.errors.append("sidecar inventory: field_count does not match fields length")
        if "active_field_count" in inventory and inventory["active_field_count"] != len(fields):
            self.errors.append("sidecar inventory: active_field_count does not match fields length")
        if "non_gate_support_field_count" in inventory and inventory["non_gate_support_field_count"] != len(non_gate_fields):
            self.errors.append("sidecar inventory: non_gate_support_field_count does not match non_gate_support_fields length")

        seen_fields: list[str] = []
        for index, field in enumerate(fields):
            if not isinstance(field, dict):
                self.errors.append(f"sidecar inventory fields[{index}] is not an object")
                continue
            source_field = field.get("source_field_path")
            if not isinstance(source_field, str) or not source_field:
                self.errors.append(f"sidecar inventory fields[{index}] has invalid source_field_path")
            else:
                seen_fields.append(source_field)
            if field.get("projection_action") not in SIDECAR_ACTION_ENUM:
                self.errors.append(f"sidecar inventory fields[{index}] invalid projection_action")
            if field.get("array_kind") not in SIDECAR_ARRAY_KIND_ENUM:
                self.errors.append(f"sidecar inventory fields[{index}] invalid array_kind")
            if field.get("authority_plane") != "AUTHORITY":
                self.errors.append(f"sidecar inventory fields[{index}] authority_plane must be AUTHORITY")
            if field.get("target_package_export") is not False:
                self.errors.append(f"sidecar inventory fields[{index}] target_package_export must be false")

        seen_non_gate_fields: list[str] = []
        for index, field in enumerate(non_gate_fields):
            if not isinstance(field, dict):
                self.errors.append(f"sidecar inventory non_gate_support_fields[{index}] is not an object")
                continue
            source_field = field.get("source_field_path")
            if not isinstance(source_field, str) or not source_field:
                self.errors.append(f"sidecar inventory non_gate_support_fields[{index}] has invalid source_field_path")
            else:
                seen_non_gate_fields.append(source_field)
            if field.get("status") != "NON_GATE_SUPPORT":
                self.errors.append(f"sidecar inventory non_gate_support_fields[{index}] status must be NON_GATE_SUPPORT")
            if field.get("support_class") != "NON_GATE_SUPPORT":
                self.errors.append(f"sidecar inventory non_gate_support_fields[{index}] support_class must be NON_GATE_SUPPORT")
            if not isinstance(field.get("reason"), str) or not field["reason"]:
                self.errors.append(f"sidecar inventory non_gate_support_fields[{index}] reason is required")

        if len(seen_fields) != len(set(seen_fields)):
            self.errors.append("sidecar inventory fields contains duplicate source_field_path values")
        if len(seen_non_gate_fields) != len(set(seen_non_gate_fields)):
            self.errors.append("sidecar inventory non_gate_support_fields contains duplicate source_field_path values")
        overlap = sorted(set(seen_fields) & set(seen_non_gate_fields))
        if overlap:
            self.errors.append(
                "sidecar inventory fields and non_gate_support_fields are not mutually exclusive: "
                + ", ".join(overlap)
            )
        covered_fields = set(seen_fields) | set(seen_non_gate_fields)
        missing = sorted(SIDECAR_REQUIRED_FIELDS - covered_fields)
        extra = sorted(covered_fields - SIDECAR_REQUIRED_FIELDS)
        if missing:
            self.errors.append("sidecar inventory missing required fields: " + ", ".join(missing))
        if extra:
            self.errors.append("sidecar inventory contains unexpected required fields: " + ", ".join(extra))
        return len(covered_fields)

    def lint_mapping_and_rfd(self) -> None:
        mapping_path = self.root / "mappings" / "v007_to_v009_mapping_inventory.json"
        try:
            mapping = self.load_json(mapping_path)
        except Exception as exc:
            self.errors.append(f"mapping inventory: {exc}")
            mapping = None
        if isinstance(mapping, dict):
            if mapping.get("source_addendum_sha256") != ADDENDUM010_SHA256:
                self.errors.append("mapping inventory: source Addendum010 SHA mismatch")
            if set(mapping.get("mapping_action_enum", [])) != MAPPING_ACTION_ENUM:
                self.errors.append("mapping inventory: action enum is not closed and exact")
            object_types = mapping.get("object_types")
            if not isinstance(object_types, list) or len(object_types) != 80 or set(object_types) != set(EXPECTED_OBJECT_IDS):
                self.errors.append("mapping inventory: object_types is not the exact 80-object set")
            mappings = mapping.get("mappings")
            if not isinstance(mappings, list):
                self.errors.append("mapping inventory: mappings is not an array")
                mappings = []
            if any(entry.get("mapping_action") not in MAPPING_ACTION_ENUM for entry in mappings if isinstance(entry, dict)):
                self.errors.append("mapping inventory: contains an action outside the closed set")
            baseline = {
                entry.get("old_object_type")
                for entry in mappings
                if isinstance(entry, dict)
                and entry.get("old_field_path") == "$"
                and entry.get("mapping_action") == "KEEP"
            }
            if baseline != set(EXPECTED_OBJECT_IDS):
                self.errors.append("mapping inventory: missing baseline KEEP for one or more of the 80 objects")

            def targets(old_object: str, old_field: str, action: str) -> set[tuple[Any, Any]]:
                return {
                    (entry.get("new_object_type"), entry.get("new_field_path"))
                    for entry in mappings
                    if isinstance(entry, dict)
                    and entry.get("old_object_type") == old_object
                    and entry.get("old_field_path") == old_field
                    and entry.get("mapping_action") == action
                }

            if targets("snapshot_binding", "snapshot_handle", "SPLIT") != {
                ("dual_snapshot_binding", "custody_snapshot_handle"),
                ("dual_snapshot_binding", "validator_snapshot_handle"),
                ("dual_snapshot_binding", "dual_snapshot_binding_handle"),
            }:
                self.errors.append("mapping inventory: minimum snapshot_handle SPLIT rule missing or incomplete")
            for root_field in (
                "authority_registry_root_handle",
                "validator_registry_root_handle",
                "evidence_registry_root_handle",
                "ruleset_registry_root_handle",
            ):
                if targets("registry_root", root_field, "DERIVE") != {
                    ("registry_root_envelope", "registry_root_envelope")
                }:
                    self.errors.append(f"mapping inventory: minimum DERIVE rule missing for {root_field}")
            if targets("na_receipt", "na_receipt_id", "DELETE") != {("na_receipt", None)}:
                self.errors.append("mapping inventory: minimum na_receipt_id DELETE rule missing")
            if targets("na_receipt", "receipt_id", "KEEP") != {("na_receipt", "receipt_id")}:
                self.errors.append("mapping inventory: canonical receipt_id KEEP rule missing")
            if targets("review_entry", "review_supports_row_ids", "RENAME") != {
                ("review_entry", "supports_row_ids")
            }:
                self.errors.append("mapping inventory: minimum review_supports_row_ids RENAME rule missing")
            for deleted_field in ("registry_id", "registry_sequence", "registry_root_handle"):
                if targets("validator_snapshot", deleted_field, "DELETE") != {("validator_snapshot", None)}:
                    self.errors.append(f"mapping inventory: minimum validator_snapshot DELETE missing for {deleted_field}")
            if targets("freeze_record", "freeze_event_handle", "KEEP") != {("freeze_record", "freeze_event_handle")}:
                self.errors.append("mapping inventory: minimum freeze_event_handle KEEP rule missing")
            if targets("freeze_record", "freeze_event_handle", "DERIVE") != {("freeze_record", "freeze_handle")}:
                self.errors.append("mapping inventory: minimum external freeze_handle DERIVE rule missing")
            if targets("receipt_envelope", "snapshot_handle", "RENAME") != {
                ("receipt_envelope", "validator_snapshot_handle")
            }:
                self.errors.append("mapping inventory: minimum receipt_envelope snapshot_handle RENAME rule missing")
            if targets("freeze_record", "gate_snapshot_handle", "RENAME") != {
                ("freeze_record", "validator_snapshot_handle")
            }:
                self.errors.append("mapping inventory: minimum freeze_record gate_snapshot_handle RENAME rule missing")

        rfd_path = self.root / "mappings" / "snapshot_rfd_matrix.json"
        try:
            rfd = self.load_json(rfd_path)
        except Exception as exc:
            self.errors.append(f"RFD matrix: {exc}")
            rfd = None
        if isinstance(rfd, dict):
            if rfd.get("source_addendum_sha256") != ADDENDUM010_SHA256:
                self.errors.append("RFD matrix: source Addendum010 SHA mismatch")
            if rfd.get("objects") != RFD_OBJECTS or rfd.get("object_count") != 13:
                self.errors.append("RFD matrix: object list/count is not the exact 13-object set")
            if set(rfd.get("fields", [])) != set(RFD_FIELDS) or rfd.get("field_count") != 10:
                self.errors.append("RFD matrix: field list/count is not the exact 10-field set")
            matrix = rfd.get("matrix")
            if not isinstance(matrix, dict):
                self.errors.append("RFD matrix: matrix is not an object")
            else:
                if set(matrix) != set(RFD_FIELDS):
                    self.errors.append("RFD matrix: matrix row set mismatch")
                for field in RFD_FIELDS:
                    row = matrix.get(field)
                    if not isinstance(row, dict):
                        self.errors.append(f"RFD matrix: row {field!r} is not an object")
                        continue
                    if set(row) != set(RFD_OBJECTS):
                        self.errors.append(f"RFD matrix: row {field!r} object set mismatch")
                    for value in row.values():
                        if value not in {"R", "F", "D"}:
                            self.errors.append(f"RFD matrix: row {field!r} contains invalid value {value!r}")

    def resolve_ref(self, schema_path: Path, root_schema: Any, ref: Any) -> bool:
        if not isinstance(ref, str) or not ref:
            return False
        if ref.startswith("#"):
            return resolve_pointer(root_schema, ref)
        if "://" in ref or Path(ref).is_absolute():
            return False
        path_part, separator, fragment = ref.partition("#")
        target_path = (schema_path.parent / path_part).resolve()
        try:
            target_path.relative_to(self.root)
        except ValueError:
            return False
        try:
            target_schema = self.load_json(target_path)
        except Exception:
            return False
        if not separator or not fragment:
            return True
        return resolve_pointer(target_schema, "#" + fragment)

    def lint_schemas(self) -> None:
        for path in sorted(self.root.rglob("*.schema.json")):
            self.schema_files_seen += 1
            try:
                schema = self.load_json(path)
            except Exception as exc:
                self.errors.append(f"{self.relative(path)}: {exc}")
                continue
            if not isinstance(schema, dict):
                self.errors.append(f"{self.relative(path)}: top-level schema is not an object")
                continue
            if schema.get("$schema") != DRAFT_2020_12:
                self.errors.append(f"{self.relative(path)}: $schema is not Draft 2020-12")
            for pointer, node in walk(schema):
                if not isinstance(node, dict):
                    continue
                if "patternProperties" in node:
                    self.errors.append(f"{self.relative(path)}:{pointer}: patternProperties is forbidden")
                if "$ref" in node and not self.resolve_ref(path, schema, node["$ref"]):
                    self.errors.append(f"{self.relative(path)}:{pointer}: unresolved or non-local $ref {node['$ref']!r}")
                if is_object_schema(node):
                    additional = node.get("additionalProperties")
                    property_names = node.get("propertyNames")
                    closed_map = (
                        isinstance(additional, dict)
                        and isinstance(property_names, dict)
                        and property_names.get("type") == "string"
                        and property_names.get("minLength", 0) >= 1
                    )
                    if additional is not False and not closed_map:
                        self.errors.append(
                            f"{self.relative(path)}:{pointer}: additionalProperties must be false "
                            "or a closed-map value schema with constrained propertyNames"
                        )
                    if node.get("unevaluatedProperties") is not False:
                        self.errors.append(f"{self.relative(path)}:{pointer}: unevaluatedProperties must be false")

    def run(self) -> dict[str, Any]:
        if not self.root.exists() or not self.root.is_dir():
            self.errors.append(f"input root does not exist or is not a directory: {self.root}")
            return self.report(0, 0, 0, 0, 0)
        self.lint_all_json()
        object_count, member_count = self.lint_objects_and_manifest()
        b1_record_count, b1_nested_count = self.lint_b1()
        sidecar_field_count = self.lint_sidecar()
        self.lint_mapping_and_rfd()
        self.lint_schemas()
        return self.report(
            object_count,
            member_count,
            b1_record_count,
            b1_nested_count,
            sidecar_field_count,
        )

    def report(
        self,
        object_count: int,
        member_count: int,
        b1_record_count: int,
        b1_nested_count: int,
        sidecar_field_count: int,
    ) -> dict[str, Any]:
        return {
            "tool": "integration_schema_lint",
            "status": "PASS" if not self.errors else "FAIL",
            "root": str(self.root),
            "counts": {
                "json_files_seen": self.json_files_seen,
                "schema_files_seen": self.schema_files_seen,
                "object_schema_files": object_count,
                "manifest_members": member_count,
                "b1_record_schemas": b1_record_count,
                "b1_nested_schemas": b1_nested_count,
                "sidecar_inventory_fields": sidecar_field_count,
                "duplicate_json_keys": self.duplicate_json_key_count,
                "target_package_export_violations": self.target_package_export_violation_count,
            },
            "errors": self.errors,
            "warnings": self.warnings,
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("v009_root", type=Path, help="Path to the v009 schema bundle root")
    args = parser.parse_args(argv)
    report = IntegrationSchemaLinter(args.v009_root).run()
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())

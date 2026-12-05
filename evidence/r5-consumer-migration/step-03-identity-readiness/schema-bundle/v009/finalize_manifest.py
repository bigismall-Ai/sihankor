#!/usr/bin/env python3
"""Finalize the v009 schema bundle only after every materialization gate passes.

Dry-run by default.  With --apply, the manifest is updated atomically only when
all gates PASS and external bindings are supplied.  This tool never runs B1,
sidecar, mappings or integration tests; it verifies their existing artifacts.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

from identity_utils import (
    candidate_manifest_sha256,
    collect_external_artifacts,
    governance_sha256,
    read_fd_identity,
    sha256_bytes,
)
from schema_lint import load_json, lint_schema, reject_duplicate_keys

ROOT = Path(__file__).resolve().parent
EXPECTED_OBJECT_COUNT = 80
SCHEMA_ID = "s1-fin-gate"
SCHEMA_VERSION = "v009"

B1_IDS = [
    "API-03", "API-04", "PAGE-08", "PROV-08",
    "CRY-01", "CRY-02", "CRY-03", "CRY-04", "CRY-05", "CRY-06", "REG-02",
]
B1_REQUIRED = [
    "b1_summary.schema.json",
    "b1_expected.schema.json",
    "b1_observed.schema.json",
    "b1_before_sentinel.schema.json",
    "b1_after_sentinel.schema.json",
    "b1_id_mapping.schema.json",
] + [f"record.{item}.schema.json" for item in B1_IDS] + [
    "SHA256SUMS",
    "focused-test.exitcode.txt",
]
SIDECAR_REQUIRED = [
    "sidecar_record.schema.json",
    "projection_collector_binding.schema.json",
    "sidecar_field_projection_inventory.v010.json",
    "focused-test.exit.txt",
]
MAPPINGS_REQUIRED = [
    "v007_to_v009_mapping_inventory.json",
    "snapshot_rfd_matrix.json",
    "focused-test.exit.txt",
]
INTEGRATION_REQUIRED = [
    "integration-report.json",
]
EXTERNAL_BINDING_FIELDS = [
    "schema_bundle_handle",
    "schema_bundle_file_identity",
    "schema_bundle_root_id",
    "schema_bundle_registry_sequence",
    "schema_bundle_member_set_handle",
    "published_event_seq",
    "effective_at",
]


def candidate_file_identity(path: Path, relative_path: str) -> dict[str, Any]:
    _, identity = read_fd_identity(path, relative_path)
    return identity


def gate(name: str, errors: list[str], details: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "gate": name,
        "status": "PASS" if not errors else "FAIL",
        "errors": errors,
        "details": details or {},
    }


def parse_sha256sums(path: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    for line_number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            raise ValueError(f"{path}:{line_number}: malformed SHA256SUMS line")
        digest, relative = parts[0], parts[1].lstrip("*")
        if len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest):
            raise ValueError(f"{path}:{line_number}: invalid SHA-256")
        result[relative] = digest
    return result


def evaluate_core(root: Path, manifest: dict[str, Any]) -> tuple[dict[str, Any], dict[str, dict[str, Any]], list[str]]:
    errors: list[str] = []
    object_dir = root / "objects"
    schema_files = sorted(object_dir.glob("*.schema.json")) if object_dir.exists() else []
    if len(schema_files) != EXPECTED_OBJECT_COUNT:
        errors.append(f"objects/ schema file count={len(schema_files)}, expected {EXPECTED_OBJECT_COUNT}")

    members = manifest.get("members")
    if not isinstance(members, list):
        errors.append("manifest.members is not an array")
        members = []
    member_ids = manifest.get("schema_bundle_member_ids")
    if not isinstance(member_ids, list):
        errors.append("schema_bundle_member_ids is not an array")
        member_ids = []
    if len(member_ids) != EXPECTED_OBJECT_COUNT:
        errors.append(f"schema_bundle_member_ids count={len(member_ids)}, expected {EXPECTED_OBJECT_COUNT}")
    if len(member_ids) != len(set(member_ids)):
        errors.append("schema_bundle_member_ids contains duplicates")

    by_type: dict[str, dict[str, Any]] = {}
    for member in members:
        if isinstance(member, dict) and isinstance(member.get("object_type"), str):
            by_type[member["object_type"]] = member
    if set(by_type) != set(member_ids):
        errors.append("manifest member object_type set differs from schema_bundle_member_ids")

    recomputed: dict[str, dict[str, Any]] = {}
    for path in schema_files:
        relative = path.relative_to(root).as_posix()
        try:
            raw, identity = read_fd_identity(path, relative)
            schema = json.loads(raw, object_pairs_hook=reject_duplicate_keys)
        except Exception as exc:
            errors.append(f"{relative}: JSON load failed: {exc}")
            continue
        result = lint_schema(schema, path)
        if result["errors"]:
            errors.extend(f"{relative}: {message}" for message in result["errors"])
        object_type = schema.get("title") if isinstance(schema, dict) else None
        if not isinstance(object_type, str):
            errors.append(f"{relative}: schema title missing")
            continue
        if object_type in recomputed:
            errors.append(f"duplicate object_type in objects/: {object_type}")
            continue
        member = by_type.get(object_type, {})
        if member.get("schema_file_handle") not in (None, relative):
            errors.append(f"{relative}: manifest path mismatch for {object_type}")
        actual_sha = identity["sha256"]
        if member.get("schema_byte_sha256") not in (None, actual_sha):
            errors.append(f"{relative}: schema_byte_sha256 drift for {object_type}")
        if member.get("schema_file_identity") not in (None, identity):
            errors.append(f"{relative}: schema_file_identity drift for {object_type}")
        recomputed[object_type] = {
            "object_type": object_type,
            "schema_id": SCHEMA_ID,
            "schema_version": SCHEMA_VERSION,
            "schema_file_handle": relative,
            "schema_file_identity": identity,
            "schema_byte_sha256": actual_sha,
            "discriminator": member.get("discriminator"),
            "required_key_set": sorted(schema.get("required", [])),
            "status": "CURRENT",
        }

    if set(recomputed) != set(member_ids):
        errors.append("objects/ exact object ID set differs from manifest")
    if len(recomputed) != EXPECTED_OBJECT_COUNT:
        errors.append(f"recomputed object count={len(recomputed)}, expected {EXPECTED_OBJECT_COUNT}")
    return gate("core_objects", errors, {"object_count": len(recomputed)}), recomputed, member_ids


def evaluate_core_lint(root: Path, manifest_path: Path) -> dict[str, Any]:
    errors: list[str] = []
    report_path = root / "schema_lint_report.json"
    if not report_path.exists():
        return gate("core_lint_report", ["schema_lint_report.json missing"])
    try:
        report = load_json(report_path)
    except Exception as exc:
        return gate("core_lint_report", [f"schema_lint_report.json load failed: {exc}"])
    if report.get("status") != "PASS":
        errors.append("schema_lint_report.status is not PASS")
    if report.get("errors"):
        errors.append("schema_lint_report.errors is not empty")
    if report.get("exact_id_set") is not True:
        errors.append("schema_lint_report.exact_id_set is not true")
    if report.get("member_count") != EXPECTED_OBJECT_COUNT:
        errors.append("schema_lint_report.member_count is not 80")
    if report.get("object_file_count") != EXPECTED_OBJECT_COUNT:
        errors.append("schema_lint_report.object_file_count is not 80")
    if report.get("duplicate_json_key_count") != 0:
        errors.append("schema_lint_report.duplicate_json_key_count is not 0")
    if report.get("schema_sha_mismatch_count") != 0:
        errors.append("schema_lint_report.schema_sha_mismatch_count is not 0")
    try:
        _, manifest_identity = read_fd_identity(manifest_path, "schema_bundle_manifest.json")
    except Exception as exc:
        return gate("core_lint_report", [f"manifest identity read failed: {exc}"])
    current_manifest_sha = manifest_identity["sha256"]
    if report.get("manifest_sha256") != current_manifest_sha:
        errors.append("schema_lint_report.manifest_sha256 is stale")
    return gate("core_lint_report", errors, {"manifest_sha256": current_manifest_sha})


def evaluate_b1(root: Path) -> dict[str, Any]:
    errors: list[str] = []
    directory = root / "b1"
    for relative in B1_REQUIRED:
        if not (directory / relative).is_file():
            errors.append(f"missing b1/{relative}")
    exit_path = directory / "focused-test.exitcode.txt"
    if exit_path.exists() and exit_path.read_text(encoding="utf-8").strip() != "0":
        errors.append("b1 focused test exit code is not 0")
    sums_path = directory / "SHA256SUMS"
    if sums_path.exists():
        try:
            expected = parse_sha256sums(sums_path)
            for relative, digest in expected.items():
                path = directory / relative
                if not path.is_file():
                    errors.append(f"b1/SHA256SUMS references missing file: {relative}")
                elif sha256_bytes(path.read_bytes()) != digest:
                    errors.append(f"b1 hash drift: {relative}")
            listed_schemas = {name for name in expected if name.endswith(".schema.json")}
            actual_schemas = {path.name for path in directory.glob("*.schema.json")}
            if listed_schemas != actual_schemas:
                errors.append("b1/SHA256SUMS schema set does not match b1/*.schema.json")
        except Exception as exc:
            errors.append(f"b1/SHA256SUMS invalid: {exc}")
    return gate("b1", errors, {"required_files": len(B1_REQUIRED)})


def evaluate_simple_directory(root: Path, name: str, required: list[str], exit_file: str) -> dict[str, Any]:
    errors: list[str] = []
    directory = root / name
    for relative in required:
        if not (directory / relative).is_file():
            errors.append(f"missing {name}/{relative}")
    exit_path = directory / exit_file
    if exit_path.exists() and exit_path.read_text(encoding="utf-8").strip() != "0":
        errors.append(f"{name} focused test exit code is not 0")
    return gate(name, errors, {"required_files": len(required)})


def evaluate_integration(root: Path) -> dict[str, Any]:
    errors: list[str] = []
    directory = root / "integration"
    for relative in INTEGRATION_REQUIRED:
        if not (directory / relative).is_file():
            errors.append(f"missing integration/{relative}")
    report_path = directory / "integration-report.json"
    if report_path.exists():
        try:
            report = load_json(report_path)
            if report.get("status") != "PASS":
                errors.append("integration-report.status is not PASS")
            if report.get("errors"):
                errors.append("integration-report.errors is not empty")
        except Exception as exc:
            errors.append(f"integration-report.json load failed: {exc}")
    return gate("integration", errors)


def evaluate_external_bindings(bindings: dict[str, Any] | None, manifest_path: Path) -> dict[str, Any]:
    errors: list[str] = []
    bindings = bindings or {}
    expected_fields = set(EXTERNAL_BINDING_FIELDS)
    actual_fields = set(bindings)
    if actual_fields != expected_fields:
        missing = sorted(expected_fields - actual_fields)
        extra = sorted(actual_fields - expected_fields)
        if missing:
            errors.append("missing external binding: " + ", ".join(missing))
        if extra:
            errors.append("unexpected external binding fields: " + ", ".join(extra))
    for field in EXTERNAL_BINDING_FIELDS:
        if field in bindings and bindings[field] in (None, "", [], {}):
            errors.append(f"empty external binding: {field}")

    identity = bindings.get("schema_bundle_file_identity")
    expected_identity = candidate_file_identity(manifest_path, "schema_bundle_manifest.json")
    details: dict[str, Any] = {
        "candidate_manifest_sha256": expected_identity["sha256"],
        "candidate_identity_object": "EXTERNALLY_REGISTERED_CANDIDATE_RELEASE_ARTIFACT",
    }
    if not isinstance(identity, dict):
        errors.append("schema_bundle_file_identity must be an object")
        return gate("external_bindings", errors, details)
    if identity.get("object_role") != "EXTERNALLY_REGISTERED_CANDIDATE_RELEASE_ARTIFACT":
        errors.append("schema_bundle_file_identity.object_role must identify the externally registered candidate release artifact")
    expected_keys = set(expected_identity) | {"object_role"}
    if set(identity) != expected_keys:
        errors.append("schema_bundle_file_identity key set is not exact")
    for key, expected in expected_identity.items():
        if identity.get(key) != expected:
            errors.append(f"schema_bundle_file_identity.{key} does not match the current candidate manifest")
    return gate("external_bindings", errors, details)


def evaluate_registrar_record(
    root: Path,
    manifest_path: Path,
    manifest: dict[str, Any],
    bindings: dict[str, Any] | None,
    registrar_record: dict[str, Any] | None,
) -> dict[str, Any]:
    if registrar_record is None:
        return gate("registrar_record", [], {"checked": False, "status": "NOT_CHECKED"})

    errors: list[str] = []
    bindings = bindings or {}
    try:
        _, identity = read_fd_identity(manifest_path, "schema_bundle_manifest.json")
    except Exception as exc:
        return gate("registrar_record", [f"candidate read failed: {exc}"], {"checked": True})

    expected_identity = dict(identity)
    expected_identity["object_role"] = "EXTERNALLY_REGISTERED_CANDIDATE_RELEASE_ARTIFACT"
    if registrar_record.get("candidate_file_sha256") != identity["sha256"]:
        errors.append("registrar candidate_file_sha256 mismatch")
    if registrar_record.get("candidate_manifest_sha256") != candidate_manifest_sha256(manifest):
        errors.append("registrar candidate_manifest_sha256 mismatch")
    if registrar_record.get("schema_bundle_file_identity") != expected_identity:
        errors.append("registrar candidate identity mismatch")

    for field in (
        "schema_bundle_handle",
        "schema_bundle_root_id",
        "schema_bundle_registry_sequence",
        "schema_bundle_member_set_handle",
    ):
        if registrar_record.get(field) != bindings.get(field):
            errors.append(f"registrar {field} mismatch")

    head_sequence = registrar_record.get("schema_bundle_head_sequence")
    if not isinstance(head_sequence, int) or isinstance(head_sequence, bool) or head_sequence < 0:
        errors.append("registrar schema_bundle_head_sequence invalid")

    return gate("registrar_record", errors, {"checked": True})


def evaluate_bundle(
    root: Path,
    bindings: dict[str, Any] | None = None,
    registrar_record: dict[str, Any] | None = None,
) -> dict[str, Any]:
    root = root.resolve()
    manifest_path = root / "schema_bundle_manifest.json"
    if not manifest_path.exists():
        return {"status": "BLOCKED", "gates": [gate("manifest", ["schema_bundle_manifest.json missing"])], "errors": ["schema_bundle_manifest.json missing"]}
    try:
        manifest = load_json(manifest_path)
    except Exception as exc:
        return {"status": "BLOCKED", "gates": [gate("manifest", [f"manifest load failed: {exc}"])], "errors": [f"manifest load failed: {exc}"]}

    gates = [
        evaluate_core(root, manifest)[0],
        evaluate_core_lint(root, manifest_path),
        evaluate_b1(root),
        evaluate_simple_directory(root, "sidecar", SIDECAR_REQUIRED, "focused-test.exit.txt"),
        evaluate_simple_directory(root, "mappings", MAPPINGS_REQUIRED, "focused-test.exit.txt"),
        evaluate_integration(root),
        evaluate_external_bindings(bindings, manifest_path),
        evaluate_registrar_record(root, manifest_path, manifest, bindings, registrar_record),
    ]
    errors = [f"{item['gate']}: {message}" for item in gates for message in item["errors"]]
    status = "PASS" if not errors else "BLOCKED"

    _, recomputed, member_ids = evaluate_core(root, manifest)
    ordered_members = [recomputed[name] for name in member_ids if name in recomputed]
    artifacts = collect_external_artifacts(root)
    proposed = dict(manifest)
    proposed["schema_bundle_member_ids"] = member_ids
    proposed["members"] = ordered_members
    proposed["external_artifacts"] = artifacts
    proposed["status"] = "IMMUTABLE" if status == "PASS" else "PENDING_FINALIZATION"
    for field in EXTERNAL_BINDING_FIELDS:
        if bindings and field in bindings:
            proposed[field] = bindings[field]
    proposed["schema_bundle_governance_sha256"] = governance_sha256(proposed)

    registrar_gate = gates[-1]
    return {
        "status": status,
        "gates": gates,
        "errors": errors,
        "proposed_manifest": proposed,
        "governance_payload": {key: value for key, value in proposed.items() if key != "schema_bundle_governance_sha256"},
        "registrar_record_checked": registrar_gate["details"].get("checked") is True,
        "registrar_record_gate": (
            "NOT_CHECKED"
            if registrar_gate["details"].get("checked") is not True
            else registrar_gate["status"]
        ),
    }


def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def pre_apply_check(root: Path, bindings: dict[str, Any], registrar_record: dict[str, Any]) -> dict[str, Any]:
    errors: list[str] = []
    root = root.resolve()
    manifest_path = root / "schema_bundle_manifest.json"
    try:
        raw, candidate_identity = read_fd_identity(manifest_path, "schema_bundle_manifest.json")
        manifest = json.loads(raw, object_pairs_hook=reject_duplicate_keys)
    except Exception as exc:
        return {"status": "FAIL", "errors": [f"candidate manifest read failed: {exc}"]}
    if not isinstance(manifest, dict):
        return {"status": "FAIL", "errors": ["candidate manifest is not an object"]}

    candidate_sha = candidate_identity["sha256"]
    candidate_hash = candidate_manifest_sha256(manifest)
    if registrar_record.get("candidate_file_sha256") != candidate_sha:
        errors.append("registrar candidate_file_sha256 does not match the candidate file SHA")
    if registrar_record.get("candidate_manifest_sha256") != candidate_hash:
        errors.append("registrar candidate_manifest_sha256 does not match the canonical candidate manifest hash")

    expected_candidate_identity = dict(candidate_identity)
    expected_candidate_identity["object_role"] = "EXTERNALLY_REGISTERED_CANDIDATE_RELEASE_ARTIFACT"
    if registrar_record.get("schema_bundle_file_identity") != expected_candidate_identity:
        errors.append("registrar candidate file identity does not match the single-fd candidate identity")

    for field in (
        "schema_bundle_handle",
        "schema_bundle_root_id",
        "schema_bundle_registry_sequence",
        "schema_bundle_member_set_handle",
    ):
        if registrar_record.get(field) != bindings.get(field):
            errors.append(f"registrar {field} does not match the external binding")
    head_sequence = registrar_record.get("schema_bundle_head_sequence")
    if not isinstance(head_sequence, int) or isinstance(head_sequence, bool) or head_sequence < 0:
        errors.append("registrar schema_bundle_head_sequence is invalid")

    members = manifest.get("members")
    if not isinstance(members, list):
        errors.append("candidate manifest members is not an array")
        members = []
    recomputed_members: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for index, member in enumerate(members, 1):
        if not isinstance(member, dict):
            errors.append(f"candidate member[{index}] is not an object")
            continue
        handle = member.get("schema_file_handle")
        if not isinstance(handle, str) or not handle.startswith("objects/") or ".." in Path(handle).parts:
            errors.append(f"candidate member[{index}] has invalid schema_file_handle")
            continue
        try:
            member_raw, identity = read_fd_identity(root / handle, handle)
            schema = json.loads(member_raw, object_pairs_hook=reject_duplicate_keys)
        except Exception as exc:
            errors.append(f"{handle}: candidate member read failed: {exc}")
            continue
        if member.get("schema_byte_sha256") != identity["sha256"]:
            errors.append(f"{handle}: candidate member SHA drift")
        if member.get("schema_file_identity") not in (None, identity):
            errors.append(f"{handle}: candidate member identity drift")
        object_type = schema.get("title") if isinstance(schema, dict) else None
        if not isinstance(object_type, str):
            errors.append(f"{handle}: candidate member title missing")
            continue
        if object_type in seen_ids:
            errors.append(f"{handle}: duplicate candidate object_type {object_type}")
            continue
        seen_ids.add(object_type)
        recomputed_members.append({
            "object_type": object_type,
            "schema_id": SCHEMA_ID,
            "schema_version": SCHEMA_VERSION,
            "schema_file_handle": handle,
            "schema_file_identity": identity,
            "schema_byte_sha256": identity["sha256"],
            "discriminator": member.get("discriminator"),
            "required_key_set": sorted(schema.get("required", [])),
            "status": "CURRENT",
        })
    if len(recomputed_members) != EXPECTED_OBJECT_COUNT:
        errors.append(f"candidate member count={len(recomputed_members)}, expected {EXPECTED_OBJECT_COUNT}")

    try:
        artifacts = collect_external_artifacts(root)
    except Exception as exc:
        errors.append(f"external artifact recomputation failed: {exc}")
        artifacts = []
    registrar_artifacts = registrar_record.get("external_artifacts")
    if not isinstance(registrar_artifacts, list):
        errors.append("registrar external_artifacts is not an array")
    else:
        expected_artifacts = sorted(registrar_artifacts, key=lambda item: item.get("path", ""))
        if expected_artifacts != artifacts:
            errors.append("registrar external artifact SHA/identity set does not match current files")
    if "external_artifacts" in manifest and manifest.get("external_artifacts") != artifacts:
        errors.append("candidate manifest external_artifacts drift from current files")

    member_ids = manifest.get("schema_bundle_member_ids")
    if not isinstance(member_ids, list) or len(member_ids) != EXPECTED_OBJECT_COUNT or set(member_ids) != seen_ids:
        errors.append("candidate schema_bundle_member_ids do not match recomputed members")

    proposed = dict(manifest)
    proposed["schema_bundle_member_ids"] = member_ids
    proposed["members"] = recomputed_members
    proposed["external_artifacts"] = artifacts
    proposed["schema_bundle_head_sequence"] = head_sequence
    proposed["status"] = "IMMUTABLE"
    for field in EXTERNAL_BINDING_FIELDS:
        proposed[field] = bindings[field]
    proposed["schema_bundle_governance_sha256"] = governance_sha256(proposed)
    payload = (json.dumps(proposed, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    return {
        "status": "PASS" if not errors else "FAIL",
        "errors": errors,
        "candidate_manifest_sha256": candidate_sha,
        "candidate_canonical_sha256": candidate_hash,
        "candidate_file_identity": candidate_identity,
        "proposed_manifest": proposed,
        "payload": payload,
    }


def finalize(root: Path, bindings: dict[str, Any] | None = None, apply: bool = False, registrar_record: dict[str, Any] | None = None) -> dict[str, Any]:
    result = evaluate_bundle(root, bindings, registrar_record)
    if apply:
        if result["status"] != "PASS":
            result["applied"] = False
            result["apply_error"] = "refusing to write manifest while any gate is BLOCKED"
            return result
        if not isinstance(registrar_record, dict):
            result["applied"] = False
            result["apply_error"] = "registrar_record is required for apply"
            return result
        pre_apply = pre_apply_check(root, bindings or {}, registrar_record)
        result["pre_apply_gate"] = {
            "status": pre_apply["status"],
            "errors": pre_apply["errors"],
            "candidate_manifest_sha256": pre_apply.get("candidate_manifest_sha256"),
        }
        if pre_apply["status"] != "PASS":
            result["applied"] = False
            result["apply_error"] = "pre-apply single-fd identity gate failed"
            return result
        manifest_path = root / "schema_bundle_manifest.json"
        atomic_write(manifest_path, pre_apply["payload"])
        result["applied"] = True
        result["candidate_manifest_sha256"] = pre_apply["candidate_manifest_sha256"]
        result["manifest_sha256"] = sha256_bytes(pre_apply["payload"])
        result["post_apply_identity_receipt_required"] = True
        result["post_apply_identity_receipt_written_by_finalizer"] = False
    else:
        result["applied"] = False
    return result


def load_bindings(path: Path | None) -> dict[str, Any] | None:
    if path is None:
        return None
    return load_json(path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--bindings", type=Path, help="JSON file containing external manifest bindings")
    parser.add_argument("--registrar-record", type=Path, help="JSON file containing the externally registered candidate record")
    parser.add_argument("--apply", action="store_true", help="write manifest only when every gate passes")
    args = parser.parse_args(argv)

    try:
        bindings = load_bindings(args.bindings)
        registrar_record = load_bindings(args.registrar_record)
        result = finalize(args.root, bindings, args.apply, registrar_record)
    except Exception as exc:
        print(json.dumps({"tool": "finalize_manifest", "status": "FAIL", "error": str(exc)}, ensure_ascii=False, sort_keys=True))
        return 2

    summary = {
        "tool": "finalize_manifest",
        "status": result["status"],
        "applied": result.get("applied", False),
        "gates": result["gates"],
        "errors": result.get("errors", []),
        "proposed_governance_sha256": result.get("proposed_manifest", {}).get("schema_bundle_governance_sha256"),
        "pre_apply_gate": result.get("pre_apply_gate"),
        "registrar_record_checked": result.get("registrar_record_checked", False),
        "registrar_record_gate": result.get("registrar_record_gate", "NOT_CHECKED"),
    }
    if result.get("applied"):
        summary["candidate_manifest_sha256"] = result["candidate_manifest_sha256"]
        summary["manifest_sha256"] = result["manifest_sha256"]
        summary["post_apply_identity_receipt_required"] = True
        summary["post_apply_identity_receipt_written_by_finalizer"] = False
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Issue or independently verify a v009 post-apply identity receipt.

The receipt is append-only external evidence. It never modifies the manifest.
All file SHA/stat values are recomputed from disk; manifest self-reported values
are compared, never copied as measurements.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

from identity_utils import collect_external_artifacts, governance_sha256, read_fd_identity, sha256_bytes
from schema_lint import load_json, reject_duplicate_keys

ROOT = Path(__file__).resolve().parent
TOOL_VERSION = "post_apply_identity_receipt/v1"
CANDIDATE_ROLE = "EXTERNALLY_REGISTERED_CANDIDATE_RELEASE_ARTIFACT"
RECEIPT_SCHEMA_PATH = ROOT / "review" / "post_apply_identity_receipt.schema.json"
RECEIPT_CHECK_KEYS = (
    "final_status_immutable",
    "candidate_identity_bound",
    "candidate_role_valid",
    "two_phase_sha_separated",
    "handle_bound",
    "governance_sha_recomputed",
    "member_measurements_match",
    "artifact_measurements_match",
)


def validate_receipt(receipt: dict[str, Any], schema: dict[str, Any]) -> list[str]:
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    errors = sorted(
        validator.iter_errors(receipt),
        key=lambda error: tuple(str(part) for part in error.absolute_path),
    )
    return [
        f"receipt schema violation at {list(error.absolute_path)}: {error.message}"
        for error in errors
    ]


def failed_receipt(
    error: str,
    *,
    root: Path | None = None,
    reviewer: str = "receipt-construction-failure",
    reviewed_at: str | None = None,
) -> dict[str, Any]:
    return {
        "receipt_type": "post_apply_identity_receipt",
        "tool_version": TOOL_VERSION,
        "status": "FAIL",
        "reviewer": reviewer,
        "reviewed_at": reviewed_at or datetime.now(timezone.utc).isoformat(),
        "bundle_root": str((root or ROOT).resolve()),
        "candidate": {
            "file_sha256": None,
            "canonical_manifest_sha256": None,
            "file_identity": None,
            "schema_bundle_handle": None,
        },
        "final": {
            "manifest_sha256": None,
            "file_identity": None,
            "status": None,
            "governance_sha256": None,
            "schema_bundle_root_id": None,
            "schema_bundle_head_sequence": None,
            "schema_bundle_registry_sequence": None,
            "schema_bundle_member_set_handle": None,
            "members": [],
            "external_artifacts": [],
        },
        "handle_resolution": {
            "status": "FAIL",
            "method": "receipt_construction_failed",
            "schema_bundle_handle": None,
        },
        "checks": {key: False for key in RECEIPT_CHECK_KEYS},
        "errors": [error],
    }


def final_file_identity(path: Path) -> dict[str, Any]:
    _, identity = read_fd_identity(path, "schema_bundle_manifest.json")
    return identity


def measure_manifest(root: Path) -> tuple[dict[str, Any], list[str]]:
    errors: list[str] = []
    manifest_path = root / "schema_bundle_manifest.json"
    try:
        raw, final_identity = read_fd_identity(manifest_path, "schema_bundle_manifest.json")
        manifest = json.loads(raw, object_pairs_hook=reject_duplicate_keys)
    except Exception as exc:
        return {}, [f"final manifest read failed: {exc}"]
    if not isinstance(manifest, dict):
        return {}, ["final manifest is not an object"]

    members = manifest.get("members")
    if not isinstance(members, list):
        errors.append("final manifest members is not an array")
        members = []
    measured_members: list[dict[str, Any]] = []
    for index, member in enumerate(members, 1):
        if not isinstance(member, dict):
            errors.append(f"final member[{index}] is not an object")
            continue
        handle = member.get("schema_file_handle")
        if not isinstance(handle, str) or not handle.startswith("objects/") or ".." in Path(handle).parts:
            errors.append(f"final member[{index}] has invalid schema_file_handle")
            continue
        try:
            member_raw, identity = read_fd_identity(root / handle, handle)
            schema = json.loads(member_raw, object_pairs_hook=reject_duplicate_keys)
        except Exception as exc:
            errors.append(f"{handle}: final member read failed: {exc}")
            continue
        if member.get("schema_byte_sha256") != identity["sha256"]:
            errors.append(f"{handle}: final member SHA drift")
        if member.get("schema_file_identity") != identity:
            errors.append(f"{handle}: final member identity drift")
        measured_members.append({
            "object_type": schema.get("title") if isinstance(schema, dict) else None,
            "schema_file_handle": handle,
            "schema_byte_sha256": identity["sha256"],
            "schema_file_identity": identity,
        })
    if len(measured_members) != 80:
        errors.append(f"final measured member count={len(measured_members)}, expected 80")

    try:
        measured_artifacts = collect_external_artifacts(root)
    except Exception as exc:
        errors.append(f"final external artifact recomputation failed: {exc}")
        measured_artifacts = []
    if manifest.get("external_artifacts") != measured_artifacts:
        errors.append("final manifest external_artifacts drift from measured files")

    expected_governance = governance_sha256(manifest)
    if manifest.get("schema_bundle_governance_sha256") != expected_governance:
        errors.append("final governance SHA does not recompute")
    if manifest.get("status") != "IMMUTABLE":
        errors.append("final manifest status is not IMMUTABLE")

    return {
        "manifest": manifest,
        "final_identity": final_identity,
        "final_sha256": final_identity["sha256"],
        "members": measured_members,
        "external_artifacts": measured_artifacts,
        "governance_sha256": expected_governance,
    }, errors


def build_receipt(
    root: Path,
    bindings_path: Path,
    registrar_path: Path,
    reviewer: str,
    reviewed_at: str,
) -> tuple[dict[str, Any], int]:
    root = root.resolve()
    errors: list[str] = []
    try:
        bindings = load_json(bindings_path)
        registrar = load_json(registrar_path)
    except Exception as exc:
        return failed_receipt(
            f"binding load failed: {exc}",
            root=root,
            reviewer=reviewer,
            reviewed_at=reviewed_at,
        ), 1
    if not isinstance(bindings, dict) or not isinstance(registrar, dict):
        return failed_receipt(
            "bindings and registrar record must be objects",
            root=root,
            reviewer=reviewer,
            reviewed_at=reviewed_at,
        ), 1

    measured, measure_errors = measure_manifest(root)
    errors.extend(measure_errors)
    manifest = measured.get("manifest", {})
    candidate_identity = registrar.get("schema_bundle_file_identity")
    candidate_file_sha = registrar.get("candidate_file_sha256")
    candidate_hash = registrar.get("candidate_manifest_sha256")
    final_identity = measured.get("final_identity")
    final_sha = measured.get("final_sha256")

    if not isinstance(candidate_identity, dict) or candidate_identity.get("object_role") != CANDIDATE_ROLE:
        errors.append("registrar candidate identity or object_role is invalid")
    if manifest.get("schema_bundle_file_identity") != candidate_identity:
        errors.append("final manifest candidate identity does not match registrar record")
    if not candidate_file_sha or not candidate_hash:
        errors.append("registrar candidate file SHA or canonical manifest SHA is missing")
    if candidate_file_sha == final_sha:
        errors.append("candidate and final file SHA are identical; two-phase separation is not proven")

    handle = bindings.get("schema_bundle_handle")
    root_id = bindings.get("schema_bundle_root_id")
    registry_sequence = bindings.get("schema_bundle_registry_sequence")
    member_set_handle = bindings.get("schema_bundle_member_set_handle")
    head_sequence = registrar.get("schema_bundle_head_sequence")
    for field, value in (
        ("schema_bundle_handle", handle),
        ("schema_bundle_root_id", root_id),
        ("schema_bundle_registry_sequence", registry_sequence),
        ("schema_bundle_member_set_handle", member_set_handle),
    ):
        if registrar.get(field) != value or manifest.get(field) != value:
            errors.append(f"registrar/final binding mismatch: {field}")
    if manifest.get("schema_bundle_head_sequence") != head_sequence:
        errors.append("final manifest head sequence does not match registrar record")
    if not isinstance(head_sequence, int) or isinstance(head_sequence, bool) or head_sequence < 0:
        errors.append("registrar head sequence is invalid")

    checks = {
        "final_status_immutable": manifest.get("status") == "IMMUTABLE",
        "candidate_identity_bound": isinstance(candidate_identity, dict) and manifest.get("schema_bundle_file_identity") == candidate_identity,
        "candidate_role_valid": isinstance(candidate_identity, dict) and candidate_identity.get("object_role") == CANDIDATE_ROLE,
        "two_phase_sha_separated": bool(candidate_file_sha) and candidate_file_sha != final_sha,
        "handle_bound": bool(handle) and manifest.get("schema_bundle_handle") == handle,
        "governance_sha_recomputed": manifest.get("schema_bundle_governance_sha256") == measured.get("governance_sha256"),
        "member_measurements_match": not any("member" in error for error in measure_errors),
        "artifact_measurements_match": not any("artifact" in error for error in measure_errors),
    }
    status = "PASS" if not errors else "FAIL"
    receipt = {
        "receipt_type": "post_apply_identity_receipt",
        "tool_version": TOOL_VERSION,
        "status": status,
        "reviewer": reviewer,
        "reviewed_at": reviewed_at,
        "bundle_root": str(root),
        "candidate": {
            "file_sha256": candidate_file_sha,
            "canonical_manifest_sha256": candidate_hash,
            "file_identity": candidate_identity,
            "schema_bundle_handle": handle,
        },
        "final": {
            "manifest_sha256": final_sha,
            "file_identity": final_identity,
            "status": manifest.get("status"),
            "governance_sha256": measured.get("governance_sha256"),
            "schema_bundle_root_id": root_id,
            "schema_bundle_head_sequence": head_sequence,
            "schema_bundle_registry_sequence": registry_sequence,
            "schema_bundle_member_set_handle": member_set_handle,
            "members": measured.get("members", []),
            "external_artifacts": measured.get("external_artifacts", []),
        },
        "handle_resolution": {
            "status": "PASS" if checks["handle_bound"] and checks["candidate_identity_bound"] else "FAIL",
            "method": "registrar_candidate_binding_match",
            "schema_bundle_handle": handle,
        },
        "checks": checks,
        "errors": errors,
    }
    return receipt, 0 if status == "PASS" else 1


def verify_receipt(root: Path, bindings_path: Path, registrar_path: Path, receipt_path: Path) -> tuple[dict[str, Any], int]:
    root = root.resolve()
    try:
        expected = load_json(receipt_path)
        bindings = load_json(bindings_path)
        registrar = load_json(registrar_path)
    except Exception as exc:
        return {
            "status": "FAIL",
            "checks": {"receipt_load_valid": False},
            "errors": [f"receipt verification load failed: {exc}"],
        }, 1
    if not isinstance(expected, dict) or not isinstance(bindings, dict) or not isinstance(registrar, dict):
        return {
            "status": "FAIL",
            "checks": {"receipt_load_valid": False},
            "errors": ["receipt, bindings and registrar record must be objects"],
        }, 1

    try:
        schema = load_json(RECEIPT_SCHEMA_PATH)
        schema_errors = validate_receipt(expected, schema)
    except Exception as exc:
        return {
            "status": "FAIL",
            "checks": {"receipt_schema_valid": False},
            "errors": [f"receipt schema validation failed: {exc}"],
        }, 1
    if schema_errors:
        return {
            "status": "FAIL",
            "checks": {"receipt_schema_valid": False},
            "errors": schema_errors,
        }, 1

    measured, measure_errors = measure_manifest(root)
    errors = list(measure_errors)
    manifest = measured.get("manifest", {})
    candidate_identity = registrar.get("schema_bundle_file_identity")
    candidate_file_sha = registrar.get("candidate_file_sha256")
    final_sha = measured.get("final_sha256")
    expected_candidate_identity = expected.get("candidate", {}).get("file_identity")
    comparisons = {
        "receipt_schema_valid": True,
        "receipt_status_pass": expected.get("status") == "PASS",
        "receipt_checks_pass": all(expected.get("checks", {}).values()),
        "candidate_role_valid": (
            isinstance(candidate_identity, dict)
            and candidate_identity.get("object_role") == CANDIDATE_ROLE
        ),
        "receipt_candidate_role_valid": (
            isinstance(expected_candidate_identity, dict)
            and expected_candidate_identity.get("object_role") == CANDIDATE_ROLE
        ),
        "candidate_identity_sha_matches": (
            isinstance(candidate_identity, dict)
            and candidate_identity.get("sha256") == candidate_file_sha
        ),
        "two_phase_sha_separated": (
            bool(candidate_file_sha)
            and candidate_file_sha != final_sha
        ),
        "manifest_candidate_identity": manifest.get("schema_bundle_file_identity") == candidate_identity,
        "final_manifest_sha256": expected.get("final", {}).get("manifest_sha256") == measured.get("final_sha256"),
        "final_file_identity": expected.get("final", {}).get("file_identity") == measured.get("final_identity"),
        "candidate_file_sha256": expected.get("candidate", {}).get("file_sha256") == registrar.get("candidate_file_sha256"),
        "candidate_canonical_sha256": expected.get("candidate", {}).get("canonical_manifest_sha256") == registrar.get("candidate_manifest_sha256"),
        "candidate_identity": expected.get("candidate", {}).get("file_identity") == registrar.get("schema_bundle_file_identity"),
        "governance_sha256": expected.get("final", {}).get("governance_sha256") == measured.get("governance_sha256"),
        "members": expected.get("final", {}).get("members") == measured.get("members"),
        "external_artifacts": expected.get("final", {}).get("external_artifacts") == measured.get("external_artifacts"),
        "handle": expected.get("handle_resolution", {}).get("schema_bundle_handle") == bindings.get("schema_bundle_handle") == manifest.get("schema_bundle_handle"),
        "root": expected.get("final", {}).get("schema_bundle_root_id") == bindings.get("schema_bundle_root_id") == manifest.get("schema_bundle_root_id"),
        "head_sequence": expected.get("final", {}).get("schema_bundle_head_sequence") == registrar.get("schema_bundle_head_sequence") == manifest.get("schema_bundle_head_sequence"),
        "registry_sequence": expected.get("final", {}).get("schema_bundle_registry_sequence") == bindings.get("schema_bundle_registry_sequence") == manifest.get("schema_bundle_registry_sequence"),
        "immutable": manifest.get("status") == "IMMUTABLE",
    }
    for name, passed in comparisons.items():
        if not passed:
            errors.append(f"consumption gate comparison failed: {name}")
    status = "PASS" if not errors else "FAIL"
    return {"status": status, "checks": comparisons, "errors": errors}, 0 if status == "PASS" else 1


def append_receipt(path: Path, receipt: dict[str, Any]) -> None:
    try:
        schema = load_json(RECEIPT_SCHEMA_PATH)
        schema_errors = validate_receipt(receipt, schema)
    except Exception as exc:
        raise ValueError(f"receipt schema validation failed: {exc}") from exc
    if schema_errors:
        raise ValueError(
            "refusing to append invalid receipt: "
            + "; ".join(schema_errors)
        )
    payload = (json.dumps(receipt, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
    except Exception:
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    issue = subparsers.add_parser("issue")
    issue.add_argument("--root", type=Path, default=ROOT)
    issue.add_argument("--bindings", type=Path, required=True)
    issue.add_argument("--registrar-record", type=Path, required=True)
    issue.add_argument("--output", type=Path, required=True)
    issue.add_argument("--reviewer", required=True)
    issue.add_argument("--reviewed-at", default=None)
    verify = subparsers.add_parser("verify")
    verify.add_argument("--root", type=Path, default=ROOT)
    verify.add_argument("--bindings", type=Path, required=True)
    verify.add_argument("--registrar-record", type=Path, required=True)
    verify.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args(argv)

    if args.command == "issue":
        reviewed_at = args.reviewed_at or datetime.now(timezone.utc).isoformat()
        receipt, exit_code = build_receipt(args.root, args.bindings, args.registrar_record, args.reviewer, reviewed_at)
        try:
            append_receipt(args.output, receipt)
        except FileExistsError:
            print(json.dumps({"tool": "post_apply_identity_receipt", "status": "FAIL", "error": "receipt output already exists; append-only store refuses overwrite"}, sort_keys=True))
            return 2
        except ValueError as exc:
            print(json.dumps({"tool": "post_apply_identity_receipt", "status": "FAIL", "error": str(exc)}, sort_keys=True))
            return 1
        print(json.dumps({"tool": "post_apply_identity_receipt", "status": receipt["status"], "error_count": len(receipt["errors"]), "output": str(args.output)}, sort_keys=True))
        return exit_code

    result, exit_code = verify_receipt(args.root, args.bindings, args.registrar_record, args.receipt)
    print(json.dumps({"tool": "post_apply_identity_receipt_verify", "status": result["status"], "error_count": len(result["errors"]), "errors": result["errors"]}, sort_keys=True))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())

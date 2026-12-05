#!/usr/bin/env python3
"""Read-only review of the v009 candidate schema bundle.

The review never mutates schemas or the manifest.  It writes only its own
review-report.json beside this script and exits 0 on PASS, 1 on BLOCKED.
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REVIEW_DIR = Path(__file__).resolve().parent
BUNDLE_ROOT = REVIEW_DIR.parent
MANIFEST_PATH = BUNDLE_ROOT / "schema_bundle_manifest.json"
LINT_REPORT_PATH = BUNDLE_ROOT / "schema_lint_report.json"
REPORT_PATH = REVIEW_DIR / "review-report.json"

EXPECTED_OBJECT_COUNT = 80
AUTHORIZATION_FIELDS = (
    "schema_bundle_handle",
    "schema_bundle_file_identity",
    "schema_bundle_root_id",
    "schema_bundle_registry_sequence",
    "schema_bundle_member_set_handle",
    "published_event_seq",
    "effective_at",
)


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
    return json.loads(
        path.read_text(encoding="utf-8"),
        object_pairs_hook=reject_duplicate_keys,
    )


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def real_file_identity(path: Path, relative_path: str) -> dict[str, Any]:
    stat = path.stat()
    return {
        "relative_path": relative_path,
        "size_bytes": int(stat.st_size),
        "sha256": sha256_file(path),
        "mode": int(stat.st_mode),
        "device_id": int(stat.st_dev),
        "inode": int(stat.st_ino),
        "mtime_ns": int(stat.st_mtime_ns),
        "ctime_ns": int(stat.st_ctime_ns),
        "nlink": int(stat.st_nlink),
    }


def expected_discriminator(schema: dict[str, Any]) -> str:
    properties = schema.get("properties", {})
    if isinstance(properties, dict) and "receipt_type" in properties:
        return "receipt_type"
    return "object_type"


def gate(
    name: str,
    errors: list[str],
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "gate": name,
        "status": "PASS" if not errors else "FAIL",
        "errors": errors,
        "details": details or {},
    }


def review_manifest() -> dict[str, Any]:
    errors: list[str] = []
    details: dict[str, Any] = {}
    try:
        manifest = load_json(MANIFEST_PATH)
    except Exception as exc:
        return gate("manifest_candidate", [f"manifest load failed: {exc}"])

    if not isinstance(manifest, dict):
        return gate("manifest_candidate", ["manifest top-level is not an object"])

    details["manifest_status"] = manifest.get("status")
    if manifest.get("status") != "CANDIDATE_NOT_AUTHORITATIVE":
        errors.append("manifest.status is not CANDIDATE_NOT_AUTHORITATIVE")

    non_null_authorization_fields = [
        field for field in AUTHORIZATION_FIELDS if manifest.get(field) is not None
    ]
    details["non_null_authorization_fields"] = non_null_authorization_fields
    if non_null_authorization_fields:
        errors.append(
            "authorization fields must remain null: "
            + ", ".join(non_null_authorization_fields)
        )

    members = manifest.get("members")
    if not isinstance(members, list):
        return gate(
            "manifest_candidate",
            errors + ["manifest.members is not an array"],
            details,
        )

    details["member_count"] = len(members)
    if len(members) != EXPECTED_OBJECT_COUNT:
        errors.append(
            f"manifest.members count={len(members)}, expected {EXPECTED_OBJECT_COUNT}"
        )

    identity_errors: list[str] = []
    discriminator_errors: list[str] = []
    seen_handles: set[str] = set()
    for index, member in enumerate(members, 1):
        if not isinstance(member, dict):
            identity_errors.append(f"member[{index}] is not an object")
            continue
        handle = member.get("schema_file_handle")
        if not isinstance(handle, str) or not handle.startswith("objects/"):
            identity_errors.append(f"member[{index}] invalid schema_file_handle: {handle!r}")
            continue
        if handle in seen_handles:
            identity_errors.append(f"duplicate schema_file_handle: {handle}")
        seen_handles.add(handle)
        path = BUNDLE_ROOT / handle
        if not path.is_file():
            identity_errors.append(f"missing schema file: {handle}")
            continue
        try:
            schema = load_json(path)
        except Exception as exc:
            identity_errors.append(f"{handle}: schema load failed: {exc}")
            continue
        if not isinstance(schema, dict):
            identity_errors.append(f"{handle}: schema top-level is not an object")
            continue

        expected_identity = real_file_identity(path, handle)
        if member.get("schema_file_identity") != expected_identity:
            identity_errors.append(f"{handle}: schema_file_identity mismatch")
        if member.get("schema_byte_sha256") != expected_identity["sha256"]:
            identity_errors.append(f"{handle}: schema_byte_sha256 mismatch")

        discriminator = expected_discriminator(schema)
        if member.get("discriminator") != discriminator:
            discriminator_errors.append(
                f"{handle}: discriminator={member.get('discriminator')!r}, "
                f"expected={discriminator!r}"
            )

    details["identity_error_count"] = len(identity_errors)
    details["discriminator_error_count"] = len(discriminator_errors)
    details["identity_errors"] = identity_errors
    details["discriminator_errors"] = discriminator_errors
    errors.extend(identity_errors)
    errors.extend(discriminator_errors)
    return gate("manifest_candidate", errors, details)


def review_lint() -> dict[str, Any]:
    errors: list[str] = []
    if not LINT_REPORT_PATH.is_file():
        return gate("schema_lint", ["schema_lint_report.json missing"])
    try:
        report = load_json(LINT_REPORT_PATH)
    except Exception as exc:
        return gate("schema_lint", [f"lint report load failed: {exc}"])
    if not isinstance(report, dict):
        return gate("schema_lint", ["lint report top-level is not an object"])

    checks = {
        "status_is_pass": report.get("status") == "PASS",
        "errors_empty": report.get("errors") == [],
        "exact_id_set": report.get("exact_id_set") is True,
        "member_count_80": report.get("member_count") == EXPECTED_OBJECT_COUNT,
        "object_file_count_80": report.get("object_file_count") == EXPECTED_OBJECT_COUNT,
        "duplicate_json_key_count_zero": report.get("duplicate_json_key_count") == 0,
        "schema_sha_mismatch_count_zero": report.get("schema_sha_mismatch_count") == 0,
        "manifest_sha_matches": report.get("manifest_sha256") == sha256_file(MANIFEST_PATH),
    }
    for name, passed in checks.items():
        if not passed:
            errors.append(f"lint check failed: {name}")
    return gate(
        "schema_lint",
        errors,
        {
            "status": report.get("status"),
            "error_count": len(report.get("errors", [])),
            "warning_count": len(report.get("warnings", [])),
            "checks": checks,
        },
    )


def review_focused_reruns() -> dict[str, Any]:
    errors: list[str] = []
    specs = (
        (
            "b1",
            BUNDLE_ROOT / "b1" / "b1-local-ref-fix.exit.txt",
            BUNDLE_ROOT / "b1" / "b1-local-ref-fix.stderr.txt",
            "Ran 11 tests",
        ),
        (
            "sidecar",
            BUNDLE_ROOT / "sidecar" / "sidecar-strict-final.exit.txt",
            BUNDLE_ROOT / "sidecar" / "sidecar-strict-final.stderr.txt",
            "Ran 22 tests",
        ),
    )
    details: dict[str, Any] = {}
    for name, exit_path, stderr_path, expected_run in specs:
        item: dict[str, Any] = {
            "exit_file": str(exit_path),
            "stderr_file": str(stderr_path),
        }
        if not exit_path.is_file():
            errors.append(f"{name}: focused rerun exit file missing: {exit_path}")
            item["exit_code"] = None
        else:
            exit_text = exit_path.read_text(encoding="utf-8").strip()
            item["exit_code"] = exit_text
            if exit_text != "0":
                errors.append(f"{name}: focused rerun exit code is {exit_text!r}, expected '0'")
        if not stderr_path.is_file():
            errors.append(f"{name}: focused rerun stderr missing: {stderr_path}")
            item["stderr_ok"] = False
        else:
            stderr = stderr_path.read_text(encoding="utf-8")
            stderr_ok = expected_run in stderr and stderr.rstrip().endswith("OK")
            item["stderr_ok"] = stderr_ok
            if not stderr_ok:
                errors.append(f"{name}: focused rerun stderr lacks {expected_run!r} / OK")
        details[name] = item

    sidecar_wrapper_exit = BUNDLE_ROOT / "sidecar" / "focused-test.wrapper-exit.txt"
    if sidecar_wrapper_exit.is_file():
        wrapper_text = sidecar_wrapper_exit.read_text(encoding="utf-8").strip()
        details["sidecar"]["wrapper_exit_code"] = wrapper_text
        if wrapper_text != "0":
            errors.append(
                f"sidecar: focused wrapper exit code is {wrapper_text!r}, expected '0'"
            )
    else:
        errors.append("sidecar: focused wrapper exit file missing")

    historical_b1_failed = BUNDLE_ROOT / "b1" / "focused-test-rerun.exit.txt"
    details["historical_b1_failed_rerun_present"] = historical_b1_failed.is_file()
    return gate("focused_reruns", errors, details)


def review_integration() -> dict[str, Any]:
    errors: list[str] = []
    report_path = BUNDLE_ROOT / "integration" / "integration-report.json"
    exit_path = BUNDLE_ROOT / "integration" / "integration-lint-strict-final.exit.txt"
    stdout_path = BUNDLE_ROOT / "integration" / "integration-lint-strict-final.stdout.txt"
    stderr_path = BUNDLE_ROOT / "integration" / "integration-lint-strict-final.stderr.txt"
    details: dict[str, Any] = {
        "report_file": str(report_path),
        "exit_file": str(exit_path),
        "stdout_file": str(stdout_path),
        "stderr_file": str(stderr_path),
    }
    if not report_path.is_file():
        return gate("integration_lint", ["integration report missing"], details)
    try:
        report = load_json(report_path)
    except Exception as exc:
        return gate("integration_lint", [f"integration report load failed: {exc}"], details)
    if not isinstance(report, dict):
        return gate("integration_lint", ["integration report top-level is not an object"], details)
    if report.get("status") != "PASS":
        errors.append("integration report status is not PASS")
    if report.get("errors") != []:
        errors.append("integration report errors is not empty")
    if report.get("counts", {}).get("sidecar_inventory_fields") != 99:
        errors.append("integration report sidecar field count is not 99")
    if not exit_path.is_file() or exit_path.read_text(encoding="utf-8").strip() != "0":
        errors.append("integration strict-final exit code is not 0")
    if not stdout_path.is_file() or sha256_file(stdout_path) != sha256_file(report_path):
        errors.append("integration strict-final stdout does not match integration report")
    if not stderr_path.is_file() or stderr_path.read_text(encoding="utf-8").strip():
        errors.append("integration strict-final stderr is not empty")
    details["status"] = report.get("status")
    details["error_count"] = len(report.get("errors", []))
    return gate("integration_lint", errors, details)


def main() -> int:
    gates = [
        review_manifest(),
        review_lint(),
        review_focused_reruns(),
        review_integration(),
    ]
    errors = [error for item in gates for error in item["errors"]]
    status = "PASS" if not errors else "BLOCKED"
    report = {
        "tool": "review_candidate_bundle",
        "status": status,
        "reviewed_at": datetime.now(timezone.utc).isoformat(),
        "bundle_root": str(BUNDLE_ROOT),
        "manifest": str(MANIFEST_PATH),
        "manifest_sha256": sha256_file(MANIFEST_PATH),
        "gates": gates,
        "error_count": len(errors),
        "errors": errors,
    }
    REPORT_PATH.write_text(
        json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "tool": "review_candidate_bundle",
        "status": status,
        "error_count": len(errors),
        "report": str(REPORT_PATH),
    }, ensure_ascii=False, sort_keys=True))
    return 0 if status == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())

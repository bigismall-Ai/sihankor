"""Machine-readable V1 readiness verification and anti-false-green probes.

The CLI in this module is deliberately stricter than ``assess_readiness``: it
requires a signed v0.4 artifact set, a real-implementation declaration, real
child-process execution, structured probe results, and an independent zero-write
measurement.  In-memory fake adapters are never accepted as readiness evidence.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Mapping

from .canonical import strict_json_object
from .contracts import (
    CHECKPOINT_REF_SCOPE,
    FINAL_WIRING_STATUS,
    PACKAGE_REF_SCOPE,
    ControlRejectionReceipt,
)
from .readiness import (
    READY_FOR_V04_WIRING,
    HumanApprovalPolicy,
    ReadinessReport,
    ResumeAuthorizationEvidence,
    V04Signoff,
    assess_readiness,
    assess_resume_authorization,
    resolve_artifact_root,
)

VERIFY_READINESS_SCHEMA = "governance-integration-readiness/v1"
REDTEST_HARNESS_SCHEMA = "redtest-harness/v0.4"
FAKE_IMPLEMENTATION_STATE = "BLOCKED_FAKE_IMPLEMENTATION"
_WRITE_KEYS = ("business", "controls", "files", "production")
_SIGNOFF_KEYS = {
    "team_a",
    "team_b",
    "zcode",
    "team_a_evidence",
    "team_b_evidence",
    "zcode_evidence",
}
_RESUME_EVIDENCE_KEYS = {
    "schema_version",
    "acceptance_model",
    "independent_acceptance",
    "independent_closure",
    "acceptance_ref",
    "closure_ref",
    "human_approval_ref",
    "window_ref",
    "scope_ref",
    "v1_v2_green",
    "v04_signoff",
    "production_sentinel",
    "writer_lock",
    "db_holder_clear",
    "page_ledger",
    "master_precheck",
}
_COMMAND_IDENTITY_KEYS = {
    "case_id",
    "argv",
    "cwd",
    "implementation_kind",
    "implementation_evidence",
}


@dataclass(frozen=True)
class WriteAssertions:
    """Structured write delta asserted by one probe."""

    business: int = 0
    controls: int = 0
    files: int = 0
    production: int = 0

    def __post_init__(self) -> None:
        for name in _WRITE_KEYS:
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{name} must be a non-negative integer")

    @classmethod
    def from_mapping(cls, value: object) -> "WriteAssertions":
        if not isinstance(value, Mapping):
            raise ValueError("write_assertions must be an object")
        if set(value) != set(_WRITE_KEYS):
            raise ValueError(f"write_assertions keys must be exactly {list(_WRITE_KEYS)}")
        return cls(**{name: value[name] for name in _WRITE_KEYS})  # type: ignore[arg-type]

    def to_dict(self) -> dict[str, int]:
        return {name: getattr(self, name) for name in _WRITE_KEYS}


@dataclass(frozen=True)
class ProbeResult:
    case_id: str
    expected_state: str
    expected_reason: str
    actual_state: str
    actual_reason: str
    expected_write_assertions: dict[str, int]
    actual_write_assertions: dict[str, int]
    passed: bool
    detail: str = ""

    def to_dict(self) -> dict[str, object]:
        return {
            "case_id": self.case_id,
            "expected_state": self.expected_state,
            "expected_reason": self.expected_reason,
            "actual_state": self.actual_state,
            "actual_reason": self.actual_reason,
            "expected_write_assertions": self.expected_write_assertions,
            "actual_write_assertions": self.actual_write_assertions,
            "passed": self.passed,
            "detail": self.detail,
        }


def evaluate_probe(
    case_id: str,
    *,
    actual_state: str,
    actual_reason: str,
    actual_write_assertions: Mapping[str, int],
    expected_state: str,
    expected_reason: str,
    write_assertions: Mapping[str, int] | WriteAssertions,
) -> ProbeResult:
    """Compare one probe structurally, never by exit code alone."""

    expected_writes = (
        write_assertions.to_dict()
        if isinstance(write_assertions, WriteAssertions)
        else WriteAssertions.from_mapping(write_assertions).to_dict()
    )
    actual_writes = WriteAssertions.from_mapping(actual_write_assertions).to_dict()
    passed = (
        actual_state == expected_state
        and actual_reason == expected_reason
        and actual_writes == expected_writes
    )
    detail = "" if passed else (
        f"state={actual_state!r} reason={actual_reason!r} writes={actual_writes!r}"
    )
    return ProbeResult(
        case_id=case_id,
        expected_state=expected_state,
        expected_reason=expected_reason,
        actual_state=actual_state,
        actual_reason=actual_reason,
        expected_write_assertions=expected_writes,
        actual_write_assertions=actual_writes,
        passed=passed,
        detail=detail,
    )


def _observe(value: object) -> tuple[str, str]:
    if isinstance(value, ReadinessReport):
        if value.ready:
            return value.status, "ok"
        if value.missing:
            return value.status, value.missing[0]
        if value.invalid:
            return value.status, value.invalid[0]
        return value.status, "blocked"
    if isinstance(value, ControlRejectionReceipt):
        return "REJECTED", value.reason_code
    if hasattr(value, "production_gate") and hasattr(value, "reason_code"):
        return str(getattr(value, "production_gate")), str(getattr(value, "reason_code"))
    if hasattr(value, "accepted") and hasattr(value, "reason_code"):
        return ("ACCEPTED" if getattr(value, "accepted") else "REJECTED"), str(
            getattr(value, "reason_code")
        )
    if hasattr(value, "state") and hasattr(value, "reason_code"):
        return str(getattr(value, "state")), str(getattr(value, "reason_code"))
    if hasattr(value, "records") and hasattr(value, "canonical_bytes"):
        return "COMMITTED", "ok"
    return "RETURNED", "ok"


def run_callable_probe(
    case_id: str,
    operation: Callable[[], object],
    *,
    snapshot: Callable[[], Mapping[str, int]],
    expected_state: str,
    expected_reason: str,
    write_assertions: Mapping[str, int] | WriteAssertions,
) -> ProbeResult:
    """Run one in-process probe and return a structured pass/fail record.

    The snapshot callback is intentionally supplied by the caller so tests can
    observe business/control increments in their own fixture.  This helper is a
    probe harness, not readiness evidence: the CLI never accepts fake adapters.
    """

    before_snapshot = snapshot()
    before = {name: int(before_snapshot.get(name, 0)) for name in _WRITE_KEYS}
    detail = ""
    try:
        value = operation()
    except Exception as exc:  # noqa: BLE001 - probe records the exact failure
        actual_state = "RAISED"
        actual_reason = str(getattr(exc, "reason_code", "") or str(exc) or type(exc).__name__)
        detail = f"{type(exc).__name__}: {exc}"
    else:
        actual_state, actual_reason = _observe(value)
    after_snapshot = snapshot()
    after = {name: int(after_snapshot.get(name, 0)) for name in _WRITE_KEYS}
    actual_writes = {name: after[name] - before[name] for name in _WRITE_KEYS}
    result = evaluate_probe(
        case_id,
        actual_state=actual_state,
        actual_reason=actual_reason,
        actual_write_assertions=actual_writes,
        expected_state=expected_state,
        expected_reason=expected_reason,
        write_assertions=write_assertions,
    )
    if detail and result.passed:
        result = ProbeResult(**{**result.to_dict(), "detail": detail})
    return result


def load_signoff(path: Path | str) -> V04Signoff:
    raw = Path(path).read_bytes()
    value = strict_json_object(raw, required=_SIGNOFF_KEYS)
    return V04Signoff(**value)


def load_resume_evidence(path: Path | str) -> ResumeAuthorizationEvidence:
    raw = Path(path).read_bytes()
    value = strict_json_object(raw, required=_RESUME_EVIDENCE_KEYS)
    return ResumeAuthorizationEvidence(**value)


def _git_head(repo_root: Path) -> str | None:
    try:
        result = subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None


def _git_status(repo_root: Path) -> list[str] | None:
    try:
        result = subprocess.run(
            ["git", "-C", str(repo_root), "status", "--porcelain=v1", "-z"],
            capture_output=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    return [item for item in result.stdout.decode("utf-8", errors="replace").split("\x00") if item]


def _snapshot_root(root: Path) -> dict[str, object]:
    if not root.exists():
        return {"root": str(root), "exists": False, "files": {}}
    files: dict[str, object] = {}
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(name for name in dirnames if name != ".git")
        for name in sorted(filenames):
            path = Path(dirpath) / name
            relative = path.relative_to(root).as_posix()
            try:
                info = path.lstat()
            except OSError as exc:
                files[relative] = {"kind": "unreadable", "error": type(exc).__name__}
                continue
            if path.is_symlink():
                files[relative] = {"kind": "symlink", "target": os.readlink(path)}
            elif path.is_file():
                files[relative] = {
                    "kind": "file",
                    "size": info.st_size,
                    "mtime_ns": info.st_mtime_ns,
                    "mode": stat.S_IMODE(info.st_mode),
                }
            else:
                files[relative] = {"kind": "other", "mode": stat.S_IMODE(info.st_mode)}
    return {"root": str(root), "exists": True, "files": files}


def _snapshot_roots(roots: Iterable[Path]) -> dict[str, object]:
    return {str(root): _snapshot_root(root) for root in roots}


def _capture_baseline(
    roots: Iterable[Path],
    baseline_root: Path,
) -> tuple[dict[str, Path], list[str]]:
    """Copy regular files before probes so unchanged metadata cannot hide writes."""

    baseline_roots: dict[str, Path] = {}
    errors: list[str] = []
    for index, root in enumerate(roots):
        destination_root = baseline_root / str(index)
        baseline_roots[str(root)] = destination_root
        if not root.exists():
            continue
        for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
            dirnames[:] = sorted(name for name in dirnames if name != ".git")
            for name in sorted(filenames):
                source = Path(dirpath) / name
                if source.is_symlink() or not source.is_file():
                    continue
                relative = source.relative_to(root)
                destination = destination_root / relative
                try:
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source, destination)
                except OSError as exc:
                    errors.append(f"{source}:{type(exc).__name__}")
    return baseline_roots, errors


def _files_equal(left: Path, right: Path) -> bool:
    try:
        with left.open("rb") as first, right.open("rb") as second:
            while True:
                a = first.read(1024 * 1024)
                b = second.read(1024 * 1024)
                if a != b:
                    return False
                if not a:
                    return True
    except OSError:
        return False


def _independent_zero_write(
    before: Mapping[str, object],
    after: Mapping[str, object],
    *,
    baseline_roots: Mapping[str, Path],
    baseline_errors: Iterable[str],
    head_before: str | None,
    head_after: str | None,
    git_status_before: list[str] | None,
    git_status_after: list[str] | None,
) -> dict[str, object]:
    changed: list[str] = []
    created: list[str] = []
    deleted: list[str] = []
    compared_files = 0
    errors = list(baseline_errors)
    for root_key in sorted(set(before) | set(after)):
        before_root = before.get(root_key, {"exists": False, "files": {}})
        after_root = after.get(root_key, {"exists": False, "files": {}})
        before_files = before_root.get("files", {}) if isinstance(before_root, Mapping) else {}
        after_files = after_root.get("files", {}) if isinstance(after_root, Mapping) else {}
        if not isinstance(before_files, Mapping) or not isinstance(after_files, Mapping):
            changed.append(f"{root_key}:<invalid-snapshot>")
            continue
        for relative in sorted(set(before_files) | set(after_files)):
            before_item = before_files.get(relative)
            after_item = after_files.get(relative)
            path = f"{root_key}/{relative}"
            if before_item is None:
                created.append(path)
            elif after_item is None:
                deleted.append(path)
            elif before_item != after_item:
                changed.append(path)
            elif isinstance(before_item, Mapping) and before_item.get("kind") == "file":
                compared_files += 1
                root = Path(root_key)
                baseline_root = baseline_roots.get(root_key)
                baseline = baseline_root / relative if baseline_root is not None else None
                if baseline is None or not baseline.is_file():
                    errors.append(f"{path}:<baseline-missing>")
                elif not _files_equal(baseline, root / relative):
                    changed.append(path)
    head_unchanged = head_before == head_after
    git_status_unchanged = git_status_before == git_status_after
    zero_write = (
        not changed
        and not created
        and not deleted
        and not errors
        and head_unchanged
        and git_status_unchanged
    )
    return {
        "method": "direct_byte_compare_against_pre_execution_copy_plus_git_head_and_status",
        "zero_write": zero_write,
        "compared_files": compared_files,
        "changed_files": changed,
        "created_files": created,
        "deleted_files": deleted,
        "baseline_errors": errors,
        "head_unchanged": head_unchanged,
        "git_status_unchanged": git_status_unchanged,
    }


def _read_json(path: Path) -> tuple[object | None, str | None]:
    try:
        return json.loads(path.read_text(encoding="utf-8")), None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return None, f"{type(exc).__name__}: {exc}"


def _semantic_artifact_errors(artifact_root: Path) -> list[str]:
    errors: list[str] = []
    golden, problem = _read_json(artifact_root / "golden-vectors.json")
    if problem is None and isinstance(golden, Mapping):
        if golden.get("ref_scope") != PACKAGE_REF_SCOPE:
            errors.append("golden-vectors.json:ref_scope")
        if golden.get("digest_mode") != "forbidden":
            errors.append("golden-vectors.json:digest_mode")

    controls, problem = _read_json(artifact_root / "z2-control-golden.json")
    if problem is None and isinstance(controls, Mapping):
        if controls.get("checkpoint_ref_scope") != CHECKPOINT_REF_SCOPE:
            errors.append("z2-control-golden.json:checkpoint_ref_scope")
        if controls.get("package_inventory_ref_scope") != PACKAGE_REF_SCOPE:
            errors.append("z2-control-golden.json:package_inventory_ref_scope")
        if controls.get("digest_mode") != "forbidden":
            errors.append("z2-control-golden.json:digest_mode")

    registry, problem = _read_json(artifact_root / "event-type-registry-v1.json")
    if problem is None and isinstance(registry, Mapping):
        if registry.get("inference") != "forbidden":
            errors.append("event-type-registry-v1.json:inference")
        if "event_type" not in str(registry.get("physical_column", "")):
            errors.append("event-type-registry-v1.json:physical_column")

    claim_golden, problem = _read_json(artifact_root / "decision-claim-v2.golden.json")
    if problem is None and isinstance(claim_golden, Mapping):
        if not isinstance(claim_golden.get("vectors"), list) or not claim_golden.get("vectors"):
            errors.append("decision-claim-v2.golden.json:vectors")
    return errors


def _validate_harness(artifact_root: Path) -> tuple[dict[str, object], list[dict[str, object]], list[str]]:
    path = artifact_root / "redtest-harness-v0.4.json"
    raw, problem = _read_json(path)
    if problem is not None:
        return {"status": "blocked", "error": problem}, [], [f"redtest-harness-v0.4.json:{problem}"]
    if not isinstance(raw, Mapping):
        return {"status": "invalid"}, [], ["redtest-harness-v0.4.json:root_type"]
    if raw.get("schema_version") != REDTEST_HARNESS_SCHEMA:
        return {"status": "invalid"}, [], ["redtest-harness-v0.4.json:schema_version"]

    implementation_kind = raw.get("implementation_kind")
    implementation_evidence = raw.get("implementation_evidence")
    commands = raw.get("commands")
    errors: list[str] = []
    if implementation_kind not in {"real", "fake"}:
        errors.append("redtest-harness-v0.4.json:implementation_kind")
    if not isinstance(implementation_evidence, str) or not implementation_evidence.strip():
        errors.append("redtest-harness-v0.4.json:implementation_evidence")
    if not isinstance(commands, list) or not commands:
        errors.append("redtest-harness-v0.4.json:commands")
        commands = []

    specs: list[dict[str, object]] = []
    seen_ids: set[str] = set()
    for index, command in enumerate(commands):
        where = f"redtest-harness-v0.4.json:commands[{index}]"
        if not isinstance(command, Mapping):
            errors.append(f"{where}:type")
            continue
        case_id = command.get("id")
        argv = command.get("argv")
        cwd = command.get("cwd", ".")
        expected_state = command.get("expected_state")
        expected_reason = command.get("expected_reason")
        expected_exit_code = command.get("expected_exit_code", 0)
        timeout = command.get("timeout", 60)
        if not isinstance(case_id, str) or not case_id.strip() or case_id in seen_ids:
            errors.append(f"{where}:id")
            continue
        seen_ids.add(case_id)
        if (
            not isinstance(argv, list)
            or not argv
            or any(not isinstance(item, str) or not item for item in argv)
        ):
            errors.append(f"{where}:argv")
            continue
        if not isinstance(cwd, str) or Path(cwd).is_absolute() or ".." in Path(cwd).parts:
            errors.append(f"{where}:cwd")
            continue
        if not isinstance(expected_state, str) or not expected_state:
            errors.append(f"{where}:expected_state")
            continue
        if not isinstance(expected_reason, str) or not expected_reason:
            errors.append(f"{where}:expected_reason")
            continue
        if isinstance(expected_exit_code, bool) or not isinstance(expected_exit_code, int):
            errors.append(f"{where}:expected_exit_code")
            continue
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0:
            errors.append(f"{where}:timeout")
            continue
        try:
            writes = WriteAssertions.from_mapping(command.get("write_assertions"))
        except ValueError:
            errors.append(f"{where}:write_assertions")
            continue
        specs.append(
            {
                "id": case_id,
                "argv": list(argv),
                "cwd": cwd,
                "expected_state": expected_state,
                "expected_reason": expected_reason,
                "expected_exit_code": expected_exit_code,
                "timeout": float(timeout),
                "write_assertions": writes.to_dict(),
                "expected_command_identity": {
                    "case_id": case_id,
                    "argv": list(argv),
                    "cwd": cwd,
                    "implementation_kind": implementation_kind,
                    "implementation_evidence": implementation_evidence,
                },
            }
        )
    harness = {
        "status": "valid" if not errors else "invalid",
        "schema_version": raw.get("schema_version"),
        "implementation_kind": implementation_kind,
        "implementation_evidence": implementation_evidence,
        "command_count": len(specs),
    }
    return harness, specs, errors


def _resolve_command(argv0: str, cwd: Path) -> str | None:
    candidate = Path(argv0)
    if candidate.is_absolute():
        resolved = candidate
    elif "/" in argv0:
        resolved = cwd / candidate
    else:
        return shutil.which(argv0)
    if not resolved.is_file() or not os.access(resolved, os.X_OK):
        return None
    return str(resolved)


def _parse_probe_output(
    stdout: str,
) -> tuple[str | None, str | None, object | None, object | None, str | None]:
    for line in reversed(stdout.splitlines()):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(value, dict):
            continue
        state = value.get("state")
        reason = value.get("reason_code")
        writes = value.get("write_assertions")
        identity = value.get("command_identity")
        if not isinstance(state, str) or not isinstance(reason, str):
            return None, None, None, None, "probe output requires string state/reason_code"
        if not isinstance(identity, Mapping) or set(identity) != _COMMAND_IDENTITY_KEYS:
            return None, None, None, None, "probe output requires command_identity"
        if (
            not isinstance(identity.get("case_id"), str)
            or not isinstance(identity.get("argv"), list)
            or any(not isinstance(item, str) for item in identity["argv"])
            or not isinstance(identity.get("cwd"), str)
            or not isinstance(identity.get("implementation_kind"), str)
            or not isinstance(identity.get("implementation_evidence"), str)
        ):
            return None, None, None, None, "probe output has invalid command_identity"
        return state, reason, writes, dict(identity), None
    return None, None, None, None, "probe output has no JSON result"


def _run_command(
    spec: Mapping[str, object],
    *,
    artifacts_copy: Path,
    scratch: Path,
) -> dict[str, object]:
    argv = [str(item) for item in spec["argv"]]  # type: ignore[index]
    cwd = artifacts_copy / str(spec.get("cwd", "."))
    cwd.mkdir(parents=True, exist_ok=True)
    resolved = _resolve_command(argv[0], cwd)
    exists = resolved is not None
    result: dict[str, object] = {
        "id": spec["id"],
        "argv": argv,
        "cwd": str(cwd),
        "exists": exists,
        "resolved_command": resolved,
        "executed": False,
        "timed_out": False,
        "exit_code": None,
        "stdout": "",
        "stderr": "",
        "expected_state": spec["expected_state"],
        "expected_reason": spec["expected_reason"],
        "actual_state": None,
        "actual_reason": None,
        "expected_write_assertions": spec["write_assertions"],
        "actual_write_assertions": None,
        "expected_command_identity": spec["expected_command_identity"],
        "actual_command_identity": None,
        "command_identity_match": False,
        "passed": False,
        "detail": "",
    }
    if not exists:
        result["detail"] = "command_missing"
        return result

    env = os.environ.copy()
    env.update(
        {
            "PYTHONDONTWRITEBYTECODE": "1",
            "HOME": str(scratch / "home"),
            "TMPDIR": str(scratch / "tmp"),
            "SIH_LEDGER_DB": str(scratch / "ledger.db"),
            "SIH_LEDGER_HOME": str(scratch / "ledger-home"),
            "PRODUCTION_WRITES_AUTHORIZED": "false",
        }
    )
    (scratch / "home").mkdir(parents=True, exist_ok=True)
    (scratch / "tmp").mkdir(parents=True, exist_ok=True)
    try:
        completed = subprocess.run(
            argv,
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            timeout=float(spec["timeout"]),
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        result["executed"] = True
        result["timed_out"] = True
        result["stdout"] = (exc.stdout or b"").decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        result["stderr"] = (exc.stderr or b"").decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        result["detail"] = "command_timeout"
        return result
    except OSError as exc:
        result["detail"] = f"command_execution_failed:{type(exc).__name__}"
        return result

    result["executed"] = True
    result["exit_code"] = completed.returncode
    result["stdout"] = completed.stdout
    result["stderr"] = completed.stderr
    actual_state, actual_reason, actual_writes, actual_identity, parse_error = _parse_probe_output(
        completed.stdout
    )
    result["actual_state"] = actual_state
    result["actual_reason"] = actual_reason
    result["actual_write_assertions"] = actual_writes
    result["actual_command_identity"] = actual_identity
    if parse_error:
        result["detail"] = parse_error
        return result
    result["command_identity_match"] = actual_identity == spec["expected_command_identity"]
    try:
        normalized_writes = WriteAssertions.from_mapping(actual_writes).to_dict()
    except ValueError:
        result["detail"] = "invalid_write_assertions"
        return result
    result["actual_write_assertions"] = normalized_writes
    expected_writes = WriteAssertions.from_mapping(spec["write_assertions"]).to_dict()
    checks = {
        "exit_code": completed.returncode == spec["expected_exit_code"],
        "state": actual_state == spec["expected_state"],
        "reason": actual_reason == spec["expected_reason"],
        "write_assertions": normalized_writes == expected_writes,
        "command_identity": result["command_identity_match"],
    }
    result["passed"] = all(checks.values())
    if not result["passed"]:
        result["detail"] = "structured_mismatch:" + ",".join(
            name for name, passed in checks.items() if not passed
        )
    return result


def _unique_roots(paths: Iterable[Path | str | None]) -> list[Path]:
    roots: list[Path] = []
    seen: set[str] = set()
    for value in paths:
        if value is None:
            continue
        root = Path(value).resolve()
        key = str(root)
        if key not in seen:
            seen.add(key)
            roots.append(root)
    return roots


def _scratch_base(
    scratch_root: Path | str | None,
    roots: Iterable[Path],
) -> tuple[Path | None, str | None]:
    """Validate an optional persistent scratch base outside protected roots."""
    if scratch_root is None:
        return None, None
    try:
        candidate = Path(scratch_root).expanduser().resolve()
    except (TypeError, ValueError, OSError) as exc:
        return None, f"scratch_root:{type(exc).__name__}"
    for root in roots:
        if candidate == root or root in candidate.parents:
            return None, "scratch_root:inside_protected_root"
    try:
        candidate.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return None, f"scratch_root:{type(exc).__name__}"
    return candidate, None


def verify_readiness(
    artifact_root: Path | str | None,
    *,
    signoff: V04Signoff | None = None,
    signoff_error: str | None = None,
    resume_evidence: ResumeAuthorizationEvidence | None = None,
    resume_error: str | None = None,
    repo_root: Path | str | None = None,
    protected_roots: Iterable[Path | str] = (),
    scratch_root: Path | str | None = None,
) -> dict[str, object]:
    """Return a machine-readable readiness verdict; never raise for a red gate."""

    repo = Path(repo_root or Path.cwd()).resolve()
    artifact = Path(artifact_root).resolve() if artifact_root is not None else None
    roots = _unique_roots([repo, artifact, *protected_roots])
    scratch_base, scratch_error = _scratch_base(scratch_root, roots)
    if scratch_base is None:
        baseline_temp = tempfile.TemporaryDirectory(prefix="governance-readiness-")
        scratch = Path(baseline_temp.name)
        cleanup_scratch = baseline_temp.cleanup
    else:
        scratch = Path(tempfile.mkdtemp(prefix="governance-readiness-", dir=scratch_base))

        def cleanup_scratch() -> None:
            shutil.rmtree(scratch, ignore_errors=True)

    baseline_roots, baseline_errors = _capture_baseline(roots, scratch / "baseline")
    head_before = _git_head(repo)
    git_status_before = _git_status(repo)
    snapshots_before = _snapshot_roots(roots)

    readiness = assess_readiness(artifact, signoff=signoff)
    invalid = list(readiness.invalid)
    if signoff_error:
        invalid.append(f"signoff:{signoff_error}")
    if scratch_error:
        invalid.append(scratch_error)

    harness: dict[str, object] = {"status": "blocked", "command_count": 0}
    specs: list[dict[str, object]] = []
    if artifact is not None and artifact.is_dir():
        invalid.extend(_semantic_artifact_errors(artifact))
        harness, specs, harness_errors = _validate_harness(artifact)
        invalid.extend(harness_errors)

    artifact_ready = readiness.ready and not invalid
    blockers: list[str] = []
    if not readiness.ready:
        blockers.extend(readiness.missing)
        blockers.extend(readiness.invalid)
    if invalid:
        blockers.extend(invalid)
    if signoff_error:
        blockers.append("signoff:invalid")
    if harness.get("status") != "valid":
        blockers.append("redtest-harness-v0.4.json:invalid")
    if head_before is None:
        blockers.append("head:unavailable")

    implementation_kind = harness.get("implementation_kind")
    implementation_evidence = harness.get("implementation_evidence")
    fake_implementation = implementation_kind == "fake"
    if implementation_kind == "real" and (
        not isinstance(implementation_evidence, str) or not implementation_evidence.strip()
    ):
        blockers.append("implementation:evidence_required")

    if blockers:
        expected_state = FINAL_WIRING_STATUS
        expected_reason = blockers[0]
    elif fake_implementation:
        expected_state = FAKE_IMPLEMENTATION_STATE
        expected_reason = "fake_implementation_not_evidence"
    else:
        expected_state = READY_FOR_V04_WIRING
        expected_reason = "all_readiness_checks_passed"

    command_results: list[dict[str, object]] = []
    execution_error: str | None = None
    if not blockers and not fake_implementation and artifact is not None:
        try:
            artifacts_copy = scratch / "artifacts"
            shutil.copytree(artifact, artifacts_copy, symlinks=True)
            for spec in specs:
                command_results.append(
                    _run_command(spec, artifacts_copy=artifacts_copy, scratch=scratch)
                )
        except (OSError, shutil.Error) as exc:
            execution_error = f"scratch_preparation_failed:{type(exc).__name__}"

    head_after = _git_head(repo)
    git_status_after = _git_status(repo)
    snapshots_after = _snapshot_roots(roots)
    zero_write = _independent_zero_write(
        snapshots_before,
        snapshots_after,
        baseline_roots=baseline_roots,
        baseline_errors=baseline_errors,
        head_before=head_before,
        head_after=head_after,
        git_status_before=git_status_before,
        git_status_after=git_status_after,
    )
    cleanup_scratch()

    resume_requested = resume_evidence is not None or resume_error is not None
    resume_report = assess_resume_authorization(resume_evidence, error=resume_error)
    all_exist = bool(command_results) and all(item["exists"] for item in command_results)
    all_executed = bool(command_results) and all(item["executed"] for item in command_results)
    all_identity_matched = bool(command_results) and all(
        item["command_identity_match"] for item in command_results
    )
    all_passed = bool(command_results) and all(item["passed"] for item in command_results)
    if execution_error:
        readiness_state = "READINESS_PROBE_FAILED"
        readiness_reason = execution_error
    elif not all_passed and command_results:
        failed = next(item for item in command_results if not item["passed"])
        readiness_state = "READINESS_PROBE_FAILED"
        readiness_reason = f"{failed['id']}:{failed['detail']}"
    elif not zero_write["zero_write"]:
        readiness_state = "READINESS_PROBE_FAILED"
        readiness_reason = "independent_zero_write_failed"
    else:
        readiness_state = expected_state
        readiness_reason = expected_reason

    readiness_ready = (
        readiness_state == READY_FOR_V04_WIRING
        and all_passed
        and zero_write["zero_write"]
    )
    resume_authorized = readiness_ready and resume_requested and bool(resume_report["authorized"])
    if resume_requested and not readiness_ready:
        resume_report = {
            **resume_report,
            "authorized": False,
            "status": "RESUME_BLOCKED",
            "missing": tuple(
                dict.fromkeys(
                    [f"readiness:{readiness_state}", *resume_report["missing"]]
                )
            ),
            "readiness_state": readiness_state,
            "readiness_ready": False,
        }
        actual_state = readiness_state
        actual_reason = readiness_reason
    elif resume_requested and not bool(resume_report["authorized"]):
        resume_report = {
            **resume_report,
            "readiness_state": readiness_state,
            "readiness_ready": True,
        }
        actual_state = "RESUME_BLOCKED"
        actual_reason = str(resume_report["missing"][0])
    else:
        if resume_requested:
            resume_report = {
                **resume_report,
                "readiness_state": readiness_state,
                "readiness_ready": True,
            }
        actual_state = readiness_state
        actual_reason = readiness_reason

    ready = readiness_ready and (not resume_requested or resume_authorized)
    expected_writes = {str(item["id"]): item["expected_write_assertions"] for item in command_results}
    actual_writes = {str(item["id"]): item["actual_write_assertions"] for item in command_results}
    exit_codes = {str(item["id"]): item["exit_code"] for item in command_results}
    report: dict[str, object] = {
        "schema_version": VERIFY_READINESS_SCHEMA,
        "ready": ready,
        "status": actual_state,
        "final_wiring_status": FINAL_WIRING_STATUS,
        "human_approval_policy": HumanApprovalPolicy().to_dict(),
        "resume_authorized": resume_authorized,
        "resume_authorization": resume_report,
        "artifact_status": {
            "status": readiness.status if artifact_ready else FINAL_WIRING_STATUS,
            "ready": artifact_ready,
            "missing": list(readiness.missing),
            "invalid": list(dict.fromkeys(invalid)),
            "signoff": {
                "team_a": signoff.team_a if signoff else False,
                "team_b": signoff.team_b if signoff else False,
                "zcode": signoff.zcode if signoff else False,
                "team_a_evidence": signoff.team_a_evidence if signoff else "",
                "team_b_evidence": signoff.team_b_evidence if signoff else "",
                "zcode_evidence": signoff.zcode_evidence if signoff else "",
            },
            "harness": harness,
        },
        "expected_state": expected_state,
        "expected_reason": expected_reason,
        "actual_state": actual_state,
        "actual_reason": actual_reason,
        "write_assertions": {
            "all_match": all_passed,
            "expected": expected_writes,
            "actual": actual_writes,
        },
        "command_identity": {
            "all_match": all_identity_matched,
            "expected": {
                str(item["id"]): item["expected_command_identity"] for item in command_results
            },
            "actual": {
                str(item["id"]): item["actual_command_identity"] for item in command_results
            },
        },
        "command_existence": {
            "all_exist": all_exist,
            "missing": [str(item["id"]) for item in command_results if not item["exists"]],
            "commands": [
                {
                    "id": item["id"],
                    "argv": item["argv"],
                    "exists": item["exists"],
                    "resolved_command": item["resolved_command"],
                }
                for item in command_results
            ],
        },
        "real_execution": {
            "all_executed": all_executed,
            "all_identity_matched": all_identity_matched,
            "probe_child_process_count": sum(1 for item in command_results if item["executed"]),
            "timed_out": any(item["timed_out"] for item in command_results),
        },
        "exit_codes": exit_codes,
        "exit_code": 0 if ready else 1,
        "head": {
            "before": head_before,
            "after": head_after,
            "unchanged": head_before == head_after,
        },
        "snapshots": {"before": snapshots_before, "after": snapshots_after},
        "independent_zero_write": zero_write,
        "commands": command_results,
    }
    return report


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Verify V1 governance readiness with machine JSON output")
    parser.add_argument("--artifact-root", type=Path)
    parser.add_argument("--signoff", type=Path)
    parser.add_argument("--resume-evidence", type=Path)
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    parser.add_argument("--protected-root", type=Path, action="append", default=[])
    parser.add_argument(
        "--scratch-root",
        type=Path,
        default=None,
        help="optional persistent scratch base outside repo/artifact/protected roots",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    signoff: V04Signoff | None = None
    signoff_error: str | None = None
    resume_evidence: ResumeAuthorizationEvidence | None = None
    resume_error: str | None = None
    if args.signoff is not None:
        try:
            signoff = load_signoff(args.signoff)
        except Exception as exc:  # noqa: BLE001 - CLI reports invalid signoff as JSON
            signoff_error = f"{type(exc).__name__}: {exc}"
    if args.resume_evidence is not None:
        try:
            resume_evidence = load_resume_evidence(args.resume_evidence)
        except Exception as exc:  # noqa: BLE001 - CLI reports invalid resume evidence as JSON
            resume_error = f"{type(exc).__name__}: {exc}"
    report = verify_readiness(
        resolve_artifact_root(args.artifact_root),
        signoff=signoff,
        signoff_error=signoff_error,
        resume_evidence=resume_evidence,
        resume_error=resume_error,
        repo_root=args.repo_root,
        protected_roots=args.protected_root,
        scratch_root=args.scratch_root,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if report["ready"] else 1


__all__ = [
    "FAKE_IMPLEMENTATION_STATE",
    "REDTEST_HARNESS_SCHEMA",
    "VERIFY_READINESS_SCHEMA",
    "ProbeResult",
    "WriteAssertions",
    "evaluate_probe",
    "load_resume_evidence",
    "load_signoff",
    "main",
    "run_callable_probe",
    "verify_readiness",
]


if __name__ == "__main__":
    raise SystemExit(main())

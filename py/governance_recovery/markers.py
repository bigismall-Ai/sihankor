"""Append-only recovery markers.

A marker file is either wholly readable and ordered, or it is not evidence.
This module never truncates, rewrites, repairs, or deletes a marker.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Mapping

from .checkpoint_refs import (
    CheckpointAuthorityViolation,
    validate_marker_checkpoint_details,
)
from .errors import MarkerError


IDLE = "IDLE"
BACKUP_INTENT = "BACKUP_INTENT"
BACKUP_COMPLETE = "BACKUP_COMPLETE"
STAGING_VERIFIED = "STAGING_VERIFIED"
SWITCH_AUTHORIZED = "SWITCH_AUTHORIZED"
SWITCH_INTENT = "SWITCH_INTENT"
SWITCH_COMMITTED = "SWITCH_COMMITTED"
SWITCH_UNCERTAIN = "SWITCH_UNCERTAIN"
ACCEPTED = "ACCEPTED"
CLOSED = "CLOSED"
HALTED = "HALTED"

STATES = (
    IDLE,
    BACKUP_INTENT,
    BACKUP_COMPLETE,
    STAGING_VERIFIED,
    SWITCH_AUTHORIZED,
    SWITCH_INTENT,
    SWITCH_COMMITTED,
    SWITCH_UNCERTAIN,
    ACCEPTED,
    CLOSED,
    HALTED,
)

TRANSITIONS: dict[str, tuple[str, ...]] = {
    IDLE: (BACKUP_INTENT, HALTED),
    BACKUP_INTENT: (BACKUP_COMPLETE, HALTED),
    BACKUP_COMPLETE: (STAGING_VERIFIED, HALTED),
    STAGING_VERIFIED: (SWITCH_AUTHORIZED, HALTED),
    SWITCH_AUTHORIZED: (SWITCH_INTENT, HALTED),
    SWITCH_INTENT: (SWITCH_COMMITTED, SWITCH_UNCERTAIN, HALTED),
    SWITCH_COMMITTED: (ACCEPTED, HALTED),
    SWITCH_UNCERTAIN: (HALTED,),
    ACCEPTED: (CLOSED, HALTED),
    CLOSED: (HALTED,),
    HALTED: (),
}

_ROUND_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def validate_round_id(round_id: str) -> str:
    if not isinstance(round_id, str) or not _ROUND_ID.fullmatch(round_id):
        raise MarkerError("round_id must be a safe relative identifier")
    if len(round_id) > 180:
        raise MarkerError("round_id is too long")
    return round_id


def marker_path(root: str | os.PathLike[str], round_id: str) -> Path:
    validate_round_id(round_id)
    return Path(root) / "markers" / f"{round_id}.ndjson"


def current_state(markers: list[dict[str, Any]]) -> str:
    return str(markers[-1]["state"]) if markers else IDLE


def current_head(markers: list[dict[str, Any]]) -> int:
    return int(markers[-1]["seq"]) if markers else 0


def load_markers(
    root: str | os.PathLike[str], round_id: str
) -> tuple[list[dict[str, Any]], list[str]]:
    """Read and mechanically validate one marker log.

    The returned error list is authoritative.  Callers must not append when it
    is non-empty, because doing so could turn a residual tail into a seemingly
    valid log.
    """

    validate_round_id(round_id)
    path = marker_path(root, round_id)
    if not path.exists():
        return [], []
    if not path.is_file() or path.is_symlink():
        return [], [f"marker is not a regular file: {path}"]

    try:
        raw = path.read_bytes()
    except OSError as exc:
        return [], [f"marker read failed: {exc}"]

    if not raw:
        return [], ["marker file is empty residual state"]
    if not raw.endswith(b"\n"):
        return [], ["marker residual tail: missing final newline"]

    markers: list[dict[str, Any]] = []
    errors: list[str] = []
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        return [], [f"marker is not UTF-8: {exc}"]

    seen_seq: set[int] = set()
    for line_no, line in enumerate(text.splitlines(), start=1):
        if not line:
            errors.append(f"marker line {line_no} is blank")
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError as exc:
            errors.append(f"marker line {line_no} is not JSON: {exc.msg}")
            continue
        if not isinstance(item, dict):
            errors.append(f"marker line {line_no} is not an object")
            continue
        seq = item.get("seq")
        state = item.get("state")
        marker_round = item.get("round_id")
        if not isinstance(seq, int) or isinstance(seq, bool):
            errors.append(f"marker line {line_no} has no integer seq")
            continue
        if seq in seen_seq:
            errors.append(f"marker double head at seq {seq}")
        seen_seq.add(seq)
        if seq != line_no:
            errors.append(
                f"marker gap/out-of-order seq at line {line_no}: got {seq}"
            )
        if state not in STATES:
            errors.append(f"marker line {line_no} has unknown state {state!r}")
        if marker_round != round_id:
            errors.append(f"marker line {line_no} has wrong round_id")
        if not isinstance(item.get("actor"), str) or not item.get("actor"):
            errors.append(f"marker line {line_no} has no actor")
        details = item.get("details")
        if isinstance(details, Mapping):
            try:
                validate_marker_checkpoint_details(details)
            except CheckpointAuthorityViolation as exc:
                errors.append(f"marker line {line_no} {exc}")
        markers.append(item)

    previous = IDLE
    for item in markers:
        state = item.get("state")
        if state not in STATES:
            continue
        allowed = TRANSITIONS.get(previous, ())
        if state not in allowed:
            errors.append(
                f"marker invalid transition {previous} -> {state} at seq {item.get('seq')}"
            )
        if "previous" in item and item["previous"] != previous:
            errors.append(
                f"marker previous-head mismatch at seq {item.get('seq')}"
            )
        previous = state

    if len(markers) != len(text.splitlines()):
        errors.append("marker contains unparsable lines")
    return markers, errors


def append_marker(
    root: str | os.PathLike[str],
    round_id: str,
    state: str,
    *,
    actor: str,
    details: Mapping[str, Any] | None = None,
    expected_head: int | None = None,
) -> dict[str, Any]:
    """Append one complete marker and fsync it.

    A single ``os.write`` is used intentionally.  A short write or an error
    after a partial write is left in place for a human to see; it is never
    completed or truncated here.
    """

    validate_round_id(round_id)
    if state not in STATES:
        raise MarkerError(f"unknown marker state: {state!r}")
    if not isinstance(actor, str) or not actor:
        raise MarkerError("marker actor is required")
    normalized_details = dict(details) if details is not None else None
    if normalized_details:
        validate_marker_checkpoint_details(normalized_details)

    markers, errors = load_markers(root, round_id)
    if errors:
        raise MarkerError("; ".join(errors))
    previous = current_state(markers)
    if state not in TRANSITIONS[previous]:
        raise MarkerError(f"invalid marker transition {previous} -> {state}")
    head = current_head(markers)
    if expected_head is not None and head != expected_head:
        raise MarkerError(
            f"marker head changed: expected {expected_head}, found {head}"
        )

    marker: dict[str, Any] = {
        "format": "sihankor-recovery-marker-v1",
        "seq": head + 1,
        "round_id": round_id,
        "previous": previous,
        "state": state,
        "actor": actor,
    }
    if normalized_details:
        marker["details"] = normalized_details
    payload = (
        json.dumps(marker, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        + "\n"
    ).encode("utf-8")

    path = marker_path(root, round_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        written = os.write(fd, payload)
        if written != len(payload):
            raise MarkerError(
                f"marker short write: wrote {written} of {len(payload)} bytes"
            )
        os.fsync(fd)
        with path.open("rb") as handle:
            handle.seek(max(0, path.stat().st_size - len(payload)))
            if handle.read(len(payload)) != payload:
                raise MarkerError("marker read-back mismatch after append")
    finally:
        os.close(fd)
    _fsync_directory(path.parent)
    return marker


def _fsync_directory(path: Path) -> None:
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        # Directory fsync is not available on every platform.  File fsync above
        # is still mandatory; failure to fsync a directory never permits repair.
        pass
    finally:
        os.close(fd)

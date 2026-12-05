"""Atomic, package-local freeze state.

The freeze marker is an ordinary JSON file.  It is written to a same-directory
temporary file, fsynced, atomically replaced into place, fsynced again, and read
back before a receipt is returned.  A malformed residual marker fails closed.
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
from pathlib import Path
from typing import Any

from .contracts import (
    FreezeReceipt,
    FreezeRequest,
    FreezeFailed,
    ReplicaFrozen,
)
from .pages import canonical_json_bytes


FREEZE_SCHEMA = "i2-replica-freeze/v1"
FREEZE_FILENAME = "replica-freeze.json"


def _fsync_directory(path: Path) -> None:
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        # Directory fsync is unavailable on some platforms.  The file itself
        # has already been fsynced and atomically replaced.
        pass
    finally:
        os.close(fd)


class ReplicaFreezer:
    """Real freeze controller backed by one atomic marker on disk."""

    def __init__(self, root: str | os.PathLike[str]) -> None:
        self.root = Path(root).expanduser().resolve()
        self.marker_path = self.root / FREEZE_FILENAME
        self._mutex = threading.RLock()

    def _read_marker(self) -> dict[str, Any] | None:
        if not self.marker_path.exists():
            return None
        if self.marker_path.is_symlink() or not self.marker_path.is_file():
            raise FreezeFailed(f"freeze marker is not a regular file: {self.marker_path}")
        try:
            raw = self.marker_path.read_bytes()
            marker = json.loads(raw.decode("utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise FreezeFailed(f"freeze marker cannot be read: {exc}") from exc
        if not isinstance(marker, dict) or marker.get("schema_version") != FREEZE_SCHEMA:
            raise FreezeFailed("freeze marker has an invalid schema")
        if marker.get("accepted") is not True:
            raise FreezeFailed("freeze marker is not an accepted freeze")
        if not isinstance(marker.get("freeze_id"), str) or not marker["freeze_id"]:
            raise FreezeFailed("freeze marker has no freeze_id")
        return marker

    @staticmethod
    def _receipt(marker: dict[str, Any], marker_path: Path) -> FreezeReceipt:
        return FreezeReceipt(
            freeze_id=marker["freeze_id"],
            accepted=True,
            reason=str(marker.get("reason", "")),
            marker_path=str(marker_path),
        )

    def ensure_active(self) -> None:
        """Reject work if a confirmed freeze marker already exists."""

        with self._mutex:
            marker = self._read_marker()
            if marker is not None:
                raise ReplicaFrozen(
                    f"replica state is frozen by {marker['freeze_id']} "
                    f"at {self.marker_path}"
                )

    def is_frozen(self) -> bool:
        with self._mutex:
            return self._read_marker() is not None

    def freeze(self, request: FreezeRequest) -> FreezeReceipt:
        """Atomically persist the first freeze request and confirm it by readback."""

        with self._mutex:
            existing = self._read_marker()
            if existing is not None:
                return self._receipt(existing, self.marker_path)
            if request.state.value == "identical_replica":
                raise FreezeFailed("a clean reconciliation must not be frozen")

            marker = {
                "schema_version": FREEZE_SCHEMA,
                "freeze_id": (
                    f"freeze:{request.scope.scope_type}:{request.scope.scope_id}"
                ),
                "accepted": True,
                "state": request.state.value,
                "scope": {
                    "scope_type": request.scope.scope_type,
                    "scope_id": request.scope.scope_id,
                },
                "event_refs": [
                    {"stream": ref.stream, "seq": ref.seq}
                    for ref in request.event_refs
                ],
                "decision_slots": [
                    {
                        "entity_kind": slot.entity_kind,
                        "entity_id": slot.entity_id,
                        "slot_name": slot.slot_name,
                    }
                    for slot in request.decision_slots
                ],
                "reason": request.reason,
            }
            payload = canonical_json_bytes(marker) + b"\n"
            self.root.mkdir(parents=True, exist_ok=True)
            fd, temporary_name = tempfile.mkstemp(
                prefix=".replica-freeze-", suffix=".tmp", dir=self.root
            )
            temporary = Path(temporary_name)
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(payload)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(temporary, self.marker_path)
                _fsync_directory(self.root)
                confirmed = self._read_marker()
                if confirmed != marker:
                    raise FreezeFailed("freeze marker read-back mismatch")
                return self._receipt(confirmed, self.marker_path)
            except FreezeFailed:
                raise
            except OSError as exc:
                raise FreezeFailed(f"freeze marker write failed: {exc}") from exc
            finally:
                try:
                    temporary.unlink()
                except FileNotFoundError:
                    pass


def ensure_active(freezer: object) -> None:
    """Call the optional real-state guard without imposing it on test doubles."""

    guard = getattr(freezer, "ensure_active", None)
    if callable(guard):
        guard()


__all__ = [
    "FREEZE_SCHEMA",
    "FREEZE_FILENAME",
    "ReplicaFreezer",
    "ensure_active",
]

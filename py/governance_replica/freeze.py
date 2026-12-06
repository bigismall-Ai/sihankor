"""Atomic, package-local freeze state.

The freeze marker is an ordinary JSON file.  It is written to a same-directory
temporary file, fsynced, atomically replaced into place, fsynced again, and read
back before a receipt is returned.  A malformed residual marker fails closed.
"""
from __future__ import annotations

import base64
import binascii
import json
import os
import sqlite3
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from governance_ledger import Ledger

from .contracts import (
    FreezeReceipt,
    FreezeRequest,
    FreezeFailed,
    ReplicaFrozen,
)
from .pages import canonical_json_bytes


FREEZE_SCHEMA = "i2-replica-freeze/v1"
FREEZE_FILENAME = "replica-freeze.json"

CONTROL_DB_VERSION = 3
CONTROL_SCHEMA_VERSION = 2
CONTROL_REQUEST_SCHEMAS = frozenset(
    {"control-request/v1", "ledger-control-request/v1"}
)
CHECKPOINT_SCOPE = "effective_committed_projection_v1"
CONTROL_ACTIONS = frozenset(
    {
        "device_bind",
        "freeze",
        "unfreeze",
        "checkpoint",
        "authorization.consume.intent",
        "authorization.consume.result",
        "authorization.consume.compensation",
    }
)
_CONTROL_REQUEST_KEYS = (
    "schema_version",
    "control_id",
    "device_id",
    "action",
    "actor",
    "reason",
    "authorization_ref",
    "event_refs",
    "decision_slots",
    "scope",
    "through_local_seq",
    "inventory_ref",
    "checkpoint_ref",
)
_CONTROL_COLUMNS = (
    "control_seq",
    "control_id",
    "device_id",
    "action",
    "actor",
    "reason",
    "authorization_ref",
    "event_refs_json",
    "decision_slots_json",
    "scope",
    "through_local_seq",
    "inventory_ref_json",
    "checkpoint_ref_json",
    "request_bytes",
    "receipt_bytes",
    "previous_control_seq",
    "event_head_id",
    "state_after",
    "schema_version",
    "created_at",
)
_REQUIRED_CONTROL_TRIGGERS = (
    "trg_ledger_control_no_update",
    "trg_ledger_control_no_delete",
    "trg_ledger_control_no_overwrite",
    "trg_ledger_control_first_row_bind",
    "trg_ledger_control_single_bind",
    "trg_ledger_control_device_binding",
    "trg_ledger_control_previous_chain",
    "trg_ledger_control_event_head_exact",
    "trg_ledger_control_valid_transition",
    "trg_governance_events_freeze_guard",
    "trg_governance_events_device_guard",
)


class ControlLedgerError(RuntimeError):
    """The authoritative I1 control table is missing, corrupt, or unavailable."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _compact_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    )


def _ordered_bytes(value: Mapping[str, Any]) -> bytes:
    return _compact_json(value).encode("utf-8")


def _text(value: object, *, maximum: int) -> bool:
    return (
        isinstance(value, str)
        and bool(value.strip())
        and len(value) <= maximum
        and not any(ord(character) < 32 or ord(character) == 127 for character in value)
    )


def _field_value(value: object, name: str, default: Any = None) -> Any:
    if isinstance(value, Mapping):
        return value.get(name, default)
    return getattr(value, name, default)


def _opaque_ref(value: object) -> bool:
    return (
        isinstance(value, Mapping)
        and set(value) == {"copy_id", "source_id", "local_id"}
        and _text(value.get("copy_id"), maximum=128)
        and _text(value.get("source_id"), maximum=128)
        and _text(value.get("local_id"), maximum=256)
    )


def _normalized_opaque_ref(value: Mapping[str, object]) -> dict[str, object]:
    return {
        "copy_id": value["copy_id"],
        "source_id": value["source_id"],
        "local_id": value["local_id"],
    }


def _canonical_base64(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        decoded = base64.b64decode(value.encode("ascii"), validate=True)
    except (UnicodeEncodeError, binascii.Error):
        return False
    return base64.b64encode(decoded).decode("ascii") == value


def _decision_slot(value: object) -> bool:
    if isinstance(value, str):
        return _canonical_base64(value)
    if not isinstance(value, Mapping) or not _text(
        value.get("schema_version"), maximum=128
    ):
        return False
    if set(value) == {"schema_version", "content_base64"}:
        return _canonical_base64(value.get("content_base64"))
    if set(value) == {"schema_version", "ref"}:
        return _opaque_ref(value.get("ref"))
    return False


def _normalized_decision_slot(value: object) -> object:
    if isinstance(value, str):
        return value
    if set(value) == {"schema_version", "content_base64"}:
        return {
            "schema_version": value["schema_version"],
            "content_base64": value["content_base64"],
        }
    return {
        "schema_version": value["schema_version"],
        "ref": _normalized_opaque_ref(value["ref"]),
    }


_CONTROL_DDL = (
    """
    CREATE TABLE ledger_control (
        control_seq          INTEGER PRIMARY KEY AUTOINCREMENT,
        control_id           TEXT    NOT NULL UNIQUE CHECK (length(trim(control_id)) > 0),
        device_id            TEXT    NOT NULL CHECK (length(trim(device_id)) > 0),
        action               TEXT    NOT NULL CHECK (action IN (
            'device_bind', 'freeze', 'unfreeze', 'checkpoint',
            'authorization.consume.intent',
            'authorization.consume.result',
            'authorization.consume.compensation'
        )),
        actor                TEXT    NOT NULL CHECK (length(trim(actor)) > 0),
        reason               TEXT    NOT NULL,
        authorization_ref    TEXT,
        event_refs_json      TEXT    NOT NULL,
        decision_slots_json  TEXT    NOT NULL,
        scope                TEXT,
        through_local_seq    INTEGER,
        inventory_ref_json   TEXT,
        checkpoint_ref_json  TEXT,
        request_bytes        BLOB    NOT NULL CHECK (length(request_bytes) > 0),
        receipt_bytes        BLOB,
        previous_control_seq INTEGER,
        event_head_id        INTEGER NOT NULL CHECK (event_head_id >= 0),
        state_after          TEXT    NOT NULL CHECK (state_after IN ('active', 'frozen')),
        schema_version       INTEGER NOT NULL CHECK (schema_version = 2),
        created_at           TEXT    NOT NULL CHECK (length(created_at) > 0),
        CHECK (previous_control_seq IS NULL OR previous_control_seq < control_seq),
        CHECK (
            (action = 'unfreeze' AND authorization_ref IS NOT NULL AND length(trim(authorization_ref)) > 0)
            OR
            (action <> 'unfreeze' AND authorization_ref IS NULL)
        ),
        CHECK (
            (action = 'checkpoint'
             AND scope = 'effective_committed_projection_v1'
             AND through_local_seq IS NOT NULL AND through_local_seq >= 0
             AND inventory_ref_json IS NOT NULL
             AND checkpoint_ref_json IS NOT NULL)
            OR
            (action <> 'checkpoint'
             AND scope IS NULL
             AND through_local_seq IS NULL
             AND inventory_ref_json IS NULL
             AND checkpoint_ref_json IS NULL)
        ),
        CHECK (
            (action = 'device_bind' AND receipt_bytes IS NULL)
            OR
            (action <> 'device_bind' AND receipt_bytes IS NOT NULL)
        )
    )
    """,
    """
    CREATE UNIQUE INDEX idx_ledger_control_checkpoint_ref
    ON ledger_control(device_id, checkpoint_ref_json)
    WHERE checkpoint_ref_json IS NOT NULL
    """,
    """
    CREATE INDEX idx_ledger_control_device_seq
    ON ledger_control(device_id, control_seq)
    """,
    """
    CREATE TRIGGER trg_ledger_control_no_update
    BEFORE UPDATE ON ledger_control
    BEGIN
        SELECT RAISE(ABORT, 'ledger_control is append-only: UPDATE refused');
    END
    """,
    """
    CREATE TRIGGER trg_ledger_control_no_delete
    BEFORE DELETE ON ledger_control
    BEGIN
        SELECT RAISE(ABORT, 'ledger_control is append-only: DELETE refused');
    END
    """,
    """
    CREATE TRIGGER trg_ledger_control_no_overwrite
    BEFORE INSERT ON ledger_control
    WHEN EXISTS (SELECT 1 FROM ledger_control WHERE control_id = NEW.control_id)
    BEGIN
        SELECT RAISE(ABORT, 'ledger_control identity overwrite refused');
    END
    """,
    """
    CREATE TRIGGER trg_ledger_control_first_row_bind
    BEFORE INSERT ON ledger_control
    WHEN NOT EXISTS (SELECT 1 FROM ledger_control)
     AND NEW.action <> 'device_bind'
    BEGIN
        SELECT RAISE(ABORT, 'first ledger_control row must be device_bind');
    END
    """,
    """
    CREATE TRIGGER trg_ledger_control_single_bind
    BEFORE INSERT ON ledger_control
    WHEN NEW.action = 'device_bind'
     AND EXISTS (SELECT 1 FROM ledger_control WHERE action = 'device_bind')
    BEGIN
        SELECT RAISE(ABORT, 'only one device_bind row is allowed');
    END
    """,
    """
    CREATE TRIGGER trg_ledger_control_device_binding
    BEFORE INSERT ON ledger_control
    WHEN EXISTS (SELECT 1 FROM ledger_control WHERE action = 'device_bind')
     AND NEW.device_id <> (SELECT device_id FROM ledger_control WHERE action = 'device_bind')
    BEGIN
        SELECT RAISE(ABORT, 'ledger_control device binding mismatch');
    END
    """,
    """
    CREATE TRIGGER trg_ledger_control_previous_chain
    BEFORE INSERT ON ledger_control
    WHEN
        (NOT EXISTS (SELECT 1 FROM ledger_control)
         AND NEW.previous_control_seq IS NOT NULL)
        OR
        (EXISTS (SELECT 1 FROM ledger_control)
         AND NEW.previous_control_seq IS NOT (
             SELECT MAX(control_seq) FROM ledger_control
         ))
    BEGIN
        SELECT RAISE(ABORT, 'ledger_control previous_control_seq mismatch');
    END
    """,
    """
    CREATE TRIGGER trg_ledger_control_event_head_exact
    BEFORE INSERT ON ledger_control
    WHEN NEW.event_head_id IS NOT (SELECT COALESCE(MAX(id), 0) FROM events)
    BEGIN
        SELECT RAISE(ABORT, 'ledger_control event_head_id mismatch');
    END
    """,
    """
    CREATE TRIGGER trg_ledger_control_valid_transition
    BEFORE INSERT ON ledger_control
    WHEN
        (NEW.action = 'device_bind' AND (
            NEW.state_after <> 'active' OR EXISTS (SELECT 1 FROM ledger_control)
        ))
        OR
        (NEW.action = 'freeze' AND COALESCE((
            SELECT state_after FROM ledger_control ORDER BY control_seq DESC LIMIT 1
        ), 'active') <> 'active')
        OR
        (NEW.action = 'unfreeze' AND COALESCE((
            SELECT state_after FROM ledger_control ORDER BY control_seq DESC LIMIT 1
        ), 'active') <> 'frozen')
        OR
        (NEW.action IN (
            'checkpoint',
            'authorization.consume.intent',
            'authorization.consume.result',
            'authorization.consume.compensation'
        ) AND NEW.state_after IS NOT COALESCE((
            SELECT state_after FROM ledger_control ORDER BY control_seq DESC LIMIT 1
        ), 'active'))
    BEGIN
        SELECT RAISE(ABORT, 'invalid ledger_control state transition');
    END
    """,
    """
    CREATE TRIGGER trg_governance_events_freeze_guard
    BEFORE INSERT ON events
    WHEN COALESCE((
        SELECT state_after FROM ledger_control
        ORDER BY control_seq DESC LIMIT 1
    ), 'active') = 'frozen'
    BEGIN
        SELECT RAISE(ABORT, 'ledger frozen: business INSERT refused');
    END
    """,
    """
    CREATE TRIGGER trg_governance_events_device_guard
    BEFORE INSERT ON events
    WHEN NOT EXISTS (
        SELECT 1 FROM ledger_control
        WHERE action = 'device_bind'
          AND device_id = NEW.device
    )
    BEGIN
        SELECT RAISE(ABORT, 'device binding absent or mismatched');
    END
    """,
)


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


class LedgerControlLedger:
    """Real I1 control authority backed by the governance ledger's SQLite file.

    Freeze, unfreeze, and checkpoint records share one append-only
    ``ledger_control`` table and one ``control_seq``.  The wrapper uses the
    existing :class:`governance_ledger.Ledger` writer lock and transaction
    primitive; it does not create a sidecar or a second authority.
    """

    def __init__(self, ledger: Ledger) -> None:
        if ledger is None or not isinstance(ledger, Ledger):
            raise ControlLedgerError("a real governance Ledger is required")
        self.ledger = ledger
        self.device_id = ledger.writer_id
        self._mutex = threading.RLock()
        self._initialize()

    def _initialize(self) -> None:
        with self.ledger.transaction() as conn:
            exists = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'ledger_control'"
            ).fetchone()
            if exists is None:
                version = int(conn.execute("PRAGMA user_version").fetchone()[0])
                event_count = int(
                    conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
                )
                if event_count or version != 1:
                    raise ControlLedgerError(
                        "existing non-empty or unsupported ledger requires an explicit migration"
                    )
                for statement in _CONTROL_DDL:
                    conn.execute(statement)
                request = {
                    "schema_version": "control-request/v1",
                    "control_id": f"device_bind:{self.device_id}",
                    "device_id": self.device_id,
                    "action": "device_bind",
                    "actor": "i1.ledger_control",
                    "reason": "initialize-device-binding",
                    "authorization_ref": None,
                    "event_refs": [],
                    "decision_slots": [],
                    "scope": None,
                    "through_local_seq": None,
                    "inventory_ref": None,
                    "checkpoint_ref": None,
                }
                conn.execute(
                    """
                    INSERT INTO ledger_control (
                        control_seq, control_id, device_id, action, actor, reason,
                        authorization_ref, event_refs_json, decision_slots_json,
                        scope, through_local_seq, inventory_ref_json,
                        checkpoint_ref_json, request_bytes, receipt_bytes,
                        previous_control_seq, event_head_id, state_after,
                        schema_version, created_at
                    ) VALUES (
                        1, ?, ?, 'device_bind', ?, ?, NULL, '[]', '[]',
                        NULL, NULL, NULL, NULL, ?, NULL,
                        NULL, 0, 'active', 2, ?
                    )
                    """,
                    (
                        request["control_id"],
                        self.device_id,
                        request["actor"],
                        request["reason"],
                        _ordered_bytes(request),
                        _utc_now(),
                    ),
                )
                conn.execute(f"PRAGMA user_version = {CONTROL_DB_VERSION}")
            self._verify_schema(conn)
            self._read_control_rows(conn, self.device_id)

    @staticmethod
    def _verify_schema(conn: sqlite3.Connection) -> None:
        version = int(conn.execute("PRAGMA user_version").fetchone()[0])
        if version != CONTROL_DB_VERSION:
            raise ControlLedgerError("ledger_control database version is not v3")
        columns = tuple(
            row["name"]
            for row in conn.execute("PRAGMA table_info(ledger_control)").fetchall()
        )
        if columns != _CONTROL_COLUMNS:
            raise ControlLedgerError("ledger_control schema does not match the 20-field contract")
        triggers = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'trigger'"
            ).fetchall()
        }
        missing = sorted(set(_REQUIRED_CONTROL_TRIGGERS) - triggers)
        if missing:
            raise ControlLedgerError(f"ledger_control triggers missing: {missing}")

    @staticmethod
    def _read_control_rows(
        conn: sqlite3.Connection, device_id: str
    ) -> list[sqlite3.Row]:
        if int(conn.execute("PRAGMA user_version").fetchone()[0]) != CONTROL_DB_VERSION:
            raise ControlLedgerError("ledger_control database version is not v3")
        table = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'ledger_control'"
        ).fetchone()
        if table is None:
            raise ControlLedgerError("ledger_control table is missing")
        rows = conn.execute(
            "SELECT * FROM ledger_control ORDER BY control_seq"
        ).fetchall()
        if not rows:
            raise ControlLedgerError("ledger_control has no device binding")

        expected_seq = 1
        previous_seq: int | None = None
        state = "active"
        previous_event_head = 0
        bind_count = 0
        for row in rows:
            if int(row["control_seq"]) != expected_seq:
                raise ControlLedgerError("ledger_control sequence is not contiguous")
            if row["previous_control_seq"] != previous_seq:
                raise ControlLedgerError("ledger_control previous chain is broken")
            if row["device_id"] != device_id:
                raise ControlLedgerError("ledger_control device binding mismatch")
            if int(row["schema_version"]) != CONTROL_SCHEMA_VERSION:
                raise ControlLedgerError("ledger_control row schema is unsupported")
            action = row["action"]
            if action not in CONTROL_ACTIONS:
                raise ControlLedgerError("ledger_control action is outside the closed set")
            event_head = int(row["event_head_id"])
            if event_head < previous_event_head:
                raise ControlLedgerError("ledger_control event head moved backwards")
            if state == "frozen" and event_head != previous_event_head:
                raise ControlLedgerError("business events advanced while frozen")
            previous_event_head = event_head

            if action == "device_bind":
                bind_count += 1
                if expected_seq != 1 or bind_count != 1 or row["state_after"] != "active":
                    raise ControlLedgerError("ledger_control device binding is invalid")
            else:
                if bind_count != 1:
                    raise ControlLedgerError("ledger_control row precedes device binding")
                if action == "freeze":
                    if state != "active" or row["state_after"] != "frozen":
                        raise ControlLedgerError("ledger_control freeze transition is invalid")
                elif action == "unfreeze":
                    if state != "frozen" or row["state_after"] != "active":
                        raise ControlLedgerError("ledger_control unfreeze transition is invalid")
                elif row["state_after"] != state:
                    raise ControlLedgerError("ledger_control audit action changed freeze state")
                if row["receipt_bytes"] is None:
                    raise ControlLedgerError("ledger_control accepted row has no receipt")
            state = row["state_after"]
            previous_seq = int(row["control_seq"])
            expected_seq += 1

        if bind_count != 1:
            raise ControlLedgerError("ledger_control must contain exactly one device binding")
        current_head = int(
            conn.execute("SELECT COALESCE(MAX(id), 0) FROM events").fetchone()[0]
        )
        if state == "frozen" and current_head != previous_event_head:
            raise ControlLedgerError("business events advanced after the freeze boundary")
        return list(rows)

    @staticmethod
    def _rejection(
        control_id: object,
        action: object,
        device_id: object,
        reason_code: str,
    ) -> dict[str, object]:
        return {
            "schema_version": "control-rejection-receipt/v1",
            "control_id": control_id if isinstance(control_id, str) else None,
            "action": action if isinstance(action, str) else None,
            "device_id": device_id if isinstance(device_id, str) else None,
            "reason_code": reason_code,
            "created_at": _utc_now(),
            "accepted": False,
        }

    @staticmethod
    def _validate_request(request: object) -> tuple[dict[str, object] | None, str]:
        if not isinstance(request, Mapping) or set(request) != set(_CONTROL_REQUEST_KEYS):
            return None, "invalid_request"
        value = {key: request[key] for key in _CONTROL_REQUEST_KEYS}
        if value["schema_version"] not in CONTROL_REQUEST_SCHEMAS:
            return None, "invalid_request"
        if not _text(value["control_id"], maximum=1024):
            return None, "invalid_request"
        if not _text(value["device_id"], maximum=128):
            return None, "invalid_request"
        action = value["action"]
        if action not in {"device_bind", "freeze", "unfreeze", "checkpoint"}:
            return None, "invalid_request"
        if not _text(value["actor"], maximum=256):
            return None, "invalid_request"
        if not isinstance(value["reason"], str) or len(value["reason"]) > 2000:
            return None, "invalid_request"

        authorization_ref = value["authorization_ref"]
        if action == "unfreeze":
            if not _text(authorization_ref, maximum=512):
                return None, "authorization_required"
        elif authorization_ref is not None:
            return None, "invalid_request"

        event_refs = value["event_refs"]
        if not isinstance(event_refs, list):
            return None, "invalid_request"
        normalized_refs: list[dict[str, object]] = []
        for ref in event_refs:
            if not isinstance(ref, Mapping) or set(ref) != {"device_id", "local_seq"}:
                return None, "invalid_request"
            if not _text(ref.get("device_id"), maximum=128):
                return None, "invalid_request"
            local_seq = ref.get("local_seq")
            if isinstance(local_seq, bool) or not isinstance(local_seq, int) or local_seq < 1:
                return None, "invalid_request"
            normalized_refs.append(
                {"device_id": ref["device_id"], "local_seq": local_seq}
            )
        if len({_compact_json(ref) for ref in normalized_refs}) != len(normalized_refs):
            return None, "invalid_request"
        value["event_refs"] = normalized_refs

        decision_slots = value["decision_slots"]
        if not isinstance(decision_slots, list) or any(
            not _decision_slot(slot) for slot in decision_slots
        ):
            return None, "invalid_request"
        if len({_compact_json(slot) for slot in decision_slots}) != len(decision_slots):
            return None, "invalid_request"
        value["decision_slots"] = [
            _normalized_decision_slot(slot) for slot in decision_slots
        ]

        bindings = (
            value["scope"],
            value["through_local_seq"],
            value["inventory_ref"],
            value["checkpoint_ref"],
        )
        if action == "checkpoint":
            if value["scope"] != CHECKPOINT_SCOPE:
                return None, "invalid_request"
            through = value["through_local_seq"]
            if isinstance(through, bool) or not isinstance(through, int) or through < 0:
                return None, "invalid_request"
            if not _opaque_ref(value["inventory_ref"]) or not _opaque_ref(
                value["checkpoint_ref"]
            ):
                return None, "invalid_request"
            inventory = _normalized_opaque_ref(value["inventory_ref"])
            checkpoint = _normalized_opaque_ref(value["checkpoint_ref"])
            if (inventory["copy_id"], inventory["source_id"]) != (
                checkpoint["copy_id"],
                checkpoint["source_id"],
            ):
                return None, "invalid_request"
            expected_control_id = f"checkpoint:{_compact_json(checkpoint)}"
            if value["control_id"] != expected_control_id:
                return None, "invalid_request"
            value["inventory_ref"] = inventory
            value["checkpoint_ref"] = checkpoint
        elif any(binding is not None for binding in bindings):
            return None, "invalid_request"
        return value, "ok"

    @staticmethod
    def _freeze_receipt(
        request: Mapping[str, object], control_seq: int, created_at: str
    ) -> dict[str, object]:
        action = request["action"]
        return {
            "schema_version": "freeze-receipt/v1",
            "freeze_id": request["control_id"],
            "device_id": request["device_id"],
            "action": action,
            "authorization_ref": request["authorization_ref"],
            "reason": request["reason"],
            "accepted": True,
            "state": "frozen" if action == "freeze" else "active",
            "reason_code": "ok",
            "control_seq": control_seq,
            "created_at": created_at,
        }

    @staticmethod
    def _checkpoint_receipt(
        request: Mapping[str, object], control_seq: int, created_at: str
    ) -> dict[str, object]:
        return {
            "schema_version": "checkpoint-receipt/v1",
            "checkpoint_ref": request["checkpoint_ref"],
            "device_id": request["device_id"],
            "scope": request["scope"],
            "through_local_seq": request["through_local_seq"],
            "inventory_ref": request["inventory_ref"],
            "accepted": True,
            "reason_code": "ok",
            "control_seq": control_seq,
            "created_at": created_at,
        }

    @staticmethod
    def _receipt_from_row(row: sqlite3.Row) -> dict[str, object]:
        try:
            receipt = json.loads(bytes(row["receipt_bytes"]).decode("utf-8"))
        except (TypeError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ControlLedgerError("ledger_control receipt bytes are invalid") from exc
        if not isinstance(receipt, dict) or receipt.get("accepted") is not True:
            raise ControlLedgerError("ledger_control receipt is not accepted")
        receipt["reason_code"] = "idempotent_replay"
        return receipt

    def append_control(self, request: Mapping[str, object]) -> Mapping[str, object]:
        """Atomically apply one freeze/unfreeze/checkpoint control request."""

        with self._mutex:
            value, reason = self._validate_request(request)
            if value is None:
                raw = request if isinstance(request, Mapping) else {}
                return self._rejection(
                    raw.get("control_id"),
                    raw.get("action"),
                    raw.get("device_id"),
                    reason,
                )
            if value["device_id"] != self.device_id:
                return self._rejection(
                    value["control_id"], value["action"], value["device_id"], "device_mismatch"
                )
            request_bytes = _ordered_bytes(value)
            try:
                with self.ledger.transaction() as conn:
                    rows = self._read_control_rows(conn, self.device_id)
                    existing = conn.execute(
                        "SELECT * FROM ledger_control WHERE control_id = ?",
                        (value["control_id"],),
                    ).fetchone()
                    if existing is not None:
                        if bytes(existing["request_bytes"]) != request_bytes:
                            reason_code = (
                                "checkpoint_ref_conflict"
                                if value["action"] == "checkpoint"
                                else "control_id_reuse"
                            )
                            return self._rejection(
                                value["control_id"],
                                value["action"],
                                value["device_id"],
                                reason_code,
                            )
                        if existing["action"] == "device_bind":
                            return self._rejection(
                                value["control_id"],
                                value["action"],
                                value["device_id"],
                                "invalid_request",
                            )
                        return self._receipt_from_row(existing)

                    if value["action"] == "checkpoint":
                        checkpoint_json = _compact_json(value["checkpoint_ref"])
                        same_ref = conn.execute(
                            "SELECT * FROM ledger_control "
                            "WHERE device_id = ? AND checkpoint_ref_json = ?",
                            (self.device_id, checkpoint_json),
                        ).fetchone()
                        if same_ref is not None:
                            if bytes(same_ref["request_bytes"]) != request_bytes:
                                return self._rejection(
                                    value["control_id"],
                                    "checkpoint",
                                    value["device_id"],
                                    "checkpoint_ref_conflict",
                                )
                            return self._receipt_from_row(same_ref)

                    current_state = rows[-1]["state_after"]
                    if value["action"] == "freeze" and current_state == "frozen":
                        return self._rejection(
                            value["control_id"], "freeze", value["device_id"], "ledger_frozen"
                        )
                    if value["action"] == "unfreeze" and current_state != "frozen":
                        return self._rejection(
                            value["control_id"], "unfreeze", value["device_id"], "invalid_request"
                        )

                    previous_seq = int(rows[-1]["control_seq"])
                    control_seq = previous_seq + 1
                    created_at = _utc_now()
                    if value["action"] == "checkpoint":
                        state_after = current_state
                        receipt = self._checkpoint_receipt(value, control_seq, created_at)
                    else:
                        state_after = "frozen" if value["action"] == "freeze" else "active"
                        receipt = self._freeze_receipt(value, control_seq, created_at)
                    event_head = int(
                        conn.execute("SELECT COALESCE(MAX(id), 0) FROM events").fetchone()[0]
                    )
                    conn.execute(
                        """
                        INSERT INTO ledger_control (
                            control_seq, control_id, device_id, action, actor, reason,
                            authorization_ref, event_refs_json, decision_slots_json,
                            scope, through_local_seq, inventory_ref_json,
                            checkpoint_ref_json, request_bytes, receipt_bytes,
                            previous_control_seq, event_head_id, state_after,
                            schema_version, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 2, ?)
                        """,
                        (
                            control_seq,
                            value["control_id"],
                            value["device_id"],
                            value["action"],
                            value["actor"],
                            value["reason"],
                            value["authorization_ref"],
                            _compact_json(value["event_refs"]),
                            _compact_json(value["decision_slots"]),
                            value["scope"],
                            value["through_local_seq"],
                            _compact_json(value["inventory_ref"])
                            if value["inventory_ref"] is not None
                            else None,
                            _compact_json(value["checkpoint_ref"])
                            if value["checkpoint_ref"] is not None
                            else None,
                            request_bytes,
                            _ordered_bytes(receipt),
                            previous_seq,
                            event_head,
                            state_after,
                            created_at,
                        ),
                    )
                    confirmed = conn.execute(
                        "SELECT * FROM ledger_control WHERE control_seq = ?",
                        (control_seq,),
                    ).fetchone()
                    if (
                        confirmed is None
                        or bytes(confirmed["request_bytes"]) != request_bytes
                        or bytes(confirmed["receipt_bytes"]) != _ordered_bytes(receipt)
                    ):
                        raise ControlLedgerError("ledger_control write read-back mismatch")
                    return receipt
            except ControlLedgerError:
                raise
            except (sqlite3.Error, OSError) as exc:
                raise ControlLedgerError("ledger_control write failed") from exc

    def append_authorization_control(
        self,
        action: str,
        record: object,
        *,
        request_bytes: bytes,
        created_at: str,
    ) -> dict[str, object]:
        """Append one Z4 control through the sole I1 control authority.

        The caller may already hold :meth:`Ledger.transaction`; the nested
        ledger context then becomes a savepoint on the same SQLite connection,
        so result, authorization, and business events commit or roll back
        together.  No second authorization control table is created.
        """

        if action not in {
            "authorization.consume.intent",
            "authorization.consume.result",
            "authorization.consume.compensation",
        }:
            raise ControlLedgerError("unsupported Z4 control action")
        control_ref = _field_value(record, "control_ref")
        control_id = _field_value(control_ref, "local_id")
        device_id = _field_value(record, "device_id")
        operation_id = _field_value(record, "operation_id")
        attempt = _field_value(record, "attempt")
        actor = _field_value(record, "actor", None)
        if actor is None:
            actor = "i3.grant_consumer"
        reason = _field_value(record, "reason", None)
        if reason is None:
            reason = _field_value(record, "reason_code", action)
        if not _text(control_id, maximum=1024):
            raise ControlLedgerError("invalid Z4 control_id")
        if not _text(device_id, maximum=128) or device_id != self.device_id:
            raise ControlLedgerError("Z4 control device mismatch")
        if not _text(operation_id, maximum=256):
            raise ControlLedgerError("invalid Z4 operation_id")
        if isinstance(attempt, bool) or not isinstance(attempt, int) or attempt < 1:
            raise ControlLedgerError("invalid Z4 control attempt")
        if not _text(actor, maximum=256):
            raise ControlLedgerError("invalid Z4 control actor")
        if not isinstance(reason, str) or len(reason) > 2000:
            raise ControlLedgerError("invalid Z4 control reason")
        if not isinstance(request_bytes, bytes) or not request_bytes:
            raise ControlLedgerError("invalid Z4 request_bytes")
        if not _text(created_at, maximum=128):
            raise ControlLedgerError("invalid Z4 created_at")

        with self._mutex:
            try:
                with self.ledger.transaction() as conn:
                    rows = self._read_control_rows(conn, self.device_id)
                    existing = conn.execute(
                        "SELECT * FROM ledger_control WHERE control_id = ?",
                        (control_id,),
                    ).fetchone()
                    if existing is not None:
                        if (
                            existing["action"] != action
                            or existing["device_id"] != device_id
                            or bytes(existing["request_bytes"]) != request_bytes
                        ):
                            raise ControlLedgerError("consumption control key conflict")
                        return {
                            "control_ref": control_ref,
                            "action": action,
                            "authority": "i1.ledger_control",
                            "accepted": True,
                            "reason_code": "idempotent_replay",
                            "control_seq": int(existing["control_seq"]),
                        }

                    previous_seq = int(rows[-1]["control_seq"])
                    control_seq = previous_seq + 1
                    state_after = rows[-1]["state_after"]
                    event_head = int(
                        conn.execute("SELECT COALESCE(MAX(id), 0) FROM events").fetchone()[0]
                    )
                    receipt = {
                        "schema_version": (
                            "authorization-consume-"
                            + action.rsplit(".", 1)[-1]
                            + "-receipt/v1"
                        ),
                        "control_id": control_id,
                        "device_id": device_id,
                        "action": action,
                        "operation_id": operation_id,
                        "attempt": attempt,
                        "authority": "i1.ledger_control",
                        "accepted": True,
                        "reason_code": "ok",
                        "control_seq": control_seq,
                        "created_at": created_at,
                    }
                    receipt_bytes = _ordered_bytes(receipt)
                    conn.execute(
                        """
                        INSERT INTO ledger_control (
                            control_seq, control_id, device_id, action, actor, reason,
                            authorization_ref, event_refs_json, decision_slots_json,
                            scope, through_local_seq, inventory_ref_json,
                            checkpoint_ref_json, request_bytes, receipt_bytes,
                            previous_control_seq, event_head_id, state_after,
                            schema_version, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, NULL, '[]', '[]', NULL, NULL, NULL, NULL,
                                  ?, ?, ?, ?, ?, 2, ?)
                        """,
                        (
                            control_seq,
                            control_id,
                            device_id,
                            action,
                            actor,
                            reason,
                            request_bytes,
                            receipt_bytes,
                            previous_seq,
                            event_head,
                            state_after,
                            created_at,
                        ),
                    )
                    confirmed = conn.execute(
                        "SELECT * FROM ledger_control WHERE control_seq = ?",
                        (control_seq,),
                    ).fetchone()
                    if (
                        confirmed is None
                        or bytes(confirmed["request_bytes"]) != request_bytes
                        or bytes(confirmed["receipt_bytes"]) != receipt_bytes
                    ):
                        raise ControlLedgerError("ledger_control write read-back mismatch")
                    self._read_control_rows(conn, self.device_id)
                    return {
                        "control_ref": control_ref,
                        "action": action,
                        "authority": "i1.ledger_control",
                        "accepted": True,
                        "reason_code": "ok",
                        "control_seq": control_seq,
                    }
            except ControlLedgerError:
                raise
            except (sqlite3.Error, OSError) as exc:
                raise ControlLedgerError("ledger_control write failed") from exc

    def read_control_state(self, device_id: str) -> Mapping[str, object]:
        """Read the unique committed freeze state; never guess active."""

        with self._mutex:
            if device_id != self.device_id:
                raise ControlLedgerError("ledger_control device mismatch")
            conn = self.ledger.connect_readonly()
            try:
                rows = self._read_control_rows(conn, device_id)
                return {"frozen": rows[-1]["state_after"] == "frozen"}
            except ControlLedgerError:
                raise
            except (sqlite3.Error, OSError) as exc:
                raise ControlLedgerError("ledger_control state is unavailable") from exc
            finally:
                conn.close()

    def append_checkpoint(
        self, checkpoint: Mapping[str, object]
    ) -> Mapping[str, object]:
        """Write one checkpoint through the same control sequence authority."""

        with self._mutex:
            raw = checkpoint if isinstance(checkpoint, Mapping) else {}
            local_id = None
            checkpoint_ref = raw.get("checkpoint_ref")
            if _opaque_ref(checkpoint_ref):
                local_id = checkpoint_ref["local_id"]
            rejection_id = f"checkpoint:{local_id}" if local_id is not None else None
            required = {
                "checkpoint_ref",
                "device_id",
                "scope",
                "through_local_seq",
                "inventory_ref",
            }
            if not isinstance(checkpoint, Mapping) or set(checkpoint) != required:
                return self._rejection(
                    rejection_id, "checkpoint", raw.get("device_id"), "invalid_request"
                )
            if not _opaque_ref(checkpoint_ref) or not _opaque_ref(raw.get("inventory_ref")):
                return self._rejection(
                    rejection_id, "checkpoint", raw.get("device_id"), "invalid_request"
                )
            if raw.get("scope") != CHECKPOINT_SCOPE:
                return self._rejection(
                    rejection_id, "checkpoint", raw.get("device_id"), "invalid_request"
                )
            through = raw.get("through_local_seq")
            if isinstance(through, bool) or not isinstance(through, int) or through < 0:
                return self._rejection(
                    rejection_id, "checkpoint", raw.get("device_id"), "invalid_request"
                )
            checkpoint_ref = _normalized_opaque_ref(checkpoint_ref)
            inventory = _normalized_opaque_ref(raw["inventory_ref"])
            if (inventory["copy_id"], inventory["source_id"]) != (
                checkpoint_ref["copy_id"],
                checkpoint_ref["source_id"],
            ):
                return self._rejection(
                    rejection_id, "checkpoint", raw.get("device_id"), "invalid_request"
                )
            request = {
                "schema_version": "control-request/v1",
                "control_id": f"checkpoint:{_compact_json(checkpoint_ref)}",
                "device_id": raw["device_id"],
                "action": "checkpoint",
                "actor": "i1.ledger_control",
                "reason": "checkpoint",
                "authorization_ref": None,
                "event_refs": [],
                "decision_slots": [],
                "scope": CHECKPOINT_SCOPE,
                "through_local_seq": through,
                "inventory_ref": inventory,
                "checkpoint_ref": checkpoint_ref,
            }
            receipt = self.append_control(request)
            if receipt.get("accepted") is False:
                return self._rejection(
                    rejection_id,
                    "checkpoint",
                    raw.get("device_id"),
                    str(receipt.get("reason_code")),
                )
            return receipt

    def read_checkpoint(
        self, checkpoint_ref: Mapping[str, object], expected_device_id: str
    ) -> Mapping[str, object]:
        """Read one committed checkpoint only from ``ledger_control``."""

        with self._mutex:
            if not _opaque_ref(checkpoint_ref):
                raise ControlLedgerError("invalid checkpoint reference")
            if expected_device_id != self.device_id:
                raise ControlLedgerError("checkpoint device mismatch")
            checkpoint_ref = _normalized_opaque_ref(checkpoint_ref)
            conn = self.ledger.connect_readonly()
            try:
                self._read_control_rows(conn, expected_device_id)
                row = conn.execute(
                    "SELECT * FROM ledger_control "
                    "WHERE device_id = ? AND action = 'checkpoint' AND checkpoint_ref_json = ?",
                    (expected_device_id, _compact_json(checkpoint_ref)),
                ).fetchone()
                if row is None:
                    raise ControlLedgerError("checkpoint not found")
                return {
                    "schema_version": "i1-checkpoint-control/v1",
                    "checkpoint_ref": json.loads(row["checkpoint_ref_json"]),
                    "device_id": row["device_id"],
                    "scope": row["scope"],
                    "through_local_seq": int(row["through_local_seq"]),
                    "inventory_ref": json.loads(row["inventory_ref_json"]),
                    "control_seq": int(row["control_seq"]),
                    "created_at": row["created_at"],
                }
            except ControlLedgerError:
                raise
            except (sqlite3.Error, OSError, TypeError, json.JSONDecodeError) as exc:
                raise ControlLedgerError("checkpoint read failed") from exc
            finally:
                conn.close()


def ensure_active(freezer: object) -> None:
    """Call the optional real-state guard without imposing it on test doubles."""

    guard = getattr(freezer, "ensure_active", None)
    if callable(guard):
        guard()


__all__ = [
    "CHECKPOINT_SCOPE",
    "CONTROL_ACTIONS",
    "CONTROL_DB_VERSION",
    "CONTROL_REQUEST_SCHEMAS",
    "CONTROL_SCHEMA_VERSION",
    "FREEZE_SCHEMA",
    "FREEZE_FILENAME",
    "ControlLedgerError",
    "LedgerControlLedger",
    "ReplicaFreezer",
    "ensure_active",
]

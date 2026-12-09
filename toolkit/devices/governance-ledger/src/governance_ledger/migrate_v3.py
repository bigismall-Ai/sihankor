"""Explicit, fail-closed migration for legacy governance ledgers.

The normal :class:`governance_ledger.Ledger` startup path must not call this
module.  A migration is a separately authorized operation with an explicit
writer id, byte-registered legacy event-type map, signoff ledger package/event
identity, and backup directory.  Steps 1--8 are one rollback-safe SQLite
transaction after the writer lock is taken; step 9 is a read-only post-commit
verification and never restores a backup automatically.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import sqlite3
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Sequence

from .store import integrity_problems as _v1_integrity_problems


DB_VERSION = 3
CONTROL_SCHEMA_VERSION = 2
EVENT_TYPE_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]*$")
REASON_CODE_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]*$")
SIGNOFF_REF_PATTERN = re.compile(r"^([A-Za-z0-9_.-]+):([1-9][0-9]*)$")

BASE_EVENT_COLUMNS = (
    "id",
    "stream",
    "seq",
    "op_id",
    "actor",
    "device",
    "auth_ref",
    "expected_version",
    "content",
    "content_type",
    "parents",
    "class",
    "time",
    "object_key",
    "state",
    "external",
    "target_op_id",
)
OPTIONAL_EVENT_COLUMNS = frozenset({"event_type", "local_seq"})
TARGET_EVENT_COLUMNS = (
    "id",
    "stream",
    "seq",
    "op_id",
    "event_type",
    "actor",
    "device",
    "auth_ref",
    "expected_version",
    "content",
    "content_type",
    "parents",
    "class",
    "time",
    "object_key",
    "state",
    "external",
    "target_op_id",
    "local_seq",
)
OBJECT_COLUMNS = ("object_key", "version")

CONTROL_COLUMNS = (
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
CONTROL_REQUEST_KEYS = (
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
CONTROL_ACTIONS = (
    "device_bind",
    "freeze",
    "unfreeze",
    "checkpoint",
    "authorization.consume.intent",
    "authorization.consume.result",
    "authorization.consume.compensation",
)
CONTROL_TRIGGER_NAMES = (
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
CONTROL_INDEX_NAMES = (
    "idx_ledger_control_checkpoint_ref",
    "idx_ledger_control_device_seq",
)
BASE_EVENT_TRIGGER_NAMES = (
    "trg_governance_events_no_update",
    "trg_governance_events_no_delete",
    "trg_governance_events_no_overwrite",
    "trg_governance_objects_no_delete",
    "trg_governance_objects_version_update",
    "trg_governance_objects_version_insert",
)
BASE_EVENT_INDEX_NAMES = (
    "idx_governance_events_op_id",
    "idx_governance_events_target",
    "idx_governance_events_local_seq",
)

CONTROL_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS ledger_control (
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
"""

CONTROL_INDEX_SQL = (
    """
    CREATE UNIQUE INDEX idx_ledger_control_checkpoint_ref
    ON ledger_control(device_id, checkpoint_ref_json)
    WHERE checkpoint_ref_json IS NOT NULL
    """,
    """
    CREATE INDEX idx_ledger_control_device_seq
    ON ledger_control(device_id, control_seq)
    """,
)

CONTROL_TRIGGER_SQL = (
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

BASE_EVENT_INDEX_SQL = (
    "CREATE UNIQUE INDEX idx_governance_events_op_id ON events(op_id)",
    "CREATE INDEX idx_governance_events_target ON events(target_op_id)",
    "CREATE UNIQUE INDEX idx_governance_events_local_seq ON events(local_seq)",
)
BASE_EVENT_TRIGGER_SQL = (
    """
    CREATE TRIGGER trg_governance_events_no_update
    BEFORE UPDATE ON events
    BEGIN
        SELECT RAISE(ABORT, 'governance events are append-only: UPDATE refused');
    END
    """,
    """
    CREATE TRIGGER trg_governance_events_no_delete
    BEFORE DELETE ON events
    BEGIN
        SELECT RAISE(ABORT, 'governance events are append-only: DELETE refused');
    END
    """,
    """
    CREATE TRIGGER trg_governance_events_no_overwrite
    BEFORE INSERT ON events
    WHEN EXISTS (SELECT 1 FROM events WHERE stream = NEW.stream AND seq = NEW.seq)
      OR EXISTS (SELECT 1 FROM events WHERE op_id = NEW.op_id)
    BEGIN
        SELECT RAISE(ABORT, 'governance events are append-only: identity overwrite refused');
    END
    """,
    """
    CREATE TRIGGER trg_governance_objects_no_delete
    BEFORE DELETE ON objects
    BEGIN
        SELECT RAISE(ABORT, 'governance object versions cannot be deleted');
    END
    """,
    """
    CREATE TRIGGER trg_governance_objects_version_update
    BEFORE UPDATE ON objects
    WHEN NEW.object_key != OLD.object_key OR NEW.version != OLD.version + 1
    BEGIN
        SELECT RAISE(ABORT, 'governance object version must advance by exactly one');
    END
    """,
    """
    CREATE TRIGGER trg_governance_objects_version_insert
    BEFORE INSERT ON objects
    WHEN EXISTS (
        SELECT 1 FROM objects
        WHERE object_key = NEW.object_key AND version != NEW.version - 1
    )
    BEGIN
        SELECT RAISE(ABORT, 'governance object version must advance by exactly one');
    END
    """,
)


class MigrationFailure(RuntimeError):
    """A named migration step failed closed."""

    def __init__(self, step: int, reason_code: str, problems: Sequence[str]) -> None:
        self.step = int(step)
        self.reason_code = str(reason_code)
        self.problems = tuple(str(problem) for problem in problems)
        super().__init__(f"step {self.step}: {self.reason_code}: {'; '.join(self.problems)}")


@dataclass(frozen=True)
class MigrationResult:
    status: str
    step: int | None
    reason_code: str
    problems: tuple[str, ...] = ()
    backup_path: Path | None = None
    backup_metadata_path: Path | None = None
    source_snapshot: dict[str, Any] | None = None
    mapping_audit: dict[str, Any] | None = None

    @property
    def delivered(self) -> bool:
        return self.status == "DELIVERED"

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "step": self.step,
            "reason_code": self.reason_code,
            "problems": list(self.problems),
            "backup_path": str(self.backup_path) if self.backup_path is not None else None,
            "backup_metadata_path": (
                str(self.backup_metadata_path) if self.backup_metadata_path is not None else None
            ),
            "source_snapshot": self.source_snapshot,
            "mapping_audit": self.mapping_audit,
        }


@dataclass(frozen=True)
class _Preflight:
    empty: bool
    user_version: int
    event_columns: tuple[str, ...]


@dataclass(frozen=True)
class _EventTypeMapping:
    map_id: str
    source_device_id: str
    byte_length: int
    entries: tuple[dict[str, Any], ...]
    by_id: dict[int, dict[str, Any]]
    signoff_package_no: str
    signoff_event_line_no: int

    @property
    def audit(self) -> dict[str, Any]:
        return {
            "migration": "legacy-v1-to-v3/v1",
            "map_id": self.map_id,
            "mapping_byte_length": self.byte_length,
            "mapped_rows": len(self.entries),
            "mappings": [dict(entry) for entry in self.entries],
            "signoff_package_no": self.signoff_package_no,
            "signoff_event_line_no": self.signoff_event_line_no,
        }


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _compact_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _readonly_connect(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    conn.execute("PRAGMA busy_timeout = 0")
    return conn


def _writer_connect(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path), isolation_level=None, timeout=0.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 0")
    return conn


def _user_tables(conn: sqlite3.Connection) -> set[str]:
    return {
        str(row[0])
        for row in conn.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
    }


def _column_names(conn: sqlite3.Connection, table: str) -> tuple[str, ...]:
    return tuple(str(row["name"]) for row in conn.execute(f"PRAGMA table_info({table})"))


def _preflight(path: Path) -> _Preflight:
    if not path.is_file():
        raise MigrationFailure(1, "DATABASE_NOT_FOUND", [f"not a file: {path}"])
    try:
        conn = _readonly_connect(path)
    except sqlite3.Error as exc:
        raise MigrationFailure(1, "DATABASE_UNREADABLE", [str(exc)]) from exc
    try:
        version = int(conn.execute("PRAGMA user_version").fetchone()[0])
        tables = _user_tables(conn)
        has_events = "events" in tables
        has_objects = "objects" in tables
        if version == 0:
            if has_events or has_objects:
                raise MigrationFailure(
                    1,
                    "ABNORMAL_VERSION_ZERO",
                    ["events/objects exist with user_version=0"],
                )
            if tables:
                raise MigrationFailure(
                    1,
                    "UNKNOWN_SCHEMA_VERSION",
                    [f"user_version=0 with unexpected tables: {sorted(tables)!r}"],
                )
            return _Preflight(empty=True, user_version=0, event_columns=())
        if version != 1:
            raise MigrationFailure(
                1,
                "UNKNOWN_SCHEMA_VERSION",
                [f"unsupported user_version: {version}"],
            )
        if not has_events or not has_objects:
            raise MigrationFailure(
                1,
                "UNKNOWN_SCHEMA_VERSION",
                ["v1 ledger requires both events and objects tables"],
            )
        unexpected = tables - {"events", "objects", "ledger_control"}
        if unexpected:
            raise MigrationFailure(
                1,
                "UNKNOWN_SCHEMA_VERSION",
                [f"unexpected v1 tables: {sorted(unexpected)!r}"],
            )
        event_columns = _column_names(conn, "events")
        object_columns = _column_names(conn, "objects")
        required = set(BASE_EVENT_COLUMNS)
        if not required.issubset(event_columns):
            raise MigrationFailure(
                1,
                "UNKNOWN_SCHEMA_VERSION",
                [f"events columns missing: {sorted(required - set(event_columns))!r}"],
            )
        unknown_columns = set(event_columns) - required - OPTIONAL_EVENT_COLUMNS
        if unknown_columns:
            raise MigrationFailure(
                1,
                "UNKNOWN_SCHEMA_VERSION",
                [f"events columns unknown: {sorted(unknown_columns)!r}"],
            )
        if object_columns != OBJECT_COLUMNS:
            raise MigrationFailure(
                1,
                "UNKNOWN_SCHEMA_VERSION",
                [f"objects columns differ: {object_columns!r}"],
            )
        return _Preflight(empty=False, user_version=1, event_columns=event_columns)
    except MigrationFailure:
        raise
    except sqlite3.Error as exc:
        raise MigrationFailure(1, "DATABASE_UNREADABLE", [str(exc)]) from exc
    finally:
        conn.close()


@contextmanager
def _device_writer_lock(path: Path) -> Iterator[None]:
    lock_path = Path(str(path) + ".writer.lock")
    try:
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    except OSError as exc:
        raise MigrationFailure(2, "WRITER_LOCK_UNAVAILABLE", [str(exc)]) from exc
    try:
        try:
            os.chmod(lock_path, 0o600)
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise MigrationFailure(2, "WRITER_LOCKED", [str(lock_path)]) from exc
        except OSError as exc:
            raise MigrationFailure(2, "WRITER_LOCK_UNAVAILABLE", [str(exc)]) from exc
        try:
            yield
        finally:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            finally:
                os.close(fd)
    except BaseException:
        # The normal path closes above; this protects early lock failures.
        try:
            os.close(fd)
        except OSError:
            pass
        raise


def _database_boundary(conn: sqlite3.Connection) -> dict[str, Any]:
    tables = _user_tables(conn)
    events_count = 0
    events_max_id = 0
    objects_count = 0
    if "events" in tables:
        row = conn.execute("SELECT COUNT(*), COALESCE(MAX(id), 0) FROM events").fetchone()
        events_count = int(row[0])
        events_max_id = int(row[1])
    if "objects" in tables:
        objects_count = int(conn.execute("SELECT COUNT(*) FROM objects").fetchone()[0])
    schema_object_count = int(
        conn.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()[0]
    )
    return {
        "user_version": int(conn.execute("PRAGMA user_version").fetchone()[0]),
        "events_count": events_count,
        "events_max_id": events_max_id,
        "objects_count": objects_count,
        "schema_object_count": schema_object_count,
    }


def _backup_database(
    db_path: Path,
    backup_dir: Path,
) -> tuple[Path, Path, dict[str, Any]]:
    try:
        backup_dir.mkdir(parents=True, exist_ok=True)
        backup_path = backup_dir / (
            f"{db_path.name}.pre-v3-{time.time_ns()}-{os.getpid()}.sqlite"
        )
        # The writer connection already owns BEGIN IMMEDIATE.  A separate
        # read-only connection establishes the consistent snapshot used by the
        # backup API; SQLite's backup API cannot run from the same connection
        # while that connection has an open write transaction.
        source_conn = _readonly_connect(db_path)
        try:
            source_conn.execute("BEGIN")
            source_snapshot = _database_boundary(source_conn)
            destination = sqlite3.connect(str(backup_path), isolation_level=None, timeout=0.0)
            try:
                source_conn.backup(destination)
            finally:
                destination.close()
        finally:
            source_conn.close()
        backup_conn = _readonly_connect(backup_path)
        try:
            integrity = [str(row[0]) for row in backup_conn.execute("PRAGMA integrity_check")]
            backup_snapshot = _database_boundary(backup_conn)
        finally:
            backup_conn.close()
        if integrity != ["ok"]:
            raise MigrationFailure(3, "BACKUP_FAILED", [f"backup integrity: {integrity!r}"])
        if backup_snapshot != source_snapshot:
            raise MigrationFailure(
                3,
                "SNAPSHOT_MISMATCH",
                [
                    f"source={source_snapshot!r}",
                    f"backup={backup_snapshot!r}",
                ],
            )
        backup_bytes = backup_path.stat().st_size
        metadata_path = Path(str(backup_path) + ".metadata.json")
        metadata = {
            "schema": "governance-ledger-migration-backup/v1",
            "created_at": _utc_now(),
            "source_path": str(db_path),
            "source_snapshot": source_snapshot,
            "backup_path": str(backup_path),
            "backup_bytes": backup_bytes,
        }
        try:
            with metadata_path.open("x", encoding="utf-8") as handle:
                json.dump(metadata, handle, ensure_ascii=False, sort_keys=True, indent=2)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
        except OSError as exc:
            raise MigrationFailure(3, "BACKUP_FAILED", [f"metadata write: {exc}"]) from exc
        return backup_path, metadata_path, source_snapshot
    except MigrationFailure:
        raise
    except (OSError, sqlite3.Error) as exc:
        raise MigrationFailure(3, "BACKUP_FAILED", [str(exc)]) from exc


def _text(value: Any, *, maximum: int) -> bool:
    return (
        isinstance(value, str)
        and bool(value.strip())
        and len(value) <= maximum
        and not any(ord(character) < 32 or ord(character) == 127 for character in value)
    )


def _positive_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 1


def _parse_expiry(value: Any) -> datetime:
    if not isinstance(value, str) or not value:
        raise ValueError("expires_at must be a non-empty timestamp")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("expires_at must include a timezone")
    return parsed


def _source_rows(conn: sqlite3.Connection, preflight: _Preflight) -> list[dict[str, Any]]:
    if preflight.empty:
        return []
    has_event_type = "event_type" in preflight.event_columns
    selected = "id, stream, seq, op_id, device"
    if has_event_type:
        selected += ", event_type"
    rows: list[dict[str, Any]] = []
    for row in conn.execute(f"SELECT {selected} FROM events ORDER BY id"):
        item = {key: row[key] for key in row.keys()}
        if has_event_type:
            item["event_type"] = row["event_type"]
        rows.append(item)
    return rows


def _load_event_type_mapping(
    path: Path,
    *,
    registration_path: Path,
    writer_id: str,
    authorization_ref: str,
    rows: list[dict[str, Any]],
) -> _EventTypeMapping:
    try:
        raw = path.read_bytes()
    except FileNotFoundError as exc:
        raise MigrationFailure(4, "EVENT_TYPE_MAPPING_MISSING", [str(path)]) from exc
    except OSError as exc:
        raise MigrationFailure(4, "EVENT_TYPE_MAPPING_MISSING", [str(exc)]) from exc
    try:
        registered_raw = registration_path.read_bytes()
    except FileNotFoundError as exc:
        raise MigrationFailure(
            4,
            "EVENT_TYPE_MAPPING_REGISTRATION_MISSING",
            [str(registration_path)],
        ) from exc
    except OSError as exc:
        raise MigrationFailure(
            4,
            "EVENT_TYPE_MAPPING_REGISTRATION_MISSING",
            [str(exc)],
        ) from exc
    if raw != registered_raw:
        raise MigrationFailure(
            4,
            "EVENT_TYPE_MAPPING_REGISTRATION_MISMATCH",
            ["mapping bytes differ from the signoff registration artifact"],
        )
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MigrationFailure(4, "EVENT_TYPE_MAPPING_INVALID", [str(exc)]) from exc
    if not isinstance(value, dict):
        raise MigrationFailure(4, "EVENT_TYPE_MAPPING_INVALID", ["mapping must be an object"])

    required = {
        "schema_version",
        "map_id",
        "source_device_id",
        "source_schema_version",
        "target_schema_version",
        "approval_mode",
        "required_approvals",
        "second_human_approver_required",
        "approver",
        "independent_acceptor",
        "approval_context",
        "scope",
        "authorized_for_migration",
        "signoff_status",
        "signoff_ref",
        "entries",
    }
    if set(value) != required:
        raise MigrationFailure(
            4,
            "EVENT_TYPE_MAPPING_INVALID",
            [f"mapping keys differ: {sorted(set(value) ^ required)!r}"],
        )
    if value["schema_version"] != "legacy-event-type-map/v1":
        raise MigrationFailure(4, "EVENT_TYPE_MAPPING_INVALID", ["unsupported mapping schema"])
    if value["source_schema_version"] != 1 or value["target_schema_version"] != 2:
        raise MigrationFailure(4, "EVENT_TYPE_MAPPING_INVALID", ["mapping source/target version mismatch"])
    if value["approval_mode"] != "human-single-approval":
        raise MigrationFailure(4, "EVENT_TYPE_MAPPING_INVALID", ["approval mode mismatch"])
    if value["required_approvals"] != 1 or isinstance(value["required_approvals"], bool):
        raise MigrationFailure(4, "EVENT_TYPE_MAPPING_INVALID", ["exactly one approval is required"])
    if value["second_human_approver_required"] is not False:
        raise MigrationFailure(4, "EVENT_TYPE_MAPPING_INVALID", ["second human approval is forbidden"])
    if value["approver"] != "用户身份" or value["independent_acceptor"] != "mcode CLI":
        raise MigrationFailure(4, "EVENT_TYPE_MAPPING_INVALID", ["approval identities mismatch"])
    if not _text(value["map_id"], maximum=256) or not _text(value["scope"], maximum=128):
        raise MigrationFailure(4, "EVENT_TYPE_MAPPING_INVALID", ["map_id/scope invalid"])
    if value["source_device_id"] != writer_id:
        raise MigrationFailure(4, "WRITER_MISMATCH", ["mapping source_device_id differs from writer_id"])
    if value["authorized_for_migration"] is not True:
        raise MigrationFailure(4, "EVENT_TYPE_MAPPING_UNAUTHORIZED", ["authorized_for_migration is not true"])
    if value["signoff_status"] != "zcode_signed":
        raise MigrationFailure(4, "EVENT_TYPE_MAPPING_UNAUTHORIZED", ["mapping is not zcode_signed"])
    if not _text(value["signoff_ref"], maximum=512) or value["signoff_ref"] != authorization_ref:
        raise MigrationFailure(
            4,
            "EVENT_TYPE_MAPPING_UNAUTHORIZED",
            ["authorization_ref does not resolve the mapping signoff_ref"],
        )
    signoff_match = SIGNOFF_REF_PATTERN.fullmatch(value["signoff_ref"])
    if signoff_match is None:
        raise MigrationFailure(
            4,
            "EVENT_TYPE_MAPPING_INVALID",
            ["signoff_ref must be <signoff-ledger-package-no>:<event-line-no>"],
        )
    signoff_package_no = signoff_match.group(1)
    signoff_event_line_no = int(signoff_match.group(2))

    context = value["approval_context"]
    if not isinstance(context, dict) or set(context) != {
        "approval_mode",
        "required_approvals",
        "second_human_approver_required",
        "acceptor",
        "approvals",
    }:
        raise MigrationFailure(4, "EVENT_TYPE_MAPPING_INVALID", ["approval_context invalid"])
    if (
        context["approval_mode"] != "human-single-approval"
        or context["required_approvals"] != 1
        or isinstance(context["required_approvals"], bool)
        or context["second_human_approver_required"] is not False
        or context["acceptor"] != "mcode CLI"
    ):
        raise MigrationFailure(4, "EVENT_TYPE_MAPPING_INVALID", ["approval_context constants mismatch"])
    approvals = context["approvals"]
    if not isinstance(approvals, list) or len(approvals) != 1 or not isinstance(approvals[0], dict):
        raise MigrationFailure(4, "EVENT_TYPE_MAPPING_INVALID", ["exactly one approval record is required"])
    approval = approvals[0]
    if set(approval) != {
        "approval_id",
        "approver",
        "scope",
        "source_device_id",
        "consumed",
        "expires_at",
    }:
        raise MigrationFailure(4, "EVENT_TYPE_MAPPING_INVALID", ["approval record keys mismatch"])
    if (
        approval["approval_id"] != value["signoff_ref"]
        or approval["approver"] != "用户身份"
        or approval["scope"] != value["map_id"]
        or approval["source_device_id"] != writer_id
        or approval["consumed"] is not False
    ):
        raise MigrationFailure(4, "EVENT_TYPE_MAPPING_UNAUTHORIZED", ["approval record is not bound to this migration"])
    try:
        expires_at = _parse_expiry(approval["expires_at"])
    except ValueError as exc:
        raise MigrationFailure(4, "EVENT_TYPE_MAPPING_INVALID", [str(exc)]) from exc
    if expires_at <= datetime.now(timezone.utc):
        raise MigrationFailure(4, "EVENT_TYPE_MAPPING_UNAUTHORIZED", ["approval has expired"])

    entries_value = value["entries"]
    if not isinstance(entries_value, list):
        raise MigrationFailure(4, "EVENT_TYPE_MAPPING_INVALID", ["entries must be an array"])
    entries: list[dict[str, Any]] = []
    by_id: dict[int, dict[str, Any]] = {}
    entry_keys = {
        "source_events_id",
        "source_stream",
        "source_seq",
        "source_op_id",
        "target_event_type",
        "reason_code",
        "reviewed_by",
    }
    for index, entry in enumerate(entries_value):
        if not isinstance(entry, dict) or set(entry) != entry_keys:
            raise MigrationFailure(4, "EVENT_TYPE_MAPPING_INVALID", [f"entry {index} keys mismatch"])
        if not _positive_int(entry["source_events_id"]) or not _positive_int(entry["source_seq"]):
            raise MigrationFailure(4, "EVENT_TYPE_MAPPING_INVALID", [f"entry {index} source identity invalid"])
        if not _text(entry["source_stream"], maximum=128) or not _text(entry["source_op_id"], maximum=256):
            raise MigrationFailure(4, "EVENT_TYPE_MAPPING_INVALID", [f"entry {index} source text invalid"])
        target = entry["target_event_type"]
        if (
            not isinstance(target, str)
            or len(target) > 128
            or EVENT_TYPE_PATTERN.fullmatch(target) is None
        ):
            raise MigrationFailure(4, "EVENT_TYPE_MAPPING_INVALID", [f"entry {index} target_event_type invalid"])
        reason = entry["reason_code"]
        if (
            not isinstance(reason, str)
            or len(reason) > 128
            or REASON_CODE_PATTERN.fullmatch(reason) is None
        ):
            raise MigrationFailure(4, "EVENT_TYPE_MAPPING_INVALID", [f"entry {index} reason_code invalid"])
        if entry["reviewed_by"] != "mcode CLI":
            raise MigrationFailure(4, "EVENT_TYPE_MAPPING_INVALID", [f"entry {index} reviewer invalid"])
        source_id = int(entry["source_events_id"])
        if source_id in by_id:
            raise MigrationFailure(4, "EVENT_TYPE_MAPPING_INVALID", [f"duplicate source_events_id: {source_id}"])
        normalized = dict(entry)
        by_id[source_id] = normalized
        entries.append(normalized)

    rows_by_id = {int(row["id"]): row for row in rows}
    missing = sorted(set(rows_by_id) - set(by_id))
    extra = sorted(set(by_id) - set(rows_by_id))
    if missing or extra:
        raise MigrationFailure(
            4,
            "EVENT_TYPE_MAPPING_INCOMPLETE",
            [f"missing source ids={missing!r}; extra source ids={extra!r}"],
        )
    for source_id, row in rows_by_id.items():
        entry = by_id[source_id]
        if (
            entry["source_stream"] != row["stream"]
            or entry["source_seq"] != row["seq"]
            or entry["source_op_id"] != row["op_id"]
        ):
            raise MigrationFailure(
                4,
                "EVENT_TYPE_MAPPING_INCOMPLETE",
                [f"source identity mismatch for events.id={source_id}"],
            )
        if "event_type" in row and row["event_type"] is not None:
            if row["event_type"] != entry["target_event_type"]:
                raise MigrationFailure(
                    4,
                    "MAPPING_AUDIT_MISMATCH",
                    [f"existing event_type differs for events.id={source_id}"],
                )

    entries.sort(key=lambda entry: int(entry["source_events_id"]))
    return _EventTypeMapping(
        map_id=str(value["map_id"]),
        source_device_id=str(value["source_device_id"]),
        byte_length=len(raw),
        entries=tuple(entries),
        by_id=by_id,
        signoff_package_no=signoff_package_no,
        signoff_event_line_no=signoff_event_line_no,
    )


def _validate_step_four(
    conn: sqlite3.Connection,
    preflight: _Preflight,
    *,
    writer_id: str,
    map_path: Path,
    registration_path: Path,
    authorization_ref: str,
) -> _EventTypeMapping:
    if not preflight.empty:
        problems = _v1_integrity_problems(conn)
        if problems:
            raise MigrationFailure(4, "INTEGRITY_NONEMPTY", problems)
        devices = [str(row[0]) for row in conn.execute("SELECT DISTINCT device FROM events ORDER BY device")]
        if len(devices) > 1:
            raise MigrationFailure(4, "MULTIPLE_DEVICES", [f"devices={devices!r}"])
        if devices and devices[0] != writer_id:
            raise MigrationFailure(4, "WRITER_MISMATCH", [f"ledger device={devices[0]!r}, writer_id={writer_id!r}"])
    rows = _source_rows(conn, preflight)
    return _load_event_type_mapping(
        map_path,
        registration_path=registration_path,
        writer_id=writer_id,
        authorization_ref=authorization_ref,
        rows=rows,
    )


def _events_table_sql(name: str) -> str:
    if name not in {"events", "events_v3_migration"}:
        raise ValueError("unsupported internal events table name")
    return f"""
    CREATE TABLE {name} (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        stream         TEXT    NOT NULL,
        seq            INTEGER NOT NULL,
        op_id          TEXT    NOT NULL,
        event_type     TEXT    NOT NULL,
        actor          TEXT    NOT NULL,
        device         TEXT    NOT NULL,
        auth_ref       TEXT,
        expected_version INTEGER,
        content        BLOB    NOT NULL,
        content_type   TEXT    NOT NULL,
        parents        TEXT    NOT NULL,
        class          TEXT    NOT NULL CHECK (class IN ('production', 'synthetic', 'quarantine')),
        time           TEXT    NOT NULL,
        object_key     TEXT,
        state          TEXT    NOT NULL CHECK (state IN ('COMMITTED', 'APPLYING', 'ABORTED', 'UNKNOWN')),
        external       INTEGER NOT NULL DEFAULT 0 CHECK (external IN (0, 1)),
        target_op_id   TEXT,
        local_seq      INTEGER,
        UNIQUE (stream, seq)
    )
    """


OBJECTS_TABLE_SQL = """
CREATE TABLE objects (
    object_key TEXT    PRIMARY KEY,
    version    INTEGER NOT NULL CHECK (version >= 1)
)
"""


def _install_base_event_objects(conn: sqlite3.Connection) -> None:
    for statement in BASE_EVENT_INDEX_SQL:
        conn.execute(statement)
    for statement in BASE_EVENT_TRIGGER_SQL:
        conn.execute(statement)


def _rebuild_events_with_mapping(
    conn: sqlite3.Connection,
    preflight: _Preflight,
    mapping: _EventTypeMapping,
) -> None:
    if preflight.empty:
        conn.execute(_events_table_sql("events"))
        conn.execute(OBJECTS_TABLE_SQL)
        _install_base_event_objects(conn)
        return

    extra_indexes: list[str] = []
    extra_triggers: list[str] = []
    for row in conn.execute(
        "SELECT type, name, sql FROM sqlite_master "
        "WHERE tbl_name = 'events' AND type IN ('index', 'trigger') AND sql IS NOT NULL "
        "ORDER BY type, name"
    ):
        if row["type"] == "index" and row["name"] not in BASE_EVENT_INDEX_NAMES:
            extra_indexes.append(str(row["sql"]))
        elif row["type"] == "trigger" and row["name"] not in BASE_EVENT_TRIGGER_NAMES:
            extra_triggers.append(str(row["sql"]))

    conn.execute(_events_table_sql("events_v3_migration"))
    placeholders = ", ".join("?" for _ in TARGET_EVENT_COLUMNS)
    columns_sql = ", ".join(TARGET_EVENT_COLUMNS)
    insert_sql = (
        f"INSERT INTO events_v3_migration ({columns_sql}) VALUES ({placeholders})"
    )
    source_rows = conn.execute("SELECT * FROM events ORDER BY id").fetchall()
    has_local_seq = bool(source_rows) and "local_seq" in source_rows[0].keys()
    next_local_seq = 1
    if has_local_seq:
        existing_local_seqs = [
            int(row["local_seq"])
            for row in source_rows
            if row["local_seq"] is not None
        ]
        if existing_local_seqs:
            next_local_seq = max(existing_local_seqs) + 1
    local_seq_by_id: dict[int, int] = {}
    for row in source_rows:
        source_id = int(row["id"])
        if not has_local_seq:
            local_seq_by_id[source_id] = source_id
        elif row["local_seq"] is None:
            local_seq_by_id[source_id] = next_local_seq
            next_local_seq += 1
        else:
            local_seq_by_id[source_id] = int(row["local_seq"])
    for row in source_rows:
        source_id = int(row["id"])
        entry = mapping.by_id.get(source_id)
        if entry is None:
            raise MigrationFailure(
                5,
                "EVENT_TYPE_MAPPING_INCOMPLETE",
                [f"no mapping for events.id={source_id}"],
            )
        values: list[Any] = []
        for column in TARGET_EVENT_COLUMNS:
            if column == "event_type":
                values.append(entry["target_event_type"])
            elif column == "local_seq":
                values.append(local_seq_by_id[source_id])
            else:
                values.append(row[column])
        conn.execute(insert_sql, values)

    conn.execute("DROP TABLE events")
    conn.execute("ALTER TABLE events_v3_migration RENAME TO events")
    for statement in extra_indexes:
        conn.execute(statement)
    for statement in extra_triggers:
        conn.execute(statement)
    for name in BASE_EVENT_INDEX_NAMES:
        conn.execute(f"DROP INDEX IF EXISTS {name}")
    for name in BASE_EVENT_TRIGGER_NAMES:
        conn.execute(f"DROP TRIGGER IF EXISTS {name}")
    _install_base_event_objects(conn)

    problems: list[str] = []
    for row in conn.execute("SELECT id, event_type FROM events ORDER BY id"):
        entry = mapping.by_id.get(int(row["id"]))
        if entry is None or row["event_type"] != entry["target_event_type"]:
            problems.append(f"mapping audit mismatch for events.id={row['id']}")
        if not isinstance(row["event_type"], str) or EVENT_TYPE_PATTERN.fullmatch(row["event_type"]) is None:
            problems.append(f"invalid event_type for events.id={row['id']}")
    if problems:
        raise MigrationFailure(5, "MAPPING_AUDIT_MISMATCH", problems)


def _verify_control_schema(conn: sqlite3.Connection) -> list[str]:
    problems: list[str] = []
    columns = _column_names(conn, "ledger_control")
    if columns != CONTROL_COLUMNS:
        problems.append(f"ledger_control columns differ: {columns!r}")
    table_row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='ledger_control'"
    ).fetchone()
    table_sql = str(table_row[0]) if table_row is not None else ""
    for action in CONTROL_ACTIONS:
        if f"'{action}'" not in table_sql:
            problems.append(f"ledger_control action missing from DDL: {action}")
    if "schema_version = 2" not in table_sql:
        problems.append("ledger_control schema_version=2 constraint missing")
    objects = {
        (str(row[0]), str(row[1]))
        for row in conn.execute(
            "SELECT type, name FROM sqlite_master WHERE name IN ("
            + ", ".join("?" for _ in CONTROL_TRIGGER_NAMES + CONTROL_INDEX_NAMES)
            + ")",
            CONTROL_TRIGGER_NAMES + CONTROL_INDEX_NAMES,
        )
    }
    for name in CONTROL_TRIGGER_NAMES:
        if ("trigger", name) not in objects:
            problems.append(f"missing control trigger: {name}")
    for name in CONTROL_INDEX_NAMES:
        if ("index", name) not in objects:
            problems.append(f"missing control index: {name}")
    if conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='authorization_control'"
    ).fetchone() is not None:
        problems.append("second authorization_control table is forbidden")
    return problems


def _install_control_schema(conn: sqlite3.Connection) -> None:
    conn.execute(CONTROL_TABLE_SQL)
    for name in CONTROL_INDEX_NAMES:
        conn.execute(f"DROP INDEX IF EXISTS {name}")
    for name in CONTROL_TRIGGER_NAMES:
        conn.execute(f"DROP TRIGGER IF EXISTS {name}")
    for statement in CONTROL_INDEX_SQL:
        conn.execute(statement)
    for statement in CONTROL_TRIGGER_SQL:
        conn.execute(statement)
    problems = _verify_control_schema(conn)
    if problems:
        raise MigrationFailure(6, "CONTROL_SCHEMA_MISMATCH", problems)


def _migration_reason(mapping: _EventTypeMapping, authorization_ref: str) -> str:
    audit = dict(mapping.audit)
    audit["authorization_ref"] = authorization_ref
    return _compact_json(audit)


def _empty_init_reason(writer_id: str) -> str:
    return _compact_json(
        {
            "migration": "empty-v3-init/v1",
            "device_id": writer_id,
            "mapped_rows": 0,
            "mappings": [],
        }
    )


def _insert_device_bind_row(
    conn: sqlite3.Connection,
    *,
    writer_id: str,
    reason: str,
) -> None:
    count = int(conn.execute("SELECT COUNT(*) FROM ledger_control").fetchone()[0])
    if count:
        raise MigrationFailure(7, "DEVICE_BIND_CONFLICT", [f"ledger_control already has {count} row(s)"])
    event_head_id = int(conn.execute("SELECT COALESCE(MAX(id), 0) FROM events").fetchone()[0])
    request = {
        "schema_version": "control-request/v1",
        "control_id": f"device_bind:{writer_id}",
        "device_id": writer_id,
        "action": "device_bind",
        "actor": "i1.migrate_v3",
        "reason": reason,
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
            scope, through_local_seq, inventory_ref_json, checkpoint_ref_json,
            request_bytes, receipt_bytes, previous_control_seq, event_head_id,
            state_after, schema_version, created_at
        ) VALUES (
            1, ?, ?, 'device_bind', ?, ?, NULL, '[]', '[]',
            NULL, NULL, NULL, NULL, ?, NULL,
            NULL, ?, 'active', 2, ?
        )
        """,
        (
            request["control_id"],
            writer_id,
            request["actor"],
            reason,
            _compact_json(request).encode("utf-8"),
            event_head_id,
            _utc_now(),
        ),
    )


def _insert_device_bind(
    conn: sqlite3.Connection,
    *,
    writer_id: str,
    mapping: _EventTypeMapping,
    authorization_ref: str,
) -> None:
    _insert_device_bind_row(
        conn,
        writer_id=writer_id,
        reason=_migration_reason(mapping, authorization_ref),
    )


def _verify_migrated_database(
    conn: sqlite3.Connection,
    mapping: _EventTypeMapping | None,
    authorization_ref: str | None,
    *,
    empty_writer_id: str | None = None,
) -> list[str]:
    problems = _v1_integrity_problems(conn)
    version = int(conn.execute("PRAGMA user_version").fetchone()[0])
    if version != DB_VERSION:
        problems.append(f"user_version is {version}, expected {DB_VERSION}")
    if _column_names(conn, "events") != TARGET_EVENT_COLUMNS:
        problems.append(f"events columns differ: {_column_names(conn, 'events')!r}")
    event_info = {str(row["name"]): row for row in conn.execute("PRAGMA table_info(events)")}
    event_type_info = event_info.get("event_type")
    if event_type_info is None:
        problems.append("events.event_type is missing")
    else:
        if int(event_type_info["notnull"]) != 1:
            problems.append("events.event_type is not NOT NULL")
        if event_type_info["dflt_value"] is not None:
            problems.append("events.event_type must not have an implicit default")
    null_local_seq = conn.execute(
        "SELECT id FROM events WHERE local_seq IS NULL ORDER BY id"
    ).fetchall()
    if null_local_seq:
        problems.append(
            f"NULL local_seq rows refuse delivery: {[row[0] for row in null_local_seq]!r}"
        )
    expected_device_id = (
        mapping.source_device_id if mapping is not None else empty_writer_id
    )
    if expected_device_id is None:
        problems.append("expected device id is unavailable")
    for row in conn.execute("SELECT id, device, event_type FROM events ORDER BY id"):
        if mapping is None:
            problems.append(f"empty initialization contains an event: id={row['id']}")
        if row["device"] != expected_device_id:
            problems.append(f"event device differs from binding: events.id={row['id']}")
        if not isinstance(row["event_type"], str) or EVENT_TYPE_PATTERN.fullmatch(row["event_type"]) is None:
            problems.append(f"invalid event_type: events.id={row['id']}")
        if mapping is not None:
            entry = mapping.by_id.get(int(row["id"]))
            if entry is None or entry["target_event_type"] != row["event_type"]:
                problems.append(f"mapping audit mismatch: events.id={row['id']}")

    problems.extend(_verify_control_schema(conn))
    rows = conn.execute("SELECT * FROM ledger_control ORDER BY control_seq").fetchall()
    if len(rows) != 1:
        problems.append(f"ledger_control must contain exactly one row, found {len(rows)}")
        return problems
    row = rows[0]
    if int(row["control_seq"]) != 1 or row["previous_control_seq"] is not None:
        problems.append("device_bind must be control_seq=1 with no previous row")
    if row["action"] != "device_bind" or row["state_after"] != "active":
        problems.append("first control row must be active device_bind")
    if row["device_id"] != expected_device_id:
        problems.append("device_bind device differs from the expected source device")
    if row["control_id"] != f"device_bind:{expected_device_id}":
        problems.append("device_bind control_id differs from the bound device")
    if row["actor"] != "i1.migrate_v3":
        problems.append("device_bind actor differs from the migration tool identity")
    if int(row["schema_version"]) != CONTROL_SCHEMA_VERSION:
        problems.append("device_bind schema_version must be 2")
    if row["receipt_bytes"] is not None:
        problems.append("device_bind receipt_bytes must be NULL")
    event_head_id = int(conn.execute("SELECT COALESCE(MAX(id), 0) FROM events").fetchone()[0])
    if int(row["event_head_id"]) != event_head_id:
        problems.append("device_bind event_head_id differs from MAX(events.id)")
    if row["event_refs_json"] != "[]" or row["decision_slots_json"] != "[]":
        problems.append("device_bind refs must be empty arrays")
    for column in (
        "authorization_ref",
        "scope",
        "through_local_seq",
        "inventory_ref_json",
        "checkpoint_ref_json",
    ):
        if row[column] is not None:
            problems.append(f"device_bind {column} must be NULL")

    expected_reason = (
        _migration_reason(mapping, authorization_ref)
        if mapping is not None and authorization_ref is not None
        else _empty_init_reason(expected_device_id)
    )
    if row["reason"] != expected_reason:
        problems.append("mapping audit reason differs from the signed mapping result")
    request = {
        "schema_version": "control-request/v1",
        "control_id": f"device_bind:{row['device_id']}",
        "device_id": row["device_id"],
        "action": "device_bind",
        "actor": "i1.migrate_v3",
        "reason": expected_reason,
        "authorization_ref": None,
        "event_refs": [],
        "decision_slots": [],
        "scope": None,
        "through_local_seq": None,
        "inventory_ref": None,
        "checkpoint_ref": None,
    }
    try:
        raw_request = bytes(row["request_bytes"])
        decoded_request = json.loads(raw_request.decode("utf-8"))
    except (TypeError, ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        problems.append(f"device_bind request_bytes invalid: {exc}")
    else:
        if list(decoded_request) != list(CONTROL_REQUEST_KEYS):
            problems.append("device_bind request_bytes key order differs")
        if _compact_json(decoded_request).encode("utf-8") != raw_request:
            problems.append("device_bind request_bytes is not canonical")
        if decoded_request != request:
            problems.append("device_bind request_bytes differs from row fields")

    devices = [str(item[0]) for item in conn.execute("SELECT DISTINCT device FROM events ORDER BY device")]
    if devices and devices != [str(row["device_id"])]:
        problems.append(f"events devices differ from binding: {devices!r}")
    if not str(row["device_id"]).strip() or not str(row["created_at"]).strip():
        problems.append("device_bind device_id/created_at must be non-empty")
    return problems


def initialize_empty_v3(conn: sqlite3.Connection, *, writer_id: str) -> None:
    """Atomically initialize a truly empty ledger inside the caller's transaction."""

    if not isinstance(conn, sqlite3.Connection):
        raise TypeError("conn must be a sqlite3.Connection")
    if not isinstance(writer_id, str) or not writer_id.strip():
        raise ValueError("writer_id must be a non-empty string")
    if not conn.in_transaction:
        raise MigrationFailure(
            5,
            "EMPTY_INITIALIZATION_FAILED",
            ["empty initialization requires an active transaction"],
        )
    if _user_tables(conn) or int(conn.execute("PRAGMA user_version").fetchone()[0]) != 0:
        raise MigrationFailure(
            5,
            "EMPTY_INITIALIZATION_FAILED",
            ["empty initialization refuses a non-empty or non-zero-version database"],
        )
    conn.execute(_events_table_sql("events"))
    conn.execute(OBJECTS_TABLE_SQL)
    _install_base_event_objects(conn)
    _install_control_schema(conn)
    _insert_device_bind_row(
        conn,
        writer_id=writer_id,
        reason=_empty_init_reason(writer_id),
    )
    conn.execute(f"PRAGMA user_version = {DB_VERSION}")
    problems = _verify_migrated_database(
        conn,
        None,
        None,
        empty_writer_id=writer_id,
    )
    if problems:
        raise MigrationFailure(5, "EMPTY_INITIALIZATION_FAILED", problems)


def _verify_committed(
    path: Path,
    mapping: _EventTypeMapping,
    authorization_ref: str,
) -> list[str]:
    try:
        conn = _readonly_connect(path)
    except sqlite3.Error as exc:
        return [f"post-commit open failed: {exc}"]
    try:
        return _verify_migrated_database(conn, mapping, authorization_ref)
    except sqlite3.Error as exc:
        return [f"post-commit verification failed: {exc}"]
    finally:
        conn.close()


def _failure_result(
    failure: MigrationFailure,
    *,
    backup_path: Path | None,
    backup_metadata_path: Path | None,
    source_snapshot: dict[str, Any] | None,
    mapping_audit: dict[str, Any] | None,
) -> MigrationResult:
    return MigrationResult(
        status="FAILED",
        step=failure.step,
        reason_code=failure.reason_code,
        problems=failure.problems,
        backup_path=backup_path,
        backup_metadata_path=backup_metadata_path,
        source_snapshot=source_snapshot,
        mapping_audit=mapping_audit,
    )


def migrate_v3(
    db_path: str | Path,
    *,
    writer_id: str,
    event_type_map_path: str | Path,
    event_type_map_registration_path: str | Path,
    backup_dir: str | Path,
    authorization_ref: str,
) -> MigrationResult:
    """Migrate one known v1 ledger to v3, or return a fail-closed result.

    ``event_type_map_registration_path`` must contain the exact bytes recorded
    by the signoff ledger.  ``authorization_ref`` must be the mapping's
    ``<signoff-ledger-package-no>:<event-line-no>`` identity.  The function
    never invokes startup recovery and never restores a backup.
    """

    if not isinstance(writer_id, str) or not writer_id.strip():
        raise ValueError("writer_id must be a non-empty string")
    if not isinstance(authorization_ref, str) or not authorization_ref.strip():
        raise ValueError("authorization_ref must be a non-empty string")
    path = Path(db_path).expanduser().resolve()
    map_path = Path(event_type_map_path).expanduser().resolve()
    registration_path = Path(event_type_map_registration_path).expanduser().resolve()
    backups = Path(backup_dir).expanduser().resolve()

    backup_path: Path | None = None
    backup_metadata_path: Path | None = None
    source_snapshot: dict[str, Any] | None = None
    mapping_audit: dict[str, Any] | None = None

    try:
        preflight = _preflight(path)
    except MigrationFailure as failure:
        return _failure_result(
            failure,
            backup_path=backup_path,
            backup_metadata_path=backup_metadata_path,
            source_snapshot=source_snapshot,
            mapping_audit=mapping_audit,
        )
    except Exception as exc:  # fail closed on unexpected preflight errors
        failure = MigrationFailure(1, "MIGRATION_INTERNAL_ERROR", [f"{type(exc).__name__}: {exc}"])
        return _failure_result(
            failure,
            backup_path=backup_path,
            backup_metadata_path=backup_metadata_path,
            source_snapshot=source_snapshot,
            mapping_audit=mapping_audit,
        )

    try:
        with _device_writer_lock(path):
            conn: sqlite3.Connection | None = None
            committed = False
            step = 2
            try:
                try:
                    conn = _writer_connect(path)
                    conn.execute("BEGIN IMMEDIATE")
                except sqlite3.Error as exc:
                    raise MigrationFailure(2, "WRITER_LOCKED", [str(exc)]) from exc
                locked_version = int(conn.execute("PRAGMA user_version").fetchone()[0])
                if locked_version != preflight.user_version:
                    raise MigrationFailure(
                        2,
                        "SOURCE_CHANGED_BEFORE_LOCK",
                        [f"preflight={preflight.user_version}, locked={locked_version}"],
                    )

                step = 3
                backup_path, backup_metadata_path, source_snapshot = _backup_database(
                    path, backups
                )

                step = 4
                mapping = _validate_step_four(
                    conn,
                    preflight,
                    writer_id=writer_id,
                    map_path=map_path,
                    registration_path=registration_path,
                    authorization_ref=authorization_ref,
                )
                mapping_audit = dict(mapping.audit)

                step = 5
                _rebuild_events_with_mapping(conn, preflight, mapping)

                step = 6
                _install_control_schema(conn)

                step = 7
                _insert_device_bind(
                    conn,
                    writer_id=writer_id,
                    mapping=mapping,
                    authorization_ref=authorization_ref,
                )

                step = 8
                conn.execute(f"PRAGMA user_version = {DB_VERSION}")
                problems = _verify_migrated_database(conn, mapping, authorization_ref)
                if problems:
                    raise MigrationFailure(8, "INTEGRITY_NONEMPTY", problems)
                conn.commit()
                committed = True

                step = 9
                try:
                    problems = _verify_committed(path, mapping, authorization_ref)
                except Exception as exc:  # post-commit failures never roll back
                    problems = [f"{type(exc).__name__}: {exc}"]
                if problems:
                    return MigrationResult(
                        status="MIGRATION_VERIFY_FAILED",
                        step=9,
                        reason_code="MIGRATION_VERIFY_FAILED",
                        problems=tuple(problems),
                        backup_path=backup_path,
                        backup_metadata_path=backup_metadata_path,
                                    source_snapshot=source_snapshot,
                        mapping_audit=mapping_audit,
                    )
                return MigrationResult(
                    status="DELIVERED",
                    step=9,
                    reason_code="MIGRATION_DELIVERED",
                    backup_path=backup_path,
                    backup_metadata_path=backup_metadata_path,
                            source_snapshot=source_snapshot,
                    mapping_audit=mapping_audit,
                )
            except MigrationFailure as failure:
                if conn is not None and not committed:
                    try:
                        conn.rollback()
                    except sqlite3.Error:
                        pass
                return _failure_result(
                    failure,
                    backup_path=backup_path,
                    backup_metadata_path=backup_metadata_path,
                            source_snapshot=source_snapshot,
                    mapping_audit=mapping_audit,
                )
            except Exception as exc:
                if conn is not None and not committed:
                    try:
                        conn.rollback()
                    except sqlite3.Error:
                        pass
                failure = MigrationFailure(
                    step,
                    "MIGRATION_INTERNAL_ERROR",
                    [f"{type(exc).__name__}: {exc}"],
                )
                return _failure_result(
                    failure,
                    backup_path=backup_path,
                    backup_metadata_path=backup_metadata_path,
                            source_snapshot=source_snapshot,
                    mapping_audit=mapping_audit,
                )
            finally:
                if conn is not None:
                    conn.close()
    except MigrationFailure as failure:
        return _failure_result(
            failure,
            backup_path=backup_path,
            backup_metadata_path=backup_metadata_path,
            source_snapshot=source_snapshot,
            mapping_audit=mapping_audit,
        )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Explicitly migrate one governance ledger from v1 to v3")
    parser.add_argument("--db", required=True)
    parser.add_argument("--writer-id", required=True)
    parser.add_argument("--event-type-map", required=True)
    parser.add_argument("--event-type-map-registration", required=True)
    parser.add_argument("--backup-dir", required=True)
    parser.add_argument("--authorization-ref", required=True)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    result = migrate_v3(
        args.db,
        writer_id=args.writer_id,
        event_type_map_path=args.event_type_map,
        event_type_map_registration_path=args.event_type_map_registration,
        backup_dir=args.backup_dir,
        authorization_ref=args.authorization_ref,
    )
    print(json.dumps(result.as_dict(), ensure_ascii=False, sort_keys=True))
    return 0 if result.delivered else 1


__all__ = [
    "CONTROL_TABLE_SQL",
    "DB_VERSION",
    "MigrationFailure",
    "MigrationResult",
    "initialize_empty_v3",
    "migrate_v3",
    "main",
]


if __name__ == "__main__":
    raise SystemExit(main())

"""SQLite storage primitives for the append-only governance ledger."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Iterable

from .contracts import EVENT_CLASSES, EVENT_STATES, Event

SCHEMA_VERSION = 1

SCHEMA = """
BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS events (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    stream         TEXT    NOT NULL,
    seq            INTEGER NOT NULL,
    op_id          TEXT    NOT NULL,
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
    UNIQUE (stream, seq)
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_governance_events_op_id ON events(op_id);
CREATE INDEX IF NOT EXISTS idx_governance_events_target ON events(target_op_id);

CREATE TABLE IF NOT EXISTS objects (
    object_key TEXT    PRIMARY KEY,
    version    INTEGER NOT NULL CHECK (version >= 1)
);

CREATE TRIGGER IF NOT EXISTS trg_governance_events_no_update
BEFORE UPDATE ON events
BEGIN
    SELECT RAISE(ABORT, 'governance events are append-only: UPDATE refused');
END;
CREATE TRIGGER IF NOT EXISTS trg_governance_events_no_delete
BEFORE DELETE ON events
BEGIN
    SELECT RAISE(ABORT, 'governance events are append-only: DELETE refused');
END;
CREATE TRIGGER IF NOT EXISTS trg_governance_events_no_overwrite
BEFORE INSERT ON events
WHEN EXISTS (SELECT 1 FROM events WHERE stream = NEW.stream AND seq = NEW.seq)
  OR EXISTS (SELECT 1 FROM events WHERE op_id = NEW.op_id)
BEGIN
    SELECT RAISE(ABORT, 'governance events are append-only: identity overwrite refused');
END;
CREATE TRIGGER IF NOT EXISTS trg_governance_objects_no_delete
BEFORE DELETE ON objects
BEGIN
    SELECT RAISE(ABORT, 'governance object versions cannot be deleted');
END;
CREATE TRIGGER IF NOT EXISTS trg_governance_objects_version_update
BEFORE UPDATE ON objects
WHEN NEW.object_key != OLD.object_key OR NEW.version != OLD.version + 1
BEGIN
    SELECT RAISE(ABORT, 'governance object version must advance by exactly one');
END;
CREATE TRIGGER IF NOT EXISTS trg_governance_objects_version_insert
BEFORE INSERT ON objects
WHEN EXISTS (
    SELECT 1 FROM objects
    WHERE object_key = NEW.object_key AND version != NEW.version - 1
)
BEGIN
    SELECT RAISE(ABORT, 'governance object version must advance by exactly one');
END;
COMMIT;
"""

_REQUIRED_TRIGGERS = (
    "trg_governance_events_no_update",
    "trg_governance_events_no_delete",
    "trg_governance_events_no_overwrite",
    "trg_governance_objects_no_delete",
    "trg_governance_objects_version_update",
    "trg_governance_objects_version_insert",
)


def connect(path: str | Path, *, readonly: bool = False) -> sqlite3.Connection:
    """Open a ledger connection.

    Read-only connections use SQLite's ``mode=ro`` URI and never create a
    missing database.  Writer connections use full synchronous commits and a
    busy timeout; the process-wide writer lock is owned by ``writer.Ledger``.
    """

    db_path = Path(path).expanduser().resolve()
    if readonly:
        conn = sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True, isolation_level=None)
    else:
        conn = sqlite3.connect(str(db_path), isolation_level=None, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    if not readonly:
        conn.execute("PRAGMA journal_mode = DELETE")
        conn.execute("PRAGMA synchronous = FULL")
    return conn


def initialize(conn: sqlite3.Connection) -> None:
    """Create the schema and append-only guards."""

    conn.executescript(SCHEMA)
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def encode_content(content: Any) -> tuple[bytes, str]:
    """Encode content without hashing it.

    Bytes remain bytes, strings remain UTF-8 text, and JSON values use a
    deterministic JSON encoding.  The stored bytes are what idempotency and
    callers compare; no digest is computed.
    """

    if isinstance(content, bytes):
        return content, "bytes"
    if isinstance(content, bytearray):
        return bytes(content), "bytes"
    if isinstance(content, str):
        return content.encode("utf-8"), "text"
    try:
        text = json.dumps(
            content,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise ValueError(f"content 不是可存储的 JSON 值：{exc}") from exc
    return text.encode("utf-8"), "json"


def decode_content(content: Any, content_type: str) -> Any:
    raw = bytes(content)
    if content_type == "bytes":
        return raw
    if content_type == "text":
        return raw.decode("utf-8")
    if content_type == "json":
        return json.loads(raw.decode("utf-8"))
    raise ValueError(f"未知 content_type：{content_type!r}")


def row_to_event(row: sqlite3.Row) -> Event:
    return Event(
        stream=row["stream"],
        seq=int(row["seq"]),
        op_id=row["op_id"],
        actor=row["actor"],
        device=row["device"],
        auth_ref=row["auth_ref"],
        expected_version=row["expected_version"],
        content=decode_content(row["content"], row["content_type"]),
        parents=tuple(json.loads(row["parents"])),
        event_class=row["class"],
        time=row["time"],
        object_key=row["object_key"],
        state=row["state"],
        external=bool(row["external"]),
        target_op_id=row["target_op_id"],
    )


def read_events(
    conn: sqlite3.Connection,
    *,
    stream: str | None = None,
    after_seq: int = 0,
) -> list[Event]:
    if not isinstance(after_seq, int) or isinstance(after_seq, bool) or after_seq < 0:
        raise ValueError("after_seq 必须是非负整数")
    if stream is None:
        rows = conn.execute(
            "SELECT * FROM events WHERE seq > ? ORDER BY stream, seq, id", (after_seq,)
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM events WHERE stream = ? AND seq > ? ORDER BY seq, id",
            (stream, after_seq),
        ).fetchall()
    return [row_to_event(row) for row in rows]


def _transition_problem(before: str, after: str) -> str | None:
    if before == "APPLYING" and after in ("UNKNOWN", "COMMITTED", "ABORTED"):
        return None
    if before == "UNKNOWN" and after in ("COMMITTED", "ABORTED"):
        return None
    return f"非法外部状态迁移 {before} -> {after}"


def integrity_problems(conn: sqlite3.Connection) -> list[str]:
    """Recompute SQLite and ledger invariants without modifying the database."""

    problems: list[str] = []
    for row in conn.execute("PRAGMA integrity_check"):
        if row[0] != "ok":
            problems.append(f"sqlite_integrity_check: {row[0]}")
    for row in conn.execute("PRAGMA foreign_key_check"):
        problems.append(f"foreign_key_check: {tuple(row)!r}")

    trigger_rows = {
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'trigger'"
        ).fetchall()
    }
    for name in _REQUIRED_TRIGGERS:
        if name not in trigger_rows:
            problems.append(f"missing_append_only_trigger: {name}")

    events = conn.execute("SELECT * FROM events ORDER BY id").fetchall()
    by_stream: dict[str, list[int]] = {}
    originals: dict[str, sqlite3.Row] = {}
    resolutions: dict[str, list[sqlite3.Row]] = {}
    for row in events:
        stream = row["stream"]
        seq = int(row["seq"])
        by_stream.setdefault(stream, []).append(seq)
        if not stream or seq < 1:
            problems.append(f"invalid_event_identity: {stream!r}:{seq}")
        if row["class"] not in EVENT_CLASSES:
            problems.append(f"invalid_event_class: {row['op_id']}:{row['class']}")
        if row["state"] not in EVENT_STATES:
            problems.append(f"invalid_event_state: {row['op_id']}:{row['state']}")
        if row["class"] == "production" and not row["auth_ref"]:
            problems.append(f"production_without_auth_ref: {row['op_id']}")
        try:
            decode_content(row["content"], row["content_type"])
            json.loads(row["parents"])
        except (TypeError, ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            problems.append(f"undecodable_event: {row['op_id']}: {exc}")

        if row["external"] and row["target_op_id"] is None:
            originals[row["op_id"]] = row
        if row["target_op_id"] is not None:
            resolutions.setdefault(row["target_op_id"], []).append(row)

    for stream, seqs in sorted(by_stream.items()):
        expected = list(range(1, len(seqs) + 1))
        if seqs != expected:
            problems.append(f"non_contiguous_sequence: {stream}: {seqs!r}")

    object_rows = conn.execute(
        "SELECT object_key, version FROM objects ORDER BY object_key"
    ).fetchall()
    object_state = {row["object_key"]: int(row["version"]) for row in object_rows}
    events_by_object: dict[str, list[sqlite3.Row]] = {}
    for row in events:
        if row["object_key"] is not None:
            events_by_object.setdefault(row["object_key"], []).append(row)
    for object_key, rows in sorted(events_by_object.items()):
        expected_versions = list(range(0, len(rows)))
        actual_versions = [row["expected_version"] for row in rows]
        if actual_versions != expected_versions:
            problems.append(
                f"non_contiguous_object_versions: {object_key}: {actual_versions!r}"
            )
        if object_state.get(object_key) != len(rows):
            problems.append(
                f"object_version_mismatch: {object_key}: "
                f"table={object_state.get(object_key)!r}, events={len(rows)}"
            )
    for object_key in sorted(set(object_state) - set(events_by_object)):
        problems.append(f"object_without_events: {object_key}")

    for target_op_id, rows in sorted(resolutions.items()):
        original = originals.get(target_op_id)
        if original is None:
            problems.append(f"resolution_without_external_operation: {target_op_id}")
            continue
        state = original["state"]
        for row in rows:
            problem = _transition_problem(state, row["state"])
            if problem:
                problems.append(f"{problem}: {target_op_id}")
            state = row["state"]

    return problems


def iter_event_rows(conn: sqlite3.Connection) -> Iterable[sqlite3.Row]:
    """Yield raw rows for internal writer checks."""

    yield from conn.execute("SELECT * FROM events ORDER BY id")

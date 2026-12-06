"""Single-writer transaction engine for the governance ledger."""
from __future__ import annotations

import fcntl
import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Mapping

from .contracts import (
    DEFAULT_EVENT_TYPE,
    EVENT_CLASSES,
    EXTERNAL_RESOLUTION_EVENT_TYPE,
    AppendRequest,
    AppendResult,
    Event,
    LedgerError,
    WriterLocked,
    coerce_request,
)
from .invariants import external_transition_allowed
from .migrate_v3 import initialize_empty_v3
from .store import (
    connect,
    decode_content,
    encode_content,
    integrity_problems,
    row_to_event,
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _reject(reason_code: str, *, state: str = "REJECTED") -> AppendResult:
    return AppendResult(event=None, created=False, state=state, reason_code=reason_code)


def _parent_ref(parent: Any) -> str:
    if isinstance(parent, str):
        raw = parent
    elif isinstance(parent, Mapping) and "stream" in parent and "seq" in parent:
        raw = f"{parent['stream']}:{parent['seq']}"
    elif isinstance(parent, (tuple, list)) and len(parent) == 2:
        raw = f"{parent[0]}:{parent[1]}"
    else:
        raise LedgerError(f"parent 引用无效：{parent!r}")
    try:
        stream, seq_text = raw.rsplit(":", 1)
        seq = int(seq_text)
    except (ValueError, TypeError) as exc:
        raise LedgerError(f"parent 引用无效：{parent!r}") from exc
    if not stream or seq < 1:
        raise LedgerError(f"parent 引用无效：{parent!r}")
    return f"{stream}:{seq}"


def _normalize_parents(parents: Any) -> tuple[str, ...]:
    if parents is None:
        return ()
    if isinstance(parents, str):
        parents = (parents,)
    try:
        return tuple(_parent_ref(parent) for parent in parents)
    except TypeError as exc:
        raise LedgerError("parents 必须是引用序列") from exc


def _event_from_row(row: sqlite3.Row) -> Event:
    """Add the device-stable fields while retaining the v1 row decoder."""

    event = row_to_event(row)
    return replace(
        event,
        event_type=row["event_type"] or DEFAULT_EVENT_TYPE,
        content_type=row["content_type"],
        events_id=int(row["id"]),
        # Rows written before local_seq existed keep their immutable SQLite id
        # as the stable device-local position; no old row is rewritten.
        local_seq=int(row["local_seq"] or row["id"]),
    )


class Ledger:
    """A device-local, append-only governance ledger.

    Construction takes the device's exclusive writer lock.  The lock is an
    OS ``flock``: it is released on close or process death.  Read-only callers
    should use :meth:`connect_readonly` or SQLite ``mode=ro``; they do not need
    to construct a writer.
    """

    def __init__(self, path: str | Path, *, writer_id: str, stream_id: str):
        if not isinstance(writer_id, str) or not writer_id.strip():
            raise LedgerError("writer_id 必须是非空字符串")
        if not isinstance(stream_id, str) or not stream_id.strip():
            raise LedgerError("stream_id 必须是非空字符串")
        raw_path = str(path)
        if raw_path == ":memory:":
            raise LedgerError("每设备账本必须是持久文件，不能使用 :memory:")
        self.path = Path(path).expanduser().resolve()
        self.writer_id = writer_id
        self.stream_id = stream_id
        self._mutex = threading.RLock()
        self._closed = False
        self._lock_fd: int | None = None
        self._conn: sqlite3.Connection | None = None
        self._transaction_conn: sqlite3.Connection | None = None

        self.path.parent.mkdir(parents=True, exist_ok=True)
        lock_path = Path(str(self.path) + ".writer.lock")
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            os.chmod(lock_path, 0o600)
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            os.close(fd)
            raise WriterLocked(f"设备账本已有写者：{self.path}") from exc
        except BaseException:
            os.close(fd)
            raise
        self._lock_fd = fd

        try:
            previous_version, tables = self._read_startup_state()
            if tables:
                if previous_version == 0:
                    error = LedgerError("ABNORMAL_VERSION_ZERO: existing tables with user_version=0")
                    error.code = "ABNORMAL_VERSION_ZERO"
                    raise error
                if previous_version < 3:
                    error = LedgerError("schema_upgrade_required: explicit migration required")
                    error.code = "schema_upgrade_required"
                    raise error
                if previous_version != 3:
                    error = LedgerError(f"unsupported_user_version: {previous_version}")
                    error.code = "unsupported_user_version"
                    raise error
                self._conn = connect(self.path)
                self._verify_v3_device_binding()
                os.chmod(self.path, 0o640)
                self._recover_unknown_external_operations()
            else:
                if previous_version > 3:
                    error = LedgerError(f"unsupported_user_version: {previous_version}")
                    error.code = "unsupported_user_version"
                    raise error
                self._conn = connect(self.path)
                self._conn.execute("BEGIN IMMEDIATE")
                try:
                    if previous_version != 0:
                        self._conn.execute("PRAGMA user_version = 0")
                    initialize_empty_v3(self._conn, writer_id=self.writer_id)
                    self._conn.commit()
                except BaseException:
                    self._conn.rollback()
                    raise
                os.chmod(self.path, 0o640)
                self._recover_unknown_external_operations()
        except BaseException:
            self.close()
            raise

    @property
    def connection(self) -> sqlite3.Connection:
        if self._closed or self._conn is None:
            raise LedgerError("账本已关闭")
        return self._conn

    @property
    def closed(self) -> bool:
        return self._closed

    def _read_startup_state(self) -> tuple[int, set[str]]:
        """Inspect an existing ledger without opening a writable connection."""

        if not self.path.exists():
            return 0, set()
        conn = sqlite3.connect(
            self.path.as_uri() + "?mode=ro", uri=True, isolation_level=None
        )
        try:
            version = int(conn.execute("PRAGMA user_version").fetchone()[0])
            tables = {
                str(row[0])
                for row in conn.execute(
                    "SELECT name FROM sqlite_master "
                    "WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
                )
            }
            return version, tables
        finally:
            conn.close()

    def _verify_v3_device_binding(self) -> None:
        """Refuse a mismatched writer before startup recovery can write."""

        row = self._conn.execute(
            "SELECT action, device_id FROM ledger_control "
            "ORDER BY control_seq LIMIT 1"
        ).fetchone()
        if row is None or row["action"] != "device_bind":
            error = LedgerError("device binding unavailable")
            error.code = "device_binding_unavailable"
            raise error
        if row["device_id"] != self.writer_id:
            error = LedgerError("writer_id 与绑定设备不一致")
            error.code = "writer_id_mismatch"
            raise error

    def close(self) -> None:
        with self._mutex:
            if self._closed:
                return
            self._closed = True
            conn, self._conn = self._conn, None
            fd, self._lock_fd = self._lock_fd, None
            try:
                if conn is not None:
                    conn.close()
            finally:
                if fd is not None:
                    try:
                        fcntl.flock(fd, fcntl.LOCK_UN)
                    finally:
                        os.close(fd)

    def __enter__(self) -> "Ledger":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass

    def connect(self) -> sqlite3.Connection:
        """Open another writer-side connection while this Ledger owns the lock."""

        if self._closed:
            raise LedgerError("账本已关闭")
        return connect(self.path)

    def connect_readonly(self) -> sqlite3.Connection:
        """Open a normal-account read-only connection."""

        return connect(self.path, readonly=True)

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Yield the connection for one real, atomic ledger transaction.

        ``append`` calls made inside the context use this same connection, so
        business events and caller-owned authorization/control rows commit or
        roll back together.  Nested contexts use savepoints.
        """

        with self._mutex:
            if self._closed:
                raise LedgerError("账本已关闭")
            active = self._transaction_conn
            if active is not None:
                active.execute("SAVEPOINT governance_ledger_transaction")
                try:
                    yield active
                except BaseException:
                    active.execute("ROLLBACK TO SAVEPOINT governance_ledger_transaction")
                    active.execute("RELEASE SAVEPOINT governance_ledger_transaction")
                    raise
                else:
                    active.execute("RELEASE SAVEPOINT governance_ledger_transaction")
                return

            conn = self.connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
            except BaseException:
                conn.close()
                raise
            self._transaction_conn = conn
            try:
                yield conn
                conn.commit()
            except BaseException:
                conn.rollback()
                raise
            finally:
                self._transaction_conn = None
                conn.close()

    def append(self, request: AppendRequest | Mapping[str, Any], *, auth_ref: str | None = None) -> AppendResult:
        """Append in one transaction, or return the first result on replay."""

        with self._mutex:
            if self._transaction_conn is not None:
                return self.append_in_transaction(
                    self._transaction_conn, request, auth_ref=auth_ref
                )
            conn = self.connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                result = self.append_in_transaction(conn, request, auth_ref=auth_ref)
                conn.commit()
                return result
            except BaseException:
                conn.rollback()
                raise
            finally:
                conn.close()

    def append_in_transaction(
        self,
        conn: sqlite3.Connection,
        request: AppendRequest | Mapping[str, Any],
        *,
        auth_ref: str | None = None,
    ) -> AppendResult:
        """Low-level append for I3 to run after authorization in the same transaction.

        A savepoint makes this safe both inside a caller-owned transaction and
        as a standalone call.  The caller remains responsible for committing
        or rolling back authorization consumption together with this append.
        """

        if conn is None or not isinstance(conn, sqlite3.Connection):
            raise LedgerError("conn 必须是 sqlite3.Connection")
        with self._mutex:
            conn.row_factory = sqlite3.Row
            conn.execute("SAVEPOINT governance_ledger_append")
            try:
                result = self._append_locked(conn, request, auth_ref=auth_ref)
                conn.execute("RELEASE SAVEPOINT governance_ledger_append")
                return result
            except BaseException:
                conn.execute("ROLLBACK TO SAVEPOINT governance_ledger_append")
                conn.execute("RELEASE SAVEPOINT governance_ledger_append")
                raise

    def _append_locked(
        self,
        conn: sqlite3.Connection,
        request: AppendRequest | Mapping[str, Any],
        *,
        auth_ref: str | None,
    ) -> AppendResult:
        try:
            req = coerce_request(request)
            content_bytes, content_type = encode_content(req.content)
            prepared = self._prepare(req, auth_ref=auth_ref)
        except (LedgerError, TypeError, ValueError) as exc:
            return _reject(exc.code if hasattr(exc, "code") else "invalid_request")

        existing = conn.execute(
            "SELECT * FROM events WHERE op_id = ?", (req.op_id,)
        ).fetchone()
        if existing is not None:
            if not self._request_matches_row(
                req,
                prepared,
                existing,
                content_bytes=content_bytes,
                content_type=content_type,
            ):
                return _reject("op_id_reuse")
            event = _event_from_row(existing)
            state = event.state
            reason = "idempotent_replay"
            if event.external:
                state = self._external_state_on_conn(conn, req.op_id) or event.state
                if state == "UNKNOWN":
                    reason = "unknown_requires_manual_resolution"
            return AppendResult(event=event, created=False, state=state, reason_code=reason)

        if self._ledger_frozen_on_conn(conn):
            return _reject("ledger_frozen")

        if prepared["event_class"] == "production" and self._has_unresolved_unknown(conn):
            return _reject("external_unknown")

        expected_version = prepared["expected_version"]
        object_key = prepared["object_key"]
        if object_key is not None:
            row = conn.execute(
                "SELECT version FROM objects WHERE object_key = ?",
                (object_key,),
            ).fetchone()
            current_version = int(row["version"]) if row is not None else 0
            if expected_version != current_version:
                return _reject("version_conflict")

        stream = prepared["stream"]
        seq = self._next_seq(conn, stream)
        local_seq = self._next_local_seq(conn)
        parents_json = json.dumps(
            list(prepared["parents"]), ensure_ascii=False, separators=(",", ":")
        )
        conn.execute(
            """
            INSERT INTO events (
                stream, seq, op_id, actor, device, auth_ref, expected_version,
                content, content_type, parents, class, time, object_key, state,
                external, target_op_id, event_type, local_seq
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                stream,
                seq,
                req.op_id,
                req.actor,
                prepared["device"],
                prepared["auth_ref"],
                expected_version,
                content_bytes,
                content_type,
                parents_json,
                prepared["event_class"],
                prepared["time"],
                object_key,
                prepared["state"],
                1 if prepared["external"] else 0,
                None,
                prepared["event_type"],
                local_seq,
            ),
        )
        events_id = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
        if object_key is not None:
            conn.execute(
                """
                INSERT INTO objects (object_key, version) VALUES (?, ?)
                ON CONFLICT(object_key) DO UPDATE SET version = excluded.version
                """,
                (object_key, expected_version + 1),
            )

        event = Event(
            stream=stream,
            seq=seq,
            op_id=req.op_id,
            actor=req.actor,
            device=prepared["device"],
            auth_ref=prepared["auth_ref"],
            expected_version=expected_version,
            content=decode_content(content_bytes, content_type),
            parents=prepared["parents"],
            event_class=prepared["event_class"],
            time=prepared["time"],
            object_key=object_key,
            state=prepared["state"],
            external=prepared["external"],
            target_op_id=None,
            event_type=prepared["event_type"],
            content_type=content_type,
            events_id=events_id,
            local_seq=local_seq,
        )
        return AppendResult(event=event, created=True, state=event.state, reason_code="ok")

    def _request_matches_row(
        self,
        req: AppendRequest,
        prepared: Mapping[str, Any],
        existing: sqlite3.Row,
        *,
        content_bytes: bytes,
        content_type: str,
    ) -> bool:
        """Compare the complete normalized append envelope with its first row."""

        return (
            existing["actor"] == req.actor
            and bytes(existing["content"]) == content_bytes
            and existing["content_type"] == content_type
            and (existing["event_type"] or DEFAULT_EVENT_TYPE) == req.event_type
            and existing["device"] == prepared["device"]
            and existing["stream"] == prepared["stream"]
            and existing["object_key"] == prepared["object_key"]
            and existing["expected_version"] == prepared["expected_version"]
            and tuple(json.loads(existing["parents"])) == prepared["parents"]
            and existing["class"] == prepared["event_class"]
            and (req.time is None or existing["time"] == prepared["time"])
            and existing["state"] == prepared["state"]
            and bool(existing["external"]) == prepared["external"]
            and existing["auth_ref"] == prepared["auth_ref"]
            and existing["target_op_id"] is None
        )

    @staticmethod
    def _ledger_frozen_on_conn(conn: sqlite3.Connection) -> bool:
        """Read the authoritative control state without importing its owner."""

        table = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'ledger_control'"
        ).fetchone()
        if table is None:
            return False
        row = conn.execute(
            "SELECT state_after FROM ledger_control ORDER BY control_seq DESC LIMIT 1"
        ).fetchone()
        if row is None or row["state_after"] not in ("active", "frozen"):
            raise LedgerError("ledger_control state is missing or invalid")
        return row["state_after"] == "frozen"

    def _prepare(self, req: AppendRequest, *, auth_ref: str | None) -> dict[str, Any]:
        if not isinstance(req.op_id, str) or not req.op_id.strip():
            raise LedgerError("op_id 必须是非空字符串")
        if not isinstance(req.actor, str) or not req.actor.strip():
            raise LedgerError("actor 必须是非空字符串")
        stream = req.stream if req.stream is not None else self.stream_id
        device = req.device if req.device is not None else self.writer_id
        if not isinstance(stream, str) or not stream.strip():
            raise LedgerError("stream 必须是非空字符串")
        if not isinstance(device, str) or not device.strip():
            raise LedgerError("device 必须是非空字符串")
        if req.device is not None and req.device != self.writer_id:
            error = LedgerError("request.device 必须等于 writer_id")
            error.code = "device_mismatch"
            raise error
        if req.event_class not in EVENT_CLASSES:
            raise LedgerError(f"非法事件类别：{req.event_class!r}")
        if not isinstance(req.event_type, str) or not req.event_type.strip():
            raise LedgerError("event_type 必须是非空字符串")

        requested_state = req.state
        external = bool(req.external or requested_state == "APPLYING")
        if external:
            state = requested_state or "APPLYING"
            if state != "APPLYING":
                raise LedgerError("新外部操作必须从 APPLYING 开始")
        else:
            state = requested_state or "COMMITTED"
            if state != "COMMITTED":
                raise LedgerError("普通账事件必须以 COMMITTED 追加")

        object_key = req.object_key
        if object_key is not None and (not isinstance(object_key, str) or not object_key.strip()):
            raise LedgerError("object_key 必须是非空字符串")
        if object_key is None:
            if req.expected_version is not None:
                raise LedgerError("没有 object_key 时不能带 expected_version")
            expected_version = None
        else:
            expected_version = 0 if req.expected_version is None else req.expected_version
            if (
                not isinstance(expected_version, int)
                or isinstance(expected_version, bool)
                or expected_version < 0
            ):
                raise LedgerError("expected_version 必须是非负整数")

        selected_auth = auth_ref if auth_ref is not None else req.auth_ref
        if selected_auth is not None and not isinstance(selected_auth, str):
            raise LedgerError("auth_ref 必须是字符串或 None")
        if req.event_class == "production" and not selected_auth:
            error = LedgerError("production 事件必须带 auth_ref")
            error.code = "auth_ref_required"
            raise error

        event_time = req.time if req.time is not None else _utc_now()
        if not isinstance(event_time, str) or not event_time:
            raise LedgerError("time 必须是非空字符串")
        return {
            "stream": stream,
            "device": device,
            "event_class": req.event_class,
            "event_type": req.event_type,
            "state": state,
            "external": external,
            "object_key": object_key,
            "expected_version": expected_version,
            "auth_ref": selected_auth,
            "parents": _normalize_parents(req.parents),
            "time": event_time,
        }

    @staticmethod
    def _next_seq(conn: sqlite3.Connection, stream: str) -> int:
        row = conn.execute(
            "SELECT COALESCE(MAX(seq), 0) + 1 AS next_seq FROM events WHERE stream = ?",
            (stream,),
        ).fetchone()
        return int(row["next_seq"])

    @staticmethod
    def _next_local_seq(conn: sqlite3.Connection) -> int:
        row = conn.execute(
            "SELECT COALESCE(MAX(local_seq), 0) AS local_seq, "
            "COALESCE(MAX(id), 0) AS events_id FROM events"
        ).fetchone()
        return max(int(row["local_seq"]), int(row["events_id"])) + 1

    def _read_on_conn(
        self, conn: sqlite3.Connection, *, stream: str | None, after_seq: int
    ) -> list[Event]:
        if not isinstance(after_seq, int) or isinstance(after_seq, bool) or after_seq < 0:
            raise ValueError("after_seq 必须是非负整数")
        if stream is None:
            rows = conn.execute(
                "SELECT * FROM events WHERE seq > ? ORDER BY stream, seq, id",
                (after_seq,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM events WHERE stream = ? AND seq > ? ORDER BY seq, id",
                (stream, after_seq),
            ).fetchall()
        return [_event_from_row(row) for row in rows]

    def read(self, *, stream: str | None = None, after_seq: int = 0) -> list[Event]:
        with self._mutex:
            if self._transaction_conn is not None:
                return self._read_on_conn(
                    self._transaction_conn, stream=stream, after_seq=after_seq
                )
        conn = self.connect_readonly()
        try:
            return self._read_on_conn(conn, stream=stream, after_seq=after_seq)
        finally:
            conn.close()

    def preview_next_ref(self, stream: str, *, offset: int = 0) -> dict[str, Any]:
        """Return the next stable device-local reference without reserving it."""

        if not isinstance(stream, str) or not stream.strip():
            raise LedgerError("stream 必须是非空字符串")
        if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
            raise LedgerError("offset 必须是非负整数")
        with self._mutex:
            if self._transaction_conn is not None:
                local_seq = self._next_local_seq(self._transaction_conn)
            else:
                conn = self.connect_readonly()
                try:
                    local_seq = self._next_local_seq(conn)
                finally:
                    conn.close()
        return {"device_id": self.writer_id, "local_seq": local_seq + offset}

    def integrity(self) -> list[str]:
        conn = self.connect_readonly()
        try:
            return integrity_problems(conn)
        finally:
            conn.close()

    def external_state(self, op_id: str) -> str | None:
        """Return the current external-operation state, if ``op_id`` exists."""

        conn = self.connect_readonly()
        try:
            return self._external_state_on_conn(conn, op_id)
        finally:
            conn.close()

    def _external_state_on_conn(self, conn: sqlite3.Connection, op_id: str) -> str | None:
        original = conn.execute(
            "SELECT state, external FROM events WHERE op_id = ?", (op_id,)
        ).fetchone()
        if original is None:
            return None
        if not original["external"]:
            return original["state"]
        resolution = conn.execute(
            "SELECT state FROM events WHERE target_op_id = ? ORDER BY id DESC LIMIT 1",
            (op_id,),
        ).fetchone()
        return resolution["state"] if resolution is not None else original["state"]

    def _has_unresolved_unknown(self, conn: sqlite3.Connection) -> bool:
        rows = conn.execute(
            "SELECT op_id FROM events WHERE external = 1 AND target_op_id IS NULL ORDER BY id"
        ).fetchall()
        for row in rows:
            if self._external_state_on_conn(conn, row["op_id"]) == "UNKNOWN":
                return True
        return False

    def resolve_external(
        self,
        op_id: str,
        state: str,
        *,
        auth_ref: str | None = None,
        actor: str | None = None,
        manual_confirmation: str | None = None,
        time: str | None = None,
    ) -> AppendResult:
        """Append an explicit external-operation resolution marker.

        ``UNKNOWN`` may move to ``COMMITTED`` or ``ABORTED`` only when the
        caller supplies a non-empty ``manual_confirmation`` reference.  This
        method never repeats the external side effect.
        """

        with self._mutex:
            conn = self.connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                if self._ledger_frozen_on_conn(conn):
                    conn.commit()
                    return _reject("ledger_frozen")
                if state not in ("UNKNOWN", "COMMITTED", "ABORTED"):
                    conn.commit()
                    return _reject("invalid_external_state")
                original = conn.execute(
                    "SELECT * FROM events WHERE op_id = ?", (op_id,)
                ).fetchone()
                if original is None or not original["external"] or original["target_op_id"] is not None:
                    conn.commit()
                    return _reject("unknown_external_operation")
                current = self._external_state_on_conn(conn, op_id)
                if current == state:
                    resolution_op_id = self._resolution_op_id(op_id, state)
                    existing = conn.execute(
                        "SELECT * FROM events WHERE op_id = ?", (resolution_op_id,)
                    ).fetchone()
                    conn.commit()
                    if existing is None:
                        return _reject("invalid_external_transition")
                    return AppendResult(
                        event=_event_from_row(existing),
                        created=False,
                        state=state,
                        reason_code="idempotent_replay",
                    )
                if current is None or current in ("COMMITTED", "ABORTED"):
                    conn.commit()
                    return _reject("invalid_external_transition")
                if not external_transition_allowed(current, state):
                    conn.commit()
                    return _reject("invalid_external_transition")
                if current == "UNKNOWN" and state in ("COMMITTED", "ABORTED"):
                    if not isinstance(manual_confirmation, str) or not manual_confirmation.strip():
                        conn.commit()
                        return _reject("manual_confirmation_required")

                event_class = "quarantine" if state == "UNKNOWN" else "production"
                selected_auth = auth_ref
                if selected_auth is not None and not isinstance(selected_auth, str):
                    conn.commit()
                    return _reject("invalid_request")
                if event_class == "production" and not selected_auth:
                    conn.commit()
                    return _reject("auth_ref_required")
                event = self._insert_resolution(
                    conn,
                    original,
                    state,
                    actor=actor or self.writer_id,
                    auth_ref=selected_auth,
                    event_class=event_class,
                    time=time,
                    manual_confirmation=manual_confirmation,
                )
                conn.commit()
                return AppendResult(event=event, created=True, state=state, reason_code="ok")
            except BaseException:
                conn.rollback()
                raise
            finally:
                conn.close()

    @staticmethod
    def _resolution_op_id(op_id: str, state: str) -> str:
        return f"{op_id}::external::{state}"

    def _insert_resolution(
        self,
        conn: sqlite3.Connection,
        original: sqlite3.Row,
        state: str,
        *,
        actor: str,
        auth_ref: str | None,
        event_class: str,
        time: str | None,
        manual_confirmation: str | None = None,
    ) -> Event:
        op_id = original["op_id"]
        resolution_op_id = self._resolution_op_id(op_id, state)
        existing = conn.execute(
            "SELECT * FROM events WHERE op_id = ?", (resolution_op_id,)
        ).fetchone()
        if existing is not None:
            return _event_from_row(existing)

        latest = conn.execute(
            "SELECT stream, seq FROM events WHERE target_op_id = ? ORDER BY id DESC LIMIT 1",
            (op_id,),
        ).fetchone()
        parent_refs = [f"{original['stream']}:{original['seq']}"]
        if latest is not None:
            parent_refs.insert(0, f"{latest['stream']}:{latest['seq']}")
        parents_json = json.dumps(parent_refs, ensure_ascii=False, separators=(",", ":"))
        content = {"external_resolution": state, "target_op_id": op_id}
        if manual_confirmation is not None:
            content["manual_confirmation"] = manual_confirmation
        content_bytes, content_type = encode_content(content)
        stream = original["stream"]
        seq = self._next_seq(conn, stream)
        local_seq = self._next_local_seq(conn)
        event_time = time or _utc_now()
        conn.execute(
            """
            INSERT INTO events (
                stream, seq, op_id, actor, device, auth_ref, expected_version,
                content, content_type, parents, class, time, object_key, state,
                external, target_op_id, event_type, local_seq
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                stream,
                seq,
                resolution_op_id,
                actor,
                original["device"],
                auth_ref,
                None,
                content_bytes,
                content_type,
                parents_json,
                event_class,
                event_time,
                None,
                state,
                0,
                op_id,
                EXTERNAL_RESOLUTION_EVENT_TYPE,
                local_seq,
            ),
        )
        events_id = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
        return Event(
            stream=stream,
            seq=seq,
            op_id=resolution_op_id,
            actor=actor,
            device=original["device"],
            auth_ref=auth_ref,
            expected_version=None,
            content=content,
            parents=tuple(parent_refs),
            event_class=event_class,
            time=event_time,
            object_key=None,
            state=state,
            external=False,
            target_op_id=op_id,
            event_type=EXTERNAL_RESOLUTION_EVENT_TYPE,
            content_type=content_type,
            events_id=events_id,
            local_seq=local_seq,
        )

    def _recover_unknown_external_operations(self) -> None:
        """Turn unresolved APPLYING rows into UNKNOWN once, at writer startup.

        This records uncertainty only.  It never retries an external effect.
        A frozen ledger cannot accept the recovery marker, so startup fails
        before opening a write transaction and leaves the rows inspectable.
        """

        conn = self.connection
        frozen = self._ledger_frozen_on_conn(conn)
        rows = conn.execute(
            "SELECT * FROM events WHERE external = 1 AND target_op_id IS NULL ORDER BY id"
        ).fetchall()
        pending: list[sqlite3.Row] = []
        for row in rows:
            if row["state"] != "APPLYING":
                continue
            has_resolution = conn.execute(
                "SELECT 1 FROM events WHERE target_op_id = ? LIMIT 1",
                (row["op_id"],),
            ).fetchone()
            if has_resolution is None:
                pending.append(row)
        if not pending:
            return
        if frozen:
            error = LedgerError("ledger_frozen: startup recovery cannot append UNKNOWN")
            error.code = "ledger_frozen"
            raise error

        conn.execute("BEGIN IMMEDIATE")
        try:
            if self._ledger_frozen_on_conn(conn):
                error = LedgerError("ledger_frozen: startup recovery cannot append UNKNOWN")
                error.code = "ledger_frozen"
                raise error
            for row in pending:
                has_resolution = conn.execute(
                    "SELECT 1 FROM events WHERE target_op_id = ? LIMIT 1",
                    (row["op_id"],),
                ).fetchone()
                if has_resolution is None:
                    self._insert_resolution(
                        conn,
                        row,
                        "UNKNOWN",
                        actor="recovery",
                        auth_ref=None,
                        event_class="quarantine",
                        time=None,
                    )
            conn.commit()
        except BaseException:
            conn.rollback()
            raise

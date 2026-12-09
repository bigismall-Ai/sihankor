#!/usr/bin/env python3
"""I1 core-ledger acceptance tests (scratch databases only)."""
from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path


from _shared_lock import shared_test_lock  # noqa: E402
from governance_ledger import (  # noqa: E402
    AppendRequest,
    Ledger,
    LedgerError,
    WriterLocked,
    can_satisfy_production_gate,
    production_only,
    require_production_gate,
)
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
PY_DIR = PATHS.get("toolkit_devices")


CHILD_EXTERNAL_SCRIPT = r"""
import os
import sys
sys.path.insert(0, sys.argv[1])
from governance_ledger import Ledger
ledger = Ledger(sys.argv[2], writer_id="device-A", stream_id="governance")
result = ledger.append(
    {
        "op_id": "external-crash",
        "actor": "executor",
        "device": "device-A",
        "content": {"action": "write-production"},
        "class": "production",
        "object_key": "production-object",
        "expected_version": 0,
        "external": True,
        "state": "APPLYING",
    },
    auth_ref="grant-external-crash",
)
if not result.created or result.state != "APPLYING":
    os._exit(3)
os._exit(0)
"""

CHILD_HOLD_SCRIPT = r"""
import sys
import time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from governance_ledger import Ledger
ledger = Ledger(sys.argv[2], writer_id="device-A", stream_id="governance")
Path(sys.argv[3]).write_text("ready", encoding="utf-8")
time.sleep(30)
"""


class GovernanceLedgerCoreTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._lock_cm = shared_test_lock()
        cls._lock_cm.__enter__()
        cls.addClassCleanup(cls._lock_cm.__exit__, None, None, None)

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="governance-ledger-i1-")
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "ledger.sqlite"
        self.ledger = Ledger(self.db, writer_id="device-A", stream_id="governance")
        self.addCleanup(self.ledger.close)

    def request(self, op_id: str, content=None, **extra):
        req = {
            "op_id": op_id,
            "actor": "actor-A",
            "content": {"op": op_id} if content is None else content,
        }
        req.update(extra)
        return req

    def child_env(self) -> dict[str, str]:
        env = dict(os.environ)
        env["PYTHONPATH"] = str(PY_DIR) + os.pathsep + env.get("PYTHONPATH", "")
        return env

    def test_append_readback_and_contiguous_sequence(self) -> None:
        first = self.ledger.append(self.request("op-1", {"value": 1}))
        second = self.ledger.append(self.request("op-2", {"value": 2}))
        self.assertTrue(first.created)
        self.assertEqual(first.state, "COMMITTED")
        self.assertEqual(first.reason_code, "ok")
        self.assertEqual((first.event.stream, first.event.seq), ("governance", 1))
        self.assertEqual((second.event.stream, second.event.seq), ("governance", 2))
        self.assertEqual(first.event.device, "device-A")
        self.assertEqual(first.event.actor, "actor-A")
        self.assertEqual(first.event.parents, ())

        events = self.ledger.read()
        self.assertEqual([event.seq for event in events], [1, 2])
        self.assertEqual([event.content for event in events], [{"value": 1}, {"value": 2}])
        self.assertEqual(self.ledger.read(after_seq=1)[0].op_id, "op-2")
        self.assertEqual(self.ledger.read(stream="governance"), events)
        self.assertEqual(self.ledger.read(stream="other"), [])
        self.assertEqual(self.ledger.integrity(), [])

    def test_update_and_delete_are_rejected_by_triggers(self) -> None:
        self.ledger.append(self.request("obj-1", object_key="doc", expected_version=0))
        conn = self.ledger.connect()
        try:
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("UPDATE events SET actor = 'tamper' WHERE op_id = 'obj-1'")
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("DELETE FROM events WHERE op_id = 'obj-1'")
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    """
                    INSERT OR REPLACE INTO events (
                        stream, seq, op_id, actor, device, content, content_type,
                        parents, class, time, state
                    )
                    SELECT stream, seq, op_id, actor, device, content, content_type,
                           parents, class, time, state
                    FROM events WHERE op_id = 'obj-1'
                    """
                )
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("UPDATE objects SET version = 99 WHERE object_key = 'doc'")
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("DELETE FROM objects WHERE object_key = 'doc'")
        finally:
            conn.close()
        self.assertEqual(len(self.ledger.read()), 1)
        self.assertEqual(self.ledger.integrity(), [])

    def test_op_id_idempotency_and_reuse_rejection(self) -> None:
        req = self.request("stable-op", {"same": [1, 2, 3]})
        first = self.ledger.append(req)
        replay = self.ledger.append(req)
        self.assertTrue(first.created)
        self.assertFalse(replay.created)
        self.assertEqual(replay.event, first.event)
        self.assertEqual(replay.reason_code, "idempotent_replay")
        self.assertEqual(len(self.ledger.read()), 1)

        changed = self.ledger.append(self.request("stable-op", {"same": [1, 2, 4]}))
        self.assertFalse(changed.created)
        self.assertIsNone(changed.event)
        self.assertEqual(changed.reason_code, "op_id_reuse")
        self.assertEqual(len(self.ledger.read()), 1)

    def test_expected_version_conflict_does_not_consume_sequence(self) -> None:
        first = self.ledger.append(
            self.request("v1", object_key="doc", expected_version=0)
        )
        conflict = self.ledger.append(
            self.request("v1-conflict", object_key="doc", expected_version=0)
        )
        second = self.ledger.append(
            self.request("v2", object_key="doc", expected_version=1)
        )
        self.assertTrue(first.created)
        self.assertEqual(conflict.reason_code, "version_conflict")
        self.assertEqual(conflict.state, "REJECTED")
        self.assertTrue(second.created)
        self.assertEqual([event.seq for event in self.ledger.read()], [1, 2])
        self.assertEqual(first.event.expected_version, 0)
        self.assertEqual(second.event.expected_version, 1)
        conn = self.ledger.connect()
        try:
            self.assertEqual(
                conn.execute(
                    "SELECT version FROM objects WHERE object_key = 'doc'"
                ).fetchone()[0],
                2,
            )
        finally:
            conn.close()
        self.assertEqual(self.ledger.integrity(), [])

    def test_production_requires_auth_ref_but_core_only_stores_it(self) -> None:
        denied = self.ledger.append(self.request("prod-denied", **{"class": "production"}))
        self.assertEqual(denied.reason_code, "auth_ref_required")
        self.assertEqual(self.ledger.read(), [])

        allowed = self.ledger.append(
            self.request("prod-allowed", **{"class": "production"}),
            auth_ref="ordinary-reference:grant-1",
        )
        self.assertTrue(allowed.created)
        self.assertEqual(allowed.event.auth_ref, "ordinary-reference:grant-1")
        self.assertTrue(can_satisfy_production_gate(allowed.event))
        require_production_gate(allowed.event)
        self.assertEqual(self.ledger.integrity(), [])

    def test_synthetic_and_quarantine_cannot_satisfy_production_gate(self) -> None:
        content = {"command": "same", "output": "same"}
        synthetic = self.ledger.append(self.request("syn", content, **{"class": "synthetic"}))
        quarantine = self.ledger.append(
            self.request("quar", content, **{"class": "quarantine"})
        )
        production = self.ledger.append(
            self.request("prod", content, **{"class": "production"}), auth_ref="grant-2"
        )
        self.assertFalse(can_satisfy_production_gate(synthetic.event))
        self.assertFalse(can_satisfy_production_gate(quarantine.event))
        self.assertTrue(can_satisfy_production_gate(production.event))
        self.assertEqual([event.op_id for event in production_only(self.ledger.read())], ["prod"])
        with self.assertRaises(LedgerError):
            require_production_gate(synthetic.event)
        self.assertEqual(synthetic.event["class"], "synthetic")
        self.assertEqual(synthetic.event.class_, "synthetic")
        self.assertEqual(getattr(synthetic.event, "class"), "synthetic")

    def test_single_writer_flock_blocks_second_writer_and_releases_on_death(self) -> None:
        with self.assertRaises(WriterLocked):
            Ledger(self.db, writer_id="writer-B", stream_id="governance")

        # Release the parent's cooperative lock before the child takes it.
        self.ledger.close()
        ready = Path(self.tmp.name) / "child-ready"
        proc = subprocess.Popen(
            [sys.executable, "-c", CHILD_HOLD_SCRIPT, str(PY_DIR), str(self.db), str(ready)],
            env=self.child_env(),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            deadline = time.monotonic() + 10
            while not ready.exists() and time.monotonic() < deadline:
                if proc.poll() is not None:
                    out, err = proc.communicate()
                    self.fail(f"子进程提前退出：{proc.returncode}: {out}: {err}")
                time.sleep(0.02)
            self.assertTrue(ready.exists(), "子进程未进入持锁状态")
            with self.assertRaises(WriterLocked):
                Ledger(self.db, writer_id="writer-C", stream_id="governance")
        finally:
            proc.kill()
            proc.communicate(timeout=10)

        reopened = Ledger(self.db, writer_id="device-A", stream_id="governance")
        self.addCleanup(reopened.close)
        self.assertTrue(reopened.append(self.request("after-death")).created)

    def test_transaction_rollback_leaves_no_half_event(self) -> None:
        conn = self.ledger.connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            result = self.ledger.append_in_transaction(conn, self.request("rolled-back"))
            self.assertTrue(result.created)
            self.assertEqual(len(self.ledger.read()), 0)
            conn.rollback()
        finally:
            conn.close()
        self.assertEqual(self.ledger.read(), [])
        self.assertEqual(self.ledger.integrity(), [])

        conn = self.ledger.connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            result = self.ledger.append_in_transaction(conn, self.request("committed"))
            self.assertTrue(result.created)
            conn.commit()
        finally:
            conn.close()
        self.assertEqual([event.op_id for event in self.ledger.read()], ["committed"])

    def test_storage_failure_rolls_back_event_and_version_together(self) -> None:
        conn = self.ledger.connect()
        try:
            conn.execute(
                """
                CREATE TRIGGER fail_object_insert
                BEFORE INSERT ON objects
                BEGIN
                    SELECT RAISE(ABORT, 'forced object failure');
                END
                """
            )
            with self.assertRaises(sqlite3.IntegrityError):
                self.ledger.append_in_transaction(
                    conn,
                    self.request("half-write", object_key="doc", expected_version=0),
                )
        finally:
            conn.close()
        self.assertEqual(self.ledger.read(), [])
        self.assertEqual(self.ledger.integrity(), [])

    def test_readonly_connection_cannot_write(self) -> None:
        self.ledger.append(self.request("readonly-1"))
        conn = self.ledger.connect_readonly()
        try:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM events").fetchone()[0], 1)
            with self.assertRaises(sqlite3.OperationalError):
                conn.execute("UPDATE events SET actor = 'tamper'")
        finally:
            conn.close()

    def test_low_level_append_shares_caller_authorization_transaction(self) -> None:
        conn = self.ledger.connect()
        try:
            conn.execute("CREATE TABLE auth_consumption (op_id TEXT PRIMARY KEY)")
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("INSERT INTO auth_consumption (op_id) VALUES ('atomic-op')")
            result = self.ledger.append_in_transaction(
                conn,
                self.request("atomic-op", **{"class": "production"}),
                auth_ref="grant-atomic",
            )
            self.assertTrue(result.created)
            conn.rollback()
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM auth_consumption").fetchone()[0], 0)
        finally:
            conn.close()
        self.assertEqual(self.ledger.read(), [])

    def test_integrity_recomputes_sqlite_and_append_only_guards(self) -> None:
        self.ledger.append(self.request("integrity-1", object_key="doc", expected_version=0))
        self.assertEqual(self.ledger.integrity(), [])
        conn = self.ledger.connect()
        try:
            conn.execute("DROP TRIGGER trg_governance_objects_version_update")
            conn.execute("UPDATE objects SET version = 99 WHERE object_key = 'doc'")
            self.assertTrue(
                any(
                    "object_version_mismatch" in problem
                    for problem in self.ledger.integrity()
                )
            )
            conn.execute("UPDATE objects SET version = 1 WHERE object_key = 'doc'")
            conn.execute("DROP TRIGGER trg_governance_events_no_delete")
        finally:
            conn.close()
        problems = self.ledger.integrity()
        self.assertTrue(
            any("missing_append_only_trigger" in problem for problem in problems),
            problems,
        )

    def test_applying_crash_becomes_unknown_and_is_never_auto_retried(self) -> None:
        self.ledger.close()
        proc = subprocess.run(
            [sys.executable, "-c", CHILD_EXTERNAL_SCRIPT, str(PY_DIR), str(self.db)],
            env=self.child_env(),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=20,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.ledger.close()

        recovered = Ledger(self.db, writer_id="device-A", stream_id="governance")
        self.addCleanup(recovered.close)
        self.assertEqual(recovered.external_state("external-crash"), "UNKNOWN")
        replay = recovered.append(
            self.request(
                "external-crash",
                {"action": "write-production"},
                actor="executor",
                **{"class": "production"},
                device="device-A",
                object_key="production-object",
                expected_version=0,
                external=True,
                state="APPLYING",
            ),
            auth_ref="grant-external-crash",
        )
        self.assertFalse(replay.created)
        self.assertEqual(replay.state, "UNKNOWN")
        self.assertEqual(replay.reason_code, "unknown_requires_manual_resolution")
        self.assertEqual(replay.event.op_id, "external-crash")
        self.assertEqual(
            len([event for event in recovered.read() if event.op_id == "external-crash"]), 1
        )

        blocked = recovered.append(
            self.request("new-production", **{"class": "production"}), auth_ref="grant-new"
        )
        self.assertEqual(blocked.reason_code, "external_unknown")

        needs_human = recovered.resolve_external(
            "external-crash", "COMMITTED", auth_ref="grant-resolution"
        )
        self.assertEqual(needs_human.reason_code, "manual_confirmation_required")
        resolved = recovered.resolve_external(
            "external-crash",
            "COMMITTED",
            auth_ref="grant-resolution",
            manual_confirmation="human-confirmed-external-query:1",
        )
        self.assertTrue(resolved.created)
        self.assertEqual(resolved.state, "COMMITTED")
        self.assertEqual(
            resolved.event.content["manual_confirmation"],
            "human-confirmed-external-query:1",
        )
        self.assertEqual(recovered.external_state("external-crash"), "COMMITTED")
        replay_after = recovered.append(
            self.request(
                "external-crash",
                {"action": "write-production"},
                actor="executor",
                **{"class": "production"},
                device="device-A",
                object_key="production-object",
                expected_version=0,
                external=True,
                state="APPLYING",
            ),
            auth_ref="grant-external-crash",
        )
        self.assertEqual(replay_after.state, "COMMITTED")
        self.assertEqual(recovered.integrity(), [])

    def test_external_operation_can_be_explicitly_aborted(self) -> None:
        applying = self.ledger.append(
            self.request(
                "external-abort",
                {"action": "write"},
                **{"class": "production"},
                external=True,
                state="APPLYING",
            ),
            auth_ref="grant-abort",
        )
        self.assertEqual(applying.state, "APPLYING")
        aborted = self.ledger.resolve_external(
            "external-abort", "ABORTED", auth_ref="grant-abort-resolution"
        )
        self.assertTrue(aborted.created)
        self.assertEqual(self.ledger.external_state("external-abort"), "ABORTED")
        self.assertEqual(self.ledger.integrity(), [])

    def test_request_dataclass_alias_and_parent_normalization(self) -> None:
        first = self.ledger.append(AppendRequest(
            op_id="dataclass-1",
            actor="actor-A",
            content=b"exact\x00bytes",
            class_="synthetic",
            device="device-A",
        ))
        second = self.ledger.append(AppendRequest(
            op_id="dataclass-2",
            actor="actor-A",
            content="text",
            parents=["governance:1", ("governance", 1)],
        ))
        self.assertEqual(first.event.content, b"exact\x00bytes")
        self.assertEqual(second.event.parents, ("governance:1", "governance:1"))
        self.assertEqual(self.ledger.integrity(), [])


if __name__ == "__main__":
    unittest.main()

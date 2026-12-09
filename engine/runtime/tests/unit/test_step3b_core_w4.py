#!/usr/bin/env python3
"""W4 persistent grant consumption and atomic ACTIVE commit tests."""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
import unittest
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

WORKSPACE = Path(__file__).resolve().parents[3]

from governance_auth.contracts import (  # noqa: E402
    AuthorizationError,
    AuthorizationRequest,
    ConsumeStatus,
    Grant,
    PersistentGrantStore,
    RiskLevel,
)
from governance_ledger import Ledger  # noqa: E402
from governance_replica.freeze import LedgerControlLedger  # noqa: E402
from governance_integration.contracts import (  # noqa: E402
    AuthorizationRequest as IntegrationRequest,
    ConsumeResult as IntegrationConsumeResult,
    Grant as IntegrationGrant,
    SwitchReceipt,
)
from governance_integration.grant_consumer import (  # noqa: E402
    GrantConsumerAdapter,
    RecoverySwitchAdapter,
)
from governance_recovery import RecoveryProtocol, read_active  # noqa: E402
from governance_recovery.markers import load_markers  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
PY_DIR = PATHS.get("toolkit_devices")


FIX_TMP = (
    WORKSPACE
    / "experiments"
    / "rigs"
    / "redesign-2026-12-05"
    / "fix-tmp"
    / "R14-hygiene"
    / "test_step3b_core_w4.py"
)


ACTORS = {
    "preparer": "alice",
    "approver": "bob",
    "switcher": "carol",
    "verifier": "dave",
    "closer": "erin",
}
NOW = datetime(2026, 12, 6, tzinfo=timezone.utc)


@dataclass(frozen=True)
class ControlRecord:
    control_ref: Any
    device_id: str
    operation_id: str
    attempt: int
    value: str


class Step3BCoreW4GrantStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        root = Path(
            os.environ.get(
                "SIH_LEDGER_HOME",
                str(FIX_TMP / "W4"),
            )
        )
        root.mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(prefix="core-w4-grant-", dir=root)
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "grants.sqlite"
        self.store = PersistentGrantStore(self.db, clock=lambda: NOW)
        self.addCleanup(self.store.close)

    def grant(self, **overrides: Any) -> Grant:
        values: dict[str, Any] = {
            "grant_ref": "grant-1",
            "work_order_id": "wo-1",
            "version": 1,
            "target": "target-1",
            "operation": "execute",
            "scope": "step3B-only",
            "expected_state_version": 0,
            "risk": RiskLevel.HIGH,
            "requester": "OpenCode",
            "expires_at": datetime(2099, 1, 1, tzinfo=timezone.utc),
            "provider_id": "provider-A",
            "provider_version": "4",
            "attempt": 1,
            "_consume": lambda operation_id: None,
            "_rollback": lambda operation_id: None,
        }
        values.update(overrides)
        return Grant(**values)

    def request(self, **overrides: Any) -> AuthorizationRequest:
        values: dict[str, Any] = {
            "work_order_id": "wo-1",
            "version": 1,
            "target": "target-1",
            "operation": "execute",
            "scope": "step3B-only",
            "expected_state_version": 0,
            "risk": RiskLevel.HIGH,
            "requester": "OpenCode",
            "expires_at": datetime(2099, 1, 1, tzinfo=timezone.utc),
            "operation_id": "op-1",
        }
        values.update(overrides)
        return AuthorizationRequest(**values)

    def shared_ledger_store(self) -> tuple[Ledger, PersistentGrantStore]:
        ledger_path = Path(self.tmp.name) / "ledger.sqlite"
        ledger = Ledger(ledger_path, writer_id="device-A", stream_id="stream-A")
        self.addCleanup(ledger.close)
        LedgerControlLedger(ledger)
        store = PersistentGrantStore(ledger=ledger, clock=lambda: NOW)
        self.addCleanup(store.close)
        return ledger, store

    def test_consume_is_persistent_exactly_once_across_reopen(self) -> None:
        grant = self.grant()
        request = self.request()
        first = self.store.consume(grant, request)
        self.assertTrue(first.consumed)
        self.assertEqual(first.status, ConsumeStatus.CONSUMED)
        self.store.close()

        reopened = PersistentGrantStore(self.db, clock=lambda: NOW)
        self.addCleanup(reopened.close)
        replay = reopened.consume(grant, request)
        self.assertEqual(replay, first)
        conn = reopened.connect_readonly()
        try:
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM grant_consumptions").fetchone()[0],
                1,
            )
        finally:
            conn.close()

    def test_same_key_different_request_fails_closed(self) -> None:
        grant = self.grant()
        self.store.consume(grant, self.request())
        with self.assertRaisesRegex(AuthorizationError, "key conflict"):
            self.store.consume(grant, self.request(executor="different-executor"))
        conn = self.store.connect_readonly()
        try:
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM grant_consumptions").fetchone()[0],
                1,
            )
        finally:
            conn.close()

    def test_same_key_different_grant_bytes_fails_closed(self) -> None:
        grant = self.grant()
        request = self.request()
        changed = replace(grant, provider_id="provider-B")
        self.store.consume(grant, request)
        with self.assertRaisesRegex(AuthorizationError, "key conflict"):
            self.store.consume(changed, request)
        with self.assertRaisesRegex(AuthorizationError, "key conflict"):
            self.store.rollback(changed, request, attempt=1)
        conn = self.store.connect_readonly()
        try:
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM grant_consumptions").fetchone()[0],
                1,
            )
        finally:
            conn.close()

    def test_second_operation_for_one_grant_is_replay_without_new_row(self) -> None:
        self.store.consume(self.grant(), self.request())
        second = self.store.consume(self.grant(), self.request(operation_id="op-2"))
        self.assertFalse(second.consumed)
        self.assertEqual(second.status, ConsumeStatus.REPLAY)
        self.assertEqual(second.reason, "ALREADY_CONSUMED")
        conn = self.store.connect_readonly()
        try:
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM grant_consumptions").fetchone()[0],
                1,
            )
        finally:
            conn.close()

    def test_expired_rejection_is_persisted_and_replayed(self) -> None:
        expired = self.grant(expires_at=datetime(2026, 1, 1, tzinfo=timezone.utc))
        request = self.request(expires_at=datetime(2026, 1, 1, tzinfo=timezone.utc))
        first = self.store.consume(expired, request)
        self.assertFalse(first.consumed)
        self.assertEqual((first.status, first.reason), (ConsumeStatus.REJECTED, "EXPIRED"))
        self.assertEqual(self.store.consume(expired, request), first)

    def test_rollback_is_durable_idempotent_and_attempt_bound(self) -> None:
        grant = self.grant()
        request = self.request()
        self.store.consume(grant, request)
        self.assertTrue(self.store.rollback(grant, request, attempt=1))
        self.assertTrue(self.store.rollback(grant, request, attempt=1))
        replay = self.store.consume(grant, request)
        self.assertFalse(replay.consumed)
        self.assertEqual((replay.status, replay.reason), (ConsumeStatus.REPLAY, "ROLLED_BACK"))
        with self.assertRaisesRegex(AuthorizationError, "attempt"):
            self.store.rollback(grant, request, attempt=2)

    def test_z4_controls_use_single_ledger_control_table(self) -> None:
        ledger, store = self.shared_ledger_store()
        with ledger.transaction() as outer_conn:
            with store.transaction() as inner_conn:
                self.assertIs(inner_conn, outer_conn)

        records = [
            ControlRecord(
                type("Ref", (), {"local_id": f"{kind}:op-1"})(),
                "device-A",
                "op-1",
                1,
                kind,
            )
            for kind in ("intent", "result", "compensation")
        ]
        store.append_intent(records[0])
        store.append_result(records[1])
        store.append_compensation(records[2])

        conn = ledger.connect_readonly()
        try:
            actions = [
                row["action"]
                for row in conn.execute(
                    "SELECT action FROM ledger_control "
                    "WHERE action LIKE 'authorization.consume.%' ORDER BY control_seq"
                )
            ]
            self.assertEqual(
                actions,
                [
                    "authorization.consume.intent",
                    "authorization.consume.result",
                    "authorization.consume.compensation",
                ],
            )
            tables = {
                row["name"]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
            self.assertNotIn("grant_controls", tables)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM events").fetchone()[0], 0)
        finally:
            conn.close()

    def test_result_authorization_and_business_share_ledger_transaction(self) -> None:
        ledger, store = self.shared_ledger_store()
        intent = ControlRecord(
            type("Ref", (), {"local_id": "intent:op-1"})(),
            "device-A",
            "op-1",
            1,
            "intent",
        )
        result = ControlRecord(
            type("Ref", (), {"local_id": "result:op-1"})(),
            "device-A",
            "op-1",
            1,
            "result",
        )
        store.append_intent(intent)
        self.assertTrue(store.consume(self.grant(), self.request()).consumed)
        authorization = {
            "op_id": "op-1::authorization.consumed",
            "actor": "OpenCode",
            "content": b'{"kind":"authorization.consumed"}',
            "event_type": "authorization.consumed",
        }
        business = {
            "op_id": "biz-op-1",
            "actor": "OpenCode",
            "content": b"business",
            "event_type": "test.business",
        }

        with self.assertRaisesRegex(RuntimeError, "abort"):
            with ledger.transaction():
                store.append_result(result)
                ledger.append(authorization)
                ledger.append(business)
                raise RuntimeError("abort")

        conn = ledger.connect_readonly()
        try:
            self.assertEqual(
                conn.execute(
                    "SELECT COUNT(*) FROM ledger_control "
                    "WHERE action = 'authorization.consume.result'"
                ).fetchone()[0],
                0,
            )
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM events").fetchone()[0], 0)
        finally:
            conn.close()

        with ledger.transaction():
            store.append_result(result)
            ledger.append(authorization)
            ledger.append(business)

        conn = ledger.connect_readonly()
        try:
            self.assertEqual(
                conn.execute(
                    "SELECT COUNT(*) FROM ledger_control "
                    "WHERE action = 'authorization.consume.result'"
                ).fetchone()[0],
                1,
            )
            self.assertEqual(
                [row["op_id"] for row in conn.execute("SELECT op_id FROM events ORDER BY id")],
                ["op-1::authorization.consumed", "biz-op-1"],
            )
        finally:
            conn.close()

    def test_transaction_commits_consume_control_and_business_together(self) -> None:
        ledger, store = self.shared_ledger_store()
        grant = self.grant()
        request = self.request()
        intent = ControlRecord(
            type("Ref", (), {"local_id": "intent:op-1"})(),
            "device-A",
            "op-1",
            1,
            "intent",
        )
        result = ControlRecord(
            type("Ref", (), {"local_id": "result:op-1"})(),
            "device-A",
            "op-1",
            1,
            "result",
        )
        with store.transaction() as conn:
            store.append_intent(intent)
            self.assertTrue(store.consume(grant, request).consumed)
            store.append_result(result)
            conn.execute("CREATE TABLE business (op_id TEXT PRIMARY KEY)")
            conn.execute("INSERT INTO business VALUES ('op-1')")

        conn = store.connect_readonly()
        try:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM grant_consumptions").fetchone()[0], 1)
            self.assertEqual(store.control_count, 2)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM business").fetchone()[0], 1)
        finally:
            conn.close()

    def test_transaction_rolls_back_consume_control_and_business_together(self) -> None:
        ledger, store = self.shared_ledger_store()
        grant = self.grant()
        request = self.request()
        intent = ControlRecord(
            type("Ref", (), {"local_id": "intent:op-1"})(),
            "device-A",
            "op-1",
            1,
            "intent",
        )
        with self.assertRaisesRegex(RuntimeError, "abort"):
            with store.transaction() as conn:
                store.append_intent(intent)
                self.assertTrue(store.consume(grant, request).consumed)
                conn.execute("CREATE TABLE business (op_id TEXT PRIMARY KEY)")
                conn.execute("INSERT INTO business VALUES ('op-1')")
                raise RuntimeError("abort")

        conn = store.connect_readonly()
        try:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM grant_consumptions").fetchone()[0], 0)
            self.assertEqual(store.control_count, 0)
            self.assertEqual(
                conn.execute(
                    "SELECT COUNT(*) FROM sqlite_master WHERE type = 'table' AND name = 'business'"
                ).fetchone()[0],
                0,
            )
        finally:
            conn.close()

    def test_control_replay_is_idempotent_and_conflict_fails_closed(self) -> None:
        ledger, store = self.shared_ledger_store()
        record = ControlRecord(
            type("Ref", (), {"local_id": "intent:op-1"})(),
            "device-A",
            "op-1",
            1,
            "intent",
        )
        first = store.append_intent(record)
        replay = store.append_intent(record)
        self.assertEqual(first["reason_code"], "ok")
        self.assertEqual(replay["reason_code"], "idempotent_replay")
        self.assertEqual(replay["control_seq"], first["control_seq"])
        changed = ControlRecord(record.control_ref, record.device_id, record.operation_id, record.attempt, "changed")
        with self.assertRaisesRegex(AuthorizationError, "control key conflict"):
            store.append_intent(changed)
        self.assertEqual(store.control_count, 1)

    def test_b33_adapter_accepts_persistent_core_store(self) -> None:
        grant = IntegrationGrant(
            grant_ref="grant-int-1",
            work_order_id="wo-int-1",
            version=1,
            target="target-1",
            operation="execute",
            scope="step3B-only",
            expected_state_version=0,
            risk="high",
            requester="OpenCode",
            expires_at="2099-01-01T00:00:00Z",
            provider_id="provider-A",
            provider_version="4",
            attempt=1,
        )
        request = IntegrationRequest(
            work_order_id="wo-int-1",
            version=1,
            target="target-1",
            operation="execute",
            scope="step3B-only",
            expected_state_version=0,
            risk="high",
            requester="OpenCode",
            expires_at="2099-01-01T00:00:00Z",
            operation_id="op-int-1",
        )
        adapter = GrantConsumerAdapter(self.store)
        result = adapter.consume(grant, request)
        self.assertIsInstance(result, IntegrationConsumeResult)
        self.assertTrue(result.consumed)
        self.assertEqual(adapter.consume(grant, request), result)


class Step3BCoreW4RecoveryTests(unittest.TestCase):
    def setUp(self) -> None:
        root = Path(
            os.environ.get(
                "SIH_LEDGER_HOME",
                str(FIX_TMP / "W4"),
            )
        )
        root.mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(prefix="core-w4-recovery-", dir=root)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        source = self.root / "generations" / "g0"
        for relative in ("pages", "index", "locks", "markers"):
            (source / relative).mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(source / "main.db")
        conn.execute("CREATE TABLE governance (id INTEGER PRIMARY KEY, value TEXT)")
        conn.execute("INSERT INTO governance(value) VALUES ('kept')")
        conn.commit()
        conn.close()
        (source / "pages" / "p1.ndjson").write_text(
            json.dumps({"page_id": "p1", "parents": [], "value": "kept"}) + "\n",
            encoding="utf-8",
        )
        conn = sqlite3.connect(source / "index" / "index.db")
        conn.execute("CREATE TABLE projection (id INTEGER PRIMARY KEY)")
        conn.commit()
        conn.close()
        (source / "locks" / "lock.json").write_text(
            json.dumps({"state": "released", "holder": None}) + "\n", encoding="utf-8"
        )
        (source / "markers" / "old.ndjson").write_text(
            json.dumps({"seq": 1, "state": "OLD", "actor": "archive"}) + "\n",
            encoding="utf-8",
        )
        (self.root / "ACTIVE").write_text("generations/g0\n", encoding="utf-8")

    def advance_to_auth(self) -> RecoveryProtocol:
        protocol = RecoveryProtocol(self.root)
        self.assertTrue(
            protocol.begin(
                source_active="generations/g0", round_id="r1", actors=ACTORS
            ).ok
        )
        self.assertTrue(protocol.backup("r1").ok)
        self.assertTrue(protocol.stage("r1").ok)
        self.assertTrue(protocol.authorize_switch("r1", approvals=["bob"]).ok)
        return protocol

    def test_commit_active_maps_to_integration_switch_receipt(self) -> None:
        protocol = self.advance_to_auth()
        adapter = RecoverySwitchAdapter(protocol)
        receipt = adapter.commit_active(
            round_id="r1",
            gen_id="r1-candidate",
            source_active="generations/g0",
            target_active="generations/r1-candidate",
        )
        self.assertIsInstance(receipt, SwitchReceipt)
        self.assertTrue(receipt.committed)
        self.assertFalse(receipt.uncertain)
        self.assertEqual(receipt.active, "generations/r1-candidate")
        self.assertEqual(read_active(self.root), receipt.active)
        markers, errors = load_markers(self.root, "r1")
        self.assertFalse(errors)
        self.assertEqual(markers[-1]["state"], "SWITCH_COMMITTED")
        self.assertEqual(receipt.marker_head, markers[-1]["seq"])

    def test_switch_uses_same_atomic_commit_path(self) -> None:
        protocol = self.advance_to_auth()
        result = protocol.switch("r1")
        self.assertTrue(result.ok, result.reason)
        self.assertTrue(result.committed)
        self.assertFalse(result.uncertain)
        self.assertEqual(result.active, "generations/r1-candidate")

    def test_commit_active_binding_mismatch_does_not_change_active(self) -> None:
        protocol = self.advance_to_auth()
        result = protocol.commit_active(
            round_id="r1",
            gen_id="other-candidate",
            source_active="generations/g0",
            target_active="generations/r1-candidate",
        )
        self.assertFalse(result.ok)
        self.assertFalse(result.committed)
        self.assertEqual(read_active(self.root), "generations/g0")
        markers, errors = load_markers(self.root, "r1")
        self.assertFalse(errors)
        self.assertEqual(markers[-1]["state"], "HALTED")


if __name__ == "__main__":
    unittest.main()

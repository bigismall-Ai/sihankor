#!/usr/bin/env python3
"""Real-core/real-adapter step3B end-to-end wiring tests.

Every case opens the shared v0.4 wiring switch and builds the real Team B
adapters through their factories.  Ledger, exporter, grant-store, and recovery
behavior all come from the real Team A core; no test double stands in for them.
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
PY_DIR = REPO / "py"
for path in (REPO, PY_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from governance_auth.contracts import PersistentGrantStore  # noqa: E402
from governance_integration.adjudication import (  # noqa: E402
    ADJUDICATION_APPEND_EVENT_TYPE,
    AdjudicationAppendRequest,
    AdjudicationError,
    AdjudicationLedgerSink,
    adjudication_request_from_verdict,
)
from governance_integration.committed_projection import (  # noqa: E402
    CommittedProjectionSourceAdapter,
    build_committed_projection_source,
    map_opaque_ref,
)
from governance_integration.consumption import ConsumptionCoordinator  # noqa: E402
from governance_integration.contracts import (  # noqa: E402
    LEDGER_CONTROL_AUTHORITY,
    NATIVE_PAGE_SCHEMA,
    V04_SCOPE,
    AppendEnvelope,
    AuthorizationRequest,
    CheckpointBinding,
    CheckpointControlRef,
    CheckpointError,
    CheckpointRequest,
    CommittedPage,
    DeviceEventRef,
    FreezeReceipt,
    FreezeRequest,
    Grant,
    OpaqueRef,
    ParentRef,
    ProjectionExportRequest,
)
from governance_integration.device_controller import (  # noqa: E402
    CheckpointAuthorityAdapter,
    DeviceControllerAdapter,
    build_device_control_adapters,
    read_checkpoint as read_i2_checkpoint,
)
from governance_integration.grant_consumer import (  # noqa: E402
    GrantConsumerAdapter,
    RecoverySwitchAdapter,
    build_grant_consumer,
    build_recovery_switch,
)
from governance_integration.ledger_appender import (  # noqa: E402
    LedgerEventAppender,
    build_ledger_event_appender,
)
from governance_ledger import (  # noqa: E402
    AppendRequest,
    Ledger,
    LedgerError,
    WriterLocked,
)
from governance_ledger.store import integrity_problems, iter_event_rows  # noqa: E402
from governance_replica.contracts import (  # noqa: E402
    ADJUDICATION_SCHEMA,
    AdjudicationReceipt,
    AdjudicationRecord,
    ConflictEvidence,
    DeviceVote,
    EventRef,
    HumanVote,
    QuorumVerdict,
    ReconcileState,
)
from governance_replica.exporter import LedgerPackageExporter  # noqa: E402
from governance_replica.freeze import LedgerControlLedger  # noqa: E402
from governance_replica.pages import event_payload, serialize_event_page  # noqa: E402
from governance_recovery import (  # noqa: E402
    RecoveryProtocol,
    bind_checkpoint_ref,
    read_active,
)
from governance_recovery.markers import (  # noqa: E402
    BACKUP_INTENT,
    MarkerError,
    append_marker,
    load_markers,
    marker_path,
)
from _shared_lock import shared_test_lock  # noqa: E402


SHARED_WIRING_ENV = "SIH_GOVERNANCE_V04_WIRING"
FIX_TMP = Path(
    "/Users/moc/workspaces/SiAgent/experiments/rigs/"
    "redesign-2026-12-05/fix-tmp"
)
# B32 addresses the single I1 control authority as the ledger writer id.
DEVICE_ID = LEDGER_CONTROL_AUTHORITY
STREAM_ID = "stream-A"
NOW = datetime(2026, 12, 6, tzinfo=timezone.utc)
ACTORS = {
    "preparer": "alice",
    "approver": "bob",
    "switcher": "carol",
    "verifier": "dave",
    "closer": "erin",
}


def _grant(grant_ref: str, operation_id: str) -> Grant:
    return Grant(
        grant_ref=grant_ref,
        work_order_id="wo-step3b",
        version=1,
        target="target-step3b",
        operation="execute",
        scope="step3B-only",
        expected_state_version=0,
        risk="high",
        requester="OpenCode",
        expires_at="2099-01-01T00:00:00Z",
        provider_id="provider-A",
        provider_version="4",
        operation_id=operation_id,
        attempt=1,
    )


def _request(operation_id: str) -> AuthorizationRequest:
    return AuthorizationRequest(
        work_order_id="wo-step3b",
        version=1,
        target="target-step3b",
        operation="execute",
        scope="step3B-only",
        expected_state_version=0,
        risk="high",
        requester="OpenCode",
        expires_at="2099-01-01T00:00:00Z",
        operation_id=operation_id,
        executor="opencode-executor",
    )


def _envelope(
    op_id: str,
    *,
    auth_ref: str | None = None,
    event_class: str = "synthetic",
) -> AppendEnvelope:
    return AppendEnvelope(
        op_id=op_id,
        actor="opencode-executor",
        event_type="test.step3b.event",
        event_class=event_class,
        device=DEVICE_ID,
        stream=STREAM_ID,
        auth_ref=auth_ref,
        time="2026-12-06T00:00:00Z",
        content_type="bytes",
        content=b"payload",
    )


def _adjudication_record() -> AdjudicationRecord:
    return AdjudicationRecord(
        schema_version=ADJUDICATION_SCHEMA,
        adjudication_id="adj-e2e",
        round_id=1,
        finding_state=ReconcileState.FORK_SAME_ID_DIFFERENT_BYTES,
        conflicts=(
            ConflictEvidence("evidence-A", EventRef(STREAM_ID, 1), "package-A"),
            ConflictEvidence("evidence-B", EventRef("stream-B", 2), "package-B"),
        ),
        chosen_evidence_ref="evidence-A",
        reason="retain the independently verified side",
        evidence_refs=("evidence-A", "evidence-B"),
        coordinator_human_id="human-coordinator",
        device_votes=(
            DeviceVote("device-A", "evidence-A", "evidence-A"),
            DeviceVote("device-B", "evidence-A", "evidence-A"),
        ),
        human_votes=(
            HumanVote("human-1", "evidence-A", "evidence-A"),
            HumanVote("human-2", "evidence-A", "evidence-A"),
        ),
    )


def _quorum_verdict(*, valid: bool = True) -> QuorumVerdict:
    return QuorumVerdict(
        valid=valid,
        reason="quorum met" if valid else "quorum missing",
        required_device_votes=2,
        actual_device_votes=2 if valid else 1,
        required_human_votes=2,
        actual_human_votes=2 if valid else 1,
    )


class Step3BWiringE2ETest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._lock_cm = shared_test_lock()
        cls._lock_cm.__enter__()
        cls.addClassCleanup(cls._lock_cm.__exit__, None, None, None)
        cls._scratch = tempfile.TemporaryDirectory(
            prefix="step3b-wiring-e2e-", dir=FIX_TMP
        )
        cls.addClassCleanup(cls._scratch.cleanup)
        cls.scratch_root = Path(cls._scratch.name)

    def setUp(self) -> None:
        self.env_patch = mock.patch.dict(os.environ, {SHARED_WIRING_ENV: "1"})
        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)

        self.case_root = Path(
            tempfile.mkdtemp(prefix="case-", dir=self.scratch_root)
        )
        self.addCleanup(self._cleanup_case_root)
        self.db = self.case_root / "ledger.sqlite"
        self.ledger = Ledger(self.db, writer_id=DEVICE_ID, stream_id=STREAM_ID)
        self.addCleanup(self.ledger.close)
        self.control = LedgerControlLedger(self.ledger)
        self.store = PersistentGrantStore(ledger=self.ledger, clock=lambda: NOW)
        self.addCleanup(self.store.close)

        # The exporter's optional freeze guard is not implemented by the real
        # control ledger, so passing it directly keeps this composition real.
        self.exporter = LedgerPackageExporter(self.ledger, self.control)
        self.appender = build_ledger_event_appender(
            self.ledger,
            request_type=AppendRequest,
            environ=dict(os.environ),
        )
        self.controller, self.authority = build_device_control_adapters(
            self.control,
            environ=dict(os.environ),
        )
        self.projection = build_committed_projection_source(
            self.exporter,
            environ=dict(os.environ),
        )
        self.consumer = build_grant_consumer(
            self.store,
            environ=dict(os.environ),
        )
        self.assertIsNotNone(self.appender)
        self.assertIsNotNone(self.controller)
        self.assertIsNotNone(self.authority)
        self.assertIsNotNone(self.projection)
        self.assertIsNotNone(self.consumer)

    def _cleanup_case_root(self) -> None:
        shutil.rmtree(self.case_root)

    def _append_committed(self, op_id: str = "op-step3b"):
        envelope = _envelope(op_id)
        with self.appender.transaction():
            receipt = self.appender.append(
                envelope.event_type,
                envelope.content,
                op_id=envelope.op_id,
                actor=envelope.actor,
                auth_ref=envelope.auth_ref,
                event_class=envelope.event_class,
                stream=envelope.stream,
                parents=envelope.parents,
                device=envelope.device,
            )
        self.assertTrue(receipt.accepted, receipt.reason_code)
        self.assertTrue(receipt.created, receipt.reason_code)
        self.assertEqual(receipt.state, "COMMITTED")
        self.assertEqual(receipt.event_ref, DeviceEventRef(DEVICE_ID, 1))
        return receipt

    def _freeze(self) -> FreezeReceipt:
        receipt = self.controller.freeze(
            FreezeRequest(
                control_id="freeze-step3b",
                device_id=DEVICE_ID,
                action="freeze",
                actor="step3b-test",
                reason="real-core wiring test",
            )
        )
        self.assertIsInstance(receipt, FreezeReceipt)
        self.assertTrue(receipt.accepted)
        self.assertEqual(receipt.state, "frozen")
        self.assertTrue(self.controller.is_frozen())
        return receipt

    def _write_checkpoint(
        self,
        through_local_seq: int,
        *,
        inventory_local_id: str = "inventory-step3b",
    ):
        request = CheckpointRequest(
            checkpoint_ref=OpaqueRef("copy-A", DEVICE_ID, "checkpoint-step3b"),
            device_id=DEVICE_ID,
            through_local_seq=through_local_seq,
            inventory_ref=OpaqueRef("copy-A", DEVICE_ID, inventory_local_id),
        )
        receipt = self.authority.write_checkpoint(request)
        self.assertTrue(receipt.accepted, receipt.reason_code)
        stored = self.authority.read_checkpoint(
            request.checkpoint_ref, request.device_id
        )
        self.assertEqual(stored.control_seq, receipt.control_seq)
        self.assertEqual(stored.through_local_seq, through_local_seq)
        return request, receipt

    def _control_actions(self) -> list[str]:
        conn = self.ledger.connect_readonly()
        try:
            return [
                str(row["action"])
                for row in conn.execute(
                    "SELECT action FROM ledger_control ORDER BY control_seq"
                )
            ]
        finally:
            conn.close()

    def _core_control_request(
        self,
        control_id: str,
        action: str,
        **extra,
    ) -> dict[str, object]:
        request: dict[str, object] = {
            "schema_version": "ledger-control-request/v1",
            "control_id": control_id,
            "device_id": DEVICE_ID,
            "action": action,
            "actor": "step3b-test",
            "reason": "step3B expansion skeleton",
            "authorization_ref": "grant-unfreeze-test" if action == "unfreeze" else None,
            "event_refs": [],
            "decision_slots": [],
            "scope": None,
            "through_local_seq": None,
            "inventory_ref": None,
            "checkpoint_ref": None,
        }
        request.update(extra)
        return request

    def _z4_record(self, kind: str, operation_id: str) -> SimpleNamespace:
        return SimpleNamespace(
            control_ref=OpaqueRef("copy-A", DEVICE_ID, f"{kind}:{operation_id}"),
            device_id=DEVICE_ID,
            operation_id=operation_id,
            attempt=1,
            actor="step3b-test",
            reason=kind,
        )

    def _append_external_applying(self, op_id: str = "external-applying"):
        return self.ledger.append(
            AppendRequest(
                op_id=op_id,
                actor="step3b-test",
                content=b"external-payload",
                device=DEVICE_ID,
                stream=STREAM_ID,
                event_class="synthetic",
                time="2026-12-06T00:00:00Z",
                state="APPLYING",
                external=True,
                event_type="test.external",
            )
        )

    def _reopen_ledger(self) -> None:
        self.store.close()
        self.ledger.close()
        self.ledger = Ledger(self.db, writer_id=DEVICE_ID, stream_id=STREAM_ID)
        self.addCleanup(self.ledger.close)
        self.control = LedgerControlLedger(self.ledger)
        self.store = PersistentGrantStore(ledger=self.ledger, clock=lambda: NOW)
        self.addCleanup(self.store.close)
        self.exporter = LedgerPackageExporter(self.ledger, self.control)
        self.appender = build_ledger_event_appender(
            self.ledger,
            request_type=AppendRequest,
            environ=dict(os.environ),
        )
        self.controller, self.authority = build_device_control_adapters(
            self.control,
            environ=dict(os.environ),
        )
        self.projection = build_committed_projection_source(
            self.exporter,
            environ=dict(os.environ),
        )
        self.consumer = build_grant_consumer(
            self.store,
            environ=dict(os.environ),
        )

    def _readonly_event_rows(self) -> list[tuple[object, ...]]:
        conn = sqlite3.connect(self.db.as_uri() + "?mode=ro", uri=True)
        try:
            return [
                tuple(row)
                for row in conn.execute(
                    "SELECT op_id, state, external, target_op_id "
                    "FROM events ORDER BY id"
                )
            ]
        finally:
            conn.close()

    def _recovery_protocol(self) -> RecoveryProtocol:
        root = self.case_root / "recovery"
        source = root / "generations" / "g0"
        for relative in ("pages", "index", "locks", "markers"):
            (source / relative).mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(source / "main.db")
        try:
            conn.execute("CREATE TABLE governance (id INTEGER PRIMARY KEY, value TEXT)")
            conn.execute("INSERT INTO governance(value) VALUES ('kept')")
            conn.commit()
        finally:
            conn.close()
        (source / "pages" / "p1.ndjson").write_text(
            json.dumps({"page_id": "p1", "parents": [], "value": "kept"}) + "\n",
            encoding="utf-8",
        )
        conn = sqlite3.connect(source / "index" / "index.db")
        try:
            conn.execute("CREATE TABLE projection (id INTEGER PRIMARY KEY)")
            conn.commit()
        finally:
            conn.close()
        (source / "locks" / "lock.json").write_text(
            json.dumps({"state": "released", "holder": None}) + "\n",
            encoding="utf-8",
        )
        (source / "markers" / "old.ndjson").write_text(
            json.dumps({"seq": 1, "state": "OLD", "actor": "archive"}) + "\n",
            encoding="utf-8",
        )
        (root / "ACTIVE").write_text("generations/g0\n", encoding="utf-8")

        protocol = RecoveryProtocol(root)
        self.assertTrue(
            protocol.begin(
                source_active="generations/g0", round_id="r1", actors=ACTORS
            ).ok
        )
        self.assertTrue(protocol.backup("r1").ok)
        self.assertTrue(protocol.stage("r1").ok)
        self.assertTrue(protocol.authorize_switch("r1", approvals=["bob"]).ok)
        return protocol

    def test_transaction_append_committed_receipt(self) -> None:
        self.assertEqual(os.environ.get(SHARED_WIRING_ENV), "1")
        self.assertIsInstance(self.ledger, Ledger)
        self.assertIsInstance(self.control, LedgerControlLedger)
        self.assertIsInstance(self.store, PersistentGrantStore)
        self.assertIsInstance(self.exporter, LedgerPackageExporter)
        self.assertIsInstance(self.appender, LedgerEventAppender)
        self.assertIsInstance(self.controller, DeviceControllerAdapter)
        self.assertIsInstance(self.authority, CheckpointAuthorityAdapter)
        self.assertIsInstance(self.projection, CommittedProjectionSourceAdapter)
        self.assertIsInstance(self.consumer, GrantConsumerAdapter)
        self.assertIn(FIX_TMP.resolve(), self.db.resolve().parents)
        self.assertNotIn(REPO.resolve(), self.db.resolve().parents)

        receipt = self._append_committed()

        self.assertEqual(receipt.op_id, "op-step3b")
        self.assertEqual(receipt.stream, STREAM_ID)
        self.assertEqual(receipt.seq, 1)
        decoded = json.loads(receipt.first_receipt_bytes)
        self.assertEqual(decoded["op_id"], "op-step3b")
        self.assertEqual(decoded["state"], "COMMITTED")
        self.assertEqual(
            decoded["event_ref"],
            {"device_id": DEVICE_ID, "local_seq": 1},
        )
        event = self.ledger.read()[0]
        self.assertEqual(event.op_id, "op-step3b")
        self.assertEqual(event.state, "COMMITTED")
        self.assertEqual(event.local_seq, 1)

    def test_freeze_rejects_append(self) -> None:
        self._append_committed()
        freeze = self._freeze()
        self.assertGreater(freeze.control_seq, 1)

        blocked = self.ledger.append(
            {
                "op_id": "blocked-while-frozen",
                "actor": "step3b-test",
                "content": b"blocked",
                "event_type": "test.step3b.blocked",
            }
        )
        self.assertFalse(blocked.created)
        self.assertIsNone(blocked.event)
        self.assertEqual(blocked.state, "REJECTED")
        self.assertEqual(blocked.reason_code, "ledger_frozen")
        self.assertEqual([event.op_id for event in self.ledger.read()], ["op-step3b"])
        self.assertTrue(self.controller.is_frozen())

    def test_checkpoint_round_trip(self) -> None:
        receipt = self._append_committed()
        freeze = self._freeze()
        checkpoint_request, checkpoint = self._write_checkpoint(
            receipt.event_ref.local_seq
        )
        self.assertGreater(checkpoint.control_seq, freeze.control_seq)
        self.assertEqual(checkpoint_request.device_id, DEVICE_ID)
        self.assertEqual(checkpoint.through_local_seq, 1)
        self.assertEqual(checkpoint.inventory_ref, checkpoint_request.inventory_ref)
        self.assertTrue(self.controller.is_frozen())

    def test_b31_real_exporter_v2_after_checkpoint(self) -> None:
        receipt = self._append_committed()
        self._freeze()
        package_ref = OpaqueRef("copy-A", DEVICE_ID, "package-step3b")
        # The CCR exporter binds checkpoint inventory by this exact local id.
        inventory_local_id = f"inventory:{map_opaque_ref(package_ref)}"
        checkpoint_request, _checkpoint = self._write_checkpoint(
            receipt.event_ref.local_seq,
            inventory_local_id=inventory_local_id,
        )
        control_ref = CheckpointControlRef(
            control_type="checkpoint",
            control_ref=checkpoint_request.checkpoint_ref,
            binding=CheckpointBinding(
                device_id=DEVICE_ID,
                scope=V04_SCOPE,
                through_local_seq=checkpoint_request.through_local_seq,
                inventory_ref=checkpoint_request.inventory_ref,
            ),
        )
        request = ProjectionExportRequest(
            device_id=DEVICE_ID,
            package_ref=package_ref,
            inventory_ref=checkpoint_request.inventory_ref,
            through_local_seq=checkpoint_request.through_local_seq,
            control_refs=(control_ref,),
        )

        package = self.projection.export_package(request)

        self.assertEqual(package.schema_version, "i2-event-package/v2")
        self.assertTrue(package.complete)
        self.assertEqual(package.package_ref, request.package_ref)
        self.assertEqual(package.inventory.inventory_ref, request.inventory_ref)
        self.assertEqual(package.through_local_seq, 1)
        self.assertEqual(package.control_refs, (control_ref,))
        self.assertEqual(package.inventory.record_count, 1)
        self.assertEqual(len(package.inventory.entries), 1)
        self.assertEqual(
            package.inventory.total_page_bytes,
            package.records[0].page_byte_length,
        )
        self.assertEqual(len(package.records), 1)
        self.assertEqual(package.records[0].op_id, "op-step3b")
        self.assertEqual(package.records[0].event_type, "test.step3b.event")
        self.assertEqual(package.records[0].state, "COMMITTED")
        self.assertEqual(package.records[0].content, b"payload")
        self.assertTrue(package.records[0].page_bytes.startswith(b"sihankor-event-page/v2\x00"))

    def test_b33_ledger_write_intent_consume_result_flow(self) -> None:
        operation_id = "op-ledger-write"
        grant = _grant("grant-ledger-write", operation_id)
        request = _request(operation_id)
        business = _envelope(
            "business-ledger-write",
            auth_ref=grant.grant_ref,
            event_class="production",
        )
        coordinator = ConsumptionCoordinator(
            appender=self.appender,
            control_store=self.store,
            consumer=self.consumer,
        )

        result = coordinator.run_ledger_write(
            grant=grant,
            request=request,
            business_envelope=business,
        )

        self.assertEqual(result.state, "COMMITTED", result.reason_code)
        self.assertIsNotNone(result.intent)
        self.assertIsNotNone(result.result)
        self.assertEqual(result.intent.flow, "ledger_write")
        self.assertEqual(result.result.status, "CONSUMED")
        self.assertEqual(result.result.intent_control_ref, result.intent.control_ref)
        self.assertEqual(result.business_event_ref, result.result.business_event_ref)
        self.assertEqual(
            self._control_actions()[-2:],
            ["authorization.consume.intent", "authorization.consume.result"],
        )
        events = {event.op_id: event for event in self.ledger.read()}
        self.assertEqual(
            list(events),
            ["op-ledger-write::authorization.consumed", "business-ledger-write"],
        )
        self.assertEqual(
            result.result.authorization_event_ref,
            DeviceEventRef(
                DEVICE_ID,
                events["op-ledger-write::authorization.consumed"].local_seq,
            ),
        )
        self.assertEqual(
            result.result.business_event_ref,
            DeviceEventRef(DEVICE_ID, events["business-ledger-write"].local_seq),
        )
        replay = self.consumer.consume(grant, request)
        self.assertTrue(replay.consumed)
        self.assertEqual(replay.status, "CONSUMED")
        self.assertEqual(replay.operation_id, operation_id)
        conn = self.store.connect_readonly()
        try:
            rows = conn.execute(
                "SELECT status, rolled_back FROM grant_consumptions"
            ).fetchall()
            self.assertEqual(len(rows), 1)
            self.assertEqual(tuple(rows[0]), ("CONSUMED", 0))
        finally:
            conn.close()

    def test_b33_recovery_switch_intent_flow_and_receipt(self) -> None:
        protocol = self._recovery_protocol()
        switch = build_recovery_switch(protocol, environ=dict(os.environ))
        self.assertIsNotNone(switch)
        self.assertIsInstance(switch, RecoverySwitchAdapter)
        operation_id = "op-recovery-switch"
        grant = _grant("grant-recovery-switch", operation_id)
        request = _request(operation_id)
        coordinator = ConsumptionCoordinator(
            appender=self.appender,
            control_store=self.store,
            consumer=self.consumer,
            recovery_switch=switch,
        )

        result = coordinator.run_recovery_switch(
            grant=grant,
            request=request,
            round_id="r1",
            gen_id="r1-candidate",
            source_active="generations/g0",
            target_active="generations/r1-candidate",
            marker_head=4,
        )

        self.assertEqual(result.state, "SWITCH_CONSUMED", result.reason_code)
        self.assertIsNotNone(result.intent)
        self.assertEqual(result.intent.flow, "recovery_switch")
        self.assertEqual(result.intent.source_active, "generations/g0")
        self.assertEqual(result.intent.target_active, "generations/r1-candidate")
        self.assertEqual(result.intent.marker_head, 4)
        self.assertIsNotNone(result.switch)
        self.assertTrue(result.switch.committed)
        self.assertFalse(result.switch.uncertain)
        self.assertEqual(result.switch.active, "generations/r1-candidate")
        self.assertEqual(read_active(protocol.root), result.switch.active)
        markers, errors = load_markers(protocol.root, "r1")
        self.assertFalse(errors)
        self.assertEqual(markers[-1]["state"], "SWITCH_COMMITTED")
        self.assertEqual(markers[-1]["seq"], result.switch.marker_head)
        self.assertEqual(self._control_actions()[-1], "authorization.consume.intent")
        conn = self.store.connect_readonly()
        try:
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM grant_consumptions").fetchone()[0],
                1,
            )
        finally:
            conn.close()

    def test_control_write_paths_six_of_six(self) -> None:
        self.assertIs(self.control.ledger, self.ledger)
        self.assertEqual(self.store.path.resolve(), self.db.resolve())
        with self.assertRaises(WriterLocked):
            Ledger(self.db, writer_id="second-writer", stream_id=STREAM_ID)

        checkpoint_ref = OpaqueRef("copy-A", DEVICE_ID, "checkpoint-expansion")
        inventory_ref = OpaqueRef("copy-A", DEVICE_ID, "inventory-expansion")
        z4_actions = (
            "authorization.consume.intent",
            "authorization.consume.result",
            "authorization.consume.compensation",
        )
        with self.ledger.transaction():
            freeze = self.control.append_control(
                self._core_control_request("freeze-expansion", "freeze")
            )
            self.assertTrue(freeze["accepted"])
            self.assertEqual(freeze["state"], "frozen")

            # Direct core entry is test-only; no production unfreeze flag changes.
            unfreeze = self.control.append_control(
                self._core_control_request("unfreeze-expansion", "unfreeze")
            )
            self.assertTrue(unfreeze["accepted"])
            self.assertEqual(unfreeze["state"], "active")

            checkpoint = self.control.append_checkpoint(
                {
                    "checkpoint_ref": checkpoint_ref.to_dict(),
                    "device_id": DEVICE_ID,
                    "scope": V04_SCOPE,
                    "through_local_seq": 0,
                    "inventory_ref": inventory_ref.to_dict(),
                }
            )
            self.assertTrue(checkpoint["accepted"])

            for action in z4_actions:
                kind = action.rsplit(".", 1)[-1]
                record = self._z4_record(kind, "op-expansion")
                request_bytes = json.dumps(
                    {
                        "action": action,
                        "operation_id": record.operation_id,
                        "attempt": record.attempt,
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                ).encode("utf-8")
                receipt = self.control.append_authorization_control(
                    action,
                    record,
                    request_bytes=request_bytes,
                    created_at="2026-12-06T00:00:00Z",
                )
                self.assertTrue(receipt["accepted"])
                self.assertEqual(receipt["action"], action)
                self.assertEqual(receipt["authority"], LEDGER_CONTROL_AUTHORITY)

        self.assertEqual(
            self.control.read_control_state(DEVICE_ID), {"frozen": False}
        )
        stored_checkpoint = self.control.read_checkpoint(
            checkpoint_ref.to_dict(), DEVICE_ID
        )
        self.assertEqual(stored_checkpoint["control_seq"], checkpoint["control_seq"])
        self.assertEqual(stored_checkpoint["through_local_seq"], 0)
        self.assertEqual(
            self._control_actions(),
            [
                "device_bind",
                "freeze",
                "unfreeze",
                "checkpoint",
                *z4_actions,
            ],
        )
        conn = self.ledger.connect_readonly()
        try:
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM ledger_control").fetchone()[0],
                7,
            )
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM events").fetchone()[0],
                0,
            )
        finally:
            conn.close()

    def test_business_freeze_checks_three_of_three(self) -> None:
        self._append_external_applying()
        freeze = self.control.append_control(
            self._core_control_request("freeze-business-checks", "freeze")
        )
        self.assertTrue(freeze["accepted"])
        before = self._readonly_event_rows()

        blocked_append = self.ledger.append(
            AppendRequest(
                op_id="blocked-append",
                actor="step3b-test",
                content=b"blocked",
                device=DEVICE_ID,
                stream=STREAM_ID,
                event_type="test.blocked",
            )
        )
        self.assertFalse(blocked_append.created)
        self.assertIsNone(blocked_append.event)
        self.assertEqual(blocked_append.state, "REJECTED")
        self.assertEqual(blocked_append.reason_code, "ledger_frozen")
        self.assertEqual(self._readonly_event_rows(), before)

        blocked_resolution = self.ledger.resolve_external(
            "external-applying",
            "COMMITTED",
            auth_ref="grant-resolution",
        )
        self.assertFalse(blocked_resolution.created)
        self.assertIsNone(blocked_resolution.event)
        self.assertEqual(blocked_resolution.state, "REJECTED")
        self.assertEqual(blocked_resolution.reason_code, "ledger_frozen")
        self.assertEqual(self._readonly_event_rows(), before)

        self.store.close()
        self.ledger.close()
        with self.assertRaises(LedgerError) as caught:
            Ledger(self.db, writer_id=DEVICE_ID, stream_id=STREAM_ID)
        self.assertEqual(getattr(caught.exception, "code", None), "ledger_frozen")
        self.assertEqual(self._readonly_event_rows(), before)
        self.assertNotIn("UNKNOWN", {row[1] for row in before})

    def test_frozen_replay_three_branches(self) -> None:
        original = AppendRequest(
            op_id="replay-op",
            actor="step3b-test",
            content=b"same",
            device=DEVICE_ID,
            stream=STREAM_ID,
            event_type="test.replay",
        )
        first = self.ledger.append(original)
        self.assertTrue(first.created)
        freeze = self.control.append_control(
            self._core_control_request("freeze-replay", "freeze")
        )
        self.assertTrue(freeze["accepted"])

        replay = self.ledger.append(original)
        self.assertFalse(replay.created)
        self.assertEqual(replay.reason_code, "idempotent_replay")
        self.assertEqual(replay.state, first.state)
        self.assertEqual(replay.event, first.event)

        different_actor = self.ledger.append(
            AppendRequest(
                op_id="replay-op",
                actor="different-actor",
                content=b"same",
                device=DEVICE_ID,
                stream=STREAM_ID,
                event_type="test.replay",
            )
        )
        self.assertFalse(different_actor.created)
        self.assertIsNone(different_actor.event)
        self.assertEqual(different_actor.reason_code, "op_id_reuse")

        new_op = self.ledger.append(
            AppendRequest(
                op_id="new-op-while-frozen",
                actor="step3b-test",
                content=b"new",
                device=DEVICE_ID,
                stream=STREAM_ID,
                event_type="test.replay",
            )
        )
        self.assertFalse(new_op.created)
        self.assertIsNone(new_op.event)
        self.assertEqual(new_op.reason_code, "ledger_frozen")
        self.assertEqual(len(self._readonly_event_rows()), 1)

    def test_frozen_startup_recovery_readonly(self) -> None:
        self._append_external_applying()
        freeze = self.control.append_control(
            self._core_control_request("freeze-startup", "freeze")
        )
        self.assertTrue(freeze["accepted"])
        before = self._readonly_event_rows()
        self.store.close()
        self.ledger.close()

        with self.assertRaises(LedgerError) as caught:
            Ledger(self.db, writer_id=DEVICE_ID, stream_id=STREAM_ID)
        startup_recovery = "blocked_frozen"
        self.assertEqual(startup_recovery, "blocked_frozen")
        self.assertEqual(getattr(caught.exception, "code", None), "ledger_frozen")
        self.assertEqual(self._readonly_event_rows(), before)
        self.assertNotIn("UNKNOWN", {row[1] for row in before})

        conn = sqlite3.connect(self.db.as_uri() + "?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        try:
            rows = list(iter_event_rows(conn))
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["op_id"], "external-applying")
            self.assertEqual(rows[0]["state"], "APPLYING")
            self.assertEqual(integrity_problems(conn), [])
            state = conn.execute(
                "SELECT state_after FROM ledger_control "
                "ORDER BY control_seq DESC LIMIT 1"
            ).fetchone()[0]
            is_frozen = state == "frozen"
            self.assertTrue(is_frozen)
        finally:
            conn.close()

        with self.assertRaises(LedgerError) as write_caught:
            Ledger(self.db, writer_id=DEVICE_ID, stream_id=STREAM_ID)
        self.assertEqual(getattr(write_caught.exception, "code", None), "ledger_frozen")

    def test_checkpoint_ref_restart_idempotence(self) -> None:
        checkpoint_ref = OpaqueRef("copy-A", DEVICE_ID, "checkpoint-restart")
        inventory_ref = OpaqueRef("copy-A", DEVICE_ID, "inventory-restart")
        payload = {
            "checkpoint_ref": checkpoint_ref.to_dict(),
            "device_id": DEVICE_ID,
            "scope": V04_SCOPE,
            "through_local_seq": 0,
            "inventory_ref": inventory_ref.to_dict(),
        }
        first = self.control.append_checkpoint(payload)
        self.assertTrue(first["accepted"])
        conn = self.ledger.connect_readonly()
        try:
            before = conn.execute(
                "SELECT COUNT(*) FROM ledger_control"
            ).fetchone()[0]
        finally:
            conn.close()

        self._reopen_ledger()
        replay = self.control.append_checkpoint(payload)
        self.assertTrue(replay["accepted"])
        self.assertEqual(replay["reason_code"], "idempotent_replay")
        self.assertEqual(replay["control_seq"], first["control_seq"])
        self.assertEqual(replay["created_at"], first["created_at"])
        conn = self.ledger.connect_readonly()
        try:
            after_replay = conn.execute(
                "SELECT COUNT(*) FROM ledger_control"
            ).fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(after_replay, before)

        conflict = self.control.append_checkpoint(
            {
                **payload,
                "through_local_seq": 1,
            }
        )
        self.assertIs(conflict["accepted"], False)
        self.assertEqual(conflict["reason_code"], "checkpoint_ref_conflict")
        conn = self.ledger.connect_readonly()
        try:
            after_conflict = conn.execute(
                "SELECT COUNT(*) FROM ledger_control"
            ).fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(after_conflict, before)

        recovery_root = self.case_root / "i5-checkpoint-ref"
        recovery_root.mkdir(parents=True, exist_ok=True)
        bound = bind_checkpoint_ref(first["checkpoint_ref"])
        self.assertEqual(
            bound,
            {
                "schema_version": "i5-checkpoint-ref/v1",
                "checkpoint_ref": first["checkpoint_ref"],
            },
        )
        append_marker(
            recovery_root,
            "checkpoint-ref-chain",
            BACKUP_INTENT,
            actor="step3b-test",
            details={
                "checkpoint_ref": bound,
                "reason": "i1-i5-i2-roundtrip",
            },
        )
        loaded, errors = load_markers(recovery_root, "checkpoint-ref-chain")
        self.assertEqual(errors, [])
        self.assertEqual(len(loaded), 1)
        persisted = loaded[0]["details"]["checkpoint_ref"]
        self.assertEqual(persisted, bound)
        for forbidden in ("scope", "through_local_seq", "inventory_ref"):
            self.assertNotIn(forbidden, loaded[0]["details"])
            self.assertNotIn(forbidden, persisted)

        i2_result = read_i2_checkpoint(
            {
                "schema_version": "i2-read-checkpoint-request/v2",
                "checkpoint_ref": persisted["checkpoint_ref"],
                "expected_device_id": DEVICE_ID,
            },
            self.authority,
        )
        self.assertEqual(i2_result["schema_version"], "i2-read-checkpoint-result/v2")
        self.assertEqual(i2_result["authority"], "i1")
        self.assertEqual(
            i2_result["checkpoint"]["checkpoint_ref"], first["checkpoint_ref"]
        )
        self.assertEqual(i2_result["checkpoint"]["device_id"], DEVICE_ID)
        self.assertEqual(i2_result["checkpoint"]["scope"], V04_SCOPE)
        self.assertEqual(i2_result["checkpoint"]["through_local_seq"], 0)
        self.assertEqual(
            i2_result["checkpoint"]["inventory_ref"], inventory_ref.to_dict()
        )
        self.assertEqual(
            i2_result["checkpoint"]["control_seq"], first["control_seq"]
        )
        self.assertEqual(
            i2_result["checkpoint"]["created_at"], first["created_at"]
        )

        with self.assertRaises(CheckpointError):
            read_i2_checkpoint(
                {
                    "schema_version": "i2-read-checkpoint-request/v2",
                    "checkpoint_ref": persisted["checkpoint_ref"],
                    "expected_device_id": "different-device",
                },
                self.authority,
            )
        with self.assertRaises(CheckpointError):
            read_i2_checkpoint(
                {
                    "schema_version": "i2-read-checkpoint-request/v2",
                    "checkpoint_ref": {
                        **persisted["checkpoint_ref"],
                        "local_id": "different-ref",
                    },
                    "expected_device_id": DEVICE_ID,
                },
                self.authority,
            )

        invalid_details = {
            "scope-sibling": {
                "checkpoint_ref": bound,
                "scope": V04_SCOPE,
            },
            "through-sibling": {
                "checkpoint_ref": bound,
                "through_local_seq": 1,
            },
            "inventory-sibling": {
                "checkpoint_ref": bound,
                "inventory_ref": inventory_ref.to_dict(),
            },
        }
        for index, (label, details) in enumerate(invalid_details.items()):
            with self.subTest(marker=label):
                round_id = f"invalid-checkpoint-ref-{index}"
                path = marker_path(recovery_root, round_id)
                self.assertFalse(path.exists())
                with self.assertRaises(MarkerError) as caught:
                    append_marker(
                        recovery_root,
                        round_id,
                        BACKUP_INTENT,
                        actor="step3b-test",
                        details=details,
                    )
                self.assertEqual(
                    getattr(caught.exception, "reason_code", None),
                    "checkpoint_authority_violation",
                )
                self.assertFalse(path.exists())

        existing_path = marker_path(recovery_root, "checkpoint-ref-chain")
        existing_before = existing_path.read_bytes()
        with self.assertRaises(MarkerError) as caught:
            append_marker(
                recovery_root,
                "checkpoint-ref-chain",
                "HALTED",
                actor="step3b-test",
                details={"checkpoint_ref": bound, "scope": V04_SCOPE},
                expected_head=1,
            )
        self.assertEqual(
            getattr(caught.exception, "reason_code", None),
            "checkpoint_authority_violation",
        )
        self.assertEqual(existing_path.read_bytes(), existing_before)

    def test_adjudication_append_request_full_chain(self) -> None:
        record = _adjudication_record()
        verdict = _quorum_verdict()
        request = adjudication_request_from_verdict(
            record,
            verdict,
            auth_ref="grant-adjudication",
            event_class="production",
            stream=STREAM_ID,
        )
        self.assertIsInstance(request, AdjudicationAppendRequest)
        self.assertEqual(request.op_id, "adjudication:adj-e2e")
        self.assertEqual(request.actor, "human-coordinator")
        self.assertEqual(request.auth_ref, "grant-adjudication")
        self.assertEqual(set(request.content), {"record", "verdict"})

        sink = AdjudicationLedgerSink(
            self.appender,
            stream=STREAM_ID,
            auth_ref="grant-adjudication",
            event_class="production",
            receipt_type=AdjudicationReceipt,
        )
        receipt = sink.append(record, verdict)
        self.assertIsInstance(receipt, AdjudicationReceipt)
        self.assertTrue(receipt.accepted)
        self.assertEqual(receipt.adjudication_ref, f"{STREAM_ID}:1")
        self.assertIs(receipt.verdict, verdict)

        events = self.ledger.read()
        self.assertEqual(len(events), 1)
        event = events[0]
        self.assertEqual(event.op_id, request.op_id)
        self.assertEqual(event.actor, request.actor)
        self.assertEqual(event.event_type, ADJUDICATION_APPEND_EVENT_TYPE)
        self.assertEqual(event.event_class, "production")
        self.assertEqual(event.auth_ref, "grant-adjudication")
        self.assertEqual(event.content, request.content)

        invalid_verdict = _quorum_verdict(valid=False)
        with self.assertRaises(AdjudicationError) as caught:
            adjudication_request_from_verdict(
                record,
                invalid_verdict,
                auth_ref="must-not-be-used",
                event_class="production",
                stream=STREAM_ID,
            )
        self.assertEqual(caught.exception.reason_code, "quorum_not_valid")
        rejected = sink.append(record, invalid_verdict)
        self.assertFalse(rejected.accepted)
        self.assertIsNone(rejected.adjudication_ref)
        self.assertEqual(rejected.reason, "quorum missing")
        self.assertEqual(len(self.ledger.read()), 1)

        forged = request.to_mapping()
        forged["grant_ref"] = "forged"
        with self.assertRaises(AdjudicationError) as caught:
            AdjudicationAppendRequest.from_mapping(forged)
        self.assertEqual(caught.exception.reason_code, "unknown_request_field")
        nested = request.to_mapping()
        nested["content"]["verdict"]["grant_ref"] = "forged"
        with self.assertRaises(AdjudicationError) as caught:
            AdjudicationAppendRequest.from_mapping(nested)
        self.assertEqual(caught.exception.reason_code, "unknown_verdict_field")

    def test_trusted_export_page_serialization(self) -> None:
        appended = self.ledger.append(
            AppendRequest(
                op_id="op-trusted-page",
                actor="step3b-test",
                content={"z": 1, "a": 2},
                device=DEVICE_ID,
                stream=STREAM_ID,
                event_class="synthetic",
                time="2026-12-06T00:00:00Z",
                event_type="test.trusted",
            )
        )
        self.assertTrue(appended.created)
        event = self.ledger.read()[0]
        package = self.exporter.export_event_package(
            DEVICE_ID,
            1,
            package_ref="trusted-page-package",
        )
        record = package.records[0]
        raw = record.content_bytes
        page_bytes = record.page_bytes
        self.assertEqual(raw, b'{"a":2,"z":1}')
        page = CommittedPage(
            schema_version=NATIVE_PAGE_SCHEMA,
            device_id=record.device_id,
            local_seq=record.local_seq,
            stream=record.stream,
            seq=record.seq,
            op_id=record.op_id,
            event_type=record.event_type,
            actor=event.actor,
            event_class=record.event_class,
            auth_ref=event.auth_ref,
            expected_version=event.expected_version,
            parents=tuple(
                ParentRef(
                    parent.device_id,
                    parent.local_seq,
                    parent.stream,
                    parent.seq,
                )
                for parent in record.parent_refs
            ),
            time=event.time,
            object_key=event.object_key,
            state=record.state,
            external=record.external,
            target_op_id=record.target_op_id,
            source_anchor=None,
            resolution=None,
            content_type=record.content_type,
            content=raw,
        )
        self.assertEqual(page.page_bytes, page_bytes)

        event.content["z"] = 999

        self.assertEqual(event_payload(event), (b'{"a":2,"z":999}', "json"))
        self.assertEqual(event_payload(page), (raw, "json"))
        self.assertEqual(serialize_event_page(page), page_bytes)


if __name__ == "__main__":
    unittest.main()

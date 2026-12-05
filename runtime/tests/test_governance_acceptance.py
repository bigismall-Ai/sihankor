#!/usr/bin/env python3
"""I4 real-ledger / real-filesystem independent acceptance tests.

All databases and evidence live in fresh temporary directories.  No production
path, fake ledger, fake evidence view, key, signature, or nonce is used.
"""
from __future__ import annotations

from dataclasses import replace
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "py"))

import governance_acceptance as acceptance_module  # noqa: E402
from governance_acceptance import evidence as evidence_module  # noqa: E402
from governance_acceptance import (  # noqa: E402
    ACCEPTANCE_STREAM,
    CONCLUSION_EVENT,
    REQUEST_EVENT,
    SCHEMA_VERSION,
    AcceptanceConclusion,
    AcceptanceError,
    AcceptanceNotReady,
    AcceptanceRequest,
    AcceptanceState,
    AcceptanceWorkflow,
    AuthorizationBinding,
    BuilderPermissionViolation,
    CheckResult,
    CheckStatus,
    CommandRecord,
    ContractViolation,
    CopyReconciliation,
    DecisionStatus,
    DuplicateConclusionConflict,
    EvidenceFace,
    EvidenceKind,
    EvidenceMissing,
    EvidenceRef,
    EvidenceView,
    ExecutionBinding,
    ExecutionLight,
    IndependenceViolation,
    InvalidTransition,
    NonAllowAuthorizationBinding,
    Principal,
    QuarantineRecord,
    ReadOnlyViolation,
    ReconciliationStatus,
    Role,
    TerminalStateViolation,
    WorkflowState,
    current_workflow_state,
)
from governance_auth import (  # noqa: E402
    AuthorizationRequest as I3Request,
    Decision as I3Decision,
    ManualProvider,
    RiskLevel as I3RiskLevel,
    WorkOrder,
)
from governance_ledger import AppendRequest, Ledger  # noqa: E402


class GovernanceAcceptanceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="governance-acceptance-i4-")
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = self.base / "evidence"
        self.root.mkdir()
        self.db = self.base / "ledger.sqlite"
        self.ledger = Ledger(self.db, writer_id="acceptance-device", stream_id="governance")
        self.addCleanup(self.ledger.close)
        self.at = "2026-12-05T12:00:00+00:00"
        self.builder = Principal("builder-1", "acct-builder", "proc-builder", "dev-build")
        self.executor = Principal("executor-1", "acct-executor", "proc-executor", "dev-target")
        self.acceptor = Principal("acceptor-1", "acct-acceptor", "proc-acceptor", "dev-review")
        self.copies = ("copy-a", "copy-b")
        for copy in self.copies:
            (self.root / copy).mkdir()
        files = {
            EvidenceKind.AUTHORIZATION_RECORD: "authorization.json",
            EvidenceKind.EXECUTION_RECEIPT: "execution.json",
            EvidenceKind.COMMAND_RECORD: "command.json",
            EvidenceKind.STATE_OBSERVATION: "state.txt",
            EvidenceKind.COPY_MANIFEST: "manifest.txt",
            EvidenceKind.RECONCILIATION_REPORT: "reconciliation.txt",
        }
        self.refs: list[EvidenceRef] = []
        for copy in self.copies:
            for kind, name in files.items():
                path = self.root / copy / name
                path.write_bytes(f"{copy}:{kind.value}\n".encode())
                self.refs.append(EvidenceRef(
                    f"{copy}:{kind.value}", kind, f"{copy}/{name}", "custodian-1",
                    self.at, copy,
                ))
            for name in ("stdout.txt", "stderr.txt", "before.txt", "after.txt"):
                path = self.root / copy / name
                path.write_bytes(f"{copy}:{name}\n".encode())
                self.refs.append(EvidenceRef(
                    f"{copy}:output:{name}", EvidenceKind.COMMAND_OUTPUT,
                    f"{copy}/{name}", self.executor.principal_id, self.at, copy,
                ))
        self.face = EvidenceFace(
            "face-1", str(self.root), self.acceptor.account_id,
            self.acceptor.process_id, self.acceptor.device_id, self.copies, True,
        )
        self.view = EvidenceView(self.face)
        self._seal()
        self.view.assert_read_only()
        self.workflow = AcceptanceWorkflow(self.ledger, self.view, production_opt_in=True)

    def _seal(self) -> None:
        for directory, _, filenames in os.walk(self.root):
            for filename in filenames:
                (Path(directory) / filename).chmod(0o444)
        for directory, _, _ in os.walk(self.root, topdown=False):
            Path(directory).chmod(0o555)

    def tearDown(self) -> None:
        if self.root.exists():
            for directory, _, filenames in os.walk(self.root):
                os.chmod(directory, 0o755)
                for filename in filenames:
                    os.chmod(Path(directory) / filename, 0o644)
        self.tmp.cleanup()

    def _ref(self, kind: EvidenceKind, copy: str = "copy-a") -> EvidenceRef:
        return next(ref for ref in self.refs if ref.kind is kind and ref.copy_id == copy)

    def _request(self, *, request_id: str = "request-1",
                 prior_request_id: str | None = None) -> AcceptanceRequest:
        provider = ManualProvider(
            required_approvals=1,
            high_risk_approvals=2,
            clock=lambda: __import__("datetime").datetime.fromisoformat(self.at),
        )
        order = provider.create_work_order(
            "wo-1", 1, "scratch-target", "apply-test-change", "scratch-target",
            "state-1", I3RiskLevel.LOW, "2026-12-05T13:00:00+00:00", self.builder.principal_id,
        )
        provider.approve(order.work_order_id, principal="user", evidence_ref="approval-1")
        i3_request = I3Request.from_work_order(order, "operation-1", executor=self.executor.principal_id)
        decision = provider.authorize(i3_request)
        self.assertTrue(decision.allowed)
        consumed = decision.grant.consume("operation-1")
        self.assertTrue(consumed.consumed)
        binding = AuthorizationBinding.from_decision(
            decision, i3_request, executor_id=self.executor.principal_id,
        )
        return AcceptanceRequest(
            schema_version=SCHEMA_VERSION, request_id=request_id,
            work_order_id="wo-1", work_order_version=1, target="scratch-target",
            operation="apply-test-change", scope="scratch-target", expected_state_version="state-1",
            risk=I3RiskLevel.LOW, requester_id=self.builder.principal_id,
            builder=self.builder, executor=self.executor, submitted_at=self.at,
            evidence_face=self.face, evidence_refs=tuple(self.refs),
            required_check_ids=("checks-ok",), authorization=binding,
            execution=ExecutionBinding(
                "copy-a:execution_receipt", "operation-1", consumed.attempt,
                self.executor.principal_id, ExecutionLight.EXECUTED, self.at,
            ),
            prior_request_id=prior_request_id,
        )

    def _non_allow_request(self, status: DecisionStatus, *, request_id: str) -> AcceptanceRequest:
        base = self._request(request_id=request_id)
        provider = ManualProvider(clock=lambda: __import__("datetime").datetime.fromisoformat(self.at))
        order = provider.create_work_order(
            "wo-1", 1, "scratch-target", "apply-test-change", "scratch-target",
            "state-1", I3RiskLevel.LOW, "2026-12-05T13:00:00+00:00", self.builder.principal_id,
        )
        i3_request = I3Request.from_work_order(order, "operation-1", executor=self.executor.principal_id)
        decision = I3Decision(
            status=status.value,
            provider_id="manual", provider_version="test", reason=f"{status.value} fixture",
        )
        binding = NonAllowAuthorizationBinding.from_decision(
            decision, i3_request, decided_at=self.at,
        )
        execution = replace(base.execution, state=ExecutionLight.UNKNOWN)
        return replace(base, authorization=binding, execution=execution)

    def _payloads(self, request: AcceptanceRequest) -> dict[str, object]:
        command = CommandRecord(
            "command-1", ("python3", "-m", "unittest", "discover", "-s", "tests"),
            "/scratch", request.executor, self.at, self.at, 0,
            "copy-a:output:stdout.txt", "copy-a:output:stderr.txt",
            "copy-a:output:before.txt", "copy-a:output:after.txt",
        )
        check = CheckResult(
            "checks-ok", CheckStatus.PASS,
            ("copy-a:state_observation", "copy-a:command_record"), "fixture checks passed",
        )
        reconciliation = CopyReconciliation(
            "reconciliation-1", "copy-a:reconciliation_report", self.copies,
            ReconciliationStatus.MATCH, "reconciler-1", self.at,
        )
        return {"checks": (check,), "command_records": (command,),
                "reconciliations": (reconciliation,)}

    def _review(self, request: AcceptanceRequest | None = None) -> AcceptanceRequest:
        request = request or self._request()
        self.workflow.submit(request)
        self.workflow.start_review(request.request_id, "independent review", principal=self.acceptor)
        return request

    def _accept(self, request: AcceptanceRequest):
        return self.workflow.conclude(
            request.request_id, AcceptanceState.ACCEPTED, "all conditions passed",
            principal=self.acceptor, **self._payloads(request),
        )

    def test_imports_this_worktree(self) -> None:
        self.assertEqual(
            Path(acceptance_module.__file__).resolve(),
            REPO / "py" / "governance_acceptance" / "__init__.py",
        )

    def test_valid_acceptance_uses_real_ledger_and_persists(self) -> None:
        request = self._review()
        receipt = self._accept(request)
        self.assertEqual(receipt.seq, 4)
        self.assertEqual(self.workflow.workflow_state(request.request_id), WorkflowState.ACCEPTED)
        self.assertEqual(
            tuple(record.state for record in self.workflow.conclusions(request.request_id)),
            (AcceptanceState.PENDING, AcceptanceState.INDEPENDENT_REVIEW, AcceptanceState.ACCEPTED),
        )
        events = self.ledger.read(stream=ACCEPTANCE_STREAM)
        self.assertEqual(len(events), 4)
        self.assertEqual(events[0].content["event_type"], "acceptance.request")
        self.assertEqual(events[-1].content["payload"]["conclusion_id"], "request-1:accepted")
        self.assertEqual(tuple(event.event_class for event in events), ("production",) * 4)
        self.assertEqual(
            {event.auth_ref for event in events},
            {request.authorization.authorization_ref},
        )
        self.assertEqual(self.ledger.integrity(), [])
        self.assertEqual(self.workflow.get_request(request.request_id), request)
        lights = self.workflow.light_state(request.request_id)
        self.assertEqual(lights.lights, {"AUTHORIZED": True, "EXECUTED": True, "ACCEPTED": True})
        self.assertFalse(hasattr(lights, "GREEN"))
        self.assertFalse(hasattr(self.view, "write_bytes"))
        self.assertFalse(hasattr(self.view, "write_text"))
        self.assertEqual(
            self.view.read_bytes(self._ref(EvidenceKind.STATE_OBSERVATION)),
            b"copy-a:state_observation\n",
        )
        # The exact request and all conclusions survive a fresh I1 writer.
        self.ledger.close()
        self.ledger = Ledger(self.db, writer_id="acceptance-device-2", stream_id="governance")
        self.addCleanup(self.ledger.close)
        reopened = AcceptanceWorkflow(self.ledger, self.view)
        self.assertEqual(reopened.get_request(request.request_id), request)
        self.assertEqual(reopened.workflow_state(request.request_id), WorkflowState.ACCEPTED)
        recovered = reopened.recover(request.request_id, include_quarantine=True)
        self.assertEqual(recovered.lights, {"AUTHORIZED": True, "EXECUTED": True, "ACCEPTED": True})

    def test_builder_cannot_accept_or_start_review(self) -> None:
        request = self._request()
        self.workflow.submit(request)
        with self.assertRaises(IndependenceViolation):
            self.workflow.start_review(request.request_id, "builder overreach", principal=self.builder)
        with self.assertRaises(ContractViolation):
            AcceptanceConclusion(
                SCHEMA_VERSION, "forged", request.request_id, request.work_order_id, 1,
                "operation-1", 1, request.execution.execution_ref, request.builder,
                Role.BUILDER, AcceptanceState.ACCEPTED, "forged", self.at, self.face.face_id,
            )
        self.assertEqual(self.workflow.workflow_state(request.request_id), WorkflowState.SUBMITTED)

    def test_executor_cannot_self_accept(self) -> None:
        request = self._request()
        self.workflow.submit(request)
        with self.assertRaises(IndependenceViolation):
            self.workflow.start_review(request.request_id, "self acceptance", principal=self.executor)
        with self.assertRaises(IndependenceViolation):
            self.workflow.conclude(
                request.request_id, AcceptanceState.ACCEPTED, "self acceptance",
                principal=self.executor, **self._payloads(request),
            )

    def test_acceptor_requires_distinct_account_and_process(self) -> None:
        request = self._request()
        self.workflow.submit(request)
        same_account = Principal("acceptor-2", self.executor.account_id, "proc-other", "dev-other")
        same_process = Principal("acceptor-3", "acct-other", self.executor.process_id, "dev-other")
        for principal in (same_account, same_process):
            with self.subTest(principal=principal.principal_id):
                with self.assertRaises(IndependenceViolation):
                    self.workflow.start_review(request.request_id, "not independent", principal=principal)

    def test_missing_required_evidence_fails_closed(self) -> None:
        missing = EvidenceRef(
            "copy-a:missing", EvidenceKind.OTHER, "copy-a/missing.txt",
            "custodian-1", self.at, "copy-a",
        )
        request = self._request()
        request = replace(request, evidence_refs=request.evidence_refs + (missing,))
        self._review(request)
        with self.assertRaises(EvidenceMissing):
            self._accept(request)
        self.assertEqual(self.workflow.workflow_state(request.request_id), WorkflowState.INDEPENDENT_REVIEW)
        self.workflow.conclude(request.request_id, AcceptanceState.BLOCKED,
                               "missing evidence", principal=self.acceptor)
        self.assertEqual(self.workflow.workflow_state(request.request_id), WorkflowState.BLOCKED)

    def test_writable_file_and_directory_are_rejected(self) -> None:
        for relative in ("copy-a/state.txt", "copy-b"):
            with self.subTest(relative=relative):
                request = self._request(request_id=f"request-{relative.replace('/', '-')}")
                path = self.root / relative
                old_mode = path.stat().st_mode & 0o777
                path.chmod(0o644 if path.is_file() else 0o755)
                try:
                    self.workflow.submit(request)
                    self.workflow.start_review(request.request_id, "check modes", principal=self.acceptor)
                    with self.assertRaises(ReadOnlyViolation):
                        self._accept(request)
                finally:
                    path.chmod(old_mode)

    def test_non_allow_decision_uses_typed_binding_and_quarantine(self) -> None:
        for status in (DecisionStatus.DENY, DecisionStatus.UNKNOWN):
            with self.subTest(status=status):
                request = self._non_allow_request(status, request_id=f"request-{status.value}")
                self.assertIsInstance(request.authorization, NonAllowAuthorizationBinding)
                self.assertFalse(hasattr(request.authorization, "authorization_ref"))
                self._review(request)
                with self.assertRaises(AcceptanceNotReady):
                    self._accept(request)
                self.workflow.conclude(
                    request.request_id, AcceptanceState.BLOCKED,
                    f"{status.value} cannot be accepted", principal=self.acceptor,
                )
                events = tuple(
                    event for event in self.workflow.events()
                    if event.content.get("payload", {}).get("request_id") == request.request_id
                )
                self.assertEqual(
                    tuple(event.event_class for event in events),
                    ("synthetic", "synthetic", "synthetic", "quarantine"),
                )
                self.assertTrue(all(event.auth_ref is None for event in events))
                records = self.workflow.quarantine_records(request.request_id)
                self.assertEqual(len(records), 1)
                self.assertIsInstance(records[0], QuarantineRecord)
                lights = self.workflow.recover(request.request_id, include_quarantine=True)
                self.assertEqual(lights.lights, {"AUTHORIZED": False, "EXECUTED": False, "ACCEPTED": False})
                self.assertTrue(lights.blocked)
                self.assertEqual(lights.quarantine_refs, (records[0].event_ref,))

    def test_allow_binding_rejects_non_allow_status(self) -> None:
        base = self._request()
        with self.assertRaises(ContractViolation):
            replace(base.authorization, status=DecisionStatus.DENY)

    def test_execution_must_be_executed(self) -> None:
        base = self._request()
        request = replace(base, execution=replace(base.execution, state=ExecutionLight.FAILED))
        self._review(request)
        with self.assertRaises(AcceptanceNotReady):
            self._accept(request)

    def test_i3_binding_must_be_exact(self) -> None:
        with self.assertRaises(ContractViolation):
            replace(self._request(), target="different-target")
        request = self._request()
        changed = replace(request.authorization, operation="different-operation")
        with self.assertRaises(ContractViolation):
            replace(request, authorization=changed)

    def test_copy_divergence_blocks_acceptance(self) -> None:
        request = self._review()
        payloads = self._payloads(request)
        payloads["reconciliations"] = (replace(
            payloads["reconciliations"][0], status=ReconciliationStatus.DIVERGED,
            divergence_refs=("copy-b:copy_manifest",),
        ),)
        with self.assertRaises(AcceptanceNotReady):
            self.workflow.conclude(request.request_id, AcceptanceState.ACCEPTED,
                                   "diverged", principal=self.acceptor, **payloads)
        self.workflow.conclude(request.request_id, AcceptanceState.BLOCKED,
                               "copies diverged", principal=self.acceptor)

    def test_cannot_skip_independent_review(self) -> None:
        request = self._request()
        self.workflow.submit(request)
        with self.assertRaises(InvalidTransition):
            self._accept(request)
        self.assertEqual(len(self.workflow.conclusions(request.request_id)), 1)

    def test_duplicate_conclusion_same_content_is_idempotent(self) -> None:
        request = self._review()
        kwargs = dict(conclusion_id="stable-conclusion", created_at=self.at)
        first = self.workflow.conclude(
            request.request_id, AcceptanceState.ACCEPTED, "passed", principal=self.acceptor,
            **self._payloads(request), **kwargs,
        )
        before = self.workflow.conclusions(request.request_id)
        second = self.workflow.conclude(
            request.request_id, AcceptanceState.ACCEPTED, "passed", principal=self.acceptor,
            **self._payloads(request), **kwargs,
        )
        self.assertEqual(first, second)
        self.assertEqual(self.workflow.conclusions(request.request_id), before)
        with self.assertRaises(DuplicateConclusionConflict):
            self.workflow.conclude(
                request.request_id, AcceptanceState.ACCEPTED, "changed reason",
                principal=self.acceptor, **self._payloads(request), **kwargs,
            )
        self.assertEqual(self.workflow.conclusions(request.request_id), before)

    def test_terminal_state_cannot_be_rewritten(self) -> None:
        request = self._review()
        self._accept(request)
        before = self.workflow.conclusions(request.request_id)
        with self.assertRaises(TerminalStateViolation):
            self.workflow.conclude(
                request.request_id, AcceptanceState.REJECTED, "rewrite",
                principal=self.acceptor, conclusion_id="different-terminal",
            )
        with self.assertRaises(TerminalStateViolation):
            self.workflow.start_review(request.request_id, "reopen", principal=self.acceptor)
        self.assertEqual(self.workflow.conclusions(request.request_id), before)

    def test_reversal_requires_new_request_and_terminal_prior(self) -> None:
        request = self._review()
        self._accept(request)
        reversal = self._request(request_id="request-2", prior_request_id=request.request_id)
        self.workflow.submit(reversal)
        self.assertEqual(self.workflow.workflow_state(reversal.request_id), WorkflowState.SUBMITTED)
        with self.assertRaises(TerminalStateViolation):
            self.workflow.submit(self._request(request_id="request-3", prior_request_id="request-2"))

    def test_evidence_rejects_symlinks_and_parent_traversal(self) -> None:
        link = self.root / "copy-a" / "link.txt"
        (self.root / "copy-a").chmod(0o755)
        link.symlink_to(self.root / "copy-b" / "state.txt")
        with self.assertRaises(ReadOnlyViolation):
            self.view.assert_read_only()
        link.unlink()
        with self.assertRaises(ContractViolation):
            EvidenceRef("bad", EvidenceKind.OTHER, "../outside.txt", "p", self.at, "copy-a")
        with self.assertRaises(ContractViolation):
            EvidenceRef("bad", EvidenceKind.OTHER, "/etc/passwd", "p", self.at, "copy-a")

    def test_evidence_reads_normal_read_only_file(self) -> None:
        self.assertEqual(
            self.view.read_bytes(self._ref(EvidenceKind.STATE_OBSERVATION)),
            b"copy-a:state_observation\n",
        )

    def test_evidence_identity_uses_only_device_and_inode(self) -> None:
        info = (self.root / "copy-a" / "state.txt").stat()
        changed_atime = os.stat_result((
            info.st_mode, info.st_ino, info.st_dev, info.st_nlink,
            info.st_uid, info.st_gid, info.st_size,
            info.st_atime + 60, info.st_mtime, info.st_ctime,
        ))
        changed_inode = os.stat_result((
            info.st_mode, info.st_ino + 1, info.st_dev, info.st_nlink,
            info.st_uid, info.st_gid, info.st_size,
            info.st_atime, info.st_mtime, info.st_ctime,
        ))
        self.assertEqual(evidence_module._identity(info), (info.st_dev, info.st_ino))
        self.assertTrue(evidence_module._same_identity(info, changed_atime))
        self.assertFalse(evidence_module._same_identity(info, changed_inode))

    def test_evidence_reads_survive_repeated_atime_updates(self) -> None:
        ref = self._ref(EvidenceKind.STATE_OBSERVATION)
        path = self.root / ref.relative_path
        real_fdopen = os.fdopen
        updates = 0

        def updating_fdopen(fd, mode, closefd=False):
            stream = real_fdopen(fd, mode, closefd=closefd)

            class UpdateAtimeAfterRead:
                def __enter__(self):
                    return self

                def __exit__(self, exc_type, exc, traceback):
                    stream.close()
                    return False

                def read(self, *args, **kwargs):
                    nonlocal updates
                    data = stream.read(*args, **kwargs)
                    updates += 1
                    current = path.stat()
                    os.utime(path, ns=(updates * 1_000_000_000, current.st_mtime_ns))
                    return data

            return UpdateAtimeAfterRead()

        with mock.patch(
            "governance_acceptance.evidence.os.fdopen", side_effect=updating_fdopen,
        ):
            self.assertEqual(self.view.read_bytes(ref), b"copy-a:state_observation\n")
            self.assertEqual(self.view.read_bytes(ref), b"copy-a:state_observation\n")
        self.assertEqual(updates, 2)

    def test_evidence_rejects_file_identity_replacement_during_read(self) -> None:
        ref = self._ref(EvidenceKind.STATE_OBSERVATION)
        copy_a = self.root / "copy-a"
        target = copy_a / "state.txt"
        backup = copy_a / "state.txt.replacement-backup"
        original_identity = (target.stat().st_dev, target.stat().st_ino)
        real_fdopen = os.fdopen
        replaced = False

        def replacing_fdopen(fd, mode, closefd=False):
            stream = real_fdopen(fd, mode, closefd=closefd)

            class ReplaceOnRead:
                def __enter__(self):
                    return self

                def __exit__(self, exc_type, exc, traceback):
                    stream.close()
                    return False

                def read(self, *args, **kwargs):
                    nonlocal replaced
                    data = stream.read(*args, **kwargs)
                    if not replaced:
                        replaced = True
                        copy_a.chmod(0o755)
                        target.rename(backup)
                        target.write_bytes(data)
                        target.chmod(0o444)
                        copy_a.chmod(0o555)
                    return data

            return ReplaceOnRead()

        try:
            with mock.patch(
                "governance_acceptance.evidence.os.fdopen", side_effect=replacing_fdopen,
            ):
                with self.assertRaisesRegex(ReadOnlyViolation, "changed during read"):
                    self.view.read_bytes(ref)
            self.assertTrue(replaced)
            replacement = target.stat()
            self.assertNotEqual(
                (replacement.st_dev, replacement.st_ino), original_identity,
            )
        finally:
            copy_a.chmod(0o755)
            if target.exists():
                target.unlink()
            if backup.exists():
                backup.rename(target)
            copy_a.chmod(0o555)

    def test_evidence_rejects_symlink_root(self) -> None:
        link_root = self.base / "evidence-root-link"
        link_root.symlink_to(self.root, target_is_directory=True)
        view = EvidenceView(replace(self.face, root=str(link_root)))
        with self.assertRaises(ReadOnlyViolation):
            view.assert_read_only()
        with mock.patch.object(view, "assert_read_only"):
            with self.assertRaises(ReadOnlyViolation):
                view.read_bytes(self._ref(EvidenceKind.STATE_OBSERVATION))

    def test_evidence_rejects_symlink_intermediate_directory(self) -> None:
        copy_a = self.root / "copy-a"
        backup = self.root / "copy-a-backup"
        self.root.chmod(0o755)
        copy_a.rename(backup)
        copy_a.symlink_to(backup, target_is_directory=True)
        self.root.chmod(0o555)
        try:
            with self.assertRaises(ReadOnlyViolation):
                self.view.assert_read_only()
            with mock.patch.object(self.view, "assert_read_only"):
                with self.assertRaises(ReadOnlyViolation):
                    self.view.read_bytes(self._ref(EvidenceKind.STATE_OBSERVATION))
        finally:
            self.root.chmod(0o755)
            if copy_a.is_symlink():
                copy_a.unlink()
            if backup.exists():
                backup.rename(copy_a)
            self.root.chmod(0o555)

    def test_evidence_rejects_final_file_symlink(self) -> None:
        copy_a = self.root / "copy-a"
        target = copy_a / "state.txt"
        backup = copy_a / "state.txt.backup"
        copy_a.chmod(0o755)
        target.rename(backup)
        target.symlink_to(self.root / "copy-b" / "state.txt")
        copy_a.chmod(0o555)
        try:
            with self.assertRaises(ReadOnlyViolation):
                self.view.read_bytes(self._ref(EvidenceKind.STATE_OBSERVATION))
            with mock.patch.object(self.view, "assert_read_only"):
                with self.assertRaises(ReadOnlyViolation):
                    self.view.read_bytes(self._ref(EvidenceKind.STATE_OBSERVATION))
        finally:
            copy_a.chmod(0o755)
            if target.is_symlink():
                target.unlink()
            if backup.exists():
                backup.rename(target)
            copy_a.chmod(0o555)

    def test_evidence_rejects_ancestor_replacement_during_read(self) -> None:
        copy_a = self.root / "copy-a"
        backup = self.root / "copy-a-during-read"
        real_fdopen = os.fdopen
        replaced = False

        def replacing_fdopen(fd, mode, closefd=False):
            stream = real_fdopen(fd, mode, closefd=closefd)

            class ReplaceOnRead:
                def __enter__(self):
                    return self

                def __exit__(self, exc_type, exc, traceback):
                    stream.close()
                    return False

                def read(self, *args, **kwargs):
                    nonlocal replaced
                    if not replaced:
                        replaced = True
                        self_root.chmod(0o755)
                        copy_a.rename(backup)
                        copy_a.symlink_to(backup, target_is_directory=True)
                        self_root.chmod(0o555)
                    return stream.read(*args, **kwargs)

            return ReplaceOnRead()

        self_root = self.root
        try:
            with mock.patch(
                "governance_acceptance.evidence.os.fdopen", side_effect=replacing_fdopen,
            ):
                with self.assertRaisesRegex(ReadOnlyViolation, "symlink|changed"):
                    self.view.read_bytes(self._ref(EvidenceKind.STATE_OBSERVATION))
            self.assertTrue(replaced)
        finally:
            self.root.chmod(0o755)
            if copy_a.is_symlink():
                copy_a.unlink()
            if backup.exists():
                backup.rename(copy_a)
            self.root.chmod(0o555)

    def test_evidence_rejects_noncanonical_relative_paths(self) -> None:
        for relative in (
            "copy-a//state.txt", "copy-a/./state.txt", "copy-a/state.txt/",
            "../outside.txt", "/etc/passwd",
        ):
            with self.subTest(relative=relative):
                with self.assertRaises(ContractViolation):
                    EvidenceRef("bad", EvidenceKind.OTHER, relative, "p", self.at, "copy-a")

    def test_evidence_rejects_parent_traversal_in_root(self) -> None:
        view = EvidenceView(replace(self.face, root=str(self.root / ".." / "evidence")))
        with self.assertRaises(ContractViolation):
            view.assert_read_only()

    def test_review_and_submit_replays_are_idempotent(self) -> None:
        request = self._request()
        pending = self.workflow.submit(request)
        self.assertEqual(self.workflow.submit(request), pending)
        review = self.workflow.start_review(
            request.request_id, "reviewing", principal=self.acceptor, created_at=self.at,
        )
        self.assertEqual(self.workflow.start_review(
            request.request_id, "reviewing", principal=self.acceptor, created_at=self.at,
        ), review)
        with self.assertRaises(DuplicateConclusionConflict):
            self.workflow.start_review(
                request.request_id, "changed review", principal=self.acceptor, created_at=self.at,
            )

    def test_default_synthetic_acceptance_never_lights_production(self) -> None:
        workflow = AcceptanceWorkflow(self.ledger, self.view)
        request = self._request(request_id="request-synthetic")
        workflow.submit(request)
        workflow.start_review(request.request_id, "synthetic review", principal=self.acceptor)
        workflow.conclude(
            request.request_id, AcceptanceState.ACCEPTED, "synthetic pass",
            principal=self.acceptor, **self._payloads(request),
        )
        self.assertEqual(
            tuple(event.event_class for event in workflow.events()),
            ("synthetic",) * 4,
        )
        reopened = AcceptanceWorkflow(self.ledger, self.view)
        lights = reopened.recover(request.request_id, include_quarantine=True)
        self.assertEqual(lights.lights, {"AUTHORIZED": False, "EXECUTED": False, "ACCEPTED": False})

    def test_terminal_blocked_forces_all_production_lights_false(self) -> None:
        request = self._review()
        self.assertEqual(
            self.workflow.light_state(request.request_id).lights,
            {"AUTHORIZED": True, "EXECUTED": True, "ACCEPTED": False},
        )
        self.workflow.conclude(
            request.request_id, AcceptanceState.BLOCKED, "evidence failed",
            principal=self.acceptor,
        )
        lights = self.workflow.light_state(request.request_id)
        self.assertEqual(lights.lights, {"AUTHORIZED": False, "EXECUTED": False, "ACCEPTED": False})
        self.assertTrue(lights.blocked)
        self.assertEqual(self.workflow.quarantine_records(request.request_id)[0].reason, "evidence failed")

    def test_recovery_requires_explicit_quarantine(self) -> None:
        request = self._review()
        self.workflow.conclude(
            request.request_id, AcceptanceState.BLOCKED, "blocked fixture",
            principal=self.acceptor,
        )
        with self.assertRaises(ContractViolation):
            self.workflow.recover(request.request_id, include_quarantine=False)
        with self.assertRaises(ContractViolation):
            self.workflow.light_state(request.request_id, include_quarantine=False)
        self.assertTrue(
            self.workflow.recover_light_state(request.request_id, include_quarantine=True).blocked
        )

    def test_production_submit_preserves_external_unknown_global_gate(self) -> None:
        external = self.ledger.append(AppendRequest(
            "external-1", "executor-1", {"external": "fixture"},
            stream="governance", event_class="quarantine", external=True, state="APPLYING",
        ))
        self.assertIsNotNone(external.event)
        self.ledger.resolve_external("external-1", "UNKNOWN")
        request = self._request(request_id="request-unknown-gate")
        with self.assertRaises(AcceptanceError) as caught:
            self.workflow.submit(request)
        self.assertIn("external_unknown", str(caught.exception))
        self.assertEqual(self.workflow.requests(), ())
        self.assertEqual(self.workflow.conclusions(request.request_id), ())

    def test_request_and_pending_rollback_together_on_pending_conflict(self) -> None:
        request = self._request(request_id="request-atomic")
        pending_id = "request-atomic:builder:pending"
        self.ledger.append(AppendRequest(
            f"acceptance-conclusion:{pending_id}", "intruder", {"forged": True},
            stream=ACCEPTANCE_STREAM, event_class="synthetic",
        ))
        with self.assertRaises(DuplicateConclusionConflict):
            self.workflow.submit(request)
        self.assertEqual(self.workflow.requests(), ())
        self.assertEqual(len(self.workflow.events()), 1)

    def test_missing_pending_is_repaired_with_fixed_op_and_exact_parent(self) -> None:
        request = self._request(request_id="request-repair")
        request_result = self.ledger.append(AppendRequest(
            "acceptance-request:request-repair", request.builder.principal_id,
            {"event_type": REQUEST_EVENT, "payload": request.to_dict()},
            stream=ACCEPTANCE_STREAM, event_class="synthetic",
        ))
        self.assertIsNotNone(request_result.event)
        receipt = self.workflow.submit(request)
        self.assertEqual(receipt.record_id, "request-repair:builder:pending")
        pending_event = self.workflow.events()[-1]
        self.assertEqual(pending_event.op_id, "acceptance-conclusion:request-repair:builder:pending")
        self.assertEqual(
            pending_event.parents,
            (f"{request_result.event.stream}:{request_result.event.seq}",),
        )
        self.assertEqual(self.workflow.submit(request), receipt)

    def test_approver_cannot_accept_by_default(self) -> None:
        request = self._request()
        request = replace(
            request,
            authorization=replace(
                request.authorization,
                approved_by=request.authorization.approved_by + (self.acceptor.principal_id,),
            ),
        )
        self.workflow.submit(request)
        with self.assertRaises(IndependenceViolation):
            self.workflow.start_review(request.request_id, "approver overreach", principal=self.acceptor)

    def test_required_check_failure_blocks_acceptance(self) -> None:
        request = self._review()
        payloads = self._payloads(request)
        payloads["checks"] = (replace(payloads["checks"][0], status=CheckStatus.FAIL),)
        with self.assertRaises(AcceptanceNotReady):
            self.workflow.conclude(request.request_id, AcceptanceState.ACCEPTED,
                                   "failed check", principal=self.acceptor, **payloads)


if __name__ == "__main__":
    unittest.main()

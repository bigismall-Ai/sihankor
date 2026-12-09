"""Dedicated R2/R3 readiness regression probes.

These tests call the real readiness, resume-authorization, verification, and
projection state machines.  They use only temporary artifact roots and temporary
git repositories; they do not touch production storage or modify the consumer
implementation.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path


from governance_integration import (  # noqa: E402
    FINAL_WIRING_STATUS,
    PRODUCTION_UNFREEZE_ENABLED,
    RESUME_EVIDENCE_SCHEMA,
    OpaqueRef,
    ProjectionError,
    ProjectionExportRequest,
    RawEventRow,
    ResumeAuthorizationEvidence,
    V04Signoff,
    WriteAssertions,
    assess_readiness,
    assess_resume_authorization,
    project_committed,
    required_artifacts,
    run_callable_probe,
    verify_readiness,
)
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
PY_DIR = PATHS.get("toolkit_devices")


def _complete_root(root: Path) -> None:
    """Create a structurally complete synthetic readiness root."""

    for relative in required_artifacts():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.suffix == ".json":
            path.write_text("{}\n", encoding="utf-8")
        elif path.suffix == ".py":
            path.write_text("pass\n", encoding="utf-8")
        else:
            path.write_text("v0.4 artifact\n", encoding="utf-8")


def _signoff() -> V04Signoff:
    return V04Signoff(
        team_a=True,
        team_b=True,
        zcode=True,
        team_a_evidence="team-a-signoff",
        team_b_evidence="team-b-signoff",
        zcode_evidence="zcode-signoff",
    )


def _resume_evidence() -> ResumeAuthorizationEvidence:
    return ResumeAuthorizationEvidence(
        schema_version=RESUME_EVIDENCE_SCHEMA,
        acceptance_model="minimax-m3.1-flash",
        independent_acceptance=True,
        independent_closure=True,
        acceptance_ref="mcode-acceptance-1",
        closure_ref="mcode-closure-1",
        human_approval_ref="user-single-approval-1",
        window_ref="stop-write-window-1",
        scope_ref="production-scope-1",
        v1_v2_green=True,
        v04_signoff=True,
        production_sentinel=True,
        writer_lock=True,
        db_holder_clear=True,
        page_ledger=True,
        master_precheck=True,
    )


def _git_repo(root: Path) -> str:
    root.mkdir(parents=True, exist_ok=True)

    def git(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", *args],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
        )

    git("init", "-q")
    git("config", "user.email", "readiness-test@example.invalid")
    git("config", "user.name", "Readiness Test")
    (root / "tracked.txt").write_text("baseline\n", encoding="utf-8")
    git("add", "tracked.txt")
    git("commit", "-qm", "baseline")
    return git("rev-parse", "HEAD").stdout.strip()


def _projection_request() -> ProjectionExportRequest:
    return ProjectionExportRequest(
        device_id="device-A",
        package_ref=OpaqueRef("copy-A", "device-A", "package-1"),
        inventory_ref=OpaqueRef("copy-A", "device-A", "inventory-1"),
    )


def _raw_row(
    events_id: int,
    seq: int,
    op_id: str,
    *,
    state: str,
    external: bool = False,
    target_op_id: str | None = None,
    content: bytes = b"payload",
    content_type: str = "bytes",
) -> RawEventRow:
    return RawEventRow(
        events_id=events_id,
        stream="stream-A",
        seq=seq,
        op_id=op_id,
        actor="tester",
        device="device-A",
        auth_ref=None,
        expected_version=None,
        content=content,
        content_type=content_type,
        parents=(),
        event_class="synthetic",
        time="2026-12-05T00:00:00Z",
        object_key=None,
        state=state,
        external=external,
        target_op_id=target_op_id,
        event_type="test.event",
    )


def _unknown_rows(
    final_state: str,
    confirmation: str | None = None,
) -> tuple[RawEventRow, RawEventRow, RawEventRow]:
    original = _raw_row(20, 2, "external-1", state="APPLYING", external=True)
    unknown_payload = {
        "external_resolution": "UNKNOWN",
        "target_op_id": "external-1",
    }
    terminal_payload = {
        "external_resolution": final_state,
        "target_op_id": "external-1",
    }
    if confirmation is not None:
        terminal_payload["manual_confirmation"] = confirmation
    unknown = _raw_row(
        30,
        3,
        "external-1::external::UNKNOWN",
        state="UNKNOWN",
        target_op_id="external-1",
        content=json.dumps(unknown_payload).encode("utf-8"),
        content_type="json",
    )
    terminal = _raw_row(
        40,
        4,
        f"external-1::external::{final_state}",
        state=final_state,
        target_op_id="external-1",
        content=json.dumps(terminal_payload).encode("utf-8"),
        content_type="json",
    )
    return original, unknown, terminal


class ResumeAuthorizationR2Tests(unittest.TestCase):
    """R2 negatives must never emit RESUME_AUTHORIZED."""

    def test_r2_negative_cases_never_emit_resume_authorized(self) -> None:
        evidence = _resume_evidence()
        positive = assess_resume_authorization(evidence)
        self.assertTrue(positive["authorized"])
        self.assertEqual(positive["status"], "RESUME_AUTHORIZED")

        negatives: list[tuple[str, ResumeAuthorizationEvidence | None, str | None]] = [
            ("missing-evidence", None, None),
        ]
        for field in (
            "independent_acceptance",
            "independent_closure",
            "v1_v2_green",
            "v04_signoff",
            "production_sentinel",
            "writer_lock",
            "db_holder_clear",
            "page_ledger",
            "master_precheck",
        ):
            negatives.append((field, replace(evidence, **{field: False}), None))
        for field in (
            "acceptance_ref",
            "closure_ref",
            "human_approval_ref",
            "window_ref",
            "scope_ref",
        ):
            negatives.append((field, replace(evidence, **{field: ""}), None))
        negatives.append(("explicit-error", evidence, "forged-resume-evidence"))

        for name, candidate, error in negatives:
            with self.subTest(name=name):
                result = assess_resume_authorization(candidate, error=error)
                self.assertFalse(result["authorized"])
                self.assertEqual(result["status"], "RESUME_BLOCKED")
                self.assertNotEqual(result["status"], "RESUME_AUTHORIZED")
                self.assertTrue(result["missing"])

    def test_r2_resume_is_subordinate_to_blocked_readiness(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "artifacts"
            root.mkdir()
            repo = base / "repo"
            _git_repo(repo)

            report = verify_readiness(
                root,
                signoff=None,
                resume_evidence=_resume_evidence(),
                repo_root=repo,
            )

            self.assertFalse(report["ready"])
            self.assertFalse(report["resume_authorized"])
            self.assertEqual(report["resume_authorization"]["status"], "RESUME_BLOCKED")
            self.assertIn(
                "readiness:BLOCKED_PENDING_V04_SIGNOFF",
                report["resume_authorization"]["missing"],
            )
            self.assertEqual(report["commands"], [])
            self.assertTrue(report["independent_zero_write"]["zero_write"])


class UnknownHumanConfirmationTests(unittest.TestCase):
    """UNKNOWN external outcomes require a human confirmation reference."""

    def test_unknown_to_terminal_requires_manual_confirmation(self) -> None:
        for final_state in ("COMMITTED", "ABORTED"):
            for confirmation in (None, ""):
                with self.subTest(final_state=final_state, confirmation=confirmation):
                    with self.assertRaises(ProjectionError) as caught:
                        project_committed(
                            _unknown_rows(final_state, confirmation),
                            _projection_request(),
                        )
                    self.assertEqual(
                        caught.exception.reason_code,
                        "manual_confirmation_required",
                    )

    def test_unknown_with_confirmation_uses_real_projection_state_machine(self) -> None:
        committed = project_committed(
            _unknown_rows("COMMITTED", "user-approval-1"),
            _projection_request(),
        )
        self.assertEqual([record.op_id for record in committed.records], ["external-1"])

        aborted = project_committed(
            _unknown_rows("ABORTED", "user-approval-1"),
            _projection_request(),
        )
        self.assertEqual(aborted.records, ())

    def test_unknown_probe_records_zero_writes(self) -> None:
        zero_snapshot = lambda: {"business": 0, "controls": 0, "files": 0, "production": 0}
        negative = run_callable_probe(
            "r2-unknown-unconfirmed-negative",
            lambda: project_committed(_unknown_rows("COMMITTED"), _projection_request()),
            snapshot=zero_snapshot,
            expected_state="RAISED",
            expected_reason="manual_confirmation_required",
            write_assertions=WriteAssertions(),
        )
        self.assertTrue(negative.passed, negative.to_dict())
        self.assertEqual(negative.actual_write_assertions, WriteAssertions().to_dict())

        positive = run_callable_probe(
            "r2-unknown-confirmed-positive",
            lambda: project_committed(
                _unknown_rows("COMMITTED", "user-approval-1"),
                _projection_request(),
            ),
            snapshot=zero_snapshot,
            expected_state="COMMITTED",
            expected_reason="ok",
            write_assertions=WriteAssertions(),
        )
        self.assertTrue(positive.passed, positive.to_dict())
        self.assertEqual(positive.actual_write_assertions, WriteAssertions().to_dict())


class ReadinessBoundaryTests(unittest.TestCase):
    """Readiness stays fail-closed, zero-write, and production-disabled."""

    def test_production_unfreeze_remains_disabled(self) -> None:
        self.assertFalse(PRODUCTION_UNFREEZE_ENABLED)
        self.assertEqual(FINAL_WIRING_STATUS, "BLOCKED_PENDING_V04_SIGNOFF")

    def test_blocked_verification_is_zero_write_and_never_resumes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "artifacts"
            root.mkdir()
            repo = base / "repo"
            head = _git_repo(repo)
            tracked_before = (repo / "tracked.txt").read_bytes()

            report = verify_readiness(root, signoff=None, repo_root=repo)

            self.assertFalse(report["ready"])
            self.assertFalse(report["resume_authorized"])
            self.assertEqual(report["status"], FINAL_WIRING_STATUS)
            self.assertEqual(report["final_wiring_status"], FINAL_WIRING_STATUS)
            self.assertEqual(report["commands"], [])
            self.assertEqual(report["write_assertions"]["actual"], {})
            self.assertTrue(report["independent_zero_write"]["zero_write"])
            self.assertTrue(report["independent_zero_write"]["head_unchanged"])
            self.assertTrue(report["independent_zero_write"]["git_status_unchanged"])
            self.assertEqual(report["independent_zero_write"]["changed_files"], [])
            self.assertEqual(report["independent_zero_write"]["created_files"], [])
            self.assertEqual(report["independent_zero_write"]["deleted_files"], [])
            self.assertEqual(report["head"]["before"], head)
            self.assertEqual(report["head"]["after"], head)
            self.assertEqual((repo / "tracked.txt").read_bytes(), tracked_before)


class R3ArtifactStructureTests(unittest.TestCase):
    """R3 required artifact families fail closed on missing or malformed structure."""

    FAMILIES = (
        ("schema", "schemas/i2-event-page-v2.schema.json", "json"),
        ("golden", "golden-vectors.json", "json"),
        ("harness", "redtest-harness-v0.4.json", "json"),
        ("provider-contract", "provider-v0.4-contract.md", "text"),
        ("provider-golden", "provider-v0.4-golden.json", "json"),
        ("z7-manifest", "z7-target-manifest.json", "json"),
        ("z7-gate", "z7-five-layer-gate.py", "python"),
        ("selftest", "independent-golden/SELFTEST.json", "json"),
    )

    def test_r3_complete_structural_root_is_ready(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _complete_root(root)
            required = set(required_artifacts())
            for _, relative, _ in self.FAMILIES:
                self.assertIn(relative, required)

            report = assess_readiness(root, signoff=_signoff())
            self.assertTrue(report.ready)
            self.assertEqual(report.missing, ())
            self.assertEqual(report.invalid, ())

    def test_r3_artifact_families_fail_closed_when_missing_or_malformed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo = base / "repo"
            _git_repo(repo)

            for family, relative, kind in self.FAMILIES:
                for mode in ("missing", "malformed"):
                    with self.subTest(family=family, mode=mode):
                        root = base / f"{family}-{mode}"
                        _complete_root(root)
                        target = root / relative
                        if mode == "missing":
                            target.unlink()
                        elif kind == "json":
                            target.write_bytes(b"{")
                        elif kind == "python":
                            target.write_bytes(b"def broken(:\n")
                        else:
                            target.write_bytes(b"\xff")

                        assessed = assess_readiness(root, signoff=_signoff())
                        self.assertFalse(assessed.ready)
                        if mode == "missing":
                            self.assertIn(relative, assessed.missing)
                        else:
                            self.assertTrue(
                                any(item.startswith(f"{relative}:") for item in assessed.invalid),
                                assessed.invalid,
                            )

                        verified = verify_readiness(
                            root,
                            signoff=_signoff(),
                            repo_root=repo,
                        )
                        self.assertFalse(verified["ready"])
                        self.assertEqual(verified["commands"], [])
                        self.assertEqual(
                            verified["final_wiring_status"],
                            FINAL_WIRING_STATUS,
                        )
                        self.assertTrue(
                            verified["independent_zero_write"]["zero_write"],
                            verified["independent_zero_write"],
                        )
                        if mode == "missing":
                            self.assertIn(
                                relative,
                                verified["artifact_status"]["missing"],
                            )
                        else:
                            self.assertTrue(
                                any(
                                    item.startswith(f"{relative}:")
                                    for item in verified["artifact_status"]["invalid"]
                                ),
                                verified["artifact_status"]["invalid"],
                            )

    def test_r3_harness_schema_version_is_checked_by_public_entry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "artifacts"
            _complete_root(root)
            (root / "redtest-harness-v0.4.json").write_text(
                json.dumps({"schema_version": "wrong-harness-version"}) + "\n",
                encoding="utf-8",
            )
            repo = base / "repo"
            _git_repo(repo)

            report = verify_readiness(root, signoff=_signoff(), repo_root=repo)

            self.assertFalse(report["ready"])
            self.assertEqual(report["commands"], [])
            self.assertIn(
                "redtest-harness-v0.4.json:schema_version",
                report["artifact_status"]["invalid"],
            )
            self.assertTrue(report["independent_zero_write"]["zero_write"])


if __name__ == "__main__":
    unittest.main()

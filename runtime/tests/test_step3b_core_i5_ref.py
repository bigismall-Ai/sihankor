#!/usr/bin/env python3
"""A-R5: I5 stores only a schema-bound reference to an I1 checkpoint."""
from __future__ import annotations

import ast
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from jsonschema import Draft202012Validator

REPO = Path(__file__).resolve().parents[2]
WORKSPACE = Path(__file__).resolve().parents[3]
PY_DIR = REPO / "py"
for path in (REPO, PY_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
TEST_DIR = Path(__file__).resolve().parent
if str(TEST_DIR) not in sys.path:
    sys.path.insert(0, str(TEST_DIR))

from _shared_lock import shared_test_lock  # noqa: E402
import governance_recovery  # noqa: E402
from governance_ledger import Ledger  # noqa: E402
from governance_recovery.markers import (  # noqa: E402
    BACKUP_INTENT,
    MarkerError,
    append_marker,
    load_markers,
    marker_path,
)
from governance_replica.freeze import (  # noqa: E402
    CHECKPOINT_SCOPE,
    ControlLedgerError,
    LedgerControlLedger,
)


FIX_TMP = (
    WORKSPACE
    / "experiments"
    / "rigs"
    / "redesign-2026-12-05"
    / "fix-tmp"
    / "A-R5"
)
ISOLATED_ROOT = FIX_TMP / "test_step3b_core_i5_ref"
SCHEMA_PATH = (
    WORKSPACE
    / "experiments"
    / "rigs"
    / "redesign-2026-12-05"
    / "contract-rounds"
    / "artifacts"
    / "v0.4-candidate-r6"
    / "schemas"
    / "i5-checkpoint-ref-v1.schema.json"
)
SCHEMA_VERSION = "i5-checkpoint-ref/v1"
REASON_CODE = "checkpoint_authority_violation"


class Step3BCoreI5RefTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        for name in ("cases", "home", "tmp", "ledger-home"):
            (ISOLATED_ROOT / name).mkdir(parents=True, exist_ok=True)
        cls._env_patch = patch.dict(
            os.environ,
            {
                "SIH_LEDGER_DB": str(ISOLATED_ROOT / "ledger.sqlite"),
                "SIH_LEDGER_HOME": str(ISOLATED_ROOT / "ledger-home"),
                "HOME": str(ISOLATED_ROOT / "home"),
                "TMPDIR": str(ISOLATED_ROOT / "tmp"),
            },
        )
        cls._env_patch.start()
        cls.addClassCleanup(cls._env_patch.stop)
        cls._lock_cm = shared_test_lock()
        cls._lock_cm.__enter__()
        cls.addClassCleanup(cls._lock_cm.__exit__, None, None, None)
        cls.validator = Draft202012Validator(
            json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        )

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(
            prefix="case-", dir=ISOLATED_ROOT / "cases"
        )
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    @staticmethod
    def opaque_ref(local_id: str = "checkpoint-a-r5") -> dict[str, str]:
        return {
            "copy_id": "copy-A",
            "source_id": "device-A",
            "local_id": local_id,
        }

    @classmethod
    def bound_ref(
        cls, local_id: str = "checkpoint-a-r5"
    ) -> dict[str, object]:
        return {
            "schema_version": SCHEMA_VERSION,
            "checkpoint_ref": cls.opaque_ref(local_id),
        }

    def assert_authority_violation(self, operation) -> None:
        with self.assertRaises(Exception) as caught:
            operation()
        self.assertIsInstance(caught.exception, MarkerError)
        self.assertEqual(
            getattr(caught.exception, "reason_code", None), REASON_CODE
        )
        self.assertIn(REASON_CODE, str(caught.exception))

    def test_bind_checkpoint_ref_returns_exact_candidate_schema_object(self) -> None:
        raw = self.opaque_ref()
        bound = governance_recovery.bind_checkpoint_ref(raw)

        self.assertEqual(
            bound,
            {
                "schema_version": SCHEMA_VERSION,
                "checkpoint_ref": raw,
            },
        )
        self.validator.validate(bound)
        self.assertIsNot(bound["checkpoint_ref"], raw)

    def test_bind_checkpoint_ref_rejects_authority_fields_and_bad_refs(self) -> None:
        embedded_control = {
            "schema_version": "i1-checkpoint-control/v1",
            "checkpoint_ref": self.opaque_ref(),
            "device_id": "device-A",
            "scope": CHECKPOINT_SCOPE,
            "through_local_seq": 1,
            "inventory_ref": {
                "copy_id": "copy-A",
                "source_id": "device-A",
                "local_id": "inventory-a-r5",
            },
            "control_seq": 1,
            "created_at": "2026-12-06T00:00:00Z",
        }
        cases = {
            "scope": dict(self.opaque_ref(), scope=CHECKPOINT_SCOPE),
            "through": dict(self.opaque_ref(), through_local_seq=1),
            "inventory": dict(
                self.opaque_ref(),
                inventory_ref=embedded_control["inventory_ref"],
            ),
            "embedded-control": embedded_control,
            "missing-field": {
                "copy_id": "copy-A",
                "source_id": "device-A",
            },
            "unknown-field": dict(self.opaque_ref(), extra="forbidden"),
            "empty": dict(self.opaque_ref(), local_id=""),
            "too-long": dict(self.opaque_ref(), local_id="x" * 257),
            "control-character": dict(self.opaque_ref(), local_id="bad\nref"),
            "not-an-object": ["copy-A", "device-A", "checkpoint-a-r5"],
        }
        for label, value in cases.items():
            with self.subTest(case=label):
                self.assert_authority_violation(
                    lambda value=value: governance_recovery.bind_checkpoint_ref(
                        value
                    )
                )

    def test_marker_accepts_bound_ref_and_preserves_other_details(self) -> None:
        bound = governance_recovery.bind_checkpoint_ref(self.opaque_ref())
        marker = append_marker(
            self.root,
            "r1",
            BACKUP_INTENT,
            actor="tester",
            details={
                "checkpoint_ref": bound,
                "reason": "accepted-reference",
                "uncertain": False,
            },
        )

        loaded, errors = load_markers(self.root, "r1")
        self.assertEqual(errors, [])
        self.assertEqual(loaded, [marker])
        self.validator.validate(loaded[0]["details"]["checkpoint_ref"])
        self.assertEqual(loaded[0]["details"]["reason"], "accepted-reference")
        self.assertIs(loaded[0]["details"]["uncertain"], False)
        for forbidden in ("scope", "through_local_seq", "inventory_ref"):
            self.assertNotIn(forbidden, loaded[0]["details"])
            self.assertNotIn(forbidden, loaded[0]["details"]["checkpoint_ref"])

    def test_marker_rejects_invalid_checkpoint_details_with_zero_writes(self) -> None:
        embedded_control = {
            "schema_version": "i1-checkpoint-control/v1",
            "checkpoint_ref": self.opaque_ref(),
            "device_id": "device-A",
            "scope": CHECKPOINT_SCOPE,
            "through_local_seq": 1,
            "inventory_ref": {
                "copy_id": "copy-A",
                "source_id": "device-A",
                "local_id": "inventory-a-r5",
            },
            "control_seq": 1,
            "created_at": "2026-12-06T00:00:00Z",
        }
        cases = {
            "raw-ref": {"checkpoint_ref": self.opaque_ref()},
            "scope-sibling": {
                "checkpoint_ref": self.bound_ref(),
                "scope": CHECKPOINT_SCOPE,
            },
            "through-sibling": {
                "checkpoint_ref": self.bound_ref(),
                "through_local_seq": 1,
            },
            "inventory-sibling": {
                "checkpoint_ref": self.bound_ref(),
                "inventory_ref": embedded_control["inventory_ref"],
            },
            "embedded-control": {"checkpoint_ref": embedded_control},
            "expanded-bound-object": {
                "checkpoint_ref": dict(
                    self.bound_ref(), through_local_seq=1
                )
            },
        }
        for index, (label, details) in enumerate(cases.items()):
            with self.subTest(case=label):
                round_id = f"invalid-{index}"
                path = marker_path(self.root, round_id)
                self.assertFalse(path.exists())
                self.assert_authority_violation(
                    lambda details=details, round_id=round_id: append_marker(
                        self.root,
                        round_id,
                        BACKUP_INTENT,
                        actor="tester",
                        details=details,
                    )
                )
                self.assertFalse(path.exists())

        append_marker(
            self.root,
            "existing",
            BACKUP_INTENT,
            actor="tester",
            details={"reason": "keep-bytes"},
        )
        path = marker_path(self.root, "existing")
        before = path.read_bytes()
        self.assert_authority_violation(
            lambda: append_marker(
                self.root,
                "existing",
                "HALTED",
                actor="tester",
                details={"checkpoint_ref": self.opaque_ref()},
                expected_head=1,
            )
        )
        self.assertEqual(path.read_bytes(), before)

    def test_marker_without_checkpoint_details_is_unchanged(self) -> None:
        details = {
            "reason": "ordinary-marker",
            "uncertain": True,
            "note": {"values": [1, 2, 3]},
        }
        append_marker(
            self.root,
            "plain",
            BACKUP_INTENT,
            actor="tester",
            details=details,
        )

        loaded, errors = load_markers(self.root, "plain")
        self.assertEqual(errors, [])
        self.assertEqual(loaded[0]["details"], details)

    def test_load_markers_reports_checkpoint_authority_violation(self) -> None:
        path = marker_path(self.root, "invalid-existing")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(
                {
                    "format": "sihankor-recovery-marker-v1",
                    "seq": 1,
                    "round_id": "invalid-existing",
                    "previous": "IDLE",
                    "state": BACKUP_INTENT,
                    "actor": "tester",
                    "details": {"checkpoint_ref": self.opaque_ref()},
                },
                separators=(",", ":"),
            )
            + "\n",
            encoding="utf-8",
        )

        _loaded, errors = load_markers(self.root, "invalid-existing")
        self.assertTrue(
            any(REASON_CODE in error for error in errors), errors
        )

    def test_i5_ast_has_no_i1_checkpoint_read_write_or_imports(self) -> None:
        package = REPO / "py" / "governance_recovery"
        forbidden_calls = {
            "append_checkpoint",
            "read_checkpoint",
            "write_checkpoint",
            "append_control",
            "read_control_state",
        }
        forbidden_import_roots = {
            "governance_replica",
            "governance_integration",
            "governance_ledger",
            "ledgerdb",
            "page_ledger",
        }
        for path in package.glob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    if isinstance(node.func, ast.Attribute):
                        name = node.func.attr
                    elif isinstance(node.func, ast.Name):
                        name = node.func.id
                    else:
                        name = ""
                    self.assertNotIn(name, forbidden_calls, str(path))
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    if isinstance(node, ast.Import):
                        modules = [alias.name for alias in node.names]
                    elif node.module is not None:
                        modules = [node.module]
                    else:
                        modules = []
                    for module in modules:
                        self.assertNotIn(
                            module.split(".", 1)[0],
                            forbidden_import_roots,
                            str(path),
                        )

    def test_real_i1_checkpoint_marker_reload_roundtrip_and_mismatches(self) -> None:
        database = self.root / "ledger.sqlite"
        ledger = Ledger(database, writer_id="device-A", stream_id="stream-A")
        self.addCleanup(ledger.close)
        control = LedgerControlLedger(ledger)
        checkpoint = {
            "checkpoint_ref": self.opaque_ref("checkpoint-real-a-r5"),
            "device_id": "device-A",
            "scope": CHECKPOINT_SCOPE,
            "through_local_seq": 0,
            "inventory_ref": {
                "copy_id": "copy-A",
                "source_id": "device-A",
                "local_id": "inventory-real-a-r5",
            },
        }

        receipt = control.append_checkpoint(checkpoint)
        self.assertIs(receipt["accepted"], True, receipt)
        bound = governance_recovery.bind_checkpoint_ref(receipt["checkpoint_ref"])
        append_marker(
            self.root,
            "real-chain",
            BACKUP_INTENT,
            actor="tester",
            details={"checkpoint_ref": bound, "reason": "real-i1-roundtrip"},
        )

        loaded, errors = load_markers(self.root, "real-chain")
        self.assertEqual(errors, [])
        persisted = loaded[0]["details"]["checkpoint_ref"]
        self.validator.validate(persisted)
        self.assertEqual(persisted, bound)
        for forbidden in ("scope", "through_local_seq", "inventory_ref"):
            self.assertNotIn(forbidden, loaded[0]["details"])
            self.assertNotIn(forbidden, persisted)

        stored = control.read_checkpoint(persisted["checkpoint_ref"], "device-A")
        self.assertEqual(stored["checkpoint_ref"], receipt["checkpoint_ref"])
        self.assertEqual(stored["device_id"], "device-A")
        self.assertEqual(stored["scope"], CHECKPOINT_SCOPE)
        self.assertEqual(stored["through_local_seq"], 0)
        self.assertEqual(stored["inventory_ref"], checkpoint["inventory_ref"])
        self.assertEqual(stored["control_seq"], receipt["control_seq"])
        self.assertEqual(stored["created_at"], receipt["created_at"])

        with self.assertRaises(ControlLedgerError):
            control.read_checkpoint(persisted["checkpoint_ref"], "device-B")
        with self.assertRaises(ControlLedgerError):
            control.read_checkpoint(
                dict(persisted["checkpoint_ref"], local_id="different-ref"),
                "device-A",
            )


if __name__ == "__main__":
    unittest.main()

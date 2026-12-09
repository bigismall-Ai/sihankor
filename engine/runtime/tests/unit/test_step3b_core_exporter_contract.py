#!/usr/bin/env python3
"""CCR v0.4 §2.1/Z1 contract tests for the real core exporter."""
from __future__ import annotations

import inspect
import sys
import tempfile
import unittest
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[3]

from governance_ledger import Ledger  # noqa: E402
from governance_replica.exporter import (  # noqa: E402
    EVENT_PACKAGE_SCHEMA_V2,
    EventPackage,
    ExportError,
    LedgerPackageExporter,
    V2EventPackage,
    V2EventRecord,
)
from governance_replica.freeze import LedgerControlLedger  # noqa: E402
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
    / "test_step3b_core_exporter_contract.py"
    / "A-F2"
)


class CountingFreezer:
    def __init__(self) -> None:
        self.calls = 0

    def ensure_active(self) -> None:
        self.calls += 1


class Step3BCoreExporterContractTests(unittest.TestCase):
    def setUp(self) -> None:
        FIX_TMP.mkdir(parents=True, exist_ok=True)
        temporary = tempfile.TemporaryDirectory(
            prefix="step3b-core-contract-", dir=FIX_TMP
        )
        self.addCleanup(temporary.cleanup)
        self.ledger = Ledger(
            Path(temporary.name) / "ledger.sqlite",
            writer_id="device-A",
            stream_id="stream-A",
        )
        self.addCleanup(self.ledger.close)
        self.freezer = CountingFreezer()
        self.exporter = LedgerPackageExporter(self.ledger, self.freezer)

    def append_native(self, op_id: str = "native-1") -> None:
        result = self.ledger.append(
            {
                "op_id": op_id,
                "actor": "tester",
                "content": b"payload",
                "event_type": "test.native",
                "time": "2026-12-06T00:00:00Z",
            }
        )
        self.assertTrue(result.created, result.reason_code)

    def test_export_entry_signature_and_package_shape_match_ccr_2_1(self) -> None:
        self.append_native()

        signature = inspect.signature(self.exporter.export_event_package)
        self.assertEqual(
            list(signature.parameters),
            ["device_id", "through_local_seq", "package_ref"],
        )
        self.assertEqual(
            signature.parameters["package_ref"].kind,
            inspect.Parameter.KEYWORD_ONLY,
        )
        package = self.exporter.export_event_package(
            "device-A", 1, package_ref="package-1"
        )

        self.assertIsInstance(package, EventPackage)
        self.assertIsInstance(package, V2EventPackage)
        self.assertEqual(
            tuple(V2EventPackage.__dataclass_fields__),
            (
                "schema",
                "package_ref",
                "device_id",
                "scope",
                "inventory",
                "records",
                "control_refs",
                "complete",
            ),
        )
        self.assertEqual(package.schema, EVENT_PACKAGE_SCHEMA_V2)
        self.assertEqual(package.package_ref, "package-1")
        self.assertEqual(package.device_id, "device-A")
        self.assertEqual(package.scope, "effective_committed_projection_v1")
        self.assertTrue(package.complete)
        self.assertEqual(package.inventory.through_local_seq, 1)
        self.assertEqual(package.inventory.record_count, 1)
        self.assertEqual(len(package.records), 1)
        self.assertIsInstance(package.records[0], V2EventRecord)
        self.assertIn("content_bytes", V2EventRecord.__dataclass_fields__)
        self.assertIn("content_type", V2EventRecord.__dataclass_fields__)
        self.assertNotIn("content", V2EventRecord.__dataclass_fields__)
        self.assertEqual(package.records[0].content_bytes, b"payload")
        self.assertEqual(package.records[0].content_type, "bytes")
        self.assertEqual(self.freezer.calls, 2)

    def test_control_refs_are_read_from_the_real_control_ledger(self) -> None:
        control = LedgerControlLedger(self.ledger)
        self.append_native()
        checkpoint_ref = {
            "copy_id": "copy-A",
            "source_id": "device-A",
            "local_id": "checkpoint-1",
        }
        inventory_ref = {
            "copy_id": "copy-A",
            "source_id": "device-A",
            "local_id": "inventory:package-1",
        }
        receipt = control.append_checkpoint(
            {
                "checkpoint_ref": checkpoint_ref,
                "device_id": "device-A",
                "scope": "effective_committed_projection_v1",
                "through_local_seq": 1,
                "inventory_ref": inventory_ref,
            }
        )
        self.assertTrue(receipt["accepted"], receipt)

        package = self.exporter.export_event_package(
            "device-A", 1, package_ref="package-1"
        )

        self.assertEqual(len(package.control_refs), 1)
        self.assertEqual(
            package.control_refs[0],
            {
                "control_type": "checkpoint",
                "control_ref": checkpoint_ref,
                "binding": {
                    "device_id": "device-A",
                    "scope": "effective_committed_projection_v1",
                    "through_local_seq": 1,
                    "inventory_ref": inventory_ref,
                },
            },
        )

    def test_contract_entry_projects_committed_external_operations(self) -> None:
        original = self.ledger.append(
            {
                "op_id": "external-1",
                "actor": "tester",
                "content": b"external-payload",
                "event_type": "test.external",
                "external": True,
                "state": "APPLYING",
                "time": "2026-12-06T00:00:00Z",
            }
        )
        resolution = self.ledger.resolve_external(
            "external-1",
            "COMMITTED",
            auth_ref="grant-1",
            time="2026-12-06T00:00:01Z",
        )
        self.assertTrue(original.created and resolution.created)

        package = self.exporter.export_event_package(
            "device-A", 1, package_ref="projected-package"
        )

        self.assertEqual(len(package.records), 1)
        record = package.records[0]
        self.assertTrue(record.external)
        self.assertEqual(record.state, "COMMITTED")
        self.assertEqual(record.content_bytes, b"external-payload")
        self.assertEqual(record.page_schema, "i2-projected-event-page/v2")

    def test_empty_boundary_is_a_complete_empty_package(self) -> None:
        package = self.exporter.export_event_package(
            "device-A", 0, package_ref="empty-package"
        )

        self.assertEqual(package.schema, EVENT_PACKAGE_SCHEMA_V2)
        self.assertEqual(package.inventory.through_local_seq, 0)
        self.assertEqual(package.inventory.record_count, 0)
        self.assertEqual(package.inventory.total_page_bytes, 0)
        self.assertEqual(package.records, ())
        self.assertEqual(package.inventory.entries, ())
        self.assertEqual(package.control_refs, ())
        self.assertTrue(package.complete)

    def test_wrong_device_and_out_of_range_boundary_fail_closed(self) -> None:
        self.append_native()
        with self.assertRaises(ExportError) as wrong_device:
            self.exporter.export_event_package(
                "device-B", 1, package_ref="package-1"
            )
        self.assertEqual(wrong_device.exception.reason_code, "device_mismatch")

        with self.assertRaises(ExportError) as bad_boundary:
            self.exporter.export_event_package(
                "device-A", 2, package_ref="package-1"
            )
        self.assertEqual(bad_boundary.exception.reason_code, "through_local_seq_out_of_range")


if __name__ == "__main__":
    unittest.main()

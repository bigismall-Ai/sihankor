#!/usr/bin/env python3
"""Core-side W2 tests for v2 ledger package export and the retained v1 path."""
from __future__ import annotations

import json
import struct
import sys
import tempfile
import unittest
from dataclasses import dataclass, replace
from pathlib import Path
from types import SimpleNamespace

WORKSPACE = Path(__file__).resolve().parents[3]

from governance_ledger import Ledger  # noqa: E402
from governance_ledger.contracts import DEFAULT_EVENT_TYPE  # noqa: E402
from governance_replica.contracts import Checkpoint, EventPackage  # noqa: E402
from governance_replica.exporter import (  # noqa: E402
    EVENT_PACKAGE_SCHEMA_V2,
    ExportError,
    LedgerPackageExporter,
    V2EventPackage,
)
from governance_replica.page_v2 import (  # noqa: E402
    EVENT_PAGE_V2_MAGIC,
    EVENT_PAGE_V2_SCHEMA,
    HEADER_KEYS,
    PROJECTED_EVENT_PAGE_V2_MAGIC,
    PROJECTED_EVENT_PAGE_V2_SCHEMA,
    EventPageV2Contract,
    decode_event_page_v2,
)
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
    / "test_step3b_core_exporter.py"
    / "A-F2"
)


@dataclass(frozen=True)
class LegacyEvent:
    stream: str
    seq: int
    op_id: str
    actor: str
    device: str
    auth_ref: str | None
    expected_version: int | None
    content: object
    parents: tuple[str, ...]
    event_class: str
    time: str
    object_key: str | None = None
    state: str = "COMMITTED"
    external: bool = False
    target_op_id: str | None = None


@dataclass(frozen=True)
class V2Event:
    stream: str
    seq: int
    op_id: str
    actor: str
    device: str
    auth_ref: str | None
    expected_version: int | None
    content: object
    parents: tuple[str, ...]
    event_class: str
    time: str
    object_key: str | None
    state: str
    external: bool
    target_op_id: str | None
    event_type: str
    local_seq: int
    content_type: str | None = None


class FakeLedger:
    def __init__(self, events=(), *, writer_id: str = "device-A") -> None:
        self.writer_id = writer_id
        self.events = tuple(events)

    def read(self, *, stream: str | None = None, after_seq: int = 0):
        return tuple(
            event
            for event in self.events
            if (stream is None or event.stream == stream) and event.seq > after_seq
        )


class CountingFreezer:
    def __init__(self) -> None:
        self.calls = 0

    def ensure_active(self) -> None:
        self.calls += 1


def legacy_event(**overrides) -> LegacyEvent:
    values = {
        "stream": "stream-A",
        "seq": 1,
        "op_id": "op-legacy",
        "actor": "tester",
        "device": "device-A",
        "auth_ref": None,
        "expected_version": None,
        "content": {"value": 1},
        "parents": (),
        "event_class": "synthetic",
        "time": "2026-12-06T00:00:00Z",
    }
    values.update(overrides)
    return LegacyEvent(**values)


def v2_event(**overrides) -> V2Event:
    values = {
        "stream": "stream-A",
        "seq": 1,
        "op_id": "op-v2",
        "actor": "tester",
        "device": "device-A",
        "auth_ref": None,
        "expected_version": None,
        "content": {"value": 1},
        "parents": (),
        "event_class": "synthetic",
        "time": "2026-12-06T00:00:00Z",
        "object_key": None,
        "state": "COMMITTED",
        "external": False,
        "target_op_id": None,
        "event_type": "test.event",
        "local_seq": 1,
        "content_type": "json",
    }
    values.update(overrides)
    return V2Event(**values)


def decode_v2_page(page_bytes: bytes) -> tuple[dict, bytes]:
    if page_bytes.startswith(EVENT_PAGE_V2_MAGIC):
        magic = EVENT_PAGE_V2_MAGIC
    elif page_bytes.startswith(PROJECTED_EVENT_PAGE_V2_MAGIC):
        magic = PROJECTED_EVENT_PAGE_V2_MAGIC
    else:
        raise AssertionError("not a v2 event page")
    header_start = len(magic) + 8
    header_length = struct.unpack(">Q", page_bytes[len(magic):header_start])[0]
    header_end = header_start + header_length
    header = json.loads(page_bytes[header_start:header_end].decode("utf-8"))
    return header, page_bytes[header_end:]


class Step3BCoreExporterTests(unittest.TestCase):
    def exporter(self, events=(), *, writer_id: str = "device-A"):
        freezer = CountingFreezer()
        ledger = FakeLedger(events, writer_id=writer_id)
        return LedgerPackageExporter(ledger, freezer), freezer

    def real_ledger(self):
        FIX_TMP.mkdir(parents=True, exist_ok=True)
        temporary = tempfile.TemporaryDirectory(
            prefix="step3b-core-d2-", dir=FIX_TMP
        )
        self.addCleanup(temporary.cleanup)
        ledger = Ledger(
            Path(temporary.name) / "ledger.sqlite",
            writer_id="device-A",
            stream_id="stream-A",
        )
        self.addCleanup(ledger.close)
        return ledger

    def test_default_export_produces_v2_package_with_explicit_fields(self) -> None:
        parent = v2_event(
            op_id="parent",
            seq=1,
            local_seq=1,
            content=b"\x00parent",
            content_type="bytes",
        )
        child = v2_event(
            op_id="child",
            seq=2,
            local_seq=2,
            content="hello",
            content_type="text",
            parents=("stream-A:1",),
        )
        exporter, freezer = self.exporter((child, parent))

        package = exporter.export("package-1")

        self.assertIsInstance(package, V2EventPackage)
        self.assertEqual(package.schema_version, EVENT_PACKAGE_SCHEMA_V2)
        self.assertEqual(package.package_ref, "package-1")
        self.assertEqual(package.device_id, "device-A")
        self.assertEqual(package.through_local_seq, 2)
        self.assertEqual([record.local_seq for record in package.records], [1, 2])
        self.assertEqual([record.op_id for record in package.records], ["parent", "child"])
        self.assertEqual(package.records[1].event_type, "test.event")
        self.assertEqual(
            package.records[1].parent_refs[0].to_dict(),
            {
                "device_id": "device-A",
                "local_seq": 1,
                "stream": "stream-A",
                "seq": 1,
            },
        )
        self.assertEqual(package.inventory.record_count, 2)
        self.assertEqual(package.inventory.through_local_seq, 2)
        self.assertEqual(
            package.inventory.total_page_bytes,
            sum(record.page_byte_length for record in package.records),
        )
        self.assertEqual(freezer.calls, 2)

        header, payload = decode_v2_page(package.records[1].page_bytes)
        self.assertEqual(list(header), list(HEADER_KEYS))
        self.assertEqual(header["schema_version"], EVENT_PAGE_V2_SCHEMA)
        self.assertEqual(header["event_type"], "test.event")
        self.assertEqual(header["local_seq"], 2)
        self.assertEqual(header["parents"][0]["local_seq"], 1)
        self.assertEqual(payload, b"hello")

    def test_v2_page_bytes_pass_the_frozen_page_decoder(self) -> None:
        exporter, _freezer = self.exporter(
            (v2_event(content=b"\x00\xffpage", content_type="bytes"),)
        )
        package = exporter.export("decoder-package")
        contract_root = (
            REPO.parent
            / "experiments"
            / "rigs"
            / "redesign-2026-12-05"
            / "contract-rounds"
            / "artifacts"
        )
        contract = EventPageV2Contract.load(contract_root)

        page = decode_event_page_v2(package.records[0].page_bytes, contract)

        self.assertEqual(page.event_type, "test.event")
        self.assertEqual(page.local_seq, 1)
        self.assertEqual(page.payload_bytes, b"\x00\xffpage")

    def test_legacy_events_keep_stable_v1_read_path(self) -> None:
        exporter, _freezer = self.exporter((legacy_event(),))

        package = exporter.export("legacy-package")

        self.assertIsInstance(package, EventPackage)
        self.assertEqual(package.schema_version, "i2-event-package/v1")
        self.assertEqual(package.records[0].stream, "stream-A")
        self.assertEqual(package.records[0].seq, 1)
        self.assertEqual(package.records[0].device_id, "stream-A")
        self.assertEqual(package.records[0].local_seq, 1)
        self.assertTrue(package.records[0].page_bytes.startswith(b"sihankor-event-page/v1\x00"))

    def test_explicit_v1_maps_v2_events_without_dropping_legacy_shape(self) -> None:
        exporter, _freezer = self.exporter((v2_event(),))

        package = exporter.export("legacy-view", schema_version="v1")

        self.assertIsInstance(package, EventPackage)
        self.assertEqual(package.schema_version, "i2-event-package/v1")
        self.assertEqual((package.records[0].stream, package.records[0].seq), ("stream-A", 1))

    def test_real_ledger_explicit_event_type_exports_v2(self) -> None:
        FIX_TMP.mkdir(parents=True, exist_ok=True)
        temporary = tempfile.TemporaryDirectory(
            prefix="step3b-core-exporter-", dir=FIX_TMP
        )
        self.addCleanup(temporary.cleanup)
        ledger = Ledger(
            Path(temporary.name) / "ledger.sqlite",
            writer_id="device-A",
            stream_id="stream-A",
        )
        self.addCleanup(ledger.close)
        result = ledger.append(
            {
                "op_id": "real-v2",
                "actor": "tester",
                "device": "device-A",
                "stream": "stream-A",
                "time": "2026-12-06T00:00:00Z",
                "content": {"value": 1},
                "event_type": "test.real",
            }
        )
        self.assertTrue(result.created, result.reason_code)
        exporter = LedgerPackageExporter(ledger, CountingFreezer())

        package = exporter.export("real-package")

        self.assertIsInstance(package, V2EventPackage)
        self.assertEqual(package.records[0].event_type, "test.real")
        self.assertEqual(package.records[0].local_seq, 1)
        self.assertEqual(package.records[0].device_id, "device-A")

    def test_empty_default_export_is_v2(self) -> None:
        exporter, _freezer = self.exporter(())

        package = exporter.export("empty-package")

        self.assertIsInstance(package, V2EventPackage)
        self.assertEqual(package.through_local_seq, 0)
        self.assertEqual(package.records, ())
        self.assertEqual(package.inventory.entries, ())

    def test_mixed_and_partial_v2_metadata_fail_closed(self) -> None:
        exporter, _freezer = self.exporter((legacy_event(), v2_event(seq=2, local_seq=2)))
        with self.assertRaises(ExportError) as caught:
            exporter.export("mixed")
        self.assertEqual(caught.exception.reason_code, "mixed_event_schemas")

        values = vars(v2_event())
        values.pop("event_type")
        missing_type = SimpleNamespace(**values)
        exporter, _freezer = self.exporter((missing_type,))
        with self.assertRaises(ExportError) as caught:
            exporter.export("missing-type")
        self.assertEqual(caught.exception.reason_code, "event_type_required")

        values = vars(v2_event())
        values.pop("local_seq")
        missing_seq = SimpleNamespace(**values)
        exporter, _freezer = self.exporter((missing_seq,))
        with self.assertRaises(ExportError) as caught:
            exporter.export("missing-seq")
        self.assertEqual(caught.exception.reason_code, "local_seq_required")

    def test_explicit_v2_rejects_legacy_events_without_core_fields(self) -> None:
        exporter, _freezer = self.exporter((legacy_event(),))
        with self.assertRaises(ExportError) as caught:
            exporter.export("forced-v2", schema_version="v2")
        self.assertEqual(caught.exception.reason_code, "v2_fields_required")

    def test_explicit_v2_uses_the_core_stable_legacy_default_when_requested(self) -> None:
        exporter, _freezer = self.exporter(
            (v2_event(event_type=DEFAULT_EVENT_TYPE),)
        )

        package = exporter.export("forced-v2", schema_version="v2")

        self.assertIsInstance(package, V2EventPackage)
        self.assertEqual(package.records[0].event_type, DEFAULT_EVENT_TYPE)
        self.assertEqual(package.records[0].local_seq, 1)

    def test_v2_rejects_orphan_resolution_rows(self) -> None:
        exporter, _freezer = self.exporter(
            (replace(v2_event(), target_op_id="other"),)
        )
        with self.assertRaises(ExportError) as caught:
            exporter.export("blocked")
        self.assertEqual(caught.exception.reason_code, "orphan_resolution")

    def test_real_ledger_committed_external_exports_projected_page(self) -> None:
        ledger = self.real_ledger()
        original = ledger.append(
            {
                "op_id": "ext-committed",
                "actor": "tester",
                "content": {"value": 1},
                "event_type": "test.external",
                "external": True,
                "state": "APPLYING",
                "time": "2026-12-06T00:00:00Z",
            }
        )
        self.assertTrue(original.created, original.reason_code)
        resolution = ledger.resolve_external(
            "ext-committed",
            "COMMITTED",
            auth_ref="grant-1",
            actor="resolver",
            time="2026-12-06T00:00:01Z",
        )
        self.assertTrue(resolution.created, resolution.reason_code)
        exporter = LedgerPackageExporter(ledger, CountingFreezer())

        package = exporter.export("committed-package")

        self.assertIsInstance(package, V2EventPackage)
        self.assertEqual(len(package.records), 1)
        record = package.records[0]
        self.assertEqual(record.op_id, "ext-committed")
        self.assertEqual(record.local_seq, 1)
        self.assertEqual(record.state, "COMMITTED")
        self.assertTrue(record.external)
        self.assertEqual(record.page_schema, PROJECTED_EVENT_PAGE_V2_SCHEMA)
        self.assertEqual(record.content_bytes, b'{"value":1}')
        header, payload = decode_v2_page(record.page_bytes)
        self.assertEqual(header["schema_version"], PROJECTED_EVENT_PAGE_V2_SCHEMA)
        self.assertEqual(header["source_anchor"]["events_id"], original.event.events_id)
        self.assertNotEqual(
            header["source_anchor"]["events_id"], resolution.event.events_id
        )
        self.assertEqual(header["resolution"]["events_id"], resolution.event.events_id)
        self.assertEqual(header["resolution"]["op_id"], "ext-committed::external::COMMITTED")
        self.assertEqual(payload, record.content_bytes)
        self.assertEqual(package.inventory.record_count, 1)

    def test_real_ledger_aborted_external_is_excluded_without_consuming_local_seq(self) -> None:
        ledger = self.real_ledger()
        first = ledger.append(
            {
                "op_id": "native-before",
                "actor": "tester",
                "content": b"before",
                "event_type": "test.native",
                "time": "2026-12-06T00:00:00Z",
            }
        )
        aborted = ledger.append(
            {
                "op_id": "ext-aborted",
                "actor": "tester",
                "content": b"aborted",
                "event_type": "test.external",
                "external": True,
                "state": "APPLYING",
                "time": "2026-12-06T00:00:01Z",
            }
        )
        resolution = ledger.resolve_external(
            "ext-aborted",
            "ABORTED",
            auth_ref="grant-1",
            time="2026-12-06T00:00:02Z",
        )
        last = ledger.append(
            {
                "op_id": "native-after",
                "actor": "tester",
                "content": b"after",
                "event_type": "test.native",
                "time": "2026-12-06T00:00:03Z",
            }
        )
        self.assertTrue(first.created and aborted.created and resolution.created and last.created)
        exporter = LedgerPackageExporter(ledger, CountingFreezer())

        package = exporter.export("aborted-package")

        self.assertEqual([record.op_id for record in package.records], ["native-before", "native-after"])
        self.assertEqual([record.local_seq for record in package.records], [1, 2])
        self.assertTrue(all(not record.external for record in package.records))

    def test_real_ledger_unresolved_unknown_fails_closed(self) -> None:
        ledger = self.real_ledger()
        ledger.append(
            {
                "op_id": "ext-unknown",
                "actor": "tester",
                "content": b"unknown",
                "event_type": "test.external",
                "external": True,
                "state": "APPLYING",
                "time": "2026-12-06T00:00:00Z",
            }
        )
        ledger.resolve_external(
            "ext-unknown", "UNKNOWN", time="2026-12-06T00:00:01Z"
        )
        exporter = LedgerPackageExporter(ledger, CountingFreezer())

        with self.assertRaises(ExportError) as caught:
            exporter.export("unknown-package")
        self.assertEqual(caught.exception.reason_code, "unresolved_external_unknown")

    def test_v2_requires_closed_earlier_parents(self) -> None:
        exporter, _freezer = self.exporter(
            (v2_event(parents=("stream-A:99",)),)
        )
        with self.assertRaises(ExportError) as caught:
            exporter.export("orphan-parent")
        self.assertEqual(caught.exception.reason_code, "parent_not_closed")

        exporter, _freezer = self.exporter(
            (v2_event(parents=("stream-A:1",)),)
        )
        with self.assertRaises(ExportError) as caught:
            exporter.export("self-parent")
        self.assertEqual(caught.exception.reason_code, "parent_order_invalid")

    def test_v2_requires_contiguous_unique_stable_local_seq(self) -> None:
        exporter, _freezer = self.exporter((v2_event(local_seq=2),))
        with self.assertRaises(ExportError) as caught:
            exporter.export("gap")
        self.assertEqual(caught.exception.reason_code, "local_seq_not_contiguous")

        exporter, _freezer = self.exporter(
            (
                v2_event(op_id="one", seq=1, local_seq=1),
                v2_event(op_id="two", seq=2, local_seq=1),
            )
        )
        with self.assertRaises(ExportError) as caught:
            exporter.export("duplicate")
        self.assertEqual(caught.exception.reason_code, "duplicate_local_seq")

    def test_v2_rejects_v1_only_attachments_instead_of_dropping_them(self) -> None:
        exporter, _freezer = self.exporter((v2_event(),))
        checkpoint = Checkpoint(
            checkpoint_ref="checkpoint-1",
            device_id="device-A",
            through_local_seq=1,
            inventory_ref="inventory:package-1",
        )
        with self.assertRaises(ExportError) as caught:
            exporter.export("package-1", checkpoint=checkpoint)
        self.assertEqual(caught.exception.reason_code, "v2_attachment_unsupported")

        with self.assertRaises(ExportError) as caught:
            exporter.export("package-1", decision_claims={})
        self.assertEqual(caught.exception.reason_code, "v2_attachment_unsupported")


if __name__ == "__main__":
    unittest.main()

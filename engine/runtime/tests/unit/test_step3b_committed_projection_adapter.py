#!/usr/bin/env python3
"""B31 fake-exporter tests for the CCR v0.4 §2.1 projection adapter."""
from __future__ import annotations

import base64
import copy
import json
import struct
import unittest

from governance_integration.canonical import canonical_base64, canonical_json_bytes
from governance_integration.committed_projection import (
    COMMITTED_PROJECTION_ENV,
    CommittedProjectionAdapter,
    CommittedProjectionSourceAdapter,
    build_committed_projection_source,
    committed_projection_enabled,
    map_opaque_ref,
    projection_wiring_enabled,
)
from governance_integration.contracts import (
    PACKAGE_SCHEMA,
    PROJECTED_PAGE_SCHEMA,
    V04_SCOPE,
    CheckpointBinding,
    CheckpointControlRef,
    CommittedProjectionSource,
    OpaqueRef,
    ProjectionError,
    ProjectionExportRequest,
    RawEventRow,
)
from governance_integration.projection import project_committed
from governance_replica.exporter import (
    V2EventPackage,
    V2EventRecord,
    V2Inventory,
    V2InventoryEntry,
    V2ParentRef,
)

NOW = "2026-12-06T00:00:00Z"
SHARED_WIRING_ENV = "SIH_GOVERNANCE_V04_WIRING"
LEGACY_PROJECTION_ENV = "SIH_GOVERNANCE_V04_WIRING_PROJECTION"


def opaque(local_id: str, *, copy_id: str = "copy-A", source_id: str = "device-A") -> OpaqueRef:
    return OpaqueRef(copy_id, source_id, local_id)


def raw_row(
    events_id: int,
    seq: int,
    op_id: str,
    *,
    state: str = "COMMITTED",
    external: bool = False,
    target_op_id: str | None = None,
    content: bytes = b"payload",
    content_type: str = "bytes",
    parents: tuple[str, ...] = (),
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
        parents=parents,
        event_class="synthetic",
        time=NOW,
        object_key=None,
        state=state,
        external=external,
        target_op_id=target_op_id,
        event_type="test.event",
    )


def projection_rows() -> tuple[RawEventRow, ...]:
    return (
        raw_row(10, 1, "native-1"),
        raw_row(20, 2, "external-1", state="APPLYING", external=True, content=b"business"),
        raw_row(
            30,
            3,
            "external-1::external::COMMITTED",
            target_op_id="external-1",
            content_type="json",
            content=b'{"external_resolution":"COMMITTED","target_op_id":"external-1"}',
        ),
    )


def projection_request(*, through: int | None = 2, controls=()) -> ProjectionExportRequest:
    return ProjectionExportRequest(
        device_id="device-A",
        package_ref=opaque("package-1"),
        inventory_ref=opaque("inventory-1"),
        through_local_seq=through,
        control_refs=tuple(controls),
    )


def checkpoint_control(through: int, *, inventory_ref: OpaqueRef | None = None) -> CheckpointControlRef:
    return CheckpointControlRef(
        control_type="checkpoint",
        control_ref=opaque("checkpoint-1"),
        binding=CheckpointBinding(
            device_id="device-A",
            scope=V04_SCOPE,
            through_local_seq=through,
            inventory_ref=inventory_ref or opaque("inventory-1"),
        ),
    )


def _a_control(control: CheckpointControlRef, package_ref: str) -> dict[str, object]:
    return {
        "control_type": "checkpoint",
        "control_ref": control.control_ref.to_dict(),
        "binding": {
            "device_id": control.binding.device_id,
            "scope": control.binding.scope,
            "through_local_seq": control.binding.through_local_seq,
            "inventory_ref": {
                **control.binding.inventory_ref.to_dict(),
                "local_id": f"inventory:{package_ref}",
            },
        },
    }


def _a_package_from_b(package) -> dict[str, object]:
    package_ref = map_opaque_ref(package.package_ref)
    return {
        "schema": package.schema_version,
        "package_ref": package_ref,
        "device_id": package.device_id,
        "scope": package.scope,
        "inventory": {
            "inventory_ref": f"inventory:{package_ref}",
            "device_id": package.inventory.device_id,
            "scope": package.inventory.scope,
            "through_local_seq": package.inventory.through_local_seq,
            "record_count": package.inventory.record_count,
            "total_page_bytes": package.inventory.total_page_bytes,
            "entries": [
                {
                    "device_id": entry.device_id,
                    "local_seq": entry.local_seq,
                    "stream": entry.stream,
                    "seq": entry.seq,
                    "page_byte_length": entry.page_byte_length,
                    "parent_refs": [parent.to_dict() for parent in entry.parent_refs],
                }
                for entry in package.inventory.entries
            ],
            "complete": package.inventory.complete,
        },
        "records": [
            {
                "device_id": record.device_id,
                "local_seq": record.local_seq,
                "stream": record.stream,
                "seq": record.seq,
                "op_id": record.op_id,
                "event_type": record.event_type,
                "page_schema": record.page_schema,
                "event_class": record.event_class,
                "state": record.state,
                "external": record.external,
                "target_op_id": record.target_op_id,
                "parent_refs": [parent.to_dict() for parent in record.parent_refs],
                "content_type": record.content_type,
                "content_bytes": record.content,
                "page_bytes": record.page_bytes,
                "page_byte_length": record.page_byte_length,
            }
            for record in package.records
        ],
        "control_refs": [_a_control(control, package_ref) for control in package.control_refs],
        "complete": package.complete,
    }


def _a_dataclass_from_b(package) -> V2EventPackage:
    package_ref = map_opaque_ref(package.package_ref)
    return V2EventPackage(
        schema=package.schema_version,
        package_ref=package_ref,
        device_id=package.device_id,
        scope=package.scope,
        inventory=V2Inventory(
            inventory_ref=f"inventory:{package_ref}",
            device_id=package.inventory.device_id,
            scope=package.inventory.scope,
            through_local_seq=package.inventory.through_local_seq,
            record_count=package.inventory.record_count,
            total_page_bytes=package.inventory.total_page_bytes,
            entries=tuple(
                V2InventoryEntry(
                    device_id=entry.device_id,
                    local_seq=entry.local_seq,
                    stream=entry.stream,
                    seq=entry.seq,
                    page_byte_length=entry.page_byte_length,
                    parent_refs=tuple(
                        V2ParentRef(
                            device_id=parent.device_id,
                            local_seq=parent.local_seq,
                            stream=parent.stream,
                            seq=parent.seq,
                        )
                        for parent in entry.parent_refs
                    ),
                )
                for entry in package.inventory.entries
            ),
            complete=package.inventory.complete,
        ),
        records=tuple(
            V2EventRecord(
                device_id=record.device_id,
                local_seq=record.local_seq,
                stream=record.stream,
                seq=record.seq,
                op_id=record.op_id,
                event_type=record.event_type,
                page_schema=record.page_schema,
                event_class=record.event_class,
                state=record.state,
                external=record.external,
                target_op_id=record.target_op_id,
                parent_refs=tuple(
                    V2ParentRef(
                        device_id=parent.device_id,
                        local_seq=parent.local_seq,
                        stream=parent.stream,
                        seq=parent.seq,
                    )
                    for parent in record.parent_refs
                ),
                content_type=record.content_type,
                content_bytes=record.content,
                page_bytes=record.page_bytes,
                page_byte_length=record.page_byte_length,
            )
            for record in package.records
        ),
        control_refs=tuple(_a_control(control, package_ref) for control in package.control_refs),
        complete=package.complete,
    )


def valid_a_package(request: ProjectionExportRequest | None = None) -> dict[str, object]:
    selected = projection_request() if request is None else request
    return _a_package_from_b(project_committed(projection_rows(), selected))


class FakeExporter:
    """Fake Team A §2.1 exporter using the landed instance-method contract."""

    def __init__(
        self,
        rows=(),
        *,
        package=None,
        error: BaseException | None = None,
        controls=(),
        inventory_ref: OpaqueRef | None = None,
    ) -> None:
        self.rows = tuple(rows)
        self.package = package
        self.error = error
        self.controls = tuple(controls)
        self.inventory_ref = inventory_ref or opaque("inventory-1")
        self.calls: list[dict[str, object]] = []

    def export_event_package(self, device_id, through_local_seq, *, package_ref):
        self.calls.append(
            {
                "device_id": device_id,
                "through_local_seq": through_local_seq,
                "package_ref": package_ref,
            }
        )
        if self.error is not None:
            raise self.error
        if self.package is not None:
            return copy.deepcopy(self.package)
        request = ProjectionExportRequest(
            device_id=device_id,
            package_ref=OpaqueRef(**json.loads(package_ref)),
            inventory_ref=self.inventory_ref,
            through_local_seq=through_local_seq,
            control_refs=self.controls,
        )
        return _a_package_from_b(project_committed(self.rows, request))


class UntouchableExporter:
    def __getattribute__(self, name):
        raise AssertionError(f"disabled factory touched exporter: {name}")


class LegacyExporter:
    def export(self, package_ref: str):
        raise AssertionError("legacy exporter must not be called successfully")


class SwitchTests(unittest.TestCase):
    def test_flag_values_and_default_off(self) -> None:
        self.assertEqual(COMMITTED_PROJECTION_ENV, SHARED_WIRING_ENV)
        self.assertFalse(projection_wiring_enabled({}))
        self.assertFalse(committed_projection_enabled({SHARED_WIRING_ENV: "0"}))
        self.assertFalse(projection_wiring_enabled({SHARED_WIRING_ENV: "enabled"}))
        for value in ("1", "on", "TRUE", " yes "):
            self.assertTrue(projection_wiring_enabled({SHARED_WIRING_ENV: value}))

    def test_legacy_dedicated_switch_is_ignored(self) -> None:
        exporter = FakeExporter()
        self.assertFalse(projection_wiring_enabled({LEGACY_PROJECTION_ENV: "1"}))
        self.assertIsNone(
            build_committed_projection_source(
                exporter, environ={LEGACY_PROJECTION_ENV: "1"}
            )
        )
        self.assertEqual(exporter.calls, [])

    def test_disabled_factory_does_not_touch_exporter(self) -> None:
        self.assertIsNone(build_committed_projection_source(UntouchableExporter(), environ={}))

    def test_enabled_factory_requires_exporter(self) -> None:
        with self.assertRaises(ProjectionError) as caught:
            build_committed_projection_source(None, enabled=True)
        self.assertEqual(caught.exception.reason_code, "exporter_required")

    def test_enabled_factory_builds_protocol_adapter(self) -> None:
        adapter = build_committed_projection_source(
            FakeExporter(), environ={SHARED_WIRING_ENV: "1"}
        )
        self.assertIsInstance(adapter, CommittedProjectionSourceAdapter)
        self.assertIsInstance(adapter, CommittedProjectionAdapter)
        self.assertIsInstance(adapter, CommittedProjectionSource)

    def test_direct_adapter_requires_contract_2_1_method(self) -> None:
        for exporter in (object(), LegacyExporter()):
            with self.subTest(exporter=type(exporter).__name__):
                with self.assertRaises(ProjectionError) as caught:
                    CommittedProjectionSourceAdapter(exporter)
                self.assertEqual(caught.exception.reason_code, "exporter_required")


class MappingAndRequestTests(unittest.TestCase):
    def test_opaque_ref_mapping_is_lossless_and_deterministic(self) -> None:
        ref = opaque("package-1")
        mapped = map_opaque_ref(ref)
        self.assertEqual(mapped, map_opaque_ref(ref))
        self.assertEqual(json.loads(mapped), ref.to_dict())
        self.assertNotEqual(mapped, map_opaque_ref(opaque("package-2")))
        with self.assertRaises(ProjectionError):
            map_opaque_ref("package-1")

    def test_export_calls_contract_2_1_without_inventory_or_control_inputs(self) -> None:
        control = checkpoint_control(2)
        request = projection_request(through=2, controls=(control,))
        exporter = FakeExporter(
            projection_rows(), controls=(control,), inventory_ref=request.inventory_ref
        )
        package = CommittedProjectionSourceAdapter(exporter).export_package(request)
        self.assertEqual(len(exporter.calls), 1)
        self.assertEqual(
            exporter.calls[0],
            {
                "device_id": "device-A",
                "through_local_seq": 2,
                "package_ref": map_opaque_ref(request.package_ref),
            },
        )
        self.assertEqual(package.package_ref, request.package_ref)
        self.assertEqual(package.inventory.inventory_ref, request.inventory_ref)
        self.assertEqual(package.control_refs, (control,))

    def test_real_control_refs_are_read_from_returned_package(self) -> None:
        control = checkpoint_control(2)
        exporter = FakeExporter(
            projection_rows(), controls=(control,), inventory_ref=opaque("inventory-1")
        )
        package = CommittedProjectionSourceAdapter(exporter).export_package(projection_request())
        self.assertEqual(package.control_refs, (control,))

    def test_missing_boundary_is_rejected_before_export(self) -> None:
        exporter = FakeExporter()
        with self.assertRaises(ProjectionError) as caught:
            CommittedProjectionSourceAdapter(exporter).export_package(projection_request(through=None))
        self.assertEqual(caught.exception.reason_code, "projection_sequence_required")
        self.assertEqual(exporter.calls, [])

    def test_ref_identity_mismatch_is_rejected_before_export(self) -> None:
        exporter = FakeExporter()
        request = ProjectionExportRequest(
            device_id="device-A",
            package_ref=opaque("package-1", copy_id="copy-A"),
            inventory_ref=opaque("inventory-1", copy_id="copy-B"),
        )
        with self.assertRaises(ProjectionError) as caught:
            CommittedProjectionSourceAdapter(exporter).export_package(request)
        self.assertEqual(caught.exception.reason_code, "ref_identity_mismatch")
        self.assertEqual(exporter.calls, [])

    def test_invalid_request_and_boundary_are_rejected_before_export(self) -> None:
        exporter = FakeExporter()
        adapter = CommittedProjectionSourceAdapter(exporter)
        with self.assertRaises(ProjectionError) as caught:
            adapter.export_package(object())
        self.assertEqual(caught.exception.reason_code, "invalid_request_type")
        for through in (-1, True):
            with self.subTest(through=through):
                request = projection_request()
                object.__setattr__(request, "through_local_seq", through)
                with self.assertRaises(ProjectionError) as caught:
                    adapter.export_package(request)
                self.assertEqual(caught.exception.reason_code, "projection_sequence_invalid")
        self.assertEqual(exporter.calls, [])

    def test_control_binding_mismatch_is_rejected_before_export(self) -> None:
        exporter = FakeExporter()
        request = projection_request(through=2, controls=(checkpoint_control(1),))
        with self.assertRaises(ProjectionError) as caught:
            CommittedProjectionSourceAdapter(exporter).export_package(request)
        self.assertEqual(caught.exception.reason_code, "control_binding_mismatch")
        self.assertEqual(exporter.calls, [])


class PositiveProjectionTests(unittest.TestCase):
    def test_native_and_projected_committed_package_is_accepted(self) -> None:
        request = projection_request()
        package = CommittedProjectionSourceAdapter(FakeExporter(projection_rows())).export_package(request)
        self.assertEqual(package.schema_version, PACKAGE_SCHEMA)
        self.assertEqual([record.op_id for record in package.records], ["native-1", "external-1"])
        self.assertEqual(package.records[1].page_schema, PROJECTED_PAGE_SCHEMA)
        self.assertEqual(package.records[1].content, b"business")
        self.assertEqual(package.canonical_bytes, project_committed(projection_rows(), request).canonical_bytes)

    def test_empty_package_is_accepted(self) -> None:
        package = CommittedProjectionSourceAdapter(FakeExporter(())).export_package(
            projection_request(through=0)
        )
        self.assertEqual(package.records, ())
        self.assertEqual(package.inventory.entries, ())
        self.assertEqual(package.through_local_seq, 0)

    def test_requested_boundary_is_honored(self) -> None:
        package = CommittedProjectionSourceAdapter(FakeExporter(projection_rows())).export_package(
            projection_request(through=1)
        )
        self.assertEqual(package.through_local_seq, 1)
        self.assertEqual([record.op_id for record in package.records], ["native-1"])

    def test_contract_2_1_dataclass_result_is_accepted(self) -> None:
        request = projection_request()
        value = _a_dataclass_from_b(project_committed(projection_rows(), request))
        package = CommittedProjectionSourceAdapter(FakeExporter(package=value)).export_package(request)
        self.assertEqual(package.canonical_bytes, project_committed(projection_rows(), request).canonical_bytes)


class FailClosedProjectionTests(unittest.TestCase):
    def assert_rejected(self, package, reason_code: str, *, request=None) -> None:
        selected = projection_request() if request is None else request
        with self.assertRaises(ProjectionError) as caught:
            CommittedProjectionSourceAdapter(FakeExporter(package=package)).export_package(selected)
        self.assertEqual(caught.exception.reason_code, reason_code)

    def test_v1_package_schema_is_rejected(self) -> None:
        value = valid_a_package()
        value["schema"] = "i2-event-package/v1"
        self.assert_rejected(value, "exporter_v2_schema_required")

    def test_missing_event_type_local_seq_and_content_bytes_are_rejected(self) -> None:
        for field, reason in (
            ("event_type", "exporter_event_type_required"),
            ("local_seq", "exporter_local_seq_required"),
            ("content_bytes", "exporter_content_bytes_required"),
        ):
            with self.subTest(field=field):
                value = valid_a_package()
                del value["records"][0][field]
                self.assert_rejected(value, reason)

    def test_old_base64_record_shape_is_rejected(self) -> None:
        value = valid_a_package()
        record = value["records"][0]
        record["content_base64"] = canonical_base64(record.pop("content_bytes"))
        record["page_base64"] = canonical_base64(record.pop("page_bytes"))
        self.assert_rejected(value, "exporter_content_bytes_required")

    def test_unknown_and_applying_records_are_rejected(self) -> None:
        for state, reason in (
            ("UNKNOWN", "unresolved_external_unknown"),
            ("APPLYING", "unresolved_external_operation"),
        ):
            with self.subTest(state=state):
                value = valid_a_package()
                value["records"][0]["state"] = state
                self.assert_rejected(value, reason)

    def test_orphan_resolution_record_is_rejected(self) -> None:
        value = valid_a_package()
        value["records"][1]["target_op_id"] = "missing-source"
        self.assert_rejected(value, "orphan_resolution")

    def test_orphan_projected_evidence_is_rejected(self) -> None:
        value = valid_a_package()
        _rewrite_package_page(value, 1, lambda header: header["source_anchor"].__setitem__("op_id", "missing"))
        self.assert_rejected(value, "orphan_resolution")

    def test_resolution_payload_must_commit_the_source(self) -> None:
        value = valid_a_package()

        def mutate(header):
            resolution = header["resolution"]
            payload = b'{"external_resolution":"COMMITTED","target_op_id":"other"}'
            resolution["content_base64"] = canonical_base64(payload)
            resolution["content_length"] = len(payload)

        _rewrite_package_page(value, 1, mutate)
        self.assert_rejected(value, "invalid_resolution_binding")

    def test_incomplete_package_is_rejected(self) -> None:
        value = valid_a_package()
        value["complete"] = False
        self.assert_rejected(value, "exporter_v2_field_mismatch")

    def test_wrong_package_and_inventory_refs_are_rejected(self) -> None:
        value = valid_a_package()
        value["package_ref"] = map_opaque_ref(opaque("other-package"))
        self.assert_rejected(value, "exporter_ref_mismatch")

        value = valid_a_package()
        value["inventory"]["inventory_ref"] = "inventory:other-package"
        self.assert_rejected(value, "exporter_inventory_ref_mismatch")

    def test_wrong_device_is_rejected(self) -> None:
        value = valid_a_package()
        value["device_id"] = "device-B"
        value["inventory"]["device_id"] = "device-B"
        for entry in value["inventory"]["entries"]:
            entry["device_id"] = "device-B"
        for index, record in enumerate(value["records"]):
            record["device_id"] = "device-B"
            _rewrite_package_page(value, index, lambda header: header.__setitem__("device_id", "device-B"))
        self.assert_rejected(value, "device_mismatch")

    def test_wrong_boundary_is_rejected(self) -> None:
        self.assert_rejected(
            valid_a_package(), "projection_sequence_invalid", request=projection_request(through=1)
        )

    def test_v1_page_magic_is_rejected(self) -> None:
        value = valid_a_package()
        record = value["records"][0]
        raw = record["page_bytes"]
        raw = b"sihankor-event-page/v1\x00" + raw[len(b"sihankor-event-page/v2\x00"):]
        _replace_page(value, 0, raw)
        self.assert_rejected(value, "exporter_page_schema_mismatch")

    def test_page_header_record_mismatch_is_rejected(self) -> None:
        value = valid_a_package()
        _rewrite_package_page(value, 0, lambda header: header.__setitem__("event_type", "other.event"))
        self.assert_rejected(value, "exporter_page_field_mismatch")

    def test_noncanonical_page_header_order_is_rejected(self) -> None:
        value = valid_a_package()
        record = value["records"][0]
        raw = record["page_bytes"]
        magic = b"sihankor-event-page/v2\x00"
        header_length = struct.unpack(">Q", raw[len(magic):len(magic) + 8])[0]
        start = len(magic) + 8
        header = json.loads(raw[start:start + header_length])
        reordered = dict(reversed(list(header.items())))
        header_bytes = canonical_json_bytes(reordered)
        _replace_page(value, 0, magic + struct.pack(">Q", len(header_bytes)) + header_bytes + raw[start + header_length:])
        self.assert_rejected(value, "exporter_page_noncanonical")

    def test_duplicate_business_identity_is_rejected(self) -> None:
        value = valid_a_package()
        record = value["records"][1]
        record["stream"] = "stream-A"
        record["seq"] = 1
        value["inventory"]["entries"][1]["stream"] = "stream-A"
        value["inventory"]["entries"][1]["seq"] = 1
        _rewrite_package_page(value, 1, lambda header: (header.__setitem__("stream", "stream-A"), header.__setitem__("seq", 1)))
        self.assert_rejected(value, "duplicate_business_identity")

    def test_unknown_package_field_is_rejected(self) -> None:
        value = valid_a_package()
        value["backend_private"] = "must not escape"
        self.assert_rejected(value, "exporter_v2_field_mismatch")

    def test_requested_control_missing_from_real_read_is_rejected(self) -> None:
        control = checkpoint_control(2)
        request = projection_request(through=2, controls=(control,))
        value = valid_a_package(request)
        value["control_refs"] = []
        self.assert_rejected(value, "control_binding_mismatch", request=request)

    def test_unsupported_real_control_type_is_rejected(self) -> None:
        value = valid_a_package()
        value["control_refs"] = [
            {
                "control_type": "authorization.consume.intent",
                "control_ref": opaque("control-1").to_dict(),
                "binding": {"device_id": "device-A"},
            }
        ]
        self.assert_rejected(value, "unsupported_control_type")

    def test_exporter_exception_fails_closed(self) -> None:
        with self.assertRaises(ProjectionError) as caught:
            CommittedProjectionSourceAdapter(FakeExporter(error=OSError("secret"))).export_package(
                projection_request()
            )
        self.assertEqual(caught.exception.reason_code, "exporter_failed")
        self.assertNotIn("secret", str(caught.exception))

    def test_legacy_exporter_interface_fails_closed(self) -> None:
        with self.assertRaises(ProjectionError) as caught:
            CommittedProjectionSourceAdapter(LegacyExporter())
        self.assertEqual(caught.exception.reason_code, "exporter_required")

    def test_untyped_v2_object_result_is_rejected(self) -> None:
        class Untyped:
            schema = PACKAGE_SCHEMA

        self.assert_rejected(Untyped(), "exporter_v2_result_required")


def _replace_page(package: dict, index: int, raw: bytes) -> None:
    record = package["records"][index]
    record["page_bytes"] = raw
    record["page_byte_length"] = len(raw)
    package["inventory"]["entries"][index]["page_byte_length"] = len(raw)
    package["inventory"]["total_page_bytes"] = sum(
        entry["page_byte_length"] for entry in package["inventory"]["entries"]
    )


def _rewrite_package_page(package: dict, index: int, mutate) -> None:
    record = package["records"][index]
    raw = record["page_bytes"]
    magic = b"sihankor-projected-event-page/v2\x00" if record["page_schema"] == PROJECTED_PAGE_SCHEMA else b"sihankor-event-page/v2\x00"
    header_length = struct.unpack(">Q", raw[len(magic):len(magic) + 8])[0]
    start = len(magic) + 8
    header = json.loads(raw[start:start + header_length])
    mutate(header)
    header_bytes = canonical_json_bytes(header)
    updated = magic + struct.pack(">Q", len(header_bytes)) + header_bytes + raw[start + header_length:]
    _replace_page(package, index, updated)


if __name__ == "__main__":
    unittest.main()

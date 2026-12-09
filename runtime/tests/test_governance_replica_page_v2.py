#!/usr/bin/env python3
"""Event Page v2 decoder skeleton tests: golden positives and killable negatives."""
from __future__ import annotations

import ast
import base64
import json
import shutil
import struct
import sys
import tempfile
import unittest
from pathlib import Path

# The shared OS-fence runner inserts its own code tree first.  These paths keep
# this test bound to the claims worktree under test.

from governance_replica import page_v2  # noqa: E402
from governance_replica.claims import DeviceEventRef  # noqa: E402
from governance_replica.page_v2 import (  # noqa: E402
    CHECKPOINT_REF_SCOPE,
    CONTENT_TYPES,
    EVENT_PAGE_V2_MAGIC,
    EVENT_PAGE_V2_SCHEMA,
    HEADER_KEYS,
    INVENTORY_REF_SCOPE,
    NATIVE_ONLY_EVIDENCE_SCOPE,
    PACKAGE_REF_SCOPE,
    PRODUCTION_EVIDENCE_SCOPE,
    ControlRef,
    EventPageV2Contract,
    PageV2ContractError,
    PageV2DecodeError,
    PageV2ReferenceError,
    ProjectedPageEvidence,
    assert_production_evidence,
    decode_control_refs,
    decode_event_page_v2,
    reference_scope,
    validate_page_set,
)
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
PY_DIR = PATHS.get("toolkit_devices")


CONTRACT_ROOT = (
    REPO.parent
    / "experiments"
    / "rigs"
    / "redesign-2026-12-05"
    / "contract-rounds"
    / "artifacts"
)


def canonical_json(value) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def canonical_header(header: dict) -> bytes:
    ordered = {key: header[key] for key in HEADER_KEYS if key in header}
    for key, value in header.items():
        if key not in ordered:
            ordered[key] = value
    return canonical_json(ordered)


def make_frame(header: dict, content: bytes) -> bytes:
    header_bytes = canonical_header(header)
    return (
        EVENT_PAGE_V2_MAGIC
        + struct.pack(">Q", len(header_bytes))
        + header_bytes
        + content
    )


def make_header(content_type: str, content_length: int, **overrides) -> dict:
    header = {
        "schema_version": EVENT_PAGE_V2_SCHEMA,
        "device_id": "device-A",
        "local_seq": 1,
        "stream": "stream-A",
        "seq": 7,
        "op_id": "op-page-v2-test",
        "event_type": "test.page",
        "actor": "tester",
        "event_class": "synthetic",
        "auth_ref": None,
        "expected_version": None,
        "parents": [],
        "time": "2026-12-05T00:00:00Z",
        "object_key": None,
        "state": "COMMITTED",
        "external": False,
        "target_op_id": None,
        "content_type": content_type,
        "content_length": content_length,
    }
    header.update(overrides)
    return header


class GovernanceReplicaPageV2Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.contract = EventPageV2Contract.load(CONTRACT_ROOT)
        cls.groups = {group["name"]: group for group in cls.contract.golden["groups"]}

    def group_page_bytes(self, name: str) -> bytes:
        return base64.b64decode(self.groups[name]["page"]["page_base64"], validate=True)

    def group_content(self, name: str) -> bytes:
        return base64.b64decode(self.groups[name]["page"]["content_base64"], validate=True)

    def test_contract_identity_and_golden_coverage_are_frozen(self) -> None:
        self.assertEqual(self.contract.schema["$id"], "urn:sihankor:i2-event-page-v2")
        self.assertEqual(self.contract.golden["schema_version"], "ccr-golden-vectors/v4")
        self.assertEqual(self.contract.golden["digest_mode"], "forbidden")
        self.assertEqual(self.contract.golden["ref_scope"], PACKAGE_REF_SCOPE)
        self.assertEqual(self.contract.golden["ref_identity"], "opaque_copy_source_local")
        self.assertEqual(self.contract.event_type_registry["schema_version"], "event-type-registry/v1")
        self.assertEqual(self.contract.event_type_registry["business_mode"], "open_explicit")
        self.assertEqual(self.contract.event_type_registry["inference"], "forbidden")
        self.assertIn("external.resolution", self.contract.control_event_types)
        self.assertNotIn("decision_slot", self.contract.event_type_registry)
        self.assertEqual(
            {group["page"]["header"]["content_type"] for group in self.groups.values()},
            CONTENT_TYPES,
        )

    def test_native_golden_pages_decode_and_round_trip_exactly(self) -> None:
        for name in ("bytes", "text"):
            with self.subTest(name=name):
                vector = self.groups[name]["page"]
                raw = self.group_page_bytes(name)
                page = decode_event_page_v2(raw, self.contract)
                self.assertEqual(page.to_header_dict(), vector["header"])
                self.assertEqual(page.header_bytes, base64.b64decode(vector["header_canonical_base64"]))
                self.assertEqual(page.payload_bytes, self.group_content(name))
                self.assertEqual(page.page_bytes, raw)
                self.assertEqual(page.to_bytes(), raw)
                independent = vector["independent_decode"]
                self.assertEqual(page.schema_version, independent["schema_version"])
                self.assertEqual(page.device_id, independent["device_id"])
                self.assertEqual(page.local_seq, independent["local_seq"])
                self.assertEqual(page.stream, independent["stream"])
                self.assertEqual(page.seq, independent["seq"])
                self.assertEqual(page.content_type, independent["content_type"])
                self.assertEqual(page.content_length, independent["content_length"])

    def test_all_header_fields_are_explicit_and_payload_is_raw_slice(self) -> None:
        raw = self.group_page_bytes("bytes")
        page = decode_event_page_v2(raw, self.contract)
        self.assertEqual(page.device_id, "device-A")
        self.assertEqual(page.local_seq, 1)
        self.assertEqual((page.stream, page.seq), ("stream-A", 7))
        self.assertEqual(page.op_id, "op-bytes-001")
        self.assertEqual(page.event_type, "test.bytes")
        self.assertEqual(page.actor, "tester")
        self.assertEqual(page.event_class, "synthetic")
        self.assertIsNone(page.auth_ref)
        self.assertIsNone(page.expected_version)
        self.assertEqual(page.time, "2026-12-05T00:00:00Z")
        self.assertIsNone(page.object_key)
        self.assertEqual(page.state, "COMMITTED")
        self.assertFalse(page.external)
        self.assertIsNone(page.target_op_id)
        self.assertEqual(page.content_type, "bytes")
        self.assertEqual(page.content_bytes, b"\x00A\xff\xe4\xb8\xad\x00")
        header_start = len(EVENT_PAGE_V2_MAGIC) + 8
        header_length = struct.unpack(">Q", raw[len(EVENT_PAGE_V2_MAGIC):header_start])[0]
        self.assertEqual(page.payload_bytes, raw[header_start + header_length:])

    def test_bytes_text_json_types_are_preserved_explicitly(self) -> None:
        bytes_page = decode_event_page_v2(self.group_page_bytes("bytes"), self.contract)
        text_page = decode_event_page_v2(self.group_page_bytes("text"), self.contract)
        self.assertEqual(bytes_page.content_type, "bytes")
        self.assertEqual(bytes_page.content_bytes, self.group_content("bytes"))
        self.assertEqual(text_page.content_type, "text")
        self.assertEqual(text_page.content_text, "你好\x00世界\n")
        self.assertEqual(text_page.content_bytes, self.group_content("text"))

        json_content = self.group_content("json")
        header = make_header("json", len(json_content), op_id="op-json-native-test")
        json_page = decode_event_page_v2(make_frame(header, json_content), self.contract)
        self.assertEqual(json_page.content_type, "json")
        self.assertEqual(json_page.content_bytes, json_content)
        self.assertEqual(json_page.content_value, json.loads(json_content.decode("utf-8")))

    def test_event_type_is_required_persisted_and_never_guessed(self) -> None:
        missing = make_header("bytes", 1)
        missing.pop("event_type")
        with self.assertRaises(PageV2DecodeError):
            decode_event_page_v2(make_frame(missing, b"x"), self.contract)

        content = b'{"event_type":"content-must-not-win","op_id":"content-op"}'
        header = make_header(
            "json",
            len(content),
            op_id="op-id-must-not-win",
            event_type="explicit.persisted.event",
        )
        page = decode_event_page_v2(make_frame(header, content), self.contract)
        self.assertEqual(page.event_type, "explicit.persisted.event")
        self.assertEqual(page.op_id, "op-id-must-not-win")
        self.assertEqual(page.content_value["event_type"], "content-must-not-win")

    def test_control_event_types_are_rejected_but_open_explicit_business_types_pass(self) -> None:
        for event_type in self.contract.control_event_types:
            with self.subTest(event_type=event_type):
                with self.assertRaises(PageV2DecodeError):
                    decode_event_page_v2(
                        make_frame(make_header("bytes", 1, event_type=event_type), b"x"),
                        self.contract,
                    )
        page = decode_event_page_v2(
            make_frame(make_header("bytes", 1, event_type="new.explicit.business.type"), b"x"),
            self.contract,
        )
        self.assertEqual(page.event_type, "new.explicit.business.type")

    def test_decision_slot_semantics_are_not_accepted_in_the_page_header(self) -> None:
        for key in ("decision_slot", "slot", "decision_slots_bytes"):
            with self.subTest(key=key):
                header = make_header("bytes", 1)
                header[key] = {
                    "entity_kind": "order",
                    "entity_id": "order-42",
                    "slot_name": "disposition",
                }
                with self.assertRaises(PageV2DecodeError):
                    decode_event_page_v2(make_frame(header, b"x"), self.contract)

    def test_reference_uniqueness_scopes_are_not_conflated(self) -> None:
        self.assertEqual(CHECKPOINT_REF_SCOPE, "single_i1_device_database")
        self.assertNotEqual(CHECKPOINT_REF_SCOPE, "single_device_database")
        self.assertEqual(reference_scope("checkpoint_ref"), CHECKPOINT_REF_SCOPE)
        self.assertEqual(reference_scope("package_ref"), PACKAGE_REF_SCOPE)
        self.assertEqual(reference_scope("inventory_ref"), INVENTORY_REF_SCOPE)
        self.assertNotEqual(CHECKPOINT_REF_SCOPE, PACKAGE_REF_SCOPE)
        refs = decode_control_refs(self.groups["bytes"]["package"]["value"]["control_refs"])
        self.assertEqual(refs[0].scope, CHECKPOINT_REF_SCOPE)
        with self.assertRaises(PageV2DecodeError):
            reference_scope("unknown_ref")

    def test_unknown_and_forbidden_crypto_fields_are_rejected(self) -> None:
        content = b"x"
        for key in (
            "unexpected",
            "digest",
            "sha256",
            "signature",
            "keyring",
            "nonce",
            "certificate",
            "cert",
            "public_key",
            "private_key",
        ):
            with self.subTest(key=key):
                header = make_header("bytes", len(content))
                header[key] = "forbidden"
                with self.assertRaises(PageV2DecodeError):
                    decode_event_page_v2(make_frame(header, content), self.contract)

    def test_duplicate_json_keys_are_rejected(self) -> None:
        header = make_header("bytes", 1)
        header_bytes = canonical_header(header)
        duplicate = header_bytes.replace(b"{", b'{"device_id":"device-A",', 1)
        raw = EVENT_PAGE_V2_MAGIC + struct.pack(">Q", len(duplicate)) + duplicate + b"x"
        with self.assertRaises(PageV2DecodeError):
            decode_event_page_v2(raw, self.contract)

    def test_noncanonical_header_bytes_are_rejected(self) -> None:
        header = make_header("bytes", 1)
        content = b"x"
        canonical = canonical_header(header)
        reordered = {
            "local_seq": header["local_seq"],
            **{key: value for key, value in header.items() if key != "local_seq"},
        }
        variants = [
            json.dumps(header, ensure_ascii=False, indent=2).encode("utf-8"),
            canonical + b"\n",
            canonical_json(reordered),
        ]
        for header_bytes in variants:
            with self.subTest(header_bytes=header_bytes[:40]):
                raw = EVENT_PAGE_V2_MAGIC + struct.pack(">Q", len(header_bytes)) + header_bytes + content
                with self.assertRaises(PageV2DecodeError):
                    decode_event_page_v2(raw, self.contract)

    def test_bad_magic_truncation_and_length_mismatch_fail_closed(self) -> None:
        header = make_header("bytes", 1)
        raw = make_frame(header, b"x")
        bad_frames = [
            b"",
            raw[:-1],
            b"sihankor-event-page/v1\x00" + raw[len(EVENT_PAGE_V2_MAGIC):],
            make_frame(make_header("bytes", 2), b"x"),
            make_frame(make_header("bytes", 0), b"x"),
        ]
        for bad in bad_frames:
            with self.subTest(length=len(bad)):
                with self.assertRaises(PageV2DecodeError):
                    decode_event_page_v2(bad, self.contract)

    def test_v1_schema_unknown_state_and_unknown_content_type_are_rejected(self) -> None:
        for header in (
            make_header("bytes", 1, schema_version="i2-event-page/v1"),
            make_header("bytes", 1, state="UNKNOWN"),
            make_header("bytes", 1, state="APPLYING"),
            make_header("bytes", 1, state="ABORTED"),
            make_header("base64", 1),
        ):
            with self.subTest(header=header):
                with self.assertRaises(PageV2DecodeError):
                    decode_event_page_v2(make_frame(header, b"x"), self.contract)

    def test_invalid_text_and_json_content_are_rejected(self) -> None:
        cases = [
            (make_header("text", 1), b"\xff"),
            (make_header("json", 1), b"{"),
            (make_header("json", len(b'{"a":1,"a":2}')), b'{"a":1,"a":2}'),
        ]
        for header, content in cases:
            with self.subTest(content_type=header["content_type"], content=content):
                with self.assertRaises(PageV2DecodeError):
                    decode_event_page_v2(make_frame(header, content), self.contract)

    def test_parent_refs_use_v2_device_identity_and_keep_source_stream_seq(self) -> None:
        parent = {
            "device_id": "device-A",
            "local_seq": 1,
            "stream": "stream-A",
            "seq": 7,
        }
        header = make_header("bytes", 1, local_seq=3, parents=[parent])
        page = decode_event_page_v2(
            make_frame(header, b"x"),
            self.contract,
            known_refs={DeviceEventRef("device-A", 1)},
        )
        self.assertEqual(len(page.parent_refs), 1)
        decoded_parent = page.parent_refs[0]
        self.assertEqual(decoded_parent.to_dict(), parent)
        self.assertEqual(decoded_parent.device_event_ref, DeviceEventRef("device-A", 1))
        self.assertEqual(
            decoded_parent.to_device_event_ref_dict(),
            {
                "schema_version": "i2-device-event-ref/v2",
                "device_id": "device-A",
                "local_seq": 1,
            },
        )

    def test_parent_reference_negatives_fail_closed(self) -> None:
        valid_parent = {
            "device_id": "device-A",
            "local_seq": 1,
            "stream": "stream-A",
            "seq": 7,
        }
        bad_parents = [
            {"stream": "stream-A", "seq": 7},
            {"device_id": "device-A", "local_seq": 1},
            {**valid_parent, "schema_version": "i2-device-event-ref/v2"},
            {**valid_parent, "device_id": "device-B"},
            {**valid_parent, "local_seq": 3},
        ]
        for parent in bad_parents:
            with self.subTest(parent=parent):
                header = make_header("bytes", 1, local_seq=3, parents=[parent])
                with self.assertRaises((PageV2DecodeError, PageV2ReferenceError)):
                    decode_event_page_v2(
                        make_frame(header, b"x"),
                        self.contract,
                        known_refs={DeviceEventRef("device-A", 1)},
                    )

        duplicate_header = make_header(
            "bytes", 1, local_seq=3, parents=[valid_parent, valid_parent]
        )
        with self.assertRaises(PageV2DecodeError):
            decode_event_page_v2(
                make_frame(duplicate_header, b"x"),
                self.contract,
                known_refs={DeviceEventRef("device-A", 1)},
            )

        missing_header = make_header("bytes", 1, local_seq=3, parents=[valid_parent])
        with self.assertRaises(PageV2ReferenceError):
            decode_event_page_v2(make_frame(missing_header, b"x"), self.contract)
        with self.assertRaises(PageV2ReferenceError):
            decode_event_page_v2(
                make_frame(missing_header, b"x"), self.contract, known_refs=set()
            )

    def test_supersedes_uses_v2_device_event_ref_and_closes(self) -> None:
        supersedes = {
            "schema_version": "i2-device-event-ref/v2",
            "device_id": "device-A",
            "local_seq": 1,
        }
        header = make_header("bytes", 1, local_seq=2)
        page = decode_event_page_v2(
            make_frame(header, b"x"),
            self.contract,
            supersedes=supersedes,
            known_refs={DeviceEventRef("device-A", 1)},
        )
        self.assertEqual(page.supersedes, DeviceEventRef("device-A", 1))

        aliases = [
            {"stream": "stream-A", "seq": 1},
            {"device_id": "device-A", "local_seq": 1},
            {**supersedes, "schema_version": "i2-device-event-ref/v1"},
        ]
        for alias in aliases:
            with self.subTest(alias=alias):
                with self.assertRaises(PageV2DecodeError):
                    decode_event_page_v2(
                        make_frame(header, b"x"),
                        self.contract,
                        supersedes=alias,
                        known_refs={DeviceEventRef("device-A", 1)},
                    )

        with self.assertRaises(PageV2ReferenceError):
            decode_event_page_v2(
                make_frame(header, b"x"),
                self.contract,
                supersedes=supersedes,
            )
        with self.assertRaises(PageV2ReferenceError):
            decode_event_page_v2(
                make_frame(header, b"x"),
                self.contract,
                supersedes=supersedes,
                known_refs=set(),
            )
        with self.assertRaises(PageV2ReferenceError):
            decode_event_page_v2(
                make_frame(make_header("bytes", 1, local_seq=1), b"x"),
                self.contract,
                supersedes=supersedes,
                known_refs={DeviceEventRef("device-A", 1)},
            )

    def test_page_set_rejects_duplicate_business_identity_and_op_id(self) -> None:
        first = decode_event_page_v2(
            make_frame(make_header("bytes", 1, op_id="op-shared"), b"x"),
            self.contract,
        )
        duplicate_identity = decode_event_page_v2(
            make_frame(
                make_header("bytes", 1, local_seq=2, op_id="op-other", seq=7),
                b"x",
            ),
            self.contract,
        )
        with self.assertRaises(PageV2ReferenceError):
            validate_page_set([first, duplicate_identity])

        duplicate_op_id = decode_event_page_v2(
            make_frame(
                make_header("bytes", 1, local_seq=2, op_id="op-shared", seq=8),
                b"x",
            ),
            self.contract,
        )
        with self.assertRaises(PageV2ReferenceError):
            validate_page_set([first, duplicate_op_id])

    def test_projected_anchor_is_unique_and_resolution_cannot_be_a_business_page(self) -> None:
        projected_header = self.groups["json"]["page"]["header"]
        evidence = ProjectedPageEvidence.from_dict(
            {
                "source_anchor": projected_header["source_anchor"],
                "resolution": projected_header["resolution"],
            }
        )
        content = self.group_content("json")
        projected_page = decode_event_page_v2(
            make_frame(
                make_header(
                    "json",
                    len(content),
                    op_id=projected_header["op_id"],
                    seq=projected_header["seq"],
                ),
                content,
            ),
            self.contract,
            projected_evidence=evidence,
            evidence_scope=PRODUCTION_EVIDENCE_SCOPE,
        )
        self.assertEqual(validate_page_set([projected_page]), (projected_page,))
        self.assertEqual(evidence.anchor_key, ("device-A", 41))

        resolution = projected_header["resolution"]
        masquerading = decode_event_page_v2(
            make_frame(
                make_header(
                    "bytes",
                    1,
                    local_seq=2,
                    stream=resolution["stream"],
                    seq=resolution["seq"],
                    op_id=resolution["op_id"],
                ),
                b"x",
            ),
            self.contract,
        )
        with self.assertRaises(PageV2ReferenceError):
            validate_page_set([projected_page, masquerading])

        duplicate_anchor_page = decode_event_page_v2(
            make_frame(
                make_header(
                    "json",
                    len(content),
                    op_id=projected_header["op_id"],
                    seq=projected_header["seq"],
                ),
                content,
            ),
            self.contract,
            projected_evidence=evidence,
            evidence_scope=PRODUCTION_EVIDENCE_SCOPE,
        )
        with self.assertRaises(PageV2ReferenceError):
            validate_page_set([projected_page, duplicate_anchor_page])

    def test_control_refs_decode_from_golden_package_and_reject_bad_shapes(self) -> None:
        values = self.groups["bytes"]["package"]["value"]["control_refs"]
        refs = decode_control_refs(values)
        self.assertEqual(len(refs), 1)
        self.assertEqual(refs[0].control_type, "checkpoint")
        self.assertEqual(refs[0].control_ref["copy_id"], "copy-A")
        self.assertEqual(refs[0].binding["through_local_seq"], 1)

        page = decode_event_page_v2(
            self.group_page_bytes("bytes"), self.contract, control_refs=values
        )
        self.assertEqual(page.control_refs, refs)

        bad_values = [
            {"control_type": "checkpoint", "control_ref": {}, "binding": {}},
            {
                "control_type": "checkpoint",
                "control_ref": {"copy_id": "c", "source_id": "s", "local_id": "l"},
                "binding": {"device_id": "device-A", "signature": "forbidden"},
            },
            {**values[0], "unexpected": True},
        ]
        for value in bad_values:
            with self.subTest(value=value):
                with self.assertRaises((PageV2DecodeError, ValueError)):
                    decode_control_refs([value])
        with self.assertRaises(PageV2DecodeError):
            decode_control_refs([refs[0], refs[0]])

    def test_native_only_or_absent_scope_is_not_final_production_evidence(self) -> None:
        raw = self.group_page_bytes("bytes")
        for scope in (None, NATIVE_ONLY_EVIDENCE_SCOPE):
            with self.subTest(scope=scope):
                with self.assertRaises(PageV2ReferenceError):
                    decode_event_page_v2(
                        raw,
                        self.contract,
                        evidence_scope=scope,
                        require_production_evidence=True,
                    )
        page = decode_event_page_v2(
            raw,
            self.contract,
            evidence_scope=PRODUCTION_EVIDENCE_SCOPE,
            require_production_evidence=True,
        )
        assert_production_evidence(page)
        with self.assertRaises(PageV2ReferenceError):
            assert_production_evidence(page, NATIVE_ONLY_EVIDENCE_SCOPE)

    def test_missing_schema_or_golden_fails_closed(self) -> None:
        schema = CONTRACT_ROOT / "schemas" / "i2-event-page-v2.schema.json"
        golden = CONTRACT_ROOT / "golden-vectors.json"
        for present, missing in ((schema, golden), (golden, schema)):
            with self.subTest(missing=missing.name):
                with tempfile.TemporaryDirectory(prefix="page-v2-contract-") as temporary:
                    root = Path(temporary)
                    if present == schema:
                        (root / "schemas").mkdir()
                        shutil.copyfile(present, root / "schemas" / present.name)
                    else:
                        shutil.copyfile(present, root / present.name)
                    with self.assertRaises(PageV2ContractError):
                        EventPageV2Contract.load(root)

    def test_incomplete_or_nonforbidden_golden_fails_closed(self) -> None:
        schema = CONTRACT_ROOT / "schemas" / "i2-event-page-v2.schema.json"
        golden = json.loads((CONTRACT_ROOT / "golden-vectors.json").read_text(encoding="utf-8"))
        variants = []
        missing_json = json.loads(json.dumps(golden))
        missing_json["groups"] = [
            group for group in missing_json["groups"] if group["name"] != "json"
        ]
        variants.append(missing_json)
        digest_allowed = json.loads(json.dumps(golden))
        digest_allowed["digest_mode"] = "optional"
        variants.append(digest_allowed)
        for value in variants:
            with self.subTest(digest_mode=value["digest_mode"], groups=len(value["groups"])):
                with tempfile.TemporaryDirectory(prefix="page-v2-golden-") as temporary:
                    root = Path(temporary)
                    (root / "schemas").mkdir()
                    shutil.copyfile(schema, root / "schemas" / schema.name)
                    (root / "golden-vectors.json").write_text(
                        json.dumps(value, ensure_ascii=False), encoding="utf-8"
                    )
                    with self.assertRaises(PageV2ContractError):
                        EventPageV2Contract.load(root)

    def test_v3_and_stale_v4_metadata_are_rejected(self) -> None:
        schema = CONTRACT_ROOT / "schemas" / "i2-event-page-v2.schema.json"
        golden = json.loads((CONTRACT_ROOT / "golden-vectors.json").read_text(encoding="utf-8"))
        variants = []
        v3 = json.loads(json.dumps(golden))
        v3["schema_version"] = "ccr-golden-vectors/v3"
        for key in ("event_type_registry", "ref_scope", "ref_identity"):
            v3.pop(key)
        variants.append(v3)
        for key, value in (
            ("ref_scope", "global"),
            ("ref_identity", "digest"),
            ("event_type_registry", None),
        ):
            stale = json.loads(json.dumps(golden))
            stale[key] = value
            variants.append(stale)
        for key, value in (
            ("schema_version", "event-type-registry/v0"),
            ("business_mode", "closed"),
            ("inference", "allowed"),
            ("registry_scope", "global"),
            ("control_event_types", ["freeze", "freeze"]),
        ):
            stale = json.loads(json.dumps(golden))
            stale["event_type_registry"]["value"][key] = value
            variants.append(stale)
        mismatched = json.loads(json.dumps(golden))
        mismatched["event_type_registry"]["canonical_base64"] = base64.b64encode(
            canonical_json(mismatched["event_type_registry"]["value"])
        ).decode("ascii")
        mismatched["event_type_registry"]["value"]["inference"] = "allowed"
        variants.append(mismatched)
        for index, value in enumerate(variants):
            with self.subTest(index=index):
                with tempfile.TemporaryDirectory(prefix="page-v2-stale-") as temporary:
                    root = Path(temporary)
                    (root / "schemas").mkdir()
                    shutil.copyfile(schema, root / "schemas" / schema.name)
                    (root / "golden-vectors.json").write_text(
                        json.dumps(value, ensure_ascii=False), encoding="utf-8"
                    )
                    with self.assertRaises(PageV2ContractError):
                        EventPageV2Contract.load(root)

    def test_contract_removed_after_load_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory(prefix="page-v2-changing-") as temporary:
            root = Path(temporary)
            (root / "schemas").mkdir()
            shutil.copyfile(
                CONTRACT_ROOT / "schemas" / "i2-event-page-v2.schema.json",
                root / "schemas" / "i2-event-page-v2.schema.json",
            )
            shutil.copyfile(
                CONTRACT_ROOT / "golden-vectors.json", root / "golden-vectors.json"
            )
            contract = EventPageV2Contract.load(root)
            (root / "schemas" / "i2-event-page-v2.schema.json").unlink()
            with self.assertRaises(PageV2ContractError):
                decode_event_page_v2(self.group_page_bytes("bytes"), contract)

    def test_module_has_no_cryptography_or_digest_imports(self) -> None:
        tree = ast.parse(Path(page_v2.__file__).read_text(encoding="utf-8"))
        forbidden = {"hashlib", "hmac", "cryptography"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn(alias.name.split(".")[0], forbidden)
            elif isinstance(node, ast.ImportFrom):
                self.assertNotIn((node.module or "").split(".")[0], forbidden)


if __name__ == "__main__":
    unittest.main()

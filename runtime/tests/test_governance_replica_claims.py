#!/usr/bin/env python3
"""DecisionClaim v2 contract, golden, migration, and fail-closed gate tests."""
from __future__ import annotations

import base64
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

# The shared OS-fence runner inserts its own code tree first.  These paths keep
# this test bound to the claims worktree under test.

from governance_replica.claims import (  # noqa: E402
    DECISION_CLAIM_SCHEMA,
    GOLDEN_FILENAME,
    SCHEMA_FILENAME,
    DecisionClaimContract,
    DecisionClaimContractError,
    DecisionClaimDecodeError,
    DecisionClaimGate,
    DecisionClaimRecord,
    DecisionClaimReferenceError,
    DecisionClaimV2,
    DecisionSlotV2,
    DeviceEventRef,
    decode_decision_claim,
    encode_decision_claim,
    validate_human_approval_metadata,
)
from governance_replica.contracts import EventRef  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
PY_DIR = PATHS.get("toolkit_devices")


def canonical_json(value) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


class GovernanceReplicaClaimsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.contract = DecisionClaimContract.load()

    def make_claim(
        self,
        conclusion: dict,
        *,
        slot: DecisionSlotV2 | None = None,
        supersedes: DeviceEventRef | None = None,
    ) -> DecisionClaimV2:
        return DecisionClaimV2(
            slot=slot or DecisionSlotV2("order", "order-42", "disposition"),
            conclusion_type=conclusion["type"],
            conclusion_bytes=self.conclusion_bytes(conclusion),
            supersedes=supersedes,
        )

    @staticmethod
    def conclusion_bytes(conclusion: dict) -> bytes:
        if conclusion["type"] == "bytes":
            return base64.b64decode(conclusion["base64"], validate=True)
        if conclusion["type"] == "text":
            return conclusion["text"].encode("utf-8")
        return canonical_json(conclusion["value"])

    def test_golden_covers_all_conclusion_types_and_supersedes(self) -> None:
        cases = self.contract.golden["cases"]
        covered_types = {case["claim"]["conclusion"]["type"] for case in cases}
        self.assertEqual(covered_types, {"bytes", "text", "json"})
        self.assertTrue(any(case["claim"]["supersedes"] is not None for case in cases))

    def test_human_single_approval_metadata_is_accepted(self) -> None:
        metadata = {
            "provider_description": "human-single-approval",
            "required_approvals": 1,
            "high_risk_approvals": 1,
            "requester": "OpenCode",
            "approver": "user",
            "acceptor": "mcode",
            "independent_acceptance_is_approval": False,
        }
        validate_human_approval_metadata(metadata)

    def test_legacy_dual_control_metadata_is_rejected(self) -> None:
        valid = {
            "provider_description": "human-single-approval",
            "required_approvals": 1,
            "high_risk_approvals": 1,
            "requester": "OpenCode",
            "approver": "user",
            "acceptor": "mcode",
            "independent_acceptance_is_approval": False,
        }
        variants = (
            {"provider_description": "human-dual-control"},
            {"required_approvals": 2},
            {"high_risk_approvals": 2},
            {"approver": "second-human"},
            {"acceptor": "user"},
            {"independent_acceptance_is_approval": True},
        )
        for override in variants:
            with self.subTest(override=override):
                metadata = dict(valid)
                metadata.update(override)
                with self.assertRaises(DecisionClaimDecodeError):
                    validate_human_approval_metadata(metadata)

    def test_golden_has_independent_json_decode_and_real_round_trip(self) -> None:
        for case in self.contract.golden["cases"]:
            with self.subTest(case=case["name"]):
                expected = base64.b64decode(case["canonical_base64"], validate=True)
                independently_decoded = json.loads(expected.decode("utf-8"))
                self.assertEqual(independently_decoded, case["claim"])

                claim = decode_decision_claim(expected, self.contract)
                self.assertEqual(claim.to_dict(), case["claim"])
                self.assertEqual(encode_decision_claim(claim), expected)
                self.assertEqual(decode_decision_claim(claim.to_bytes(), self.contract), claim)

    def test_real_bytes_text_json_encode_decode(self) -> None:
        conclusions = [
            {"type": "bytes", "base64": base64.b64encode(b"\x00\xffraw\x00").decode()},
            {"type": "text", "text": "已验收"},
            {"type": "json", "value": {"z": 1, "a": ["无漂移", None, True]}},
        ]
        for conclusion in conclusions:
            with self.subTest(conclusion_type=conclusion["type"]):
                claim = self.make_claim(conclusion)
                raw = encode_decision_claim(claim)
                decoded = decode_decision_claim(raw, self.contract)
                self.assertEqual(decoded, claim)
                self.assertEqual(decoded.conclusion_bytes, self.conclusion_bytes(conclusion))
                self.assertEqual(encode_decision_claim(decoded), raw)

    def test_unknown_version_and_unknown_field_are_rejected(self) -> None:
        claim = self.make_claim({"type": "text", "text": "accept"})
        value = claim.to_dict()

        wrong_version = dict(value)
        wrong_version["schema_version"] = "i2-decision-claim/v1"
        with self.assertRaises(DecisionClaimDecodeError):
            DecisionClaimV2.from_bytes(canonical_json(wrong_version), self.contract)

        unknown_field = dict(value)
        unknown_field["unexpected"] = True
        with self.assertRaises(DecisionClaimDecodeError):
            DecisionClaimV2.from_bytes(canonical_json(unknown_field), self.contract)

    def test_duplicate_keys_and_noncanonical_bytes_are_rejected(self) -> None:
        claim = self.make_claim({"type": "text", "text": "accept"})
        raw = claim.to_bytes()
        duplicate = raw.replace(b"{", b'{"schema_version":"i2-decision-claim/v2",', 1)
        with self.assertRaises(DecisionClaimDecodeError):
            decode_decision_claim(duplicate, self.contract)

        pretty = json.dumps(claim.to_dict(), ensure_ascii=False, indent=2).encode("utf-8")
        with self.assertRaises(DecisionClaimDecodeError):
            decode_decision_claim(pretty, self.contract)

    def test_v1_claim_shape_is_rejected(self) -> None:
        legacy = {
            "slot": {
                "entity_kind": "order",
                "entity_id": "order-42",
                "slot_name": "disposition",
            },
            "conclusion_bytes": "YWNjZXB0",
            "supersedes": {"stream": "orders", "seq": 1},
        }
        with self.assertRaises(DecisionClaimDecodeError):
            decode_decision_claim(canonical_json(legacy), self.contract)

    def test_v1_supersedes_aliases_are_rejected(self) -> None:
        aliases = [
            {"stream": "orders", "seq": 1},
            {"device_id": "orders", "local_seq": 1},
            {
                "schema_version": "i2-device-event-ref/v1",
                "device_id": "orders",
                "local_seq": 1,
            },
        ]
        for alias in aliases:
            with self.subTest(alias=alias):
                with self.assertRaises(DecisionClaimDecodeError):
                    DeviceEventRef.from_dict(alias)

        claim = self.make_claim({"type": "text", "text": "accept"})
        with self.assertRaises(TypeError):
            DecisionClaimV2(
                slot=claim.slot,
                conclusion_type="text",
                conclusion_bytes=b"accept",
                supersedes=EventRef("orders", 1),
            )

    def test_missing_schema_or_golden_fails_closed(self) -> None:
        package_dir = Path(__file__).resolve().parents[2] / "py" / "governance_replica"
        for present_name, missing_name in (
            (SCHEMA_FILENAME, GOLDEN_FILENAME),
            (GOLDEN_FILENAME, SCHEMA_FILENAME),
        ):
            with self.subTest(missing=missing_name):
                with tempfile.TemporaryDirectory(prefix="claims-contract-") as temporary:
                    root = Path(temporary)
                    shutil.copyfile(package_dir / present_name, root / present_name)
                    with self.assertRaises(DecisionClaimContractError):
                        DecisionClaimContract.load(root)
                    with self.assertRaises(DecisionClaimContractError):
                        DecisionClaimGate(contract_root=root)

    def test_incomplete_golden_fails_closed(self) -> None:
        package_dir = Path(__file__).resolve().parents[2] / "py" / "governance_replica"
        with tempfile.TemporaryDirectory(prefix="claims-golden-") as temporary:
            root = Path(temporary)
            shutil.copyfile(package_dir / SCHEMA_FILENAME, root / SCHEMA_FILENAME)
            golden = json.loads((package_dir / GOLDEN_FILENAME).read_text(encoding="utf-8"))
            golden["cases"] = [
                case
                for case in golden["cases"]
                if case["claim"]["conclusion"]["type"] != "json"
            ]
            (root / GOLDEN_FILENAME).write_text(
                json.dumps(golden, ensure_ascii=False, sort_keys=True),
                encoding="utf-8",
            )
            with self.assertRaises(DecisionClaimContractError):
                DecisionClaimContract.load(root)

    def test_contract_removed_after_gate_load_fails_closed(self) -> None:
        package_dir = Path(__file__).resolve().parents[2] / "py" / "governance_replica"
        with tempfile.TemporaryDirectory(prefix="claims-changing-") as temporary:
            root = Path(temporary)
            shutil.copyfile(package_dir / SCHEMA_FILENAME, root / SCHEMA_FILENAME)
            shutil.copyfile(package_dir / GOLDEN_FILENAME, root / GOLDEN_FILENAME)
            gate = DecisionClaimGate(contract_root=root)
            (root / SCHEMA_FILENAME).unlink()
            with self.assertRaises(DecisionClaimContractError):
                gate.check([])

    def test_same_slot_same_conclusion_is_not_a_conflict(self) -> None:
        gate = DecisionClaimGate(self.contract)
        first = self.make_claim({"type": "text", "text": "accept"})
        second = self.make_claim(
            {"type": "text", "text": "accept"},
            supersedes=DeviceEventRef("device-A", 1),
        )
        records = (
            DecisionClaimRecord(DeviceEventRef("device-A", 1), (first.to_bytes(),)),
            DecisionClaimRecord(DeviceEventRef("device-A", 2), (second.to_bytes(),)),
        )
        self.assertEqual(gate.check(records), ())

    def test_same_slot_different_conclusion_is_a_conflict(self) -> None:
        gate = DecisionClaimGate(self.contract)
        slot = DecisionSlotV2("order", "order-42", "disposition")
        accept = self.make_claim({"type": "text", "text": "accept"}, slot=slot)
        reject = self.make_claim({"type": "text", "text": "reject"}, slot=slot)
        records = (
            DecisionClaimRecord(DeviceEventRef("device-A", 1), (accept.to_bytes(),)),
            DecisionClaimRecord(DeviceEventRef("device-B", 1), (reject.to_bytes(),)),
        )

        conflicts = gate.check(records)

        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0].slot, slot)
        self.assertEqual(
            [item.conclusion_bytes for item in conflicts[0].observations],
            [b"accept", b"reject"],
        )

    def test_supersedes_does_not_clear_same_slot_conflict(self) -> None:
        gate = DecisionClaimGate(self.contract)
        slot = DecisionSlotV2("order", "order-42", "disposition")
        accept = self.make_claim({"type": "text", "text": "accept"}, slot=slot)
        reject = self.make_claim(
            {"type": "text", "text": "reject"},
            slot=slot,
            supersedes=DeviceEventRef("device-A", 1),
        )
        records = (
            DecisionClaimRecord(DeviceEventRef("device-A", 1), (accept.to_bytes(),)),
            DecisionClaimRecord(DeviceEventRef("device-A", 2), (reject.to_bytes(),)),
        )
        self.assertEqual(len(gate.check(records)), 1)

    def test_same_bytes_with_different_conclusion_types_conflict(self) -> None:
        gate = DecisionClaimGate(self.contract)
        slot = DecisionSlotV2("order", "order-42", "disposition")
        binary = self.make_claim(
            {"type": "bytes", "base64": base64.b64encode(b"same").decode()},
            slot=slot,
        )
        text = self.make_claim({"type": "text", "text": "same"}, slot=slot)
        records = (
            DecisionClaimRecord(DeviceEventRef("device-A", 1), (binary.to_bytes(),)),
            DecisionClaimRecord(DeviceEventRef("device-B", 1), (text.to_bytes(),)),
        )
        self.assertEqual(len(gate.check(records)), 1)

    def test_supersedes_must_resolve_to_an_earlier_known_v2_event(self) -> None:
        gate = DecisionClaimGate(self.contract)
        missing = self.make_claim(
            {"type": "text", "text": "accept"},
            supersedes=DeviceEventRef("device-A", 9),
        )
        with self.assertRaises(DecisionClaimReferenceError):
            gate.check(
                (DecisionClaimRecord(DeviceEventRef("device-A", 2), (missing.to_bytes(),)),)
            )

        future = self.make_claim(
            {"type": "text", "text": "accept"},
            supersedes=DeviceEventRef("device-A", 3),
        )
        with self.assertRaises(DecisionClaimReferenceError):
            gate.check(
                (
                    DecisionClaimRecord(DeviceEventRef("device-A", 2), (future.to_bytes(),)),
                    DecisionClaimRecord(DeviceEventRef("device-A", 3), ()),
                )
            )

    def test_v1_record_ref_is_rejected(self) -> None:
        claim = self.make_claim({"type": "text", "text": "accept"})
        with self.assertRaises(TypeError):
            DecisionClaimRecord(EventRef("orders", 1), (claim.to_bytes(),))


if __name__ == "__main__":
    unittest.main()

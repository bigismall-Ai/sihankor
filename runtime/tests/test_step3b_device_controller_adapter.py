#!/usr/bin/env python3
"""B32 adapter tests against a fake Team A control ledger (no production I/O)."""
from __future__ import annotations

import dataclasses
import json
import os
import unittest
from pathlib import Path
from unittest import mock

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from governance_integration import device_controller as device_control_module

from governance_integration.contracts import (
    LEDGER_CONTROL_AUTHORITY,
    PRODUCTION_UNFREEZE_ENABLED,
    Checkpoint,
    CheckpointError,
    CheckpointReceipt,
    CheckpointRequest,
    ControlRejectionReceipt,
    FreezeError,
    FreezeReceipt,
    FreezeRequest,
    FreezeStateUnavailable,
    IntegrationError,
    OpaqueRef,
)
from governance_integration.device_controller import (
    DEVICE_CONTROL_ENV,
    CheckpointAuthorityAdapter,
    DeviceControllerAdapter,
    build_device_control_adapters,
    device_control_enabled,
)

NOW = "2026-12-06T00:00:00Z"


class FakeControlLedger:
    """Minimal fake of the four-method Team A interface listed in the B32 doc."""

    def __init__(self) -> None:
        self.frozen = False
        self.control_seq = 0
        self.controls = []
        self.checkpoints = {}
        self.reject_control = False
        self.reject_checkpoint = False
        self.fail_reads = False
        self.bad_state = False
        self.calls = []

    @staticmethod
    def rejection(control_id, action, device_id, reason_code):
        return {
            "schema_version": "control-rejection-receipt/v1",
            "control_id": control_id,
            "action": action,
            "device_id": device_id,
            "reason_code": reason_code,
            "created_at": NOW,
            "accepted": False,
            "backend_private": "must not escape",
        }

    def append_control(self, request):
        self.calls.append(("append_control", request))
        self.controls.append(request)
        if self.reject_control:
            return self.rejection(request["control_id"], request["action"], request["device_id"], "ledger_frozen")
        self.control_seq += 1
        self.frozen = True
        return {
            "schema_version": "freeze-receipt/v1",
            "freeze_id": request["control_id"],
            "device_id": request["device_id"],
            "action": request["action"],
            "authorization_ref": None,
            "reason": request["reason"],
            "accepted": True,
            "state": "frozen",
            "reason_code": "ok",
            "control_seq": self.control_seq,
            "created_at": NOW,
        }

    def read_control_state(self, device_id):
        self.calls.append(("read_control_state", device_id))
        if self.fail_reads:
            raise OSError("authority unavailable")
        return {"frozen": "unknown" if self.bad_state else self.frozen}

    def append_checkpoint(self, checkpoint):
        self.calls.append(("append_checkpoint", checkpoint))
        ref = OpaqueRef(**checkpoint["checkpoint_ref"])
        control_id = f"checkpoint:{ref.local_id}"
        if self.reject_checkpoint:
            return self.rejection(control_id, "checkpoint", checkpoint["device_id"], "checkpoint_ref_conflict")
        previous = self.checkpoints.get(ref)
        if previous is not None:
            if previous != checkpoint:
                return self.rejection(control_id, "checkpoint", checkpoint["device_id"], "checkpoint_ref_conflict")
            return {**previous, "accepted": True, "reason_code": "idempotent_replay"}
        self.control_seq += 1
        receipt = {
            "schema_version": "checkpoint-receipt/v1",
            **checkpoint,
            "accepted": True,
            "reason_code": "ok",
            "control_seq": self.control_seq,
            "created_at": NOW,
        }
        self.checkpoints[ref] = {
            "schema_version": "i1-checkpoint-control/v1",
            **checkpoint,
            "control_seq": self.control_seq,
            "created_at": NOW,
        }
        return receipt

    def read_checkpoint(self, checkpoint_ref, expected_device_id):
        self.calls.append(("read_checkpoint", checkpoint_ref, expected_device_id))
        value = self.checkpoints.get(OpaqueRef(**checkpoint_ref))
        if value is None or value["device_id"] != expected_device_id:
            raise CheckpointError("checkpoint_not_found_or_device_mismatch")
        return value


def freeze_request(control_id="freeze-1"):
    return FreezeRequest(
        control_id=control_id,
        device_id=LEDGER_CONTROL_AUTHORITY,
        action="freeze",
        actor="team-b-test",
        reason="B32 test",
    )


def checkpoint_request():
    return CheckpointRequest(
        checkpoint_ref=OpaqueRef(copy_id="copy", source_id="source", local_id="cp-1"),
        device_id=LEDGER_CONTROL_AUTHORITY,
        through_local_seq=7,
        inventory_ref=OpaqueRef(copy_id="copy", source_id="source", local_id="inventory-1"),
    )


class SwitchTests(unittest.TestCase):
    def test_default_off_and_only_explicit_values_on(self):
        self.assertFalse(device_control_enabled({}))
        self.assertFalse(device_control_enabled({DEVICE_CONTROL_ENV: "0"}))
        self.assertFalse(device_control_enabled({DEVICE_CONTROL_ENV: "enabled"}))
        for value in ("1", "true", "ON", " yes "):
            self.assertTrue(device_control_enabled({DEVICE_CONTROL_ENV: value}))

    def test_shared_wiring_switch_is_the_only_opt_in(self):
        self.assertEqual(DEVICE_CONTROL_ENV, "SIH_GOVERNANCE_V04_WIRING")
        self.assertTrue(device_control_enabled({"SIH_GOVERNANCE_V04_WIRING": "1"}))
        self.assertFalse(
            device_control_enabled({"SIH_GOVERNANCE_V04_WIRING_DEVICE_CONTROL": "1"})
        )

    def test_default_off_does_not_touch_ledger(self):
        ledger = FakeControlLedger()
        self.assertIsNone(build_device_control_adapters(ledger, environ={}))
        self.assertEqual(ledger.calls, [])

    def test_factory_reads_process_environment_when_environ_omitted(self):
        ledger = FakeControlLedger()
        with mock.patch.dict(os.environ, {DEVICE_CONTROL_ENV: "1"}, clear=True):
            adapters = build_device_control_adapters(ledger)
        self.assertIsNotNone(adapters)
        self.assertIsInstance(adapters[0], DeviceControllerAdapter)
        self.assertIsInstance(adapters[1], CheckpointAuthorityAdapter)
        self.assertEqual(ledger.calls, [])

    def test_explicit_environ_does_not_fall_back_to_process_environment(self):
        ledger = FakeControlLedger()
        with mock.patch.dict(os.environ, {DEVICE_CONTROL_ENV: "1"}, clear=True):
            self.assertIsNone(build_device_control_adapters(ledger, environ={}))
        self.assertEqual(ledger.calls, [])

    def test_enabled_without_team_a_interface_fails_closed(self):
        with self.assertRaises(IntegrationError):
            build_device_control_adapters(None, environ={DEVICE_CONTROL_ENV: "1"})

    def test_enabled_builds_both_protocol_adapters(self):
        ledger = FakeControlLedger()
        controller, authority = build_device_control_adapters(
            ledger, environ={DEVICE_CONTROL_ENV: "1"}
        )
        self.assertIsInstance(controller, DeviceControllerAdapter)
        self.assertIsInstance(authority, CheckpointAuthorityAdapter)


class DeviceControllerTests(unittest.TestCase):
    def setUp(self):
        self.ledger = FakeControlLedger()
        self.controller = DeviceControllerAdapter(self.ledger)

    def test_missing_or_partial_team_a_interface_fails_closed(self):
        with self.assertRaises(FreezeError):
            DeviceControllerAdapter(None)
        with self.assertRaises(FreezeError):
            DeviceControllerAdapter(object())

    def test_freeze_delegates_full_request_and_returns_accepted_receipt(self):
        request = freeze_request()
        receipt = self.controller.freeze(request)
        self.assertIsInstance(receipt, FreezeReceipt)
        self.assertTrue(receipt.accepted)
        self.assertEqual(receipt.control_seq, 1)
        self.assertEqual(self.ledger.controls[0]["control_id"], request.control_id)
        self.assertEqual(self.ledger.controls[0]["decision_slots"], [])
        self.assertTrue(self.controller.is_frozen())

    def test_rejection_is_exactly_independent_six_field_shape(self):
        self.ledger.reject_control = True
        receipt = self.controller.freeze(freeze_request())
        self.assertIsInstance(receipt, ControlRejectionReceipt)
        self.assertEqual(
            {field.name for field in dataclasses.fields(receipt)},
            {"schema_version", "control_id", "action", "device_id", "reason_code", "created_at"},
        )
        self.assertEqual(receipt.reason_code, "ledger_frozen")
        self.assertFalse(hasattr(receipt, "backend_private"))

    def test_mismatched_rejection_binding_fails_closed(self):
        self.ledger.reject_control = True
        original = self.ledger.append_control

        def wrong(request):
            value = original(request)
            value["device_id"] = "other-device"
            return value

        self.ledger.append_control = wrong
        with self.assertRaises(FreezeError):
            self.controller.freeze(freeze_request())

    def test_missing_accepted_field_or_malformed_receipt_fails_closed(self):
        original = self.ledger.append_control

        def malformed(request):
            value = original(request)
            del value["accepted"]
            return value

        self.ledger.append_control = malformed
        with self.assertRaises(FreezeError):
            self.controller.freeze(freeze_request())

    def test_backend_exception_returns_independent_rejection_receipt(self):
        self.ledger.append_control = lambda request: (_ for _ in ()).throw(OSError("secret"))
        receipt = self.controller.freeze(freeze_request())
        self.assertIsInstance(receipt, ControlRejectionReceipt)
        self.assertEqual(receipt.schema_version, "control-rejection-receipt/v1")
        self.assertEqual(receipt.reason_code, "freeze_unconfirmed")
        self.assertNotIn("secret", repr(receipt))

    def test_backend_timeout_returns_independent_rejection_receipt(self):
        self.ledger.append_control = lambda request: (_ for _ in ()).throw(TimeoutError("timeout"))
        receipt = self.controller.freeze(freeze_request())
        self.assertIsInstance(receipt, ControlRejectionReceipt)
        self.assertEqual(receipt.schema_version, "control-rejection-receipt/v1")
        self.assertEqual(receipt.reason_code, "timeout")

    def test_unknown_freeze_state_fails_closed(self):
        self.ledger.bad_state = True
        with self.assertRaises(FreezeStateUnavailable):
            self.controller.is_frozen()
        self.ledger.fail_reads = True
        with self.assertRaises(FreezeStateUnavailable):
            self.controller.is_frozen()

    def test_production_unfreeze_is_rejected_without_backend_call(self):
        self.assertIs(PRODUCTION_UNFREEZE_ENABLED, False)
        request = FreezeRequest(
            control_id="unfreeze-1",
            device_id=LEDGER_CONTROL_AUTHORITY,
            action="unfreeze",
            actor="team-b-test",
            authorization_ref="grant-1",
        )
        receipt = self.controller.unfreeze(request)
        self.assertIsInstance(receipt, ControlRejectionReceipt)
        self.assertEqual(receipt.reason_code, "authorization_required")
        self.assertEqual(self.ledger.calls, [])


class CheckpointAuthorityTests(unittest.TestCase):
    def setUp(self):
        self.ledger = FakeControlLedger()
        self.authority = CheckpointAuthorityAdapter(self.ledger)

    def test_missing_or_partial_team_a_interface_fails_closed(self):
        with self.assertRaises(CheckpointError):
            CheckpointAuthorityAdapter(None)
        with self.assertRaises(CheckpointError):
            CheckpointAuthorityAdapter(object())

    def test_write_and_read_round_trip(self):
        request = checkpoint_request()
        receipt = self.authority.write_checkpoint(request)
        self.assertIsInstance(receipt, CheckpointReceipt)
        self.assertTrue(receipt.accepted)
        checkpoint = self.authority.read_checkpoint(request.checkpoint_ref, request.device_id)
        self.assertIsInstance(checkpoint, Checkpoint)
        self.assertEqual(checkpoint.through_local_seq, 7)
        self.assertEqual(checkpoint.control_seq, receipt.control_seq)

    def test_checkpoint_rejection_keeps_six_field_shape(self):
        self.ledger.reject_checkpoint = True
        receipt = self.authority.write_checkpoint(checkpoint_request())
        self.assertIsInstance(receipt, ControlRejectionReceipt)
        self.assertEqual(len(dataclasses.asdict(receipt)), 6)
        self.assertEqual(receipt.reason_code, "checkpoint_ref_conflict")

    def test_backend_exception_returns_independent_rejection_receipt(self):
        self.ledger.append_checkpoint = lambda checkpoint: (_ for _ in ()).throw(OSError("secret"))
        receipt = self.authority.write_checkpoint(checkpoint_request())
        self.assertIsInstance(receipt, ControlRejectionReceipt)
        self.assertEqual(receipt.schema_version, "control-rejection-receipt/v1")
        self.assertEqual(receipt.control_id, "checkpoint:cp-1")
        self.assertEqual(receipt.action, "checkpoint")
        self.assertEqual(receipt.reason_code, "checkpoint_unconfirmed")
        self.assertNotIn("secret", repr(receipt))

    def test_backend_timeout_returns_independent_rejection_receipt(self):
        self.ledger.append_checkpoint = lambda checkpoint: (_ for _ in ()).throw(TimeoutError("timeout"))
        receipt = self.authority.write_checkpoint(checkpoint_request())
        self.assertIsInstance(receipt, ControlRejectionReceipt)
        self.assertEqual(receipt.schema_version, "control-rejection-receipt/v1")
        self.assertEqual(receipt.control_id, "checkpoint:cp-1")
        self.assertEqual(receipt.action, "checkpoint")
        self.assertEqual(receipt.reason_code, "timeout")

    def test_read_wrong_device_and_missing_checkpoint_fail_closed(self):
        request = checkpoint_request()
        self.authority.write_checkpoint(request)
        with self.assertRaises(CheckpointError):
            self.authority.read_checkpoint(request.checkpoint_ref, "other-device")
        with self.assertRaises(CheckpointError):
            self.authority.read_checkpoint(
                OpaqueRef(copy_id="copy", source_id="source", local_id="missing"),
                request.device_id,
            )

    def test_malformed_checkpoint_read_fails_closed(self):
        request = checkpoint_request()
        self.authority.write_checkpoint(request)
        original = self.ledger.read_checkpoint

        def malformed(ref, device_id):
            value = dict(original(ref, device_id))
            value["control_seq"] = True
            return value

        self.ledger.read_checkpoint = malformed
        with self.assertRaises(CheckpointError):
            self.authority.read_checkpoint(request.checkpoint_ref, request.device_id)


class ReadCheckpointContractTests(unittest.TestCase):
    ROOT = Path(
        "/Users/moc/workspaces/SiAgent/experiments/rigs/redesign-2026-12-05/"
        "contract-rounds/artifacts/v0.4-candidate-r6"
    )

    @classmethod
    def setUpClass(cls):
        schema = json.loads((cls.ROOT / "schemas/i2-read-checkpoint-v2.schema.json").read_text())
        checkpoint_schema = json.loads(
            (cls.ROOT / "schemas/i1-checkpoint-control-v1.schema.json").read_text()
        )
        registry = Registry().with_resource(
            "i1-checkpoint-control-v1.schema.json",
            Resource.from_contents(checkpoint_schema),
        )
        cls.validator = Draft202012Validator(schema, registry=registry)

    def setUp(self):
        self.ledger = FakeControlLedger()
        self.authority = CheckpointAuthorityAdapter(self.ledger)
        self.checkpoint_request = checkpoint_request()
        self.authority.write_checkpoint(self.checkpoint_request)
        self.request = {
            "schema_version": "i2-read-checkpoint-request/v2",
            "checkpoint_ref": self.checkpoint_request.checkpoint_ref.to_dict(),
            "expected_device_id": self.checkpoint_request.device_id,
        }

    def read(self):
        return device_control_module.read_checkpoint(self.request, self.authority)

    def test_valid_request_and_result_match_candidate_schemas(self):
        self.validator.validate(self.request)
        result = self.read()
        self.validator.validate(result)
        self.assertEqual(set(result), {"schema_version", "authority", "checkpoint"})
        self.assertEqual(result["schema_version"], "i2-read-checkpoint-result/v2")
        self.assertEqual(result["authority"], "i1")
        self.assertEqual(result["checkpoint"]["checkpoint_ref"], self.request["checkpoint_ref"])

    def test_extra_request_field_is_schema_invalid_and_rejected_before_reader(self):
        self.request["checkpoint"] = self.authority.read_checkpoint(
            self.checkpoint_request.checkpoint_ref, self.checkpoint_request.device_id
        )
        self.assertFalse(self.validator.is_valid(self.request))
        before = len(self.ledger.calls)
        with self.assertRaises(CheckpointError):
            self.read()
        self.assertEqual(len(self.ledger.calls), before)

    def test_caller_supplied_checkpoint_ref_object_is_rejected(self):
        self.request["checkpoint_ref"] = self.checkpoint_request.checkpoint_ref
        self.assertFalse(self.validator.is_valid(self.request))
        with self.assertRaises(CheckpointError):
            self.read()

    def test_reader_ref_or_device_mismatch_is_rejected(self):
        original = self.authority.read_checkpoint

        def wrong_ref(ref, device_id):
            return original(
                OpaqueRef(copy_id="copy", source_id="source", local_id="other"), device_id
            )

        self.authority.read_checkpoint = wrong_ref
        with self.assertRaises(CheckpointError):
            self.read()
        self.authority.read_checkpoint = original

        def wrong_device(ref, device_id):
            return original(ref, "other-device")

        self.authority.read_checkpoint = wrong_device
        with self.assertRaises(CheckpointError):
            self.read()

    def test_missing_or_non_authority_reader_is_rejected(self):
        with self.assertRaises(CheckpointError):
            device_control_module.read_checkpoint(self.request, None)
        with self.assertRaises(CheckpointError):
            device_control_module.read_checkpoint(self.request, object())


if __name__ == "__main__":
    unittest.main()

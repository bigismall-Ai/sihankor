#!/usr/bin/env python3
"""B30 fake-core tests for the fail-closed ledger appender adapter."""
from __future__ import annotations

import inspect
import json
import unittest
from contextlib import contextmanager
from dataclasses import dataclass, replace
from typing import Any

from governance_integration.contracts import (
    AppendEnvelope,
    AppendError,
    CommitUncertain,
    DeviceEventRef,
    ParentRef,
)
from governance_integration.ledger_appender import (
    LEDGER_APPENDER_ENV,
    LedgerEventAppender,
    build_ledger_event_appender,
    ledger_appender_enabled,
)


DEFAULT_EVENT_TIME = "2026-12-06T12:34:56Z"


@dataclass(frozen=True)
class FakeRequest:
    op_id: str
    actor: str
    content: Any
    device: str
    stream: str
    object_key: str | None
    expected_version: int | None
    parents: tuple[str, ...]
    event_class: str
    time: str
    state: str
    external: bool
    auth_ref: str | None
    event_type: str


@dataclass(frozen=True)
class LegacyRequest:
    op_id: str
    actor: str
    content: Any
    device: str
    stream: str
    object_key: str | None
    expected_version: int | None
    parents: tuple[str, ...]
    event_class: str
    time: str
    state: str
    external: bool
    auth_ref: str | None


@dataclass(frozen=True)
class FakeEvent:
    stream: str
    seq: int
    op_id: str
    actor: str
    device: str
    auth_ref: str | None
    expected_version: int | None
    content: Any
    content_type: str
    parents: tuple[str, ...]
    event_class: str
    time: str
    object_key: str | None
    state: str
    external: bool
    event_type: str
    local_seq: int
    events_id: int


@dataclass(frozen=True)
class FakeResult:
    event: FakeEvent | None
    created: bool
    state: str
    reason_code: str


def _content_type(content: Any) -> str:
    if isinstance(content, bytes):
        return "bytes"
    if isinstance(content, str):
        return "text"
    return "json"


class FakeLedger:
    def __init__(self, writer_id: str = "device-A") -> None:
        self.writer_id = writer_id
        self.requests: list[FakeRequest] = []
        self.events: list[FakeEvent] = []
        self.results: list[FakeResult] = []
        self._by_op: dict[str, FakeRequest] = {}
        self._stream_seq: dict[str, int] = {}
        self._local_seq = 0
        self.event_overrides: dict[str, Any] = {}
        self.result_overrides: dict[str, Any] = {}
        self.reject_reason: str | None = None
        self.append_error: BaseException | None = None
        self.preview_calls = 0
        self.transaction_entries = 0
        self.transaction_exits = 0

    def append(self, request: FakeRequest) -> FakeResult:
        self.requests.append(request)
        if self.append_error is not None:
            raise self.append_error
        if self.reject_reason is not None:
            result = FakeResult(None, False, "REJECTED", self.reject_reason)
            self.results.append(result)
            return result
        previous = self._by_op.get(request.op_id)
        if previous is not None:
            if previous != request:
                result = FakeResult(None, False, "REJECTED", "op_id_reuse")
                self.results.append(result)
                return result
            event = next(event for event in self.events if event.op_id == request.op_id)
            result = FakeResult(event, False, event.state, "idempotent_replay")
            self.results.append(result)
            return result

        self._stream_seq[request.stream] = self._stream_seq.get(request.stream, 0) + 1
        self._local_seq += 1
        event = FakeEvent(
            stream=request.stream,
            seq=self._stream_seq[request.stream],
            op_id=request.op_id,
            actor=request.actor,
            device=request.device,
            auth_ref=request.auth_ref,
            expected_version=request.expected_version,
            content=request.content,
            content_type=_content_type(request.content),
            parents=request.parents,
            event_class=request.event_class,
            time=request.time or DEFAULT_EVENT_TIME,
            object_key=request.object_key,
            state=request.state,
            external=request.external,
            event_type=request.event_type,
            local_seq=self._local_seq,
            events_id=self._local_seq,
        )
        event = replace(event, **self.event_overrides)
        result = FakeResult(event, True, event.state, "ok")
        result = replace(result, **self.result_overrides)
        self.events.append(event)
        self.results.append(result)
        self._by_op[request.op_id] = request
        return result

    def preview_next_ref(self, stream: str, *, offset: int = 0) -> DeviceEventRef:
        self.preview_calls += 1
        return DeviceEventRef(self.writer_id, self._local_seq + offset + 1)

    @contextmanager
    def transaction(self):
        self.transaction_entries += 1
        snapshot = (
            list(self.requests),
            list(self.events),
            list(self.results),
            dict(self._by_op),
            dict(self._stream_seq),
            self._local_seq,
        )
        try:
            yield self
        except BaseException:
            (
                self.requests,
                self.events,
                self.results,
                self._by_op,
                self._stream_seq,
                self._local_seq,
            ) = snapshot
            raise
        finally:
            self.transaction_exits += 1


class UntouchableCore:
    def __getattribute__(self, name: str) -> Any:
        raise AssertionError(f"disabled factory touched core: {name}")


def envelope(op_id: str = "op-1", **overrides: Any) -> AppendEnvelope:
    values: dict[str, Any] = {
        "op_id": op_id,
        "actor": "executor",
        "event_type": "test.event",
        "event_class": "synthetic",
        "device": "device-A",
        "stream": "stream-A",
        "time": "2026-12-06T00:00:00Z",
        "content_type": "bytes",
        "content": b"payload",
    }
    values.update(overrides)
    return AppendEnvelope(**values)


def parent(*, device: str = "device-A", local_seq: int = 1, stream: str = "stream-A", seq: int = 1) -> ParentRef:
    return ParentRef(device, local_seq, stream, seq)


class SwitchTests(unittest.TestCase):
    def test_flag_values_and_default_off(self) -> None:
        self.assertFalse(ledger_appender_enabled({}))
        self.assertFalse(ledger_appender_enabled({LEDGER_APPENDER_ENV: "0"}))
        self.assertFalse(ledger_appender_enabled({LEDGER_APPENDER_ENV: "yes"}))
        self.assertTrue(ledger_appender_enabled({LEDGER_APPENDER_ENV: "1"}))
        self.assertTrue(ledger_appender_enabled({LEDGER_APPENDER_ENV: " on "}))

    def test_disabled_factory_does_not_touch_core(self) -> None:
        self.assertIsNone(build_ledger_event_appender(UntouchableCore(), environ={}))

    def test_enabled_factory_builds_adapter(self) -> None:
        core = FakeLedger()
        adapter = build_ledger_event_appender(
            core,
            environ={LEDGER_APPENDER_ENV: "1"},
            request_type=FakeRequest,
        )
        self.assertIsInstance(adapter, LedgerEventAppender)
        self.assertEqual(adapter.writer_id, "device-A")

    def test_enabled_factory_requires_core(self) -> None:
        with self.assertRaises(AppendError) as caught:
            build_ledger_event_appender(None, enabled=True, request_type=FakeRequest)
        self.assertEqual(caught.exception.reason_code, "ledger_required")
        with self.assertRaises(AppendError) as caught:
            build_ledger_event_appender(FakeLedger(), enabled=True)
        self.assertEqual(caught.exception.reason_code, "core_request_type_required")


class RequestMappingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.core = FakeLedger()
        self.adapter = LedgerEventAppender(self.core, request_type=FakeRequest)

    def test_maps_every_envelope_field_without_dropping_event_type(self) -> None:
        value = envelope(
            parents=(parent(),),
            object_key="object-1",
            expected_version=0,
        )
        request = self.adapter.to_append_request(value)
        self.assertIsInstance(request, FakeRequest)
        self.assertEqual(request.event_type, value.event_type)
        self.assertEqual(request.parents, ("stream-A:1",))
        self.assertEqual(request.content, b"payload")
        self.assertEqual(request.object_key, "object-1")
        self.assertEqual(request.expected_version, 0)

    def test_text_and_json_content_are_decoded_for_core_encoding(self) -> None:
        text = self.adapter.to_append_request(envelope(content_type="text", content="hello".encode()))
        self.assertEqual(text.content, "hello")
        encoded = b'{"a":1,"b":2}'
        structured = self.adapter.to_append_request(
            envelope(content_type="json", content=encoded)
        )
        self.assertEqual(structured.content, {"a": 1, "b": 2})

    def test_cross_device_parent_is_rejected_before_core_call(self) -> None:
        value = envelope(parents=(parent(device="device-B"),))
        with self.assertRaises(AppendError) as caught:
            self.adapter.to_append_request(value)
        self.assertEqual(caught.exception.reason_code, "cross_device_parent")
        with self.assertRaises(AppendError) as caught:
            with self.adapter.transaction():
                self.adapter._append_envelope(value)
        self.assertEqual(caught.exception.reason_code, "cross_device_parent")
        self.assertEqual(self.core.requests, [])

    def test_invalid_content_encodings_fail_closed(self) -> None:
        cases = (
            (envelope(content_type="text", content=b"\xff"), "invalid_content_encoding"),
            (envelope(content_type="json", content=b"{"), "invalid_json_content"),
            (
                envelope(content_type="json", content=b'{"b":2,"a":1}'),
                "non_canonical_json_content",
            ),
        )
        for value, reason in cases:
            with self.subTest(reason=reason):
                with self.assertRaises(AppendError) as caught:
                    self.adapter.to_append_request(value)
                self.assertEqual(caught.exception.reason_code, reason)

    def test_missing_core_request_support_fails_closed(self) -> None:
        with self.assertRaises(AppendError) as caught:
            LedgerEventAppender(self.core)
        self.assertEqual(caught.exception.reason_code, "core_request_type_required")

        adapter = LedgerEventAppender(self.core, request_type=LegacyRequest)
        with self.assertRaises(AppendError) as caught:
            adapter.to_append_request(envelope())
        self.assertEqual(caught.exception.reason_code, "core_event_type_required")

    def test_request_that_silently_ignores_event_type_fails_closed(self) -> None:
        class IgnoringRequest:
            def __init__(self, **kwargs: Any) -> None:
                self.kwargs = kwargs

        adapter = LedgerEventAppender(self.core, request_type=IgnoringRequest)
        with self.assertRaises(AppendError) as caught:
            adapter.to_append_request(envelope())
        self.assertEqual(caught.exception.reason_code, "core_event_type_required")

    def test_device_mismatch_is_rejected(self) -> None:
        with self.assertRaises(AppendError) as caught:
            with self.adapter.transaction():
                self.adapter._append_envelope(envelope(device="device-B"))
        self.assertEqual(caught.exception.reason_code, "device_mismatch")
        self.assertEqual(self.core.requests, [])


class AppendTests(unittest.TestCase):
    def setUp(self) -> None:
        self.core = FakeLedger()
        self.adapter = LedgerEventAppender(self.core, request_type=FakeRequest)

    def append_envelope(self, value: AppendEnvelope):
        with self.adapter.transaction():
            return self.adapter._append_envelope(value)

    def test_append_returns_verified_receipt_and_canonical_bytes(self) -> None:
        value = envelope(parents=(parent(),))
        receipt = self.append_envelope(value)
        self.assertTrue(receipt.accepted)
        self.assertTrue(receipt.created)
        self.assertEqual(receipt.event_ref, DeviceEventRef("device-A", 1))
        self.assertEqual(receipt.stream, "stream-A")
        self.assertEqual(receipt.seq, 1)
        self.assertEqual(receipt.record_id, "op-1")
        self.assertEqual(receipt.event_time, value.time)
        decoded = json.loads(receipt.first_receipt_bytes)
        self.assertEqual(decoded["op_id"], "op-1")
        self.assertEqual(decoded["event_ref"], {"device_id": "device-A", "local_seq": 1})
        self.assertEqual(decoded["record_id"], "op-1")
        self.assertEqual(decoded["event_time"], value.time)

    def test_idempotent_replay_keeps_first_event_location(self) -> None:
        first = self.append_envelope(envelope())
        second = self.append_envelope(envelope())
        self.assertTrue(first.created)
        self.assertFalse(second.created)
        self.assertEqual(second.reason_code, "idempotent_replay")
        self.assertEqual(second.event_ref, first.event_ref)
        self.assertEqual(second.record_id, first.record_id)
        self.assertEqual(second.event_time, first.event_time)
        self.assertEqual(len(self.core.events), 1)

    def test_core_rejection_raises_with_original_reason(self) -> None:
        self.core.reject_reason = "ledger_frozen"
        with self.assertRaises(AppendError) as caught:
            self.append_envelope(envelope())
        self.assertEqual(caught.exception.reason_code, "ledger_frozen")
        self.assertEqual(self.core.events, [])

    def test_core_append_exception_is_not_swallowed(self) -> None:
        self.core.append_error = RuntimeError("core failed")
        with self.assertRaisesRegex(RuntimeError, "core failed"):
            self.append_envelope(envelope())
        self.assertEqual(self.core.transaction_entries, 1)
        self.assertEqual(self.core.events, [])

    def test_post_write_event_mismatches_are_uncertain_and_roll_back(self) -> None:
        cases = (
            ({"event_type": "other.event"}, "core_event_type_mismatch"),
            ({"local_seq": None}, "core_local_seq_required"),
            ({"content_type": "text"}, "core_content_type_mismatch"),
            ({"state": "ABORTED"}, "core_state_mismatch"),
            ({"parents": ("stream-A:99",)}, "core_parent_mismatch"),
            ({"content": b"changed"}, "core_content_mismatch"),
            ({"device": "device-B"}, "core_device_mismatch"),
        )
        for overrides, reason in cases:
            with self.subTest(reason=reason):
                core = FakeLedger()
                core.event_overrides = overrides
                core.result_overrides = {"state": "COMMITTED", "reason_code": "ok"}
                adapter = LedgerEventAppender(core, request_type=FakeRequest)
                with self.assertRaises(CommitUncertain) as caught:
                    with adapter.transaction():
                        adapter._append_envelope(envelope())
                self.assertEqual(caught.exception.reason_code, reason)
                self.assertEqual(len(core.events), 0)
                self.assertEqual(core.transaction_entries, 1)

    def test_result_state_mismatch_is_uncertain(self) -> None:
        self.core.result_overrides = {
            "state": "UNKNOWN",
            "reason_code": "unknown_requires_manual_resolution",
        }
        with self.assertRaises(CommitUncertain) as caught:
            self.append_envelope(envelope())
        self.assertEqual(caught.exception.reason_code, "unknown_requires_manual_resolution")
        self.assertEqual(self.core.events, [])

    def test_missing_event_content_type_is_uncertain(self) -> None:
        self.core.event_overrides = {"content_type": None}
        with self.assertRaises(CommitUncertain) as caught:
            self.append_envelope(envelope())
        self.assertEqual(caught.exception.reason_code, "core_content_type_mismatch")
        self.assertEqual(self.core.events, [])

    def test_committed_non_replay_without_creation_is_invalid(self) -> None:
        self.core.result_overrides = {"created": False, "reason_code": "unexpected"}
        with self.assertRaises(CommitUncertain) as caught:
            self.append_envelope(envelope())
        self.assertEqual(caught.exception.reason_code, "core_result_invalid")
        self.assertEqual(self.core.events, [])

    def test_applying_and_aborted_are_not_successful(self) -> None:
        for state in ("APPLYING", "ABORTED"):
            with self.subTest(state=state):
                core = FakeLedger()
                core.result_overrides = {"state": state}
                adapter = LedgerEventAppender(core, request_type=FakeRequest)
                with self.assertRaises(AppendError) as caught:
                    with adapter.transaction():
                        adapter._append_envelope(
                            envelope(external=True, state=state)
                        )
                self.assertEqual(caught.exception.reason_code, "core_state_not_committed")
                self.assertEqual(core.events, [])


class PreviewAndTransactionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.core = FakeLedger()
        self.adapter = LedgerEventAppender(self.core, request_type=FakeRequest)

    def test_preview_is_read_only_and_honors_offset(self) -> None:
        ref = self.adapter.preview_next_ref("stream-A", offset=2)
        self.assertEqual(ref, DeviceEventRef("device-A", 3))
        self.assertEqual(self.core.events, [])
        self.assertEqual(self.core.preview_calls, 1)

    def test_preview_rejects_invalid_arguments(self) -> None:
        for stream, offset, reason in (
            ("", 0, "invalid_stream"),
            ("stream-A", -1, "invalid_offset"),
            ("stream-A", True, "invalid_offset"),
        ):
            with self.subTest(reason=reason):
                with self.assertRaises(AppendError) as caught:
                    self.adapter.preview_next_ref(stream, offset=offset)
                self.assertEqual(caught.exception.reason_code, reason)

    def test_missing_core_preview_fails_closed(self) -> None:
        class NoPreviewLedger(FakeLedger):
            preview_next_ref = None

        adapter = LedgerEventAppender(NoPreviewLedger(), request_type=FakeRequest)
        with self.assertRaises(AppendError) as caught:
            adapter.preview_next_ref("stream-A")
        self.assertEqual(caught.exception.reason_code, "core_preview_next_ref_required")

    def test_transaction_commits_on_normal_exit(self) -> None:
        with self.adapter.transaction() as core:
            self.assertIs(core, self.core)
            self.adapter._append_envelope(envelope())
        self.assertEqual(len(self.core.events), 1)
        self.assertEqual(self.core.transaction_entries, 1)
        self.assertEqual(self.core.transaction_exits, 1)

    def test_transaction_rolls_back_on_exception(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "abort"):
            with self.adapter.transaction():
                self.adapter._append_envelope(envelope())
                raise RuntimeError("abort")
        self.assertEqual(self.core.events, [])
        self.assertEqual(self.core.requests, [])
        self.assertEqual(self.core.transaction_exits, 1)

    def test_nested_transactions_use_savepoints_and_keep_append_valid(self) -> None:
        with self.adapter.transaction():
            with self.adapter.transaction():
                self.adapter._append_envelope(envelope())
        self.assertEqual(len(self.core.events), 1)
        self.assertEqual(self.core.transaction_entries, 2)
        self.assertEqual(self.core.transaction_exits, 2)

    def test_transaction_removed_after_construction_fails_closed(self) -> None:
        self.core.transaction = None
        with self.assertRaises(AppendError) as caught:
            with self.adapter.transaction():
                self.fail("body must not run")
        self.assertEqual(caught.exception.reason_code, "transaction_required")

    def test_missing_core_transaction_fails_at_construction(self) -> None:
        class NoTransactionLedger(FakeLedger):
            transaction = None

        with self.assertRaises(AppendError) as caught:
            LedgerEventAppender(NoTransactionLedger(), request_type=FakeRequest)
        self.assertEqual(caught.exception.reason_code, "transaction_required")

    def test_non_context_manager_transaction_fails_closed(self) -> None:
        class BadTransactionLedger(FakeLedger):
            def transaction(self):
                return object()

        adapter = LedgerEventAppender(BadTransactionLedger(), request_type=FakeRequest)
        with self.assertRaises(AppendError) as caught:
            with adapter.transaction():
                self.fail("body must not run")
        self.assertEqual(caught.exception.reason_code, "transaction_required")


class PublicAppendTests(unittest.TestCase):
    def setUp(self) -> None:
        self.core = FakeLedger()
        self.adapter = LedgerEventAppender(self.core, request_type=FakeRequest)

    def append(self, payload: Any = b"payload", **overrides: Any):
        values: dict[str, Any] = {
            "op_id": "public-1",
            "actor": "executor",
            "auth_ref": None,
            "event_class": "synthetic",
            "stream": "stream-A",
            "parents": (),
            "device": "device-A",
        }
        values.update(overrides)
        with self.adapter.transaction():
            return self.adapter.append("test.event", payload, **values)

    def test_public_append_preserves_payload_content_types(self) -> None:
        for payload, content_type in (
            (b"\x00\xff", "bytes"),
            ("hello", "text"),
            ({"b": 2, "a": 1}, "json"),
        ):
            with self.subTest(content_type=content_type):
                core = FakeLedger()
                adapter = LedgerEventAppender(core, request_type=FakeRequest)
                with adapter.transaction():
                    adapter.append(
                        "test.event",
                        payload,
                        op_id=f"op-{content_type}",
                        actor="executor",
                        auth_ref=None,
                        event_class="synthetic",
                        stream="stream-A",
                        parents=(),
                        device="device-A",
                    )
                self.assertEqual(core.events[-1].content_type, content_type)

    def test_public_append_normalizes_parent_refs_and_stream_seq_strings(self) -> None:
        receipt = self.append(parents=(parent(), "stream-B:2"))
        self.assertTrue(receipt.accepted)
        self.assertEqual(self.core.requests[-1].parents, ("stream-A:1", "stream-B:2"))

    def test_public_append_rejects_cross_device_parent_before_core_call(self) -> None:
        with self.assertRaises(AppendError) as caught:
            self.append(parents=(parent(device="device-B"),))
        self.assertEqual(caught.exception.reason_code, "cross_device_parent")
        self.assertEqual(self.core.requests, [])

    def test_production_requires_auth_ref_and_other_classes_forbid_it(self) -> None:
        with self.assertRaises(AppendError) as caught:
            self.append(event_class="production")
        self.assertEqual(caught.exception.reason_code, "auth_ref_required")
        with self.assertRaises(AppendError) as caught:
            self.append(auth_ref="grant-1")
        self.assertEqual(caught.exception.reason_code, "invalid_auth_ref")
        receipt = self.append(event_class="production", auth_ref="grant-1")
        self.assertTrue(receipt.accepted)
        self.assertEqual(self.core.events[-1].auth_ref, "grant-1")

    def test_public_idempotent_replay_returns_first_receipt(self) -> None:
        first = self.append(op_id="same-op")
        second = self.append(op_id="same-op")
        self.assertTrue(first.created)
        self.assertFalse(second.created)
        self.assertEqual(second.reason_code, "idempotent_replay")
        self.assertEqual(second.stream, first.stream)
        self.assertEqual(second.seq, first.seq)
        self.assertEqual(second.record_id, first.record_id)
        self.assertEqual(second.event_time, first.event_time)
        self.assertEqual(len(self.core.events), 1)

    def test_public_append_outside_transaction_fails_closed(self) -> None:
        with self.assertRaises(AppendError) as caught:
            self.adapter.append(
                "test.event",
                b"payload",
                op_id="outside",
                actor="executor",
                auth_ref=None,
                event_class="synthetic",
                stream="stream-A",
                parents=(),
                device="device-A",
            )
        self.assertEqual(caught.exception.reason_code, "transaction_required")
        self.assertEqual(self.core.requests, [])


class AC3RegressionProbeTests(unittest.TestCase):
    def test_d1_shared_switch_is_the_only_factory_switch(self) -> None:
        self.assertEqual(LEDGER_APPENDER_ENV, "SIH_GOVERNANCE_V04_WIRING")
        self.assertTrue(ledger_appender_enabled({"SIH_GOVERNANCE_V04_WIRING": "1"}))
        self.assertFalse(
            ledger_appender_enabled({"SIH_GOVERNANCE_V04_WIRING_LEDGER_APPENDER": "1"})
        )

    def test_d2_append_outside_real_transaction_fails_closed(self) -> None:
        core = FakeLedger()
        adapter = LedgerEventAppender(core, request_type=FakeRequest)
        with self.assertRaises(AppendError) as caught:
            adapter._append_envelope(envelope(op_id="outside-tx"))
        self.assertEqual(caught.exception.reason_code, "transaction_required")
        self.assertEqual(core.requests, [])
        self.assertEqual(core.transaction_entries, 0)

    def test_d2_append_inside_real_transaction_commits_once(self) -> None:
        core = FakeLedger()
        adapter = LedgerEventAppender(core, request_type=FakeRequest)
        with adapter.transaction():
            receipt = adapter._append_envelope(envelope(op_id="inside-tx"))
        self.assertTrue(receipt.accepted)
        self.assertEqual(core.transaction_entries, 1)
        self.assertEqual(core.transaction_exits, 1)
        self.assertEqual(len(core.events), 1)

    def test_d3_rejected_result_raises_instead_of_returning_receipt(self) -> None:
        core = FakeLedger()
        core.reject_reason = "ledger_frozen"
        adapter = LedgerEventAppender(core, request_type=FakeRequest)
        with adapter.transaction():
            with self.assertRaises(AppendError) as caught:
                adapter._append_envelope(envelope(op_id="rejected"))
        self.assertEqual(caught.exception.reason_code, "ledger_frozen")
        self.assertEqual(core.events, [])

    def test_d3_unknown_result_raises_commit_uncertain(self) -> None:
        core = FakeLedger()
        core.result_overrides = {"reason_code": "unknown_requires_manual_resolution"}
        adapter = LedgerEventAppender(core, request_type=FakeRequest)
        value = envelope(op_id="unknown", external=True, state="UNKNOWN")
        with self.assertRaises(CommitUncertain) as caught:
            with adapter.transaction():
                adapter._append_envelope(value)
        self.assertEqual(caught.exception.reason_code, "unknown_requires_manual_resolution")
        self.assertEqual(core.events, [])

    def test_d6_public_append_signature_matches_ccr(self) -> None:
        signature = inspect.signature(LedgerEventAppender.append)
        self.assertEqual(
            list(signature.parameters),
            [
                "self",
                "event_type",
                "payload",
                "op_id",
                "actor",
                "auth_ref",
                "event_class",
                "stream",
                "parents",
                "device",
            ],
        )
        for name in (
            "op_id",
            "actor",
            "auth_ref",
            "event_class",
            "stream",
            "parents",
            "device",
        ):
            self.assertEqual(
                signature.parameters[name].kind,
                inspect.Parameter.KEYWORD_ONLY,
            )

    def test_d6_public_append_returns_ccr_receipt_fields(self) -> None:
        core = FakeLedger()
        adapter = LedgerEventAppender(core, request_type=FakeRequest)
        with adapter.transaction():
            receipt = adapter.append(
                "test.event",
                {"b": 2, "a": 1},
                op_id="public-api",
                actor="executor",
                auth_ref=None,
                event_class="synthetic",
                stream="stream-A",
                parents=(),
                device="device-A",
            )
        self.assertEqual(receipt.stream, "stream-A")
        self.assertEqual(receipt.seq, 1)
        self.assertEqual(receipt.record_id, "public-api")
        self.assertEqual(receipt.event_time, DEFAULT_EVENT_TIME)
        decoded = json.loads(receipt.first_receipt_bytes)
        self.assertEqual(decoded["record_id"], "public-api")
        self.assertEqual(decoded["event_time"], DEFAULT_EVENT_TIME)


if __name__ == "__main__":
    unittest.main()

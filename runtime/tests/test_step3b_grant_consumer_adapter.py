#!/usr/bin/env python3
"""B33 fake-store/protocol tests for grant consumption and ACTIVE commit."""
from __future__ import annotations

import json
import unittest
from contextlib import contextmanager
from dataclasses import dataclass, replace
from typing import Any

from governance_integration.consumption import (
    ConsumptionCoordinator,
    _append_event,
    _authorization_envelope,
)
from governance_integration.contracts import (
    AppendEnvelope,
    AuthorizationRequest,
    ConsumptionError,
    ConsumeResult,
    Grant,
    GrantConsumer,
    RecoverySwitch,
    SwitchReceipt,
)
from governance_integration.grant_consumer import (
    GRANT_CONSUMER_ENV,
    GrantConsumerAdapter,
    RecoverySwitchAdapter,
    build_grant_consumer,
    build_grant_consumer_adapters,
    build_recovery_switch,
    grant_consumer_enabled,
)


def grant(**overrides: Any) -> Grant:
    values: dict[str, Any] = {
        "grant_ref": "grant-1",
        "work_order_id": "wo-1",
        "version": 1,
        "target": "target-1",
        "operation": "execute",
        "scope": "step3B-only",
        "expected_state_version": 0,
        "risk": "high",
        "requester": "OpenCode",
        "expires_at": "2026-12-07T00:00:00Z",
        "provider_id": "provider-A",
        "provider_version": "4",
        "attempt": 1,
    }
    values.update(overrides)
    return Grant(**values)


def request(**overrides: Any) -> AuthorizationRequest:
    values: dict[str, Any] = {
        "work_order_id": "wo-1",
        "version": 1,
        "target": "target-1",
        "operation": "execute",
        "scope": "step3B-only",
        "expected_state_version": 0,
        "risk": "high",
        "requester": "OpenCode",
        "expires_at": "2026-12-07T00:00:00Z",
        "operation_id": "op-1",
    }
    values.update(overrides)
    return AuthorizationRequest(**values)


def consume_result(**overrides: Any) -> ConsumeResult:
    values: dict[str, Any] = {
        "consumed": True,
        "grant_ref": "grant-1",
        "work_order_id": "wo-1",
        "operation_id": "op-1",
        "attempt": 1,
        "status": "CONSUMED",
        "reason": "",
    }
    values.update(overrides)
    return ConsumeResult(**values)


class FakePersistentStore:
    def __init__(self) -> None:
        self.consume_calls: list[tuple[Grant, AuthorizationRequest]] = []
        self.rollback_calls: list[tuple[Grant, AuthorizationRequest, int]] = []
        self.result: object = consume_result()
        self.consume_error: BaseException | None = None
        self.rollback_result: object = True
        self.rollback_error: BaseException | None = None
        self.transaction_entries = 0
        self.transaction_exits = 0
        self.intents: list[object] = []
        self.results: list[object] = []
        self.authorization: list[object] = []
        self.business: list[object] = []

    def consume(self, grant: Grant, req: AuthorizationRequest) -> object:
        self.consume_calls.append((grant, req))
        if self.consume_error is not None:
            raise self.consume_error
        return self.result

    def rollback(self, grant: Grant, req: AuthorizationRequest, *, attempt: int) -> object:
        self.rollback_calls.append((grant, req, attempt))
        if self.rollback_error is not None:
            raise self.rollback_error
        return self.rollback_result

    @contextmanager
    def transaction(self):
        self.transaction_entries += 1
        snapshot = (
            list(self.consume_calls),
            list(self.rollback_calls),
            list(self.intents),
            list(self.results),
            list(self.authorization),
            list(self.business),
        )
        try:
            yield self
        except BaseException:
            (
                self.consume_calls,
                self.rollback_calls,
                self.intents,
                self.results,
                self.authorization,
                self.business,
            ) = snapshot
            raise
        finally:
            self.transaction_exits += 1


@dataclass(frozen=True)
class FakeSwitchResult:
    round_id: str
    ok: bool
    state: str
    active: str | None
    committed: bool
    uncertain: bool = False
    marker_head: int = 0


class FakeActiveSwitch:
    def __init__(self, result: object | None = None) -> None:
        self.result = result or FakeSwitchResult(
            round_id="round-1",
            ok=True,
            state="SWITCH_COMMITTED",
            active="generations/gen-1",
            committed=True,
            marker_head=4,
        )
        self.calls: list[dict[str, str]] = []
        self.error: BaseException | None = None
        self.rollback_active_calls = 0

    def commit_active(self, **kwargs: str) -> object:
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return self.result

    def rollback_active(self) -> None:
        self.rollback_active_calls += 1
        raise AssertionError("ACTIVE must never be rolled back by this adapter")


class UntouchableCore:
    def __getattribute__(self, name: str) -> Any:
        raise AssertionError(f"disabled factory touched core: {name}")


class SwitchTests(unittest.TestCase):
    def test_flag_values_and_default_off(self) -> None:
        self.assertFalse(grant_consumer_enabled({}))
        self.assertFalse(grant_consumer_enabled({GRANT_CONSUMER_ENV: "0"}))
        self.assertFalse(grant_consumer_enabled({GRANT_CONSUMER_ENV: "yes"}))
        for value in ("1", "on", " TRUE "):
            self.assertTrue(grant_consumer_enabled({GRANT_CONSUMER_ENV: value}))

    def test_shared_v04_wiring_switch_is_the_opt_in(self) -> None:
        self.assertEqual(GRANT_CONSUMER_ENV, "SIH_GOVERNANCE_V04_WIRING")
        self.assertFalse(grant_consumer_enabled({}))
        self.assertFalse(grant_consumer_enabled({"SIH_GOVERNANCE_V04_WIRING": "0"}))
        self.assertFalse(grant_consumer_enabled({"SIH_GOVERNANCE_V04_WIRING": "yes"}))
        for value in ("1", "on", " TRUE "):
            self.assertTrue(grant_consumer_enabled({"SIH_GOVERNANCE_V04_WIRING": value}))

    def test_disabled_factories_do_not_touch_core(self) -> None:
        self.assertIsNone(build_grant_consumer(UntouchableCore(), environ={}))
        self.assertIsNone(build_recovery_switch(UntouchableCore(), environ={}))
        self.assertIsNone(
            build_grant_consumer_adapters(UntouchableCore(), UntouchableCore(), environ={})
        )

    def test_enabled_combined_factory_requires_both_interfaces(self) -> None:
        with self.assertRaises(ConsumptionError) as missing_store:
            build_grant_consumer_adapters(None, FakeActiveSwitch(), enabled=True)
        self.assertEqual(missing_store.exception.reason_code, "persistent_grant_store_required")
        with self.assertRaises(ConsumptionError) as missing_switch:
            build_grant_consumer_adapters(FakePersistentStore(), None, enabled=True)
        self.assertEqual(missing_switch.exception.reason_code, "atomic_commit_active_required")

    def test_enabled_factory_builds_both_protocol_adapters(self) -> None:
        consumer, switch = build_grant_consumer_adapters(
            FakePersistentStore(),
            FakeActiveSwitch(),
            environ={GRANT_CONSUMER_ENV: "1"},
        )
        self.assertIsInstance(consumer, GrantConsumerAdapter)
        self.assertIsInstance(switch, RecoverySwitchAdapter)
        self.assertIsInstance(consumer, GrantConsumer)
        self.assertIsInstance(switch, RecoverySwitch)


class GrantConsumerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = FakePersistentStore()
        self.adapter = GrantConsumerAdapter(self.store)

    def test_missing_or_partial_store_fails_closed(self) -> None:
        with self.assertRaises(ConsumptionError) as missing:
            GrantConsumerAdapter(None)
        self.assertEqual(missing.exception.reason_code, "persistent_grant_store_required")

        class NoTransaction(FakePersistentStore):
            transaction = None

        with self.assertRaises(ConsumptionError) as partial:
            GrantConsumerAdapter(NoTransaction())
        self.assertEqual(
            partial.exception.reason_code,
            "persistent_grant_store_missing:transaction",
        )

    def test_consume_delegates_exact_binding_once(self) -> None:
        value = grant()
        req = request()
        result = self.adapter.consume(value, req)
        self.assertEqual(result, consume_result())
        self.assertEqual(self.store.consume_calls, [(value, req)])

    def test_mapping_result_is_normalized_without_retry(self) -> None:
        self.store.result = {
            "consumed": True,
            "grant_ref": "grant-1",
            "work_order_id": "wo-1",
            "operation_id": "op-1",
            "attempt": 1,
            "status": "CONSUMED",
        }
        self.assertEqual(self.adapter.consume(grant(), request()), consume_result())
        self.assertEqual(len(self.store.consume_calls), 1)

    def test_binding_mismatch_is_rejected_before_store_call(self) -> None:
        cases = (
            (request(work_order_id="wo-other"), "work_order_id"),
            (request(version=2), "version"),
            (request(target="target-other"), "target"),
            (request(operation="delete"), "operation"),
            (request(scope="broader"), "scope"),
            (request(expected_state_version=1), "expected_state_version"),
            (request(risk="low"), "risk"),
            (request(requester="other"), "requester"),
        )
        for req, field in cases:
            with self.subTest(field=field):
                with self.assertRaises(ConsumptionError) as caught:
                    self.adapter.consume(grant(), req)
                self.assertEqual(
                    caught.exception.reason_code,
                    f"consumer_binding_mismatch:{field}",
                )
        self.assertEqual(self.store.consume_calls, [])

    def test_bound_operation_id_mismatch_is_rejected_before_store_call(self) -> None:
        with self.assertRaises(ConsumptionError) as caught:
            self.adapter.consume(grant(operation_id="op-bound"), request(operation_id="op-other"))
        self.assertEqual(
            caught.exception.reason_code,
            "consumer_binding_mismatch:operation_id",
        )
        self.assertEqual(self.store.consume_calls, [])

    def test_consumed_grant_and_missing_attempt_fail_before_store_call(self) -> None:
        for value, reason in (
            (grant(consumed=True), "grant_already_consumed"),
            (grant(attempt=0), "external_consumer_requires_attempt"),
        ):
            with self.subTest(reason=reason):
                with self.assertRaises(ConsumptionError) as caught:
                    self.adapter.consume(value, request())
                self.assertEqual(caught.exception.reason_code, reason)
        self.assertEqual(self.store.consume_calls, [])

    def test_malformed_results_fail_closed_after_one_call(self) -> None:
        cases = (
            (consume_result(grant_ref="grant-other"), "grant_ref"),
            (consume_result(work_order_id="wo-other"), "work_order_id"),
            (consume_result(operation_id="op-other"), "operation_id"),
            (consume_result(attempt=2), "attempt"),
            (consume_result(consumed=False), "consumed"),
            (consume_result(status="REPLAY", consumed=True), "consumed"),
            ({"consumed": True}, "shape"),
        )
        for value, field in cases:
            with self.subTest(field=field, value=value):
                store = FakePersistentStore()
                store.result = value
                adapter = GrantConsumerAdapter(store)
                with self.assertRaises(ConsumptionError) as caught:
                    adapter.consume(grant(), request())
                self.assertEqual(
                    caught.exception.reason_code,
                    f"malformed_consume_result:{field}",
                )
                self.assertEqual(len(store.consume_calls), 1)

    def test_store_exception_is_wrapped_and_never_retried(self) -> None:
        self.store.consume_error = OSError("secret backend detail")
        with self.assertRaises(ConsumptionError) as caught:
            self.adapter.consume(grant(), request())
        self.assertEqual(caught.exception.reason_code, "persistent_grant_store_consume_failed")
        self.assertNotIn("secret backend detail", str(caught.exception))
        self.assertEqual(len(self.store.consume_calls), 1)

    def test_rollback_requires_explicit_true(self) -> None:
        for value in (False, None, 1, "true"):
            with self.subTest(value=value):
                store = FakePersistentStore()
                store.rollback_result = value
                adapter = GrantConsumerAdapter(store)
                self.assertFalse(adapter.rollback(grant(), request(), attempt=1))
                self.assertEqual(len(store.rollback_calls), 1)
        self.assertTrue(self.adapter.rollback(grant(), request(), attempt=1))

    def test_rollback_exception_and_bad_attempt_fail_closed(self) -> None:
        self.store.rollback_error = TimeoutError("secret rollback detail")
        with self.assertRaises(ConsumptionError) as caught:
            self.adapter.rollback(grant(), request(), attempt=1)
        self.assertEqual(caught.exception.reason_code, "persistent_grant_store_rollback_failed")
        self.assertEqual(len(self.store.rollback_calls), 1)
        with self.assertRaises(ConsumptionError) as bad_attempt:
            self.adapter.rollback(grant(), request(), attempt=2)
        self.assertEqual(bad_attempt.exception.reason_code, "invalid_rollback_attempt")
        self.assertEqual(len(self.store.rollback_calls), 1)


class AuthorizationEventEncodingTests(unittest.TestCase):
    def test_authorization_event_uses_ledger_canonical_json(self) -> None:
        business = AppendEnvelope(
            op_id="op-1",
            actor="OpenCode",
            event_type="test.step3b.event",
            event_class="production",
            device="device-A",
            stream="stream-A",
            auth_ref="grant-1",
            time="2026-12-06T00:00:00Z",
            content_type="bytes",
            content=b"payload",
        )
        authorization = _authorization_envelope(business, operation_id="op-auth")
        self.assertEqual(authorization.op_id, "op-auth::authorization.consumed")
        expected = json.dumps(
            {
                "kind": "authorization.consumed",
                "business_op_id": "op-1",
                "grant_ref": "grant-1",
                "device": "device-A",
                "stream": "stream-A",
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
        self.assertEqual(authorization.event_type, "authorization.consumed")
        self.assertEqual(authorization.content_type, "json")
        self.assertEqual(authorization.content, expected)


class AppenderCompatibilityTests(unittest.TestCase):
    def test_full_envelope_hook_is_preferred_without_changing_legacy_protocol(self) -> None:
        envelope = object()

        class HookAppender:
            def __init__(self) -> None:
                self.calls: list[object] = []

            def _append_envelope(self, value: object) -> str:
                self.calls.append(value)
                return "hook"

            def append(self, *args: object, **kwargs: object) -> str:
                raise AssertionError("full-envelope hook must take precedence")

        class LegacyAppender:
            def __init__(self) -> None:
                self.calls: list[object] = []

            def append(self, value: object) -> str:
                self.calls.append(value)
                return "legacy"

        hook = HookAppender()
        legacy = LegacyAppender()
        self.assertEqual(_append_event(hook, envelope), "hook")
        self.assertEqual(_append_event(legacy, envelope), "legacy")
        self.assertEqual(hook.calls, [envelope])
        self.assertEqual(legacy.calls, [envelope])


class TransactionTests(unittest.TestCase):
    def test_terminal_transaction_commits_result_authorization_and_business(self) -> None:
        store = FakePersistentStore()
        adapter = GrantConsumerAdapter(store)
        store.intents.append("intent")
        adapter.consume(grant(), request())
        with adapter.transaction() as value:
            self.assertIs(value, store)
            store.results.append("result")
            store.authorization.append("authorization.consumed")
            store.business.append("business")
        self.assertEqual(store.intents, ["intent"])
        self.assertEqual(len(store.consume_calls), 1)
        self.assertEqual(store.results, ["result"])
        self.assertEqual(store.authorization, ["authorization.consumed"])
        self.assertEqual(store.business, ["business"])
        self.assertEqual(store.transaction_entries, 1)
        self.assertEqual(store.transaction_exits, 1)

    def test_intent_and_consume_survive_terminal_transaction_rollback(self) -> None:
        store = FakePersistentStore()
        adapter = GrantConsumerAdapter(store)
        store.intents.append("intent")
        adapter.consume(grant(), request())
        with self.assertRaisesRegex(RuntimeError, "abort"):
            with adapter.transaction():
                store.results.append("result")
                store.authorization.append("authorization.consumed")
                store.business.append("business")
                raise RuntimeError("abort")
        self.assertEqual(store.intents, ["intent"])
        self.assertEqual(len(store.consume_calls), 1)
        self.assertEqual(store.results, [])
        self.assertEqual(store.authorization, [])
        self.assertEqual(store.business, [])

    def test_consume_inside_transaction_fails_closed_before_store_call(self) -> None:
        store = FakePersistentStore()
        adapter = GrantConsumerAdapter(store)
        with adapter.transaction():
            with self.assertRaises(ConsumptionError) as caught:
                adapter.consume(grant(), request())
        self.assertEqual(caught.exception.reason_code, "consumer_requires_outside_transaction")
        self.assertEqual(store.consume_calls, [])

    def test_non_context_manager_transaction_fails_before_body(self) -> None:
        class BadTransactionStore(FakePersistentStore):
            def transaction(self):
                return object()

        adapter = GrantConsumerAdapter(BadTransactionStore())
        with self.assertRaises(ConsumptionError) as caught:
            with adapter.transaction():
                self.fail("transaction body must not run")
        self.assertEqual(caught.exception.reason_code, "transaction_required")


class RecoverySwitchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.switch = FakeActiveSwitch()
        self.adapter = RecoverySwitchAdapter(self.switch)

    def _commit(self) -> SwitchReceipt:
        return self.adapter.commit_active(
            round_id="round-1",
            gen_id="gen-1",
            source_active="generations/gen-0",
            target_active="generations/gen-1",
        )

    def test_missing_commit_active_fails_closed(self) -> None:
        with self.assertRaises(ConsumptionError) as missing:
            RecoverySwitchAdapter(None)
        self.assertEqual(missing.exception.reason_code, "atomic_commit_active_required")
        with self.assertRaises(ConsumptionError):
            RecoverySwitchAdapter(object())

    def test_success_maps_switch_result_and_never_rolls_back_active(self) -> None:
        receipt = self._commit()
        self.assertEqual(
            receipt,
            SwitchReceipt(
                round_id="round-1",
                committed=True,
                uncertain=False,
                active="generations/gen-1",
                marker_head=4,
            ),
        )
        self.assertEqual(
            self.switch.calls,
            [
                {
                    "round_id": "round-1",
                    "gen_id": "gen-1",
                    "source_active": "generations/gen-0",
                    "target_active": "generations/gen-1",
                }
            ],
        )
        self.assertEqual(self.switch.rollback_active_calls, 0)

    def test_mapping_result_is_supported(self) -> None:
        self.switch.result = {
            "round_id": "round-1",
            "ok": True,
            "state": "SWITCH_COMMITTED",
            "active": "generations/gen-1",
            "committed": True,
            "uncertain": False,
            "marker_head": 5,
        }
        self.assertEqual(self._commit().marker_head, 5)

    def test_uncertain_and_uncommitted_results_are_preserved(self) -> None:
        self.switch.result = FakeSwitchResult(
            round_id="round-1",
            ok=False,
            state="HALTED",
            active="generations/gen-0",
            committed=False,
            uncertain=True,
            marker_head=3,
        )
        receipt = self._commit()
        self.assertFalse(receipt.committed)
        self.assertTrue(receipt.uncertain)
        self.assertEqual(receipt.active, "generations/gen-0")
        self.assertEqual(self.switch.rollback_active_calls, 0)

    def test_invalid_arguments_are_rejected_before_core_call(self) -> None:
        for kwargs in (
            {"round_id": ""},
            {"gen_id": ""},
            {"source_active": ""},
            {"target_active": "generations/gen-0"},
        ):
            with self.subTest(kwargs=kwargs):
                values = {
                    "round_id": "round-1",
                    "gen_id": "gen-1",
                    "source_active": "generations/gen-0",
                    "target_active": "generations/gen-1",
                }
                values.update(kwargs)
                with self.assertRaises(ConsumptionError):
                    self.adapter.commit_active(**values)
        self.assertEqual(self.switch.calls, [])

    def test_committed_halted_result_is_valid_without_retry_or_active_rollback(self) -> None:
        for ok, state in ((False, "HALTED"), (False, "SWITCH_COMMITTED"), (True, "HALTED")):
            with self.subTest(ok=ok, state=state):
                switch = FakeActiveSwitch(
                    FakeSwitchResult(
                        round_id="round-1",
                        ok=ok,
                        state=state,
                        active="generations/gen-1",
                        committed=True,
                        uncertain=False,
                        marker_head=4,
                    )
                )
                adapter = RecoverySwitchAdapter(switch)
                receipt = adapter.commit_active(
                    round_id="round-1",
                    gen_id="gen-1",
                    source_active="generations/gen-0",
                    target_active="generations/gen-1",
                )
                self.assertTrue(receipt.committed)
                self.assertFalse(receipt.uncertain)
                self.assertEqual(receipt.active, "generations/gen-1")
                self.assertEqual(len(switch.calls), 1)
                self.assertEqual(switch.rollback_active_calls, 0)

    def test_committed_halted_flow_does_not_consume_retry_or_rollback(self) -> None:
        class Appender:
            writer_id = "device-A"

            def transaction(self):
                raise AssertionError("halted flow must not open T2")

            def preview_next_ref(self, stream, *, offset=0):
                raise AssertionError("halted flow must not preview events")

        store = FakePersistentStore()
        switch = FakeActiveSwitch(
            FakeSwitchResult(
                round_id="round-1",
                ok=False,
                state="HALTED",
                active="generations/gen-1",
                committed=True,
                uncertain=False,
                marker_head=4,
            )
        )
        adapter = RecoverySwitchAdapter(switch)
        coordinator = ConsumptionCoordinator(
            appender=Appender(),
            control_store=object(),
            consumer=GrantConsumerAdapter(store),
            recovery_switch=adapter,
        )
        result = coordinator.run_recovery_switch(
            grant=grant(),
            request=request(),
            round_id="round-1",
            gen_id="gen-1",
            source_active="generations/gen-0",
            target_active="generations/gen-1",
            marker_head=4,
        )
        self.assertEqual(result.state, "HALTED")
        self.assertEqual(result.reason_code, "switch_commit_halted")
        self.assertIsNotNone(result.switch)
        self.assertTrue(result.switch.committed)
        self.assertFalse(result.switch.uncertain)
        self.assertEqual(store.consume_calls, [])
        self.assertEqual(len(switch.calls), 1)
        self.assertEqual(switch.rollback_active_calls, 0)

    def test_malformed_or_misbound_results_fail_closed_after_one_call(self) -> None:
        cases = (
            (replace(self.switch.result, round_id="round-other"), "round_id"),
            (replace(self.switch.result, active="generations/gen-other"), "active"),
            (replace(self.switch.result, committed=False), "invalid"),
            (replace(self.switch.result, state=""), "invalid"),
            (replace(self.switch.result, uncertain=True), "invalid"),
            (replace(self.switch.result, marker_head=True), "invalid"),
            ({"round_id": "round-1"}, "invalid"),
        )
        for value, field in cases:
            with self.subTest(field=field, value=value):
                switch = FakeActiveSwitch(value)
                adapter = RecoverySwitchAdapter(switch)
                with self.assertRaises(ConsumptionError) as caught:
                    adapter.commit_active(
                        round_id="round-1",
                        gen_id="gen-1",
                        source_active="generations/gen-0",
                        target_active="generations/gen-1",
                    )
                if field == "round_id":
                    self.assertEqual(
                        caught.exception.reason_code,
                        "switch_receipt_binding_mismatch:round_id",
                    )
                elif field == "active":
                    self.assertEqual(
                        caught.exception.reason_code,
                        "switch_receipt_binding_mismatch:active",
                    )
                else:
                    self.assertEqual(caught.exception.reason_code, "switch_receipt_invalid")
                self.assertEqual(len(switch.calls), 1)
                self.assertEqual(switch.rollback_active_calls, 0)

    def test_backend_exception_is_uncertain_and_never_retried(self) -> None:
        self.switch.error = OSError("secret switch detail")
        with self.assertRaises(ConsumptionError) as caught:
            self._commit()
        self.assertEqual(caught.exception.reason_code, "switch_commit_uncertain")
        self.assertNotIn("secret switch detail", str(caught.exception))
        self.assertEqual(len(self.switch.calls), 1)
        self.assertEqual(self.switch.rollback_active_calls, 0)


if __name__ == "__main__":
    unittest.main()

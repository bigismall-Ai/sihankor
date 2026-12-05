"""I6 acceptance tests for the real I3-backed external-provider adapter slot.

Only the external provider is faked.  Contracts, validation, hard timeouts, and
routing come from the real I3 packages in this worktree; the adapter slot is the
real implementation under test.  No network, IdP, SDK, or production state is
used.
"""
from __future__ import annotations

import ast
import base64
import copy
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import random
import sys
import threading
import time
import unittest

WORKTREE_ROOT = Path(__file__).resolve().parents[2]
PY_ROOT = WORKTREE_ROOT / "py"
for path in (WORKTREE_ROOT, PY_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from governance_auth import (  # noqa: E402
    AuthorizationError,
    AuthorizationRequest,
    AuthorizationRouter,
    Decision,
    DecisionStatus,
    ExternalProvider,
    Grant,
    ManualProvider,
    ProviderDescription,
    RiskLevel,
    WorkOrderStatus,
)
import governance_auth.contracts as i3_contracts  # noqa: E402
import governance_provider_adapter as i6  # noqa: E402
from governance_provider_adapter import (  # noqa: E402
    AdapterSlot,
    AdapterState,
    FallbackForbiddenError,
    ProviderV4Error,
    SecretMaterialError,
    SlotClosedError,
    assert_no_secret_material,
    decode_provider_v4,
    encode_provider_v4,
    load_provider_v4_golden,
    provider_v4_approval_policy,
    provider_v4_control_rejection,
    provider_v4_from_decision,
    provider_v4_from_description,
    provider_v4_integration_boundary,
    provider_v4_lifecycle,
    validate_provider_v4,
)


class FakeExternalProvider:
    """In-memory external-provider input; not an IdP or adapter implementation."""

    def __init__(
        self,
        outcomes,
        *,
        description=None,
        delay: float = 0.0,
        describe_delay: float = 0.0,
    ) -> None:
        self.outcomes = list(outcomes)
        self.description = description or ProviderDescription(
            provider_id="fake-external",
            version="7",
            mode="external",
            assurance="human-single-approval",
            available=True,
        )
        self.delay = delay
        self.describe_delay = describe_delay
        self.authorize_calls: list[AuthorizationRequest] = []
        self.describe_calls = 0

    def describe(self) -> ProviderDescription:
        self.describe_calls += 1
        if self.describe_delay:
            time.sleep(self.describe_delay)
        if isinstance(self.description, BaseException):
            raise self.description
        return self.description

    def authorize(self, request: AuthorizationRequest):
        self.authorize_calls.append(request)
        if self.delay:
            time.sleep(self.delay)
        if not self.outcomes:
            raise AssertionError("provider was called without a queued outcome")
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


class BlockingExternalProvider(FakeExternalProvider):
    """Hold one provider call until the test releases it."""

    def __init__(self, outcomes, **kwargs) -> None:
        super().__init__(outcomes, **kwargs)
        self.authorize_entered = threading.Event()
        self.authorize_release = threading.Event()
        self.authorize_workers: list[threading.Thread] = []

    def authorize(self, request: AuthorizationRequest):
        self.authorize_workers.append(threading.current_thread())
        self.authorize_entered.set()
        if not self.authorize_release.wait(timeout=2.0):
            raise RuntimeError("test provider was not released")
        return super().authorize(request)


class BlockingDescribeExternalProvider(FakeExternalProvider):
    """Hold the open-time describe probe until the test releases it."""

    def __init__(self, outcomes=(), **kwargs) -> None:
        super().__init__(outcomes, **kwargs)
        self.describe_entered = threading.Event()
        self.describe_release = threading.Event()
        self.describe_workers: list[threading.Thread] = []

    def describe(self) -> ProviderDescription:
        self.describe_workers.append(threading.current_thread())
        self.describe_entered.set()
        if not self.describe_release.wait(timeout=2.0):
            raise RuntimeError("test provider describe was not released")
        return super().describe()


class TwoGenerationExternalProvider(FakeExternalProvider):
    """Block the first two authorize calls independently for generation races."""

    def __init__(self, outcomes) -> None:
        super().__init__(outcomes)
        self.first_entered = threading.Event()
        self.first_release = threading.Event()
        self.second_entered = threading.Event()
        self.second_release = threading.Event()
        self.authorize_workers: list[threading.Thread] = []
        self._start_lock = threading.Lock()

    def authorize(self, request: AuthorizationRequest):
        with self._start_lock:
            call_index = len(self.authorize_calls)
            self.authorize_calls.append(request)
            self.authorize_workers.append(threading.current_thread())
            if not self.outcomes:
                raise AssertionError("provider was called without a queued outcome")
            outcome = self.outcomes.pop(0)
        if call_index == 0:
            self.first_entered.set()
            if not self.first_release.wait(timeout=2.0):
                raise RuntimeError("first-generation provider was not released")
        elif call_index == 1:
            self.second_entered.set()
            if not self.second_release.wait(timeout=2.0):
                raise RuntimeError("second-generation provider was not released")
        else:
            raise AssertionError("provider was called more than twice")
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


def _independent_canonical_json(value, schema, root):
    """Second-implementation canonicalizer used only to audit frozen golden bytes."""

    if "$ref" in schema:
        node = root
        for part in schema["$ref"][2:].split("/"):
            node = node[part]
        return _independent_canonical_json(value, node, root)
    if "oneOf" in schema:
        selected = None
        for option in schema["oneOf"]:
            candidate = option
            if "$ref" in candidate:
                node = root
                for part in candidate["$ref"][2:].split("/"):
                    node = node[part]
                candidate = node
            if isinstance(value, dict):
                const = candidate.get("properties", {}).get("schema_version", {}).get("const")
                if const is not None:
                    if value.get("schema_version") == const:
                        selected = candidate
                        break
                    continue
            expected = candidate.get("type")
            if expected == "null" and value is None:
                selected = candidate
                break
            if expected == "object" and isinstance(value, dict):
                selected = candidate
                break
            if expected == "array" and isinstance(value, list):
                selected = candidate
                break
            if expected == "string" and isinstance(value, str):
                selected = candidate
                break
            if expected == "integer" and isinstance(value, int) and not isinstance(value, bool):
                selected = candidate
                break
        if selected is None:
            raise AssertionError("independent decoder could not select a oneOf shape")
        return _independent_canonical_json(value, selected, root)
    if isinstance(value, dict):
        order = schema["x-canonical-order"]
        if set(order) != set(value):
            raise AssertionError("independent decoder found missing or unknown fields")
        return "{" + ",".join(
            json.dumps(key, ensure_ascii=False)
            + ":"
            + _independent_canonical_json(value[key], schema["properties"][key], root)
            for key in order
        ) + "}"
    if isinstance(value, list):
        return "[" + ",".join(
            _independent_canonical_json(item, schema["items"], root)
            for item in value
        ) + "]"
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


class ProviderAdapterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 12, 5, tzinfo=timezone.utc)
        self.request = AuthorizationRequest(
            work_order_id="WO-I6",
            version=3,
            target="prod/example",
            operation="apply-change",
            scope="prod/example",
            expected_state_version=17,
            risk=RiskLevel.HIGH,
            requester="opencode-executor",
            expires_at=self.now + timedelta(hours=1),
            operation_id="op-i6-1",
            executor="opencode-executor",
            context_ref="urn:fake:session:1",
        )
        self.description = ProviderDescription(
            provider_id="fake-external",
            version="7",
            mode="external",
            assurance="human-single-approval",
            available=True,
        )

    def clock(self):
        return lambda: self.now

    def allow_decision(self, **overrides) -> Decision:
        values = dict(
            status=DecisionStatus.ALLOW,
            provider_id=self.description.provider_id,
            provider_version=self.description.version,
            reason="PROVIDER_ALLOWED",
            authorization_ref="urn:fake:authz:1",
            approved_by=("user",),
            approved_scope=self.request.scope,
            issued_at=self.now,
            expires_at=self.now + timedelta(minutes=30),
            evidence_ref="urn:fake:evidence:1",
        )
        values.update(overrides)
        return Decision(**values)

    def grant(self, **overrides) -> Grant:
        values = dict(
            grant_ref="urn:fake:authz:1",
            work_order_id=self.request.work_order_id,
            version=self.request.version,
            target=self.request.target,
            operation=self.request.operation,
            scope=self.request.scope,
            expected_state_version=self.request.expected_state_version,
            risk=self.request.risk,
            requester=self.request.requester,
            expires_at=self.now + timedelta(minutes=30),
            provider_id=self.description.provider_id,
            provider_version=self.description.version,
            approved_by=("user",),
            evidence_ref="urn:fake:evidence:1",
            issued_at=self.now,
        )
        values.update(overrides)
        return Grant(**values)

    def open_slot(self, outcomes, **kwargs):
        timeout_seconds = kwargs.pop("timeout_seconds", 1.0)
        provider = FakeExternalProvider(
            outcomes,
            description=kwargs.pop("description", self.description),
            **kwargs,
        )
        slot = AdapterSlot(provider, timeout_seconds=timeout_seconds, clock=self.clock())
        self.assertTrue(slot.open())
        return slot, provider

    def test_exports_are_the_real_i3_types(self):
        self.assertIs(i6.ExternalProvider, i3_contracts.ExternalProvider)
        self.assertIs(i6.ProviderDescription, i3_contracts.ProviderDescription)
        self.assertIs(i6.AuthorizationRequest, i3_contracts.AuthorizationRequest)
        self.assertIs(i6.Decision, i3_contracts.Decision)
        self.assertIs(i6.DecisionStatus, i3_contracts.DecisionStatus)
        self.assertIs(i6.Grant, i3_contracts.Grant)
        self.assertIs(i6.RiskLevel, i3_contracts.RiskLevel)

    def test_open_calls_describe_and_pins_capabilities(self):
        provider = FakeExternalProvider([])
        slot = AdapterSlot(provider, clock=self.clock())
        self.assertEqual(slot.state, AdapterState.NEW)
        self.assertTrue(slot.open())
        self.assertEqual(provider.describe_calls, 1)
        self.assertEqual(slot.capabilities, self.description)
        self.assertEqual(slot.state, AdapterState.OPEN)

    def test_open_describe_is_inside_i3_hard_timeout(self):
        provider = FakeExternalProvider([], describe_delay=0.05)
        slot = AdapterSlot(provider, timeout_seconds=0.005, clock=self.clock())
        started = time.monotonic()
        self.assertFalse(slot.open())
        self.assertLess(time.monotonic() - started, 1.0)
        self.assertEqual(slot.state, AdapterState.FAILED)
        self.assertEqual(slot.last_reason_code, "PROVIDER_UNAVAILABLE")
        self.assertEqual(provider.authorize_calls, [])

    def test_open_describe_exception_fails_closed(self):
        provider = FakeExternalProvider([], description=RuntimeError("password=do-not-copy"))
        slot = AdapterSlot(provider, clock=self.clock())
        self.assertFalse(slot.open())
        self.assertEqual(slot.state, AdapterState.FAILED)
        self.assertEqual(slot.last_reason_code, "PROVIDER_UNAVAILABLE")
        self.assertEqual(provider.authorize_calls, [])
        self.assertNotIn("do-not-copy", repr(slot.last_reason_code))

    def test_generation_token_advances_on_failure_reopen_and_close(self):
        unknown = Decision(DecisionStatus.UNKNOWN, "fake-external", "7", reason="PROVIDER_UNKNOWN")
        slot, _ = self.open_slot([unknown, self.allow_decision()])
        opened_generation = slot.generation
        self.assertGreater(opened_generation, 0)
        self.assertIs(slot.authorize(self.request).status, DecisionStatus.UNKNOWN)
        failed_generation = slot.generation
        self.assertGreater(failed_generation, opened_generation)
        self.assertTrue(slot.open())
        reopened_generation = slot.generation
        self.assertGreater(reopened_generation, failed_generation)
        slot.close()
        self.assertGreater(slot.generation, reopened_generation)

    def test_concurrent_open_is_single_flight_stress(self):
        rng = random.Random(0x1601)
        for iteration in range(12):
            with self.subTest(iteration=iteration):
                provider = BlockingDescribeExternalProvider([])
                slot = AdapterSlot(provider, clock=self.clock())
                callers = rng.randint(4, 8)
                barrier = threading.Barrier(callers + 1)
                results: list[bool | None] = [None] * callers
                errors: list[BaseException] = []
                result_lock = threading.Lock()
                duplicates_returned = threading.Event()
                returned_count = 0

                def open_in_thread(index: int) -> None:
                    nonlocal returned_count
                    try:
                        barrier.wait(timeout=2.0)
                        result = slot.open()
                        with result_lock:
                            results[index] = result
                            returned_count += 1
                            if returned_count == callers - 1:
                                duplicates_returned.set()
                    except BaseException as exc:  # pragma: no cover - failure capture
                        with result_lock:
                            errors.append(exc)

                threads = [
                    threading.Thread(target=open_in_thread, args=(index,), daemon=True)
                    for index in range(callers)
                ]
                for thread in threads:
                    thread.start()
                try:
                    barrier.wait(timeout=2.0)
                    self.assertTrue(provider.describe_entered.wait(timeout=1.0))
                    self.assertTrue(duplicates_returned.wait(timeout=1.0))
                finally:
                    provider.describe_release.set()
                    for thread in threads:
                        thread.join(timeout=2.0)

                self.assertTrue(all(not thread.is_alive() for thread in threads))
                self.assertEqual(errors, [])
                self.assertEqual(results.count(True), 1)
                self.assertEqual(results.count(False), callers - 1)
                self.assertEqual(provider.describe_calls, 1)
                self.assertEqual(slot.state, AdapterState.OPEN)
                self.assertEqual(slot.generation, 1)

    def test_concurrent_authorize_rejects_duplicates_without_retry_stress(self):
        rng = random.Random(0x1602)
        for iteration in range(12):
            with self.subTest(iteration=iteration):
                outcome = (
                    self.allow_decision()
                    if rng.randrange(2) == 0
                    else Decision(
                        DecisionStatus.DENY,
                        self.description.provider_id,
                        self.description.version,
                        reason="POLICY_DENIED",
                    )
                )
                provider = BlockingExternalProvider([outcome])
                slot = AdapterSlot(provider, clock=self.clock())
                self.assertTrue(slot.open())
                generation = slot.generation
                callers = rng.randint(4, 8)
                barrier = threading.Barrier(callers + 1)
                results: list[Decision | None] = [None] * callers
                errors: list[BaseException] = []
                result_lock = threading.Lock()
                duplicates_returned = threading.Event()
                returned_count = 0

                def authorize_in_thread(index: int) -> None:
                    nonlocal returned_count
                    try:
                        barrier.wait(timeout=2.0)
                        result = slot.authorize(self.request)
                        with result_lock:
                            results[index] = result
                            returned_count += 1
                            if returned_count == callers - 1:
                                duplicates_returned.set()
                    except BaseException as exc:  # pragma: no cover - failure capture
                        with result_lock:
                            errors.append(exc)

                threads = [
                    threading.Thread(target=authorize_in_thread, args=(index,), daemon=True)
                    for index in range(callers)
                ]
                for thread in threads:
                    thread.start()
                try:
                    barrier.wait(timeout=2.0)
                    self.assertTrue(provider.authorize_entered.wait(timeout=1.0))
                    self.assertTrue(duplicates_returned.wait(timeout=1.0))
                finally:
                    provider.authorize_release.set()
                    for thread in threads:
                        thread.join(timeout=2.0)

                self.assertTrue(all(not thread.is_alive() for thread in threads))
                self.assertEqual(errors, [])
                self.assertEqual(len(provider.authorize_calls), 1)
                self.assertEqual(slot.state, AdapterState.OPEN)
                self.assertEqual(slot.generation, generation)
                decisions = [result for result in results if result is not None]
                self.assertEqual(len(decisions), callers)
                applied = [
                    decision
                    for decision in decisions
                    if decision.status is not DecisionStatus.UNKNOWN
                ]
                duplicates = [
                    decision
                    for decision in decisions
                    if decision.status is DecisionStatus.UNKNOWN
                ]
                self.assertEqual(len(applied), 1)
                self.assertIs(applied[0].status, outcome.status)
                self.assertEqual(len(duplicates), callers - 1)
                self.assertTrue(
                    all(decision.reason == "SLOT_NOT_OPEN" for decision in duplicates)
                )

    def test_allow_with_ordinary_reference_creates_real_bound_i3_grant(self):
        slot, provider = self.open_slot([self.allow_decision()])
        decision = slot.authorize(self.request)
        self.assertIs(decision.status, DecisionStatus.ALLOW)
        self.assertIsInstance(decision.grant, Grant)
        self.assertEqual(decision.grant_ref, "urn:fake:authz:1")
        self.assertEqual(decision.grant.scope, self.request.scope)
        self.assertEqual(decision.grant.work_order_id, self.request.work_order_id)
        self.assertEqual(provider.authorize_calls, [self.request])
        self.assertEqual(slot.state, AdapterState.OPEN)

    def test_allow_with_explicit_real_grant_is_accepted(self):
        grant = self.grant()
        raw = self.allow_decision(
            grant=grant,
            authorization_ref=grant.grant_ref,
            approved_scope=grant.scope,
            expires_at=grant.expires_at,
        )
        slot, _ = self.open_slot([raw])
        decision = slot.authorize(self.request)
        self.assertTrue(decision.allowed)
        self.assertIs(decision.grant, grant)

    def test_deny_is_a_valid_result_and_keeps_slot_open(self):
        raw = Decision(DecisionStatus.DENY, "fake-external", "7", reason="POLICY_DENIED")
        slot, provider = self.open_slot([raw])
        decision = slot.authorize(self.request)
        self.assertIs(decision.status, DecisionStatus.DENY)
        self.assertEqual(decision.reason, "POLICY_DENIED")
        self.assertIsNone(decision.grant)
        self.assertEqual(slot.state, AdapterState.OPEN)
        self.assertEqual(len(provider.authorize_calls), 1)

    def test_unknown_fails_closed_without_retry_until_explicit_reopen(self):
        unknown = Decision(DecisionStatus.UNKNOWN, "fake-external", "7", reason="PROVIDER_UNKNOWN")
        slot, provider = self.open_slot([unknown, self.allow_decision()])
        first = slot.authorize(self.request)
        self.assertIs(first.status, DecisionStatus.UNKNOWN)
        self.assertEqual(first.reason, "PROVIDER_UNKNOWN")
        self.assertEqual(slot.state, AdapterState.FAILED)
        second = slot.authorize(self.request)
        self.assertIs(second.status, DecisionStatus.UNKNOWN)
        self.assertEqual(second.reason, "SLOT_NOT_OPEN")
        self.assertEqual(len(provider.authorize_calls), 1)
        self.assertTrue(slot.open())
        third = slot.authorize(self.request)
        self.assertIs(third.status, DecisionStatus.ALLOW)
        self.assertEqual(len(provider.authorize_calls), 2)

    def test_hard_timeout_fails_closed_and_does_not_retry(self):
        slot, provider = self.open_slot(
            [self.allow_decision()],
            delay=0.05,
            timeout_seconds=0.005,
        )
        decision = slot.authorize(self.request)
        self.assertIs(decision.status, DecisionStatus.UNKNOWN)
        self.assertEqual(decision.reason, "PROVIDER_TIMEOUT")
        self.assertEqual(slot.state, AdapterState.FAILED)
        self.assertEqual(len(provider.authorize_calls), 1)
        self.assertEqual(slot.authorize(self.request).reason, "SLOT_NOT_OPEN")
        self.assertEqual(len(provider.authorize_calls), 1)

    def test_provider_exception_fails_closed_without_leaking_text(self):
        slot, provider = self.open_slot([RuntimeError("password=do-not-copy")])
        decision = slot.authorize(self.request)
        self.assertIs(decision.status, DecisionStatus.UNKNOWN)
        self.assertEqual(decision.reason, "PROVIDER_FAILURE")
        self.assertEqual(slot.state, AdapterState.FAILED)
        self.assertNotIn("do-not-copy", repr(decision))
        self.assertEqual(len(provider.authorize_calls), 1)

    def test_base_exception_fails_closed(self):
        slot, _ = self.open_slot([BaseException("stop")])
        decision = slot.authorize(self.request)
        self.assertIs(decision.status, DecisionStatus.UNKNOWN)
        self.assertEqual(decision.reason, "PROVIDER_FAILURE")
        self.assertEqual(slot.state, AdapterState.FAILED)

    def test_malformed_provider_result_fails_closed(self):
        slot, _ = self.open_slot([{"status": "ALLOW"}])
        decision = slot.authorize(self.request)
        self.assertIs(decision.status, DecisionStatus.UNKNOWN)
        self.assertEqual(decision.reason, "MALFORMED_DECISION")
        self.assertEqual(slot.state, AdapterState.FAILED)

    def test_malformed_or_unavailable_description_fails_closed(self):
        for description in (
            {"provider_id": "fake-external"},
            ProviderDescription("fake-external", "7", available=False),
            ProviderDescription("fake-external", "7", mode="manual"),
        ):
            with self.subTest(description=description):
                provider = FakeExternalProvider([], description=description)
                slot = AdapterSlot(provider, clock=self.clock())
                self.assertFalse(slot.open())
                self.assertEqual(slot.state, AdapterState.FAILED)
                self.assertEqual(provider.authorize_calls, [])

    def test_scope_mismatch_fails_closed(self):
        slot, _ = self.open_slot([self.allow_decision(approved_scope="prod/other")])
        decision = slot.authorize(self.request)
        self.assertIs(decision.status, DecisionStatus.UNKNOWN)
        self.assertEqual(slot.state, AdapterState.FAILED)

    def test_expired_and_overlong_allow_fail_closed(self):
        for expires_at in (
            self.now - timedelta(seconds=1),
            self.request.expires_at + timedelta(seconds=1),
        ):
            with self.subTest(expires_at=expires_at):
                slot, _ = self.open_slot([self.allow_decision(expires_at=expires_at)])
                decision = slot.authorize(self.request)
                self.assertIs(decision.status, DecisionStatus.UNKNOWN)
                self.assertEqual(slot.state, AdapterState.FAILED)

    def test_provider_identity_and_version_drift_fail_closed_for_every_status(self):
        for status in DecisionStatus:
            for field, value in (("provider_id", "other-provider"), ("provider_version", "8")):
                with self.subTest(status=status, field=field):
                    if status is DecisionStatus.ALLOW:
                        raw = self.allow_decision(**{field: value})
                    else:
                        raw = Decision(status, "fake-external", "7", reason="PROVIDER_RESULT")
                        raw = replace(raw, **{field: value})
                    slot, provider = self.open_slot([raw])
                    decision = slot.authorize(self.request)
                    self.assertIs(decision.status, DecisionStatus.UNKNOWN)
                    self.assertEqual(slot.state, AdapterState.FAILED)
                    self.assertEqual(len(provider.authorize_calls), 1)

    def test_description_drift_between_open_and_authorize_fails_before_provider_call(self):
        slot, provider = self.open_slot([self.allow_decision()])
        provider.description = replace(self.description, version="8")
        decision = slot.authorize(self.request)
        self.assertIs(decision.status, DecisionStatus.UNKNOWN)
        self.assertEqual(slot.state, AdapterState.FAILED)
        self.assertEqual(provider.authorize_calls, [])

    def test_grant_binding_drift_fails_closed(self):
        mismatches = (
            ("work_order_id", "WO-OTHER"),
            ("version", 4),
            ("target", "prod/other"),
            ("operation", "rollback"),
            ("scope", "prod/other"),
            ("expected_state_version", 18),
            ("risk", RiskLevel.LOW),
            ("requester", "requester-other"),
            ("provider_id", "other-provider"),
            ("provider_version", "8"),
        )
        for field, value in mismatches:
            with self.subTest(field=field):
                grant = self.grant(**{field: value})
                raw = self.allow_decision(
                    grant=grant,
                    authorization_ref=grant.grant_ref,
                    approved_scope=grant.scope,
                    expires_at=grant.expires_at,
                )
                slot, _ = self.open_slot([raw])
                decision = slot.authorize(self.request)
                self.assertIs(decision.status, DecisionStatus.UNKNOWN)
                self.assertEqual(slot.state, AdapterState.FAILED)

    def test_grant_reference_and_metadata_drift_fail_closed(self):
        grant = self.grant()
        variants = (
            self.allow_decision(grant=grant, authorization_ref="urn:fake:authz:other"),
            self.allow_decision(grant=grant, approved_scope="prod/other"),
            self.allow_decision(grant=grant, expires_at=grant.expires_at + timedelta(seconds=1)),
        )
        for raw in variants:
            with self.subTest(raw=raw):
                slot, _ = self.open_slot([raw])
                decision = slot.authorize(self.request)
                self.assertIs(decision.status, DecisionStatus.UNKNOWN)
                self.assertEqual(slot.state, AdapterState.FAILED)

    def test_allow_approver_binding_drift_fails_closed(self):
        grant = self.grant()
        for approvers in (("other-user",), ("user", "other-user"), ("other-user", "user")):
            with self.subTest(approvers=approvers):
                raw = self.allow_decision(
                    grant=grant,
                    authorization_ref=grant.grant_ref,
                    approved_by=approvers,
                    evidence_ref=grant.evidence_ref,
                )
                slot, provider = self.open_slot([raw, self.allow_decision()])
                generation = slot.generation
                decision = slot.authorize(self.request)
                self.assertIs(decision.status, DecisionStatus.UNKNOWN)
                self.assertEqual(decision.reason, "PROVIDER_FAILURE")
                self.assertIsNone(decision.grant)
                self.assertEqual(slot.state, AdapterState.FAILED)
                self.assertGreater(slot.generation, generation)
                self.assertEqual(len(provider.authorize_calls), 1)

    def test_allow_evidence_binding_drift_fails_closed(self):
        grant = self.grant()
        for evidence_ref in ("urn:fake:evidence:other", None):
            with self.subTest(evidence_ref=evidence_ref):
                raw = self.allow_decision(
                    grant=grant,
                    authorization_ref=grant.grant_ref,
                    approved_by=grant.approved_by,
                    evidence_ref=evidence_ref,
                )
                slot, provider = self.open_slot([raw, self.allow_decision()])
                generation = slot.generation
                decision = slot.authorize(self.request)
                self.assertIs(decision.status, DecisionStatus.UNKNOWN)
                self.assertEqual(decision.reason, "PROVIDER_FAILURE")
                self.assertIsNone(decision.grant)
                self.assertEqual(slot.state, AdapterState.FAILED)
                self.assertGreater(slot.generation, generation)
                self.assertEqual(len(provider.authorize_calls), 1)

    def test_adapter_does_not_expand_single_human_approval(self):
        # Team B owns no approval-count policy: one genuine high-risk approval is
        # enough at this boundary, and the adapter never asks for a second human.
        grant = self.grant()
        raw = self.allow_decision(
            grant=grant,
            authorization_ref=grant.grant_ref,
            approved_by=("user",),
            evidence_ref=grant.evidence_ref,
        )
        slot, provider = self.open_slot([raw])
        decision = slot.authorize(self.request)
        self.assertIs(decision.status, DecisionStatus.ALLOW)
        self.assertEqual(decision.grant.approved_by, ("user",))
        self.assertEqual(len(provider.authorize_calls), 1)
        self.assertEqual(provider_v4_approval_policy()["required_approvals"], 1)
        self.assertEqual(provider_v4_approval_policy()["high_risk_approvals"], 1)

    def test_consumed_grant_is_rejected(self):
        grant = self.grant(consumed=True, operation_id="old-op", attempt=1)
        raw = self.allow_decision(grant=grant, authorization_ref=grant.grant_ref)
        slot, _ = self.open_slot([raw])
        decision = slot.authorize(self.request)
        self.assertIs(decision.status, DecisionStatus.UNKNOWN)
        self.assertEqual(slot.state, AdapterState.FAILED)

    def test_non_allow_cannot_carry_authorization_material(self):
        for status in (DecisionStatus.DENY, DecisionStatus.UNKNOWN):
            with self.subTest(status=status):
                raw = Decision(status, "fake-external", "7", authorization_ref="urn:fake:authz:1")
                slot, _ = self.open_slot([raw])
                decision = slot.authorize(self.request)
                self.assertIs(decision.status, DecisionStatus.UNKNOWN)
                self.assertEqual(slot.state, AdapterState.FAILED)

    def test_fallback_provider_is_forbidden(self):
        primary = FakeExternalProvider([RuntimeError("down")])
        fallback = FakeExternalProvider([self.allow_decision()])
        with self.assertRaises(FallbackForbiddenError):
            AdapterSlot(primary, fallback_provider=fallback)
        self.assertEqual(fallback.authorize_calls, [])

    def test_manual_single_user_approval_positive_and_negative_paths(self):
        manual = ManualProvider(clock=self.clock(), required_approvals=1)
        work_order = manual.create_work_order(
            "WO-SINGLE-APPROVAL",
            1,
            "prod/example",
            "apply-change",
            "prod/example",
            17,
            "low",
            self.now + timedelta(hours=1),
            "opencode-executor",
        )
        request = AuthorizationRequest.from_work_order(work_order, "op-single-approval")
        self.assertIs(manual.authorize(request).status, DecisionStatus.DENY)
        manual.approve("WO-SINGLE-APPROVAL", principal="user", evidence_ref="approval:user:1")
        allowed = manual.authorize(request)
        self.assertIs(allowed.status, DecisionStatus.ALLOW)
        self.assertEqual(allowed.grant.approved_by, ("user",))
        with self.assertRaises(AuthorizationError):
            manual.approve("WO-SINGLE-APPROVAL", principal="user", evidence_ref="approval:user:2")

        manual.create_work_order(
            "WO-SELF-APPROVAL",
            1,
            "prod/example",
            "apply-change",
            "prod/example",
            17,
            "low",
            self.now + timedelta(hours=1),
            "opencode-executor",
        )
        with self.assertRaises(AuthorizationError):
            manual.approve("WO-SELF-APPROVAL", principal="opencode-executor", evidence_ref="approval:self")

        expired = manual.create_work_order(
            "WO-EXPIRED",
            1,
            "prod/example",
            "apply-change",
            "prod/example",
            17,
            "low",
            self.now - timedelta(seconds=1),
            "opencode-executor",
        )
        self.assertIs(
            manual.authorize(AuthorizationRequest.from_work_order(expired, "op-expired")).status,
            DecisionStatus.DENY,
        )

    def test_real_i3_router_never_falls_back_to_real_manual_provider(self):
        manual = ManualProvider(clock=self.clock(), required_approvals=1)
        work_order = manual.create_work_order(
            "WO-NO-FALLBACK",
            1,
            "prod/example",
            "apply-change",
            "prod/example",
            17,
            "low",
            self.now + timedelta(hours=1),
            "opencode-executor",
        )
        manual.approve("WO-NO-FALLBACK", principal="user", evidence_ref="approval:1")
        request = AuthorizationRequest.from_work_order(work_order, "op-no-fallback")
        provider = FakeExternalProvider([RuntimeError("down")])
        slot = AdapterSlot(provider, clock=self.clock())
        self.assertTrue(slot.open())
        router = AuthorizationRouter(manual, slot, timeout=1.0, clock=self.clock())
        decision = router.authorize(request)
        self.assertIs(decision.status, DecisionStatus.UNKNOWN)
        self.assertEqual(manual.get_work_order("WO-NO-FALLBACK").status, WorkOrderStatus.APPROVED)
        self.assertEqual(len(provider.authorize_calls), 1)

    def test_real_i3_router_accepts_adapter_allow_without_using_manual(self):
        manual = ManualProvider(clock=self.clock(), required_approvals=1)
        slot, provider = self.open_slot([self.allow_decision()])
        router = AuthorizationRouter(manual, slot, timeout=1.0, clock=self.clock())
        decision = router.authorize(self.request)
        self.assertIs(decision.status, DecisionStatus.ALLOW)
        self.assertIsInstance(decision.grant, Grant)
        self.assertEqual(len(provider.authorize_calls), 1)

    def test_closed_slot_is_terminal_and_never_calls_provider(self):
        slot, provider = self.open_slot([self.allow_decision()])
        slot.close()
        decision = slot.authorize(self.request)
        self.assertIs(decision.status, DecisionStatus.UNKNOWN)
        self.assertEqual(decision.reason, "SLOT_NOT_OPEN")
        self.assertEqual(slot.state, AdapterState.CLOSED)
        self.assertEqual(provider.authorize_calls, [])
        with self.assertRaises(SlotClosedError):
            slot.open()

    def test_late_authorize_result_cannot_revive_closed_slot(self):
        outcomes = (
            self.allow_decision(),
            Decision(DecisionStatus.DENY, "fake-external", "7", reason="POLICY_DENIED"),
            Decision(DecisionStatus.UNKNOWN, "fake-external", "7", reason="PROVIDER_UNKNOWN"),
        )
        for outcome in outcomes:
            with self.subTest(status=outcome.status):
                provider = BlockingExternalProvider([outcome])
                slot = AdapterSlot(provider, clock=self.clock())
                self.assertTrue(slot.open())
                decisions = []
                errors = []

                def authorize_in_thread() -> None:
                    try:
                        decisions.append(slot.authorize(self.request))
                    except BaseException as exc:  # pragma: no cover - failure capture
                        errors.append(exc)

                thread = threading.Thread(target=authorize_in_thread, daemon=True)
                thread.start()
                try:
                    self.assertTrue(provider.authorize_entered.wait(timeout=1.0))
                    slot.close()
                    closed_generation = slot.generation
                finally:
                    provider.authorize_release.set()
                thread.join(timeout=2.0)

                self.assertFalse(thread.is_alive())
                self.assertEqual(errors, [])
                self.assertEqual(len(decisions), 1)
                self.assertIs(decisions[0].status, DecisionStatus.UNKNOWN)
                self.assertEqual(decisions[0].reason, "SLOT_NOT_OPEN")
                self.assertEqual(slot.state, AdapterState.CLOSED)
                self.assertEqual(slot.generation, closed_generation)

    def test_late_open_result_after_close_cannot_reopen_stress(self):
        for iteration in range(8):
            with self.subTest(iteration=iteration):
                provider = BlockingDescribeExternalProvider([])
                slot = AdapterSlot(provider, clock=self.clock())
                results: list[bool] = []
                errors: list[BaseException] = []

                def open_in_thread() -> None:
                    try:
                        results.append(slot.open())
                    except BaseException as exc:  # pragma: no cover - failure capture
                        errors.append(exc)

                thread = threading.Thread(target=open_in_thread, daemon=True)
                thread.start()
                try:
                    self.assertTrue(provider.describe_entered.wait(timeout=1.0))
                    slot.close()
                    closed_generation = slot.generation
                finally:
                    provider.describe_release.set()
                    thread.join(timeout=2.0)

                self.assertFalse(thread.is_alive())
                self.assertEqual(errors, [])
                self.assertEqual(results, [False])
                self.assertEqual(provider.describe_calls, 1)
                self.assertEqual(slot.state, AdapterState.CLOSED)
                self.assertEqual(slot.generation, closed_generation)

    def test_late_timeout_result_cannot_revive_failed_or_new_generation_stress(self):
        rng = random.Random(0x1603)
        reopen_cases = [False, True]
        rng.shuffle(reopen_cases)
        for reopen in reopen_cases:
            for iteration in range(4):
                with self.subTest(reopen=reopen, iteration=iteration):
                    provider = TwoGenerationExternalProvider(
                        [self.allow_decision(), self.allow_decision()]
                    )
                    slot = AdapterSlot(
                        provider,
                        timeout_seconds=0.05,
                        clock=self.clock(),
                    )
                    self.assertTrue(slot.open())
                    opened_generation = slot.generation
                    first_results: list[Decision] = []
                    first_errors: list[BaseException] = []

                    def first_authorize() -> None:
                        try:
                            first_results.append(slot.authorize(self.request))
                        except BaseException as exc:  # pragma: no cover - failure capture
                            first_errors.append(exc)

                    first_thread = threading.Thread(target=first_authorize, daemon=True)
                    second_thread: threading.Thread | None = None
                    second_results: list[Decision] = []
                    second_errors: list[BaseException] = []
                    try:
                        first_thread.start()
                        self.assertTrue(provider.first_entered.wait(timeout=1.0))
                        first_thread.join(timeout=2.0)

                        self.assertFalse(first_thread.is_alive())
                        self.assertEqual(first_errors, [])
                        self.assertEqual(len(first_results), 1)
                        self.assertIs(first_results[0].status, DecisionStatus.UNKNOWN)
                        self.assertEqual(first_results[0].reason, "PROVIDER_TIMEOUT")
                        self.assertEqual(slot.state, AdapterState.FAILED)
                        failed_generation = slot.generation
                        self.assertGreater(failed_generation, opened_generation)

                        if reopen:
                            self.assertTrue(slot.open())
                            new_generation = slot.generation
                            self.assertGreater(new_generation, failed_generation)

                            def second_authorize() -> None:
                                try:
                                    second_results.append(slot.authorize(self.request))
                                except BaseException as exc:  # pragma: no cover - failure capture
                                    second_errors.append(exc)

                            second_thread = threading.Thread(
                                target=second_authorize,
                                daemon=True,
                            )
                            second_thread.start()
                            self.assertTrue(provider.second_entered.wait(timeout=1.0))

                            # The timed-out first-generation provider returns while
                            # the new generation is still CALLING.  It must not
                            # alter the new generation or make the slot OPEN.
                            provider.first_release.set()
                            provider.authorize_workers[0].join(timeout=2.0)
                            self.assertFalse(provider.authorize_workers[0].is_alive())
                            self.assertEqual(slot.state, AdapterState.CALLING)
                            self.assertEqual(slot.generation, new_generation)

                            provider.second_release.set()
                            second_thread.join(timeout=2.0)
                            self.assertFalse(second_thread.is_alive())
                            self.assertEqual(second_errors, [])
                            self.assertEqual(len(second_results), 1)
                            self.assertIs(second_results[0].status, DecisionStatus.ALLOW)
                            self.assertEqual(slot.state, AdapterState.OPEN)
                            self.assertEqual(slot.generation, new_generation)
                        else:
                            # Let the abandoned provider call finish after the
                            # adapter has already committed FAILED.  A late ALLOW
                            # must not revive the slot or advance its generation.
                            provider.first_release.set()
                            provider.authorize_workers[0].join(timeout=2.0)
                            self.assertFalse(provider.authorize_workers[0].is_alive())
                            self.assertEqual(slot.state, AdapterState.FAILED)
                            self.assertEqual(slot.generation, failed_generation)
                    finally:
                        provider.first_release.set()
                        provider.second_release.set()
                        first_thread.join(timeout=2.0)
                        if second_thread is not None:
                            second_thread.join(timeout=2.0)
                        for worker in provider.authorize_workers:
                            worker.join(timeout=2.0)

                    self.assertEqual(len(provider.authorize_calls), 2 if reopen else 1)

    def test_secret_guard_rejects_fields_pem_and_credential_urls(self):
        for payload in (
            {"api_key": "not-allowed"},
            {"nested": {"access_token": "not-allowed"}},
            {"evidence_ref": "-----BEGIN PGP SIGNATURE-----\nnot-allowed"},
            {"evidence_ref": "https://idp.example/record?access_token=not-allowed"},
            {"evidence_ref": "Bearer not-allowed"},
        ):
            with self.subTest(payload=payload):
                with self.assertRaises(SecretMaterialError):
                    assert_no_secret_material(payload)

    def test_secret_field_attached_to_request_is_rejected_before_provider_call(self):
        slot, provider = self.open_slot([self.allow_decision()])
        object.__setattr__(self.request, "access_token", "not-allowed")
        decision = slot.authorize(self.request)
        self.assertIs(decision.status, DecisionStatus.UNKNOWN)
        self.assertEqual(slot.state, AdapterState.FAILED)
        self.assertEqual(provider.authorize_calls, [])
        self.assertNotIn("not-allowed", repr(decision))

    def test_secret_field_attached_to_decision_fails_closed(self):
        raw = self.allow_decision()
        object.__setattr__(raw, "signature", "not-allowed")
        slot, provider = self.open_slot([raw])
        decision = slot.authorize(self.request)
        self.assertIs(decision.status, DecisionStatus.UNKNOWN)
        self.assertEqual(slot.state, AdapterState.FAILED)
        self.assertEqual(len(provider.authorize_calls), 1)
        self.assertNotIn("not-allowed", repr(decision))

    def test_free_form_reason_is_reduced_to_safe_code(self):
        deny = Decision(DecisionStatus.DENY, "fake-external", "7", reason="policy says no")
        slot, _ = self.open_slot([deny])
        decision = slot.authorize(self.request)
        self.assertEqual(decision.reason, "PROVIDER_DENIED")
        self.assertNotIn("policy says no", repr(decision))

    def test_package_has_no_sdk_or_manual_provider_implementation(self):
        package = PY_ROOT / "governance_provider_adapter"
        forbidden_imports = {
            "cryptography",
            "Crypto",
            "hashlib",
            "hmac",
            "ssl",
            "jwt",
            "nacl",
            "requests",
            "httpx",
            "boto3",
        }
        for path in package.glob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertNotIn(alias.name.split(".")[0], forbidden_imports, path)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertNotIn(node.module.split(".")[0], forbidden_imports, path)
            self.assertNotIn("class ManualProvider", path.read_text(encoding="utf-8"))


class ProviderV4ContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 12, 5, tzinfo=timezone.utc)
        self.request = AuthorizationRequest(
            work_order_id="WO-I6",
            version=3,
            target="prod/example",
            operation="apply-change",
            scope="prod/example",
            expected_state_version=17,
            risk=RiskLevel.HIGH,
            requester="opencode-executor",
            expires_at=self.now + timedelta(hours=1),
            operation_id="op-i6-1",
            executor="opencode-executor",
            context_ref="urn:fake:session:1",
        )
        self.description = ProviderDescription(
            provider_id="fake-external",
            version="7",
            mode="external",
            assurance="human-single-approval",
            available=True,
        )
        self.golden = {
            vector["id"]: vector
            for vector in load_provider_v4_golden()["vectors"]
        }

    def clock(self):
        return lambda: self.now

    def allow_decision(self, **overrides) -> Decision:
        values = dict(
            status=DecisionStatus.ALLOW,
            provider_id=self.description.provider_id,
            provider_version=self.description.version,
            reason="PROVIDER_ALLOWED",
            authorization_ref="urn:fake:authz:1",
            approved_by=("user",),
            approved_scope=self.request.scope,
            issued_at=self.now,
            expires_at=self.now + timedelta(minutes=30),
            evidence_ref="urn:fake:evidence:1",
        )
        values.update(overrides)
        return Decision(**values)

    def open_slot(self, outcomes, **kwargs):
        timeout_seconds = kwargs.pop("timeout_seconds", 1.0)
        provider = FakeExternalProvider(
            outcomes,
            description=kwargs.pop("description", self.description),
            **kwargs,
        )
        slot = AdapterSlot(provider, timeout_seconds=timeout_seconds, clock=self.clock())
        self.assertTrue(slot.open())
        return slot, provider

    def assert_vector(self, vector_id: str, value) -> None:
        self.assertEqual(value, self.golden[vector_id]["value"])
        self.assertEqual(encode_provider_v4(value).decode("utf-8"), self.golden[vector_id]["canonical_text"])

    def test_golden_vectors_decode_and_independently_reencode(self):
        schema_path = PY_ROOT / "governance_provider_adapter" / "provider-v4.schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        expected_ids = {
            "describe", "approval_policy", "allow", "deny", "unknown", "grant_binding",
            "generation_failure", "generation_reopen", "generation_close",
            "open_timeout", "authorize_timeout", "late_result_rejected",
            "fallback_forbidden", "retry_forbidden", "integration_boundary",
            "rejection_rejected", "rejection_timeout", "rejection_unconfirmed",
        }
        self.assertEqual(set(self.golden), expected_ids)
        for vector_id, vector in self.golden.items():
            with self.subTest(vector=vector_id):
                raw = base64.b64decode(vector["canonical_base64"], validate=True)
                self.assertEqual(raw.decode("utf-8"), vector["canonical_text"])
                self.assertEqual(decode_provider_v4(raw), vector["value"])

                def no_duplicates(pairs):
                    result = {}
                    for key, value in pairs:
                        if key in result:
                            raise AssertionError("independent decoder found a duplicate key")
                        result[key] = value
                    return result

                independently_decoded = json.loads(
                    raw.decode("utf-8"),
                    object_pairs_hook=no_duplicates,
                )
                independently_encoded = _independent_canonical_json(
                    independently_decoded, schema, schema
                ).encode("utf-8")
                self.assertEqual(independently_encoded, raw)

    def test_real_i3_values_project_to_frozen_golden(self):
        self.assert_vector("describe", provider_v4_from_description(self.description))
        self.assert_vector("approval_policy", provider_v4_approval_policy())
        self.assertEqual(self.description.assurance, "human-single-approval")
        self.assertEqual(self.request.requester, "opencode-executor")

        slot, _ = self.open_slot([self.allow_decision()])
        allow = slot.authorize(self.request)
        self.assert_vector("allow", provider_v4_from_decision(allow, self.request))
        self.assert_vector("grant_binding", provider_v4_lifecycle(
            event="authorize",
            generation_before=1,
            generation_after=slot.generation,
            state_before="OPEN",
            state_after=slot.state.value,
            accepted=True,
            reason_code="GRANT_BOUND",
            timeout_ms=5000,
            describe_call_count=2,
            authorize_call_count=1,
            decision_status="ALLOW",
        ))

        deny_raw = Decision(DecisionStatus.DENY, "fake-external", "7", reason="POLICY_DENIED")
        slot, _ = self.open_slot([deny_raw])
        self.assert_vector("deny", provider_v4_from_decision(slot.authorize(self.request), self.request))

        unknown_raw = Decision(DecisionStatus.UNKNOWN, "fake-external", "7", reason="PROVIDER_UNKNOWN")
        slot, _ = self.open_slot([unknown_raw])
        self.assert_vector("unknown", provider_v4_from_decision(slot.authorize(self.request), self.request))

    def test_generation_golden_matches_real_failure_reopen_and_close(self):
        unknown = Decision(DecisionStatus.UNKNOWN, "fake-external", "7", reason="PROVIDER_UNKNOWN")
        slot, provider = self.open_slot([unknown, self.allow_decision()])
        opened_generation = slot.generation
        first = slot.authorize(self.request)
        failed_generation = slot.generation
        self.assertIs(first.status, DecisionStatus.UNKNOWN)
        self.assert_vector("generation_failure", provider_v4_lifecycle(
            event="generation",
            generation_before=opened_generation,
            generation_after=failed_generation,
            state_before="CALLING",
            state_after=slot.state.value,
            accepted=False,
            reason_code="PROVIDER_UNKNOWN",
            timeout_ms=5000,
            describe_call_count=provider.describe_calls,
            authorize_call_count=len(provider.authorize_calls),
            decision_status="UNKNOWN",
        ))

        self.assertTrue(slot.open())
        reopened_generation = slot.generation
        self.assert_vector("generation_reopen", provider_v4_lifecycle(
            event="generation",
            generation_before=failed_generation,
            generation_after=reopened_generation,
            state_before="FAILED",
            state_after=slot.state.value,
            accepted=True,
            reason_code="PROVIDER_OPEN",
            timeout_ms=5000,
            describe_call_count=provider.describe_calls,
            authorize_call_count=len(provider.authorize_calls),
        ))

        slot.close()
        self.assert_vector("generation_close", provider_v4_lifecycle(
            event="generation",
            generation_before=reopened_generation,
            generation_after=slot.generation,
            state_before="OPEN",
            state_after=slot.state.value,
            accepted=False,
            reason_code="SLOT_CLOSED",
            timeout_ms=5000,
            describe_call_count=provider.describe_calls,
            authorize_call_count=len(provider.authorize_calls),
        ))

    def test_open_timeout_golden_matches_real_hard_timeout(self):
        provider = FakeExternalProvider([], describe_delay=0.05)
        slot = AdapterSlot(provider, timeout_seconds=0.005, clock=self.clock())
        self.assertFalse(slot.open())
        self.assert_vector("open_timeout", provider_v4_lifecycle(
            event="open",
            generation_before=0,
            generation_after=slot.generation,
            state_before="NEW",
            state_after=slot.state.value,
            accepted=False,
            reason_code=slot.last_reason_code,
            timeout_ms=5,
            describe_call_count=provider.describe_calls,
            authorize_call_count=len(provider.authorize_calls),
        ))

    def test_authorize_timeout_golden_matches_real_hard_timeout(self):
        slot, provider = self.open_slot([self.allow_decision()], delay=0.05, timeout_seconds=0.005)
        opened_generation = slot.generation
        decision = slot.authorize(self.request)
        self.assertIs(decision.status, DecisionStatus.UNKNOWN)
        self.assert_vector("authorize_timeout", provider_v4_lifecycle(
            event="authorize",
            generation_before=opened_generation,
            generation_after=slot.generation,
            state_before="OPEN",
            state_after=slot.state.value,
            accepted=False,
            reason_code=decision.reason,
            timeout_ms=5,
            describe_call_count=provider.describe_calls,
            authorize_call_count=len(provider.authorize_calls),
            decision_status="UNKNOWN",
        ))

    def test_late_result_golden_matches_real_generation_rejection(self):
        provider = BlockingExternalProvider([self.allow_decision()])
        slot = AdapterSlot(provider, clock=self.clock())
        self.assertTrue(slot.open())
        opened_generation = slot.generation
        decisions = []
        errors = []

        def authorize_in_thread() -> None:
            try:
                decisions.append(slot.authorize(self.request))
            except BaseException as exc:  # pragma: no cover - failure capture
                errors.append(exc)

        thread = threading.Thread(target=authorize_in_thread, daemon=True)
        thread.start()
        try:
            self.assertTrue(provider.authorize_entered.wait(timeout=1.0))
            slot.close()
            closed_generation = slot.generation
        finally:
            provider.authorize_release.set()
            thread.join(timeout=2.0)
        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(len(decisions), 1)
        self.assertEqual(decisions[0].reason, "SLOT_NOT_OPEN")
        self.assert_vector("late_result_rejected", provider_v4_lifecycle(
            event="late_result",
            generation_before=opened_generation,
            generation_after=closed_generation,
            state_before="CALLING",
            state_after=slot.state.value,
            accepted=False,
            reason_code=decisions[0].reason,
            timeout_ms=5000,
            describe_call_count=provider.describe_calls,
            authorize_call_count=len(provider.authorize_calls),
            late_result_accepted=False,
            decision_status="UNKNOWN",
        ))

    def test_fallback_and_retry_golden_match_real_zero_call_counts(self):
        primary = FakeExternalProvider([])
        fallback = FakeExternalProvider([self.allow_decision()])
        with self.assertRaises(FallbackForbiddenError):
            AdapterSlot(primary, fallback_provider=fallback)
        self.assert_vector("fallback_forbidden", provider_v4_lifecycle(
            event="fallback_attempt",
            generation_before=0,
            generation_after=0,
            state_before="NEW",
            state_after="NEW",
            accepted=False,
            reason_code="FALLBACK_FORBIDDEN",
            timeout_ms=5000,
            describe_call_count=primary.describe_calls,
            authorize_call_count=len(primary.authorize_calls),
        ))
        self.assertEqual(fallback.describe_calls, 0)
        self.assertEqual(fallback.authorize_calls, [])

        unknown = Decision(DecisionStatus.UNKNOWN, "fake-external", "7", reason="PROVIDER_UNKNOWN")
        slot, provider = self.open_slot([unknown])
        slot.authorize(self.request)
        failed_generation = slot.generation
        second = slot.authorize(self.request)
        self.assertEqual(second.reason, "SLOT_NOT_OPEN")
        self.assert_vector("retry_forbidden", provider_v4_lifecycle(
            event="retry_attempt",
            generation_before=failed_generation,
            generation_after=slot.generation,
            state_before="FAILED",
            state_after=slot.state.value,
            accepted=False,
            reason_code=second.reason,
            timeout_ms=5000,
            describe_call_count=provider.describe_calls,
            authorize_call_count=len(provider.authorize_calls),
            decision_status="UNKNOWN",
        ))
        self.assertEqual(len(provider.authorize_calls), 1)

    def test_decoder_rejects_v1_unknown_missing_and_secret_fields(self):
        value = copy.deepcopy(self.golden["describe"]["value"])
        legacy = copy.deepcopy(value)
        legacy["schema_version"] = "provider-describe/v1"
        with self.assertRaises(ProviderV4Error) as caught:
            encode_provider_v4(legacy)
        self.assertEqual(caught.exception.reason_code, "UNSUPPORTED_SCHEMA_VERSION")

        unknown = copy.deepcopy(value)
        unknown["unexpected"] = "not-allowed"
        with self.assertRaises(ProviderV4Error) as caught:
            encode_provider_v4(unknown)
        self.assertEqual(caught.exception.reason_code, "UNKNOWN_FIELD")

        missing = copy.deepcopy(value)
        del missing["available"]
        with self.assertRaises(ProviderV4Error) as caught:
            encode_provider_v4(missing)
        self.assertEqual(caught.exception.reason_code, "MISSING_FIELD")

        secret = copy.deepcopy(value)
        secret["api_key"] = "not-allowed"
        with self.assertRaises(ProviderV4Error) as caught:
            encode_provider_v4(secret)
        self.assertEqual(caught.exception.reason_code, "SECRET_MATERIAL")
        self.assertNotIn("not-allowed", str(caught.exception))

    def test_decoder_rejects_every_noncanonical_byte_form(self):
        vector = self.golden["describe"]
        canonical = vector["canonical_text"].encode("utf-8")
        reordered = json.dumps(
            dict(reversed(list(vector["value"].items()))),
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        duplicate = canonical.replace(
            b'"schema_version":"provider-describe/v4",',
            b'"schema_version":"provider-describe/v4","schema_version":"provider-describe/v4",',
            1,
        )
        cases = {
            "trailing_newline": (canonical + b"\n", "NONCANONICAL_BYTES"),
            "leading_space": (b" " + canonical, "NONCANONICAL_BYTES"),
            "insignificant_space": (canonical.replace(b"{", b"{ ", 1), "NONCANONICAL_BYTES"),
            "reordered_keys": (reordered, "NONCANONICAL_BYTES"),
            "bom": (b"\xef\xbb\xbf" + canonical, "NONCANONICAL_BYTES"),
            "duplicate_key": (duplicate, "DUPLICATE_KEY"),
            "invalid_utf8": (b"\xff", "NONCANONICAL_BYTES"),
        }
        for name, (raw, reason_code) in cases.items():
            with self.subTest(case=name):
                with self.assertRaises(ProviderV4Error) as caught:
                    decode_provider_v4(raw)
                self.assertEqual(caught.exception.reason_code, reason_code)

    def test_allow_grant_binding_drift_is_rejected(self):
        original = self.golden["allow"]["value"]
        mutations = (
            ("grant_target", lambda value: value["grant"].__setitem__("target", "prod/other")),
            ("grant_consumed", lambda value: value["grant"].__setitem__("consumed", True)),
            ("grant_operation", lambda value: value["grant"].__setitem__("operation_id", "other-op")),
            ("grant_attempt", lambda value: value["grant"].__setitem__("attempt", 1)),
            ("authorization_ref", lambda value: value.__setitem__("authorization_ref", "urn:fake:other")),
            ("approved_scope", lambda value: value.__setitem__("approved_scope", "prod/other")),
            ("expires_at", lambda value: value.__setitem__("expires_at", "2026-12-05T00:31:00Z")),
            ("approved_by", lambda value: value.__setitem__("approved_by", ["approver-other"])),
            ("evidence_ref", lambda value: value.__setitem__("evidence_ref", "urn:fake:other")),
        )
        for name, mutate in mutations:
            with self.subTest(mutation=name):
                value = copy.deepcopy(original)
                mutate(value)
                with self.assertRaises(ProviderV4Error):
                    encode_provider_v4(value)

    def test_non_allow_cannot_carry_grant_or_authorization_material(self):
        for status in ("DENY", "UNKNOWN"):
            with self.subTest(status=status):
                value = copy.deepcopy(self.golden[status.lower()]["value"])
                value["grant"] = copy.deepcopy(self.golden["allow"]["value"]["grant"])
                value["authorization_ref"] = "urn:fake:authz:1"
                with self.assertRaises(ProviderV4Error):
                    encode_provider_v4(value)

    def test_r3_r5_r8_boundary_and_independent_rejection_receipts(self):
        boundary = provider_v4_integration_boundary()
        self.assert_vector("integration_boundary", boundary)
        self.assertEqual(boundary["provider_methods"], ["describe", "authorize"])
        policy = boundary["approval_policy"]
        self.assertEqual(policy["mode"], "human-single-approval")
        self.assertEqual(policy["required_approvals"], 1)
        self.assertEqual(policy["high_risk_approvals"], 1)
        self.assertEqual(policy["requester_role"], "OpenCode执行身份")
        self.assertEqual(policy["approver_role"], "用户身份")
        self.assertEqual(policy["acceptor_role"], "mcode")
        self.assertTrue(policy["acceptor_must_differ_from_approver"])
        self.assertFalse(policy["second_human_approver_required"])
        restore = boundary["production_restore"]
        self.assertEqual(restore["trigger"], ["mcode_independent_acceptance", "independent_close"])
        self.assertFalse(restore["second_human_approval_required"])
        self.assertEqual(restore["preconditions"], [
            "window_scope", "production_sentinel", "writer_lock",
            "db_holder", "page_ledger", "master_precheck",
        ])
        self.assertEqual(restore["on_any_failure"], "do_not_restore")
        self.assertFalse(boundary["i6_replaces_consumer"])
        self.assertFalse(boundary["i6_replaces_production_router"])
        self.assertEqual(boundary["unfreeze_authorization"]["authority"], "integration_layer")
        self.assertEqual(boundary["unfreeze_authorization"]["i1_role"], "audit_only")
        self.assertEqual(boundary["z4_control_storage"]["table"], "ledger_control")
        self.assertFalse(boundary["z4_control_storage"]["business_page"])

        for outcome, vector_id, action in (
            ("rejected", "rejection_rejected", "authorization.consume.intent"),
            ("timeout", "rejection_timeout", "authorization.consume.intent"),
            ("unconfirmed", "rejection_unconfirmed", "authorization.consume.result"),
        ):
            with self.subTest(outcome=outcome):
                value = provider_v4_control_rejection(
                    outcome,
                    action=action,
                    device_id="device-A",
                    created_at=self.now,
                )
                self.assert_vector(vector_id, value)
                receipt = value["receipt"]
                self.assertEqual(receipt["schema_version"], "control-rejection-receipt/v1")
                self.assertIsNone(receipt["echo"])
                for forbidden in ("accepted", "control_seq", "checkpoint_ref"):
                    self.assertNotIn(forbidden, receipt)

    def test_r8_minimum_six_field_rejection_receipt_allows_optional_echo(self):
        for outcome, reason_code in (
            ("rejected", "PROVIDER_REJECTED"),
            ("timeout", "PROVIDER_TIMEOUT"),
            ("unconfirmed", "PROVIDER_UNCONFIRMED"),
        ):
            for echo_mode in ("missing", "null"):
                with self.subTest(outcome=outcome, echo=echo_mode):
                    receipt = {
                        "schema_version": "control-rejection-receipt/v1",
                        "control_id": None,
                        "action": "unfreeze",
                        "device_id": None,
                        "reason_code": reason_code,
                        "created_at": "2026-12-05T00:00:00Z",
                    }
                    if echo_mode == "null":
                        receipt["echo"] = None
                    value = {
                        "schema_version": "provider-control-rejection/v4",
                        "outcome": outcome,
                        "receipt": receipt,
                    }
                    self.assertEqual(validate_provider_v4(value), value)
                    self.assertEqual(decode_provider_v4(encode_provider_v4(value)), value)
                    self.assertNotIn("checkpoint_ref", receipt)

    def test_r8_receipt_still_requires_each_of_the_six_fields(self):
        original = copy.deepcopy(self.golden["rejection_rejected"]["value"]["receipt"])
        for field in (
            "schema_version", "control_id", "action", "device_id", "reason_code", "created_at",
        ):
            with self.subTest(field=field):
                receipt = copy.deepcopy(original)
                del receipt[field]
                value = copy.deepcopy(self.golden["rejection_rejected"]["value"])
                value["receipt"] = receipt
                with self.assertRaises(ProviderV4Error) as caught:
                    encode_provider_v4(value)
                self.assertEqual(caught.exception.reason_code, "MISSING_FIELD")

        for field in ("accepted", "control_seq", "checkpoint_ref"):
            with self.subTest(forbidden=field):
                value = copy.deepcopy(self.golden["rejection_rejected"]["value"])
                value["receipt"][field] = "not-allowed"
                with self.assertRaises(ProviderV4Error) as caught:
                    encode_provider_v4(value)
                self.assertEqual(caught.exception.reason_code, "UNKNOWN_FIELD")

    def test_schema_golden_and_package_remain_zero_digest_and_secret_free(self):
        package = PY_ROOT / "governance_provider_adapter"
        schema_text = (package / "provider-v4.schema.json").read_text(encoding="utf-8")
        golden = load_provider_v4_golden()
        assert_no_secret_material(golden)
        forbidden_keys = {
            "digest", "hash", "hash_value", "checksum", "sha256", "sha1", "md5",
            "signature", "signature_bytes", "private_key", "public_key", "nonce",
            "certificate", "certificate_chain", "cert_chain", "api_key",
            "access_token", "client_secret", "keyring",
        }

        def visit(value):
            if isinstance(value, dict):
                for key, child in value.items():
                    normalized = key.strip().lower().replace("-", "_")
                    self.assertNotIn(normalized, forbidden_keys)
                    visit(child)
            elif isinstance(value, list):
                for child in value:
                    visit(child)

        visit(json.loads(schema_text))
        visit(golden)


if __name__ == "__main__":
    unittest.main()

"""I6 acceptance tests for the real I3-backed external-provider adapter slot.

Only the external provider is faked.  Contracts, validation, hard timeouts, and
routing come from the real I3 packages in this worktree; the adapter slot is the
real implementation under test.  No network, IdP, SDK, or production state is
used.
"""
from __future__ import annotations

import ast
from dataclasses import replace
from datetime import datetime, timedelta, timezone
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
    SecretMaterialError,
    SlotClosedError,
    assert_no_secret_material,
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
            assurance="test-only",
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
            requester="requester-1",
            expires_at=self.now + timedelta(hours=1),
            operation_id="op-i6-1",
            executor="executor-1",
            context_ref="urn:fake:session:1",
        )
        self.description = ProviderDescription(
            provider_id="fake-external",
            version="7",
            mode="external",
            assurance="test-only",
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
            approved_by=("approver-1", "approver-2"),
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
            approved_by=("approver-1", "approver-2"),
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

    def test_real_i3_router_never_falls_back_to_real_manual_provider(self):
        manual = ManualProvider(clock=self.clock())
        work_order = manual.create_work_order(
            "WO-NO-FALLBACK",
            1,
            "prod/example",
            "apply-change",
            "prod/example",
            17,
            "low",
            self.now + timedelta(hours=1),
            "requester-1",
        )
        manual.approve("WO-NO-FALLBACK", principal="approver-1", evidence_ref="approval:1")
        manual.approve("WO-NO-FALLBACK", principal="approver-2", evidence_ref="approval:2")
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
        manual = ManualProvider(clock=self.clock())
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


if __name__ == "__main__":
    unittest.main()

"""I3 authorization-boundary acceptance tests (no production gates or I1 imports)."""
from __future__ import annotations

import ast
import io
import json
import logging
import time
import unittest
from dataclasses import asdict, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

from governance_auth import (
    ACCEPTED,
    AUTHORIZED,
    EXECUTED,
    AuthorizationError,
    AuthorizationRequest,
    AuthorizationRouter,
    Decision,
    DecisionStatus,
    ExternalProvider,
    GovernanceStore,
    LightState,
    Lights,
    ManualProvider,
    ProviderDescription,
    ProviderFailure,
    RiskLevel,
    WorkOrder,
    append_with_authorization,
    authorize_with_provider,
)
from governance_auth.provider import _call_with_timeout


class Clock:
    def __init__(self, now: datetime | None = None) -> None:
        self.now = now or datetime(2026, 12, 5, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        return self.now


class FakeAppender:
    def __init__(self, *, fail: bool = False) -> None:
        self.events: list[tuple[str, dict]] = []
        self.fail = fail
        self.refs: list[str] = []

    def append(self, event_type, payload):
        if self.fail:
            raise RuntimeError("fake append failure")
        ref = f"event:{len(self.events) + 1}"
        self.events.append((event_type, dict(payload)))
        self.refs.append(ref)
        return ref


class FakeExternal:
    def __init__(self, *, decision=None, error=None, description=None, delay: float = 0.0) -> None:
        self.decision = decision
        self.error = error
        self.description = description or ProviderDescription("fake-idp", "7", mode="external")
        self.delay = delay
        self.calls = 0

    def describe(self):
        return self.description

    def authorize(self, request):
        self.calls += 1
        if self.delay:
            time.sleep(self.delay)
        if self.error is not None:
            raise self.error
        return self.decision


class ManualProviderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.clock = Clock()
        self.provider = ManualProvider(clock=self.clock)

    def work_order(self, *, risk="low", required_approvals=None, work_order_id="WO-1"):
        return self.provider.create_work_order(
            work_order_id=work_order_id,
            version=1,
            target="prod-db",
            operation="apply-migration",
            scope="schema:public",
            expected_state_version=41,
            risk=risk,
            expires_at=self.clock.now + timedelta(hours=1),
            requester="alice",
            required_approvals=required_approvals,
        )

    def approve(self, work_order_id="WO-1"):
        self.provider.approve(work_order_id, principal="bob", evidence_ref="approval:bob:1")

    def request(self, work_order: WorkOrder, operation_id="op-1"):
        return AuthorizationRequest.from_work_order(work_order, operation_id, executor="alice")

    def test_work_order_has_all_frozen_fields(self):
        wo = self.work_order()
        self.assertEqual(wo.work_order_id, "WO-1")
        self.assertEqual(wo.version, 1)
        self.assertEqual(wo.target, "prod-db")
        self.assertEqual(wo.operation, "apply-migration")
        self.assertEqual(wo.scope, "schema:public")
        self.assertEqual(wo.expected_state_version, 41)
        self.assertEqual(wo.risk, RiskLevel.LOW)
        self.assertEqual(wo.requester, "alice")
        self.assertEqual(wo.expires_at, self.clock.now + timedelta(hours=1))

    def test_default_manual_requires_single_user_approval(self):
        wo = self.work_order()
        self.assertEqual(wo.required_approvals, 1)
        self.assertEqual(self.provider.describe().assurance, "human-single-approval")
        self.provider.approve(wo.work_order_id, principal="bob", evidence_ref="bob-ref")
        allowed = self.provider.authorize(self.request(wo))
        self.assertTrue(allowed.allowed)
        self.assertEqual(allowed.grant.approved_by, ("bob",))

    def test_default_high_risk_requires_single_user_approval(self):
        wo = self.work_order(risk="high")
        self.assertEqual(wo.required_approvals, 1)
        self.provider.approve(wo.work_order_id, principal="bob", evidence_ref="bob-ref")
        self.assertTrue(self.provider.authorize(self.request(wo)).allowed)

    def test_invalid_approval_counts_are_rejected(self):
        with self.assertRaises(ValueError):
            ManualProvider(clock=self.clock, required_approvals=0)
        with self.assertRaises(ValueError):
            ManualProvider(clock=self.clock, high_risk_approvals=False)
        with self.assertRaises(ValueError):
            WorkOrder(
                "WO-BAD", 1, "prod", "write", "file:x", 1, RiskLevel.LOW,
                self.clock.now + timedelta(hours=1), "alice", required_approvals=0,
            )

    def test_requester_cannot_approve_own_production_write(self):
        wo = self.work_order()
        with self.assertRaisesRegex(AuthorizationError, "SELF_APPROVAL"):
            self.provider.approve(wo.work_order_id, principal="alice", evidence_ref="self-ref")
        self.provider.approve(wo.work_order_id, principal="bob", evidence_ref="bob-ref")
        with self.assertRaisesRegex(AuthorizationError, "SELF_APPROVAL"):
            self.provider.approve(wo.work_order_id, principal="alice", evidence_ref="self-ref-2")

    def test_duplicate_approver_does_not_count_twice(self):
        wo = self.work_order()
        self.provider.approve(wo.work_order_id, principal="bob", evidence_ref="bob-ref")
        with self.assertRaisesRegex(AuthorizationError, "DUPLICATE_APPROVER"):
            self.provider.approve(wo.work_order_id, principal="bob", evidence_ref="bob-ref-2")

    def test_explicit_single_approval_configuration_is_preserved(self):
        provider = ManualProvider(clock=self.clock, required_approvals=1, high_risk_approvals=1)
        wo = provider.create_work_order(
            "WO-HIGH", 1, "prod", "delete", "cluster:x", 9, "high",
            self.clock.now + timedelta(hours=1), "alice",
        )
        provider.approve("WO-HIGH", principal="bob", evidence_ref="bob-ref")
        self.assertTrue(provider.authorize(AuthorizationRequest.from_work_order(wo, "op-high")).allowed)

    def test_authorize_is_idempotent_before_consumption(self):
        wo = self.work_order()
        self.approve()
        first = self.provider.authorize(self.request(wo, "op-1"))
        second = self.provider.authorize(self.request(wo, "op-2"))
        self.assertTrue(first.allowed and second.allowed)
        self.assertEqual(first.grant_ref, second.grant_ref)

    def test_scope_target_operation_and_state_mismatches_are_denied(self):
        wo = self.work_order()
        self.approve()
        req = self.request(wo)
        for field, value in (
            ("scope", "schema:other"),
            ("target", "prod-other"),
            ("operation", "rollback"),
            ("expected_state_version", 42),
            ("version", 2),
        ):
            with self.subTest(field=field):
                decision = self.provider.authorize(replace(req, **{field: value}))
                self.assertEqual(decision.status, DecisionStatus.DENY)
                self.assertIn("REQUEST_MISMATCH", decision.reason)

    def test_work_order_is_consumed_once_and_replay_is_rejected(self):
        wo = self.work_order()
        self.approve()
        decision = self.provider.authorize(self.request(wo))
        first = self.provider.consume(decision.grant_ref, operation_id="op-1")
        second = self.provider.consume(decision.grant_ref, operation_id="op-2")
        self.assertTrue(first.consumed)
        self.assertEqual(first.attempt, 1)
        self.assertFalse(second.consumed)
        self.assertEqual(second.status.value, "REPLAY")
        self.assertFalse(self.provider.authorize(self.request(wo, "op-3")).allowed)

    def test_expired_work_order_is_denied(self):
        wo = self.work_order()
        self.approve()
        self.clock.now = wo.expires_at + timedelta(seconds=1)
        decision = self.provider.authorize(self.request(wo))
        self.assertEqual(decision.status, DecisionStatus.DENY)
        self.assertIn("EXPIRED", decision.reason)

    def test_revoked_work_order_is_denied(self):
        wo = self.work_order()
        self.approve()
        self.provider.revoke(wo.work_order_id, principal="admin", reason="incident")
        decision = self.provider.authorize(self.request(wo))
        self.assertEqual(decision.status, DecisionStatus.DENY)
        self.assertIn("REVOKED", decision.reason)

    def test_revoked_grant_cannot_be_consumed(self):
        wo = self.work_order()
        self.approve()
        decision = self.provider.authorize(self.request(wo))
        self.provider.revoke_grant(decision.grant_ref, principal="admin")
        result = self.provider.consume(decision.grant_ref, operation_id="op-1")
        self.assertFalse(result.consumed)
        self.assertEqual(result.reason, "REVOKED")


class LightsTests(unittest.TestCase):
    def test_lights_enforce_authorized_executed_accepted_order(self):
        lights = Lights()
        with self.assertRaisesRegex(AuthorizationError, "requires AUTHORIZED"):
            lights.executed("exec:1", principal="executor")
        lights.authorized("grant:1", work_order_id="WO-1")
        with self.assertRaisesRegex(AuthorizationError, "requires EXECUTED"):
            lights.accepted("accept:1", principal="reviewer")
        lights.executed("exec:1", work_order_id="WO-1", principal="executor")
        lights.accepted("accept:1", work_order_id="WO-1", principal="reviewer")
        state = lights.snapshot("WO-1")
        self.assertTrue(state.authorized and state.executed and state.accepted)
        self.assertEqual(set(state.lights), {AUTHORIZED, EXECUTED, ACCEPTED})

    def test_executor_cannot_accept_own_execution(self):
        lights = Lights()
        lights.authorized("grant:1", work_order_id="WO-1")
        lights.executed("exec:1", work_order_id="WO-1", principal="executor")
        with self.assertRaisesRegex(AuthorizationError, "SELF_ACCEPTANCE"):
            lights.accepted("accept:1", work_order_id="WO-1", principal="executor")
        self.assertFalse(lights.snapshot("WO-1").accepted)

    def test_no_combined_green_state_is_exposed(self):
        state = LightState(authorized=True, executed=True, accepted=True)
        self.assertFalse(hasattr(state, "green"))
        self.assertFalse(hasattr(state, "GREEN"))
        self.assertEqual(state.as_dict()["accepted"], True)


class ExternalProviderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.clock = Clock()
        self.manual = ManualProvider(clock=self.clock)
        self.wo = self.manual.create_work_order(
            "WO-EXT", 1, "prod", "write", "file:x", 3, "medium",
            self.clock.now + timedelta(hours=1), "alice",
        )
        self.manual.approve("WO-EXT", principal="bob", evidence_ref="bob")
        self.request = AuthorizationRequest.from_work_order(self.wo, "op-ext")

    def allow_decision(self, **overrides):
        values = dict(
            status=DecisionStatus.ALLOW,
            provider_id="fake-idp",
            provider_version="7",
            authorization_ref="external-grant:1",
            approved_by=("idp-admin",),
            approved_scope=self.request.scope,
            issued_at=self.clock.now,
            expires_at=self.request.expires_at,
            evidence_ref="opaque-provider-record",
        )
        values.update(overrides)
        return Decision(**values)

    def test_external_allow_decision_is_bound_to_request(self):
        provider = FakeExternal(decision=self.allow_decision())
        decision = authorize_with_provider(provider, self.request, clock=self.clock)
        self.assertTrue(decision.allowed)
        self.assertEqual(decision.grant_ref, "external-grant:1")
        self.assertEqual(decision.grant.scope, self.request.scope)

    def test_exception_fails_closed(self):
        provider = FakeExternal(error=RuntimeError("idp down"))
        decision = authorize_with_provider(provider, self.request, clock=self.clock)
        self.assertEqual(decision.status, DecisionStatus.UNKNOWN)
        self.assertIn("PROVIDER_FAILURE", decision.reason)

    def test_provider_failure_string_does_not_echo_secret_placeholder(self):
        secret = "test-only-secret-placeholder"

        def fail():
            raise RuntimeError(f"credential rejected: {secret}")

        for timeout in (None, 5.0):
            with self.subTest(timeout=timeout):
                with self.assertRaises(ProviderFailure) as caught:
                    _call_with_timeout(fail, timeout, "authorize")
                self.assertNotIn(secret, str(caught.exception))
                self.assertIn("authorize failed", str(caught.exception))
                self.assertIn("RuntimeError", str(caught.exception))

    def test_router_describe_without_timeout_does_not_echo_secret(self):
        secret = "test-only-secret-placeholder"

        class FailingExternal(FakeExternal):
            def describe(self):
                raise RuntimeError(f"credential rejected: {secret}")

        router = AuthorizationRouter(
            self.manual,
            FailingExternal(error=RuntimeError(f"credential rejected: {secret}")),
            timeout=None,
            clock=self.clock,
        )
        with self.assertRaises(ProviderFailure) as caught:
            router.describe()
        self.assertNotIn(secret, str(caught.exception))
        self.assertIn("describe failed", str(caught.exception))
        self.assertIn("RuntimeError", str(caught.exception))

    def test_provider_exception_does_not_echo_secret_into_decision_or_logs(self):
        secret = "test-only-secret-placeholder"
        for stage in ("describe", "authorize"):
            with self.subTest(stage=stage):
                class FailingExternal(FakeExternal):
                    def describe(self):
                        if stage == "describe":
                            raise RuntimeError(f"credential rejected: {secret}")
                        return super().describe()

                provider = FailingExternal(error=RuntimeError(f"credential rejected: {secret}"))
                stream = io.StringIO()
                handler = logging.StreamHandler(stream)
                logger = logging.getLogger("governance_auth")
                logger.addHandler(handler)
                try:
                    decision = authorize_with_provider(provider, self.request, clock=self.clock)
                finally:
                    logger.removeHandler(handler)
                self.assertEqual(decision.status, DecisionStatus.UNKNOWN)
                self.assertIn("PROVIDER_FAILURE", decision.reason)
                surfaces = {
                    "reason": decision.reason,
                    "repr": repr(decision),
                    "serialized": json.dumps(asdict(decision), default=str),
                    "logs": stream.getvalue(),
                }
                for surface, text in surfaces.items():
                    self.assertNotIn(secret, text, f"{stage}: {surface} leaked secret")

    def test_router_external_failure_does_not_echo_secret_or_fall_back_to_manual(self):
        secret = "test-only-secret-placeholder"

        class FailingExternal(FakeExternal):
            def describe(self):
                raise RuntimeError(f"credential rejected: {secret}")

        router = AuthorizationRouter(
            self.manual, FailingExternal(error=RuntimeError(f"credential rejected: {secret}")),
            clock=self.clock,
        )
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        logger = logging.getLogger("governance_auth")
        logger.addHandler(handler)
        try:
            with self.assertRaises(ProviderFailure) as caught:
                router.describe()
            decision = router.authorize(self.request)
        finally:
            logger.removeHandler(handler)
        self.assertEqual(decision.status, DecisionStatus.UNKNOWN)
        self.assertIn("PROVIDER_FAILURE", decision.reason)
        surfaces = {
            "failure": str(caught.exception),
            "reason": decision.reason,
            "repr": repr(decision),
            "serialized": json.dumps(asdict(decision), default=str),
            "logs": stream.getvalue(),
        }
        for surface, text in surfaces.items():
            self.assertNotIn(secret, text, f"{surface} leaked secret")
        self.assertFalse(decision.allowed)

    def test_timeout_fails_closed(self):
        provider = FakeExternal(decision=self.allow_decision(), delay=0.05)
        decision = authorize_with_provider(provider, self.request, timeout=0.005, clock=self.clock)
        self.assertEqual(decision.status, DecisionStatus.UNKNOWN)
        self.assertIn("PROVIDER_TIMEOUT", decision.reason)

    def test_unknown_fails_closed(self):
        provider = FakeExternal(decision=Decision(DecisionStatus.UNKNOWN, "fake-idp", "7", "cannot decide"))
        decision = authorize_with_provider(provider, self.request, clock=self.clock)
        self.assertEqual(decision.status, DecisionStatus.UNKNOWN)

    def test_malformed_decision_fails_closed(self):
        provider = FakeExternal(decision={"status": "ALLOW"})
        decision = authorize_with_provider(provider, self.request, clock=self.clock)
        self.assertEqual(decision.status, DecisionStatus.UNKNOWN)
        self.assertIn("MALFORMED_DECISION", decision.reason)

    def test_scope_mismatch_fails_closed(self):
        provider = FakeExternal(decision=self.allow_decision(approved_scope="file:other"))
        decision = authorize_with_provider(provider, self.request, clock=self.clock)
        self.assertEqual(decision.status, DecisionStatus.UNKNOWN)
        self.assertIn("PROVIDER_FAILURE: scope_mismatch", decision.reason)

    def test_malformed_description_fails_closed(self):
        provider = FakeExternal(decision=self.allow_decision(), description={"provider_id": "fake-idp"})
        decision = authorize_with_provider(provider, self.request, clock=self.clock)
        self.assertEqual(decision.status, DecisionStatus.UNKNOWN)

    def test_configured_provider_failure_never_falls_back_to_manual(self):
        class CountingManual(ManualProvider):
            def __init__(self, **kwargs):
                super().__init__(**kwargs)
                self.authorize_calls = 0

            def authorize(self, request):
                self.authorize_calls += 1
                return super().authorize(request)

        manual = CountingManual(clock=self.clock)
        wo = manual.create_work_order(
            "WO-NOFALLBACK", 1, "prod", "write", "file:x", 3, "low",
            self.clock.now + timedelta(hours=1), "alice",
        )
        manual.approve("WO-NOFALLBACK", principal="bob", evidence_ref="bob")
        req = AuthorizationRequest.from_work_order(wo, "op-no-fallback")
        router = AuthorizationRouter(manual, FakeExternal(error=RuntimeError("down")), clock=self.clock)
        decision = router.authorize(req)
        self.assertEqual(decision.status, DecisionStatus.UNKNOWN)
        self.assertEqual(manual.authorize_calls, 0)

    def test_unconfigured_router_uses_manual(self):
        router = AuthorizationRouter(self.manual, None, clock=self.clock)
        self.assertTrue(router.authorize(self.request).allowed)

    def test_external_provider_is_only_an_abstract_protocol(self):
        self.assertTrue(getattr(ExternalProvider, "_is_protocol", False))
        package = Path(__file__).resolve().parents[2] / "py" / "governance_auth"
        forbidden = {"cryptography", "Crypto", "hashlib", "hmac", "ssl", "jwt", "nacl"}
        for path in package.glob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertNotIn(alias.name.split(".")[0], forbidden, path)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertNotIn(node.module.split(".")[0], forbidden, path)


class AppendAndStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.clock = Clock()
        self.provider = ManualProvider(clock=self.clock)
        self.wo = self.provider.create_work_order(
            "WO-APPEND", 1, "prod", "write", "file:x", 5, "low",
            self.clock.now + timedelta(hours=1), "alice",
        )
        self.provider.approve("WO-APPEND", principal="bob", evidence_ref="bob")
        self.request = AuthorizationRequest.from_work_order(self.wo, "op-append")
        self.decision = self.provider.authorize(self.request)

    def test_append_with_authorization_consumes_and_appends_references(self):
        appender = FakeAppender()
        result = append_with_authorization(appender, self.decision, self.request)
        self.assertTrue(result.appended)
        self.assertEqual(result.event_ref, "event:1")
        self.assertEqual(result.attempt, 1)
        event_type, payload = appender.events[0]
        self.assertEqual(event_type, "authorization.consumed")
        self.assertEqual(payload["grant_ref"], self.decision.grant_ref)
        self.assertEqual(payload["operation_id"], "op-append")
        self.assertEqual(payload["scope"], "file:x")
        self.assertNotIn("signature", payload)
        self.assertNotIn("key", payload)
        self.assertTrue(self.provider.get_grant(self.decision.grant_ref).consumed)
        with self.assertRaises(AuthorizationError):
            append_with_authorization(appender, self.decision, self.request)

    def test_append_failure_rolls_back_consumption_for_fake_appender(self):
        appender = FakeAppender(fail=True)
        with self.assertRaisesRegex(RuntimeError, "fake append failure"):
            append_with_authorization(appender, self.decision, self.request)
        self.assertFalse(self.provider.get_grant(self.decision.grant_ref).consumed)
        retry = self.provider.consume(self.decision.grant_ref, operation_id="op-append")
        self.assertTrue(retry.consumed)

    def test_grant_request_binding_is_checked_before_append(self):
        appender = FakeAppender()
        mismatched = replace(self.request, scope="file:other")
        with self.assertRaisesRegex(AuthorizationError, "scope mismatch"):
            append_with_authorization(appender, self.decision, mismatched)
        self.assertEqual(appender.events, [])
        self.assertFalse(self.provider.get_grant(self.decision.grant_ref).consumed)

    def test_authorization_execution_acceptance_zones_have_separate_writers(self):
        auth = FakeAppender()
        execution = FakeAppender()
        acceptance = FakeAppender()
        store = GovernanceStore(
            authorization=auth,
            execution=execution,
            acceptance=acceptance,
            authorization_writers={"approver"},
            execution_writers={"executor"},
            acceptance_writers={"reviewer"},
        )
        store.record_authorization(principal="approver", event_type="authorized", payload={"ref": "g"})
        store.record_execution(principal="executor", event_type="executed", payload={"ref": "e"})
        store.record_acceptance(principal="reviewer", event_type="accepted", payload={"ref": "v"})
        self.assertEqual(len(auth.events), 1)
        self.assertEqual(len(execution.events), 1)
        self.assertEqual(len(acceptance.events), 1)
        with self.assertRaises(AuthorizationError):
            store.record_authorization(principal="executor", event_type="forged", payload={})
        with self.assertRaises(AuthorizationError):
            store.record_acceptance(principal="executor", event_type="forged", payload={})

    def test_overlapping_execution_and_other_writers_are_rejected(self):
        with self.assertRaisesRegex(AuthorizationError, "disjoint"):
            GovernanceStore(
                authorization=FakeAppender(),
                execution=FakeAppender(),
                acceptance=FakeAppender(),
                authorization_writers={"shared"},
                execution_writers={"shared"},
                acceptance_writers={"reviewer"},
            )


if __name__ == "__main__":
    unittest.main()

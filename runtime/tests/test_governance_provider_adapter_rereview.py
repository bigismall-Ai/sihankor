"""Independent provider-v4 rereview at the post-fix Team B boundary.

The external provider is the only fake.  I3 contracts, I3 hard timeouts, the I6
adapter, schema validation, and canonical encoding are the real worktree code.
Golden bytes are decoded and re-encoded by a second, test-local schema walker;
this module does not call the implementation encoder for that audit.
"""
from __future__ import annotations

import ast
import base64
import copy
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import threading
import time
import unittest

WORKTREE_ROOT = Path(__file__).resolve().parents[2]
PY_ROOT = WORKTREE_ROOT / "py"
for path in (WORKTREE_ROOT, PY_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import governance_auth as i3  # noqa: E402
import governance_provider_adapter as i6  # noqa: E402
from governance_auth import (  # noqa: E402
    AuthorizationRequest,
    Decision,
    DecisionStatus,
    Grant,
    ManualProvider,
    ProviderDescription,
    RiskLevel,
)
from governance_provider_adapter import (  # noqa: E402
    AdapterSlot,
    AdapterState,
    FallbackForbiddenError,
    ProviderV4Error,
    SecretMaterialError,
    decode_provider_v4,
    encode_provider_v4,
    provider_v4_approval_policy,
    validate_provider_v4,
)


class ReviewExternalProvider:
    """In-memory external input; no network, SDK, IdP, or production state."""

    def __init__(
        self,
        outcomes=(),
        *,
        description=None,
        authorize_delay: float = 0.0,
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
        self.authorize_delay = authorize_delay
        self.describe_delay = describe_delay
        self.describe_calls = 0
        self.authorize_calls: list[AuthorizationRequest] = []

    def describe(self) -> ProviderDescription:
        self.describe_calls += 1
        if self.describe_delay:
            time.sleep(self.describe_delay)
        if isinstance(self.description, BaseException):
            raise self.description
        return self.description

    def authorize(self, request: AuthorizationRequest):
        self.authorize_calls.append(request)
        if self.authorize_delay:
            time.sleep(self.authorize_delay)
        if not self.outcomes:
            raise AssertionError("provider was called without a queued outcome")
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


class BlockingReviewProvider(ReviewExternalProvider):
    """Hold one authorize call so the test can close or time out the slot first."""

    def __init__(self, outcome) -> None:
        super().__init__([outcome])
        self.entered = threading.Event()
        self.release = threading.Event()
        self.workers: list[threading.Thread] = []

    def authorize(self, request: AuthorizationRequest):
        self.workers.append(threading.current_thread())
        self.entered.set()
        if not self.release.wait(timeout=2.0):
            raise RuntimeError("review provider was not released")
        return super().authorize(request)


def _resolve_ref(ref: str, root: dict) -> dict:
    if not ref.startswith("#/"):
        raise AssertionError("test-local decoder only accepts local refs")
    node = root
    for part in ref[2:].split("/"):
        node = node[part]
    return node


def _shallow_match(value, schema: dict, root: dict) -> bool:
    if "$ref" in schema:
        return _shallow_match(value, _resolve_ref(schema["$ref"], root), root)
    if "const" in schema and value != schema["const"]:
        return False
    if "enum" in schema and value not in schema["enum"]:
        return False
    if isinstance(value, dict):
        version_schema = schema.get("properties", {}).get("schema_version", {})
        if "const" in version_schema and value.get("schema_version") != version_schema["const"]:
            return False
    if "oneOf" in schema:
        return sum(_shallow_match(value, option, root) for option in schema["oneOf"]) == 1
    expected = schema.get("type")
    if expected is None:
        return True
    allowed = [expected] if isinstance(expected, str) else expected
    checks = {
        "object": isinstance(value, dict),
        "array": isinstance(value, list),
        "string": isinstance(value, str),
        "integer": isinstance(value, int) and not isinstance(value, bool),
        "number": isinstance(value, (int, float)) and not isinstance(value, bool),
        "boolean": isinstance(value, bool),
        "null": value is None,
    }
    return any(checks.get(item, False) for item in allowed)


def _independent_canonical_json(value, schema: dict, root: dict) -> str:
    """Second implementation of the frozen x-canonical-order byte rule."""

    if "$ref" in schema:
        return _independent_canonical_json(value, _resolve_ref(schema["$ref"], root), root)
    if "oneOf" in schema:
        matches = [option for option in schema["oneOf"] if _shallow_match(value, option, root)]
        if len(matches) != 1:
            raise AssertionError("test-local decoder could not select exactly one shape")
        return _independent_canonical_json(value, matches[0], root)
    if not _shallow_match(value, schema, root):
        raise AssertionError("test-local decoder found a schema type/constant mismatch")
    if isinstance(value, dict):
        order = schema["x-canonical-order"]
        if set(order) != set(value):
            raise AssertionError("test-local decoder found missing or unknown fields")
        return "{" + ",".join(
            json.dumps(key, ensure_ascii=False)
            + ":"
            + _independent_canonical_json(value[key], schema["properties"][key], root)
            for key in order
        ) + "}"
    if isinstance(value, list):
        return "[" + ",".join(
            _independent_canonical_json(item, schema["items"], root) for item in value
        ) + "]"
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _reject_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise AssertionError("test-local decoder found a duplicate key")
        result[key] = value
    return result


class ProviderV4RereviewTests(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 12, 5, tzinfo=timezone.utc)
        self.request = AuthorizationRequest(
            work_order_id="WO-REREVIEW",
            version=3,
            target="prod/example",
            operation="apply-change",
            scope="prod/example",
            expected_state_version=17,
            risk=RiskLevel.HIGH,
            requester="opencode-executor",
            expires_at=self.now + timedelta(hours=1),
            operation_id="op-rereview-1",
            executor="opencode-executor",
            context_ref="urn:fake:session:rereview",
        )
        self.description = ProviderDescription(
            provider_id="fake-external",
            version="7",
            mode="external",
            assurance="human-single-approval",
            available=True,
        )
        self.package = PY_ROOT / "governance_provider_adapter"
        self.schema = json.loads((self.package / "provider-v4.schema.json").read_text(encoding="utf-8"))
        self.golden_document = json.loads((self.package / "provider-v4.golden.json").read_text(encoding="utf-8"))
        self.golden = {vector["id"]: vector for vector in self.golden_document["vectors"]}

    def clock(self):
        return lambda: self.now

    def grant(self, **overrides) -> Grant:
        values = dict(
            grant_ref="urn:fake:authz:rereview",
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
            evidence_ref="urn:fake:evidence:rereview",
            issued_at=self.now,
        )
        values.update(overrides)
        return Grant(**values)

    def allow(self, *, grant=None, **overrides) -> Decision:
        values = dict(
            status=DecisionStatus.ALLOW,
            provider_id=self.description.provider_id,
            provider_version=self.description.version,
            reason="PROVIDER_ALLOWED",
            authorization_ref="urn:fake:authz:rereview",
            approved_by=("user",),
            approved_scope=self.request.scope,
            issued_at=self.now,
            expires_at=self.now + timedelta(minutes=30),
            evidence_ref="urn:fake:evidence:rereview",
            grant=grant,
        )
        values.update(overrides)
        return Decision(**values)

    def open_slot(self, outcomes, **kwargs):
        timeout_seconds = kwargs.pop("timeout_seconds", 1.0)
        provider = ReviewExternalProvider(
            outcomes,
            description=kwargs.pop("description", self.description),
            **kwargs,
        )
        slot = AdapterSlot(provider, timeout_seconds=timeout_seconds, clock=self.clock())
        self.assertTrue(slot.open())
        return slot, provider

    def minimal_rejection(self, outcome: str, echo_mode: str | None = None) -> dict:
        reason_code = {
            "rejected": "PROVIDER_REJECTED",
            "timeout": "PROVIDER_TIMEOUT",
            "unconfirmed": "PROVIDER_UNCONFIRMED",
        }[outcome]
        receipt = {
            "schema_version": "control-rejection-receipt/v1",
            "control_id": None,
            "action": "unfreeze",
            "device_id": None,
            "reason_code": reason_code,
            "created_at": "2026-12-05T00:00:00Z",
        }
        if echo_mode is not None:
            receipt["echo"] = None
        return {
            "schema_version": "provider-control-rejection/v4",
            "outcome": outcome,
            "receipt": receipt,
        }

    def test_imports_resolve_to_this_review_worktree(self) -> None:
        self.assertTrue(Path(i3.__file__).resolve().is_relative_to(WORKTREE_ROOT))
        self.assertTrue(Path(i6.__file__).resolve().is_relative_to(WORKTREE_ROOT))
        self.assertIs(i6.Decision, i3.Decision)
        self.assertIs(i6.Grant, i3.Grant)
        self.assertIs(i6.AuthorizationRequest, i3.AuthorizationRequest)

    def test_matching_explicit_grant_allow_is_accepted(self) -> None:
        grant = self.grant()
        raw = self.allow(
            grant=grant,
            authorization_ref=grant.grant_ref,
            approved_by=grant.approved_by,
            evidence_ref=grant.evidence_ref,
            approved_scope=grant.scope,
            expires_at=grant.expires_at,
        )
        slot, provider = self.open_slot([raw])
        decision = slot.authorize(self.request)
        self.assertIs(decision.status, DecisionStatus.ALLOW)
        self.assertIs(decision.grant, grant)
        self.assertEqual(provider.authorize_calls, [self.request])
        self.assertEqual(slot.state, AdapterState.OPEN)

    def test_f01_allow_rejects_decision_grant_approver_drift(self) -> None:
        grant = self.grant()
        for approvers in (("other-user",), ("user", "other-user"), ("other-user", "user")):
            with self.subTest(approvers=approvers):
                raw = self.allow(
                    grant=grant,
                    authorization_ref=grant.grant_ref,
                    approved_by=approvers,
                    evidence_ref=grant.evidence_ref,
                    approved_scope=grant.scope,
                    expires_at=grant.expires_at,
                )
                slot, provider = self.open_slot([raw, self.allow()])
                generation = slot.generation
                decision = slot.authorize(self.request)
                self.assertIs(decision.status, DecisionStatus.UNKNOWN)
                self.assertEqual(decision.reason, "PROVIDER_FAILURE")
                self.assertIsNone(decision.grant)
                self.assertEqual(slot.state, AdapterState.FAILED)
                self.assertGreater(slot.generation, generation)
                self.assertEqual(len(provider.authorize_calls), 1)

    def test_f02_allow_rejects_decision_grant_evidence_drift(self) -> None:
        grant = self.grant()
        for evidence_ref in ("urn:fake:evidence:other", None):
            with self.subTest(evidence_ref=evidence_ref):
                raw = self.allow(
                    grant=grant,
                    authorization_ref=grant.grant_ref,
                    approved_by=grant.approved_by,
                    evidence_ref=evidence_ref,
                    approved_scope=grant.scope,
                    expires_at=grant.expires_at,
                )
                slot, provider = self.open_slot([raw, self.allow()])
                generation = slot.generation
                decision = slot.authorize(self.request)
                self.assertIs(decision.status, DecisionStatus.UNKNOWN)
                self.assertEqual(decision.reason, "PROVIDER_FAILURE")
                self.assertIsNone(decision.grant)
                self.assertEqual(slot.state, AdapterState.FAILED)
                self.assertGreater(slot.generation, generation)
                self.assertEqual(len(provider.authorize_calls), 1)

    def test_f03_r8_minimum_six_field_receipts_are_accepted(self) -> None:
        for outcome in ("rejected", "timeout", "unconfirmed"):
            for echo_mode in (None, "null"):
                with self.subTest(outcome=outcome, echo=echo_mode):
                    value = self.minimal_rejection(outcome, echo_mode)
                    self.assertEqual(validate_provider_v4(value), value)
                    self.assertEqual(decode_provider_v4(encode_provider_v4(value)), value)
                    self.assertNotIn("checkpoint_ref", value["receipt"])

    def test_f03_r8_each_required_field_is_still_required(self) -> None:
        for field in (
            "schema_version", "control_id", "action", "device_id", "reason_code", "created_at",
        ):
            with self.subTest(field=field):
                value = self.minimal_rejection("rejected")
                del value["receipt"][field]
                with self.assertRaises(ProviderV4Error) as caught:
                    encode_provider_v4(value)
                self.assertEqual(caught.exception.reason_code, "MISSING_FIELD")

    def test_f03_r8_accepted_only_fields_remain_forbidden(self) -> None:
        for field in ("accepted", "control_seq", "checkpoint_ref"):
            with self.subTest(field=field):
                value = self.minimal_rejection("rejected")
                value["receipt"][field] = "not-allowed"
                with self.assertRaises(ProviderV4Error) as caught:
                    encode_provider_v4(value)
                self.assertEqual(caught.exception.reason_code, "UNKNOWN_FIELD")

    def test_all_18_golden_vectors_independently_decode_and_reencode(self) -> None:
        expected_ids = {
            "describe", "approval_policy", "allow", "deny", "unknown", "grant_binding",
            "generation_failure", "generation_reopen", "generation_close",
            "open_timeout", "authorize_timeout", "late_result_rejected",
            "fallback_forbidden", "retry_forbidden", "integration_boundary",
            "rejection_rejected", "rejection_timeout", "rejection_unconfirmed",
        }
        self.assertEqual(self.golden_document["schema_version"], "provider-v4-golden/v1")
        self.assertEqual(self.golden_document["digest_mode"], "forbidden")
        self.assertEqual(self.golden_document["sdk_mode"], "forbidden")
        self.assertEqual(set(self.golden), expected_ids)
        self.assertEqual(len(self.golden), 18)
        for vector_id, vector in self.golden.items():
            with self.subTest(vector=vector_id):
                raw = base64.b64decode(vector["canonical_base64"], validate=True)
                self.assertEqual(raw, vector["canonical_text"].encode("utf-8"))
                decoded = json.loads(raw.decode("utf-8"), object_pairs_hook=_reject_duplicate_keys)
                self.assertEqual(decoded, vector["value"])
                reencoded = _independent_canonical_json(decoded, self.schema, self.schema).encode("utf-8")
                self.assertEqual(reencoded, raw)

        allow = self.golden["allow"]["value"]
        self.assertEqual(allow["approved_by"], allow["grant"]["approved_by"])
        self.assertEqual(allow["evidence_ref"], allow["grant"]["evidence_ref"])
        policy = self.golden["approval_policy"]["value"]
        self.assertEqual(policy["mode"], "human-single-approval")
        self.assertEqual(policy["required_approvals"], 1)
        self.assertEqual(policy["high_risk_approvals"], 1)
        for vector_id in ("rejection_rejected", "rejection_timeout", "rejection_unconfirmed"):
            receipt = self.golden[vector_id]["value"]["receipt"]
            self.assertTrue({
                "schema_version", "control_id", "action", "device_id", "reason_code", "created_at",
            }.issubset(receipt))
            for forbidden in ("accepted", "control_seq", "checkpoint_ref"):
                self.assertNotIn(forbidden, receipt)
        for vector_id in ("late_result_rejected", "fallback_forbidden", "retry_forbidden"):
            value = self.golden[vector_id]["value"]
            self.assertFalse(value["accepted"])
            self.assertFalse(value["late_result_accepted"])
            self.assertEqual(value["fallback_call_count"], 0)
            self.assertEqual(value["retry_call_count"], 0)

    def test_golden_allow_contract_rejects_approver_and_evidence_drift(self) -> None:
        for field, value in (
            ("approved_by", ["other-user"]),
            ("evidence_ref", "urn:fake:evidence:other"),
        ):
            with self.subTest(field=field):
                candidate = copy.deepcopy(self.golden["allow"]["value"])
                candidate[field] = value
                with self.assertRaises(ProviderV4Error):
                    encode_provider_v4(candidate)

    def test_generation_advances_on_failure_reopen_and_close(self) -> None:
        unknown = Decision(DecisionStatus.UNKNOWN, "fake-external", "7", reason="PROVIDER_UNKNOWN")
        slot, provider = self.open_slot([unknown, self.allow()])
        opened_generation = slot.generation
        first = slot.authorize(self.request)
        failed_generation = slot.generation
        self.assertIs(first.status, DecisionStatus.UNKNOWN)
        self.assertEqual(slot.state, AdapterState.FAILED)
        self.assertGreater(failed_generation, opened_generation)
        self.assertTrue(slot.open())
        reopened_generation = slot.generation
        self.assertGreater(reopened_generation, failed_generation)
        slot.close()
        self.assertGreater(slot.generation, reopened_generation)
        self.assertEqual(slot.state, AdapterState.CLOSED)
        self.assertEqual(len(provider.authorize_calls), 1)

    def test_open_describe_probe_uses_real_i3_hard_timeout(self) -> None:
        provider = ReviewExternalProvider([], describe_delay=0.05)
        slot = AdapterSlot(provider, timeout_seconds=0.005, clock=self.clock())
        started = time.monotonic()
        self.assertFalse(slot.open())
        self.assertLess(time.monotonic() - started, 1.0)
        self.assertEqual(slot.state, AdapterState.FAILED)
        self.assertEqual(slot.last_reason_code, "PROVIDER_UNAVAILABLE")
        self.assertEqual(provider.authorize_calls, [])

    def test_authorize_uses_real_i3_hard_timeout_without_retry(self) -> None:
        slot, provider = self.open_slot([self.allow()], authorize_delay=0.05, timeout_seconds=0.005)
        generation = slot.generation
        decision = slot.authorize(self.request)
        self.assertIs(decision.status, DecisionStatus.UNKNOWN)
        self.assertEqual(decision.reason, "PROVIDER_TIMEOUT")
        self.assertEqual(slot.state, AdapterState.FAILED)
        self.assertGreater(slot.generation, generation)
        self.assertEqual(len(provider.authorize_calls), 1)
        second = slot.authorize(self.request)
        self.assertIs(second.status, DecisionStatus.UNKNOWN)
        self.assertEqual(second.reason, "SLOT_NOT_OPEN")
        self.assertEqual(len(provider.authorize_calls), 1)

    def test_late_allow_after_close_cannot_revive_slot(self) -> None:
        provider = BlockingReviewProvider(self.allow())
        slot = AdapterSlot(provider, clock=self.clock())
        self.assertTrue(slot.open())
        decisions = []
        errors = []

        def authorize_in_thread() -> None:
            try:
                decisions.append(slot.authorize(self.request))
            except BaseException as exc:  # failure capture only
                errors.append(exc)

        thread = threading.Thread(target=authorize_in_thread, daemon=True)
        thread.start()
        try:
            self.assertTrue(provider.entered.wait(timeout=1.0))
            slot.close()
            closed_generation = slot.generation
        finally:
            provider.release.set()
            thread.join(timeout=2.0)
            for worker in provider.workers:
                worker.join(timeout=2.0)
        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(len(decisions), 1)
        self.assertIs(decisions[0].status, DecisionStatus.UNKNOWN)
        self.assertEqual(decisions[0].reason, "SLOT_NOT_OPEN")
        self.assertEqual(slot.state, AdapterState.CLOSED)
        self.assertEqual(slot.generation, closed_generation)

    def test_late_allow_after_timeout_cannot_revive_failed_generation(self) -> None:
        provider = BlockingReviewProvider(self.allow())
        slot = AdapterSlot(provider, timeout_seconds=0.01, clock=self.clock())
        self.assertTrue(slot.open())
        decision = slot.authorize(self.request)
        self.assertIs(decision.status, DecisionStatus.UNKNOWN)
        self.assertEqual(decision.reason, "PROVIDER_TIMEOUT")
        self.assertEqual(slot.state, AdapterState.FAILED)
        failed_generation = slot.generation
        provider.release.set()
        for worker in provider.workers:
            worker.join(timeout=2.0)
            self.assertFalse(worker.is_alive())
        self.assertEqual(slot.state, AdapterState.FAILED)
        self.assertEqual(slot.generation, failed_generation)
        self.assertEqual(len(provider.authorize_calls), 1)

    def test_fallback_provider_is_rejected_before_any_call(self) -> None:
        primary = ReviewExternalProvider([])
        fallback = ReviewExternalProvider([self.allow()])
        with self.assertRaises(FallbackForbiddenError):
            AdapterSlot(primary, fallback_provider=fallback, clock=self.clock())
        self.assertEqual(primary.describe_calls, 0)
        self.assertEqual(primary.authorize_calls, [])
        self.assertEqual(fallback.describe_calls, 0)
        self.assertEqual(fallback.authorize_calls, [])

    def test_failed_slot_does_not_retry_or_consume_queued_result(self) -> None:
        slot, provider = self.open_slot([RuntimeError("down"), self.allow()])
        first = slot.authorize(self.request)
        second = slot.authorize(self.request)
        self.assertIs(first.status, DecisionStatus.UNKNOWN)
        self.assertEqual(first.reason, "PROVIDER_FAILURE")
        self.assertIs(second.status, DecisionStatus.UNKNOWN)
        self.assertEqual(second.reason, "SLOT_NOT_OPEN")
        self.assertEqual(len(provider.authorize_calls), 1)
        self.assertEqual(len(provider.outcomes), 1)

    def test_request_secret_material_is_rejected_before_provider_call(self) -> None:
        slot, provider = self.open_slot([self.allow()])
        object.__setattr__(self.request, "access_token", "not-allowed")
        decision = slot.authorize(self.request)
        self.assertIs(decision.status, DecisionStatus.UNKNOWN)
        self.assertEqual(decision.reason, "PROVIDER_FAILURE")
        self.assertEqual(slot.state, AdapterState.FAILED)
        self.assertEqual(provider.authorize_calls, [])
        self.assertNotIn("not-allowed", repr(decision))

    def test_decision_secret_material_and_exception_text_do_not_leak(self) -> None:
        raw = self.allow()
        object.__setattr__(raw, "signature", "not-allowed")
        slot, provider = self.open_slot([raw])
        decision = slot.authorize(self.request)
        self.assertIs(decision.status, DecisionStatus.UNKNOWN)
        self.assertEqual(decision.reason, "PROVIDER_FAILURE")
        self.assertEqual(slot.state, AdapterState.FAILED)
        self.assertEqual(len(provider.authorize_calls), 1)
        self.assertNotIn("not-allowed", repr(decision))

        slot, provider = self.open_slot([RuntimeError("password=do-not-copy")])
        decision = slot.authorize(self.request)
        self.assertIs(decision.status, DecisionStatus.UNKNOWN)
        self.assertEqual(decision.reason, "PROVIDER_FAILURE")
        self.assertEqual(len(provider.authorize_calls), 1)
        self.assertNotIn("do-not-copy", repr(decision))

    def test_contract_rejects_secret_fields_and_credential_urls(self) -> None:
        candidates = []
        secret_field = copy.deepcopy(self.golden["describe"]["value"])
        secret_field["api_key"] = "not-allowed"
        candidates.append(secret_field)
        credential_url = copy.deepcopy(self.golden["allow"]["value"])
        credential_url["evidence_ref"] = "https://idp.example/record?access_token=not-allowed"
        candidates.append(credential_url)
        for candidate in candidates:
            with self.subTest(candidate=candidate):
                with self.assertRaises(ProviderV4Error) as caught:
                    encode_provider_v4(candidate)
                self.assertEqual(caught.exception.reason_code, "SECRET_MATERIAL")
                self.assertNotIn("not-allowed", str(caught.exception))

    def test_provider_package_has_no_digest_crypto_sdk_or_manual_implementation(self) -> None:
        forbidden_imports = {
            "cryptography", "Crypto", "hashlib", "hmac", "ssl", "jwt", "nacl",
            "requests", "httpx", "boto3",
        }
        for path in self.package.glob("*.py"):
            text = path.read_text(encoding="utf-8")
            tree = ast.parse(text)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertNotIn(alias.name.split(".")[0], forbidden_imports, path)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertNotIn(node.module.split(".")[0], forbidden_imports, path)
            self.assertNotIn("class ManualProvider", text)

    def test_f04_manual_default_description_is_single_approval(self) -> None:
        manual = ManualProvider(clock=self.clock())
        self.assertEqual(manual.describe().assurance, "human-single-approval")

    def test_f05_manual_default_high_risk_order_requires_one_approval(self) -> None:
        manual = ManualProvider(clock=self.clock())
        work_order = manual.create_work_order(
            "WO-REREVIEW-HIGH",
            1,
            "prod/example",
            "apply-change",
            "prod/example",
            17,
            "high",
            self.now + timedelta(hours=1),
            "opencode-executor",
        )
        self.assertEqual(work_order.required_approvals, 1)

    def test_f06_manual_accepts_explicit_high_risk_single_approval(self) -> None:
        manual = ManualProvider(
            clock=self.clock(),
            required_approvals=1,
            high_risk_approvals=1,
        )
        work_order = manual.create_work_order(
            "WO-REREVIEW-HIGH-EXPLICIT",
            1,
            "prod/example",
            "apply-change",
            "prod/example",
            17,
            "high",
            self.now + timedelta(hours=1),
            "opencode-executor",
        )
        self.assertEqual(work_order.required_approvals, 1)
        manual.approve(
            work_order.work_order_id,
            principal="user",
            evidence_ref="approval:user:1",
        )
        request = AuthorizationRequest.from_work_order(work_order, "op-rereview-high")
        self.assertIs(manual.authorize(request).status, DecisionStatus.ALLOW)


if __name__ == "__main__":
    unittest.main()

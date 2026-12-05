"""Fail-closed lifecycle adapter for the I3 external-provider boundary.

The adapter owns no identity-provider implementation, SDK, credentials, or
fallback route.  It pins the provider description at ``open()`` and delegates
both the open-time describe probe and every authorization attempt to I3's
``authorize_with_provider`` hard-timeout boundary.  A private validating
provider view checks the raw provider result before I3 consumes it, including
decisions that I3 intentionally collapses to ``DENY``/``UNKNOWN``.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from enum import Enum
import re
from threading import RLock
from typing import Any, Callable

from governance_auth.contracts import (
    AuthorizationRequest,
    Decision,
    DecisionStatus,
    ExternalProvider,
    Grant,
    ProviderDescription,
    RiskLevel,
    as_utc,
    utc_now,
)
from governance_auth.provider import ProviderFailure, ProviderTimeout, authorize_with_provider

from .secrets import assert_no_secret_material


class AdapterState(str, Enum):
    NEW = "NEW"
    OPEN = "OPEN"
    CALLING = "CALLING"
    FAILED = "FAILED"
    CLOSED = "CLOSED"


class FallbackForbiddenError(ValueError):
    """A fallback provider was supplied even though fallback is forbidden."""


class SlotClosedError(RuntimeError):
    """An operation was attempted on a terminal adapter slot."""


ProviderTimeoutError = ProviderTimeout
_SAFE_REASON = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")
_OPEN_PROBE_REQUEST = AuthorizationRequest(
    work_order_id="ADAPTER_OPEN",
    version=1,
    target="adapter-open",
    operation="describe",
    scope="adapter-open",
    expected_state_version=0,
    risk=RiskLevel.LOW,
    requester="adapter-open",
    expires_at=datetime(1970, 1, 1, tzinfo=timezone.utc),
    operation_id="adapter-open",
)


def _safe_reason(value: Any, default: str) -> str:
    if isinstance(value, str) and _SAFE_REASON.fullmatch(value):
        return value
    return default


def _unknown(description: ProviderDescription | None, reason: str) -> Decision:
    return Decision(
        status=DecisionStatus.UNKNOWN,
        provider_id=description.provider_id if description is not None else "external",
        provider_version=description.version if description is not None else "unknown",
        reason=reason,
    )


def _validate_reference(value: Any, field_name: str) -> None:
    if value is None:
        return
    if not isinstance(value, str) or not value.strip():
        raise ProviderFailure(f"{field_name} must be a non-empty ordinary string reference")
    if value != value.strip():
        raise ProviderFailure(f"{field_name} must not contain surrounding whitespace")
    assert_no_secret_material(value)


def _validate_description(
    value: Any,
    *,
    pinned: ProviderDescription | None = None,
) -> ProviderDescription:
    if not isinstance(value, ProviderDescription):
        raise ProviderFailure("describe() returned a malformed ProviderDescription")
    assert_no_secret_material(value)
    if not value.available:
        raise ProviderFailure("provider reports unavailable")
    if value.mode != "external":
        raise ProviderFailure("adapter requires an external provider")
    if pinned is not None and (
        value.provider_id != pinned.provider_id or value.version != pinned.version
    ):
        raise ProviderFailure("provider identity/version drifted from open()")
    return value


def _validate_raw_decision(raw: Decision, description: ProviderDescription) -> Decision:
    """Validate fields that I3 does not validate on non-ALLOW decisions."""

    assert_no_secret_material(raw)
    if raw.provider_id != description.provider_id or raw.provider_version != description.version:
        raise ProviderFailure("decision provider identity/version does not match describe()")
    if not isinstance(raw.reason, str):
        raise ProviderFailure("decision reason must be a string")
    if raw.status not in (DecisionStatus.ALLOW, DecisionStatus.DENY, DecisionStatus.UNKNOWN):
        raise ProviderFailure("decision status is outside the closed set")

    _validate_reference(raw.authorization_ref, "authorization_ref")
    _validate_reference(raw.evidence_ref, "evidence_ref")
    _validate_reference(raw.approved_scope, "approved_scope")
    if any(not isinstance(item, str) or not item.strip() for item in raw.approved_by):
        raise ProviderFailure("approved_by entries must be non-empty ordinary references")
    for item in raw.approved_by:
        _validate_reference(item, "approved_by entry")

    if raw.grant is not None:
        if not isinstance(raw.grant, Grant):
            raise ProviderFailure("decision grant must be an I3 Grant")
        _validate_reference(raw.grant.evidence_ref, "grant.evidence_ref")
        if any(
            not isinstance(item, str) or not item.strip()
            for item in raw.grant.approved_by
        ):
            raise ProviderFailure("grant approved_by entries must be non-empty ordinary references")
        for item in raw.grant.approved_by:
            _validate_reference(item, "grant.approved_by entry")
        if raw.status is not DecisionStatus.ALLOW:
            raise ProviderFailure("non-ALLOW decision must not carry a grant")
        # Bind the raw ALLOW before I3 normalizes it: I3 intentionally repairs
        # empty/null Decision fields from an explicit Grant, which must not turn
        # approver or evidence drift into an accepted authorization.
        if raw.approved_by != raw.grant.approved_by:
            raise ProviderFailure("ALLOW decision approvers do not match grant")
        if raw.evidence_ref != raw.grant.evidence_ref:
            raise ProviderFailure("ALLOW decision evidence does not match grant")

    if raw.status is not DecisionStatus.ALLOW and raw.authorization_ref is not None:
        raise ProviderFailure("non-ALLOW decision must not carry an authorization reference")

    if raw.status is DecisionStatus.ALLOW and raw.grant is not None:
        if raw.grant.consumed or raw.grant.operation_id is not None or raw.grant.attempt != 0:
            raise ProviderFailure("ALLOW grant must be fresh and unconsumed")

    # Keep only non-sensitive reason codes in core-facing decisions.  Free-form
    # provider text is discarded rather than copied into the payload.
    default = {
        DecisionStatus.ALLOW: "",
        DecisionStatus.DENY: "PROVIDER_DENIED",
        DecisionStatus.UNKNOWN: "PROVIDER_UNKNOWN",
    }[raw.status]
    return replace(raw, reason=_safe_reason(raw.reason, default))


class _PinnedProvider:
    """Provider view used inside I3's hard-timeout boundary."""

    def __init__(self, provider: ExternalProvider, description: ProviderDescription) -> None:
        self._provider = provider
        self._description = description

    def describe(self) -> ProviderDescription:
        return _validate_description(
            self._provider.describe(),
            pinned=self._description,
        )

    def authorize(self, request: AuthorizationRequest) -> Any:
        raw = self._provider.authorize(request)
        # Let I3 produce its canonical MALFORMED_DECISION result for non-I3
        # return types; such values are never copied into the core payload.
        if not isinstance(raw, Decision):
            return raw
        return _validate_raw_decision(raw, self._description)


class _OpenProbeProvider:
    """Run only ``describe()`` through I3's single hard-timeout boundary."""

    def __init__(self, provider: ExternalProvider) -> None:
        self._provider = provider
        self.description: Any = None
        self.describe_validated = False

    def describe(self) -> Any:
        self.description = self._provider.describe()
        return self.description

    def authorize(self, request: AuthorizationRequest) -> Decision:
        # I3 reaches this method only after its own describe() validation has
        # passed.  Return an inert non-ALLOW probe result; the real provider's
        # authorize() method is never called by open().
        self.describe_validated = True
        description = self.description
        return Decision(
            status=DecisionStatus.DENY,
            provider_id=description.provider_id,
            provider_version=description.version,
            reason="DESCRIBE_ONLY",
        )


class AdapterSlot:
    """A single external-provider slot with an explicit, fail-closed lifecycle.

    ``open()`` calls and pins ``describe()``.  ``authorize()`` always enters the
    real I3 ``authorize_with_provider`` boundary, which applies the hard timeout
    to both ``describe()`` and ``authorize()``.  Any abnormal result leaves the
    slot ``FAILED``; only an explicit ``open()`` may try again.  Lifecycle changes
    advance a monotonic generation token so late results cannot mutate a newer
    or terminal slot.
    """

    def __init__(
        self,
        provider: ExternalProvider,
        *,
        timeout_seconds: float = 5.0,
        fallback_provider: ExternalProvider | None = None,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        if fallback_provider is not None:
            raise FallbackForbiddenError("silent or automatic fallback is forbidden")
        if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float)):
            raise ValueError("timeout_seconds must be a positive finite number")
        if timeout_seconds <= 0 or timeout_seconds == float("inf") or timeout_seconds != timeout_seconds:
            raise ValueError("timeout_seconds must be a positive finite number")
        if not callable(clock):
            raise ValueError("clock must be callable")
        if not callable(getattr(provider, "describe", None)) or not callable(
            getattr(provider, "authorize", None)
        ):
            raise ValueError("provider must implement describe() and authorize()")
        self._provider = provider
        self._timeout_seconds = float(timeout_seconds)
        self._clock = clock
        self._state = AdapterState.NEW
        self._generation = 0
        self._description: ProviderDescription | None = None
        self._last_reason_code: str | None = None
        self._lock = RLock()

    @property
    def state(self) -> AdapterState:
        with self._lock:
            return self._state

    @property
    def generation(self) -> int:
        """Monotonic lifecycle token; stale in-flight results must never apply."""

        with self._lock:
            return self._generation

    @property
    def generation_token(self) -> int:
        """Explicit alias for callers that label the lifecycle token."""

        return self.generation

    @property
    def capabilities(self) -> ProviderDescription | None:
        with self._lock:
            return self._description

    @property
    def last_reason_code(self) -> str | None:
        with self._lock:
            return self._last_reason_code

    def open(self) -> bool:
        with self._lock:
            if self._state is AdapterState.CLOSED:
                raise SlotClosedError("adapter slot is terminal")
            if self._state is AdapterState.OPEN:
                return True
            if self._state is AdapterState.CALLING:
                return False
            generation = self._next_generation_locked()
            self._state = AdapterState.CALLING

        try:
            probe = _OpenProbeProvider(self._provider)
            authorize_with_provider(
                probe,
                _OPEN_PROBE_REQUEST,
                timeout=self._timeout_seconds,
                clock=self._clock,
            )
            if not probe.describe_validated:
                return self._fail_open(generation)
            description = _validate_description(
                probe.description,
                pinned=self._description,
            )
        except BaseException:
            return self._fail_open(generation)

        with self._lock:
            if not self._is_current_locked(generation, calling=True):
                return False
            self._description = description
            self._state = AdapterState.OPEN
            self._last_reason_code = None
        return True

    def describe(self) -> ProviderDescription:
        """Expose the pinned description so the slot can be an I3 provider."""

        with self._lock:
            if self._state is AdapterState.CLOSED or self._description is None:
                raise SlotClosedError("adapter slot is not open")
            return self._description

    def authorize(self, request: AuthorizationRequest) -> Decision:
        with self._lock:
            if self._state is not AdapterState.OPEN or self._description is None:
                return _unknown(self._description, "SLOT_NOT_OPEN")
            generation = self._generation
            self._state = AdapterState.CALLING

        try:
            if not isinstance(request, AuthorizationRequest):
                raise ProviderFailure("request must be an I3 AuthorizationRequest")
            assert_no_secret_material(request)
            view = _PinnedProvider(self._provider, self._description)
            decision = authorize_with_provider(
                view,
                request,
                timeout=self._timeout_seconds,
                clock=self._clock,
            )
            if decision.status is DecisionStatus.ALLOW:
                decision = self._validate_final_allow(decision, request)
            elif decision.status is DecisionStatus.DENY:
                decision = replace(
                    decision,
                    reason=_safe_reason(decision.reason, "PROVIDER_DENIED"),
                )
            elif decision.status is DecisionStatus.UNKNOWN:
                decision = self._normalize_unknown(decision)
            else:
                raise ProviderFailure("I3 returned a status outside the closed set")
            assert_no_secret_material(decision)
        except BaseException:
            return self._fail_closed("PROVIDER_FAILURE", generation)

        with self._lock:
            if not self._is_current_locked(generation, calling=True):
                return self._stale_unknown_locked()
            if decision.status is DecisionStatus.UNKNOWN:
                self._state = AdapterState.FAILED
                self._last_reason_code = decision.reason
                self._next_generation_locked()
            else:
                self._state = AdapterState.OPEN
                self._last_reason_code = None
        return decision

    # Original I6 wording remains as an alias.
    request_authorization = authorize

    def close(self) -> None:
        with self._lock:
            self._state = AdapterState.CLOSED
            self._next_generation_locked()

    def _next_generation_locked(self) -> int:
        self._generation += 1
        return self._generation

    def _is_current_locked(self, generation: int, *, calling: bool = False) -> bool:
        if generation != self._generation:
            return False
        return not calling or self._state is AdapterState.CALLING

    def _stale_unknown_locked(self) -> Decision:
        reason = "SLOT_NOT_OPEN" if self._state is AdapterState.CLOSED else "STALE_RESULT"
        return _unknown(self._description, reason)

    def _fail_open(self, generation: int) -> bool:
        with self._lock:
            if not self._is_current_locked(generation, calling=True):
                return False
            self._state = AdapterState.FAILED
            self._last_reason_code = "PROVIDER_UNAVAILABLE"
            self._next_generation_locked()
        return False

    def _validate_final_allow(
        self,
        decision: Decision,
        request: AuthorizationRequest,
    ) -> Decision:
        """Re-check the security-bearing binding after I3 validation."""

        description = self._description
        if description is None or decision.grant is None:
            raise ProviderFailure("ALLOW decision is missing its I3 Grant")
        grant = decision.grant
        checks = (
            ("work_order_id", grant.work_order_id, request.work_order_id),
            ("version", grant.version, request.version),
            ("target", grant.target, request.target),
            ("operation", grant.operation, request.operation),
            ("scope", grant.scope, request.scope),
            ("expected_state_version", grant.expected_state_version, request.expected_state_version),
            ("risk", grant.risk, request.risk),
            ("requester", grant.requester, request.requester),
            ("provider_id", grant.provider_id, description.provider_id),
            ("provider_version", grant.provider_version, description.version),
        )
        for field_name, expected, actual in checks:
            if expected != actual:
                raise ProviderFailure(f"ALLOW grant {field_name} binding drifted")
        now = as_utc(self._clock(), field_name="clock result")
        if grant.expires_at <= now or grant.expires_at > request.expires_at:
            raise ProviderFailure("ALLOW grant validity interval is invalid")
        if grant.consumed or grant.operation_id is not None or grant.attempt != 0:
            raise ProviderFailure("ALLOW grant must be fresh and unconsumed")
        if decision.authorization_ref != grant.grant_ref:
            raise ProviderFailure("ALLOW authorization reference does not match grant")
        if decision.approved_by != grant.approved_by:
            raise ProviderFailure("ALLOW decision approvers do not match grant")
        if decision.evidence_ref != grant.evidence_ref:
            raise ProviderFailure("ALLOW decision evidence does not match grant")
        if decision.approved_scope != grant.scope or decision.expires_at != grant.expires_at:
            raise ProviderFailure("ALLOW decision metadata does not match grant")
        return replace(decision, reason=_safe_reason(decision.reason, ""))

    def _normalize_unknown(self, decision: Decision) -> Decision:
        reason = decision.reason
        if reason.startswith("PROVIDER_TIMEOUT"):
            code = "PROVIDER_TIMEOUT"
        elif reason.startswith("MALFORMED_DECISION"):
            code = "MALFORMED_DECISION"
        elif reason.startswith("PROVIDER_FAILURE"):
            code = "PROVIDER_FAILURE"
        else:
            code = _safe_reason(reason, "PROVIDER_UNKNOWN")
        return _unknown(self._description, code)

    def _fail_closed(self, reason: str, generation: int) -> Decision:
        with self._lock:
            if not self._is_current_locked(generation, calling=True):
                return self._stale_unknown_locked()
            self._state = AdapterState.FAILED
            self._last_reason_code = reason
            self._next_generation_locked()
            description = self._description
        return _unknown(description, reason)


ExternalProviderAdapter = AdapterSlot

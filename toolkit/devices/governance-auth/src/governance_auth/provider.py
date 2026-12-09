"""Pluggable authorization-provider boundary.

Only the abstract ``describe`` / ``authorize`` contract lives here.  The
fail-closed wrapper validates opaque decisions and never falls back to the
manual provider after an external provider has been configured.
"""
from __future__ import annotations

import logging
import queue
import threading
from datetime import datetime
from typing import Any, Callable

from .contracts import (
    AuthorizationError,
    AuthorizationRequest,
    Decision,
    DecisionStatus,
    ExternalProvider,
    Grant,
    ProviderDescription,
    as_utc,
    coerce_request,
    utc_now,
)
from .manual import ManualProvider


logger = logging.getLogger(__name__)


class ProviderTimeout(TimeoutError):
    pass


class ProviderFailure(RuntimeError):
    pass


class _ScopeMismatch(ProviderFailure):
    """Internal validation failure with a fixed, non-sensitive reason code."""

    reason_code = "PROVIDER_FAILURE: scope_mismatch"


def _call_with_timeout(function: Callable[[], Any], timeout: float | None, label: str) -> Any:
    if timeout is None:
        try:
            return function()
        except BaseException as exc:  # provider failures are data at this boundary
            # Never copy the provider's exception message: it may contain secrets.
            raise ProviderFailure(f"{label} failed: {type(exc).__name__}") from None
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0:
        raise ValueError("timeout must be a positive number or None")
    result_queue: queue.Queue[tuple[bool, Any]] = queue.Queue(maxsize=1)

    def run() -> None:
        try:
            result_queue.put((True, function()))
        except BaseException as exc:  # provider failures are data at this boundary
            result_queue.put((False, exc))

    thread = threading.Thread(target=run, name=f"governance-auth-{label}", daemon=True)
    thread.start()
    try:
        ok, value = result_queue.get(timeout=timeout)
    except queue.Empty as exc:
        raise ProviderTimeout(f"{label} timed out after {timeout} seconds") from exc
    if not ok:
        # Never copy the provider's exception message: it may contain secrets.
        raise ProviderFailure(f"{label} failed: {type(value).__name__}") from None
    return value


def _unknown(description: ProviderDescription | None, reason: str) -> Decision:
    return Decision(
        status=DecisionStatus.UNKNOWN,
        provider_id=description.provider_id if description is not None else "external",
        provider_version=description.version if description is not None else "unknown",
        reason=reason,
    )


def _validate_description(value: Any) -> ProviderDescription:
    if not isinstance(value, ProviderDescription):
        raise ProviderFailure("describe() returned a malformed ProviderDescription")
    if not value.available:
        raise ProviderFailure("provider reports unavailable")
    return value


def _grant_from_decision(decision: Decision, request: AuthorizationRequest, now: datetime) -> Grant:
    if not decision.authorization_ref:
        raise ProviderFailure("ALLOW decision is missing authorization_ref")
    if decision.approved_scope != request.scope:
        raise _ScopeMismatch("ALLOW decision scope does not match request")
    if decision.expires_at is None:
        raise ProviderFailure("ALLOW decision is missing expires_at")
    if decision.expires_at <= now:
        raise ProviderFailure("ALLOW decision is already expired")
    if decision.expires_at > request.expires_at:
        raise ProviderFailure("ALLOW decision outlives the work order")
    return Grant(
        grant_ref=decision.authorization_ref,
        work_order_id=request.work_order_id,
        version=request.version,
        target=request.target,
        operation=request.operation,
        scope=request.scope,
        expected_state_version=request.expected_state_version,
        risk=request.risk,
        requester=request.requester,
        expires_at=decision.expires_at,
        provider_id=decision.provider_id,
        provider_version=decision.provider_version,
        approved_by=decision.approved_by,
        evidence_ref=decision.evidence_ref,
        issued_at=decision.issued_at or now,
    )


def _validate_allow(decision: Decision, request: AuthorizationRequest, description: ProviderDescription, now: datetime) -> Decision:
    if decision.provider_id != description.provider_id or decision.provider_version != description.version:
        raise ProviderFailure("decision provider identity does not match describe()")
    grant = decision.grant
    if grant is None:
        grant = _grant_from_decision(decision, request, now)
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
    for name, expected, actual in checks:
        if expected != actual:
            if name == "scope":
                raise _ScopeMismatch("ALLOW grant scope does not match request/provider")
            raise ProviderFailure(f"ALLOW grant {name} does not match request/provider")
    if grant.expires_at <= now:
        raise ProviderFailure("ALLOW grant is already expired")
    if grant.expires_at > request.expires_at:
        raise ProviderFailure("ALLOW grant outlives the work order")
    if decision.authorization_ref is not None and decision.authorization_ref != grant.grant_ref:
        raise ProviderFailure("decision authorization_ref does not match grant_ref")
    if decision.approved_scope is not None and decision.approved_scope != request.scope:
        raise _ScopeMismatch("decision approved_scope does not match request")
    if decision.expires_at is not None and decision.expires_at != grant.expires_at:
        raise ProviderFailure("decision expires_at does not match grant")
    return Decision(
        status=DecisionStatus.ALLOW,
        provider_id=description.provider_id,
        provider_version=description.version,
        reason=decision.reason,
        grant=grant,
        authorization_ref=grant.grant_ref,
        approved_by=decision.approved_by or grant.approved_by,
        approved_scope=grant.scope,
        issued_at=grant.issued_at,
        expires_at=grant.expires_at,
        evidence_ref=decision.evidence_ref or grant.evidence_ref,
    )


def authorize_with_provider(
    provider: ExternalProvider,
    request: AuthorizationRequest,
    *,
    timeout: float | None = 5.0,
    clock: Callable[[], datetime] = utc_now,
) -> Decision:
    """Call a configured provider and fail closed on every abnormal result.

    This function never invokes a manual provider.  A configured provider that
    times out, raises, returns UNKNOWN, or returns a malformed/mismatched ALLOW
    produces a non-ALLOW decision.
    """

    description: ProviderDescription | None = None
    try:
        req = coerce_request(request)
        description = _validate_description(_call_with_timeout(provider.describe, timeout, "describe"))
        raw = _call_with_timeout(lambda: provider.authorize(req), timeout, "authorize")
        if not isinstance(raw, Decision):
            return _unknown(description, "MALFORMED_DECISION: authorize() did not return Decision")
        if raw.status is not DecisionStatus.ALLOW:
            return Decision(
                status=raw.status,
                provider_id=description.provider_id,
                provider_version=description.version,
                reason=raw.reason or raw.status.value,
            )
        now = as_utc(clock(), field_name="clock result")
        return _validate_allow(raw, req, description, now)
    except ProviderTimeout as exc:
        logger.warning("provider authorization failed: PROVIDER_TIMEOUT (%s)", type(exc).__name__)
        return _unknown(description, "PROVIDER_TIMEOUT")
    except _ScopeMismatch as exc:
        logger.warning("provider authorization failed: %s (%s)", _ScopeMismatch.reason_code, type(exc).__name__)
        return _unknown(description, _ScopeMismatch.reason_code)
    except (ProviderFailure, AuthorizationError, TypeError, ValueError) as exc:
        logger.warning("provider authorization failed: PROVIDER_FAILURE (%s)", type(exc).__name__)
        return _unknown(description, "PROVIDER_FAILURE")
    except BaseException as exc:  # no abnormal provider path may become an allow
        logger.warning("provider authorization failed: PROVIDER_FAILURE (%s)", type(exc).__name__)
        return _unknown(description, "PROVIDER_FAILURE")


class AuthorizationRouter:
    """Select manual only when no external provider is configured.

    Once ``external`` is supplied, failures stay closed; the router does not
    silently downgrade to manual approval.
    """

    def __init__(
        self,
        manual: ManualProvider | None = None,
        external: ExternalProvider | None = None,
        *,
        timeout: float | None = 5.0,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self.manual = manual if manual is not None else ManualProvider(clock=clock)
        self.external = external
        self.timeout = timeout
        self.clock = clock

    def describe(self) -> ProviderDescription:
        if self.external is None:
            return self.manual.describe()
        description = _validate_description(_call_with_timeout(self.external.describe, self.timeout, "describe"))
        return description

    def authorize(self, request: AuthorizationRequest) -> Decision:
        if self.external is None:
            return self.manual.authorize(request)
        return authorize_with_provider(self.external, request, timeout=self.timeout, clock=self.clock)

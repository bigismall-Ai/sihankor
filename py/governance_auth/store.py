"""Append-only wiring points for the I1 event store integration.

The integration layer owns the real transaction.  ``append_with_authorization``
performs grant consumption and event append inside that transaction when the
appender exposes ``transaction()``; a simple fake appender is sufficient for
contract tests.
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator, Mapping

from .contracts import (
    AppendResult,
    AuthorizationError,
    AuthorizationRequest,
    Decision,
    EventAppender,
    Grant,
    WriteZone,
    coerce_request,
)


def _grant(value: Grant | Decision) -> Grant:
    if isinstance(value, Grant):
        return value
    if isinstance(value, Decision):
        if not value.allowed or value.grant is None:
            raise AuthorizationError("append_with_authorization requires an ALLOW decision with a consumable grant")
        return value.grant
    raise AuthorizationError("grant must be a Grant or an ALLOW Decision")


def _check_binding(grant: Grant, request: AuthorizationRequest) -> None:
    checks = (
        ("work_order_id", grant.work_order_id, request.work_order_id),
        ("version", grant.version, request.version),
        ("target", grant.target, request.target),
        ("operation", grant.operation, request.operation),
        ("scope", grant.scope, request.scope),
        ("expected_state_version", grant.expected_state_version, request.expected_state_version),
        ("risk", grant.risk, request.risk),
        ("requester", grant.requester, request.requester),
    )
    for name, expected, actual in checks:
        if expected != actual:
            raise AuthorizationError(f"grant/request {name} mismatch")
    # Expiry is checked by the grant's own consumer, which owns the injected
    # clock.  This layer only checks that the grant cannot outlive the request.
    if grant.expires_at > request.expires_at:
        raise AuthorizationError("grant outlives the work order")
    if grant.consumed:
        raise AuthorizationError("grant is already consumed")


@contextmanager
def _transaction(appender: EventAppender) -> Iterator[None]:
    transaction = getattr(appender, "transaction", None)
    if transaction is None:
        yield
        return
    with transaction():
        yield


def append_with_authorization(
    appender: EventAppender,
    grant: Grant | Decision,
    request: AuthorizationRequest,
) -> AppendResult:
    """Consume ``grant`` and append its authorization event atomically.

    The event contains references and binding fields only.  The I1 integration
    must call this helper from the same transaction that performs the production
    write, so a failed append/write cannot leave a consumed grant behind.
    """

    req = coerce_request(request)
    selected = _grant(grant)
    _check_binding(selected, req)
    consumed = False
    try:
        with _transaction(appender):
            result = selected.consume(req.operation_id)
            if not result.consumed:
                raise AuthorizationError(f"authorization consumption rejected: {result.reason}")
            consumed = True
            payload: dict[str, Any] = {
                "kind": "authorization.consumed",
                "work_order_id": selected.work_order_id,
                "work_order_version": selected.version,
                "grant_ref": selected.grant_ref,
                "operation_id": req.operation_id,
                "attempt": result.attempt,
                "target": selected.target,
                "operation": selected.operation,
                "scope": selected.scope,
                "expected_state_version": selected.expected_state_version,
                "risk": selected.risk.value,
                "requester": selected.requester,
                "provider_id": selected.provider_id,
                "provider_version": selected.provider_version,
                "approved_by": list(selected.approved_by),
                "evidence_ref": selected.evidence_ref,
            }
            event_ref = appender.append("authorization.consumed", payload)
    except BaseException:
        if consumed:
            try:
                selected.rollback(req.operation_id)
            except Exception:
                pass
        raise
    return AppendResult(
        appended=True,
        event_ref=event_ref,
        grant_ref=selected.grant_ref,
        operation_id=req.operation_id,
        attempt=result.attempt,
        work_order_id=selected.work_order_id,
    )


class GovernanceStore:
    """Three append-only zones with separately enforced writer sets."""

    def __init__(
        self,
        *,
        authorization: EventAppender,
        execution: EventAppender,
        acceptance: EventAppender,
        authorization_writers: set[str] | frozenset[str] = frozenset(),
        execution_writers: set[str] | frozenset[str] = frozenset(),
        acceptance_writers: set[str] | frozenset[str] = frozenset(),
    ) -> None:
        auth_writers = set(authorization_writers)
        exec_writers = set(execution_writers)
        accept_writers = set(acceptance_writers)
        if not exec_writers.isdisjoint(auth_writers | accept_writers):
            raise AuthorizationError("execution writers must be disjoint from authorization and acceptance writers")
        self.authorization = authorization
        self.execution = execution
        self.acceptance = acceptance
        self._writers = {
            WriteZone.AUTHORIZATION: auth_writers,
            WriteZone.EXECUTION: exec_writers,
            WriteZone.ACCEPTANCE: accept_writers,
        }
        self._appenders = {
            WriteZone.AUTHORIZATION: authorization,
            WriteZone.EXECUTION: execution,
            WriteZone.ACCEPTANCE: acceptance,
        }

    def append(self, zone: WriteZone, *, principal: str, event_type: str, payload: Mapping[str, Any]) -> Any:
        zone = WriteZone(zone)
        if principal not in self._writers[zone]:
            raise AuthorizationError(f"principal {principal!r} has no write authority in {zone.value} zone")
        return self._appenders[zone].append(event_type, payload)

    def record_authorization(self, *, principal: str, event_type: str, payload: Mapping[str, Any]) -> Any:
        return self.append(WriteZone.AUTHORIZATION, principal=principal, event_type=event_type, payload=payload)

    def record_execution(self, *, principal: str, event_type: str, payload: Mapping[str, Any]) -> Any:
        return self.append(WriteZone.EXECUTION, principal=principal, event_type=event_type, payload=payload)

    def record_acceptance(self, *, principal: str, event_type: str, payload: Mapping[str, Any]) -> Any:
        return self.append(WriteZone.ACCEPTANCE, principal=principal, event_type=event_type, payload=payload)

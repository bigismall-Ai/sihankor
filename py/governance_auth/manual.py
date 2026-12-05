"""Default human dual-control authorization provider.

This implementation is intentionally in-memory.  Durable authorization,
execution, and acceptance records belong in their separated append-only zones;
the provider keeps only the state needed to enforce the single-use contract in
the current process.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from threading import RLock
from typing import Callable

from .contracts import (
    Approval,
    AuthorizationError,
    AuthorizationRequest,
    ConsumeResult,
    ConsumeStatus,
    Decision,
    DecisionStatus,
    Grant,
    ProviderDescription,
    RiskLevel,
    WorkOrder,
    WorkOrderStatus,
    as_utc,
    coerce_request,
    utc_now,
)


class ManualProvider:
    """Human approval source with distinct approvers and one-time grants."""

    def __init__(
        self,
        *,
        clock: Callable[[], datetime] = utc_now,
        provider_id: str = "manual",
        provider_version: str = "1",
        required_approvals: int = 2,
        high_risk_approvals: int = 2,
    ) -> None:
        if isinstance(required_approvals, bool) or not isinstance(required_approvals, int) or required_approvals < 1:
            raise ValueError("required_approvals must be a positive integer")
        if isinstance(high_risk_approvals, bool) or not isinstance(high_risk_approvals, int) or high_risk_approvals < 2:
            raise ValueError("high_risk_approvals must be at least two")
        self._clock = clock
        self._provider_id = provider_id
        self._provider_version = provider_version
        self._default_required_approvals = required_approvals
        self._high_risk_approvals = high_risk_approvals
        self._lock = RLock()
        self._work_orders: dict[str, WorkOrder] = {}
        self._approvals: dict[str, list[Approval]] = {}
        self._grants: dict[str, Grant] = {}
        self._grant_by_work_order: dict[str, str] = {}
        self._revoked_work_orders: set[str] = set()
        self._revoked_grants: set[str] = set()
        self._operation_index: dict[str, str] = {}
        self._attempts: dict[str, int] = {}
        self._approval_seq = 0
        self._grant_seq = 0

    def describe(self) -> ProviderDescription:
        return ProviderDescription(
            provider_id=self._provider_id,
            version=self._provider_version,
            mode="manual",
            assurance="human-dual-control",
            available=True,
        )

    def create_work_order(
        self,
        work_order_id: str,
        version: int,
        target: str,
        operation: str,
        scope: str,
        expected_state_version: int | str,
        risk: RiskLevel | str,
        expires_at: datetime | str | int | float,
        requester: str,
        *,
        required_approvals: int | None = None,
        production: bool = True,
    ) -> WorkOrder:
        """Create an immutable work-order record.

        Expired work orders may be created deliberately (for example in tests);
        ``authorize`` always rejects them.  A work-order ID is never reused.
        """

        required = self._default_required_approvals if required_approvals is None else required_approvals
        if isinstance(required, bool) or not isinstance(required, int) or required < 1:
            raise ValueError("required_approvals must be a positive integer")
        normalized_risk = RiskLevel.parse(risk)
        if normalized_risk is RiskLevel.HIGH:
            required = max(required, self._high_risk_approvals)
        work_order = WorkOrder(
            work_order_id=work_order_id,
            version=version,
            target=target,
            operation=operation,
            scope=scope,
            expected_state_version=expected_state_version,
            risk=normalized_risk,
            expires_at=expires_at,
            requester=requester,
            required_approvals=required,
            production=production,
            created_at=self._now(),
        )
        with self._lock:
            if work_order.work_order_id in self._work_orders:
                raise AuthorizationError("work_order_id already exists; create a new versioned ID")
            self._work_orders[work_order.work_order_id] = work_order
            self._approvals[work_order.work_order_id] = []
            self._attempts[work_order.work_order_id] = 0
        return work_order

    def approve(self, work_order_id: str, *, principal: str, evidence_ref: str) -> Approval:
        """Record one distinct human approval."""

        if not isinstance(principal, str) or not principal.strip():
            raise AuthorizationError("principal must be a non-empty string")
        if not isinstance(evidence_ref, str) or not evidence_ref.strip():
            raise AuthorizationError("evidence_ref must be a non-empty string")
        principal = principal.strip()
        evidence_ref = evidence_ref.strip()
        with self._lock:
            work_order = self._require_work_order(work_order_id)
            self._require_live(work_order)
            if work_order.production and principal == work_order.requester:
                raise AuthorizationError("SELF_APPROVAL: requester cannot approve own production work order")
            if work_order.status in (WorkOrderStatus.AUTHORIZED, WorkOrderStatus.CONSUMED):
                raise AuthorizationError("work order is already authorized or consumed")
            approvals = self._approvals[work_order_id]
            if any(item.principal == principal for item in approvals):
                raise AuthorizationError("DUPLICATE_APPROVER: each approval must come from a distinct principal")
            self._approval_seq += 1
            approval = Approval(
                approval_ref=f"approval:{work_order_id}:{self._approval_seq}",
                work_order_id=work_order_id,
                work_order_version=work_order.version,
                principal=principal,
                evidence_ref=evidence_ref,
                approved_at=self._now(),
            )
            approvals.append(approval)
            if len(approvals) >= work_order.required_approvals:
                self._work_orders[work_order_id] = replace(work_order, status=WorkOrderStatus.APPROVED)
            return approval

    def authorize(self, request: AuthorizationRequest | WorkOrder | dict) -> Decision:
        """Return an allow decision only for an exact, live, fully approved request."""

        try:
            req = coerce_request(request)
        except (AuthorizationError, TypeError, ValueError) as exc:
            return self._decision(DecisionStatus.UNKNOWN, f"MALFORMED_REQUEST: {exc}")
        with self._lock:
            work_order = self._work_orders.get(req.work_order_id)
            if work_order is None:
                return self._decision(DecisionStatus.DENY, "WORK_ORDER_NOT_FOUND")
            mismatch = self._mismatch(work_order, req)
            if mismatch:
                return self._decision(DecisionStatus.DENY, f"REQUEST_MISMATCH: {mismatch}")
            if work_order.work_order_id in self._revoked_work_orders or work_order.status is WorkOrderStatus.REVOKED:
                return self._decision(DecisionStatus.DENY, "WORK_ORDER_REVOKED")
            if self._is_expired(work_order):
                self._work_orders[req.work_order_id] = replace(work_order, status=WorkOrderStatus.EXPIRED)
                return self._decision(DecisionStatus.DENY, "WORK_ORDER_EXPIRED")
            if work_order.status is WorkOrderStatus.CONSUMED:
                return self._decision(DecisionStatus.DENY, "WORK_ORDER_CONSUMED")
            approvals = self._approvals[req.work_order_id]
            if len(approvals) < work_order.required_approvals:
                return self._decision(
                    DecisionStatus.DENY,
                    f"APPROVALS_REQUIRED: need {work_order.required_approvals}, have {len(approvals)}",
                )
            existing_ref = self._grant_by_work_order.get(req.work_order_id)
            if existing_ref is not None:
                existing = self._grants[existing_ref]
                if existing.consumed:
                    return self._decision(DecisionStatus.DENY, "WORK_ORDER_CONSUMED")
                if existing_ref in self._revoked_grants or existing.expired(self._now()):
                    return self._decision(DecisionStatus.DENY, "GRANT_EXPIRED_OR_REVOKED")
                return self._allow(existing)
            self._grant_seq += 1
            grant_ref = f"grant:{work_order.work_order_id}:{work_order.version}:{self._grant_seq}"
            grant = Grant(
                grant_ref=grant_ref,
                work_order_id=work_order.work_order_id,
                version=work_order.version,
                target=work_order.target,
                operation=work_order.operation,
                scope=work_order.scope,
                expected_state_version=work_order.expected_state_version,
                risk=work_order.risk,
                requester=work_order.requester,
                expires_at=work_order.expires_at,
                provider_id=self._provider_id,
                provider_version=self._provider_version,
                approved_by=tuple(item.principal for item in approvals),
                evidence_ref=",".join(item.approval_ref for item in approvals),
                issued_at=self._now(),
                _consume=lambda operation_id, ref=grant_ref: self._consume_grant(ref, operation_id),
                _rollback=lambda operation_id, ref=grant_ref: self._rollback_consumption(ref, operation_id),
            )
            self._grants[grant_ref] = grant
            self._grant_by_work_order[work_order.work_order_id] = grant_ref
            self._work_orders[work_order.work_order_id] = replace(work_order, status=WorkOrderStatus.AUTHORIZED)
            return self._allow(grant)

    def consume(self, grant_ref: str, *, operation_id: str) -> ConsumeResult:
        """Consume a grant once.  A replay is rejected and creates no new grant."""

        if not isinstance(grant_ref, str) or not grant_ref.strip():
            raise AuthorizationError("grant_ref must be a non-empty string")
        if not isinstance(operation_id, str) or not operation_id.strip():
            raise AuthorizationError("operation_id must be a non-empty string")
        with self._lock:
            return self._consume_grant(grant_ref.strip(), operation_id.strip())

    def revoke(
        self,
        work_order_id: str | None = None,
        *,
        grant_ref: str | None = None,
        principal: str | None = None,
        reason: str = "",
    ) -> None:
        """Revoke a work order or one grant.  Revocation is irreversible here."""

        if (work_order_id is None) == (grant_ref is None):
            raise AuthorizationError("provide exactly one of work_order_id or grant_ref")
        if principal is not None and (not isinstance(principal, str) or not principal.strip()):
            raise AuthorizationError("principal must be a non-empty string")
        with self._lock:
            if work_order_id is not None:
                work_order = self._require_work_order(work_order_id)
                self._revoked_work_orders.add(work_order_id)
                self._work_orders[work_order_id] = replace(work_order, status=WorkOrderStatus.REVOKED)
                return
            assert grant_ref is not None
            grant = self._require_grant(grant_ref)
            self._revoked_grants.add(grant_ref)
            self._grants[grant_ref] = replace(grant, consumed=True)
            work_order = self._work_orders[grant.work_order_id]
            self._work_orders[grant.work_order_id] = replace(work_order, status=WorkOrderStatus.REVOKED)

    def revoke_grant(self, grant_ref: str, *, principal: str | None = None, reason: str = "") -> None:
        self.revoke(grant_ref=grant_ref, principal=principal, reason=reason)

    def get_work_order(self, work_order_id: str) -> WorkOrder:
        with self._lock:
            return self._require_work_order(work_order_id)

    def get_grant(self, grant_ref: str) -> Grant:
        with self._lock:
            return self._require_grant(grant_ref)

    def approvals_for(self, work_order_id: str) -> tuple[Approval, ...]:
        with self._lock:
            self._require_work_order(work_order_id)
            return tuple(self._approvals[work_order_id])

    def _consume_grant(self, grant_ref: str, operation_id: str) -> ConsumeResult:
        grant = self._require_grant(grant_ref)
        work_order = self._work_orders[grant.work_order_id]
        if grant_ref in self._revoked_grants or work_order.work_order_id in self._revoked_work_orders:
            return ConsumeResult(False, grant_ref, grant.work_order_id, operation_id, 0, ConsumeStatus.REJECTED, "REVOKED")
        if grant.expired(self._now()) or self._is_expired(work_order):
            return ConsumeResult(False, grant_ref, grant.work_order_id, operation_id, 0, ConsumeStatus.REJECTED, "EXPIRED")
        if grant.consumed or work_order.status is WorkOrderStatus.CONSUMED:
            return ConsumeResult(
                False,
                grant_ref,
                grant.work_order_id,
                operation_id,
                grant.attempt or self._attempts.get(grant.work_order_id, 0),
                ConsumeStatus.REPLAY,
                "ALREADY_CONSUMED",
            )
        if operation_id in self._operation_index:
            return ConsumeResult(False, grant_ref, grant.work_order_id, operation_id, 0, ConsumeStatus.REPLAY, "OPERATION_ID_REPLAY")
        attempt = self._attempts.get(grant.work_order_id, 0) + 1
        self._attempts[grant.work_order_id] = attempt
        self._operation_index[operation_id] = grant_ref
        self._grants[grant_ref] = replace(grant, consumed=True, operation_id=operation_id, attempt=attempt)
        self._work_orders[grant.work_order_id] = replace(work_order, status=WorkOrderStatus.CONSUMED)
        return ConsumeResult(True, grant_ref, grant.work_order_id, operation_id, attempt, ConsumeStatus.CONSUMED)

    def _rollback_consumption(self, grant_ref: str, operation_id: str) -> None:
        grant = self._grants.get(grant_ref)
        if grant is None or not grant.consumed or grant.operation_id != operation_id:
            return
        work_order = self._work_orders[grant.work_order_id]
        self._grants[grant_ref] = replace(grant, consumed=False, operation_id=None, attempt=0)
        self._work_orders[grant.work_order_id] = replace(work_order, status=WorkOrderStatus.AUTHORIZED)
        self._operation_index.pop(operation_id, None)
        self._attempts[grant.work_order_id] = max(0, self._attempts.get(grant.work_order_id, 1) - 1)

    def _require_work_order(self, work_order_id: str) -> WorkOrder:
        try:
            return self._work_orders[work_order_id]
        except KeyError as exc:
            raise AuthorizationError(f"unknown work order: {work_order_id}") from exc

    def _require_grant(self, grant_ref: str) -> Grant:
        try:
            return self._grants[grant_ref]
        except KeyError as exc:
            raise AuthorizationError(f"unknown grant: {grant_ref}") from exc

    def _require_live(self, work_order: WorkOrder) -> None:
        if work_order.status is WorkOrderStatus.REVOKED or work_order.work_order_id in self._revoked_work_orders:
            raise AuthorizationError("WORK_ORDER_REVOKED")
        if self._is_expired(work_order):
            raise AuthorizationError("WORK_ORDER_EXPIRED")
        if work_order.status is WorkOrderStatus.CONSUMED:
            raise AuthorizationError("WORK_ORDER_CONSUMED")

    def _is_expired(self, work_order: WorkOrder) -> bool:
        if work_order.expires_at <= self._now():
            if work_order.status is not WorkOrderStatus.EXPIRED:
                self._work_orders[work_order.work_order_id] = replace(work_order, status=WorkOrderStatus.EXPIRED)
            return True
        return False

    def _mismatch(self, work_order: WorkOrder, request: AuthorizationRequest) -> str | None:
        checks = (
            ("version", work_order.version, request.version),
            ("target", work_order.target, request.target),
            ("operation", work_order.operation, request.operation),
            ("scope", work_order.scope, request.scope),
            ("expected_state_version", work_order.expected_state_version, request.expected_state_version),
            ("risk", work_order.risk, request.risk),
            ("requester", work_order.requester, request.requester),
            ("expires_at", work_order.expires_at, request.expires_at),
        )
        for name, expected, actual in checks:
            if expected != actual:
                return name
        return None

    def _allow(self, grant: Grant) -> Decision:
        return Decision(
            status=DecisionStatus.ALLOW,
            provider_id=self._provider_id,
            provider_version=self._provider_version,
            reason="",
            grant=grant,
            authorization_ref=grant.grant_ref,
            approved_by=grant.approved_by,
            approved_scope=grant.scope,
            issued_at=grant.issued_at,
            expires_at=grant.expires_at,
            evidence_ref=grant.evidence_ref,
        )

    def _decision(self, status: DecisionStatus, reason: str) -> Decision:
        return Decision(status=status, provider_id=self._provider_id, provider_version=self._provider_version, reason=reason)

    def _now(self) -> datetime:
        return as_utc(self._clock(), field_name="clock result")

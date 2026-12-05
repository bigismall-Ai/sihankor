"""Direction correction 002: one human approver and independent machine acceptance.

This module is a Team B contract only.  It does not implement ManualProvider and
does not grant production access.  The sole human approver is the user; OpenCode
creates and executes the work order; mcode CLI performs independent acceptance.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from .contracts import AuthorizationRequest, ContractError, Grant


HUMAN_APPROVAL_MODE = "human-single-approval"
REQUIRED_APPROVALS = 1
HIGH_RISK_APPROVALS = 1
OPENCODE_REQUESTER = "OpenCode"
USER_APPROVER = "user"
MCODE_ACCEPTOR = "mcode"
MCODE_ACCEPTOR_MODEL = "minimax-m3.1-flash"


def _parse_rfc3339(value: str, name: str) -> datetime:
    candidate = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError as exc:
        raise ContractError(f"{name} must be RFC 3339") from exc
    if parsed.tzinfo is None:
        raise ContractError(f"{name} must include a timezone")
    return parsed.astimezone(timezone.utc)


@dataclass(frozen=True)
class HumanSingleApprovalPolicy:
    """Frozen role and approval-count contract from direction correction 002."""

    requester: str = OPENCODE_REQUESTER
    approver: str = USER_APPROVER
    acceptor: str = MCODE_ACCEPTOR
    acceptor_model: str = MCODE_ACCEPTOR_MODEL
    required_approvals: int = REQUIRED_APPROVALS
    high_risk_approvals: int = HIGH_RISK_APPROVALS
    provider_description: str = HUMAN_APPROVAL_MODE

    def __post_init__(self) -> None:
        if self.required_approvals != REQUIRED_APPROVALS:
            raise ContractError("HUMAN_APPROVAL_COUNT_INVALID")
        if self.high_risk_approvals != HIGH_RISK_APPROVALS:
            raise ContractError("HIGH_RISK_APPROVAL_COUNT_INVALID")
        if self.provider_description != HUMAN_APPROVAL_MODE:
            raise ContractError("HUMAN_APPROVAL_MODE_INVALID")
        if self.requester != OPENCODE_REQUESTER:
            raise ContractError("HUMAN_REQUESTER_UNAUTHORIZED")
        if self.approver != USER_APPROVER:
            raise ContractError("HUMAN_APPROVER_UNAUTHORIZED")
        if self.acceptor == self.approver:
            raise ContractError("ACCEPTOR_MUST_DIFFER_FROM_APPROVER")
        if self.acceptor != MCODE_ACCEPTOR or self.acceptor_model != MCODE_ACCEPTOR_MODEL:
            raise ContractError("INDEPENDENT_ACCEPTOR_INVALID")

    def validate_grant(
        self,
        grant: Grant,
        request: AuthorizationRequest,
        *,
        now: datetime,
    ) -> None:
        """Validate one fresh, scope-bound user approval before consumption."""

        if type(grant) is not Grant or type(request) is not AuthorizationRequest:
            raise ContractError("HUMAN_APPROVAL_BINDING_TYPE_INVALID")
        if not isinstance(now, datetime) or now.tzinfo is None:
            raise ContractError("HUMAN_APPROVAL_NOW_INVALID")
        if grant.consumed:
            raise ContractError("HUMAN_APPROVAL_ALREADY_CONSUMED")
        if request.requester != self.requester or grant.requester != self.requester:
            raise ContractError("HUMAN_REQUESTER_UNAUTHORIZED")
        if request.executor != self.requester:
            raise ContractError("HUMAN_EXECUTOR_UNAUTHORIZED")
        if len(grant.approved_by) > 1:
            raise ContractError("HUMAN_APPROVAL_COUNT_INVALID")
        if grant.approved_by != (self.approver,):
            raise ContractError("HUMAN_APPROVER_UNAUTHORIZED")
        bindings = (
            (grant.work_order_id, request.work_order_id),
            (grant.version, request.version),
            (grant.target, request.target),
            (grant.operation, request.operation),
            (grant.scope, request.scope),
            (grant.expected_state_version, request.expected_state_version),
            (grant.risk, request.risk),
            (grant.operation_id, request.operation_id),
        )
        if any(left != right for left, right in bindings):
            raise ContractError("HUMAN_APPROVAL_SCOPE_MISMATCH")
        if _parse_rfc3339(grant.expires_at, "grant.expires_at") <= now.astimezone(timezone.utc):
            raise ContractError("HUMAN_APPROVAL_EXPIRED")


__all__ = [
    "HIGH_RISK_APPROVALS",
    "HUMAN_APPROVAL_MODE",
    "MCODE_ACCEPTOR",
    "MCODE_ACCEPTOR_MODEL",
    "OPENCODE_REQUESTER",
    "REQUIRED_APPROVALS",
    "USER_APPROVER",
    "HumanSingleApprovalPolicy",
]

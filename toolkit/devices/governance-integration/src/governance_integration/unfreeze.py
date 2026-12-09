"""Integration-layer authorization check before I1 unfreeze.

I1 records the audit fact.  This module is the seam where a future integration
must prove that ``authorization_ref`` names a real I3 Grant or an explicit
manual approval.  A non-empty string alone is never treated as authorization.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime

from .contracts import (
    ControlRejectionReceipt,
    DeviceController,
    FreezeReceipt,
    FreezeRequest,
    UnfreezeAuthorizationProof,
    UnfreezeAuthorizer,
)


def _utc(value: str) -> datetime:
    candidate = value[:-1] + "+00:00" if value.endswith("Z") else value
    return datetime.fromisoformat(candidate)


class UnfreezeCoordinator:
    def __init__(self, *, controller: DeviceController, authorizer: UnfreezeAuthorizer) -> None:
        if not isinstance(controller, DeviceController):
            raise TypeError("controller must satisfy DeviceController")
        if not isinstance(authorizer, UnfreezeAuthorizer):
            raise TypeError("authorizer must satisfy UnfreezeAuthorizer")
        self.controller = controller
        self.authorizer = authorizer

    def _reject(self, request: FreezeRequest, reason_code: str) -> ControlRejectionReceipt:
        return ControlRejectionReceipt(
            schema_version="control-rejection-receipt/v1",
            control_id=request.control_id,
            action="unfreeze",
            device_id=request.device_id,
            reason_code=reason_code,
            created_at="2026-12-05T00:00:00Z",
        )

    def unfreeze(
        self,
        request: FreezeRequest,
        *,
        current_control_seq: int,
        now: str = "2026-12-05T00:00:00Z",
    ) -> FreezeReceipt | ControlRejectionReceipt:
        if type(request) is not FreezeRequest:
            raise TypeError("request must be FreezeRequest")
        if request.action != "unfreeze" or request.authorization_ref is None:
            return self._reject(request, "authorization_required")
        proof = self.authorizer.authorize(request, current_control_seq)
        if type(proof) is not UnfreezeAuthorizationProof:
            return self._reject(request, "authorization_required")
        if (
            proof.verified is not True
            or proof.device_id != request.device_id
            or proof.control_seq != current_control_seq
            or proof.reference != request.authorization_ref
        ):
            return self._reject(request, "authorization_required")
        if _utc(proof.expires_at) <= _utc(now):
            return self._reject(request, "authorization_required")
        return self.controller.unfreeze(request)


__all__ = ["UnfreezeCoordinator"]

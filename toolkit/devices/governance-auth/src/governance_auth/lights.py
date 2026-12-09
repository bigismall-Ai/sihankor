"""Three independent governance lights: AUTHORIZED, EXECUTED, ACCEPTED."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from threading import RLock
from typing import Any

from .contracts import (
    AuthorizationError,
    Decision,
    Grant,
    LightState,
    as_utc,
    utc_now,
)

AUTHORIZED = "AUTHORIZED"
EXECUTED = "EXECUTED"
ACCEPTED = "ACCEPTED"


@dataclass
class _Record:
    state: LightState
    authorized_at: datetime | None = None
    executed_at: datetime | None = None
    accepted_at: datetime | None = None


class Lights:
    """Track the three facts separately and enforce their order.

    The class intentionally has no combined ``GREEN`` state.  Acceptance also
    requires a named accepter different from the recorded executor.
    """

    def __init__(self) -> None:
        self._lock = RLock()
        self._records: dict[str, _Record] = {}

    def authorized(
        self,
        grant_ref: str | Grant | Decision | None = None,
        *,
        work_order_id: str | None = None,
        decision: Decision | None = None,
        authorization_ref: str | None = None,
        principal: str | None = None,
        evidence_ref: str | None = None,
        at: datetime | str | int | float | None = None,
    ) -> None:
        if authorization_ref is not None:
            if grant_ref is not None:
                raise AuthorizationError("provide grant_ref or authorization_ref, not both")
            grant_ref = authorization_ref
        if decision is not None:
            if grant_ref is not None:
                raise AuthorizationError("provide grant_ref or decision, not both")
            grant_ref = decision
        if isinstance(grant_ref, Decision):
            decision = grant_ref
            grant_ref = decision.grant_ref
        elif isinstance(grant_ref, Grant):
            work_order_id = work_order_id or grant_ref.work_order_id
            grant_ref = grant_ref.grant_ref
        if not isinstance(grant_ref, str) or not grant_ref.strip():
            raise AuthorizationError("authorized() requires a grant_ref or ALLOW decision")
        if decision is not None and not decision.allowed:
            raise AuthorizationError("authorized() requires an ALLOW decision")
        if work_order_id is None and decision is not None and decision.grant is not None:
            work_order_id = decision.grant.work_order_id
        key = self._key(work_order_id or grant_ref.strip(), create=True)
        with self._lock:
            record = self._records[key]
            if record.state.executed or record.state.accepted:
                raise AuthorizationError("AUTHORIZED cannot be recorded after EXECUTED or ACCEPTED")
            if record.state.authorized:
                if record.state.authorization_ref != grant_ref.strip():
                    raise AuthorizationError("a different authorization is already recorded")
                return
            when = as_utc(at if at is not None else utc_now(), field_name="at")
            record.state = LightState(
                authorized=True,
                executed=False,
                accepted=False,
                work_order_id=work_order_id,
                authorization_ref=grant_ref.strip(),
            )
            record.authorized_at = when

    def executed(
        self,
        execution_ref: str | None = None,
        *,
        work_order_id: str | None = None,
        operation_id: str | None = None,
        principal: str | None = None,
        executor: str | None = None,
        evidence_ref: str | None = None,
        at: datetime | str | int | float | None = None,
    ) -> None:
        executor = executor or principal
        execution_ref = execution_ref or operation_id
        if not isinstance(execution_ref, str) or not execution_ref.strip():
            raise AuthorizationError("executed() requires an execution_ref or operation_id")
        if not isinstance(executor, str) or not executor.strip():
            raise AuthorizationError("executed() requires the executor principal")
        key = self._key(work_order_id, create=False)
        with self._lock:
            record = self._records[key]
            if not record.state.authorized:
                raise AuthorizationError("EXECUTED requires AUTHORIZED first")
            if record.state.executed:
                if record.state.execution_ref == execution_ref.strip() and record.state.executor == executor.strip():
                    return
                raise AuthorizationError("EXECUTED is already recorded for this work order")
            if record.state.accepted:
                raise AuthorizationError("EXECUTED cannot be recorded after ACCEPTED")
            when = as_utc(at if at is not None else utc_now(), field_name="at")
            record.state = LightState(
                authorized=True,
                executed=True,
                accepted=False,
                work_order_id=record.state.work_order_id,
                authorization_ref=record.state.authorization_ref,
                execution_ref=execution_ref.strip(),
                executor=executor.strip(),
            )
            record.executed_at = when

    def accepted(
        self,
        acceptance_ref: str | None = None,
        *,
        work_order_id: str | None = None,
        execution_ref: str | None = None,
        principal: str | None = None,
        acceptor: str | None = None,
        evidence_ref: str | None = None,
        at: datetime | str | int | float | None = None,
    ) -> None:
        acceptor = acceptor or principal
        acceptance_ref = acceptance_ref or evidence_ref
        if not isinstance(acceptance_ref, str) or not acceptance_ref.strip():
            raise AuthorizationError("accepted() requires an acceptance_ref or evidence_ref")
        if not isinstance(acceptor, str) or not acceptor.strip():
            raise AuthorizationError("accepted() requires the accepter principal")
        key = self._key(work_order_id, create=False)
        with self._lock:
            record = self._records[key]
            if not record.state.executed:
                raise AuthorizationError("ACCEPTED requires EXECUTED first")
            if execution_ref is not None and execution_ref.strip() != record.state.execution_ref:
                raise AuthorizationError("acceptance execution_ref does not match the recorded execution")
            if acceptor.strip() == record.state.executor:
                raise AuthorizationError("SELF_ACCEPTANCE: executor cannot accept own execution")
            if record.state.accepted:
                if record.state.acceptance_ref == acceptance_ref.strip() and record.state.acceptor == acceptor.strip():
                    return
                raise AuthorizationError("ACCEPTED is already recorded for this work order")
            when = as_utc(at if at is not None else utc_now(), field_name="at")
            record.state = LightState(
                authorized=True,
                executed=True,
                accepted=True,
                work_order_id=record.state.work_order_id,
                authorization_ref=record.state.authorization_ref,
                execution_ref=record.state.execution_ref,
                acceptance_ref=acceptance_ref.strip(),
                executor=record.state.executor,
                acceptor=acceptor.strip(),
            )
            record.accepted_at = when

    def snapshot(self, work_order_id: str | None = None) -> LightState:
        key = self._key(work_order_id, create=False, allow_empty=True)
        with self._lock:
            record = self._records.get(key)
            return record.state if record is not None else LightState(work_order_id=work_order_id)

    def _key(self, value: str | None, *, create: bool, allow_empty: bool = False) -> str:
        if value is not None:
            if not isinstance(value, str) or not value.strip():
                raise AuthorizationError("work_order_id must be a non-empty string")
            key = value.strip()
            if create:
                self._records.setdefault(key, _Record(LightState(work_order_id=key)))
            elif key not in self._records:
                raise AuthorizationError(f"no governance lights recorded for work order {key}")
            return key
        if len(self._records) == 1:
            return next(iter(self._records))
        if not self._records and allow_empty:
            return "__empty__"
        if not self._records:
            raise AuthorizationError("no governance lights have been recorded; EXECUTED requires AUTHORIZED first")
        raise AuthorizationError("work_order_id is required when multiple work orders are tracked")

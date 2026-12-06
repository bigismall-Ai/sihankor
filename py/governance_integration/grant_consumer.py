"""Fail-closed Team B adapters for Team A grant consumption and recovery.

Team A has not yet supplied the persistent exactly-once consumer or the atomic
``commit_active`` operation required by the frozen v0.4 contracts.  This module
defines the minimum injectable protocols, validates every returned value, and
never retries a failed consume or rolls back an ACTIVE pointer.  The ledger-write
flow keeps intent commit and consumer outside the terminal transaction; only the
result, authorization event, and business event share that rollback domain.
"""
from __future__ import annotations

import os
from contextlib import contextmanager
from datetime import datetime
from enum import Enum
from typing import Iterator, Mapping, Protocol, runtime_checkable

from .contracts import (
    AuthorizationRequest,
    ConsumptionError,
    ConsumeResult,
    Grant,
    SwitchReceipt,
)

GRANT_CONSUMER_ENV = "SIH_GOVERNANCE_V04_WIRING"
_ENABLED_VALUES = {"1", "on", "true"}
_MISSING = object()


def grant_consumer_enabled(environ: Mapping[str, str] | None = None) -> bool:
    """Return the shared v0.4 opt-in switch; absence and unknown values are off."""

    source = os.environ if environ is None else environ
    value = source.get(GRANT_CONSUMER_ENV, "")
    return isinstance(value, str) and value.strip().lower() in _ENABLED_VALUES


def _failure(reason_code: str, detail: str = "") -> ConsumptionError:
    error = ConsumptionError(f"{reason_code}: {detail}" if detail else reason_code)
    error.reason_code = reason_code  # type: ignore[attr-defined]
    return error


def _field(value: object, name: str) -> object:
    if isinstance(value, Mapping):
        return value.get(name, _MISSING)
    return getattr(value, name, _MISSING)


def _positive_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 1


def _nonnegative_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _instant(value: str) -> datetime:
    candidate = value[:-1] + "+00:00" if value.endswith("Z") else value
    return datetime.fromisoformat(candidate)


@runtime_checkable
class PersistentGrantStore(Protocol):
    """Team A's durable, exactly-once grant consumption authority."""

    def consume(self, grant: Grant, request: AuthorizationRequest) -> ConsumeResult:
        """Atomically persist one consumption and return its first result."""

    def rollback(self, grant: Grant, request: AuthorizationRequest, *, attempt: int) -> bool:
        """Return True only after durable compensation is confirmed."""

    def transaction(self) -> object:
        """Return a real context manager for the shared local transaction."""


@runtime_checkable
class AtomicActiveSwitch(Protocol):
    """Team A's single-authority atomic ACTIVE commit point."""

    def commit_active(
        self,
        *,
        round_id: str,
        gen_id: str,
        source_active: str,
        target_active: str,
    ) -> object:
        """Atomically compare-and-swap ACTIVE and return a SwitchResult shape."""


def _check_binding(grant: Grant, request: AuthorizationRequest) -> None:
    if type(grant) is not Grant:
        raise _failure("invalid_grant_type")
    if type(request) is not AuthorizationRequest:
        raise _failure("invalid_request_type")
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
            raise _failure(f"consumer_binding_mismatch:{name}")
    try:
        grant_expires = _instant(grant.expires_at)
        request_expires = _instant(request.expires_at)
    except (TypeError, ValueError) as exc:
        raise _failure("consumer_binding_mismatch:expires_at") from exc
    if grant_expires > request_expires:
        raise _failure("consumer_binding_mismatch:expires_at")
    if grant.consumed:
        raise _failure("grant_already_consumed")
    if grant.operation_id is not None and grant.operation_id != request.operation_id:
        raise _failure("consumer_binding_mismatch:operation_id")
    if grant.attempt < 1:
        raise _failure("external_consumer_requires_attempt")


def _coerce_result(value: object) -> ConsumeResult:
    if type(value) is ConsumeResult:
        return value
    if not isinstance(value, Mapping) and not hasattr(value, "__dict__"):
        raise _failure("malformed_consume_result:type")
    try:
        status = _field(value, "status")
        if isinstance(status, Enum):
            status = status.value
        return ConsumeResult(
            consumed=_field(value, "consumed"),
            grant_ref=_field(value, "grant_ref"),
            work_order_id=_field(value, "work_order_id"),
            operation_id=_field(value, "operation_id"),
            attempt=_field(value, "attempt"),
            status=status,
            reason=_field(value, "reason") if _field(value, "reason") is not _MISSING else "",
        )
    except (TypeError, ValueError) as exc:
        raise _failure("malformed_consume_result:shape") from exc


def _validate_result(value: object, grant: Grant, request: AuthorizationRequest) -> ConsumeResult:
    result = _coerce_result(value)
    if result.grant_ref != grant.grant_ref:
        raise _failure("malformed_consume_result:grant_ref")
    if result.work_order_id != grant.work_order_id or result.work_order_id != request.work_order_id:
        raise _failure("malformed_consume_result:work_order_id")
    if result.operation_id != request.operation_id:
        raise _failure("malformed_consume_result:operation_id")
    if result.attempt != grant.attempt:
        raise _failure("malformed_consume_result:attempt")
    if result.status == "CONSUMED" and result.consumed is not True:
        raise _failure("malformed_consume_result:consumed")
    if result.status in {"REPLAY", "REJECTED"} and result.consumed is not False:
        raise _failure("malformed_consume_result:consumed")
    return result


class GrantConsumerAdapter:
    """Adapt a Team A persistent store to the frozen ``GrantConsumer`` seam."""

    def __init__(self, store: PersistentGrantStore | None = None, *, core: object | None = None) -> None:
        if store is None:
            store = core
        elif core is not None:
            raise _failure("invalid_core", "pass store or core, not both")
        if store is None:
            raise _failure("persistent_grant_store_required")
        for method in ("consume", "rollback", "transaction"):
            if not callable(getattr(store, method, None)):
                raise _failure(f"persistent_grant_store_missing:{method}")
        self.store = store
        self._transaction_depth = 0

    def consume(self, grant: Grant, request: AuthorizationRequest) -> ConsumeResult:
        """Consume exactly once outside T2; abnormal outcomes are never retried."""

        if self._transaction_depth:
            raise _failure("consumer_requires_outside_transaction")
        _check_binding(grant, request)
        try:
            value = self.store.consume(grant, request)
        except ConsumptionError:
            raise
        except BaseException as exc:
            raise _failure("persistent_grant_store_consume_failed") from exc
        return _validate_result(value, grant, request)

    def rollback(self, grant: Grant, request: AuthorizationRequest, *, attempt: int) -> bool:
        """Return True only for an explicit, durable Team A confirmation."""

        _check_binding(grant, request)
        if not _positive_int(attempt) or attempt != grant.attempt:
            raise _failure("invalid_rollback_attempt")
        try:
            value = self.store.rollback(grant, request, attempt=attempt)
        except ConsumptionError:
            raise
        except BaseException as exc:
            raise _failure("persistent_grant_store_rollback_failed") from exc
        return value is True

    @contextmanager
    def transaction(self) -> Iterator[object]:
        """Forward Team A's real transaction; never substitute process memory."""

        transaction = getattr(self.store, "transaction", None)
        if not callable(transaction):
            raise _failure("transaction_required")
        manager = transaction()
        if not callable(getattr(manager, "__enter__", None)) or not callable(
            getattr(manager, "__exit__", None)
        ):
            raise _failure("transaction_required", "store transaction is not a context manager")
        with manager as value:
            self._transaction_depth += 1
            try:
                yield value
            finally:
                self._transaction_depth -= 1


class RecoverySwitchAdapter:
    """Map Team A's atomic ``commit_active`` result to ``SwitchReceipt``."""

    def __init__(self, active_switch: AtomicActiveSwitch | None = None, *, core: object | None = None) -> None:
        if active_switch is None:
            active_switch = core
        elif core is not None:
            raise _failure("invalid_core", "pass active_switch or core, not both")
        if active_switch is None:
            raise _failure("atomic_commit_active_required")
        if not callable(getattr(active_switch, "commit_active", None)):
            raise _failure("atomic_commit_active_required")
        self.active_switch = active_switch
        self._last_committed = False
        self._last_ok: bool | None = None
        self._last_state: str | None = None

    @property
    def halted_after_commit(self) -> bool:
        """True when the core committed ACTIVE and then reported a halt."""

        return self._last_committed and (
            self._last_state == "HALTED" or self._last_ok is False
        )

    def commit_active(
        self,
        *,
        round_id: str,
        gen_id: str,
        source_active: str,
        target_active: str,
    ) -> SwitchReceipt:
        """Commit ACTIVE once and validate the complete Team A result mapping."""

        for name, value in (
            ("round_id", round_id),
            ("gen_id", gen_id),
            ("source_active", source_active),
            ("target_active", target_active),
        ):
            if not _text(value):
                raise _failure(f"invalid_switch_argument:{name}")
        if source_active == target_active:
            raise _failure("invalid_switch_argument:target_active")
        try:
            raw = self.active_switch.commit_active(
                round_id=round_id,
                gen_id=gen_id,
                source_active=source_active,
                target_active=target_active,
            )
        except ConsumptionError:
            raise
        except BaseException as exc:
            raise _failure("switch_commit_uncertain") from exc

        if not isinstance(raw, Mapping) and not hasattr(raw, "__dict__"):
            raise _failure("switch_receipt_invalid")
        required = (
            "round_id",
            "ok",
            "state",
            "committed",
            "uncertain",
            "active",
            "marker_head",
        )
        if any(_field(raw, name) is _MISSING for name in required):
            raise _failure("switch_receipt_invalid")
        if _field(raw, "round_id") != round_id:
            raise _failure("switch_receipt_binding_mismatch:round_id")
        ok = _field(raw, "ok")
        state = _field(raw, "state")
        committed = _field(raw, "committed")
        uncertain = _field(raw, "uncertain")
        active = _field(raw, "active")
        marker_head = _field(raw, "marker_head")
        if type(ok) is not bool or type(committed) is not bool or type(uncertain) is not bool:
            raise _failure("switch_receipt_invalid")
        if not isinstance(state, str) or not state:
            raise _failure("switch_receipt_invalid")
        if active is not None and not _text(active):
            raise _failure("switch_receipt_invalid")
        if not _nonnegative_int(marker_head):
            raise _failure("switch_receipt_invalid")
        if committed:
            # ACTIVE replacement is the commit point.  A later marker/read-back
            # failure may leave the core in HALTED with ok=false, but it cannot
            # undo the already committed ACTIVE value.
            if uncertain is not False:
                raise _failure("switch_receipt_invalid")
            if active != target_active:
                raise _failure("switch_receipt_binding_mismatch:active")
        else:
            if ok is not False or state == "SWITCH_COMMITTED":
                raise _failure("switch_receipt_invalid")
            if uncertain and state not in {"HALTED", "SWITCH_UNCERTAIN"}:
                raise _failure("switch_receipt_invalid")
        try:
            receipt = SwitchReceipt(
                round_id=round_id,
                committed=committed,
                uncertain=uncertain,
                active=active,
                marker_head=marker_head,
            )
        except (TypeError, ValueError) as exc:
            raise _failure("switch_receipt_invalid") from exc
        self._last_committed = committed
        self._last_ok = ok
        self._last_state = state
        return receipt


def build_grant_consumer(
    store: PersistentGrantStore | None,
    *,
    enabled: bool | None = None,
    environ: Mapping[str, str] | None = None,
) -> GrantConsumerAdapter | None:
    """Build the consumer only when the shared v0.4 switch is explicitly on."""

    selected = grant_consumer_enabled(environ) if enabled is None else enabled
    if not isinstance(selected, bool):
        raise _failure("invalid_switch", "enabled must be a bool")
    if not selected:
        return None
    return GrantConsumerAdapter(store)


def build_recovery_switch(
    active_switch: AtomicActiveSwitch | None,
    *,
    enabled: bool | None = None,
    environ: Mapping[str, str] | None = None,
) -> RecoverySwitchAdapter | None:
    """Build the ACTIVE adapter only when the shared v0.4 switch is on."""

    selected = grant_consumer_enabled(environ) if enabled is None else enabled
    if not isinstance(selected, bool):
        raise _failure("invalid_switch", "enabled must be a bool")
    if not selected:
        return None
    return RecoverySwitchAdapter(active_switch)


def build_grant_consumer_adapters(
    store: PersistentGrantStore | None,
    active_switch: AtomicActiveSwitch | None,
    *,
    enabled: bool | None = None,
    environ: Mapping[str, str] | None = None,
) -> tuple[GrantConsumerAdapter, RecoverySwitchAdapter] | None:
    """Build both adapters under one default-off switch, or fail closed."""

    selected = grant_consumer_enabled(environ) if enabled is None else enabled
    if not isinstance(selected, bool):
        raise _failure("invalid_switch", "enabled must be a bool")
    if not selected:
        return None
    if store is None:
        raise _failure("persistent_grant_store_required")
    if active_switch is None:
        raise _failure("atomic_commit_active_required")
    return GrantConsumerAdapter(store), RecoverySwitchAdapter(active_switch)


__all__ = [
    "GRANT_CONSUMER_ENV",
    "AtomicActiveSwitch",
    "GrantConsumerAdapter",
    "PersistentGrantStore",
    "RecoverySwitchAdapter",
    "build_grant_consumer",
    "build_grant_consumer_adapters",
    "build_recovery_switch",
    "grant_consumer_enabled",
]

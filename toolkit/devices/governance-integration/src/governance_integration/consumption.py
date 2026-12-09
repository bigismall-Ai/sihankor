"""GrantConsumer orchestration for the two Z4 flows.

The coordinator owns no provider, secret, retry loop, or manual fallback.  It
only enforces the future protocol seam and records explicit uncertainty.
"""
from __future__ import annotations

import json

from .canonical import canonical_json_bytes
from .contracts import (
    AppendEnvelope,
    AppendError,
    AuthorizationRequest,
    CommitUncertain,
    CompensationRecord,
    ConsumeIntent,
    ConsumeResult,
    ConsumeResultRecord,
    ConsumptionControlStore,
    ConsumptionError,
    ConsumptionFlow,
    ConsumerMode,
    ControlReceipt,
    DeviceEventRef,
    FlowResult,
    Grant,
    GrantConsumer,
    LedgerEventAppender,
    OpaqueRef,
    ParentRef,
    RecoverySwitch,
    SwitchReceipt,
)

_CREATED_AT = "2026-12-05T00:00:00Z"


def _ref(kind: str, device_id: str, operation_id: str) -> OpaqueRef:
    return OpaqueRef("copy-A", device_id, f"{kind}:{operation_id}")


def _select_consumer(grant: Grant, consumer: GrantConsumer | None) -> tuple[str, str]:
    if type(grant) is not Grant:
        raise ConsumptionError("invalid_grant_type")
    has_manual = grant.manual_consume is not None or grant.manual_rollback is not None
    if consumer is not None:
        if has_manual:
            raise ConsumptionError("dual_consumer")
        if not isinstance(consumer, GrantConsumer):
            raise ConsumptionError("invalid_consumer_type")
        return ConsumerMode.EXTERNAL.value, "injected-grant-consumer"
    if grant.manual_consume is None or grant.manual_rollback is None:
        raise ConsumptionError("incomplete_manual_consumer")
    return ConsumerMode.MANUAL.value, "manual-grant-callbacks"


def _check_binding(grant: Grant, request: AuthorizationRequest, mode: str) -> None:
    if type(request) is not AuthorizationRequest:
        raise ConsumptionError("invalid_request_type")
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
            raise ConsumptionError(f"consumer_binding_mismatch:{name}")
    if grant.expires_at > request.expires_at:
        raise ConsumptionError("consumer_binding_mismatch:expires_at")
    if grant.consumed:
        raise ConsumptionError("grant_already_consumed")
    if grant.operation_id is not None and grant.operation_id != request.operation_id:
        raise ConsumptionError("consumer_binding_mismatch:operation_id")
    if mode == ConsumerMode.EXTERNAL.value and grant.attempt < 1:
        raise ConsumptionError("external_consumer_requires_attempt")


def _validate_result(
    result: object,
    grant: Grant,
    request: AuthorizationRequest,
    mode: str,
) -> ConsumeResult:
    if type(result) is not ConsumeResult:
        raise ConsumptionError("malformed_consume_result:type")
    if result.grant_ref != grant.grant_ref:
        raise ConsumptionError("malformed_consume_result:grant_ref")
    if result.work_order_id != request.work_order_id or result.work_order_id != grant.work_order_id:
        raise ConsumptionError("malformed_consume_result:work_order_id")
    if result.operation_id != request.operation_id:
        raise ConsumptionError("malformed_consume_result:operation_id")
    if result.attempt < 1:
        raise ConsumptionError("malformed_consume_result:attempt")
    if mode == ConsumerMode.EXTERNAL.value and result.attempt != grant.attempt:
        raise ConsumptionError("malformed_consume_result:attempt")
    if result.status == "CONSUMED" and result.consumed is not True:
        raise ConsumptionError("malformed_consume_result:consumed")
    if result.status == "REJECTED" and result.consumed is not False:
        raise ConsumptionError("malformed_consume_result:consumed")
    return result


def _consume(
    grant: Grant,
    request: AuthorizationRequest,
    mode: str,
    consumer: GrantConsumer | None,
) -> object:
    if mode == ConsumerMode.EXTERNAL.value:
        return consumer.consume(grant, request)  # type: ignore[union-attr]
    return grant.manual_consume(request.operation_id)  # type: ignore[misc]


def _rollback(
    grant: Grant,
    request: AuthorizationRequest,
    mode: str,
    consumer: GrantConsumer | None,
    attempt: int,
) -> object:
    if mode == ConsumerMode.EXTERNAL.value:
        return consumer.rollback(grant, request, attempt=attempt)  # type: ignore[union-attr]
    return grant.manual_rollback(request.operation_id)  # type: ignore[misc]


def _ledger_canonical_json_bytes(value: object) -> bytes:
    """Match the real Ledger's sorted, compact JSON content encoding."""

    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _append_event(appender: LedgerEventAppender, envelope: AppendEnvelope) -> object:
    """Use the full-envelope compatibility hook when the adapter exposes it."""

    append_envelope = getattr(appender, "_append_envelope", None)
    if callable(append_envelope):
        return append_envelope(envelope)
    return appender.append(envelope)


def _authorization_envelope(
    business: AppendEnvelope,
    *,
    operation_id: str | None = None,
) -> AppendEnvelope:
    authorization_op_id = business.op_id if operation_id is None else operation_id
    if not isinstance(authorization_op_id, str) or not authorization_op_id.strip():
        raise ConsumptionError("invalid_authorization_operation_id")
    payload = {
        "kind": "authorization.consumed",
        "business_op_id": business.op_id,
        "grant_ref": business.auth_ref,
        "device": business.device,
        "stream": business.stream,
    }
    return AppendEnvelope(
        op_id=f"{authorization_op_id}::authorization.consumed",
        actor=business.actor,
        event_type="authorization.consumed",
        event_class=business.event_class,
        device=business.device,
        stream=business.stream,
        object_key=None,
        expected_version=None,
        parents=business.parents,
        external=False,
        state="COMMITTED",
        auth_ref=business.auth_ref,
        time=business.time,
        content_type="json",
        content=_ledger_canonical_json_bytes(payload),
    )


class ConsumptionCoordinator:
    def __init__(
        self,
        *,
        appender: LedgerEventAppender,
        control_store: ConsumptionControlStore,
        consumer: GrantConsumer | None = None,
        recovery_switch: RecoverySwitch | None = None,
    ) -> None:
        if not callable(getattr(appender, "transaction", None)):
            raise ConsumptionError("transaction_required")
        if not callable(getattr(appender, "preview_next_ref", None)):
            raise ConsumptionError("event_ref_preview_required")
        self.appender = appender
        self.control_store = control_store
        self.consumer = consumer
        self.recovery_switch = recovery_switch

    def _intent(
        self,
        *,
        grant: Grant,
        request: AuthorizationRequest,
        mode: str,
        consumer_id: str,
        flow: ConsumptionFlow,
        business: AppendEnvelope | None,
        source_active: str | None,
        target_active: str | None,
        marker_head: int | None,
    ) -> ConsumeIntent:
        if business is None:
            raise ConsumptionError("business_envelope_required")
        return ConsumeIntent(
            schema_version="authorization.consume.intent/v1",
            control_ref=_ref("intent", self.appender.writer_id, request.operation_id),
            device_id=self.appender.writer_id,
            flow=flow.value,
            grant_ref=grant.grant_ref,
            operation_id=request.operation_id,
            attempt=grant.attempt,
            consumer_mode=mode,
            consumer_id=consumer_id,
            actor=request.executor or "integration",
            business_op_id=business.op_id,
            business_envelope=business,
            business_event_class=business.event_class,
            business_auth_ref=business.auth_ref,
            business_parent_refs=business.parents,
            request_binding=request,
            source_active=source_active,
            target_active=target_active,
            marker_head=marker_head,
            created_at=_CREATED_AT,
        )

    def _compensate(
        self,
        *,
        grant: Grant,
        request: AuthorizationRequest,
        mode: str,
        intent: ConsumeIntent,
        attempt: int,
    ) -> FlowResult:
        try:
            outcome = _rollback(grant, request, mode, self.consumer, attempt)
            if outcome is True:
                rollback_outcome = "true"
            elif outcome is None:
                rollback_outcome = "none"
            elif isinstance(outcome, TimeoutError):
                rollback_outcome = "timeout"
            else:
                rollback_outcome = "false"
        except TimeoutError:
            rollback_outcome = "timeout"
        except BaseException:
            rollback_outcome = "error"
        confirmed = rollback_outcome == "true"
        record = CompensationRecord(
            schema_version="authorization.consume.compensation/v1",
            control_ref=_ref("compensation", intent.device_id, intent.operation_id),
            device_id=intent.device_id,
            intent_control_ref=intent.control_ref,
            grant_ref=intent.grant_ref,
            operation_id=intent.operation_id,
            attempt=attempt,
            rollback_outcome=rollback_outcome,
            confirmed=confirmed,
            reason_code="compensation_confirmed" if confirmed else "compensation_unknown",
            created_at=_CREATED_AT,
        )
        try:
            self.control_store.append_compensation(record)
        except BaseException:
            return FlowResult(
                state="COMPENSATION_UNKNOWN",
                reason_code="compensation_unknown",
                intent=intent,
                compensation=None,
            )
        return FlowResult(
            state="COMPENSATED" if confirmed else "COMPENSATION_UNKNOWN",
            reason_code=record.reason_code,
            intent=intent,
            compensation=record,
        )

    def run_ledger_write(
        self,
        *,
        grant: Grant,
        request: AuthorizationRequest,
        business_envelope: AppendEnvelope,
    ) -> FlowResult:
        if type(business_envelope) is not AppendEnvelope:
            raise ConsumptionError("invalid_business_envelope_type")
        if business_envelope.device != self.appender.writer_id:
            raise ConsumptionError("device_mismatch")
        mode, consumer_id = _select_consumer(grant, self.consumer)
        _check_binding(grant, request, mode)
        intent = self._intent(
            grant=grant,
            request=request,
            mode=mode,
            consumer_id=consumer_id,
            flow=ConsumptionFlow.LEDGER_WRITE,
            business=business_envelope,
            source_active=None,
            target_active=None,
            marker_head=None,
        )
        self.control_store.append_intent(intent)

        try:
            raw_result = _consume(grant, request, mode, self.consumer)
        except BaseException:
            return self._compensate(
                grant=grant,
                request=request,
                mode=mode,
                intent=intent,
                attempt=grant.attempt if grant.attempt > 0 else 1,
            )
        try:
            result = _validate_result(raw_result, grant, request, mode)
        except ConsumptionError:
            return self._compensate(
                grant=grant,
                request=request,
                mode=mode,
                intent=intent,
                attempt=raw_result.attempt if type(raw_result) is ConsumeResult and raw_result.attempt > 0 else (grant.attempt or 1),
            )
        if result.status == "REPLAY":
            return FlowResult(state="UNCERTAIN", reason_code="operation_replay_conflict", intent=intent)
        if result.status == "REJECTED":
            record = ConsumeResultRecord(
                schema_version="authorization.consume.result/v1",
                control_ref=_ref("result", intent.device_id, intent.operation_id),
                device_id=intent.device_id,
                intent_control_ref=intent.control_ref,
                grant_ref=grant.grant_ref,
                work_order_id=request.work_order_id,
                operation_id=request.operation_id,
                attempt=result.attempt,
                status="REJECTED",
                consumed=False,
                reason=result.reason,
                authorization_event_ref=None,
                business_event_ref=None,
                committed=True,
                created_at=_CREATED_AT,
            )
            try:
                with self.appender.transaction():
                    self.control_store.append_result(record)
            except CommitUncertain:
                return FlowResult(state="UNCERTAIN", reason_code="commit_uncertain", intent=intent)
            return FlowResult(state="REJECTED", reason_code="consume_rejected", intent=intent, result=record)

        authorization = _authorization_envelope(
            business_envelope,
            operation_id=request.operation_id,
        )
        auth_ref = self.appender.preview_next_ref(authorization.stream)
        business_ref = self.appender.preview_next_ref(business_envelope.stream, offset=1)
        record = ConsumeResultRecord(
            schema_version="authorization.consume.result/v1",
            control_ref=_ref("result", intent.device_id, intent.operation_id),
            device_id=intent.device_id,
            intent_control_ref=intent.control_ref,
            grant_ref=grant.grant_ref,
            work_order_id=request.work_order_id,
            operation_id=request.operation_id,
            attempt=result.attempt,
            status="CONSUMED",
            consumed=True,
            reason=result.reason,
            authorization_event_ref=auth_ref,
            business_event_ref=business_ref,
            committed=True,
            created_at=_CREATED_AT,
        )
        try:
            with self.appender.transaction():
                self.control_store.append_result(record)
                auth_receipt = _append_event(self.appender, authorization)
                business_receipt = _append_event(self.appender, business_envelope)
                if auth_receipt.event_ref != auth_ref or business_receipt.event_ref != business_ref:
                    raise AppendError("event_ref_preview_mismatch")
        except CommitUncertain:
            return FlowResult(state="UNCERTAIN", reason_code="commit_uncertain", intent=intent)
        except BaseException:
            return self._compensate(
                grant=grant,
                request=request,
                mode=mode,
                intent=intent,
                attempt=result.attempt,
            )
        return FlowResult(
            state="COMMITTED",
            reason_code="ok",
            intent=intent,
            result=record,
            business_event_ref=business_receipt.event_ref,
        )

    def run_recovery_switch(
        self,
        *,
        grant: Grant,
        request: AuthorizationRequest,
        round_id: str,
        gen_id: str,
        source_active: str,
        target_active: str,
        marker_head: int,
    ) -> FlowResult:
        if self.recovery_switch is None:
            raise ConsumptionError("recovery_switch_required")
        mode, consumer_id = _select_consumer(grant, self.consumer)
        _check_binding(grant, request, mode)
        try:
            switch = self.recovery_switch.commit_active(
                round_id=round_id,
                gen_id=gen_id,
                source_active=source_active,
                target_active=target_active,
            )
        except BaseException:
            return FlowResult(state="HALTED", reason_code="switch_commit_uncertain")
        if type(switch) is not SwitchReceipt:
            return FlowResult(state="HALTED", reason_code="switch_commit_uncertain")
        if getattr(self.recovery_switch, "halted_after_commit", False) is True:
            return FlowResult(
                state="HALTED",
                reason_code="switch_commit_halted",
                switch=switch,
            )
        if not switch.committed or switch.uncertain:
            return FlowResult(
                state="SWITCH_UNCERTAIN" if switch.uncertain else "HALTED",
                reason_code="switch_commit_uncertain",
                switch=switch,
            )
        business = AppendEnvelope(
            op_id=f"recovery:{round_id}:{gen_id}",
            actor=request.executor or "integration",
            event_type="recovery.switch.consumed",
            event_class="synthetic",
            device=self.appender.writer_id,
            stream="recovery",
            time=_CREATED_AT,
            content_type="json",
            content=canonical_json_bytes(
                {
                    "round_id": round_id,
                    "gen_id": gen_id,
                    "source_active": source_active,
                    "target_active": target_active,
                    "marker_head": marker_head,
                }
            ),
        )
        intent = self._intent(
            grant=grant,
            request=request,
            mode=mode,
            consumer_id=consumer_id,
            flow=ConsumptionFlow.RECOVERY_SWITCH,
            business=business,
            source_active=source_active,
            target_active=target_active,
            marker_head=marker_head,
        )
        self.control_store.append_intent(intent)
        try:
            raw_result = _consume(grant, request, mode, self.consumer)
            result = _validate_result(raw_result, grant, request, mode)
        except BaseException:
            return FlowResult(
                state="HALTED",
                reason_code="switch_consume_uncertain",
                intent=intent,
                switch=switch,
            )
        if result.status == "CONSUMED" and result.consumed is True:
            return FlowResult(
                state="SWITCH_CONSUMED",
                reason_code="switch_consume_committed",
                intent=intent,
                switch=switch,
            )
        if result.status == "REJECTED" and result.consumed is False:
            return FlowResult(
                state="HALTED",
                reason_code="switch_consume_rejected",
                intent=intent,
                switch=switch,
            )
        return FlowResult(
            state="HALTED",
            reason_code="switch_consume_uncertain",
            intent=intent,
            switch=switch,
        )


__all__ = ["ConsumptionCoordinator"]

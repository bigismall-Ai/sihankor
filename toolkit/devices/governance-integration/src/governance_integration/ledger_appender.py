"""Fail-closed adapter from Team B append calls to the Team A ledger.

The public ``append`` shape is the CCR 2.3 surface.  Full ``AppendEnvelope``
mapping remains available only as an internal helper for callers that already
hold a validated envelope.  Every write must run inside the adapter's real
``transaction()`` context; a missing transaction is never replaced with an
in-memory or implicit stand-in.
"""
from __future__ import annotations

import json
import os
from contextlib import contextmanager
from dataclasses import dataclass, replace
from typing import Any, Callable, Iterator, Mapping, Sequence

from .canonical import canonical_json_bytes
from .contracts import (
    AppendEnvelope,
    AppendError,
    AppendReceipt,
    CommitUncertain,
    DeviceEventRef,
    ParentRef,
)

LEDGER_APPENDER_ENV = "SIH_GOVERNANCE_V04_WIRING"
_TRUE_VALUES = {"1", "on"}
_MISSING = object()
_EVENT_CLASSES = {"production", "synthetic", "quarantine"}


@dataclass(frozen=True)
class LedgerAppendReceipt(AppendReceipt):
    """CCR 2.3 receipt plus the existing Team B compatibility fields."""

    record_id: str
    event_time: str

    def __post_init__(self) -> None:
        super().__post_init__()
        if not isinstance(self.record_id, str) or not self.record_id.strip():
            raise ValueError("record_id must be a non-empty string")
        if not isinstance(self.event_time, str) or not self.event_time.strip():
            raise ValueError("event_time must be a non-empty string")


def ledger_appender_enabled(environ: Mapping[str, str] | None = None) -> bool:
    """Return the shared opt-in switch; absence and unknown values are off."""

    source = os.environ if environ is None else environ
    return str(source.get(LEDGER_APPENDER_ENV, "")).strip().lower() in _TRUE_VALUES


def _failure(reason_code: str, detail: str = "", *, uncertain: bool = False) -> AppendError:
    error_type = CommitUncertain if uncertain else AppendError
    error = error_type(f"{reason_code}: {detail}" if detail else reason_code)
    error.reason_code = reason_code  # type: ignore[attr-defined]
    return error


def _positive_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 1


def _required_text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise _failure(f"invalid_{name}", f"{name} must be a non-empty string")
    return value


def _receipt_bytes(receipt: LedgerAppendReceipt) -> bytes:
    return canonical_json_bytes(
        {
            "schema_version": receipt.schema_version,
            "op_id": receipt.op_id,
            "device_id": receipt.device_id,
            "accepted": receipt.accepted,
            "state": receipt.state,
            "reason_code": receipt.reason_code,
            "created": receipt.created,
            "event_ref": receipt.event_ref.to_dict() if receipt.event_ref else None,
            "stream": receipt.stream,
            "seq": receipt.seq,
            "record_id": receipt.record_id,
            "event_time": receipt.event_time,
        }
    )


def _make_receipt(
    *,
    op_id: str,
    device_id: str,
    accepted: bool,
    state: str,
    reason_code: str,
    created: bool,
    event_ref: DeviceEventRef | None = None,
    stream: str | None = None,
    seq: int | None = None,
    record_id: str | None = None,
    event_time: str | None = None,
) -> LedgerAppendReceipt:
    if accepted and (record_id is None or event_time is None):
        raise _failure("core_result_invalid", "accepted receipt lacks record_id/event_time")
    receipt = LedgerAppendReceipt(
        schema_version="append-receipt/v1",
        op_id=op_id,
        device_id=device_id,
        accepted=accepted,
        state=state,
        reason_code=reason_code,
        created=created,
        event_ref=event_ref,
        stream=stream,
        seq=seq,
        record_id=record_id or op_id,
        event_time=event_time or "",
        first_receipt_bytes=b"",
    )
    return replace(receipt, first_receipt_bytes=_receipt_bytes(receipt))


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"non-finite JSON number: {value}")


def _decode_envelope_content(envelope: AppendEnvelope) -> Any:
    """Map exact envelope bytes to the core's bytes/text/JSON content model."""

    if envelope.content_type == "bytes":
        return envelope.content
    try:
        text = envelope.content.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise _failure("invalid_content_encoding", "content is not UTF-8") from exc
    if envelope.content_type == "text":
        return text
    try:
        value = json.loads(text, parse_constant=_reject_json_constant)
    except (json.JSONDecodeError, ValueError) as exc:
        raise _failure("invalid_json_content", str(exc)) from exc
    try:
        encoded = json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError, UnicodeEncodeError) as exc:
        raise _failure("invalid_json_content", str(exc)) from exc
    if encoded != envelope.content:
        raise _failure(
            "non_canonical_json_content",
            "JSON content must use the core's sorted compact encoding",
        )
    return value


def _encode_content(value: Any, content_type: str) -> bytes:
    if content_type == "bytes":
        if not isinstance(value, bytes):
            raise _failure("core_content_mismatch", "bytes content is not bytes")
        return value
    if content_type == "text":
        if not isinstance(value, str):
            raise _failure("core_content_mismatch", "text content is not text")
        return value.encode("utf-8")
    if content_type == "json":
        try:
            return json.dumps(
                value,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            ).encode("utf-8")
        except (TypeError, ValueError, UnicodeEncodeError) as exc:
            raise _failure("core_content_mismatch", str(exc)) from exc
    raise _failure("core_content_type_mismatch", content_type)


def _payload_content_type(payload: object) -> str:
    if isinstance(payload, bytes):
        return "bytes"
    if isinstance(payload, str):
        return "text"
    return "json"


def _request_parents(envelope: AppendEnvelope) -> tuple[str, ...]:
    refs: list[str] = []
    for parent in envelope.parents:
        if parent.device_id != envelope.device:
            raise _failure(
                "cross_device_parent",
                f"{parent.device_id}:{parent.local_seq} is not on {envelope.device}",
            )
        refs.append(f"{parent.stream}:{parent.seq}")
    return tuple(refs)


def _public_parents(parents: object, *, device: str) -> tuple[str, ...]:
    if not isinstance(parents, (tuple, list)):
        raise _failure("invalid_parents", "parents must be a tuple or list")
    refs: list[str] = []
    for parent in parents:
        if type(parent) is ParentRef:
            if parent.device_id != device:
                raise _failure(
                    "cross_device_parent",
                    f"{parent.device_id}:{parent.local_seq} is not on {device}",
                )
            refs.append(f"{parent.stream}:{parent.seq}")
            continue
        if not isinstance(parent, str):
            raise _failure("invalid_parents", "parent must be ParentRef or stream:seq")
        stream, separator, seq_text = parent.rpartition(":")
        if not separator or not stream.strip() or not seq_text.isdigit():
            raise _failure("invalid_parents", "parent must be stream:seq")
        seq = int(seq_text)
        if seq < 1:
            raise _failure("invalid_parents", "parent seq must be positive")
        refs.append(f"{stream}:{seq}")
    if len(set(refs)) != len(refs):
        raise _failure("invalid_parents", "parents must be unique")
    return tuple(refs)


def _field(value: object, name: str) -> object:
    if isinstance(value, Mapping):
        return value.get(name, _MISSING)
    return getattr(value, name, _MISSING)


def _core_parent_ref(value: object, *, device_id: str) -> str:
    if isinstance(value, str):
        return value
    parent_device = _field(value, "device_id")
    if parent_device is not _MISSING and parent_device is not None and parent_device != device_id:
        raise _failure(
            "core_parent_mismatch",
            f"core returned parent from device {parent_device!r}",
            uncertain=True,
        )
    stream = _field(value, "stream")
    seq = _field(value, "seq")
    if not isinstance(stream, str) or not stream or not _positive_int(seq):
        raise _failure("core_parent_mismatch", "invalid core parent reference", uncertain=True)
    return f"{stream}:{seq}"


def _coerce_device_ref(value: object, *, device_id: str) -> DeviceEventRef:
    local_device = _field(value, "device_id")
    local_seq = _field(value, "local_seq")
    if local_device != device_id or not _positive_int(local_seq):
        raise _failure("core_local_seq_required", "core returned no stable local_seq")
    return DeviceEventRef(device_id=device_id, local_seq=local_seq)


class LedgerEventAppender:
    """Adapt a Team A ledger to the CCR 2.3 ``LedgerEventAppender`` surface."""

    def __init__(
        self,
        ledger: object | None = None,
        *,
        request_type: Callable[..., Any] | None = None,
        core: object | None = None,
    ) -> None:
        if ledger is None:
            ledger = core
        elif core is not None:
            raise _failure("invalid_core", "pass ledger or core, not both")
        if ledger is None:
            raise _failure("ledger_required")
        if not callable(request_type):
            raise _failure(
                "core_request_type_required",
                "the composition root must inject the core AppendRequest constructor",
            )
        if not callable(getattr(ledger, "append", None)):
            raise _failure("core_append_required")
        if not callable(getattr(ledger, "transaction", None)):
            raise _failure("transaction_required")
        writer_id = getattr(ledger, "writer_id", None)
        if not isinstance(writer_id, str) or not writer_id.strip():
            raise _failure("core_writer_id_required")
        self._ledger = ledger
        self._request_type = request_type
        self.writer_id = writer_id
        self._transaction_depth = 0

    def _require_transaction(self) -> None:
        if self._transaction_depth < 1:
            raise _failure("transaction_required", "append must run inside transaction()")

    def _verify_request(self, request: object, expected: Mapping[str, object]) -> None:
        if getattr(request, "event_type", _MISSING) != expected["event_type"]:
            raise _failure(
                "core_event_type_required",
                "AppendRequest did not retain event_type",
            )
        for name, value in expected.items():
            if getattr(request, name, _MISSING) != value:
                raise _failure(
                    "core_request_field_mismatch",
                    f"AppendRequest did not retain {name}",
                )

    def to_append_request(self, envelope: AppendEnvelope) -> Any:
        """Translate one envelope without guessing absent core fields."""

        if type(envelope) is not AppendEnvelope:
            raise _failure("invalid_envelope_type")
        if envelope.device != self.writer_id:
            raise _failure("device_mismatch", envelope.device)
        parents = _request_parents(envelope)
        content = _decode_envelope_content(envelope)
        request_type = self._request_type
        try:
            request = request_type(
                op_id=envelope.op_id,
                actor=envelope.actor,
                content=content,
                device=envelope.device,
                stream=envelope.stream,
                object_key=envelope.object_key,
                expected_version=envelope.expected_version,
                parents=parents,
                event_class=envelope.event_class,
                time=envelope.time,
                state=envelope.state,
                external=envelope.external,
                auth_ref=envelope.auth_ref,
                event_type=envelope.event_type,
            )
        except TypeError as exc:
            raise _failure("core_event_type_required", str(exc)) from exc
        except (ValueError, TypeError) as exc:
            raise _failure("invalid_request", str(exc)) from exc

        self._verify_request(
            request,
            {
                "op_id": envelope.op_id,
                "actor": envelope.actor,
                "content": content,
                "device": envelope.device,
                "stream": envelope.stream,
                "object_key": envelope.object_key,
                "expected_version": envelope.expected_version,
                "parents": parents,
                "event_class": envelope.event_class,
                "time": envelope.time,
                "state": envelope.state,
                "external": envelope.external,
                "auth_ref": envelope.auth_ref,
                "event_type": envelope.event_type,
            },
        )
        return request

    def _public_request(
        self,
        *,
        event_type: str,
        payload: Any,
        op_id: str,
        actor: str,
        auth_ref: str | None,
        event_class: str,
        stream: str,
        parents: object,
        device: str,
    ) -> tuple[Any, dict[str, object], str]:
        event_type = _required_text(event_type, "event_type")
        op_id = _required_text(op_id, "op_id")
        actor = _required_text(actor, "actor")
        stream = _required_text(stream, "stream")
        device = _required_text(device, "device")
        if device != self.writer_id:
            raise _failure("device_mismatch", device)
        if not isinstance(event_class, str) or event_class not in _EVENT_CLASSES:
            raise _failure("invalid_event_class", str(event_class))
        if event_class == "production":
            if not isinstance(auth_ref, str) or not auth_ref.strip():
                raise _failure("auth_ref_required", "production append requires auth_ref")
        elif auth_ref is not None:
            raise _failure("invalid_auth_ref", "non-production append requires auth_ref=null")

        normalized_parents = _public_parents(parents, device=device)
        content_type = _payload_content_type(payload)
        try:
            _encode_content(payload, content_type)
        except AppendError as exc:
            raise _failure("invalid_payload", str(exc)) from exc

        try:
            request = self._request_type(
                op_id=op_id,
                actor=actor,
                content=payload,
                device=device,
                stream=stream,
                object_key=None,
                expected_version=None,
                parents=normalized_parents,
                event_class=event_class,
                time=None,
                state="COMMITTED",
                external=False,
                auth_ref=auth_ref,
                event_type=event_type,
            )
        except TypeError as exc:
            raise _failure("core_event_type_required", str(exc)) from exc
        except (ValueError, TypeError) as exc:
            raise _failure("invalid_request", str(exc)) from exc

        expected = {
            "op_id": op_id,
            "actor": actor,
            "content": payload,
            "device": device,
            "stream": stream,
            "object_key": None,
            "expected_version": None,
            "parents": normalized_parents,
            "event_class": event_class,
            "time": None,
            "state": "COMMITTED",
            "external": False,
            "auth_ref": auth_ref,
            "event_type": event_type,
        }
        self._verify_request(request, expected)
        return request, expected, content_type

    def _append_request(
        self,
        request: object,
        *,
        expected: Mapping[str, object],
        content_type: str,
    ) -> LedgerAppendReceipt:
        self._require_transaction()
        result = self._ledger.append(request)
        event = getattr(result, "event", _MISSING)
        state = getattr(result, "state", _MISSING)
        reason_code = getattr(result, "reason_code", _MISSING)
        created = getattr(result, "created", _MISSING)

        if not isinstance(reason_code, str) or not reason_code:
            raise _failure("core_result_invalid", "missing reason_code", uncertain=True)
        if state == "REJECTED":
            raise _failure(reason_code)
        if state == "UNKNOWN":
            raise _failure(reason_code, uncertain=True)
        if event is None or event is _MISSING:
            raise _failure(
                "core_result_invalid",
                "successful result has no event",
                uncertain=True,
            )
        if not isinstance(created, bool):
            raise _failure("core_result_invalid", "created is not a bool", uncertain=True)
        if state != "COMMITTED":
            raise _failure("core_state_not_committed", str(state))
        if created:
            if reason_code != "ok":
                raise _failure(
                    "core_result_invalid",
                    f"created result reason_code is {reason_code!r}",
                    uncertain=True,
                )
        elif reason_code != "idempotent_replay":
            raise _failure(
                "core_result_invalid",
                f"replay result reason_code is {reason_code!r}",
                uncertain=True,
            )

        for name in (
            "op_id",
            "actor",
            "device",
            "stream",
            "event_type",
            "event_class",
            "object_key",
            "expected_version",
            "state",
            "external",
            "auth_ref",
        ):
            if _field(event, name) != expected[name]:
                raise _failure(
                    f"core_{name}_mismatch",
                    f"core event {name} does not match the request",
                    uncertain=True,
                )
        if _field(event, "state") != "COMMITTED":
            raise _failure("core_state_mismatch", "event is not COMMITTED", uncertain=True)

        local_seq = _field(event, "local_seq")
        if not _positive_int(local_seq):
            raise _failure("core_local_seq_required", uncertain=True)
        seq = _field(event, "seq")
        if not _positive_int(seq):
            raise _failure("core_seq_required", uncertain=True)
        event_time = _field(event, "time")
        if not isinstance(event_time, str) or not event_time.strip():
            raise _failure("core_event_time_required", uncertain=True)

        event_content_type = _field(event, "content_type")
        if event_content_type != content_type:
            raise _failure(
                "core_content_type_required"
                if event_content_type is _MISSING
                else "core_content_type_mismatch",
                uncertain=True,
            )
        content = _field(event, "content")
        if content is _MISSING or _encode_content(content, content_type) != _encode_content(
            expected["content"], content_type
        ):
            raise _failure("core_content_mismatch", uncertain=True)

        core_parents = _field(event, "parents")
        if not isinstance(core_parents, (tuple, list)):
            raise _failure("core_parent_mismatch", "parents are not a sequence", uncertain=True)
        normalized_parents = tuple(
            _core_parent_ref(parent, device_id=str(expected["device"]))
            for parent in core_parents
        )
        if normalized_parents != expected["parents"]:
            raise _failure("core_parent_mismatch", uncertain=True)

        event_ref = DeviceEventRef(device_id=str(expected["device"]), local_seq=local_seq)
        return _make_receipt(
            op_id=str(expected["op_id"]),
            device_id=str(expected["device"]),
            accepted=True,
            state="COMMITTED",
            reason_code=reason_code,
            created=created,
            event_ref=event_ref,
            stream=str(expected["stream"]),
            seq=seq,
            record_id=str(expected["op_id"]),
            event_time=event_time,
        )

    def append(
        self,
        event_type: str,
        payload: Any,
        *,
        op_id: str,
        actor: str,
        auth_ref: str | None,
        event_class: str,
        stream: str,
        parents: Sequence[Any],
        device: str,
    ) -> LedgerAppendReceipt:
        """Append one CCR 2.3 event inside a real adapter transaction."""

        self._require_transaction()
        request, expected, content_type = self._public_request(
            event_type=event_type,
            payload=payload,
            op_id=op_id,
            actor=actor,
            auth_ref=auth_ref,
            event_class=event_class,
            stream=stream,
            parents=parents,
            device=device,
        )
        return self._append_request(request, expected=expected, content_type=content_type)

    def _append_envelope(self, envelope: AppendEnvelope) -> LedgerAppendReceipt:
        """Internal full-envelope entry used by existing Team B coordinators."""

        self._require_transaction()
        request = self.to_append_request(envelope)
        expected = {
            "op_id": envelope.op_id,
            "actor": envelope.actor,
            "content": _decode_envelope_content(envelope),
            "device": envelope.device,
            "stream": envelope.stream,
            "object_key": envelope.object_key,
            "expected_version": envelope.expected_version,
            "parents": _request_parents(envelope),
            "event_class": envelope.event_class,
            "state": envelope.state,
            "external": envelope.external,
            "auth_ref": envelope.auth_ref,
            "event_type": envelope.event_type,
        }
        return self._append_request(
            request,
            expected=expected,
            content_type=envelope.content_type,
        )

    def preview_next_ref(self, stream: str, *, offset: int = 0) -> DeviceEventRef:
        """Preview a stable device-local ref without reserving or writing it."""

        if not isinstance(stream, str) or not stream.strip():
            raise _failure("invalid_stream")
        if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
            raise _failure("invalid_offset")
        preview = getattr(self._ledger, "preview_next_ref", None)
        if not callable(preview):
            raise _failure("core_preview_next_ref_required")
        return _coerce_device_ref(
            preview(stream, offset=offset),
            device_id=self.writer_id,
        )

    @contextmanager
    def transaction(self) -> Iterator[Any]:
        """Return the core's real transaction context, never an in-memory fake."""

        transaction = getattr(self._ledger, "transaction", None)
        if not callable(transaction):
            raise _failure("transaction_required")
        manager = transaction()
        if not callable(getattr(manager, "__enter__", None)) or not callable(
            getattr(manager, "__exit__", None)
        ):
            raise _failure("transaction_required", "core transaction is not a context manager")
        with manager as value:
            self._transaction_depth += 1
            try:
                yield value
            finally:
                self._transaction_depth -= 1


def build_ledger_event_appender(
    ledger: object | None,
    *,
    enabled: bool | None = None,
    environ: Mapping[str, str] | None = None,
    request_type: Callable[..., Any] | None = None,
) -> LedgerEventAppender | None:
    """Build the adapter only when the shared switch is explicitly on."""

    selected = ledger_appender_enabled(environ) if enabled is None else enabled
    if not isinstance(selected, bool):
        raise _failure("invalid_switch", "enabled must be a bool")
    if not selected:
        return None
    return LedgerEventAppender(ledger, request_type=request_type)


__all__ = [
    "LEDGER_APPENDER_ENV",
    "LedgerAppendReceipt",
    "LedgerEventAppender",
    "build_ledger_event_appender",
    "ledger_appender_enabled",
]

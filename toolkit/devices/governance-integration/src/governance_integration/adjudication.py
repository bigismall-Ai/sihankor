"""Neutral adjudication append envelope and Team B I2 receipt adapter.

The envelope contains only ledger-facing fields.  I2 record/quorum objects are
converted to plain JSON-compatible mappings at this boundary; Team A never needs
to import or understand I2 types.  A quorum verdict that is not valid is never
converted into an append request, so a non-ALLOW outcome cannot manufacture a
production authorization reference or a committed receipt.
"""
from __future__ import annotations

import copy
import math
from dataclasses import dataclass
from enum import Enum
from typing import Any, Mapping, Sequence

from .canonical import canonical_json_bytes
from .contracts import ContractError

ADJUDICATION_APPEND_EVENT_TYPE = "adjudication.append"
_EVENT_CLASSES = {"production", "synthetic", "quarantine"}
_REQUEST_REQUIRED = {"op_id", "actor", "auth_ref", "event_class", "content"}
_REQUEST_OPTIONAL = {"stream", "parents"}
_CONTENT_FIELDS = {"record", "verdict"}
_RECORD_FIELDS = {
    "schema_version",
    "adjudication_id",
    "round_id",
    "finding_state",
    "conflicts",
    "chosen_evidence_ref",
    "reason",
    "evidence_refs",
    "coordinator_human_id",
    "device_votes",
    "human_votes",
    "decision_slot",
    "supersedes_adjudication_id",
}
_VERDICT_FIELDS = {
    "valid",
    "reason",
    "required_device_votes",
    "actual_device_votes",
    "required_human_votes",
    "actual_human_votes",
}


class AdjudicationError(ContractError):
    """A neutral adjudication envelope or conversion failed closed."""

    def __init__(self, reason_code: str, detail: str = "") -> None:
        self.reason_code = reason_code
        super().__init__(f"{reason_code}: {detail}" if detail else reason_code)


def _failure(reason_code: str, detail: str = "") -> AdjudicationError:
    return AdjudicationError(reason_code, detail)


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise _failure(f"invalid_{name}", f"{name} must be a non-empty string")
    return value


def _integer(value: object, name: str, *, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise _failure(f"invalid_{name}", f"{name} must be an integer >= {minimum}")
    return value


def _enum_text(value: object, name: str) -> str:
    if isinstance(value, Enum):
        value = value.value
    return _text(value, name)


def _plain_json(value: object, name: str) -> Any:
    """Copy JSON data while rejecting non-finite numbers and non-string keys."""

    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise _failure(f"invalid_{name}", "non-finite numbers are forbidden")
        return value
    if isinstance(value, Mapping):
        result: dict[str, Any] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise _failure(f"invalid_{name}", "object keys must be strings")
            result[key] = _plain_json(item, name)
        return result
    if isinstance(value, (list, tuple)):
        return [_plain_json(item, name) for item in value]
    raise _failure(f"invalid_{name}", "content must be JSON-compatible")


def _closed_mapping(value: object, expected: set[str], name: str) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise _failure(f"invalid_{name}", f"{name} must be an object")
    keys = set(value)
    missing = expected - keys
    unknown = keys - expected
    if missing:
        raise _failure(f"missing_{name}_field", f"missing fields: {sorted(missing)}")
    if unknown:
        raise _failure(f"unknown_{name}_field", f"unknown fields: {sorted(unknown)}")
    return {key: _plain_json(value[key], name) for key in sorted(expected)}


def _validate_content(content: object) -> dict[str, Any]:
    value = _closed_mapping(content, _CONTENT_FIELDS, "content")
    _closed_mapping(value["record"], _RECORD_FIELDS, "record")
    _closed_mapping(value["verdict"], _VERDICT_FIELDS, "verdict")
    return value


def _parents(value: object) -> tuple[str, ...]:
    if not isinstance(value, (tuple, list)):
        raise _failure("invalid_parents", "parents must be a tuple or list")
    normalized: list[str] = []
    for parent in value:
        if not isinstance(parent, str):
            raise _failure("invalid_parents", "parent must be stream:seq")
        stream, separator, seq_text = parent.rpartition(":")
        if not separator or not stream.strip() or not seq_text.isdigit():
            raise _failure("invalid_parents", "parent must be stream:seq")
        seq = int(seq_text)
        if seq < 1:
            raise _failure("invalid_parents", "parent seq must be positive")
        normalized.append(f"{stream}:{seq}")
    if len(set(normalized)) != len(normalized):
        raise _failure("invalid_parents", "parents must be unique")
    return tuple(normalized)


def _append_metadata(
    *,
    auth_ref: object,
    event_class: object,
    stream: object,
    parents: object,
) -> tuple[str | None, str, str | None, tuple[str, ...]]:
    if not isinstance(event_class, str) or event_class not in _EVENT_CLASSES:
        raise _failure("invalid_event_class", str(event_class))
    if event_class == "production":
        selected_auth_ref = _text(auth_ref, "auth_ref")
    elif auth_ref is not None:
        raise _failure("invalid_auth_ref", "non-production append requires auth_ref=null")
    else:
        selected_auth_ref = None
    selected_stream = None if stream is None else _text(stream, "stream")
    return selected_auth_ref, event_class, selected_stream, _parents(parents)


@dataclass(frozen=True, kw_only=True)
class AdjudicationAppendRequest:
    """CCR 2.3 neutral envelope with a closed top-level field set."""

    op_id: str
    actor: str
    auth_ref: str | None
    event_class: str
    content: Mapping[str, Any]
    stream: str | None = None
    parents: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "op_id", _text(self.op_id, "op_id"))
        object.__setattr__(self, "actor", _text(self.actor, "actor"))
        auth_ref, event_class, stream, parents = _append_metadata(
            auth_ref=self.auth_ref,
            event_class=self.event_class,
            stream=self.stream,
            parents=self.parents,
        )
        object.__setattr__(self, "auth_ref", auth_ref)
        object.__setattr__(self, "event_class", event_class)
        object.__setattr__(self, "stream", stream)
        object.__setattr__(self, "parents", parents)
        object.__setattr__(self, "content", _validate_content(self.content))

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "AdjudicationAppendRequest":
        if not isinstance(value, Mapping):
            raise _failure("invalid_request", "request must be an object")
        keys = set(value)
        missing = _REQUEST_REQUIRED - keys
        unknown = keys - _REQUEST_REQUIRED - _REQUEST_OPTIONAL
        if missing:
            raise _failure("missing_request_field", f"missing fields: {sorted(missing)}")
        if unknown:
            raise _failure("unknown_request_field", f"unknown fields: {sorted(unknown)}")
        return cls(
            op_id=value["op_id"],
            actor=value["actor"],
            auth_ref=value["auth_ref"],
            event_class=value["event_class"],
            content=value["content"],
            stream=value.get("stream"),
            parents=value.get("parents", ()),
        )

    def to_mapping(self) -> dict[str, Any]:
        return {
            "op_id": self.op_id,
            "actor": self.actor,
            "auth_ref": self.auth_ref,
            "event_class": self.event_class,
            "content": copy.deepcopy(dict(self.content)),
            "stream": self.stream,
            "parents": list(self.parents),
        }

    @property
    def canonical_bytes(self) -> bytes:
        return canonical_json_bytes(self.to_mapping())


def _object_fields(value: object, expected: set[str], name: str) -> None:
    if not hasattr(value, "__dict__") or set(vars(value)) != expected:
        raise _failure(f"invalid_{name}", f"{name} has an invalid field set")


def _event_ref_mapping(value: object) -> dict[str, object]:
    _object_fields(value, {"stream", "seq"}, "event_ref")
    return {
        "stream": _text(getattr(value, "stream"), "event_ref.stream"),
        "seq": _integer(getattr(value, "seq"), "event_ref.seq", minimum=1),
    }


def _conflict_mapping(value: object) -> dict[str, object]:
    _object_fields(value, {"evidence_ref", "event_ref", "package_ref"}, "conflict")
    return {
        "evidence_ref": _text(getattr(value, "evidence_ref"), "conflict.evidence_ref"),
        "event_ref": _event_ref_mapping(getattr(value, "event_ref")),
        "package_ref": _text(getattr(value, "package_ref"), "conflict.package_ref"),
    }


def _device_vote_mapping(value: object) -> dict[str, object]:
    _object_fields(
        value,
        {"device_id", "chosen_evidence_ref", "evidence_ref"},
        "device_vote",
    )
    return {
        "device_id": _text(getattr(value, "device_id"), "device_vote.device_id"),
        "chosen_evidence_ref": _text(
            getattr(value, "chosen_evidence_ref"), "device_vote.chosen_evidence_ref"
        ),
        "evidence_ref": _text(getattr(value, "evidence_ref"), "device_vote.evidence_ref"),
    }


def _human_vote_mapping(value: object) -> dict[str, object]:
    _object_fields(
        value,
        {"human_id", "chosen_evidence_ref", "evidence_ref"},
        "human_vote",
    )
    return {
        "human_id": _text(getattr(value, "human_id"), "human_vote.human_id"),
        "chosen_evidence_ref": _text(
            getattr(value, "chosen_evidence_ref"), "human_vote.chosen_evidence_ref"
        ),
        "evidence_ref": _text(getattr(value, "evidence_ref"), "human_vote.evidence_ref"),
    }


def _decision_slot_mapping(value: object) -> dict[str, object] | None:
    if value is None:
        return None
    _object_fields(value, {"entity_kind", "entity_id", "slot_name"}, "decision_slot")
    return {
        "entity_kind": _text(getattr(value, "entity_kind"), "decision_slot.entity_kind"),
        "entity_id": _text(getattr(value, "entity_id"), "decision_slot.entity_id"),
        "slot_name": _text(getattr(value, "slot_name"), "decision_slot.slot_name"),
    }


def _record_mapping(record: object) -> dict[str, object]:
    _object_fields(record, _RECORD_FIELDS, "record")
    conflicts = getattr(record, "conflicts")
    device_votes = getattr(record, "device_votes")
    human_votes = getattr(record, "human_votes")
    evidence_refs = getattr(record, "evidence_refs")
    for name, values in (
        ("conflicts", conflicts),
        ("device_votes", device_votes),
        ("human_votes", human_votes),
        ("evidence_refs", evidence_refs),
    ):
        if not isinstance(values, tuple):
            raise _failure(f"invalid_record_{name}", f"{name} must be a tuple")
    supersedes = getattr(record, "supersedes_adjudication_id")
    return {
        "schema_version": _text(getattr(record, "schema_version"), "record.schema_version"),
        "adjudication_id": _text(
            getattr(record, "adjudication_id"), "record.adjudication_id"
        ),
        "round_id": _integer(getattr(record, "round_id"), "record.round_id", minimum=1),
        "finding_state": _enum_text(
            getattr(record, "finding_state"), "record.finding_state"
        ),
        "conflicts": [_conflict_mapping(item) for item in conflicts],
        "chosen_evidence_ref": _text(
            getattr(record, "chosen_evidence_ref"), "record.chosen_evidence_ref"
        ),
        "reason": _text(getattr(record, "reason"), "record.reason"),
        "evidence_refs": [_text(item, "record.evidence_refs") for item in evidence_refs],
        "coordinator_human_id": _text(
            getattr(record, "coordinator_human_id"), "record.coordinator_human_id"
        ),
        "device_votes": [_device_vote_mapping(item) for item in device_votes],
        "human_votes": [_human_vote_mapping(item) for item in human_votes],
        "decision_slot": _decision_slot_mapping(getattr(record, "decision_slot")),
        "supersedes_adjudication_id": (
            None if supersedes is None else _text(supersedes, "record.supersedes_adjudication_id")
        ),
    }


def _validate_verdict(verdict: object) -> None:
    _object_fields(verdict, _VERDICT_FIELDS, "verdict")
    if not isinstance(getattr(verdict, "valid"), bool):
        raise _failure("invalid_verdict_valid", "valid must be a bool")
    if not isinstance(getattr(verdict, "reason"), str):
        raise _failure("invalid_verdict_reason", "reason must be a string")
    for name in (
        "required_device_votes",
        "actual_device_votes",
        "required_human_votes",
        "actual_human_votes",
    ):
        _integer(getattr(verdict, name), f"verdict.{name}")
    if getattr(verdict, "valid"):
        if getattr(verdict, "actual_device_votes") < getattr(
            verdict, "required_device_votes"
        ) or getattr(verdict, "actual_human_votes") < getattr(
            verdict, "required_human_votes"
        ):
            raise _failure("quorum_counts_not_met", "valid verdict lacks required votes")


def _verdict_mapping(verdict: object) -> dict[str, object]:
    _validate_verdict(verdict)
    return {
        "valid": getattr(verdict, "valid"),
        "reason": getattr(verdict, "reason"),
        "required_device_votes": getattr(verdict, "required_device_votes"),
        "actual_device_votes": getattr(verdict, "actual_device_votes"),
        "required_human_votes": getattr(verdict, "required_human_votes"),
        "actual_human_votes": getattr(verdict, "actual_human_votes"),
    }


def adjudication_request_from_verdict(
    record: object,
    verdict: object,
    *,
    op_id: str | None = None,
    actor: str | None = None,
    auth_ref: str | None,
    event_class: str,
    stream: str | None = None,
    parents: Sequence[str] = (),
) -> AdjudicationAppendRequest:
    """Convert one valid I2 quorum verdict into the neutral ledger envelope."""

    _validate_verdict(verdict)
    if getattr(verdict, "valid") is not True:
        raise _failure("quorum_not_valid", "non-ALLOW verdict cannot become an append request")
    record_data = _record_mapping(record)
    selected_op_id = op_id if op_id is not None else f"adjudication:{record_data['adjudication_id']}"
    selected_actor = actor if actor is not None else str(record_data["coordinator_human_id"])
    return AdjudicationAppendRequest(
        op_id=selected_op_id,
        actor=selected_actor,
        auth_ref=auth_ref,
        event_class=event_class,
        content={"record": record_data, "verdict": _verdict_mapping(verdict)},
        stream=stream,
        parents=tuple(parents),
    )


class AdjudicationLedgerSink:
    """Map I2 ``AdjudicationSink.append(record, verdict)`` through CCR 2.3."""

    def __init__(
        self,
        appender: object,
        *,
        stream: str,
        auth_ref: str | None = None,
        event_class: str = "synthetic",
        parents: Sequence[str] = (),
        event_type: str = ADJUDICATION_APPEND_EVENT_TYPE,
        receipt_type: object | None = None,
    ) -> None:
        if not callable(getattr(appender, "append", None)) or not callable(
            getattr(appender, "transaction", None)
        ):
            raise _failure("invalid_appender", "appender must provide append/transaction")
        if not callable(receipt_type):
            raise _failure(
                "receipt_type_required",
                "the composition root must inject the I2 AdjudicationReceipt constructor",
            )
        writer_id = getattr(appender, "writer_id", None)
        _text(writer_id, "appender.writer_id")
        # Validate configuration once, without importing or constructing I2 types.
        selected_auth_ref, selected_class, selected_stream, selected_parents = _append_metadata(
            auth_ref=auth_ref,
            event_class=event_class,
            stream=stream,
            parents=tuple(parents),
        )
        if selected_stream is None:
            raise _failure("invalid_stream", "sink requires an explicit stream")
        self.appender = appender
        self.writer_id = writer_id
        self.stream = selected_stream
        self.auth_ref = selected_auth_ref
        self.event_class = selected_class
        self.parents = selected_parents
        self.event_type = _text(event_type, "event_type")
        self.receipt_type = receipt_type

    def append(self, record: object, verdict: object) -> object:
        """Return an injected I2 receipt; invalid quorum is rejected without any write."""

        # Structural validation is the Protocol boundary: this module does not
        # import I2 (and therefore does not create an unauthorized package edge).
        _record_mapping(record)
        _validate_verdict(verdict)
        if verdict.valid is not True:
            return self.receipt_type(
                accepted=False,
                adjudication_ref=None,
                reason=verdict.reason or "quorum_not_valid",
                verdict=verdict,
            )

        request = adjudication_request_from_verdict(
            record,
            verdict,
            auth_ref=self.auth_ref,
            event_class=self.event_class,
            stream=self.stream,
            parents=self.parents,
        )
        with self.appender.transaction():
            receipt = self.appender.append(
                self.event_type,
                request.content,
                op_id=request.op_id,
                actor=request.actor,
                auth_ref=request.auth_ref,
                event_class=request.event_class,
                stream=request.stream,
                parents=request.parents,
                device=self.writer_id,
            )
        if (
            getattr(receipt, "accepted", None) is not True
            or not isinstance(getattr(receipt, "stream", None), str)
            or not isinstance(getattr(receipt, "seq", None), int)
            or isinstance(getattr(receipt, "seq", None), bool)
            or getattr(receipt, "seq", 0) < 1
        ):
            raise _failure("invalid_append_receipt", "appender returned no committed location")
        return self.receipt_type(
            accepted=True,
            adjudication_ref=f"{receipt.stream}:{receipt.seq}",
            reason=getattr(receipt, "reason_code", ""),
            verdict=verdict,
        )


__all__ = [
    "ADJUDICATION_APPEND_EVENT_TYPE",
    "AdjudicationAppendRequest",
    "AdjudicationError",
    "AdjudicationLedgerSink",
    "adjudication_request_from_verdict",
]

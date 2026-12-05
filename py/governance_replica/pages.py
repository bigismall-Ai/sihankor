"""Deterministic, ordinary event-page serialization.

A page is a small binary frame containing canonical JSON metadata followed by
the exact payload bytes.  There is no hashing, signing, encryption, or hidden
digest field.  The frame is deliberately simple so independent implementations
can reproduce and compare the same bytes.
"""
from __future__ import annotations

import json
import struct
from typing import Any

from governance_ledger.contracts import Event

from .contracts import EventCategory, EventRef


EVENT_PAGE_SCHEMA = "i2-event-page/v1"
EVENT_PAGE_MAGIC = b"sihankor-event-page/v1\x00"
_HEADER_LENGTH = struct.Struct(">Q")


def canonical_json_bytes(value: Any) -> bytes:
    """Return one stable UTF-8 JSON encoding for ordinary JSON values."""

    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def event_payload(event: Event) -> tuple[bytes, str]:
    """Reproduce the I1 content encoding as exact payload bytes plus its type."""

    content = event.content
    if isinstance(content, bytes):
        return content, "bytes"
    if isinstance(content, bytearray):
        return bytes(content), "bytes"
    if isinstance(content, str):
        return content.encode("utf-8"), "text"
    return canonical_json_bytes(content), "json"


def _parent_refs(event: Event) -> tuple[EventRef, ...]:
    refs: list[EventRef] = []
    for parent in event.parents:
        stream, sep, seq_text = parent.rpartition(":")
        if not sep or not stream:
            raise ValueError(f"invalid I1 parent reference: {parent!r}")
        refs.append(EventRef(stream, int(seq_text)))
    return tuple(refs)


def serialize_event_page(event: Event) -> bytes:
    """Serialize one real ``Ledger.read`` event deterministically.

    The payload is appended raw after the metadata frame, so arbitrary bytes
    (including NUL and non-UTF-8 data) remain present byte-for-byte.
    """

    if event.event_class not in {category.value for category in EventCategory}:
        raise ValueError(f"invalid I1 event class: {event.event_class!r}")
    payload, payload_type = event_payload(event)
    header = {
        "schema_version": EVENT_PAGE_SCHEMA,
        "stream": event.stream,
        "seq": event.seq,
        "op_id": event.op_id,
        "actor": event.actor,
        "device": event.device,
        "auth_ref": event.auth_ref,
        "expected_version": event.expected_version,
        "parents": [
            {"stream": ref.stream, "seq": ref.seq} for ref in _parent_refs(event)
        ],
        "event_class": event.event_class,
        "time": event.time,
        "object_key": event.object_key,
        "state": event.state,
        "external": event.external,
        "target_op_id": event.target_op_id,
        "payload_type": payload_type,
        "payload_length": len(payload),
    }
    header_bytes = canonical_json_bytes(header)
    return (
        EVENT_PAGE_MAGIC
        + _HEADER_LENGTH.pack(len(header_bytes))
        + header_bytes
        + payload
    )


def decode_event_page(page_bytes: bytes) -> dict[str, Any]:
    """Decode and mechanically validate a page produced by this module.

    Reconciliation treats pages as opaque comparison units, but exporters and
    tests use this decoder to prove that the frame is complete and carries the
    exact payload rather than a digest.
    """

    if not isinstance(page_bytes, bytes):
        raise TypeError("page_bytes must be bytes")
    minimum = len(EVENT_PAGE_MAGIC) + _HEADER_LENGTH.size
    if len(page_bytes) < minimum or not page_bytes.startswith(EVENT_PAGE_MAGIC):
        raise ValueError("invalid event-page magic or truncated frame")
    header_start = len(EVENT_PAGE_MAGIC) + _HEADER_LENGTH.size
    header_length = _HEADER_LENGTH.unpack(
        page_bytes[len(EVENT_PAGE_MAGIC):header_start]
    )[0]
    header_end = header_start + header_length
    if header_end > len(page_bytes):
        raise ValueError("truncated event-page header")
    try:
        header = json.loads(page_bytes[header_start:header_end].decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("event-page header is not valid UTF-8 JSON") from exc
    if not isinstance(header, dict):
        raise ValueError("event-page header must be an object")
    if header.get("schema_version") != EVENT_PAGE_SCHEMA:
        raise ValueError("unexpected event-page schema")
    payload = page_bytes[header_end:]
    if header.get("payload_length") != len(payload):
        raise ValueError("event-page payload length mismatch")
    return {"header": header, "payload_bytes": payload}


__all__ = [
    "EVENT_PAGE_SCHEMA",
    "EVENT_PAGE_MAGIC",
    "canonical_json_bytes",
    "decode_event_page",
    "event_payload",
    "serialize_event_page",
]

"""Deterministic, cryptography-free byte encoding helpers.

The v0.4 contracts compare exact bytes.  These helpers deliberately use only
JSON and base64; they never derive identities from content.
"""
from __future__ import annotations

import base64
import binascii
import json
from typing import Any, Iterable


class CanonicalEncodingError(ValueError):
    """Raised when a value cannot be encoded or decoded canonically."""


def canonical_json_bytes(value: Any) -> bytes:
    """Encode JSON using the v0.4 structural-JSON rules."""

    try:
        text = json.dumps(
            value,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        )
    except (TypeError, ValueError) as exc:
        raise CanonicalEncodingError(f"value is not canonical JSON: {exc}") from exc
    try:
        return text.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise CanonicalEncodingError("value contains an isolated surrogate") from exc


def canonical_base64(value: bytes) -> str:
    if not isinstance(value, bytes):
        raise CanonicalEncodingError("base64 input must be bytes")
    return base64.b64encode(value).decode("ascii")


def decode_canonical_base64(value: str) -> bytes:
    if not isinstance(value, str):
        raise CanonicalEncodingError("base64 input must be a string")
    try:
        decoded = base64.b64decode(value.encode("ascii"), validate=True)
    except (UnicodeEncodeError, binascii.Error) as exc:
        raise CanonicalEncodingError("invalid base64") from exc
    if base64.b64encode(decoded).decode("ascii") != value:
        raise CanonicalEncodingError("base64 is not canonical")
    return decoded


def _reject_duplicate_keys(pairs: Iterable[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise CanonicalEncodingError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def strict_json_object(
    raw: bytes,
    *,
    required: set[str],
    optional: set[str] | None = None,
) -> dict[str, Any]:
    """Decode one JSON object and reject duplicate, missing, or unknown keys."""

    if not isinstance(raw, bytes):
        raise CanonicalEncodingError("JSON input must be bytes")
    optional = optional or set()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise CanonicalEncodingError("JSON input is not UTF-8") from exc
    try:
        value = json.loads(text, object_pairs_hook=_reject_duplicate_keys)
    except (json.JSONDecodeError, CanonicalEncodingError) as exc:
        raise CanonicalEncodingError(f"invalid JSON object: {exc}") from exc
    if not isinstance(value, dict):
        raise CanonicalEncodingError("JSON input must be an object")
    keys = set(value)
    missing = required - keys
    unknown = keys - required - optional
    if missing:
        raise CanonicalEncodingError(f"missing JSON keys: {sorted(missing)}")
    if unknown:
        raise CanonicalEncodingError(f"unknown JSON keys: {sorted(unknown)}")
    return value

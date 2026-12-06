"""I5's reference-only boundary for I1 checkpoints.

The checkpoint itself remains exclusively in I1's append-only control ledger.
This module validates and constructs the sole object I5 may store: a schema-tagged
opaque reference.  It deliberately has no ledger or adapter imports.
"""

from __future__ import annotations

from typing import Any, Mapping

from .errors import CHECKPOINT_AUTHORITY_VIOLATION, CheckpointAuthorityViolation


CHECKPOINT_REF_SCHEMA_VERSION = "i5-checkpoint-ref/v1"

_OPAQUE_REF_FIELDS = ("copy_id", "source_id", "local_id")
_OPAQUE_REF_LIMITS = {
    "copy_id": 128,
    "source_id": 128,
    "local_id": 256,
}
_FORBIDDEN_MARKER_DETAIL_FIELDS = {
    "scope",
    "through_local_seq",
    "inventory_ref",
}


def _reject(detail: str) -> None:
    raise CheckpointAuthorityViolation(detail)


def _opaque_ref(value: object) -> dict[str, str]:
    if not isinstance(value, Mapping):
        _reject("checkpoint_ref must be an object")
    if set(value) != set(_OPAQUE_REF_FIELDS):
        _reject("checkpoint_ref must contain exactly copy_id, source_id, local_id")

    result: dict[str, str] = {}
    for field in _OPAQUE_REF_FIELDS:
        item = value[field]
        if not isinstance(item, str):
            _reject(f"checkpoint_ref.{field} must be a string")
        if not item:
            _reject(f"checkpoint_ref.{field} must not be empty")
        if len(item) > _OPAQUE_REF_LIMITS[field]:
            _reject(f"checkpoint_ref.{field} is too long")
        if any(ord(char) < 0x20 or ord(char) == 0x7F for char in item):
            _reject(f"checkpoint_ref.{field} contains a control character")
        if any(0xD800 <= ord(char) <= 0xDFFF for char in item):
            _reject(f"checkpoint_ref.{field} contains an isolated surrogate")
        result[field] = item
    return result


def validate_checkpoint_ref_object(value: object) -> dict[str, object]:
    """Return a fresh object only when it exactly matches the candidate schema."""

    if not isinstance(value, Mapping):
        _reject("I5 checkpoint reference must be an object")
    if set(value) != {"schema_version", "checkpoint_ref"}:
        _reject(
            "I5 checkpoint reference must contain exactly "
            "schema_version and checkpoint_ref"
        )
    if value["schema_version"] != CHECKPOINT_REF_SCHEMA_VERSION:
        _reject("unsupported I5 checkpoint reference schema_version")
    return {
        "schema_version": CHECKPOINT_REF_SCHEMA_VERSION,
        "checkpoint_ref": _opaque_ref(value["checkpoint_ref"]),
    }


def bind_checkpoint_ref(checkpoint_ref: Mapping[str, object]) -> dict[str, object]:
    """Bind one I1 opaque ref to ``i5-checkpoint-ref/v1`` without reading I1."""

    return {
        "schema_version": CHECKPOINT_REF_SCHEMA_VERSION,
        "checkpoint_ref": _opaque_ref(checkpoint_ref),
    }


def validate_marker_checkpoint_details(details: Mapping[str, Any]) -> None:
    """Reject checkpoint authority fields while leaving ordinary details alone."""

    for field in _FORBIDDEN_MARKER_DETAIL_FIELDS:
        if field in details:
            _reject(f"I5 marker details must not contain {field}")
    for field in details:
        if isinstance(field, str) and "checkpoint" in field.lower():
            if field != "checkpoint_ref":
                _reject(f"I5 marker details must not contain {field}")
    if "checkpoint_ref" in details:
        validate_checkpoint_ref_object(details["checkpoint_ref"])


__all__ = [
    "CHECKPOINT_AUTHORITY_VIOLATION",
    "CHECKPOINT_REF_SCHEMA_VERSION",
    "CheckpointAuthorityViolation",
    "bind_checkpoint_ref",
    "validate_checkpoint_ref_object",
    "validate_marker_checkpoint_details",
]

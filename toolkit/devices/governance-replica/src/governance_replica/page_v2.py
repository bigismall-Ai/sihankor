"""Strict, cryptography-free decoder skeleton for I2 event page v2.

The frozen native page frame is::

    b"sihankor-event-page/v2\\0"
    + uint64 big-endian header length
    + canonical UTF-8 JSON header
    + exact content bytes

This module deliberately does not export ledger events or wire production
packages.  It only decodes and validates the frozen page contract.  Package
scope, ``supersedes`` and control references are adjacent evidence: they are
validated when supplied, never smuggled into the page header as unknown fields.
``event_type`` is required persisted data and is never inferred.  DecisionSlot
semantics remain exclusively in :mod:`governance_replica.claims`; checkpoint
references keep device-database persistence scope while package/inventory
references remain single-reconcile-request references.
"""
from __future__ import annotations

import base64
import binascii
import copy
import json
import math
import re
import struct
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Mapping

from .claims import DEVICE_EVENT_REF_SCHEMA, DecisionClaimDecodeError, DeviceEventRef

# 引导（登记形·R129.1 第二步）：本包的家（设备面）进 sys.path（现布局＝py 面；目标布局＝本设备
# src 面），根一律经引导件取——**不数父目录、不猜布局**。
_PKG = Path(__file__).resolve().parent
sys.path.insert(0, str(_PKG.parent))
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）


EVENT_PAGE_V2_SCHEMA = "i2-event-page/v2"
EVENT_PAGE_SCHEMA_V2 = EVENT_PAGE_V2_SCHEMA
PROJECTED_EVENT_PAGE_V2_SCHEMA = "i2-projected-event-page/v2"
EVENT_PAGE_V2_MAGIC = b"sihankor-event-page/v2\x00"
EVENT_PAGE_MAGIC_V2 = EVENT_PAGE_V2_MAGIC
PROJECTED_EVENT_PAGE_V2_MAGIC = b"sihankor-projected-event-page/v2\x00"

SCHEMA_ID = "urn:sihankor:i2-event-page-v2"
GOLDEN_SCHEMA = "ccr-golden-vectors/v4"
EVENT_TYPE_REGISTRY_SCHEMA = "event-type-registry/v1"
GOLDEN_REF_SCOPE = "single_reconcile_request"
GOLDEN_REF_IDENTITY = "opaque_copy_source_local"
SCHEMA_FILENAME = "i2-event-page-v2.schema.json"
GOLDEN_FILENAME = "golden-vectors.json"
SCHEMA_RELATIVE_PATH = Path("schemas") / SCHEMA_FILENAME

CONTENT_TYPES = frozenset({"bytes", "text", "json"})
PRODUCTION_EVIDENCE_SCOPE = "effective_committed_projection_v1"
NATIVE_ONLY_EVIDENCE_SCOPE = "native_committed_v1"
CHECKPOINT_REF_SCOPE = "single_i1_device_database"
PACKAGE_REF_SCOPE = "single_reconcile_request"
INVENTORY_REF_SCOPE = "single_reconcile_request"

HEADER_KEYS = (
    "schema_version",
    "device_id",
    "local_seq",
    "stream",
    "seq",
    "op_id",
    "event_type",
    "actor",
    "event_class",
    "auth_ref",
    "expected_version",
    "parents",
    "time",
    "object_key",
    "state",
    "external",
    "target_op_id",
    "content_type",
    "content_length",
)
PROJECTED_HEADER_KEYS = (
    *HEADER_KEYS[:-2],
    "source_anchor",
    "resolution",
    *HEADER_KEYS[-2:],
)
PARENT_KEYS = ("device_id", "local_seq", "stream", "seq")
CONTROL_KEYS = {"control_type", "control_ref", "binding"}
OPAQUE_REF_KEYS = {"copy_id", "source_id", "local_id"}

_HEADER_LENGTH = struct.Struct(">Q")
_FORBIDDEN_KEY_PARTS = (
    "digest",
    "sha256",
    "sha_256",
    "hmac",
    "signature",
    "keyring",
    "nonce",
    "certificate",
    "cert_chain",
    "public_key",
    "private_key",
)
_FORBIDDEN_EXACT_KEYS = {"hash", "cert", "signed", "secret"}


class PageV2Error(RuntimeError):
    """Base error for the Event Page v2 decoder."""


class PageV2ContractError(PageV2Error):
    """The frozen schema or golden contract is missing or invalid."""


class PageV2DecodeError(PageV2Error):
    """A page is not a strict canonical Event Page v2 value."""


class PageV2ReferenceError(PageV2Error):
    """A parent or supersedes reference is not closed v2 evidence."""


class _SchemaViolation(ValueError):
    pass


def _reject_constant(value: str) -> None:
    raise ValueError(f"non-finite JSON number is not allowed: {value}")


def _object_without_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key!r}")
        result[key] = value
    return result


def _load_json_bytes(raw: bytes, label: str, error_type: type[PageV2Error]) -> Any:
    if not isinstance(raw, bytes):
        raise TypeError(f"{label} must be bytes")
    try:
        text = raw.decode("utf-8")
        return json.loads(
            text,
            object_pairs_hook=_object_without_duplicates,
            parse_constant=_reject_constant,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise error_type(f"{label} is not strict UTF-8 JSON: {exc}") from exc


def _ensure_json_value(value: Any, path: str = "$") -> None:
    if value is None or isinstance(value, (str, bool, int)):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise PageV2DecodeError(f"{path} contains a non-finite number")
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _ensure_json_value(item, f"{path}[{index}]")
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise PageV2DecodeError(f"{path} has a non-string object key")
            _ensure_json_value(item, f"{path}.{key}")
        return
    raise PageV2DecodeError(f"{path} is not a JSON value")


def _canonical_json_bytes(value: Any, *, sort_keys: bool = False) -> bytes:
    _ensure_json_value(value)
    try:
        return json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=sort_keys,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError, UnicodeEncodeError) as exc:
        raise PageV2DecodeError(f"value cannot be canonically encoded: {exc}") from exc


def _json_equal(left: Any, right: Any) -> bool:
    try:
        return _canonical_json_bytes(left, sort_keys=True) == _canonical_json_bytes(
            right, sort_keys=True
        )
    except PageV2DecodeError:
        return False


def _encode_base64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _decode_base64(value: str, label: str) -> bytes:
    if not isinstance(value, str):
        raise PageV2ContractError(f"{label} must be a string")
    try:
        raw = base64.b64decode(value.encode("ascii"), validate=True)
    except (UnicodeEncodeError, binascii.Error, ValueError) as exc:
        raise PageV2ContractError(f"{label} is not canonical base64: {exc}") from exc
    if _encode_base64(raw) != value:
        raise PageV2ContractError(f"{label} is not canonical base64")
    return raw


def _require_exact_keys(
    value: Mapping[str, Any], expected: set[str] | frozenset[str], label: str
) -> None:
    if not isinstance(value, dict):
        raise PageV2DecodeError(f"{label} must be an object")
    actual = set(value)
    if actual != set(expected):
        missing = sorted(set(expected) - actual)
        unknown = sorted(actual - set(expected))
        raise PageV2DecodeError(
            f"{label} keys do not match schema; missing={missing}, unknown={unknown}"
        )


def _forbidden_key(key: str) -> bool:
    normalized = key.lower().replace("-", "_")
    if normalized in _FORBIDDEN_EXACT_KEYS:
        return True
    return any(part in normalized for part in _FORBIDDEN_KEY_PARTS)


def _reject_forbidden_keys(value: Any, path: str = "$") -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise PageV2DecodeError(f"{path} has a non-string object key")
            if _forbidden_key(key):
                raise PageV2DecodeError(f"{path} has forbidden cryptographic key {key!r}")
            _reject_forbidden_keys(item, f"{path}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _reject_forbidden_keys(item, f"{path}[{index}]")


def _resolve_local_ref(root: Mapping[str, Any], ref: str) -> Mapping[str, Any]:
    if not isinstance(ref, str) or not ref.startswith("#/"):
        raise _SchemaViolation(f"only local schema refs are supported: {ref!r}")
    current: Any = root
    for part in ref[2:].split("/"):
        key = part.replace("~1", "/").replace("~0", "~")
        try:
            current = current[key]
        except (KeyError, TypeError) as exc:
            raise _SchemaViolation(f"unresolvable schema ref: {ref!r}") from exc
    if not isinstance(current, dict):
        raise _SchemaViolation(f"schema ref does not point to an object: {ref!r}")
    return current


def _matches_type(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    raise _SchemaViolation(f"unsupported schema type: {expected!r}")


def _valid_date_time(value: str) -> bool:
    if not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})",
        value,
    ):
        return False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None


def _validate_json_value(
    value: Any,
    schema: Mapping[str, Any],
    root: Mapping[str, Any],
    path: str,
) -> None:
    if "$ref" in schema:
        _validate_json_value(value, _resolve_local_ref(root, schema["$ref"]), root, path)
        return

    for candidate in schema.get("allOf", []):
        _validate_json_value(value, candidate, root, path)

    if "if" in schema:
        try:
            _validate_json_value(value, schema["if"], root, path)
        except _SchemaViolation:
            branch = schema.get("else")
        else:
            branch = schema.get("then")
        if branch is not None:
            _validate_json_value(value, branch, root, path)

    if "const" in schema and not _json_equal(value, schema["const"]):
        raise _SchemaViolation(f"{path} must equal {schema['const']!r}")
    if "enum" in schema and not any(_json_equal(value, item) for item in schema["enum"]):
        raise _SchemaViolation(f"{path} is not in the allowed enum")

    expected_type = schema.get("type")
    if expected_type is not None:
        allowed = [expected_type] if isinstance(expected_type, str) else expected_type
        if not any(_matches_type(value, item) for item in allowed):
            raise _SchemaViolation(f"{path} must have type {expected_type!r}")

    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                raise _SchemaViolation(f"{path} is missing required key {key!r}")
        properties = schema.get("properties", {})
        for key, item in value.items():
            if key in properties:
                _validate_json_value(item, properties[key], root, f"{path}.{key}")
            elif schema.get("additionalProperties") is False:
                raise _SchemaViolation(f"{path} has unknown key {key!r}")
            elif isinstance(schema.get("additionalProperties"), dict):
                _validate_json_value(
                    item, schema["additionalProperties"], root, f"{path}.{key}"
                )

    if isinstance(value, list):
        if "items" in schema:
            for index, item in enumerate(value):
                _validate_json_value(item, schema["items"], root, f"{path}[{index}]")
        if schema.get("uniqueItems"):
            seen: set[bytes] = set()
            for index, item in enumerate(value):
                encoded = _canonical_json_bytes(item, sort_keys=True)
                if encoded in seen:
                    raise _SchemaViolation(f"{path}[{index}] duplicates an earlier item")
                seen.add(encoded)

    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            raise _SchemaViolation(f"{path} is shorter than minLength")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            raise _SchemaViolation(f"{path} is longer than maxLength")
        if "pattern" in schema:
            try:
                matched = re.search(schema["pattern"], value) is not None
            except re.error as exc:
                raise _SchemaViolation(f"schema pattern is invalid: {exc}") from exc
            if not matched:
                raise _SchemaViolation(f"{path} does not match the required pattern")
        if schema.get("format") == "date-time" and not _valid_date_time(value):
            raise _SchemaViolation(f"{path} is not an RFC3339 date-time")

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            raise _SchemaViolation(f"{path} is below minimum")


def _validate_against_schema(value: Any, schema: Mapping[str, Any], label: str) -> None:
    try:
        _validate_json_value(value, schema, schema, label)
    except _SchemaViolation as exc:
        raise PageV2DecodeError(str(exc)) from exc


def _ordered_json_value(
    value: Any, schema: Mapping[str, Any], root: Mapping[str, Any]
) -> Any:
    if "$ref" in schema:
        return _ordered_json_value(value, _resolve_local_ref(root, schema["$ref"]), root)
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        order = schema.get("x-canonical-order", tuple(properties))
        ordered: dict[str, Any] = {}
        for key in order:
            if key in value:
                ordered[key] = _ordered_json_value(value[key], properties[key], root)
        if set(ordered) != set(value):
            raise PageV2DecodeError("header cannot be ordered by the frozen schema")
        return ordered
    if isinstance(value, list):
        item_schema = schema.get("items", {})
        return [_ordered_json_value(item, item_schema, root) for item in value]
    return value


def _canonical_header_bytes(header: Mapping[str, Any], schema: Mapping[str, Any]) -> bytes:
    ordered = _ordered_json_value(header, schema, schema)
    return _canonical_json_bytes(ordered)


def _validate_schema_contract(schema: Mapping[str, Any]) -> None:
    if schema.get("$id") != SCHEMA_ID:
        raise PageV2ContractError("event page schema has the wrong identity")
    if schema.get("type") != "object" or schema.get("additionalProperties") is not False:
        raise PageV2ContractError("event page schema must be a closed object")
    required = schema.get("required")
    if required != list(HEADER_KEYS):
        raise PageV2ContractError("event page schema required keys differ from the frozen set")
    properties = schema.get("properties")
    if not isinstance(properties, dict) or set(properties) != set(HEADER_KEYS):
        raise PageV2ContractError("event page schema properties differ from the frozen set")
    if schema.get("x-canonical-order") != list(HEADER_KEYS):
        raise PageV2ContractError("event page schema canonical order differs from the frozen set")
    wire = schema.get("x-wire-format")
    if not isinstance(wire, dict) or wire.get("magic_utf8") != EVENT_PAGE_V2_MAGIC.decode(
        "utf-8"
    ):
        raise PageV2ContractError("event page schema has the wrong wire magic")
    if wire.get("header_length_encoding") != "unsigned 64-bit big-endian":
        raise PageV2ContractError("event page schema has the wrong header length encoding")
    if properties["schema_version"].get("const") != EVENT_PAGE_V2_SCHEMA:
        raise PageV2ContractError("event page schema has the wrong version")
    if properties["state"].get("const") != "COMMITTED":
        raise PageV2ContractError("event page schema must fail closed on non-COMMITTED state")
    if properties["external"].get("const") is not False:
        raise PageV2ContractError("native event pages must be non-external")
    if properties["target_op_id"].get("const") is not None:
        raise PageV2ContractError("native event pages must not carry target_op_id")
    if properties["content_type"].get("enum") != ["bytes", "text", "json"]:
        raise PageV2ContractError("event page schema has the wrong content type set")
    parent_ref = schema.get("$defs", {}).get("parentRef")
    if not isinstance(parent_ref, dict) or parent_ref.get("required") != list(PARENT_KEYS):
        raise PageV2ContractError("event page schema has the wrong parent reference shape")
    if set(parent_ref.get("properties", {})) != set(PARENT_KEYS):
        raise PageV2ContractError("event page schema parent fields differ from the frozen set")


def _split_frame(raw: bytes, magic: bytes) -> tuple[bytes, dict[str, Any], bytes]:
    if not isinstance(raw, bytes):
        raise TypeError("page_bytes must be bytes")
    minimum = len(magic) + _HEADER_LENGTH.size
    if len(raw) < minimum or not raw.startswith(magic):
        raise PageV2DecodeError("invalid event-page magic or truncated frame")
    header_start = len(magic) + _HEADER_LENGTH.size
    header_length = _HEADER_LENGTH.unpack(raw[len(magic):header_start])[0]
    header_end = header_start + header_length
    if header_end > len(raw):
        raise PageV2DecodeError("truncated event-page header")
    header_bytes = raw[header_start:header_end]
    header = _load_json_bytes(header_bytes, "event-page header", PageV2DecodeError)
    if not isinstance(header, dict):
        raise PageV2DecodeError("event-page header must be an object")
    _reject_forbidden_keys(header)
    return header_bytes, header, raw[header_end:]


def _validate_content(content_type: str, payload: bytes) -> None:
    if content_type not in CONTENT_TYPES:
        raise PageV2DecodeError("unsupported content_type")
    if content_type == "text":
        try:
            payload.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise PageV2DecodeError("text content is not valid UTF-8") from exc
    elif content_type == "json":
        parsed = _load_json_bytes(payload, "json content", PageV2DecodeError)
        _ensure_json_value(parsed)


def _decode_native_page(
    raw: bytes, contract: "EventPageV2Contract"
) -> tuple[dict[str, Any], bytes, bytes]:
    header_bytes, header, payload = _split_frame(raw, EVENT_PAGE_V2_MAGIC)
    _validate_against_schema(header, contract.schema, "page")
    _require_exact_keys(header, set(HEADER_KEYS), "page")
    if header["schema_version"] != EVENT_PAGE_V2_SCHEMA:
        raise PageV2DecodeError("unsupported event-page schema")
    if _canonical_header_bytes(header, contract.schema) != header_bytes:
        raise PageV2DecodeError("event-page header bytes are not canonical")
    if header["event_type"] in contract.control_event_types:
        raise PageV2DecodeError("control event_type cannot be a business page")
    if header["content_length"] != len(payload):
        raise PageV2DecodeError("event-page content length mismatch")
    _validate_content(header["content_type"], payload)
    return header, header_bytes, payload


def _validate_projected_header_shape(header: Mapping[str, Any]) -> None:
    """Validate the golden projected frame without claiming its separate schema.

    The native schema is the only page schema owned by this skeleton.  The
    projected vector is still checked mechanically so a malformed golden cannot
    silently satisfy the bytes/text/json coverage gate.
    """

    expected = set(HEADER_KEYS) | {"source_anchor", "resolution"}
    _require_exact_keys(header, expected, "projected page")
    if header["schema_version"] != PROJECTED_EVENT_PAGE_V2_SCHEMA:
        raise PageV2ContractError("golden projected page has the wrong schema")
    if tuple(header) != PROJECTED_HEADER_KEYS:
        raise PageV2ContractError("golden projected page header is not in canonical order")
    if header["state"] != "COMMITTED" or header["external"] is not True:
        raise PageV2ContractError("golden projected page is not an effective COMMITTED page")
    source = header["source_anchor"]
    resolution = header["resolution"]
    _require_exact_keys(
        source,
        {"device_id", "events_id", "stream", "seq", "op_id", "state"},
        "projected source_anchor",
    )
    _require_exact_keys(
        resolution,
        {
            "device_id",
            "events_id",
            "stream",
            "seq",
            "op_id",
            "state",
            "actor",
            "auth_ref",
            "time",
            "content_type",
            "content_length",
            "content_base64",
        },
        "projected resolution",
    )
    if source["state"] != "APPLYING" or resolution["state"] != "COMMITTED":
        raise PageV2ContractError("projected source/resolution states are invalid")
    if source["device_id"] != header["device_id"]:
        raise PageV2ContractError("projected source anchor device differs from page device")
    if resolution["device_id"] != header["device_id"]:
        raise PageV2ContractError("projected resolution device differs from page device")
    if (source["stream"], source["seq"], source["op_id"]) != (
        header["stream"],
        header["seq"],
        header["op_id"],
    ):
        raise PageV2ContractError("projected source anchor identity differs from page identity")
    resolution_content = _decode_base64(
        resolution["content_base64"], "projected resolution content_base64"
    )
    if resolution["content_length"] != len(resolution_content):
        raise PageV2ContractError("projected resolution content length mismatch")
    _validate_content(resolution["content_type"], resolution_content)


@dataclass(frozen=True)
class PageParentRef:
    """A page parent carrying both v2 device identity and original source identity."""

    device_id: str
    local_seq: int
    stream: str
    seq: int

    def __post_init__(self) -> None:
        if not isinstance(self.device_id, str) or not self.device_id:
            raise ValueError("device_id must be a non-empty string")
        if isinstance(self.local_seq, bool) or not isinstance(self.local_seq, int):
            raise TypeError("local_seq must be an integer")
        if self.local_seq < 1:
            raise ValueError("local_seq must be positive")
        if not isinstance(self.stream, str) or not self.stream:
            raise ValueError("stream must be a non-empty string")
        if isinstance(self.seq, bool) or not isinstance(self.seq, int):
            raise TypeError("seq must be an integer")
        if self.seq < 1:
            raise ValueError("seq must be positive")

    @property
    def device_event_ref(self) -> DeviceEventRef:
        return DeviceEventRef(self.device_id, self.local_seq)

    def to_device_event_ref_dict(self) -> dict[str, Any]:
        return self.device_event_ref.to_dict()

    def to_dict(self) -> dict[str, Any]:
        return {
            "device_id": self.device_id,
            "local_seq": self.local_seq,
            "stream": self.stream,
            "seq": self.seq,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "PageParentRef":
        _require_exact_keys(value, set(PARENT_KEYS), "parent ref")
        return cls(
            device_id=value["device_id"],
            local_seq=value["local_seq"],
            stream=value["stream"],
            seq=value["seq"],
        )


@dataclass(frozen=True)
class ControlRef:
    """An ordinary opaque control reference; it is not an authenticity proof."""

    control_type: str
    control_ref: Mapping[str, str]
    binding: Mapping[str, Any]

    def __post_init__(self) -> None:
        if not isinstance(self.control_type, str) or not self.control_type:
            raise ValueError("control_type must be a non-empty string")
        if not isinstance(self.control_ref, Mapping):
            raise TypeError("control_ref must be a mapping")
        if set(self.control_ref) != OPAQUE_REF_KEYS:
            raise ValueError("control_ref must contain copy_id/source_id/local_id only")
        if any(not isinstance(value, str) or not value for value in self.control_ref.values()):
            raise ValueError("control_ref values must be non-empty strings")
        if not isinstance(self.binding, Mapping):
            raise TypeError("binding must be a mapping")
        if not isinstance(self.binding.get("device_id"), str) or not self.binding["device_id"]:
            raise ValueError("binding.device_id must be a non-empty string")
        _reject_forbidden_keys(dict(self.binding), "control binding")
        _ensure_json_value(dict(self.binding), "control binding")

    @property
    def scope(self) -> str | None:
        if self.control_type == "checkpoint":
            return CHECKPOINT_REF_SCOPE
        return None

    def to_dict(self) -> dict[str, Any]:
        return {
            "control_type": self.control_type,
            "control_ref": dict(self.control_ref),
            "binding": copy.deepcopy(dict(self.binding)),
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "ControlRef":
        _require_exact_keys(value, CONTROL_KEYS, "control ref")
        return cls(
            control_type=value["control_type"],
            control_ref=dict(value["control_ref"]),
            binding=dict(value["binding"]),
        )


@dataclass(frozen=True)
class ProjectedPageEvidence:
    """Adjacent APPLYING anchor plus resolution evidence for one business page."""

    source_anchor: Mapping[str, Any]
    resolution: Mapping[str, Any]

    def __post_init__(self) -> None:
        _require_exact_keys(
            self.source_anchor,
            {"device_id", "events_id", "stream", "seq", "op_id", "state"},
            "projected source_anchor",
        )
        _require_exact_keys(
            self.resolution,
            {
                "device_id",
                "events_id",
                "stream",
                "seq",
                "op_id",
                "state",
                "actor",
                "auth_ref",
                "time",
                "content_type",
                "content_length",
                "content_base64",
            },
            "projected resolution",
        )
        if self.source_anchor["state"] != "APPLYING":
            raise PageV2DecodeError("projected source anchor must be APPLYING")
        if self.resolution["state"] != "COMMITTED":
            raise PageV2DecodeError("projected resolution must be COMMITTED")
        if self.source_anchor["device_id"] != self.resolution["device_id"]:
            raise PageV2DecodeError("projected anchor and resolution devices differ")
        for label, value in (
            ("source events_id", self.source_anchor["events_id"]),
            ("resolution events_id", self.resolution["events_id"]),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise PageV2DecodeError(f"{label} must be a positive integer")
        for label, value in (
            ("source seq", self.source_anchor["seq"]),
            ("resolution seq", self.resolution["seq"]),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise PageV2DecodeError(f"{label} must be a positive integer")
        if self.resolution["seq"] <= self.source_anchor["seq"]:
            raise PageV2DecodeError("projected resolution seq must follow the source seq")
        resolution_content = _decode_base64(
            self.resolution["content_base64"], "projected resolution content_base64"
        )
        if self.resolution["content_length"] != len(resolution_content):
            raise PageV2DecodeError("projected resolution content length mismatch")
        _validate_content(self.resolution["content_type"], resolution_content)

    @property
    def anchor_key(self) -> tuple[str, int]:
        return self.source_anchor["device_id"], self.source_anchor["events_id"]

    @property
    def resolution_identity(self) -> tuple[str, str, int]:
        return (
            self.resolution["device_id"],
            self.resolution["stream"],
            self.resolution["seq"],
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_anchor": copy.deepcopy(dict(self.source_anchor)),
            "resolution": copy.deepcopy(dict(self.resolution)),
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "ProjectedPageEvidence":
        _require_exact_keys(value, {"source_anchor", "resolution"}, "projected evidence")
        return cls(
            source_anchor=dict(value["source_anchor"]),
            resolution=dict(value["resolution"]),
        )


@dataclass(frozen=True)
class EventPageV2:
    """A decoded native page plus explicitly supplied adjacent evidence."""

    header: Mapping[str, Any]
    header_bytes: bytes
    payload_bytes: bytes
    page_bytes: bytes
    supersedes: DeviceEventRef | None = None
    control_refs: tuple[ControlRef, ...] = ()
    projected_evidence: ProjectedPageEvidence | None = None
    evidence_scope: str | None = None
    schema_version: str = field(default=EVENT_PAGE_V2_SCHEMA, init=False)

    def __post_init__(self) -> None:
        if not isinstance(self.header, Mapping):
            raise TypeError("header must be a mapping")
        if not isinstance(self.header_bytes, bytes):
            raise TypeError("header_bytes must be bytes")
        if not isinstance(self.payload_bytes, bytes):
            raise TypeError("payload_bytes must be immutable bytes")
        if not isinstance(self.page_bytes, bytes):
            raise TypeError("page_bytes must be immutable bytes")
        expected_frame = (
            EVENT_PAGE_V2_MAGIC
            + _HEADER_LENGTH.pack(len(self.header_bytes))
            + self.header_bytes
            + self.payload_bytes
        )
        if self.page_bytes != expected_frame:
            raise ValueError("page_bytes is not the exact decoded frame")
        _require_exact_keys(dict(self.header), set(HEADER_KEYS), "page")
        if self.header["content_length"] != len(self.payload_bytes):
            raise ValueError("content_length does not match payload_bytes")
        _validate_content(self.header["content_type"], self.payload_bytes)
        if self.supersedes is not None and not isinstance(self.supersedes, DeviceEventRef):
            raise TypeError("supersedes must be a v2 DeviceEventRef or None")
        if not isinstance(self.control_refs, tuple) or any(
            not isinstance(ref, ControlRef) for ref in self.control_refs
        ):
            raise TypeError("control_refs must be a tuple of ControlRef values")
        if self.projected_evidence is not None and not isinstance(
            self.projected_evidence, ProjectedPageEvidence
        ):
            raise TypeError("projected_evidence must be ProjectedPageEvidence or None")
        if self.evidence_scope not in {None, NATIVE_ONLY_EVIDENCE_SCOPE, PRODUCTION_EVIDENCE_SCOPE}:
            raise ValueError("unsupported evidence scope")

    @property
    def device_id(self) -> str:
        return self.header["device_id"]

    @property
    def local_seq(self) -> int:
        return self.header["local_seq"]

    @property
    def stream(self) -> str:
        return self.header["stream"]

    @property
    def seq(self) -> int:
        return self.header["seq"]

    @property
    def ref(self) -> DeviceEventRef:
        return DeviceEventRef(self.device_id, self.local_seq)

    @property
    def op_id(self) -> str:
        return self.header["op_id"]

    @property
    def event_type(self) -> str:
        return self.header["event_type"]

    @property
    def actor(self) -> str:
        return self.header["actor"]

    @property
    def auth_ref(self) -> str | None:
        return self.header["auth_ref"]

    @property
    def expected_version(self) -> int | None:
        return self.header["expected_version"]

    @property
    def event_class(self) -> str:
        return self.header["event_class"]

    @property
    def time(self) -> str:
        return self.header["time"]

    @property
    def object_key(self) -> str | None:
        return self.header["object_key"]

    @property
    def state(self) -> str:
        return self.header["state"]

    @property
    def external(self) -> bool:
        return self.header["external"]

    @property
    def target_op_id(self) -> str | None:
        return self.header["target_op_id"]

    @property
    def content_type(self) -> str:
        return self.header["content_type"]

    @property
    def content_length(self) -> int:
        return self.header["content_length"]

    @property
    def content_bytes(self) -> bytes:
        return self.payload_bytes

    @property
    def content_text(self) -> str:
        if self.content_type != "text":
            raise PageV2DecodeError("page content is not text")
        return self.payload_bytes.decode("utf-8")

    @property
    def content_value(self) -> Any:
        if self.content_type != "json":
            raise PageV2DecodeError("page content is not json")
        return _load_json_bytes(self.payload_bytes, "json content", PageV2DecodeError)

    @property
    def parent_refs(self) -> tuple[PageParentRef, ...]:
        return tuple(PageParentRef.from_dict(item) for item in self.header["parents"])

    def to_header_dict(self) -> dict[str, Any]:
        return copy.deepcopy(dict(self.header))

    def to_bytes(self) -> bytes:
        return self.page_bytes


@dataclass(frozen=True)
class EventPageV2Contract:
    """Loaded frozen schema and golden vectors required before decoding."""

    schema: Mapping[str, Any]
    golden: Mapping[str, Any]
    schema_path: Path
    golden_path: Path
    schema_bytes: bytes
    golden_bytes: bytes

    @classmethod
    def load(
        cls,
        root: str | Path | None = None,
        *,
        schema_path: str | Path | None = None,
        golden_path: str | Path | None = None,
    ) -> "EventPageV2Contract":
        if root is None:
            base = boot.repo_root(Path(__file__)) / "contract-rounds" / "artifacts"
        else:
            base = Path(root)
        if schema_path is None:
            candidate = base / SCHEMA_RELATIVE_PATH
            if not candidate.is_file() and (base / SCHEMA_FILENAME).is_file():
                candidate = base / SCHEMA_FILENAME
            schema_path = candidate
        if golden_path is None:
            golden_path = base / GOLDEN_FILENAME
        schema_path = Path(schema_path)
        golden_path = Path(golden_path)
        try:
            schema_bytes = schema_path.read_bytes()
        except OSError as exc:
            raise PageV2ContractError(
                f"event page schema is missing or unreadable: {schema_path}"
            ) from exc
        try:
            golden_bytes = golden_path.read_bytes()
        except OSError as exc:
            raise PageV2ContractError(
                f"event page golden is missing or unreadable: {golden_path}"
            ) from exc
        schema = _load_json_bytes(schema_bytes, "event page schema", PageV2ContractError)
        golden = _load_json_bytes(golden_bytes, "event page golden", PageV2ContractError)
        if not isinstance(schema, dict):
            raise PageV2ContractError("event page schema must be an object")
        if not isinstance(golden, dict):
            raise PageV2ContractError("event page golden must be an object")
        _validate_schema_contract(schema)
        contract = cls(
            schema=schema,
            golden=golden,
            schema_path=schema_path,
            golden_path=golden_path,
            schema_bytes=schema_bytes,
            golden_bytes=golden_bytes,
        )
        try:
            _validate_golden(contract)
        except PageV2DecodeError as exc:
            raise PageV2ContractError(str(exc)) from exc
        return contract

    @property
    def event_type_registry(self) -> Mapping[str, Any]:
        """The validated v4 registry; it defines transport policy, not claims."""

        return self.golden["event_type_registry"]["value"]

    @property
    def control_event_types(self) -> frozenset[str]:
        return frozenset(self.event_type_registry["control_event_types"])

    def assert_available(self) -> None:
        """Fail closed if either contract file disappears or changes after load."""

        for path, expected, label in (
            (self.schema_path, self.schema_bytes, "schema"),
            (self.golden_path, self.golden_bytes, "golden"),
        ):
            try:
                actual = path.read_bytes()
            except OSError as exc:
                raise PageV2ContractError(
                    f"event page {label} is missing or unreadable: {path}"
                ) from exc
            if actual != expected:
                raise PageV2ContractError(
                    f"event page {label} changed after load: {path}"
                )


def _validate_golden_metadata(contract: EventPageV2Contract) -> None:
    """Validate v4 policy metadata without adopting Team B claims semantics."""

    golden = contract.golden
    if golden.get("ref_scope") != GOLDEN_REF_SCOPE:
        raise PageV2ContractError("event page golden has the wrong reference scope")
    if golden.get("ref_identity") != GOLDEN_REF_IDENTITY:
        raise PageV2ContractError("event page golden has the wrong reference identity")
    vector = golden.get("event_type_registry")
    if not isinstance(vector, dict):
        raise PageV2ContractError("event page golden has no event_type_registry")
    _require_exact_keys(
        vector, {"value", "canonical_base64", "independent_decode"}, "event_type_registry"
    )
    registry = vector["value"]
    if not isinstance(registry, dict):
        raise PageV2ContractError("event_type_registry value must be an object")
    expected = {
        "schema_version": EVENT_TYPE_REGISTRY_SCHEMA,
        "registry_scope": "single_i1_device_database",
        "business_mode": "open_explicit",
        "inference": "forbidden",
        "legacy_mapping_artifact": "legacy-event-type-map/v1",
        "physical_column": "events.event_type TEXT NOT NULL",
        "resolution_op_id_namespace": "reserved_suffix::external::<STATE>",
    }
    for key, value in expected.items():
        if registry.get(key) != value:
            raise PageV2ContractError(f"event_type_registry has invalid {key}")
    control_types = registry.get("control_event_types")
    if (
        not isinstance(control_types, list)
        or not control_types
        or any(not isinstance(item, str) or not item for item in control_types)
        or len(set(control_types)) != len(control_types)
    ):
        raise PageV2ContractError("event_type_registry control types are invalid")
    registry_bytes = _decode_base64(
        vector["canonical_base64"], "event_type_registry canonical_base64"
    )
    decoded = _load_json_bytes(registry_bytes, "event_type_registry", PageV2ContractError)
    if decoded != registry or _canonical_json_bytes(registry) != registry_bytes:
        raise PageV2ContractError("event_type_registry value differs from canonical bytes")
    independent = vector["independent_decode"]
    if not isinstance(independent, dict) or any(
        independent[key] != value for key, value in registry.items() if key in independent
    ):
        raise PageV2ContractError("event_type_registry independent_decode mismatch")
    for key in ("schema_version", "business_mode", "control_event_types"):
        if independent.get(key) != registry[key]:
            raise PageV2ContractError(f"event_type_registry independent_decode mismatch at {key}")
    _reject_forbidden_keys(registry, "event_type_registry")


def _validate_golden(contract: EventPageV2Contract) -> None:
    golden = contract.golden
    if golden.get("schema_version") != GOLDEN_SCHEMA:
        raise PageV2ContractError("unsupported event page golden schema")
    if golden.get("digest_mode") != "forbidden":
        raise PageV2ContractError("event page golden must declare digest_mode=forbidden")
    _validate_golden_metadata(contract)
    groups = golden.get("groups")
    if not isinstance(groups, list) or not groups:
        raise PageV2ContractError("event page golden has no groups")

    names: set[str] = set()
    covered_types: set[str] = set()
    native_cases = 0
    for index, group in enumerate(groups):
        label = f"golden group {index}"
        if not isinstance(group, dict):
            raise PageV2ContractError(f"{label} must be an object")
        name = group.get("name")
        if not isinstance(name, str) or not name or name in names:
            raise PageV2ContractError("golden group names must be distinct non-empty strings")
        names.add(name)
        page = group.get("page")
        if not isinstance(page, dict):
            raise PageV2ContractError(f"{label} has no page vector")
        _require_exact_keys(
            page,
            {"header", "header_canonical_base64", "content_base64", "page_base64", "independent_decode"},
            f"{label} page",
        )
        header = page["header"]
        if not isinstance(header, dict):
            raise PageV2ContractError(f"{label} page header must be an object")
        _reject_forbidden_keys(header)
        schema_version = header.get("schema_version")
        if schema_version == EVENT_PAGE_V2_SCHEMA:
            magic = EVENT_PAGE_V2_MAGIC
            native_cases += 1
        elif schema_version == PROJECTED_EVENT_PAGE_V2_SCHEMA:
            magic = PROJECTED_EVENT_PAGE_V2_MAGIC
        else:
            raise PageV2ContractError(f"{label} has an unsupported page schema")
        raw_page = _decode_base64(page["page_base64"], f"{label} page_base64")
        raw_header = _decode_base64(
            page["header_canonical_base64"], f"{label} header_canonical_base64"
        )
        raw_content = _decode_base64(page["content_base64"], f"{label} content_base64")
        try:
            frame_header_bytes, frame_header, frame_content = _split_frame(raw_page, magic)
            _validate_content(frame_header.get("content_type"), frame_content)
            if frame_header.get("content_length") != len(frame_content):
                raise PageV2ContractError(f"{label} content length mismatch")
            if schema_version == EVENT_PAGE_V2_SCHEMA:
                _validate_against_schema(frame_header, contract.schema, f"{label} page")
                _require_exact_keys(frame_header, set(HEADER_KEYS), f"{label} page")
                if _canonical_header_bytes(frame_header, contract.schema) != frame_header_bytes:
                    raise PageV2ContractError(f"{label} header is not canonical")
            else:
                _validate_projected_header_shape(frame_header)
                if _canonical_json_bytes(frame_header) != frame_header_bytes:
                    raise PageV2ContractError(f"{label} projected header is not canonical")
        except PageV2Error as exc:
            raise PageV2ContractError(f"{label}: {exc}") from exc
        if frame_header != header:
            raise PageV2ContractError(f"{label} header differs from page bytes")
        if frame_header_bytes != raw_header:
            raise PageV2ContractError(f"{label} header bytes differ from page bytes")
        if frame_content != raw_content:
            raise PageV2ContractError(f"{label} content differs from page bytes")
        covered_types.add(frame_header["content_type"])

        independent = page["independent_decode"]
        if not isinstance(independent, dict):
            raise PageV2ContractError(f"{label} independent_decode must be an object")
        expected_independent = {
            "schema_version": frame_header["schema_version"],
            "device_id": frame_header["device_id"],
            "local_seq": frame_header["local_seq"],
            "stream": frame_header["stream"],
            "seq": frame_header["seq"],
            "content_type": frame_header["content_type"],
            "content_length": frame_header["content_length"],
            "content_base64": page["content_base64"],
            "reserialized_page_base64": page["page_base64"],
        }
        for key, expected in expected_independent.items():
            if independent.get(key) != expected:
                raise PageV2ContractError(f"{label} independent_decode mismatch at {key}")

    if native_cases < 1:
        raise PageV2ContractError("event page golden has no native page cases")
    if covered_types != CONTENT_TYPES:
        raise PageV2ContractError("event page golden must cover bytes, text, and json")


def reference_scope(reference_kind: str) -> str:
    """Return the frozen uniqueness scope for a named reference domain."""

    if reference_kind == "checkpoint_ref":
        return CHECKPOINT_REF_SCOPE
    if reference_kind in {"package_ref", "inventory_ref"}:
        return PACKAGE_REF_SCOPE if reference_kind == "package_ref" else INVENTORY_REF_SCOPE
    raise PageV2DecodeError(f"unknown reference domain: {reference_kind!r}")


def decode_control_refs(
    values: Iterable[ControlRef | Mapping[str, Any]],
) -> tuple[ControlRef, ...]:
    if isinstance(values, (str, bytes, Mapping)):
        raise TypeError("control refs must be an iterable of control ref values")
    refs: list[ControlRef] = []
    seen: set[bytes] = set()
    for value in values:
        ref = value if isinstance(value, ControlRef) else ControlRef.from_dict(value)
        encoded = _canonical_json_bytes(ref.to_dict(), sort_keys=True)
        if encoded in seen:
            raise PageV2DecodeError("duplicate control ref")
        seen.add(encoded)
        refs.append(ref)
    return tuple(refs)


def _coerce_supersedes(
    value: DeviceEventRef | Mapping[str, Any] | None,
) -> DeviceEventRef | None:
    if value is None or isinstance(value, DeviceEventRef):
        return value
    if isinstance(value, Mapping):
        try:
            return DeviceEventRef.from_dict(value)
        except (DecisionClaimDecodeError, TypeError, ValueError) as exc:
            raise PageV2DecodeError(f"invalid v2 supersedes reference: {exc}") from exc
    raise TypeError("supersedes must be a v2 DeviceEventRef, mapping, or None")


def _validate_reference_order(page: EventPageV2) -> None:
    seen: set[DeviceEventRef] = set()
    for parent in page.parent_refs:
        if parent.device_id != page.device_id:
            raise PageV2ReferenceError("parent device_id differs from page device_id")
        if parent.local_seq >= page.local_seq:
            raise PageV2ReferenceError("parent local_seq must be earlier than child local_seq")
        if parent.device_event_ref in seen:
            raise PageV2ReferenceError("duplicate parent reference")
        seen.add(parent.device_event_ref)
    if page.supersedes is not None:
        target = page.supersedes
        if target == page.ref:
            raise PageV2ReferenceError("a page cannot supersede itself")
        if target.device_id == page.device_id and target.local_seq >= page.local_seq:
            raise PageV2ReferenceError("supersedes target is not an earlier event on the same device")
    if page.projected_evidence is not None:
        source = page.projected_evidence.source_anchor
        resolution = page.projected_evidence.resolution
        if (source["device_id"], source["stream"], source["seq"], source["op_id"]) != (
            page.device_id,
            page.stream,
            page.seq,
            page.op_id,
        ):
            raise PageV2ReferenceError("projected source anchor does not match the business page")
        if page.projected_evidence.resolution_identity == (
            page.device_id,
            page.stream,
            page.seq,
        ) or resolution["op_id"] == page.op_id:
            raise PageV2ReferenceError("a resolution record cannot masquerade as a business page")


def assert_references_closed(
    page: EventPageV2, known_refs: Iterable[DeviceEventRef]
) -> None:
    if not isinstance(page, EventPageV2):
        raise TypeError("page must be an EventPageV2")
    _validate_reference_order(page)
    known = set(known_refs)
    if any(not isinstance(ref, DeviceEventRef) for ref in known):
        raise TypeError("known_refs must contain v2 DeviceEventRef values")
    required = {parent.device_event_ref for parent in page.parent_refs}
    if page.supersedes is not None:
        required.add(page.supersedes)
    missing = sorted(required - known, key=lambda ref: (ref.device_id, ref.local_seq))
    if missing:
        raise PageV2ReferenceError(f"missing parent/supersedes references: {missing!r}")


def validate_page_set(pages: Iterable[EventPageV2]) -> tuple[EventPageV2, ...]:
    """Reject duplicate business identities and projected-resolution smuggling.

    This is a page-set skeleton only; it does not decode or wire EventPackage.
    Duplicate parents are rejected by each page's strict schema/reference check
    and are never silently deduplicated here.
    """

    materialized = tuple(pages)
    if any(not isinstance(page, EventPageV2) for page in materialized):
        raise TypeError("pages must contain EventPageV2 values")

    business_ids: dict[tuple[str, str, int], EventPageV2] = {}
    op_ids: dict[str, EventPageV2] = {}
    local_ids: dict[tuple[str, int], EventPageV2] = {}
    anchors: dict[tuple[str, int], EventPageV2] = {}
    resolutions: list[tuple[EventPageV2, tuple[str, str, int], str]] = []

    for page in materialized:
        _validate_reference_order(page)
        business_id = (page.device_id, page.stream, page.seq)
        if business_id in business_ids:
            raise PageV2ReferenceError(
                f"duplicate business identity (device_id, stream, seq): {business_id!r}"
            )
        business_ids[business_id] = page
        if page.op_id in op_ids:
            raise PageV2ReferenceError(f"duplicate business op_id: {page.op_id!r}")
        op_ids[page.op_id] = page
        local_id = (page.device_id, page.local_seq)
        if local_id in local_ids:
            raise PageV2ReferenceError(f"duplicate device local_seq: {local_id!r}")
        local_ids[local_id] = page
        if page.projected_evidence is not None:
            anchor_key = page.projected_evidence.anchor_key
            if anchor_key in anchors:
                raise PageV2ReferenceError(f"duplicate projected anchor: {anchor_key!r}")
            anchors[anchor_key] = page
            resolutions.append(
                (
                    page,
                    page.projected_evidence.resolution_identity,
                    page.projected_evidence.resolution["op_id"],
                )
            )

    for owner, resolution_id, resolution_op_id in resolutions:
        if resolution_id in business_ids:
            raise PageV2ReferenceError(
                f"resolution record masquerades as business page: {resolution_id!r}"
            )
        if resolution_op_id in op_ids:
            raise PageV2ReferenceError(
                f"resolution op_id masquerades as business page: {resolution_op_id!r}"
            )
        if owner.projected_evidence is None:  # pragma: no cover - defensive invariant
            raise PageV2ReferenceError("projected resolution lost its owner evidence")
    return materialized


def assert_production_evidence(
    page: EventPageV2, evidence_scope: str | None = None
) -> None:
    """Reject native-only evidence as a final production acceptance surface."""

    if not isinstance(page, EventPageV2):
        raise TypeError("page must be an EventPageV2")
    selected = page.evidence_scope if evidence_scope is None else evidence_scope
    if page.evidence_scope is not None and page.evidence_scope != selected:
        raise PageV2ReferenceError("evidence scope cannot override the decoded page scope")
    if selected != PRODUCTION_EVIDENCE_SCOPE:
        raise PageV2ReferenceError(
            "native-only or absent package scope is not final production evidence"
        )


def decode_event_page_v2(
    raw: bytes,
    contract: EventPageV2Contract | None = None,
    *,
    evidence_scope: str | None = None,
    supersedes: DeviceEventRef | Mapping[str, Any] | None = None,
    control_refs: Iterable[ControlRef | Mapping[str, Any]] = (),
    projected_evidence: ProjectedPageEvidence | Mapping[str, Any] | None = None,
    known_refs: Iterable[DeviceEventRef] | None = None,
    require_production_evidence: bool = False,
) -> EventPageV2:
    """Decode one native page, failing closed on every unknown or uncertain input."""

    if contract is None:
        contract = EventPageV2Contract.load()
    if not isinstance(contract, EventPageV2Contract):
        raise TypeError("contract must be an EventPageV2Contract")
    contract.assert_available()
    header, header_bytes, payload = _decode_native_page(raw, contract)
    if projected_evidence is not None and not isinstance(
        projected_evidence, ProjectedPageEvidence
    ):
        if not isinstance(projected_evidence, Mapping):
            raise TypeError("projected_evidence must be ProjectedPageEvidence, mapping, or None")
        projected_evidence = ProjectedPageEvidence.from_dict(projected_evidence)
    page = EventPageV2(
        header=header,
        header_bytes=header_bytes,
        payload_bytes=payload,
        page_bytes=raw,
        supersedes=_coerce_supersedes(supersedes),
        control_refs=decode_control_refs(control_refs),
        projected_evidence=projected_evidence,
        evidence_scope=evidence_scope,
    )
    _validate_reference_order(page)
    if known_refs is None:
        if page.parent_refs or page.supersedes is not None:
            raise PageV2ReferenceError(
                "known_refs is required to prove parent/supersedes closure"
            )
    else:
        assert_references_closed(page, known_refs)
    if require_production_evidence:
        assert_production_evidence(page)
    return page


__all__ = [
    "CHECKPOINT_REF_SCOPE",
    "CONTENT_TYPES",
    "DEVICE_EVENT_REF_SCHEMA",
    "EVENT_PAGE_MAGIC_V2",
    "EVENT_PAGE_SCHEMA_V2",
    "EVENT_PAGE_V2_MAGIC",
    "EVENT_PAGE_V2_SCHEMA",
    "EVENT_TYPE_REGISTRY_SCHEMA",
    "GOLDEN_FILENAME",
    "GOLDEN_SCHEMA",
    "HEADER_KEYS",
    "INVENTORY_REF_SCOPE",
    "NATIVE_ONLY_EVIDENCE_SCOPE",
    "PACKAGE_REF_SCOPE",
    "PRODUCTION_EVIDENCE_SCOPE",
    "PROJECTED_EVENT_PAGE_V2_SCHEMA",
    "SCHEMA_FILENAME",
    "SCHEMA_ID",
    "ControlRef",
    "EventPageV2",
    "EventPageV2Contract",
    "PageParentRef",
    "ProjectedPageEvidence",
    "PageV2ContractError",
    "PageV2DecodeError",
    "PageV2Error",
    "PageV2ReferenceError",
    "assert_production_evidence",
    "assert_references_closed",
    "decode_control_refs",
    "decode_event_page_v2",
    "reference_scope",
    "validate_page_set",
]

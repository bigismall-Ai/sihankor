#!/usr/bin/env python3
"""Independent, standard-library-only CCR v0.4 golden decoder.

This is a second-implementation contract check, not a production codec and not
a substitute for Team A/B/ZCode signoff.  It deliberately imports no
``governance_*`` module and no cryptographic or digest library.

The default run covers all golden value objects: the 15 main v4 vectors, the 16
contract examples, the 19 Z2 control vectors, and the Team B DecisionClaim v2
golden.  It rebuilds canonical bytes, compares every declared
``independent_decode`` field, and checks real control bindings.

H-01（收编第一批）：本件收编成新设备 ``decision-claim-golden-decode``。身份三条不变
——只用标准库、不 import 治理件、不算摘要。因只用标准库，本件**不认仓内布局**：
治理包目录（决策声明 schema/golden 所在）由调用方**按键取**后经 ``--claims-root``
传进来（必给）。
"""
from __future__ import annotations

import argparse
import base64
import binascii
import json
import math
import re
import struct
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

sys.dont_write_bytecode = True

DECISION_CLAIM_SCHEMA = "i2-decision-claim/v2"
DECISION_SLOT_SCHEMA = "i2-decision-slot/v2"
DECISION_CONCLUSION_SCHEMA = "i2-decision-conclusion/v2"
DEVICE_EVENT_REF_SCHEMA = "i2-device-event-ref/v2"
GOLDEN_SCHEMA = "i2-decision-claim-golden/v1"
SCHEMA_ID = "urn:sihankor:i2-decision-claim-v2"
SCHEMA_FILENAME = "decision_claim_v2.schema.json"
GOLDEN_FILENAME = "decision_claim_v2.golden.json"
CONTENT_TYPES = frozenset({"bytes", "text", "json"})

#: 默认 artifacts 根：本件只用标准库、不认仓内布局，故不由本件推仓根；
#: 调用方经 ``--artifacts``／``GoldenContract.load(artifacts=...)`` 指定（必给）。
DEFAULT_ARTIFACTS: Path | None = None

NATIVE_PAGE_MAGIC = b"sihankor-event-page/v2\x00"
PROJECTED_PAGE_MAGIC = b"sihankor-projected-event-page/v2\x00"
PROJECTION_SCOPE = "effective_committed_projection_v1"
EVENT_CLASSES = frozenset({"production", "synthetic", "quarantine"})
TEXT_NO_CONTROLS = re.compile(r"^[^\u0000-\u001f\u007f]+$")
EVENT_TYPE = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]*$")
RESOLUTION_NAMESPACE = "::external::"

MAIN_SCHEMA_VERSION = "ccr-golden-vectors/v4"
CONTROL_SCHEMA_VERSION = "z2-control-golden/v2"
CONTRACT_EXAMPLE_NAMES = frozenset(
    {
        "ledger_control_request",
        "authorization_consume_intent",
        "authorization_consume_result",
        "authorization_consume_compensation",
        "i4_allow_binding",
        "i4_deny_binding",
        "i4_unknown_binding",
        "i4_allow_request",
        "i4_nonallow_request",
        "i4_allow_conclusion",
        "i4_nonallow_conclusion",
        "decision_claim_bytes_without_supersedes",
        "decision_claim_text_with_supersedes",
        "decision_claim_json_with_supersedes",
        "decision_claim_bytes_with_supersedes",
        "freeze_receipt_accepted",
    }
)
LEDGER_CONTROL_ROW_ORDER = [
    "control_seq",
    "control_id",
    "device_id",
    "action",
    "actor",
    "reason",
    "authorization_ref",
    "event_refs_json",
    "decision_slots_json",
    "scope",
    "through_local_seq",
    "inventory_ref_json",
    "checkpoint_ref_json",
    "request_bytes",
    "receipt_bytes",
    "previous_control_seq",
    "event_head_id",
    "state_after",
    "schema_version",
    "created_at",
]
CONTROL_ACTIONS = frozenset(
    {
        "device_bind",
        "freeze",
        "unfreeze",
        "checkpoint",
        "authorization.consume.intent",
        "authorization.consume.result",
        "authorization.consume.compensation",
    }
)
CONTROL_VECTOR_IDS = frozenset(
    {
        "freeze_request",
        "freeze_accepted",
        "unfreeze_request",
        "unfreeze_accepted",
        "freeze_replay",
        "freeze_conflict_rejection",
        "freeze_unconfirmed_rejection",
        "checkpoint_request",
        "checkpoint_accepted",
        "checkpoint_replay",
        "checkpoint_conflict_rejection",
        "checkpoint_frozen_allowed",
        "checkpoint_invalid_rejection",
        "checkpoint_while_frozen_control_row",
        "i5_checkpoint_ref",
        "i2_read_request",
        "i2_read_result",
        "decision_slots_opaque_request",
        "control_table_authority_violation_rejection",
    }
)

# Z7 is an absolute zero-digest/zero-signature boundary.  Schema validation
# rejects unknown envelope fields; this second check also covers arbitrary JSON
# conclusion values, where the schema intentionally permits any JSON value.
FORBIDDEN_MATERIAL_KEYS = frozenset(
    {
        "cert_chain",
        "certificate",
        "certificates",
        "content_digest",
        "cryptography",
        "digest",
        "hash",
        "hmac",
        "keyring",
        "nonce",
        "private_key",
        "public_key",
        "sha256",
        "sha512",
        "signature",
        "signatures",
        "signed",
        "signing_key",
    }
)
FORBIDDEN_PEM_MARKERS = (
    "-----BEGIN PUBLIC KEY-----",
    "-----BEGIN PRIVATE KEY-----",
    "-----BEGIN CERTIFICATE-----",
    "-----BEGIN SIGNATURE-----",
)


class DecisionClaimGoldenError(RuntimeError):
    """Base error for the independent decoder."""


class ContractError(DecisionClaimGoldenError):
    """A schema or golden contract is missing, malformed, or inconsistent."""


class DecodeError(DecisionClaimGoldenError):
    """A value is not a strict canonical contract object."""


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


def _load_json_bytes(raw: bytes, label: str) -> Any:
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
        raise DecodeError(f"{label} is not strict UTF-8 JSON: {exc}") from exc


def _ensure_json_value(value: Any, path: str = "$") -> None:
    if value is None or isinstance(value, (str, bool, int)):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise DecodeError(f"{path} contains a non-finite number")
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _ensure_json_value(item, f"{path}[{index}]")
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise DecodeError(f"{path} has a non-string object key")
            _ensure_json_value(item, f"{path}.{key}")
        return
    raise DecodeError(f"{path} is not a JSON value")


def _canonical_json_bytes(value: Any) -> bytes:
    """DecisionClaim canonical JSON: sorted keys, compact UTF-8, no newline."""

    _ensure_json_value(value)
    try:
        return json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError, UnicodeEncodeError) as exc:
        raise DecodeError(f"value cannot be canonically encoded: {exc}") from exc


def _json_equal(left: Any, right: Any) -> bool:
    try:
        return _canonical_json_bytes(left) == _canonical_json_bytes(right)
    except DecodeError:
        return False


def _encode_base64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _decode_base64(value: str, label: str) -> bytes:
    if not isinstance(value, str):
        raise DecodeError(f"{label} must be a string")
    try:
        raw = base64.b64decode(value.encode("ascii"), validate=True)
    except (UnicodeEncodeError, binascii.Error, ValueError) as exc:
        raise DecodeError(f"{label} is not canonical base64: {exc}") from exc
    if _encode_base64(raw) != value:
        raise DecodeError(f"{label} is not canonical base64")
    return raw


def _require_exact_keys(value: Any, expected: set[str], label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise DecodeError(f"{label} must be an object")
    actual = set(value)
    if actual != expected:
        missing = sorted(expected - actual)
        unknown = sorted(actual - expected)
        raise DecodeError(
            f"{label} keys do not match schema; missing={missing}, unknown={unknown}"
        )
    return value


def _reject_forbidden_material(value: Any, path: str = "$") -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            normalized = key.lower().replace("-", "_")
            if normalized in FORBIDDEN_MATERIAL_KEYS:
                raise DecodeError(f"{path}.{key} is forbidden digest/signature material")
            _reject_forbidden_material(item, f"{path}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _reject_forbidden_material(item, f"{path}[{index}]")
    elif isinstance(value, str):
        for marker in FORBIDDEN_PEM_MARKERS:
            if marker in value:
                raise DecodeError(f"{path} contains forbidden signature material")


def _validate_datetime(value: str, path: str) -> None:
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
    except ValueError as exc:
        raise _SchemaViolation(f"{path} is not RFC 3339 date-time") from exc
    if parsed.tzinfo is None:
        raise _SchemaViolation(f"{path} must include a timezone")
    normalized = parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    if normalized != value:
        raise _SchemaViolation(f"{path} must be canonical UTC Z")


def _resolve_local_ref(root: Mapping[str, Any], ref: str) -> Mapping[str, Any]:
    if not isinstance(ref, str) or not ref.startswith("#/"):
        raise _SchemaViolation(f"only local schema refs are supported here: {ref!r}")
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


class SchemaRegistry:
    """All artifact schemas, addressable by ``$id`` and filename."""

    def __init__(self, schemas: Mapping[Path, Mapping[str, Any]]) -> None:
        self.by_id: dict[str, tuple[Mapping[str, Any], Mapping[str, Any]]] = {}
        self.by_filename: dict[str, tuple[Mapping[str, Any], Mapping[str, Any]]] = {}
        for path, schema in schemas.items():
            schema_id = schema.get("$id")
            if not isinstance(schema_id, str) or not schema_id:
                raise ContractError(f"schema has no string $id: {path}")
            if schema_id in self.by_id:
                raise ContractError(f"duplicate schema $id: {schema_id}")
            self.by_id[schema_id] = (schema, schema)
            self.by_filename[path.name] = (schema, schema)

    def resolve(
        self,
        ref: str,
        current_root: Mapping[str, Any],
    ) -> tuple[Mapping[str, Any], Mapping[str, Any]]:
        if ref.startswith("#/"):
            schema = _resolve_local_ref(current_root, ref)
            return schema, current_root
        if ref in self.by_id:
            return self.by_id[ref]
        if ref in self.by_filename:
            return self.by_filename[ref]
        raise _SchemaViolation(f"unresolvable external schema ref: {ref!r}")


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


def _validate_json_value(
    value: Any,
    schema: Mapping[str, Any],
    root: Mapping[str, Any],
    path: str,
    registry: SchemaRegistry | None,
) -> None:
    if "$ref" in schema:
        if registry is None:
            target, target_root = _resolve_local_ref(root, schema["$ref"]), root
        else:
            target, target_root = registry.resolve(schema["$ref"], root)
        _validate_json_value(value, target, target_root, path, registry)

    for subschema in schema.get("allOf", []):
        _validate_json_value(value, subschema, root, path, registry)

    if "if" in schema:
        try:
            _validate_json_value(value, schema["if"], root, path, registry)
        except _SchemaViolation:
            branch = schema.get("else")
        else:
            branch = schema.get("then")
        if branch is not None:
            _validate_json_value(value, branch, root, path, registry)

    if "oneOf" in schema:
        matches = 0
        for candidate in schema["oneOf"]:
            try:
                _validate_json_value(value, candidate, root, path, registry)
            except _SchemaViolation:
                pass
            else:
                matches += 1
        if matches != 1:
            raise _SchemaViolation(f"{path} must match exactly one oneOf branch")

    if "anyOf" in schema:
        matched = False
        for candidate in schema["anyOf"]:
            try:
                _validate_json_value(value, candidate, root, path, registry)
            except _SchemaViolation:
                pass
            else:
                matched = True
                break
        if not matched:
            raise _SchemaViolation(f"{path} does not match any anyOf branch")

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
                _validate_json_value(item, properties[key], root, f"{path}.{key}", registry)
            elif schema.get("additionalProperties") is False:
                raise _SchemaViolation(f"{path} has unknown key {key!r}")
            elif isinstance(schema.get("additionalProperties"), dict):
                _validate_json_value(
                    item,
                    schema["additionalProperties"],
                    root,
                    f"{path}.{key}",
                    registry,
                )

    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            raise _SchemaViolation(f"{path} has too few items")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            raise _SchemaViolation(f"{path} has too many items")
        if schema.get("uniqueItems"):
            seen: set[bytes] = set()
            for index, item in enumerate(value):
                marker = _canonical_json_bytes(item)
                if marker in seen:
                    raise _SchemaViolation(f"{path}[{index}] is a duplicate item")
                seen.add(marker)
        if "items" in schema:
            for index, item in enumerate(value):
                _validate_json_value(item, schema["items"], root, f"{path}[{index}]", registry)

    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            raise _SchemaViolation(f"{path} is shorter than minLength")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            raise _SchemaViolation(f"{path} is longer than maxLength")
        if "pattern" in schema:
            try:
                matched = re.search(schema["pattern"], value) is not None
            except re.error as exc:
                raise _SchemaViolation(f"{path} has invalid schema pattern: {exc}") from exc
            if not matched:
                raise _SchemaViolation(f"{path} does not match schema pattern")
        if schema.get("format") == "date-time":
            _validate_datetime(value, path)
        if schema.get("contentEncoding") == "base64" or schema.get("x-canonical-base64"):
            try:
                _decode_base64(value, path)
            except DecodeError as exc:
                raise _SchemaViolation(str(exc)) from exc

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            raise _SchemaViolation(f"{path} is below minimum")
        if "maximum" in schema and value > schema["maximum"]:
            raise _SchemaViolation(f"{path} is above maximum")


def _validate_against_schema(
    value: Any,
    schema: Mapping[str, Any],
    label: str,
    registry: SchemaRegistry | None = None,
) -> None:
    try:
        _validate_json_value(value, schema, schema, label, registry)
    except _SchemaViolation as exc:
        raise DecodeError(str(exc)) from exc


def _select_branch(
    value: Any,
    schema: Mapping[str, Any],
    root: Mapping[str, Any],
    registry: SchemaRegistry | None,
    keyword: str,
) -> Mapping[str, Any]:
    for candidate in schema.get(keyword, []):
        try:
            _validate_json_value(value, candidate, root, keyword, registry)
        except _SchemaViolation:
            continue
        return candidate
    raise _SchemaViolation(f"value does not match any {keyword} branch")


def _canonicalize_unordered(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _canonicalize_unordered(value[key]) for key in sorted(value)}
    if isinstance(value, list):
        return [_canonicalize_unordered(item) for item in value]
    return value


def _canonicalize(
    value: Any,
    schema: Mapping[str, Any],
    root: Mapping[str, Any],
    registry: SchemaRegistry | None,
) -> Any:
    if "$ref" in schema:
        if registry is None:
            target, target_root = _resolve_local_ref(root, schema["$ref"]), root
        else:
            target, target_root = registry.resolve(schema["$ref"], root)
        return _canonicalize(value, target, target_root, registry)

    if "oneOf" in schema:
        branch = _select_branch(value, schema, root, registry, "oneOf")
        return _canonicalize(value, branch, root, registry)
    if "anyOf" in schema:
        branch = _select_branch(value, schema, root, registry, "anyOf")
        return _canonicalize(value, branch, root, registry)

    if isinstance(value, dict):
        properties = schema.get("properties", {})
        order = schema.get("x-canonical-order")
        if order is None:
            order = schema.get("required") or list(properties)
        result: dict[str, Any] = {}
        for key in order:
            if key in value:
                child_schema = properties.get(key, schema.get("additionalProperties", {}))
                if not isinstance(child_schema, dict):
                    child_schema = {}
                result[key] = _canonicalize(value[key], child_schema, root, registry)
        for key in sorted(set(value) - set(order)):
            child_schema = properties.get(key, schema.get("additionalProperties", {}))
            if not isinstance(child_schema, dict):
                child_schema = {}
            result[key] = _canonicalize(value[key], child_schema, root, registry)
        return result

    if isinstance(value, list):
        item_schema = schema.get("items", {})
        if not isinstance(item_schema, dict):
            item_schema = {}
        return [_canonicalize(item, item_schema, root, registry) for item in value]

    return value


def _canonical_bytes_for_schema(
    value: Any,
    schema: Mapping[str, Any],
    registry: SchemaRegistry,
    label: str,
) -> bytes:
    _reject_forbidden_material(value, label)
    _validate_against_schema(value, schema, label, registry)
    ordered = _canonicalize(value, schema, schema, registry)
    try:
        return json.dumps(
            ordered,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError, UnicodeEncodeError) as exc:
        raise DecodeError(f"{label} cannot be canonically encoded: {exc}") from exc


@dataclass(frozen=True)
class DeviceEventRef:
    """V2 device-local event identity; v1 stream/seq aliases are not accepted."""

    device_id: str
    local_seq: int
    schema_version: str = field(default=DEVICE_EVENT_REF_SCHEMA, init=False)

    def __post_init__(self) -> None:
        if not isinstance(self.device_id, str) or not self.device_id:
            raise ValueError("device_id must be a non-empty string")
        if isinstance(self.local_seq, bool) or not isinstance(self.local_seq, int):
            raise TypeError("local_seq must be an integer")
        if self.local_seq < 1:
            raise ValueError("local_seq must be positive")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "device_id": self.device_id,
            "local_seq": self.local_seq,
        }


@dataclass(frozen=True)
class DecodedClaim:
    """A decoded DecisionClaim with immutable canonical conclusion bytes."""

    slot: dict[str, Any]
    conclusion_type: str
    conclusion_bytes: bytes
    supersedes: DeviceEventRef | None = None
    schema_version: str = field(default=DECISION_CLAIM_SCHEMA, init=False)

    def __post_init__(self) -> None:
        if not isinstance(self.slot, dict):
            raise TypeError("slot must be an object")
        if self.conclusion_type not in CONTENT_TYPES:
            raise ValueError("conclusion_type must be bytes, text, or json")
        if not isinstance(self.conclusion_bytes, bytes):
            raise TypeError("conclusion_bytes must be immutable bytes")
        if self.supersedes is not None and not isinstance(self.supersedes, DeviceEventRef):
            raise TypeError("supersedes must be a v2 DeviceEventRef or None")
        if self.conclusion_type == "text":
            try:
                self.conclusion_bytes.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ValueError("text conclusion_bytes must be UTF-8") from exc
        if self.conclusion_type == "json":
            parsed = _load_json_bytes(self.conclusion_bytes, "json conclusion_bytes")
            if _canonical_json_bytes(parsed) != self.conclusion_bytes:
                raise ValueError("json conclusion_bytes must be canonical JSON")

    def to_dict(self) -> dict[str, Any]:
        if self.conclusion_type == "bytes":
            conclusion: dict[str, Any] = {
                "schema_version": DECISION_CONCLUSION_SCHEMA,
                "type": "bytes",
                "base64": _encode_base64(self.conclusion_bytes),
            }
        elif self.conclusion_type == "text":
            conclusion = {
                "schema_version": DECISION_CONCLUSION_SCHEMA,
                "type": "text",
                "text": self.conclusion_bytes.decode("utf-8"),
            }
        else:
            conclusion = {
                "schema_version": DECISION_CONCLUSION_SCHEMA,
                "type": "json",
                "value": _load_json_bytes(self.conclusion_bytes, "json conclusion_bytes"),
            }
        return {
            "schema_version": self.schema_version,
            "slot": dict(self.slot),
            "conclusion": conclusion,
            "supersedes": None if self.supersedes is None else self.supersedes.to_dict(),
        }

    def to_bytes(self) -> bytes:
        return _canonical_json_bytes(self.to_dict())


@dataclass(frozen=True)
class GoldenCase:
    name: str
    claim: DecodedClaim
    canonical_bytes: bytes


@dataclass(frozen=True)
class Contract:
    """Loaded Team B DecisionClaim schema and golden files."""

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
    ) -> "Contract":
        if root is None:
            raise ContractError(
                "claims-root 必给：治理包目录（决策声明 schema/golden 所在）按逻辑键取后传进来"
            )
        base = Path(root)
        schema_file = base / SCHEMA_FILENAME if schema_path is None else Path(schema_path)
        golden_file = base / GOLDEN_FILENAME if golden_path is None else Path(golden_path)
        try:
            schema_bytes = schema_file.read_bytes()
        except OSError as exc:
            raise ContractError(
                f"decision claim schema is missing or unreadable: {schema_file}"
            ) from exc
        try:
            golden_bytes = golden_file.read_bytes()
        except OSError as exc:
            raise ContractError(
                f"decision claim golden is missing or unreadable: {golden_file}"
            ) from exc
        try:
            schema = _load_json_bytes(schema_bytes, "decision claim schema")
        except DecodeError as exc:
            raise ContractError(str(exc)) from exc
        try:
            golden = _load_json_bytes(golden_bytes, "decision claim golden")
        except DecodeError as exc:
            raise ContractError(str(exc)) from exc

        if not isinstance(schema, dict) or schema.get("$id") != SCHEMA_ID:
            raise ContractError("decision claim schema has the wrong identity")
        schema_version = schema.get("properties", {}).get("schema_version", {})
        if schema_version.get("const") != DECISION_CLAIM_SCHEMA:
            raise ContractError("decision claim schema has the wrong version")
        if not isinstance(golden, dict):
            raise ContractError("decision claim golden must be an object")
        _require_contract_keys(
            golden,
            {"golden_schema", "claim_schema", "cases"},
            "decision claim golden",
        )
        if golden["golden_schema"] != GOLDEN_SCHEMA:
            raise ContractError("unsupported decision claim golden schema")
        if golden["claim_schema"] != DECISION_CLAIM_SCHEMA:
            raise ContractError("golden targets the wrong claim schema")

        contract = cls(
            schema=schema,
            golden=golden,
            schema_path=schema_file,
            golden_path=golden_file,
            schema_bytes=schema_bytes,
            golden_bytes=golden_bytes,
        )
        cases = golden["cases"]
        if not isinstance(cases, list) or not cases:
            raise ContractError("decision claim golden has no cases")
        names: set[str] = set()
        covered_types: set[str] = set()
        covered_supersedes = False
        for index, case in enumerate(cases):
            label = f"golden case {index}"
            _require_contract_keys(case, {"name", "claim", "canonical_base64"}, label)
            name = case["name"]
            if not isinstance(name, str) or not name or name in names:
                raise ContractError("golden case names must be distinct non-empty strings")
            names.add(name)
            try:
                claim = _decode_claim_value(case["claim"], contract)
                expected = _decode_base64(
                    case["canonical_base64"], f"{label} canonical_base64"
                )
            except DecisionClaimGoldenError as exc:
                raise ContractError(f"{label}: {exc}") from exc
            if claim.to_bytes() != expected:
                raise ContractError(f"{label} canonical bytes do not match")
            try:
                decoded = decode_claim(expected, contract)
            except DecisionClaimGoldenError as exc:
                raise ContractError(f"{label} cannot be decoded: {exc}") from exc
            if decoded.to_dict() != claim.to_dict():
                raise ContractError(f"{label} decode/encode round-trip differs")
            covered_types.add(claim.conclusion_type)
            covered_supersedes = covered_supersedes or claim.supersedes is not None

        if covered_types != CONTENT_TYPES:
            raise ContractError("golden must cover bytes, text, and json conclusions")
        if not covered_supersedes:
            raise ContractError("golden must cover a v2 supersedes reference")
        return contract

    def assert_available(self) -> None:
        for path, expected in (
            (self.schema_path, self.schema_bytes),
            (self.golden_path, self.golden_bytes),
        ):
            try:
                actual = path.read_bytes()
            except OSError as exc:
                raise ContractError(
                    f"decision claim contract file is missing or unreadable: {path}"
                ) from exc
            if actual != expected:
                raise ContractError(
                    f"decision claim contract file changed after load: {path}"
                )


def _require_contract_keys(
    value: Any,
    expected: set[str],
    label: str,
) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ContractError(f"{label} must be an object")
    actual = set(value)
    if actual != expected:
        missing = sorted(expected - actual)
        unknown = sorted(actual - expected)
        raise ContractError(
            f"{label} keys do not match; missing={missing}, unknown={unknown}"
        )
    return value


def _decode_slot(value: Any) -> dict[str, Any]:
    slot = _require_exact_keys(
        value,
        {"schema_version", "entity_kind", "entity_id", "slot_name"},
        "slot",
    )
    if slot["schema_version"] != DECISION_SLOT_SCHEMA:
        raise DecodeError("unsupported decision slot schema")
    for field_name in ("entity_kind", "entity_id", "slot_name"):
        if not isinstance(slot[field_name], str) or not slot[field_name]:
            raise DecodeError(f"slot.{field_name} must be a non-empty string")
    return dict(slot)


def _decode_supersedes(value: Any) -> DeviceEventRef | None:
    if value is None:
        return None
    ref = _require_exact_keys(
        value,
        {"schema_version", "device_id", "local_seq"},
        "supersedes",
    )
    if ref["schema_version"] != DEVICE_EVENT_REF_SCHEMA:
        raise DecodeError("unsupported supersedes ref schema")
    try:
        return DeviceEventRef(ref["device_id"], ref["local_seq"])
    except (TypeError, ValueError) as exc:
        raise DecodeError(f"invalid supersedes ref: {exc}") from exc


def _decode_claim_value(value: Any, contract: Contract) -> DecodedClaim:
    _reject_forbidden_material(value)
    _validate_against_schema(value, contract.schema, "claim")
    claim = _require_exact_keys(
        value,
        {"schema_version", "slot", "conclusion", "supersedes"},
        "claim",
    )
    if claim["schema_version"] != DECISION_CLAIM_SCHEMA:
        raise DecodeError("unsupported decision claim schema")

    slot = _decode_slot(claim["slot"])
    raw_conclusion = claim["conclusion"]
    if not isinstance(raw_conclusion, dict):
        raise DecodeError("conclusion must be an object")
    conclusion_type = raw_conclusion.get("type")
    if conclusion_type == "bytes":
        _require_exact_keys(
            raw_conclusion,
            {"schema_version", "type", "base64"},
            "bytes conclusion",
        )
        if raw_conclusion["schema_version"] != DECISION_CONCLUSION_SCHEMA:
            raise DecodeError("unsupported conclusion schema")
        conclusion_bytes = _decode_base64(raw_conclusion["base64"], "base64")
    elif conclusion_type == "text":
        _require_exact_keys(
            raw_conclusion,
            {"schema_version", "type", "text"},
            "text conclusion",
        )
        if raw_conclusion["schema_version"] != DECISION_CONCLUSION_SCHEMA:
            raise DecodeError("unsupported conclusion schema")
        try:
            conclusion_bytes = raw_conclusion["text"].encode("utf-8")
        except (AttributeError, UnicodeEncodeError) as exc:
            raise DecodeError("text conclusion is not valid UTF-8") from exc
    elif conclusion_type == "json":
        _require_exact_keys(
            raw_conclusion,
            {"schema_version", "type", "value"},
            "json conclusion",
        )
        if raw_conclusion["schema_version"] != DECISION_CONCLUSION_SCHEMA:
            raise DecodeError("unsupported conclusion schema")
        conclusion_bytes = _canonical_json_bytes(raw_conclusion["value"])
    else:
        raise DecodeError("unsupported conclusion type")

    supersedes = _decode_supersedes(claim["supersedes"])
    return DecodedClaim(
        slot=slot,
        conclusion_type=conclusion_type,
        conclusion_bytes=conclusion_bytes,
        supersedes=supersedes,
    )


def decode_claim(raw: bytes, contract: Contract) -> DecodedClaim:
    """Decode one DecisionClaim and require its input bytes to be canonical."""

    if not isinstance(raw, bytes):
        raise TypeError("claim bytes must be immutable bytes")
    if not isinstance(contract, Contract):
        raise TypeError("contract must be an independent Contract")
    contract.assert_available()
    value = _load_json_bytes(raw, "claim")
    claim = _decode_claim_value(value, contract)
    if claim.to_bytes() != raw:
        raise DecodeError("claim bytes are not canonical DecisionClaim v2")
    return claim


def decode_golden(contract: Contract) -> tuple[GoldenCase, ...]:
    """Independently decode and byte-compare every DecisionClaim golden case."""

    if not isinstance(contract, Contract):
        raise TypeError("contract must be an independent Contract")
    contract.assert_available()
    result: list[GoldenCase] = []
    for case in contract.golden["cases"]:
        claim = _decode_claim_value(case["claim"], contract)
        expected = _decode_base64(case["canonical_base64"], "canonical_base64")
        canonical = claim.to_bytes()
        if canonical != expected:
            raise ContractError(f"{case['name']}: canonical bytes do not match golden")
        decoded = decode_claim(expected, contract)
        if decoded.to_dict() != claim.to_dict():
            raise ContractError(f"{case['name']}: decode/encode round-trip differs")
        result.append(GoldenCase(case["name"], decoded, canonical))
    return tuple(result)


@dataclass(frozen=True)
class DecodedVector:
    id: str
    kind: str
    value: Mapping[str, Any]
    canonical_bytes: bytes
    independent_decode: Mapping[str, Any]


@dataclass(frozen=True)
class GoldenContract:
    """All schema/golden inputs required by supplemental ruling R6 item 6."""

    claims: Contract
    registry: SchemaRegistry
    main: Mapping[str, Any]
    control: Mapping[str, Any]
    artifacts_root: Path
    main_path: Path
    control_path: Path
    main_bytes: bytes
    control_bytes: bytes
    schema_bytes: Mapping[Path, bytes]

    @classmethod
    def load(
        cls,
        artifacts: str | Path | None = None,
        claims_root: str | Path | None = None,
    ) -> "GoldenContract":
        if artifacts is None:
            if DEFAULT_ARTIFACTS is None:
                raise ContractError(
                    "artifacts root is required (pass --artifacts / artifacts=...)"
                )
            base = DEFAULT_ARTIFACTS
        else:
            base = Path(artifacts)
        claims = Contract.load(claims_root)
        schema_dir = base / "schemas"
        schema_paths = sorted(schema_dir.glob("*.schema.json"))
        if not schema_paths:
            raise ContractError(f"no contract schemas found: {schema_dir}")
        schemas: dict[Path, Mapping[str, Any]] = {}
        schema_bytes: dict[Path, bytes] = {}
        for path in schema_paths:
            try:
                raw = path.read_bytes()
            except OSError as exc:
                raise ContractError(f"schema is missing or unreadable: {path}") from exc
            try:
                schema = _load_json_bytes(raw, f"schema {path.name}")
            except DecodeError as exc:
                raise ContractError(str(exc)) from exc
            if not isinstance(schema, dict):
                raise ContractError(f"schema must be an object: {path}")
            schemas[path] = schema
            schema_bytes[path] = raw
        registry = SchemaRegistry(schemas)

        main_path = base / "golden-vectors.json"
        control_path = base / "z2-control-golden.json"
        try:
            main_bytes = main_path.read_bytes()
        except OSError as exc:
            raise ContractError(f"main golden is missing or unreadable: {main_path}") from exc
        try:
            control_bytes = control_path.read_bytes()
        except OSError as exc:
            raise ContractError(f"control golden is missing or unreadable: {control_path}") from exc
        try:
            main = _load_json_bytes(main_bytes, "main golden")
        except DecodeError as exc:
            raise ContractError(str(exc)) from exc
        try:
            control = _load_json_bytes(control_bytes, "control golden")
        except DecodeError as exc:
            raise ContractError(str(exc)) from exc
        if not isinstance(main, dict) or not isinstance(control, dict):
            raise ContractError("golden files must contain objects")
        if main.get("schema_version") != MAIN_SCHEMA_VERSION:
            raise ContractError("unsupported main golden schema")
        if main.get("ref_scope") != "single_reconcile_request":
            raise ContractError("main golden must label single_reconcile_request refs")
        if main.get("digest_mode") != "forbidden":
            raise ContractError("main golden must declare digest_mode=forbidden")
        groups = main.get("groups")
        if not isinstance(groups, list) or [item.get("name") for item in groups] != [
            "bytes",
            "text",
            "json",
        ]:
            raise ContractError("main golden must contain bytes/text/json groups in order")
        examples = main.get("contract_examples")
        if not isinstance(examples, dict) or set(examples) != CONTRACT_EXAMPLE_NAMES:
            raise ContractError("main golden must contain exactly the 16 contract examples")
        if control.get("schema_version") != CONTROL_SCHEMA_VERSION:
            raise ContractError("unsupported control golden schema")
        if control.get("checkpoint_ref_scope") != "single_i1_device_database":
            raise ContractError("control golden must label device-database checkpoint refs")
        if control.get("package_inventory_ref_scope") != "single_reconcile_request":
            raise ContractError("control golden must separately label request-scoped refs")
        if control.get("digest_mode") != "forbidden":
            raise ContractError("control golden must declare digest_mode=forbidden")
        vectors = control.get("vectors")
        if not isinstance(vectors, list) or {item.get("id") for item in vectors} != CONTROL_VECTOR_IDS:
            raise ContractError("control golden must contain exactly the 19 required vectors")
        if len(vectors) != len(CONTROL_VECTOR_IDS):
            raise ContractError("control golden vector ids must be unique")

        contract = cls(
            claims=claims,
            registry=registry,
            main=main,
            control=control,
            artifacts_root=base,
            main_path=main_path,
            control_path=control_path,
            main_bytes=main_bytes,
            control_bytes=control_bytes,
            schema_bytes=schema_bytes,
        )
        # Load is fail-closed: a bad golden is rejected before callers can use it.
        try:
            decode_all(contract)
        except DecisionClaimGoldenError as exc:
            raise ContractError(f"golden validation failed: {exc}") from exc
        return contract

    def assert_available(self) -> None:
        self.claims.assert_available()
        for path, expected in self.schema_bytes.items():
            try:
                actual = path.read_bytes()
            except OSError as exc:
                raise ContractError(f"schema is missing or unreadable: {path}") from exc
            if actual != expected:
                raise ContractError(f"schema changed after load: {path}")
        for path, expected in (
            (self.main_path, self.main_bytes),
            (self.control_path, self.control_bytes),
        ):
            try:
                actual = path.read_bytes()
            except OSError as exc:
                raise ContractError(f"golden is missing or unreadable: {path}") from exc
            if actual != expected:
                raise ContractError(f"golden changed after load: {path}")


def _schema_by_id(contract: GoldenContract, schema_id: str) -> Mapping[str, Any]:
    try:
        return contract.registry.by_id[schema_id][0]
    except KeyError as exc:
        raise ContractError(f"required schema is absent: {schema_id}") from exc


def _schema_by_filename(contract: GoldenContract, filename: str) -> Mapping[str, Any]:
    try:
        return contract.registry.by_filename[filename][0]
    except KeyError as exc:
        raise ContractError(f"required schema is absent: {filename}") from exc


def _compare_independent(
    label: str,
    expected: Mapping[str, Any],
    actual: Mapping[str, Any],
) -> None:
    if actual != expected:
        raise ContractError(f"{label}: independent_decode differs from rebuilt value")


def _generic_vector(
    vector_id: str,
    kind: str,
    value: Mapping[str, Any],
    canonical_base64: str,
    independent_decode: Mapping[str, Any],
    schema: Mapping[str, Any],
    contract: GoldenContract,
    derived: Mapping[str, Any] | None = None,
) -> DecodedVector:
    canonical = _canonical_bytes_for_schema(
        value, schema, contract.registry, vector_id
    )
    expected = _decode_base64(canonical_base64, f"{vector_id} canonical_base64")
    if canonical != expected:
        raise ContractError(f"{vector_id}: canonical bytes do not match golden")
    actual = {
        key: value[key]
        for key in independent_decode
        if key in value
    }
    actual["canonical_base64"] = _encode_base64(canonical)
    if derived:
        actual.update(derived)
    _compare_independent(vector_id, independent_decode, actual)
    return DecodedVector(vector_id, kind, value, canonical, actual)


def _validate_event_type(value: str, contract: GoldenContract) -> None:
    if not EVENT_TYPE.fullmatch(value):
        raise DecodeError(f"invalid event_type: {value!r}")
    registry = contract.main["event_type_registry"]["value"]
    if registry.get("inference") != "forbidden":
        raise ContractError("event type registry must forbid inference")
    if value in registry.get("control_event_types", []):
        raise DecodeError(f"control event_type cannot be a business event: {value}")


def _validate_append(
    value: Mapping[str, Any], schema: Mapping[str, Any], contract: GoldenContract
) -> None:
    _validate_against_schema(value, schema, "append envelope", contract.registry)
    _validate_event_type(value["event_type"], contract)
    content = _decode_base64(value["content_base64"], "append content_base64")
    if value["content_type"] == "text":
        content.decode("utf-8")
    elif value["content_type"] == "json":
        _load_json_bytes(content, "append json content")
    expected_state = "APPLYING" if value["external"] else "COMMITTED"
    if value["state"] != expected_state:
        raise DecodeError("append external/state combination is invalid")


def _decode_page(
    page: Mapping[str, Any],
    schema: Mapping[str, Any],
    contract: GoldenContract,
    label: str,
) -> tuple[Mapping[str, Any], bytes, bytes, Mapping[str, Any]]:
    page_bytes = _decode_base64(page["page_base64"], f"{label} page_base64")
    header = page["header"]
    schema_version = header["schema_version"]
    if schema_version == "i2-event-page/v2":
        magic = NATIVE_PAGE_MAGIC
    elif schema_version == "i2-projected-event-page/v2":
        magic = PROJECTED_PAGE_MAGIC
    else:
        raise DecodeError(f"{label}: unsupported page schema")
    if not page_bytes.startswith(magic):
        raise DecodeError(f"{label}: bad page magic")
    offset = len(magic)
    if len(page_bytes) < offset + 8:
        raise DecodeError(f"{label}: truncated page header length")
    header_length = struct.unpack(">Q", page_bytes[offset : offset + 8])[0]
    offset += 8
    if len(page_bytes) < offset + header_length:
        raise DecodeError(f"{label}: truncated page header")
    header_bytes = page_bytes[offset : offset + header_length]
    offset += header_length
    payload = page_bytes[offset:]
    decoded_header = _load_json_bytes(header_bytes, f"{label} header")
    if decoded_header != header:
        raise DecodeError(f"{label}: page header differs from golden value")
    rebuilt_header = _canonical_bytes_for_schema(
        header, schema, contract.registry, f"{label} header"
    )
    if rebuilt_header != header_bytes:
        raise DecodeError(f"{label}: page header is not canonical")
    expected_header = _decode_base64(
        page["header_canonical_base64"], f"{label} header_canonical_base64"
    )
    if rebuilt_header != expected_header:
        raise DecodeError(f"{label}: header bytes do not match golden")
    content = _decode_base64(page["content_base64"], f"{label} content_base64")
    if payload != content:
        raise DecodeError(f"{label}: page payload differs from content_base64")
    if header["content_length"] != len(payload):
        raise DecodeError(f"{label}: content_length mismatch")
    rebuilt_page = magic + struct.pack(">Q", len(rebuilt_header)) + rebuilt_header + payload
    if rebuilt_page != page_bytes:
        raise DecodeError(f"{label}: page round-trip differs")
    if header["content_type"] == "text":
        payload.decode("utf-8")
    elif header["content_type"] == "json":
        _load_json_bytes(payload, f"{label} json payload")

    if schema_version == "i2-projected-event-page/v2":
        anchor = header["source_anchor"]
        resolution = header["resolution"]
        if anchor["state"] != "APPLYING" or resolution["state"] != "COMMITTED":
            raise DecodeError(f"{label}: invalid source/resolution states")
        if resolution["device_id"] != anchor["device_id"]:
            raise DecodeError(f"{label}: resolution device mismatch")
        if resolution["stream"] != anchor["stream"]:
            raise DecodeError(f"{label}: resolution stream mismatch")
        if resolution["events_id"] <= anchor["events_id"]:
            raise DecodeError(f"{label}: resolution is not later than source")
        if resolution["seq"] <= anchor["seq"]:
            raise DecodeError(f"{label}: resolution seq is not later than source")
        if resolution["time"] < header["time"]:
            raise DecodeError(f"{label}: resolution predates source")
        if resolution["content_type"] != "json":
            raise DecodeError(f"{label}: resolution content_type must be json")
        expected_op = anchor["op_id"] + RESOLUTION_NAMESPACE + "COMMITTED"
        if resolution["op_id"] != expected_op:
            raise DecodeError(f"{label}: resolution op_id binding mismatch")
        resolution_content = _decode_base64(
            resolution["content_base64"], f"{label} resolution content_base64"
        )
        resolution_value = _load_json_bytes(resolution_content, f"{label} resolution")
        if resolution_value.get("external_resolution") != "COMMITTED":
            raise DecodeError(f"{label}: resolution state content mismatch")
        if resolution_value.get("target_op_id") != anchor["op_id"]:
            raise DecodeError(f"{label}: resolution target_op_id mismatch")
        if resolution["content_length"] != len(resolution_content):
            raise DecodeError(f"{label}: resolution content_length mismatch")

    independent = {
        key: header[key]
        for key in page.get("independent_decode", {})
        if key in header
    }
    independent["content_base64"] = page["content_base64"]
    independent["reserialized_page_base64"] = _encode_base64(rebuilt_page)
    if schema_version == "i2-projected-event-page/v2":
        independent["source_anchor_events_id"] = header["source_anchor"]["events_id"]
        independent["resolution_events_id"] = header["resolution"]["events_id"]
        independent["resolution_state"] = header["resolution"]["state"]
        independent["resolution_content_base64"] = header["resolution"]["content_base64"]
    return header, payload, rebuilt_page, independent


def _validate_checkpoint(
    value: Mapping[str, Any], schema: Mapping[str, Any], contract: GoldenContract
) -> None:
    _validate_against_schema(value, schema, "checkpoint control", contract.registry)
    if value["scope"] != PROJECTION_SCOPE:
        raise DecodeError("checkpoint scope mismatch")
    if value["checkpoint_ref"]["source_id"] != value["device_id"]:
        raise DecodeError("checkpoint_ref source/device mismatch")
    if value["inventory_ref"]["source_id"] != value["device_id"]:
        raise DecodeError("inventory_ref source/device mismatch")


def _validate_control_request(
    value: Mapping[str, Any], schema: Mapping[str, Any], contract: GoldenContract
) -> None:
    _validate_against_schema(value, schema, "control request", contract.registry)
    # R6: I1 transports Team B bytes/refs only; it must not define slot fields.
    for slot in value["decision_slots"]:
        if set(slot) & {"entity_kind", "entity_id", "slot_name"}:
            raise DecodeError("I1 control request contains Team B slot business fields")
        if "content_base64" in slot:
            _decode_base64(slot["content_base64"], "decision slot content_base64")
    if value["action"] == "checkpoint":
        if value["checkpoint_ref"]["source_id"] != value["device_id"]:
            raise DecodeError("checkpoint_ref source/device mismatch")
        if value["inventory_ref"]["source_id"] != value["device_id"]:
            raise DecodeError("inventory_ref source/device mismatch")
        ordered_ref = {
            "copy_id": value["checkpoint_ref"]["copy_id"],
            "source_id": value["checkpoint_ref"]["source_id"],
            "local_id": value["checkpoint_ref"]["local_id"],
        }
        expected_control_id = "checkpoint:" + json.dumps(
            ordered_ref, ensure_ascii=False, separators=(",", ":")
        )
        if value["control_id"] != expected_control_id:
            raise DecodeError("checkpoint control_id binding mismatch")


def _validate_z4_records(examples: Mapping[str, Mapping[str, Any]]) -> None:
    intent = examples["authorization_consume_intent"]
    result = examples["authorization_consume_result"]
    compensation = examples["authorization_consume_compensation"]
    for record in (result, compensation):
        if record["intent_control_ref"] != intent["control_ref"]:
            raise DecodeError("Z4 intent_control_ref binding mismatch")
        for key in ("device_id", "grant_ref", "operation_id", "attempt"):
            if record[key] != intent[key]:
                raise DecodeError(f"Z4 {key} binding mismatch")
    if result["status"] == "CONSUMED" and not result["consumed"]:
        raise DecodeError("Z4 CONSUMED result must have consumed=true")
    if result["status"] != "CONSUMED" and result["consumed"]:
        raise DecodeError("Z4 non-CONSUMED result must have consumed=false")
    if compensation["confirmed"] != (compensation["rollback_outcome"] == "true"):
        raise DecodeError("Z4 compensation confirmation mismatch")
    if compensation["confirmed"] and compensation["reason_code"] != "compensation_confirmed":
        raise DecodeError("Z4 confirmed compensation reason mismatch")
    if not compensation["confirmed"] and compensation["reason_code"] != "compensation_unknown":
        raise DecodeError("Z4 unconfirmed compensation must be unknown")


def _validate_i4_examples(examples: Mapping[str, Mapping[str, Any]]) -> None:
    allow_request = examples["i4_allow_request"]
    nonallow_request = examples["i4_nonallow_request"]
    if allow_request["authorization"] != examples["i4_allow_binding"]:
        raise DecodeError("I4 ALLOW request/binding mismatch")
    if nonallow_request["authorization"] != examples["i4_deny_binding"]:
        raise DecodeError("I4 non-ALLOW request/binding mismatch")
    if allow_request["request_kind"] != "allow":
        raise DecodeError("I4 ALLOW request kind mismatch")
    if nonallow_request["request_kind"] != "non_allow":
        raise DecodeError("I4 non-ALLOW request kind mismatch")
    if nonallow_request["authorization"]["status"] not in {"DENY", "UNKNOWN"}:
        raise DecodeError("I4 non-ALLOW request has ALLOW authorization")
    for forbidden in ("execution", "evidence_face_id", "evidence_refs", "required_check_ids"):
        if forbidden in nonallow_request:
            raise DecodeError(f"I4 non-ALLOW request forbids {forbidden}")
    allow_conclusion = examples["i4_allow_conclusion"]
    nonallow_conclusion = examples["i4_nonallow_conclusion"]
    if allow_conclusion["request_id"] != allow_request["request_id"]:
        raise DecodeError("I4 ALLOW conclusion/request mismatch")
    if nonallow_conclusion["request_id"] != nonallow_request["request_id"]:
        raise DecodeError("I4 non-ALLOW conclusion/request mismatch")
    if allow_conclusion["state"] == "accepted":
        # The current v0.4 golden still carries empty evidence/command arrays;
        # supplemental R7's non-empty schema/golden correction is a separate
        # Team A rework item.  This decoder validates the bytes that exist now
        # and still enforces the declared reconciliation state.
        if any(item["state"] != "MATCH" for item in allow_conclusion["reconciliations"]):
            raise DecodeError("I4 accepted conclusion requires reconciliation=MATCH")
    for forbidden in (
        "execution_ref",
        "evidence_face_id",
        "checks",
        "command_records",
        "reconciliations",
    ):
        if forbidden in nonallow_conclusion:
            raise DecodeError(f"I4 non-ALLOW conclusion forbids {forbidden}")


def _validate_package(
    value: Mapping[str, Any],
    schema: Mapping[str, Any],
    contract: GoldenContract,
    group_page: Mapping[str, Any],
    checkpoint: Mapping[str, Any],
    examples: Mapping[str, Mapping[str, Any]],
) -> Mapping[str, Any]:
    _validate_against_schema(value, schema, "event package", contract.registry)
    inventory = value["inventory"]
    records = value["records"]
    entries = inventory["entries"]
    if value["device_id"] != inventory["device_id"]:
        raise DecodeError("package/inventory device mismatch")
    if value["scope"] != inventory["scope"] or value["scope"] != PROJECTION_SCOPE:
        raise DecodeError("package/inventory scope mismatch")
    if value["through_local_seq"] != inventory["through_local_seq"]:
        raise DecodeError("package/inventory through_local_seq mismatch")
    if len(records) != len(entries) or len(records) != inventory["record_count"]:
        raise DecodeError("package record/entry/count mismatch")
    if value["through_local_seq"] != len(records):
        raise DecodeError("package through_local_seq/count mismatch")
    if inventory["total_page_bytes"] != sum(item["page_byte_length"] for item in records):
        raise DecodeError("inventory total_page_bytes mismatch")

    identities: set[tuple[str, str, int]] = set()
    op_ids: set[str] = set()
    anchors: set[tuple[str, int]] = set()
    by_ref: dict[tuple[str, int], Mapping[str, Any]] = {}
    page_headers: list[Mapping[str, Any]] = []
    for index, (record, entry) in enumerate(zip(records, entries), start=1):
        if record["local_seq"] != index or entry["local_seq"] != index:
            raise DecodeError("package local_seq must be contiguous and ordered")
        if record["device_id"] != value["device_id"] or entry["device_id"] != value["device_id"]:
            raise DecodeError("package record/entry device mismatch")
        identity = (record["device_id"], record["stream"], record["seq"])
        if identity in identities:
            raise DecodeError("duplicate business identity in package")
        identities.add(identity)
        if record["op_id"] in op_ids:
            raise DecodeError("duplicate op_id in package")
        op_ids.add(record["op_id"])
        if RESOLUTION_NAMESPACE in record["op_id"]:
            raise DecodeError("resolution op_id cannot be a business record")
        for key in ("device_id", "local_seq", "stream", "seq", "page_byte_length", "parent_refs"):
            if entry[key] != record[key]:
                raise DecodeError(f"inventory entry {key} mismatch")
        page_bytes = _decode_base64(record["page_base64"], "record page_base64")
        if len(page_bytes) != record["page_byte_length"]:
            raise DecodeError("record page_byte_length mismatch")
        page_schema = _schema_by_filename(
            contract,
            "i2-event-page-v2.schema.json"
            if record["page_schema"] == "i2-event-page/v2"
            else "i2-projected-event-page-v2.schema.json",
        )
        # Decode the record page directly; the group page supplies the expected
        # header/canonical bytes for the one-record golden packages.
        magic = NATIVE_PAGE_MAGIC if record["page_schema"] == "i2-event-page/v2" else PROJECTED_PAGE_MAGIC
        if not page_bytes.startswith(magic):
            raise DecodeError("record page magic mismatch")
        offset = len(magic)
        header_length = struct.unpack(">Q", page_bytes[offset : offset + 8])[0]
        offset += 8
        header_bytes = page_bytes[offset : offset + header_length]
        payload = page_bytes[offset + header_length :]
        header = _load_json_bytes(header_bytes, "record page header")
        if header["schema_version"] != record["page_schema"]:
            raise DecodeError("record page_schema mismatch")
        rebuilt_header = _canonical_bytes_for_schema(
            header, page_schema, contract.registry, "record page header"
        )
        if rebuilt_header != header_bytes:
            raise DecodeError("record page header is not canonical")
        if payload != _decode_base64(record["content_base64"], "record content_base64"):
            raise DecodeError("record content/page payload mismatch")
        if header["content_length"] != len(payload):
            raise DecodeError("record content_length mismatch")
        if magic + struct.pack(">Q", len(rebuilt_header)) + rebuilt_header + payload != page_bytes:
            raise DecodeError("record page round-trip mismatch")
        if record["external"] != header["external"]:
            raise DecodeError("record/header external mismatch")
        if record["state"] != header["state"]:
            raise DecodeError("record/header state mismatch")
        if record["event_type"] != header["event_type"]:
            raise DecodeError("record/header event_type mismatch")
        if record["parent_refs"] != header["parents"]:
            raise DecodeError("record/header parents mismatch")
        if record["page_schema"] == "i2-projected-event-page/v2":
            anchor = header["source_anchor"]
            anchor_key = (anchor["device_id"], anchor["events_id"])
            if anchor_key in anchors:
                raise DecodeError("duplicate projected anchor in package")
            anchors.add(anchor_key)
        page_headers.append(header)
        by_ref[(record["device_id"], record["local_seq"])] = record

    if len(page_headers) == 1:
        if page_headers[0] != group_page["header"]:
            raise DecodeError("package page differs from group page")
        if records[0]["page_base64"] != group_page["page_base64"]:
            raise DecodeError("package page bytes differ from group page")

    for record in records:
        for parent in record["parent_refs"]:
            key = (parent["device_id"], parent["local_seq"])
            if key not in by_ref:
                raise DecodeError("package parent is missing")
            if parent["local_seq"] >= record["local_seq"]:
                raise DecodeError("package parent is not earlier")
            if parent["device_id"] != record["device_id"]:
                raise DecodeError("package parent crosses devices")

    z4_by_type = {
        "authorization.consume.intent": examples["authorization_consume_intent"],
        "authorization.consume.result": examples["authorization_consume_result"],
        "authorization.consume.compensation": examples["authorization_consume_compensation"],
    }
    seen_control_refs: set[str] = set()
    checkpoint_refs: list[Mapping[str, Any]] = []
    for control_ref in value["control_refs"]:
        marker = _canonical_json_bytes(control_ref["control_ref"]).decode("utf-8")
        if marker in seen_control_refs:
            raise DecodeError("duplicate control_ref in package")
        seen_control_refs.add(marker)
        if control_ref["control_type"] == "checkpoint":
            if control_ref["control_ref"] != checkpoint["checkpoint_ref"]:
                raise DecodeError("checkpoint control_ref does not resolve to real record")
            binding = control_ref["binding"]
            for key in ("device_id", "scope", "through_local_seq", "inventory_ref"):
                if binding[key] != checkpoint[key]:
                    raise DecodeError(f"checkpoint control binding {key} mismatch")
            checkpoint_refs.append(control_ref["control_ref"])
        else:
            record = z4_by_type.get(control_ref["control_type"])
            if record is None:
                raise DecodeError("unsupported package control_ref type")
            if control_ref["control_ref"] != record["control_ref"]:
                raise DecodeError("Z4 control_ref does not resolve to real record")
            intent = examples["authorization_consume_intent"]
            binding = control_ref["binding"]
            expected = {
                "device_id": record["device_id"],
                "grant_ref": record["grant_ref"],
                "operation_id": record["operation_id"],
                "attempt": record["attempt"],
                "business_op_id": intent["business_op_id"],
            }
            if binding != expected:
                raise DecodeError("Z4 control binding mismatch")

    expected_control_types = {"checkpoint"}
    if len(page_headers) == 1 and page_headers[0]["schema_version"] == "i2-projected-event-page/v2":
        expected_control_types.update(z4_by_type)
    if {item["control_type"] for item in value["control_refs"]} != expected_control_types:
        raise DecodeError("package control_ref coverage mismatch")

    return {
        "schema_version": value["schema_version"],
        "device_id": value["device_id"],
        "scope": value["scope"],
        "through_local_seq": value["through_local_seq"],
        "record_count": len(records),
        "inventory_record_count": inventory["record_count"],
        "inventory_total_page_bytes": inventory["total_page_bytes"],
        "control_ref_count": len(value["control_refs"]),
        "checkpoint_ref": checkpoint_refs[0],
        "record_identities": [
            {
                "device_id": record["device_id"],
                "local_seq": record["local_seq"],
                "stream": record["stream"],
                "seq": record["seq"],
                "page_schema": record["page_schema"],
                "external": record["external"],
            }
            for record in records
        ],
        "reserialized_package_base64": _encode_base64(
            _canonical_bytes_for_schema(value, schema, contract.registry, "event package")
        ),
    }


def _decode_contract_examples(contract: GoldenContract) -> dict[str, DecodedVector]:
    schema_ids = {
        "ledger_control_request": "urn:sihankor:ledger-control-request-v1",
        "authorization_consume_intent": "urn:sihankor:authorization-consume-intent-v1",
        "authorization_consume_result": "urn:sihankor:authorization-consume-result-v1",
        "authorization_consume_compensation": "urn:sihankor:authorization-consume-compensation-v1",
        "i4_allow_binding": "urn:sihankor:i4-authorization-binding-v2",
        "i4_deny_binding": "urn:sihankor:i4-authorization-binding-v2",
        "i4_unknown_binding": "urn:sihankor:i4-authorization-binding-v2",
        "i4_allow_request": "urn:sihankor:i4-acceptance-request-v2",
        "i4_nonallow_request": "urn:sihankor:i4-acceptance-request-v2",
        "i4_allow_conclusion": "urn:sihankor:i4-acceptance-conclusion-v2",
        "i4_nonallow_conclusion": "urn:sihankor:i4-acceptance-conclusion-v2",
        "decision_claim_bytes_without_supersedes": "urn:sihankor:i2-decision-claim-v2",
        "decision_claim_text_with_supersedes": "urn:sihankor:i2-decision-claim-v2",
        "decision_claim_json_with_supersedes": "urn:sihankor:i2-decision-claim-v2",
        "decision_claim_bytes_with_supersedes": "urn:sihankor:i2-decision-claim-v2",
        "freeze_receipt_accepted": "urn:sihankor:freeze-receipt-v1",
    }
    result: dict[str, DecodedVector] = {}
    for name in sorted(CONTRACT_EXAMPLE_NAMES):
        item = contract.main["contract_examples"][name]
        if name.startswith("decision_claim_"):
            case_name = name.removeprefix("decision_claim_").replace("_", "-")
            case = next(case for case in contract.claims.golden["cases"] if case["name"] == case_name)
            if item["value"] != case["claim"]:
                raise ContractError(f"contract:{name}: value differs from DecisionClaim golden")
            claim = _decode_claim_value(item["value"], contract.claims)
            canonical = claim.to_bytes()
            expected = _decode_base64(item["canonical_base64"], f"contract:{name} canonical_base64")
            if canonical != expected:
                raise ContractError(f"contract:{name}: canonical bytes do not match golden")
            if decode_claim(expected, contract.claims).to_dict() != claim.to_dict():
                raise ContractError(f"contract:{name}: DecisionClaim round-trip differs")
            actual = {key: item["value"][key] for key in item["independent_decode"] if key in item["value"]}
            actual["canonical_base64"] = _encode_base64(canonical)
            _compare_independent(f"contract:{name}", item["independent_decode"], actual)
            result[name] = DecodedVector(f"contract:{name}", "contract_example", item["value"], canonical, actual)
        else:
            vector = _generic_vector(
                f"contract:{name}",
                "contract_example",
                item["value"],
                item["canonical_base64"],
                item["independent_decode"],
                _schema_by_id(contract, schema_ids[name]),
                contract,
            )
            result[name] = vector
    examples = {name: vector.value for name, vector in result.items()}
    _validate_control_request(
        examples["ledger_control_request"],
        _schema_by_id(contract, "urn:sihankor:ledger-control-request-v1"),
        contract,
    )
    _validate_z4_records(examples)
    _validate_i4_examples(examples)
    return result


def _decode_main(contract: GoldenContract) -> tuple[DecodedVector, ...]:
    result: list[DecodedVector] = []
    examples = _decode_contract_examples(contract)
    append_schema = _schema_by_id(contract, "urn:sihankor:append-envelope-v1")
    page_schema = _schema_by_filename(contract, "i2-event-page-v2.schema.json")
    projected_schema = _schema_by_filename(contract, "i2-projected-event-page-v2.schema.json")
    checkpoint_schema = _schema_by_id(contract, "urn:sihankor:i1-checkpoint-control-v1")
    checkpoint_receipt_schema = _schema_by_id(contract, "urn:sihankor:checkpoint-receipt-v1")
    package_schema = _schema_by_id(contract, "urn:sihankor:i2-event-package-v2")

    registry_vector = contract.main["event_type_registry"]
    result.append(
        _generic_vector(
            "event_type_registry",
            "event_type_registry",
            registry_vector["value"],
            registry_vector["canonical_base64"],
            registry_vector["independent_decode"],
            _schema_by_id(contract, "urn:sihankor:event-type-registry-v1"),
            contract,
        )
    )
    legacy_map = contract.main["legacy_event_type_map"]
    result.append(
        _generic_vector(
            "legacy_event_type_map",
            "legacy_event_type_map",
            legacy_map["value"],
            legacy_map["canonical_base64"],
            legacy_map["independent_decode"],
            _schema_by_id(contract, "urn:sihankor:legacy-event-type-map-v1"),
            contract,
        )
    )

    legacy = contract.main["legacy_event_type"]
    _validate_append(legacy["value"], append_schema, contract)
    result.append(
        _generic_vector(
            "legacy_event_type:append_envelope",
            "append_envelope",
            legacy["value"],
            legacy["canonical_base64"],
            legacy["independent_decode"],
            append_schema,
            contract,
        )
    )

    for group in contract.main["groups"]:
        name = group["name"]
        append = group["append_envelope"]
        _validate_append(append["value"], append_schema, contract)
        result.append(
            _generic_vector(
                f"{name}:append_envelope",
                "append_envelope",
                append["value"],
                append["canonical_base64"],
                append["independent_decode"],
                append_schema,
                contract,
            )
        )

        page = group["page"]
        header = page["header"]
        selected_page_schema = (
            page_schema if header["schema_version"] == "i2-event-page/v2" else projected_schema
        )
        _, _, rebuilt_page, page_independent = _decode_page(
            page, selected_page_schema, contract, f"{name}:page"
        )
        _compare_independent(f"{name}:page", page["independent_decode"], page_independent)
        result.append(
            DecodedVector(
                f"{name}:page",
                "page",
                page,
                rebuilt_page,
                page_independent,
            )
        )

        checkpoint = group["checkpoint"]
        _validate_checkpoint(checkpoint["value"], checkpoint_schema, contract)
        result.append(
            _generic_vector(
                f"{name}:checkpoint",
                "checkpoint",
                checkpoint["value"],
                checkpoint["canonical_base64"],
                checkpoint["independent_decode"],
                checkpoint_schema,
                contract,
            )
        )

        checkpoint_receipt = group["checkpoint_receipt"]
        result.append(
            _generic_vector(
                f"{name}:checkpoint_receipt",
                "checkpoint_receipt",
                checkpoint_receipt["value"],
                checkpoint_receipt["canonical_base64"],
                checkpoint_receipt["independent_decode"],
                checkpoint_receipt_schema,
                contract,
            )
        )

        package = group["package"]
        package_independent = _validate_package(
            package["value"],
            package_schema,
            contract,
            page,
            checkpoint["value"],
            {key: vector.value for key, vector in examples.items()},
        )
        _compare_independent(
            f"{name}:package", package["independent_decode"], package_independent
        )
        package_canonical = _canonical_bytes_for_schema(
            package["value"], package_schema, contract.registry, f"{name}:package"
        )
        package_expected = _decode_base64(
            package["canonical_base64"], f"{name}:package canonical_base64"
        )
        if package_canonical != package_expected:
            raise ContractError(f"{name}:package canonical bytes do not match golden")
        result.append(
            DecodedVector(
                f"{name}:package",
                "package",
                package["value"],
                package_canonical,
                package_independent,
            )
        )
    return tuple(result)


def _validate_ledger_control_row(
    value: Mapping[str, Any], contract: GoldenContract
) -> bytes:
    _require_exact_keys(value, set(LEDGER_CONTROL_ROW_ORDER), "ledger_control row")
    if value["schema_version"] != 2:
        raise DecodeError("ledger_control row schema_version must be 2")
    if value["action"] not in CONTROL_ACTIONS:
        raise DecodeError("ledger_control row action is outside the closed set")
    for key in ("control_seq", "event_head_id"):
        if isinstance(value[key], bool) or not isinstance(value[key], int) or value[key] < 1:
            raise DecodeError(f"ledger_control row {key} must be a positive integer")
    previous = value["previous_control_seq"]
    if previous is not None and (
        isinstance(previous, bool) or not isinstance(previous, int) or previous < 1
    ):
        raise DecodeError("ledger_control row previous_control_seq is invalid")
    if value["state_after"] not in {"active", "frozen"}:
        raise DecodeError("ledger_control row state_after is invalid")
    try:
        _validate_datetime(value["created_at"], "ledger_control row created_at")
    except _SchemaViolation as exc:
        raise DecodeError(str(exc)) from exc

    request_bytes = _decode_base64(value["request_bytes"], "ledger_control request_bytes")
    receipt_bytes = _decode_base64(value["receipt_bytes"], "ledger_control receipt_bytes")
    request = _load_json_bytes(request_bytes, "ledger_control request_bytes")
    receipt = _load_json_bytes(receipt_bytes, "ledger_control receipt_bytes")
    request_schema = _schema_by_id(contract, "urn:sihankor:ledger-control-request-v1")
    receipt_schema = _schema_by_id(contract, "urn:sihankor:checkpoint-receipt-v1")
    if _canonical_bytes_for_schema(request, request_schema, contract.registry, "row request") != request_bytes:
        raise DecodeError("ledger_control request_bytes are not canonical")
    if _canonical_bytes_for_schema(receipt, receipt_schema, contract.registry, "row receipt") != receipt_bytes:
        raise DecodeError("ledger_control receipt_bytes are not canonical")
    _validate_control_request(request, request_schema, contract)

    for row_key, request_key in (
        ("control_id", "control_id"),
        ("device_id", "device_id"),
        ("action", "action"),
        ("actor", "actor"),
        ("authorization_ref", "authorization_ref"),
        ("scope", "scope"),
        ("through_local_seq", "through_local_seq"),
    ):
        if value[row_key] != request[request_key]:
            raise DecodeError(f"ledger_control row/request {row_key} mismatch")
    for row_key, request_key in (
        ("event_refs_json", "event_refs"),
        ("decision_slots_json", "decision_slots"),
        ("inventory_ref_json", "inventory_ref"),
        ("checkpoint_ref_json", "checkpoint_ref"),
    ):
        if _load_json_bytes(value[row_key].encode("utf-8"), row_key) != request[request_key]:
            raise DecodeError(f"ledger_control row/request {row_key} mismatch")
    for key in ("checkpoint_ref", "device_id", "scope", "through_local_seq", "inventory_ref"):
        if receipt[key] != request[key]:
            raise DecodeError(f"ledger_control receipt/request {key} mismatch")
    if receipt["control_seq"] != value["control_seq"]:
        raise DecodeError("ledger_control receipt control_seq mismatch")
    if receipt["created_at"] != value["created_at"]:
        raise DecodeError("ledger_control receipt created_at mismatch")
    if value["action"] == "checkpoint" and value["state_after"] != "frozen":
        raise DecodeError("checkpoint control row must preserve frozen state")

    ordered = {key: value[key] for key in LEDGER_CONTROL_ROW_ORDER}
    return json.dumps(
        ordered, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def _decode_control(contract: GoldenContract) -> tuple[DecodedVector, ...]:
    schema_ids = {
        "control_request": "urn:sihankor:ledger-control-request-v1",
        "freeze_receipt": "urn:sihankor:freeze-receipt-v1",
        "checkpoint_receipt": "urn:sihankor:checkpoint-receipt-v1",
        "control_rejection_receipt": "urn:sihankor:control-rejection-receipt-v1",
        "i5_checkpoint_ref": "urn:sihankor:i5-checkpoint-ref-v1",
        "i2_read_request": "urn:sihankor:i2-read-checkpoint-v2",
        "i2_read_result": "urn:sihankor:i2-read-checkpoint-v2",
    }
    result: list[DecodedVector] = []
    by_id: dict[str, DecodedVector] = {}
    for item in contract.control["vectors"]:
        if item["kind"] == "ledger_control_row":
            canonical = _validate_ledger_control_row(item["value"], contract)
            expected = _decode_base64(
                item["canonical_base64"], f"control:{item['id']} canonical_base64"
            )
            if canonical != expected:
                raise ContractError(f"control:{item['id']}: canonical bytes do not match golden")
            actual = {
                key: item["value"][key]
                for key in item["independent_decode"]
                if key in item["value"]
            }
            actual["canonical_base64"] = _encode_base64(canonical)
            _compare_independent(f"control:{item['id']}", item["independent_decode"], actual)
            vector = DecodedVector(
                f"control:{item['id']}",
                item["kind"],
                item["value"],
                canonical,
                actual,
            )
        else:
            vector = _generic_vector(
                f"control:{item['id']}",
                item["kind"],
                item["value"],
                item["canonical_base64"],
                item["independent_decode"],
                _schema_by_id(contract, schema_ids[item["kind"]]),
                contract,
                (
                    {
                        "checkpoint_ref": item["value"]["checkpoint"]["checkpoint_ref"],
                        "control_seq": item["value"]["checkpoint"]["control_seq"],
                    }
                    if item["id"] == "i2_read_result"
                    else None
                ),
            )
        if item["kind"] == "control_request":
            _validate_control_request(
                item["value"],
                _schema_by_id(contract, schema_ids[item["kind"]]),
                contract,
            )
        result.append(vector)
        by_id[item["id"]] = vector

    for request_id, receipt_id in (
        ("freeze_request", "freeze_accepted"),
        ("unfreeze_request", "unfreeze_accepted"),
    ):
        request = by_id[request_id].value
        receipt = by_id[receipt_id].value
        for request_key, receipt_key in (
            ("control_id", "freeze_id"),
            ("device_id", "device_id"),
            ("action", "action"),
            ("authorization_ref", "authorization_ref"),
            ("reason", "reason"),
        ):
            if request[request_key] != receipt[receipt_key]:
                raise DecodeError(f"{request_id}/{receipt_id} binding mismatch")

    checkpoint_request = by_id["checkpoint_request"].value
    checkpoint_accepted = by_id["checkpoint_accepted"].value
    for key in ("checkpoint_ref", "device_id", "scope", "through_local_seq", "inventory_ref"):
        if checkpoint_request[key] != checkpoint_accepted[key]:
            raise DecodeError(f"checkpoint request/receipt {key} mismatch")

    i5_ref = by_id["i5_checkpoint_ref"].value
    if i5_ref["checkpoint_ref"] != checkpoint_request["checkpoint_ref"]:
        raise DecodeError("I5 checkpoint_ref does not resolve to I1 request")
    i2_request = by_id["i2_read_request"].value
    i2_result = by_id["i2_read_result"].value
    if i2_request["checkpoint_ref"] != i2_result["checkpoint"]["checkpoint_ref"]:
        raise DecodeError("I2 read request/result checkpoint_ref mismatch")
    if i2_request["expected_device_id"] != i2_result["checkpoint"]["device_id"]:
        raise DecodeError("I2 read request/result device mismatch")
    _validate_checkpoint(
        i2_result["checkpoint"],
        _schema_by_id(contract, "urn:sihankor:i1-checkpoint-control-v1"),
        contract,
    )
    return tuple(result)


def decode_all(contract: GoldenContract) -> tuple[DecodedVector, ...]:
    """Decode every golden value object and every real control binding."""

    if not isinstance(contract, GoldenContract):
        raise TypeError("contract must be a GoldenContract")
    contract.assert_available()
    claims = tuple(
        DecodedVector(
            f"claim:{case.name}",
            "decision_claim",
            case.claim.to_dict(),
            case.canonical_bytes,
            case.claim.to_dict(),
        )
        for case in decode_golden(contract.claims)
    )
    return claims + _decode_main(contract) + tuple(
        _decode_contract_examples(contract).values()
    ) + _decode_control(contract)


def _report(contract: GoldenContract, vectors: tuple[DecodedVector, ...]) -> dict[str, Any]:
    counts: dict[str, int] = {}
    for vector in vectors:
        counts[vector.kind] = counts.get(vector.kind, 0) + 1
    return {
        "status": "pass",
        "schema_version": "independent-ccr-golden-decode/v1",
        "counts": {
            "total": len(vectors),
            "by_kind": counts,
            "main_vectors": 18,
            "contract_examples": 16,
            "control_vectors": 19,
            "decision_claim_cases": len(contract.claims.golden["cases"]),
        },
        "ref_scopes": {
            "checkpoint_ref": "single_i1_device_database",
            "package_ref": "single_reconcile_request",
            "inventory_ref": "single_reconcile_request",
        },
        "source_independence": {
            "governance_imports": [],
            "cryptography_imports": [],
            "digest_calls": [],
        },
        "vectors": [
            {
                "id": vector.id,
                "kind": vector.kind,
                "canonical_base64": _encode_base64(vector.canonical_bytes),
                "matches_golden": True,
            }
            for vector in vectors
        ],
        # 决策声明各案的解码结果（别的设备经**总台**取本件的读数时用它对表——
        # 设备之间零 import：对面不许 import 本件，只许经总台拿这份 JSON）。
        "decision_claims": [
            {
                "name": vector.id.split(":", 1)[1] if ":" in vector.id else vector.id,
                "canonical_base64": _encode_base64(vector.canonical_bytes),
                "claim": vector.value,
            }
            for vector in vectors
            if vector.kind == "decision_claim"
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifacts", type=Path, default=DEFAULT_ARTIFACTS)
    parser.add_argument(
        "--claims-root",
        type=Path,
        required=True,
        help="governance package root holding the decision-claim schema/golden (required)",
    )
    parser.add_argument(
        "--case",
        help="write this vector's canonical bytes to stdout instead of a report",
    )
    args = parser.parse_args(argv)
    try:
        contract = GoldenContract.load(args.artifacts, args.claims_root)
        vectors = decode_all(contract)
    except (ContractError, DecodeError) as exc:
        print(f"independent CCR golden decode failed: {exc}", file=sys.stderr)
        return 1

    if args.case is not None:
        selected = [vector for vector in vectors if vector.id == args.case]
        if len(selected) != 1:
            print(f"unknown golden vector: {args.case}", file=sys.stderr)
            return 2
        sys.stdout.buffer.write(selected[0].canonical_bytes)
        return 0

    print(json.dumps(_report(contract, vectors), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

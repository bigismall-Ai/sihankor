"""Canonical, versioned contract for the I6 external-provider boundary.

The contract transports the real I3 ``ProviderDescription``, ``AuthorizationRequest``,
``Decision`` and ``Grant`` shapes as plain JSON values.  It does not create mirror
runtime types, call a provider, consume a grant, route production writes, or use
cryptography.  Unknown fields, legacy provider-v1 values, non-canonical bytes and
secret material are rejected.
"""
from __future__ import annotations

from base64 import b64encode
from collections.abc import Mapping
from datetime import datetime
import json
from pathlib import Path
import re
from typing import Any

from governance_auth.contracts import (
    AuthorizationRequest,
    Decision,
    DecisionStatus,
    Grant,
    ProviderDescription,
    as_utc,
)

from .secrets import SecretMaterialError, assert_no_secret_material


SCHEMA_VERSION = "provider-v4"
SCHEMA_FILENAME = "provider-v4.schema.json"
GOLDEN_FILENAME = "provider-v4.golden.json"
_SAFE_REASON = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")
_SCHEMA_PATH = Path(__file__).with_name(SCHEMA_FILENAME)
_GOLDEN_PATH = Path(__file__).with_name(GOLDEN_FILENAME)
_SCHEMA = json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))


class ProviderV4Error(ValueError):
    """A provider-v4 value or byte stream violated the frozen contract."""

    def __init__(self, reason_code: str, message: str) -> None:
        super().__init__(message)
        self.reason_code = reason_code


def _error(reason_code: str, message: str) -> ProviderV4Error:
    return ProviderV4Error(reason_code, message)


def _resolve_ref(ref: str) -> dict[str, Any]:
    if not ref.startswith("#/"):
        raise _error("UNSUPPORTED_SCHEMA_REF", "only local schema references are allowed")
    node: Any = _SCHEMA
    for part in ref[2:].split("/"):
        if not isinstance(node, dict) or part not in node:
            raise _error("SCHEMA_REFERENCE_ERROR", "schema reference cannot be resolved")
        node = node[part]
    if not isinstance(node, dict):
        raise _error("SCHEMA_REFERENCE_ERROR", "schema reference is not an object")
    return node


def _schema_type_matches(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, Mapping)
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
    return False


def _parse_datetime(value: str) -> datetime:
    try:
        return as_utc(value, field_name="date-time")
    except (TypeError, ValueError) as exc:
        raise _error("INVALID_DATE_TIME", "date-time is not RFC 3339 UTC") from exc


def _format_datetime(value: datetime) -> str:
    normalized = as_utc(value, field_name="date-time")
    if normalized.microsecond:
        return normalized.isoformat(timespec="microseconds").replace("+00:00", "Z")
    return normalized.isoformat(timespec="seconds").replace("+00:00", "Z")


def _select_top_level_variant(value: Any) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise _error("INVALID_VALUE", "provider-v4 value must be an object")
    version = value.get("schema_version")
    for option in _SCHEMA.get("oneOf", []):
        candidate = _resolve_ref(option["$ref"])
        const = candidate.get("properties", {}).get("schema_version", {}).get("const")
        if const is not None and version == const:
            return candidate
    raise _error("UNSUPPORTED_SCHEMA_VERSION", "provider-v1 and unknown schema versions are rejected")


def _canonicalize(value: Any, schema: dict[str, Any], path: str = "$") -> Any:
    if "$ref" in schema:
        schema = _resolve_ref(schema["$ref"])

    if "oneOf" in schema:
        matches: list[Any] = []
        for option in schema["oneOf"]:
            try:
                matches.append(_canonicalize(value, option, path))
            except ProviderV4Error:
                continue
        if len(matches) != 1:
            raise _error("SCHEMA_MISMATCH", f"{path} does not match exactly one allowed shape")
        return matches[0]

    expected_types = schema.get("type")
    if expected_types is None:
        expected_types = []
    elif isinstance(expected_types, str):
        expected_types = [expected_types]
    if value is None:
        if not expected_types or "null" in expected_types:
            return None
        raise _error("SCHEMA_MISMATCH", f"{path} must not be null")
    if expected_types and not any(_schema_type_matches(value, item) for item in expected_types):
        raise _error("SCHEMA_MISMATCH", f"{path} has the wrong JSON type")

    if "const" in schema and value != schema["const"]:
        raise _error("SCHEMA_MISMATCH", f"{path} has an unapproved constant value")
    if "enum" in schema and value not in schema["enum"]:
        raise _error("SCHEMA_MISMATCH", f"{path} is outside the closed value set")

    if isinstance(value, Mapping):
        properties = schema.get("properties", {})
        required = schema.get("required", [])
        missing = [key for key in required if key not in value]
        if missing:
            raise _error("MISSING_FIELD", f"{path} is missing required field {missing[0]}")
        allowed = set(properties)
        unknown = [key for key in value if key not in allowed]
        if unknown:
            raise _error("UNKNOWN_FIELD", f"{path} contains unknown field {unknown[0]}")
        if schema.get("additionalProperties") is False and unknown:
            raise _error("UNKNOWN_FIELD", f"{path} contains unknown fields")
        max_properties = schema.get("maxProperties")
        if max_properties is not None and len(value) > max_properties:
            raise _error("SCHEMA_MISMATCH", f"{path} has too many fields")
        declared_order = schema.get("x-canonical-order", list(properties))
        if set(declared_order) != set(properties):
            raise _error("SCHEMA_DEFINITION_ERROR", f"{path} canonical order does not cover its properties")
        # Optional fields may be absent; present fields still follow the frozen
        # relative canonical order (R8 rejection receipts use this rule).
        order = [key for key in declared_order if key in value]
        return {
            key: _canonicalize(value[key], properties[key], f"{path}.{key}")
            for key in order
        }

    if isinstance(value, list):
        min_items = schema.get("minItems", 0)
        max_items = schema.get("maxItems")
        if len(value) < min_items or (max_items is not None and len(value) > max_items):
            raise _error("SCHEMA_MISMATCH", f"{path} has an invalid item count")
        if schema.get("uniqueItems"):
            for index, item in enumerate(value):
                if item in value[:index]:
                    raise _error("SCHEMA_MISMATCH", f"{path} contains duplicate items")
        item_schema = schema.get("items")
        if item_schema is None:
            return list(value)
        return [
            _canonicalize(item, item_schema, f"{path}[{index}]")
            for index, item in enumerate(value)
        ]

    if isinstance(value, str):
        min_length = schema.get("minLength", 0)
        max_length = schema.get("maxLength")
        if len(value) < min_length or (max_length is not None and len(value) > max_length):
            raise _error("SCHEMA_MISMATCH", f"{path} has an invalid string length")
        pattern = schema.get("pattern")
        if pattern is not None and re.search(pattern, value) is None:
            raise _error("SCHEMA_MISMATCH", f"{path} has an invalid string shape")
        if schema.get("format") == "date-time":
            _parse_datetime(value)
        return value

    if isinstance(value, int) and not isinstance(value, bool):
        minimum = schema.get("minimum")
        if minimum is not None and value < minimum:
            raise _error("SCHEMA_MISMATCH", f"{path} is below its minimum")
        return value

    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise _error("NON_FINITE_NUMBER", f"{path} must be finite")
        return value

    if isinstance(value, bool):
        return value

    raise _error("SCHEMA_MISMATCH", f"{path} has an unsupported JSON type")


def _validate_decision_semantics(value: dict[str, Any]) -> None:
    request = value["request"]
    grant = value["grant"]
    if value["status"] != "ALLOW":
        if grant is not None or value["authorization_ref"] is not None:
            raise _error("AUTHORIZATION_MATERIAL_ON_NON_ALLOW", "non-ALLOW decisions cannot carry a Grant")
        return

    if grant is None:
        raise _error("GRANT_REQUIRED", "ALLOW decisions must carry a real I3 Grant binding")
    checks = (
        ("work_order_id", grant["work_order_id"], request["work_order_id"]),
        ("version", grant["version"], request["version"]),
        ("target", grant["target"], request["target"]),
        ("operation", grant["operation"], request["operation"]),
        ("scope", grant["scope"], request["scope"]),
        ("expected_state_version", grant["expected_state_version"], request["expected_state_version"]),
        ("risk", grant["risk"], request["risk"]),
        ("requester", grant["requester"], request["requester"]),
        ("provider_id", grant["provider_id"], value["provider_id"]),
        ("provider_version", grant["provider_version"], value["provider_version"]),
    )
    for field_name, grant_value, request_value in checks:
        if grant_value != request_value:
            raise _error("GRANT_BINDING_MISMATCH", f"Grant field {field_name} is not bound to the request/provider")
    if value["authorization_ref"] != grant["grant_ref"]:
        raise _error("GRANT_REFERENCE_MISMATCH", "authorization_ref must equal grant_ref")
    if value["approved_scope"] != grant["scope"]:
        raise _error("GRANT_SCOPE_MISMATCH", "approved_scope must equal Grant scope")
    if value["issued_at"] != grant["issued_at"] or value["expires_at"] != grant["expires_at"]:
        raise _error("GRANT_TIME_MISMATCH", "Decision times must equal Grant times")
    if value["approved_by"] != grant["approved_by"]:
        raise _error("GRANT_APPROVER_MISMATCH", "Decision approvers must equal Grant approvers")
    if value["evidence_ref"] != grant["evidence_ref"]:
        raise _error("GRANT_EVIDENCE_MISMATCH", "Decision evidence_ref must equal Grant evidence_ref")
    if grant["consumed"] or grant["operation_id"] is not None or grant["attempt"] != 0:
        raise _error("GRANT_NOT_FRESH", "ALLOW Grant must be unconsumed and unbound")
    issued_at = _parse_datetime(grant["issued_at"])
    expires_at = _parse_datetime(grant["expires_at"])
    request_expires_at = _parse_datetime(request["expires_at"])
    if expires_at <= issued_at or expires_at > request_expires_at:
        raise _error("GRANT_VALIDITY_INVALID", "Grant validity interval is invalid")


def _validate_semantics(value: dict[str, Any]) -> None:
    version = value["schema_version"]
    if version == "provider-decision/v4":
        _validate_decision_semantics(value)
    elif version == "provider-lifecycle/v4":
        if value["generation_after"] < value["generation_before"]:
            raise _error("GENERATION_REGRESSION", "generation must be monotonic")
        if value["event"] == "generation" and value["generation_after"] <= value["generation_before"]:
            raise _error("GENERATION_NOT_ADVANCED", "generation events must advance the token")
        if value["event"] == "late_result" and value["late_result_accepted"]:
            raise _error("LATE_RESULT_ACCEPTED", "late provider results must be rejected")
        if value["event"] in ("fallback_attempt", "retry_attempt") and value["accepted"]:
            raise _error("FORBIDDEN_ROUTE_ACCEPTED", "fallback and retry attempts must fail closed")
    elif version == "provider-control-rejection/v4":
        expected = {
            "rejected": "PROVIDER_REJECTED",
            "timeout": "PROVIDER_TIMEOUT",
            "unconfirmed": "PROVIDER_UNCONFIRMED",
        }[value["outcome"]]
        if value["receipt"]["reason_code"] != expected:
            raise _error("REJECTION_REASON_MISMATCH", "rejection outcome and reason_code disagree")


def validate_provider_v4(value: Mapping[str, Any]) -> dict[str, Any]:
    """Validate a provider-v4 value and return it in canonical field order."""

    if not isinstance(value, Mapping):
        raise _error("INVALID_VALUE", "provider-v4 value must be an object")
    try:
        assert_no_secret_material(value)
    except SecretMaterialError as exc:
        raise _error("SECRET_MATERIAL", "secret, key, signature, certificate, or credential material is forbidden") from exc
    variant = _select_top_level_variant(value)
    canonical = _canonicalize(value, variant)
    _validate_semantics(canonical)
    return canonical


def encode_provider_v4(value: Mapping[str, Any]) -> bytes:
    """Encode one provider-v4 value as frozen canonical UTF-8 JSON bytes."""

    canonical = validate_provider_v4(value)
    try:
        text = json.dumps(
            canonical,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        )
        return text.encode("utf-8")
    except (UnicodeEncodeError, ValueError) as exc:
        raise _error("NONCANONICAL_VALUE", "provider-v4 value cannot be encoded as canonical UTF-8 JSON") from exc


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise _error("DUPLICATE_KEY", "duplicate JSON object keys are rejected")
        result[key] = value
    return result


def _reject_non_finite(literal: str) -> Any:
    raise _error("NON_FINITE_NUMBER", "NaN and Infinity are rejected")


def decode_provider_v4(data: bytes) -> dict[str, Any]:
    """Decode canonical provider-v4 bytes, rejecting every non-canonical form."""

    if type(data) is not bytes:
        raise _error("NONCANONICAL_BYTES", "provider-v4 input must be bytes")
    if data.startswith(b"\xef\xbb\xbf"):
        raise _error("NONCANONICAL_BYTES", "UTF-8 BOM is forbidden")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise _error("NONCANONICAL_BYTES", "provider-v4 input must be valid UTF-8") from exc
    try:
        value = json.loads(
            text,
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_non_finite,
        )
    except ProviderV4Error:
        raise
    except (TypeError, ValueError, json.JSONDecodeError) as exc:
        raise _error("NONCANONICAL_BYTES", "provider-v4 input is not valid JSON") from exc
    canonical = encode_provider_v4(value)
    if canonical != data:
        raise _error("NONCANONICAL_BYTES", "provider-v4 bytes are not in canonical form")
    return value


def _safe_reason(value: Any, default: str) -> str:
    if isinstance(value, str) and _SAFE_REASON.fullmatch(value):
        return value
    return default


def provider_v4_approval_policy() -> dict[str, Any]:
    """Return the user-corrected single-human-approval policy."""

    return validate_provider_v4({
        "schema_version": "provider-approval-policy/v4",
        "mode": "human-single-approval",
        "required_approvals": 1,
        "high_risk_approvals": 1,
        "requester_role": "OpenCode执行身份",
        "approver_role": "用户身份",
        "acceptor_role": "mcode",
        "acceptor_must_differ_from_approver": True,
        "second_human_approver_required": False,
    })


def provider_v4_from_description(description: ProviderDescription) -> dict[str, Any]:
    """Project the real I3 ProviderDescription into a provider-v4 value."""

    if type(description) is not ProviderDescription:
        raise _error("I3_TYPE_REQUIRED", "description must be the real I3 ProviderDescription")
    assert_no_secret_material(description)
    return validate_provider_v4({
        "schema_version": "provider-describe/v4",
        "provider_id": description.provider_id,
        "version": description.version,
        "mode": description.mode,
        "assurance": description.assurance,
        "available": description.available,
    })


def provider_v4_from_decision(decision: Decision, request: AuthorizationRequest) -> dict[str, Any]:
    """Project the real I3 Decision/AuthorizationRequest/Grant without mirror types."""

    if type(decision) is not Decision or type(request) is not AuthorizationRequest:
        raise _error("I3_TYPE_REQUIRED", "decision and request must be the real I3 types")
    assert_no_secret_material(decision)
    assert_no_secret_material(request)
    default = {
        DecisionStatus.ALLOW: "PROVIDER_ALLOWED",
        DecisionStatus.DENY: "PROVIDER_DENIED",
        DecisionStatus.UNKNOWN: "PROVIDER_UNKNOWN",
    }[decision.status]
    grant = decision.grant
    grant_value = None
    if grant is not None:
        if type(grant) is not Grant:
            raise _error("I3_TYPE_REQUIRED", "decision.grant must be the real I3 Grant")
        grant_value = {
            "grant_ref": grant.grant_ref,
            "work_order_id": grant.work_order_id,
            "version": grant.version,
            "target": grant.target,
            "operation": grant.operation,
            "scope": grant.scope,
            "expected_state_version": grant.expected_state_version,
            "risk": grant.risk.value,
            "requester": grant.requester,
            "expires_at": _format_datetime(grant.expires_at),
            "provider_id": grant.provider_id,
            "provider_version": grant.provider_version,
            "approved_by": list(grant.approved_by),
            "evidence_ref": grant.evidence_ref,
            "issued_at": _format_datetime(grant.issued_at),
            "consumed": grant.consumed,
            "operation_id": grant.operation_id,
            "attempt": grant.attempt,
        }
    return validate_provider_v4({
        "schema_version": "provider-decision/v4",
        "status": decision.status.value,
        "provider_id": decision.provider_id,
        "provider_version": decision.provider_version,
        "reason_code": _safe_reason(decision.reason, default),
        "approval_policy": provider_v4_approval_policy(),
        "request": {
            "work_order_id": request.work_order_id,
            "version": request.version,
            "target": request.target,
            "operation": request.operation,
            "scope": request.scope,
            "expected_state_version": request.expected_state_version,
            "risk": request.risk.value,
            "requester": request.requester,
            "expires_at": _format_datetime(request.expires_at),
            "operation_id": request.operation_id,
            "executor": request.executor,
            "context_ref": request.context_ref,
        },
        "authorization_ref": decision.authorization_ref,
        "approved_by": list(decision.approved_by),
        "approved_scope": decision.approved_scope,
        "issued_at": _format_datetime(decision.issued_at) if decision.issued_at is not None else None,
        "expires_at": _format_datetime(decision.expires_at) if decision.expires_at is not None else None,
        "evidence_ref": decision.evidence_ref,
        "grant": grant_value,
    })


def provider_v4_lifecycle(
    *,
    event: str,
    generation_before: int,
    generation_after: int,
    state_before: str,
    state_after: str,
    accepted: bool,
    reason_code: str,
    timeout_ms: int = 5000,
    describe_call_count: int = 0,
    authorize_call_count: int = 0,
    late_result_accepted: bool = False,
    decision_status: str | None = None,
) -> dict[str, Any]:
    """Build a canonical lifecycle evidence value; fallback/retry counts stay zero."""

    return validate_provider_v4({
        "schema_version": "provider-lifecycle/v4",
        "event": event,
        "generation_before": generation_before,
        "generation_after": generation_after,
        "state_before": state_before,
        "state_after": state_after,
        "accepted": accepted,
        "reason_code": reason_code,
        "timeout_ms": timeout_ms,
        "describe_call_count": describe_call_count,
        "authorize_call_count": authorize_call_count,
        "fallback_call_count": 0,
        "retry_call_count": 0,
        "late_result_accepted": late_result_accepted,
        "decision_status": decision_status,
    })


def provider_v4_integration_boundary() -> dict[str, Any]:
    """Return the frozen R3/R5/R8 ownership and storage boundary evidence."""

    return validate_provider_v4({
        "schema_version": "provider-integration-boundary/v4",
        "provider_methods": ["describe", "authorize"],
        "approval_policy": provider_v4_approval_policy(),
        "production_restore": {
            "trigger": ["mcode_independent_acceptance", "independent_close"],
            "second_human_approval_required": False,
            "preconditions": [
                "window_scope",
                "production_sentinel",
                "writer_lock",
                "db_holder",
                "page_ledger",
                "master_precheck",
            ],
            "on_any_failure": "do_not_restore",
        },
        "consumer_owner": "I3/integration_layer",
        "production_router_owner": "I3/integration_layer",
        "i6_replaces_consumer": False,
        "i6_replaces_production_router": False,
        "unfreeze_authorization": {
            "authority": "integration_layer",
            "i1_role": "audit_only",
            "required_checks": [
                "real_i3_grant_or_manual_approval",
                "principal",
                "device",
                "current_control_seq",
                "validity",
            ],
            "fail_closed": True,
        },
        "z4_control_storage": {
            "table": "ledger_control",
            "actions": [
                "authorization.consume.intent",
                "authorization.consume.result",
                "authorization.consume.compensation",
            ],
            "payload_fields": ["request_bytes", "receipt_bytes"],
            "business_page": False,
        },
        "rejection_receipt": {
            "schema_version": "control-rejection-receipt/v1",
            "required_fields": [
                "schema_version",
                "control_id",
                "action",
                "device_id",
                "reason_code",
                "created_at",
            ],
            "echo_optional": True,
            "accepted_fields_forbidden": ["accepted", "control_seq", "checkpoint_ref"],
        },
    })


def provider_v4_control_rejection(
    outcome: str,
    *,
    action: str,
    device_id: str | None,
    created_at: datetime,
    control_id: str | None = None,
    detail: str | None = None,
) -> dict[str, Any]:
    """Build the independent R8 rejection shape for rejected/timeout/unconfirmed."""

    reason_code = {
        "rejected": "PROVIDER_REJECTED",
        "timeout": "PROVIDER_TIMEOUT",
        "unconfirmed": "PROVIDER_UNCONFIRMED",
    }.get(outcome)
    if reason_code is None:
        raise _error("UNKNOWN_REJECTION_OUTCOME", "rejection outcome is outside the closed set")
    return validate_provider_v4({
        "schema_version": "provider-control-rejection/v4",
        "outcome": outcome,
        "receipt": {
            "schema_version": "control-rejection-receipt/v1",
            "control_id": control_id,
            "action": action,
            "device_id": device_id,
            "reason_code": reason_code,
            "created_at": _format_datetime(created_at),
            "echo": None,
            "detail": detail,
        },
    })


def load_provider_v4_golden() -> dict[str, Any]:
    """Load the frozen provider-v4 golden file without mutating it."""

    golden = json.loads(_GOLDEN_PATH.read_text(encoding="utf-8"))
    if golden.get("schema_version") != "provider-v4-golden/v1":
        raise _error("UNSUPPORTED_GOLDEN_VERSION", "provider-v4 golden version is not supported")
    if golden.get("digest_mode") != "forbidden" or golden.get("sdk_mode") != "forbidden":
        raise _error("FORBIDDEN_GOLDEN_MODE", "provider-v4 golden must forbid digest and SDK modes")
    return golden


def canonical_base64(value: Mapping[str, Any]) -> str:
    """Return canonical base64 for callers that need a transport-safe golden field."""

    return b64encode(encode_provider_v4(value)).decode("ascii")


__all__ = [
    "GOLDEN_FILENAME",
    "SCHEMA_FILENAME",
    "SCHEMA_VERSION",
    "ProviderV4Error",
    "canonical_base64",
    "decode_provider_v4",
    "encode_provider_v4",
    "load_provider_v4_golden",
    "provider_v4_approval_policy",
    "provider_v4_control_rejection",
    "provider_v4_from_decision",
    "provider_v4_from_description",
    "provider_v4_integration_boundary",
    "provider_v4_lifecycle",
    "validate_provider_v4",
]

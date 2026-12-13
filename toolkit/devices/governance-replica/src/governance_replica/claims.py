"""Team B-owned DecisionClaim v2 contract and decision-slot gate.

The canonical claim is ordinary UTF-8 JSON bytes.  It contains no authenticity
primitive and no content fingerprint: reconciliation compares the exact
``conclusion_bytes`` carried by the decoded claim.  Team A may transport these
bytes, but slot and conclusion semantics stay in this module.
"""
from __future__ import annotations

import base64
import binascii
import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence
import desk_wake as _wake


DECISION_CLAIM_SCHEMA = "i2-decision-claim/v2"
DECISION_SLOT_SCHEMA = "i2-decision-slot/v2"
DECISION_CONCLUSION_SCHEMA = "i2-decision-conclusion/v2"
DEVICE_EVENT_REF_SCHEMA = "i2-device-event-ref/v2"
GOLDEN_SCHEMA = "i2-decision-claim-golden/v1"
SCHEMA_ID = "urn:sihankor:i2-decision-claim-v2"
HUMAN_APPROVAL_MODE = "human-single-approval"
REQUIRED_HUMAN_APPROVALS = 1
HIGH_RISK_HUMAN_APPROVALS = 1
HUMAN_REQUESTER = "OpenCode"
HUMAN_APPROVER = "user"
INDEPENDENT_ACCEPTOR = "mcode"

SCHEMA_FILENAME = "decision_claim_v2.schema.json"
GOLDEN_FILENAME = "decision_claim_v2.golden.json"
CONTENT_TYPES = frozenset({"bytes", "text", "json"})


class DecisionClaimError(RuntimeError):
    """Base error for the DecisionClaim v2 contract."""


class DecisionClaimContractError(DecisionClaimError):
    """The schema or golden contract is missing, malformed, or incomplete."""


class DecisionClaimDecodeError(DecisionClaimError):
    """A claim is not a strict canonical DecisionClaim v2 value."""


class DecisionClaimReferenceError(DecisionClaimError):
    """A v2 supersedes reference cannot be resolved in the request."""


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
        raise DecisionClaimDecodeError(f"{label} is not strict UTF-8 JSON: {exc}") from exc


def _ensure_json_value(value: Any, path: str = "$") -> None:
    if value is None or isinstance(value, (str, bool, int)):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise DecisionClaimDecodeError(f"{path} contains a non-finite number")
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _ensure_json_value(item, f"{path}[{index}]")
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise DecisionClaimDecodeError(f"{path} has a non-string object key")
            _ensure_json_value(item, f"{path}.{key}")
        return
    raise DecisionClaimDecodeError(f"{path} is not a JSON value")


def _canonical_json_bytes(value: Any) -> bytes:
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
        raise DecisionClaimDecodeError(f"value cannot be canonically encoded: {exc}") from exc


def _encode_base64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _decode_base64(value: str, label: str) -> bytes:
    if not isinstance(value, str):
        raise DecisionClaimDecodeError(f"{label} must be a string")
    try:
        raw = base64.b64decode(value.encode("ascii"), validate=True)
    except (UnicodeEncodeError, binascii.Error, ValueError) as exc:
        raise DecisionClaimDecodeError(f"{label} is not canonical base64: {exc}") from exc
    if _encode_base64(raw) != value:
        raise DecisionClaimDecodeError(f"{label} is not canonical base64")
    return raw


def _require_exact_keys(value: Mapping[str, Any], expected: set[str], label: str) -> None:
    if not isinstance(value, dict):
        raise DecisionClaimDecodeError(f"{label} must be an object")
    actual = set(value)
    if actual != expected:
        missing = sorted(expected - actual)
        unknown = sorted(actual - expected)
        raise DecisionClaimDecodeError(
            f"{label} keys do not match schema; missing={missing}, unknown={unknown}"
        )


def validate_human_approval_metadata(value: Mapping[str, Any]) -> None:
    """Validate direction-correction-002 metadata carried by a JSON conclusion."""

    _require_exact_keys(
        value,
        {
            "provider_description",
            "required_approvals",
            "high_risk_approvals",
            "requester",
            "approver",
            "acceptor",
            "independent_acceptance_is_approval",
        },
        "human approval metadata",
    )
    if value["provider_description"] != HUMAN_APPROVAL_MODE:
        raise DecisionClaimDecodeError("HUMAN_APPROVAL_MODE_INVALID")
    if value["required_approvals"] != REQUIRED_HUMAN_APPROVALS:
        raise DecisionClaimDecodeError("HUMAN_APPROVAL_COUNT_INVALID")
    if value["high_risk_approvals"] != HIGH_RISK_HUMAN_APPROVALS:
        raise DecisionClaimDecodeError("HIGH_RISK_APPROVAL_COUNT_INVALID")
    if value["requester"] != HUMAN_REQUESTER:
        raise DecisionClaimDecodeError("HUMAN_REQUESTER_UNAUTHORIZED")
    if value["approver"] != HUMAN_APPROVER:
        raise DecisionClaimDecodeError("HUMAN_APPROVER_UNAUTHORIZED")
    if value["acceptor"] != INDEPENDENT_ACCEPTOR:
        raise DecisionClaimDecodeError("INDEPENDENT_ACCEPTOR_INVALID")
    if value["acceptor"] == value["approver"]:
        raise DecisionClaimDecodeError("ACCEPTOR_MUST_DIFFER_FROM_APPROVER")
    if value["independent_acceptance_is_approval"] is not False:
        raise DecisionClaimDecodeError("INDEPENDENT_ACCEPTANCE_IS_NOT_APPROVAL")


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


def _json_equal(left: Any, right: Any) -> bool:
    try:
        return _canonical_json_bytes(left) == _canonical_json_bytes(right)
    except DecisionClaimDecodeError:
        return False


def _validate_json_value(
    value: Any,
    schema: Mapping[str, Any],
    root: Mapping[str, Any],
    path: str,
) -> None:
    if "$ref" in schema:
        _validate_json_value(value, _resolve_local_ref(root, schema["$ref"]), root, path)

    if "oneOf" in schema:
        matches = 0
        for candidate in schema["oneOf"]:
            try:
                _validate_json_value(value, candidate, root, path)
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
                _validate_json_value(value, candidate, root, path)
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
        required = schema.get("required", [])
        for key in required:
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
                    item,
                    schema["additionalProperties"],
                    root,
                    f"{path}.{key}",
                )

    if isinstance(value, list) and "items" in schema:
        for index, item in enumerate(value):
            _validate_json_value(item, schema["items"], root, f"{path}[{index}]")

    if isinstance(value, str) and "minLength" in schema:
        if len(value) < schema["minLength"]:
            raise _SchemaViolation(f"{path} is shorter than minLength")

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            raise _SchemaViolation(f"{path} is below minimum")


def _validate_against_schema(value: Any, schema: Mapping[str, Any], label: str) -> None:
    try:
        _validate_json_value(value, schema, schema, label)
    except _SchemaViolation as exc:
        raise DecisionClaimDecodeError(str(exc)) from exc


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

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> DeviceEventRef:
        _require_exact_keys(
            value,
            {"schema_version", "device_id", "local_seq"},
            "supersedes",
        )
        if value["schema_version"] != DEVICE_EVENT_REF_SCHEMA:
            raise DecisionClaimDecodeError("unsupported supersedes ref schema")
        return cls(device_id=value["device_id"], local_seq=value["local_seq"])


@dataclass(frozen=True)
class DecisionSlotV2:
    """Versioned decision slot owned by the Team B adaptation layer."""

    entity_kind: str
    entity_id: str
    slot_name: str
    schema_version: str = field(default=DECISION_SLOT_SCHEMA, init=False)

    def __post_init__(self) -> None:
        for field_name in ("entity_kind", "entity_id", "slot_name"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value:
                raise ValueError(f"{field_name} must be a non-empty string")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "entity_kind": self.entity_kind,
            "entity_id": self.entity_id,
            "slot_name": self.slot_name,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> DecisionSlotV2:
        _require_exact_keys(
            value,
            {"schema_version", "entity_kind", "entity_id", "slot_name"},
            "slot",
        )
        if value["schema_version"] != DECISION_SLOT_SCHEMA:
            raise DecisionClaimDecodeError("unsupported decision slot schema")
        return cls(
            entity_kind=value["entity_kind"],
            entity_id=value["entity_id"],
            slot_name=value["slot_name"],
        )


@dataclass(frozen=True)
class DecisionClaimV2:
    """A decoded claim with immutable, canonical conclusion bytes."""

    slot: DecisionSlotV2
    conclusion_type: str
    conclusion_bytes: bytes
    supersedes: DeviceEventRef | None = None
    schema_version: str = field(default=DECISION_CLAIM_SCHEMA, init=False)

    def __post_init__(self) -> None:
        if not isinstance(self.slot, DecisionSlotV2):
            raise TypeError("slot must be a DecisionSlotV2")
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
            "slot": self.slot.to_dict(),
            "conclusion": conclusion,
            "supersedes": None if self.supersedes is None else self.supersedes.to_dict(),
        }

    def to_bytes(self) -> bytes:
        return _canonical_json_bytes(self.to_dict())

    @classmethod
    def from_dict(
        cls,
        value: Mapping[str, Any],
        contract: DecisionClaimContract,
    ) -> DecisionClaimV2:
        _validate_against_schema(value, contract.schema, "claim")
        _require_exact_keys(
            value,
            {"schema_version", "slot", "conclusion", "supersedes"},
            "claim",
        )
        if value["schema_version"] != DECISION_CLAIM_SCHEMA:
            raise DecisionClaimDecodeError("unsupported decision claim schema")

        slot = DecisionSlotV2.from_dict(value["slot"])
        raw_conclusion = value["conclusion"]
        if not isinstance(raw_conclusion, dict):
            raise DecisionClaimDecodeError("conclusion must be an object")
        conclusion_type = raw_conclusion.get("type")
        if conclusion_type == "bytes":
            _require_exact_keys(
                raw_conclusion,
                {"schema_version", "type", "base64"},
                "bytes conclusion",
            )
            if raw_conclusion["schema_version"] != DECISION_CONCLUSION_SCHEMA:
                raise DecisionClaimDecodeError("unsupported conclusion schema")
            conclusion_bytes = _decode_base64(raw_conclusion["base64"], "base64")
        elif conclusion_type == "text":
            _require_exact_keys(
                raw_conclusion,
                {"schema_version", "type", "text"},
                "text conclusion",
            )
            if raw_conclusion["schema_version"] != DECISION_CONCLUSION_SCHEMA:
                raise DecisionClaimDecodeError("unsupported conclusion schema")
            try:
                conclusion_bytes = raw_conclusion["text"].encode("utf-8")
            except (AttributeError, UnicodeEncodeError) as exc:
                raise DecisionClaimDecodeError("text conclusion is not valid UTF-8") from exc
        elif conclusion_type == "json":
            _require_exact_keys(
                raw_conclusion,
                {"schema_version", "type", "value"},
                "json conclusion",
            )
            if raw_conclusion["schema_version"] != DECISION_CONCLUSION_SCHEMA:
                raise DecisionClaimDecodeError("unsupported conclusion schema")
            conclusion_bytes = _canonical_json_bytes(raw_conclusion["value"])
        else:
            raise DecisionClaimDecodeError("unsupported conclusion type")

        supersedes_value = value["supersedes"]
        supersedes = (
            None
            if supersedes_value is None
            else DeviceEventRef.from_dict(supersedes_value)
        )
        return cls(
            slot=slot,
            conclusion_type=conclusion_type,
            conclusion_bytes=conclusion_bytes,
            supersedes=supersedes,
        )

    @classmethod
    def from_bytes(
        cls,
        raw: bytes,
        contract: DecisionClaimContract,
    ) -> DecisionClaimV2:
        if not isinstance(raw, bytes):
            raise TypeError("claim bytes must be immutable bytes")
        value = _load_json_bytes(raw, "claim")
        claim = cls.from_dict(value, contract)
        if claim.to_bytes() != raw:
            raise DecisionClaimDecodeError("claim bytes are not canonical DecisionClaim v2")
        return claim


@dataclass(frozen=True)
class DecisionClaimContract:
    """Loaded schema and golden files required by the decision-slot gate."""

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
    ) -> DecisionClaimContract:
        base = _wake.path_join('governance_replica_src', 'governance_replica') if root is None else Path(root)
        schema_path = base / SCHEMA_FILENAME
        golden_path = base / GOLDEN_FILENAME
        try:
            schema_bytes = schema_path.read_bytes()
        except OSError as exc:
            raise DecisionClaimContractError(
                f"decision claim schema is missing or unreadable: {schema_path}"
            ) from exc
        try:
            golden_bytes = golden_path.read_bytes()
        except OSError as exc:
            raise DecisionClaimContractError(
                f"decision claim golden is missing or unreadable: {golden_path}"
            ) from exc

        try:
            schema = _load_json_bytes(schema_bytes, "decision claim schema")
        except DecisionClaimDecodeError as exc:
            raise DecisionClaimContractError(str(exc)) from exc
        try:
            golden = _load_json_bytes(golden_bytes, "decision claim golden")
        except DecisionClaimDecodeError as exc:
            raise DecisionClaimContractError(str(exc)) from exc

        if not isinstance(schema, dict) or schema.get("$id") != SCHEMA_ID:
            raise DecisionClaimContractError("decision claim schema has the wrong identity")
        schema_version = schema.get("properties", {}).get("schema_version", {})
        if schema_version.get("const") != DECISION_CLAIM_SCHEMA:
            raise DecisionClaimContractError("decision claim schema has the wrong version")
        if not isinstance(golden, dict):
            raise DecisionClaimContractError("decision claim golden must be an object")
        _require_contract_keys(
            golden,
            {"golden_schema", "claim_schema", "cases"},
            "decision claim golden",
        )
        if golden["golden_schema"] != GOLDEN_SCHEMA:
            raise DecisionClaimContractError("unsupported decision claim golden schema")
        if golden["claim_schema"] != DECISION_CLAIM_SCHEMA:
            raise DecisionClaimContractError("golden targets the wrong claim schema")

        contract = cls(
            schema=schema,
            golden=golden,
            schema_path=schema_path,
            golden_path=golden_path,
            schema_bytes=schema_bytes,
            golden_bytes=golden_bytes,
        )
        cases = golden["cases"]
        if not isinstance(cases, list) or not cases:
            raise DecisionClaimContractError("decision claim golden has no cases")
        names: set[str] = set()
        covered_types: set[str] = set()
        covered_supersedes = False
        for index, case in enumerate(cases):
            label = f"golden case {index}"
            _require_contract_keys(case, {"name", "claim", "canonical_base64"}, label)
            name = case["name"]
            if not isinstance(name, str) or not name or name in names:
                raise DecisionClaimContractError("golden case names must be distinct non-empty strings")
            names.add(name)
            try:
                claim = DecisionClaimV2.from_dict(case["claim"], contract)
                expected = _decode_base64(case["canonical_base64"], f"{label} canonical_base64")
            except DecisionClaimError as exc:
                raise DecisionClaimContractError(f"{label}: {exc}") from exc
            if claim.to_bytes() != expected:
                raise DecisionClaimContractError(f"{label} canonical bytes do not match")
            try:
                decoded = DecisionClaimV2.from_bytes(expected, contract)
            except DecisionClaimError as exc:
                raise DecisionClaimContractError(f"{label} cannot be decoded: {exc}") from exc
            if decoded != claim:
                raise DecisionClaimContractError(f"{label} decode/encode round-trip differs")
            covered_types.add(claim.conclusion_type)
            covered_supersedes = covered_supersedes or claim.supersedes is not None

        if covered_types != CONTENT_TYPES:
            raise DecisionClaimContractError("golden must cover bytes, text, and json conclusions")
        if not covered_supersedes:
            raise DecisionClaimContractError("golden must cover a v2 supersedes reference")
        return contract

    def assert_available(self) -> None:
        """Fail closed if either contract file disappears or changes after load."""

        for path, expected in (
            (self.schema_path, self.schema_bytes),
            (self.golden_path, self.golden_bytes),
        ):
            try:
                actual = path.read_bytes()
            except OSError as exc:
                raise DecisionClaimContractError(
                    f"decision claim contract file is missing or unreadable: {path}"
                ) from exc
            if actual != expected:
                raise DecisionClaimContractError(
                    f"decision claim contract file changed after load: {path}"
                )


def _require_contract_keys(
    value: Any,
    expected: set[str],
    label: str,
) -> None:
    if not isinstance(value, dict):
        raise DecisionClaimContractError(f"{label} must be an object")
    actual = set(value)
    if actual != expected:
        raise DecisionClaimContractError(
            f"{label} keys do not match; missing={sorted(expected - actual)}, "
            f"unknown={sorted(actual - expected)}"
        )


@dataclass(frozen=True)
class DecisionClaimRecord:
    """One v2 event carrying zero or more normative claim byte strings."""

    ref: DeviceEventRef
    claims: tuple[bytes, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.ref, DeviceEventRef):
            raise TypeError("ref must be a v2 DeviceEventRef")
        if not isinstance(self.claims, tuple) or any(
            not isinstance(raw, bytes) for raw in self.claims
        ):
            raise TypeError("claims must be a tuple of immutable byte strings")


@dataclass(frozen=True)
class DecisionObservation:
    ref: DeviceEventRef
    conclusion_type: str
    conclusion_bytes: bytes


@dataclass(frozen=True)
class DecisionClaimConflict:
    slot: DecisionSlotV2
    observations: tuple[DecisionObservation, ...]


class DecisionClaimGate:
    """Strict decode plus same-slot/different-conclusion detection.

    A missing or changed schema/golden contract raises before this gate can
    return an empty conflict list.  ``supersedes`` never removes a conflict.
    """

    def __init__(
        self,
        contract: DecisionClaimContract | None = None,
        *,
        contract_root: str | Path | None = None,
    ) -> None:
        if contract is None:
            contract = DecisionClaimContract.load(contract_root)
        if not isinstance(contract, DecisionClaimContract):
            raise TypeError("contract must be a DecisionClaimContract")
        self.contract = contract

    def check(
        self,
        records: Iterable[DecisionClaimRecord],
    ) -> tuple[DecisionClaimConflict, ...]:
        self.contract.assert_available()
        materialized = tuple(records)
        if any(not isinstance(record, DecisionClaimRecord) for record in materialized):
            raise TypeError("records must contain DecisionClaimRecord values")

        known_refs = {record.ref for record in materialized}
        by_slot: dict[DecisionSlotV2, list[DecisionObservation]] = {}
        for record in materialized:
            for raw in record.claims:
                claim = DecisionClaimV2.from_bytes(raw, self.contract)
                if claim.supersedes is not None:
                    target = claim.supersedes
                    if target not in known_refs:
                        raise DecisionClaimReferenceError(
                            f"supersedes target is absent from the request: {target!r}"
                        )
                    if target == record.ref:
                        raise DecisionClaimReferenceError("a claim cannot supersede itself")
                    if (
                        target.device_id == record.ref.device_id
                        and target.local_seq >= record.ref.local_seq
                    ):
                        raise DecisionClaimReferenceError(
                            "supersedes target is not an earlier event on the same device"
                        )
                by_slot.setdefault(claim.slot, []).append(
                    DecisionObservation(
                        ref=record.ref,
                        conclusion_type=claim.conclusion_type,
                        conclusion_bytes=claim.conclusion_bytes,
                    )
                )

        conflicts: list[DecisionClaimConflict] = []
        for slot in sorted(
            by_slot,
            key=lambda item: (item.entity_kind, item.entity_id, item.slot_name),
        ):
            unique: dict[tuple[str, bytes], DecisionObservation] = {}
            for observation in by_slot[slot]:
                unique.setdefault(
                    (observation.conclusion_type, observation.conclusion_bytes),
                    observation,
                )
            if len(unique) > 1:
                observations = tuple(
                    sorted(
                        unique.values(),
                        key=lambda item: (item.ref.device_id, item.ref.local_seq),
                    )
                )
                conflicts.append(DecisionClaimConflict(slot=slot, observations=observations))
        return tuple(conflicts)


def decode_decision_claim(
    raw: bytes,
    contract: DecisionClaimContract | None = None,
) -> DecisionClaimV2:
    if contract is None:
        contract = DecisionClaimContract.load()
    contract.assert_available()
    return DecisionClaimV2.from_bytes(raw, contract)


def encode_decision_claim(claim: DecisionClaimV2) -> bytes:
    if not isinstance(claim, DecisionClaimV2):
        raise TypeError("claim must be a DecisionClaimV2")
    return claim.to_bytes()


__all__ = [
    "CONTENT_TYPES",
    "DECISION_CLAIM_SCHEMA",
    "DECISION_CONCLUSION_SCHEMA",
    "DECISION_SLOT_SCHEMA",
    "DEVICE_EVENT_REF_SCHEMA",
    "GOLDEN_FILENAME",
    "GOLDEN_SCHEMA",
    "HIGH_RISK_HUMAN_APPROVALS",
    "HUMAN_APPROVAL_MODE",
    "HUMAN_APPROVER",
    "HUMAN_REQUESTER",
    "INDEPENDENT_ACCEPTOR",
    "REQUIRED_HUMAN_APPROVALS",
    "SCHEMA_FILENAME",
    "DecisionClaimConflict",
    "DecisionClaimContract",
    "DecisionClaimContractError",
    "DecisionClaimDecodeError",
    "DecisionClaimError",
    "DecisionClaimGate",
    "DecisionClaimRecord",
    "DecisionClaimV2",
    "DecisionObservation",
    "DecisionSlotV2",
    "DeviceEventRef",
    "decode_decision_claim",
    "encode_decision_claim",
    "validate_human_approval_metadata",
]

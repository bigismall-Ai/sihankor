"""Team B-owned DecisionClaim v2 schema surface and transport gate."""
from __future__ import annotations

import json
from pathlib import Path

from .canonical import decode_canonical_base64, strict_json_object
from .contracts import (
    DECISION_CLAIM_SCHEMA,
    ContractError,
    DecisionClaimError,
    DecisionClaimTransport,
    DecisionClaimUnavailable,
    DecisionClaimV2,
    DeviceEventRef,
    TransportReceipt,
)

_SCHEMA_ID = "urn:sihankor:decision-claim-v2"
_REQUIRED_KEYS = {
    "schema_version",
    "claim_id",
    "device_id",
    "slot",
    "conclusion_base64",
    "supersedes",
    "source_event_ref",
    "created_at",
}


def _decode_device_ref(value: object, field_name: str) -> DeviceEventRef:
    if not isinstance(value, dict):
        raise ContractError(f"{field_name} must be a v2 DeviceEventRef object")
    if set(value) != {"device_id", "local_seq"}:
        raise ContractError(f"{field_name} has invalid v2 DeviceEventRef fields")
    return DeviceEventRef(device_id=value["device_id"], local_seq=value["local_seq"])


def encode_decision_claim(claim: DecisionClaimV2) -> bytes:
    if type(claim) is not DecisionClaimV2:
        raise DecisionClaimError("invalid_claim_type")
    return claim.canonical_bytes


def decode_decision_claim(raw: bytes) -> DecisionClaimV2:
    value = strict_json_object(raw, required=_REQUIRED_KEYS)
    if value["schema_version"] != DECISION_CLAIM_SCHEMA:
        raise DecisionClaimError("unsupported DecisionClaim schema_version")
    supersedes_value = value["supersedes"]
    if supersedes_value is not None and not isinstance(supersedes_value, dict):
        raise DecisionClaimError("supersedes must be v2 DeviceEventRef; v1 aliases are forbidden")
    return DecisionClaimV2(
        schema_version=value["schema_version"],
        claim_id=value["claim_id"],
        device_id=value["device_id"],
        slot=value["slot"],
        conclusion_bytes=decode_canonical_base64(value["conclusion_base64"]),
        supersedes=(
            _decode_device_ref(supersedes_value, "supersedes")
            if supersedes_value is not None
            else None
        ),
        source_event_ref=_decode_device_ref(value["source_event_ref"], "source_event_ref"),
        created_at=value["created_at"],
    )


class DecisionClaimGate:
    """Fail closed unless the Team B v2 schema and golden are both usable."""

    def __init__(self, *, schema_path: Path | None, golden_path: Path | None) -> None:
        self.schema_path = schema_path
        self.golden_path = golden_path

    def _load(self) -> None:
        if self.schema_path is None or self.golden_path is None:
            raise DecisionClaimUnavailable("DecisionClaim schema/golden not supplied")
        if not self.schema_path.is_file() or not self.golden_path.is_file():
            raise DecisionClaimUnavailable("DecisionClaim schema/golden missing")
        try:
            schema = json.loads(self.schema_path.read_text(encoding="utf-8"))
            golden = json.loads(self.golden_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise DecisionClaimUnavailable("DecisionClaim schema/golden unreadable") from exc
        if not isinstance(schema, dict) or schema.get("$id") != _SCHEMA_ID:
            raise DecisionClaimUnavailable("DecisionClaim schema identity mismatch")
        if not isinstance(golden, dict) or golden.get("schema_version") != DECISION_CLAIM_SCHEMA:
            raise DecisionClaimUnavailable("DecisionClaim golden schema mismatch")
        vectors = golden.get("vectors")
        if not isinstance(vectors, list) or not vectors:
            raise DecisionClaimUnavailable("DecisionClaim golden has no vectors")

    def validate(self, claim: DecisionClaimV2) -> bytes:
        self._load()
        raw = encode_decision_claim(claim)
        decode_decision_claim(raw)
        return raw

    def transport(
        self,
        transport: DecisionClaimTransport,
        claim: DecisionClaimV2,
    ) -> TransportReceipt:
        raw = self.validate(claim)
        if not isinstance(transport, DecisionClaimTransport):
            raise DecisionClaimError("invalid_transport_type")
        receipt = transport.transport(claim)
        if type(receipt) is not TransportReceipt:
            raise DecisionClaimError("invalid_transport_receipt_type")
        if receipt.accepted and receipt.transported_bytes != raw:
            raise DecisionClaimError("transport_changed_claim_bytes")
        return receipt


__all__ = [
    "DecisionClaimGate",
    "decode_decision_claim",
    "encode_decision_claim",
]

"""Fail-closed readiness assessment for the future v0.4 adapter wiring."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .contracts import FINAL_WIRING_STATUS, IntegrationError

READY_FOR_V04_WIRING = "READY_FOR_V04_WIRING"

_REQUIRED_ARTIFACTS = (
    "CCR-ZCODE-SUPPLEMENTAL-RULING-001.md",
    "CONTRACT-CHANGE-REQUEST-v0.4.md",
    "CCR-TEST-MATRIX-v0.4.md",
    "redtest-harness-v0.4.json",
    "event-type-migration-map.json",
    "SCHEMA-DRAFT.md",
    "Z1-PROJECTION-PROOF.md",
    "Z2-FREEZE-CONTROL-TABLE.md",
    "Z4-CONSUMPTION-STATE-MACHINE.md",
    "Z6-NONALLOW-LIGHTS.md",
    "Z7-REF-SCOPE-ZEROCRYPTO-GATE.md",
    "golden-vectors.json",
    "z2-control-golden.json",
    "decision-claim-v2.golden.json",
    "provider-v0.4-contract.md",
    "provider-v0.4-golden.json",
    "z7-target-manifest.json",
    "z7-dependency-manifest.txt",
    "z7-five-layer-gate.py",
    "schemas/i2-event-page-v2.schema.json",
    "schemas/i2-projected-event-page-v2.schema.json",
    "schemas/i2-event-package-v2.schema.json",
    "schemas/append-envelope-v1.schema.json",
    "schemas/freeze-receipt-v1.schema.json",
    "schemas/i1-checkpoint-control-v1.schema.json",
    "schemas/ledger-control-request-v1.schema.json",
    "schemas/checkpoint-receipt-v1.schema.json",
    "schemas/control-rejection-receipt-v1.schema.json",
    "schemas/authorization-consume-intent-v1.schema.json",
    "schemas/authorization-consume-result-v1.schema.json",
    "schemas/authorization-consume-compensation-v1.schema.json",
    "schemas/i4-authorization-binding-v2.schema.json",
    "schemas/i4-acceptance-request-v2.schema.json",
    "schemas/i4-acceptance-conclusion-v2.schema.json",
    "schemas/i1-authorization-control-v1.schema.json",
    "schemas/i5-checkpoint-ref-v1.schema.json",
    "schemas/i2-read-checkpoint-v2.schema.json",
    "schemas/decision-claim-v2.schema.json",
    "independent-golden/decode_golden.py",
    "independent-golden/DECODER-SPEC.md",
    "independent-golden/SELFTEST.json",
)


class ReadinessError(IntegrationError):
    """Raised when a caller attempts wiring before v0.4 readiness."""


@dataclass(frozen=True)
class V04Signoff:
    team_a: bool = False
    team_b: bool = False
    zcode: bool = False
    team_a_evidence: str = ""
    team_b_evidence: str = ""
    zcode_evidence: str = ""

    def __post_init__(self) -> None:
        for name in ("team_a", "team_b", "zcode"):
            value = getattr(self, name)
            if not isinstance(value, bool):
                raise ValueError(f"{name} must be bool")
        for name in ("team_a_evidence", "team_b_evidence", "zcode_evidence"):
            value = getattr(self, name)
            if not isinstance(value, str):
                raise ValueError(f"{name} must be str")

    @property
    def complete(self) -> bool:
        return (
            self.team_a
            and self.team_b
            and self.zcode
            and bool(self.team_a_evidence.strip())
            and bool(self.team_b_evidence.strip())
            and bool(self.zcode_evidence.strip())
        )

    def missing(self) -> tuple[str, ...]:
        missing: list[str] = []
        for party, approved, evidence in (
            ("team_a", self.team_a, self.team_a_evidence),
            ("team_b", self.team_b, self.team_b_evidence),
            ("zcode", self.zcode, self.zcode_evidence),
        ):
            if not approved:
                missing.append(f"signoff.{party}")
            elif not evidence.strip():
                missing.append(f"signoff.{party}_evidence")
        return tuple(missing)


@dataclass(frozen=True)
class ReadinessReport:
    status: str
    ready: bool
    missing: tuple[str, ...]
    invalid: tuple[str, ...]
    signoff: V04Signoff | None
    final_wiring_status: str = FINAL_WIRING_STATUS

    @property
    def blocked(self) -> bool:
        return not self.ready


def required_artifacts() -> tuple[str, ...]:
    return _REQUIRED_ARTIFACTS


def _validate_artifact(path: Path) -> str | None:
    try:
        if not path.is_file():
            return "missing"
        if path.stat().st_size == 0:
            return "empty"
        if path.suffix == ".json":
            value = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(value, (dict, list)):
                return "json_root_type"
        elif path.suffix == ".py":
            compile(path.read_text(encoding="utf-8"), str(path), "exec")
        else:
            path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, SyntaxError) as exc:
        return f"unreadable:{type(exc).__name__}"
    return None


def assess_readiness(
    artifact_root: Path | str | None,
    *,
    signoff: V04Signoff | None = None,
) -> ReadinessReport:
    missing: list[str] = []
    invalid: list[str] = []
    if signoff is not None and type(signoff) is not V04Signoff:
        invalid.append("signoff:type")
        signoff = None
    if artifact_root is None:
        missing.append("artifact_root")
        root = None
    elif isinstance(artifact_root, (str, Path)):
        root = Path(artifact_root)
        if not root.is_dir():
            missing.append("artifact_root")
    else:
        invalid.append("artifact_root:type")
        root = None

    if root is not None:
        for relative in _REQUIRED_ARTIFACTS:
            problem = _validate_artifact(root / relative)
            if problem == "missing":
                missing.append(relative)
            elif problem is not None:
                invalid.append(f"{relative}:{problem}")

    signoff_missing = signoff.missing() if signoff is not None else (
        "signoff.team_a",
        "signoff.team_b",
        "signoff.zcode",
        "signoff.team_a_evidence",
        "signoff.team_b_evidence",
        "signoff.zcode_evidence",
    )
    missing.extend(signoff_missing)
    ready = not missing and not invalid
    return ReadinessReport(
        status=READY_FOR_V04_WIRING if ready else FINAL_WIRING_STATUS,
        ready=ready,
        missing=tuple(dict.fromkeys(missing)),
        invalid=tuple(dict.fromkeys(invalid)),
        signoff=signoff,
    )


def require_ready(report: ReadinessReport) -> None:
    if type(report) is not ReadinessReport:
        raise ReadinessError("invalid_readiness_report_type")
    if not report.ready:
        raise ReadinessError(
            "v0.4 readiness blocked: "
            + ", ".join(report.missing + report.invalid)
        )


__all__ = [
    "READY_FOR_V04_WIRING",
    "ReadinessError",
    "ReadinessReport",
    "V04Signoff",
    "assess_readiness",
    "required_artifacts",
    "require_ready",
]

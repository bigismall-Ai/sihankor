"""Fail-closed readiness assessment for the future v0.4 adapter wiring."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from .contracts import FINAL_WIRING_STATUS, IntegrationError

READY_FOR_V04_WIRING = "READY_FOR_V04_WIRING"
REQUIRED_APPROVALS = 1
HIGH_RISK_APPROVALS = 1
HUMAN_AUTHORIZATION_MODE = "human-single-approval"
REQUESTER_IDENTITY = "OpenCode"
APPROVER_IDENTITY = "用户"
ACCEPTOR_IDENTITY = "mcode CLI"
INDEPENDENT_ACCEPTANCE_MODEL = "minimax-m3.1-flash"
RESUME_EVIDENCE_SCHEMA = "production-resume-evidence/v1"
SECOND_HUMAN_APPROVAL_REQUIRED = False
ARTIFACT_ROOT_ENV = "SIH_GOVERNANCE_V04_ARTIFACT_ROOT"

_REQUIRED_ARTIFACTS = (
    "CCR-ZCODE-SUPPLEMENTAL-RULING-001.md",
    "CCR-ZCODE-DIRECTION-CORRECTION-002.md",
    "CONTRACT-CHANGE-REQUEST-v0.4.md",
    "CCR-TEST-MATRIX-v0.4.md",
    "redtest-harness-v0.4.json",
    "event-type-registry-v1.json",
    "legacy-event-type-map-v1.json",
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
    "schemas/event-type-registry-v1.schema.json",
    "schemas/legacy-event-type-map-v1.schema.json",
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
class HumanApprovalPolicy:
    """Current human authorization policy: one user approval, independent acceptance."""

    required_approvals: int = REQUIRED_APPROVALS
    high_risk_approvals: int = HIGH_RISK_APPROVALS
    mode: str = HUMAN_AUTHORIZATION_MODE
    requester: str = REQUESTER_IDENTITY
    approver: str = APPROVER_IDENTITY
    acceptor: str = ACCEPTOR_IDENTITY

    def __post_init__(self) -> None:
        if self.required_approvals != 1 or self.high_risk_approvals != 1:
            raise ValueError("human authorization requires exactly one approval, including high risk")
        if self.mode != HUMAN_AUTHORIZATION_MODE:
            raise ValueError("human authorization mode must be human-single-approval")
        for name in ("requester", "approver", "acceptor"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a non-empty string")
        if self.acceptor == self.approver:
            raise ValueError("acceptor must differ from approver")

    def to_dict(self) -> dict[str, object]:
        return {
            "required_approvals": self.required_approvals,
            "high_risk_approvals": self.high_risk_approvals,
            "mode": self.mode,
            "requester": self.requester,
            "approver": self.approver,
            "acceptor": self.acceptor,
            "independent_acceptance_model": INDEPENDENT_ACCEPTANCE_MODEL,
            "second_human_approval_required": SECOND_HUMAN_APPROVAL_REQUIRED,
        }


@dataclass(frozen=True)
class ResumeAuthorizationEvidence:
    """Machine evidence for post-acceptance production write restoration."""

    schema_version: str = RESUME_EVIDENCE_SCHEMA
    acceptance_model: str = INDEPENDENT_ACCEPTANCE_MODEL
    independent_acceptance: bool = False
    independent_closure: bool = False
    acceptance_ref: str = ""
    closure_ref: str = ""
    human_approval_ref: str = ""
    window_ref: str = ""
    scope_ref: str = ""
    v1_v2_green: bool = False
    v04_signoff: bool = False
    production_sentinel: bool = False
    writer_lock: bool = False
    db_holder_clear: bool = False
    page_ledger: bool = False
    master_precheck: bool = False

    def __post_init__(self) -> None:
        if self.schema_version != RESUME_EVIDENCE_SCHEMA:
            raise ValueError("unsupported production resume evidence schema_version")
        if self.acceptance_model != INDEPENDENT_ACCEPTANCE_MODEL:
            raise ValueError("acceptance_model must be minimax-m3.1-flash")
        for name in (
            "independent_acceptance",
            "independent_closure",
            "v1_v2_green",
            "v04_signoff",
            "production_sentinel",
            "writer_lock",
            "db_holder_clear",
            "page_ledger",
            "master_precheck",
        ):
            if not isinstance(getattr(self, name), bool):
                raise ValueError(f"{name} must be bool")
        for name in (
            "acceptance_ref",
            "closure_ref",
            "human_approval_ref",
            "window_ref",
            "scope_ref",
        ):
            if not isinstance(getattr(self, name), str):
                raise ValueError(f"{name} must be a string")

    def missing(self) -> tuple[str, ...]:
        missing: list[str] = []
        for name in (
            "independent_acceptance",
            "independent_closure",
            "v1_v2_green",
            "v04_signoff",
            "production_sentinel",
            "writer_lock",
            "db_holder_clear",
            "page_ledger",
            "master_precheck",
        ):
            if getattr(self, name) is not True:
                missing.append(name)
        for name in (
            "acceptance_ref",
            "closure_ref",
            "human_approval_ref",
            "window_ref",
            "scope_ref",
        ):
            if not getattr(self, name).strip():
                missing.append(name)
        return tuple(missing)

    @property
    def authorized(self) -> bool:
        return not self.missing()

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "acceptance_model": self.acceptance_model,
            "independent_acceptance": self.independent_acceptance,
            "independent_closure": self.independent_closure,
            "acceptance_ref": self.acceptance_ref,
            "closure_ref": self.closure_ref,
            "human_approval_ref": self.human_approval_ref,
            "window_ref": self.window_ref,
            "scope_ref": self.scope_ref,
            "v1_v2_green": self.v1_v2_green,
            "v04_signoff": self.v04_signoff,
            "production_sentinel": self.production_sentinel,
            "writer_lock": self.writer_lock,
            "db_holder_clear": self.db_holder_clear,
            "page_ledger": self.page_ledger,
            "master_precheck": self.master_precheck,
            "second_human_approval_required": SECOND_HUMAN_APPROVAL_REQUIRED,
        }


def assess_resume_authorization(
    evidence: ResumeAuthorizationEvidence | None,
    *,
    error: str | None = None,
) -> dict[str, object]:
    missing = list(evidence.missing()) if evidence is not None else ["resume_evidence"]
    if error:
        missing.insert(0, f"resume_evidence:{error}")
    return {
        "authorized": evidence is not None and not missing,
        "status": "RESUME_AUTHORIZED" if evidence is not None and not missing else "RESUME_BLOCKED",
        "missing": tuple(dict.fromkeys(missing)),
        "second_human_approval_required": SECOND_HUMAN_APPROVAL_REQUIRED,
        "evidence": evidence.to_dict() if evidence is not None else None,
    }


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


def resolve_artifact_root(
    explicit: Path | str | None = None,
    *,
    environ=None,
) -> Path | None:
    """Resolve the optional v0.4 artifact root without changing readiness.

    An explicit argument always wins.  The environment fallback is opt-in and
    defaults to off; it only selects an input path and never authorizes cutover,
    production writes, or final wiring.
    """
    if explicit is not None:
        return Path(explicit).expanduser() if isinstance(explicit, (str, Path)) else explicit
    env = os.environ if environ is None else environ
    raw = env.get(ARTIFACT_ROOT_ENV)
    if isinstance(raw, str) and raw.strip():
        return Path(raw.strip()).expanduser()
    return None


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
    "ACCEPTOR_IDENTITY",
    "APPROVER_IDENTITY",
    "HIGH_RISK_APPROVALS",
    "HUMAN_AUTHORIZATION_MODE",
    "HumanApprovalPolicy",
    "INDEPENDENT_ACCEPTANCE_MODEL",
    "READY_FOR_V04_WIRING",
    "REQUESTER_IDENTITY",
    "REQUIRED_APPROVALS",
    "RESUME_EVIDENCE_SCHEMA",
    "SECOND_HUMAN_APPROVAL_REQUIRED",
    "ReadinessError",
    "ReadinessReport",
    "ResumeAuthorizationEvidence",
    "V04Signoff",
    "assess_readiness",
    "assess_resume_authorization",
    "required_artifacts",
    "require_ready",
    "resolve_artifact_root",
]

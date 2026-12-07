"""Production write-recovery precheck (PRODUCTION-PREDECISIONS §4).

The decision is a pure function of nine booleans.  All nine must be true:

1. ``independent_acceptance``  -- mcode CLI independent acceptance passed
2. ``independent_closure``     -- mcode CLI independent close-out passed
3. ``v1_v2_green``             -- V1/V2 green (no production write before both)
4. ``v04_signoff``             -- v0.4 three-party signoff complete
5. ``production_sentinel``     -- production sentinel precheck passed
6. ``writer_lock``             -- writer lock obtainable with a known owner
7. ``db_holder_clear``         -- DB holder precheck clear
8. ``page_ledger``             -- page-ledger precheck passed
9. ``master_precheck``         -- master precheck passed

Any false value returns ``HALTED`` naming the first failing item in declaration
order (deterministic: same input -> same reason).  The policy never touches
production, never performs the restore, and computes no digest, signature,
key, nonce or certificate chain -- it is a decision table, nothing else.

``SECOND_HUMAN_APPROVAL_REQUIRED`` is false by the direction-correction 002
ruling: independent acceptance is not a second human approval.  The constant is
re-exported from :mod:`readiness` so the two faces cannot drift.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .readiness import SECOND_HUMAN_APPROVAL_REQUIRED  # noqa: F401  re-export (same object)

RESTORE_PRODUCTION_WRITES = "RESTORE_PRODUCTION_WRITES"
HALTED = "HALTED"

# Declaration order is the decision order: first false item wins (the reason is
# the first failure in this exact sequence, so it is reproducible).
CONDITIONS: tuple[tuple[str, str], ...] = (
    ("independent_acceptance", "mcode independent acceptance not passed"),
    ("independent_closure", "mcode independent close-out not passed"),
    ("v1_v2_green", "V1/V2 not fully green"),
    ("v04_signoff", "v0.4 signoff not complete"),
    ("production_sentinel", "production sentinel precheck failed"),
    ("writer_lock", "writer lock not obtainable or owner unknown"),
    ("db_holder_clear", "DB holder precheck failed"),
    ("page_ledger", "page-ledger precheck failed"),
    ("master_precheck", "master precheck failed"),
)

CONDITION_NAMES: tuple[str, ...] = tuple(name for name, _ in CONDITIONS)


class RecoveryPolicyError(ValueError):
    """Inputs are not nine booleans -- refuse to decide (fail-closed)."""


@dataclass(frozen=True)
class ProductionWriteRecoveryPrecheck:
    """Nine boolean conditions; ``evaluate()`` returns a deterministic verdict."""

    independent_acceptance: bool = False
    independent_closure: bool = False
    v1_v2_green: bool = False
    v04_signoff: bool = False
    production_sentinel: bool = False
    writer_lock: bool = False
    db_holder_clear: bool = False
    page_ledger: bool = False
    master_precheck: bool = False

    def __post_init__(self) -> None:
        for name in CONDITION_NAMES:
            value = getattr(self, name)
            if not isinstance(value, bool):
                raise RecoveryPolicyError(f"{name} must be bool, got {type(value).__name__}")

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "ProductionWriteRecoveryPrecheck":
        """Build from a mapping; keys must be exactly the nine names (no extras)."""
        if not isinstance(value, Mapping):
            raise RecoveryPolicyError("recovery precheck input must be a mapping")
        keys = set(value)
        expected = set(CONDITION_NAMES)
        missing = sorted(expected - keys)
        extra = sorted(keys - expected)
        if missing or extra:
            raise RecoveryPolicyError(
                f"recovery precheck keys must be exactly {sorted(expected)};"
                f" missing={missing} extra={extra}"
            )
        return cls(**{name: value[name] for name in CONDITION_NAMES})  # type: ignore[arg-type]

    def first_failure(self) -> str | None:
        """First false condition name in declaration order, or None when all true."""
        for name, _reason in CONDITIONS:
            if getattr(self, name) is not True:
                return name
        return None

    def evaluate(self) -> "RecoveryVerdict":
        """Pure decision: all true -> RESTORE, otherwise HALTED with the reason."""
        failures = [name for name in CONDITION_NAMES if getattr(self, name) is not True]
        if not failures:
            return RecoveryVerdict(
                decision=RESTORE_PRODUCTION_WRITES,
                first_failure=None,
                reason=None,
                failed_conditions=(),
            )
        first = failures[0]
        reason = dict(CONDITIONS)[first]
        return RecoveryVerdict(
            decision=HALTED,
            first_failure=first,
            reason=reason,
            failed_conditions=tuple(failures),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "second_human_approval_required": SECOND_HUMAN_APPROVAL_REQUIRED,
            "conditions": {name: getattr(self, name) for name in CONDITION_NAMES},
        }


@dataclass(frozen=True)
class RecoveryVerdict:
    """Decision plus the first failure -- ordered tuple of failures for audit."""

    decision: str
    first_failure: str | None
    reason: str | None
    failed_conditions: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "decision": self.decision,
            "first_failure": self.first_failure,
            "reason": self.reason,
            "failed_conditions": list(self.failed_conditions),
            "second_human_approval_required": SECOND_HUMAN_APPROVAL_REQUIRED,
        }


__all__ = [
    "CONDITION_NAMES",
    "CONDITIONS",
    "HALTED",
    "RESTORE_PRODUCTION_WRITES",
    "ProductionWriteRecoveryPrecheck",
    "RecoveryPolicyError",
    "RecoveryVerdict",
    "SECOND_HUMAN_APPROVAL_REQUIRED",
]

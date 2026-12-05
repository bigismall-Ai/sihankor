"""Production predecisions section 4: deterministic write-recovery contract.

The evaluator is pure and side-effect free.  It never touches production and it
never treats independent acceptance or close as a second human approval.
"""
from __future__ import annotations

from dataclasses import dataclass

from .contracts import ContractError


RESTORE_PRODUCTION_WRITES = "RESTORE_PRODUCTION_WRITES"
HALT_PRODUCTION_WRITES = "HALTED"
SECOND_HUMAN_APPROVAL_REQUIRED = False


@dataclass(frozen=True)
class ProductionWriteRecoveryPrecheck:
    acceptance_passed: bool
    close_passed: bool
    within_authorized_window: bool
    within_authorized_scope: bool
    production_sentinel_passed: bool
    writer_lock_passed: bool
    db_holder_passed: bool
    page_ledger_passed: bool
    master_precheck_passed: bool

    def __post_init__(self) -> None:
        for name in (
            "acceptance_passed",
            "close_passed",
            "within_authorized_window",
            "within_authorized_scope",
            "production_sentinel_passed",
            "writer_lock_passed",
            "db_holder_passed",
            "page_ledger_passed",
            "master_precheck_passed",
        ):
            if not isinstance(getattr(self, name), bool):
                raise ContractError(f"{name} must be bool")

    @property
    def checks(self) -> tuple[tuple[str, bool], ...]:
        return (
            ("acceptance_passed", self.acceptance_passed),
            ("close_passed", self.close_passed),
            ("within_authorized_window", self.within_authorized_window),
            ("within_authorized_scope", self.within_authorized_scope),
            ("production_sentinel_passed", self.production_sentinel_passed),
            ("writer_lock_passed", self.writer_lock_passed),
            ("db_holder_passed", self.db_holder_passed),
            ("page_ledger_passed", self.page_ledger_passed),
            ("master_precheck_passed", self.master_precheck_passed),
        )

    @property
    def decision(self) -> str:
        return RESTORE_PRODUCTION_WRITES if all(passed for _, passed in self.checks) else HALT_PRODUCTION_WRITES

    @property
    def reason_code(self) -> str:
        for name, passed in self.checks:
            if not passed:
                return f"PRODUCTION_RECOVERY_{name.upper()}"
        return "PRODUCTION_RECOVERY_READY"

    def require_restore(self) -> None:
        if self.decision != RESTORE_PRODUCTION_WRITES:
            raise ContractError(self.reason_code)


__all__ = [
    "HALT_PRODUCTION_WRITES",
    "RESTORE_PRODUCTION_WRITES",
    "SECOND_HUMAN_APPROVAL_REQUIRED",
    "ProductionWriteRecoveryPrecheck",
]

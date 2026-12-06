"""Shared fail-closed errors for governance recovery."""

from __future__ import annotations


CHECKPOINT_AUTHORITY_VIOLATION = "checkpoint_authority_violation"


class MarkerError(RuntimeError):
    """The marker log is absent in an invalid way, residual, or divergent."""


class CheckpointAuthorityViolation(MarkerError):
    """I5 attempted to store or accept checkpoint authority instead of a ref."""

    reason_code = CHECKPOINT_AUTHORITY_VIOLATION

    def __init__(self, detail: str):
        super().__init__(f"{self.reason_code}: {detail}")


__all__ = [
    "CHECKPOINT_AUTHORITY_VIOLATION",
    "CheckpointAuthorityViolation",
    "MarkerError",
]

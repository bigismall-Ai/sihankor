"""Non-cryptographic, fail-stop governance recovery."""

from .contracts import (
    AcceptanceResult,
    AuthorizationResult,
    BackupResult,
    CloseResult,
    RecoveryError,
    Round,
    StageResult,
    SwitchResult,
)
from .protocol import RecoveryProtocol
from .verify import read_active, verify_generation

__all__ = [
    "AcceptanceResult",
    "AuthorizationResult",
    "BackupResult",
    "CloseResult",
    "RecoveryError",
    "RecoveryProtocol",
    "Round",
    "StageResult",
    "SwitchResult",
    "read_active",
    "verify_generation",
]

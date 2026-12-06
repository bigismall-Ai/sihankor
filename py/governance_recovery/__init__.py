"""Non-cryptographic, fail-stop governance recovery."""

from .checkpoint_refs import (
    CHECKPOINT_AUTHORITY_VIOLATION,
    CHECKPOINT_REF_SCHEMA_VERSION,
    CheckpointAuthorityViolation,
    bind_checkpoint_ref,
)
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
    "CHECKPOINT_AUTHORITY_VIOLATION",
    "CHECKPOINT_REF_SCHEMA_VERSION",
    "AcceptanceResult",
    "AuthorizationResult",
    "BackupResult",
    "CheckpointAuthorityViolation",
    "CloseResult",
    "RecoveryError",
    "RecoveryProtocol",
    "Round",
    "StageResult",
    "SwitchResult",
    "bind_checkpoint_ref",
    "read_active",
    "verify_generation",
]

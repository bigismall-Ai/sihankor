"""Public value objects for the non-cryptographic recovery protocol.

The protocol deliberately uses plain actor names and byte comparisons.  These
objects carry evidence references and outcomes; they are not signatures or
capabilities.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping


@dataclass(frozen=True)
class Round:
    """The durable position of one recovery round."""

    round_id: str
    state: str
    source_active: str | None = None
    gen_id: str | None = None
    reason: str | None = None
    marker_head: int = 0
    actors: Mapping[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.reason is None and self.state != "HALTED"

    @property
    def status(self) -> str:
        return self.state


@dataclass(frozen=True)
class BackupResult:
    round_id: str
    state: str
    ok: bool
    reason: str | None = None
    backup_dir: str | None = None
    manifest_path: str | None = None
    manifest: Mapping[str, Any] = field(default_factory=dict)
    errors: tuple[str, ...] = ()
    marker_head: int = 0

    @property
    def path(self) -> str | None:
        return self.backup_dir


@dataclass(frozen=True)
class StageResult:
    round_id: str
    state: str
    ok: bool
    reason: str | None = None
    staging_dir: str | None = None
    gen_id: str | None = None
    generation_dir: str | None = None
    errors: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    marker_head: int = 0

    @property
    def path(self) -> str | None:
        return self.staging_dir


@dataclass(frozen=True)
class AuthorizationResult:
    round_id: str
    state: str
    ok: bool
    reason: str | None = None
    approvals: tuple[str, ...] = ()
    source_active: str | None = None
    gen_id: str | None = None
    manifest_ref: str | None = None
    marker_head: int = 0


@dataclass(frozen=True)
class SwitchResult:
    round_id: str
    state: str
    ok: bool
    reason: str | None = None
    active: str | None = None
    committed: bool = False
    uncertain: bool = False
    marker_head: int = 0


@dataclass(frozen=True)
class AcceptanceResult:
    round_id: str
    state: str
    ok: bool
    reason: str | None = None
    verifier: str | None = None
    active: str | None = None
    gen_id: str | None = None
    errors: tuple[str, ...] = ()
    marker_head: int = 0


@dataclass(frozen=True)
class CloseResult:
    round_id: str
    state: str
    ok: bool
    reason: str | None = None
    closer: str | None = None
    active: str | None = None
    marker_head: int = 0


class RecoveryError(RuntimeError):
    """An operational failure that must stop the round."""


class SwitchUncertain(RecoveryError):
    """The ACTIVE replacement outcome cannot be reconciled with markers."""


class AlreadyHalted(RecoveryError):
    """The round is already durably halted; no new marker may be appended."""

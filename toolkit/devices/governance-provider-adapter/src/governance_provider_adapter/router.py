"""Opt-in composition of the I6 adapter slot with the I3 authorization router.

The factory is deliberately inactive by default.  Enabling it only selects the
real external-provider route; it does not authorize production writes, consume a
grant, or permit fallback to the manual provider after an external failure.
"""
from __future__ import annotations

import os
from datetime import datetime
from typing import Callable, Mapping

from governance_auth.contracts import ExternalProvider, utc_now
from governance_auth.manual import ManualProvider
from governance_auth.provider import AuthorizationRouter, ProviderFailure

from .adapter import AdapterSlot

FLAG_ENV = "SIH_GOVERNANCE_PROVIDER_V04"
ENABLE_VALUES = ("1", "on", "true")


def provider_v4_enabled(environ: Mapping[str, str] | None = None) -> bool:
    """Return whether the explicit provider-v0.4 route is enabled."""
    env = os.environ if environ is None else environ
    value = env.get(FLAG_ENV)
    return isinstance(value, str) and value.strip() in ENABLE_VALUES


def build_authorization_router(
    external_provider: ExternalProvider | None,
    *,
    manual_provider: ManualProvider | None = None,
    timeout: float | None = 5.0,
    clock: Callable[[], datetime] = utc_now,
    enabled: bool | None = None,
    environ: Mapping[str, str] | None = None,
) -> AuthorizationRouter:
    """Build the production-shaped router without enabling it implicitly.

    Disabled mode returns the manual-only router and never touches the supplied
    external provider.  Enabled mode requires an external provider, opens one
    adapter slot, and fails closed if the slot cannot be opened.  The returned
    router never falls back to manual after the external slot is configured.
    """
    selected = provider_v4_enabled(environ) if enabled is None else enabled
    if not isinstance(selected, bool):
        raise ValueError("enabled must be bool or None")
    if not selected:
        return AuthorizationRouter(manual_provider, None, timeout=timeout, clock=clock)
    if external_provider is None:
        raise ValueError("external_provider is required when provider v0.4 is enabled")
    slot = AdapterSlot(external_provider, timeout_seconds=timeout, clock=clock)
    if not slot.open():
        reason = slot.last_reason_code or "PROVIDER_UNAVAILABLE"
        raise ProviderFailure(f"external provider unavailable: {reason}")
    return AuthorizationRouter(manual_provider, slot, timeout=timeout, clock=clock)


__all__ = [
    "ENABLE_VALUES",
    "FLAG_ENV",
    "build_authorization_router",
    "provider_v4_enabled",
]

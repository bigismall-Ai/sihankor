"""I6 real external-provider adapter slot built on the frozen I3 boundary."""

from governance_auth.contracts import (
    AuthorizationRequest,
    Decision,
    DecisionStatus,
    ExternalProvider,
    Grant,
    ProviderDescription,
    RiskLevel,
)

from .adapter import (
    AdapterSlot,
    AdapterState,
    ExternalProviderAdapter,
    FallbackForbiddenError,
    ProviderTimeoutError,
    SlotClosedError,
)
from .secrets import SecretMaterialError, assert_no_secret_material

# Compatibility names from the I6 scaffold; these are aliases to real I3 types,
# not parallel contract definitions.
AuthorizationProvider = ExternalProvider
ProviderCapabilities = ProviderDescription
AuthorizationResult = Decision

__all__ = [
    "AdapterSlot",
    "AdapterState",
    "AuthorizationProvider",
    "AuthorizationRequest",
    "AuthorizationResult",
    "Decision",
    "DecisionStatus",
    "ExternalProvider",
    "ExternalProviderAdapter",
    "FallbackForbiddenError",
    "Grant",
    "ProviderCapabilities",
    "ProviderDescription",
    "ProviderTimeoutError",
    "RiskLevel",
    "SecretMaterialError",
    "SlotClosedError",
    "assert_no_secret_material",
]

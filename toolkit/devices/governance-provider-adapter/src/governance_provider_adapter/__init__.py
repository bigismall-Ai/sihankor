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
from .contract import (
    GOLDEN_FILENAME,
    SCHEMA_FILENAME,
    SCHEMA_VERSION,
    ProviderV4Error,
    canonical_base64,
    decode_provider_v4,
    encode_provider_v4,
    load_provider_v4_golden,
    provider_v4_approval_policy,
    provider_v4_control_rejection,
    provider_v4_from_decision,
    provider_v4_from_description,
    provider_v4_integration_boundary,
    provider_v4_lifecycle,
    validate_provider_v4,
)
from .secrets import SecretMaterialError, assert_no_secret_material
from .router import (
    ENABLE_VALUES,
    FLAG_ENV,
    build_authorization_router,
    provider_v4_enabled,
)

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
    "ENABLE_VALUES",
    "ExternalProvider",
    "ExternalProviderAdapter",
    "FLAG_ENV",
    "FallbackForbiddenError",
    "GOLDEN_FILENAME",
    "Grant",
    "ProviderCapabilities",
    "ProviderDescription",
    "ProviderTimeoutError",
    "ProviderV4Error",
    "RiskLevel",
    "SCHEMA_FILENAME",
    "SCHEMA_VERSION",
    "SecretMaterialError",
    "SlotClosedError",
    "assert_no_secret_material",
    "build_authorization_router",
    "canonical_base64",
    "decode_provider_v4",
    "encode_provider_v4",
    "load_provider_v4_golden",
    "provider_v4_approval_policy",
    "provider_v4_control_rejection",
    "provider_v4_from_decision",
    "provider_v4_from_description",
    "provider_v4_integration_boundary",
    "provider_v4_enabled",
    "provider_v4_lifecycle",
    "validate_provider_v4",
]

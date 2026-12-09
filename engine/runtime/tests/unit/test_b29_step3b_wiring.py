#!/usr/bin/env python3
"""B29 step3B-only wiring seams; all switches remain off by default."""
from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from governance_auth.contracts import (
    AuthorizationRequest,
    DecisionStatus,
    ProviderDescription,
    RiskLevel,
)
from governance_integration.readiness import resolve_artifact_root
from governance_integration.verify_readiness import verify_readiness
from governance_provider_adapter import (
    AdapterSlot,
    build_authorization_router,
    provider_v4_enabled,
)


class _ExternalProvider:
    def __init__(self, *, fail_authorize: bool = False) -> None:
        self.describe_calls = 0
        self.authorize_calls = 0
        self.fail_authorize = fail_authorize

    def describe(self) -> ProviderDescription:
        self.describe_calls += 1
        return ProviderDescription(
            provider_id="b29-external",
            version="4",
            mode="external",
            assurance="opaque-provider-decision",
            available=True,
        )

    def authorize(self, request: AuthorizationRequest):
        self.authorize_calls += 1
        if self.fail_authorize:
            raise RuntimeError("provider secret must not leak")
        raise AssertionError("this fixture only exercises failure closed")


class ArtifactRootResolutionTests(unittest.TestCase):
    def test_default_is_off(self) -> None:
        self.assertIsNone(resolve_artifact_root(environ={}))

    def test_environment_fallback_is_explicit_and_opt_in(self) -> None:
        self.assertEqual(
            resolve_artifact_root(environ={"SIH_GOVERNANCE_V04_ARTIFACT_ROOT": " /tmp/v04 "}),
            Path("/tmp/v04"),
        )
        self.assertIsNone(
            resolve_artifact_root(environ={"SIH_GOVERNANCE_V04_ARTIFACT_ROOT": "   "})
        )

    def test_explicit_argument_wins(self) -> None:
        self.assertEqual(
            resolve_artifact_root(
                "/explicit/v04",
                environ={"SIH_GOVERNANCE_V04_ARTIFACT_ROOT": "/env/v04"},
            ),
            Path("/explicit/v04"),
        )


class ReadinessScratchTests(unittest.TestCase):
    def test_persistent_scratch_base_is_used_and_run_directory_removed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            scratch = root / "scratch"
            repo.mkdir()
            report = verify_readiness(
                None,
                repo_root=repo,
                scratch_root=scratch,
            )
            self.assertFalse(report["ready"])
            self.assertTrue(scratch.is_dir())
            self.assertEqual(list(scratch.iterdir()), [])

    def test_scratch_inside_protected_repo_is_rejected_without_creation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            scratch = repo / "scratch"
            report = verify_readiness(
                None,
                repo_root=repo,
                scratch_root=scratch,
            )
            self.assertFalse(report["ready"])
            self.assertIn("scratch_root:inside_protected_root", report["artifact_status"]["invalid"])
            self.assertFalse(scratch.exists())


class ProviderRouterTests(unittest.TestCase):
    def test_provider_flag_values(self) -> None:
        self.assertFalse(provider_v4_enabled({}))
        self.assertTrue(provider_v4_enabled({"SIH_GOVERNANCE_PROVIDER_V04": "1"}))
        self.assertTrue(provider_v4_enabled({"SIH_GOVERNANCE_PROVIDER_V04": "on"}))
        self.assertFalse(provider_v4_enabled({"SIH_GOVERNANCE_PROVIDER_V04": "yes"}))

    def test_default_off_never_touches_external_provider(self) -> None:
        external = _ExternalProvider()
        router = build_authorization_router(external, environ={})
        self.assertIsNone(router.external)
        self.assertEqual(external.describe_calls, 0)
        self.assertEqual(external.authorize_calls, 0)

    def test_enabled_route_opens_real_adapter_slot(self) -> None:
        external = _ExternalProvider()
        router = build_authorization_router(
            external,
            environ={"SIH_GOVERNANCE_PROVIDER_V04": "1"},
        )
        self.assertIsInstance(router.external, AdapterSlot)
        self.assertIs(router.external.state.value, "OPEN")
        self.assertGreaterEqual(external.describe_calls, 1)

    def test_enabled_route_requires_external_provider(self) -> None:
        with self.assertRaises(ValueError):
            build_authorization_router(None, enabled=True)

    def test_external_failure_never_falls_back_to_manual(self) -> None:
        external = _ExternalProvider(fail_authorize=True)
        manual = mock.Mock()
        manual.authorize.side_effect = AssertionError("manual fallback is forbidden")
        router = build_authorization_router(
            external,
            manual_provider=manual,
            enabled=True,
        )
        request = AuthorizationRequest(
            work_order_id="wo-b29",
            version=1,
            target="target",
            operation="execute",
            scope="step3B-only",
            expected_state_version=0,
            risk=RiskLevel.HIGH,
            requester="OpenCode",
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
            operation_id="op-b29",
        )
        decision = router.authorize(request)
        self.assertIs(decision.status, DecisionStatus.UNKNOWN)
        manual.authorize.assert_not_called()


if __name__ == "__main__":
    unittest.main()

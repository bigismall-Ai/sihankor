"""Z7 mechanical gate and request-local opaque-ref tests.

All fixtures live in TemporaryDirectory.  The suite is intended to be run by
architecture-prep/run_adr005_fenced_tests.py with this worktree selected as the
read-only code tree.
"""

from __future__ import annotations

import base64
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
TOOLS = REPO_ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from zero_crypto_gate import (  # noqa: E402
    GateConfig,
    OpaqueRef,
    RefInputError,
    RefObservation,
    check_ref_conflicts,
    main,
    run_gate,
)


class ZeroCryptoGateTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(prefix="z7-gate-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "py").mkdir()
        (self.root / "py" / "sample_pkg").mkdir()
        (self.root / "py" / "sample_pkg" / "__init__.py").write_text(
            '"""Clean synthetic target."""\n', encoding="utf-8"
        )
        (self.root / "pyproject.toml").write_text(
            '[project]\nname = "sample"\nversion = "0"\ndependencies = []\n',
            encoding="utf-8",
        )

    def write_target(self, text: str) -> None:
        (self.root / "py" / "sample_pkg" / "core.py").write_text(text, encoding="utf-8")

    def config(self, **overrides: object) -> GateConfig:
        values: dict[str, object] = {
            "repo_root": self.root,
            "targets": (Path("py/sample_pkg"),),
            "dependency_roots": (Path("py"),),
            "dependency_manifests": (Path("pyproject.toml"),),
        }
        values.update(overrides)
        return GateConfig(**values)  # type: ignore[arg-type]

    def test_positive_control_clean_target_and_graph_pass(self) -> None:
        self.write_target(
            "from __future__ import annotations\n"
            "from dataclasses import dataclass\n"
            "import json\n\n"
            "@dataclass(frozen=True)\n"
            "class Payload:\n"
            "    content_bytes: bytes\n\n"
            "def render(value: Payload) -> str:\n"
            "    return json.dumps({'content_bytes': value.content_bytes.hex()})\n"
        )
        result = run_gate(self.config())
        self.assertTrue(result.ok, result.findings)
        self.assertEqual(result.reason_code, "Z7_GATE_OK")
        self.assertEqual(result.counts["files_scanned"], 2)

    def test_forbidden_import_is_mechanical_red(self) -> None:
        self.write_target("import hashlib\n")
        result = run_gate(self.config())
        self.assertFalse(result.ok)
        self.assertEqual(result.reason_code, "Z7_CRYPTO_IMPORT")
        self.assertTrue(any(item.reason_code == "Z7_CRYPTO_IMPORT" for item in result.findings))

    def test_forbidden_digest_field_is_mechanical_red(self) -> None:
        self.write_target(
            "from dataclasses import dataclass\n"
            "@dataclass(frozen=True)\n"
            "class Bad:\n"
            "    digest: str = ''\n"
        )
        result = run_gate(self.config())
        self.assertFalse(result.ok)
        self.assertEqual(result.reason_code, "Z7_CRYPTO_FIELD")

    def test_nondefault_sha_value_is_unauthorized(self) -> None:
        self.write_target("def choose(algorithm: str = 'SHA-256') -> str:\n    return algorithm\n")
        result = run_gate(self.config())
        self.assertFalse(result.ok)
        self.assertEqual(result.reason_code, "Z7_SHA_UNAUTHORIZED")

    def test_forbidden_digest_call_is_mechanical_red(self) -> None:
        self.write_target("def derive(value: object) -> bytes:\n    return value.digest()\n")
        result = run_gate(self.config())
        self.assertFalse(result.ok)
        self.assertEqual(result.reason_code, "Z7_CRYPTO_CALL")

    def test_unresolved_dynamic_import_is_mechanical_red(self) -> None:
        self.write_target("def load(name: str):\n    return __import__(name)\n")
        result = run_gate(self.config())
        self.assertFalse(result.ok)
        self.assertEqual(result.reason_code, "Z7_CRYPTO_IMPORT")

    def test_forbidden_dependency_is_mechanical_red(self) -> None:
        (self.root / "pyproject.toml").write_text(
            '[project]\nname = "sample"\nversion = "0"\ndependencies = ["cryptography==42"]\n',
            encoding="utf-8",
        )
        result = run_gate(self.config())
        self.assertFalse(result.ok)
        self.assertEqual(result.reason_code, "Z7_CRYPTO_DEPENDENCY")

    def test_schema_digest_field_is_mechanical_red(self) -> None:
        schema = self.root / "schema.json"
        schema.write_text(json.dumps({"type": "object", "properties": {"digest": {"type": "string"}}}), encoding="utf-8")
        result = run_gate(self.config(schema_files=(Path("schema.json"),)))
        self.assertFalse(result.ok)
        self.assertEqual(result.reason_code, "Z7_CRYPTO_FIELD")

    def test_local_dependency_edge_requires_authorization(self) -> None:
        (self.root / "py" / "base_pkg").mkdir()
        (self.root / "py" / "base_pkg" / "__init__.py").write_text("VALUE = 1\n", encoding="utf-8")
        self.write_target("from base_pkg import VALUE\n")
        denied = run_gate(self.config())
        self.assertFalse(denied.ok)
        self.assertEqual(denied.reason_code, "Z7_DEPENDENCY_EDGE_UNAUTHORIZED")
        allowed = run_gate(self.config(allowed_local_edges=(("sample_pkg", "base_pkg"),)))
        self.assertTrue(allowed.ok, allowed.findings)

    def test_gate_cli_emits_machine_json(self) -> None:
        output = io.StringIO()
        with redirect_stdout(output):
            code = main(
                [
                    "gate",
                    "--repo",
                    str(self.root),
                    "--target",
                    "py/sample_pkg",
                    "--dependency-root",
                    "py",
                    "--dependency-manifest",
                    "pyproject.toml",
                ]
            )
        self.assertEqual(code, 0)
        payload = json.loads(output.getvalue().splitlines()[-1])
        self.assertEqual(payload["reason_code"], "Z7_GATE_OK")
        self.assertEqual(payload["digest_mode"], "forbidden")


class OpaqueRefTests(unittest.TestCase):
    def ref(self, local_id: str = "package-1") -> OpaqueRef:
        return OpaqueRef(copy_id="copy-a", source_id="source-a", local_id=local_id)

    def observation(self, content: bytes, *, kind: str = "package", local_id: str = "package-1") -> RefObservation:
        return RefObservation(kind=kind, ref=self.ref(local_id), content_bytes=content)

    def test_opaque_ref_has_exact_copy_source_local_shape(self) -> None:
        ref = self.ref()
        self.assertEqual(ref.identity, ("copy-a", "source-a"))
        self.assertEqual(
            ref.canonical_bytes(),
            b'{"copy_id":"copy-a","source_id":"source-a","local_id":"package-1"}',
        )
        self.assertEqual(OpaqueRef.from_mapping(json.loads(ref.canonical_bytes())), ref)

    def test_missing_copy_source_identity_is_rejected(self) -> None:
        with self.assertRaises(RefInputError) as caught:
            OpaqueRef.from_mapping({"source_id": "source-a", "local_id": "package-1"})
        self.assertEqual(caught.exception.reason_code, "INVALID_OPAQUE_REF")
        with self.assertRaises(RefInputError):
            OpaqueRef(copy_id="copy-a", source_id="", local_id="package-1")

    def test_unknown_ref_field_is_rejected(self) -> None:
        with self.assertRaises(RefInputError) as caught:
            OpaqueRef.from_mapping(
                {"copy_id": "copy-a", "source_id": "source-a", "local_id": "package-1", "digest": "x"}
            )
        self.assertEqual(caught.exception.reason_code, "INVALID_OPAQUE_REF")

    def test_same_ref_same_content_is_duplicate_not_conflict(self) -> None:
        result = check_ref_conflicts([self.observation(b"same"), self.observation(b"same")])
        self.assertTrue(result.ok)
        self.assertEqual(result.reason_code, "DUPLICATE_REFERENCE")
        self.assertFalse(result.freeze_required)

    def test_single_request_same_ref_different_content_conflicts(self) -> None:
        result = check_ref_conflicts([self.observation(b"left"), self.observation(b"right")])
        self.assertFalse(result.ok)
        self.assertEqual(result.reason_code, "REF_CONTENT_CONFLICT")
        self.assertEqual(result.state, "INCOMPLETE_PACKAGE")
        self.assertTrue(result.freeze_required)
        self.assertFalse(result.clean_report_allowed)
        self.assertEqual(result.findings[0].observation_indexes, (0, 1))

    def test_cross_request_same_ref_different_content_does_not_conflict(self) -> None:
        first = check_ref_conflicts([self.observation(b"before-restart")])
        second = check_ref_conflicts([self.observation(b"after-restart")])
        self.assertTrue(first.ok)
        self.assertTrue(second.ok)
        self.assertEqual(first.reason_code, "REF_SCOPE_OK")
        self.assertEqual(second.reason_code, "REF_SCOPE_OK")
        self.assertEqual(second.to_dict()["ref_scope"], "single_reconcile_request")

    def test_different_refs_with_same_bytes_are_not_a_ref_conflict(self) -> None:
        result = check_ref_conflicts(
            [self.observation(b"same", local_id="package-1"), self.observation(b"same", local_id="package-2")]
        )
        self.assertTrue(result.ok)
        self.assertEqual(result.reason_code, "REF_SCOPE_OK")

    def test_ref_result_explicitly_denies_authenticity_semantics(self) -> None:
        payload = check_ref_conflicts([self.observation(b"bytes")]).to_dict()
        self.assertFalse(payload["ref_is_authenticity_proof"])
        self.assertEqual(payload["digest_mode"], "forbidden")

    def test_ref_conflict_cli_emits_precise_reason_code(self) -> None:
        request = {
            "observations": [
                {
                    "kind": "package",
                    "ref": {"copy_id": "copy-a", "source_id": "source-a", "local_id": "package-1"},
                    "content_b64": base64.b64encode(b"left").decode("ascii"),
                },
                {
                    "kind": "package",
                    "ref": {"copy_id": "copy-a", "source_id": "source-a", "local_id": "package-1"},
                    "content_b64": base64.b64encode(b"right").decode("ascii"),
                },
            ]
        }
        with tempfile.TemporaryDirectory(prefix="z7-ref-cli-") as temporary:
            path = Path(temporary) / "request.json"
            path.write_text(json.dumps(request), encoding="utf-8")
            output = io.StringIO()
            with redirect_stdout(output):
                code = main(["ref-conflicts", "--input", str(path)])
        self.assertEqual(code, 1)
        payload = json.loads(output.getvalue().splitlines()[-1])
        self.assertEqual(payload["reason_code"], "REF_CONTENT_CONFLICT")
        self.assertEqual(payload["ref_scope"], "single_reconcile_request")


if __name__ == "__main__":
    unittest.main()

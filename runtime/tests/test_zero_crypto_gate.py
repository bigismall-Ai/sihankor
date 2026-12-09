"""Z7 typed-ref domain, manifest, and five-layer gate tests.

All fixtures live in TemporaryDirectory.  Run this file through the existing
macOS Seatbelt runner so the code tree stays read-only and every write lands in
the runner's scratch root.
"""

from __future__ import annotations

import base64
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from dataclasses import replace
from pathlib import Path


import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO_ROOT = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO_ROOT)
PROVIDER_V4_SCHEMA = PATHS.get("toolkit_devices") / "py" / "governance_provider_adapter" / "py" / "governance_provider_adapter" / "provider-v4.schema.json"
PROVIDER_V4_GOLDEN = PATHS.get("toolkit_devices") / "py" / "governance_provider_adapter" / "py" / "governance_provider_adapter" / "provider-v4.golden.json"
REPO = REPO_ROOT
TOOLS = REPO_ROOT / "tools"
ARTIFACT_INVENTORY = TOOLS / "zero_crypto_artifact_inventory.json"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))
EXTERNAL_ARTIFACTS = (
    REPO_ROOT.parent
    / "experiments"
    / "rigs"
    / "redesign-2026-12-05"
    / "contract-rounds"
    / "artifacts"
    / "v0.4-candidate-r6"
)
DECISION_CLAIM_SCHEMA = EXTERNAL_ARTIFACTS / "schemas" / "decision_claim_v2.schema.json"
DECISION_CLAIM_GOLDEN = EXTERNAL_ARTIFACTS / "decision_claim_v2.golden.json"

from run_zero_crypto_gate import main as run_gate_main  # noqa: E402
from zero_crypto_gate import (  # noqa: E402
    DEFAULT_REF_POLICY,
    LAYER_ORDER,
    GateConfig,
    GateConfigError,
    OpaqueRef,
    RefInputError,
    RefKind,
    RefObservation,
    SqliteCheckpointStore,
    TargetSpec,
    check_ref_conflicts,
    load_gate_config,
    main as ref_gate_main,
    run_layered_gate,
    validate_ref_policy,
)


import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）


class GateLayerTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(prefix="z7-gate-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "py" / "sample_pkg").mkdir(parents=True)
        (self.root / "py" / "sample_pkg" / "__init__.py").write_text(
            '"""Clean synthetic target."""\n', encoding="utf-8"
        )

    def write_target(self, text: str, name: str = "core.py") -> None:
        (self.root / "py" / "sample_pkg" / name).write_text(text, encoding="utf-8")

    def config(self, **overrides: object) -> GateConfig:
        values: dict[str, object] = {
            "repo_root": self.root,
            "targets": (TargetSpec("sample", "py/sample_pkg"),),
            "dependency_roots": (Path("py"),),
            "dependency_manifests": (),
            "distributions": (),
            "stdlib_only": True,
            "ref_policy": dict(DEFAULT_REF_POLICY),
        }
        values.update(overrides)
        return GateConfig(**values)  # type: ignore[arg-type]

    def layer(self, result: object, name: str) -> object:
        return next(layer for layer in result.layers if layer.name == name)  # type: ignore[attr-defined]

    def write_manifests(self, *, target_path: str = "py/sample_pkg") -> tuple[Path, Path]:
        target_manifest = self.root / "targets.json"
        dependency_list = self.root / "dependencies.json"
        target_manifest.write_text(
            json.dumps(
                {
                    "schema_version": "z7-target-manifest/v1",
                    "repo_root": ".",
                    "targets": [{"id": "sample", "path": target_path}],
                    "schema_files": [],
                    "golden_files": [],
                    "allowed_local_edges": [],
                    "ref_policy": dict(DEFAULT_REF_POLICY),
                    "secret_guard_data_files": [],
                }
            ),
            encoding="utf-8",
        )
        dependency_list.write_text(
            json.dumps(
                {
                    "schema_version": "z7-dependency-list/v1",
                    "repo_root": ".",
                    "dependency_roots": ["py"],
                    "dependency_manifests": [],
                    "distributions": [],
                    "stdlib_only": True,
                }
            ),
            encoding="utf-8",
        )
        return target_manifest, dependency_list

    def test_positive_control_all_five_layers_pass_in_order(self) -> None:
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
        result = run_layered_gate(self.config())
        self.assertTrue(result.ok, result.findings)
        self.assertEqual(result.reason_code, "Z7_GATE_OK")
        self.assertEqual([layer.name for layer in result.layers], list(LAYER_ORDER))
        self.assertTrue(all(layer.ok for layer in result.layers))
        self.assertEqual(result.counts["files_scanned"], 2)

    def test_forbidden_import_is_mechanical_red(self) -> None:
        self.write_target("import hashlib\n")
        result = run_layered_gate(self.config())
        self.assertFalse(result.ok)
        self.assertEqual(self.layer(result, "imports").reason_code, "Z7_CRYPTO_IMPORT")

    def test_any_digest_field_alias_is_mechanical_red(self) -> None:
        for field_name in ("digest", "content_digest", "page_hash", "checksum", "sha256"):
            with self.subTest(field_name=field_name):
                self.write_target(f"{field_name}: str = ''\n")
                result = run_layered_gate(self.config())
                self.assertFalse(result.ok)
                self.assertEqual(
                    self.layer(result, "digest_fields_and_calls").reason_code,
                    "Z7_CRYPTO_FIELD",
                )

    def test_forbidden_digest_call_is_mechanical_red(self) -> None:
        self.write_target("def derive(value: object) -> bytes:\n    return value.digest()\n")
        result = run_layered_gate(self.config())
        self.assertFalse(result.ok)
        self.assertEqual(self.layer(result, "digest_fields_and_calls").reason_code, "Z7_CRYPTO_CALL")

    def test_nondefault_sha_default_is_unauthorized(self) -> None:
        self.write_target("def choose(algorithm: str = 'SHA-256') -> str:\n    return algorithm\n")
        result = run_layered_gate(self.config())
        self.assertFalse(result.ok)
        self.assertEqual(self.layer(result, "digest_fields_and_calls").reason_code, "Z7_SHA_UNAUTHORIZED")

    def test_secret_field_is_mechanical_red(self) -> None:
        self.write_target("private_key: str = ''\n")
        result = run_layered_gate(self.config())
        self.assertFalse(result.ok)
        self.assertEqual(self.layer(result, "secret_materials").reason_code, "Z7_SECRET_MATERIAL")

    def test_secret_material_literal_is_mechanical_red(self) -> None:
        self.write_target('material = "-----BEGIN PRIVATE KEY-----"\n')
        result = run_layered_gate(self.config())
        self.assertFalse(result.ok)
        self.assertEqual(self.layer(result, "secret_materials").reason_code, "Z7_SECRET_MATERIAL")

    def test_declared_secret_guard_data_file_is_not_a_false_positive(self) -> None:
        self.write_target('material = "-----BEGIN PRIVATE KEY-----"\n', name="secrets.py")
        result = run_layered_gate(
            self.config(secret_guard_data_files=(Path("py/sample_pkg/secrets.py"),))
        )
        self.assertTrue(result.ok, result.findings)

    def test_unresolved_dynamic_import_is_mechanical_red(self) -> None:
        self.write_target("def load(name: str):\n    return __import__(name)\n")
        result = run_layered_gate(self.config())
        self.assertFalse(result.ok)
        self.assertEqual(self.layer(result, "dynamic_imports").reason_code, "Z7_DYNAMIC_IMPORT_UNRESOLVED")

    def test_constant_banned_dynamic_import_is_mechanical_red(self) -> None:
        self.write_target("module = __import__('hash' + 'lib')\n")
        result = run_layered_gate(self.config())
        self.assertFalse(result.ok)
        self.assertEqual(self.layer(result, "dynamic_imports").reason_code, "Z7_CRYPTO_IMPORT")

    def test_constant_allowed_dynamic_import_passes(self) -> None:
        self.write_target("module = __import__('json')\n")
        result = run_layered_gate(self.config())
        self.assertTrue(result.ok, result.findings)

    def test_dynamic_file_location_loading_is_forbidden(self) -> None:
        self.write_target("import importlib.util\nimportlib.util.spec_from_file_location('x', 'x.py')\n")
        result = run_layered_gate(self.config())
        self.assertFalse(result.ok)
        self.assertEqual(self.layer(result, "dynamic_imports").reason_code, "Z7_DYNAMIC_IMPORT_FORBIDDEN")

    def test_forbidden_dependency_in_list_is_mechanical_red(self) -> None:
        result = run_layered_gate(self.config(distributions=("cryptography",), stdlib_only=False))
        self.assertFalse(result.ok)
        self.assertEqual(self.layer(result, "imports").reason_code, "Z7_CRYPTO_DEPENDENCY")

    def test_default_dependency_list_is_explicit_stdlib_only(self) -> None:
        raw = json.loads((TOOLS / "zero_crypto_dependencies.json").read_text(encoding="utf-8"))
        self.assertEqual(raw["dependency_manifests"], [])
        self.assertEqual(raw["distributions"], [])
        self.assertIs(raw["stdlib_only"], True)
        config = load_gate_config(
            TOOLS / "zero_crypto_targets.json",
            TOOLS / "zero_crypto_dependencies.json",
            ARTIFACT_INVENTORY,
        )
        result = run_layered_gate(config)
        self.assertTrue(result.ok, result.findings)
        self.assertEqual(result.reason_code, "Z7_GATE_OK")
        self.assertEqual([layer.name for layer in result.layers], list(LAYER_ORDER))
        self.assertTrue(all(layer.ok for layer in result.layers))
        self.assertEqual(result.findings, ())
        self.assertEqual(result.counts["external_imports"], 0)
        self.assertEqual(result.counts["dependency_manifests"], 0)

    def test_external_import_requires_declared_distribution_when_not_stdlib_only(self) -> None:
        self.write_target("import requests\n")
        denied = run_layered_gate(self.config(stdlib_only=False))
        self.assertFalse(denied.ok)
        self.assertEqual(self.layer(denied, "imports").reason_code, "Z7_DEPENDENCY_GRAPH_INCOMPLETE")
        allowed = run_layered_gate(
            self.config(stdlib_only=False, distributions=("requests",))
        )
        self.assertTrue(allowed.ok, allowed.findings)

    def test_stdlib_only_rejects_external_import_even_if_declared(self) -> None:
        self.write_target("import requests\n")
        result = run_layered_gate(
            self.config(stdlib_only=True, distributions=("requests",))
        )
        self.assertFalse(result.ok)
        self.assertEqual(self.layer(result, "imports").reason_code, "Z7_DEPENDENCY_GRAPH_INCOMPLETE")

    def test_dependency_manifest_requires_each_distribution_declared(self) -> None:
        (self.root / "requirements.txt").write_text("requests\n", encoding="utf-8")
        denied = run_layered_gate(
            self.config(
                stdlib_only=False,
                dependency_manifests=(Path("requirements.txt"),),
            )
        )
        self.assertFalse(denied.ok)
        self.assertEqual(self.layer(denied, "imports").reason_code, "Z7_DEPENDENCY_GRAPH_INCOMPLETE")
        allowed = run_layered_gate(
            self.config(
                stdlib_only=False,
                dependency_manifests=(Path("requirements.txt"),),
                distributions=("requests",),
            )
        )
        self.assertTrue(allowed.ok, allowed.findings)

    def test_stdlib_only_rejects_declared_distribution(self) -> None:
        result = run_layered_gate(
            self.config(stdlib_only=True, distributions=("requests",))
        )
        self.assertFalse(result.ok)
        self.assertEqual(self.layer(result, "imports").reason_code, "Z7_DEPENDENCY_GRAPH_INCOMPLETE")

    def test_undeclared_external_import_is_mechanical_red(self) -> None:
        self.write_target("import requests\n")
        result = run_layered_gate(self.config())
        self.assertFalse(result.ok)
        self.assertEqual(self.layer(result, "imports").reason_code, "Z7_DEPENDENCY_GRAPH_INCOMPLETE")

    def test_local_dependency_edge_requires_authorization(self) -> None:
        (self.root / "py" / "base_pkg").mkdir()
        (self.root / "py" / "base_pkg" / "__init__.py").write_text("VALUE = 1\n", encoding="utf-8")
        self.write_target("from base_pkg import VALUE\n")
        denied = run_layered_gate(self.config())
        self.assertFalse(denied.ok)
        self.assertEqual(self.layer(denied, "imports").reason_code, "Z7_DEPENDENCY_EDGE_UNAUTHORIZED")
        allowed = run_layered_gate(
            self.config(allowed_local_edges=(("sample_pkg", "base_pkg"),))
        )
        self.assertTrue(allowed.ok, allowed.findings)

    def test_schema_digest_field_is_mechanical_red(self) -> None:
        schema = self.root / "schema.json"
        schema.write_text(
            json.dumps({"type": "object", "properties": {"digest": {"type": "string"}}}),
            encoding="utf-8",
        )
        result = run_layered_gate(self.config(schema_files=(Path("schema.json"),)))
        self.assertFalse(result.ok)
        self.assertEqual(self.layer(result, "digest_fields_and_calls").reason_code, "Z7_CRYPTO_FIELD")

    def test_forbidden_digest_policy_declaration_is_not_a_false_positive(self) -> None:
        schema = self.root / "schema.json"
        golden = self.root / "golden.json"
        schema.write_text(
            json.dumps({"x-digest-mode": "forbidden", "x-checkpoint-ref-scope": "Prose annotation only."}),
            encoding="utf-8",
        )
        golden.write_text(json.dumps({"digest_mode": "forbidden"}), encoding="utf-8")
        result = run_layered_gate(
            self.config(
                schema_files=(Path("schema.json"),),
                golden_files=(Path("golden.json"),),
            )
        )
        self.assertTrue(result.ok, result.findings)

    def test_nonforbidden_digest_policy_declaration_is_red(self) -> None:
        schema = self.root / "schema.json"
        schema.write_text(json.dumps({"digest_mode": "sha256"}), encoding="utf-8")
        result = run_layered_gate(self.config(schema_files=(Path("schema.json"),)))
        self.assertFalse(result.ok)
        self.assertEqual(self.layer(result, "digest_fields_and_calls").reason_code, "Z7_SHA_UNAUTHORIZED")

    def test_exact_wrong_schema_ref_scope_is_red(self) -> None:
        schema = self.root / "schema.json"
        schema.write_text(
            json.dumps({"x-checkpoint-ref-scope": "single_reconcile_request"}),
            encoding="utf-8",
        )
        result = run_layered_gate(self.config(schema_files=(Path("schema.json"),)))
        self.assertFalse(result.ok)
        self.assertEqual(self.layer(result, "ref_scope").reason_code, "REF_SCOPE_VIOLATION")

    def test_target_manifest_missing_required_item_is_red(self) -> None:
        target_manifest, dependency_list = self.write_manifests()
        raw = json.loads(target_manifest.read_text(encoding="utf-8"))
        del raw["ref_policy"]
        target_manifest.write_text(json.dumps(raw), encoding="utf-8")
        with self.assertRaises(GateConfigError) as caught:
            load_gate_config(target_manifest, dependency_list)
        self.assertEqual(caught.exception.reason_code, "Z7_MANIFEST_INCOMPLETE")

    def test_target_manifest_missing_target_path_is_red(self) -> None:
        target_manifest, dependency_list = self.write_manifests(target_path="py/not_present")
        config = load_gate_config(target_manifest, dependency_list)
        with self.assertRaises(GateConfigError) as caught:
            run_layered_gate(config)
        self.assertEqual(caught.exception.reason_code, "Z7_TARGET_MISSING")

    def test_ref_policy_scope_mixing_is_mechanical_red(self) -> None:
        policy = dict(DEFAULT_REF_POLICY)
        policy["checkpoint_ref"] = "single_reconcile_request"
        result = run_layered_gate(self.config(ref_policy=policy))
        self.assertFalse(result.ok)
        self.assertEqual(self.layer(result, "ref_scope").reason_code, "REF_SCOPE_VIOLATION")

    def test_source_scope_mixing_is_mechanical_red(self) -> None:
        self.write_target("CHECKPOINT_REF_SCOPE = 'single_reconcile_request'\n")
        result = run_layered_gate(self.config())
        self.assertFalse(result.ok)
        self.assertEqual(self.layer(result, "ref_scope").reason_code, "REF_SCOPE_VIOLATION")

    def test_default_manifest_covers_all_candidate_schema_and_golden_files(self) -> None:
        config = load_gate_config(
            TOOLS / "zero_crypto_targets.json",
            TOOLS / "zero_crypto_dependencies.json",
            ARTIFACT_INVENTORY,
        )
        inventory = json.loads(ARTIFACT_INVENTORY.read_text(encoding="utf-8"))
        expected_schemas = {
            (REPO_ROOT / path).resolve() for path in inventory["schema_files"]
        }
        expected_goldens = {
            (REPO_ROOT / path).resolve() for path in inventory["golden_files"]
        }
        self.assertEqual(set(config.schema_files), expected_schemas)
        self.assertEqual(set(config.golden_files), expected_goldens)

    def test_default_manifest_scans_all_governance_modules_and_candidate_root(self) -> None:
        config = load_gate_config(
            TOOLS / "zero_crypto_targets.json",
            TOOLS / "zero_crypto_dependencies.json",
            ARTIFACT_INVENTORY,
        )
        expected_targets = {
            path.resolve()
            for path in (PATHS.get("toolkit_devices")).glob("governance_*")
            if path.is_dir()
        }
        actual_targets = {
            (REPO_ROOT / target.path).resolve() for target in config.targets
        }
        self.assertEqual(actual_targets, expected_targets)
        expected_python_files = {
            path.resolve()
            for target in expected_targets
            for path in target.rglob("*.py")
            if path.is_file()
        }
        result = run_layered_gate(config)
        self.assertTrue(result.ok, result.findings)
        self.assertEqual(result.counts["files_scanned"], len(expected_python_files))

        provider_artifacts = {
            (REPO_ROOT / "py" / "governance_provider_adapter" / name).resolve()
            for name in ("provider-v4.schema.json", "provider-v4.golden.json")
        }
        candidate_artifacts = set(config.schema_files) | set(config.golden_files)
        self.assertTrue(candidate_artifacts - provider_artifacts)
        for path in candidate_artifacts - provider_artifacts:
            self.assertTrue(
                path.is_relative_to(EXTERNAL_ARTIFACTS.resolve()),
                f"artifact is not bound to the R6 candidate root: {path}",
            )

    def test_default_manifest_provider_v4_omission_is_red(self) -> None:
        target_text = (TOOLS / "zero_crypto_targets.json").read_text(encoding="utf-8")
        dependency_text = (TOOLS / "zero_crypto_dependencies.json").read_text(encoding="utf-8")
        omissions = (
            ("schema_files", "py/governance_provider_adapter/provider-v4.schema.json"),
            ("golden_files", "py/governance_provider_adapter/provider-v4.golden.json"),
        )
        for field_name, omitted in omissions:
            with self.subTest(field_name=field_name), tempfile.TemporaryDirectory(
                prefix="z7-manifest-omission-"
            ) as temporary:
                root = Path(temporary)
                target_raw = json.loads(target_text)
                target_raw["repo_root"] = str(REPO_ROOT)
                target_raw[field_name].remove(omitted)
                dependency_raw = json.loads(dependency_text)
                dependency_raw["repo_root"] = str(REPO_ROOT)
                target_manifest = root / "targets.json"
                dependency_list = root / "dependencies.json"
                target_manifest.write_text(json.dumps(target_raw), encoding="utf-8")
                dependency_list.write_text(json.dumps(dependency_raw), encoding="utf-8")
                output = io.StringIO()
                with redirect_stdout(output):
                    code = run_gate_main(
                        [
                            "--target-manifest",
                            str(target_manifest),
                            "--dependency-list",
                            str(dependency_list),
                            "--artifact-inventory",
                            str(ARTIFACT_INVENTORY),
                        ]
                    )
                self.assertEqual(code, 2)
                payload = json.loads(output.getvalue().splitlines()[-1])
                self.assertEqual(payload["reason_code"], "Z7_ARTIFACT_COVERAGE_INCOMPLETE")
                self.assertIn(omitted, payload["detail"])

    def test_alias_checkpoint_scope_is_mechanical_red(self) -> None:
        self.write_target("CHECKPOINT_REF_SCOPE = 'single_device_database'\n")
        result = run_layered_gate(self.config())
        self.assertFalse(result.ok)
        self.assertEqual(self.layer(result, "ref_scope").reason_code, "REF_SCOPE_VIOLATION")

    def test_alias_checkpoint_ref_policy_is_mechanical_red(self) -> None:
        policy = dict(DEFAULT_REF_POLICY)
        policy["checkpoint_ref"] = "single_device_database"
        result = run_layered_gate(self.config(ref_policy=policy))
        self.assertFalse(result.ok)
        self.assertEqual(self.layer(result, "ref_scope").reason_code, "REF_SCOPE_VIOLATION")

    def test_default_manifest_covers_single_approval_integration_target(self) -> None:
        config = load_gate_config(
            TOOLS / "zero_crypto_targets.json",
            TOOLS / "zero_crypto_dependencies.json",
            ARTIFACT_INVENTORY,
        )
        self.assertIn("TB-INTEGRATION", {target.id for target in config.targets})
        integration = tuple(
            target for target in config.targets if target.id == "TB-INTEGRATION"
        )
        result = run_layered_gate(replace(config, targets=integration))
        self.assertTrue(result.ok, result.findings)
        self.assertEqual(result.reason_code, "Z7_GATE_OK")
        self.assertEqual(result.counts["schema_files_scanned"], len(config.schema_files))
        self.assertEqual(result.counts["golden_files_scanned"], len(config.golden_files))

    def test_single_command_emits_machine_json_and_layer_order(self) -> None:
        self.write_target("VALUE = 1\n")
        target_manifest, dependency_list = self.write_manifests()
        output = io.StringIO()
        with redirect_stdout(output):
            code = run_gate_main(
                [
                    "--target-manifest",
                    str(target_manifest),
                    "--dependency-list",
                    str(dependency_list),
                ]
            )
        self.assertEqual(code, 0)
        payload = json.loads(output.getvalue().splitlines()[-1])
        self.assertEqual(payload["reason_code"], "Z7_GATE_OK")
        self.assertEqual(payload["layer_order"], list(LAYER_ORDER))
        self.assertEqual(payload["digest_mode"], "forbidden")
        self.assertEqual(len(payload["layers"]), 5)

    def test_single_command_reports_missing_target_with_precise_code(self) -> None:
        target_manifest, dependency_list = self.write_manifests(target_path="py/not_present")
        output = io.StringIO()
        with redirect_stdout(output):
            code = run_gate_main(
                [
                    "--target-manifest",
                    str(target_manifest),
                    "--dependency-list",
                    str(dependency_list),
                ]
            )
        self.assertEqual(code, 2)
        payload = json.loads(output.getvalue().splitlines()[-1])
        self.assertEqual(payload["reason_code"], "Z7_TARGET_MISSING")


class OpaqueRefTests(unittest.TestCase):
    def ref(self, kind: RefKind = RefKind.PACKAGE, device: str | None = None) -> OpaqueRef:
        return OpaqueRef(kind, "copy-A", "source-A", device)

    def test_opaque_ref_has_exact_typed_shape(self) -> None:
        ref = self.ref()
        self.assertEqual(
            ref.canonical_bytes(),
            b'{"kind":"package_ref","copy":"copy-A","source":"source-A","device":null}',
        )
        self.assertEqual(ref.scope, "single_reconcile_request")
        self.assertEqual(OpaqueRef.from_mapping(json.loads(ref.canonical_bytes())), ref)

    def test_missing_copy_source_or_device_key_is_rejected(self) -> None:
        complete = self.ref().to_dict()
        for missing in ("copy", "source", "device"):
            with self.subTest(missing=missing):
                value = dict(complete)
                del value[missing]
                with self.assertRaises(RefInputError) as caught:
                    OpaqueRef.from_mapping(value)
                self.assertEqual(caught.exception.reason_code, "INVALID_OPAQUE_REF")

    def test_checkpoint_requires_explicit_device(self) -> None:
        with self.assertRaises(RefInputError) as caught:
            self.ref(RefKind.CHECKPOINT, None)
        self.assertEqual(caught.exception.reason_code, "REF_DEVICE_REQUIRED")
        checkpoint = self.ref(RefKind.CHECKPOINT, "device-A")
        self.assertEqual(checkpoint.scope, "single_i1_device_database")

    def test_invalid_kind_is_rejected(self) -> None:
        with self.assertRaises(RefInputError) as caught:
            OpaqueRef.from_mapping(
                {"kind": "global", "copy": "copy-A", "source": "source-A", "device": None}
            )
        self.assertEqual(caught.exception.reason_code, "INVALID_REF_KIND")

    def test_package_and_checkpoint_scope_domains_are_distinct(self) -> None:
        self.assertNotEqual(self.ref(RefKind.PACKAGE).scope, self.ref(RefKind.CHECKPOINT, "device-A").scope)
        with self.assertRaises(RefInputError):
            validate_ref_policy(
                {
                    **DEFAULT_REF_POLICY,
                    "package_ref": "single_device_database",
                }
            )


class RefConflictTests(unittest.TestCase):
    def ref(self, kind: RefKind, device: str | None = None) -> OpaqueRef:
        return OpaqueRef(kind, "copy-A", "source-A", device)

    def test_same_package_ref_same_content_is_duplicate(self) -> None:
        ref = self.ref(RefKind.PACKAGE)
        result = check_ref_conflicts(
            [RefObservation(ref, b"same"), RefObservation(ref, b"same")]
        )
        self.assertTrue(result.ok)
        self.assertEqual(result.reason_code, "DUPLICATE_REFERENCE")
        self.assertFalse(result.freeze_required)

    def test_same_package_ref_different_content_conflicts_in_one_request(self) -> None:
        ref = self.ref(RefKind.PACKAGE)
        result = check_ref_conflicts(
            [RefObservation(ref, b"left"), RefObservation(ref, b"right")]
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.reason_code, "REF_CONTENT_CONFLICT")
        self.assertEqual(result.findings[0].scope, "single_reconcile_request")
        self.assertTrue(result.freeze_required)
        self.assertFalse(result.clean_report_allowed)

    def test_package_cross_request_different_content_does_not_conflict(self) -> None:
        ref = self.ref(RefKind.PACKAGE)
        first = check_ref_conflicts([RefObservation(ref, b"before-restart")])
        second = check_ref_conflicts([RefObservation(ref, b"after-restart")])
        self.assertTrue(first.ok)
        self.assertTrue(second.ok)
        self.assertEqual(second.reason_code, "REF_SCOPE_OK")
        self.assertEqual(second.to_dict()["ref_scopes"]["package_ref"], "single_reconcile_request")

    def test_inventory_conflict_is_request_local(self) -> None:
        ref = self.ref(RefKind.INVENTORY)
        result = check_ref_conflicts(
            [RefObservation(ref, b"left"), RefObservation(ref, b"right")]
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.findings[0].scope, "single_reconcile_request")

    def test_checkpoint_same_content_is_idempotent_across_restart(self) -> None:
        with tempfile.TemporaryDirectory(prefix="z7-checkpoint-") as temporary:
            database = Path(temporary) / "checkpoints.sqlite"
            ref = self.ref(RefKind.CHECKPOINT, "device-A")
            first = SqliteCheckpointStore(database).checkpoint(ref, b"same")
            reopened = SqliteCheckpointStore(database)
            replay = reopened.checkpoint(ref, b"same")
            self.assertTrue(first.accepted)
            self.assertTrue(first.created)
            self.assertTrue(replay.accepted)
            self.assertFalse(replay.created)
            self.assertEqual(replay.reason_code, "CHECKPOINT_REPLAY_IDEMPOTENT")

    def test_checkpoint_different_content_is_rejected_across_restart(self) -> None:
        with tempfile.TemporaryDirectory(prefix="z7-checkpoint-") as temporary:
            database = Path(temporary) / "checkpoints.sqlite"
            ref = self.ref(RefKind.CHECKPOINT, "device-A")
            first = SqliteCheckpointStore(database).checkpoint(ref, b"same")
            reopened = SqliteCheckpointStore(database)
            conflict = reopened.checkpoint(ref, b"different")
            self.assertTrue(first.accepted)
            self.assertFalse(conflict.accepted)
            self.assertEqual(conflict.reason_code, "REF_CONTENT_CONFLICT")

    def test_checkpoint_without_persistent_store_fails_closed(self) -> None:
        ref = self.ref(RefKind.CHECKPOINT, "device-A")
        with self.assertRaises(RefInputError) as caught:
            check_ref_conflicts([RefObservation(ref, b"same")])
        self.assertEqual(caught.exception.reason_code, "CHECKPOINT_STORE_REQUIRED")

    def test_same_identity_different_ref_kinds_do_not_collide(self) -> None:
        package = self.ref(RefKind.PACKAGE)
        inventory = self.ref(RefKind.INVENTORY)
        result = check_ref_conflicts(
            [RefObservation(package, b"same"), RefObservation(inventory, b"different")]
        )
        self.assertTrue(result.ok)
        self.assertEqual(result.reason_code, "REF_SCOPE_OK")

    def test_ref_cli_emits_precise_reason_code(self) -> None:
        request = {
            "scope": "typed_ref_domains",
            "observations": [
                {
                    "ref": self.ref(RefKind.PACKAGE).to_dict(),
                    "content_b64": base64.b64encode(b"left").decode("ascii"),
                },
                {
                    "ref": self.ref(RefKind.PACKAGE).to_dict(),
                    "content_b64": base64.b64encode(b"right").decode("ascii"),
                },
            ],
        }
        with tempfile.TemporaryDirectory(prefix="z7-ref-cli-") as temporary:
            path = Path(temporary) / "request.json"
            path.write_text(json.dumps(request), encoding="utf-8")
            output = io.StringIO()
            with redirect_stdout(output):
                code = ref_gate_main(["ref-conflicts", "--input", str(path)])
        self.assertEqual(code, 1)
        payload = json.loads(output.getvalue().splitlines()[-1])
        self.assertEqual(payload["reason_code"], "REF_CONTENT_CONFLICT")
        self.assertEqual(payload["ref_scope"], "typed_ref_domains")


if __name__ == "__main__":
    unittest.main()

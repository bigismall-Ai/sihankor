from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import consumption_gate
import finalize_manifest as fm
import post_apply_identity_receipt as receipt


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def schema_for(name: str) -> dict[str, object]:
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": f"urn:test:{name}",
        "title": name,
        "type": "object",
        "additionalProperties": False,
        "unevaluatedProperties": False,
        "x-discriminator": "object_type",
        "properties": {"id": {"type": "string"}},
        "required": ["id"],
    }


def make_fixture(root: Path) -> dict[str, object]:
    objects = root / "objects"
    objects.mkdir(parents=True, exist_ok=True)
    names = [f"obj_{index:02d}" for index in range(80)]
    members = []
    for index, name in enumerate(names):
        relative = f"objects/{index:02d}-{name.replace('_', '-')}.schema.json"
        payload = (json.dumps(schema_for(name), ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
        (root / relative).write_bytes(payload)
        members.append({
            "object_type": name,
            "schema_id": "s1-fin-gate",
            "schema_version": "v009",
            "schema_file_handle": relative,
            "schema_file_identity": None,
            "schema_byte_sha256": hashlib.sha256(payload).hexdigest(),
            "discriminator": None,
            "required_key_set": ["id"],
            "status": "CURRENT",
        })

    manifest = {
        "schema_bundle_handle": None,
        "schema_bundle_file_identity": None,
        "schema_bundle_root_id": None,
        "schema_bundle_registry_sequence": None,
        "schema_bundle_member_set_handle": None,
        "schema_bundle_member_ids": names,
        "schema_bundle_governance_sha256": None,
        "published_event_seq": None,
        "effective_at": None,
        "supersedes": ["v006", "v007", "v008"],
        "status": "PENDING_FINALIZATION",
        "members": members,
    }
    manifest_path = root / "schema_bundle_manifest.json"
    write_json(manifest_path, manifest)
    write_json(root / "schema_lint_report.json", {
        "status": "PASS",
        "errors": [],
        "exact_id_set": True,
        "member_count": 80,
        "object_file_count": 80,
        "duplicate_json_key_count": 0,
        "schema_sha_mismatch_count": 0,
        "manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
    })

    b1 = root / "b1"
    b1.mkdir(parents=True, exist_ok=True)
    b1_files = [name for name in fm.B1_REQUIRED if name.endswith(".schema.json")]
    for name in b1_files:
        write_json(b1 / name, schema_for(name.replace(".schema.json", "")))
    sums = []
    for name in b1_files:
        digest = hashlib.sha256((b1 / name).read_bytes()).hexdigest()
        sums.append(f"{digest}  {name}")
    (b1 / "SHA256SUMS").write_text("\n".join(sums) + "\n", encoding="utf-8")
    (b1 / "focused-test.exitcode.txt").write_text("0\n", encoding="utf-8")

    sidecar = root / "sidecar"
    sidecar.mkdir(parents=True, exist_ok=True)
    for name in fm.SIDECAR_REQUIRED:
        if name.endswith(".json"):
            write_json(sidecar / name, {"status": "PASS"})
        else:
            (sidecar / name).write_text("0\n", encoding="utf-8")

    mappings = root / "mappings"
    mappings.mkdir(parents=True, exist_ok=True)
    for name in fm.MAPPINGS_REQUIRED:
        if name.endswith(".json"):
            write_json(mappings / name, {"status": "PASS"})
        else:
            (mappings / name).write_text("0\n", encoding="utf-8")

    integration = root / "integration"
    integration.mkdir(parents=True, exist_ok=True)
    write_json(integration / "integration-report.json", {"status": "PASS", "errors": []})

    candidate_identity = fm.candidate_file_identity(manifest_path, "schema_bundle_manifest.json")
    candidate_identity["object_role"] = "EXTERNALLY_REGISTERED_CANDIDATE_RELEASE_ARTIFACT"
    bindings = {
        "schema_bundle_handle": "bundle-handle-001",
        "schema_bundle_file_identity": candidate_identity,
        "schema_bundle_root_id": "root-001",
        "schema_bundle_registry_sequence": 9,
        "schema_bundle_member_set_handle": "member-set-001",
        "published_event_seq": 10,
        "effective_at": "2026-12-06T00:00:00Z",
    }
    registrar_record = {
        "schema_bundle_handle": bindings["schema_bundle_handle"],
        "candidate_file_sha256": candidate_identity["sha256"],
        "candidate_manifest_sha256": fm.candidate_manifest_sha256(manifest),
        "schema_bundle_file_identity": candidate_identity,
        "schema_bundle_root_id": bindings["schema_bundle_root_id"],
        "schema_bundle_head_sequence": 11,
        "schema_bundle_registry_sequence": bindings["schema_bundle_registry_sequence"],
        "schema_bundle_member_set_handle": bindings["schema_bundle_member_set_handle"],
        "external_artifacts": fm.collect_external_artifacts(root),
    }
    return {"bindings": bindings, "registrar_record": registrar_record, "manifest_path": manifest_path}


class FinalizeManifestTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        fixture = make_fixture(self.root)
        self.bindings = fixture["bindings"]
        self.registrar_record = fixture["registrar_record"]
        self.manifest_path = fixture["manifest_path"]

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def apply_fixture(self) -> dict[str, object]:
        result = fm.finalize(self.root, self.bindings, apply=True, registrar_record=self.registrar_record)
        self.assertIs(result["applied"], True)
        return result

    def write_binding_files(self) -> tuple[Path, Path]:
        bindings_path = self.root / "bindings.json"
        registrar_path = self.root / "registrar.json"
        write_json(bindings_path, self.bindings)
        write_json(registrar_path, self.registrar_record)
        return bindings_path, registrar_path

    def test_all_gates_pass_dry_run_proposes_immutable(self) -> None:
        result = fm.evaluate_bundle(self.root, self.bindings)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["proposed_manifest"]["status"], "IMMUTABLE")
        self.assertEqual(len(result["proposed_manifest"]["schema_bundle_governance_sha256"]), 64)
        self.assertFalse(result.get("applied", False))

    def test_evaluate_without_registrar_marks_not_checked(self) -> None:
        result = fm.evaluate_bundle(self.root, self.bindings)
        self.assertFalse(result["registrar_record_checked"])
        self.assertEqual(result["registrar_record_gate"], "NOT_CHECKED")

    def test_evaluate_with_registrar_mismatch_blocks(self) -> None:
        registrar = json.loads(json.dumps(self.registrar_record))
        registrar["schema_bundle_handle"] = "wrong-handle"
        result = fm.evaluate_bundle(self.root, self.bindings, registrar_record=registrar)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertTrue(result["registrar_record_checked"])
        self.assertEqual(result["registrar_record_gate"], "FAIL")

    def test_missing_b1_file_blocks_finalization(self) -> None:
        (self.root / "b1" / "b1_summary.schema.json").unlink()
        result = fm.evaluate_bundle(self.root, self.bindings)
        self.assertEqual(result["status"], "BLOCKED")
        b1_gate = next(item for item in result["gates"] if item["gate"] == "b1")
        self.assertEqual(b1_gate["status"], "FAIL")

    def test_hash_drift_blocks_finalization(self) -> None:
        path = self.root / "objects" / "00-obj-00.schema.json"
        path.write_bytes(path.read_bytes() + b"\n")
        result = fm.evaluate_bundle(self.root, self.bindings)
        self.assertEqual(result["status"], "BLOCKED")
        core_gate = next(item for item in result["gates"] if item["gate"] == "core_objects")
        self.assertEqual(core_gate["status"], "FAIL")

    def test_missing_80th_member_blocks_finalization(self) -> None:
        manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        manifest["members"].pop()
        manifest["schema_bundle_member_ids"].pop()
        write_json(self.manifest_path, manifest)
        result = fm.evaluate_bundle(self.root, self.bindings)
        self.assertEqual(result["status"], "BLOCKED")
        core_gate = next(item for item in result["gates"] if item["gate"] == "core_objects")
        self.assertEqual(core_gate["status"], "FAIL")

    def test_lint_failure_blocks_finalization(self) -> None:
        report_path = self.root / "schema_lint_report.json"
        report = json.loads(report_path.read_text(encoding="utf-8"))
        report["status"] = "FAIL"
        report["errors"] = ["forced lint failure"]
        write_json(report_path, report)
        result = fm.evaluate_bundle(self.root, self.bindings)
        self.assertEqual(result["status"], "BLOCKED")
        lint_gate = next(item for item in result["gates"] if item["gate"] == "core_lint_report")
        self.assertEqual(lint_gate["status"], "FAIL")

    def test_apply_refuses_to_write_when_blocked(self) -> None:
        (self.root / "b1" / "b1_summary.schema.json").unlink()
        before = self.manifest_path.read_bytes()
        result = fm.finalize(self.root, self.bindings, apply=True, registrar_record=self.registrar_record)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertFalse(result["applied"])
        self.assertEqual(self.manifest_path.read_bytes(), before)

    def test_candidate_identity_mismatch_blocks_finalization(self) -> None:
        self.bindings["schema_bundle_file_identity"]["inode"] += 1
        result = fm.evaluate_bundle(self.root, self.bindings)
        self.assertEqual(result["status"], "BLOCKED")
        gate = next(item for item in result["gates"] if item["gate"] == "external_bindings")
        self.assertEqual(gate["status"], "FAIL")
        self.assertTrue(any("inode" in error for error in gate["errors"]))

    def test_self_described_final_identity_role_blocks_finalization(self) -> None:
        self.bindings["schema_bundle_file_identity"]["object_role"] = "FINAL_MANIFEST"
        result = fm.evaluate_bundle(self.root, self.bindings)
        self.assertEqual(result["status"], "BLOCKED")
        gate = next(item for item in result["gates"] if item["gate"] == "external_bindings")
        self.assertEqual(gate["status"], "FAIL")
        self.assertTrue(any("object_role" in error for error in gate["errors"]))

    def test_apply_keeps_candidate_identity_and_requires_external_receipt(self) -> None:
        candidate_identity = dict(self.bindings["schema_bundle_file_identity"])
        result = fm.finalize(self.root, self.bindings, apply=True, registrar_record=self.registrar_record)
        self.assertEqual(result["status"], "PASS")
        self.assertIs(result["applied"], True)
        self.assertTrue(result["post_apply_identity_receipt_required"])
        self.assertFalse(result["post_apply_identity_receipt_written_by_finalizer"])
        applied = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(applied["schema_bundle_file_identity"], candidate_identity)
        self.assertNotEqual(result["candidate_manifest_sha256"], result["manifest_sha256"])
        self.assertFalse((self.root / "post_apply_identity_receipt.json").exists())

    def test_post_apply_receipt_pass_binds_candidate_and_final(self) -> None:
        applied = fm.finalize(self.root, self.bindings, apply=True, registrar_record=self.registrar_record)
        self.assertIs(applied["applied"], True)
        bindings_path = self.root / "bindings.json"
        registrar_path = self.root / "registrar.json"
        write_json(bindings_path, self.bindings)
        write_json(registrar_path, self.registrar_record)
        value, exit_code = receipt.build_receipt(self.root, bindings_path, registrar_path, "independent-reviewer", "2026-12-06T00:00:00Z")
        self.assertEqual(exit_code, 0)
        self.assertEqual(value["status"], "PASS")
        self.assertEqual(value["final"]["status"], "IMMUTABLE")
        self.assertEqual(value["handle_resolution"]["status"], "PASS")
        self.assertTrue(value["checks"]["governance_sha_recomputed"])
        self.assertEqual(len(value["final"]["governance_sha256"]), 64)
        self.assertNotEqual(value["candidate"]["file_sha256"], value["final"]["manifest_sha256"])

    def test_post_apply_receipt_rejects_self_described_final_identity(self) -> None:
        applied = fm.finalize(self.root, self.bindings, apply=True, registrar_record=self.registrar_record)
        self.assertIs(applied["applied"], True)
        manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        _, final_identity = fm.read_fd_identity(self.manifest_path, "schema_bundle_manifest.json")
        manifest["schema_bundle_file_identity"] = final_identity
        manifest["schema_bundle_file_identity"]["object_role"] = "FINAL_MANIFEST"
        write_json(self.manifest_path, manifest)
        bindings_path = self.root / "bindings.json"
        registrar_path = self.root / "registrar.json"
        write_json(bindings_path, self.bindings)
        write_json(registrar_path, self.registrar_record)
        value, exit_code = receipt.build_receipt(self.root, bindings_path, registrar_path, "independent-reviewer", "2026-12-06T00:00:00Z")
        self.assertEqual(exit_code, 1)
        self.assertEqual(value["status"], "FAIL")
        self.assertTrue(any("candidate identity" in error or "object_role" in error for error in value["errors"]))

    def test_p0_01_candidate_file_sha_mismatch_blocks_apply(self) -> None:
        registrar = json.loads(json.dumps(self.registrar_record))
        registrar["candidate_file_sha256"] = "0" * 64
        result = fm.pre_apply_check(self.root, self.bindings, registrar)
        self.assertEqual(result["status"], "FAIL")
        self.assertTrue(any("candidate_file_sha256" in error for error in result["errors"]))

    def test_p0_02_candidate_canonical_hash_mismatch_blocks_apply(self) -> None:
        registrar = json.loads(json.dumps(self.registrar_record))
        registrar["candidate_manifest_sha256"] = "0" * 64
        result = fm.pre_apply_check(self.root, self.bindings, registrar)
        self.assertEqual(result["status"], "FAIL")
        self.assertTrue(any("canonical candidate manifest hash" in error for error in result["errors"]))

    def test_p0_03_candidate_identity_mismatch_blocks_apply(self) -> None:
        registrar = json.loads(json.dumps(self.registrar_record))
        registrar["schema_bundle_file_identity"]["inode"] += 1
        result = fm.pre_apply_check(self.root, self.bindings, registrar)
        self.assertEqual(result["status"], "FAIL")
        self.assertTrue(any("candidate file identity" in error for error in result["errors"]))

    def test_p0_04_member_sha_drift_blocks_apply(self) -> None:
        path = self.root / "objects" / "00-obj-00.schema.json"
        path.write_bytes(path.read_bytes() + b"\n")
        result = fm.pre_apply_check(self.root, self.bindings, self.registrar_record)
        self.assertEqual(result["status"], "FAIL")
        self.assertTrue(any("member SHA drift" in error for error in result["errors"]))

    def test_p0_05_member_identity_drift_fails_measurement(self) -> None:
        self.apply_fixture()
        manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        manifest["members"][0]["schema_file_identity"]["inode"] += 1
        write_json(self.manifest_path, manifest)
        _, errors = receipt.measure_manifest(self.root)
        self.assertTrue(any("member identity drift" in error for error in errors))

    def test_p0_06_external_artifact_sha_drift_blocks_apply(self) -> None:
        path = self.root / "sidecar" / "focused-test.exit.txt"
        path.write_text("1\n", encoding="utf-8")
        result = fm.pre_apply_check(self.root, self.bindings, self.registrar_record)
        self.assertEqual(result["status"], "FAIL")
        self.assertTrue(any("external artifact" in error for error in result["errors"]))

    def test_p0_07_external_artifact_identity_drift_blocks_apply(self) -> None:
        registrar = json.loads(json.dumps(self.registrar_record))
        registrar["external_artifacts"][0]["file_identity"]["inode"] += 1
        result = fm.pre_apply_check(self.root, self.bindings, registrar)
        self.assertEqual(result["status"], "FAIL")
        self.assertTrue(any("external artifact" in error for error in result["errors"]))

    def test_p0_08_registrar_binding_mismatch_blocks_apply(self) -> None:
        registrar = json.loads(json.dumps(self.registrar_record))
        registrar["schema_bundle_handle"] = "wrong-handle"
        result = fm.pre_apply_check(self.root, self.bindings, registrar)
        self.assertEqual(result["status"], "FAIL")
        self.assertTrue(any("schema_bundle_handle" in error for error in result["errors"]))

    def test_p0_09_governance_sha_mismatch_fails_measurement(self) -> None:
        self.apply_fixture()
        manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        manifest["schema_bundle_governance_sha256"] = "0" * 64
        write_json(self.manifest_path, manifest)
        _, errors = receipt.measure_manifest(self.root)
        self.assertTrue(any("governance SHA" in error for error in errors))

    def test_p0_10_non_immutable_status_fails_measurement(self) -> None:
        self.apply_fixture()
        manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        manifest["status"] = "PENDING_FINALIZATION"
        write_json(self.manifest_path, manifest)
        _, errors = receipt.measure_manifest(self.root)
        self.assertTrue(any("status is not IMMUTABLE" in error for error in errors))

    def test_p0_11_consumption_reopens_and_rejects_identity_drift(self) -> None:
        self.apply_fixture()
        bindings_path, registrar_path = self.write_binding_files()
        value, exit_code = receipt.build_receipt(self.root, bindings_path, registrar_path, "independent-reviewer", "2026-12-06T00:00:00Z")
        self.assertEqual(exit_code, 0)
        receipt_path = self.root / "receipt.json"
        receipt.append_receipt(receipt_path, value)
        self.manifest_path.write_bytes(self.manifest_path.read_bytes() + b"\n")
        result, code = consumption_gate.verify_consumption(self.root, bindings_path, registrar_path, receipt_path)
        self.assertEqual(code, 1)
        self.assertEqual(result["status"], "FAIL")
        self.assertFalse(result["checks"]["final_manifest_sha256"])

    def test_p0_12_consumption_rejects_handle_and_governance_drift(self) -> None:
        self.apply_fixture()
        bindings_path, registrar_path = self.write_binding_files()
        value, exit_code = receipt.build_receipt(self.root, bindings_path, registrar_path, "independent-reviewer", "2026-12-06T00:00:00Z")
        self.assertEqual(exit_code, 0)
        receipt_path = self.root / "receipt.json"
        receipt.append_receipt(receipt_path, value)
        manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        manifest["schema_bundle_handle"] = "changed-handle"
        manifest["schema_bundle_governance_sha256"] = "0" * 64
        write_json(self.manifest_path, manifest)
        result, code = consumption_gate.verify_consumption(self.root, bindings_path, registrar_path, receipt_path)
        self.assertEqual(code, 1)
        self.assertFalse(result["checks"]["handle"])
        self.assertFalse(result["checks"]["governance_sha256"])

    def test_p0_13_receipt_store_refuses_overwrite(self) -> None:
        self.apply_fixture()
        bindings_path, registrar_path = self.write_binding_files()
        value, exit_code = receipt.build_receipt(self.root, bindings_path, registrar_path, "independent-reviewer", "2026-12-06T00:00:00Z")
        self.assertEqual(exit_code, 0)
        receipt_path = self.root / "receipt.json"
        receipt.append_receipt(receipt_path, value)
        with self.assertRaises(FileExistsError):
            receipt.append_receipt(receipt_path, value)

    def test_receipt_schema_is_closed_and_required(self) -> None:
        schema = json.loads((ROOT / "review" / "post_apply_identity_receipt.schema.json").read_text(encoding="utf-8"))
        self.assertFalse(schema["additionalProperties"])
        self.assertFalse(schema["unevaluatedProperties"])
        self.assertIn("candidate", schema["required"])
        self.assertIn("final", schema["required"])
        self.assertIn("checks", schema["required"])

    def test_append_receipt_rejects_schema_invalid_payload(self) -> None:
        schema = json.loads(receipt.RECEIPT_SCHEMA_PATH.read_text(encoding="utf-8"))
        invalid = {"status": "FAIL"}
        self.assertTrue(receipt.validate_receipt(invalid, schema))
        receipt_path = self.root / "invalid-receipt.json"
        with self.assertRaises(ValueError):
            receipt.append_receipt(receipt_path, invalid)
        self.assertFalse(receipt_path.exists())

    def test_verify_receipt_rejects_candidate_role_drift(self) -> None:
        self.apply_fixture()
        bindings_path, registrar_path = self.write_binding_files()
        value, exit_code = receipt.build_receipt(self.root, bindings_path, registrar_path, "independent-reviewer", "2026-12-06T00:00:00Z")
        self.assertEqual(exit_code, 0)
        receipt_path = self.root / "receipt.json"
        receipt.append_receipt(receipt_path, value)
        registrar = json.loads(json.dumps(self.registrar_record))
        registrar["schema_bundle_file_identity"]["object_role"] = "FINAL_MANIFEST"
        write_json(registrar_path, registrar)
        result, code = consumption_gate.verify_consumption(self.root, bindings_path, registrar_path, receipt_path)
        self.assertEqual(code, 1)
        self.assertFalse(result["checks"]["candidate_role_valid"])

    def test_verify_receipt_rejects_identical_candidate_final_sha(self) -> None:
        self.apply_fixture()
        bindings_path, registrar_path = self.write_binding_files()
        value, exit_code = receipt.build_receipt(self.root, bindings_path, registrar_path, "independent-reviewer", "2026-12-06T00:00:00Z")
        self.assertEqual(exit_code, 0)
        final_sha = value["final"]["manifest_sha256"]
        value["candidate"]["file_sha256"] = final_sha
        registrar = json.loads(json.dumps(self.registrar_record))
        registrar["candidate_file_sha256"] = final_sha
        write_json(registrar_path, registrar)
        receipt_path = self.root / "receipt.json"
        receipt.append_receipt(receipt_path, value)
        result, code = consumption_gate.verify_consumption(self.root, bindings_path, registrar_path, receipt_path)
        self.assertEqual(code, 1)
        self.assertFalse(result["checks"]["two_phase_sha_separated"])


if __name__ == "__main__":
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

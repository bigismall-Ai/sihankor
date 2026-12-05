from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import finalize_manifest as fm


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

    bindings = {
        "schema_bundle_handle": "bundle-handle-001",
        "schema_bundle_file_identity": {
            "device_id": 1,
            "inode": 2,
            "mode": 3,
            "size_bytes": 4,
            "mtime_ns": 5,
            "ctime_ns": 6,
            "nlink": 7,
        },
        "schema_bundle_root_id": "root-001",
        "schema_bundle_registry_sequence": 9,
        "schema_bundle_member_set_handle": "member-set-001",
        "published_event_seq": 10,
        "effective_at": "2026-12-06T00:00:00Z",
    }
    return {"bindings": bindings, "manifest_path": manifest_path}


class FinalizeManifestTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        fixture = make_fixture(self.root)
        self.bindings = fixture["bindings"]
        self.manifest_path = fixture["manifest_path"]

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_all_gates_pass_dry_run_proposes_immutable(self) -> None:
        result = fm.evaluate_bundle(self.root, self.bindings)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["proposed_manifest"]["status"], "IMMUTABLE")
        self.assertEqual(len(result["proposed_manifest"]["schema_bundle_governance_sha256"]), 64)
        self.assertFalse(result.get("applied", False))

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
        result = fm.finalize(self.root, self.bindings, apply=True)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertFalse(result["applied"])
        self.assertEqual(self.manifest_path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import integration_schema_lint as lint


class BundleFixture:
    def __init__(self, root: Path):
        self.root = root
        self.build()

    def write_json(self, relative: str, value) -> Path:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        return path

    def write_schema(self, relative: str, schema_id: str, *, record_id: str | None = None) -> Path:
        schema = {
            "$schema": lint.DRAFT_2020_12,
            "$id": f"urn:fixture:{schema_id}",
            "type": "object",
            "additionalProperties": False,
            "unevaluatedProperties": False,
            "required": ["id"],
            "properties": {"id": {"type": "string", "minLength": 1}},
        }
        if record_id is not None:
            schema["properties"]["record_id"] = {"const": record_id}
            schema["properties"]["summary"] = {"$ref": "b1_expected.schema.json"}
            schema["required"] = ["record_id", "summary"]
        return self.write_json(relative, schema)

    def build(self) -> None:
        members = []
        for index, object_type in enumerate(lint.EXPECTED_OBJECT_IDS, 1):
            relative = f"objects/{index:02d}-{object_type.replace('_', '-')}.schema.json"
            path = self.write_schema(relative, object_type)
            members.append({
                "object_type": object_type,
                "schema_id": "s1-fin-gate",
                "schema_version": "v009",
                "schema_file_handle": relative,
                "schema_file_identity": "fixture-file-identity",
                "schema_byte_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "discriminator": None,
                "required_key_set": ["id"],
                "status": "CURRENT",
            })
        self.write_json("schema_bundle_manifest.json", {
            "schema_bundle_handle": "fixture-bundle",
            "schema_bundle_file_identity": "fixture-file-identity",
            "schema_bundle_root_id": "fixture-root",
            "schema_bundle_registry_sequence": 1,
            "schema_bundle_member_set_handle": "fixture-member-set",
            "schema_bundle_member_ids": list(lint.EXPECTED_OBJECT_IDS),
            "schema_bundle_governance_sha256": "0" * 64,
            "published_event_seq": 1,
            "effective_at": "2026-12-06T00:00:00Z",
            "supersedes": ["v006", "v007", "v008"],
            "status": "IMMUTABLE",
            "members": members,
        })

        for record_id in sorted(lint.B1_RECORD_IDS):
            self.write_schema(f"b1/record.{record_id}.schema.json", f"b1-record-{record_id}", record_id=record_id)
        for nested in sorted(lint.B1_NESTED_FILES):
            self.write_schema(f"b1/{nested}", f"b1-{nested.removesuffix('.schema.json')}")

        sidecar_fields = []
        for field in sorted(lint.SIDECAR_REQUIRED_FIELDS):
            sidecar_fields.append({
                "source_schema_id": "s1-fin-gate/v010",
                "source_object_type": "sidecar_record",
                "source_field_path": field,
                "projection_action": "KEEP",
                "target_field_path": field,
                "target_type": "string",
                "array_kind": "NONE",
                "normalization_id": "STRING_NFC",
                "safety_class": "GOVERNANCE",
                "exclude_allowed": False,
                "required": True,
                "digest_participation": True,
                "source_binding_ref": "fixture",
                "source_snapshot_handle": "fixture-snapshot",
                "source_file_identity": "fixture-file-identity",
                "governance_log_seq": 0,
                "authority_plane": "AUTHORITY",
                "target_package_export": False,
            })
        self.write_json("sidecar/sidecar_field_projection_inventory.v010.json", {
            "inventory_id": "sidecar_field_projection_inventory/v010",
            "field_count": len(sidecar_fields),
            "active_field_count": len(sidecar_fields),
            "non_gate_support_field_count": 0,
            "fields": sidecar_fields,
            "non_gate_support_fields": [],
        })
        self.write_schema("sidecar/sidecar_record.schema.json", "sidecar-record")

        mappings = []
        for object_type in lint.EXPECTED_OBJECT_IDS:
            mappings.append({
                "old_schema_id": "s1-fin-gate/v007",
                "old_object_type": object_type,
                "old_field_path": "$",
                "new_schema_id": "s1-fin-gate/v009",
                "new_object_type": object_type,
                "new_field_path": "$",
                "mapping_action": "KEEP",
                "mapping_rule_id": f"KEEP.{object_type}",
            })
        for target in ("custody_snapshot_handle", "validator_snapshot_handle", "dual_snapshot_binding_handle"):
            mappings.append({
                "old_schema_id": "s1-fin-gate/v007",
                "old_object_type": "snapshot_binding",
                "old_field_path": "snapshot_handle",
                "new_schema_id": "s1-fin-gate/v009",
                "new_object_type": "dual_snapshot_binding",
                "new_field_path": target,
                "mapping_action": "SPLIT",
                "mapping_rule_id": "SPLIT.snapshot_handle",
            })
        for source in (
            "authority_registry_root_handle",
            "validator_registry_root_handle",
            "evidence_registry_root_handle",
            "ruleset_registry_root_handle",
        ):
            mappings.append({
                "old_schema_id": "s1-fin-gate/v007",
                "old_object_type": "registry_root",
                "old_field_path": source,
                "new_schema_id": "s1-fin-gate/v009",
                "new_object_type": "registry_root_envelope",
                "new_field_path": "registry_root_envelope",
                "mapping_action": "DERIVE",
                "mapping_rule_id": f"DERIVE.registry_root_envelope.{source}",
            })
        mappings.extend([
            {
                "old_schema_id": "s1-fin-gate/v007", "old_object_type": "na_receipt",
                "old_field_path": "na_receipt_id", "new_schema_id": "s1-fin-gate/v009",
                "new_object_type": "na_receipt", "new_field_path": None,
                "mapping_action": "DELETE", "mapping_rule_id": "DELETE.na_receipt_id",
            },
            {
                "old_schema_id": "s1-fin-gate/v007", "old_object_type": "na_receipt",
                "old_field_path": "receipt_id", "new_schema_id": "s1-fin-gate/v009",
                "new_object_type": "na_receipt", "new_field_path": "receipt_id",
                "mapping_action": "KEEP", "mapping_rule_id": "KEEP.na_receipt.receipt_id",
            },
            {
                "old_schema_id": "s1-fin-gate/v007", "old_object_type": "review_entry",
                "old_field_path": "review_supports_row_ids", "new_schema_id": "s1-fin-gate/v009",
                "new_object_type": "review_entry", "new_field_path": "supports_row_ids",
                "mapping_action": "RENAME", "mapping_rule_id": "RENAME.review_supports_row_ids",
            },
        ])
        for field in ("registry_id", "registry_sequence", "registry_root_handle"):
            mappings.append({
                "old_schema_id": "s1-fin-gate/v007", "old_object_type": "validator_snapshot",
                "old_field_path": field, "new_schema_id": "s1-fin-gate/v009",
                "new_object_type": "validator_snapshot", "new_field_path": None,
                "mapping_action": "DELETE", "mapping_rule_id": f"DELETE.validator_snapshot.{field}",
            })
        mappings.extend([
            {
                "old_schema_id": "s1-fin-gate/v007", "old_object_type": "freeze_record",
                "old_field_path": "freeze_event_handle", "new_schema_id": "s1-fin-gate/v009",
                "new_object_type": "freeze_record", "new_field_path": "freeze_event_handle",
                "mapping_action": "KEEP", "mapping_rule_id": "KEEP.freeze_event_handle",
            },
            {
                "old_schema_id": "s1-fin-gate/v007", "old_object_type": "freeze_record",
                "old_field_path": "freeze_event_handle", "new_schema_id": "s1-fin-gate/v009",
                "new_object_type": "freeze_record", "new_field_path": "freeze_handle",
                "mapping_action": "DERIVE", "mapping_rule_id": "DERIVE.freeze_handle",
            },
            {
                "old_schema_id": "s1-fin-gate/v007", "old_object_type": "receipt_envelope",
                "old_field_path": "snapshot_handle", "new_schema_id": "s1-fin-gate/v009",
                "new_object_type": "receipt_envelope", "new_field_path": "validator_snapshot_handle",
                "mapping_action": "RENAME", "mapping_rule_id": "RENAME.receipt_envelope.snapshot_handle",
            },
            {
                "old_schema_id": "s1-fin-gate/v007", "old_object_type": "freeze_record",
                "old_field_path": "gate_snapshot_handle", "new_schema_id": "s1-fin-gate/v009",
                "new_object_type": "freeze_record", "new_field_path": "validator_snapshot_handle",
                "mapping_action": "RENAME", "mapping_rule_id": "RENAME.freeze_record.gate_snapshot_handle",
            },
        ])
        self.write_json("mappings/v007_to_v009_mapping_inventory.json", {
            "source_addendum_sha256": lint.ADDENDUM010_SHA256,
            "mapping_action_enum": sorted(lint.MAPPING_ACTION_ENUM),
            "object_types": list(lint.EXPECTED_OBJECT_IDS),
            "mappings": mappings,
        })
        self.write_json("mappings/snapshot_rfd_matrix.json", {
            "source_addendum_sha256": lint.ADDENDUM010_SHA256,
            "objects": list(lint.RFD_OBJECTS),
            "object_count": 13,
            "fields": list(lint.RFD_FIELDS),
            "field_count": 10,
            "matrix": {
                field: {object_type: "R" for object_type in lint.RFD_OBJECTS}
                for field in lint.RFD_FIELDS
            },
        })


class IntegrationSchemaLintTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.fixture = BundleFixture(self.root)

    def tearDown(self):
        self.temporary.cleanup()

    def run_lint(self):
        return lint.IntegrationSchemaLinter(self.root).run()

    def assert_fail_contains(self, report, needle):
        self.assertEqual(report["status"], "FAIL")
        self.assertTrue(any(needle in error for error in report["errors"]), report["errors"])

    def test_valid_synthetic_bundle_passes(self):
        report = self.run_lint()
        self.assertEqual(report["status"], "PASS", report["errors"])
        self.assertEqual(report["counts"]["object_schema_files"], 80)
        self.assertEqual(report["counts"]["manifest_members"], 80)
        self.assertEqual(report["counts"]["b1_record_schemas"], 11)
        self.assertEqual(report["counts"]["b1_nested_schemas"], 4)
        self.assertEqual(report["counts"]["sidecar_inventory_fields"], len(lint.SIDECAR_REQUIRED_FIELDS))

    def test_missing_manifest_member_fails(self):
        path = self.root / "schema_bundle_manifest.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        manifest["members"].pop()
        self.fixture.write_json("schema_bundle_manifest.json", manifest)
        self.assert_fail_contains(self.run_lint(), "members count=79")

    def test_duplicate_object_id_fails(self):
        path = self.root / "schema_bundle_manifest.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        manifest["members"][1]["object_type"] = manifest["members"][0]["object_type"]
        self.fixture.write_json("schema_bundle_manifest.json", manifest)
        self.assert_fail_contains(self.run_lint(), "duplicate")

    def test_open_object_fails(self):
        path = self.root / "objects/01-gate-record.schema.json"
        schema = json.loads(path.read_text(encoding="utf-8"))
        schema["additionalProperties"] = True
        self.fixture.write_json("objects/01-gate-record.schema.json", schema)
        self.assert_fail_contains(self.run_lint(), "additionalProperties")

    def test_b1_missing_record_fails(self):
        (self.root / "b1/record.CRY-06.schema.json").unlink()
        self.assert_fail_contains(self.run_lint(), "b1/ record schema count=10")

    def test_sidecar_missing_field_fails(self):
        path = self.root / "sidecar/sidecar_field_projection_inventory.v010.json"
        inventory = json.loads(path.read_text(encoding="utf-8"))
        inventory["fields"].pop()
        inventory["field_count"] = len(inventory["fields"])
        self.fixture.write_json("sidecar/sidecar_field_projection_inventory.v010.json", inventory)
        self.assert_fail_contains(self.run_lint(), "sidecar inventory missing required fields")

    def test_sidecar_non_gate_support_fields_cover_required_set(self):
        path = self.root / "sidecar/sidecar_field_projection_inventory.v010.json"
        inventory = json.loads(path.read_text(encoding="utf-8"))
        moved = inventory["fields"].pop()
        inventory["non_gate_support_fields"].append({
            "source_schema_id": "s1-fin-gate/v009",
            "source_field_path": moved["source_field_path"],
            "status": "NON_GATE_SUPPORT",
            "support_class": "NON_GATE_SUPPORT",
            "reason": "fixture non-gate support",
        })
        inventory["field_count"] = len(inventory["fields"])
        inventory["active_field_count"] = len(inventory["fields"])
        inventory["non_gate_support_field_count"] = len(inventory["non_gate_support_fields"])
        self.fixture.write_json("sidecar/sidecar_field_projection_inventory.v010.json", inventory)
        report = self.run_lint()
        self.assertEqual(report["status"], "PASS", report["errors"])
        self.assertEqual(report["counts"]["sidecar_inventory_fields"], len(lint.SIDECAR_REQUIRED_FIELDS))

    def test_sidecar_fields_and_non_gate_support_are_mutually_exclusive(self):
        path = self.root / "sidecar/sidecar_field_projection_inventory.v010.json"
        inventory = json.loads(path.read_text(encoding="utf-8"))
        duplicate = inventory["fields"][0]["source_field_path"]
        inventory["non_gate_support_fields"].append({
            "source_schema_id": "s1-fin-gate/v009",
            "source_field_path": duplicate,
            "status": "NON_GATE_SUPPORT",
            "support_class": "NON_GATE_SUPPORT",
            "reason": "fixture overlap",
        })
        inventory["non_gate_support_field_count"] = len(inventory["non_gate_support_fields"])
        self.fixture.write_json("sidecar/sidecar_field_projection_inventory.v010.json", inventory)
        self.assert_fail_contains(self.run_lint(), "not mutually exclusive")

    def test_sidecar_duplicate_non_gate_field_fails(self):
        path = self.root / "sidecar/sidecar_field_projection_inventory.v010.json"
        inventory = json.loads(path.read_text(encoding="utf-8"))
        moved = inventory["fields"].pop()
        entry = {
            "source_schema_id": "s1-fin-gate/v009",
            "source_field_path": moved["source_field_path"],
            "status": "NON_GATE_SUPPORT",
            "support_class": "NON_GATE_SUPPORT",
            "reason": "fixture duplicate",
        }
        inventory["non_gate_support_fields"].extend([entry, dict(entry)])
        inventory["field_count"] = len(inventory["fields"])
        inventory["active_field_count"] = len(inventory["fields"])
        inventory["non_gate_support_field_count"] = len(inventory["non_gate_support_fields"])
        self.fixture.write_json("sidecar/sidecar_field_projection_inventory.v010.json", inventory)
        self.assert_fail_contains(self.run_lint(), "duplicate source_field_path")

    def test_sidecar_extra_field_fails(self):
        path = self.root / "sidecar/sidecar_field_projection_inventory.v010.json"
        inventory = json.loads(path.read_text(encoding="utf-8"))
        inventory["non_gate_support_fields"].append({
            "source_schema_id": "s1-fin-gate/v009",
            "source_field_path": "unexpected_field",
            "status": "NON_GATE_SUPPORT",
            "support_class": "NON_GATE_SUPPORT",
            "reason": "fixture extra",
        })
        inventory["non_gate_support_field_count"] = len(inventory["non_gate_support_fields"])
        self.fixture.write_json("sidecar/sidecar_field_projection_inventory.v010.json", inventory)
        self.assert_fail_contains(self.run_lint(), "unexpected required fields")

    def test_mapping_missing_minimum_rule_fails(self):
        path = self.root / "mappings/v007_to_v009_mapping_inventory.json"
        inventory = json.loads(path.read_text(encoding="utf-8"))
        inventory["mappings"] = [
            entry for entry in inventory["mappings"]
            if entry["mapping_rule_id"] != "RENAME.receipt_envelope.snapshot_handle"
        ]
        self.fixture.write_json("mappings/v007_to_v009_mapping_inventory.json", inventory)
        self.assert_fail_contains(self.run_lint(), "receipt_envelope snapshot_handle RENAME")

    def test_duplicate_json_key_fails(self):
        (self.root / "duplicate.json").write_text('{"same": 1, "same": 2}\n', encoding="utf-8")
        self.assert_fail_contains(self.run_lint(), "duplicate JSON key")

    def test_unresolved_local_ref_fails(self):
        path = self.root / "objects/01-gate-record.schema.json"
        schema = json.loads(path.read_text(encoding="utf-8"))
        schema["properties"]["id"] = {"$ref": "#/$defs/missing"}
        self.fixture.write_json("objects/01-gate-record.schema.json", schema)
        self.assert_fail_contains(self.run_lint(), "unresolved or non-local $ref")

    def test_target_package_export_true_fails(self):
        path = self.root / "sidecar/sidecar_field_projection_inventory.v010.json"
        inventory = json.loads(path.read_text(encoding="utf-8"))
        inventory["fields"][0]["target_package_export"] = True
        self.fixture.write_json("sidecar/sidecar_field_projection_inventory.v010.json", inventory)
        self.assert_fail_contains(self.run_lint(), "target_package_export must be false")


if __name__ == "__main__":
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

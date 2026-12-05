from __future__ import annotations

import copy
import hashlib
import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent
BUNDLE = ROOT.parent
OBJECTS = BUNDLE / "objects"
INVENTORY = ROOT / "sidecar_field_projection_inventory.v010.json"
SIDECAR_SCHEMA = ROOT / "sidecar_record.schema.json"
COLLECTOR_SCHEMA = ROOT / "projection_collector_binding.schema.json"
PROJECTION_OBJECT_SCHEMA = ROOT / "projection_object.schema.json"

EXPECTED_FIELDS = """
schema_id
schema_version
sidecar_id
projection_id
projection_algorithm_id
projection_algorithm_version
sidecar_role
sidecar_authority
sidecar_fallback_allowed
source_authority_ref
projection_status
projection_event_seq
projection_event_handle
source_byte_sha256
source_file_identity
source_snapshot_handle
source_snapshot_member_id
source_canonical_path
collector_binding
collected_at
collection_event_seq
collection_event_handle
projection_policy_id
projection_policy_version
row_id
receipt_id
receipt_type
receipt_status
operation_id
target
action
gate_window_id
custody_snapshot_handle
validator_snapshot_handle
dual_snapshot_binding_handle
evidence_id
assertion_id
primary_evidence_id
external_binding_ref
external_binding_registry_sequence
event_seq
status
lifecycle
counts
command
cwd
exit_code
expected
observed
outcomes
write_probe
measured_deltas
write_deltas
before_sentinel
after_sentinel
production_sentinel_unchanged
repo_sentinel_unchanged
independent_zero_write
head_before
head_after
worktree_status
dependency_heads
artifact_hashes
executor
reviewer
session_id
started_at
finished_at
tuple_fields
rows
content_rows
target_rows
dirfd_chain
mount_chain
ancestor_ordered_tuple
supports_row_ids
required_evidence_ids
na_receipt_ids
review_supports_row_ids
allowed_registry_ids
allowed_resolver_ids
allowed_validator_ids
allowed_ruleset_ids
allowed_evidence_root_ids
allowed_authority_root_ids
snapshot_mount_id_set
findings
file_identity
mount_id
mount_generation
openat_flags
openat_result
raw_bytes
secret
local_absolute_path
pid
temp_dir
wall_clock_noise
provider_internal_fields
""".split()

POLICY_KEYS = {
    "source_schema_id",
    "source_object_type",
    "source_field_path",
    "projection_action",
    "target_field_path",
    "target_type",
    "array_kind",
    "normalization_id",
    "safety_class",
    "exclude_allowed",
    "required",
    "digest_participation",
    "source_binding_ref",
    "source_snapshot_handle",
    "source_file_identity",
    "governance_log_seq",
    "authority_plane",
    "target_package_export",
}

ACTIONS = {"KEEP", "NORMALIZE", "EXCLUDE"}
ARRAY_KINDS = {"NONE", "SET", "ORDERED_TUPLE", "MAP"}
NORMALIZATIONS = {
    "PATH_POSIX_RELATIVE",
    "TIME_RFC3339_UTC",
    "SET_CANONICAL",
    "HANDLE_OPAQUE",
    "STRING_NFC",
    "INT_DECIMAL",
    "MAP_CLOSED_KEYS",
    "GOVERNANCE_SHA_NAME",
    "BOOLEAN_CANONICAL",
}
SAFETY_CLASSES = {
    "SAFETY_CRITICAL",
    "GOVERNANCE",
    "SENSITIVE",
    "VOLATILE",
    "RAW_CONTENT",
}
PROJECTION_OBJECT_KEYS = {
    "projection_id",
    "source_bindings",
    "normalized_fields",
    "semantic_digest_inputs",
    "digest_participation_policy",
}


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def canonical_json_bytes(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def semantic_digest(projection_object: dict) -> str:
    payload = {
        "schema_id": "s1-fin-sidecar-semantic",
        "schema_version": "v010",
        "inputs": projection_object["semantic_digest_inputs"],
    }
    return hashlib.sha256(b"s1-fin-sidecar-semantic/v010\0" + canonical_json_bytes(payload)).hexdigest()


def source_binding_digest(projection_object: dict) -> str:
    payload = {
        "schema_id": "s1-fin-sidecar-source-binding",
        "schema_version": "v010",
        "bindings": projection_object["source_bindings"],
    }
    return hashlib.sha256(b"s1-fin-sidecar-source-binding/v010\0" + canonical_json_bytes(payload)).hexdigest()


def sample_projection_object() -> dict:
    return {
        "projection_id": "projection-001",
        "source_bindings": [{
            "source_schema_id": "s1-fin-gate/v009",
            "source_object_type": "sidecar_record",
            "source_field_path": "sidecar_authority",
            "source_binding_ref": "addendum010:55ac1d8729264470f13fed9c041a4049184d43c55790a48d72065080e64f0ba7:section5",
            "source_snapshot_handle": "snapshot-001",
            "source_file_identity": "sha256:" + "a" * 64,
        }],
        "normalized_fields": [{
            "source_field_path": "sidecar_authority",
            "target_field_path": "sidecar_authority",
            "normalization_id": "BOOLEAN_CANONICAL",
            "normalized_value": False,
        }],
        "semantic_digest_inputs": [{
            "field_path": "sidecar_authority",
            "value_handle": "bool:false",
        }],
        "digest_participation_policy": {
            "semantic_digest_fields": ["sidecar_authority"],
            "source_binding_digest_fields": ["source_bindings"],
            "excluded_digest_fields": ["projection_event_seq", "collection_event_seq"],
        },
    }


class SidecarProjectionInventoryV010Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inventory = load(INVENTORY)
        cls.fields = cls.inventory["fields"]
        cls.blocked_fields = cls.inventory["blocked_fields"]
        cls.non_gate_support_fields = cls.inventory["non_gate_support_fields"]
        cls.resolved_items = {item["item"]: item for item in cls.inventory["resolved_items"]}
        cls.by_name = {item["source_field_path"]: item for item in cls.fields}
        cls.blocked_by_name = {item["source_field_path"]: item for item in cls.blocked_fields}
        cls.non_gate_by_name = {item["source_field_path"]: item for item in cls.non_gate_support_fields}
        cls.object_schemas = {}
        for path in sorted(OBJECTS.glob("*.schema.json")):
            schema = load(path)
            cls.object_schemas[schema["title"]] = schema

    def test_inventory_accounts_for_every_required_field(self):
        self.assertEqual(self.inventory["field_count"], len(self.fields))
        self.assertEqual(self.inventory["active_field_count"], len(self.fields))
        self.assertEqual(self.inventory["blocked_field_count"], 0)
        self.assertEqual(self.inventory["blocked_fields"], [])
        self.assertEqual(self.inventory["non_gate_support_field_count"], 37)
        self.assertEqual(len(self.non_gate_support_fields), 37)
        self.assertEqual(len(self.fields) + len(self.non_gate_support_fields), 99)
        self.assertEqual(set(self.by_name) | set(self.non_gate_by_name), set(EXPECTED_FIELDS))
        self.assertFalse(set(self.by_name) & set(self.non_gate_by_name))

    def test_loads_80_real_schemas_and_covers_active_fields(self):
        self.assertEqual(len(self.object_schemas), 80)
        for item in self.fields:
            with self.subTest(field=item["source_field_path"]):
                self.assertEqual(item["source_schema_id"], "s1-fin-gate/v009")
                self.assertIn(item["source_object_type"], self.object_schemas)
                schema = self.object_schemas[item["source_object_type"]]
                self.assertIn(item["source_field_path"], schema["properties"])
        for item in self.non_gate_support_fields:
            self.assertEqual(item["source_schema_id"], "s1-fin-gate/v009")
            self.assertEqual(item["status"], "NON_GATE_SUPPORT")
            self.assertEqual(item["support_class"], "NON_GATE_SUPPORT")
            self.assertTrue(item["reason"])

    def test_every_active_entry_has_exact_policy_columns(self):
        for item in self.fields:
            self.assertEqual(set(item), POLICY_KEYS, item["source_field_path"])

    def test_closed_enums(self):
        for item in self.fields:
            self.assertIn(item["projection_action"], ACTIONS)
            self.assertIn(item["array_kind"], ARRAY_KINDS)
            self.assertIn(item["normalization_id"], NORMALIZATIONS)
            self.assertIn(item["safety_class"], SAFETY_CLASSES)
            self.assertEqual(item["authority_plane"], "AUTHORITY")
            self.assertFalse(item["target_package_export"])

    def test_safety_fields_are_not_excluded(self):
        for item in self.fields:
            if item["safety_class"] in {"SAFETY_CRITICAL", "GOVERNANCE"}:
                self.assertNotEqual(item["projection_action"], "EXCLUDE", item["source_field_path"])
                self.assertFalse(item["exclude_allowed"], item["source_field_path"])

    def test_volatile_and_raw_fields_do_not_participate_in_digest(self):
        for name in (
            "event_seq",
            "projection_event_seq",
            "collection_event_seq",
            "external_binding_registry_sequence",
            "file_identity",
            "source_file_identity",
            "mount_id",
            "mount_generation",
            "pid",
            "temp_dir",
            "local_absolute_path",
            "wall_clock_noise",
            "raw_bytes",
        ):
            if name in self.by_name:
                self.assertFalse(self.by_name[name]["digest_participation"], name)
            else:
                self.assertEqual(self.non_gate_by_name[name]["status"], "NON_GATE_SUPPORT", name)

    def test_raw_fd_and_mount_containers_are_excluded_or_blocked(self):
        for name in (
            "dirfd_chain",
            "openat_result",
            "mount_chain",
            "ancestor_ordered_tuple",
            "snapshot_mount_id_set",
        ):
            if name in self.by_name:
                item = self.by_name[name]
                self.assertIn(item["projection_action"], {"KEEP", "NORMALIZE"}, name)
                self.assertFalse(item["exclude_allowed"], name)
                self.assertFalse(item["digest_participation"], name)
            else:
                self.assertEqual(self.non_gate_by_name[name]["status"], "NON_GATE_SUPPORT", name)

    def test_excluded_fields_have_no_target(self):
        for item in self.fields:
            if item["projection_action"] == "EXCLUDE":
                self.assertEqual(item["target_field_path"], "")
                self.assertEqual(item["target_type"], "null")
                self.assertTrue(item["exclude_allowed"])

    def test_sidecar_record_is_closed_and_uses_local_projection_object_ref(self):
        schema = load(SIDECAR_SCHEMA)
        expected = {
            "schema_id", "schema_version", "sidecar_id", "projection_id",
            "projection_algorithm_id", "projection_algorithm_version",
            "sidecar_role", "sidecar_authority", "sidecar_fallback_allowed",
            "source_authority_ref", "projection_status", "projection_event_seq",
            "projection_event_handle", "source_byte_sha256", "source_file_identity",
            "source_snapshot_handle", "source_snapshot_member_id",
            "source_canonical_path", "collector_binding", "collected_at",
            "collection_event_seq", "collection_event_handle",
            "projection_policy_id", "projection_policy_version",
            "projection_object", "semantic_digest", "source_binding_sha256",
        }
        self.assertFalse(schema["additionalProperties"])
        self.assertFalse(schema["unevaluatedProperties"])
        self.assertEqual(set(schema["required"]), expected)
        self.assertEqual(set(schema["properties"]), expected)
        self.assertEqual(schema["properties"]["projection_object"], {"$ref": "projection_object.schema.json"})
        self.assertTrue(PROJECTION_OBJECT_SCHEMA.is_file())

    def test_projection_object_schema_is_closed_and_consistent(self):
        schema = load(PROJECTION_OBJECT_SCHEMA)
        self.assertEqual(schema["$id"], "urn:sihankor:s1-fin-sidecar-projection-object/v010")
        self.assertFalse(schema["additionalProperties"])
        self.assertFalse(schema["unevaluatedProperties"])
        self.assertEqual(set(schema["required"]), PROJECTION_OBJECT_KEYS)
        self.assertEqual(set(schema["properties"]), PROJECTION_OBJECT_KEYS)
        self.assertEqual(
            schema["$defs"]["source_binding"]["properties"]["source_schema_id"]["const"],
            "s1-fin-gate/v009",
        )

    def test_boolean_normalization_and_digest_recompute_are_resolved(self):
        self.assertIn("BOOLEAN_CANONICAL", NORMALIZATIONS)
        self.assertEqual(self.inventory["blocked_items"], [])
        for name in (
            "boolean_normalization",
            "semantic_digest_recompute",
            "source_binding_digest_recompute",
            "cross_clone_digest_test",
        ):
            self.assertEqual(self.resolved_items[name]["status"], "RESOLVED")
        for item in self.fields:
            if item["target_type"] == "boolean":
                self.assertEqual(item["normalization_id"], "BOOLEAN_CANONICAL")

    def test_projection_object_normalized_value_supports_scalar_and_object(self):
        schema = load(PROJECTION_OBJECT_SCHEMA)
        normalized = schema["$defs"]["normalized_value"]["oneOf"]
        self.assertEqual(
            {item.get("type") for item in normalized},
            {"string", "boolean", "integer", "object"},
        )
        object_branch = next(item for item in normalized if item.get("type") == "object")
        self.assertFalse(object_branch["additionalProperties"])
        self.assertFalse(object_branch["unevaluatedProperties"])

    def test_semantic_and_source_binding_digests_recompute_to_known_vectors(self):
        projection = sample_projection_object()
        self.assertEqual(
            semantic_digest(projection),
            "f9c889c143fce2a7de478cd164a92b61ca29170ea7bdb7d435f26c8f933f1dc3",
        )
        self.assertEqual(
            source_binding_digest(projection),
            "8b2d7072ef88934d06668d75e560cca3ad39ba9fe64031536b4d230895dc62ba",
        )

    def test_cross_clone_volatile_differences_do_not_change_digests(self):
        projection_a = sample_projection_object()
        record_a = {
            "projection_object": projection_a,
            "projection_event_seq": 10,
            "collection_event_seq": 11,
            "collector_binding": {"collector_session_id": "clone-a"},
        }
        record_b = copy.deepcopy(record_a)
        record_b["projection_event_seq"] = 99
        record_b["collection_event_seq"] = 100
        record_b["collector_binding"]["collector_session_id"] = "clone-b"
        self.assertNotEqual(record_a, record_b)
        self.assertEqual(
            semantic_digest(record_a["projection_object"]),
            semantic_digest(record_b["projection_object"]),
        )
        self.assertEqual(
            source_binding_digest(record_a["projection_object"]),
            source_binding_digest(record_b["projection_object"]),
        )

    def test_collector_binding_is_closed_and_exact(self):
        schema = load(COLLECTOR_SCHEMA)
        expected = {
            "collector_id", "collector_session_id", "collector_authority_entry_id",
            "collector_script_ref", "collector_script_sha256", "collected_at",
            "collection_event_seq", "collection_event_handle",
        }
        self.assertFalse(schema["additionalProperties"])
        self.assertFalse(schema["unevaluatedProperties"])
        self.assertEqual(set(schema["required"]), expected)
        self.assertEqual(set(schema["properties"]), expected)


if __name__ == "__main__":
    unittest.main()

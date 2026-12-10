from __future__ import annotations

import copy
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent
BUNDLE = ROOT.parent
OBJECTS = BUNDLE / "objects"
INVENTORY = ROOT / "sidecar_field_projection_inventory.v010.json"
SIDECAR_SCHEMA = ROOT / "sidecar_record.schema.json"
COLLECTOR_SCHEMA = ROOT / "projection_collector_binding.schema.json"
PROJECTION_OBJECT_SCHEMA = ROOT / "projection_object.schema.json"

sys.path.insert(0, str(BUNDLE / "integration"))
import integration_schema_lint as integration_lint  # noqa: E402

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

# Support fields are fully policed alongside gate-backed fields.
SUPPORT_FIELDS = {
    "counts", "command", "cwd", "exit_code", "expected", "observed", "outcomes",
    "write_probe", "measured_deltas", "write_deltas", "before_sentinel",
    "after_sentinel", "production_sentinel_unchanged", "repo_sentinel_unchanged",
    "independent_zero_write", "head_before", "head_after", "worktree_status",
    "dependency_heads", "artifact_hashes", "executor", "reviewer", "session_id",
    "started_at", "finished_at", "tuple_fields", "mount_chain",
    "ancestor_ordered_tuple", "snapshot_mount_id_set", "findings", "raw_bytes",
    "secret", "local_absolute_path", "pid", "temp_dir", "wall_clock_noise",
    "provider_internal_fields",
}
GATE_FIELDS = set(EXPECTED_FIELDS) - SUPPORT_FIELDS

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

SEMANTIC_DOMAIN = b"s1-fin-sidecar-semantic/v010\0"
SOURCE_BINDING_DOMAIN = b"s1-fin-sidecar-source-binding/v010\0"


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def canonical_json_bytes(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def semantic_digest(record: dict) -> str:
    """Bind algorithm/policy identity and the complete projection object."""
    payload = {
        "algorithm_id": record["projection_algorithm_id"],
        "algorithm_version": record["projection_algorithm_version"],
        "policy_id": record["projection_policy_id"],
        "policy_version": record["projection_policy_version"],
        "projection_object": record["projection_object"],
    }
    return hashlib.sha256(SEMANTIC_DOMAIN + canonical_json_bytes(payload)).hexdigest()


def source_binding_digest(record: dict) -> str:
    """Bind source bytes SHA, file identity, snapshot and collector binding."""
    payload = {
        "source_byte_sha256": record["source_byte_sha256"],
        "source_file_identity": record["source_file_identity"],
        "source_snapshot": {
            "handle": record["source_snapshot_handle"],
            "member_id": record["source_snapshot_member_id"],
        },
        "collector_binding": record["collector_binding"],
    }
    return hashlib.sha256(SOURCE_BINDING_DOMAIN + canonical_json_bytes(payload)).hexdigest()


def _matches_type(instance: object, name: str) -> bool:
    if name == "object":
        return isinstance(instance, dict)
    if name == "array":
        return isinstance(instance, list)
    if name == "string":
        return isinstance(instance, str)
    if name == "boolean":
        return isinstance(instance, bool)
    if name == "integer":
        return isinstance(instance, int) and not isinstance(instance, bool)
    if name == "number":
        return isinstance(instance, (int, float)) and not isinstance(instance, bool)
    if name == "null":
        return instance is None
    raise AssertionError(f"unsupported type {name!r}")


def validate(instance: object, schema: object, root: dict) -> bool:
    """Small stdlib-only JSON-Schema subset used to exercise the sidecar schemas."""
    if schema is True:
        return True
    if schema is False:
        return False
    if not isinstance(schema, dict):
        raise AssertionError(f"not a schema: {schema!r}")
    if "$ref" in schema:
        target: object = root
        for token in schema["$ref"][2:].split("/"):
            target = target[token.replace("~1", "/").replace("~0", "~")]  # type: ignore[index]
        return validate(instance, target, root)
    if "const" in schema and instance != schema["const"]:
        return False
    if "enum" in schema and instance not in schema["enum"]:
        return False
    if "type" in schema:
        declared = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_matches_type(instance, name) for name in declared):
            return False
    if "oneOf" in schema:
        if sum(1 for candidate in schema["oneOf"] if validate(instance, candidate, root)) != 1:
            return False
    if "anyOf" in schema:
        if not any(validate(instance, candidate, root) for candidate in schema["anyOf"]):
            return False
    if "allOf" in schema:
        if not all(validate(instance, candidate, root) for candidate in schema["allOf"]):
            return False
    if "not" in schema and validate(instance, schema["not"], root):
        return False
    if isinstance(instance, str) and "minLength" in schema and len(instance) < schema["minLength"]:
        return False
    if isinstance(instance, int) and not isinstance(instance, bool):
        if "minimum" in schema and instance < schema["minimum"]:
            return False
    if isinstance(instance, dict):
        if "minProperties" in schema and len(instance) < schema["minProperties"]:
            return False
        if "maxProperties" in schema and len(instance) > schema["maxProperties"]:
            return False
        if any(key not in instance for key in schema.get("required", [])):
            return False
        properties = schema.get("properties", {})
        for key, value in instance.items():
            if key in properties:
                if not validate(value, properties[key], root):
                    return False
            else:
                additional = schema.get("additionalProperties", True)
                if additional is False:
                    return False
                if isinstance(additional, dict) and not validate(value, additional, root):
                    return False
        if "propertyNames" in schema:
            for key in instance:
                if not validate(key, schema["propertyNames"], root):
                    return False
    if isinstance(instance, list):
        if "minItems" in schema and len(instance) < schema["minItems"]:
            return False
        if "maxItems" in schema and len(instance) > schema["maxItems"]:
            return False
        if schema.get("uniqueItems"):
            encoded = [canonical_json_bytes(item) for item in instance]
            if len(encoded) != len(set(encoded)):
                return False
        prefix_items = schema.get("prefixItems", [])
        for index, item in enumerate(instance):
            if index < len(prefix_items):
                if not validate(item, prefix_items[index], root):
                    return False
            else:
                items = schema.get("items", True)
                if items is False:
                    return False
                if isinstance(items, dict) and not validate(item, items, root):
                    return False
    return True


def sample_projection_object() -> dict:
    return {
        "projection_id": "projection-001",
        "source_bindings": [{
            "source_schema_id": "s1-fin-gate/v009",
            "source_object_type": "sidecar_record",
            "source_field_path": "sidecar_authority",
            "source_binding_ref": (
                "addendum010:55ac1d8729264470f13fed9c041a4049184d43c55790a48d72065080e64f0ba7:section5"
            ),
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


def sample_record() -> dict:
    return {
        "schema_id": "s1-fin-governance-sidecar",
        "schema_version": "v010",
        "sidecar_id": "sidecar-001",
        "projection_id": "projection-001",
        "projection_algorithm_id": "s1-fin-sidecar-semantic",
        "projection_algorithm_version": "v010",
        "projection_policy_id": "s1-fin-sidecar-projection",
        "projection_policy_version": "v010",
        "sidecar_role": "READ_ONLY_PROJECTION",
        "sidecar_authority": False,
        "sidecar_fallback_allowed": False,
        "source_authority_ref": "authority-entry-001",
        "projection_status": "VALID",
        "projection_event_seq": 10,
        "projection_event_handle": "projection-event-001",
        "source_byte_sha256": "b" * 64,
        "source_file_identity": {
            "device_id": "device-001",
            "inode": 1001,
            "mode": 33188,
            "size_bytes": 4096,
            "mtime_ns": 1_000_000_000,
            "ctime_ns": 2_000_000_000,
            "nlink": 1,
        },
        "source_snapshot_handle": "snapshot-001",
        "source_snapshot_member_id": "member-001",
        "source_canonical_path": "clone-a/gate-record.json",
        "collector_binding": {
            "collector_id": "collector-001",
            "collector_session_id": "session-a",
            "collector_authority_entry_id": "collector-authority-001",
            "collector_script_ref": "collect_sidecar.py",
            "collector_script_sha256": "c" * 64,
            "collected_at": "2026-12-06T00:00:00Z",
            "collection_event_seq": 11,
            "collection_event_handle": "collection-event-001",
        },
        "collected_at": "2026-12-06T00:00:00Z",
        "collection_event_seq": 11,
        "collection_event_handle": "collection-event-001",
        "projection_object": sample_projection_object(),
        "semantic_digest": "",
        "source_binding_sha256": "",
    }


def materialize_clone(root: Path, record: dict) -> dict:
    """Write one independent on-disk copy (an equivalent clone) and read it back."""
    root.mkdir(parents=True, exist_ok=True)
    for name in ("projection_object.schema.json", "sidecar_record.schema.json"):
        (root / name).write_bytes((ROOT / name).read_bytes())
    (root / "record.json").write_text(
        json.dumps(record, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    return json.loads((root / "record.json").read_text(encoding="utf-8"))


class SidecarProjectionInventoryV010Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inventory = load(INVENTORY)
        cls.fields = cls.inventory["fields"]
        cls.non_gate_fields = cls.inventory["non_gate_support_fields"]
        cls.resolved_items = {item["item"]: item for item in cls.inventory["resolved_items"]}
        cls.by_name = {item["source_field_path"]: item for item in cls.fields}
        cls.object_schemas = {}
        for path in sorted(OBJECTS.glob("*.schema.json")):
            schema = load(path)
            cls.object_schemas[schema["title"]] = schema

    def test_inventory_accounts_for_every_required_field(self):
        self.assertEqual(set(EXPECTED_FIELDS), integration_lint.SIDECAR_REQUIRED_FIELDS)
        self.assertEqual(self.inventory["field_count"], len(self.fields))
        self.assertEqual(self.inventory["active_field_count"], len(self.fields))
        self.assertEqual(self.inventory["blocked_field_count"], 0)
        self.assertEqual(self.inventory["blocked_fields"], [])
        self.assertEqual(self.non_gate_fields, [])
        self.assertEqual(self.inventory["non_gate_support_field_count"], 0)
        self.assertEqual(len(self.fields), len(EXPECTED_FIELDS))
        self.assertEqual(set(self.by_name), set(EXPECTED_FIELDS))

    def test_every_field_has_exact_policy_columns(self):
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
            self.assertFalse(self.by_name[name]["digest_participation"], name)
        for item in self.fields:
            if item["safety_class"] == "VOLATILE":
                self.assertFalse(item["digest_participation"], item["source_field_path"])

    def test_raw_content_fields_are_excluded_and_never_digested(self):
        raw = [item for item in self.fields if item["safety_class"] == "RAW_CONTENT"]
        self.assertTrue(raw)
        for item in raw:
            self.assertEqual(item["projection_action"], "EXCLUDE", item["source_field_path"])
            self.assertTrue(item["exclude_allowed"], item["source_field_path"])
            self.assertFalse(item["digest_participation"], item["source_field_path"])
            self.assertFalse(item["required"], item["source_field_path"])

    def test_raw_fd_and_mount_containers_are_not_excluded(self):
        for name in (
            "dirfd_chain",
            "openat_result",
            "mount_chain",
            "ancestor_ordered_tuple",
            "snapshot_mount_id_set",
        ):
            item = self.by_name[name]
            self.assertIn(item["projection_action"], {"KEEP", "NORMALIZE"}, name)
            self.assertFalse(item["exclude_allowed"], name)
            self.assertFalse(item["digest_participation"], name)

    def test_excluded_fields_have_no_target(self):
        for item in self.fields:
            if item["projection_action"] == "EXCLUDE":
                self.assertEqual(item["target_field_path"], "")
                self.assertEqual(item["target_type"], "null")
                self.assertTrue(item["exclude_allowed"])
            else:
                self.assertNotEqual(item["target_field_path"], "")
                self.assertNotEqual(item["target_type"], "null")
                self.assertFalse(item["exclude_allowed"])

    def test_gate_backed_fields_match_the_80_real_schemas(self):
        self.assertEqual(len(self.object_schemas), 80)
        for name in sorted(GATE_FIELDS):
            item = self.by_name[name]
            with self.subTest(field=name):
                self.assertEqual(item["source_schema_id"], "s1-fin-gate/v009")
                self.assertIn(item["source_object_type"], self.object_schemas)
                schema = self.object_schemas[item["source_object_type"]]
                self.assertIn(name, schema["properties"])

    def test_support_fields_are_fully_policed(self):
        for name in sorted(SUPPORT_FIELDS):
            item = self.by_name[name]
            with self.subTest(field=name):
                self.assertEqual(set(item), POLICY_KEYS)
                self.assertEqual(item["source_schema_id"], "s1-fin-gate/v009")
                self.assertTrue(item["source_object_type"])
                self.assertTrue(item["source_binding_ref"])
                self.assertTrue(item["source_snapshot_handle"])
                self.assertTrue(item["source_file_identity"])
                for retired in ("status", "support_class", "reason", "original_object_type"):
                    self.assertNotIn(retired, item)
                if item["projection_action"] != "EXCLUDE":
                    self.assertNotIn("placeholder", item["target_field_path"].lower())

    def test_resolved_items_cover_the_final_red_set(self):
        self.assertEqual(
            set(self.resolved_items),
            {
                "boolean_normalization",
                "semantic_digest_recompute",
                "source_binding_digest_recompute",
                "cross_clone_digest_test",
                "placeholder_field_cleanup",
            },
        )
        for item in self.resolved_items.values():
            self.assertEqual(item["status"], "RESOLVED", item["item"])
            self.assertTrue(item["resolution"])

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
        algorithms = schema["x-digest-algorithms"]
        self.assertIn("s1-fin-sidecar-semantic/v010", algorithms["semantic_digest"])
        self.assertIn("projection_object", algorithms["semantic_digest"])
        self.assertIn("s1-fin-sidecar-source-binding/v010", algorithms["source_binding_sha256"])
        for binding in ("source_byte_sha256", "source_file_identity", "source_snapshot", "collector_binding"):
            self.assertIn(binding, algorithms["source_binding_sha256"])

    def test_projection_object_schema_is_closed_and_consistent(self):
        schema = load(PROJECTION_OBJECT_SCHEMA)
        self.assertEqual(schema["$id"], "urn:sihankor:s1-fin-sidecar-projection-object/v010")
        self.assertFalse(schema["additionalProperties"])
        self.assertFalse(schema["unevaluatedProperties"])
        self.assertEqual(set(schema["required"]), PROJECTION_OBJECT_KEYS)
        self.assertEqual(set(schema["properties"]), PROJECTION_OBJECT_KEYS)
        source_binding = schema["properties"]["source_bindings"]["items"]
        self.assertEqual(
            source_binding["properties"]["source_schema_id"]["const"],
            "s1-fin-gate/v009",
        )

    def test_normalized_value_supports_every_json_kind(self):
        schema = load(PROJECTION_OBJECT_SCHEMA)
        normalized = schema["properties"]["normalized_fields"]["items"]["properties"]["normalized_value"]
        branches = normalized["oneOf"]
        self.assertEqual(
            {branch.get("type") for branch in branches},
            {"string", "boolean", "integer", "object", "array", "null"},
        )
        object_branch = next(branch for branch in branches if branch.get("type") == "object")
        self.assertFalse(object_branch["additionalProperties"])
        self.assertFalse(object_branch["unevaluatedProperties"])
        self.assertGreaterEqual(object_branch["minProperties"], 1)
        array_branch = next(branch for branch in branches if branch.get("type") == "array")
        self.assertEqual(array_branch["minItems"], 0)
        self.assertEqual(array_branch["maxItems"], 256)
        self.assertTrue(array_branch["uniqueItems"])
        accepted = ["text", True, False, 7, {"value": "canonical"}, [1, "a"], [], None]
        rejected = [
            {}, {"other": 1}, {"value": {}}, 1.5, [{}],
            {"value": None, "extra": 1}, [1, 1], list(range(257)),
        ]
        for value in accepted:
            with self.subTest(accepted=value):
                self.assertTrue(validate(value, normalized, schema))
        for value in rejected:
            with self.subTest(rejected=value):
                self.assertFalse(validate(value, normalized, schema))

    def test_objects_47_uses_local_projection_object_and_matches_owner(self):
        projection_owner = load(PROJECTION_OBJECT_SCHEMA)
        owner = load(SIDECAR_SCHEMA)
        bundle_copy = load(OBJECTS / "47-sidecar-record.schema.json")
        self.assertEqual(
            bundle_copy["properties"]["projection_object"],
            {"$ref": "#/$defs/projection_object"},
        )
        metadata = {"$schema", "$id", "title", "description", "x-discriminator", "x-source"}
        projection_core = {
            key: value for key, value in projection_owner.items() if key not in metadata
        }
        self.assertEqual(bundle_copy["$defs"]["projection_object"], projection_core)
        owner_core = copy.deepcopy(owner)
        bundle_core = copy.deepcopy(bundle_copy)
        for core in (owner_core, bundle_core):
            for key in metadata:
                core.pop(key, None)
        owner_core["properties"]["projection_object"] = {"$ref": "#/$defs/projection_object"}
        bundle_core["properties"]["projection_object"] = {"$ref": "#/$defs/projection_object"}
        bundle_core["$defs"].pop("projection_object")
        self.assertEqual(bundle_core, owner_core)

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

    def test_sample_record_validates_against_sidecar_record_schema(self):
        schema = load(SIDECAR_SCHEMA)
        resolved = copy.deepcopy(schema)
        resolved["properties"]["projection_object"] = load(PROJECTION_OBJECT_SCHEMA)
        record = sample_record()
        record["semantic_digest"] = semantic_digest(record)
        record["source_binding_sha256"] = source_binding_digest(record)
        self.assertTrue(validate(record, resolved, resolved))
        invalid = copy.deepcopy(record)
        invalid["sidecar_authority"] = True
        self.assertFalse(validate(invalid, resolved, resolved))
        invalid = copy.deepcopy(record)
        invalid["projection_object"]["normalized_fields"][0]["normalized_value"] = {}
        self.assertFalse(validate(invalid, resolved, resolved))

    def test_digest_known_vectors(self):
        record = sample_record()
        self.assertEqual(
            semantic_digest(record),
            "531e44518bdf89c3b1df4395aff7591c6ffd08332e4124e4c5d6bdcc54ad7cab",
        )
        self.assertEqual(
            source_binding_digest(record),
            "6a4eeac5b93ec1d94ce6067717742310ed2087a7abeaeb2856e9456aaf4a8149",
        )

    def test_semantic_digest_binds_algorithm_policy_and_complete_projection_object(self):
        baseline_record = sample_record()
        baseline = semantic_digest(baseline_record)
        mutations = {
            "projection_algorithm_id": lambda record: record.__setitem__("projection_algorithm_id", "s1-fin-sidecar-semantic-alt"),
            "projection_algorithm_version": lambda record: record.__setitem__("projection_algorithm_version", "v011"),
            "projection_policy_id": lambda record: record.__setitem__("projection_policy_id", "s1-fin-sidecar-projection-alt"),
            "projection_policy_version": lambda record: record.__setitem__("projection_policy_version", "v011"),
            "projection_object.projection_id": lambda record: record["projection_object"].__setitem__("projection_id", "projection-002"),
            "projection_object.source_bindings": lambda record: record["projection_object"]["source_bindings"][0].__setitem__("source_field_path", "other"),
            "projection_object.normalized_fields": lambda record: record["projection_object"]["normalized_fields"][0].__setitem__("normalized_value", True),
            "projection_object.semantic_digest_inputs": lambda record: record["projection_object"]["semantic_digest_inputs"][0].__setitem__("value_handle", "bool:true"),
            "projection_object.digest_participation_policy": lambda record: record["projection_object"]["digest_participation_policy"]["excluded_digest_fields"].append("extra"),
        }
        for label, mutate in mutations.items():
            with self.subTest(binding=label):
                record = copy.deepcopy(baseline_record)
                mutate(record)
                self.assertNotEqual(semantic_digest(record), baseline)

    def test_source_binding_digest_binds_bytes_identity_snapshot_and_collector(self):
        baseline_record = sample_record()
        baseline = source_binding_digest(baseline_record)
        mutations = {
            "source_byte_sha256": lambda record: record.__setitem__("source_byte_sha256", "d" * 64),
            "source_file_identity.inode": lambda record: record["source_file_identity"].__setitem__("inode", 2002),
            "source_file_identity.ctime_ns": lambda record: record["source_file_identity"].__setitem__("ctime_ns", 3_000_000_000),
            "source_snapshot_handle": lambda record: record.__setitem__("source_snapshot_handle", "snapshot-002"),
            "source_snapshot_member_id": lambda record: record.__setitem__("source_snapshot_member_id", "member-002"),
            "collector_binding.collector_session_id": lambda record: record["collector_binding"].__setitem__("collector_session_id", "session-b"),
            "collector_binding.collection_event_handle": lambda record: record["collector_binding"].__setitem__("collection_event_handle", "collection-event-002"),
        }
        for label, mutate in mutations.items():
            with self.subTest(binding=label):
                record = copy.deepcopy(baseline_record)
                mutate(record)
                self.assertNotEqual(source_binding_digest(record), baseline)
        unchanged = copy.deepcopy(baseline_record)
        unchanged["projection_object"]["projection_id"] = "projection-002"
        unchanged["projection_event_seq"] = 99
        unchanged["source_canonical_path"] = "clone-b/gate-record.json"
        self.assertEqual(source_binding_digest(unchanged), baseline)

    def test_digests_ignore_record_level_clone_local_fields(self):
        baseline_record = sample_record()
        baseline = (semantic_digest(baseline_record), source_binding_digest(baseline_record))
        record = copy.deepcopy(baseline_record)
        record["projection_event_seq"] += 1
        record["collection_event_seq"] += 1
        record["projection_event_handle"] = "projection-event-002"
        record["collection_event_handle"] = "collection-event-002"
        record["collected_at"] = "2026-12-06T01:00:00Z"
        record["source_canonical_path"] = "clone-b/gate-record.json"
        self.assertEqual((semantic_digest(record), source_binding_digest(record)), baseline)

    def test_cross_clone_with_independent_on_disk_copies(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)

            clone_a = materialize_clone(base / "clone-a", sample_record())
            record_b = sample_record()
            record_b["source_canonical_path"] = "clone-b/gate-record.json"
            record_b["source_file_identity"]["inode"] += 1
            record_b["source_file_identity"]["ctime_ns"] += 1
            record_b["collector_binding"]["collector_session_id"] = "session-b"
            record_b["collector_binding"]["collected_at"] = "2026-12-06T01:00:00Z"
            record_b["projection_event_seq"] = 99
            record_b["collection_event_seq"] = 100
            clone_b = materialize_clone(base / "clone-b", record_b)

            self.assertIsNot(clone_a, clone_b)
            self.assertNotEqual(clone_a, clone_b)
            self.assertNotEqual(clone_a["source_file_identity"], clone_b["source_file_identity"])
            self.assertNotEqual(clone_a["collector_binding"], clone_b["collector_binding"])
            self.assertEqual(semantic_digest(clone_a), semantic_digest(clone_b))
            self.assertNotEqual(source_binding_digest(clone_a), source_binding_digest(clone_b))

            record_c = sample_record()
            record_d = sample_record()
            record_d["source_canonical_path"] = "clone-d/gate-record.json"
            record_d["projection_event_seq"] += 5
            record_d["collection_event_seq"] += 5
            record_d["projection_event_handle"] = "projection-event-002"
            clone_c = materialize_clone(base / "clone-c", record_c)
            clone_d = materialize_clone(base / "clone-d", record_d)
            self.assertNotEqual(clone_c, clone_d)
            self.assertEqual(semantic_digest(clone_c), semantic_digest(clone_d))
            self.assertEqual(source_binding_digest(clone_c), source_binding_digest(clone_d))


if __name__ == "__main__":
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EXPECTED_IDS = (
    "API-03",
    "API-04",
    "PAGE-08",
    "PROV-08",
    "CRY-01",
    "CRY-02",
    "CRY-03",
    "CRY-04",
    "CRY-05",
    "CRY-06",
    "REG-02",
)
COMMON_KEYS = {"record_id", "status", "source_ref", "summary"}
SUMMARY_KEYS = {"expected", "observed", "before_sentinel", "after_sentinel"}
MAPPING_KEYS = {
    "mapping_id",
    "b1_id",
    "b1_record_id",
    "active_summary_record_id",
    "source_sidecar_ref",
    "mapping_status",
    "effective_seq",
    "authority_ref",
}
FORBIDDEN_GOVERNANCE_FIELDS = {
    "validator_snapshot_handle",
    "custody_snapshot_handle",
    "snapshot_handle",
    "registry_binding_handle",
    "receipt",
    "receipt_id",
    "freeze_handle",
    "governance_sha256",
    "governance_log_id",
    "sidecar_ref",
    "source_sidecar_ref",
    "authority_ref",
    "effective_seq",
    "operation_id",
    "custody_member_set_handle",
    "validator_member_set_handle",
    "freeze_root_tuple_set_handle",
    "mount_chain",
    "message_id",
    "hardlink_registry_ref",
}


def load_schema(path):
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def schema_paths():
    return sorted(ROOT.glob("*.schema.json"))


def walk(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk(child)


def property_names(schema):
    names = set()
    for node in walk(schema):
        properties = node.get("properties")
        if isinstance(properties, dict):
            names.update(properties)
    return names


def resolve_local_pointer(document, pointer):
    if pointer == "#":
        return document
    if not pointer.startswith("#/"):
        raise AssertionError(f"not a local JSON pointer: {pointer}")
    current = document
    for raw_part in pointer[2:].split("/"):
        part = raw_part.replace("~1", "/").replace("~0", "~")
        current = current[part]
    return current


class B1SchemaBundleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.docs = {path.name: load_schema(path) for path in schema_paths()}
        cls.summary = cls.docs["b1_summary.schema.json"]
        cls.mapping = cls.docs["b1_id_mapping.schema.json"]

    def test_schema_files_parse_and_have_unique_ids(self):
        self.assertGreaterEqual(len(self.docs), 17)
        ids = []
        for name, schema in self.docs.items():
            with self.subTest(schema=name):
                self.assertEqual(schema.get("$schema"), "https://json-schema.org/draft/2020-12/schema")
                self.assertIsInstance(schema.get("$id"), str)
                ids.append(schema["$id"])
        self.assertEqual(len(ids), len(set(ids)))

    def test_all_relative_references_resolve(self):
        for name, schema in self.docs.items():
            for node in walk(schema):
                ref = node.get("$ref")
                if not isinstance(ref, str):
                    continue
                with self.subTest(schema=name, ref=ref):
                    if ref.startswith("#"):
                        resolve_local_pointer(schema, ref)
                    else:
                        self.assertFalse(ref.startswith("http"))
                        self.assertTrue((ROOT / ref).is_file(), ref)

    def test_nested_open_object_count_is_zero(self):
        open_objects = []
        for name, schema in self.docs.items():
            for node in walk(schema):
                if node.get("type") != "object":
                    continue
                additional = node.get("additionalProperties")
                property_names = node.get("propertyNames")
                closed_map = (
                    isinstance(additional, dict)
                    and isinstance(property_names, dict)
                    and property_names.get("type") == "string"
                    and property_names.get("minLength", 0) >= 1
                )
                if additional is not False and not closed_map:
                    open_objects.append((name, node))
                if node.get("unevaluatedProperties") is not False:
                    open_objects.append((name, node))
        self.assertEqual(open_objects, [])

    def test_summary_identity_and_exact_record_id_set(self):
        self.assertEqual(self.summary.get("$id"), "urn:sihankor:v04-b1-aggregate-summary-v4")
        self.assertEqual(self.summary.get("schema_id"), "urn:sihankor:v04-b1-aggregate-summary-v4")
        self.assertEqual(self.summary.get("version"), "ccr-v04-b1-aggregate-summary/v4")
        self.assertEqual(self.summary["properties"]["schema_version"]["const"], "ccr-v04-b1-aggregate-summary/v4")
        self.assertEqual(set(self.summary["$defs"]), set(EXPECTED_IDS) | {"summary"})
        self.assertEqual(set(self.summary["properties"]["records"]["properties"]), set(EXPECTED_IDS))
        self.assertEqual(set(self.summary["properties"]["records"]["required"]), set(EXPECTED_IDS))

    def test_record_schemas_are_closed_and_exact(self):
        expected_files = {f"record.{record_id}.schema.json" for record_id in EXPECTED_IDS}
        self.assertEqual({name for name in self.docs if name.startswith("record.")}, expected_files)
        for record_id in EXPECTED_IDS:
            with self.subTest(record_id=record_id):
                record = self.docs[f"record.{record_id}.schema.json"]
                self.assertEqual(record.get("additionalProperties"), False)
                self.assertEqual(set(record.get("required", [])), COMMON_KEYS)
                self.assertEqual(set(record.get("properties", {})), COMMON_KEYS)
                self.assertEqual(record["properties"]["record_id"]["const"], record_id)
                summary = record["$defs"]["summary"]
                self.assertEqual(summary.get("additionalProperties"), False)
                self.assertEqual(set(summary.get("required", [])), SUMMARY_KEYS)
                self.assertEqual(set(summary.get("properties", {})), SUMMARY_KEYS)
                aggregate_def = self.summary["$defs"][record_id]
                self.assertEqual(aggregate_def.get("additionalProperties"), False)
                self.assertEqual(set(aggregate_def.get("required", [])), COMMON_KEYS)
                self.assertEqual(set(aggregate_def.get("properties", {})), COMMON_KEYS)
                self.assertEqual(aggregate_def["properties"]["record_id"]["const"], record_id)

    def test_nested_payloads_are_closed_and_exact(self):
        expected = self.docs["b1_expected.schema.json"]
        observed = self.docs["b1_observed.schema.json"]
        self.assertEqual(set(expected["properties"]), {"outcomes", "writes"})
        self.assertEqual(set(expected["required"]), {"outcomes", "writes"})
        self.assertEqual(set(observed["properties"]), {"outcomes"})
        self.assertEqual(set(observed["required"]), {"outcomes"})
        for name in ("b1_before_sentinel.schema.json", "b1_after_sentinel.schema.json"):
            sentinel = self.docs[name]
            variants = sentinel["oneOf"]
            self.assertEqual(len(variants), 2)
            variant_keys = []
            for variant in variants:
                resolved = resolve_local_pointer(sentinel, variant["$ref"])
                self.assertEqual(resolved.get("additionalProperties"), False)
                variant_keys.append(set(resolved.get("required", [])))
            self.assertIn({"files", "manifest_sha256", "production_sentinel", "repositories"}, variant_keys)
            self.assertIn({"control_artifacts", "production_sentinel", "protected", "repositories"}, variant_keys)

    def test_b1_governance_field_leakage_is_zero(self):
        leakage = []
        for name, schema in self.docs.items():
            if name == "b1_id_mapping.schema.json":
                continue
            leaked = property_names(schema) & FORBIDDEN_GOVERNANCE_FIELDS
            if leaked:
                leakage.append((name, sorted(leaked)))
        self.assertEqual(leakage, [])

    def test_mapping_exact_keys_and_one_to_one_fixture(self):
        self.assertEqual(self.mapping.get("additionalProperties"), False)
        self.assertEqual(set(self.mapping.get("required", [])), MAPPING_KEYS)
        self.assertEqual(set(self.mapping.get("properties", {})), MAPPING_KEYS)
        self.assertEqual(self.mapping["properties"]["mapping_status"]["const"], "ACTIVE")
        expected_enum = list(EXPECTED_IDS)
        for field in ("b1_id", "b1_record_id", "active_summary_record_id"):
            enum = resolve_local_pointer(self.mapping, self.mapping["properties"][field]["$ref"])["enum"]
            self.assertEqual(enum, expected_enum)
        mapping_paths = sorted((ROOT / "mappings").glob("map.*.json"))
        self.assertEqual(
            {path.name for path in mapping_paths},
            {f"map.{record_id}.json" for record_id in EXPECTED_IDS},
        )
        mappings = [json.loads(path.read_text(encoding="utf-8")) for path in mapping_paths]
        self.assertEqual(len(mappings), 11)
        self.assertEqual(len({item["b1_id"] for item in mappings}), 11)
        self.assertEqual(len({item["b1_record_id"] for item in mappings}), 11)
        self.assertEqual(len({item["active_summary_record_id"] for item in mappings}), 11)
        self.assertEqual({item["effective_seq"] for item in mappings}, set(range(1, 12)))
        for item in mappings:
            self.assertEqual(item["b1_id"], item["b1_record_id"])
            self.assertEqual(item["b1_id"], item["active_summary_record_id"])
            self.assertEqual(item["mapping_id"], f"map-{item['b1_id']}")
            self.assertEqual(item["source_sidecar_ref"], f"sidecar-{item['b1_id']}")
            self.assertEqual(item["mapping_status"], "ACTIVE")
            self.assertEqual(item["authority_ref"], "addendum-010")
            self.assertEqual(set(item), MAPPING_KEYS)

    def test_sentinel_maps_replace_pattern_properties(self):
        for name in ("b1_before_sentinel.schema.json", "b1_after_sentinel.schema.json"):
            sentinel = self.docs[name]
            for node in walk(sentinel):
                self.assertNotIn("patternProperties", node)
            for map_name, ref in (
                ("sha256_map", "#/$defs/sha256"),
                ("repository_map", "#/$defs/repository"),
            ):
                map_schema = sentinel["$defs"][map_name]
                self.assertEqual(map_schema["type"], "object")
                self.assertEqual(map_schema["additionalProperties"], {"$ref": ref})
                self.assertEqual(map_schema["propertyNames"], {"type": "string", "minLength": 1})
                self.assertEqual(map_schema["unevaluatedProperties"], False)

    def test_array_bounds_and_uniqueness(self):
        for name, outcome_def in (
            ("b1_expected.schema.json", "expected_outcome"),
            ("b1_observed.schema.json", "observed_outcome"),
        ):
            outcomes = self.docs[name]["properties"]["outcomes"]
            self.assertEqual(outcomes["minItems"], 1)
            self.assertEqual(outcomes["maxItems"], 27)
            self.assertEqual(outcomes["uniqueItems"], True)
            schemas = self.docs[name]["$defs"][outcome_def]["properties"]["schemas"]
            self.assertEqual(schemas["minItems"], 1)
            self.assertEqual(schemas["maxItems"], 80)
            self.assertEqual(schemas["uniqueItems"], True)
        for name in ("b1_before_sentinel.schema.json", "b1_after_sentinel.schema.json"):
            outer = self.docs[name]["$defs"]["manifest_sentinel"]["properties"]["production_sentinel"]
            self.assertEqual(outer["minItems"], 1)
            self.assertEqual(outer["maxItems"], 31)
            self.assertEqual(outer["uniqueItems"], True)
            inner = outer["items"]
            self.assertEqual(inner["minItems"], 2)
            self.assertEqual(inner["maxItems"], 2)
            self.assertEqual(inner["uniqueItems"], True)

    def test_b1_mapping_schema_is_unified_with_object57(self):
        object_schema = json.loads(
            (ROOT.parent / "objects" / "57-b1-id-mapping.schema.json").read_text(encoding="utf-8")
        )
        self.assertEqual(set(object_schema["required"]), MAPPING_KEYS)
        self.assertEqual(set(object_schema["properties"]), MAPPING_KEYS)
        self.assertEqual(set(self.mapping["required"]), MAPPING_KEYS)
        self.assertEqual(set(self.mapping["properties"]), MAPPING_KEYS)
        for field in ("b1_id", "b1_record_id", "active_summary_record_id"):
            b1_property = resolve_local_pointer(self.mapping, self.mapping["properties"][field]["$ref"])
            object_property = object_schema["properties"][field]
            self.assertEqual(b1_property["type"], "string")
            self.assertEqual(object_property["type"], "string")
            self.assertEqual(b1_property["enum"], list(EXPECTED_IDS))
            self.assertEqual(object_property["enum"], list(EXPECTED_IDS))
        self.assertEqual(self.mapping["properties"]["mapping_status"]["type"], "string")
        self.assertEqual(object_schema["properties"]["mapping_status"]["type"], "string")
        self.assertEqual(self.mapping["properties"]["mapping_status"]["const"], "ACTIVE")
        self.assertEqual(object_schema["properties"]["mapping_status"]["const"], "ACTIVE")


if __name__ == "__main__":
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

import json
import unittest
from collections import defaultdict
from pathlib import Path


HERE = Path(__file__).resolve().parent
MAPPING_PATH = HERE / "v007_to_v009_mapping_inventory.json"
RFD_PATH = HERE / "snapshot_rfd_matrix.json"
SOURCE_SHA256 = "55ac1d8729264470f13fed9c041a4049184d43c55790a48d72065080e64f0ba7"

EXPECTED_OBJECT_TYPES = [
    "gate_record", "row", "row_evidence_binding", "evidence_set", "gate_receipt_set",
    "receipt_envelope", "row_review_payload", "row_validation_payload", "gate_review_payload",
    "gate_validation_payload", "na_acceptance_payload", "na_record", "review_artifact",
    "review_entry", "primary_external_binding", "external_binding", "registry_root",
    "registry_root_envelope", "validator_root", "evidence_registry_entry", "evidence_alias",
    "assertion_catalog_entry", "predicate_registry_entry", "validator_registry_entry",
    "authority_registry_entry", "authority_resolution", "external_grant", "clock_policy",
    "bootstrap_identity", "bootstrap_allowlist", "ruleset_manifest", "r25_attestation",
    "r25_event_record", "pre_reread_head_check", "reread_record", "freeze_record",
    "sentinel_field_map", "custody_snapshot", "validator_snapshot", "dual_snapshot_binding",
    "directory_fd_identity", "dirfd_chain_element", "mount_chain", "mount_transition_event",
    "cross_plane_message", "sidecar_projection", "sidecar_record", "schema_lint_receipt",
    "final_gate_record", "w10_w11_mapping", "tuple_schema_registry",
    "schema_supersession_record", "freeze_root_baseline", "closed_object_inventory",
    "sidecar_projection_record", "b1_summary_record", "b1_id_mapping",
    "custody_inventory_member", "supplement_record", "ancestor_ordered_tuple",
    "recovery_record", "typed_tuple", "governance_target_binding", "schema_bundle",
    "snapshot_binding", "review_ref", "row_review_receipt", "row_validation_receipt",
    "gate_review_receipt", "gate_validation_receipt", "na_receipt", "supersession_edge",
    "conflict_record", "sidecar_field_projection", "b1_record_common", "supplement_graph",
    "opaque_handle", "custody_support_edge", "projection_collector_binding",
    "b1_nested_payload",
]

MAPPING_KEYS = {
    "old_schema_id",
    "old_object_type",
    "old_field_path",
    "new_schema_id",
    "new_object_type",
    "new_field_path",
    "mapping_action",
    "mapping_rule_id",
}

KNOWN_CHANGED_FIELDS = {
    "snapshot_handle",
    "custody_snapshot_handle",
    "validator_snapshot_handle",
    "dual_snapshot_binding_handle",
    "authority_registry_root_handle",
    "validator_registry_root_handle",
    "evidence_registry_root_handle",
    "ruleset_registry_root_handle",
    "registry_root_envelope",
    "na_receipt_id",
    "receipt_id",
    "review_supports_row_ids",
    "supports_row_ids",
    "registry_id",
    "registry_sequence",
    "registry_root_handle",
    "freeze_event_handle",
    "freeze_handle",
    "content_handle",
    "gate_receipt_set_content_handle",
    "gate_snapshot_handle",
}

EXPECTED_RFD_OBJECTS = [
    "custody_snapshot",
    "validator_snapshot",
    "dual_snapshot_binding",
    "receipt_envelope",
    "gate_receipt_set",
    "freeze_record",
    "r25_attestation",
    "pre_reread_head_check",
    "reread_record",
    "cross_plane_message",
    "sidecar_projection_record",
    "supplement_record",
    "b1_summary_record",
]

EXPECTED_RFD_ROWS = {
    "custody_snapshot_handle": ["R", "F", "R", "R", "R", "R", "R", "R", "R", "R", "R", "R", "R"],
    "validator_snapshot_handle": ["R", "R", "R", "R", "R", "R", "R", "R", "R", "R", "R", "R", "R"],
    "dual_snapshot_binding_handle": ["R", "F", "R", "R", "R", "R", "R", "R", "R", "R", "R", "R", "R"],
    "registry_root_envelope": ["R", "F", "F", "R", "R", "R", "R", "R", "R", "F", "R", "R", "F"],
    "registry_binding_handle": ["R", "F", "F", "F", "F", "D", "F", "F", "F", "F", "R", "R", "F"],
    "ruleset_handle": ["R", "R", "D", "D", "R", "R", "R", "R", "R", "R", "R", "R", "F"],
    "receipt 对象": ["R", "F", "F", "R", "R", "D", "F", "F", "F", "F", "R", "R", "F"],
    "gate_receipt_set_handle": ["R", "F", "F", "R", "R", "R", "F", "F", "F", "F", "R", "R", "F"],
    "freeze_handle": ["R", "F", "F", "F", "F", "R", "F", "F", "F", "F", "R", "R", "F"],
    "governance_sha256": ["R", "F", "F", "R", "R", "R", "R", "R", "R", "F", "R", "R", "F"],
}


def load_json(path):
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


class MappingInventoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inventory = load_json(MAPPING_PATH)
        cls.mappings = cls.inventory["mappings"]

    def test_source_binding_and_action_closed_set(self):
        self.assertEqual(self.inventory["source_addendum_sha256"], SOURCE_SHA256)
        self.assertEqual(self.inventory["schema_bundle_version"], "v009")
        self.assertEqual(
            set(self.inventory["mapping_action_enum"]),
            {"RENAME", "SPLIT", "DELETE", "KEEP", "DERIVE"},
        )
        for mapping in self.mappings:
            self.assertIn(mapping["mapping_action"], self.inventory["mapping_action_enum"])

    def test_all_80_objects_have_baseline_keep_mapping(self):
        self.assertEqual(len(self.inventory["object_types"]), 80)
        self.assertEqual(len(set(self.inventory["object_types"])), 80)
        self.assertEqual(set(self.inventory["object_types"]), set(EXPECTED_OBJECT_TYPES))
        baseline = {
            mapping["old_object_type"]
            for mapping in self.mappings
            if mapping["old_field_path"] == "$" and mapping["mapping_action"] == "KEEP"
        }
        self.assertEqual(baseline, set(EXPECTED_OBJECT_TYPES))

    def test_required_keys_known_fields_and_no_duplicates(self):
        seen = set()
        for mapping in self.mappings:
            self.assertEqual(set(mapping), MAPPING_KEYS)
            self.assertEqual(mapping["old_schema_id"], "s1-fin-gate/v007")
            self.assertEqual(mapping["new_schema_id"], "s1-fin-gate/v009")
            self.assertIn(mapping["old_object_type"], EXPECTED_OBJECT_TYPES)
            self.assertIn(mapping["new_object_type"], EXPECTED_OBJECT_TYPES)
            self.assertTrue(mapping["mapping_rule_id"])
            if mapping["old_field_path"] != "$":
                self.assertIn(mapping["old_field_path"], KNOWN_CHANGED_FIELDS)
            if mapping["mapping_action"] == "DELETE":
                self.assertIsNone(mapping["new_field_path"])
            else:
                self.assertIsInstance(mapping["new_field_path"], str)
                self.assertTrue(mapping["new_field_path"])
                if mapping["new_field_path"] != "$":
                    self.assertIn(mapping["new_field_path"], KNOWN_CHANGED_FIELDS)
            identity = tuple(mapping[key] for key in sorted(MAPPING_KEYS))
            self.assertNotIn(identity, seen)
            seen.add(identity)

    def test_rule_conflicts_are_zero(self):
        by_rule = defaultdict(list)
        for mapping in self.mappings:
            by_rule[mapping["mapping_rule_id"]].append(mapping)
        for rule_id, entries in by_rule.items():
            first = entries[0]
            for entry in entries[1:]:
                self.assertEqual(entry["old_schema_id"], first["old_schema_id"], rule_id)
                self.assertEqual(entry["old_object_type"], first["old_object_type"], rule_id)
                self.assertEqual(entry["old_field_path"], first["old_field_path"], rule_id)
                self.assertEqual(entry["mapping_action"], first["mapping_action"], rule_id)
            if first["mapping_action"] == "SPLIT":
                self.assertGreater(len(entries), 1, rule_id)
            else:
                self.assertEqual(len(entries), 1, rule_id)

        by_old_field = defaultdict(list)
        for mapping in self.mappings:
            if mapping["old_field_path"] != "$":
                by_old_field[(mapping["old_object_type"], mapping["old_field_path"])].append(mapping)
        allowed_multi_rule = {
            ("freeze_record", "freeze_event_handle"): {"KEEP", "DERIVE"},
        }
        for key, entries in by_old_field.items():
            rule_ids = {entry["mapping_rule_id"] for entry in entries}
            if len(rule_ids) > 1:
                self.assertIn(key, allowed_multi_rule)
                self.assertEqual({entry["mapping_action"] for entry in entries}, allowed_multi_rule[key])

    def test_minimum_addendum010_rules_exist(self):
        def targets(old_object, old_field, action):
            return {
                (entry["new_object_type"], entry["new_field_path"])
                for entry in self.mappings
                if entry["old_object_type"] == old_object
                and entry["old_field_path"] == old_field
                and entry["mapping_action"] == action
            }

        self.assertEqual(
            targets("snapshot_binding", "snapshot_handle", "SPLIT"),
            {
                ("dual_snapshot_binding", "custody_snapshot_handle"),
                ("dual_snapshot_binding", "validator_snapshot_handle"),
                ("dual_snapshot_binding", "dual_snapshot_binding_handle"),
            },
        )
        for root_field in (
            "authority_registry_root_handle",
            "validator_registry_root_handle",
            "evidence_registry_root_handle",
            "ruleset_registry_root_handle",
        ):
            self.assertEqual(
                targets("registry_root", root_field, "DERIVE"),
                {("registry_root_envelope", "registry_root_envelope")},
            )
        self.assertEqual(targets("na_receipt", "na_receipt_id", "DELETE"), {("na_receipt", None)})
        self.assertEqual(
            targets("na_receipt", "receipt_id", "KEEP"),
            {("na_receipt", "receipt_id")},
        )
        self.assertEqual(
            targets("review_entry", "review_supports_row_ids", "RENAME"),
            {("review_entry", "supports_row_ids")},
        )
        for deleted_field in ("registry_id", "registry_sequence", "registry_root_handle"):
            self.assertEqual(
                targets("validator_snapshot", deleted_field, "DELETE"),
                {("validator_snapshot", None)},
            )
        self.assertEqual(
            targets("freeze_record", "freeze_event_handle", "KEEP"),
            {("freeze_record", "freeze_event_handle")},
        )
        self.assertEqual(
            targets("freeze_record", "freeze_event_handle", "DERIVE"),
            {("freeze_record", "freeze_handle")},
        )
        self.assertEqual(
            targets("receipt_envelope", "snapshot_handle", "RENAME"),
            {("receipt_envelope", "validator_snapshot_handle")},
        )
        self.assertEqual(
            targets("freeze_record", "gate_snapshot_handle", "RENAME"),
            {("freeze_record", "validator_snapshot_handle")},
        )

    def test_31_27_domain_separation(self):
        counts = self.inventory["domain_counts"]
        self.assertEqual(counts["custody_inventory_member_count"], 31)
        self.assertEqual(counts["gate_row_count"], 27)
        self.assertEqual(counts["non_gate_support_count"], 4)
        self.assertEqual(counts["custody_inventory_member_count"], counts["gate_row_count"] + counts["non_gate_support_count"])
        self.assertEqual(counts["custody_gate_count_mapping_count"], 0)
        self.assertTrue(counts["supports_mapping_allowed"])
        self.assertFalse(counts["count_only_inference_allowed"])


class SnapshotRfdMatrixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rfd = load_json(RFD_PATH)

    def test_dimensions_and_value_enum(self):
        self.assertEqual(self.rfd["source_addendum_sha256"], SOURCE_SHA256)
        self.assertEqual(self.rfd["objects"], EXPECTED_RFD_OBJECTS)
        self.assertEqual(self.rfd["object_count"], 13)
        self.assertEqual(self.rfd["field_count"], 10)
        self.assertEqual(set(self.rfd["fields"]), set(EXPECTED_RFD_ROWS))
        self.assertEqual(set(self.rfd["matrix"]), set(EXPECTED_RFD_ROWS))
        for field in self.rfd["fields"]:
            self.assertEqual(set(self.rfd["matrix"][field]), set(EXPECTED_RFD_OBJECTS))
            for value in self.rfd["matrix"][field].values():
                self.assertIn(value, {"R", "F", "D"})

    def test_exact_addendum010_matrix_values(self):
        for field, expected_values in EXPECTED_RFD_ROWS.items():
            actual_values = [self.rfd["matrix"][field][obj] for obj in EXPECTED_RFD_OBJECTS]
            self.assertEqual(actual_values, expected_values, field)


if __name__ == "__main__":
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

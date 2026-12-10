import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MEMBER_KEYS = {
    "file_id", "path", "sha256", "size", "mode", "snapshot_member_id",
    "generation", "supports_row_ids", "support_class", "support_reason_code",
    "support_binding_id", "evidence_id", "assertion_id", "support_receipt_id",
}
EDGE_KEYS = {
    "support_binding_id", "member_id", "row_id", "evidence_id", "assertion_id",
    "support_receipt_id", "registry_sequence", "status",
}


def load(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def fixture():
    row_ids = [f"ROW-{index:02d}" for index in range(1, 28)]
    members = []
    edges = []
    for index in range(1, 32):
        row_id = row_ids[(index - 1) % 27]
        member_id = f"MEMBER-{index:02d}"
        binding_id = f"SUPPORT-{index:02d}"
        members.append({
            "file_id": f"FILE-{index:02d}",
            "path": f"custody/file-{index:02d}.json",
            "sha256": f"{index:064x}",
            "size": index,
            "mode": 0o100644,
            "snapshot_member_id": member_id,
            "generation": 7,
            "supports_row_ids": [row_id],
            "support_class": "GATE_SUPPORT",
            "support_reason_code": None,
            "support_binding_id": binding_id,
            "evidence_id": f"EVIDENCE-{index:02d}",
            "assertion_id": f"ASSERTION-{index:02d}",
            "support_receipt_id": f"RECEIPT-{index:02d}",
        })
        edges.append({
            "support_binding_id": binding_id,
            "member_id": member_id,
            "row_id": row_id,
            "evidence_id": f"EVIDENCE-{index:02d}",
            "assertion_id": f"ASSERTION-{index:02d}",
            "support_receipt_id": f"RECEIPT-{index:02d}",
            "registry_sequence": index,
            "status": "ACTIVE",
        })
    return {
        "custody_inventory_handle": "inventory-handle-7",
        "custody_inventory_generation": 7,
        "custody_inventory_member_set_handle": "member-set-7",
        "custody_inventory_member_ids": [member["snapshot_member_id"] for member in members],
        "members": members,
        "row_ids": row_ids,
        "edges": edges,
        "receipt_generation": 7,
    }


def validate(data):
    members = data["members"]
    edges = data["edges"]
    row_ids = set(data["row_ids"])
    member_ids = [member["snapshot_member_id"] for member in members]
    edge_member_ids = {edge["member_id"] for edge in edges}
    edge_row_ids = {edge["row_id"] for edge in edges}
    member_by_id = {member["snapshot_member_id"]: member for member in members}
    supports_mismatch = []
    for member in members:
        expected_rows = {edge["row_id"] for edge in edges if edge["member_id"] == member["snapshot_member_id"]}
        if set(member["supports_row_ids"]) != expected_rows:
            supports_mismatch.append(member["snapshot_member_id"])
    return {
        "member_count": len(members),
        "member_id_count": len(set(member_ids)),
        "row_count": len(row_ids),
        "member_set_exact": set(member_ids) == set(data["custody_inventory_member_ids"]),
        "duplicate_edge_count": len(edges) - len({edge["support_binding_id"] for edge in edges}),
        "orphan_member_count": len(set(member_ids) - edge_member_ids),
        "orphan_edge_count": sum(
            1 for edge in edges
            if edge["member_id"] not in member_by_id or edge["row_id"] not in row_ids
        ),
        "missing_row_count": len(row_ids - edge_row_ids),
        "supports_mismatch_count": len(supports_mismatch),
        "generation_match": all(
            member["generation"] == data["custody_inventory_generation"] for member in members
        ),
        "receipt_generation_match": data["receipt_generation"] == data["custody_inventory_generation"],
    }


class CustodySupportTest(unittest.TestCase):
    def test_schema_exact_keys_and_closed(self):
        member = load("custody_inventory_member.schema.json")
        edge = load("custody_support_edge.schema.json")
        for schema, expected in ((member, MEMBER_KEYS), (edge, EDGE_KEYS)):
            self.assertEqual(set(schema["required"]), expected)
            self.assertEqual(set(schema["properties"]), expected)
            self.assertIs(schema["additionalProperties"], False)
            self.assertIs(schema["unevaluatedProperties"], False)
        self.assertEqual(member["properties"]["support_class"]["enum"], ["GATE_SUPPORT", "NON_GATE_SUPPORT"])
        self.assertEqual(edge["properties"]["status"]["const"], "ACTIVE")

    def test_31_members_27_rows_support_exact(self):
        readings = validate(fixture())
        self.assertEqual(readings["member_count"], 31)
        self.assertEqual(readings["member_id_count"], 31)
        self.assertEqual(readings["row_count"], 27)
        self.assertTrue(readings["member_set_exact"])
        self.assertEqual(readings["duplicate_edge_count"], 0)
        self.assertEqual(readings["orphan_member_count"], 0)
        self.assertEqual(readings["orphan_edge_count"], 0)
        self.assertEqual(readings["missing_row_count"], 0)
        self.assertEqual(readings["supports_mismatch_count"], 0)
        self.assertTrue(readings["generation_match"])
        self.assertTrue(readings["receipt_generation_match"])

    def test_orphan_member_and_edge_are_detected(self):
        data = fixture()
        data["edges"] = [edge for edge in data["edges"] if edge["member_id"] != "MEMBER-31"]
        data["edges"].append({
            "support_binding_id": "SUPPORT-ORPHAN",
            "member_id": "MEMBER-MISSING",
            "row_id": "ROW-01",
            "evidence_id": "EVIDENCE-X",
            "assertion_id": "ASSERTION-X",
            "support_receipt_id": "RECEIPT-X",
            "registry_sequence": 99,
            "status": "ACTIVE",
        })
        readings = validate(data)
        self.assertEqual(readings["orphan_member_count"], 1)
        self.assertEqual(readings["orphan_edge_count"], 1)

    def test_generation_change_invalidates_old_receipt(self):
        data = fixture()
        self.assertTrue(validate(data)["receipt_generation_match"])
        data["receipt_generation"] = 6
        self.assertFalse(validate(data)["receipt_generation_match"])
        data["receipt_generation"] = 7
        data["members"][0]["generation"] = 8
        self.assertFalse(validate(data)["generation_match"])


if __name__ == "__main__":
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

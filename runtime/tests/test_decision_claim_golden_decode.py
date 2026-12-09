#!/usr/bin/env python3
"""Independent CCR golden decoder tests, including first-implementation parity."""
from __future__ import annotations

import ast
import base64
import copy
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
CLAIMS_ROOT = PATHS.get("toolkit_devices") / "governance_replica"
PY_DIR = PATHS.get("toolkit_devices")
TOOLS_DIR = REPO / "tools"
sys.path.insert(0, str(TOOLS_DIR))
ARTIFACTS = (
    REPO.parent
    / "experiments"
    / "rigs"
    / "redesign-2026-12-05"
    / "contract-rounds"
    / "artifacts"
    / "v0.4-candidate-r6"
)

# The shared OS-fence runner inserts its own code tree first.  These paths keep
# this test bound to the claims worktree under test.

import decision_claim_golden_decode as independent  # noqa: E402
from governance_replica.claims import (  # noqa: E402
    DecisionClaimContract,
    DecisionClaimV2,
    decode_decision_claim,
)


# The mandated decoder hash fails closed through ContractError for schema/set
# violations and through KeyError/StopIteration for missing named members.
FAIL_CLOSED_ERRORS = (independent.ContractError, KeyError, StopIteration)


def canonical_json(value) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def copy_artifacts(root: Path) -> None:
    shutil.copytree(ARTIFACTS / "schemas", root / "schemas")
    for name in ("golden-vectors.json", "z2-control-golden.json"):
        shutil.copyfile(ARTIFACTS / name, root / name)


def copy_claims(root: Path) -> None:
    shutil.copyfile(
        CLAIMS_ROOT / independent.SCHEMA_FILENAME,
        root / independent.SCHEMA_FILENAME,
    )
    shutil.copyfile(
        CLAIMS_ROOT / independent.GOLDEN_FILENAME,
        root / independent.GOLDEN_FILENAME,
    )


class IndependentDecisionClaimGoldenDecoderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.contract = independent.GoldenContract.load(ARTIFACTS, CLAIMS_ROOT)
        cls.first_contract = DecisionClaimContract.load()
        cls.vectors = independent.decode_all(cls.contract)
        cls.by_id = {vector.id: vector for vector in cls.vectors}

    def test_all_57_golden_value_objects_decode_and_match(self) -> None:
        self.assertEqual(len(self.vectors), 57)
        self.assertEqual(len(self.by_id), 57)
        self.assertEqual(
            set(self.contract.main["contract_examples"]),
            independent.CONTRACT_EXAMPLE_NAMES,
        )
        report = independent._report(self.contract, self.vectors)
        self.assertEqual(report["status"], "pass")
        self.assertEqual(report["counts"]["main_vectors"], 18)
        self.assertEqual(report["counts"]["main_vectors"] + report["counts"]["contract_examples"], 34)
        self.assertEqual(report["counts"]["contract_examples"], 16)
        self.assertEqual(report["counts"]["control_vectors"], 19)
        self.assertEqual(report["counts"]["decision_claim_cases"], 4)
        self.assertTrue(all(vector.canonical_bytes for vector in self.vectors))
        self.assertTrue(all(item["matches_golden"] for item in report["vectors"]))

    def test_decision_claim_results_match_first_implementation(self) -> None:
        cases = independent.decode_golden(self.contract.claims)
        self.assertEqual(len(cases), 4)
        for case in cases:
            with self.subTest(case=case.name):
                first = decode_decision_claim(case.canonical_bytes, self.first_contract)
                self.assertEqual(case.claim.to_dict(), first.to_dict())
                self.assertEqual(case.claim.conclusion_bytes, first.conclusion_bytes)
                self.assertEqual(case.claim.to_bytes(), first.to_bytes())
                if case.claim.supersedes is None:
                    self.assertIsNone(first.supersedes)
                else:
                    self.assertEqual(case.claim.supersedes.to_dict(), first.supersedes.to_dict())

    def test_source_is_standard_library_only(self) -> None:
        tree = ast.parse(TOOLS_DIR.joinpath("decision_claim_golden_decode.py").read_text())
        imports: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imports.add(node.module.split(".")[0])
        self.assertFalse(imports & {"governance_replica", "governance_ledger", "governance_auth"})
        self.assertFalse(imports & {"hashlib", "hmac", "cryptography"})
        non_stdlib = imports - set(sys.stdlib_module_names) - {"__future__"}
        self.assertEqual(non_stdlib, set())

    def test_ref_scopes_are_separately_labelled(self) -> None:
        report = independent._report(self.contract, self.vectors)
        self.assertEqual(
            report["ref_scopes"],
            {
                "checkpoint_ref": "single_i1_device_database",
                "package_ref": "single_reconcile_request",
                "inventory_ref": "single_reconcile_request",
            },
        )
        self.assertEqual(
            self.contract.control["checkpoint_ref_scope"], "single_i1_device_database"
        )
        self.assertEqual(
            self.contract.control["package_inventory_ref_scope"], "single_reconcile_request"
        )

    def test_real_control_bindings_resolve(self) -> None:
        package = self.by_id["json:package"].value
        checkpoint = self.by_id["json:checkpoint"].value
        refs = {item["control_type"]: item for item in package["control_refs"]}
        self.assertEqual(
            set(refs),
            {
                "checkpoint",
                "authorization.consume.intent",
                "authorization.consume.result",
                "authorization.consume.compensation",
            },
        )
        self.assertEqual(refs["checkpoint"]["control_ref"], checkpoint["checkpoint_ref"])
        for control_type, name in (
            ("authorization.consume.intent", "authorization_consume_intent"),
            ("authorization.consume.result", "authorization_consume_result"),
            ("authorization.consume.compensation", "authorization_consume_compensation"),
        ):
            self.assertEqual(
                refs[control_type]["control_ref"],
                self.by_id[f"contract:{name}"].value["control_ref"],
            )

    def test_r6_control_request_transports_only_opaque_team_b_slots(self) -> None:
        schema = self.contract.registry.by_id["urn:sihankor:ledger-control-request-v1"][0]
        transport = schema["$defs"]["decisionSlotTransport"]
        rendered = canonical_json(transport)
        for forbidden in (b"entity_kind", b"entity_id", b"slot_name"):
            self.assertNotIn(forbidden, rendered)
        request = self.by_id["control:decision_slots_opaque_request"].value
        self.assertEqual(
            set(request["decision_slots"][0]), {"schema_version", "content_base64"}
        )

    def test_missing_claim_schema_or_golden_fails_closed(self) -> None:
        for missing in (independent.SCHEMA_FILENAME, independent.GOLDEN_FILENAME):
            with self.subTest(missing=missing):
                with tempfile.TemporaryDirectory(prefix="claims-missing-") as temporary:
                    root = Path(temporary)
                    copy_claims(root)
                    (root / missing).unlink()
                    with self.assertRaises(independent.ContractError):
                        independent.Contract.load(root)

    def test_missing_artifact_inputs_fail_closed(self) -> None:
        for missing in (
            "golden-vectors.json",
            "z2-control-golden.json",
            "schemas/append-envelope-v1.schema.json",
        ):
            with self.subTest(missing=missing):
                with tempfile.TemporaryDirectory(prefix="artifacts-missing-") as temporary:
                    root = Path(temporary)
                    copy_artifacts(root)
                    (root / missing).unlink()
                    with self.assertRaises(independent.ContractError):
                        independent.GoldenContract.load(root, CLAIMS_ROOT)

    def test_bad_claim_golden_fails_closed(self) -> None:
        mutations = ("canonical_mismatch", "unknown_field", "missing_type", "duplicate_key")
        for mutation in mutations:
            with self.subTest(mutation=mutation):
                with tempfile.TemporaryDirectory(prefix="claims-bad-") as temporary:
                    root = Path(temporary)
                    copy_claims(root)
                    golden_path = root / independent.GOLDEN_FILENAME
                    if mutation == "duplicate_key":
                        raw = golden_path.read_bytes()
                        golden_path.write_bytes(
                            raw.replace(
                                b"{",
                                b'{"golden_schema":"i2-decision-claim-golden/v1",',
                                1,
                            )
                        )
                    else:
                        golden = json.loads(golden_path.read_text(encoding="utf-8"))
                        if mutation == "canonical_mismatch":
                            golden["cases"][0]["canonical_base64"] = base64.b64encode(
                                b"{}"
                            ).decode("ascii")
                        elif mutation == "unknown_field":
                            golden["cases"][0]["claim"]["unexpected"] = True
                        else:
                            golden["cases"] = [
                                case
                                for case in golden["cases"]
                                if case["claim"]["conclusion"]["type"] != "json"
                            ]
                        golden_path.write_text(
                            json.dumps(golden, ensure_ascii=False), encoding="utf-8"
                        )
                    with self.assertRaises(independent.ContractError):
                        independent.Contract.load(root)

    def test_missing_named_claim_case_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory(prefix="claims-case-missing-") as temporary:
            base = Path(temporary)
            artifacts = base / "artifacts"
            claims = base / "claims"
            artifacts.mkdir()
            claims.mkdir()
            copy_artifacts(artifacts)
            copy_claims(claims)
            golden_path = claims / independent.GOLDEN_FILENAME
            golden = json.loads(golden_path.read_text(encoding="utf-8"))
            golden["cases"][0]["name"] = "renamed-bytes-without-supersedes"
            golden_path.write_text(
                json.dumps(golden, ensure_ascii=False), encoding="utf-8"
            )
            with self.assertRaises(FAIL_CLOSED_ERRORS):
                independent.GoldenContract.load(artifacts, claims)

    def test_bad_main_golden_fails_closed(self) -> None:
        mutations = (
            "missing_example",
            "extra_example",
            "renamed_example",
            "missing_checkpoint_receipt",
            "bad_base64",
            "unknown_field",
            "duplicate_key",
        )
        for mutation in mutations:
            with self.subTest(mutation=mutation):
                with tempfile.TemporaryDirectory(prefix="main-bad-") as temporary:
                    root = Path(temporary)
                    copy_artifacts(root)
                    golden_path = root / "golden-vectors.json"
                    if mutation == "duplicate_key":
                        raw = golden_path.read_bytes()
                        golden_path.write_bytes(
                            raw.replace(
                                b'"digest_mode": "forbidden"',
                                b'"digest_mode": "forbidden", "digest_mode": "forbidden"',
                                1,
                            )
                        )
                    else:
                        golden = json.loads(golden_path.read_text(encoding="utf-8"))
                        if mutation == "missing_example":
                            golden["contract_examples"].pop("i4_unknown_binding")
                        elif mutation == "extra_example":
                            golden["contract_examples"]["unexpected_contract_example"] = (
                                copy.deepcopy(
                                    golden["contract_examples"]["ledger_control_request"]
                                )
                            )
                        elif mutation == "renamed_example":
                            golden["contract_examples"]["renamed_i4_unknown_binding"] = (
                                golden["contract_examples"].pop("i4_unknown_binding")
                            )
                        elif mutation == "missing_checkpoint_receipt":
                            golden["groups"][0].pop("checkpoint_receipt")
                        elif mutation == "bad_base64":
                            golden["legacy_event_type"]["canonical_base64"] = "YQ"
                        else:
                            golden["contract_examples"]["ledger_control_request"]["value"][
                                "unexpected"
                            ] = True
                        golden_path.write_text(
                            json.dumps(golden, ensure_ascii=False), encoding="utf-8"
                        )
                    expected_errors = (
                        FAIL_CLOSED_ERRORS
                        if mutation == "missing_checkpoint_receipt"
                        else (independent.ContractError,)
                    )
                    with self.assertRaises(expected_errors):
                        independent.GoldenContract.load(root, CLAIMS_ROOT)

    def test_bad_control_golden_fails_closed(self) -> None:
        mutations = ("missing_vector", "wrong_scope", "bad_base64", "duplicate_key")
        for mutation in mutations:
            with self.subTest(mutation=mutation):
                with tempfile.TemporaryDirectory(prefix="control-bad-") as temporary:
                    root = Path(temporary)
                    copy_artifacts(root)
                    golden_path = root / "z2-control-golden.json"
                    if mutation == "duplicate_key":
                        raw = golden_path.read_bytes()
                        golden_path.write_bytes(
                            raw.replace(
                                b'"digest_mode": "forbidden"',
                                b'"digest_mode": "forbidden", "digest_mode": "forbidden"',
                                1,
                            )
                        )
                    else:
                        golden = json.loads(golden_path.read_text(encoding="utf-8"))
                        if mutation == "missing_vector":
                            golden["vectors"].pop()
                        elif mutation == "wrong_scope":
                            golden["checkpoint_ref_scope"] = "single_reconcile_request"
                        else:
                            golden["vectors"][0]["canonical_base64"] = "YQ"
                        golden_path.write_text(
                            json.dumps(golden, ensure_ascii=False), encoding="utf-8"
                        )
                    with self.assertRaises(independent.ContractError):
                        independent.GoldenContract.load(root, CLAIMS_ROOT)

    def test_contract_change_after_load_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory(prefix="artifacts-change-") as temporary:
            root = Path(temporary)
            copy_artifacts(root)
            contract = independent.GoldenContract.load(root, CLAIMS_ROOT)
            (root / "golden-vectors.json").write_text("{}", encoding="utf-8")
            with self.assertRaises(independent.ContractError):
                independent.decode_all(contract)

    def test_claim_rejects_v1_and_unknown_fields(self) -> None:
        case = self.contract.claims.golden["cases"][0]
        raw = base64.b64decode(case["canonical_base64"])
        legacy = {
            "slot": {
                "entity_kind": "order",
                "entity_id": "order-42",
                "slot_name": "disposition",
            },
            "conclusion_bytes": "YWNjZXB0",
            "supersedes": {"stream": "orders", "seq": 1},
        }
        with self.assertRaises(independent.DecodeError):
            independent.decode_claim(canonical_json(legacy), self.contract.claims)

        wrong_version = copy.deepcopy(case["claim"])
        wrong_version["schema_version"] = "i2-decision-claim/v1"
        with self.assertRaises(independent.DecodeError):
            independent.decode_claim(canonical_json(wrong_version), self.contract.claims)

        unknown = copy.deepcopy(case["claim"])
        unknown["slot"]["unexpected"] = True
        with self.assertRaises(independent.DecodeError):
            independent.decode_claim(canonical_json(unknown), self.contract.claims)

        duplicate = raw.replace(
            b"{", b'{"schema_version":"i2-decision-claim/v2",', 1
        )
        with self.assertRaises(independent.DecodeError):
            independent.decode_claim(duplicate, self.contract.claims)

    def test_claim_rejects_v1_supersedes_aliases(self) -> None:
        case = copy.deepcopy(self.contract.claims.golden["cases"][1]["claim"])
        aliases = [
            {"stream": "orders", "seq": 1},
            {"device_id": "orders", "local_seq": 1},
            {
                "schema_version": "i2-device-event-ref/v1",
                "device_id": "orders",
                "local_seq": 1,
            },
        ]
        for alias in aliases:
            with self.subTest(alias=alias):
                value = copy.deepcopy(case)
                value["supersedes"] = alias
                with self.assertRaises(independent.DecodeError):
                    independent.decode_claim(canonical_json(value), self.contract.claims)

    def test_claim_rejects_noncanonical_base64(self) -> None:
        case = copy.deepcopy(self.contract.claims.golden["cases"][0]["claim"])
        for value in ("YQ", "YQ===", "YR==", "YQ==\n", "-_=="):
            with self.subTest(base64=value):
                case["conclusion"]["base64"] = value
                with self.assertRaises(independent.DecodeError):
                    independent.decode_claim(canonical_json(case), self.contract.claims)

    def test_claim_rejects_noncanonical_json(self) -> None:
        case = self.contract.claims.golden["cases"][0]["claim"]
        raw = base64.b64decode(self.contract.claims.golden["cases"][0]["canonical_base64"])
        pretty = json.dumps(case, ensure_ascii=False, indent=2).encode("utf-8")
        for candidate in (pretty, raw + b"\n", b"\xff", raw.replace(b'"order-42"', b"NaN")):
            with self.subTest(candidate=candidate[:40]):
                with self.assertRaises(independent.DecodeError):
                    independent.decode_claim(candidate, self.contract.claims)

    def test_claim_rejects_digest_and_signature_material(self) -> None:
        json_case = copy.deepcopy(self.contract.claims.golden["cases"][2]["claim"])
        json_case["conclusion"]["value"]["digest"] = "forbidden"
        with self.assertRaises(independent.DecodeError):
            independent.decode_claim(canonical_json(json_case), self.contract.claims)

        text_case = copy.deepcopy(self.contract.claims.golden["cases"][1]["claim"])
        text_case["conclusion"]["text"] = "-----BEGIN SIGNATURE-----"
        with self.assertRaises(independent.DecodeError):
            independent.decode_claim(canonical_json(text_case), self.contract.claims)

        top_level = copy.deepcopy(self.contract.claims.golden["cases"][0]["claim"])
        top_level["signature"] = "forbidden"
        with self.assertRaises(independent.DecodeError):
            independent.decode_claim(canonical_json(top_level), self.contract.claims)

    def test_first_implementation_objects_are_not_imported_by_decoder(self) -> None:
        tree = ast.parse(TOOLS_DIR.joinpath("decision_claim_golden_decode.py").read_text())
        imported_roots: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported_roots.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported_roots.add(node.module.split(".")[0])
        self.assertFalse(imported_roots & {"governance_replica", "governance_ledger", "governance_auth"})


if __name__ == "__main__":
    unittest.main()

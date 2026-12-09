"""活页账 v1 页模型考题面（test_page_ledger_page）——页 ID／闭集／格式七型。

七型（A1 验收口径，spec-page-ledger-v1.md §3／§13）：
  一、page_id 确定性：同输入同字节、键序无关、自寻址可重算、含 page_id 的体拒算；
  二、观察类 sid 不含结果／运行身份：结果改则 dh 改、sid 不变；commit 改则 sid 改；
  三、public 闭集：一字段不多一字段不少，篡改语义/决定值即红；
  四、排序去重：refs／parents／resolves 输入乱序带重 → 归一为字典序；页上乱序即红；
  五、格式负例：by／via／ts／batch_id／origin／v／字段闭集；
  六、承诺字段：cm/dr 成对且同一 hex，缺一、错前缀、错 hex 即拒；
  七、九 kind 各出一张最小合法页全绿（fixture policy，不依赖 A2 的盘上政策件）。

本件只验 A1 页模型（py/page_ledger/{canon,page,errors}.py），不写盘、不碰生产库、
不依赖 A2 政策件；政策件以本件 fixture 注入（结构对齐 spec §4 的 [page]／[page.kinds]）。
"""
from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path


# 规范形是**法源定的契约**（core/law/ledger-policy.toml：canonical_json ＝ UTF-8／
# 键序升序／无空格分隔符／非 ASCII 不转义）——本件按字节金标准自证，不再 import
# ledgerdb 对表：那是一对 cross 对（被 import 的那台只作参照系、断言的被测对象是
# page_ledger 自己的规范形契约——设计件 device-openings-design.md §3.3 栏三第一对）。
# 台账底座那侧的自证在它自己的自测面（runtime/tests/test_ledgerdb.py）。
from page_ledger.canon import canonical_json, sha256_hex, tagged_hash  # noqa: E402
from page_ledger.errors import PageLedgerError  # noqa: E402
from page_ledger.page import (  # noqa: E402
    PAGE_FIELDS,
    PAGE_ID_FIELD,
    PAGE_OPTIONAL_FIELDS,
    PAGE_REQUIRED_FIELDS,
    build_page,
    compute_page_id,
    validate_page,
)
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))

PG1 = "pg:" + "1" * 64
PG2 = "pg:" + "2" * 64
AR = "ar:" + "a" * 64
SR = "sr:" + "c" * 64
PR = "pr:" + "d" * 64
WK = "wk:" + "b" * 64
TS = "2026-12-03T00:00:00Z"
CM = "cm:" + "1" * 64
DR = "dr:" + "1" * 64


def fixture_policy() -> dict:
    """fixture 政策件：结构对齐 spec §4（[page] 公共段＋[page.kinds.<kind>] 每 kind 表）。"""
    kinds = {
        "gate_run": {
            "semantic_fields": ["commit", "gates_sha"],
            "decision_fields": ["dirty", "gates"],
            "public_fields": ["commit", "dirty", "gates", "gates_sha"],
            "sensitive_fields": [],
            "merge_mode": "observation",
            "human_by_required": False,
            "ref_prefixes": ["commit", "gates_sha", "run"],
        },
        "lease_event": {
            "semantic_fields": ["lease_id", "event"],
            "decision_fields": ["lease_id", "event", "branch", "base_commit"],
            "public_fields": [
                "lease_id", "event", "branch", "base_commit", "holder", "run_id",
            ],
            "sensitive_fields": ["worktree", "note"],
            "merge_mode": "decision",
            "human_by_required": False,
            "terminal_events": ["returned", "cancelled", "expired"],
            "conflict_pairs": [
                ["returned", "cancelled"],
                ["returned", "expired"],
                ["cancelled", "expired"],
            ],
            "ref_prefixes": ["lease", "commit"],
        },
        "taskbook_run": {
            "semantic_fields": ["run_id", "event"],
            "decision_fields": ["run_id", "event"],
            "public_fields": [
                "run_id", "event", "branch", "spec_sha256", "backend", "seat",
            ],
            "sensitive_fields": ["spec_path", "worktree", "output_file", "note"],
            "merge_mode": "decision",
            "human_by_required": False,
            "terminal_events": ["merged", "cancelled", "collected"],
            "conflict_pairs": [["merged", "cancelled"], ["collected", "cancelled"]],
            "ref_prefixes": ["run", "commit", "spec"],
        },
        "work_dispatch": {
            "semantic_fields": ["work_key"],
            "decision_fields": ["work_key", "lease_id", "fence", "status"],
            "public_fields": ["work_key", "intent_id", "lease_id", "fence", "status"],
            "sensitive_fields": ["goal", "action", "note"],
            "merge_mode": "work",
            "human_by_required": False,
            "ref_prefixes": ["work", "lease"],
        },
        "work_result": {
            "semantic_fields": ["work_key"],
            "decision_fields": ["work_key", "outcome", "result_ref"],
            "public_fields": ["work_key", "outcome", "result_ref", "commit"],
            "sensitive_fields": ["summary", "note"],
            "merge_mode": "work",
            "human_by_required": False,
            "ref_prefixes": ["work", "commit"],
        },
        "batch_manifest": {
            "semantic_fields": ["batch_id"],
            "decision_fields": ["page_count", "page_ids_root"],
            "public_fields": ["batch_id", "page_count", "page_ids_root"],
            "sensitive_fields": [],
            "merge_mode": "decision",
            "human_by_required": False,
            "ref_prefixes": ["page"],
        },
        "checkpoint": {
            "semantic_fields": ["set_root"],
            "decision_fields": ["heads", "set_root", "page_count"],
            "public_fields": ["heads", "set_root", "page_count"],
            "sensitive_fields": [],
            "merge_mode": "decision",
            "human_by_required": False,
            "ref_prefixes": ["page"],
        },
        "conflict_resolved": {
            "semantic_fields": ["conflict_key"],
            "decision_fields": ["chosen", "resolved"],
            "public_fields": ["conflict_key", "chosen", "resolved"],
            "sensitive_fields": ["reason"],
            "merge_mode": "adjudication",
            "human_by_required": True,
            "ref_prefixes": ["page"],
        },
        "genesis": {
            "semantic_fields": ["archive_root"],
            "decision_fields": ["archive_root", "archive_page_count"],
            "public_fields": [
                "archive_root", "archive_page_count", "ledger_version", "created_at",
            ],
            "sensitive_fields": [],
            "merge_mode": "control",
            "human_by_required": True,
            "ref_prefixes": ["archive"],
        },
    }
    return {
        "db": {"path_env": "SIH_LEDGER_DB"},
        "chain": {"genesis": "genesis", "algorithm": "sha256"},
        "streams": {"gate": {"legacy_path": "x", "kind_key": "kind",
                             "default_kind": "gate_run", "entity_key": "commit"}},
        "page": {
            "version": "page-v1",
            "canon": "json-sort-utf8",
            "hash": "sha256",
            "batch_control": "batch:control",
            "genesis_kind": "genesis",
            "manifest_kind": "batch_manifest",
            "checkpoint_kind": "checkpoint",
            "conflict_kind": "conflict_resolved",
            "normalization_version": "wk-v1",
            "by_names": ["moc", "gate", "lease", "taskbook", "worker", "queue", "ci",
                         "integrator"],
            "human_names": ["moc"],
            "agent_names": ["ZCode", "mcode", "opencode", "Qwen"],
            "kinds": kinds,
        },
    }


POLICY = fixture_policy()


def _gate_args() -> dict:
    return dict(
        kind="gate_run",
        entity_key="commit:abc",
        semantic_key={"commit": "abc123", "gates_sha": "gates-sha-1"},
        decision={"dirty": False, "gates": ["unit:ok"]},
        public={"commit": "abc123", "dirty": False, "gates": ["unit:ok"],
                "gates_sha": "gates-sha-1"},
        commitment=None,
        content_ref=None,
        refs=("gates_sha:gates-sha-1",),
        parents=(PG1,),
        by="gate",
        via="gates.py",
        ts=TS,
        batch_id="batch:b1",
    )


def gate_page(**over) -> dict:
    args = _gate_args()
    args.update(over)
    return build_page(policy=POLICY, **args)


def lease_page(**over) -> dict:
    args = dict(
        kind="lease_event",
        entity_key="lease:l1",
        semantic_key={"lease_id": "l1", "event": "granted"},
        decision={"lease_id": "l1", "event": "granted", "branch": "main",
                  "base_commit": "abc"},
        public={"lease_id": "l1", "event": "granted", "branch": "main",
                "base_commit": "abc", "holder": "ZCode", "run_id": "run-1"},
        commitment=None,
        content_ref=None,
        refs=("lease:l1",),
        parents=(PG1,),
        by="lease",
        via="lease.py",
        ts=TS,
        batch_id="batch:b1",
    )
    args.update(over)
    return build_page(policy=POLICY, **args)


def taskbook_page(**over) -> dict:
    args = dict(
        kind="taskbook_run",
        entity_key="run:r1",
        semantic_key={"run_id": "r1", "event": "merged"},
        decision={"run_id": "r1", "event": "merged"},
        public={"run_id": "r1", "event": "merged", "branch": "main",
                "spec_sha256": "spec-sha", "backend": "codex", "seat": "B"},
        commitment=None,
        content_ref=None,
        refs=("run:r1", "spec:spec-sha"),
        parents=(PG1,),
        by="taskbook",
        via="taskbook.py",
        ts=TS,
        batch_id="batch:b1",
    )
    args.update(over)
    return build_page(policy=POLICY, **args)


def dispatch_page(**over) -> dict:
    args = dict(
        kind="work_dispatch",
        entity_key=WK,
        semantic_key={"work_key": WK},
        decision={"work_key": WK, "lease_id": "l1", "fence": 1, "status": "active"},
        public={"work_key": WK, "intent_id": "int-1", "lease_id": "l1",
                "fence": 1, "status": "active"},
        commitment=None,
        content_ref=None,
        refs=("work:" + WK,),
        parents=(PG1,),
        by="worker",
        via="work.py",
        ts=TS,
        batch_id="batch:b1",
    )
    args.update(over)
    return build_page(policy=POLICY, **args)


def result_page(**over) -> dict:
    args = dict(
        kind="work_result",
        entity_key=WK,
        semantic_key={"work_key": WK},
        decision={"work_key": WK, "outcome": "done", "result_ref": "commit:abc"},
        public={"work_key": WK, "outcome": "done", "result_ref": "commit:abc",
                "commit": "abc"},
        commitment=None,
        content_ref=None,
        refs=("work:" + WK,),
        parents=(PG1,),
        by="worker",
        via="work.py",
        ts=TS,
        batch_id="batch:b1",
    )
    args.update(over)
    return build_page(policy=POLICY, **args)


def manifest_page(**over) -> dict:
    args = dict(
        kind="batch_manifest",
        entity_key="batch:b1",
        semantic_key={"batch_id": "batch:b1"},
        decision={"page_count": 2, "page_ids_root": PR},
        public={"batch_id": "batch:b1", "page_count": 2, "page_ids_root": PR},
        commitment=None,
        content_ref=None,
        refs=("page:" + PG1,),
        parents=(PG1,),
        by="integrator",
        via="manifest.py",
        ts=TS,
        batch_id="batch:b1",
    )
    args.update(over)
    return build_page(policy=POLICY, **args)


def checkpoint_page(**over) -> dict:
    args = dict(
        kind="checkpoint",
        entity_key=SR,
        semantic_key={"set_root": SR},
        decision={"heads": [PG1, PG2], "set_root": SR, "page_count": 2},
        public={"heads": [PG1, PG2], "set_root": SR, "page_count": 2},
        commitment=None,
        content_ref=None,
        refs=("page:" + PG1, "page:" + PG2),
        parents=(PG1, PG2),
        by="ci",
        via="checkpoint.py",
        ts=TS,
        batch_id="batch:control",
    )
    args.update(over)
    return build_page(policy=POLICY, **args)


def conflict_page(**over) -> dict:
    args = dict(
        kind="conflict_resolved",
        entity_key="conflict:x",
        semantic_key={"conflict_key": "conflict:x"},
        decision={"chosen": PG1, "resolved": [PG1, PG2]},
        public={"conflict_key": "conflict:x", "chosen": PG1, "resolved": [PG1, PG2]},
        commitment=None,
        content_ref=None,
        refs=("page:" + PG1,),
        parents=(PG1, PG2),
        resolves=(PG1, PG2),
        by="moc",
        via="adjudicate.py",
        ts=TS,
        batch_id="batch:b1",
    )
    args.update(over)
    return build_page(policy=POLICY, **args)


def genesis_page(**over) -> dict:
    args = dict(
        kind="genesis",
        entity_key=AR,
        semantic_key={"archive_root": AR},
        decision={"archive_root": AR, "archive_page_count": 0},
        public={"archive_root": AR, "archive_page_count": 0,
                "ledger_version": "page-v1", "created_at": TS},
        commitment=None,
        content_ref=None,
        refs=("archive:" + AR,),
        parents=(),
        by="moc",
        via="migrate.py",
        ts=TS,
        batch_id="batch:control",
    )
    args.update(over)
    return build_page(policy=POLICY, **args)


BUILDERS = {
    "gate_run": gate_page,
    "lease_event": lease_page,
    "taskbook_run": taskbook_page,
    "work_dispatch": dispatch_page,
    "work_result": result_page,
    "batch_manifest": manifest_page,
    "checkpoint": checkpoint_page,
    "conflict_resolved": conflict_page,
    "genesis": genesis_page,
}


def page_body(page: dict) -> dict:
    return {key: value for key, value in page.items() if key != PAGE_ID_FIELD}


class TestCanonicalForm(unittest.TestCase):
    """规范形与哈希：按法源口径逐字节自证（ledger-policy.toml 定死三性），非 ASCII 不转义。"""

    def test_canonical_json_matches_law_spec(self):
        """规范形＝法源定的字节形：键序升序、无空格分隔符、非 ASCII 不转义。

        断言对象＝page_ledger 自己的规范形契约（法源 core/law/ledger-policy.toml
        「canonical_json ＝ UTF-8、键序升序、无空格分隔符、非 ASCII 不转义」）；
        底座那侧的自证在 ledgerdb 自己的自测面——两台各按同一条法自证，不互 import。
        """
        sample = {"b": 1, "a": [2, 3], "中": "文"}
        self.assertEqual(canonical_json(sample), '{"a":[2,3],"b":1,"中":"文"}')
        self.assertIn("中", canonical_json(sample))
        self.assertNotIn("\\u4e2d", canonical_json(sample))

    def test_sha256_hex_known_vector(self):
        self.assertEqual(
            sha256_hex("abc"),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
        )

    def test_tagged_hash_formula(self):
        value = tagged_hash("sid", {"b": 1, "a": 2})
        self.assertEqual(value, "sid:" + sha256_hex(canonical_json({"a": 2, "b": 1})))
        self.assertTrue(value.startswith("sid:") and len(value) == 4 + 64)


class TestPAGE_FIELDS(unittest.TestCase):
    """字段闭集常量：必填 13＋选填 8，page_id 是自寻址字段不入 PAGE_FIELDS。"""

    def test_field_sets(self):
        self.assertEqual(len(PAGE_REQUIRED_FIELDS), 13)
        self.assertEqual(len(PAGE_OPTIONAL_FIELDS), 8)
        self.assertEqual(PAGE_FIELDS, PAGE_REQUIRED_FIELDS + PAGE_OPTIONAL_FIELDS)
        self.assertNotIn(PAGE_ID_FIELD, PAGE_FIELDS)
        self.assertEqual(
            set(PAGE_REQUIRED_FIELDS),
            {"v", "kind", "entity_key", "semantic_id", "decision_hash", "public",
             "refs", "parents", "by", "via", "ts", "origin", "batch_id"},
        )


class TestPageIdDeterminism(unittest.TestCase):
    """一型：page_id 确定性。"""

    def test_same_input_same_page(self):
        first = gate_page()
        second = gate_page()
        self.assertEqual(first, second)
        self.assertEqual(first[PAGE_ID_FIELD], second[PAGE_ID_FIELD])
        self.assertEqual(canonical_json(first), canonical_json(second))

    def test_key_order_independent(self):
        first = gate_page()
        second = gate_page(
            semantic_key={"gates_sha": "gates-sha-1", "commit": "abc123"},
            public={"gates_sha": "gates-sha-1", "gates": ["unit:ok"],
                    "dirty": False, "commit": "abc123"},
        )
        self.assertEqual(first[PAGE_ID_FIELD], second[PAGE_ID_FIELD])
        self.assertEqual(canonical_json(first), canonical_json(second))

    def test_page_id_formula_and_recompute(self):
        page = gate_page()
        body = page_body(page)
        expected = "pg:" + sha256_hex(canonical_json(body))
        self.assertEqual(page[PAGE_ID_FIELD], expected)
        self.assertEqual(compute_page_id(body), expected)
        self.assertEqual(compute_page_id(body), compute_page_id(body))
        self.assertEqual(len(page[PAGE_ID_FIELD]), 3 + 64)

    def test_compute_page_id_rejects_page_id_in_body(self):
        with self.assertRaises(PageLedgerError):
            compute_page_id({"v": "page-v1", PAGE_ID_FIELD: PG1})

    def test_all_kinds_page_id_recompute(self):
        for kind, builder in BUILDERS.items():
            page = builder()
            self.assertEqual(
                page[PAGE_ID_FIELD],
                compute_page_id(page_body(page)),
                msg=kind,
            )


class TestObservationIdentity(unittest.TestCase):
    """二型：观察类 sid 不含结果、不含运行身份；结果进 decision。"""

    def _gate_with(self, decision, public):
        return gate_page(decision=decision, public=public)

    def test_result_change_keeps_sid_changes_dh(self):
        ok = self._gate_with(
            {"dirty": False, "gates": ["unit:ok"]},
            {"commit": "abc123", "dirty": False, "gates": ["unit:ok"],
             "gates_sha": "gates-sha-1"},
        )
        rejected = self._gate_with(
            {"dirty": True, "gates": ["unit:fail"]},
            {"commit": "abc123", "dirty": True, "gates": ["unit:fail"],
             "gates_sha": "gates-sha-1"},
        )
        self.assertEqual(ok["semantic_id"], rejected["semantic_id"])
        self.assertNotEqual(ok["decision_hash"], rejected["decision_hash"])
        self.assertNotEqual(ok[PAGE_ID_FIELD], rejected[PAGE_ID_FIELD])

    def test_semantic_change_changes_sid(self):
        first = gate_page()
        second = gate_page(
            entity_key="commit:def",
            semantic_key={"commit": "def456", "gates_sha": "gates-sha-1"},
            public={"commit": "def456", "dirty": False, "gates": ["unit:ok"],
                    "gates_sha": "gates-sha-1"},
        )
        self.assertNotEqual(first["semantic_id"], second["semantic_id"])

    def test_observation_semantic_excludes_result_and_run_identity(self):
        rule = POLICY["page"]["kinds"]["gate_run"]
        semantic = set(rule["semantic_fields"])
        decision = set(rule["decision_fields"])
        self.assertEqual(semantic, {"commit", "gates_sha"})
        self.assertFalse(semantic & decision)
        for result_key in ("dirty", "gates", "status", "outcome", "result_ref"):
            self.assertNotIn(result_key, semantic)
        for run_key in ("holder", "run_id", "seat", "backend"):
            self.assertNotIn(run_key, semantic)

    def test_observation_run_identity_only_in_public(self):
        """fixture-only 观察 kind：holder 变（运行身份）sid/dh 不变；result 变 dh 变。"""
        policy = copy.deepcopy(POLICY)
        policy["page"]["kinds"]["probe_run"] = {
            "semantic_fields": ["commit"],
            "decision_fields": ["result"],
            "public_fields": ["commit", "holder", "result"],
            "sensitive_fields": [],
            "merge_mode": "observation",
            "human_by_required": False,
            "ref_prefixes": ["commit"],
        }
        base = dict(
            kind="probe_run", entity_key="probe:1",
            semantic_key={"commit": "abc123"}, decision={"result": "ok"},
            public={"commit": "abc123", "holder": "ZCode", "result": "ok"},
            commitment=None, content_ref=None, refs=("commit:abc123",),
            parents=(PG1,), by="gate", via="probe.py", ts=TS, batch_id="batch:b1",
        )
        first = build_page(policy=policy, **base)

        moved = build_page(policy=policy, **dict(
            base, public={"commit": "abc123", "holder": "mcode", "result": "ok"}))
        self.assertEqual(first["semantic_id"], moved["semantic_id"])
        self.assertEqual(first["decision_hash"], moved["decision_hash"])
        self.assertNotEqual(first[PAGE_ID_FIELD], moved[PAGE_ID_FIELD])

        different_result = build_page(policy=policy, **dict(
            base, decision={"result": "fail"},
            public={"commit": "abc123", "holder": "ZCode", "result": "fail"}))
        self.assertEqual(first["semantic_id"], different_result["semantic_id"])
        self.assertNotEqual(first["decision_hash"], different_result["decision_hash"])

    def test_observation_overlapping_semantic_and_decision_rejected(self):
        policy = copy.deepcopy(POLICY)
        rule = policy["page"]["kinds"]["gate_run"]
        rule["semantic_fields"] = ["commit", "gates_sha", "dirty"]
        with self.assertRaises(PageLedgerError):
            build_page(
                policy=policy, kind="gate_run", entity_key="commit:abc",
                semantic_key={"commit": "abc123", "gates_sha": "gates-sha-1",
                              "dirty": False},
                decision={"dirty": False, "gates": ["unit:ok"]},
                public={"commit": "abc123", "dirty": False, "gates": ["unit:ok"],
                        "gates_sha": "gates-sha-1"},
                commitment=None, content_ref=None, refs=(), parents=(PG1,),
                by="gate", via="gates.py", ts=TS, batch_id="batch:b1",
            )


class TestPublicClosure(unittest.TestCase):
    """三型：public 闭集与 ID 重算。"""

    def test_missing_public_field_rejected(self):
        public = {"commit": "abc123", "dirty": False, "gates": ["unit:ok"]}
        with self.assertRaises(PageLedgerError):
            gate_page(public=public)

    def test_extra_public_field_rejected(self):
        public = {"commit": "abc123", "dirty": False, "gates": ["unit:ok"],
                  "gates_sha": "gates-sha-1", "leak": "x"}
        with self.assertRaises(PageLedgerError):
            gate_page(public=public)

    def test_validate_detects_extra_public_field(self):
        page = gate_page()
        page["public"]["leak"] = "x"
        problems = validate_page(page, POLICY)
        self.assertTrue(any("public" in problem for problem in problems))

    def test_validate_detects_missing_public_field(self):
        page = gate_page()
        del page["public"]["commit"]
        problems = validate_page(page, POLICY)
        self.assertTrue(any("public" in problem for problem in problems))

    def test_tampered_semantic_value_red(self):
        page = gate_page()
        page["public"]["commit"] = "tampered"
        problems = validate_page(page, POLICY)
        self.assertTrue(any("semantic_id" in problem for problem in problems))
        self.assertTrue(any("page_id" in problem for problem in problems))

    def test_tampered_decision_value_red(self):
        page = gate_page()
        page["public"]["dirty"] = True
        problems = validate_page(page, POLICY)
        self.assertTrue(any("decision_hash" in problem for problem in problems))
        self.assertTrue(any("page_id" in problem for problem in problems))

    def test_forged_ids_red(self):
        page = gate_page()
        page["semantic_id"] = "sid:" + "0" * 64
        page[PAGE_ID_FIELD] = "pg:" + "0" * 64
        problems = validate_page(page, POLICY)
        self.assertTrue(any("semantic_id" in problem for problem in problems))
        self.assertTrue(any("page_id" in problem for problem in problems))

    def test_unknown_kind_and_field_red(self):
        page = gate_page()
        page["kind"] = "zombie"
        problems = validate_page(page, POLICY)
        self.assertTrue(any("kind" in problem for problem in problems))
        page = gate_page()
        page["extra_field"] = 1
        problems = validate_page(page, POLICY)
        self.assertTrue(any("字段越闭集" in problem for problem in problems))

    def test_validate_non_dict(self):
        self.assertEqual(validate_page("nope", POLICY), ["页必须是对象"])


class TestBuildFieldClosures(unittest.TestCase):
    """build_page 对 semantic_key／decision 的字段闭集与 public 一致性。"""

    def test_semantic_missing_key_rejected(self):
        with self.assertRaises(PageLedgerError):
            gate_page(semantic_key={"commit": "abc123"})

    def test_semantic_extra_key_rejected(self):
        with self.assertRaises(PageLedgerError):
            gate_page(semantic_key={"commit": "abc123",
                                    "gates_sha": "gates-sha-1", "zombie": 1})

    def test_semantic_value_mismatch_public_rejected(self):
        with self.assertRaises(PageLedgerError):
            gate_page(semantic_key={"commit": "different",
                                    "gates_sha": "gates-sha-1"})

    def test_decision_missing_key_rejected(self):
        with self.assertRaises(PageLedgerError):
            gate_page(decision={"dirty": False})

    def test_decision_extra_key_rejected(self):
        with self.assertRaises(PageLedgerError):
            gate_page(decision={"dirty": False, "gates": ["unit:ok"], "zombie": 1})

    def test_decision_none_when_required_rejected(self):
        with self.assertRaises(PageLedgerError):
            gate_page(decision=None)

    def test_decision_field_outside_public_rejected(self):
        policy = copy.deepcopy(POLICY)
        policy["page"]["kinds"]["gate_run"]["decision_fields"] = [
            "dirty", "gates", "secret",
        ]
        with self.assertRaises(PageLedgerError) as ctx:
            build_page(
                policy=policy, kind="gate_run", entity_key="commit:abc",
                semantic_key={"commit": "abc123", "gates_sha": "gates-sha-1"},
                decision={"dirty": False, "gates": ["unit:ok"], "secret": "s"},
                public={"commit": "abc123", "dirty": False, "gates": ["unit:ok"],
                        "gates_sha": "gates-sha-1"},
                commitment=None, content_ref=None, refs=(), parents=(PG1,),
                by="gate", via="gates.py", ts=TS, batch_id="batch:b1",
            )
        self.assertIn("public 闭集", str(ctx.exception))

    def test_semantic_key_formula_collision_rejected(self):
        policy = copy.deepcopy(POLICY)
        policy["page"]["kinds"]["gate_run"]["semantic_fields"] = ["kind", "commit"]
        policy["page"]["kinds"]["gate_run"]["public_fields"] = [
            "kind", "commit", "dirty", "gates", "gates_sha",
        ]
        with self.assertRaises(PageLedgerError) as ctx:
            build_page(
                policy=policy, kind="gate_run", entity_key="commit:abc",
                semantic_key={"kind": "gate_run", "commit": "abc123"},
                decision={"dirty": False, "gates": ["unit:ok"]},
                public={"kind": "gate_run", "commit": "abc123", "dirty": False,
                        "gates": ["unit:ok"], "gates_sha": "gates-sha-1"},
                commitment=None, content_ref=None, refs=(), parents=(PG1,),
                by="gate", via="gates.py", ts=TS, batch_id="batch:b1",
            )
        self.assertIn("ID 公式键", str(ctx.exception))

    def test_unknown_kind_rejected(self):
        with self.assertRaises(PageLedgerError):
            build_page(
                policy=POLICY, kind="zombie", entity_key="x",
                semantic_key={}, decision=None, public={},
                commitment=None, content_ref=None, by="gate", via="x",
                ts=TS, batch_id="batch:b1",
            )

    def test_decision_none_allowed_when_no_decision_fields(self):
        policy = copy.deepcopy(POLICY)
        policy["page"]["kinds"]["nil_kind"] = {
            "semantic_fields": ["entity"],
            "decision_fields": [],
            "public_fields": ["entity"],
            "sensitive_fields": [],
            "merge_mode": "decision",
            "human_by_required": False,
        }
        page = build_page(
            policy=policy, kind="nil_kind", entity_key="nil:1",
            semantic_key={"entity": "e"}, decision=None,
            public={"entity": "e"}, commitment=None, content_ref=None,
            refs=(), parents=(PG1,), by="ci", via="unit.py", ts=TS,
            batch_id="batch:b1",
        )
        self.assertIsNone(page["decision_hash"])
        self.assertEqual(validate_page(page, policy), [])


class TestOrdering(unittest.TestCase):
    """四型：refs／parents／resolves 排序去重。"""

    def test_refs_normalized(self):
        page = gate_page(refs=("gates_sha:z", "commit:a", "commit:a"))
        self.assertEqual(page["refs"], ["commit:a", "gates_sha:z"])
        self.assertEqual(validate_page(page, POLICY), [])

    def test_parents_normalized(self):
        page = checkpoint_page(parents=(PG2, PG1))
        self.assertEqual(page["parents"], [PG1, PG2])
        self.assertEqual(validate_page(page, POLICY), [])

    def test_resolves_normalized(self):
        page = conflict_page(resolves=(PG2, PG1))
        self.assertEqual(page["resolves"], [PG1, PG2])
        self.assertEqual(validate_page(page, POLICY), [])

    def test_derived_from_list_normalized(self):
        page = gate_page(derived_from=(PG2, PG1))
        self.assertEqual(page["derived_from"], [PG1, PG2])
        self.assertEqual(validate_page(page, POLICY), [])
        scalar = gate_page(derived_from=PG1)
        self.assertEqual(scalar["derived_from"], PG1)
        self.assertEqual(validate_page(scalar, POLICY), [])

    def test_unsorted_refs_red(self):
        page = gate_page()
        page["refs"] = ["gates_sha:gates-sha-1", "commit:a"]
        problems = validate_page(page, POLICY)
        self.assertTrue(any("未按字典序排序" in problem for problem in problems))

    def test_duplicate_refs_red(self):
        page = gate_page()
        page["refs"] = ["commit:a", "commit:a"]
        problems = validate_page(page, POLICY)
        self.assertTrue(any("重复" in problem for problem in problems))

    def test_empty_parents_non_genesis_rejected(self):
        with self.assertRaises(PageLedgerError):
            gate_page(parents=())

    def test_genesis_parents_must_be_empty(self):
        with self.assertRaises(PageLedgerError):
            genesis_page(parents=(PG1,))


class TestFormats(unittest.TestCase):
    """五型：by／via／ts／batch_id／origin／v／承诺字段格式负例。"""

    def test_bad_ts_rejected(self):
        for bad in (
            "2026-12-03 00:00:00Z",
            "2026-12-03T00:00:00",
            "2026-12-03T00:00:00+00:00",
            "2026-13-03T00:00:00Z",
            "2026-02-30T00:00:00Z",
            "2026-12-03t00:00:00z",
            123,
        ):
            with self.assertRaises(PageLedgerError, msg=repr(bad)):
                gate_page(ts=bad)

    def test_bad_via_rejected(self):
        for bad in ("", "   ", None):
            with self.assertRaises(PageLedgerError, msg=repr(bad)):
                gate_page(via=bad)

    def test_bad_by_rejected(self):
        with self.assertRaises(PageLedgerError):
            gate_page(by="stranger")
        page = gate_page()
        page["by"] = "stranger"
        self.assertTrue(any("by" in problem for problem in validate_page(page, POLICY)))

    def test_human_by_required(self):
        # human_by_required=true：genesis／conflict_resolved 的 by 用非人 "gate" 必红。
        with self.assertRaises(PageLedgerError):
            conflict_page(by="gate")
        with self.assertRaises(PageLedgerError):
            genesis_page(by="gate")
        self.assertEqual(validate_page(conflict_page(), POLICY), [])
        self.assertEqual(validate_page(genesis_page(), POLICY), [])
        # human_by_required=false：用 "gate" 应过。
        page = gate_page(by="gate")
        self.assertEqual(page["by"], "gate")
        self.assertEqual(validate_page(page, POLICY), [])

    def test_on_behalf_of_must_be_human(self):
        with self.assertRaises(PageLedgerError):
            gate_page(on_behalf_of="ZCode")
        page = gate_page(on_behalf_of="moc")
        self.assertEqual(page["on_behalf_of"], "moc")
        self.assertEqual(validate_page(page, POLICY), [])

    def test_bad_batch_id_rejected(self):
        for bad in ("b1", "batch:", "batch:   ", None, 123):
            with self.assertRaises(PageLedgerError, msg=repr(bad)):
                gate_page(batch_id=bad)

    def test_control_batch_only_for_control_pages(self):
        with self.assertRaises(PageLedgerError):
            checkpoint_page(batch_id="batch:b1")
        with self.assertRaises(PageLedgerError):
            gate_page(batch_id="batch:control")

    def test_bad_origin_rejected_legacy_accepted(self):
        with self.assertRaises(PageLedgerError):
            gate_page(origin="offline")
        page = gate_page(origin="legacy")
        self.assertEqual(page["origin"], "legacy")
        self.assertEqual(validate_page(page, POLICY), [])

    def test_commitment_valid_pair(self):
        page = gate_page(commitment=CM, content_ref=DR)
        self.assertEqual(page["commitment"], CM)
        self.assertEqual(page["content_ref"], DR)
        self.assertEqual(validate_page(page, POLICY), [])

    def test_commitment_mismatched_pair_rejected(self):
        with self.assertRaises(PageLedgerError):
            gate_page(commitment=CM, content_ref="dr:" + "2" * 64)

    def test_commitment_bad_format_rejected(self):
        for bad_cm, bad_dr in (
            ("cm:xyz", "dr:" + "1" * 64),
            (CM, "dr:xyz"),
            ("xx:" + "1" * 64, "dr:" + "1" * 64),
        ):
            with self.assertRaises(PageLedgerError):
                gate_page(commitment=bad_cm, content_ref=bad_dr)

    def test_commitment_must_pair(self):
        with self.assertRaises(PageLedgerError):
            gate_page(commitment=CM, content_ref=None)
        with self.assertRaises(PageLedgerError):
            gate_page(commitment=None, content_ref=DR)

    def test_refs_prefix_closed_set(self):
        # 前缀必须精确到「prefix:」：裸前缀 "run" 不得放行 "runtime:..."／"runx:..."。
        for bad in ("bogus:1", "runtime:1", "runx:1"):
            with self.assertRaises(PageLedgerError, msg=bad):
                gate_page(refs=(bad,))
        page = gate_page(refs=("run:tb-1",))
        self.assertEqual(page["refs"], ["run:tb-1"])
        self.assertEqual(validate_page(page, POLICY), [])

    def test_validate_reds_for_mutated_formats(self):
        cases = {
            "v": ("page-v9", "v"),
            "origin": ("offline", "origin"),
            "batch_id": ("nope", "batch_id"),
            "ts": ("2026-12-03 00:00:00Z", "ts"),
        }
        for field, (value, marker) in cases.items():
            page = gate_page()
            page[field] = value
            problems = validate_page(page, POLICY)
            self.assertTrue(
                any(marker in problem for problem in problems),
                msg=f"{field}: {problems}",
            )

    def test_validate_missing_required_field(self):
        page = gate_page()
        del page["via"]
        problems = validate_page(page, POLICY)
        self.assertTrue(any("缺必填字段" in problem for problem in problems))

    def test_validate_null_on_behalf_of_red(self):
        page = gate_page()
        page["on_behalf_of"] = None
        problems = validate_page(page, POLICY)
        self.assertTrue(any("on_behalf_of" in problem for problem in problems))


class TestAllKinds(unittest.TestCase):
    """七型：九 kind 各出一张最小合法页全绿。"""

    def test_each_kind_valid(self):
        for kind, builder in BUILDERS.items():
            page = builder()
            self.assertEqual(validate_page(page, POLICY), [], msg=kind)
            self.assertEqual(
                set(page["public"]),
                set(POLICY["page"]["kinds"][kind]["public_fields"]),
                msg=kind,
            )
            self.assertEqual(
                page[PAGE_ID_FIELD],
                compute_page_id(page_body(page)),
                msg=kind,
            )

    def test_sid_and_dh_formulas(self):
        page = gate_page()
        expected_sid = "sid:" + sha256_hex(canonical_json({
            "kind": "gate_run",
            "entity_key": "commit:abc",
            "commit": "abc123",
            "gates_sha": "gates-sha-1",
        }))
        expected_dh = "dh:" + sha256_hex(canonical_json({
            "kind": "gate_run",
            "dirty": False,
            "gates": ["unit:ok"],
        }))
        self.assertEqual(page["semantic_id"], expected_sid)
        self.assertEqual(page["decision_hash"], expected_dh)

    def test_versions_uniform(self):
        for kind, builder in BUILDERS.items():
            self.assertEqual(builder()["v"], "page-v1", msg=kind)


if __name__ == "__main__":
    unittest.main()

"""活页账 v1 DAG 考题面（test_page_ledger_dag）——父指针结构七型。

七型（C 席验收口径，spec-page-ledger-v1.md §6／§13）：
  一、parents 原样取父、ancestors 闭包（含缺失父 ID、环上终止、不含自身）；
  二、is_ancestor 双向判、自比不算祖先；
  三、heads 只看 parents（derived_from／attests／supersedes／resolves／rerun_of 不参与）；
  四、validate：父缺失／环／非 genesis 空父（另含 §6 五个页引用字段的存在性与无环）；
  五、union：按 page_id 并集、同字节去重、同 ID 异字节抛、返回按 page_id 排序；
  六、坏输入 fail-closed（单页当序列、缺 page_id、非对象）；
  七、本件同时为同席其余考题面（冲突／清单检查点／工作）提供页构夹具（真政策件）。

跑法（PY312 绝对路径；从 runtime 跑）：
  python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path


from page_ledger import dag  # noqa: E402
from page_ledger.errors import PageLedgerError  # noqa: E402
from page_ledger.page import build_page  # noqa: E402
from page_ledger.policy import load_policy  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))

POLICY = load_policy()
TS = "2026-12-03T00:00:00Z"
TS2 = "2026-12-03T00:00:01Z"
TS3 = "2026-12-03T00:00:02Z"
TS4 = "2026-12-03T00:00:03Z"
TS5 = "2026-12-03T00:00:04Z"
AR = "ar:" + "a" * 64
SR = "sr:" + "c" * 64
PR = "pr:" + "d" * 64
WK = "wk:" + "b" * 64
PG_A = "pg:" + "1" * 64
PG_B = "pg:" + "2" * 64
PG_C = "pg:" + "3" * 64
PG_G = "pg:" + "4" * 64


def page_id(page: dict) -> str:
    return page["page_id"]


def make_genesis() -> dict:
    return build_page(
        kind="genesis",
        entity_key=AR,
        semantic_key={"archive_root": AR},
        decision={"archive_root": AR, "archive_page_count": 0},
        public={"archive_root": AR, "archive_page_count": 0,
                "ledger_version": "page-v1", "created_at": TS},
        commitment=None,
        content_ref=None,
        parents=(),
        by="moc",
        via="migrate.py",
        ts=TS,
        batch_id="batch:control",
        policy=POLICY,
    )


def make_gate(parents, *, commit="c1", gates_sha="gs1", gates=("unit:ok",),
              dirty=False, ts=TS, batch_id="batch:b1", by="gate", via="gates.py",
              derived_from=None) -> dict:
    public = {
        "commit": commit,
        "dirty": dirty,
        "gates": list(gates),
        "gates_sha": gates_sha,
    }
    decision = {"dirty": dirty, "gates": list(gates)}
    return build_page(
        kind="gate_run",
        entity_key=f"commit:{commit}",
        semantic_key={"commit": commit, "gates_sha": gates_sha},
        decision=decision,
        public=public,
        commitment=None,
        content_ref=None,
        parents=parents,
        derived_from=derived_from,
        by=by,
        via=via,
        ts=ts,
        batch_id=batch_id,
        policy=POLICY,
    )


def make_lease(parents, *, lease_id="l1", event="granted", branch="main",
               base_commit="abc", holder="ZCode", run_id="run-1",
               ts=TS, batch_id="batch:b1") -> dict:
    public = {
        "lease_id": lease_id,
        "event": event,
        "branch": branch,
        "base_commit": base_commit,
        "holder": holder,
        "run_id": run_id,
    }
    decision = {
        "lease_id": lease_id,
        "event": event,
        "branch": branch,
        "base_commit": base_commit,
    }
    return build_page(
        kind="lease_event",
        entity_key=f"lease:{lease_id}",
        semantic_key={"lease_id": lease_id, "event": event},
        decision=decision,
        public=public,
        commitment=None,
        content_ref=None,
        parents=parents,
        by="lease",
        via="lease.py",
        ts=ts,
        batch_id=batch_id,
        policy=POLICY,
    )


def make_taskbook(parents, *, run_id="r1", event="merged", branch="main",
                  spec_sha256="spec-sha", backend="codex", seat="B",
                  ts=TS, batch_id="batch:b1") -> dict:
    public = {
        "run_id": run_id,
        "event": event,
        "branch": branch,
        "spec_sha256": spec_sha256,
        "backend": backend,
        "seat": seat,
    }
    decision = {"run_id": run_id, "event": event}
    return build_page(
        kind="taskbook_run",
        entity_key=f"run:{run_id}",
        semantic_key={"run_id": run_id, "event": event},
        decision=decision,
        public=public,
        commitment=None,
        content_ref=None,
        parents=parents,
        by="taskbook",
        via="taskbook.py",
        ts=ts,
        batch_id=batch_id,
        policy=POLICY,
    )


def make_dispatch(parents, *, wk=WK, intent_id="int-1", lease_id="l1",
                  fence=1, status="active", ts=TS, batch_id="batch:b1") -> dict:
    public = {
        "work_key": wk,
        "intent_id": intent_id,
        "lease_id": lease_id,
        "fence": fence,
        "status": status,
    }
    decision = {
        "work_key": wk,
        "lease_id": lease_id,
        "fence": fence,
        "status": status,
    }
    return build_page(
        kind="work_dispatch",
        entity_key=wk,
        semantic_key={"work_key": wk},
        decision=decision,
        public=public,
        commitment=None,
        content_ref=None,
        parents=parents,
        by="worker",
        via="work.py",
        ts=ts,
        batch_id=batch_id,
        policy=POLICY,
    )


def make_result(parents, *, wk=WK, outcome="done", result_ref="commit:abc",
                commit="abc", ts=TS, batch_id="batch:b1") -> dict:
    public = {
        "work_key": wk,
        "outcome": outcome,
        "result_ref": result_ref,
        "commit": commit,
    }
    decision = {
        "work_key": wk,
        "outcome": outcome,
        "result_ref": result_ref,
    }
    return build_page(
        kind="work_result",
        entity_key=wk,
        semantic_key={"work_key": wk},
        decision=decision,
        public=public,
        commitment=None,
        content_ref=None,
        parents=parents,
        by="worker",
        via="work.py",
        ts=ts,
        batch_id=batch_id,
        policy=POLICY,
    )


def minimal_page(pid: str, kind: str, parents, **extra) -> dict:
    page = {"page_id": pid, "kind": kind, "parents": list(parents)}
    page.update(extra)
    return page


class DAGFactsTest(unittest.TestCase):
    """一、二：父指针事实与祖先闭包。"""

    def setUp(self) -> None:
        self.g = make_genesis()
        self.g1 = make_gate((page_id(self.g),), commit="c1")
        self.g2 = make_gate((page_id(self.g1),), commit="c2")

    def test_parents_returns_list(self) -> None:
        self.assertEqual(dag.parents(self.g1), [page_id(self.g)])
        page = minimal_page(PG_A, "gate_run", (PG_B,))
        self.assertEqual(dag.parents(page), [PG_B])

    def test_ancestors_chain(self) -> None:
        pages = [self.g, self.g1, self.g2]
        self.assertEqual(dag.ancestors(pages, page_id(self.g2)),
                         {page_id(self.g1), page_id(self.g)})
        self.assertEqual(dag.ancestors(pages, page_id(self.g1)), {page_id(self.g)})
        self.assertEqual(dag.ancestors(pages, page_id(self.g)), set())

    def test_ancestors_missing_page_is_empty(self) -> None:
        self.assertEqual(dag.ancestors([self.g1], PG_A), set())

    def test_ancestors_includes_missing_parent_id(self) -> None:
        orphan = make_gate((PG_A,), commit="c-orphan")
        self.assertEqual(dag.ancestors([orphan], page_id(orphan)), {PG_A})

    def test_ancestors_terminates_on_cycle_and_excludes_self(self) -> None:
        a = minimal_page(PG_A, "gate_run", (PG_B,))
        b = minimal_page(PG_B, "gate_run", (PG_A,))
        self.assertEqual(dag.ancestors([a, b], PG_A), {PG_B})
        self.assertEqual(dag.ancestors([a, b], PG_B), {PG_A})

    def test_is_ancestor(self) -> None:
        pages = [self.g, self.g1, self.g2]
        self.assertTrue(dag.is_ancestor(pages, page_id(self.g), page_id(self.g2)))
        self.assertTrue(dag.is_ancestor(pages, page_id(self.g1), page_id(self.g2)))
        self.assertFalse(dag.is_ancestor(pages, page_id(self.g2), page_id(self.g)))
        self.assertFalse(dag.is_ancestor(pages, page_id(self.g), page_id(self.g)))


class DAGHeadsTest(unittest.TestCase):
    """三：头只看 parents；引用字段不参与。"""

    def setUp(self) -> None:
        self.g = make_genesis()
        self.g1 = make_gate((page_id(self.g),), commit="c1")

    def test_heads_chain(self) -> None:
        g2 = make_gate((page_id(self.g1),), commit="c2")
        self.assertEqual(dag.heads([self.g, self.g1, g2]), [page_id(g2)])

    def test_heads_branch(self) -> None:
        b1 = make_gate((page_id(self.g1),), commit="c3")
        b2 = make_gate((page_id(self.g1),), commit="c4")
        self.assertEqual(dag.heads([self.g, self.g1, b1, b2]),
                         sorted([page_id(b1), page_id(b2)]))

    def test_heads_ignore_non_parent_refs(self) -> None:
        b1 = make_gate((page_id(self.g),), commit="c5")
        b2 = make_gate((page_id(self.g),), commit="c6",
                       derived_from=page_id(b1))
        self.assertEqual(dag.heads([self.g, b1, b2]),
                         sorted([page_id(b1), page_id(b2)]))
        self.assertNotIn(page_id(self.g), dag.heads([self.g, b1, b2]))

    def test_heads_dedup_identical_pages(self) -> None:
        self.assertEqual(dag.heads([self.g1, self.g1]), [page_id(self.g1)])


class DAGValidateTest(unittest.TestCase):
    """四：父缺失／环／非 genesis 空父／页引用存在性与无环。"""

    def test_valid_chain_green(self) -> None:
        g = make_genesis()
        g1 = make_gate((page_id(g),), commit="c1")
        g2 = make_gate((page_id(g1),), commit="c2")
        self.assertEqual(dag.validate([g, g1, g2]), [])

    def test_missing_parent_red(self) -> None:
        orphan = make_gate((PG_A,), commit="c1")
        problems = dag.validate([orphan])
        self.assertTrue(any("父缺失" in problem for problem in problems), problems)

    def test_parent_cycle_red(self) -> None:
        a = minimal_page(PG_A, "gate_run", (PG_B,))
        b = minimal_page(PG_B, "gate_run", (PG_A,))
        problems = dag.validate([a, b])
        self.assertTrue(any("环" in problem for problem in problems), problems)

    def test_self_parent_cycle_red(self) -> None:
        a = minimal_page(PG_A, "gate_run", (PG_A,))
        problems = dag.validate([a])
        self.assertTrue(any("环" in problem for problem in problems), problems)

    def test_non_genesis_empty_parents_red(self) -> None:
        a = minimal_page(PG_A, "gate_run", ())
        problems = dag.validate([a])
        self.assertTrue(any("非 genesis 空父" in problem for problem in problems), problems)

    def test_genesis_empty_parents_green(self) -> None:
        g = minimal_page(PG_G, "genesis", ())
        self.assertEqual(dag.validate([g]), [])

    def test_missing_page_id_red(self) -> None:
        problems = dag.validate([{"kind": "gate_run", "parents": []}])
        self.assertTrue(problems)

    def test_optional_ref_missing_red(self) -> None:
        g = make_genesis()
        page = make_gate((page_id(g),), commit="c1", derived_from=PG_A)
        problems = dag.validate([g, page])
        self.assertTrue(any("引用缺失" in problem for problem in problems), problems)

    def test_optional_ref_cycle_red(self) -> None:
        g = minimal_page(PG_G, "genesis", ())
        a = minimal_page(PG_A, "gate_run", (PG_G,), derived_from=PG_B)
        b = minimal_page(PG_B, "gate_run", (PG_G,), derived_from=PG_A)
        problems = dag.validate([g, a, b])
        self.assertTrue(any("环" in problem for problem in problems), problems)

    def test_duplicate_same_id_different_bytes_red(self) -> None:
        g = make_genesis()
        g1 = make_gate((page_id(g),), commit="c1")
        tampered = dict(g1)
        tampered["public"] = dict(g1["public"])
        tampered["public"]["commit"] = "c-tampered"
        problems = dag.validate([g1, tampered])
        self.assertTrue(any("同 page_id 异字节" in problem for problem in problems), problems)

    def test_non_sequence_red(self) -> None:
        self.assertTrue(dag.validate({"page_id": PG_A}))


class DAGUnionTest(unittest.TestCase):
    """五：并集、去重、异字节拒、排序。"""

    def setUp(self) -> None:
        self.g = make_genesis()
        self.g1 = make_gate((page_id(self.g),), commit="c1")
        self.g2 = make_gate((page_id(self.g1),), commit="c2")
        self.g3 = make_gate((page_id(self.g2),), commit="c3")

    def test_union_disjoint(self) -> None:
        merged = dag.union([self.g, self.g1], [self.g2, self.g3])
        self.assertEqual([page_id(page) for page in merged],
                         sorted(page_id(page) for page in
                                [self.g, self.g1, self.g2, self.g3]))

    def test_union_overlap_dedups(self) -> None:
        merged = dag.union([self.g, self.g1], [self.g1, self.g2])
        self.assertEqual(len(merged), 3)
        self.assertEqual(len({page_id(page) for page in merged}), 3)

    def test_union_same_id_different_bytes_raises(self) -> None:
        tampered = dict(self.g1)
        tampered["public"] = dict(self.g1["public"])
        tampered["public"]["dirty"] = True
        with self.assertRaises(PageLedgerError):
            dag.union([self.g1], [tampered])

    def test_union_single_page_rejected_as_sequence(self) -> None:
        with self.assertRaises(PageLedgerError):
            dag.union(self.g, [])


if __name__ == "__main__":
    unittest.main()

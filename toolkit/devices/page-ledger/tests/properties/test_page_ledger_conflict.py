"""活页账 v1 冲突考题面（test_page_ledger_conflict）——并发异决定、事件终局对、work、裁决。

七型（C 席验收口径，spec-page-ledger-v1.md §7／§13）：
  一、gate 同 commit 同 gates_sha 的 reject/ok 并发 ⇒ 冲突（同 sid 异 dh）；
  二、顺序版（后者为前者后代）不同决定 ⇒ 不冲突；同决定并发 ⇒ 不冲突；
  三、lease returned/cancelled、taskbook merged/cancelled 按 conflict_pairs 判冲突；
  四、work 同 work_key 多 active 不同 fence、并发结果不同 outcome ⇒ 冲突；
  五、裁决页 resolves 覆盖双方且是双方后代 ⇒ 已裁；缺一方或非后代 ⇒ 仍未裁红；
  六、冲突键：通用＝semantic_id、事件对＝entity_key、work＝work_key；
  七、裁决页自身合规（页模型校验绿、resolves 排序去重）。

跑法（PY312 绝对路径；从 runtime 跑）：
  python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path


from page_ledger.conflict import (  # noqa: E402
    build_resolution, conflicts, unresolved,
)
from page_ledger.errors import PageLedgerError  # noqa: E402
from page_ledger.page import validate_page  # noqa: E402

from tests.test_page_ledger_dag import (  # noqa: E402
    POLICY, TS, TS2, WK, make_dispatch, make_gate, make_genesis, make_lease,
    make_result, make_taskbook, page_id,
)
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))


def _ids(entry: dict) -> set[str]:
    return set(entry["pages"])


class GenericConflictTest(unittest.TestCase):
    """一、二：observation 通用规则（同 sid／并发／异 dh）。"""

    def setUp(self) -> None:
        self.g = make_genesis()
        self.ok = make_gate((page_id(self.g),), commit="c1", gates_sha="gs1",
                            gates=("unit:ok",), dirty=False)
        self.reject = make_gate((page_id(self.g),), commit="c1", gates_sha="gs1",
                                gates=("unit:reject",), dirty=False)

    def test_same_point_reject_ok_conflicts(self) -> None:
        self.assertEqual(self.ok["semantic_id"], self.reject["semantic_id"])
        self.assertNotEqual(self.ok["decision_hash"], self.reject["decision_hash"])
        entries = conflicts([self.g, self.ok, self.reject], POLICY)
        self.assertEqual(len(entries), 1, entries)
        entry = entries[0]
        self.assertEqual(entry["key"], self.ok["semantic_id"])
        self.assertEqual(_ids(entry), {page_id(self.ok), page_id(self.reject)})
        self.assertIn("semantic_id", entry["reason"])

    def test_unresolved_red_then_resolution_green(self) -> None:
        reds = unresolved([self.g, self.ok, self.reject], POLICY)
        self.assertTrue(any("未裁冲突" in red for red in reds), reds)
        entry = conflicts([self.g, self.ok, self.reject], POLICY)[0]
        resolution = build_resolution(
            conflict_key=entry["key"],
            resolved_pages=[page_id(self.ok), page_id(self.reject)],
            chosen=page_id(self.ok),
            by="moc",
            via="adjudicate.py",
            ts=TS2,
            batch_id="batch:b2",
            parents=[page_id(self.ok), page_id(self.reject)],
            policy=POLICY,
        )
        self.assertEqual(validate_page(resolution, POLICY), [])
        self.assertEqual(resolution["resolves"],
                         sorted([page_id(self.ok), page_id(self.reject)]))
        self.assertEqual(
            unresolved([self.g, self.ok, self.reject, resolution], POLICY), [])

    def test_resolution_missing_one_page_still_red(self) -> None:
        entry = conflicts([self.g, self.ok, self.reject], POLICY)[0]
        resolution = build_resolution(
            conflict_key=entry["key"],
            resolved_pages=[page_id(self.ok)],
            chosen=page_id(self.ok),
            by="moc",
            via="adjudicate.py",
            ts=TS2,
            batch_id="batch:b2",
            parents=[page_id(self.ok), page_id(self.reject)],
            policy=POLICY,
        )
        reds = unresolved([self.g, self.ok, self.reject, resolution], POLICY)
        self.assertTrue(any("未裁冲突" in red for red in reds), reds)

    def test_resolution_not_descendant_still_red(self) -> None:
        entry = conflicts([self.g, self.ok, self.reject], POLICY)[0]
        resolution = build_resolution(
            conflict_key=entry["key"],
            resolved_pages=[page_id(self.ok), page_id(self.reject)],
            chosen=page_id(self.ok),
            by="moc",
            via="adjudicate.py",
            ts=TS2,
            batch_id="batch:b2",
            parents=[page_id(self.reject)],
            policy=POLICY,
        )
        reds = unresolved([self.g, self.ok, self.reject, resolution], POLICY)
        self.assertTrue(any("未裁冲突" in red for red in reds), reds)

    def test_sequential_different_decision_not_conflict(self) -> None:
        later = make_gate((page_id(self.ok),), commit="c1", gates_sha="gs1",
                          gates=("unit:reject",), dirty=False)
        self.assertEqual(conflicts([self.g, self.ok, later], POLICY), [])
        self.assertEqual(unresolved([self.g, self.ok, later], POLICY), [])

    def test_concurrent_identical_decision_not_conflict(self) -> None:
        twin = make_gate((page_id(self.g),), commit="c1", gates_sha="gs1",
                         gates=("unit:ok",), dirty=False, ts=TS2)
        self.assertNotEqual(page_id(twin), page_id(self.ok))
        self.assertEqual(twin["semantic_id"], self.ok["semantic_id"])
        self.assertEqual(twin["decision_hash"], self.ok["decision_hash"])
        self.assertEqual(conflicts([self.g, self.ok, twin], POLICY), [])

    def test_resolution_page_must_be_human(self) -> None:
        with self.assertRaises(PageLedgerError):
            build_resolution(
                conflict_key="conflict:x",
                resolved_pages=[page_id(self.ok), page_id(self.reject)],
                chosen=page_id(self.ok),
                by="gate",
                via="adjudicate.py",
                ts=TS2,
                batch_id="batch:b2",
                parents=[page_id(self.ok), page_id(self.reject)],
                policy=POLICY,
            )


class EventPairConflictTest(unittest.TestCase):
    """三：lease/taskbook 终局事件对（sid 不同，通用规则看不见）。"""

    def setUp(self) -> None:
        self.g = make_genesis()

    def test_lease_returned_cancelled_conflict(self) -> None:
        returned = make_lease((page_id(self.g),), lease_id="l1", event="returned")
        cancelled = make_lease((page_id(self.g),), lease_id="l1", event="cancelled")
        entries = conflicts([self.g, returned, cancelled], POLICY)
        self.assertEqual(len(entries), 1, entries)
        entry = entries[0]
        self.assertEqual(entry["key"], "lease:l1")
        self.assertEqual(_ids(entry), {page_id(returned), page_id(cancelled)})
        self.assertIn("冲突事件对", entry["reason"])

    def test_lease_sequential_terminal_not_conflict(self) -> None:
        returned = make_lease((page_id(self.g),), lease_id="l1", event="returned")
        cancelled = make_lease((page_id(returned),), lease_id="l1", event="cancelled")
        self.assertEqual(conflicts([self.g, returned, cancelled], POLICY), [])

    def test_lease_returned_returned_not_pair(self) -> None:
        first = make_lease((page_id(self.g),), lease_id="l1", event="returned",
                           branch="main")
        second = make_lease((page_id(self.g),), lease_id="l1", event="returned",
                            branch="main", ts=TS2)
        entries = conflicts([self.g, first, second], POLICY)
        # 同事件同决定：不冲突；同事件异 branch 才走通用规则（此处非本型）。
        self.assertEqual(entries, [])

    def test_taskbook_merged_cancelled_conflict(self) -> None:
        merged = make_taskbook((page_id(self.g),), run_id="r1", event="merged")
        cancelled = make_taskbook((page_id(self.g),), run_id="r1", event="cancelled")
        entries = conflicts([self.g, merged, cancelled], POLICY)
        self.assertEqual(len(entries), 1, entries)
        self.assertEqual(entries[0]["key"], "run:r1")
        self.assertEqual(_ids(entries[0]), {page_id(merged), page_id(cancelled)})

    def test_taskbook_collected_cancelled_conflict(self) -> None:
        collected = make_taskbook((page_id(self.g),), run_id="r2", event="collected")
        cancelled = make_taskbook((page_id(self.g),), run_id="r2", event="cancelled")
        entries = conflicts([self.g, collected, cancelled], POLICY)
        self.assertEqual(len(entries), 1, entries)
        self.assertEqual(entries[0]["key"], "run:r2")


class WorkConflictTest(unittest.TestCase):
    """四：work 专门口径（多 active 不同 fence／并发结果不同 outcome）。"""

    def setUp(self) -> None:
        self.g = make_genesis()

    def test_active_different_fence_conflict(self) -> None:
        d1 = make_dispatch((page_id(self.g),), fence=1)
        d2 = make_dispatch((page_id(self.g),), fence=2)
        entries = conflicts([self.g, d1, d2], POLICY)
        self.assertEqual(len(entries), 1, entries)
        self.assertEqual(entries[0]["key"], WK)
        self.assertEqual(_ids(entries[0]), {page_id(d1), page_id(d2)})
        self.assertIn("fence", entries[0]["reason"])

    def test_active_same_fence_not_conflict(self) -> None:
        d1 = make_dispatch((page_id(self.g),), fence=1)
        d2 = make_dispatch((page_id(self.g),), fence=1, ts=TS2)
        self.assertEqual(conflicts([self.g, d1, d2], POLICY), [])

    def test_active_sequential_different_fence_not_conflict(self) -> None:
        d1 = make_dispatch((page_id(self.g),), fence=1)
        d2 = make_dispatch((page_id(d1),), fence=2)
        self.assertEqual(conflicts([self.g, d1, d2], POLICY), [])

    def test_results_different_outcome_conflict(self) -> None:
        r1 = make_result((page_id(self.g),), outcome="done", result_ref="commit:x")
        r2 = make_result((page_id(self.g),), outcome="failed", result_ref="commit:y")
        entries = conflicts([self.g, r1, r2], POLICY)
        self.assertEqual(len(entries), 1, entries)
        self.assertEqual(entries[0]["key"], WK)
        self.assertIn("outcome", entries[0]["reason"])

    def test_results_same_outcome_different_ref_not_conflict(self) -> None:
        r1 = make_result((page_id(self.g),), outcome="done", result_ref="commit:x")
        r2 = make_result((page_id(self.g),), outcome="done",
                         result_ref="commit:z", commit="z")
        self.assertEqual(conflicts([self.g, r1, r2], POLICY), [])

    def test_work_resolution_green(self) -> None:
        d1 = make_dispatch((page_id(self.g),), fence=1)
        d2 = make_dispatch((page_id(self.g),), fence=2)
        reds = unresolved([self.g, d1, d2], POLICY)
        self.assertTrue(any("未裁冲突" in red for red in reds), reds)
        entry = conflicts([self.g, d1, d2], POLICY)[0]
        resolution = build_resolution(
            conflict_key=entry["key"],
            resolved_pages=[page_id(d1), page_id(d2)],
            chosen=page_id(d2),
            by="moc",
            via="adjudicate.py",
            ts=TS2,
            batch_id="batch:b2",
            parents=[page_id(d1), page_id(d2)],
            policy=POLICY,
        )
        self.assertEqual(
            unresolved([self.g, d1, d2, resolution], POLICY), [])


class AdjudicationConflictTest(unittest.TestCase):
    """六：裁决页自身也受通用规则约束（同 conflict_key 并发异 chosen）。"""

    def test_two_concurrent_resolutions_conflict(self) -> None:
        g = make_genesis()
        r1 = build_resolution(
            conflict_key="conflict:x",
            resolved_pages=[page_id(g)],
            chosen="commit:a",
            by="moc",
            via="adjudicate.py",
            ts=TS,
            batch_id="batch:b2",
            parents=[page_id(g)],
            policy=POLICY,
        )
        r2 = build_resolution(
            conflict_key="conflict:x",
            resolved_pages=[page_id(g)],
            chosen="commit:b",
            by="moc",
            via="adjudicate.py",
            ts=TS2,
            batch_id="batch:b2",
            parents=[page_id(g)],
            policy=POLICY,
        )
        entries = conflicts([g, r1, r2], POLICY)
        self.assertEqual(len(entries), 1, entries)
        self.assertEqual(entries[0]["key"], r1["semantic_id"])
        self.assertEqual(_ids(entries[0]), {page_id(r1), page_id(r2)})
        self.assertTrue(any("未裁冲突" in red
                            for red in unresolved([g, r1, r2], POLICY)))


if __name__ == "__main__":
    unittest.main()

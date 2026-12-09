"""活页账 v1 批清单与检查点考题面（test_page_ledger_manifest_checkpoint）。

清单型（spec §8）：
  一、构建即合规：根／条数按实有页重算，清单是批内每页后代；verify 绿；
  二、集合相等：清单只覆盖批内子集（根按子集算对）⇒ 与实有页集不符即红；
  三、每非控制批恰一份：多份红、缺份红；控制批不建清单（build 拒）；
  四、清单不是某页后代（parents 未汇合）⇒ 红；批外页混入 build 拒。

检查点型（spec §9）：
  五、set_root 覆盖 parents 可达祖先（含 heads 不含自身）＋ page_count 重算；
  六、分叉：两个检查点头 ⇒ 红「分叉检查点，需合并检查点」；合并检查点多父归一；
  七、单调：后续检查点必须覆盖前一检查头（链式历史绿）；
  八、require-checkpoint 覆盖红函数：未被任何检查点头覆盖的非控制页即红。

跑法（PY312 绝对路径；从 runtime 跑）：
  python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path


from page_ledger import dag  # noqa: E402
from page_ledger.checkpoint import (  # noqa: E402
    build_checkpoint, checkpoint_heads, uncovered, verify_checkpoint,
    verify_monotonic,
)
from page_ledger.errors import PageLedgerError  # noqa: E402
from page_ledger.manifest import build_manifest, verify_manifest  # noqa: E402
from page_ledger.page import build_page  # noqa: E402

from tests.test_page_ledger_dag import (  # noqa: E402
    POLICY, TS, TS2, make_gate, make_genesis, page_id,
)
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))


class ManifestTest(unittest.TestCase):
    """一～四：批清单。"""

    def setUp(self) -> None:
        self.g = make_genesis()
        self.g1 = make_gate((page_id(self.g),), commit="c1")
        self.g2 = make_gate((page_id(self.g1),), commit="c2")

    def _manifest(self, pages_in_batch, parents, *, ts=TS) -> dict:
        return build_manifest(
            batch_id="batch:b1",
            pages_in_batch=pages_in_batch,
            parents=parents,
            by="integrator",
            via="manifest.py",
            ts=ts,
            policy=POLICY,
        )

    def test_build_and_verify_green(self) -> None:
        manifest = self._manifest([self.g1, self.g2], [page_id(self.g2)])
        public = manifest["public"]
        self.assertEqual(public["batch_id"], "batch:b1")
        self.assertEqual(public["page_count"], 2)
        self.assertRegex(public["page_ids_root"], r"^pr:[0-9a-f]{64}$")
        self.assertEqual(
            verify_manifest(manifest, [self.g, self.g1, self.g2, manifest], POLICY),
            [],
        )

    def test_root_equals_recomputed_set(self) -> None:
        manifest = self._manifest([self.g1, self.g2], [page_id(self.g2)])
        covered = sorted([page_id(self.g1), page_id(self.g2)])
        from page_ledger.canon import tagged_hash
        self.assertEqual(manifest["public"]["page_ids_root"], tagged_hash("pr", covered))

    def test_subset_coverage_red(self) -> None:
        """集合相等不是「列了的在就行」：只覆盖 g1 的清单在含 g2 的账本里必红。"""
        partial = self._manifest([self.g1], [page_id(self.g1)])
        problems = verify_manifest(
            partial, [self.g, self.g1, self.g2, partial], POLICY)
        self.assertTrue(any("根不符" in problem for problem in problems), problems)
        self.assertTrue(any("条数不符" in problem for problem in problems), problems)

    def test_tampered_root_and_count_red(self) -> None:
        bad_root = "pr:" + "0" * 64
        bad = build_page(
            kind="batch_manifest",
            entity_key="batch:b1",
            semantic_key={"batch_id": "batch:b1"},
            decision={"page_count": 1, "page_ids_root": bad_root},
            public={"batch_id": "batch:b1", "page_count": 1,
                    "page_ids_root": bad_root},
            commitment=None,
            content_ref=None,
            parents=(page_id(self.g2),),
            by="integrator",
            via="manifest.py",
            ts=TS2,
            batch_id="batch:b1",
            policy=POLICY,
        )
        problems = verify_manifest(bad, [self.g, self.g1, self.g2, bad], POLICY)
        self.assertTrue(any("根不符" in problem for problem in problems), problems)
        self.assertTrue(any("条数不符" in problem for problem in problems), problems)

    def test_not_descendant_of_every_batch_page_red(self) -> None:
        left = make_gate((page_id(self.g),), commit="d1")
        right = make_gate((page_id(self.g),), commit="d2")
        manifest = self._manifest([left, right], [page_id(left)], ts=TS2)
        problems = verify_manifest(
            manifest, [self.g, left, right, manifest], POLICY)
        self.assertTrue(
            any("后代" in problem for problem in problems), problems)

    def test_two_manifests_red(self) -> None:
        first = self._manifest([self.g1, self.g2], [page_id(self.g2)], ts=TS)
        second = self._manifest([self.g1, self.g2], [page_id(self.g2)], ts=TS2)
        self.assertNotEqual(page_id(first), page_id(second))
        problems = verify_manifest(
            first, [self.g, self.g1, self.g2, first, second], POLICY)
        self.assertTrue(any("多份清单" in problem for problem in problems), problems)

    def test_missing_manifest_for_other_batch_red(self) -> None:
        h1 = make_gate((page_id(self.g),), commit="h1", batch_id="batch:b2")
        h2 = make_gate((page_id(h1),), commit="h2", batch_id="batch:b2")
        manifest = self._manifest([self.g1, self.g2], [page_id(self.g2)])
        problems = verify_manifest(
            manifest, [self.g, self.g1, self.g2, h1, h2, manifest], POLICY)
        self.assertTrue(
            any("批 batch:b2 缺清单" in problem for problem in problems), problems)

    def test_build_rejects_control_batch(self) -> None:
        with self.assertRaises(PageLedgerError):
            build_manifest(
                batch_id="batch:control",
                pages_in_batch=[self.g],
                parents=[page_id(self.g)],
                by="integrator",
                via="manifest.py",
                ts=TS,
                policy=POLICY,
            )

    def test_build_rejects_foreign_batch_page(self) -> None:
        foreign = make_gate((page_id(self.g),), commit="f1", batch_id="batch:b2")
        with self.assertRaises(PageLedgerError):
            self._manifest([self.g1, foreign], [page_id(self.g1)])


class CheckpointTest(unittest.TestCase):
    """五～八：检查点。"""

    def setUp(self) -> None:
        self.g = make_genesis()
        self.g1 = make_gate((page_id(self.g),), commit="c1")
        self.g2 = make_gate((page_id(self.g1),), commit="c2")
        self.pages = [self.g, self.g1, self.g2]

    def _checkpoint(self, pages, heads, ts=TS) -> dict:
        return build_checkpoint(
            pages=pages,
            heads=heads,
            by="ci",
            via="checkpoint.py",
            ts=ts,
            policy=POLICY,
        )

    def test_set_root_and_count_green(self) -> None:
        checkpoint = self._checkpoint(self.pages, [page_id(self.g2)])
        public = checkpoint["public"]
        self.assertEqual(public["heads"], [page_id(self.g2)])
        self.assertRegex(public["set_root"], r"^sr:[0-9a-f]{64}$")
        self.assertEqual(public["page_count"], 3)
        self.assertEqual(
            verify_checkpoint(checkpoint, self.pages + [checkpoint], POLICY), [])

    def test_set_root_mismatch_red(self) -> None:
        bad_root = "sr:" + "0" * 64
        bad = build_page(
            kind="checkpoint",
            entity_key=bad_root,
            semantic_key={"set_root": bad_root},
            decision={"heads": [page_id(self.g2)], "set_root": bad_root,
                      "page_count": 99},
            public={"heads": [page_id(self.g2)], "set_root": bad_root,
                    "page_count": 99},
            commitment=None,
            content_ref=None,
            parents=(page_id(self.g2),),
            by="ci",
            via="checkpoint.py",
            ts=TS2,
            batch_id="batch:control",
            policy=POLICY,
        )
        problems = verify_checkpoint(bad, self.pages + [bad], POLICY)
        self.assertTrue(any("set_root" in problem for problem in problems), problems)
        self.assertTrue(any("page_count" in problem for problem in problems), problems)

    def test_build_requires_current_heads(self) -> None:
        with self.assertRaises(PageLedgerError):
            self._checkpoint(self.pages, [page_id(self.g1)])

    def test_build_requires_nonempty_heads(self) -> None:
        with self.assertRaises(PageLedgerError):
            self._checkpoint(self.pages, [])

    def test_fork_red_and_merge_checkpoint_heals(self) -> None:
        b1 = make_gate((page_id(self.g2),), commit="c3")
        b2 = make_gate((page_id(self.g2),), commit="c4")
        cp_a = self._checkpoint([self.g, self.g1, self.g2, b1], [page_id(b1)])
        cp_b = self._checkpoint([self.g, self.g1, self.g2, b2], [page_id(b2)],
                                ts=TS2)
        forked = [self.g, self.g1, self.g2, b1, b2, cp_a, cp_b]
        self.assertEqual(checkpoint_heads(forked, POLICY),
                         sorted([page_id(cp_a), page_id(cp_b)]))
        reds = verify_monotonic(forked, POLICY)
        self.assertTrue(
            any("分叉检查点，需合并检查点" in red for red in reds), reds)
        self.assertTrue(any("分叉未合" in problem
                            for problem in verify_checkpoint(cp_a, forked, POLICY)))

        merge = self._checkpoint(forked, dag.heads(forked), ts=TS2)
        self.assertEqual(merge["parents"],
                         sorted([page_id(cp_a), page_id(cp_b)]))
        self.assertEqual(merge["public"]["page_count"], 7)
        healed = forked + [merge]
        self.assertEqual(checkpoint_heads(healed, POLICY), [page_id(merge)])
        self.assertEqual(verify_monotonic(healed, POLICY), [])
        self.assertEqual(verify_checkpoint(merge, healed, POLICY), [])
        self.assertEqual(verify_checkpoint(cp_a, healed, POLICY), [])

    def test_monotonic_history_green(self) -> None:
        cp1 = self._checkpoint(self.pages, [page_id(self.g2)])
        g3 = make_gate((page_id(cp1),), commit="c5")
        pages = self.pages + [cp1, g3]
        cp2 = self._checkpoint(pages, dag.heads(pages), ts=TS2)
        self.assertEqual(cp2["public"]["page_count"], 5)
        self.assertEqual(verify_monotonic(pages + [cp2], POLICY), [])
        self.assertEqual(
            verify_checkpoint(cp2, pages + [cp2], POLICY), [])
        self.assertEqual(
            verify_checkpoint(cp1, pages + [cp2], POLICY), [])

    def test_uncovered_pages_red(self) -> None:
        cp1 = self._checkpoint(self.pages, [page_id(self.g2)])
        g3 = make_gate((page_id(cp1),), commit="c5")
        reds = uncovered(self.pages + [cp1, g3], POLICY)
        self.assertTrue(any(page_id(g3) in red for red in reds), reds)

        no_checkpoint = uncovered(self.pages, POLICY)
        self.assertTrue(any(page_id(self.g1) in red for red in no_checkpoint),
                        no_checkpoint)
        self.assertTrue(any(page_id(self.g2) in red for red in no_checkpoint),
                        no_checkpoint)
        self.assertFalse(any(page_id(self.g) in red for red in no_checkpoint))

    def test_uncovered_empty_after_final_checkpoint(self) -> None:
        cp1 = self._checkpoint(self.pages, [page_id(self.g2)])
        g3 = make_gate((page_id(cp1),), commit="c5")
        pages = self.pages + [cp1, g3]
        cp2 = self._checkpoint(pages, dag.heads(pages), ts=TS2)
        self.assertEqual(uncovered(pages + [cp2], POLICY), [])


if __name__ == "__main__":
    unittest.main()

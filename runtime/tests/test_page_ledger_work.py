"""活页账 v1 工作号考题面（test_page_ledger_work）——规范化、精确判同、四态折叠。

五型（C 席验收口径，spec-page-ledger-v1.md §8／§13）：
  一、normalize：NFKC（全角→半角）、casefold、空白折叠、尾标点剥离、空串；
  二、work_key：同规范形同键、异行动异键、异 intent 异键、格式 wk:<64hex>；
  三、work_status 四态：none（无派工）／active（仅派工）／done（有结果）／conflict
      （多 active 并发异 fence 或并发结果异 outcome）；
  四、坏形 unknown：work_key 形不合、相关页不过页模型；
  五、顺序派工（后代）不同 fence 不算冲突（正常杆切换）。

跑法（PY312 绝对路径；从 runtime 跑）：
  python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path


from page_ledger.errors import PageLedgerError  # noqa: E402
from page_ledger.work import normalize, work_key, work_status  # noqa: E402

from tests.test_page_ledger_dag import (  # noqa: E402
    POLICY, TS, TS2, WK, make_dispatch, make_genesis, make_result, page_id,
)
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))


class NormalizeTest(unittest.TestCase):
    """一：规范形。"""

    def test_nfkc_fullwidth_to_halfwidth(self) -> None:
        self.assertEqual(normalize("ＡＢＣ　１２３"), "abc 123")

    def test_casefold(self) -> None:
        self.assertEqual(normalize("Straße"), "strasse")
        self.assertEqual(normalize("Résumé"), "résumé")

    def test_whitespace_collapse(self) -> None:
        self.assertEqual(normalize("  do   the\tthing \n now  "), "do the thing now")

    def test_trailing_punctuation_strip(self) -> None:
        self.assertEqual(normalize("done."), "done")
        self.assertEqual(normalize("done!!"), "done")
        self.assertEqual(normalize("done 。"), "done")
        self.assertEqual(normalize("done . ,"), "done")
        self.assertEqual(normalize("…"), "")

    def test_internal_punctuation_kept(self) -> None:
        self.assertEqual(normalize("fix: a, b"), "fix: a, b")

    def test_non_string_raises(self) -> None:
        with self.assertRaises(PageLedgerError):
            normalize(None)


class WorkKeyTest(unittest.TestCase):
    """二：工作号公式。"""

    def test_same_normalized_text_same_key(self) -> None:
        first = work_key("int-1", "Do  the Thing!!", "  RUN  ")
        second = work_key("int-1", "do the thing", "run")
        self.assertEqual(first, second)

    def test_different_action_different_key(self) -> None:
        self.assertNotEqual(work_key("int-1", "goal", "run"),
                            work_key("int-1", "goal", "stop"))

    def test_different_intent_different_key(self) -> None:
        self.assertNotEqual(work_key("int-1", "goal", "run"),
                            work_key("int-2", "goal", "run"))

    def test_key_format(self) -> None:
        self.assertRegex(work_key("int-1", "goal", "run"), r"^wk:[0-9a-f]{64}$")

    def test_empty_intent_rejected(self) -> None:
        with self.assertRaises(PageLedgerError):
            work_key("", "goal", "run")


class WorkStatusTest(unittest.TestCase):
    """三～五：四态、坏形、顺序杆切换。"""

    def setUp(self) -> None:
        self.g = make_genesis()

    def test_none(self) -> None:
        self.assertEqual(work_status([self.g], WK, POLICY), "none")

    def test_active(self) -> None:
        dispatch = make_dispatch((page_id(self.g),))
        self.assertEqual(work_status([self.g, dispatch], WK, POLICY), "active")

    def test_done(self) -> None:
        dispatch = make_dispatch((page_id(self.g),))
        result = make_result((page_id(dispatch),), outcome="done")
        self.assertEqual(
            work_status([self.g, dispatch, result], WK, POLICY), "done")

    def test_conflict_multiple_active_different_fence(self) -> None:
        first = make_dispatch((page_id(self.g),), fence=1)
        second = make_dispatch((page_id(self.g),), fence=2, ts=TS2)
        self.assertEqual(
            work_status([self.g, first, second], WK, POLICY), "conflict")

    def test_active_same_fence_not_conflict(self) -> None:
        first = make_dispatch((page_id(self.g),), fence=1)
        second = make_dispatch((page_id(self.g),), fence=1, ts=TS2)
        self.assertEqual(
            work_status([self.g, first, second], WK, POLICY), "active")

    def test_sequential_different_fence_not_conflict(self) -> None:
        first = make_dispatch((page_id(self.g),), fence=1)
        second = make_dispatch((page_id(first),), fence=2)
        self.assertEqual(
            work_status([self.g, first, second], WK, POLICY), "active")

    def test_conflict_concurrent_results_different_outcome(self) -> None:
        first = make_result((page_id(self.g),), outcome="done")
        second = make_result((page_id(self.g),), outcome="failed", ts=TS2)
        self.assertEqual(
            work_status([self.g, first, second], WK, POLICY), "conflict")

    def test_same_outcome_different_ref_is_done(self) -> None:
        first = make_result((page_id(self.g),), outcome="done",
                            result_ref="commit:x")
        second = make_result((page_id(self.g),), outcome="done",
                             result_ref="commit:y", commit="y", ts=TS2)
        self.assertEqual(
            work_status([self.g, first, second], WK, POLICY), "done")

    def test_unknown_bad_key_shape(self) -> None:
        self.assertEqual(work_status([self.g], "not-a-work-key", POLICY), "unknown")

    def test_unknown_invalid_page(self) -> None:
        dispatch = make_dispatch((page_id(self.g),))
        broken = copy.deepcopy(dispatch)
        broken["public"]["status"] = 42
        self.assertEqual(
            work_status([self.g, broken], WK, POLICY), "unknown")

    def test_other_work_key_ignored(self) -> None:
        other = "wk:" + "e" * 64
        dispatch = make_dispatch((page_id(self.g),), wk=other)
        self.assertEqual(work_status([self.g, dispatch], WK, POLICY), "none")
        self.assertEqual(work_status([self.g, dispatch], other, POLICY), "active")


if __name__ == "__main__":
    unittest.main()

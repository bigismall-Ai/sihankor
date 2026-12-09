"""终态对表的定序考题（test_page_ledger_final_state_order）——F4b 修，2026-12-07。

缺陷实锤（experiments/rigs/…/BATCH2C/line-b/F4B-FINDING.md）：`final_state_diffs`
原先直接「取列表末项」。旧库侧行按 seq 递增给出，页侧行却按 **page_id 字典序**
（内容哈希，与时间无关）给出——同一实体的多行，两边「最后一行」不是同一行，
判定结果随哈希顺序漂移（同一演练根换个写者顺序即红绿互换）。

本件锁三件事：
  一、两边输入顺序互换 ⇒ 结论相同（判定与输入顺序解耦）；
  二、同 ts 多行 ⇒ canonical 决胜，仍确定性；
  三、真不同（内容差）必须判出来（不能因为改成排序就放过差异）。
"""
from __future__ import annotations
import desk_wake as _wake
import sys
import unittest
from pathlib import Path
from page_ledger.read import final_state_diffs
REPO = _wake.project_dir(Path(__file__))
ENTITY = lambda row: str(row.get('commit') or '')

def rows(ts_values: list[str], commit: str='c0') -> list[dict]:
    return [{'commit': commit, 'dirty': False, 'gates': {'run': ts}, 'gates_sha': 's', 'ts': ts} for ts in ts_values]

class FinalStateOrder(unittest.TestCase):

    def test_10_order_independent(self) -> None:
        """同一实体多行：库侧正序、页侧反序 ⇒ 仍判零差。"""
        db = rows(['2026-12-07T00:00:01Z', '2026-12-07T00:00:02Z'])
        pg = list(reversed(db))
        self.assertEqual(final_state_diffs(db, pg, entity_of=ENTITY), [])
        self.assertEqual(final_state_diffs(pg, db, entity_of=ENTITY), [])

    def test_11_same_ts_deterministic(self) -> None:
        """同 ts 两行（真实并发常态）：canonical 决胜，两序同结论。"""
        a = {'commit': 'c0', 'dirty': False, 'gates': {'run': 'a'}, 'gates_sha': 's', 'ts': '2026-12-07T00:00:01Z'}
        b = dict(a, gates={'run': 'b'})
        db = [a, b]
        pg = [b, a]
        self.assertEqual(final_state_diffs(db, pg, entity_of=ENTITY), [])

    def test_12_real_diff_still_detected(self) -> None:
        """真差异（末行内容不同）不得被排序掩盖。"""
        db = rows(['2026-12-07T00:00:01Z', '2026-12-07T00:00:02Z'])
        pg = rows(['2026-12-07T00:00:01Z', '2026-12-07T00:00:03Z'])
        self.assertEqual(final_state_diffs(db, pg, entity_of=ENTITY), ['c0'])

    def test_13_last_row_means_latest_ts(self) -> None:
        """「最后一行」＝ts 最大那行（不是字典序末位）。"""
        old = rows(['2026-12-07T00:00:01Z'])[0]
        new = dict(old, ts='2026-12-07T00:00:02Z', gates={'run': 'new'})
        db = [old, new]
        self.assertEqual(final_state_diffs(db, [old], entity_of=ENTITY), ['c0'])
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'target': 'toolkit/devices/page-ledger/tests/unit/test_page_ledger_final_state_order.py', 'env': {}, 'ledger': 'sandbox'}

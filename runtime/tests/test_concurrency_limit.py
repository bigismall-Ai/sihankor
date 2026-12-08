"""AGT-45：4+4 并发上限必须是进程间硬闸，不是章程文字。"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))
sys.path.insert(0, str(REPO / "runtime"))
from sihruntime import concurrency  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

POLICY = PATHS.get("core_law") / "concurrency-policy.toml"


class ConcurrencyLimitTest(unittest.TestCase):
    def setUp(self):
        self.policy = concurrency.load_policy(POLICY)
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_policy_has_four_plus_four(self):
        self.assertEqual(self.policy["lanes"]["construction"], 4)
        self.assertEqual(self.policy["lanes"]["research"], 4)

    def test_limit_is_hard_and_release_reopens_slot(self):
        lane = "construction"
        limit = self.policy["lanes"][lane]
        held = [concurrency.acquire(lane, self.repo, self.policy) for _ in range(limit)]
        with self.assertRaises(concurrency.ConcurrencyLimit):
            concurrency.acquire(lane, self.repo, self.policy)
        held[0].release()
        extra = concurrency.acquire(lane, self.repo, self.policy)
        extra.release()
        for slot in held[1:]:
            slot.release()

    def test_lanes_do_not_share_slots(self):
        for _ in range(self.policy["lanes"]["construction"]):
            concurrency.acquire("construction", self.repo, self.policy)
        research = concurrency.acquire("research", self.repo, self.policy)
        research.release()
        # 清理 construction 槽由进程退出兜底；本用例临时目录随之删除。

    def test_effective_workers_clamps_to_policy(self):
        self.assertEqual(concurrency.effective_workers("bench", 99, self.policy), 4)
        self.assertEqual(concurrency.effective_workers("bench", 2, self.policy), 2)

    def test_bad_policy_refused(self):
        bad = self.repo / "bad.toml"
        bad.write_text("[lanes]\nconstruction=0\nresearch=4\n", encoding="utf-8")
        with self.assertRaises(concurrency.ConcurrencyError):
            concurrency.load_policy(bad)


if __name__ == "__main__":
    unittest.main()

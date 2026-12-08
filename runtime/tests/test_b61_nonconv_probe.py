"""批61 件6：nonconv_probe 仪表化——考题（批68 遗留第一件）。

工单件6 口径（终版）：现行非收敛闸 107 会话只开火 1 次、978 十八连同哈希未
开火之谜——加探测仪表（**闸的每次判定落账：输入状态／判据命中与否／未命中
原因**），跑 batch2 历史数据回放出诊断报告。**只加仪表不改闸行为**（诊断先于
修法——本件零改闸：判据、阈值、计数口径、投递标记全部一字不动）。

考题面：
  ① 探针随判定落行：未命中带原因（count_below_nudge／already_delivered／
    count_below_close／notice_not_delivered），命中带输入读数；
  ② 探针随下一枚 model.requested 落账（不新增事件型——照 stall_nudge 先例）；
  ③ **零行为改面**：仪表在位时四闸（nonconv 提醒／收口、green_stall 催交／
    收口）的判定与既有判据逐条同形（同输入同输出——探针是只读账纯函数）。
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
for p in (str(REPO / "py"), str(REPO / "runtime")):
    if p not in sys.path:
        sys.path.insert(0, p)

from sihruntime.engine import Engine, Session  # noqa: E402
from sihruntime.artifacts import Artifacts  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

REPO_POLICY = PATHS.get("core_law") / "liveness-policy.toml"


class _Rig(unittest.TestCase):
    def setUp(self):
        # 探针缺省关（SIH_NONCONV_PROBE 不设＝零操作——账面字节零变化）；
        # 本考题开探（考的是探针面本身）。
        os.environ["SIH_NONCONV_PROBE"] = "1"

    def tearDown(self):
        os.environ.pop("SIH_NONCONV_PROBE", None)

    def _engine(self) -> Engine:
        return Engine.__new__(Engine)          # 免全量初始化（只测闸判定面）

    def _session(self) -> Session:
        tmp = Path(tempfile.mkdtemp(prefix="b61-probe-"))
        return Session(tmp / "s", Artifacts(tmp / "s" / "artifacts"))

    @staticmethod
    def _st(history: list) -> dict:
        return {"history": {"v": history}}

    @staticmethod
    def _run(out_hash: str, passed: bool = False) -> dict:
        return {"tool": "run_tests", "result": {
            "passed": passed, "returncode": 0 if passed else 1,
            "summary": [], "output_sha": out_hash}, "out_hash": out_hash}


class ProbeExams(_Rig):
    """① 探针行：输入状态／命中／未命中原因。"""

    def test_10_miss_below_nudge(self):
        eng = self._engine()
        s = self._session()
        st = self._st([self._run("h")] * 3)      # 3 < nudge_after 6
        self.assertIsNone(eng._nonconv_notice(s, st, {"id": "v"}))
        taken = eng._probe_take()
        self.assertIn("nonconv_probe", taken)
        row = taken["nonconv_probe"][-1]
        self.assertEqual(row["gate"], "nonconv_nudge")
        self.assertFalse(row["hit"])
        self.assertEqual(row["miss"], "count_below_nudge")
        self.assertEqual(row["count"], 3)

    def test_11_hit_and_already_delivered(self):
        eng = self._engine()
        s = self._session()
        st = self._st([self._run("h")] * 12)
        self.assertIsNotNone(eng._nonconv_notice(s, st, {"id": "v"}))
        self.assertEqual(eng._probe_take()["nonconv_probe"][-1]["hit"], True)
        # 投递标记挂账后再判：already_delivered（行为不变——照旧不重投）。
        s.ledger.append("model.requested", {"nonconv_nudge": True,
                                            "nonconv_hash": "h"})
        self.assertIsNone(eng._nonconv_notice(s, st, {"id": "v"}))
        self.assertEqual(eng._probe_take()["nonconv_probe"][-1]["miss"],
                         "already_delivered")

    def test_12_close_miss_not_delivered(self):
        """收口判据：计数够而催办未投＝miss notice_not_delivered（先投后收）。"""
        eng = self._engine()
        s = self._session()
        st = self._st([self._run("h")] * 12)     # 12 ≥ 6+4
        self.assertFalse(eng._check_nonconvergence(s, st, {"id": "v"}, st["history"]["v"]))
        self.assertEqual(eng._probe_take()["nonconv_probe"][-1]["miss"],
                         "notice_not_delivered")

    def test_13_green_stall_probe(self):
        eng = self._engine()
        s = self._session()
        green = {"tool": "run_tests", "result": {
            "passed": True, "returncode": 0, "summary": [],
            "output_sha": "g"}, "out_hash": "g"}
        st = self._st([green] * 5)               # 5 ≥ green_stall_nudge 2
        self.assertIsNotNone(eng._green_stall_notice(s, st, {"id": "v"}))
        row = eng._probe_take()["nonconv_probe"][-1]
        self.assertEqual(row["gate"], "green_stall_nudge")
        self.assertTrue(row["hit"])

    def test_14_probes_ride_request_marks(self):
        """② 探针随下一枚 model.requested 落账（request_marks 槽位）。"""
        eng = self._engine()
        s = self._session()
        st = self._st([self._run("h")] * 3)
        eng._nonconv_notice(s, st, {"id": "v"})
        marks: dict = {}
        for k, v in eng._probe_take().items():
            marks[k] = v
        self.assertIn("nonconv_probe", marks)
        self.assertEqual(eng._probe_take(), {})  # 取走即清——不重挂


class ZeroBehaviorChangeExams(_Rig):
    """③ 零行为改面：仪表在位时闸判定与既有判据逐条同形。"""

    def test_20_thresholds_unchanged(self):
        """同输入同输出：提醒只在 count ≥ 6 投、收口只在 6+4 且催办已投。"""
        eng = self._engine()
        s = self._session()
        for n, want_notice in ((5, False), (6, True), (11, True)):
            eng._nonconv_probe_pending = []
            st = self._st([self._run("h")] * n)
            got = eng._nonconv_notice(s, st, {"id": "v"}) is not None
            self.assertEqual(got, want_notice, f"n={n}")
        # 收口：未投催办时 12 发也不收（先投后收——既有判据）。
        st = self._st([self._run("h")] * 12)
        self.assertFalse(eng._check_nonconvergence(s, st, {"id": "v"},
                                                   st["history"]["v"]))
        # 投过催办后 12 发收口（task.failed 落账，count_as_judged 照册）。
        s.ledger.append("model.requested", {"nonconv_nudge": True,
                                            "nonconv_hash": "h"})
        self.assertTrue(eng._check_nonconvergence(s, st, {"id": "v"},
                                                  st["history"]["v"]))

    def test_20b_probe_default_off(self):
        """缺省关：env 不设＝探针零操作（账面字节零变化——预算 parity 面不动）。"""
        os.environ.pop("SIH_NONCONV_PROBE", None)
        eng = self._engine()
        s = self._session()
        st = self._st([self._run("h")] * 3)
        self.assertIsNone(eng._nonconv_notice(s, st, {"id": "v"}))
        self.assertEqual(eng._probe_take(), {})

    def test_21_probe_rows_are_pure_reads(self):
        """探针不改任何状态：判定前后账本零追加（闸自己的落账除外）。"""
        eng = self._engine()
        s = self._session()
        st = self._st([self._run("h")] * 3)
        before = len(s.ledger.events)
        eng._nonconv_notice(s, st, {"id": "v"})
        eng._check_nonconvergence(s, st, {"id": "v"}, st["history"]["v"])
        eng._green_stall_notice(s, st, {"id": "v"})
        self.assertEqual(len(s.ledger.events), before)


if __name__ == "__main__":
    unittest.main()

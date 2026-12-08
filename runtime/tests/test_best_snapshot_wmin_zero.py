"""best 快照不得随 CONV-03 闸休眠而停存（smoke15 真材料回归）。

2026-12-01 smoke15 的 1427 长会话有真实补丁与 132 次有效跑测，却因为
`[convergence].w_min = 0` 在 `_conv_archive_best`／`_conv_state_marks`
两处提前返回，未留下任何 best 快照；后续 park 重开连续三次
`best 工件已入新会话库：无`。本考题钉住：

① w_min=0（只休眠强制收卷闸）时，有 run_tests 证据的真实补丁仍须存档；
② best_ref 须落进 model.requested，park 遗产才能取到；
③ park 重开须把上局 best 工件拷进新会话库；
④ enabled=false 仍是总开关，不存档。
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))
for p in (str(REPO / "py"), str(REPO / "runtime")):
    if p not in sys.path:
        sys.path.insert(0, p)

from sihruntime import convergence as conv  # noqa: E402
from sihruntime.artifacts import Artifacts  # noqa: E402
from sihruntime.engine import Engine, Session  # noqa: E402
from bench.runner import (  # noqa: E402
    build_park_legacy,
    session_conv_best_ref,
)
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

FIXTURES = Path(__file__).parent / "fixtures" / "best-snapshot-smoke15"
TARGET = "test/rules/std_L016_L36_combo.py::test__rules__std_L016_L036_long_line_fix2"
BASE = "512530b1be31673329a94886cd94f6aa02bbca13"


def _policy(enabled: bool = True, w_min: int = 0) -> Path:
    doc = (PATHS.get("core_law") / "liveness-policy.toml").read_text(
        encoding="utf-8")
    section = (f"[convergence]\nenabled = {str(enabled).lower()}\n"
               f"w_min = {w_min}\nclose_window_mult = 2\n"
               "count_as_judged = true\n")
    patched, n = re.subn(r"\[convergence\][\s\S]*?(?=\n\[)", section.rstrip(),
                         doc, count=1)
    if n != 1:
        raise AssertionError("liveness policy 缺 [convergence] 段")
    tmp = Path(tempfile.mkdtemp(prefix="best-wmin0-")) / "liveness-policy.toml"
    tmp.write_text(patched, encoding="utf-8")
    return tmp


class BestSnapshotWMinZeroExams(unittest.TestCase):
    def setUp(self):
        self.result = json.loads((FIXTURES / "run_tests.json").read_text(
            encoding="utf-8"))
        self.patch = (FIXTURES / "patch.diff").read_text(encoding="utf-8")

    def _rig(self):
        root = Path(tempfile.mkdtemp(prefix="best-wmin0-sess-"))
        s = Session(root / "s1", Artifacts(root / "s1" / "artifacts"))
        s.ledger.append("session.opened", {
            "task": "sqlfluff fix keeps adding blank lines",
            "base_commit": BASE,
        })
        out = s.artifacts.put(self.result)
        st = {"history": {"verifier": [{
            "tool": "run_tests", "args": {}, "result": self.result,
            "out_hash": out,
        }]}, "base_commit": BASE}
        eng = Engine.__new__(Engine)
        eng._conv_best = {}
        eng._conv_seen_rows = {}
        eng.sessions_dir = root
        return root, s, st, eng

    def _archive(self, s, st, eng):
        with mock.patch.object(conv, "workspace_diff",
                               return_value=(self.patch, "")), \
                mock.patch.object(eng, "_guarded_test_files",
                                  return_value={TARGET.split("::", 1)[0]}):
            eng._conv_archive_best(s, st, {"id": "verifier"})

    def test_01_smoke15_wmin_zero_archives_persists_and_carries(self):
        """真材料端到端：w_min=0 也存档→落账→park 继承→新库可取回。"""
        os.environ["SIH_LIVENESS_POLICY"] = str(_policy(w_min=0))
        try:
            root, s, st, eng = self._rig()
            self._archive(s, st, eng)
            best = conv.select_best(eng._conv_best.get(str(s.dir)))
            self.assertIsNotNone(best, "w_min=0 不应阻止 best 存档")
            blob = s.artifacts.get(best["ref"])
            self.assertEqual(blob.get("kind"), "conv_best_snapshot")
            self.assertEqual(blob.get("diff"), self.patch)
            self.assertEqual(blob.get("base_kind"), conv.BASE_RELATIVE)
            self.assertEqual(blob.get("base"), BASE)

            marks = eng._conv_state_marks(s, st, {"id": "verifier"})
            self.assertEqual(marks["conv_state"]["best_ref"], best["ref"])
            s.ledger.append("model.requested", dict(marks))
            self.assertEqual(session_conv_best_ref(s.dir), best["ref"])

            legacy = build_park_legacy(
                s, {"window": 0}, {}, judged={"verdict": "fail"})
            self.assertEqual(legacy["best_ref"], best["ref"])
            s2 = Session(root / "s2", Artifacts(root / "s2" / "artifacts"))
            carried = eng._carry_park_artifacts(s2.dir, legacy)
            self.assertIn(best["ref"].removeprefix("artifact:").removesuffix(
                ".json"), carried)
            self.assertEqual(s2.artifacts.get(best["ref"]), blob)
        finally:
            os.environ.pop("SIH_LIVENESS_POLICY", None)

    def test_02_wmin_zero_without_best_keeps_empty_mark(self):
        """没有 best 的旧形状仍不挂 conv_state，避免无意义载荷漂移。"""
        os.environ["SIH_LIVENESS_POLICY"] = str(_policy(w_min=0))
        try:
            _root, s, st, eng = self._rig()
            self.assertEqual(eng._conv_state_marks(s, st, {"id": "verifier"}), {})
        finally:
            os.environ.pop("SIH_LIVENESS_POLICY", None)

    def test_03_disabled_convergence_still_archives_nothing(self):
        """enabled=false 是总开关：best 存档与状态标记都保持休眠。"""
        os.environ["SIH_LIVENESS_POLICY"] = str(_policy(enabled=False, w_min=0))
        try:
            _root, s, st, eng = self._rig()
            self._archive(s, st, eng)
            self.assertEqual(eng._conv_best.get(str(s.dir), []), [])
            self.assertEqual(eng._conv_state_marks(s, st, {"id": "verifier"}), {})
        finally:
            os.environ.pop("SIH_LIVENESS_POLICY", None)


if __name__ == "__main__":
    unittest.main()

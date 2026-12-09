"""收口判据矩阵（finish-rule-matrix）——engine.py 零改码，纯考题钉契约。

一组考题（照施工图 experiments/exp-honest-ledger-SPEC.md ⑥）：

  收口五态矩阵冻结——
    ① 计划带 task_done 工牌、收尾前没有一次成功的 task_done → MOD-06；
    ② 工单会话封口、账上无 batch.judged pass → AGT-19；
    ③ 门或证据不是 pass → AGT-08；
    ④ MOD-06 与 AGT-19 条件同真 → **恰一条** task.failed 且 rule=MOD-06（先判先收）；
    ⑤ 三条件全假 → task.completed；
  另断言：一次收尾至多一条 task.failed（收口是单出口，不许两条死因并记）。

本件只钉行为，不改引擎（runtime/sihruntime/engine.py 一字不动）——矩阵是考题，
不是实现方案。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


import _control_env  # noqa: F401,E402  旧式 str 任务白名单（import 即生效）
from sihruntime.engine import Engine, wo_event_kinds  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr)
    return proc.stdout.strip()


def _repo(tmp: Path) -> Path:
    repo = tmp / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "fixture")
    _git(repo, "config", "user.email", "fixture@localhost")
    (repo / "calc.py").write_text(
        "def add(a, b):\n    return a - b\n", encoding="utf-8")
    (repo / "test_calc.py").write_text(
        "import unittest\n\nfrom calc import add\n\n\n"
        "class TestCalc(unittest.TestCase):\n"
        "    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n\n\n"
        "if __name__ == '__main__':\n    unittest.main()\n",
        encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "初始版本")
    return repo


class FinishRuleMatrix(unittest.TestCase):
    """收口五态矩阵＋单出口断言（先判先收）。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="finish-matrix-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo = _repo(self.tmp)
        self.eng = Engine(self.tmp / "run", demo_src=self.repo)
        self.session = self._new_session()

    # ---- 夹具面 ----

    def _new_session(self):
        """新会话（每次收尾验一条新账——收口是单出口，账不许连坐）。"""
        sid = self.eng.create("修好 calc.add 的加法", arm="D")
        return self.eng.session(sid)

    def _plan_with_task_done(self) -> str:
        """带 task_done 工牌的计划名（现读引擎装配册，不写死计划名）。"""
        for name, row in sorted(self.eng.plans.items()):
            for step in (row.get("steps") or []):
                agent = self.eng.agents.get(str(step.get("agent") or "")) or {}
                if "task_done" in (agent.get("tools") or []):
                    return name
        self.fail("装配册里没有带 task_done 工牌的计划（矩阵无从钉）")

    def _plan_without_task_done(self) -> str:
        for name, row in sorted(self.eng.plans.items()):
            steps = row.get("steps") or []
            if not steps:
                continue
            if not any("task_done" in ((self.eng.agents.get(str(s.get("agent") or ""))
                                         or {}).get("tools") or []) for s in steps):
                return name
        self.fail("装配册里没有不带 task_done 工牌的计划（矩阵无从钉）")

    def _st(self, **over) -> dict:
        st = {"done": None, "task_done": None, "plan": self._plan_without_task_done(),
              "workorder_sealed": "", "batch_judged": [], "gate": None,
              "evidence": [], "done_steps": [], "history": {}, "questions": [],
              "read": [], "proposals": []}
        st.update(over)
        return st

    def _finish(self, st: dict) -> list[dict]:
        self.eng._finish(self.session, st)
        return [e["payload"] for e in self.session.ledger.events
                if e["type"] == "task.failed"]

    def _judged_pass(self) -> None:
        """验收判卷 pass 落账（事件名政策件现读；动态点登记见 exec_audit 的
        DYNAMIC_LEDGER_SITES——照 test_delivery_nudge::_judged_fail 先例）。"""
        self.session.ledger.append(wo_event_kinds()["judged"],
                                   {"verdict": "pass", "exit_code": 0})

    def _completed(self) -> bool:
        return any(e["type"] == "task.completed" for e in self.session.ledger.events)

    # ---- ① MOD-06 ----

    def test_plan_with_task_done_badge_without_done_is_mod06(self):
        st = self._st(plan=self._plan_with_task_done(), task_done=None)
        failed = self._finish(st)
        self.assertEqual(len(failed), 1, failed)
        self.assertEqual(failed[0]["rule"], "MOD-06", failed)
        self.assertFalse(self._completed(), "不许 completed")

    # ---- ② AGT-19 ----

    def test_sealed_workorder_without_judged_pass_is_agt19(self):
        st = self._st(workorder_sealed="wo-ref-1", batch_judged=[])
        failed = self._finish(st)
        self.assertEqual(len(failed), 1, failed)
        self.assertEqual(failed[0]["rule"], "AGT-19", failed)
        self.assertFalse(self._completed(), "不许 completed")

    def test_sealed_workorder_with_judged_pass_completes(self):
        # R-01 修红批（fix/gate-ledger，2026-11-15）起收工闸改读**账本现算的
        # 最后一批判卷**（全过语义）——手搓 st.batch_judged 不再进判据。本夹具
        # 改为往账上真落一条判卷事件（单条 pass 批＝全过批），意图不变：
        # 「有 batch.judged pass 批就能收工」。
        self._judged_pass()
        st = self._st(workorder_sealed="wo-ref-1")
        failed = self._finish(st)
        self.assertEqual(failed, [], failed)
        self.assertTrue(self._completed(), "有 batch.judged pass 批就能收工")

    # ---- ③ AGT-08 ----

    def test_gate_not_pass_is_agt08(self):
        st = self._st(gate={"verdict": "fail"}, evidence=[{"verdict": "pass"}])
        failed = self._finish(st)
        self.assertEqual(len(failed), 1, failed)
        self.assertEqual(failed[0]["rule"], "AGT-08", failed)

    def test_evidence_not_pass_is_agt08(self):
        st = self._st(gate={"verdict": "pass"}, evidence=[{"verdict": "fail"}])
        failed = self._finish(st)
        self.assertEqual(len(failed), 1, failed)
        self.assertEqual(failed[0]["rule"], "AGT-08", failed)

    # ---- ④ 先判先收（MOD-06 与 AGT-19 同真） ----

    def test_both_mod06_and_agt19_true_yields_exactly_one_mod06(self):
        st = self._st(plan=self._plan_with_task_done(), task_done=None,
                      workorder_sealed="wo-ref-1", batch_judged=[])
        failed = self._finish(st)
        self.assertEqual(len(failed), 1, failed)
        self.assertEqual(failed[0]["rule"], "MOD-06", failed)
        self.assertFalse(self._completed(), "不许 completed")

    # ---- ⑤ 三条件全假 → completed ----

    def test_all_conditions_false_completes(self):
        st = self._st()
        failed = self._finish(st)
        self.assertEqual(failed, [], failed)
        self.assertTrue(self._completed(), "三条件全假就该收工")

    # ---- 单出口：一次收尾至多一条 task.failed ----

    def test_one_finish_emits_at_most_one_task_failed(self):
        cases = [
            self._st(plan=self._plan_with_task_done(), task_done=None),
            self._st(workorder_sealed="wo-ref-1", batch_judged=[]),
            self._st(gate={"verdict": "fail"}),
            self._st(gate={"verdict": "pass"}, evidence=[{"verdict": "fail"}]),
            self._st(),
        ]
        for st in cases:
            with self.subTest(st=st):
                self.session = self._new_session()   # 每例一条新账
                failed = self._finish(st)
                self.assertLessEqual(len(failed), 1, failed)


if __name__ == "__main__":
    unittest.main()

"""批61 件4：会话收敛闸运行时接线——考题。

工单件4 口径（终版）：每轮 run_tests 后 F 求值 → F 轨迹追加进会话账（规范
序列化——数据不新增事件类型，落既有字段）→ CONV-03 检测；**缓刑级**（零
progress 达 W_min）投提醒；**强制收卷级**（缓刑后再 W_min 零 progress 或墙钟
到点）收 **best 快照**走判卷，收口归 LIV-05 既有路径（不新增闭集值）；best
分层选优护栏：候选必须有 run_tests 证据、判据＝通过数 desc→失败数 asc→F
字典序、每轮 |F| 新低存档。

考题核心（工单「考题」节）：
  ① **978 回放**：batch2 真实轨迹（22 发跑测＝会话1 红面 3 发＋会话2 绿面
    19 发——provenance＝_sup-b68 tail-sessions/978-*.jsonl＋fsets-978，2026-11-28
    冻结账）重放 → best 快照被保留（全绿那轮 |F|=0 入围）→ 强制收卷交 best
    （防「441 轮答案被丢」回归——墙钟强制交卷同款收 best）；
  ② **CONV-03 负例**：F 缓慢改善的会话（每几发就有红转绿）窗口被 progress
    反复归零——闸不开火；
  ③ 跑步机正例（4041 型）：同失败集恒定 → 窗口累到 W_min 缓刑、再累到强制；
  ④ best 护栏：无 run_tests 证据的候选不参选；分层选优判据全序；
  ⑤ 适配器 fail-closed：F 抽取失败（无身份）＝不落 failure_targets 键、
    F=None（不造数据）；gap 面（rc∈{4,5}）不入序不计时。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
for p in (str(REPO / "py"), str(REPO / "runtime")):
    if p not in sys.path:
        sys.path.insert(0, p)

from sihruntime import convergence as conv  # noqa: E402
from sihruntime import liveness             # noqa: E402
from sihruntime.artifacts import Artifacts  # noqa: E402
from sihruntime.engine import Engine, Session  # noqa: E402
from sihruntime.ledger import Ledger        # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

REPO_POLICY = PATHS.get("core_law") / "liveness-policy.toml"


def _policy(w_min: int, mult: int = 2) -> Path:
    """临时探活册（跑批配置面：w_min 是配置值——引擎零字面量）。"""
    doc = REPO_POLICY.read_text(encoding="utf-8")
    start = doc.index("[convergence]")
    patched = (doc[:start]
               + f"[convergence]\nenabled = true\nw_min = {w_min}\n"
                 f"close_window_mult = {mult}\ncount_as_judged = true\n")
    tmp = Path(tempfile.mkdtemp(prefix="b61-conv-")) / "liveness-policy.toml"
    tmp.write_text(patched, encoding="utf-8")
    return tmp


def _result(passed: bool, targets: list[str], rc: int | None = None,
            summary: str = "") -> dict:
    return {"passed": passed,
            "returncode": rc if rc is not None else (0 if passed else 1),
            "summary": summary.splitlines() or [],
            "output_sha": conv.__dict__["_f_digest"](frozenset(targets)) or "x",
            "failure_targets": list(targets)}


class WindowExams(unittest.TestCase):
    """CONV-03 窗口口径（纯函数面——与数学册 CONV-02/03 逐条对表）。"""

    def test_01_treadmill_4041(self):
        """③ 跑步机（4041 型）：同失败集恒定 → 窗口＝全部失败面观测。"""
        rows = [{"face": "fail", "f": ["a", "b"], "digest": "dab"}] * 5
        window, anchor, total = conv.stall_window({"rows": rows})
        self.assertEqual((window, total), (5, 5))
        self.assertEqual(anchor, "dab")          # 锚＝本段最早那枚

    def test_02_978_green_boundary(self):
        """①a 978 型：红面 3 发＋绿面 19 发 → 窗口＝0（永不误伤晚交大补丁）。"""
        rows = ([{"face": "fail", "f": ["t1"], "digest": "dt"}] * 3
                + [{"face": "green", "f": [], "digest": ""}] * 19)
        window, anchor, total = conv.stall_window({"rows": rows})
        self.assertEqual((window, anchor), (0, ""))
        self.assertEqual(total, 3)

    def test_03_slow_improvement_negative(self):
        """② CONV-03 负例：F 缓慢改善（每几发一次红转绿）→ 窗口被归零，不开火。"""
        rows = ([{"face": "fail", "f": ["a", "b", "c"], "digest": "d3"}] * 4
                + [{"face": "fail", "f": ["a", "b"], "digest": "d2"}] * 4
                + [{"face": "fail", "f": ["a"], "digest": "d1"}] * 4)
        window, _anchor, _total = conv.stall_window({"rows": rows})
        self.assertEqual(window, 4)              # 只有最后一段（无 progress 段）
        # w_min=6（跑批配置面）时 4 < 6 → 不开火。
        os.environ["SIH_LIVENESS_POLICY"] = str(_policy(6))
        try:
            self.assertEqual(conv.probation_level(window, 6), "")
        finally:
            del os.environ["SIH_LIVENESS_POLICY"]

    def test_04_regression_after_green(self):
        """绿后再红：窗口只数 progress 之后的失败面观测。"""
        rows = ([{"face": "fail", "f": ["a"], "digest": "da"}]
                + [{"face": "green", "f": [], "digest": ""}] * 3
                + [{"face": "fail", "f": ["a", "b"], "digest": "dab"}])
        window, _anchor, total = conv.stall_window({"rows": rows})
        self.assertEqual((window, total), (1, 2))

    def test_05_probation_levels(self):
        """级位判据：w_min=0 休眠；≥w_min 缓刑；≥w_min×mult 强制。"""
        self.assertEqual(conv.probation_level(5, 0), "")
        self.assertEqual(conv.probation_level(4, 4), "probation")
        self.assertEqual(conv.probation_level(8, 4), "force")
        os.environ["SIH_LIVENESS_POLICY"] = str(_policy(4, mult=3))
        try:
            self.assertEqual(conv.probation_level(8, 4), "probation")
            self.assertEqual(conv.probation_level(12, 4), "force")
        finally:
            del os.environ["SIH_LIVENESS_POLICY"]

    def test_06_gap_not_counted(self):
        """⑤ gap 面（收集崩）不入序不计时——trajectory 只收有效观测。"""
        history = [{"tool": "run_tests", "result": _result(False, ["a"])},
                   {"tool": "run_tests", "result": {"passed": False,
                                                    "returncode": 4}},
                   {"tool": "run_tests", "result": _result(False, ["a"])},
                   {"tool": "read_file", "result": {"path": "x"}}]
        os.environ["SIH_LIVENESS_POLICY"] = str(_policy(2))
        try:
            traj = conv.trajectory(history)
            self.assertEqual(len(traj["rows"]), 2)
            self.assertEqual(traj["gaps"], 1)
        finally:
            del os.environ["SIH_LIVENESS_POLICY"]


class BestExams(unittest.TestCase):
    """best 快照（护栏＋分层选优）。"""

    def test_10_evidence_guardrail(self):
        """④ 护栏：无 run_tests 证据的候选不参选（没跑过测试的 diff 无资格）。"""
        cands = [{"diff": "d1", "n_pass": 99, "n_fail": 0, "f": [],
                  "has_run_tests_evidence": False}]
        self.assertIsNone(conv.select_best(cands))
        cands[0]["has_run_tests_evidence"] = True
        self.assertIsNotNone(conv.select_best(cands))

    def test_11_layered_selection(self):
        """④ 分层判据：通过数 desc → 失败数 asc → F 字典序。"""
        a = {"diff": "A", "n_pass": 3, "n_fail": 2, "f": ["x", "y"],
             "has_run_tests_evidence": True}
        b = {"diff": "B", "n_pass": 5, "n_fail": 2, "f": ["x", "y"],
             "has_run_tests_evidence": True}
        c = {"diff": "C", "n_pass": 5, "n_fail": 1, "f": ["x"],
             "has_run_tests_evidence": True}
        d = {"diff": "D", "n_pass": 5, "n_fail": 1, "f": ["a"],
             "has_run_tests_evidence": True}
        self.assertEqual(conv.select_best([a, b, c, d])["diff"], "D")

    def test_12_archive_fail_and_green(self):
        """失败面新低存档；绿面（F=∅）新低也存档（978 型 best＝全绿那轮）。"""
        cands, cand = conv.archive_on_new_low(
            [], {"face": "fail", "f": frozenset({"a"})}, "diff1", 1, 1)
        self.assertEqual(len(cands), 1)
        cands, cand = conv.archive_on_new_low(
            cands, {"face": "green"}, "diff2", 2, 0)
        self.assertEqual(len(cands), 2)
        self.assertEqual(cand["n_fail"], 0)
        # 非新低不存档；gap 不存档。
        cands, cand = conv.archive_on_new_low(
            cands, {"face": "fail", "f": frozenset({"a", "b"})}, "diff3", 0, 2)
        self.assertIsNone(cand)
        cands, cand = conv.archive_on_new_low(
            cands, {"face": "gap"}, "diff4", 0, 0)
        self.assertIsNone(cand)


class _Rig(unittest.TestCase):
    """引擎方法面的共用工装：真 Session（tmp）＋ Engine.__new__（免全量初始化）。"""

    def _make_session(self) -> Session:
        tmp = Path(tempfile.mkdtemp(prefix="b61-sess-"))
        s = Session(tmp / "s1", Artifacts(tmp / "s1" / "artifacts"))
        s.ledger.append("session.opened", {"task": "t", "base_commit": ""})
        # 会话工作区＝微型 git 仓（一笔基线提交＋一处改动——workspace_diff 有据）。
        subprocess.run(["git", "init", "-q", str(s.work)], check=True)
        subprocess.run(["git", "-C", str(s.work), "config", "user.email", "t@t"],
                       check=True)
        subprocess.run(["git", "-C", str(s.work), "config", "user.name", "t"],
                       check=True)
        (s.work / "code.py").write_text("x = 1\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(s.work), "add", "-A"], check=True)
        subprocess.run(["git", "-C", str(s.work), "commit", "-qm", "base"],
                       check=True)
        (s.work / "code.py").write_text("x = 2\n", encoding="utf-8")
        return s

    def _engine(self) -> Engine:
        eng = Engine.__new__(Engine)             # 免全量初始化（只测收敛面方法）
        eng._conv_best = {}
        eng._conv_seen_rows = {}
        return eng

    def _policy_env(self, w_min: int, mult: int = 2) -> None:
        os.environ["SIH_LIVENESS_POLICY"] = str(_policy(w_min, mult))

    def _hist(self, f: list[str], n: int) -> list:
        return [{"tool": "run_tests", "result": _result(False, f)}] * n

    def tearDown(self):
        os.environ.pop("SIH_LIVENESS_POLICY", None)


#: batch2 真实 978 轨迹（22 发跑测；provenance＝_sup-b68 tail-sessions/978-*.jsonl
#: ＋fsets-978，2026-11-28 冻结账——真会话 1 的失败集 {test_linter_noqa_with_
#: templating}（逐字）＋真会话 2 的 19 发全绿（t=5521–5858）；会话内嵌＝考题
#: 自包含，数据一字不改写）。
TRAJ_978 = ([{"tool": "run_tests", "result": _result(False, [
    "test/core/linter_test.py::test_linter_noqa_with_templating"])}] * 3
    + [{"tool": "run_tests", "result": _result(True, [])}] * 19)


class NineSevenEightReplay(_Rig):
    """① 978 回放：best 被保留 → 强制收卷交 best（防「441 轮答案被丢」）。"""

    def test_20_replay_best_is_green_final(self):
        """真实轨迹重放 → best 快照＝全绿那轮（|F|=0 新低存档）不被红面盖掉。"""
        eng = self._engine()
        s = self._make_session()
        st = {"history": {"verifier": TRAJ_978}, "base_commit": ""}
        self._policy_env(2)
        eng._conv_archive_best(s, st, {"id": "verifier"})
        best = conv.select_best(eng._conv_best[str(s.dir)])
        self.assertIsNotNone(best)
        self.assertEqual(best["n_fail"], 0)          # best＝全绿那轮
        self.assertEqual(best["f"], [])
        # 存档进了工件仓（ref 可取回）。
        blob = s.artifacts.get(best["ref"])
        self.assertEqual(blob.get("kind"), "conv_best_snapshot")
        self.assertTrue(blob.get("diff").strip())

    def test_21_conv_state_ref_on_ledger(self):
        """F 轨迹状态随请求落账（规范序列化）→ runner 从账上 ref 现读 best。"""
        from bench.runner import session_conv_best_ref
        # 待开口：bench 的函数级读面（runner／bank／judge／semantic_gate／local_bridges 等）
        # 无命令口——CLI 注册表「bench」行只有 list／prepare／selfcheck／gate／run／
        # scorecard／report 七口（题库与跑批级），给不出模块级函数；待设备开口
        # 「可指定模块与夹具的分命令口」。
        eng = self._engine()
        s = self._make_session()
        st = {"history": {"verifier": TRAJ_978}, "base_commit": ""}
        self._policy_env(2)
        eng._conv_archive_best(s, st, {"id": "verifier"})
        marks = eng._conv_state_marks(s, st, {"id": "verifier"})
        self.assertIn("conv_state", marks)
        self.assertTrue(marks["conv_state"]["best_ref"])
        s.ledger.append("model.requested", dict(marks))
        self.assertEqual(session_conv_best_ref(s.dir),
                         marks["conv_state"]["best_ref"])

    def test_22_forced_submit_takes_best_not_current(self):
        """强制收卷交 best（不是当前树）：当前工作区比 best 更差时也交 best。"""
        from bench.runner import apply_best_snapshot
        eng = self._engine()
        s = self._make_session()
        st = {"history": {"verifier": TRAJ_978}, "base_commit": ""}
        self._policy_env(2)
        eng._conv_archive_best(s, st, {"id": "verifier"})
        best = conv.select_best(eng._conv_best[str(s.dir)])
        # 当前工作区继续变坏（把文件改烂——「当前树」不再是 441 轮那份答案）。
        (s.work / "code.py").write_text("x = broken !!!\n", encoding="utf-8")
        current_patch, _err = conv.workspace_diff(s.work, "")
        best_patch = best["diff"]
        self.assertNotEqual(current_patch, best_patch)
        got_text, got_err, used_ref = apply_best_snapshot(
            current_patch, "", s, best["ref"])
        self.assertEqual(used_ref, best["ref"])
        self.assertEqual(got_text, best_patch)       # 交的是 best，不是烂掉的当前树
        self.assertEqual(got_err, "")
        # 护栏：ref 取不到＝照旧收当前补丁（不造空 diff）。
        got_text, got_err, used_ref = apply_best_snapshot(current_patch, "e", s, "")
        self.assertEqual(used_ref, "")
        self.assertEqual(got_text, current_patch)
        self.assertEqual(got_err, "e")


class GateLevelExams(_Rig):
    """缓刑／强制收卷两级（引擎方法面——真账本真工件仓）。"""

    def test_30_probation_notice_once_per_anchor(self):
        """缓刑：窗口 ≥ W_min 投一次；同锚不重复投。"""
        eng = self._engine()
        s = self._make_session()
        st = {"history": {"verifier": self._hist(["a"], 5)}, "base_commit": ""}
        self._policy_env(4)
        notice = eng._conv_notice(s, st, {"id": "verifier"})
        self.assertIsNotNone(notice)
        self.assertIn("没有任何缩小", notice)
        anchor = conv.stall_window(eng._conv_traj(s, st, {"id": "verifier"}))[1]
        s.ledger.append("model.requested", {"conv_probation": True,
                                            "conv_anchor": anchor})
        self.assertIsNone(eng._conv_notice(s, st, {"id": "verifier"}))

    def test_31_force_requires_probation_first(self):
        """强制收卷级：缓刑未投＝不收口；缓刑投过＋窗口再涨＝收口（task.failed）。"""
        eng = self._engine()
        s = self._make_session()
        st = {"history": {"verifier": self._hist(["a"], 8)}, "base_commit": ""}
        self._policy_env(4)                       # mult=2 → force 在 8
        self.assertFalse(eng._check_convergence(s, st, {"id": "verifier"}))
        anchor = conv.stall_window(eng._conv_traj(s, st, {"id": "verifier"}))[1]
        s.ledger.append("model.requested", {"conv_probation": True,
                                            "conv_anchor": anchor})
        self.assertTrue(eng._check_convergence(s, st, {"id": "verifier"}))
        failed = [ev for ev in s.ledger.events if ev["type"] == "task.failed"]
        self.assertEqual(len(failed), 1)
        payload = failed[0]["payload"]
        self.assertEqual(payload["rule"], "CONV-03")
        self.assertTrue(payload["count_as_judged"])
        self.assertIn("best", payload["reason"])

    def test_32_dormant_by_default(self):
        """缺省（w_min=0）＝闸休眠：不提醒、不收口、状态标记不挂（零行为变化）。"""
        eng = self._engine()
        s = self._make_session()
        st = {"history": {"verifier": self._hist(["a"], 50)}, "base_commit": ""}
        self.assertIsNone(eng._conv_notice(s, st, {"id": "verifier"}))
        self.assertFalse(eng._check_convergence(s, st, {"id": "verifier"}))
        self.assertEqual(eng._conv_state_marks(s, st, {"id": "verifier"}), {})


class RunnerReaderExams(_Rig):
    """跑批层读面：session_convergence／closeout_class（不新增闭集值）。"""

    def test_40_session_convergence_reader(self):
        from bench.runner import session_convergence, closeout_class
        eng = self._engine()
        s = self._make_session()
        st = {"history": {"verifier": self._hist(["a"], 8)}, "base_commit": ""}
        self._policy_env(4)
        anchor = conv.stall_window(eng._conv_traj(s, st, {"id": "verifier"}))[1]
        s.ledger.append("model.requested", {"conv_probation": True,
                                            "conv_anchor": anchor})
        eng._check_convergence(s, st, {"id": "verifier"})
        conv_close = session_convergence(s.dir)
        self.assertEqual(conv_close["rule"] if "rule" in conv_close else
                         "CONV-03", "CONV-03")
        self.assertTrue(conv_close["count_as_judged"])
        self.assertEqual(closeout_class({"reason": conv_close["reason"]}),
                         "forced_submit")          # 同归既有类——不新增闭集值

    def test_41_failclosed_f_extraction(self):
        """适配器 fail-closed：无身份输出＝F=None（不造数据）；键不落。"""
        self.assertIsNone(conv.f_of({"passed": False, "returncode": 1,
                                     "summary": [], "output_sha": "x"}))
        # 文本面回落：summary∪excerpt 有 FAILED 行 → F 有据。
        res = {"passed": False, "returncode": 1, "output_sha": "x",
               "summary": ["FAILED test/a.py::t1 - AssertionError"] * 1}
        self.assertEqual(conv.f_of(res), frozenset({"test/a.py::t1"}))


if __name__ == "__main__":
    unittest.main()

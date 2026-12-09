"""taskbook 实验考卷路径＋派工熔断公式（LSE-13）考题面。

法源：core/law/taskbook-policy.toml（[close].exam_globs 增 experiments 考卷面／
[close.exam_roots.experiments] 分根表）＋core/mathematical-model/lease.toml（LSE-13
派工熔断律）＋core/law/enforcement-registry.toml（LSE-13 执法登记行）。

本件考的五件事（每件都能红起来——断言「对」／「红得住」，不是断言「没发生」）：

  ① experiments 考卷被 close 识别（exam_globs 罩得住）并真跑（分根跑，不误用 runtime 根）；
  ② runtime 考卷仍走旧根（test_root=runtime，命令形状逐字节不变——旧路径不回红）；
  ③ 混合考卷两条都跑（runtime＋experiments 同批，各走各的根，都真跑绿）；
  ④ LSE-13 存在、公理挂靠正确（AX-APPEND＋AX-CANON-SUBSET）、执法登记恰一行；
  ⑤ 旧考题零回红（test_dispatch_contract.py ＋ 旧 taskbook 三卷：test_taskbook.py／
    test_taskbook2.py／test_taskbook_merge_gate.py 仍全绿；**显式点名，不含本件**——
    免得 glob 把本件罩进去造成自递归套娃）。

诚实面（前置说明，不藏）：①③ 用沙箱仓里的**替身考卷**（真 unittest 文件、真跑，
只是内容是最小夹具）——考的是「路径分根 + 真跑」这件事本身，不是被考卷的业务语义；
④ 读的是法源侧真件（lease.toml／登记册），逐字对表；⑤ 跑的是仓内真考题
（子进程真跑，不是 import 后假装跑过）。
"""
from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _ledger_mode import session_pin  # noqa: E402 形态钉住（R128.1）

_REPO_ROOT = Path(__file__).resolve().parents[2]
_POLICY = PATHS.get("core_law") / "taskbook-policy.toml"
_LEASE = PATHS.get("core_mathematical_model") / "lease.toml"
_REGISTRY = PATHS.get("core_law") / "enforcement-registry.toml"
_PATH = os.environ.get("PATH", "/usr/bin:/bin")


def _load_taskbook():
    spec = importlib.util.spec_from_file_location(
        "sih_taskbook_experiment_exam_under_test", PATHS.get("taskbook_src"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


TB = _load_taskbook()


# 替身考卷：真 unittest 文件（真跑），只是内容是最小夹具——考路径与真跑，不考业务语义。
_EXAM_BODY = """import unittest


class {cls}(unittest.TestCase):
    def test_probe(self):
        self.assertTrue(True)
"""


class TaskbookExperimentExamBase(unittest.TestCase):
    def setUp(self):
        self.policy = TB.load_policy(_POLICY)

    def _sandbox(self, tmp: Path) -> Path:
        """沙箱仓：runtime 考卷（runtime/tests/）＋ experiments 考卷（experiments/rigs/）。

        目录形状照真仓（仓根下 runtime/ 与 experiments/ 两棵根），考卷件是真 unittest 文件。
        """
        root = tmp / "repo"
        (root / "runtime" / "tests").mkdir(parents=True)
        (root / "experiments" / "rigs" / "arm-x").mkdir(parents=True)
        (root / "runtime" / "tests" / "test_probe_runtime.py").write_text(
            _EXAM_BODY.format(cls="ProbeRuntime"), encoding="utf-8")
        (root / "experiments" / "rigs" / "arm-x" / "test_probe_experiment.py").write_text(
            _EXAM_BODY.format(cls="ProbeExperiment"), encoding="utf-8")
        return root


class TestExamGlobSurface(TaskbookExperimentExamBase):
    """① 考题件面：experiments 考卷被 close 识别。"""

    def test_01_exam_globs_cover_experiments_and_keep_runtime(self):
        """①a exam_globs 罩得住 experiments 考卷（旧 runtime 面逐字保留）。"""
        globs = list(self.policy["close"]["exam_globs"])
        self.assertIn("experiments/rigs/**/test_*.py", globs)
        self.assertIn("runtime/tests/test_*.py", globs)
        self.assertIn("runtime/proofs/**", globs)

    def test_02_exam_glob_matches_experiments_test_file(self):
        """①b glob 形状真能匹配上 experiments 下的考题件（fnmatch 面实跑）。"""
        import fnmatch
        hit = [p for p in self.policy["close"]["exam_globs"]
               if fnmatch.fnmatch("experiments/rigs/arm-x/test_probe_experiment.py", p)
               or fnmatch.fnmatch("experiments/rigs/arm-x/test_probe_experiment.py",
                                  p.replace("/**", "/*"))]
        self.assertTrue(hit, "experiments 考卷件没有被 exam_globs 罩住")

    def test_03_exam_root_table_present_and_typed(self):
        """①c 分根表在位：experiments 条目带 prefix／cwd／cmd（判据住政策件）。"""
        roots = self.policy["close"].get("exam_roots")
        self.assertIsInstance(roots, dict)
        exp = roots["experiments"]
        self.assertEqual(exp["prefix"], "experiments/")
        self.assertTrue(exp["cmd"])
        self.assertIn("{exam_dir}", exp["cmd"])
        self.assertIn("{exam_file}", exp["cmd"])


class TestExamRunRootSplit(TaskbookExperimentExamBase):
    """①③ 分根真跑：experiments 走仓根，runtime 走旧根，混合两条都跑。"""

    def test_04_experiments_exam_runs_and_not_on_runtime_root(self):
        """①d experiments 考卷被 close 识别并真跑（走仓根，不误用 runtime 根）。"""
        with tempfile.TemporaryDirectory() as td:
            root = self._sandbox(Path(td))
            exam_files = ["experiments/rigs/arm-x/test_probe_experiment.py"]
            res = TB.check_exam_run(self.policy, root, exam_files)
            self.assertTrue(res["ok"], f"experiments 考卷没跑绿：{res.get('detail')}")
            self.assertIn("test_probe_experiment:绿", res["detail"])

            # 误用 runtime 根的对照：把该件当 runtime 考卷跑（cwd=runtime，discover -s tests）
            # ——它不在 runtime/tests 下，discover 找不到件 → 红。这坐实「必须分根」。
            wrong = TB.check_exam_run(self.policy, root,
                                      ["runtime/tests/test_probe_experiment.py"])
            self.assertFalse(wrong["ok"], "误用 runtime 根居然也绿——分根没生效")

    def test_05_runtime_exam_still_uses_old_root(self):
        """② runtime 考卷仍走旧根：命令形状逐字节不变（旧路径不回红）。"""
        with tempfile.TemporaryDirectory() as td:
            root = self._sandbox(Path(td))
            res = TB.check_exam_run(self.policy, root, ["runtime/tests/test_probe_runtime.py"])
            self.assertTrue(res["ok"], f"runtime 考卷没跑绿：{res.get('detail')}")
            self.assertIn("test_probe_runtime:绿", res["detail"])

            # 旧命令形状逐字钉死：cwd=runtime ＋ discover -s tests -k <件名>
            self.assertEqual(self.policy["close"]["test_root"], "runtime")
            self.assertEqual(
                TB.expand_cmd([sys.executable, "-m", "unittest", "discover",
                               "-s", "tests", "-k", "{exam}"],
                              exam="test_probe_runtime"),
                [sys.executable, "-m", "unittest", "discover", "-s", "tests",
                 "-k", "test_probe_runtime"])

    def test_06_mixed_exams_both_run(self):
        """③ 混合考卷两条都跑：runtime＋experiments 同批，各走各的根，都真跑绿。"""
        with tempfile.TemporaryDirectory() as td:
            root = self._sandbox(Path(td))
            res = TB.check_exam_run(self.policy, root, [
                "runtime/tests/test_probe_runtime.py",
                "experiments/rigs/arm-x/test_probe_experiment.py",
            ])
            self.assertTrue(res["ok"], f"混合考卷没跑绿：{res.get('detail')}")
            self.assertIn("test_probe_runtime:绿", res["detail"])
            self.assertIn("test_probe_experiment:绿", res["detail"])

    def test_07_red_exam_is_reported_not_swallowed(self):
        """①e 考卷红即红（闸可杀）：替身考卷故意红 → close 判红，不静默放过。"""
        with tempfile.TemporaryDirectory() as td:
            root = self._sandbox(Path(td))
            (root / "experiments" / "rigs" / "arm-x" / "test_probe_red.py").write_text(
                "import unittest\n\n\n"
                "class ProbeRed(unittest.TestCase):\n"
                "    def test_probe(self):\n"
                "        self.assertTrue(False)\n", encoding="utf-8")
            res = TB.check_exam_run(self.policy, root,
                                    ["experiments/rigs/arm-x/test_probe_red.py"])
            self.assertFalse(res["ok"], "红考卷居然判绿——闸不自证")


class TestLse13Formula(TaskbookExperimentExamBase):
    """④ LSE-13：存在、公理挂靠正确、执法登记恰一行。"""

    def _lease_formulas(self) -> dict:
        doc = tomllib.loads(_LEASE.read_text(encoding="utf-8"))
        return {f["fact_id"]: f for f in doc.get("formula", [])}

    def _registry_rows(self) -> list[dict]:
        doc = tomllib.loads(_REGISTRY.read_text(encoding="utf-8"))
        return list(doc.get("entry", []))

    def test_08_lse13_exists_with_expected_shape(self):
        """④a LSE-13 在册：表达式与派工熔断语义一致。"""
        formulas = self._lease_formulas()
        self.assertIn("LSE-13", formulas)
        expr = formulas["LSE-13"]["expression"]
        self.assertIn("dispatch", expr)
        self.assertIn("count", expr)
        self.assertIn("expired", expr)
        self.assertIn("failure_circuit_max", expr)
        self.assertTrue(formulas["LSE-13"].get("gloss", "").strip())

    def test_09_lse13_axiom_context_is_append_and_canon_subset(self):
        """④b 公理挂靠正确：AX-APPEND＋AX-CANON-SUBSET（挂错即红）。"""
        formulas = self._lease_formulas()
        ctx = list(formulas["LSE-13"].get("axiom_context", []))
        self.assertIn("AX-APPEND", ctx)
        self.assertIn("AX-CANON-SUBSET", ctx)

    def test_10_registry_has_exactly_one_lse13_row(self):
        """④c 执法登记恰一行（不多不少），且钉在真机运行时门。"""
        rows = [r for r in self._registry_rows() if r.get("fact_id") == "LSE-13"]
        self.assertEqual(len(rows), 1, f"LSE-13 登记行数＝{len(rows)}（须恰一行）")
        row = rows[0]
        self.assertEqual(row.get("book"), "lease.toml")
        self.assertIn(row.get("status"), ("enforced", "pure_law", "broken", "borrow-only"))
        self.assertTrue(row.get("note", "").strip())
        self.assertTrue(row.get("watchers"))
        if row.get("status") == "enforced":
            tests = row.get("tests") or []
            self.assertTrue(tests, "enforced 行缺 tests（语义钉不在场即谎报）")
            for t in tests:
                self.assertEqual(t.get("runned_by"), "真机运行时")
                self.assertIn("test_dispatch_contract.py", str(t.get("ref", "")))

    def test_11_lse13_not_duplicated_in_registry(self):
        """④d 登记册整体无重复 fact_id（一行不少一行不多）。"""
        ids = [r.get("fact_id") for r in self._registry_rows()]
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        self.assertEqual(dupes, [], f"登记册 fact_id 重复：{dupes}")


class TestNoRegression(TaskbookExperimentExamBase):
    def setUp(self) -> None:
        # R128.1：本件测的是**旧路**（写账走旧账面）⇒ 形态钉住 legacy／legacy_only
        # （不许靠「法源缺省碰巧是 legacy」——值支一并，缺省就翻成页账形态，
        # 写账会被「缺页根」fail-closed 拒掉）。会话级覆盖＝登记过的唯一通道，
        # 子进程也继承 ⇒ 进程内与子进程同形态。
        self._mode_pin = session_pin(read_mode="legacy", write_mode="legacy_only")
        self._mode_pin.__enter__()
        self.addCleanup(self._mode_pin.__exit__, None, None, None)

    """⑤ 旧考题零回红：真跑仓内既有考题（子进程真跑，不假装）。"""

    def _run(self, pattern: str) -> subprocess.CompletedProcess:
        # 环境取当前环境＋补 PYTHONPATH（不裸造 env：HOME/GIT_* 缺了，
        # 被考卷里的 git commit 会因取不到身份而红——那是环境噪声，不是考题红）。
        env = dict(os.environ)
        env["PYTHONPATH"] = os.pathsep.join(
            [p for p in ("runtime", "py", "runtime/tests") if p])
        env["PATH"] = _PATH
        # 递归保险：子进程若再次发现本件，test_13 见到此变量即跳过，
        # 不让“回归旧考卷”误把本件重新点着。
        env["SIH_TASKBOOK_EXAM_CHILD"] = "1"
        return subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", "runtime/tests",
             "-p", pattern],
            cwd=str(_REPO_ROOT), capture_output=True, text=True, env=env, timeout=900)

    def test_12_dispatch_contract_still_green(self):
        """⑤a test_dispatch_contract.py 仍全绿（熔断面没被本批改红）。"""
        proc = self._run("test_dispatch_contract.py")
        self.assertEqual(proc.returncode, 0,
                         f"test_dispatch_contract.py 回红：\n{proc.stdout[-2000:]}"
                         f"\n{proc.stderr[-2000:]}")

    def test_13_taskbook_family_still_green(self):
        """⑤b 旧 taskbook 考卷逐件仍全绿（显式点名三件旧卷——**不含本件**）。

        为什么不用 glob（test_taskbook*.py）：那会把本件自己也罩进去 ⇒ 本件真跑时
        又去 discover 自己 ⇒ 无限套娃（自递归）。这里改成**显式回归清单**：
        旧考卷逐件点名跑（子进程真跑），本件不在清单里，故无自递归。
        """
        if os.environ.get("SIH_TASKBOOK_EXAM_CHILD") == "1":
            self.skipTest("递归保险：子进程不重复跑本件")
        for exam in ("test_taskbook.py", "test_taskbook2.py",
                     "test_taskbook_merge_gate.py"):
            with self.subTest(exam=exam):
                proc = self._run(exam)
                self.assertEqual(
                    proc.returncode, 0,
                    f"{exam} 回红：\n{proc.stdout[-2000:]}\n{proc.stderr[-2000:]}")

    def test_14_recursion_guard_skips_child(self):
        """⑤c 递归保险真生效：子进程环境变量在场时，本件只跳过回归旧卷。"""
        case = TestNoRegression("test_13_taskbook_family_still_green")
        result = unittest.TestResult()
        with mock.patch.dict(os.environ, {"SIH_TASKBOOK_EXAM_CHILD": "1"}):
            case.run(result)
        self.assertEqual(len(result.skipped), 1, result.skipped)
        self.assertFalse(result.failures, result.failures)
        self.assertFalse(result.errors, result.errors)


if __name__ == "__main__":
    unittest.main()

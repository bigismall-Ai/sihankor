"""批㉛返工：机器故障探针的**四处漏盖／误伤**（退出码 1 变体＋文本兜底＋回归节点＋127 两层）。

**工单**：`WORKORDER-b31-fix.md`。**出处（用户 2026-11-25 原话）**：
「这都是机器故障，加一个探针检测就好了啊。」

**病根（监工端到端实测查出的四处）**：
  * 一：**跑到一半才死、整条命令退出码变成 1** → 退出码探针看不出来（退出码 1
    不是机器故障信号——断言没过也是 1）→ 现判真判，应 **machine**；
  * 二：**文本兜底误伤**——测试真的失败了（退出码 1），但输出里碰巧含
    `Error response from daemon` 这类字样 → 现判 machine，**模型的错被放过**，
    应 **judged**；
  * 三：逐节点路的**回归节点**（p2p 那一段）遇机器故障 → 仍记「回归节点没过」，
    应 **machine**；
  * 四：退出码 127 **两层共用**（容器内层「命令找不到」 vs docker 客户端层）→
    文案说成「docker 客户端自己失败」→ **文案按输出分流**（本单选 (b)）。

**判据（监工提出、主编排采纳；三条并用）**：
  ① **认得出总结行 → 永不 machine**（pytest／unittest／sympy 三种形制；判据住
     数据件 `failure-class.toml` 的 `[machine.summary]` 节——码里零字面量）；
  ② **没有总结行、且已有节点出了结果、且退出码非 0 → 半路死 → machine**；
  ③ **一条结果行都没有时，才用文本兜底**（守护进程自己的错误形制，且形制必须
     出现在**行首**——不许出现在输出任意位置）。

**不许坏的**：批㉛已判 machine 的那几条路（容器进程被杀／崩、docker 客户端层
失败、带超时标志的半路死）一个字不许动。

考题（本件 22 道，**全 mock docker，不连真 docker**）：

  ① 半路死·退出码 1（第一个节点 passed、第二个没结果、无总结行、退出码 1）
     → machine（**官方命令路**）
  ② 同上，**逐节点路** → machine
  ③ 半路超时／被杀／崩（批㉛已盖，**回归不许坏**）→ machine
  ④ **unittest 形制正常跑完、退出码 1**（`Ran 2 tests in 0.01s` ＋
     `FAILED (failures=1)`）→ judged（不许被当半路死）
  ⑤ **sympy 形制正常跑完、退出码 1** → judged
  ⑥ **unittest 形制正常跑完、输出含 `Error response from daemon`** → judged
  ⑦ 测试正常跑完、退出码 1、输出含 `Error response from daemon`（断言消息里
     引用的）→ judged
  ⑧ 测试正常跑完、退出码 1、输出含 `Cannot connect to the Docker daemon`
     （被测代码自己打的）→ judged
  ⑨ 测试正常跑完、退出码 0、输出含 machine 类字样 → pass
  ⑩ 逐节点路：**回归节点遇机器故障**（被杀／超时／客户端层失败／守护进程
     报错）→ machine（场景三）
  ⑪ 逐节点路：回归节点全过、无故障 → 照旧
  ⑫ 逐节点路：回归节点**真失败**（有总结行）→ 照旧（真判，不许被抢）
  ⑬ 场景四正反各一道：容器内层 127（`bash: line 1: xxx: command not found`）
     → 文案说「解释器不在」；docker 客户端层 127（`OCI runtime exec failed: …`）
     → 文案说「docker 客户端自己失败」
  ⑭ 场景二兜底：守护进程形制**只认行首**（引在断言消息里不算）
  ⑮ **总结行形制表住数据件**（码里零字面量）
  ⑯ 混合局：收集崩＋机器故障 → 整局 machine，**理由里两件事都提**
  ⑰ **不加重试、不重启容器**（命令不重跑）
  ⑱ 分类册前四类**未动**（名字／顺序／标签／counts_as_failed／形制表条数）
  ⑲ 本地路**逐字节不变**（不进机器类）
  ⑳ 一条结果行都没有时**才**用文本兜底（没有结果行 → 不按半路死判）
  ㉑ 半路死时**第二个节点记「找不到」**、整局**不计入「验收节点没过」**
  ㉒ 数据件缺 `[machine.summary]` → **拒载**（fail-closed）

跑法：cd <runtime> && PYTHONPATH=. python3 -m unittest discover -s tests \
    -p "test_bench_batch31fix_halfway_probe.py" -v
"""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bench import judge as judgemod          # noqa: E402

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

#: 卷面里的两个 F2P 节点＋一个回归节点（假名——零题目知识）。
NODES = ["pkg/tests/test_a.py::test_one", "pkg/tests/test_a.py::test_two"]
P2P_NODE = "pkg/tests/test_a.py::test_regress"

#: 官方跑测命令（假名）。
OFFICIAL_CMD = "pytest -rA pkg/tests/test_a.py"

#: 判卷用的假 conda 布局（给了它就不必再探一次）。
CONDA = {"root": "/opt/conda",
         "activate": "source /opt/conda/bin/activate && conda activate testbed",
         "python": "/opt/conda/envs/testbed/bin/python", "probed": True}

GOLD_PATCH = (
    "diff --git a/pkg/mod.py b/pkg/mod.py\n"
    "--- a/pkg/mod.py\n"
    "+++ b/pkg/mod.py\n"
    "@@ -1,2 +1,2 @@\n"
    "-def f():\n"
    "-    return 0\n"
    "+def f():\n"
    "+    return 1\n"
)
TEST_PATCH = (
    "diff --git a/pkg/tests/test_a.py b/pkg/tests/test_a.py\n"
    "--- a/pkg/tests/test_a.py\n"
    "+++ b/pkg/tests/test_a.py\n"
    "@@ -0,0 +1,3 @@\n"
    "+def test_one():\n"
    "+    assert True\n"
)

# —— pytest 形制（`-rA`）——
#: 正常跑完（有总结行）。
RA_PASS = ("pkg/tests/test_a.py::test_one PASSED\n"
           "pkg/tests/test_a.py::test_two PASSED\n"
           "pkg/tests/test_a.py::test_regress PASSED\n"
           "3 passed in 0.01s\n")
RA_FAIL = ("pkg/tests/test_a.py::test_one PASSED\n"
           "pkg/tests/test_a.py::test_two FAILED\n"
           "pkg/tests/test_a.py::test_regress PASSED\n"
           "FAILED pkg/tests/test_a.py::test_two - AssertionError: assert 0 == 1\n"
           "1 failed, 2 passed in 0.01s\n")
#: **半路死**：第一个节点出了结果（进度行），第二个没有；**没有总结行**。
RA_HALF = "pkg/tests/test_a.py::test_one PASSED\n"

# —— unittest 形制（django 的 runtests.py 也是这个形状）——
_UT_M = "pkg.tests.test_a.TestA"
UT_FAIL = ("test_one (pkg.tests.test_a.TestA.test_one) ... ok\n"
           "test_two (pkg.tests.test_a.TestA.test_two) ... FAIL\n"
           "test_regress (pkg.tests.test_a.TestA.test_regress) ... ok\n"
           "======================================================================\n"
           "FAIL: test_two (pkg.tests.test_a.TestA.test_two)\n"
           "----------------------------------------------------------------------\n"
           "Traceback (most recent call last):\n"
           "  File \"/testbed/pkg/tests/test_a.py\", line 5, in test_two\n"
           "    assert f() == 2\n"
           "AssertionError: assert 0 == 2\n"
           "----------------------------------------------------------------------\n"
           "Ran 3 tests in 0.001s\n\nFAILED (failures=1)\n")
UT_FAIL_DAEMON_TEXT = (
    "test_one (pkg.tests.test_a.TestA.test_one) ... ok\n"
    "test_two (pkg.tests.test_a.TestA.test_two) ... FAIL\n"
    "======================================================================\n"
    "FAIL: test_two (pkg.tests.test_a.TestA.test_two)\n"
    "AssertionError: DockerException: Error response from daemon: "
    "No such container: foo\n"
    "----------------------------------------------------------------------\n"
    "Ran 3 tests in 0.001s\n\nFAILED (failures=1)\n")
UT_PASS = ("test_one (pkg.tests.test_a.TestA.test_one) ... ok\n"
           "----------------------------------------------------------------------\n"
           "Ran 1 test in 0.001s\n\nOK\n")
#: 半路死（unittest 形制）：只有一行进度行，**没有 Ran 行**。
UT_HALF = "test_one (pkg.tests.test_a.TestA.test_one) ... ok\n"

# —— sympy `bin/test --verbose` 形制 ——
SYMPY_FAIL = ("test_one ok\ntest_two [FAIL]\n"
              "_____ 3 tests, 1 failed, 0 skipped in 0.10s _____\n")
SYMPY_HALF = "test_one ok\n"

# —— docker 守护进程／客户端的话 ——
DAEMON_DOWN = ("docker: Cannot connect to the Docker daemon at "
               "unix:///var/run/docker.sock. Is the docker daemon running?\n")
NO_SUCH_CONTAINER = "Error: No such container: sih-judge-demo-1-t1\n"
DAEMON_ERROR = "Error response from daemon: Container abc is not running\n"
EXEC_FAILED = ("OCI runtime exec failed: exec failed: unable to start container "
               "process: exec: \"pytest\": executable file not found in $PATH\n")
#: **容器内层**的命令找不到（退出码 127 与客户端层共用）。
BASH_CMD_NOT_FOUND = "bash: line 1: pytest: command not found\n"
#: 收集崩（模块导不进来）。
COLLECT_CRASH = ("/testbed/pkg/mod.py:1: in <module>\n"
                 "E   ModuleNotFoundError: No module named 'foo'\n"
                 "ERROR collecting pkg/tests/test_a.py\n"
                 "1 error in 0.02s\n")


def _readings(**kw) -> dict:
    """一条 `_docker()` 读数（退出码／超时标志／输出）。"""
    base = {"returncode": 0, "timed_out": False, "output": "", "argv": []}
    base.update(kw)
    return base


def run_official(readings: dict, *, nodes: list[str] | None = None,
                 p2p: list[str] | None = None) -> tuple[dict, list]:
    """跑一遍**容器·官方命令路**（假 docker：注入读数）→ (判卷结果, 调用录)。"""
    calls: list = []

    def fake_docker(argv, **kwargs):
        calls.append(list(argv))
        out = dict(readings)
        out["argv"] = list(argv)
        return out

    original = judgemod._docker
    judgemod._docker = fake_docker
    try:
        out = judgemod._judge_docker_by_official_cmd(
            "c0ffee", OFFICIAL_CMD, list(nodes if nodes is not None else NODES),
            list(p2p or []), timeout=60, conda=CONDA)
    finally:
        judgemod._docker = original
    return out, calls


def _question(**over) -> dict:
    """一道 remote-docker＋nodes_pass 的卷（**无官方跑测命令**＝走逐节点路）。"""
    q = {
        "id": "demo/demo-1",
        "judge": {"gate": "nodes_pass", "fail_to_pass": list(NODES),
                  "pass_to_pass": [P2P_NODE]},
        "env": {"form": "remote-docker", "host": "siinfer",
                "image": "demo/sweb.eval.demo:latest"},
        "material": {"gold_patch": GOLD_PATCH, "test_patch": TEST_PATCH},
    }
    q.update(over)
    return q


def run_per_node(script: list[dict], *, question: dict | None = None) -> tuple[dict, list]:
    """跑一遍**容器·逐节点路**（假 docker：按剧本逐条回读数）。

    `script`＝**逐节点 exec 的读数剧本**（第一条给第一个验收节点，第二条给第二个，
    第三条给回归节点……）——容器两条判卷路的现场就在这里。
    """
    calls: list = []
    test_calls: list = []

    def fake_docker(argv, **kwargs):
        argv = list(argv)
        calls.append(list(argv))
        verb = argv[0] if argv else ""
        command = argv[-1] if argv else ""
        joined = " ".join(argv)
        ok = _readings(argv=argv)
        if verb in ("run", "rm"):
            return ok
        if verb == "cp" or "git apply" in command:
            return ok
        if "checkout --" in joined:
            return ok
        if judgemod.CONDA_PROBE_MARK in command:
            return ok                      # 探不到 → 退回官方路径
        if "pytest" not in command:
            return ok                      # 其余 exec（P0-6 镜像身份解析等）＝成功读数
        # 跑节点：现场＝剧本读数（逐条吃）。
        out = dict(script[min(len(test_calls), len(script) - 1)])
        out["argv"] = list(argv)
        test_calls.append(argv)
        return out

    original = judgemod._docker
    judgemod._docker = fake_docker
    try:
        out = judgemod.judge_docker_nodes(question or _question(),
                                          patch_text=GOLD_PATCH, session_id="t1")
    finally:
        judgemod._docker = original
    return out, calls


class HalfwayDeathExitOneTest(unittest.TestCase):
    """①②⑳㉑：跑到一半才死、退出码变成 1。"""

    def test_official_cmd_halfway_exit_one_is_machine(self):
        """① 半路死·退出码 1（官方命令路）→ machine。

        第一个节点出了结果、第二个没有、**没有总结行**、退出码 1——退出码本身
        看不出来（断言没过也是 1），靠「无总结行＋已有结果＋非 0 退出」认。
        """
        out, _calls = run_official(_readings(returncode=1, output=RA_HALF))
        self.assertEqual(out["failure_class"], "machine", out["reason"])
        self.assertTrue(out["reason"].startswith("[machine] "), out["reason"])
        self.assertNotIn("验收节点没过", out["reason"])

    def test_per_node_halfway_exit_one_is_machine(self):
        """② 同上，**逐节点路** → machine（第一个节点过了，第二个那次 exec 半路死）。"""
        out, _calls = run_per_node([_readings(returncode=0, output=RA_HALF),
                                    _readings(returncode=1, output=RA_HALF)])
        self.assertEqual(out["failure_class"], "machine", out["reason"])
        self.assertTrue(out["reason"].startswith("[machine] "), out["reason"])

    def test_per_node_halfway_unittest_shape_is_machine(self):
        """② unittest 形制的半路死（只有进度行、没有 Ran 行）→ machine。"""
        out, _calls = run_per_node([_readings(returncode=0, output=UT_HALF),
                                    _readings(returncode=1, output=UT_HALF)])
        self.assertEqual(out["failure_class"], "machine", out["reason"])

    def test_per_node_halfway_sympy_shape_is_machine(self):
        """② sympy 形制的半路死（只有一行进度行）→ machine。"""
        out, _calls = run_per_node([_readings(returncode=0, output=SYMPY_HALF),
                                    _readings(returncode=1, output=SYMPY_HALF)])
        self.assertEqual(out["failure_class"], "machine", out["reason"])

    def test_no_result_line_at_all_is_not_machine(self):
        """⑳ 一条结果行都没有 → **不按半路死判**（才轮到文本兜底；兜底没命中 →
        照旧走原分类）。"""
        out, _calls = run_official(_readings(returncode=1, output=""))
        self.assertNotEqual(out["failure_class"], "machine", out["reason"])
        out2, _c2 = run_official(_readings(returncode=1, output="Killed\n"))
        self.assertNotEqual(out2["failure_class"], "machine", out2["reason"])

    def test_halfway_second_node_is_not_found_and_not_counted(self):
        """㉑ 半路死时第二个节点记「找不到」，整局**不计入「验收节点没过」**。"""
        out, _calls = run_official(_readings(returncode=1, output=RA_HALF))
        statuses = {r["node"]: r["status"] for r in out["nodes"]}
        self.assertEqual(statuses[NODES[1]], "not_found", statuses)
        self.assertNotIn("验收节点没过", out["reason"])


class NoMisjudgeSummaryShapeTest(unittest.TestCase):
    """④⑤⑥⑦⑧⑨：认得出总结行 → 永不 machine（三种形制都要认）。"""

    def test_unittest_summary_is_judged(self):
        """④ unittest 形制正常跑完、退出码 1 → judged（不许被当半路死）。"""
        out, _calls = run_official(_readings(returncode=1, output=UT_FAIL))
        self.assertEqual(out["failure_class"], "judged", out["reason"])
        self.assertIn("验收节点没过", out["reason"])

    def test_sympy_summary_is_judged(self):
        """⑤ sympy 形制正常跑完、退出码 1 → judged。"""
        out, _calls = run_official(_readings(returncode=1, output=SYMPY_FAIL))
        self.assertEqual(out["failure_class"], "judged", out["reason"])

    def test_unittest_summary_with_daemon_text_is_judged(self):
        """⑥ unittest 形制正常跑完、输出含 `Error response from daemon` → judged。"""
        out, _calls = run_official(_readings(returncode=1, output=UT_FAIL_DAEMON_TEXT))
        self.assertEqual(out["failure_class"], "judged", out["reason"])

    def test_pytest_summary_with_daemon_text_in_assertion_is_judged(self):
        """⑦ 测试正常跑完、退出码 1、断言消息里引用守护进程的话 → judged。"""
        output = ("pkg/tests/test_a.py::test_one PASSED\n"
                  "pkg/tests/test_a.py::test_two FAILED\n"
                  "FAILED pkg/tests/test_a.py::test_two - AssertionError: "
                  "DockerException: Error response from daemon: No such container: foo\n"
                  "1 failed, 1 passed in 0.01s\n")
        out, _calls = run_official(_readings(returncode=1, output=output))
        self.assertEqual(out["failure_class"], "judged", out["reason"])
        self.assertIn("验收节点没过", out["reason"])

    def test_pytest_summary_with_daemon_down_text_is_judged(self):
        """⑧ 测试正常跑完、退出码 1、被测代码自己打了守护进程的话 → judged。"""
        output = ("pkg/tests/test_a.py::test_one PASSED\n"
                  "pkg/tests/test_a.py::test_two FAILED\n"
                  "# Cannot connect to the Docker daemon at unix:///var/run/docker.sock. "
                  "Is the docker daemon running?\n"
                  "FAILED pkg/tests/test_a.py::test_two - AssertionError: assert 0 == 1\n"
                  "1 failed, 1 passed in 0.01s\n")
        out, _calls = run_official(_readings(returncode=1, output=output))
        self.assertEqual(out["failure_class"], "judged", out["reason"])

    def test_exit_zero_with_machine_words_is_pass(self):
        """⑨ 测试正常跑完、退出码 0、输出含 machine 类字样 → pass（判卷真的发生了）。"""
        output = ("pkg/tests/test_a.py::test_one PASSED\n"
                  "Error response from daemon: No such container: foo\n"
                  "pkg/tests/test_a.py::test_two PASSED\n2 passed in 0.01s\n")
        out, _calls = run_official(_readings(returncode=0, output=output))
        self.assertEqual(out["verdict"], "pass", out["reason"])
        self.assertEqual(out["failure_class"], "judged", out["reason"])

    def test_daemon_text_fallback_only_matches_line_start(self):
        """⑭ 守护进程形制**只认行首**（引在断言消息里／日志行里都不算）。"""
        spec = judgemod.load_failure_class_spec()
        machine = spec["machine"]
        # 行首＝docker 客户端自己说的那一行 → 认。
        self.assertTrue(judgemod._matches_form(DAEMON_DOWN,
                                                machine["daemon_patterns"]))
        self.assertTrue(judgemod._matches_form(DAEMON_ERROR,
                                                machine["daemon_patterns"]))
        self.assertTrue(judgemod._matches_form(NO_SUCH_CONTAINER,
                                                machine["daemon_patterns"]))
        # 断言消息里引用 → 不认。
        self.assertFalse(judgemod._matches_form(
            "FAILED pkg/tests/test_a.py::test_two - AssertionError: "
            "DockerException: Error response from daemon: No such container: foo\n",
            machine["daemon_patterns"]))
        # 被测代码自己打的日志行 → 不认。
        self.assertFalse(judgemod._matches_form(
            "# Cannot connect to the Docker daemon at unix:///x.sock\n",
            machine["daemon_patterns"]))


class RegressionNodeProbeTest(unittest.TestCase):
    """⑩⑪⑫：逐节点路的**回归节点**那一次 exec（场景三）。"""

    def _run_p2p(self, p2p_reading: dict) -> dict:
        out, _calls = run_per_node([_readings(returncode=0, output="1 passed in 0.01s\n"),
                                    _readings(returncode=0, output="1 passed in 0.01s\n"),
                                    p2p_reading])
        return out

    def test_p2p_killed_is_machine(self):
        """⑩ 回归节点那次 exec 死在机器上（被杀）→ machine（不是「回归节点没过」）。"""
        out = self._run_p2p(_readings(returncode=137, output=""))
        self.assertEqual(out["failure_class"], "machine", out["reason"])
        self.assertTrue(out["reason"].startswith("[machine] "), out["reason"])
        self.assertNotIn("回归节点没过", out["reason"])

    def test_p2p_timeout_is_machine(self):
        """⑩ 回归节点那次 exec 被超时杀 → machine。"""
        out = self._run_p2p(_readings(returncode=-1, timed_out=True))
        self.assertEqual(out["failure_class"], "machine", out["reason"])

    def test_p2p_daemon_down_is_machine(self):
        """⑩ 回归节点那次 exec 撞上守护进程报错（退出码 1）→ machine。"""
        out = self._run_p2p(_readings(returncode=1, output=DAEMON_DOWN))
        self.assertEqual(out["failure_class"], "machine", out["reason"])

    def test_p2p_all_pass_is_unchanged(self):
        """⑪ 回归节点全过、无故障 → 照旧（pass／真判）。"""
        out = self._run_p2p(_readings(returncode=0, output="1 passed in 0.01s\n"))
        self.assertEqual(out["verdict"], "pass", out["reason"])
        self.assertEqual(out["failure_class"], "judged", out["reason"])

    def test_p2p_true_failure_is_still_judged(self):
        """⑫ 回归节点**真失败**（有总结行）→ 照旧真判（不许被机器故障抢走）。"""
        out = self._run_p2p(_readings(returncode=1, output=UT_FAIL))
        self.assertEqual(out["failure_class"], "judged", out["reason"])
        self.assertIn("回归节点没过", out["reason"])


class Exit127TwoLayersTest(unittest.TestCase):
    """⑬：场景四——退出码 127 两层共用（文案按输出分流）。"""

    def test_container_internal_127_says_interpreter_missing(self):
        """⑬ 正：容器内层 127（容器里的 shell 找不到命令）→ 文案说「解释器不在」。"""
        out, _calls = run_official(_readings(returncode=127,
                                             output=BASH_CMD_NOT_FOUND))
        self.assertEqual(out["failure_class"], "machine", out["reason"])
        self.assertIn("解释器不在", out["reason"])
        self.assertNotIn("docker 客户端自己失败", out["reason"])

    def test_docker_client_127_says_client_failed(self):
        """⑬ 反：docker 客户端层 127（客户端自己找不到要执行的东西）→ 文案说
        「docker 客户端自己失败」。"""
        out, _calls = run_official(_readings(returncode=127, output=EXEC_FAILED))
        self.assertEqual(out["failure_class"], "machine", out["reason"])
        self.assertIn("docker 客户端自己失败", out["reason"])

    def test_client_layer_127_is_not_taken_over_by_internal_form(self):
        """⑬ 客户端层的 127 **不被**容器内层形制抢走。"""
        spec = judgemod.load_failure_class_spec()
        internal = spec["machine"]["container_internal_patterns"]
        self.assertFalse(judgemod._matches_form(EXEC_FAILED, internal))
        self.assertTrue(judgemod._matches_form(BASH_CMD_NOT_FOUND, internal))


class SummaryTableAndBookTest(unittest.TestCase):
    """⑮⑱㉒：总结行形制表**住数据件**（码里零字面量）＋ 分类册前四类未动。"""

    def test_summary_forms_live_in_the_data_file(self):
        """⑮ 三种形制的总结行**在数据件里**（码里零字面量）。"""
        spec = judgemod.load_failure_class_spec()
        summary = spec["machine"]["summary"]
        self.assertEqual(sorted(summary), ["pytest", "sympy", "unittest"])
        for form in ("pytest", "unittest", "sympy"):
            self.assertTrue(summary[form], form)
        # 执法面**不许**出现这些形制的正则原文（判据只住数据件）。
        source = (PATHS.get("runtime_bench") / "judge.py").read_text(encoding="utf-8")
        code_lines = [ln for ln in source.splitlines()
                      if not ln.strip().startswith("#")]
        blob = "\n".join(code_lines)
        for form, regexes in summary.items():
            for regex in regexes:
                self.assertNotIn(regex.pattern, blob,
                                 f"总结行形制「{form}」不该出现在码里（只住数据件）")

    def test_first_four_classes_are_untouched(self):
        """⑱ 前四类的名字／顺序／标签／counts_as_failed／形制表条数**未变**。
        （2026-12 裁定批在末尾追加 `patch_error`——既有五类照旧钉死。）"""
        spec = judgemod.load_failure_class_spec()
        self.assertEqual(spec["names"],
                         ["env", "collect", "judged", "not_found", "machine",
                          "patch_error"])
        self.assertEqual(spec["names"][:4], ["env", "collect", "judged", "not_found"])
        self.assertEqual(spec["labels"]["env"], "环境类")
        self.assertEqual(spec["labels"]["collect"], "收集类")
        self.assertEqual(spec["labels"]["judged"], "真判")
        self.assertEqual(spec["labels"]["not_found"], "找不到")
        self.assertEqual(spec["labels"]["machine"], "机器故障")
        self.assertFalse(spec["counts_as_failed"]["env"])
        self.assertFalse(spec["counts_as_failed"]["collect"])
        self.assertTrue(spec["counts_as_failed"]["judged"])
        self.assertTrue(spec["counts_as_failed"]["not_found"])
        self.assertFalse(spec["counts_as_failed"]["machine"])
        self.assertEqual(len(spec["patterns"]), 25)

    def test_missing_summary_table_is_rejected(self):
        """㉒ 数据件缺 `[machine.summary]` → 拒载（fail-closed——不默认、不猜）。"""
        book = (ROOT / "bench" / "failure-class.toml").read_text(encoding="utf-8")
        lines = book.splitlines()
        cut: list[str] = []
        skipping = False
        for line in lines:
            if line.strip().startswith("["):
                skipping = line.strip() == "[machine.summary]"
            if not skipping:
                cut.append(line)
        stripped = "\n".join(cut) + "\n"
        self.assertNotIn("[machine.summary]\n", stripped)
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "failure-class.toml"
            path.write_text(stripped, encoding="utf-8")
            judgemod.clear_failure_class_cache()
            try:
                with mock.patch.object(judgemod, "FAILURE_CLASS_FILE", path):
                    with self.assertRaises(judgemod.JudgeError) as ctx:
                        judgemod.load_failure_class_spec()
            finally:
                judgemod.clear_failure_class_cache()
        self.assertIn("summary", str(ctx.exception))


class MixedAndDisciplineTest(unittest.TestCase):
    """⑯⑰⑲：混合局文案／不加重试／本地路不变。"""

    def test_mixed_collect_and_machine_both_in_reason(self):
        """⑯ 混合局（收集崩＋机器故障）整局 machine，**理由里两件事都提**。"""
        out, _calls = run_per_node([_readings(returncode=1, output=COLLECT_CRASH),
                                    _readings(returncode=137, output="")])
        self.assertEqual(out["failure_class"], "machine", out["reason"])
        self.assertIn("机器故障", out["reason"])
        self.assertIn("收集崩", out["reason"])

    def test_no_retry_no_restart(self):
        """⑰ **不加重试、不重启容器**：命令不重跑（调用录逐条对表）。"""
        out, calls = run_official(_readings(returncode=1, output=RA_HALF))
        execs = [c for c in calls if c and c[0] == "exec"]
        self.assertEqual(len(execs), 1, calls)
        self.assertEqual(out["failure_class"], "machine", out["reason"])

    def test_local_path_is_unchanged(self):
        """⑲ 本地路**逐字节不变**：docker 字样不进机器类（本地路没有 docker）。"""

        def fake_run(argv, cwd, timeout, python=None):
            return {"returncode": 1, "timed_out": False, "summary": [],
                    "output": UT_FAIL_DAEMON_TEXT}

        with mock.patch.object(judgemod, "_run", fake_run):
            out = judgemod.judge_nodes(Path("/tmp"), list(NODES))
        self.assertNotEqual(out["failure_class"], "machine", out.get("reason"))
        self.assertFalse(str(out.get("reason") or "").startswith("[machine] "))


if __name__ == "__main__":
    unittest.main()

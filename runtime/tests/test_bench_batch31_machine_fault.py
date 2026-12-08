"""批㉛：判卷的**机器故障探针**（docker 没起来／容器死了／节点被杀，不算模型头上）。

**工单**：`WORKORDER-b31.md`。**出处（用户 2026-11-25 原话）**：
「这都是机器故障，加一个探针检测就好了啊。」

**病根**（监工回报批㉗返工时列的两条没覆盖场景）：
  * B：**docker 执行本身没起来**，仍被当成真判——返工前后都这样（输出里带
    "failed" 字样 → 旧分类器当成断言失败 → 真判）；
  * C：**容器中途死、节点被杀**，落在「找不到」——机器故障还算在模型头上。

**探针不是新造检测，是把已有的读数用上**：`_docker()` 的返回值里本来就有退出码
与超时标志（注释写着「退出码非零就是读数，不抛」）——判卷器拿到后**没看退出码**，
直接去解析输出。治法＝**先看结构（退出码／超时标志），后看文本**（守护进程错误
形制）。退出码的取值住**数据件**（`bench/failure-class.toml` 的 `[machine]` 节）
——码里零字面量。

**不许误伤**：容器里的**测试进程**自己 exit 1（pytest 的「有失败」）＝题没做对，
**不是**机器故障——只有 **docker 这一层**的失败码才算。

考题（本件 22 道，**全 mock docker，不连真 docker**）：

  ① 退出码 125 → machine（docker 客户端层）
  ② 退出码 126 → machine
  ③ 退出码 127 → machine
  ④ 退出码 137 → machine（容器进程被杀）
  ⑤ 退出码 139 → machine（容器进程崩）
  ⑥ timed_out=True → machine（节点被超时杀）
  ⑦ 输出含 `Cannot connect to the Docker daemon` → machine
  ⑧ 输出含 `No such container` → machine
  ⑨ 输出含 `Error response from daemon` → machine
  ⑩ **场景 B 的原样**：退出码 126 ＋ 输出带 "exec failed" 字样 → machine
     （**不是**真判——旧分类器就是在这儿把它当成断言失败的）
  ⑪ **不许误伤**：测试断言失败（exit 1，输出里有 FAILED）→ 仍是真判 `judged`
  ⑫ **不许误伤**：测试全过（exit 0）→ pass（回归）
  ⑬ **不许误伤**：命令成功退出（exit 0）哪怕输出里带 docker 守护进程字样 →
     不是机器故障（判卷真的发生了）
  ⑭ **不许误伤**：测试输出里一句 "is not running"（exit 1）→ 仍是真判
  ⑮ 容器·官方命令路（SR 走的那条）：机器故障 → 分类 machine、理由带 `[machine]`、
     **不计**「验收节点没过」
  ⑯ 容器·逐节点路：机器故障 → 每个节点都是 machine
  ⑰ 容器·命令路：**不存在**（command 闸在容器形下走本地命令路，不碰 docker）
     ——探针不适用，行为不变
  ⑱ 本地路：行为逐字节不变（断言失败仍是真判；docker 字样**不进**机器类）
  ⑲ 分类册：前四类的名字／顺序／标签未变；`machine` 追加在**末尾**；
     `counts_as_failed[machine]` 为**假**；退出码表**在数据件里**（码里零字面量）
  ⑳ 机器故障**不计入**「验收节点没过」（计数口径——判卷没发生不是题没做对）
  ㉑ 容器中途死（**补丁那一步** exec 返回 125）→ machine
  ㉒ **不加重试、不重启容器**：机器故障时命令**不重跑**（调用录逐条对表）

跑法：cd <runtime> && PYTHONPATH=. python3 -m unittest discover -s tests \
    -p "test_bench_batch31_machine_fault.py" -v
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

#: 卷面里的两个 F2P 节点（假名——零题目知识：分类面只认输出的形制）。
NODES = ["pkg/tests/test_a.py::test_one", "pkg/tests/test_a.py::test_two"]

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

# —— 机器故障的四种输出形制（**零仓名、零题目 id**：只认通用形状）——

#: docker 守护进程没起来（daemon 没响应）。
DAEMON_DOWN = ("Cannot connect to the Docker daemon at unix:///var/run/docker.sock. "
               "Is the docker daemon running?\n")

#: 容器不在（docker 客户端自己的话）。
NO_SUCH_CONTAINER = "Error: No such container: sih-judge-demo-1-t1\n"

#: docker 守护进程的错误前缀。
DAEMON_ERROR = "Error response from daemon: Container abc is not running\n"

#: **场景 B 的原样**：docker exec 自己没执行成（输出带 "failed" 字样——旧分类器
#: 就是在这儿把它当成「断言没过」的）。
EXEC_FAILED = ("OCI runtime exec failed: exec failed: unable to start container "
               "process: exec: \"pytest\": executable file not found in $PATH\n")

#: 真判：测试进程自己 exit 1、断言不过（**对照**——不许被误判成机器故障）。
ASSERT_FAILED = (
    "FAILED pkg/tests/test_a.py::test_one\n"
    "E       AssertionError: assert 0 == 1\n"
    "=========================== short test summary info ============================\n"
    "FAILED pkg/tests/test_a.py::test_one - AssertionError: assert 0 == 1\n"
    "1 failed, 1 passed in 0.12s\n"
)

#: 真判：测试全过。
ALL_PASSED = ("PASSED pkg/tests/test_a.py::test_one\n"
              "PASSED pkg/tests/test_a.py::test_two\n"
              "2 passed in 0.12s\n")


def _readings(**kw) -> dict:
    """一条 `_docker()` 读数（退出码／超时标志／输出）。"""
    base = {"returncode": 0, "timed_out": False, "output": "", "argv": []}
    base.update(kw)
    return base


def run_official(readings: dict, *, nodes: list[str] | None = None) -> tuple[dict, list]:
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
            [], timeout=60, conda=CONDA)
    finally:
        judgemod._docker = original
    return out, calls


def _question(**over) -> dict:
    """一道 remote-docker＋nodes_pass 的卷（**无官方跑测命令**＝走逐节点路）。"""
    q = {
        "id": "demo/demo-1",
        "judge": {"gate": "nodes_pass", "fail_to_pass": list(NODES),
                  "pass_to_pass": []},
        "env": {"form": "remote-docker", "host": "siinfer",
                "image": "demo/sweb.eval.demo:latest"},
        "material": {"gold_patch": GOLD_PATCH, "test_patch": TEST_PATCH},
    }
    q.update(over)
    return q


def run_per_node(node_readings: dict, *, question: dict | None = None,
                 patch_readings: dict | None = None) -> tuple[dict, list]:
    """跑一遍**容器·逐节点路**（假 docker：按剧本回读数）→ (判卷结果, 调用录)。

    假 docker 的分工（照真容器的动作面）：
      * `run`／`rm`／`cp` → 成功；
      * `exec … git apply` → 成功（补丁打上了）；
      * `exec … git -C … checkout --` → 成功（恢复基座态）；
      * `exec … sih-conda-probe` → 探不到（退回官方路径；不影响分类面）；
      * `exec … pytest <节点>` → **剧本读数**（逐节点路的现场就在这里）。

    `patch_readings` 给了 → **补丁那一步**（cp／git apply）回这套读数——用来演
    「容器中途死了」（机器故障发生在打补丁那一步）。
    """
    calls: list = []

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
            if patch_readings is not None:
                out = dict(patch_readings)
                out["argv"] = list(argv)
                return out
            return ok
        if "checkout --" in joined:
            return ok
        if judgemod.CONDA_PROBE_MARK in command:
            return ok                      # 探不到 → 退回官方路径
        # 跑节点：现场＝剧本读数。
        out = dict(node_readings)
        out["argv"] = list(argv)
        return out

    original = judgemod._docker
    judgemod._docker = fake_docker
    try:
        out = judgemod.judge_docker_nodes(question or _question(),
                                          patch_text=GOLD_PATCH, session_id="t1")
    finally:
        judgemod._docker = original
    return out, calls


def run_local_nodes(output: str, *, returncode: int = 1) -> dict:
    """跑一遍**本地逐节点路**（假 `_run`：按剧本回读数）。"""
    def fake_run(argv, cwd, timeout, python=None):
        return {"returncode": returncode, "timed_out": False,
                "summary": [ln for ln in str(output).splitlines() if ln][-6:],
                "output": output}

    with mock.patch.object(judgemod, "_run", fake_run):
        return judgemod.judge_nodes(Path("/tmp"), list(NODES))


def run_local_commands(output: str, *, returncode: int = 1) -> dict:
    """跑一遍**本地命令路**（假 `_run`：按剧本回读数）。"""
    def fake_run(argv, cwd, timeout, python=None):
        return {"returncode": returncode, "timed_out": False,
                "summary": [ln for ln in str(output).splitlines() if ln][-6:],
                "output": output}

    with mock.patch.object(judgemod, "_run", fake_run):
        return judgemod.judge_commands(Path("/tmp"), ["pytest -q pkg/tests"])


class MachineExitCodeTest(unittest.TestCase):
    """①②③④⑤⑥：退出码与超时标志（**结构优先**——先看结构，后看文本）。"""

    def test_exit_125_is_machine(self):
        """① 退出码 125（docker 客户端层：daemon 错误／容器不在）→ machine。"""
        out, _calls = run_official(_readings(returncode=125, output=DAEMON_DOWN))
        self.assertEqual(out["failure_class"], "machine", out["reason"])
        self.assertEqual(out["verdict"], "fail")

    def test_exit_126_is_machine(self):
        """② 退出码 126（命令不可执行）→ machine。"""
        out, _calls = run_official(_readings(returncode=126, output=EXEC_FAILED))
        self.assertEqual(out["failure_class"], "machine", out["reason"])

    def test_exit_127_is_machine(self):
        """③ 退出码 127（命令找不到）→ machine。"""
        out, _calls = run_official(_readings(returncode=127, output=EXEC_FAILED))
        self.assertEqual(out["failure_class"], "machine", out["reason"])

    def test_exit_137_is_machine(self):
        """④ 退出码 137（容器进程被杀：OOM 或被 docker kill）→ machine。"""
        out, _calls = run_official(_readings(returncode=137, output="Killed\n"))
        self.assertEqual(out["failure_class"], "machine", out["reason"])

    def test_exit_139_is_machine(self):
        """⑤ 退出码 139（容器进程崩：SIGSEGV）→ machine。"""
        out, _calls = run_official(_readings(returncode=139, output="Segmentation fault\n"))
        self.assertEqual(out["failure_class"], "machine", out["reason"])

    def test_timeout_is_machine(self):
        """⑥ timed_out=True（节点被超时杀）→ machine。"""
        out, _calls = run_official(_readings(returncode=-1, timed_out=True))
        self.assertEqual(out["failure_class"], "machine", out["reason"])
        self.assertTrue(out["reason"].startswith("[machine] "), out["reason"])


class MachineOutputShapeTest(unittest.TestCase):
    """⑦⑧⑨⑩：守护进程的错误形制（文本兜底）＋场景 B 的原样。"""

    def test_daemon_unreachable_is_machine(self):
        """⑦ 输出含 `Cannot connect to the Docker daemon` → machine。"""
        out, _calls = run_official(_readings(returncode=1, output=DAEMON_DOWN))
        self.assertEqual(out["failure_class"], "machine", out["reason"])
        self.assertIn("Docker daemon", out["reason"])

    def test_no_such_container_is_machine(self):
        """⑧ 输出含 `No such container` → machine。"""
        out, _calls = run_official(_readings(returncode=1, output=NO_SUCH_CONTAINER))
        self.assertEqual(out["failure_class"], "machine", out["reason"])

    def test_daemon_error_prefix_is_machine(self):
        """⑨ 输出含 `Error response from daemon` → machine。"""
        out, _calls = run_official(_readings(returncode=1, output=DAEMON_ERROR))
        self.assertEqual(out["failure_class"], "machine", out["reason"])

    def test_exec_failed_shape_is_machine_not_judged(self):
        """⑩ **场景 B 的原样**：exec 自己没执行成（输出带 "failed"）→ machine。

        旧分类器就是在这儿把它当成「断言没过」的（真判）——**这正是本单要治的**。
        """
        out, _calls = run_official(_readings(returncode=126, output=EXEC_FAILED))
        self.assertEqual(out["failure_class"], "machine", out["reason"])
        self.assertNotEqual(out["failure_class"], "judged")
        self.assertNotIn("验收节点没过", out["reason"])


class NoMisjudgeTest(unittest.TestCase):
    """⑪⑫⑬⑭：**不许误伤**——测试进程的 exit 1 是「题没做对」，不是机器故障。"""

    def test_assertion_failure_is_still_judged(self):
        """⑪ 测试断言失败（exit 1，输出里有 FAILED）→ 仍是真判 `judged`。"""
        out, _calls = run_official(_readings(returncode=1, output=ASSERT_FAILED))
        self.assertEqual(out["failure_class"], "judged", out["reason"])
        self.assertTrue(out["reason"].startswith("[judged] "), out["reason"])
        self.assertIn("验收节点没过", out["reason"])

    def test_all_passed_is_pass(self):
        """⑫ 测试全过（exit 0）→ pass（回归）。"""
        out, _calls = run_official(_readings(returncode=0, output=ALL_PASSED))
        self.assertEqual(out["verdict"], "pass", out["reason"])
        self.assertEqual(out["failure_class"], "judged", out["reason"])

    def test_successful_exit_is_never_machine(self):
        """⑬ 命令成功退出（exit 0）→ **不是**机器故障（哪怕输出带 docker 字样）。

        判卷真的发生了（命令跑完了）——这时判机器故障会把「题做对了」记成
        「机器坏了」。
        """
        out, _calls = run_official(_readings(returncode=0, output=DAEMON_DOWN))
        self.assertNotEqual(out["failure_class"], "machine", out["reason"])
        self.assertEqual(out["verdict"], "fail")     # 节点没结果行 → 找不到

    def test_generic_is_not_running_is_not_machine(self):
        """⑭ 测试输出里一句 "is not running"（exit 1）→ 仍是真判（不许误伤）。"""
        output = ("FAILED pkg/tests/test_a.py::test_one - AssertionError: "
                  "service is not running\n")
        out, _calls = run_official(_readings(returncode=1, output=output))
        self.assertEqual(out["failure_class"], "judged", out["reason"])
        self.assertIn("验收节点没过", out["reason"])


class ThreePathsTest(unittest.TestCase):
    """⑮⑯⑰⑱：三条判卷路 ＋ 本地路（探针不适用，行为不变）。"""

    def test_official_cmd_path_reports_machine(self):
        """⑮ 容器·官方命令路（SR 走的那条）：机器故障 → 分类 machine ＋ 理由带标签。"""
        out, _calls = run_official(_readings(returncode=125, output=DAEMON_DOWN))
        self.assertEqual(out["failure_class"], "machine", out["reason"])
        self.assertEqual(out["verdict"], "fail")
        self.assertTrue(out["reason"].startswith("[machine] "), out["reason"])
        self.assertIn("机器故障", out["reason"])
        # 每个节点行也带分类（逐节点可追）。
        self.assertTrue(all(r["failure_class"] == "machine" for r in out["nodes"]),
                        out["nodes"])

    def test_per_node_path_reports_machine(self):
        """⑯ 容器·逐节点路：机器故障 → 每个节点都是 machine。"""
        out, _calls = run_per_node(_readings(returncode=125, output=DAEMON_DOWN))
        self.assertEqual(out["failure_class"], "machine", out["reason"])
        self.assertEqual(out["verdict"], "fail")
        self.assertTrue(out["reason"].startswith("[machine] "), out["reason"])
        self.assertTrue(all(r["failure_class"] == "machine" for r in out["nodes"]),
                        out["nodes"])

    def test_per_node_path_assertion_is_still_judged(self):
        """⑯ 逐节点路·对照：断言不过 → 仍是真判（不许被误伤）。"""
        out, _calls = run_per_node(_readings(returncode=1, output=ASSERT_FAILED))
        self.assertEqual(out["failure_class"], "judged", out["reason"])
        self.assertIn("验收节点没过", out["reason"])

    def test_no_container_command_path_exists(self):
        """⑰ 容器·命令路**不存在**：command 闸走**本地**命令路（不碰 docker）。

        探针**不适用**于那条路——本地路没有 docker，行为不变。
        """
        stub_calls: list = []

        def fake_docker(argv, **kwargs):        # pragma: no cover——不该被调到
            stub_calls.append(list(argv))
            raise AssertionError("command 闸不该碰 docker")

        q = _question(judge={"gate": "command", "accept_cmds": ["pytest -q pkg/tests"]},
                      env={"form": "remote-docker", "host": "siinfer",
                           "image": "demo/sweb.eval.demo:latest"})
        original = judgemod._docker
        judgemod._docker = fake_docker
        try:
            with tempfile_tmpdir() as td:
                out = judgemod.judge(q, Path(td))
        finally:
            judgemod._docker = original
        self.assertEqual(stub_calls, [])
        self.assertEqual(out["gate"], "command")
        self.assertNotEqual(out.get("failure_class"), "machine", out.get("reason"))

    def test_local_path_is_unchanged(self):
        """⑱ 本地路：行为**逐字节不变**（断言失败仍是真判；docker 字样不进机器类）。"""
        out = run_local_nodes(ASSERT_FAILED)
        self.assertEqual(out["failure_class"], "judged", out.get("reason"))
        self.assertTrue(out["reason"].startswith("[judged] "), out["reason"])
        self.assertIn("验收节点没过", out["reason"])
        # 本地路没有 docker——守护进程字样**不得**把本地读数改判成机器故障。
        out2 = run_local_nodes(DAEMON_DOWN)
        self.assertNotEqual(out2["failure_class"], "machine", out2.get("reason"))
        # 本地命令路同上。
        out3 = run_local_commands(DAEMON_DOWN)
        self.assertNotEqual(out3["failure_class"], "machine", out3.get("reason"))


class ClassBookTest(unittest.TestCase):
    """⑲⑳：分类册（追加不是改写）＋ 计数口径。"""

    def test_class_book_appends_machine_without_touching_the_first_four(self):
        """⑲ 前四类的名字／顺序／标签**未变**；`machine` 追加在**末尾**。
        （2026-12 裁定批同法在末尾再追加 `patch_error`——既有五类照旧钉死。）"""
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
        # 前四类的「算不算验收节点没过」也没变。
        self.assertFalse(spec["counts_as_failed"]["env"])
        self.assertFalse(spec["counts_as_failed"]["collect"])
        self.assertTrue(spec["counts_as_failed"]["judged"])
        self.assertTrue(spec["counts_as_failed"]["not_found"])
        # 机器故障**不计入**「验收节点没过」（判卷没发生不是题没做对）。
        self.assertFalse(spec["counts_as_failed"]["machine"])
        # 形制判据表一条没动（机器故障的判据住在 [machine] 节，不进那张表）。
        self.assertEqual(len(spec["patterns"]), 25)

    def test_exit_code_table_lives_in_the_data_file(self):
        """⑲ 退出码表**在数据件里**（码里零字面量——改判据＝改数据件）。"""
        spec = judgemod.load_failure_class_spec()
        machine = spec["machine"]
        self.assertEqual(machine["class"], "machine")
        self.assertEqual(machine["docker_client_codes"], [125, 126, 127])
        self.assertEqual(machine["killed_codes"], [137, 139])
        self.assertTrue(machine["daemon_patterns"])
        # 执法面**不许**出现这些退出码的字面量（只在注释里说人话）。
        source = (PATHS.get("runtime_bench") / "judge.py").read_text(encoding="utf-8")
        code_lines = [ln for ln in source.splitlines()
                      if not ln.strip().startswith("#")]
        blob = "\n".join(code_lines)
        for code in ("125", "126", "127", "137", "139"):
            self.assertIsNone(re.search(rf"\b{code}\b", blob),
                              f"退出码 {code} 不该出现在码里（只住数据件）")

    def test_machine_failure_is_not_counted_as_acceptance_failure(self):
        """⑳ 机器故障**不计入**「验收节点没过」——理由里不许出现那句话。"""
        for readings in (_readings(returncode=125, output=DAEMON_DOWN),
                         _readings(returncode=137, output="Killed\n"),
                         _readings(returncode=-1, timed_out=True)):
            out, _calls = run_official(readings)
            self.assertEqual(out["verdict"], "fail")
            self.assertEqual(out["failure_class"], "machine", out["reason"])
            self.assertNotIn("验收节点没过", out["reason"])
            self.assertTrue(out["reason"].startswith("[machine] "), out["reason"])


class ContainerDiedMidRunTest(unittest.TestCase):
    """㉑㉒：容器中途死 ＋ **不加重试、不重启容器**。"""

    def test_container_died_before_patch_is_machine(self):
        """㉑ 补丁那一步 exec 死在 docker 层（125）→ machine（不是「没交卷」）。"""
        out, _calls = run_per_node(
            _readings(returncode=0, output=ALL_PASSED),
            patch_readings=_readings(returncode=125, output=DAEMON_DOWN))
        self.assertEqual(out["failure_class"], "machine", out["reason"])
        self.assertTrue(out["reason"].startswith("[machine] "), out["reason"])
        self.assertNotIn("验收节点没过", out["reason"])
        # 节点压根没跑（补丁就卡住了）。
        self.assertEqual(out["nodes"], [])

    def test_machine_fault_does_not_retry_or_restart(self):
        """㉒ **不加重试、不自动重启容器**：机器故障时命令**不重跑**。

        调用录逐条对表：起容器一次、每条命令一次——没有第二次 exec（那会加重试
        也会掩盖故障）。
        """
        out, calls = run_official(_readings(returncode=125, output=DAEMON_DOWN))
        execs = [c for c in calls if c and c[0] == "exec"]
        self.assertEqual(len(execs), 1, calls)
        self.assertEqual(out["failure_class"], "machine", out["reason"])

    def test_per_node_machine_fault_runs_each_node_once(self):
        """㉒ 逐节点路：机器故障时**每个节点只跑一次**（不重试）。"""
        out, calls = run_per_node(_readings(returncode=125, output=DAEMON_DOWN))
        pytests = [c for c in calls if "pytest" in " ".join(c)]
        self.assertEqual(len(pytests), len(NODES), calls)
        self.assertEqual(out["failure_class"], "machine", out["reason"])


#: 临时目录（本地路那一道要一个在场的靶场目录）。
def tempfile_tmpdir():
    """一个临时目录上下文管理器（自带清理）。"""
    import tempfile
    return tempfile.TemporaryDirectory(prefix="sih-b31-")


if __name__ == "__main__":
    unittest.main()

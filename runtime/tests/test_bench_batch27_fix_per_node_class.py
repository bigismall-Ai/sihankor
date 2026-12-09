"""批㉗返工：容器·逐节点路的失败分类 ＋ 本地路的成绩行理由带标签。

**工单**：`WORKORDER-b27-fix.md`（批㉗返工——补「容器·逐节点路」的失败分类
＋本地路成绩行带标签）。**批㉗已合格的部分一个字节不许动**——本件只考本单
改的两处，外加一道「官方命令路分类**全绿不变**」的回归。

**缺口一（要紧）**：容器·逐节点路（**一个节点一次 `docker exec`**）把「环境
坏了／收集崩」判成「真判」——根因两条（监工端到端复现，存证
`_sup-b27/repro-per-node-env.txt`）：

  ① 那条路把 `error` 状态算作「节点跑到了」——而**逐节点路的 error＝「pytest
     压根没跑起来／收集崩」那类**（与本地逐节点路同款），不是真判；
  ② 传给分类器的输出是**空串**——逐节点路每次执行的真实输出（现场就在那次的
     stderr 里：`EnvironmentNameNotFound`／`No such file or directory`／
     `ModuleNotFoundError`）压根没留给分类器，分类器无从改判。

治法：逐节点路的每次执行输出都进分类器；`error` 不算「跑到了」；环境类／
收集类**不计**「验收节点没过」，成绩行理由带 `[env]`／`[collect]` 标签——
与官方命令路**同形**。

**缺口二**：本地路（本地逐节点路／本地命令路）的判卷结果**没有 `reason` 字段**
→ 跑批面自己拼的「节点没过：…」**不带分类** → 机器按前缀分桶时本地卷全落
不进桶里。治法：判卷结果补上带标签的 reason（`[<分类名>] <原话>`）。

考题（本件 13 道）：

  ① 逐节点路·环境名不存在 → **环境类**（`[env]`，**不计**「验收节点没过」）
  ② 逐节点路·activate 文件不在 → **环境类**（`[env]`）
  ③ 逐节点路·收集崩 → **收集类**（`[collect]`）
  ④ 逐节点路·断言没过 → **真判**（`[judged]`）——**对照**：不许被误判成环境类
  ⑤ 逐节点路·每次执行的输出**真的留下来了**（分类器看得见现场证据）
  ⑥ 两条逐节点路**同形同判**（容器逐节点路 vs 本地逐节点路，同输出同一分类）
  ⑦ 逐节点路·环境类／收集类**不计入**「验收节点没过」（verdict 仍是 fail）
  ⑧ 本地逐节点路·环境类 → 成绩行理由含 `[env]`
  ⑨ 本地逐节点路·断言没过 → 成绩行理由是 `[judged]`
  ⑩ 本地命令路·环境类 → 成绩行理由含 `[env]`
  ⑪ 本地命令路·断言没过 → 成绩行理由是 `[judged]`
  ⑫ **回归**：官方命令路的既有分类**全绿不变**（四类各一道，理由带前缀）
  ⑬ 分类册**既有条目不动**（闭集／标签／counts_as_failed 逐项对表）＋本单新
      增条目挂在**最末**（逐节点路专属形状）

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock


from bench import judge as judgemod          # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
ROOT = PATHS.get("engine_runtime")

#: 卷面里的两个 F2P 节点（假名——零题目知识：分类面只认输出的形制）。
NODES = ["pkg/tests/test_a.py::test_one", "pkg/tests/test_a.py::test_two"]

#: 回归节点（假名）。
P2P = ["pkg/tests/test_a.py::test_regress"]

#: 官方环境前置（假名：官方 harness 的激活序形状——激活序里没有仓名）。
PRELUDE = "source /opt/miniconda3/bin/activate && conda activate testbed"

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

# —— 四种输出形制（**零仓名、零题目 id**：只认通用形状）——

#: 环境类：conda 环境名不存在（环境没起来）。
ENV_NAME_MISSING = "EnvironmentNameNotFound: Could not find conda environment: testbed\n"

#: 环境类：激活序里的 activate 文件不在（conda 路径不在）。
ACTIVATE_MISSING = "bash: line 1: /opt/miniconda3/bin/activate: No such file or directory\n"

#: 收集类：收集崩（模块导不进来）。
COLLECT_CRASH = (
    "ERROR collecting pkg/tests/test_a.py\n"
    "ImportError while importing conftest '/testbed/conftest.py'\n"
    "E   ModuleNotFoundError: No module named 'numpy'\n"
    "=========================== short test summary info ============================\n"
    "ERROR pkg/tests/test_a.py\n"
    "!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!\n"
)

#: 真判：节点真跑了、断言不过（**对照**——不许被误判成环境类／收集类）。
ASSERT_FAILED = (
    "FAILED pkg/tests/test_a.py::test_one\n"
    "E       AssertionError: assert 0 == 1\n"
    "=========================== short test summary info ============================\n"
    "FAILED pkg/tests/test_a.py::test_one - AssertionError: assert 0 == 1\n"
    "1 failed, 1 passed in 0.12s\n"
)


def _question(**over):
    """一道 remote-docker＋nodes_pass 的卷（**无官方跑测命令**＝走逐节点路）。"""
    q = {
        "id": "demo/demo-1",
        "judge": {"gate": "nodes_pass",
                  "fail_to_pass": list(NODES),
                  "pass_to_pass": list(P2P)},
        "env": {"form": "remote-docker", "host": "siinfer",
                "image": "demo/sweb.eval.demo:latest"},
        "material": {"gold_patch": GOLD_PATCH, "test_patch": TEST_PATCH,
                     "judge_env_prelude": PRELUDE},
    }
    q.update(over)
    return q


def run_per_node(output: str, *, returncode: int = 1) -> tuple[dict, list]:
    """跑一遍容器·逐节点路（假 docker：按剧本回读数）→ (判卷结果, 调用录)。

    假 docker 的分工（照真容器的动作面）：
      * `run` / `rm` / `cp` → 成功；
      * `exec … git apply` → 成功（补丁打上了）；
      * `exec … git -C … checkout --` → 成功（恢复基座态）；
      * `exec … sih-conda-probe` → 探不到（退回官方路径；不影响分类面）；
      * `exec … pytest <节点>` → **剧本输出**（逐节点路的现场就在这里）。
    """
    calls: list = []

    def fake_docker(argv, **kwargs):
        argv = list(argv)
        calls.append(list(argv))
        # `_docker(argv)` 的 argv **不含** "docker" 前缀（前缀在 `_docker` 内部
        # 加）——所以动词是 argv[0]。
        verb = argv[0] if argv else ""
        command = argv[-1] if argv else ""
        joined = " ".join(argv)
        base = {"returncode": 0, "timed_out": False, "output": "", "argv": argv}
        if verb in ("run", "rm", "cp"):
            base["output"] = "c0ffee\n" if verb == "run" else ""
            return base
        if "checkout --" in joined or "git apply" in command:
            return base
        if judgemod.CONDA_PROBE_MARK in command:
            return base                      # 探不到 → 退回官方路径
        # 跑节点：现场＝剧本输出。
        return {"returncode": returncode, "timed_out": False,
                "output": output, "argv": argv}

    original = judgemod._docker
    judgemod._docker = fake_docker
    try:
        out = judgemod.judge_docker_nodes(_question(), patch_text=GOLD_PATCH,
                                          session_id="t1")
    finally:
        judgemod._docker = original
    return out, calls


def run_local_nodes(output: str, *, returncode: int = 1) -> dict:
    """跑一遍本地逐节点路（假 `_run`：按剧本回读数）。"""
    def fake_run(argv, cwd, timeout, python=None):
        return {"returncode": returncode, "timed_out": False,
                "summary": [ln for ln in str(output).splitlines() if ln][-6:],
                "output": output}

    with mock.patch.object(judgemod, "_run", fake_run):
        return judgemod.judge_nodes(Path("/tmp"), list(NODES))


def run_local_commands(output: str, *, returncode: int = 1) -> dict:
    """跑一遍本地命令路（假 `_run`：按剧本回读数）。"""
    def fake_run(argv, cwd, timeout, python=None):
        return {"returncode": returncode, "timed_out": False,
                "summary": [ln for ln in str(output).splitlines() if ln][-6:],
                "output": output}

    with mock.patch.object(judgemod, "_run", fake_run):
        return judgemod.judge_commands(Path("/tmp"), ["pytest -q pkg/tests"])


class PerNodeClassTest(unittest.TestCase):
    """①②③④⑤⑥⑦：容器·逐节点路的失败分类（缺口一）。"""

    def test_env_class_when_conda_environment_missing(self):
        """① 环境名不存在 → 环境类（**不计**「验收节点没过」）。"""
        out, _calls = run_per_node(ENV_NAME_MISSING)
        self.assertEqual(out["failure_class"], "env", out["reason"])
        self.assertEqual(out["verdict"], "fail")
        self.assertTrue(out["reason"].startswith("[env] "), out["reason"])
        self.assertNotIn("验收节点没过", out["reason"])
        # 逐节点行也带分类（逐节点可追）。
        self.assertTrue(all(r["failure_class"] == "env" for r in out["nodes"]),
                        out["nodes"])

    def test_env_class_when_activate_file_missing(self):
        """② activate 文件不在 → 环境类。"""
        out, _calls = run_per_node(ACTIVATE_MISSING)
        self.assertEqual(out["failure_class"], "env", out["reason"])
        self.assertTrue(out["reason"].startswith("[env] "), out["reason"])
        self.assertNotIn("验收节点没过", out["reason"])

    def test_collect_class_when_collection_crashed(self):
        """③ 收集崩 → 收集类（**不计**「验收节点没过」）。"""
        out, _calls = run_per_node(COLLECT_CRASH)
        self.assertEqual(out["failure_class"], "collect", out["reason"])
        self.assertTrue(out["reason"].startswith("[collect] "), out["reason"])
        self.assertNotIn("验收节点没过", out["reason"])

    def test_judged_class_when_assertion_failed(self):
        """④ **对照**：断言没过 → 真判（不许被误判成环境类／收集类）。"""
        out, _calls = run_per_node(ASSERT_FAILED)
        self.assertEqual(out["failure_class"], "judged", out["reason"])
        self.assertTrue(out["reason"].startswith("[judged] "), out["reason"])
        self.assertIn("验收节点没过", out["reason"])
        self.assertIn("test_one", out["reason"])

    def test_node_output_reaches_the_classifier(self):
        """⑤ 逐节点路的每次执行输出**要留给分类器**（现场看得见）。"""
        out, _calls = run_per_node(ENV_NAME_MISSING)
        # 节点行留着那次执行的真实输出。
        self.assertTrue(any("EnvironmentNameNotFound" in str(r.get("output") or "")
                            for r in out["nodes"]), out["nodes"])
        # 理由里的证据就是那次输出里的那一行。
        self.assertIn("EnvironmentNameNotFound", out["reason"])

    def test_per_node_and_local_paths_classify_the_same_shape_alike(self):
        """⑥ 两条逐节点路**同形同判**（同一个输出 → 同一个分类）。"""
        for output, expect in ((ENV_NAME_MISSING, "env"),
                               (ACTIVATE_MISSING, "env"),
                               (COLLECT_CRASH, "collect")):
            per_node, _c1 = run_per_node(output)
            local = run_local_nodes(output)
            self.assertEqual(per_node["failure_class"], expect, per_node["reason"])
            self.assertEqual(local["failure_class"], expect, local["reason"])
            self.assertEqual(per_node["failure_class"], local["failure_class"])

    def test_env_and_collect_are_not_counted_as_acceptance_failures(self):
        """⑦ 环境类／收集类**不计入**「验收节点没过」（verdict 仍是 fail）。"""
        for output, label in ((ENV_NAME_MISSING, "环境类"),
                              (COLLECT_CRASH, "收集类")):
            out, _calls = run_per_node(output)
            self.assertNotIn("验收节点没过", out["reason"])
            self.assertIn(label, out["reason"])
            self.assertEqual(out["verdict"], "fail")
            self.assertTrue(out["reason"].startswith("["), out["reason"])


class LocalPathReasonTest(unittest.TestCase):
    """⑧⑨⑩⑪：本地路的成绩行理由带分类标签（缺口二）。"""

    def test_local_nodes_env_reason_carries_the_class_label(self):
        """⑧ 本地逐节点路·环境类 → 成绩行理由含 `[env]`。"""
        from bench import runner as runnermod            # noqa: PLC0415
        out = run_local_nodes(ENV_NAME_MISSING)
        self.assertEqual(out["failure_class"], "env", out.get("reason"))
        self.assertTrue(out["reason"].startswith("[env] "), out["reason"])
        self.assertNotIn("验收节点没过", out["reason"])
        # 跑批面的成绩行理由＝判卷结果的理由（原样带分类）。
        self.assertEqual(runnermod._judge_reason(out), out["reason"])

    def test_local_nodes_judged_reason(self):
        """⑨ 本地逐节点路·断言没过 → 理由是 `[judged]`。"""
        out = run_local_nodes(ASSERT_FAILED)
        self.assertEqual(out["failure_class"], "judged", out.get("reason"))
        self.assertTrue(out["reason"].startswith("[judged] "), out["reason"])
        self.assertIn("验收节点没过", out["reason"])

    def test_local_commands_env_reason_carries_the_class_label(self):
        """⑩ 本地命令路·环境类 → 成绩行理由含 `[env]`。"""
        out = run_local_commands(ENV_NAME_MISSING)
        self.assertEqual(out["failure_class"], "env", out.get("reason"))
        self.assertTrue(out["reason"].startswith("[env] "), out["reason"])
        self.assertNotIn("验收节点没过", out["reason"])

    def test_local_commands_reason_carries_the_class_label(self):
        """⑪ 本地命令路·理由带分类标签。

        **命令形没有节点**（批㉗既有标定：命令形按输出形制判；全过＝真判）——
        所以「命令没过的普通失败」仍落残差类 `not_found`，**本单不改那个标定**
        （本单只补标签）。这里考的是**标签与分类字段永远一致**（机器按前缀
        分桶，前缀与字段不一致＝分桶串味）。
        """
        out = run_local_commands(ASSERT_FAILED)
        self.assertTrue(out["reason"].startswith(
            f"[{out['failure_class']}] "), out["reason"])
        self.assertIn("验收命令没过", out["reason"])


class OfficialPathUnchangedTest(unittest.TestCase):
    """⑫⑬：回归——官方命令路的既有分类**全绿不变**；册子既有条目不动。"""

    def _official(self, output: str) -> dict:
        def fake_docker(argv, **kwargs):
            return {"returncode": 0, "timed_out": False,
                    "output": output, "argv": list(argv)}

        original = judgemod._docker
        judgemod._docker = fake_docker
        try:
            return judgemod._judge_docker_by_official_cmd(
                "c0ffee", "pytest -rA pkg/tests/test_a.py", list(NODES), [],
                timeout=60, conda={"root": "/opt/conda",
                                   "activate": "source /opt/conda/bin/activate "
                                               "&& conda activate testbed",
                                   "python": "/opt/conda/envs/testbed/bin/python",
                                   "probed": True})
        finally:
            judgemod._docker = original

    def test_official_path_classification_is_unchanged(self):
        """⑫ 官方命令路（SR 走的那条）四类分类与理由**逐字不变**。"""
        cases = (
            (ENV_NAME_MISSING, "env", "[env] "),
            (ACTIVATE_MISSING, "env", "[env] "),
            (COLLECT_CRASH, "collect", "[collect] "),
            ("PASSED pkg/tests/test_a.py::test_one\n"
             "FAILED pkg/tests/test_a.py::test_two - AssertionError: nope\n",
             "judged", "[judged] "),
        )
        for output, klass, prefix in cases:
            out = self._official(output)
            self.assertEqual(out["failure_class"], klass, out["reason"])
            self.assertTrue(out["reason"].startswith(prefix), out["reason"])

    def test_class_book_keeps_its_calibration(self):
        """⑬ 册子的闭集／标签／counts_as_failed 一字未动；新条目挂在最末。

        【批㉜合入修正】闭集现为**五项**——批㉛按用户裁定（2026-11-25「这都是机器
        故障，加一个探针检测就好了啊」）在**末尾追加** `machine`；前四类的名字／顺序／
        标签／计法一字未动（原断言锁的是合并前的四类闭集）。
        【2026-12 裁定批】闭集现为**六项**——用户裁定（工人补丁弄崩测试收集＝模型的
        问题）在**末尾再追加** `patch_error`（补丁致错、计失败）；既有五类的名字／
        顺序／标签／计法一字未动（本断言随之演进，钉法不变：新类只许末尾追加）。
        """
        spec = judgemod.load_failure_class_spec()
        self.assertEqual(spec["names"],
                         ["env", "collect", "judged", "not_found", "machine",
                          "patch_error"])
        self.assertEqual(spec["ran"], "judged")
        self.assertEqual(spec["catch_all"], "not_found")
        self.assertEqual(spec["counts_as_failed"],
                         {"env": False, "collect": False,
                          "judged": True, "not_found": True, "machine": False,
                          "patch_error": True})
        self.assertEqual(spec["labels"],
                         {"env": "环境类", "collect": "收集类",
                          "judged": "真判", "not_found": "找不到",
                          "machine": "机器故障", "patch_error": "补丁致错"})
        # 本单新增的两条（逐节点路专属形状）挂在**最末**。
        self.assertEqual(spec["patterns"][-2]["class"], "env")
        self.assertEqual(spec["patterns"][-1]["class"], "env")
        self.assertEqual(len(spec["patterns"]), 25)      # 23 既有 ＋ 2 新增


if __name__ == "__main__":
    unittest.main()

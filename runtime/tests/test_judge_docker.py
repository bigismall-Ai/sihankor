"""真 SWE-bench 判卷（remote-docker ＋ nodes_pass）——批⑨的考题。

**判卷语义照官方 SWE-bench harness 口径**（`swebench/harness/run_evaluation.py`：
起容器 → 补丁打进 /testbed → 逐节点 pytest → 判 → 拆容器），本件用**假 docker
（stub subprocess 调用面，录出入参）**离线考——真镜像验证交考场机跑（依赖真
sweb.eval 镜像，本机无）。

考题八组（照工单）：

  ① 分派：remote-docker＋nodes_pass 走容器路径；local-venv 照旧（回归，逐字节
     不动）；remote-docker＋command 走既有路径（terminal-bench 先例，不动）。
  ② 容器生命周期：create → cp×2 → **恢复基座态** → exec 跑节点 → rm，调用序列完整。
  ③ 补丁顺序：**先工人 diff、后 test_patch**（官方 harness 口径）。
  ④ 判定：F2P 全过→pass；一败→fail。
  ⑤ P2P 抽验：P2P 有败→fail 且**点名节点**。
  ⑥ 节点超时→该节点败，且容器照收（不留活容器）。
  ⑦ 判后无活容器（rm 被调）——异常路径也拆。
  ⑧ 金标自验双向逻辑（stub 注入读数：金标→pass、无补丁→fail）。
  ⑨ 跑批面的判卷分派（bench/runner.py）。
  ⑩ 判卷前**恢复测试文件基座态**（批⑲己）：工人补丁改了测试文件 → 恢复基座态
     → 测试补丁照常打上（恢复用的路径＝**测试补丁头里**的路径）；新增文件的
     checkout 失败**容忍**（不中止整局）；工人补丁打不上仍是 fail（且不到恢复
     那一步）。

跑法：cd <repo> && python3 -m unittest discover -s tests -p "test_judge*.py" -v
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


from bench import judge as judgemod          # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
ROOT = PATHS.get("engine_runtime")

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

NODE_MARK = "no:cacheprovider "

#: 另加一个**新增文件**的测试补丁（基座里没有那个文件 → 恢复基座态会失败）。
TEST_PATCH_WITH_NEW_FILE = (
    "diff --git a/pkg/tests/test_a.py b/pkg/tests/test_a.py\n"
    "--- a/pkg/tests/test_a.py\n"
    "+++ b/pkg/tests/test_a.py\n"
    "@@ -0,0 +1,3 @@\n"
    "+def test_one():\n"
    "+    assert True\n"
    "diff --git a/pkg/tests/test_new.py b/pkg/tests/test_new.py\n"
    "new file mode 100644\n"
    "--- /dev/null\n"
    "+++ b/pkg/tests/test_new.py\n"
    "@@ -0,0 +1,2 @@\n"
    "+def test_new():\n"
    "+    assert True\n"
)


def _question(**over):
    """一道 remote-docker＋nodes_pass 的卷（形制照 bench/questions/swebench-verified/）。"""
    q = {
        "id": "swebench-verified/demo__demo-1",
        "judge": {"gate": "nodes_pass",
                  "fail_to_pass": ["pkg/tests/test_a.py::test_one",
                                   "pkg/tests/test_a.py::test_two"],
                  "pass_to_pass": ["pkg/tests/test_a.py::test_regress"]},
        "env": {"form": "remote-docker", "host": "siinfer",
                "image": "swebench/sweb.eval.x86_64.demo:latest"},
        "material": {"gold_patch": GOLD_PATCH, "test_patch": TEST_PATCH},
    }
    q.update(over)
    return q


class StubDocker:
    """假 docker CLI（monkeypatch `bench.judge.subprocess.run`）：录出入参＋按剧本回读数。

    剧本语义（模拟真容器）：
      * `git apply` 打到工人补丁（/tmp/sih_worker.diff）成功 → 修好了 → 节点全过；
      * 只打到测试补丁（无工人补丁）→ 节点红（官方口径：F2P 在补丁前必红）；
      * 点名的节点可设为失败／超时；
      * **恢复基座态**（批⑲己）：`git -C /testbed checkout -- <路径>` → 把点名的
        文件恢复基座内容（`worker_dirties` 里的「脏」标记清掉）；
      * **工人补丁改了测试文件**（`worker_dirties`）→ 恢复基座态**之前**打测试
        补丁会 `patch failed`（真机实锤的病根）；恢复过了就打得上。
    """

    def __init__(self, *, fail_nodes=(), timeout_nodes=(), apply_fail=(),
                 test_patch_fail=False, run_fail=False, worker_dirties=(),
                 reset_fail=()):
        self.calls: list[list[str]] = []
        self.call_kwargs: list[dict] = []
        self.fail_nodes = set(fail_nodes)
        self.timeout_nodes = set(timeout_nodes)
        self.apply_fail = set(apply_fail)
        self.test_patch_fail = test_patch_fail
        self.run_fail = run_fail
        #: 工人补丁「改脏」的文件（相对路径）——模拟「工人补丁改了测试文件」。
        self.worker_dirties = set(worker_dirties)
        #: 容器名 → 当前被工人补丁改脏、**尚未恢复基座态**的文件。
        self.dirty: dict[str, set[str]] = {}
        #: 恢复基座态会失败的路径——模拟「基座里没有的新增文件」。
        self.reset_fail = set(reset_fail)
        #: 容器名 → 工人补丁是否已打进（两臂各起各的容器——按容器记，不串臂）。
        self.applied: dict[str, bool] = {}

    # —— 记录面 ——
    @property
    def docker_calls(self) -> list[list[str]]:
        return [c for c in self.calls if c and c[0] == "docker"]

    def argv_texts(self) -> list[str]:
        return [" ".join(c) for c in self.docker_calls]

    def calls_with(self, *words) -> list[list[str]]:
        out = []
        for call in self.docker_calls:
            joined = " ".join(call)
            if all(w in joined for w in words):
                out.append(call)
        return out

    # —— subprocess.run 替身 ——
    def __call__(self, argv, **kwargs):
        argv = list(argv)
        self.calls.append(argv)
        self.call_kwargs.append(dict(kwargs))
        if not argv or argv[0] != "docker":
            return subprocess.CompletedProcess(argv, 0, "1 passed\n", "")
        verb = argv[1] if len(argv) > 1 else ""
        if verb == "run":
            if self.run_fail:
                return subprocess.CompletedProcess(argv, 1, "", "no such image\n")
            return subprocess.CompletedProcess(argv, 0, "c0ffee\n", "")
        if verb == "rm":
            return subprocess.CompletedProcess(argv, 0, "", "")
        if verb == "cp":
            return subprocess.CompletedProcess(argv, 0, "", "")
        if verb == "exec":
            return self._exec(argv, kwargs)
        return subprocess.CompletedProcess(argv, 0, "", "")

    def _exec(self, argv, kwargs):
        command = argv[-1] if argv else ""
        joined = " ".join(argv)
        container = argv[2] if len(argv) > 2 else ""
        # 恢复基座态（官方口径：`git -C /testbed checkout -- <路径>`）——不经 cp，
        # 直接在容器里 exec；路径是 argv 的最后一段。
        if "checkout --" in joined:
            path = argv[-1] if argv else ""
            if path in self.reset_fail:
                return subprocess.CompletedProcess(
                    argv, 1, "",
                    "error: pathspec '%s' did not match any file(s)\n" % path)
            self.dirty.setdefault(container, set()).discard(path)
            return subprocess.CompletedProcess(argv, 0, "", "")
        if "git apply" in command:
            remote = command.split()[-1].strip("'\"")
            if remote.endswith("sih_test.patch"):
                if self.test_patch_fail:
                    return subprocess.CompletedProcess(argv, 1, "", "error: patch failed\n")
                # 工人补丁改了测试文件、**还没恢复基座态** → 测试补丁打不上
                # （真机实锤的病根：`patch failed: <test file>:<行号>`）。
                dirty = self.dirty.get(container) or set()
                if dirty:
                    return subprocess.CompletedProcess(
                        argv, 1, "",
                        "error: patch failed: %s:58\n" % sorted(dirty)[0])
                return subprocess.CompletedProcess(argv, 0, "", "")
            if remote.endswith("sih_worker.diff"):
                if remote in self.apply_fail or "sih_worker.diff" in self.apply_fail:
                    return subprocess.CompletedProcess(argv, 1, "", "error: patch does not apply\n")
                self.applied[container] = True
                if self.worker_dirties:
                    self.dirty[container] = set(self.worker_dirties)
                return subprocess.CompletedProcess(argv, 0, "", "")
            return subprocess.CompletedProcess(argv, 0, "", "")
        # pytest 节点
        node = command.split(NODE_MARK, 1)[-1].strip().strip("'\"") if NODE_MARK in command else ""
        if node in self.timeout_nodes:
            raise subprocess.TimeoutExpired(cmd=argv, timeout=kwargs.get("timeout") or 0)
        if node in self.fail_nodes or not self.applied.get(container):
            return subprocess.CompletedProcess(
                argv, 1,
                "FAILED pkg/tests/test_a.py::test_one\n"
                "E   AssertionError: assert 0 == 1\n", "")
        return subprocess.CompletedProcess(argv, 0, "1 passed\n", "")


class DockerJudgeBase(unittest.TestCase):
    """基座：装假 docker（收在补丁里）。"""

    def _stub(self, **kw) -> StubDocker:
        stub = StubDocker(**kw)
        patcher = mock.patch.object(judgemod.subprocess, "run", stub)
        patcher.start()
        self.addCleanup(patcher.stop)
        return stub


class DispatchTest(DockerJudgeBase):
    """① 分派：环境形 × 闸名。"""

    def test_remote_docker_nodes_pass_uses_container_path(self):
        """remote-docker＋nodes_pass → 容器路径（起容器、判节点、拆容器）。"""
        stub = self._stub()
        out = judgemod.judge(_question(), None, patch_text=GOLD_PATCH)
        self.assertEqual(out["verdict"], "pass")
        self.assertEqual(out["form"], "remote-docker")
        self.assertEqual(out["work_dir"], "/testbed")
        self.assertTrue(stub.calls_with("docker", "run"))
        self.assertTrue(stub.calls_with("docker", "exec", "pytest"))

    def test_local_venv_path_unchanged(self):
        """local-venv → 既有本地路径（不碰 docker；判据形状逐字不变）。"""
        stub = self._stub()
        with tempfile.TemporaryDirectory() as td:
            q = _question(env={"form": "local-venv", "repo_url": "file:///x",
                               "base_commit": "abc", "install_cmd": "pip -e ."})
            out = judgemod.judge(q, Path(td))
        self.assertEqual(out["verdict"], "pass")
        self.assertEqual(out["gate"], "nodes_pass")
        self.assertEqual(out["work_dir"], str(Path(td).resolve()))
        self.assertEqual([n["node"] for n in out["nodes"]],
                         ["pkg/tests/test_a.py::test_one", "pkg/tests/test_a.py::test_two"])
        self.assertEqual(stub.docker_calls, [])       # 本地路径一次 docker 都不碰

    def test_remote_docker_command_keeps_existing_path(self):
        """remote-docker＋command → 既有命令路径（terminal-bench 先例，不动）。"""
        stub = self._stub()
        q = _question(judge={"gate": "command", "accept_cmds": ["bash /tests/test.sh"]})
        with tempfile.TemporaryDirectory() as td:
            out = judgemod.judge(q, Path(td))
        self.assertEqual(out["verdict"], "pass")
        self.assertEqual(out["gate"], "command")
        self.assertEqual(stub.docker_calls, [])       # command 形不起容器

    def test_docker_path_is_not_taken_when_form_is_local(self):
        """环境形现读卷面（env.form）——不是靠 gate 猜（防过拟合）。"""
        stub = self._stub()
        with tempfile.TemporaryDirectory() as td:
            q = _question(env={"form": "local-venv"})
            judgemod.judge(q, Path(td))
        self.assertEqual(stub.docker_calls, [])


class LifecycleTest(DockerJudgeBase):
    """② 容器生命周期：create → cp×2 → 恢复基座态 → exec 跑节点 → rm。"""

    def test_call_sequence_is_complete(self):
        """调用序列完整且有序：起容器 → 两次 cp → **恢复基座态** → 跑节点 → 拆容器。

        批⑲己：恢复基座态（reset）**恰 1 次**，且**夹在两次 apply 之间**
        （先工人补丁 → 恢复基座态 → 再测试补丁）。

        批㉕：容器起来后**多一次 conda 路径探测**（探测 exec 自带标记词
        `sih-conda-probe`）——它不是「跑节点」，单列一类。
        """
        stub = self._stub()
        judgemod.judge(_question(), None, patch_text=GOLD_PATCH)
        texts = stub.argv_texts()
        kinds = []
        for call in stub.docker_calls:
            verb = call[1]
            if verb == "run":
                kinds.append("run")
            elif verb == "cp":
                kinds.append("cp")
            elif verb == "exec":
                joined = " ".join(call)
                if "git apply" in joined:
                    kinds.append("apply")
                elif "checkout --" in joined:
                    kinds.append("reset")
                elif judgemod.CONDA_PROBE_MARK in joined:
                    kinds.append("probe")
                else:
                    kinds.append("node")
            elif verb == "rm":
                kinds.append("rm")
        self.assertEqual(kinds[-1], "rm")
        self.assertEqual(kinds.count("run"), 1)
        self.assertEqual(kinds.count("cp"), 2)
        self.assertEqual(kinds.count("node"), 3)          # 2 个 F2P ＋ 1 个 P2P
        self.assertEqual(kinds.count("probe"), 1)         # 批㉕：conda 路径探测
        self.assertIn("apply", kinds)
        self.assertLess(kinds.index("run"), kinds.index("cp"))
        self.assertLess(kinds.index("cp"), kinds.index("node"))
        self.assertTrue(any("sleep infinity" in t for t in texts))
        # 批⑲己：恢复基座态恰 1 次，且夹在两次 apply 之间。
        self.assertEqual(kinds.count("reset"), 1, kinds)
        applies = [i for i, k in enumerate(kinds) if k == "apply"]
        self.assertEqual(len(applies), 2, kinds)
        reset_at = kinds.index("reset")
        self.assertLess(applies[0], reset_at, kinds)
        self.assertLess(reset_at, applies[1], kinds)

    def test_container_name_is_deterministic_and_has_session(self):
        """容器名确定性（含会话 id）——可重入，不堆野容器。"""
        stub = self._stub()
        judgemod.judge(_question(), None, patch_text=GOLD_PATCH, session_id="sess-1")
        first = [c for c in stub.docker_calls if c[1] == "run"][0]
        name = first[first.index("--name") + 1]
        self.assertIn("sess-1", name)
        self.assertTrue(name.startswith("sih-judge-"))
        stub2 = self._stub()
        judgemod.judge(_question(), None, patch_text=GOLD_PATCH, session_id="sess-1")
        again = [c for c in stub2.docker_calls if c[1] == "run"][0]
        self.assertEqual(again[again.index("--name") + 1], name)


class PatchOrderTest(DockerJudgeBase):
    """③ 补丁顺序：先工人 diff、后测试补丁（官方 harness 口径）。"""

    def test_worker_patch_applied_before_test_patch(self):
        """cp 与 git apply 的顺序都是「工人 → 测试」。"""
        stub = self._stub()
        judgemod.judge(_question(), None, patch_text=GOLD_PATCH)
        copies = [c for c in stub.docker_calls if c[1] == "cp"]
        self.assertEqual(len(copies), 2)
        self.assertTrue(copies[0][-1].endswith("/sih_worker.diff"))
        self.assertTrue(copies[1][-1].endswith("/sih_test.patch"))
        self.assertTrue(copies[0][-1].startswith(copies[1][-1].split(":")[0] + ":"))
        self.assertTrue(copies[0][-2].endswith("worker.diff"))
        self.assertTrue(copies[1][-2].endswith("test.patch"))
        applies = [c[-1] for c in stub.docker_calls
                   if c[1] == "exec" and "git apply" in " ".join(c)]
        self.assertEqual(len(applies), 2)
        self.assertIn("sih_worker.diff", applies[0])
        self.assertIn("sih_test.patch", applies[1])
        self.assertIn("/testbed", applies[0])          # 打进工作树

    def test_git_apply_is_strict_no_fuzzy_fallback(self):
        """官方口径：只 git apply（不拿 patch 兜底糊弄——模糊补丁不许冒充过）。"""
        stub = self._stub()
        judgemod.judge(_question(), None, patch_text=GOLD_PATCH)
        for call in stub.docker_calls:
            joined = " ".join(call)
            self.assertNotIn("patch -p1", joined)
            self.assertNotIn("--3way", joined)


class BaseStateResetTest(DockerJudgeBase):
    """⑩ 判卷前恢复测试文件基座态（批⑲己）——官方 harness 同款动作。

    官方 `eval_script` 在跑测试**前**把测试文件恢复基座态（`git checkout <base>
    -- <test files>`）：**工人补丁可能改了测试文件** → 不恢复就打不上测试补丁
    （真机实锤：工人补丁动了测试文件 → `patch failed` → 整局判不了）。
    """

    def test_worker_touched_test_file_then_test_patch_applies(self):
        """工人补丁改了测试文件 → 恢复基座态后**测试补丁照常打上**（不再判不了）。"""
        stub = self._stub(worker_dirties={"pkg/tests/test_a.py"})
        out = judgemod.judge(_question(), None, patch_text=GOLD_PATCH)
        self.assertTrue(out["test_patch_applied"])
        self.assertEqual(out["verdict"], "pass")
        # 恢复用的路径＝**测试补丁头里**的路径（不是工人补丁的路径）。
        resets = [c for c in stub.docker_calls
                  if c[1] == "exec" and "checkout --" in " ".join(c)]
        self.assertEqual(len(resets), 1)
        self.assertEqual(resets[0][-1], "pkg/tests/test_a.py")
        self.assertIn("-C", resets[0])
        self.assertIn("/testbed", resets[0])
        self.assertEqual(out["test_files_reset"], ["pkg/tests/test_a.py"])

    def test_reset_paths_come_from_test_patch_header(self):
        """恢复清单＝测试补丁头的路径集合（多个文件 → 逐个恢复，一个一个来）。"""
        stub = self._stub()
        q = _question(material={"gold_patch": GOLD_PATCH,
                                "test_patch": TEST_PATCH_WITH_NEW_FILE})
        judgemod.judge(q, None, patch_text=GOLD_PATCH)
        resets = [c[-1] for c in stub.docker_calls
                  if c[1] == "exec" and "checkout --" in " ".join(c)]
        self.assertEqual(resets, ["pkg/tests/test_a.py", "pkg/tests/test_new.py"])

    def test_new_file_checkout_failure_is_tolerated(self):
        """基座没有的新增文件 → checkout 失败**容忍**（不中止整局、不当败）。"""
        stub = self._stub(reset_fail={"pkg/tests/test_new.py"})
        q = _question(material={"gold_patch": GOLD_PATCH,
                                "test_patch": TEST_PATCH_WITH_NEW_FILE})
        out = judgemod.judge(q, None, patch_text=GOLD_PATCH)
        self.assertEqual(out["verdict"], "pass")
        self.assertTrue(out["test_patch_applied"])
        self.assertEqual(out["test_files_reset"], ["pkg/tests/test_a.py"])
        self.assertEqual(out["test_files_reset_failed"], ["pkg/tests/test_new.py"])

    def test_worker_patch_failure_still_fails_without_reset(self):
        """工人补丁打不上 → 仍是 fail（不冒充）；且不到恢复那一步（无 reset 调用）。"""
        stub = self._stub(apply_fail={"sih_worker.diff"})
        out = judgemod.judge(_question(), None, patch_text=GOLD_PATCH)
        self.assertEqual(out["verdict"], "fail")
        self.assertIn("补丁打不上", out["reason"])
        self.assertFalse(out["test_patch_applied"])
        resets = [c for c in stub.docker_calls
                  if c[1] == "exec" and "checkout --" in " ".join(c)]
        self.assertEqual(resets, [])

    def test_stub_fails_test_patch_while_test_file_is_dirty(self):
        """（桩保真自检）工人补丁改脏测试文件且未恢复 → 测试补丁打不上。"""
        stub = self._stub()
        stub.dirty["c1"] = {"pkg/tests/test_a.py"}
        proc = stub(["docker", "exec", "c1", "bash", "-lc",
                     "cd /testbed && git apply --whitespace=nowarn "
                     "/tmp/sih_test.patch"])
        self.assertEqual(proc.returncode, 1)
        self.assertIn("patch failed", proc.stderr)


class VerdictTest(DockerJudgeBase):
    """④ 判定：F2P 全过→pass；一败即 fail。"""

    def test_all_f2p_pass_is_pass(self):
        """两个 F2P 节点都过 → pass。"""
        stub = self._stub()
        out = judgemod.judge(_question(), None, patch_text=GOLD_PATCH)
        self.assertEqual(out["verdict"], "pass")
        self.assertEqual(out["passed"], 2)
        self.assertEqual(out["total"], 2)
        self.assertEqual(out["failed"], 0)

    def test_one_node_fail_is_fail(self):
        """一个 F2P 节点败 → fail（如实点名那个节点）。"""
        stub = self._stub(fail_nodes={"pkg/tests/test_a.py::test_two"})
        out = judgemod.judge(_question(), None, patch_text=GOLD_PATCH)
        self.assertEqual(out["verdict"], "fail")
        bad = [n for n in out["nodes"] if n["returncode"] != 0]
        self.assertEqual([n["node"] for n in bad], ["pkg/tests/test_a.py::test_two"])
        self.assertIn("test_two", out["reason"])
        # 官方口径：F2P 已败即 fail，不浪费时间抽验 P2P
        self.assertEqual(out["pass_to_pass"], [])
        self.assertEqual(out["p2p_failed"], [])
        # 失败定位：摘要带 pytest 输出尾部＋断言失败段（引擎面同款口径）
        self.assertTrue(any("AssertionError" in line for line in bad[0]["summary"])
                        or "AssertionError" in bad[0]["failure_excerpt"])

    def test_worker_patch_not_applied_is_fail(self):
        """工人补丁打不上 → fail（没交卷），且不跑节点。"""
        stub = self._stub(apply_fail={"sih_worker.diff"})
        out = judgemod.judge(_question(), None, patch_text=GOLD_PATCH)
        self.assertEqual(out["verdict"], "fail")
        self.assertIn("补丁打不上", out["reason"])
        self.assertEqual(out["nodes"], [])
        self.assertFalse(out["patch_applied"])
        self.assertFalse(stub.calls_with("docker", "exec", "pytest"))

    def test_test_patch_failure_is_judge_error(self):
        """测试补丁打不上＝判卷没发生 → 出带分类标签的成绩行（批㉝②号事新契约）。

        旧契约是抛 JudgeError；批㉝②号事正文明改为「出带分类标签的成绩行」——
        前置步类（env）：理由里写明「判卷没发生」，不许冒充 pass 也不冒充 fail。
        """
        self._stub(test_patch_fail=True)
        out = judgemod.judge(_question(), None, patch_text=GOLD_PATCH)
        # 分类＝前置步类（env）——判卷没发生；按册子 env 不计「验收节点没过」。
        self.assertEqual(out["failure_class"], "env")
        spec = judgemod.load_failure_class_spec()
        self.assertFalse(spec["counts_as_failed"]["env"])
        # 理由带分类标签，且写明「判卷没发生」。
        self.assertTrue(out["reason"].startswith("[env]"), out["reason"])
        self.assertIn("判卷没发生", out["reason"])
        # 不许冒充 pass 也不冒充 fail：没有节点成绩（不是题没做对），判词非 pass。
        self.assertEqual(out["nodes"], [])
        self.assertEqual(out["passed"], 0)
        self.assertEqual(out["failed"], 0)
        self.assertNotEqual(out["verdict"], "pass")


class PassToPassTest(DockerJudgeBase):
    """⑤ P2P 抽验：有败则 fail 且点名节点。"""

    def test_p2p_failure_fails_and_names_node(self):
        """F2P 全过但 P2P 抽验有败 → fail 且点名那个回归节点。"""
        stub = self._stub(fail_nodes={"pkg/tests/test_a.py::test_regress"})
        out = judgemod.judge(_question(), None, patch_text=GOLD_PATCH)
        self.assertEqual(out["verdict"], "fail")
        self.assertEqual(out["p2p_failed"], ["pkg/tests/test_a.py::test_regress"])
        self.assertIn("test_regress", out["reason"])
        self.assertEqual(len(out["pass_to_pass"]), 1)

    def test_p2p_passes_keeps_pass(self):
        """P2P 抽验全过 → 仍 pass。"""
        self._stub()
        out = judgemod.judge(_question(), None, patch_text=GOLD_PATCH)
        self.assertEqual(out["verdict"], "pass")
        self.assertEqual(out["p2p_failed"], [])
        self.assertEqual(len(out["pass_to_pass"]), 1)


class TimeoutTest(DockerJudgeBase):
    """⑥ 节点超时 → 该节点败，且容器照收。"""

    def test_node_timeout_fails_node(self):
        """节点超时＝该节点没过（官方口径同款），其余节点照跑。"""
        self._stub(timeout_nodes={"pkg/tests/test_a.py::test_one"})
        out = judgemod.judge(_question(), None, patch_text=GOLD_PATCH)
        self.assertEqual(out["verdict"], "fail")
        first = out["nodes"][0]
        self.assertTrue(first["timed_out"])
        self.assertEqual(first["status"], "failed")
        self.assertEqual(first["returncode"], -1)

    def test_container_removed_after_timeout(self):
        """超时后容器照收（不留活容器）。"""
        stub = self._stub(timeout_nodes={"pkg/tests/test_a.py::test_one"})
        judgemod.judge(_question(), None, patch_text=GOLD_PATCH)
        self.assertTrue(stub.calls_with("docker", "rm", "--force"))

    def test_node_timeout_default_and_env_override(self):
        """节点超时：缺省 300s；卷面 env.judge_node_timeout_s 可覆盖。"""
        stub = self._stub()
        judgemod.judge(_question(), None, patch_text=GOLD_PATCH)
        defaults = [kw.get("timeout") for call, kw in zip(stub.calls, stub.call_kwargs)
                    if "pytest" in " ".join(call)]
        self.assertTrue(defaults)
        self.assertTrue(all(t == 300 for t in defaults), defaults)
        q = _question(env={"form": "remote-docker", "host": "siinfer",
                           "image": "img:latest", "judge_node_timeout_s": 42})
        stub2 = self._stub()
        judgemod.judge(q, None, patch_text=GOLD_PATCH)
        out_timeout = [kw.get("timeout") for call, kw in zip(stub2.calls, stub2.call_kwargs)
                       if "pytest" in " ".join(call)]
        self.assertTrue(out_timeout)
        self.assertTrue(all(t == 42 for t in out_timeout), out_timeout)


class CleanupTest(DockerJudgeBase):
    """⑦ 判后无活容器：rm 被调（异常路径也拆）。"""

    def test_rm_called_after_judging(self):
        """判完必拆容器（--force）。"""
        stub = self._stub()
        judgemod.judge(_question(), None, patch_text=GOLD_PATCH)
        self.assertTrue(stub.calls_with("docker", "rm", "--force"))
        self.assertEqual(stub.docker_calls[-1][1], "rm")

    def test_rm_called_when_judging_raises(self):
        """判卷中途炸了也拆容器（不留活容器）——批㉝②号事新契约：不再抛异常，出成绩行。

        旧契约是抛 JudgeError；批㉝②号事改成「出带分类标签的成绩行」。
        原意保留：崩了也拆容器（rm 照调），不留活容器。
        """
        stub = self._stub(test_patch_fail=True)
        out = judgemod.judge(_question(), None, patch_text=GOLD_PATCH)
        # rm 照调（保留原意）：崩了也拆容器——最后一个 docker 调用是 rm。
        self.assertTrue(stub.calls_with("docker", "rm", "--force"))
        self.assertEqual(stub.docker_calls[-1][1], "rm")
        # 成绩行为新契约：带分类标签的行（本场景＝前置步类 env；机器故障则为 machine），
        # 不是异常行。
        self.assertTrue(out["reason"].startswith("[env]"), out["reason"])
        self.assertEqual(out["failure_class"], "env")
        self.assertNotEqual(out["verdict"], "pass")

    def test_stale_container_removed_before_start(self):
        """可重入：同名容器先拆后起（上一局崩了留下的活容器不挡道）。

        P0-6：判卷前先做镜像身份解析（inspect／pull 的调用在 rm 之前）——
        本考只钉「rm 在 run 之前」这一可重入不变量（身份解析的调用面另有考题）。
        """
        stub = self._stub()
        judgemod.judge(_question(), None, patch_text=GOLD_PATCH)
        lifecycle = [c[1] for c in stub.docker_calls if c[1] in ("rm", "run")]
        self.assertEqual(lifecycle[:2], ["rm", "run"])


class SelfcheckTest(DockerJudgeBase):
    """⑧ 金标自验双向：金标→pass、无补丁→fail。"""

    def test_both_directions_agree(self):
        """金标臂 pass ＋ 无补丁臂 fail → 双向对账过。"""
        self._stub()
        row = judgemod.judge_docker_selfcheck(_question())
        self.assertEqual(row["verdict"], "pass")
        self.assertTrue(row["gold_pass"])
        self.assertTrue(row["nopatch_fail"])
        self.assertEqual(row["gold"]["verdict"], "pass")
        self.assertEqual(row["nopatch"]["verdict"], "fail")

    def test_two_arms_use_distinct_containers(self):
        """两臂各起各的容器（名字带臂标记——确定性、可重入）。"""
        stub = self._stub()
        judgemod.judge_docker_selfcheck(_question())
        names = [c[c.index("--name") + 1] for c in stub.docker_calls if c[1] == "run"]
        self.assertEqual(len(names), 2)
        self.assertNotEqual(names[0], names[1])
        self.assertIn("gold", names[0])
        self.assertIn("nopatch", names[1])

    def test_nopatch_arm_applies_only_test_patch(self):
        """无补丁臂：只打测试补丁（不打工人补丁）——官方口径的「补丁前必红」。"""
        stub = self._stub()
        judgemod.judge_docker_selfcheck(_question())
        copies = [c for c in stub.docker_calls if c[1] == "cp"]
        # 金标臂：工人＋测试；无补丁臂：只有测试 → 共 3 次 cp
        self.assertEqual(len(copies), 3)
        self.assertTrue(copies[0][-1].endswith("/sih_worker.diff"))
        self.assertTrue(copies[1][-1].endswith("/sih_test.patch"))
        self.assertTrue(copies[2][-1].endswith("/sih_test.patch"))

    def test_selfcheck_without_gold_patch_raises(self):
        """卷面没带金标 → JudgeError（不拿别的补丁冒充金标）。"""
        self._stub()
        q = _question(material={"gold_patch": "", "test_patch": TEST_PATCH})
        with self.assertRaises(judgemod.JudgeError):
            judgemod.judge_docker_selfcheck(q)


class _Q:
    """题目对象（跑批面按属性取题面——不是 dict）。"""

    def __init__(self, raw: dict):
        self.id = raw["id"]
        self.env = raw["env"]
        self.judge = raw["judge"]
        self.material = raw["material"]
        self.source = {"origin": "swe-bench-verified:demo", "license": "MIT",
                       "fingerprint": "sha256:0"}
        self.category = "bugfix_nodes"
        self.enabled = True
        self.task_text = "demo"


class RunnerDispatchTest(DockerJudgeBase):
    """⑨ 跑批面的判卷分派（bench/runner.py）：远端容器形不走本地副本。"""

    def test_judge_model_patch_uses_container_path(self):
        """`_judge_model_patch` 对 remote-docker＋nodes_pass → 容器路径。"""
        from bench import runner as runnermod
        stub = self._stub()
        verdict, reason, out, kind = runnermod._judge_model_patch(
            _Q(_question()), Path("/nonexistent-range"), GOLD_PATCH, "", "sess-9")
        self.assertEqual(verdict, "pass")
        self.assertIsNone(kind)
        self.assertEqual(out["form"], "remote-docker")
        self.assertTrue(stub.calls_with("docker", "run"))
        self.assertIn("sess-9", out["container"])

    def test_selfcheck_one_docker_arm(self):
        """`selfcheck_one(allow_docker=True)` → 容器双向对账（金标→过、无补丁→红）。"""
        from bench import runner as runnermod
        self._stub()

        class _Bank:
            def question(self, qid):
                return _Q(_question())

        row = runnermod.selfcheck_one(_Bank(), "swebench-verified/demo__demo-1",
                                      allow_docker=True)
        self.assertEqual(row["verdict"], "pass")
        self.assertTrue(row["gold_pass"])
        self.assertTrue(row["nopatch_fail"])

    def test_selfcheck_one_skips_remote_without_flag(self):
        """缺省不启容器（本地无靶场可判——如实跳过）。"""
        from bench import runner as runnermod

        class _Bank:
            def question(self, qid):
                return _Q(_question())

        row = runnermod.selfcheck_one(_Bank(), "swebench-verified/demo__demo-1")
        self.assertEqual(row["verdict"], "skipped")


if __name__ == "__main__":
    unittest.main()

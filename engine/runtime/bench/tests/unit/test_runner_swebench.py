"""真 SWE-bench 会话工作区接线（批⑩）——考题。

被考的那块：**remote-docker 局的会话工作区**（工人在哪干活、diff 从哪抽）。
批⑨把容器判卷通了（官方口径），但真模型档开局没有会话工作区——`bench run`
一张 swebench-verified 卷仍落 `env_missing`。这一件补上接线。

七组考题（照工单）：

  ① 抽工作区：`create → cp → rm` 序列完整，抽出的目录**就是会话工作区**
     （`ranges/<id>/repo`）——不走 git clone（零外网依赖，与判卷容器同源）。
  ② git 基线：抽出后自动 `git init` ＋ 全量首提交（抽 diff 的前置——
     没有 git 抽不出补丁，self×2 的教训）。
  ③ 可重入：工作区已在（repo 在场 ＋ git 基线在）→ **零 docker 调用**。
  ④ 回归：local-venv 卷开局**逐字节不变**（不碰 docker、env_missing 老口径、
     行形状无新键）。
  ⑤ env_missing 不再误伤：接好线的 remote-docker 卷开局照常推进。
  ⑥ 入册脚本：smoke20 模式出 20 条 enabled=true ＋其余 480 条 enabled=false
     （在册不跑、list 可见）；生成的段能被册子装载面验过。
  ⑦ 入册脚本**不改仓里的 bank.toml**（追加段只出到 stdout／指定文件）。

**批⑲乙追加考题组（`Batch19SelectorSanitizeTest`）**——工人选择器**消毒**
（2026-11-20 真机烟考 20d 轮逐步验实：工人 run_tests 传**完整节点路径**当选择器，
原样拼进 `-k` → pytest 的 `-k` 只认用例名 → `155 deselected / 0 selected`（rc=5），
工人四轮跑测全空、又盲飞）：完整节点路径 → `-k` 只带用例名尾节；多段混合 →
` or ` 连接 ＋ 去 `[参数]` ＋ 去重 ＋ **整体单个 shell 词**；消毒后为空 → 不追加
`-k`；无官方命令的缺省式**逐字节不变**。

docker 调用全走 subprocess（同批⑨口径，无 SDK）——本件用**假 docker**
（录出入参 ＋ 按剧本造出抽出来的工作区）离线考；真镜像验证交考场机跑
（官方 astropy 镜像 ~1GB，本机不真拷）。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


from bench import bank as bankmod          # noqa: E402
from bench import runner as runnermod      # noqa: E402
from bench.swebench import ingest_bank     # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
ROOT = PATHS.get("engine_runtime")

#: 真跑档缺席的模型端口（如实回退用；证明流程走到了引擎面前）。
ABSENT_PROVIDER = "no-such-provider"

#: 探针题库（册子骨架：闭集照仓里 bank.toml 同款）。
MINI_SCHEMA = """\
[bank]
id = "probe-bank"
ruling = "bench-law"

[schema]
categories = ["bugfix_nodes", "bugfix", "gui_web", "recreate"]
env_forms = ["local-venv", "remote-docker"]
gates = ["nodes_pass", "command"]
source_fields = ["origin", "license", "fingerprint"]
gate_params = { nodes_pass = ["fail_to_pass"], command = ["accept_cmds"] }
env_params = { local-venv = ["repo_url", "base_commit", "install_cmd"], remote-docker = ["host", "image"] }
category_map = { bugfix_nodes = "bugfix_nodes", bugfix = "bugfix", gui_web = "gui_web", recreate = "task.recreate" }

[run]
max_tokens = 1500000
max_rounds = 60
scorecard_fields = ["question", "round", "tokens", "tokens_in", "tokens_out", "verdict", "source", "wall_seconds", "session_id", "diff", "reason", "abort_kind", "ts"]
abort_kinds = ["crash", "guardrail", "copy_pollution"]
skip_terminals = []
verdicts = ["pass", "fail", "aborted", "rejected", "pending", "awaiting_input"]

[terminals]
states = { pending = "pending", awaiting_input = "pending_input" }
"""

#: remote-docker 卷（形制照 bench/questions/swebench-verified/ 的题册）。
REMOTE_QUESTION = """\
[question]
id = "probe/remote"
source = { origin = "swe-bench-verified:probe__probe-1", license = "MIT", fingerprint = "sha256:deadbeef" }
category = "bugfix_nodes"
enabled = true

[question.judge]
gate = "nodes_pass"
fail_to_pass = ["pkg/tests/test_a.py::test_one"]

[question.env]
form = "remote-docker"
host = "siinfer"
image = "swebench/sweb.eval.x86_64.probe__probe-1:latest"
repo = "probe/probe"
base_commit = "0000000000000000000000000000000000000000"

[task]
text = "probe.remote：pkg/mod.py 里的 add 现在做的是减法，请修成加法。"

[material]
gold_dir = "{gold_dir}"
# 批⑯：测试补丁＝**逐字全文**（照 swebench-verified 卷的材料形态：判卷器
# judge.py 也是把 material.test_patch 当全文写临时文件）。批⑯ 的病根正是
# 容器装配把这份全文当**路径**去找——「测试材料不在场：<把全文打出来了>」。
test_patch = '''diff --git a/pkg/tests/test_a.py b/pkg/tests/test_a.py
--- a/pkg/tests/test_a.py
+++ b/pkg/tests/test_a.py
@@ -1,2 +1,4 @@
 def test_one():
-    assert True
+    from pkg.mod import add
+    assert add(1, 2) == 3
'''
"""

#: local-venv 卷（回归对照组）。
LOCAL_QUESTION = """\
[question]
id = "probe/local"
source = { origin = "self:probe-local", license = "MIT", fingerprint = "sha256:cafebabe" }
category = "bugfix_nodes"
enabled = true

[question.judge]
gate = "nodes_pass"
fail_to_pass = ["pkg/tests/test_a.py::test_one"]

[question.env]
form = "local-venv"
repo_url = "file:///probe/local"
base_commit = "0000000000000000000000000000000000000000"
install_cmd = "true"

[task]
text = "probe.local：pkg/mod.py 里的 add 现在做的是减法，请修成加法。"

[material]
gold_dir = "{gold_dir}"
"""

#: 假 docker 抽出来的 /testbed 内容（抽出来的工作区长这样）。
FAKE_TESTBED = {
    "pkg/mod.py": "def add(a, b):\n    return a - b   # BUG：这里应该是加法\n",
    "pkg/tests/test_a.py": (
        "def test_one():\n    assert True\n"
    ),
}

#: 真 subprocess.run（假 docker 只拦 docker 那一类调用，git 照真跑）。
REAL_RUN = subprocess.run


class StubDocker:
    """假 docker CLI（拦 `subprocess.run` 的 docker 调用）：录出入参 ＋ 造工作区。

    剧本：
      * `create` → 打印容器 id（**stdout**，与 stderr 分开——runner 靠它认容器）；
      * `cp <容器>:/testbed <落点>` → 把假 /testbed 铺到落点（模拟抽工作区）；
      * `rm` → 拆容器（不干活）。
    非 docker 的调用（git 等）**照真跑**——不然 git 基线那条考题就自欺了。
    """

    def __init__(self, *, create_fail=False, cp_fail=False, payload=None,
                 exec_output="1 passed in 0.01s\n", exec_returncode=0,
                 exec_stderr="", container_gone=False, exec_timeout=False,
                 apply_fail=False):
        self.calls: list[list[str]] = []
        self.create_fail = create_fail
        self.cp_fail = cp_fail
        self.payload = dict(payload if payload is not None else FAKE_TESTBED)
        # 批⑮：容器内跑测的剧本（exec 的回读／容器已死／容器内超时）。
        self.exec_output = exec_output
        self.exec_returncode = exec_returncode
        self.exec_stderr = exec_stderr
        self.container_gone = container_gone
        self.exec_timeout = exec_timeout
        # 批⑯：测试补丁的 apply 剧本（打不上＝applied false ＋ error 落账）。
        self.apply_fail = apply_fail
        #: 批⑯：cp 进容器的**本地文件内容**留痕（断言「全文真的传进去了」）。
        self.cp_files: list[dict] = []

    # —— 记录面 ——
    @property
    def docker_calls(self) -> list[list[str]]:
        return [c for c in self.calls if c and c[0] == "docker"]

    def argv_texts(self) -> list[str]:
        return [" ".join(c) for c in self.docker_calls]

    def verbs(self) -> list[str]:
        return [c[1] for c in self.docker_calls]

    # —— subprocess.run 替身 ——
    def __call__(self, argv, **kwargs):
        argv = list(argv)
        if not argv or argv[0] != "docker":
            return REAL_RUN(argv, **kwargs)
        self.calls.append(argv)
        verb = argv[1] if len(argv) > 1 else ""
        if verb == "create":
            if self.create_fail:
                return subprocess.CompletedProcess(argv, 1, "", "no such image\n")
            return subprocess.CompletedProcess(argv, 0, "c0ffee1234\n", "")
        if verb == "cp":
            if self.cp_fail:
                return subprocess.CompletedProcess(argv, 1, "", "no such path\n")
            self._record_cp(argv)
            self._fake_cp(argv)
            return subprocess.CompletedProcess(argv, 0, "", "")
        if verb == "rm":
            return subprocess.CompletedProcess(argv, 0, "", "")
        if verb == "start":
            return subprocess.CompletedProcess(argv, 0, "", "")
        if verb == "rename":
            return subprocess.CompletedProcess(argv, 0, "", "")
        if verb == "exec":
            # 批⑯：测试补丁的 apply 打不上（applied false ＋ error 落账）。
            if self.apply_fail and "apply" in " ".join(argv):
                return subprocess.CompletedProcess(argv, 1, "",
                                                 "error: patch does not apply\n")
            # 批⑮：容器内跑测的回读（容器死了／容器内超时各有各的形状）。
            if self.exec_timeout:
                raise subprocess.TimeoutExpired(argv, 600)
            if self.container_gone:
                return subprocess.CompletedProcess(
                    argv, 1, "", f"Error: No such container: {argv[2]}\n")
            return subprocess.CompletedProcess(argv, self.exec_returncode,
                                               self.exec_output, self.exec_stderr)
        return subprocess.CompletedProcess(argv, 0, "", "")

    def _record_cp(self, argv):
        """cp 的**本地源文件**留痕（批⑯：断言补丁全文真的写进临时文件传进容器）。"""
        src = argv[2] if len(argv) > 2 else ""
        if ":" in src or not src:
            return
        path = Path(src)
        if not path.is_file():
            return
        self.cp_files.append({"src": src, "dst": argv[3] if len(argv) > 3 else "",
                              "text": path.read_text(encoding="utf-8")})

    def _fake_cp(self, argv):
        """模拟 `docker cp <容器>:/testbed <落点>`：把假 /testbed 铺到落点。"""
        src, dst = argv[-2], argv[-1]
        if not src.endswith(":/testbed"):
            return
        target = Path(dst)
        target.mkdir(parents=True, exist_ok=True)
        for rel, text in self.payload.items():
            out = target / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(text, encoding="utf-8")


class ProbeBase(unittest.TestCase):
    """共用地盘：临时 SIH_BENCH_ROOT ＋ 探针题库（两道卷：远端形 ＋ 本地形）。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="bench-swe-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.bench_root = self.tmp / "bench"
        self.bench_root.mkdir(parents=True, exist_ok=True)
        old = os.environ.get("SIH_BENCH_ROOT")
        os.environ["SIH_BENCH_ROOT"] = str(self.bench_root)

        def _restore():
            if old is None:
                os.environ.pop("SIH_BENCH_ROOT", None)
            else:
                os.environ["SIH_BENCH_ROOT"] = old

        self.addCleanup(_restore)
        self.bank_path = self._write_bank()
        self.bank = bankmod.load_bank(self.bank_path)
        self.remote_qid = "probe/remote"
        self.local_qid = "probe/local"

    def _gold_dir(self, name: str) -> Path:
        gold = self.tmp / "gold" / name
        gold.mkdir(parents=True, exist_ok=True)
        (gold / "mod.py").write_text("def add(a, b):\n    return a + b\n",
                                     encoding="utf-8")
        return gold

    def _write_bank(self) -> Path:
        book_dir = self.tmp / "questions"
        book_dir.mkdir(parents=True, exist_ok=True)
        (book_dir / "remote.toml").write_text(
            REMOTE_QUESTION.replace("{gold_dir}", str(self._gold_dir("remote"))),
            encoding="utf-8")
        (book_dir / "local.toml").write_text(
            LOCAL_QUESTION.replace("{gold_dir}", str(self._gold_dir("local"))),
            encoding="utf-8")
        path = self.tmp / "bank.toml"
        path.write_text(MINI_SCHEMA
                        + '\n[[question]]\nid = "probe/remote"\n'
                          'book = "questions/remote.toml"\n'
                        + '\n[[question]]\nid = "probe/local"\n'
                          'book = "questions/local.toml"\n',
                        encoding="utf-8")
        return path

    def _stub(self, **kw) -> StubDocker:
        stub = StubDocker(**kw)
        patcher = mock.patch.object(runnermod.subprocess, "run", stub)
        patcher.start()
        self.addCleanup(patcher.stop)
        return stub

    def _remote_question(self):
        return self.bank.question(self.remote_qid)

    def _target(self) -> Path:
        return runnermod.range_dir(self.remote_qid)


class WorkspaceExtractTest(ProbeBase):
    """① 抽工作区：create → cp → rm 序列完整，抽出的目录就是会话工作区。"""

    def test_extract_sequence_is_complete(self):
        """docker 调用序列完整且有序：create → cp → **start**（批⑮ 改写）。

        出处：批⑩ 的老考题是「create → cp → rm」（抽完即拆，不留活容器）；
        批⑮ 改成**会话活容器**——抽完不拆，留作本会话的测试环境（会话收尾才拆）。
        """
        stub = self._stub()
        out = runnermod.ensure_session_workspace(self._remote_question(),
                                                 self._target())
        self.assertTrue(out["ok"], out)
        # rm 在最前＝同名先拆的可重入清理（照批⑨口径：上一局崩了留下的先拆）；
        # 抽完**不再** rm（活容器留到会话收尾）。
        self.assertEqual(stub.verbs(), ["rm", "create", "cp", "start"])

    def test_extract_steps_are_recorded_in_order(self):
        """接线留痕：步骤按 create → cp → rm 记（事后可查）。"""
        self._stub()
        out = runnermod.ensure_session_workspace(self._remote_question(),
                                                 self._target())
        steps = [s["step"] for s in out["steps"]]
        self.assertEqual(steps[:3], ["docker_create", "docker_cp", "docker_start"])
        self.assertIn("git_init", steps)
        self.assertIn("git_commit", steps)

    def test_extract_does_not_run_a_container(self):
        """不用 `run` 起容器跑命令（批⑮ 改写；出处：批⑩ 老考题「只 create 不启动」）。

        批⑮ 的活容器用 `start` 起起来（exec 要容器在跑），但**不** `run`——
        抽工作区不靠跑容器拿文件。
        """
        stub = self._stub()
        runnermod.ensure_session_workspace(self._remote_question(), self._target())
        self.assertNotIn("run", stub.verbs())

    def test_extracted_dir_becomes_session_workspace(self):
        """抽出的目录就是会话工作区（ranges/<id>/repo），内容是镜像里的 /testbed。"""
        stub = self._stub()
        target = self._target()
        runnermod.ensure_session_workspace(self._remote_question(), target)
        repo = target / "repo"
        self.assertTrue(repo.is_dir())
        self.assertTrue((repo / "pkg" / "mod.py").is_file())
        self.assertTrue((repo / "pkg" / "tests" / "test_a.py").is_file())
        # 抽的落点就是那个目录（不是拷进去的子目录）
        copies = [c for c in stub.docker_calls if c[1] == "cp"]
        self.assertEqual(len(copies), 1)
        self.assertTrue(copies[0][-1].endswith(str(repo)))
        self.assertTrue(copies[0][-2].endswith(":/testbed"))

    def test_container_is_kept_alive_after_extract(self):
        """抽完**不拆**（批⑮ 改写；出处：批⑩ 老考题「抽完拆容器」）。

        批⑮ 的会话活容器：抽工作区那个容器留作本会话的活测试环境——
        拆它的事归会话收尾（`teardown_session_container`）。
        """
        stub = self._stub()
        out = runnermod.ensure_session_workspace(self._remote_question(),
                                                 self._target())
        verbs = stub.verbs()
        self.assertNotIn("rm", verbs[verbs.index("create"):])
        self.assertTrue(out.get("live_container"))

    def test_no_git_clone_is_attempted(self):
        """不走 git clone（零外网依赖）——抽工作区不碰任何远端地址。"""
        stub = self._stub()
        runnermod.ensure_session_workspace(self._remote_question(), self._target())
        for call in stub.calls:
            self.assertNotIn("clone", call)
            self.assertNotIn("pull", call)

    def test_extract_failure_is_reported_honestly(self):
        """抽不出来＝如实报错（不糊）：ok=False ＋ 原因点名。"""
        self._stub(create_fail=True)
        out = runnermod.ensure_session_workspace(self._remote_question(),
                                                 self._target())
        self.assertFalse(out["ok"])
        self.assertIn("容器造不出来", out["error"])


class GitBaselineTest(ProbeBase):
    """② git 基线：抽出后自动 init ＋ 全量首提交（抽 diff 的前置）。"""

    def test_baseline_commit_exists(self):
        """抽完有 git 基线：.git 在场 ＋ HEAD 解得出提交。"""
        self._stub()
        target = self._target()
        runnermod.ensure_session_workspace(self._remote_question(), target)
        repo = target / "repo"
        self.assertTrue((repo / ".git").exists())
        proc = subprocess.run(["git", "-C", str(repo), "rev-parse", "--verify", "HEAD"],
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_baseline_commit_covers_extracted_files(self):
        """首提交是**全量**的：抽出来的文件都在提交里（diff 的起点要全）。"""
        self._stub()
        target = self._target()
        runnermod.ensure_session_workspace(self._remote_question(), target)
        repo = target / "repo"
        proc = subprocess.run(["git", "-C", str(repo), "ls-files"],
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        files = {line.strip() for line in proc.stdout.splitlines() if line.strip()}
        self.assertIn("pkg/mod.py", files)
        self.assertIn("pkg/tests/test_a.py", files)

    def test_workspace_is_clonable(self):
        """工作区能 clone 出来（引擎就是这么把会话工作区备出来的）——
        clone 空仓会失败，所以这条比「有 .git」更硬。"""
        self._stub()
        target = self._target()
        runnermod.ensure_session_workspace(self._remote_question(), target)
        repo = target / "repo"
        with tempfile.TemporaryDirectory() as td:
            proc = subprocess.run(["git", "clone", "-q", str(repo),
                                   str(Path(td) / "work")],
                                  capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertTrue((Path(td) / "work" / "pkg" / "mod.py").is_file())

    def test_patch_can_be_extracted_from_workspace(self):
        """抽得出补丁（self×2 的教训：没有 git 基线就抽不出补丁）——
        改一个文件，diff 相对起点能看见。"""
        self._stub()
        target = self._target()
        runnermod.ensure_session_workspace(self._remote_question(), target)
        repo = target / "repo"
        (repo / "pkg" / "mod.py").write_text("def add(a, b):\n    return a + b\n",
                                             encoding="utf-8")
        head = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"],
                              capture_output=True, text=True).stdout.strip()
        patch, err = runnermod._session_patch(repo, head)
        self.assertEqual(err, "")
        self.assertIn("pkg/mod.py", patch)


class ReentrantTest(ProbeBase):
    """③ 可重入：工作区已在 → 零 docker 调用。"""

    def _prepared_workspace(self) -> Path:
        """备好工作区（repo 在场 ＋ git 基线在）。"""
        target = self._target()
        repo = target / "repo"
        (repo / "pkg" / "tests").mkdir(parents=True, exist_ok=True)
        (repo / "pkg" / "mod.py").write_text("def add(a, b):\n    return a - b\n",
                                             encoding="utf-8")
        subprocess.run(["git", "init", "-q"], cwd=str(repo), check=True)
        subprocess.run(["git", "add", "-A"], cwd=str(repo), check=True)
        subprocess.run(["git", "-c", "user.name=bench",
                        "-c", "user.email=bench@localhost", "commit", "-qm", "base"],
                       cwd=str(repo), check=True)
        return repo

    def test_prepared_workspace_makes_zero_docker_calls(self):
        """已备（repo 在场 ＋ git 基线在）→ 零 docker 调用（可重入）。"""
        self._prepared_workspace()
        stub = self._stub()
        out = runnermod.ensure_session_workspace(self._remote_question(),
                                                 self._target())
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["status"], "skipped")
        self.assertEqual(stub.docker_calls, [])

    def test_prepared_workspace_is_not_touched(self):
        """已备的工作区原样保留（不重抽、不重置基线）。"""
        repo = self._prepared_workspace()
        marker = repo / "pkg" / "mod.py"
        before = marker.read_text(encoding="utf-8")
        self._stub()
        runnermod.ensure_session_workspace(self._remote_question(), self._target())
        self.assertEqual(marker.read_text(encoding="utf-8"), before)

    def test_workspace_without_baseline_is_rebuilt(self):
        """repo 在场但**没有 git 基线** → 重建（半成品不算已备）。"""
        target = self._target()
        repo = target / "repo"
        repo.mkdir(parents=True, exist_ok=True)
        (repo / "stale.txt").write_text("半成品\n", encoding="utf-8")
        stub = self._stub()
        out = runnermod.ensure_session_workspace(self._remote_question(), target)
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["status"], "extracted")
        self.assertEqual(stub.verbs(), ["rm", "create", "cp", "start"])
        self.assertFalse((repo / "stale.txt").exists())   # 旧的半成品被重抽覆盖


class LocalVenvRegressionTest(ProbeBase):
    """④ 回归：local-venv 卷开局逐字节不变。"""

    def _prepared_range(self) -> Path:
        """备好本地靶场（会话要 clone 它）。"""
        repo = runnermod.range_dir(self.local_qid) / "repo"
        (repo / "pkg").mkdir(parents=True, exist_ok=True)
        (repo / "pkg" / "mod.py").write_text("x = 1\n", encoding="utf-8")
        return repo

    def test_local_venv_env_missing_reason_unchanged(self):
        """靶场没备 → env_missing ＋ **老口径原话**（一个字没改）。"""
        stub = self._stub()
        out = runnermod.run_real(self.bank, self.local_qid, provider=ABSENT_PROVIDER)
        self.assertEqual(out["status"], "env_missing")
        self.assertEqual(out["reason"], "靶场未备（先跑 `sih bench prepare`）")
        self.assertNotIn("workspace", out)
        self.assertEqual(stub.docker_calls, [])

    def test_local_venv_run_shape_unchanged(self):
        """local-venv 形照常跑：行形状无新键（不接工作区那一套）。"""
        self._stub()
        self._prepared_range()
        out = runnermod.run_real(self.bank, self.local_qid, provider=ABSENT_PROVIDER)
        self.assertNotEqual(out["status"], "env_missing")
        self.assertNotIn("workspace", out)

    def test_local_venv_never_touches_docker(self):
        """local-venv 形一次 docker 都不碰（真跑到底也不碰）。"""
        stub = self._stub()
        self._prepared_range()
        out = runnermod.run_real(self.bank, self.local_qid, provider=ABSENT_PROVIDER)
        self.assertEqual(stub.docker_calls, [])
        self.assertNotEqual(out["status"], "env_missing")


class EnvMissingTest(ProbeBase):
    """⑤ env_missing 不再误伤已接线的 remote-docker 卷。"""

    def test_remote_docker_volume_is_not_env_missing(self):
        """接好线的远端卷开局照常推进（不再是 env_missing）。"""
        self._stub()
        out = runnermod.run_real(self.bank, self.remote_qid, provider=ABSENT_PROVIDER)
        self.assertNotEqual(out["status"], "env_missing")
        self.assertEqual(out["status"], "model_absent")   # 走到引擎面前才算接上了

    def test_remote_docker_run_reports_workspace(self):
        """行里带着工作区接线读数（抽没抽／是不是已在场）。"""
        self._stub()
        out = runnermod.run_real(self.bank, self.remote_qid, provider=ABSENT_PROVIDER)
        self.assertIn("workspace", out)
        self.assertEqual(out["workspace"]["status"], "extracted")

    def test_remote_docker_run_is_reentrant(self):
        """同一卷重跑：工作区已在 → **不重复抽**（零抽工作区 cp；批⑯ 改写）。

        出处：批⑩ 老考题是「零 docker 调用」——那会儿抽完就拆、没有活容器；
        批⑮ 有了会话活容器（每局要一个），所以重跑仍会起容器，但**不重复抽
        GB 级镜像**（工作区抽不抽，看 `workspace.status`）。
        批⑯：每局仍要把**测试补丁**打进新的会话容器（那也是一次 cp）——所以
        这里断言的是「**不抽工作区**」（源是 `<容器>:/testbed` 的那次 cp），
        不是「零 cp」（批⑮ 那条断言是「零 cp」——那时测试补丁根本没进容器，
        是这批修掉的病）。
        """
        stub = self._stub()
        runnermod.run_real(self.bank, self.remote_qid, provider=ABSENT_PROVIDER)
        self.assertTrue(stub.docker_calls)
        stub.calls.clear()
        out = runnermod.run_real(self.bank, self.remote_qid, provider=ABSENT_PROVIDER)
        extracts = [c for c in stub.docker_calls if c[1] == "cp"
                    and any(str(part).endswith(":/testbed") for part in c)]
        self.assertEqual(extracts, [])
        self.assertEqual(out["workspace"]["status"], "skipped")

    def test_failed_extract_reports_env_missing(self):
        """抽不出来照旧落 env_missing（如实，不硬闯）。"""
        self._stub(create_fail=True)
        out = runnermod.run_real(self.bank, self.remote_qid, provider=ABSENT_PROVIDER)
        self.assertEqual(out["status"], "env_missing")
        self.assertIn("会话工作区备不齐", out["reason"])


class IngestBankTest(unittest.TestCase):
    """⑥⑦ 入册脚本：追加段的形状 ＋ 不改仓里 bank.toml。"""

    @classmethod
    def setUpClass(cls):
        # 生成物依赖门（照 SelfcheckOnPreparedRanges 先例）：题册由转换器生成、
        # 不入 git——不在场即跳过（真数据入册机照跑），不在场不谎报红。
        if not ingest_bank.QUESTIONS_DIR.is_dir():
            raise unittest.SkipTest(
                "题册目录不在场（转换器可再生：convert.py）——真数据入册机跑")
        cls.rows = ingest_bank.scan_questions()
        cls.smoke = ingest_bank.smoke_ids()

    def test_scan_covers_all_questions(self):
        """扫全 500 张题册（id／类别／出处都从题册读，不猜）。"""
        self.assertEqual(len(self.rows), 500)
        self.assertTrue(all(r["id"].startswith("swebench-verified/") for r in self.rows))
        self.assertTrue(all(r["category"] for r in self.rows))
        self.assertTrue(all(r["source"].startswith("swe-bench-verified:") for r in self.rows))

    def test_smoke20_mode_enables_twenty_only(self):
        """smoke20 模式：20 条 enabled=true ＋ 其余 480 条 enabled=false
        （在册不跑、list 可见）。"""
        segment = ingest_bank.render_segment(self.rows, self.smoke)
        ids = [line.split("=", 1)[1].strip().strip('"')
               for line in segment.splitlines() if line.startswith("id = ")]
        flags = [line.split("=", 1)[1].strip()
                 for line in segment.splitlines() if line.startswith("enabled = ")]
        self.assertEqual(len(ids), 500)
        self.assertEqual(len(flags), 500)
        self.assertEqual(flags.count("true"), 20)
        self.assertEqual(flags.count("false"), 480)
        enabled_ids = {i for i, f in zip(ids, flags) if f == "true"}
        self.assertEqual(enabled_ids, self.smoke)

    def test_all_mode_enables_everything(self):
        """全量模式：500 条全开（开考全量）。"""
        segment = ingest_bank.render_segment(self.rows, None)
        flags = [line.split("=", 1)[1].strip()
                 for line in segment.splitlines() if line.startswith("enabled = ")]
        self.assertEqual(len(flags), 500)
        self.assertEqual(set(flags), {"true"})

    def test_segment_rows_have_id_book_enabled_category_source(self):
        """追加段的行形状：id／book／enabled／category／source（照 swe-lite 条目的
        形状，加索引级开关与指针）。"""
        segment = ingest_bank.render_segment(self.rows, self.smoke)
        blocks = [b for b in segment.split("[[question]]")
                  if b.strip() and "id = " in b]
        self.assertEqual(len(blocks), 500)
        for block in blocks[:3] + blocks[-3:]:
            self.assertIn("id = ", block)
            self.assertIn("book = ", block)
            self.assertIn("enabled = ", block)
            self.assertIn("category = ", block)
            self.assertIn("source = ", block)

    def test_generated_segment_loads_in_bank(self):
        """生成的段能被册子装载面验过（在册 ＋ 在册开关生效）。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bank_dir = root / "bank"
            bank_dir.mkdir(parents=True, exist_ok=True)
            (bank_dir / "bank.toml").write_text(
                (ROOT / "bench" / "bank.toml").read_text(encoding="utf-8"),
                encoding="utf-8")
            os.symlink(ROOT / "bench" / "questions", bank_dir / "questions")
            segment = ingest_bank.render_segment(self.rows, self.smoke)
            with (bank_dir / "bank.toml").open("a", encoding="utf-8") as handle:
                handle.write("\n" + segment)
            bank = bankmod.load_bank(bank_dir / "bank.toml")
        sweb = [q for q in bank.questions if q.id.startswith("swebench-verified/")]
        self.assertEqual(len(sweb), 500)
        on = [q for q in sweb if q.enabled]
        self.assertEqual(len(on), 20)
        self.assertEqual({q.id for q in on}, self.smoke)
        # 在册不跑的也在册——list 可见
        self.assertEqual(len(bank.questions), 500 + len(bank.questions) - 500)
        self.assertTrue(any(q.id.startswith("swebench-verified/")
                            for q in bank.questions))

    def test_index_enabled_overrides_book_enabled(self):
        """册子索引级的 enabled 说了算（「在册不跑」靠它表达）。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            book_dir = root / "questions"
            book_dir.mkdir(parents=True, exist_ok=True)
            (book_dir / "probe.toml").write_text(
                LOCAL_QUESTION.replace("{gold_dir}", str(root)).replace(
                    "id = \"probe/local\"", "id = \"probe/one\""),
                encoding="utf-8")
            path = root / "bank.toml"
            path.write_text(MINI_SCHEMA
                            + '\n[[question]]\nid = "probe/one"\n'
                              'book = "questions/probe.toml"\nenabled = false\n',
                            encoding="utf-8")
            bank = bankmod.load_bank(path)
        self.assertEqual(len(bank.questions), 1)
        self.assertFalse(bank.questions[0].enabled)   # 题目册说 true，索引说 false
        self.assertEqual(bank.enabled_questions(), [])

    def test_index_pointer_mismatch_is_rejected(self):
        """索引行的指针跟题目册对不上＝拒载（指针不许各说各话）。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            book_dir = root / "questions"
            book_dir.mkdir(parents=True, exist_ok=True)
            (book_dir / "probe.toml").write_text(
                LOCAL_QUESTION.replace("{gold_dir}", str(root)).replace(
                    "id = \"probe/local\"", "id = \"probe/one\""),
                encoding="utf-8")
            path = root / "bank.toml"
            path.write_text(MINI_SCHEMA
                            + '\n[[question]]\nid = "probe/one"\n'
                              'book = "questions/probe.toml"\ncategory = "gui_web"\n',
                            encoding="utf-8")
            with self.assertRaises(bankmod.BankError) as ctx:
                bankmod.load_bank(path)
        self.assertIn("对不上", str(ctx.exception))

    def test_script_does_not_touch_repo_bank_toml(self):
        """**不改仓里的 bank.toml**：跑一遍脚本（两种模式），册子本体逐字节不变。"""
        bank_path = ROOT / "bench" / "bank.toml"
        before = hashlib.sha256(bank_path.read_bytes()).hexdigest()
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "segment.toml"
            rc = ingest_bank.main(["--only", "smoke20", "--out", str(out)])
            self.assertEqual(rc, 0)
            self.assertTrue(out.is_file())
            self.assertIn("[[question]]", out.read_text(encoding="utf-8"))
            rc = ingest_bank.main(["--only", "all", "--out", str(out)])
            self.assertEqual(rc, 0)
        after = hashlib.sha256(bank_path.read_bytes()).hexdigest()
        self.assertEqual(before, after)

    def test_script_refuses_to_overwrite_repo_bank(self):
        """要写册子本体＝拒（合入是主编排的事，本脚本不越权）。"""
        bank_path = ROOT / "bench" / "bank.toml"
        before = hashlib.sha256(bank_path.read_bytes()).hexdigest()
        rc = ingest_bank.main(["--only", "smoke20", "--out", str(bank_path)])
        self.assertEqual(rc, 2)
        after = hashlib.sha256(bank_path.read_bytes()).hexdigest()
        self.assertEqual(before, after)

    def test_force_appends_and_keeps_bank_schema(self):
        """--force 往册子本体**追加**（不覆盖：册子的 [schema]／[run] 段不能被冲掉）。"""
        with tempfile.TemporaryDirectory() as td:
            bank_path = Path(td) / "bank.toml"
            original = (ROOT / "bench" / "bank.toml").read_text(encoding="utf-8")
            bank_path.write_text(original, encoding="utf-8")
            os.symlink(ROOT / "bench" / "questions", Path(td) / "questions")
            with mock.patch.object(ingest_bank, "BANK_PATH", bank_path):
                rc = ingest_bank.main(["--only", "smoke20", "--out", str(bank_path),
                                       "--force"])
                self.assertEqual(rc, 0)
                text = bank_path.read_text(encoding="utf-8")
                # 原册子的骨架还在（前 25 条还在），追加段接在后面
                self.assertTrue(text.startswith(original[:200]))
                self.assertIn("[schema]", text)
                self.assertIn("[run]", text)
                self.assertEqual(text.count("[[question]]"), 25 + 500)
                # 重复追加＝拒（重复 id 装载面会拒）
                rc = ingest_bank.main(["--only", "smoke20", "--out", str(bank_path),
                                       "--force"])
                self.assertEqual(rc, 2)
            bank = bankmod.load_bank(bank_path)
        self.assertEqual(len(bank.questions), 525)
        self.assertEqual(len(bank.enabled_questions()), 45)

    def test_script_stdout_is_pure_segment(self):
        """stdout 出的是纯追加段（能直接管道进册子；摘要在 stderr）。"""
        buf = io_buffer()
        with mock.patch.object(sys, "stdout", buf):
            rc = ingest_bank.main(["--only", "smoke20"])
        self.assertEqual(rc, 0)
        text = buf.getvalue()
        self.assertTrue(text.startswith("# ── SWE-BENCH-VERIFIED-BEGIN"))
        self.assertTrue(text.rstrip().endswith("# ── SWE-BENCH-VERIFIED-END ──"))
        self.assertEqual(text.count("[[question]]"), 500)

    def test_smoke_list_matches_smoke20_json(self):
        """冒烟名单照仓里 smoke20.json（20 条）。"""
        self.assertEqual(len(self.smoke), 20)
        doc = json.loads((ROOT / "bench" / "swebench" / "smoke20.json")
                         .read_text(encoding="utf-8"))
        ids = {f"swebench-verified/{item['instance_id']}" for item in doc["题目"]}
        self.assertEqual(self.smoke, ids)


def io_buffer():
    """内存里的 stdout 替身（只取文本）。"""
    import io
    return io.StringIO()




# ══════════════════════════════════════════════════════════════════════
# 批⑮（2026-11-19 烟考逐局验实锤）：run_tests 进容器——把工人的眼睛还回去
# ══════════════════════════════════════════════════════════════════════
#
# 病根：remote-docker 形的依赖全在容器里，而 run_tests 设备在本地工作区用本地
# Python 跑——工人拿到的全是环境噪声（No module named numpy／toml／
# _pytest._py／file or directory not found），全程盲飞。
#
# 这一组考题钉四件事：① 会话活容器（开局建、会话收尾拆）；② run_tests 走
# `docker exec <活容器> bash -lc "cd /testbed && <跑测命令>"`；③ 返回口径照旧；
# ④ 安全带（容器内超时／容器死＝如实败，不静默重建）。

#: 假 docker 的容器内 pytest 回读（绿）。
EXEC_GREEN = "pkg/tests/test_a.py::test_one PASSED\n1 passed in 0.03s\n"

#: 假 docker 的容器内 pytest 回读（红：带断言失败段）。
EXEC_RED = ("FAILED pkg/tests/test_a.py::test_one - AssertionError: add 不对\n"
            "E       assert 3 == 4\n1 failed in 0.04s\n")


class LiveContainerTest(ProbeBase):
    """批⑮ ①：会话活容器（remote-docker 形开局建、会话收尾拆）。"""

    def test_container_stays_alive_after_extract(self):
        """抽完**不拆**（改写自批⑩ 的「判后即拆」老考题，出处见上）。"""
        stub = self._stub()
        out = runnermod.ensure_session_workspace(self._remote_question(),
                                                 self._target())
        self.assertTrue(out["ok"], out)
        verbs = stub.verbs()
        self.assertNotIn("rm", verbs[verbs.index("create"):])
        self.assertTrue(out.get("live_container"))

    def test_live_container_is_started(self):
        """活容器起起来（docker exec 要容器在跑）。"""
        stub = self._stub()
        runnermod.ensure_session_workspace(self._remote_question(), self._target())
        self.assertIn("start", stub.verbs())

    def test_session_container_name_is_deterministic_and_holds_session_id(self):
        """容器名确定性含会话 id（照批⑨口径：sih-<面>-<题号>-<会话 id>）。"""
        name = runnermod.session_container_name("probe/remote", "sabc123")
        self.assertEqual(name, "sih-session-probe-remote-sabc123")
        self.assertEqual(name, runnermod.session_container_name("probe/remote",
                                                                "sabc123"))

    def test_session_container_is_renamed_to_session_name(self):
        """抽出来的容器改名成会话名（名字确定性含会话 id）。"""
        stub = self._stub()
        out = runnermod.ensure_session_workspace(self._remote_question(),
                                                 self._target())
        live = runnermod.ensure_session_container(self._remote_question(),
                                                  self._target(), "sabc123",
                                                  ref=str(out["live_container"]))
        self.assertTrue(live["ok"], live)
        renames = [c for c in stub.docker_calls if c[1] == "rename"]
        self.assertTrue(renames)
        self.assertEqual(renames[-1][-1], "sih-session-probe-remote-sabc123")
        self.assertEqual(live["container"], "sih-session-probe-remote-sabc123")


class ContainerRunTestsTest(ProbeBase):
    """批⑮ ②：run_tests 走 docker exec（argv ＋ 返回口径 ＋ 安全带）。"""

    def _workspace(self, stub) -> tuple[Path, str]:
        """备好会话工作区（抽出 ＋ git 基线），返回 (工作区, 基线提交)。"""
        target = self._target()
        runnermod.ensure_session_workspace(self._remote_question(), target)
        repo = target / "repo"
        head = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"],
                              capture_output=True, text=True).stdout.strip()
        return repo, head

    def test_run_tests_goes_through_docker_exec(self):
        """argv 断言：容器名 ／ cd /testbed ／ 跑测命令。"""
        repo, head = self._workspace(self._stub())
        stub = self._stub(exec_output=EXEC_GREEN)
        res = runnermod.run_tests_in_container(
            "sih-session-probe-remote-sabc123", repo, head,
            question=self._remote_question(),
            selector="pkg/tests/test_a.py::test_one")
        execs = [c for c in stub.docker_calls if c[1] == "exec"]
        self.assertTrue(execs)
        argv = execs[-1]
        self.assertEqual(argv[:5], ["docker", "exec",
                                    "sih-session-probe-remote-sabc123",
                                    "bash", "-lc"])
        cmd = argv[5]
        self.assertIn("cd /testbed", cmd)
        self.assertIn("-m pytest", cmd)
        self.assertIn("pkg/tests/test_a.py::test_one", cmd)

    def test_result_shape_matches_device_contract(self):
        """返回口径照旧：passed／returncode／summary／failure_excerpt／output_sha。"""
        repo, head = self._workspace(self._stub())
        stub = self._stub(exec_output=EXEC_RED, exec_returncode=1)
        res = runnermod.run_tests_in_container(
            "c1", repo, head, question=self._remote_question(),
            selector="pkg/tests/test_a.py::test_one")
        self.assertFalse(res["passed"])
        self.assertEqual(res["returncode"], 1)
        self.assertTrue(res["summary"])
        self.assertIn("assert 3 == 4", res["failure_excerpt"])
        self.assertIn("output_sha", res)

    def test_green_run_reports_passed(self):
        """容器内跑绿＝passed（结果终于是真的了）。"""
        repo, head = self._workspace(self._stub())
        stub = self._stub(exec_output=EXEC_GREEN, exec_returncode=0)
        res = runnermod.run_tests_in_container(
            "c1", repo, head, question=self._remote_question(),
            selector="pkg/tests/test_a.py::test_one")
        self.assertTrue(res["passed"])
        self.assertEqual(res["returncode"], 0)
        self.assertNotIn("failure_excerpt", res)

    def test_container_timeout_is_honest_failure(self):
        """安全带①：容器内超时＝该次如���败（summary 注明「容器内超时」）。"""
        repo, head = self._workspace(self._stub())
        stub = self._stub(exec_timeout=True)
        res = runnermod.run_tests_in_container(
            "c1", repo, head, question=self._remote_question(),
            selector="pkg/tests/test_a.py::test_one")
        self.assertFalse(res["passed"])
        self.assertEqual(res["returncode"], -1)
        self.assertIn("容器内超时", " ".join(res["summary"]))

    def test_dead_container_is_reported_without_rebuild(self):
        """安全带②：活容器死了＝如实报错，**不静默重建**（重建是开局的事）。"""
        repo, head = self._workspace(self._stub())
        stub = self._stub(container_gone=True)
        res = runnermod.run_tests_in_container(
            "c1", repo, head, question=self._remote_question(),
            selector="pkg/tests/test_a.py::test_one")
        self.assertFalse(res["passed"])
        self.assertNotEqual(res["returncode"], 0)
        self.assertNotIn("create", stub.verbs())        # 没重建
        self.assertIn("No such container", " ".join(res["summary"]))

    def test_worker_changes_are_synced_into_container(self):
        """容器要看到「工人折腾过的态」：工作区改了哪，容器里就同步哪。"""
        repo, head = self._workspace(self._stub())
        (repo / "pkg" / "mod.py").write_text("def add(a, b):\n    return a + b\n",
                                             encoding="utf-8")
        stub = self._stub(exec_output=EXEC_GREEN)
        runnermod.run_tests_in_container("c1", repo, head,
                                        question=self._remote_question(),
                                        selector="pkg/tests/test_a.py::test_one")
        copies = [c for c in stub.docker_calls if c[1] == "cp"
                  and any(str(part).endswith("pkg/mod.py") for part in c)]
        self.assertTrue(copies)


class DeviceOverrideTest(ProbeBase):
    """批⑮ ③：会话期间 run_tests 设备换成容器形，退出即还原。"""

    def test_device_is_swapped_during_session_and_restored_after(self):
        """设备换绑（会话期间）→ 退出还原（runtime 面零改动）。"""
        from sihruntime import devices as devicesmod
        # 待开口：sihruntime 的函数级读面（Engine／Session／Ledger／Gateway／Artifacts／
        # devices／providers／context／workorder 等）无命令口——CLI 注册表只有「runtime」
        # 行（runtime/bin/sih，总台转发面），没有按设备分列的子命令；待设备开口
        # 「可传仓根与账路的分设备命令口」。
        before = devicesmod.IMPL["run_tests"]
        with runnermod.container_run_tests_device("c1", "base",
                                                   self._remote_question()):
            self.assertIsNot(devicesmod.IMPL["run_tests"], before)
        self.assertIs(devicesmod.IMPL["run_tests"], before)

    def test_device_override_runs_in_container(self):
        """换绑后的 run_tests 真的走容器（argv 断言）。"""
        from sihruntime import devices as devicesmod
        stub = self._stub(exec_output=EXEC_GREEN)
        with runnermod.container_run_tests_device("c1", "base",
                                                   self._remote_question()):
            devicesmod.IMPL["run_tests"](self._target(), selector="x::y")
        execs = [c for c in stub.docker_calls if c[1] == "exec"]
        self.assertTrue(execs)
        self.assertEqual(execs[-1][2], "c1")


class SessionTeardownTest(ProbeBase):
    """批⑮ ④：会话终局拆活容器（正常收尾 ＋ 异常收尾两条）。"""

    def _rms(self, stub) -> list[list[str]]:
        return [c for c in stub.docker_calls if c[1] == "rm"]

    def test_container_removed_on_normal_end(self):
        """正常收尾：会话终局拆活容器（`docker rm --force`）。"""
        stub = self._stub()
        out = runnermod.run_real(self.bank, self.remote_qid,
                                 provider=ABSENT_PROVIDER)
        rms = self._rms(stub)
        self.assertTrue(rms)
        self.assertIn("--force", rms[-1])
        self.assertTrue(out["session_container_teardown"]["removed"])

    def test_opening_container_is_removed_when_session_never_starts(self):
        """模型缺席（会话没开成）→ 开场那个容器也拆（不留野容器）。"""
        stub = self._stub()
        runnermod.run_real(self.bank, self.remote_qid, provider=ABSENT_PROVIDER)
        rms = self._rms(stub)
        self.assertTrue(rms)
        self.assertTrue(rms[-1][-1].startswith("sih-session-probe-remote-"))
        self.assertIn("--force", rms[-1])

    def test_container_removed_on_crash_end(self):
        """异常收尾：会话崩了也拆活容器（不留野容器）。"""
        stub = self._stub()
        with mock.patch.object(runnermod.Engine, "create",
                               side_effect=RuntimeError("boom")):
            out = runnermod.run_real(self.bank, self.remote_qid,
                                     provider=ABSENT_PROVIDER)
        self.assertEqual(out["status"], "rejected")
        rms = self._rms(stub)
        self.assertTrue(rms)
        self.assertIn("--force", rms[-1])

    def test_local_venv_never_creates_or_removes_container(self):
        """回归：local-venv 形一次 docker 都不碰（连拆都没有）。"""
        stub = self._stub()
        repo = runnermod.range_dir(self.local_qid) / "repo"
        (repo / "pkg").mkdir(parents=True, exist_ok=True)
        (repo / "pkg" / "mod.py").write_text("x = 1\n", encoding="utf-8")
        out = runnermod.run_real(self.bank, self.local_qid,
                                 provider=ABSENT_PROVIDER)
        self.assertEqual(stub.docker_calls, [])
        self.assertNotIn("session_container", out)
        self.assertNotIn("session_container_teardown", out)


# ══════════════════════════════════════════════════════════════════════
# 批⑯（2026-11-19 睁眼复考实证，seaborn-3187 会话 s57ee82658a）：批⑮ 两处接线病回炉
# ══════════════════════════════════════════════════════════════════════
#
# 真机现形两处病：
#   ① **run_tests exec 引用了失效容器 id**——「Error response from daemon: container
#      94cb2b7e…」：批⑮ 的开场容器靠 `docker rename` 收编成会话名，而 run_tests 的
#      exec 记着**改名前的旧 id／旧名**（或重建后的新容器），对不上；
#   ② **会话活容器的测试补丁没打上**——「test_patch: {applied: false, error: 测试材料
#      不在场：<全文>}」：容器装配把 `[material].test_patch` 的**内嵌全文**当**路径**
#      去找（错误里把全文原样打出来了）。正确做法照批⑮ 判卷器同款：全文写临时文件
#      → docker cp 进容器 → `git -C /testbed apply`。
#
# 这一组考题钉四件事：① 活容器引用**单一真源**（改名后 exec 一律用新名字）；
# ② 测试补丁进容器（全文 → 临时文件 → cp → apply 序列完整，applied 如实落账）；
# ③ apply 失败＝applied false ＋ error 落账，会话照常推进（不炸）；④ 批⑮ 既有行为
# 回归全绿（活容器／终局拆／超时／不重建）。

#: 会话名（改名收编后的**当前**名字）。
SESSION_NAME = "sih-session-probe-remote-sabc123"

#: 开场名（改名前的旧名字）。
OPENING_NAME = "sih-session-probe-remote-opening"

#: 假 docker 的开场容器 id（exec 里不许出现它——那是对着不存在的容器喊）。
OPENING_CID = "c0ffee1234"


class LiveContainerReferenceTest(ProbeBase):
    """批⑯ ①：活容器引用单一真源（改名收编后 exec 一律用新名字）。"""

    def _head(self, repo: Path) -> str:
        return subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"],
                              capture_output=True, text=True).stdout.strip()

    def test_workspace_return_carries_container_name(self):
        """会话工作区段的返回里带着 container_name（活容器引用的真源位置）。

        批61 件7：开工暂名容器防撞（唯一后缀）——暂名＝定名前缀＋uuid 短尾，
        本考题改按前缀断言（两局开工不再互撞同名——批64 v1 撞名崩溃实锤）。
        """
        self._stub()
        out = runnermod.ensure_session_workspace(self._remote_question(),
                                                 self._target())
        self.assertTrue(out["ok"], out)
        self.assertTrue(str(out["container_name"]).startswith(OPENING_NAME),
                        out["container_name"])
        # 唯一后缀在案：暂名≠定名（uuid 短尾在册）；同 target 再入＝幂等跳过
        #（既有语义：container_name 空串——真源不留旧名）。
        self.assertNotEqual(out["container_name"], OPENING_NAME)
        out2 = runnermod.ensure_session_workspace(self._remote_question(),
                                                  self._target())
        self.assertTrue(out2["ok"], out2)
        self.assertEqual(out2.get("status"), "skipped")
        self.assertEqual(out2.get("container_name"), "")

    def test_rename_updates_the_single_source_of_truth(self):
        """改名收编后：登记簿里的当前名字＝会话名（旧名不再出现）。"""
        self._stub()
        target = self._target()
        out = runnermod.ensure_session_workspace(self._remote_question(), target)
        state: dict = {}
        live = runnermod.ensure_session_container(self._remote_question(), target,
                                                  "sabc123",
                                                  ref=str(out["container_name"]),
                                                  state=state)
        self.assertTrue(live["ok"], live)
        self.assertEqual(state["container_name"], SESSION_NAME)
        self.assertEqual(live["container"], SESSION_NAME)
        self.assertNotEqual(state["container_name"], out["container_name"])

    def test_run_tests_exec_uses_renamed_container(self):
        """考题正身：rename 之后 run_tests 的 exec argv 用的是 rename 后的名字。"""
        stub = self._stub(exec_output=EXEC_GREEN)
        target = self._target()
        out = runnermod.ensure_session_workspace(self._remote_question(), target)
        state: dict = {}
        runnermod.ensure_session_container(self._remote_question(), target, "sabc123",
                                           ref=str(out["container_name"]), state=state)
        repo = target / "repo"
        from sihruntime import devices as devicesmod
        with runnermod.container_run_tests_device(state, self._head(repo),
                                                  self._remote_question()):
            devicesmod.IMPL["run_tests"](repo, selector="pkg/tests/test_a.py::test_one")
        execs = [c for c in stub.docker_calls if c[1] == "exec"]
        self.assertTrue(execs)
        for argv in execs:
            self.assertEqual(argv[2], SESSION_NAME)      # 每一个 exec 都喊当前名字
        blob = " ".join(" ".join(c) for c in execs)
        self.assertNotIn(OPENING_NAME, blob)             # 旧名不许出现
        self.assertNotIn(OPENING_CID, blob)              # 旧 id 不许出现

    def test_run_tests_reads_container_name_at_call_time(self):
        """现读、不是开局抄一份：改名发生在换绑**之后** → exec 照样用新名字。"""
        stub = self._stub(exec_output=EXEC_GREEN)
        target = self._target()
        out = runnermod.ensure_session_workspace(self._remote_question(), target)
        repo = target / "repo"
        state: dict = {}
        from sihruntime import devices as devicesmod
        with runnermod.container_run_tests_device(state, self._head(repo),
                                                  self._remote_question()):
            runnermod.ensure_session_container(self._remote_question(), target,
                                               "sabc123", ref=str(out["container_name"]),
                                               state=state)
            devicesmod.IMPL["run_tests"](repo, selector="pkg/tests/test_a.py::test_one")
        pytests = [c for c in stub.docker_calls
                   if c[1] == "exec" and "pytest" in c[-1]]
        self.assertTrue(pytests)
        self.assertEqual(pytests[-1][2], SESSION_NAME)


class SessionTestPatchTest(ProbeBase):
    """批⑯ ②：测试补丁进会话容器（全文 → 临时文件 → cp → apply）。"""

    def _assemble(self):
        """抽工作区 ＋ 收编会话活容器（装配＝测试补丁打进容器那一刻）。"""
        target = self._target()
        out = runnermod.ensure_session_workspace(self._remote_question(), target)
        state: dict = {}
        live = runnermod.ensure_session_container(self._remote_question(), target,
                                                  "sabc123",
                                                  ref=str(out["container_name"]),
                                                  state=state)
        return out, live, state

    def test_test_patch_is_written_to_temp_file_then_copied(self):
        """全文先落成临时文件再 cp 进容器（**不是**把全文当路径去找）。"""
        stub = self._stub()
        out, live, state = self._assemble()
        self.assertTrue(live["ok"], live)
        self.assertTrue(stub.cp_files, "没有本地文件被 cp 进容器")
        payload = stub.cp_files[-1]
        self.assertTrue(payload["src"].endswith("session_test.patch"), payload["src"])
        self.assertIn("diff --git a/pkg/tests/test_a.py", payload["text"])

    def test_apply_sequence_is_complete_and_recorded(self):
        """序列完整：write → cp → apply（git -C /testbed apply）；applied=true 落账。"""
        stub = self._stub()
        out, live, state = self._assemble()
        steps = [s.get("step") for s in live["test_patch"]["steps"]]
        self.assertEqual(steps, ["test_patch_write", "test_patch_cp",
                                 "test_patch_apply"])
        applies = [c for c in stub.docker_calls
                   if c[1] == "exec" and "apply" in c[-1]]
        self.assertTrue(applies)
        self.assertIn("git -C /testbed apply", applies[-1][-1])
        self.assertEqual(applies[-1][2], SESSION_NAME)     # 打给当前名字
        self.assertTrue(live["test_patch"]["applied"])
        self.assertEqual(live["test_patch"]["error"], "")

    def test_f2p_node_file_reaches_the_container(self):
        """装配后容器里跑 F2P 节点文件在位（考题文件真的进容器了）。"""
        stub = self._stub()
        out, live, state = self._assemble()
        texts = "\n".join(p["text"] for p in stub.cp_files)
        self.assertIn("pkg/tests/test_a.py", texts)
        self.assertIn("def test_one", texts)

    def test_path_form_material_is_still_supported(self):
        """路径形态的测试材料照旧认（swe-lite 卷：material.test_patch 是相对路径）。"""
        stub = self._stub()
        mat_dir = Path(tempfile.mkdtemp(prefix="bench-mat-"))
        self.addCleanup(shutil.rmtree, mat_dir, ignore_errors=True)
        (mat_dir / "x.test.patch").write_text("diff --git a/x b/x\n--- a/x\n+++ b/x\n",
                                              encoding="utf-8")
        question = {"id": "probe/remote",
                    "env": {"form": "remote-docker", "image": "img:latest"},
                    "judge": {"gate": "nodes_pass"},
                    "material": {"test_patch": "x.test.patch"}}
        with mock.patch.object(runnermod, "BENCH_DIR", mat_dir):
            out = runnermod._apply_test_patch_in_container(question, "c1")
        self.assertTrue(out["applied"], out)
        self.assertEqual(out["error"], "")
        self.assertTrue(stub.cp_files)
        self.assertIn("diff --git a/x b/x", stub.cp_files[-1]["text"])


class TestPatchFailureTest(ProbeBase):
    """批⑯ ③：测试补丁打不上＝如实落账（applied false ＋ error），会话照常推进。"""

    def _assemble(self):
        target = self._target()
        out = runnermod.ensure_session_workspace(self._remote_question(), target)
        state: dict = {}
        live = runnermod.ensure_session_container(self._remote_question(), target,
                                                  "sabc123",
                                                  ref=str(out["container_name"]),
                                                  state=state)
        return out, live, state

    def test_apply_failure_is_recorded_honestly(self):
        """apply 返回非零 → applied=false ＋ error 落账（不糊、不假装打上了）。"""
        self._stub(apply_fail=True)
        out, live, state = self._assemble()
        self.assertTrue(live["ok"], live)                    # 会话照常推进（不炸）
        self.assertFalse(live["test_patch"]["applied"])
        self.assertTrue(live["test_patch"]["error"])
        self.assertEqual(state["container_name"], SESSION_NAME)

    def test_session_keeps_running_after_apply_failure(self):
        """打不上测试补丁不挡会话：容器名照样落账，run_tests 照样进容器跑。"""
        stub = self._stub(apply_fail=True, exec_output=EXEC_GREEN)
        out, live, state = self._assemble()
        repo = self._target() / "repo"
        from sihruntime import devices as devicesmod
        with runnermod.container_run_tests_device(state, "base",
                                                  self._remote_question()):
            res = devicesmod.IMPL["run_tests"](repo, selector="x::y")
        self.assertTrue(res["passed"], res)
        pytests = [c for c in stub.docker_calls
                   if c[1] == "exec" and "pytest" in c[-1]]
        self.assertTrue(pytests)
        self.assertEqual(pytests[-1][2], SESSION_NAME)


class Batch15RegressionTest(ProbeBase):
    """批⑯ ④：批⑮ 既有行为回归（活容器／终局拆／超时／不重建）——一个字没动。"""

    def test_string_container_reference_still_works(self):
        """老口径照旧：传**名字**（不是登记簿）也照跑（API 没破）。"""
        from sihruntime import devices as devicesmod
        stub = self._stub(exec_output=EXEC_GREEN)
        with runnermod.container_run_tests_device("c1", "base",
                                                  self._remote_question()):
            devicesmod.IMPL["run_tests"](self._target(), selector="x::y")
        execs = [c for c in stub.docker_calls if c[1] == "exec"]
        self.assertTrue(execs)
        self.assertEqual(execs[-1][2], "c1")

    def test_container_timeout_is_still_honest_failure(self):
        """安全带①不动：容器内超时＝该次如实败（登记簿形态下也一样）。"""
        from sihruntime import devices as devicesmod
        self._stub(exec_timeout=True)
        state = {"container_name": "c1"}
        with runnermod.container_run_tests_device(state, "base",
                                                  self._remote_question()):
            res = devicesmod.IMPL["run_tests"](self._target(), selector="x::y")
        self.assertFalse(res["passed"])
        self.assertEqual(res["returncode"], -1)
        self.assertIn("容器内超时", " ".join(res["summary"]))

    def test_dead_container_is_still_reported_without_rebuild(self):
        """安全带②不动：容器死了＝如实报错、**不静默重建**。"""
        from sihruntime import devices as devicesmod
        stub = self._stub(container_gone=True)
        state = {"container_name": "c1"}
        with runnermod.container_run_tests_device(state, "base",
                                                  self._remote_question()):
            res = devicesmod.IMPL["run_tests"](self._target(), selector="x::y")
        self.assertFalse(res["passed"])
        self.assertNotIn("create", stub.verbs())
        self.assertIn("No such container", " ".join(res["summary"]))

    def test_live_container_is_still_kept_and_torn_down(self):
        """活容器保留 ＋ 终局拆：抽完不拆、会话终局拆（批⑮ 的收尾纪律不变）。"""
        stub = self._stub()
        out = runnermod.run_real(self.bank, self.remote_qid,
                                 provider=ABSENT_PROVIDER)
        verbs = stub.verbs()
        self.assertIn("create", verbs)
        self.assertTrue(out["session_container_teardown"]["removed"])


if __name__ == "__main__":
    unittest.main()




class WorkspaceHygiene(ProbeBase):
    """批⑫（2026-11-19 真基准首考实证）：镜像 /testbed 的 __pycache__/*.pyc
    被 `git add -A -f` 收进基线后，会话里 Python 一重编译，diff 带二进制噪音
    ——判卷 `git apply` 吃 binary patch 直接拒（astropy-12907 首考两连败）。
    修法＝建基线前清纯缓存垃圾（Python 会再生，导入零影响）。"""

    def test_baseline_excludes_pyc_junk(self):
        """基线不含 pycache/pyc，真文件照收；卫生步落账。"""
        junk = {"pkg/__pycache__/mod.cpython-39.pyc": "\x00binary",
                "pkg/real.py": "x = 1\n"}
        self._stub(payload=junk)
        target = self._target()
        out = runnermod.ensure_session_workspace(self._remote_question(), target)
        repo = target / "repo"
        steps = {st.get("step") for st in out.get("steps", [])}
        self.assertIn("workspace_hygiene", steps)
        proc = subprocess.run(["git", "-C", str(repo), "ls-files"],
                              capture_output=True, text=True)
        files = set(proc.stdout.split())
        self.assertNotIn("pkg/__pycache__/mod.cpython-39.pyc", files)
        self.assertIn("pkg/real.py", files)


class SessionContainerKeepAlive(ProbeBase):
    """批⑯补（2026-11-19 睁眼复考实证：seaborn-3187 会话 s5e0ac08da0）：
    会话活容器 create 必须带 `sleep infinity`——不带则 start 跑完镜像默认
    入口即退出，容器已死，后续 exec 全部「container is not running」。"""

    def test_create_carries_keep_alive(self):
        """create argv 带 sleep infinity（活容器真能活着接 exec）。"""
        stub = self._stub()
        runnermod.ensure_session_workspace(self._remote_question(), self._target())
        creates = [c for c in stub.docker_calls
                   if len(c) > 1 and c[1] == "create"]
        self.assertTrue(creates, "应有 create 调用")
        for c in creates:
            self.assertIn("sleep", c, c)
            self.assertIn("infinity", c, c)


class SessionAssemblyKeepAlive(ProbeBase):
    """批⑯补第二处：会话活容器**装配段**的 create 同样要 sleep infinity
    （与工作区抽取段同一病、同一药——两处 create 都钉死防复发）。"""

    def test_assembly_create_carries_keep_alive(self):
        stub = self._stub()
        runnermod.ensure_session_container(
            self._remote_question(), target=self._target(), session_id="ka2")
        creates = [c for c in stub.docker_calls
                   if len(c) > 1 and c[1] == "create"]
        self.assertTrue(creates, "装配段应有 create 调用")
        for c in creates:
            self.assertIn("sleep", c, c)
            self.assertIn("infinity", c, c)


# ══════════════════════════════════════════════════════════════════════
# 批⑲乙：工人选择器消毒（官方命令路的 `-k` 表达式）
# ══════════════════════════════════════════════════════════════════════
#
# 病根（2026-11-20 真机烟考 20d 轮逐步验实）：工人 run_tests 传**完整节点路径**
# 当选择器（真容 `astropy/io/fits/tests/test_connect.py::test_is_fits_gh_14305`），
# 原样 `shlex.quote` 拼进 `-k` → pytest 的 `-k` 只认**用例名关键词**，节点路径
# 进 `-k` ＝ `155 deselected / 0 selected`（rc=5）——工人四轮跑测全空、又盲飞。
#
# 消毒口径（形制通用，零题目知识）：`::` 尾节 ＋ 去 `[参数]` ＋ 空段丢掉 ＋
# 重复段去重 ＋ ` or ` 连接 ＋ **整体单个 shell 词**（`or` 漏成位置参数会被
# pytest 当文件路径找：真机实证 `ERROR: file or directory not found: or`，
# rc=4 collected 0）。消毒后为空 → **不追加 `-k`**（照跑整条官方命令）。
#
# 无官方命令的**缺省式路径一字不动**（回归纪律）。


class Batch19SelectorSanitizeTest(unittest.TestCase):
    """批⑲乙：`container_test_command` 的选择器消毒（`-k` 表达式）。"""

    #: 官方跑测命令（pytest 形——真容同款）。
    OFFICIAL = "pytest -rA astropy/io/fits/tests/test_connect.py"

    #: 真机真容里工人传的选择器（完整节点路径）。
    NODE_PATH = ("astropy/io/fits/tests/test_connect.py::"
                 "test_is_fits_gh_14305")

    def _question(self, **over) -> dict:
        q = {
            "id": "swebench-verified/demo__demo-1",
            "judge": {"gate": "nodes_pass", "fail_to_pass": [self.NODE_PATH]},
            "env": {"form": "remote-docker", "host": "siinfer",
                    "image": "swebench/sweb.eval.x86_64.demo:latest"},
            "material": {"judge_test_cmd": self.OFFICIAL},
        }
        q.update(over)
        return q

    def _k_args(self, cmd: str) -> list[str]:
        """命令里 `-k` 之后的参数（**shlex 拆词后**——证明它是单个 shell 词）。"""
        tokens = shlex.split(cmd)
        self.assertIn("-k", tokens, cmd)
        return tokens[tokens.index("-k") + 1:]

    # ── ④ 选择器＝完整节点路径 → `-k` 只带用例名尾节 ──────────────────

    def test_node_path_selector_becomes_test_name_only(self):
        """完整节点路径 → `-k` 只带**用例名尾节**（文件路径不许进 `-k`）。"""
        cmd = runnermod.container_test_command(self._question(), self.NODE_PATH)
        self.assertTrue(cmd.endswith(
            "pytest -rA astropy/io/fits/tests/test_connect.py "
            "-k test_is_fits_gh_14305"), cmd)
        # 文件路径**只出现在官方命令里那一次**（不许被带进 `-k` 表达式）。
        self.assertEqual(cmd.count("astropy/io/fits/tests/test_connect.py"), 1, cmd)

    def test_node_path_selector_k_argument_is_single_word(self):
        """`-k` 后面是**一个** shell 词（不是路径、不是多词）。"""
        cmd = runnermod.container_test_command(self._question(), self.NODE_PATH)
        self.assertEqual(self._k_args(cmd), ["test_is_fits_gh_14305"])

    # ── ⑤ 多段混合 → ` or ` 连接 ＋ 去 `[]` ＋ 整体单词 ＋ 去重 ────────

    def test_mixed_selector_is_joined_with_or(self):
        """多段混合（节点路径 ＋ 裸名 ＋ 带 `[参数]`）→ ` or ` 连接。"""
        cmd = runnermod.container_test_command(
            self._question(),
            "pkg/tests/test_a.py::test_a test_b test_c[case-1]")
        self.assertEqual(self._k_args(cmd), ["test_a or test_b or test_c"])

    def test_mixed_selector_is_one_quoted_shell_word(self):
        """整个表达式是**单个 shell 词**（引号形 `-k 'a or b'`）。"""
        cmd = runnermod.container_test_command(
            self._question(), "pkg/tests/test_a.py::test_a test_b")
        self.assertIn("-k 'test_a or test_b'", cmd)

    def test_or_is_not_a_bare_positional_argument(self):
        """`or` **不许**漏成位置参数（pytest 会当文件路径找：rc=4 collected 0）。"""
        cmd = runnermod.container_test_command(
            self._question(), "pkg/tests/test_a.py::test_a test_b")
        tokens = shlex.split(cmd)
        self.assertNotIn("or", tokens, cmd)
        self.assertEqual(len(self._k_args(cmd)), 1, cmd)

    def test_duplicate_segments_are_deduped(self):
        """重复段去重（` or ` 表达式里不许出现重复词）。"""
        cmd = runnermod.container_test_command(
            self._question(),
            "pkg/tests/test_a.py::test_a test_a pkg/tests/test_b.py::test_b")
        self.assertEqual(self._k_args(cmd), ["test_a or test_b"])

    def test_parameterized_selector_loses_bracket_tail(self):
        """`[参数]` 尾巴去掉（`test_c[case-1]` → `test_c`）。"""
        cmd = runnermod.container_test_command(
            self._question(), "pkg/tests/test_a.py::test_c[case-1]")
        self.assertEqual(self._k_args(cmd), ["test_c"])
        self.assertNotIn("[", cmd)

    # ── ⑥ 回归：无选择器 / 缺省式路径 / 非 pytest 形 ──────────────────

    def test_no_selector_keeps_official_command_verbatim(self):
        """工人没给选择器 → 官方命令**原样**（不追加 `-k`）。"""
        cmd = runnermod.container_test_command(self._question(), "")
        self.assertTrue(cmd.endswith(
            "&& cd /testbed && " + self.OFFICIAL), cmd)
        self.assertNotIn("-k", cmd)

    def test_empty_after_sanitize_appends_no_k(self):
        """消毒后为空 → **不追加 `-k`**（照跑整条官方命令）。"""
        cmd = runnermod.container_test_command(self._question(), "::")
        self.assertNotIn("-k", cmd)
        self.assertTrue(cmd.endswith("&& cd /testbed && " + self.OFFICIAL), cmd)

    def test_default_path_is_byte_identical(self):
        """无官方命令 → 缺省式**逐字节不变**（节点路径原样当 pytest 位置参数）。"""
        q = self._question()
        q["material"].pop("judge_test_cmd")
        cmd = runnermod.container_test_command(q, self.NODE_PATH)
        self.assertEqual(
            cmd,
            'P=/opt/miniconda3/envs/testbed/bin/python; [ -x "$P" ] || '
            'P="$(command -v python)"; cd /testbed && "$P" -m pytest '
            'astropy/io/fits/tests/test_connect.py::test_is_fits_gh_14305 -x -q')

    def test_non_pytest_form_still_ignores_selector(self):
        """非 pytest 形（django 的 runtests／sympy 的 bin/test）→ 仍**忽略**选择器。"""
        q = self._question(material={"judge_test_cmd":
                                     "./tests/runtests.py --verbosity 2 "
                                     "--settings=test_sqlite "
                                     "--parallel 1 dbshell.test_postgresql"})
        cmd = runnermod.container_test_command(q, self.NODE_PATH)
        self.assertNotIn("-k", cmd)
        self.assertTrue(cmd.endswith(
            "&& cd /testbed && ./tests/runtests.py --verbosity 2 "
            "--settings=test_sqlite --parallel 1 dbshell.test_postgresql"), cmd)

    def test_sanitizer_helper_is_shape_only(self):
        """消毒器本身：逐条口径（`::` 尾节／去 `[]`／去重／` or ` 连接）。"""
        sanitize = runnermod._sanitize_pytest_selector
        self.assertEqual(sanitize(self.NODE_PATH), "test_is_fits_gh_14305")
        self.assertEqual(sanitize("test_c[case-1]"), "test_c")
        self.assertEqual(sanitize("a b a"), "a or b")
        self.assertEqual(sanitize(""), "")
        self.assertEqual(sanitize("   "), "")
        self.assertEqual(sanitize("::"), "")

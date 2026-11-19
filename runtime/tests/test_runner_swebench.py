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

docker 调用全走 subprocess（同批⑨口径，无 SDK）——本件用**假 docker**
（录出入参 ＋ 按剧本造出抽出来的工作区）离线考；真镜像验证交考场机跑
（官方 astropy 镜像 ~1GB，本机不真拷）。

跑法：cd <repo> && env PYTHONPATH=src python3 -m unittest discover \
      -s tests -p "test_runner_swebench.py" -v
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bench import bank as bankmod          # noqa: E402
from bench import runner as runnermod      # noqa: E402
from bench.swebench import ingest_bank     # noqa: E402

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

    def __init__(self, *, create_fail=False, cp_fail=False, payload=None):
        self.calls: list[list[str]] = []
        self.create_fail = create_fail
        self.cp_fail = cp_fail
        self.payload = dict(payload if payload is not None else FAKE_TESTBED)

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
            self._fake_cp(argv)
            return subprocess.CompletedProcess(argv, 0, "", "")
        if verb == "rm":
            return subprocess.CompletedProcess(argv, 0, "", "")
        return subprocess.CompletedProcess(argv, 0, "", "")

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
        """docker 调用序列完整且有序：create → cp → rm。"""
        stub = self._stub()
        out = runnermod.ensure_session_workspace(self._remote_question(),
                                                 self._target())
        self.assertTrue(out["ok"], out)
        self.assertEqual(stub.verbs(), ["create", "cp", "rm"])

    def test_extract_steps_are_recorded_in_order(self):
        """接线留痕：步骤按 create → cp → rm 记（事后可查）。"""
        self._stub()
        out = runnermod.ensure_session_workspace(self._remote_question(),
                                                 self._target())
        steps = [s["step"] for s in out["steps"]]
        self.assertEqual(steps[:3], ["docker_create", "docker_cp", "docker_rm"])
        self.assertIn("git_init", steps)
        self.assertIn("git_commit", steps)

    def test_extract_does_not_start_the_container(self):
        """只 create（不启动）——抽工作区用不着把容器跑起来。"""
        stub = self._stub()
        runnermod.ensure_session_workspace(self._remote_question(), self._target())
        self.assertNotIn("run", stub.verbs())
        self.assertNotIn("start", stub.verbs())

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

    def test_container_is_removed_after_extract(self):
        """抽完拆容器（不留活容器）。"""
        stub = self._stub()
        runnermod.ensure_session_workspace(self._remote_question(), self._target())
        self.assertEqual(stub.docker_calls[-1][1], "rm")
        self.assertIn("--force", stub.docker_calls[-1])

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
        self.assertEqual(stub.verbs(), ["create", "cp", "rm"])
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
        """同一卷重跑：工作区已在 → 零 docker 调用（不重复抽 GB 级镜像）。"""
        stub = self._stub()
        runnermod.run_real(self.bank, self.remote_qid, provider=ABSENT_PROVIDER)
        first = len(stub.docker_calls)
        self.assertGreater(first, 0)
        stub.calls.clear()
        out = runnermod.run_real(self.bank, self.remote_qid, provider=ABSENT_PROVIDER)
        self.assertEqual(stub.docker_calls, [])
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

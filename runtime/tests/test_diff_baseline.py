"""终局 diff 抽取按**基底 head**抽（批⑭）——考题。

被考的那块：**remote-docker 会话终局 diff 的基线**（判卷容器在题目基底上
`git apply` 工人 diff，基线取错就「patch failed: <文件>:<行>」）。

病根（2026-11-19 真基准烟考实证：astropy-13033、django-10973 两题死于
「补丁打不上」）：工人**中途 commit 过**会话工作区（fix_bug 流程含
git_commit 工牌），终局 diff 若按「当前 HEAD」抽，就只剩最后一次提交后的
增量——判卷容器停在基底，增量打不上。

本件考行为规格（工单列的七条）：

  ① 工人改文件 → 抽 diff：**含改动**（现状回归）；
  ② 工人改文件 → **commit** → 再改 → 抽 diff：diff 含**两次改动全量**
     （相对基线）——**本批主命题**；
  ③ 工人新增文件 → commit → 抽 diff：**新文件进 diff**；
  ④ local-venv 形 diff 抽取**逐字节不变**（回归）；
  ⑤ 基线**不是当前 HEAD**（工人 commit 过时，已提交的那部分也在 diff 里）；
  ⑥ 工作树一字不动、暂存区收尾还原（抽 diff 是只读观测）；
  ⑦ 基线 head 取不到 → **回落老口径并落账**（不猜）。

判卷同款复核：抽出的 diff 真往**基底副本**上 `git apply` 一遍（判卷容器
就是这一步把卷打挂的）——打得上才算数。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


from bench import bank as bankmod          # noqa: E402
from bench import runner as runnermod      # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
ROOT = PATHS.get("engine_runtime")

#: 夹具 provider（剧本演员）——零真模型调用，只验机关。
FIXTURE_PROVIDER = "scripted-writer"

#: 真跑档缺席的模型端口（如实回退用）。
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

    @property
    def docker_calls(self) -> list[list[str]]:
        return [c for c in self.calls if c and c[0] == "docker"]

    def verbs(self) -> list[str]:
        return [c[1] for c in self.docker_calls if len(c) > 1]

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
        self.tmp = Path(tempfile.mkdtemp(prefix="bench-diff-"))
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

    # —— 题库 ——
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

    # —— 夹具 ——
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

    def _workspace(self) -> tuple[Path, str]:
        """备出会话工作区（抽工作区 ＋ 补 git 基线）——回 (repo 路径, 基线 head)。"""
        self._stub()
        target = self._target()
        out = runnermod.ensure_session_workspace(self._remote_question(), target)
        self.assertTrue(out.get("ok"), out)
        repo = target / "repo"
        return repo, str(out.get("head") or "")

    def _session_work(self) -> tuple[Path, str, str]:
        """把会话工作区 clone 成**会话工作区**（引擎同款）——回 (工作区, 基线 head, 会话 base)。

        引擎开档就是这么备会话工作区的：`git clone <源仓> work` ＋ 记下
        HEAD（会话 base_commit）＋ 切分支。工人在这份里干活。
        """
        repo, head = self._workspace()
        work = self.tmp / "session" / "work"
        work.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "clone", "-q", str(repo), str(work)], check=True)
        subprocess.run(["git", "config", "user.name", "sih-agent"],
                       cwd=str(work), check=True)
        subprocess.run(["git", "config", "user.email", "sih@localhost"],
                       cwd=str(work), check=True)
        base = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(work),
                              capture_output=True, text=True, check=True).stdout.strip()
        subprocess.run(["git", "checkout", "-q", "-b", "sih/probe"], cwd=str(work),
                       check=True)
        return work, head, base

    # —— 工人动作 ——
    @staticmethod
    def _commit(work: Path, message: str = "worker commit") -> None:
        subprocess.run(["git", "commit", "-qam", message], cwd=str(work), check=True)

    @staticmethod
    def _head(work: Path) -> str:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(work),
                              capture_output=True, text=True, check=True).stdout.strip()

    @staticmethod
    def _status(work: Path) -> str:
        return subprocess.run(["git", "status", "--porcelain"], cwd=str(work),
                              capture_output=True, text=True, check=True).stdout

    def _apply_on_base(self, patch: str, repo: Path) -> tuple[bool, str]:
        """把补丁打进**基底副本**（判卷容器同款：`git apply` 打进工作树）。

        判卷容器就停在题目基底上——补丁打不上就是「补丁打不上」。这里把判卷
        那一步原样搬过来：打得上才算数。
        """
        with tempfile.TemporaryDirectory(prefix="diff-base-") as td:
            work = Path(td) / "testbed"
            shutil.copytree(repo, work)
            patch_file = Path(td) / "worker.diff"
            patch_file.write_text(patch, encoding="utf-8")
            proc = subprocess.run(
                ["git", "apply", "--whitespace=nowarn", str(patch_file)],
                cwd=str(work), capture_output=True, text=True)
            return proc.returncode == 0, ((proc.stdout or "") + (proc.stderr or ""))

    def _legacy_diff(self, work: Path, base: str) -> str:
        """老口径的**独立复算**（`git add -A -N` ＋ `git diff <base>`）。

        拿来跟新抽法逐字节对账——「工人没 commit 过时逐字节等价」就靠它。
        """
        subprocess.run(["git", "add", "-A", "-N"], cwd=str(work),
                       capture_output=True, text=True)
        proc = subprocess.run(["git", "diff", base], cwd=str(work),
                              capture_output=True, text=True, check=True)
        subprocess.run(["git", "reset", "-q"], cwd=str(work),
                       capture_output=True, text=True)
        return proc.stdout


class DiffBaselineTest(ProbeBase):
    """①②③⑤⑥：remote-docker 形终局 diff 按**基底 head**抽。"""

    def test_worker_edit_shows_up_in_diff(self):
        """① 工人改文件 → 抽 diff：含改动（现状回归）。"""
        work, head, base = self._session_work()
        (work / "pkg" / "mod.py").write_text(
            "def add(a, b):\n    return a + b   # 修好了\n", encoding="utf-8")
        patch, err, info = runnermod._extract_session_patch(
            work, base, form="remote-docker", recorded_head=head)
        self.assertEqual(err, "")
        self.assertIn("pkg/mod.py", patch)
        self.assertIn("+    return a + b", patch)
        self.assertEqual(info["mode"], "baseline_head")

    def test_commit_then_edit_diff_covers_both_changes(self):
        """②【主命题】工人改文件 → **commit** → 再改 → 抽 diff：
        两次改动**全量**在 diff 里（相对基线，不是相对当前 HEAD）。"""
        work, head, base = self._session_work()
        # 第一次改动：改了，**commit 过**（fix_bug 流程含 git_commit 工牌）
        (work / "pkg" / "mod.py").write_text(
            "def add(a, b):\n    return a + b   # 第一次\n", encoding="utf-8")
        self._commit(work, "worker: 第一次改动")
        # 第二次改动：又改了，**没 commit**
        (work / "pkg" / "mod.py").write_text(
            "def add(a, b):\n    return a + b   # 第一次\n    # 第二次改动\n",
            encoding="utf-8")
        patch, err, info = runnermod._extract_session_patch(
            work, base, form="remote-docker", recorded_head=head)
        self.assertEqual(err, "")
        # 已提交的那次改动**也在** diff 里（这正是判卷容器打不上的病根）
        self.assertIn("+    return a + b   # 第一次", patch)
        self.assertIn("+    # 第二次改动", patch)
        self.assertEqual(info["head"], head)
        # 基线不是当前 HEAD（HEAD 已经被工人推前了）
        self.assertNotEqual(self._head(work), head)

    def test_committed_change_applies_on_base_tree(self):
        """② 附核：抽出的 diff 真往**基底副本**上 `git apply` 一遍（判卷同款）——
        打得上，且两次改动都在。"""
        work, head, base = self._session_work()
        repo = self._target() / "repo"
        (work / "pkg" / "mod.py").write_text(
            "def add(a, b):\n    return a + b   # 第一次\n", encoding="utf-8")
        self._commit(work, "worker: 第一次改动")
        (work / "pkg" / "mod.py").write_text(
            "def add(a, b):\n    return a + b   # 第一次\n    # 第二次改动\n",
            encoding="utf-8")
        patch, err, _info = runnermod._extract_session_patch(
            work, base, form="remote-docker", recorded_head=head)
        self.assertEqual(err, "")
        ok, detail = self._apply_on_base(patch, repo)
        self.assertTrue(ok, detail)

    def test_new_file_committed_enters_diff(self):
        """③ 工人新增文件 → commit → 抽 diff：新文件进 diff。"""
        work, head, base = self._session_work()
        (work / "pkg" / "helper.py").write_text("def helper():\n    return 42\n",
                                                encoding="utf-8")
        subprocess.run(["git", "add", "-A"], cwd=str(work), check=True)
        self._commit(work, "worker: 新增文件")
        patch, err, _info = runnermod._extract_session_patch(
            work, base, form="remote-docker", recorded_head=head)
        self.assertEqual(err, "")
        self.assertIn("pkg/helper.py", patch)
        self.assertIn("new file mode", patch)
        self.assertIn("+def helper():", patch)

    def test_new_file_committed_applies_on_base_tree(self):
        """③ 附核：新文件进 diff 后，补丁在基底副本上打得上（判卷同款）。"""
        work, head, base = self._session_work()
        repo = self._target() / "repo"
        (work / "pkg" / "helper.py").write_text("def helper():\n    return 42\n",
                                                encoding="utf-8")
        subprocess.run(["git", "add", "-A"], cwd=str(work), check=True)
        self._commit(work, "worker: 新增文件")
        patch, err, _info = runnermod._extract_session_patch(
            work, base, form="remote-docker", recorded_head=head)
        self.assertEqual(err, "")
        ok, detail = self._apply_on_base(patch, repo)
        self.assertTrue(ok, detail)

    def test_baseline_is_not_current_head(self):
        """⑤ 基线＝**基底 head**，不是当前 HEAD（工人 commit 过的铁证）。"""
        work, head, base = self._session_work()
        (work / "pkg" / "mod.py").write_text("x = 1\n", encoding="utf-8")
        self._commit(work, "worker: 推前了")
        moved = self._head(work)
        self.assertNotEqual(moved, head)
        patch, err, info = runnermod._extract_session_patch(
            work, base, form="remote-docker", recorded_head=head)
        self.assertEqual(err, "")
        self.assertEqual(info["head"], head)          # 基线＝基底 head
        self.assertNotEqual(info["head"], moved)      # 不是当前 HEAD
        self.assertIn("+x = 1", patch)                 # 已提交的改动也在

    def test_full_diff_even_when_session_base_commit_is_empty(self):
        """【病根对照】会话 base_commit 空 → 老口径退成 `git diff HEAD`，只剩
        最后一次提交后的**增量**（判卷容器停在基底就打不上）；新口径按**基底
        head** 抽，**全量**在。"""
        work, head, base = self._session_work()
        (work / "pkg" / "mod.py").write_text(
            "def add(a, b):\n    return a + b   # 第一次\n", encoding="utf-8")
        self._commit(work, "worker: 第一次改动")
        (work / "pkg" / "mod.py").write_text(
            "def add(a, b):\n    return a + b   # 第一次\n    # 第二次改动\n",
            encoding="utf-8")
        # 老口径（base_commit 空）：`git diff HEAD`＝只剩增量——病根长这样
        # （已提交的那部分**不在补丁里**，只剩上下文行）。
        legacy, legacy_err = runnermod._session_patch(work, "")
        self.assertEqual(legacy_err, "")
        self.assertNotIn("+    return a + b   # 第一次", legacy)
        self.assertIn("+    # 第二次改动", legacy)
        # 新口径：基线＝记录的基底 head → 全量。
        patch, err, info = runnermod._extract_session_patch(
            work, "", form="remote-docker", recorded_head=head)
        self.assertEqual(err, "")
        self.assertIn("+    return a + b   # 第一次", patch)
        self.assertIn("+    # 第二次改动", patch)
        self.assertEqual(info["head"], head)
        self.assertEqual(info["mode"], "baseline_head")

    def test_baseline_resolved_from_first_commit_when_head_unrecorded(self):
        """没记下基底 head（幂等分支的老会话）→ 退到**等价的抽取时首提交**。"""
        work, head, base = self._session_work()
        (work / "pkg" / "mod.py").write_text("k = 7\n", encoding="utf-8")
        self._commit(work, "worker: 推前了")
        patch, err, info = runnermod._extract_session_patch(
            work, "", form="remote-docker", recorded_head="")
        self.assertEqual(err, "")
        self.assertEqual(info["mode"], "baseline_head")
        self.assertEqual(info["head"], head)      # 首提交＝基线
        self.assertIn("+k = 7", patch)            # 已提交的那部分也在
        self.assertIn("首提交", info["why"])

    def test_extraction_leaves_worktree_and_index_untouched(self):
        """⑥ 抽 diff 是只读观测：工作树一字不动、暂存区收尾还原。"""
        work, head, base = self._session_work()
        (work / "pkg" / "mod.py").write_text("y = 2\n", encoding="utf-8")
        (work / "pkg" / "staged.py").write_text("z = 3\n", encoding="utf-8")
        subprocess.run(["git", "add", "pkg/staged.py"], cwd=str(work), check=True)
        before_status = self._status(work)
        before_mod = (work / "pkg" / "mod.py").read_text(encoding="utf-8")
        before_staged = (work / "pkg" / "staged.py").read_text(encoding="utf-8")
        runnermod._extract_session_patch(work, base, form="remote-docker",
                                         recorded_head=head)
        self.assertEqual(self._status(work), before_status)
        self.assertEqual((work / "pkg" / "mod.py").read_text(encoding="utf-8"),
                         before_mod)
        self.assertEqual((work / "pkg" / "staged.py").read_text(encoding="utf-8"),
                         before_staged)

    def test_no_commit_case_is_byte_identical_to_legacy(self):
        """工人**没 commit 过**时：新抽法与老口径**逐字节一致**（现状不变）。"""
        work, head, base = self._session_work()
        (work / "pkg" / "mod.py").write_text("w = 4\n", encoding="utf-8")
        (work / "pkg" / "brand_new.py").write_text("v = 5\n", encoding="utf-8")
        patch, err, _info = runnermod._extract_session_patch(
            work, base, form="remote-docker", recorded_head=head)
        self.assertEqual(err, "")
        legacy = self._legacy_diff(work, base)
        self.assertEqual(patch, legacy)


class LocalVenvByteIdenticalTest(ProbeBase):
    """④ 回归：local-venv 形 diff 抽取**逐字节不变**。"""

    def _local_work(self) -> tuple[Path, str]:
        """本地形的会话工作区（源仓＝本地靶场；老口径那一支）。"""
        repo = runnermod.range_dir(self.local_qid) / "repo"
        (repo / "pkg").mkdir(parents=True, exist_ok=True)
        (repo / "pkg" / "mod.py").write_text("def add(a, b):\n    return a - b\n",
                                             encoding="utf-8")
        subprocess.run(["git", "init", "-q"], cwd=str(repo), check=True)
        subprocess.run(["git", "config", "user.name", "bench"], cwd=str(repo),
                       check=True)
        subprocess.run(["git", "config", "user.email", "bench@localhost"],
                       cwd=str(repo), check=True)
        subprocess.run(["git", "add", "-A"], cwd=str(repo), check=True)
        subprocess.run(["git", "commit", "-qm", "base"], cwd=str(repo), check=True)
        base = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(repo),
                              capture_output=True, text=True,
                              check=True).stdout.strip()
        work = self.tmp / "local" / "work"
        work.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "clone", "-q", str(repo), str(work)], check=True)
        subprocess.run(["git", "config", "user.name", "sih-agent"], cwd=str(work),
                       check=True)
        subprocess.run(["git", "config", "user.email", "sih@localhost"],
                       cwd=str(work), check=True)
        return work, base

    def test_local_venv_extraction_is_byte_identical(self):
        """local-venv 形：抽出来的 diff 与**老口径复算**逐字节一致。"""
        work, base = self._local_work()
        (work / "pkg" / "mod.py").write_text("def add(a, b):\n    return a + b\n",
                                             encoding="utf-8")
        patch, err, info = runnermod._extract_session_patch(
            work, base, form="local-venv")
        self.assertEqual(err, "")
        self.assertEqual(patch, self._legacy_diff(work, base))
        self.assertEqual(info["mode"], "legacy")

    def test_local_venv_path_does_not_use_the_new_extractor(self):
        """local-venv 形**不碰**新抽法（老函数一行没动——逐字节不变的前提）。"""
        work, base = self._local_work()
        (work / "pkg" / "mod.py").write_text("def add(a, b):\n    return a + b\n",
                                             encoding="utf-8")
        with mock.patch.object(runnermod, "_session_patch_from_baseline",
                               side_effect=AssertionError("老形不许走新抽法")):
            patch, err, _info = runnermod._extract_session_patch(
                work, base, form="local-venv")
        self.assertEqual(err, "")
        self.assertIn("pkg/mod.py", patch)

    def test_legacy_function_signature_unchanged(self):
        """老抽法 `_session_patch(work, base)` 仍回两元组（老调用方不受影响）。"""
        work, base = self._local_work()
        (work / "pkg" / "mod.py").write_text("def add(a, b):\n    return a + b\n",
                                             encoding="utf-8")
        out = runnermod._session_patch(work, base)
        self.assertIsInstance(out, tuple)
        self.assertEqual(len(out), 2)
        patch, err = out
        self.assertEqual(err, "")
        self.assertIn("pkg/mod.py", patch)


class BaselineFallbackTest(ProbeBase):
    """⑦ 基线 head 取不到 → 回落老口径并落账（不猜）。"""

    def test_fallback_when_baseline_head_unavailable(self):
        """取不到基线 → 产出**与老口径一致**，且留痕点名回落原因。"""
        work, head, base = self._session_work()
        (work / "pkg" / "mod.py").write_text("q = 9\n", encoding="utf-8")
        legacy = self._legacy_diff(work, base)
        with mock.patch.object(runnermod, "_resolve_baseline_head",
                               return_value=("", "测试：取不到基底 head")):
            patch, err, info = runnermod._extract_session_patch(
                work, base, form="remote-docker", recorded_head=head)
        self.assertEqual(err, "")
        self.assertEqual(patch, legacy)              # 回落＝现状行为
        self.assertEqual(info["mode"], "fallback")   # 落账
        self.assertIn("取不到基底 head", info["why"])

    def test_run_receipt_records_the_baseline(self):
        """回执里带着**基线口径留痕**（基线＝基底 head，不是当前 HEAD）。"""
        self._stub()
        out = runnermod.run_real(self.bank, self.remote_qid,
                                 provider=FIXTURE_PROVIDER)
        self.assertEqual(out["status"], "completed")
        self.assertIn("diff_baseline", out)
        self.assertEqual(out["diff_baseline"]["mode"], "baseline_head")
        self.assertTrue(out["diff_baseline"]["head"])

    def test_run_receipt_records_the_fallback(self):
        """基线取不到 → 回落老口径，**回执与理由都点名**（落账，不猜）。"""
        self._stub()
        with mock.patch.object(runnermod, "_resolve_baseline_head",
                               return_value=("", "测试：取不到基底 head")):
            out = runnermod.run_real(self.bank, self.remote_qid,
                                     provider=FIXTURE_PROVIDER)
        self.assertEqual(out["diff_baseline"]["mode"], "fallback")
        self.assertIn("取不到基底 head", out["diff_baseline"]["why"])
        self.assertIn("diff 基线回落", out["reason"])

    def test_absent_model_run_has_no_baseline_receipt(self):
        """模型缺席那一局没走到抽 diff——回执里**不该**凭空多出基线留痕。"""
        self._stub()
        out = runnermod.run_real(self.bank, self.remote_qid,
                                 provider=ABSENT_PROVIDER)
        self.assertEqual(out["status"], "model_absent")
        self.assertNotIn("diff_baseline", out)

    def test_workspace_records_baseline_head_on_both_branches(self):
        """抽出来的与**幂等跳过**的，两条分支都报基线 head（抽 diff 的起点）。"""
        repo, head = self._workspace()
        self.assertTrue(head, "抽工作区那支要报基线 head")
        out = runnermod.ensure_session_workspace(self._remote_question(),
                                                 self._target())
        self.assertEqual(out["status"], "skipped")
        self.assertTrue(out.get("head"), "幂等那支也要报基线 head")
        self.assertEqual(out["head"], head)


if __name__ == "__main__":
    unittest.main()

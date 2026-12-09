"""判卷副本保留 symlink——考卷（先红后绿）。

Bug（swe-lite 全量首分跑批实证）：`_copy_repo` 的 shutil.copytree 没带
symlinks=True → Python 默认把 symlink 解引用成普通文件 → pylint 仓测试树的
symlink 夹具（tests/functional/s/symlink/_binding/__init__.py 等，git 里记为
symlink 类型）复制后成 typechange → `git status --porcelain` 报 ` T` →
判卷副本干净门 fail-closed 拒判——pylint 三题（6506/7993/7114）全部误拒
「rejected：判卷副本污染：副本工作树不干净」。

selfcheck 为何没抓住（真根因，机械复现坐实）：`selfcheck_one` 三臂直调
`judgemod.judge`，**不走判卷路径的副本干净门**（`_judge_model_patch` 里
`_git_porcelain(work)` 那道）；symlink 解引用只脏 git 元数据（typechange）、
不脏内容（解引用后的文件与目标逐字节一致），判据照跑全绿 → 自验绿而判卷拒。
不是「rejected 被吞」——selfcheck 根本不产 rejected 态；是「判卷装了门、
selfcheck 没装同款门」。修法：selfcheck 与判卷同口径——副本脏即 fail-closed
（verdict=fail、reason 点名「判卷副本污染」），不再吞。

考题三组：
  ① symlink 夹具假仓：`_copy_repo` 复制 → 副本 porcelain 空且 symlink 仍是
     symlink（`os.path.islink`）；
  ② 真靶场复现：pylint-7114 仓（generated/ 只读；缺场跳过，不因靶场不在场
     而不稳）→ 副本 porcelain 空；
  ③ selfcheck 口径：注入解引用污染 → selfcheck 必 fail 且点名「判卷副本污染」
     （不得吞）；symlink 夹具仓真跑 selfcheck 三向 → 金标→pass／无补丁→fail／
     错补丁→fail，三臂判据态 ∈ {pass, fail}（不得是 rejected——那是判卷路径的
     拒判态，自验面复现它＝又开了新洞）。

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


from bench import runner as runnermod          # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

#: pylint-7114 真靶场（只在场才考；缺场跳过——真靶场是生成物，不进考卷硬依赖）。
PYLINT_7114_REPO = (REPO / "generated" / "bench" / "ranges"
                    / "swe-lite__pylint-dev__pylint-7114" / "repo")


def _run_git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(cwd), *args], check=True,
                   capture_output=True, text=True)


def _symlink_repo(root: Path) -> Path:
    """symlink 夹具假仓：普通文件＋指向它的 symlink，一并提交进 git。"""
    root.mkdir(parents=True, exist_ok=True)
    _run_git(root, "init", "-q")
    (root / "README.md").write_text("probe\n", encoding="utf-8")
    pkg = root / "pkg"
    pkg.mkdir()
    (pkg / "target.py").write_text("VALUE = 1\n", encoding="utf-8")
    os.symlink("target.py", pkg / "link.py")    # git 记为 symlink（mode 120000）
    _run_git(root, "add", "-A")
    _run_git(root, "-c", "user.email=bench@example.com", "-c", "user.name=bench",
             "commit", "-q", "-m", "symlink fixture")
    return root


def _dereferencing_copy(repo: Path, dest: Path) -> None:
    """旧版 `_copy_repo` 原样（无 symlinks=True）——解引用污染注入器（考题夹具）。"""
    shutil.copytree(repo, dest, ignore=shutil.ignore_patterns(
        "__pycache__", ".pytest_cache", "*.pyc"))


# ══════════════════════════════════════════════════════════════════════
# ① copytree 不得解引用 symlink
# ══════════════════════════════════════════════════════════════════════

class CopyRepoKeepsSymlink(unittest.TestCase):
    """① 副本必须 git 干净（无 typechange）且 symlink 夹具原样保留。"""

    def test_copy_leaves_porcelain_empty_and_symlink_intact(self):
        with tempfile.TemporaryDirectory() as td:
            src = _symlink_repo(Path(td) / "src")
            # 夹具自证：源仓本身干净、link.py 真是 symlink
            self.assertEqual(runnermod._git_porcelain(src), "")
            self.assertTrue((src / "pkg" / "link.py").is_symlink())

            work = Path(td) / "judge"
            runnermod._copy_repo(src, work)
            self.assertEqual(runnermod._git_porcelain(work), "",
                             "副本工作树必须干净（` T`＝symlink 被解引用成 typechange）")
            link = work / "pkg" / "link.py"
            self.assertTrue(link.is_symlink(), "symlink 夹具被解引用成普通文件")
            self.assertTrue(link.is_file(), "symlink 指向的目标要在（悬空不算过）")


# ══════════════════════════════════════════════════════════════════════
# ② 真靶场复现（pylint 测试树带 symlink 夹具）
# ══════════════════════════════════════════════════════════════════════

class CopyPylintRangeStaysClean(unittest.TestCase):
    """② pylint-7114 仓复制后 porcelain 必须空——判卷不会再因 typechange 拒判。"""

    def test_pylint_7114_copy_is_clean(self):
        if not PYLINT_7114_REPO.is_dir():
            self.skipTest("pylint-7114 靶场不在场（先跑 `sih bench prepare`）：跳过")
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "judge"
            runnermod._copy_repo(PYLINT_7114_REPO, work)
            self.assertEqual(
                runnermod._git_porcelain(work), "",
                "副本工作树必须干净（` T`＝symlink 被解引用成 typechange，"
                "判卷会拒：rejected 判卷副本污染）")


# ══════════════════════════════════════════════════════════════════════
# ③ selfcheck 口径——与判卷同款副本干净门，污染必点名、不得吞
# ══════════════════════════════════════════════════════════════════════

BUGGY_CALC = "def add(a, b):\n    return a - b   # BUG：这里应该是加法\n"
FIXED_CALC = "def add(a, b):\n    return a + b\n"
TEST_CALC = (
    "import unittest\n\nfrom calc import add\n\n\n"
    "class TestAdd(unittest.TestCase):\n"
    "    def test_add(self):\n"
    "        self.assertEqual(add(2, 3), 5)\n\n\n"
    "if __name__ == '__main__':\n    unittest.main()\n")


class _ProbeQuestion:
    """selfcheck_one 会问到的最小题目面（env／material／judge 三段）。"""

    id = "probe/symlink"

    def __init__(self) -> None:
        self.env = {"form": "local-venv"}
        self.material = {"gold_dir": "gold/symlink-probe"}
        self.judge = {"gate": "nodes_pass",
                      "fail_to_pass": ["test_calc.py::TestAdd::test_add"]}
        self.task_text = "探针题面"
        self.category = "bugfix_nodes"


class _ProbeBank:
    """假题库：只会答那一道探针题。"""

    def question(self, qid: str) -> _ProbeQuestion:
        if qid != _ProbeQuestion.id:
            raise KeyError(qid)
        return _ProbeQuestion()


def _selfcheck_fixture(tmp: Path) -> dict:
    """搭 selfcheck 假靶场：带 bug＋单测＋symlink 夹具的 git 仓＋金标目录。

    返回 {"root": SIH_BENCH_ROOT, "material": BENCH_DIR}（两个口都要指到临时面）。
    """
    src = _symlink_repo(tmp / "seed")           # symlink 夹具（提交在案）
    (src / "calc.py").write_text(BUGGY_CALC, encoding="utf-8")
    (src / "test_calc.py").write_text(TEST_CALC, encoding="utf-8")
    _run_git(src, "add", "-A")
    _run_git(src, "-c", "user.email=bench@example.com", "-c", "user.name=bench",
             "commit", "-q", "-m", "bug + test")
    repo = tmp / "root" / "ranges" / "probe__symlink" / "repo"
    shutil.copytree(src, repo, symlinks=True)   # 靶场自身保持 symlink（干净源）
    gold = tmp / "material" / "gold" / "symlink-probe"
    gold.mkdir(parents=True)
    (gold / "calc.py").write_text(FIXED_CALC, encoding="utf-8")
    return {"root": tmp / "root", "material": tmp / "material"}


class SelfcheckHonorsCopyCleanlinessGate(unittest.TestCase):
    """③ selfcheck 与判卷同口径：副本脏 → 必 fail 且点名，不得吞。"""

    def test_dirty_copy_fails_closed_with_reason(self):
        """注入解引用污染（旧版 copytree）→ selfcheck verdict=fail、reason 点名。

        判卷路径遇此污染会拒判（rejected）；自验不得比判卷宽松——同款污染
        在自验面必须显式红（fail＋点名），而不是判据照跑全绿吞掉。
        """
        with tempfile.TemporaryDirectory() as td:
            fx = _selfcheck_fixture(Path(td))
            with mock.patch.dict(os.environ,
                                 {"SIH_BENCH_ROOT": str(fx["root"])}), \
                 mock.patch.object(runnermod, "BENCH_DIR", fx["material"]), \
                 mock.patch.object(runnermod, "_copy_repo",
                                   side_effect=_dereferencing_copy):
                out = runnermod.selfcheck_one(_ProbeBank(), _ProbeQuestion.id)
        self.assertEqual(out["verdict"], "fail", out)
        self.assertIn("判卷副本污染", str(out.get("reason")), out)

    def test_symlink_fixture_repo_selfcheck_three_way(self):
        """symlink 夹具仓三向自验：金标→pass／无补丁→fail／错补丁→fail。

        三臂判据态只许 pass/fail——不得是 rejected（那是判卷路径的拒判态，
        自验面复现它＝副本脏被当成了题没做对）。
        """
        with tempfile.TemporaryDirectory() as td:
            fx = _selfcheck_fixture(Path(td))
            with mock.patch.dict(os.environ,
                                 {"SIH_BENCH_ROOT": str(fx["root"])}), \
                 mock.patch.object(runnermod, "BENCH_DIR", fx["material"]):
                out = runnermod.selfcheck_one(_ProbeBank(), _ProbeQuestion.id)
        self.assertEqual(out["verdict"], "pass", out)
        self.assertTrue(out["gold_pass"], out)
        self.assertTrue(out["nopatch_fail"], out)
        self.assertTrue(out["wrongpatch_fail"], out)
        self.assertEqual(out["gold"]["verdict"], "pass", out)
        self.assertEqual(out["nopatch"]["verdict"], "fail", out)
        self.assertEqual(out["wrong"]["verdict"], "fail", out)
        for arm in ("gold", "nopatch", "wrong"):
            self.assertIn(out[arm]["verdict"], ("pass", "fail"),
                          f"{arm} 臂判据态越闭集（不得是 rejected）：{out[arm]}")


if __name__ == "__main__":
    unittest.main()

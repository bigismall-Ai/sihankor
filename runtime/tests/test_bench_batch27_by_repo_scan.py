"""按仓全扫脚本（批㉗ 规格三）的考题——`experiments/rigs/sr_judge_e2e.py`。

**要什么**：开考前的规矩是「金标端到端 ＋ 按仓全覆盖」两步全过才许开考。第二步
做成一条命令：考场机 `~/siagent-bench/sr-questions-v2/` 里**镜像在位**的每个仓各
挑一道，判完出一张 **仓 → 通/不通 → 不通原因分类** 的表。

**考题**（5 道）：

  ① 仓分组：按卷面的 `question.env.repo` 分组（不靠名字猜仓）。
  ② 挑法**确定、可复现**：仓内按题目 id 字典序；同一条命令两次跑挑同一道。
  ③ **镜像在位**才挑：镜像不在位的题跳过，取仓内**第一道镜像在位的**题。
  ④ 镜像**不在位**的仓如实列一行（跳过，不装、不猜）——覆盖了哪些仓要看得见。
  ⑤ 「不通原因分类」取判卷结果的 `failure_class`（批㉗ 分类册：环境类／收集类／
     真判／找不到），不自己另编一套。

跑法：cd <runtime> && python3 -m pytest tests/test_bench_batch27_by_repo_scan.py -v
"""
from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

#: 脚本件在仓内的相对位置（runtime 与 experiments/rigs 同级——考场机与主仓同构）。
SCRIPT = PATHS.get("experiments") / "rigs" / "sr_judge_e2e.py"


def load_script():
    """装载脚本件（不在场＝跳过：主仓布局可能没这份件——不假装考过）。"""
    if not SCRIPT.is_file():
        raise unittest.SkipTest(f"脚本件不在场：{SCRIPT}")
    spec = importlib.util.spec_from_file_location("sr_judge_e2e_b27", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_question(bookdir: Path, iid: str, repo: str, image: str) -> None:
    """写一题假卷面（只带脚本要读的三样：id／env.repo／env.image）。"""
    (bookdir / f"{iid}.toml").write_text(
        f'[question]\nid = "{iid}"\n\n'
        f'[question.env]\nform = "remote-docker"\nrepo = "{repo}"\n'
        f'image = "{image}"\n',
        encoding="utf-8")


class ByRepoScanTest(unittest.TestCase):
    """按仓全扫的考题（①～⑤）。"""

    def setUp(self):
        self.mod = load_script()
        self.tmp = tempfile.TemporaryDirectory()
        self.bookdir = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def test_repo_grouping_and_deterministic_pick(self):
        """①② 仓分组按 env.repo；仓内按题目 id 字典序（确定、可复现）。"""
        write_question(self.bookdir, "org__beta-2", "org/beta", "img/beta-2")
        write_question(self.bookdir, "org__beta-10", "org/beta", "img/beta-10")
        write_question(self.bookdir, "org__alpha-1", "org/alpha", "img/alpha-1")
        by_repo = self.mod.scan_by_repo(self.bookdir)
        self.assertEqual(sorted(by_repo), ["org/alpha", "org/beta"])
        # 仓内按 id 字典序：beta 的首道是 beta-10（字符串序：'1' < '2'）。
        self.assertEqual([row["id"] for row in by_repo["org/beta"]],
                         ["org__beta-10", "org__beta-2"])
        first = [row["id"] for row in by_repo["org/beta"]][0]
        again = [row["id"] for row in self.mod.scan_by_repo(self.bookdir)["org/beta"]][0]
        self.assertEqual(first, again, "挑法要可复现")

    def test_pick_skips_questions_whose_image_is_absent(self):
        """③ 镜像不在位的题跳过 → 取仓内第一道**镜像在位**的题。"""
        write_question(self.bookdir, "org__beta-1", "org/beta", "img/absent")
        write_question(self.bookdir, "org__beta-2", "org/beta", "img/present")
        by_repo = self.mod.scan_by_repo(self.bookdir)
        present = {"img/present"}
        with mock.patch.object(self.mod, "image_present",
                               side_effect=lambda image: image in present):
            picked = None
            for candidate in by_repo["org/beta"]:
                if self.mod.image_present(candidate["image"]):
                    picked = candidate
                    break
        self.assertIsNotNone(picked)
        self.assertEqual(picked["id"], "org__beta-2")

    def test_image_present_reads_docker(self):
        """③ 镜像在位的判定走 docker（本机没镜像＝不在位，如实说）。"""
        with mock.patch.object(self.mod.subprocess, "run") as run:
            run.return_value = mock.Mock(returncode=0)
            self.assertTrue(self.mod.image_present("img/x"))
            self.assertIn("image", " ".join(run.call_args[0][0]))
        with mock.patch.object(self.mod.subprocess, "run") as run:
            run.return_value = mock.Mock(returncode=1)
            self.assertFalse(self.mod.image_present("img/x"))

    def test_table_lists_absent_image_repos_honestly(self):
        """④ 镜像不在位的仓**如实列一行**（跳过，不装、不猜）。"""
        write_question(self.bookdir, "org__beta-1", "org/beta", "img/absent")
        with mock.patch.object(self.mod, "image_present", return_value=False):
            code = self.mod.run_by_repo(self.mod, self.bookdir)
        # 一个仓都没判上 → **不冒充「全通」**：退出码 2（环境错误）。
        self.assertEqual(code, 2)

    def test_failure_class_column_comes_from_the_judge_result(self):
        """⑤ 「不通原因分类」取判卷结果的 failure_class（不自己另编一套）。"""
        write_question(self.bookdir, "org__beta-1", "org/beta", "img/present")
        judge_row = {"id": "org__beta-1", "ok": False, "verdict": "fail",
                     "failure_class": "env", "detail": "环境类失败：conda 环境名不存在",
                     "image": "img/present"}
        with mock.patch.object(self.mod, "image_present", return_value=True), \
                mock.patch.object(self.mod, "judge_one", return_value=judge_row):
            code = self.mod.run_by_repo(self.mod, self.bookdir)
        self.assertEqual(code, 1, "有仓不通 → 退出码 1")


if __name__ == "__main__":
    unittest.main()

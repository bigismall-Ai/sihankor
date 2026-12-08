"""P-200 考题——续局继承补丁＋到点收卷不收空卷（smoke12 1427 实锤批）。

病根（smoke12 真工件只读取证）：**补丁基准错位**——跑批层把上局补丁
`git apply` 进靶场仓并 commit（`bench 打回累积`），续局会话从**累积后基底**
clone ⇒ 相对会话基底抽增量必然为空；而 remote-docker 形判卷容器停在**原始
基底**（判卷停靠点）⇒ 要的是「相对停靠点」的补丁。

本考题全走生产路径（真 git 仓＋真 `bench.runner` 函数面＋真 `Artifacts`
工件库）——不 mock 掉被测行为本身。

五题：
  ① 基准归位：停靠点＝累积链起点；相对停靠点抽＝真补丁（续局继承在场）；
  ② 到点收 best：best 快照（base-relative 可重放）⇒ 收 best 不收空卷，
     读数写明来源＝best；
  ③ 双空诚实：工作区与 best 皆空 ⇒ 空卷 fail（1252 型语义不动）；
  ④ 不可重放不冒充：base_kind≠base-relative 的 best 不得顶替工作区；
  ⑤ 旧臂回归：相对**会话基底**抽的老口径逐字节不变（无累积链时同字节）。
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
for p in (str(REPO / "py"), str(REPO / "runtime")):
    if p not in sys.path:
        sys.path.insert(0, p)

from bench import runner as R                          # noqa: E402
# 待开口：bench 的函数级读面（runner／bank／judge／semantic_gate／local_bridges 等）
# 无命令口——CLI 注册表「bench」行只有 list／prepare／selfcheck／gate／run／
# scorecard／report 七口（题库与跑批级），给不出模块级函数；待设备开口
# 「可指定模块与夹具的分命令口」。
from sihruntime.artifacts import Artifacts             # noqa: E402


def _git(repo: Path, *args: str) -> str:
    """跑一条 git 命令（真仓——考题不用 mock 的就是它）。"""
    proc = subprocess.run(["git", "-C", str(repo), *args],
                          capture_output=True, text=True, check=False)
    return (proc.stdout or "").strip()


class _Q:
    """题面最小桩（只给 env/judge 两面——`_judge_model_patch` 读这两面）。"""

    def __init__(self, form: str = "remote-docker", gate: str = "nodes_pass"):
        self.env = {"form": form}
        self.judge = {"gate": gate}


class _Session:
    """会话桩（只给 artifacts 一面——收 best 读工件库）。"""

    def __init__(self, store: Artifacts):
        self.artifacts = store


class TestP200ResumePatchCarry(unittest.TestCase):
    """P-200 五题（真仓＋真生产函数面）。"""

    def setUp(self) -> None:
        self.td = tempfile.TemporaryDirectory(prefix="p200-")
        self.root = Path(self.td.name)
        self.repo = self.root / "repo"
        self.repo.mkdir(parents=True)
        _git(self.repo, "init", "-q")
        _git(self.repo, "config", "user.email", "t@t")
        _git(self.repo, "config", "user.name", "t")
        (self.repo / "a.py").write_text("x = 1\n", encoding="utf-8")
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-qm", "base (extracted from image)")
        self.base = _git(self.repo, "rev-parse", "HEAD")
        # 打回累积：上局补丁被提交进靶场仓（smoke12 实锤的 9cc2338）。
        (self.repo / "a.py").write_text("x = 2\n", encoding="utf-8")
        _git(self.repo, "commit", "-qam", "bench 打回累积（attempt 1）")
        self.accum = _git(self.repo, "rev-parse", "HEAD")

    def tearDown(self) -> None:
        self.td.cleanup()

    def _clone(self) -> Path:
        """续局会话工作区＝从**累积后**靶场仓 clone（Engine.create 同款）。"""
        work = self.root / "work"
        subprocess.run(["git", "clone", "-q", str(self.repo), str(work)],
                       capture_output=True, text=True, check=False)
        _git(work, "config", "user.email", "t@t")
        _git(work, "config", "user.name", "t")
        return work

    # ── ① 基准归位（续局继承在场）────────────────────────────────────
    def test_dock_base_is_accum_chain_root(self):
        """停靠点＝最早那枚「bench 打回累积」的父提交（累积链起点）。"""
        self.assertEqual(R.judge_dock_base(self.repo), self.base)

    def test_resume_extracts_against_dock_base(self):
        """续局：会话基底＝含补丁的累积提交 ⇒ 相对会话基底抽＝空增量；
        相对**判卷停靠点**抽＝真补丁（首局补丁跨局继承在场）。"""
        work = self._clone()
        self.assertEqual(_git(work, "rev-parse", "HEAD"), self.accum)
        empty, _err = R._session_patch(work, self.accum)
        self.assertEqual(empty.strip(), "",
                         "前提：相对含补丁的会话基底抽＝空增量（1427 实锤）")
        patch, err = R._session_patch(work, R.judge_dock_base(self.repo))
        self.assertEqual(err, "")
        self.assertIn("x = 2", patch,
                      "相对停靠点抽＝首局补丁（续局继承在场）")

    def test_extract_session_patch_dock_base_mode(self):
        """remote-docker 形：走基底 head 口径（留痕 mode＝baseline_head）。"""
        work = self._clone()
        patch, err, info = R._extract_session_patch(
            work, R.judge_dock_base(self.repo), form="remote-docker")
        self.assertEqual(err, "")
        self.assertEqual(info.get("mode"), "baseline_head")
        self.assertIn("x = 2", patch)

    # ── ② 到点收 best（读数写明来源）──────────────────────────────
    def test_forced_submit_collects_best_and_marks_source(self):
        """工作区空＋best 快照有货（base-relative 可重放）⇒ 收 best 判卷，
        不出空卷；读数写明来源＝best。"""
        store = Artifacts(self.root / "artifacts")
        diff = ("diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n"
                "@@ -1 +1 @@\n-x = 1\n+x = 2\n")
        ref = store.put({"kind": "conv_best_snapshot", "diff": diff,
                         "base_kind": "base-relative", "base": self.base})
        session = _Session(store)
        got, got_err, used = R.apply_best_snapshot("", "", session, ref)
        self.assertEqual(got_err, "")
        self.assertEqual(got, diff)
        self.assertEqual(used, ref, "读数写明收的是 best（工件 ref）")

    # ── ③ 双空诚实（1252 型语义不动）─────────────────────────────
    def test_double_empty_stays_honest_empty_fail(self):
        """工作区与 best 皆空 ⇒ 空卷 fail（不许编造补丁）。"""
        verdict, reason, _judged, _kind = R._judge_model_patch(
            _Q(), self.root, "", "", "s-test")
        self.assertEqual(verdict, "fail")
        self.assertIn("空补丁", reason)

    # ── ④ 不可重放不冒充（批87 语义延续）─────────────────────────
    def test_non_replayable_best_does_not_pass_as_best(self):
        """base_kind≠base-relative 的 best 不得顶替工作区（不冒充）。"""
        store = Artifacts(self.root / "artifacts")
        ref = store.put({"kind": "conv_best_snapshot",
                         "diff": "diff --git a/a.py b/a.py\n",
                         "base_kind": "incremental", "base": self.base})
        session = _Session(store)
        got, got_err, used = R.apply_best_snapshot("WORKSPACE\n", "", session, ref)
        self.assertEqual(got, "WORKSPACE\n", "不可重放的 best 不得顶替")
        self.assertEqual(got_err, "")
        self.assertEqual(used, "", "不可重放的 best 不得冒充（不落 ref）")

    # ── ⑤ 旧臂回归（逐字节不变）───────────────────────────────────
    def test_legacy_extract_unchanged_without_accumulation(self):
        """无累积链时：停靠点＝HEAD ⇒ 与老口径逐字节一致。"""
        plain = self.root / "plain"
        plain.mkdir()
        _git(plain, "init", "-q")
        _git(plain, "config", "user.email", "t@t")
        _git(plain, "config", "user.name", "t")
        (plain / "b.py").write_text("y = 1\n", encoding="utf-8")
        _git(plain, "add", "-A")
        _git(plain, "commit", "-qm", "base")
        head = _git(plain, "rev-parse", "HEAD")
        self.assertEqual(R.judge_dock_base(plain), head)
        work = self.root / "plain-work"
        subprocess.run(["git", "clone", "-q", str(plain), str(work)],
                       capture_output=True, text=True, check=False)
        (work / "b.py").write_text("y = 2\n", encoding="utf-8")
        old, _ = R._session_patch(work, head)
        new, _ = R._session_patch(work, R.judge_dock_base(plain))
        self.assertEqual(old, new, "旧臂逐字节不变")


if __name__ == "__main__":       # pragma: no cover
    unittest.main()

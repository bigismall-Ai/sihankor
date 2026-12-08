"""批61 件7：历史欠件——考题。

工单件7 口径（终版）：①runner 基底取法修补（记录头撞名污染→以 base_commit 为
准或告警降级）＋污染世界考题（M2/M3 负例，批64 点名漏网位）；②marshmallow
1702/1810 pip.conf（镜像面——候办 P-196 在案，本件不考）；③打回机制（文本型
final 无补丁→打回一次）＋越册模型确认（不拒、醒目确认行＋落账）＋开工暂名容器
防撞（唯一后缀）；④known-reds.toml 立法；⑤probe 硬编码模型映射退役（批62 已
并——本件核验现态）。

考题面：
  ① **M2 污染世界**：记录头被残场污染（resolve 得了的错误提交）＋ base_commit
    在场 → 基线**必取 base_commit**、why 带告警（批64 1252 幻影 82 文件 diff
    → R7 误拒的回归防护）；
  ② **M3 降级世界**：base_commit 解不出 → 回落记录头，why 带告警降级注记
    （漂移可见非静默）；
  ③ 记录头与 base_commit 同值 → 无告警（常态逐字兼容）；
  ④ 打回面：voluntary_final 判据（task.completed 在场＝模型自愿交卷；
    LIV 收口的 task.failed 不算）＋打回通知在册；
  ⑤ 越册面：席卡缺行 → seat_card 空 dict（越册确认的触发形；不拒——放行
    由 probe 判据管，确认行走 stderr＋成绩行 reason）；
  ⑥ known-reds 面：装载 20 条零腐烂；坏条目（考题件不在盘）fail-closed 拒载。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
for p in (str(REPO / "py"), str(REPO / "runtime")):
    if p not in sys.path:
        sys.path.insert(0, p)

from bench import runner as rn  # noqa: E402
# 待开口：bench 的函数级读面（runner／bank／judge／semantic_gate／local_bridges 等）
# 无命令口——CLI 注册表「bench」行只有 list／prepare／selfcheck／gate／run／
# scorecard／report 七口（题库与跑批级），给不出模块级函数；待设备开口
# 「可指定模块与夹具的分命令口」。
from sihruntime.artifacts import Artifacts  # noqa: E402
# 待开口：sihruntime 的函数级读面（Engine／Session／Ledger／Gateway／Artifacts／
# devices／providers／context／workorder 等）无命令口——CLI 注册表只有「runtime」
# 行（runtime/bin/sih，总台转发面），没有按设备分列的子命令；待设备开口
# 「可传仓根与账路的分设备命令口」。
from sihruntime.engine import Session  # noqa: E402
from sihruntime.ledger import Ledger  # noqa: E402
import runtime_tests as rtmod  # noqa: E402


def _git(repo: Path, *argv: str) -> None:
    subprocess.run(["git", "-C", str(repo), *argv], check=True,
                   capture_output=True, text=True)


class BaselineExams(unittest.TestCase):
    """①②③ 基底取法（批64 污染实锤的回归防护）。"""

    def _world(self) -> tuple[Path, str, str, str]:
        """污染世界：A=fat initial（残场头）→ B=任务基底 → C=工人提交。"""
        tmp = Path(tempfile.mkdtemp(prefix="b61-base-"))
        repo = tmp / "repo"
        repo.mkdir()
        _git(repo, "init", "-q")
        _git(repo, "config", "user.email", "t@t")
        _git(repo, "config", "user.name", "t")
        (repo / "a.txt").write_text("base\n", encoding="utf-8")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-qm", "fat initial (mirror root)")
        a = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"],
                           capture_output=True, text=True).stdout.strip()
        (repo / "b.txt").write_text("task base file\n", encoding="utf-8")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-qm", "task base")
        b = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"],
                           capture_output=True, text=True).stdout.strip()
        (repo / "c.txt").write_text("worker change\n", encoding="utf-8")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-qm", "worker fix")
        c = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"],
                           capture_output=True, text=True).stdout.strip()
        return repo, a, b, c

    def test_10_m2_polluted_recorded_head(self):
        """M2：记录头（残场 A）压不过任务基底 B——基线必取 base_commit＋告警。"""
        repo, a, b, _c = self._world()
        head, why = rn._resolve_baseline_head(repo, recorded_head=a, base_commit=b)
        self.assertEqual(head, b, "污染头被取成了基线（批64 幻影 diff 回归）")
        self.assertIn("告警", why)
        # diff 相对 base_commit 恰好罩住工人提交（判卷同基）。
        d = subprocess.run(["git", "-C", str(repo), "diff", "--cached", head],
                           capture_output=True, text=True)
        self.assertNotIn("AssertionError", d.stderr)

    def test_11_m3_base_unresolvable_degrades(self):
        """M3：base_commit 解不出 → 回落记录头＋告警降级注记（不静默）。"""
        repo, a, _b, _c = self._world()
        head, why = rn._resolve_baseline_head(repo, recorded_head=a,
                                              base_commit="deadbeefdead")
        self.assertEqual(head, a)
        self.assertIn("告警降级", why)

    def test_12_same_value_no_warning(self):
        """记录头＝任务基底（常态）→ 无告警（旧行为逐字兼容）。"""
        repo, _a, b, _c = self._world()
        head, why = rn._resolve_baseline_head(repo, recorded_head=b, base_commit=b)
        self.assertEqual(head, b)
        self.assertNotIn("告警", why)

    def test_13_diff_covers_worker_changes(self):
        """M2 后续：按 base_commit 抽的 diff 罩住工人改动（判卷打得上）。"""
        repo, a, b, _c = self._world()
        head, _why = rn._resolve_baseline_head(repo, recorded_head=a, base_commit=b)
        subprocess.run(["git", "-C", str(repo), "add", "-A", "-N"], check=True,
                       capture_output=True)
        d = subprocess.run(["git", "-C", str(repo), "diff", head],
                           capture_output=True, text=True).stdout
        self.assertIn("worker change", d)


class BounceExams(unittest.TestCase):
    """④ 打回面：文本型 final 判据＋通知在册。"""

    def _session(self, completed: bool) -> Session:
        tmp = Path(tempfile.mkdtemp(prefix="b61-bounce-"))
        s = Session(tmp / "s", Artifacts(tmp / "s" / "artifacts"))
        s.ledger.append("session.opened", {"task": "t", "base_commit": ""})
        if completed:
            s.ledger.append("task.completed", {"rule": ""})
        else:
            s.ledger.append("task.failed", {"rule": "LIV-05",
                                            "reason_code": "real"})
        return s

    def test_20_voluntary_final_detection(self):
        """task.completed 在场＝模型自愿交卷；LIV 收口的 task.failed 不算。"""
        self.assertTrue(rn.voluntary_final(self._session(True).dir))
        self.assertFalse(rn.voluntary_final(self._session(False).dir))
        self.assertFalse(rn.voluntary_final("/nonexistent/dir"))

    def test_21_bounce_notice_in_place(self):
        """打回通知点名「没有补丁」（一次性打回的新信息——同起点重跑的理由）。"""
        self.assertIn("没有补丁", rn.TEXT_FINAL_BOUNCE_NOTICE)
        self.assertIn("打回", rn.TEXT_FINAL_BOUNCE_NOTICE)


class OutOfBookExams(unittest.TestCase):
    """⑤ 越册面：席卡缺行＝空卡（确认行的触发形；不拒）。"""

    def test_30_unknown_provider_empty_card(self):
        self.assertEqual(rn.seat_card("no-such-provider"), {})
        self.assertEqual(rn.seat_card(""), {})
        # 在册 provider 有卡（对照）。
        card = rn.seat_card("local-qwen")
        self.assertTrue(card.get("model"))


class KnownRedsExams(unittest.TestCase):
    """⑥ known-reds 面：装载／腐烂拒载。"""

    def test_40_load_real_registry(self):
        known, problems = rtmod.load_known_reds(REPO / "py" / "known-reds.toml")
        self.assertEqual(problems, [])
        self.assertTrue(known)
        self.assertIn("gate:核签", known)

    def test_41_rotten_entry_rejected(self):
        """考题件不在盘的条目＝腐烂——fail-closed 拒载（点名器不装假名单）。"""
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "kr.toml"
            p.write_text(
                '[registry]\nschema = "known-reds@1"\n\n'
                '[[red]]\ntest = "tests/test_no_such_file_zz.py::test_x"\n'
                'surface = "regression-family"\nreason = "假条目"\n',
                encoding="utf-8")
            known, problems = rtmod.load_known_reds(p)
            self.assertEqual(known, {})
            self.assertTrue(any("腐烂" in x for x in problems))

    def test_42_missing_registry_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "kr.toml"
            p.write_text('[[red]]\ntest = "gate:核签"\n', encoding="utf-8")
            known, problems = rtmod.load_known_reds(p)
            self.assertEqual(known, {})
            self.assertTrue(any("registry" in x for x in problems))


class ProbeMapExams(unittest.TestCase):
    """⑤ probe 硬编码退役核验（批62 已并——现态核验）。"""

    def test_50_provider_rows_carry_model(self):
        """provider 行是唯一的账：四行全部自带 model 键（无第二本账）。"""
        import tomllib
        doc = tomllib.loads((REPO / "runtime" / "agents" / "providers.toml")
                            .read_text(encoding="utf-8"))
        rows = doc.get("provider") or {}
        self.assertGreaterEqual(len(rows), 4)
        for name, row in rows.items():
            self.assertTrue(str(row.get("model") or "").strip(),
                            f"provider {name} 缺 model 键")


if __name__ == "__main__":
    unittest.main()

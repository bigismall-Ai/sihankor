"""判卷覆盖率闸（批㉞：0/131 事故根治）——考题先写后码（铁律七）。

病根（2026-12-01 首考 0/131 实锤）：126 份判卷环境起不来、测试一条没跑，
却被当模型失败记进分母——那批分数**作废**（没有一道是「模型没做对」的读数）。

治法＝**覆盖账 ＋ 覆盖率闸**（不加重试、不换写法、不改判卷判据）：
  * 每次写成绩行**同时**写一条覆盖行（judge-coverage.ndjson，只追加）；
  * 覆盖行带**结构化**覆盖类别（coverage_class）——执法点现写，不靠 reason
    文本反推；
  * 重放时按 score_ref（成绩行的内容寻址）对表：覆盖率不达阈值 ⇒
    **score=null**（score_status="insufficient_judge_coverage"），只出未有效
    评测，保留 total/passed/failed 供诊断。

九组考题（照工单）：

法源锚：AGT-40（判卷分数定义域——`defined(score(b)) ⟺ (ledger_ok(b) ∧
judged(b) / total(b) ≥ min_ratio(b))`，挂 AX-CANON-SUBSET／AX-APPEND；
执法点＝runtime/bench/runner.py 的 coverage_spec／append_coverage／judge_coverage／
replay_score，登记见 core/law/enforcement-registry.toml 的 AGT-40 行）。

  ① 全 judged：ratio=1.0、valid=true、score 正常出分；
  ② 环境错误／机器故障／收集崩：valid=false、score=null，分类计数正确；
  ③ 空补丁／补丁抽不出／补丁打不上：不得计 judged；
  ④ 旧成绩无覆盖账：覆盖率 unknown、score=null（旧臂安全收紧）；
  ⑤ 混合行：judged/total 机械可复算，阈值现读法源；
  ⑥ 坏覆盖账／重复冲突 score_ref／越闭集：失败关闭；
  ⑦ 生产路径：真造一次判卷结果并落成绩＋覆盖账，重放读数一致；
  ⑧ 不覆盖生产 bank.toml／679 登记册；旧字段不变；
  ⑨ 阈值现读法源：改册子即改行为（码里零阈值字面量）。

零真模型调用：本批用夹具 provider ＋法源册真读（真跑归主编排）。

跑法：cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests -p 'test_judge_coverage_gate.py'
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
sys.path.insert(0, str(REPO / "py"))
sys.path.insert(0, str(RUNTIME))

from bench import bank as bankmod          # noqa: E402
from bench import judge as judgemod        # noqa: E402
from bench import runner as runnermod      # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)


class CoverageGateBase(unittest.TestCase):
    """共同基座：隔离 bench root（成绩账＋覆盖账都落这儿）。"""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="bench-cov-"))
        self.root = self.tmp / "bench"
        self.root.mkdir(parents=True, exist_ok=True)
        self._old = os.environ.get(runnermod.ROOT_ENV)
        os.environ[runnermod.ROOT_ENV] = str(self.root)
        self.addCleanup(self._restore)

    def _restore(self) -> None:
        if self._old is None:
            os.environ.pop(runnermod.ROOT_ENV, None)
        else:
            os.environ[runnermod.ROOT_ENV] = self._old
        shutil.rmtree(self.tmp, ignore_errors=True)

    # —— 写盘助手（机械，不掺任何判据）——

    def _write_score(self, row: dict) -> str:
        """写一行成绩（现读字段闭集）→ 返它的内容寻址（score_ref）。

        返 ref 是为了**逐字节同源**：覆盖行配对的就是这条成绩行的内容——夹具
        另算一遍 ref 会与实际写入内容漂移（那正是本闸要防的错）。
        """
        names = runnermod.scorecard_fields(bankmod.load_bank())
        payload = {k: row.get(k) for k in names}
        path = runnermod.scorecard_path(self.root)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
        return runnermod.score_ref_of(payload)

    def _score_row(self, **over) -> dict:
        """一条成绩行的完整内容（字段闭集现读，缺值 null——与生产同形）。"""
        names = runnermod.scorecard_fields(bankmod.load_bank())
        row = {k: None for k in names}
        row.update({"question": "probe/mini", "round": 1, "tokens": 0,
                    "tokens_in": 0, "tokens_out": 0, "verdict": "fail",
                    "source": "self:probe", "wall_seconds": 0.0,
                    "session_id": "s1", "diff": "", "reason": "r",
                    "abort_kind": None, "ts": "2026-12-01T00:00:00+0800"})
        row.update(over)
        return {k: row.get(k) for k in names}

    def _write_coverage(self, score_ref: str, coverage_class: str,
                        *, question: str = "probe/mini",
                        session_id: str = "s1", verdict: str = "fail",
                        failure_class: str = "") -> None:
        """写一条覆盖行（只追加）。"""
        path = runnermod.coverage_ledger_path(self.root)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"score_ref": score_ref, "question": question,
                   "session_id": session_id, "verdict": verdict,
                   "coverage_class": coverage_class,
                   "failure_class": failure_class, "ts": "2026-12-01T00:00:00+0800"}
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False) + "\n")



class AllJudged(CoverageGateBase):
    """① 全 judged：覆盖率 1.0 → valid → 正常出分。"""

    def test_all_judged_gives_valid_score(self):
        ref = self._write_score(self._score_row(verdict="pass"))
        self._write_coverage(ref, "judged", verdict="pass")
        replay = runnermod.replay_score(self.root)
        cov = replay["judge_coverage"]
        self.assertTrue(cov["valid"], cov)
        self.assertEqual(cov["total"], 1, cov)
        self.assertEqual(cov["judged"], 1, cov)
        self.assertEqual(cov["ratio"], 1.0, cov)
        self.assertEqual(replay["score"], 1.0, replay)
        self.assertEqual(replay["score_status"], "scored", replay)


class BadEnvironment(CoverageGateBase):
    """② 环境错误／机器故障／收集崩 → 不出分（valid=false、score=null）。"""

    def test_env_error_blocks_score(self):
        ref = self._write_score(self._score_row())
        self._write_coverage(ref, "environment_error", failure_class="env")
        replay = runnermod.replay_score(self.root)
        cov = replay["judge_coverage"]
        self.assertFalse(cov["valid"], cov)
        self.assertIsNone(replay["score"], replay)
        self.assertEqual(replay["score_status"], "insufficient_judge_coverage", replay)
        self.assertEqual(cov["by_class"].get("environment_error"), 1, cov)
        self.assertEqual(cov["judged"], 0, cov)
        # 诊断读数照旧保留（供人看题到底做没做对）。
        self.assertEqual(replay["total"], 1, replay)
        self.assertEqual(replay["failed"], 1, replay)

    def test_machine_error_blocks_score(self):
        ref = self._write_score(self._score_row())
        self._write_coverage(ref, "machine_error", failure_class="machine")
        replay = runnermod.replay_score(self.root)
        self.assertIsNone(replay["score"], replay)
        self.assertEqual(replay["judge_coverage"]["by_class"].get("machine_error"),
                         1, replay["judge_coverage"])

    def test_collect_error_blocks_score(self):
        """收集崩（判卷没发生）——按法源映射落 environment_error。"""
        ref = self._write_score(self._score_row())
        self._write_coverage(ref, "environment_error", failure_class="collect")
        replay = runnermod.replay_score(self.root)
        self.assertIsNone(replay["score"], replay)
        self.assertEqual(replay["judge_coverage"]["by_class"].get("environment_error"),
                         1, replay["judge_coverage"])


class PatchLevelFailures(CoverageGateBase):
    """③ 空补丁／补丁抽不出／补丁打不上——不得计 judged。"""

    def test_empty_patch_not_judged(self):
        ref = self._write_score(self._score_row())
        self._write_coverage(ref, "empty_patch")
        replay = runnermod.replay_score(self.root)
        cov = replay["judge_coverage"]
        self.assertEqual(cov["judged"], 0, cov)
        self.assertEqual(cov["by_class"].get("empty_patch"), 1, cov)
        self.assertFalse(cov["valid"], cov)
        self.assertIsNone(replay["score"], replay)

    def test_patch_error_not_judged(self):
        ref = self._write_score(self._score_row())
        self._write_coverage(ref, "patch_error")
        replay = runnermod.replay_score(self.root)
        cov = replay["judge_coverage"]
        self.assertEqual(cov["judged"], 0, cov)
        self.assertEqual(cov["by_class"].get("patch_error"), 1, cov)
        self.assertIsNone(replay["score"], replay)

    def test_structural_facts_map_to_closed_set(self):
        """执法点的结构化事实映射住法源册（码里零字面量）。"""
        cov = runnermod.coverage_spec()
        self.assertTrue(cov, "法源册没有 [coverage] 节")
        struct = dict(cov.get("structural") or {})
        self.assertEqual(struct.get("empty_patch"), "empty_patch", struct)
        self.assertEqual(struct.get("patch_extract_error"), "patch_error", struct)
        self.assertEqual(struct.get("patch_apply_error"), "patch_error", struct)
        self.assertEqual(struct.get("copy_pollution"), "not_run", struct)
        self.assertEqual(struct.get("patch_locked"), "not_run", struct)


class LegacyArm(CoverageGateBase):
    """④ 旧成绩无覆盖账 → 覆盖率 unknown、score=null（旧臂安全收紧）。"""

    def test_legacy_rows_without_coverage_ledger(self):
        self._write_score(self._score_row(verdict="pass"))
        replay = runnermod.replay_score(self.root)
        cov = replay["judge_coverage"]
        self.assertFalse(cov["valid"], cov)
        self.assertEqual(cov["total"], 1, cov)
        self.assertEqual(cov["judged"], 0, cov)
        self.assertIsNone(replay["score"], replay)
        self.assertEqual(replay["score_status"], "insufficient_judge_coverage", replay)

    def test_legacy_row_not_guessed_as_judged(self):
        """旧行**不得猜成 judged**——覆盖账缺失的行落 unknown 桶。"""
        self._write_score(self._score_row(verdict="pass"))
        cov = runnermod.judge_coverage(self.root)
        self.assertEqual(cov["judged"], 0, cov)
        self.assertEqual(cov["by_class"].get("unknown"), 1, cov)


class MixedRows(CoverageGateBase):
    """⑤ 混合行：judged/total 机械可复算；阈值现读法源。"""

    def test_mixed_rows_ratio_is_mechanical(self):
        refs = []
        for i in range(3):
            verdict = "pass" if i < 2 else "fail"
            refs.append(self._write_score(
                self._score_row(question=f"probe/m{i}", verdict=verdict,
                                session_id=f"s{i}")))
        self._write_coverage(refs[0], "judged", question="probe/m0",
                             session_id="s0", verdict="pass")
        self._write_coverage(refs[1], "judged", question="probe/m1",
                             session_id="s1", verdict="pass")
        self._write_coverage(refs[2], "environment_error", question="probe/m2",
                             session_id="s2", verdict="fail")
        replay = runnermod.replay_score(self.root)
        cov = replay["judge_coverage"]
        self.assertEqual(cov["total"], 3, cov)
        self.assertEqual(cov["judged"], 2, cov)
        self.assertAlmostEqual(cov["ratio"], 2 / 3, places=9, msg=str(cov))
        self.assertFalse(cov["valid"], cov)
        self.assertIsNone(replay["score"], replay)

    def test_threshold_read_from_law_book(self):
        """阈值现读法源册（码里零阈值字面量）。"""
        spec = judgemod.load_failure_class_spec()
        cov_spec = spec.get("coverage") or {}
        self.assertIn("min_ratio", cov_spec, "法源册 [coverage] 段缺 min_ratio")
        replay = runnermod.replay_score(self.root)
        self.assertEqual(replay["judge_coverage"]["threshold"],
                         float(cov_spec["min_ratio"]), replay["judge_coverage"])

    def test_runner_source_has_no_threshold_literal(self):
        """阈值不许硬编在码里（改判据＝改法源册）。"""
        src = (PATHS.get("runtime_bench") / "runner.py").read_text(encoding="utf-8")
        for literal in ("min_ratio = 1.0", '"min_ratio": 1.0'):
            self.assertNotIn(literal, src,
                             f"跑批器源码里写了阈值字面量 {literal!r}")


class FailClosed(CoverageGateBase):
    """⑥ 坏覆盖账／重复冲突 score_ref／越闭集 → 失败关闭（不出分）。"""

    def test_broken_coverage_json_blocks_score(self):
        ref = self._write_score(self._score_row(verdict="pass"))
        self._write_coverage(ref, "judged", verdict="pass")
        path = runnermod.coverage_ledger_path(self.root)
        with path.open("a", encoding="utf-8") as handle:
            handle.write("{ this is not json\n")
        replay = runnermod.replay_score(self.root)
        self.assertFalse(replay["judge_coverage"]["valid"], replay["judge_coverage"])
        self.assertIsNone(replay["score"], replay)

    def test_duplicate_conflicting_score_ref_blocks_score(self):
        self._write_score(self._score_row(verdict="pass"))
        ref = self._write_score(self._score_row(verdict="pass"))
        self._write_coverage(ref, "judged", verdict="pass")
        self._write_coverage(ref, "environment_error", verdict="pass")
        replay = runnermod.replay_score(self.root)
        self.assertFalse(replay["judge_coverage"]["valid"], replay["judge_coverage"])
        self.assertIsNone(replay["score"], replay)

    def test_out_of_closed_set_blocks_score(self):
        ref = self._write_score(self._score_row(verdict="pass"))
        self._write_coverage(ref, "野类别", verdict="pass")
        replay = runnermod.replay_score(self.root)
        self.assertFalse(replay["judge_coverage"]["valid"], replay["judge_coverage"])
        self.assertIsNone(replay["score"], replay)

    def test_append_coverage_rejects_wild_class(self):
        """覆盖账不认野值（越闭集＝拒载，不写进账里蒙混过关）。"""
        with self.assertRaises(bankmod.BankError):
            runnermod.append_coverage(self.root, "sha256:x",
                                      question="probe/mini", session_id="s1",
                                      verdict="fail", coverage_class="野类别")


class ProductionPath(CoverageGateBase):
    """⑦ 生产路径：真造一次判卷结果 → 落成绩＋覆盖账 → 重放读数一致。"""

    def test_judge_model_patch_writes_structured_coverage_class(self):
        """执法点：结构化覆盖类别写进判卷明细（不靠 reason 文本猜）。"""
        cov = runnermod.coverage_spec()
        self.assertTrue(cov, "法源册没有 [coverage] 节")
        # 空补丁 → empty_patch（结构化事实，不是文本反推）。
        question = type("Q", (), {"origin": "self:probe", "env": {"form": "local-venv"},
                                  "judge": {"gate": "nodes_pass"}})()
        verdict, reason, judged, kind = runnermod._judge_model_patch(
            question, Path("/nonexistent"), "", "", "s1")
        self.assertEqual(verdict, "fail", reason)
        self.assertEqual(judged.get("coverage_class"), "empty_patch", judged)

    def test_patch_extract_error_writes_patch_error(self):
        question = type("Q", (), {"origin": "self:probe", "env": {"form": "local-venv"},
                                  "judge": {"gate": "nodes_pass"}})()
        verdict, reason, judged, kind = runnermod._judge_model_patch(
            question, Path("/nonexistent"), "", "抽不出", "s1")
        self.assertEqual(verdict, "fail", reason)
        self.assertEqual(judged.get("coverage_class"), "patch_error", judged)

    def test_append_score_writes_coverage_row(self):
        """写成绩行 → 同时写覆盖行（score_ref 对得上）。

        2026-12 裁定批：append_score 落账时给 attempt 现算（该题已有行数＋1
        ——本例空账 → 1）；期望 ref 照写入内容同算（同一列集＋同一序号）。
        """
        names = runnermod.scorecard_fields(bankmod.load_bank())
        row = {k: None for k in names}
        row.update({"question": "probe/mini", "round": 1, "tokens": 0,
                    "verdict": "fail", "source": "self:probe",
                    "wall_seconds": 0.0, "session_id": "s1", "diff": "",
                    "reason": "r", "abort_kind": None,
                    "ts": "2026-12-01T00:00:00+0800"})
        runnermod.append_score(self.root, row, fields=names,
                               coverage={"coverage_class": "judged",
                                         "failure_class": "judged"})
        cov_rows, problems = runnermod.load_coverage(self.root)
        self.assertEqual(problems, [], problems)
        self.assertEqual(len(cov_rows), 1, cov_rows)
        payload = {k: row.get(k) for k in names}
        payload["attempt"] = 1            # 空账首行——落账面现算的序号
        self.assertIn(runnermod.score_ref_of(payload), cov_rows, cov_rows)
        # 重放读数一致：这一行真判 → ratio=1.0 → 出分。
        replay = runnermod.replay_score(self.root)
        self.assertEqual(replay["judge_coverage"]["judged"], 1, replay)
        self.assertEqual(replay["score"], 0.0, replay)   # fail 行 → 过数 0

    def test_append_score_without_coverage_writes_no_coverage_row(self):
        """没给覆盖信息 → 不写覆盖行（旧行口径：重放时按 unknown 计）。"""
        names = runnermod.scorecard_fields(bankmod.load_bank())
        row = {k: None for k in names}
        row.update({"question": "probe/mini", "round": 1, "tokens": 0,
                    "verdict": "fail", "source": "self:probe",
                    "wall_seconds": 0.0, "session_id": "s1", "diff": "",
                    "reason": "r", "abort_kind": None,
                    "ts": "2026-12-01T00:00:00+0800"})
        runnermod.append_score(self.root, row, fields=names)
        cov_rows, _ = runnermod.load_coverage(self.root)
        self.assertEqual(cov_rows, {}, cov_rows)


class BadLawBook(CoverageGateBase):
    """⑩ 坏法源册 ⇒ 拒绝出分（**不许静默关闸**——闸被悄悄关掉＝假分数回来）。"""

    def _patch_book(self, text: str) -> None:
        """把分类册指到一份坏册（清缓存隔断）。"""
        book = self.tmp / "failure-class.toml"
        book.write_text(text, encoding="utf-8")
        judgemod.clear_failure_class_cache()
        self.addCleanup(judgemod.clear_failure_class_cache)
        patcher = mock.patch.object(judgemod, "FAILURE_CLASS_FILE", book)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _score_row_only(self) -> None:
        self._write_score(self._score_row(verdict="pass"))

    def test_missing_coverage_section_refuses_to_score(self):
        """册子缺 [coverage] 段 ⇒ 拒载（不是「旧册照旧出分」）。"""
        self._patch_book(
            '[classes]\n'
            'names = ["env", "collect", "judged", "not_found", "machine"]\n'
            'labels = { env = "环境类", collect = "收集类", judged = "真判",'
            ' not_found = "找不到", machine = "机器故障" }\n'
            'counts_as_failed = { env = false, collect = false, judged = true,'
            ' not_found = true, machine = false }\n'
            'ran = "judged"\n'
            'catch_all = "not_found"\n'
            '\n'
            '[[pattern]]\n'
            'class = "env"\n'
            "match = 'EnvironmentNameNotFound'\n"
            'note = "环境没起来"\n')
        self._score_row_only()
        with self.assertRaises(bankmod.BankError) as ctx:
            runnermod.replay_score(self.root)
        self.assertIn("coverage", str(ctx.exception).lower())

    def test_broken_law_book_refuses_to_score(self):
        """坏册（坏 TOML）⇒ 拒载——不许静默回退旧口径。"""
        self._patch_book("this is not [ valid toml\n")
        self._score_row_only()
        with self.assertRaises(bankmod.BankError):
            runnermod.replay_score(self.root)

    def test_missing_law_book_refuses_to_score(self):
        """册子不在场 ⇒ 拒载（缺件即红）。"""
        judgemod.clear_failure_class_cache()
        self.addCleanup(judgemod.clear_failure_class_cache)
        with mock.patch.object(judgemod, "FAILURE_CLASS_FILE",
                               self.tmp / "no-such-book.toml"):
            self._score_row_only()
            with self.assertRaises(bankmod.BankError):
                runnermod.replay_score(self.root)

    def test_coverage_spec_never_returns_empty_silently(self):
        """coverage_spec() 不许静默返空表（那＝闸被悄悄关掉）。"""
        self._patch_book(
            '[classes]\n'
            'names = ["env", "collect", "judged", "not_found", "machine"]\n'
            'labels = { env = "环境类", collect = "收集类", judged = "真判",'
            ' not_found = "找不到", machine = "机器故障" }\n'
            'counts_as_failed = { env = false, collect = false, judged = true,'
            ' not_found = true, machine = false }\n'
            'ran = "judged"\n'
            'catch_all = "not_found"\n'
            '\n'
            '[[pattern]]\n'
            'class = "env"\n'
            "match = 'EnvironmentNameNotFound'\n"
            'note = "环境没起来"\n')
        with self.assertRaises(bankmod.BankError):
            runnermod.coverage_spec()


class ScopeGuard(unittest.TestCase):
    """⑧ 边界：不覆盖生产 bank.toml／679 登记册；旧字段不变。"""

    def test_scorecard_fields_unchanged(self):
        """成绩账字段闭集的边界（批㉞立：覆盖账走**另一本账**）。

        2026-12 裁定批随批扩位：原始层成绩行**自带**覆盖两列
        （coverage_class／failure_class——落账即定的**复写**，读侧不靠覆盖账
        反推也能看；覆盖账本体与 score_ref 配对照旧）；机制键（judge_coverage／
        score_ref）照旧**不进**成绩行。
        """
        fields = bankmod.load_bank().run.get("scorecard_fields")
        for name in ("judge_coverage", "score_ref"):
            self.assertNotIn(name, fields, f"成绩字段闭集不该有 {name!r}")
        for name in ("coverage_class", "failure_class"):
            self.assertIn(name, fields, f"原始层成绩行该有 {name!r}")
        self.assertEqual(set(runnermod.SCORECARD_FIELDS), set(fields))

    def test_bank_toml_untouched_by_this_batch(self):
        """生产题库册**不私设覆盖段**（覆盖判据住 failure-class.toml）。

        2026-12 裁定批起成绩行带覆盖两列（coverage_class／failure_class——
        字段闭集在册），所以子串守卫（"coverage" 不许出现）不再成立；守卫
        升级成**段守卫**：bank.toml 不许有 [coverage] 段（判据不许搬进册子）。
        """
        doc = tomllib.loads(
            (RUNTIME / "bench" / "bank.toml").read_text(encoding="utf-8"))
        self.assertNotIn("coverage", doc, "生产 bank.toml 不该出现 coverage 段")

    def test_failure_class_five_way_closed_set_unchanged(self):
        """**红线**：判卷失败分类闭集——既有五类一字不动，新类只许末尾追加。

        2026-12 裁定批：末尾追加 `patch_error`（工人补丁弄崩测试收集＝模型的
        问题，自成一桶）——前五类的名字与顺序照旧钉死在本考题里。
        """
        spec = judgemod.load_failure_class_spec()
        self.assertEqual(list(spec.get("names") or []),
                         ["env", "collect", "judged", "not_found", "machine",
                          "patch_error"])

    def test_coverage_section_is_additive(self):
        """[coverage] 是**新增段**——不改既有五类闭集与 counts_as_failed。"""
        spec = judgemod.load_failure_class_spec()
        self.assertTrue(spec.get("coverage"), "法源册缺 [coverage] 段")
        self.assertFalse(spec["counts_as_failed"]["env"])
        self.assertFalse(spec["counts_as_failed"]["machine"])
        self.assertTrue(spec["counts_as_failed"]["judged"])


if __name__ == "__main__":
    unittest.main()

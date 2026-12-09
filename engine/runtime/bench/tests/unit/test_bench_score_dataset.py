"""版本化时间线成绩数据集（两层）（2026-12 用户裁定批）——考题先写后码。

**裁定**（用户，2026-12 批工单转述）：
  * 成绩按**引擎版本＋时间线**记成数据集，能看起伏；
  * **原始层**：原始尝试全留、可追（append-only；旧行缺新字段＝null，读侧兼容，
    不改史）；
  * **正式层**：每题取**最后终局**（按 ts 末位，非 best——**不取最好防刷分**）
    作为官方题目结果；投影只读，不改成绩账；
  * 报表按 `engine_version × 日期` 聚合：题数、官方过／红、覆盖率、tokens、耗时，
    并列原始尝试数与血缘；JSON 末行含同构数据。

原始层新列（字段闭集住题库册 [run].scorecard_fields；兜底闭集与册子一致有钉子）：
  engine_version（runner 从 `git -C ROOT rev-parse HEAD` 现读；读不出＝null 不冒充）、
  engine_deploy（env `SIH_ENGINE_DEPLOY`；取不到＝null）、provider、model、
  ts_start／ts_end（时长照旧 wall_seconds）、lineage（park 血缘 from_sid）、
  attempt（同题尝试序号，落账时现算）、diff_bytes、coverage_class、failure_class、
  judged_nodes（判卷节点数）。

考题（工单五条＋落账面三条）：
  ① 同题两局（前 fail 后 pass）→ 官方取**最后 pass**；
  ② 前 pass 后 fail → 官方取**最后 fail**（证明**不取 best**）；
  ③ 两个 engine_version → 分组各自统计；
  ④ 旧行缺字段（engine_version／attempt／lineage 整键不在）→ 读侧 null 不炸；
  ⑤ 时间线排序稳定（乱序落账也能按 ts 归位；组按日期×版本稳定排序）；
  ⑥ attempt 序号落账现算（同题 1、2、…；score_ref 随之可分）；
  ⑦ engine_version 现读 git（与 rev-parse HEAD 一致）；git 读不出＝null；
     engine_deploy 环境变量现读（缺＝null）；
  ⑧ 成绩行新列齐全（闭集两份一致）；ts_end＝落账时戳；
  ⑨ `sih bench scorecard --timeline`：只读投影（账字节不变），JSON 末行同构。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


from bench import bank as bankmod            # noqa: E402
from bench import cli as climod              # noqa: E402
from bench import runner as runnermod        # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
ROOT = PATHS.get("engine_runtime")

#: 新列清单（本批扩位——与 bank.toml [run].scorecard_fields 追加段一致）。
NEW_FIELDS = ("engine_version", "engine_deploy", "provider", "model",
              "ts_start", "ts_end", "lineage", "attempt", "diff_bytes",
              "coverage_class", "failure_class", "judged_nodes")


class ScoreDatasetBase(unittest.TestCase):
    """共同基座：隔离 bench root（成绩账＋覆盖账都落这儿）。"""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="bench-score-"))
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

    def _names(self) -> tuple[str, ...]:
        return runnermod.scorecard_fields(bankmod.load_bank())

    def _row(self, **over) -> dict:
        """一条成绩行的完整内容（字段闭集现读，缺值 null——与生产同形）。"""
        names = self._names()
        row = {k: None for k in names}
        row.update({"question": "probe/mini", "round": 1, "tokens": 10,
                    "tokens_in": 4, "tokens_out": 6, "verdict": "fail",
                    "source": "self:probe", "wall_seconds": 1.5,
                    "session_id": "s1", "diff": "", "reason": "r",
                    "abort_kind": None, "ts": "2026-12-03T10:00:00+0800"})
        row.update(over)
        return {k: row.get(k) for k in names}

    def _write_raw(self, row: dict) -> str:
        """原样写一行（**不补键**——模拟真旧行缺新列的形态）。"""
        path = runnermod.scorecard_path(self.root)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        return runnermod.score_ref_of(row)

    def _write_coverage(self, score_ref: str, coverage_class: str,
                        failure_class: str = "", session_id: str = "s1") -> None:
        path = runnermod.coverage_ledger_path(self.root)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"score_ref": score_ref, "question": "probe/mini",
                   "session_id": session_id, "verdict": "fail",
                   "coverage_class": coverage_class,
                   "failure_class": failure_class,
                   "ts": "2026-12-03T10:00:00+0800"}
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False) + "\n")


class OfficialIsLastTerminalTest(ScoreDatasetBase):
    """①②：正式层＝每题最后终局（非 best）。"""

    def test_fail_then_pass_official_is_pass(self):
        """① 同题两局（前 fail 后 pass）→ 官方取**最后 pass**。"""
        self._write_raw(self._row(verdict="fail", session_id="a",
                                  ts="2026-12-03T10:00:00+0800"))
        self._write_raw(self._row(verdict="pass", session_id="b",
                                  ts="2026-12-03T11:00:00+0800"))
        results = {r["question"]: r for r in runnermod.question_results(self.root)}
        self.assertIn("probe/mini", results)
        official = results["probe/mini"]
        self.assertEqual(official["verdict"], "pass", official)
        self.assertEqual(official["attempts"], 2, official)
        self.assertEqual(official["session_id"], "b", official)

    def test_pass_then_fail_official_is_fail_not_best(self):
        """② 前 pass 后 fail → 官方取**最后 fail**（不取 best——防刷分）。"""
        self._write_raw(self._row(verdict="pass", session_id="a",
                                  ts="2026-12-03T10:00:00+0800"))
        self._write_raw(self._row(verdict="fail", session_id="b",
                                  ts="2026-12-03T11:00:00+0800"))
        results = {r["question"]: r for r in runnermod.question_results(self.root)}
        official = results["probe/mini"]
        self.assertEqual(official["verdict"], "fail", official)
        self.assertEqual(official["attempts"], 2, official)


class TimelineGroupingTest(ScoreDatasetBase):
    """③④⑤：engine_version×日期分组／旧行兼容／排序稳定。"""

    def test_two_engine_versions_grouped_separately(self):
        """③ 两个 engine_version → 分组各自统计（题数／过红／tokens 各算各的）。"""
        self._write_raw(self._row(question="probe/mini", verdict="pass",
                                  session_id="a", tokens=10,
                                  engine_version="1111111111111111111111111111111111111111",
                                  ts="2026-12-03T10:00:00+0800"))
        self._write_raw(self._row(question="probe/other", verdict="fail",
                                  session_id="b", tokens=20,
                                  engine_version="2222222222222222222222222222222222222222",
                                  ts="2026-12-03T12:00:00+0800"))
        timeline = runnermod.score_timeline(self.root)
        groups = timeline["groups"]
        self.assertEqual(len(groups), 2, groups)
        by_version = {g["engine_version"]: g for g in groups}
        self.assertEqual(by_version["1" * 40]["passed"], 1, groups)
        self.assertEqual(by_version["2" * 40]["failed"], 1, groups)
        self.assertEqual(by_version["1" * 40]["tokens"], 10, groups)
        self.assertEqual(by_version["2" * 40]["tokens"], 20, groups)
        # 每组的日期桶也各自落位。
        self.assertEqual({g["date"] for g in groups}, {"2026-12-03"}, groups)

    def test_old_rows_missing_fields_read_as_null(self):
        """④ 旧行缺新列（整键不在）→ 读侧 null 不炸；分组落 null 桶如实可见。"""
        raw = {"question": "probe/mini", "round": 1, "tokens": 5,
               "tokens_in": 2, "tokens_out": 3, "verdict": "fail",
               "source": "self:probe", "wall_seconds": 2.0,
               "session_id": "old1", "diff": "", "reason": "old",
               "abort_kind": None, "ts": "2026-12-01T08:00:00+0800"}
        self._write_raw(raw)
        results = runnermod.question_results(self.root)
        self.assertEqual(len(results), 1, results)
        official = results[0]
        self.assertIsNone(official["engine_version"], official)
        self.assertIsNone(official["attempt"], official)
        self.assertIsNone(official["lineage"], official)
        timeline = runnermod.score_timeline(self.root)
        self.assertEqual(len(timeline["groups"]), 1, timeline)
        self.assertIsNone(timeline["groups"][0]["engine_version"], timeline)

    def test_timeline_ordering_is_stable(self):
        """⑤ 时间线排序稳定：乱序落账也能按 ts 归位（官方＝ts 末位）；
        组按（日期，引擎版本）稳定排序。"""
        self._write_raw(self._row(question="probe/mini", verdict="fail",
                                  session_id="a",
                                  ts="2026-12-04T10:00:00+0800",
                                  engine_version="aaaa"))
        self._write_raw(self._row(question="probe/mini", verdict="pass",
                                  session_id="b",
                                  ts="2026-12-03T10:00:00+0800",
                                  engine_version="bbbb"))
        # 文件序在后、ts 在前的一行（另一题）——乱序落账。
        self._write_raw(self._row(question="probe/other", verdict="pass",
                                  session_id="c",
                                  ts="2026-12-02T09:00:00+0800",
                                  engine_version="aaaa"))
        results = runnermod.question_results(self.root)
        by_q = {r["question"]: r for r in results}
        # mini 的官方结果＝ts 末位（12-04 的 fail），不是文件末行的 pass。
        self.assertEqual(by_q["probe/mini"]["verdict"], "fail", by_q)
        self.assertEqual(by_q["probe/mini"]["session_id"], "a", by_q)
        # question_results 按 ts 升序（时间线读法）。
        ts_list = [r["ts_end"] for r in results]
        self.assertEqual(ts_list, sorted(ts_list), results)
        # 组按（日期，引擎版本）升序。
        timeline = runnermod.score_timeline(self.root)
        keys = [(g["date"], g["engine_version"] or "") for g in timeline["groups"]]
        self.assertEqual(keys, sorted(keys), timeline["groups"])


class LedgerAppendTest(ScoreDatasetBase):
    """⑥⑦⑧：attempt 现算／engine_version 现读／新列齐全。"""

    def test_attempt_is_counted_per_question_on_append(self):
        """⑥ attempt 序号落账时现算：同题 1、2；他题重新 1；score_ref 随之可分。"""
        bank = bankmod.load_bank()
        row1 = runnermod._score_row(qid="probe/mini", question=bank.question("self/slugify"),
                                    rounds=1, tokens_in=1, tokens_out=0,
                                    verdict="fail", sid="a", diff="", reason="r",
                                    abort_kind=None, wall=1.0)
        row2 = runnermod._score_row(qid="probe/mini", question=bank.question("self/slugify"),
                                    rounds=2, tokens_in=2, tokens_out=0,
                                    verdict="pass", sid="b", diff="", reason="r",
                                    abort_kind=None, wall=2.0)
        row3 = runnermod._score_row(qid="probe/other", question=bank.question("self/slugify"),
                                    rounds=1, tokens_in=1, tokens_out=0,
                                    verdict="pass", sid="c", diff="", reason="r",
                                    abort_kind=None, wall=1.0)
        runnermod.append_score(self.root, row1, fields=self._names())
        runnermod.append_score(self.root, row2, fields=self._names())
        runnermod.append_score(self.root, row3, fields=self._names())
        rows = bankmod.load_rows(bank, runnermod.scorecard_path(self.root))
        self.assertEqual([r.get("attempt") for r in rows], [1, 2, 1], rows)
        refs = [runnermod.score_ref_of(r) for r in rows]
        self.assertEqual(len(set(refs)), 3, refs)

    def test_engine_version_read_from_git_and_deploy_env(self):
        """⑦ engine_version 现读 git（与 rev-parse HEAD 一致）；
        engine_deploy 环境变量现读（缺＝null，不冒充）。"""
        head = subprocess.run(["git", "-C", str(ROOT.parent), "rev-parse", "HEAD"],
                              capture_output=True, text=True).stdout.strip()
        self.assertEqual(runnermod.engine_version(), head)
        old = os.environ.pop("SIH_ENGINE_DEPLOY", None)
        try:
            self.assertIsNone(runnermod.engine_deploy())
            os.environ["SIH_ENGINE_DEPLOY"] = "deploy-20261204"
            self.assertEqual(runnermod.engine_deploy(), "deploy-20261204")
        finally:
            if old is not None:
                os.environ["SIH_ENGINE_DEPLOY"] = old
        # git 读不出（不是仓的目录）＝null，不冒充。
        self.assertIsNone(runnermod.engine_version(self.tmp / "not-a-repo"))

    def test_score_row_has_all_new_columns(self):
        """⑧ 成绩行新列齐全（兜底闭集两份一致）；ts_end＝落账时戳；新列可空。"""
        self.assertEqual(runnermod.SCORECARD_FIELDS,
                         runnermod.scorecard_fields(bankmod.load_bank()))
        for name in NEW_FIELDS:
            self.assertIn(name, runnermod.SCORECARD_FIELDS, name)
        bank = bankmod.load_bank()
        row = runnermod._score_row(qid="probe/mini", question=bank.question("self/slugify"),
                                   rounds=1, tokens_in=1, tokens_out=0,
                                   verdict="pass", sid="a", diff="", reason="r",
                                   abort_kind=None, wall=1.0, provider="scripted",
                                   model="scripted-model", lineage="s0",
                                   diff_bytes=12, coverage_class="judged",
                                   failure_class="judged", judged_nodes=2)
        self.assertEqual(set(row), set(runnermod.SCORECARD_FIELDS), row)
        self.assertEqual(row["ts_end"], row["ts"], row)
        self.assertEqual(row["provider"], "scripted", row)
        self.assertEqual(row["lineage"], "s0", row)
        self.assertEqual(row["judged_nodes"], 2, row)
        self.assertTrue(row["engine_version"], row)     # 现读 git，必有值
        # 没给的可空列如实 null（不猜）。
        bare = runnermod._score_row(qid="probe/mini",
                                    question=bank.question("self/slugify"),
                                    rounds=0, tokens_in=0, tokens_out=0,
                                    verdict="fail", sid="", diff="", reason="r",
                                    abort_kind=None, wall=0.0)
        self.assertIsNone(bare["provider"], bare)
        self.assertIsNone(bare["lineage"], bare)
        self.assertIsNone(bare["judged_nodes"], bare)

    def test_append_score_denormalizes_coverage_columns(self):
        """⑧b 原始层自带覆盖两列（coverage_class／failure_class）——落账即定，
        读侧不靠覆盖账反推也能看。"""
        bank = bankmod.load_bank()
        row = runnermod._score_row(qid="probe/mini", question=bank.question("self/slugify"),
                                   rounds=1, tokens_in=1, tokens_out=0,
                                   verdict="fail", sid="a", diff="", reason="[env] x",
                                   abort_kind=None, wall=1.0,
                                   coverage_class="environment_error",
                                   failure_class="env")
        runnermod.append_score(self.root, row, fields=self._names(),
                               coverage={"coverage_class": "environment_error",
                                         "failure_class": "env"})
        rows = bankmod.load_rows(bank, runnermod.scorecard_path(self.root))
        self.assertEqual(rows[0].get("coverage_class"), "environment_error", rows)
        self.assertEqual(rows[0].get("failure_class"), "env", rows)
        # 覆盖账也落了一条（配对 score_ref 一致）。
        cov_path = runnermod.coverage_ledger_path(self.root)
        cov_rows = [json.loads(line) for line in
                    cov_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertEqual(cov_rows[0]["score_ref"],
                         runnermod.score_ref_of(rows[0]), cov_rows)


class ScorecardTimelineCliTest(ScoreDatasetBase):
    """⑨：`sih bench scorecard --timeline`——只读投影，JSON 末行同构。"""

    def test_cli_timeline_is_read_only_and_json_shaped(self):
        self._write_raw(self._row(question="probe/mini", verdict="fail",
                                  session_id="a", lineage="s0",
                                  ts="2026-12-03T10:00:00+0800",
                                  engine_version="aaaa"))
        self._write_raw(self._row(question="probe/mini", verdict="pass",
                                  session_id="b", lineage="s0",
                                  ts="2026-12-03T11:00:00+0800",
                                  engine_version="aaaa"))
        ref_a = runnermod.score_ref_of(self._row(
            question="probe/mini", verdict="fail", session_id="a", lineage="s0",
            ts="2026-12-03T10:00:00+0800", engine_version="aaaa"))
        ref_b = runnermod.score_ref_of(self._row(
            question="probe/mini", verdict="pass", session_id="b", lineage="s0",
            ts="2026-12-03T11:00:00+0800", engine_version="aaaa"))
        self._write_coverage(ref_a, "environment_error", failure_class="env",
                             session_id="a")
        self._write_coverage(ref_b, "judged", failure_class="judged",
                             session_id="b")
        ledger_before = runnermod.scorecard_path(self.root).read_bytes()
        cov_before = runnermod.coverage_ledger_path(self.root).read_bytes()
        lines: list[str] = []
        rc = climod.main(["scorecard", "--timeline", "--root", str(self.root)],
                         out=lines.append)
        self.assertEqual(rc, 0, lines)
        # 只读：两本账字节不变。
        self.assertEqual(runnermod.scorecard_path(self.root).read_bytes(),
                         ledger_before)
        self.assertEqual(runnermod.coverage_ledger_path(self.root).read_bytes(),
                         cov_before)
        # 末行单行 JSON，同构数据在场。
        last = json.loads(lines[-1])
        self.assertEqual(last["tool"], "bench", last)
        self.assertEqual(last["status"], "ok", last)
        detail = last["detail"]
        self.assertIn("question_results", detail)
        self.assertIn("groups", detail)
        official = [r for r in detail["question_results"]
                    if r["question"] == "probe/mini"][0]
        self.assertEqual(official["verdict"], "pass", official)
        self.assertEqual(official["attempts"], 2, official)
        # 官方行的覆盖读数＝**官方那一局**的覆盖（按 score_ref 对覆盖账——
        # 判定 fail 那局的环境错误留在这题的尝试史里，不冒充到官方行）。
        self.assertEqual(official["coverage_class"], "judged", official)
        group = detail["groups"][0]
        self.assertEqual(group["questions"], 1, group)
        self.assertEqual(group["passed"], 1, group)
        self.assertEqual(group["attempts"], 2, group)
        self.assertEqual(group["engine_version"], "aaaa", group)
        self.assertEqual(group["date"], "2026-12-03", group)
        self.assertEqual(group["coverage_judged"], 1, group)
        self.assertEqual(group["coverage_total"], 1, group)


if __name__ == "__main__":
    unittest.main()

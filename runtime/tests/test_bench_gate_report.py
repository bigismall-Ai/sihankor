"""跑批日报投影（bench-gate-report）——考题先写后码（铁律七）：先落考题、跑出红，再写实现转绿。

五组考题（照施工图 experiments/exp-honest-ledger-SPEC.md）：

  ⑦ 三桶拆分：时戳形合／键不在／键在但为 null／键在但非日期／缺秒形——逐行断言桶归类，
     形不合的逐件点名（不吞账）；
  ⑧ 亮旗不静默：字段闭集含时戳键而 no_date 非空→亮旗（存量债可见，不另造特例）；
  ⑨ 闭集单一事实源：投影件源码零终态／出路字面量；改册子里的终态闭集，投影的计数
     键随变（不认死常量）；
  ⑩ 重放确定性：同一本账双跑，输出逐字节同；
  ⑪ 零外部源：账目录旁摆干扰件，输出零变化（只读两本账）。

跑法：cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests -p 'test_bench_gate_report.py'
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
sys.path.insert(0, str(REPO / "py"))
sys.path.insert(0, str(RUNTIME))

from bench import bank as bankmod        # noqa: E402
from bench import report as reportmod    # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

#: 探针题库（判据闭集与成绩账字段闭集现读；终态映射段供跑批器用）。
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
skip_terminals = ["pending", "awaiting_input"]
verdicts = ["pass", "fail", "aborted", "rejected", "pending", "awaiting_input"]

[terminals]
states = { pending = "pending", awaiting_input = "pending_input" }
"""

MINI_QUESTION = """\
[question]
id = "probe/mini"
source = { origin = "self:probe", license = "MIT", fingerprint = "sha256:deadbeef" }
category = "bugfix_nodes"
enabled = true

[question.judge]
gate = "nodes_pass"
fail_to_pass = ["test_calc.py::TestAdd::test_add"]

[question.env]
form = "local-venv"
repo_url = "file:///probe/mini"
base_commit = "0000000000000000000000000000000000000000"
install_cmd = "true"

[task]
text = "calc.add 应做加法，现在做的是减法。"
"""


def _write_mini_bank(root: Path, *, verdicts: list[str] | None = None,
                     scorecard_fields: list[str] | None = None) -> Path:
    """写一份探针题库；`verdicts`／`scorecard_fields` 可覆盖（闭集随册子变）。

    预算口径批搭车件（2026-11-15）补刀：[terminals] 终态名（映射键）必须 ∈
    [run].verdicts（装载即验，越集＝拒载）——verdicts 收窄时本夹具的终态面
    （skip_terminals／states）随册收窄，映射不许空（states 空表＝既有拒载口径），
    收窄集里至少要留一个终态名。
    """
    book_dir = root / "questions"
    book_dir.mkdir(parents=True, exist_ok=True)
    (book_dir / "mini.toml").write_text(MINI_QUESTION, encoding="utf-8")
    body = MINI_SCHEMA
    if verdicts is not None:
        body = body.replace(
            'verdicts = ["pass", "fail", "aborted", "rejected", "pending", "awaiting_input"]',
            "verdicts = " + json.dumps(list(verdicts)))
        keep = [n for n in ("pending", "awaiting_input") if n in verdicts]
        body = body.replace(
            'skip_terminals = ["pending", "awaiting_input"]',
            "skip_terminals = " + json.dumps(keep))
        engine_keys = {"pending": "pending", "awaiting_input": "pending_input"}
        states = "{ " + ", ".join(
            f'{n} = "{engine_keys[n]}"' for n in keep) + " }"
        body = body.replace(
            'states = { pending = "pending", awaiting_input = "pending_input" }',
            "states = " + states)
    if scorecard_fields is not None:
        body = body.replace(
            'scorecard_fields = ["question", "round", "tokens", "tokens_in", "tokens_out", "verdict", "source", "wall_seconds", "session_id", "diff", "reason", "abort_kind", "ts"]',
            "scorecard_fields = " + json.dumps(list(scorecard_fields)))
    path = root / "bank.toml"
    path.write_text(body
                    + '\n[[question]]\nid = "probe/mini"\nbook = "questions/mini.toml"\n',
                    encoding="utf-8")
    return path


class ReportBase(unittest.TestCase):
    """共用地盘：临时账目录 ＋ 探针题库 ＋ 一本成绩账。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="bench-report-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.root = self.tmp / "bench"
        self.root.mkdir(parents=True, exist_ok=True)
        self.bank_path = _write_mini_bank(self.tmp)
        self.bank = bankmod.load_bank(self.bank_path)

    def _write_ledger(self, name: str, rows: list[dict]) -> Path:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n"
                                for row in rows), encoding="utf-8")
        return path

    def _report(self, **kwargs) -> dict:
        return reportmod.build_report(self.root, bank_path=self.bank_path, **kwargs)


class ThreeBucketSplit(ReportBase):
    """⑦ 三桶拆分：日期桶／缺键桶／形不合桶（逐件点名）。"""

    def _mixed_rows(self) -> list[dict]:
        return [
            {"question": "probe/a", "verdict": "pass", "abort_kind": None,
             "ts": "2026-11-14T10:00:00+0800"},
            {"question": "probe/b", "verdict": "fail"},                       # 键不在
            {"question": "probe/c", "verdict": "fail", "ts": None},           # 键在值为 null
            {"question": "probe/d", "verdict": "fail", "ts": "not-a-date"},   # 形不合
            {"question": "probe/e", "verdict": "fail", "ts": "2026-11-14T10:00+0800"},
        ]

    def test_rows_land_in_three_buckets(self):
        self._write_ledger("scorecard.ndjson", self._mixed_rows())
        report = self._report()
        section = report["ledgers"]["scorecard"]
        self.assertEqual(section["total"], 5, section)
        self.assertEqual(section["by_date"], {"2026-11-14": 1}, section)
        self.assertEqual(section["no_date"], 1, section)
        self.assertEqual(section["ts_malformed"], 3, section)

    def test_malformed_rows_are_named_one_by_one(self):
        self._write_ledger("scorecard.ndjson", self._mixed_rows())
        report = self._report()
        section = report["ledgers"]["scorecard"]
        named = section["malformed_rows"]
        self.assertEqual(len(named), 3, section)
        lines = sorted(int(row["line"]) for row in named)
        self.assertEqual(lines, [3, 4, 5], named)

    def test_gate_ledger_split_too(self):
        self._write_ledger("gate.ndjson", [
            {"id": "probe/a", "ts": "2026-11-14T10:00:00+0800"},
            {"id": "probe/b"},
        ])
        report = self._report()
        section = report["ledgers"]["gate"]
        self.assertEqual(section["total"], 2, section)
        self.assertEqual(section["by_date"], {"2026-11-14": 1}, section)
        self.assertEqual(section["no_date"], 1, section)
        self.assertEqual(section["ts_malformed"], 0, section)


class FlagsNotSilent(ReportBase):
    """⑧ 亮旗不静默：字段闭集含时戳键而 no_date 非空→亮旗。"""

    def test_no_date_non_empty_raises_flag(self):
        self._write_ledger("scorecard.ndjson", [{"question": "probe/b", "verdict": "fail"}])
        report = self._report()
        flags = report["ledgers"]["scorecard"]["flags"]
        self.assertTrue(any("no_date" in str(flag) for flag in flags),
                        f"存量债不亮旗＝静默吞账：{flags}")

    def test_no_flag_when_timestamp_column_not_in_closed_set(self):
        """字段闭集不含时戳键→不亮旗（政策件说了算，不另造特例）。"""
        fields = ["question", "round", "tokens", "tokens_in", "tokens_out", "verdict",
                  "source", "wall_seconds", "session_id", "diff", "reason", "abort_kind"]
        path = _write_mini_bank(self.tmp / "no-ts", scorecard_fields=fields)
        self._write_ledger("scorecard.ndjson", [{"question": "probe/b", "verdict": "fail"}])
        report = reportmod.build_report(self.root, bank_path=path)
        flags = report["ledgers"]["scorecard"]["flags"]
        self.assertFalse(any("no_date" in str(flag) for flag in flags), flags)


class ClosedSetSingleSource(ReportBase):
    """⑨ 闭集单一事实源：投影件源码零字面量；册子改闭集，计数键随变。"""

    def test_report_source_has_no_closed_set_literals(self):
        src = (PATHS.get("runtime_bench") / "report.py").read_text(encoding="utf-8")
        for literal in ("verdict", "action"):
            self.assertNotIn(literal, src,
                             f"投影件源码里写了闭集字面量 {literal!r}——闭集现读数据件")

    def test_count_keys_follow_the_book(self):
        self._write_ledger("scorecard.ndjson", [
            {"question": "probe/a", "verdict": "pass"},
            {"question": "probe/b", "verdict": "fail"},
        ])
        report = self._report()
        bucket = report["ledgers"]["scorecard"]["counts"]["verdicts"]
        self.assertEqual(sorted(bucket), ["aborted", "awaiting_input", "fail",
                                          "pass", "pending", "rejected"], bucket)

    def test_changing_book_closed_set_changes_count_keys(self):
        # 预算口径批搭车件（2026-11-15）补刀：[terminals] 终态名必须 ∈ verdicts
        # （装载即验）——收窄集里保留 pending 这一个终态名，映射不空、键照样随册
        # 收窄（6 → 3，「计数轴随册变」的意图不变）。
        self._write_ledger("scorecard.ndjson", [
            {"question": "probe/a", "verdict": "pass"},
            {"question": "probe/b", "verdict": "fail"},
        ])
        path = _write_mini_bank(self.tmp / "narrow",
                                verdicts=["pass", "fail", "pending"])
        report = reportmod.build_report(self.root, bank_path=path)
        bucket = report["ledgers"]["scorecard"]["counts"]["verdicts"]
        self.assertEqual(sorted(bucket), ["fail", "pass", "pending"], bucket)


class DeterministicAndSealed(ReportBase):
    """⑩ 重放确定性；⑪ 零外部源。"""

    def test_same_ledger_twice_same_bytes(self):
        self._write_ledger("scorecard.ndjson", [
            {"question": "probe/a", "verdict": "pass", "ts": "2026-11-14T10:00:00+0800"},
            {"question": "probe/b", "verdict": "fail"},
        ])
        first = json.dumps(self._report(), ensure_ascii=False, sort_keys=True)
        second = json.dumps(self._report(), ensure_ascii=False, sort_keys=True)
        self.assertEqual(first, second)

    def test_decoy_files_next_to_ledgers_change_nothing(self):
        self._write_ledger("scorecard.ndjson", [
            {"question": "probe/a", "verdict": "pass", "ts": "2026-11-14T10:00:00+0800"},
            {"question": "probe/b", "verdict": "fail"},
        ])
        before = json.dumps(self._report(), ensure_ascii=False, sort_keys=True)
        # 干扰件：账目录旁摆别的件（补丁面、旧账备份、随手写的 ndjson……）。
        (self.root / "scorecard.ndjson.bak").write_text(
            json.dumps({"question": "probe/x", "verdict": "pass"}) + "\n", encoding="utf-8")
        (self.root / "other.ndjson").write_text(
            json.dumps({"question": "probe/y", "verdict": "fail"}) + "\n", encoding="utf-8")
        patches = self.root / "patches"
        patches.mkdir(parents=True, exist_ok=True)
        (patches / "probe__a.diff").write_text("diff --git a/x b/x\n", encoding="utf-8")
        after = json.dumps(self._report(), ensure_ascii=False, sort_keys=True)
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()

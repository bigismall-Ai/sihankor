"""官方判卷桥考题（批⑬）——引擎产补丁、官方包出分。

被考的那块：`bench/swebench/official_grade.py`（数据面桥）＋ `sih grade` 命令面
接线。**判卷语义不在这里考**（官方包原样判；我们不写一行「怎么算过」）。

八组考题（照工单七条 ＋ 会话目录面补一组）：

  ① make_predictions：diff 全文进 `model_patch`／`instance_id` 去考场前缀／
     空补丁跳过不写行；
  ② run_official：argv 逐项断言（`--dataset_name`／`--predictions_path`／
     `--run_id`／`--max_workers`／`--instance_ids`）；官方包缺席时报错文案含
     安装命令（且**不代装**）；
  ③ read_report：官方 report JSON → resolved 映射正确；未判清单如实；
  ④ cli `sih grade` 冒烟：三段（make_predictions → run_official → read_report）
     串起来（全链 stub）；
  ⑤ 网络两条路都落参数：`--local-dataset`（本地数据集当 `--dataset_name`）／
     `HF_ENDPOINT`（镜像端点环境变量）；
  ⑥ predictions JSONL 行序稳定（按题号排序——可重入）；
  ⑦ 引擎版本号进 `model_name_or_path`；
  ⑧ 会话目录面：题号从账本现读（`source_hyp`），补丁从同级补丁面取。

官方 harness 全程 **stub subprocess**（录 argv 不真跑）——真包真判卷交考场机。

跑法：cd <repo> && env PYTHONPATH=src python3 -m unittest discover \
      -s tests -p "test_official_grade.py" -v
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bench.swebench import official_grade as og      # noqa: E402
from sihruntime import __version__ as ENGINE_VERSION  # noqa: E402
# 待开口：sihruntime 的函数级读面（Engine／Session／Ledger／Gateway／Artifacts／
# devices／providers／context／workorder 等）无命令口——CLI 注册表只有「runtime」
# 行（runtime/bin/sih，总台转发面），没有按设备分列的子命令；待设备开口
# 「可传仓根与账路的分设备命令口」。
from sihruntime import cli as sihcli                 # noqa: E402

#: 一段像样的统一 diff（官方 harness 的 model_patch 形）。
DIFF_A = """diff --git a/astropy/astropy/modeling/fitting.py b/astropy/astropy/modeling/fitting.py
index 1111111..2222222 100644
--- a/astropy/astropy/modeling/fitting.py
+++ b/astropy/astropy/modeling/fitting.py
@@ -1,3 +1,3 @@
-    old = 1
+    new = 2
"""

DIFF_B = """diff --git a/django/django/db/models/fields/__init__.py b/django/django/db/models/fields/__init__.py
index 3333333..4444444 100644
--- a/django/django/db/models/fields/__init__.py
+++ b/django/django/db/models/fields/__init__.py
@@ -10,3 +10,3 @@
-    old = 3
+    new = 4
"""


class _FakeProc:
    """假 subprocess 结果（录 argv，不真跑）。"""

    def __init__(self, returncode: int = 0, stdout: str = "", stderr: str = ""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


class OfficialGradeTestBase(unittest.TestCase):
    """共用夹具（临时成绩册／补丁面／假 harness）。"""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    # ── 夹具件 ──────────────────────────────────────────────────────────
    def _write(self, path: Path, text: str) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def _scorecard(self, rows: list[dict]) -> Path:
        path = self.root / "scorecard.ndjson"
        with path.open("w", encoding="utf-8") as handle:
            for row in rows:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        return path

    def _patch_file(self, name: str, body: str) -> Path:
        return self._write(self.root / "patches" / name, body)

    def _fake_harness(self, returncode: int = 0):
        """假官方 harness（录 argv ＋ env；不真跑）。"""
        calls: list[dict] = []

        def _run(argv, **kwargs):
            calls.append({"argv": list(argv), "kwargs": kwargs})
            return _FakeProc(returncode=returncode, stdout="official ok\n")

        return calls, mock.patch.object(og.subprocess, "run", _run)

    def _fake_report(self, run_id: str, model_name: str, report: dict) -> Path:
        """官方报告（官方布局：logs/run_evaluation/<run_id>/<model>/report.json）。"""
        return self._write(self.root / "logs" / "run_evaluation" / run_id
                           / model_name / "report.json",
                           json.dumps(report, indent=2))


class TestMakePredictions(OfficialGradeTestBase):
    """① make_predictions：diff 全文进 model_patch／instance_id 去前缀／空补丁跳过。"""

    def test_diff_full_text_and_instance_id_stripped(self) -> None:
        pa = self._patch_file("swebench-verified__astropy__astropy-12907.diff", DIFF_A)
        card = self._scorecard([
            {"question": "swebench-verified/astropy__astropy-12907",
             "verdict": "pass", "diff": str(pa)},
        ])
        out = self.root / "predictions.jsonl"
        made = og.make_predictions(card, out)
        self.assertEqual(made["written"], 1)
        row = json.loads(out.read_text(encoding="utf-8").strip())
        # instance_id＝官方原 id（去考场前缀）
        self.assertEqual(row["instance_id"], "astropy__astropy-12907")
        self.assertNotIn("swebench-verified/", row["instance_id"])
        # model_patch＝diff **全文**（一字不改）
        self.assertEqual(row["model_patch"], DIFF_A)
        self.assertIn("diff --git", row["model_patch"])
        self.assertIn("+    new = 2", row["model_patch"])

    def test_empty_patch_skipped_no_line(self) -> None:
        empty = self._patch_file("swebench-verified__astropy__astropy-12907.diff", "")
        card = self._scorecard([
            {"question": "swebench-verified/astropy__astropy-12907",
             "verdict": "fail", "diff": str(empty)},
            {"question": "swebench-verified/django__django-10973",
             "verdict": "fail", "diff": ""},
            {"question": "swebench-verified/matplotlib__matplotlib-13989",
             "verdict": "fail", "diff": str(self.root / "nope.diff")},
        ])
        out = self.root / "predictions.jsonl"
        made = og.make_predictions(card, out)
        # 官方口径：没交补丁＝自动 fail，**不占 predictions 行**
        self.assertEqual(made["written"], 0)
        self.assertEqual(out.read_text(encoding="utf-8"), "")
        self.assertEqual(len(made["skipped"]), 3)
        reasons = "、".join(row["reason"] for row in made["skipped"])
        self.assertIn("空补丁", reasons)
        self.assertIn("不在场", reasons)

    def test_terminal_row_wins(self) -> None:
        """终局口径：同一题多轮行取**最后一行**（append-only 成绩账）。"""
        pa = self._patch_file("swebench-verified__astropy__astropy-12907.diff", DIFF_A)
        pb = self._patch_file("swebench-verified__django__django-10973.diff", DIFF_B)
        card = self._scorecard([
            {"question": "swebench-verified/astropy__astropy-12907", "diff": str(pa)},
            {"question": "swebench-verified/django__django-10973", "diff": str(pb)},
            {"question": "swebench-verified/django__django-10973", "diff": ""},
        ])
        out = self.root / "predictions.jsonl"
        made = og.make_predictions(card, out)
        ids = [row["instance_id"] for row in made["rows"]]
        self.assertEqual(ids, ["astropy__astropy-12907"])
        self.assertEqual(len(made["skipped"]), 1)

    def test_instance_filter_only_selected(self) -> None:
        pa = self._patch_file("a.diff", DIFF_A)
        pb = self._patch_file("b.diff", DIFF_B)
        card = self._scorecard([
            {"question": "swebench-verified/astropy__astropy-12907", "diff": str(pa)},
            {"question": "swebench-verified/django__django-10973", "diff": str(pb)},
        ])
        out = self.root / "predictions.jsonl"
        made = og.make_predictions(card, out, instance_ids=["django__django-10973"])
        self.assertEqual([row["instance_id"] for row in made["rows"]],
                         ["django__django-10973"])


class TestRunOfficial(OfficialGradeTestBase):
    """② run_official：argv 逐项断言；官方包缺席时报错带安装命令。"""

    def test_argv_item_by_item(self) -> None:
        calls, patcher = self._fake_harness()
        with mock.patch.object(og, "swebench_installed", lambda: True), patcher:
            result = og.run_official("/tmp/preds.jsonl", run_id="run-42",
                                     max_workers=8,
                                     instance_ids=["astropy__astropy-12907"],
                                     work_dir=self.root)
        argv = calls[0]["argv"]
        self.assertEqual(argv[0:3], [sys.executable, "-m",
                                     "swebench.harness.run_evaluation"])
        self.assertIn("--predictions_path", argv)
        self.assertEqual(argv[argv.index("--predictions_path") + 1], "/tmp/preds.jsonl")
        self.assertEqual(argv[argv.index("--dataset_name") + 1],
                         "princeton-nlp/SWE-bench_Verified")
        self.assertEqual(argv[argv.index("--run_id") + 1], "run-42")
        self.assertEqual(argv[argv.index("--max_workers") + 1], "8")
        self.assertIn("--instance_ids", argv)
        self.assertEqual(argv[argv.index("--instance_ids") + 1], "astropy__astropy-12907")
        self.assertEqual(result["returncode"], 0)
        self.assertEqual(result["run_id"], "run-42")
        # 无 --instance_ids 时不出现该参数（官方面按需给）
        calls2, patcher2 = self._fake_harness()
        with mock.patch.object(og, "swebench_installed", lambda: True), patcher2:
            og.run_official("/tmp/preds.jsonl", run_id="r", work_dir=self.root)
        self.assertNotIn("--instance_ids", calls2[0]["argv"])

    def test_missing_package_raises_with_install_command(self) -> None:
        """官方包缺席→报错带 `pip install swebench`；**不代装**（不跑 pip）。"""
        pip_calls: list[dict] = []

        def _run(argv, **kwargs):
            pip_calls.append({"argv": list(argv)})
            return _FakeProc(returncode=0)

        with mock.patch.object(og, "swebench_installed", lambda: False), \
                mock.patch.object(og.subprocess, "run", _run):
            with self.assertRaises(og.OfficialGradeError) as ctx:
                og.run_official("/tmp/preds.jsonl", run_id="r", work_dir=self.root)
        message = str(ctx.exception)
        self.assertIn("pip install swebench", message)
        self.assertIn("swebench", message)
        # 不代装：没有跑过任何 pip
        self.assertEqual([c for c in pip_calls if "pip" in " ".join(c["argv"])], [])

    def test_install_path_is_explicit_subcommand(self) -> None:
        """装包面独立（`--install` 真装）——argv 是 pip 装 swebench。"""
        calls, patcher = self._fake_harness(returncode=0)
        with patcher:
            result = og.install_swebench()
        self.assertIn("pip", " ".join(result["argv"]))
        self.assertIn("install", result["argv"])
        self.assertIn("swebench", result["argv"])
        self.assertTrue(result["installed"])

    def test_predictions_suffix_guard(self) -> None:
        """官方 `get_predictions_from_file` 只吃 .json／.jsonl——不合即红。"""
        with mock.patch.object(og, "swebench_installed", lambda: True):
            with self.assertRaises(og.OfficialGradeError) as ctx:
                og.run_official("/tmp/preds.txt", run_id="r", work_dir=self.root)
        self.assertIn(".json", str(ctx.exception))


class TestReadReport(OfficialGradeTestBase):
    """③ read_report：官方 report JSON → resolved 映射；未判清单如实。"""

    def test_resolved_mapping_and_unjudged(self) -> None:
        run_id = "run-7"
        model = og.default_model_name()
        self._fake_report(run_id, model, {
            "dataset_name": "princeton-nlp/SWE-bench_Verified",
            "total_instances": 3, "submitted_instances": 2,
            "completed_instances": 2, "resolved_instances": 1,
            "resolved_ids": ["astropy__astropy-12907"],
            "unresolved_ids": ["django__django-10973"],
            "error_ids": [], "empty_patch_ids": [], "unstopped_ids": [],
            "completed_ids": ["astropy__astropy-12907", "django__django-10973"],
            "model_name_or_path": model,
        })
        rep = og.read_report(run_id, ["astropy__astropy-12907", "django__django-10973",
                                      "pydata__xarray-3993"],
                             work_dir=self.root)
        self.assertTrue(rep["resolved"]["astropy__astropy-12907"])
        self.assertFalse(rep["resolved"]["django__django-10973"])
        # 未判：官方报告里根本没有这些题
        self.assertEqual(rep["unjudged"], ["pydata__xarray-3993"])
        self.assertEqual(rep["resolved_count"], 1)
        self.assertEqual(rep["total"], 3)
        # 只读官方的数——官方计数原样带回
        self.assertEqual(rep["official"]["resolved_instances"], 1)
        self.assertEqual(rep["official"]["total_instances"], 3)

    def test_report_missing_is_error(self) -> None:
        with self.assertRaises(og.OfficialGradeError) as ctx:
            og.read_report("no-such-run", ["astropy__astropy-12907"], work_dir=self.root)
        self.assertIn("no-such-run", str(ctx.exception))

    def test_current_official_layout_results_json(self) -> None:
        """当前官方 main 的布局：`logs/evaluation/<run_id>/results.json`
        （官方 `constants.py` 的 RUN_EVALUATION_LOG_DIR ＋ `reporting.py`
        的 `make_run_report`）。"""
        run_id = "run-current"
        model = og.default_model_name()
        self._write(self.root / "logs" / "evaluation" / run_id / "results.json",
                    json.dumps({
                        "total_instances": 2, "submitted_instances": 2,
                        "completed_instances": 2, "resolved_instances": 1,
                        "resolved_ids": ["astropy__astropy-12907"],
                        "unresolved_ids": ["django__django-10973"],
                        "error_ids": [], "empty_patch_ids": [],
                        "incomplete_ids": ["pydata__xarray-3993"],
                        "completed_ids": ["astropy__astropy-12907",
                                          "django__django-10973"],
                        "schema_version": 2,
                    }, indent=2))
        rep = og.read_report(run_id, ["astropy__astropy-12907", "django__django-10973",
                                      "pydata__xarray-3993"], work_dir=self.root)
        self.assertTrue(rep["resolved"]["astropy__astropy-12907"])
        self.assertFalse(rep["resolved"]["django__django-10973"])
        self.assertEqual(rep["unjudged"], ["pydata__xarray-3993"])
        self.assertEqual(rep["resolved_count"], 1)

    def test_per_instance_report_fallback(self) -> None:
        """汇总不在场时，逐题官方报告作兜底（仍只读官方写的 `resolved` 字段）。"""
        run_id = "run-per-instance"
        model = og.default_model_name()
        base = self.root / "logs" / "evaluation" / run_id / model
        self._write(base / "astropy__astropy-12907" / "report.json",
                    json.dumps({"astropy__astropy-12907": {"resolved": True}}))
        self._write(base / "django__django-10973" / "report.json",
                    json.dumps({"django__django-10973": {"resolved": False}}))
        rep = og.read_report(run_id, ["astropy__astropy-12907", "django__django-10973",
                                      "pydata__xarray-3993"], work_dir=self.root)
        self.assertEqual(rep["source"], "per-instance")
        self.assertTrue(rep["resolved"]["astropy__astropy-12907"])
        self.assertFalse(rep["resolved"]["django__django-10973"])
        self.assertEqual(rep["unjudged"], ["pydata__xarray-3993"])
        self.assertEqual(rep["resolved_count"], 1)


class TestCliGrade(OfficialGradeTestBase):
    """④ cli `sih grade` 冒烟：三段串起来（全链 stub）。"""

    def test_cli_grade_chain(self) -> None:
        card = self._scorecard([
            {"question": "swebench-verified/astropy__astropy-12907", "diff": "x.diff"},
        ])
        order: list[str] = []

        def _fake_make(source, out_path, **kwargs):
            order.append("make")
            Path(out_path).parent.mkdir(parents=True, exist_ok=True)
            Path(out_path).write_text(json.dumps(
                {"instance_id": "astropy__astropy-12907", "model_patch": DIFF_A,
                 "model_name_or_path": og.default_model_name()},
                ensure_ascii=False) + "\n", encoding="utf-8")
            return {"out_path": str(out_path), "source": "scorecard",
                    "model_name_or_path": og.default_model_name(), "written": 1,
                    "skipped": [], "rows": [{"instance_id": "astropy__astropy-12907"}],
                    "instance_ids": ["astropy__astropy-12907"]}

        def _fake_run(predictions_path, **kwargs):
            order.append("run")
            self.assertEqual(kwargs.get("run_id"), "cli-run")
            return {"argv": ["python", "-m", "swebench.harness.run_evaluation"],
                    "returncode": 0, "output": "", "network_route": "default",
                    "dataset_name": "princeton-nlp/SWE-bench_Verified", "report_path": ""}

        def _fake_read(run_id, instances, **kwargs):
            order.append("read")
            return {"resolved": {i: True for i in instances}, "unjudged": [],
                    "resolved_count": len(instances), "total": len(instances),
                    "report_path": "/tmp/x/report.json", "report": {}, "official": {}}

        buf = io.StringIO()
        with mock.patch.object(og, "make_predictions", _fake_make), \
                mock.patch.object(og, "run_official", _fake_run), \
                mock.patch.object(og, "read_report", _fake_read):
            with contextlib.redirect_stdout(buf):
                code = sihcli.main(["grade", str(card), "--run-id", "cli-run",
                                    "--work-dir", str(self.root)])
        text = buf.getvalue()
        self.assertEqual(code, 0)
        self.assertEqual(order, ["make", "run", "read"])
        self.assertIn("resolved 1/1", text)
        self.assertIn("astropy__astropy-12907", text)

    def test_cli_grade_help_exits_zero(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            with self.assertRaises(SystemExit) as ctx:
                sihcli.main(["grade", "--help"])
        self.assertEqual(ctx.exception.code, 0)


class TestNetworkRoutes(OfficialGradeTestBase):
    """⑤ 网络两条路都落参数：`--local-dataset` ／ `HF_ENDPOINT`。"""

    def test_local_dataset_route(self) -> None:
        calls, patcher = self._fake_harness()
        local = self.root / "swebench_verified.parquet"
        local.write_bytes(b"PAR1")
        with mock.patch.object(og, "swebench_installed", lambda: True), patcher:
            result = og.run_official("/tmp/preds.jsonl", run_id="r",
                                     local_dataset=str(local), work_dir=self.root)
        argv = calls[0]["argv"]
        self.assertEqual(argv[argv.index("--dataset_name") + 1], str(local))
        self.assertEqual(result["network_route"], "local-dataset")
        self.assertEqual(result["dataset_name"], str(local))

    def test_hf_endpoint_route(self) -> None:
        calls, patcher = self._fake_harness()
        with mock.patch.object(og, "swebench_installed", lambda: True), patcher:
            result = og.run_official("/tmp/preds.jsonl", run_id="r",
                                     hf_endpoint=og.DEFAULT_HF_ENDPOINT,
                                     work_dir=self.root)
        env = calls[0]["kwargs"]["env"]
        self.assertEqual(env.get("HF_ENDPOINT"), "https://hf-mirror.com")
        self.assertEqual(result["network_route"], "hf-endpoint")
        # 本地路与镜像路都不给时：数据集名仍是官方名，网络路＝default
        calls2, patcher2 = self._fake_harness()
        with mock.patch.object(og, "swebench_installed", lambda: True), patcher2:
            result2 = og.run_official("/tmp/preds.jsonl", run_id="r", work_dir=self.root)
        self.assertEqual(result2["network_route"], "default")
        argv2 = calls2[0]["argv"]
        self.assertEqual(argv2[argv2.index("--dataset_name") + 1],
                         "princeton-nlp/SWE-bench_Verified")


class TestStableOrdering(OfficialGradeTestBase):
    """⑥ predictions JSONL 行序稳定（按题号排序——可重入）。"""

    def test_order_and_reentrancy(self) -> None:
        pa = self._patch_file("a.diff", DIFF_A)
        pb = self._patch_file("b.diff", DIFF_B)
        pc = self._patch_file("c.diff", DIFF_A.replace("new = 2", "new = 9"))
        card = self._scorecard([
            {"question": "swebench-verified/pydata__xarray-3993", "diff": str(pc)},
            {"question": "swebench-verified/astropy__astropy-12907", "diff": str(pa)},
            {"question": "swebench-verified/django__django-10973", "diff": str(pb)},
        ])
        out1 = self.root / "p1.jsonl"
        out2 = self.root / "p2.jsonl"
        og.make_predictions(card, out1)
        og.make_predictions(card, out2)
        text1 = out1.read_text(encoding="utf-8")
        self.assertEqual(text1, out2.read_text(encoding="utf-8"))   # 可重入
        ids = [json.loads(line)["instance_id"]
               for line in text1.strip().splitlines()]
        self.assertEqual(ids, sorted(ids))
        self.assertEqual(ids, ["astropy__astropy-12907", "django__django-10973",
                                "pydata__xarray-3993"])


class TestModelName(OfficialGradeTestBase):
    """⑦ 引擎版本号进 `model_name_or_path`。"""

    def test_engine_version_in_model_name(self) -> None:
        pa = self._patch_file("a.diff", DIFF_A)
        card = self._scorecard([
            {"question": "swebench-verified/astropy__astropy-12907", "diff": str(pa)},
        ])
        out = self.root / "p.jsonl"
        og.make_predictions(card, out)
        row = json.loads(out.read_text(encoding="utf-8").strip())
        self.assertIn(ENGINE_VERSION, row["model_name_or_path"])
        self.assertEqual(og.engine_version(), ENGINE_VERSION)
        self.assertEqual(og.default_model_name(), f"sih-runtime-{ENGINE_VERSION}")

    def test_instance_id_helper(self) -> None:
        self.assertEqual(og.official_instance_id("swebench-verified/astropy__astropy-12907"),
                         "astropy__astropy-12907")
        self.assertEqual(og.official_instance_id("astropy__astropy-12907"),
                         "astropy__astropy-12907")


class TestSessionsSource(OfficialGradeTestBase):
    """⑧ 会话目录面：题号从账本现读（source_hyp），补丁从同级补丁面取。"""

    def test_sessions_dir_source(self) -> None:
        sessions = self.root / "sessions"
        sid = "sess-abc"
        self._write(sessions / sid / "ledger.ndjson", json.dumps({
            "type": "workorder.sealed",
            "payload": {"source_hyp": "bench:swebench-verified/astropy__astropy-12907"},
        }) + "\n")
        self._patch_file("swebench-verified__astropy__astropy-12907.diff", DIFF_A)
        out = self.root / "p.jsonl"
        made = og.make_predictions(sessions, out)
        self.assertEqual(made["source"], "sessions")
        self.assertEqual(made["written"], 1)
        row = json.loads(out.read_text(encoding="utf-8").strip())
        self.assertEqual(row["instance_id"], "astropy__astropy-12907")
        self.assertEqual(row["model_patch"], DIFF_A)

    def test_smoke_filter_helper(self) -> None:
        ids = og.smoke_instance_ids()
        self.assertEqual(len(ids), 20)
        self.assertIn("astropy__astropy-12907", ids)
        self.assertEqual(og.resolve_instance_filter("smoke20"), ids)
        self.assertEqual(og.resolve_instance_filter("a,b"), ["a", "b"])
        self.assertIsNone(og.resolve_instance_filter(""))
        self.assertIsNone(og.resolve_instance_filter("all"))


if __name__ == "__main__":
    unittest.main()

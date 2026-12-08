#!/usr/bin/env python3
"""真机运行时 CLI 面自测（test_runtime_cli_grade）——`sih grade` 主入口接线。

为什么有这一面：「sih grade」这条命令的**主入口在真机运行时**
（runtime/sihruntime/cli.py 的 cmd_grade）——它把「造卷 → 真跑 → 读报告」
三段串起来。该断言原在 runtime/tests/test_official_grade.py（判卷面自己的考题面）
里直 import 真机运行时——那是一对 cross 对（真机运行时只作参照系、断言的被测
对象是运行时自己的主入口接线——设计件 device-openings-design.md §3.3 栏三第七对，
归 runtime 自测面）：断言搬到这里（owner＝runtime/sihruntime）。

判卷面那侧（bench 的 official_grade）**本件不 import**：cmd_grade 内部按名 import
`bench.swebench.official_grade`，本件用**同名替身模块**注入 sys.modules（替身只
当「被串的那三段」，记录调用序）——断言的是运行时主入口的接线，不是判卷面本身。

跑法（导入环境由命令/runner 给，本文件不改 sys.path）：
    cd runtime && env PYTHONPATH=.:../py python3 -m unittest tests.test_runtime_cli_grade
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

import sihruntime.cli as sihcli  # noqa: E402  真机运行时的命令行主入口（本件被测面）

#: 一段像样的统一 diff（替身造卷时写进 predictions——同 test_official_grade 的样本）。
DIFF_A = """diff --git a/astropy/astropy/modeling/fitting.py b/astropy/astropy/modeling/fitting.py
index 3333333..4444444 100644
--- a/astropy/astropy/modeling/fitting.py
+++ b/astropy/astropy/modeling/fitting.py
@@ -10,3 +10,3 @@
-    old = 3
+    new = 4
"""


def _fake_grade_module(order: list[str]) -> types.ModuleType:
    """判卷面同名替身模块：三段各记一笔调用序（不真跑官方包）。"""
    mod = types.ModuleType("bench.swebench.official_grade")
    mod.DEFAULT_WORK_DIR = "/tmp"
    mod.DEFAULT_DATASET = "princeton-nlp/SWE-bench_Verified"

    def _default_model_name() -> str:
        return "sih-runtime-fake"

    def _resolve_instance_filter(only: str):
        return [] if not only else [x for x in only.split(",") if x]

    def _make_predictions(source, out_path, **kwargs):
        order.append("make")
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        Path(out_path).write_text(json.dumps(
            {"instance_id": "astropy__astropy-12907", "model_patch": DIFF_A,
             "model_name_or_path": _default_model_name()},
            ensure_ascii=False) + "\n", encoding="utf-8")
        return {"out_path": str(out_path), "source": "scorecard",
                "model_name_or_path": _default_model_name(), "written": 1,
                "skipped": [], "rows": [{"instance_id": "astropy__astropy-12907"}],
                "instance_ids": ["astropy__astropy-12907"]}

    def _run_official(predictions_path, **kwargs):
        order.append("run")
        assert kwargs.get("run_id") == "cli-run", kwargs
        return {"argv": ["python", "-m", "swebench.harness.run_evaluation"],
                "returncode": 0, "output": "", "network_route": "default",
                "dataset_name": "princeton-nlp/SWE-bench_Verified", "report_path": ""}

    def _read_report(run_id, instances, **kwargs):
        order.append("read")
        return {"resolved": {i: True for i in instances}, "unjudged": [],
                "resolved_count": len(instances), "total": len(instances),
                "report_path": "/tmp/x/report.json", "report": {}, "official": {}}

    mod.default_model_name = _default_model_name
    mod.resolve_instance_filter = _resolve_instance_filter
    mod.make_predictions = _make_predictions
    mod.run_official = _run_official
    mod.read_report = _read_report
    return mod


class RuntimeCliGradeTest(unittest.TestCase):
    """`sih grade` 主入口接线：四段全链（造卷 → 真跑 → 读报告 → 出分）。"""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def _scorecard(self, rows: list[dict]) -> Path:
        path = self.root / "scorecard.ndjson"
        with path.open("w", encoding="utf-8") as handle:
            for row in rows:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        return path

    def test_cli_grade_chain(self) -> None:
        """三段串起来且序不错：造卷 → 真跑 → 读报告；出分行带 instance_id。"""
        card = self._scorecard([
            {"question": "swebench-verified/astropy__astropy-12907", "diff": "x.diff"},
        ])
        order: list[str] = []
        buf = io.StringIO()
        with mock.patch.dict(sys.modules,
                             {"bench.swebench.official_grade": _fake_grade_module(order)}):
            with contextlib.redirect_stdout(buf):
                code = sihcli.main(["grade", str(card), "--run-id", "cli-run",
                                    "--work-dir", str(self.root)])
        text = buf.getvalue()
        self.assertEqual(code, 0)
        self.assertEqual(order, ["make", "run", "read"])
        self.assertIn("resolved 1/1", text)
        self.assertIn("astropy__astropy-12907", text)

    def test_cli_grade_help_exits_zero(self) -> None:
        """用法面：`sih grade --help` 退 0（不回退成红）。"""
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            with self.assertRaises(SystemExit) as ctx:
                sihcli.main(["grade", "--help"])
        self.assertEqual(ctx.exception.code, 0)


if __name__ == "__main__":
    unittest.main()

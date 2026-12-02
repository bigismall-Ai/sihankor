"""真机运行时门（runtime-tests）——环境读数可辨：python／zstd 两格如实。

覆盖（3 例）：
  ① 正例：门 JSON detail 带 python／zstd 两键，zstd＝blobstore.zstd_available() 实值；
  ② 负例：blobstore.zstd_backend 返回 None 时 zstd=false 如实（门不崩、不改判）；
  ③ 守门：钉面 run_one 判红时门仍 reject（本批只补环境，不改判定逻辑与退出码语义）。

子进程面打桩（load_pin／run_one）只在本件内做替身：本件验的是门 JSON 的
环境读数与退出码语义，不把 46 件钉面再跑一遍（真跑由门本身的验收读数覆盖）。
"""
from __future__ import annotations

import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
sys.path.insert(0, str(REPO / "py"))
sys.path.insert(0, str(RUNTIME))

import runtime_tests as rt  # noqa: E402
from sihruntime import blobstore  # noqa: E402

PIN = "runtime/tests/test_lease.py"


def _run_gate(argv: list[str]) -> tuple[int, dict]:
    """跑门（打桩在调用方），取 stdout 末行单行 JSON 与退出码。"""
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = rt.main(argv)
    lines = [ln for ln in buf.getvalue().splitlines() if ln.strip()]
    return code, json.loads(lines[-1])


class EnvReadings(unittest.TestCase):
    def test_detail_has_python_and_zstd(self):
        with (
            mock.patch.object(rt, "load_pin", return_value=([PIN], [])),
            mock.patch.object(rt, "run_one", return_value=(True, "")),
        ):
            code, doc = _run_gate([])
        self.assertEqual(code, 0)
        self.assertEqual(doc["status"], "ok")
        self.assertEqual(doc["detail"]["python"], sys.version.split()[0])
        self.assertIsInstance(doc["detail"]["zstd"], bool)
        self.assertIs(doc["detail"]["zstd"], bool(blobstore.zstd_available()))

    def test_zstd_false_when_backend_missing(self):
        with (
            mock.patch.object(rt, "load_pin", return_value=([PIN], [])),
            mock.patch.object(rt, "run_one", return_value=(True, "")),
            mock.patch.object(blobstore, "zstd_backend", return_value=None),
        ):
            code, doc = _run_gate([])
            self.assertIs(doc["detail"]["zstd"], False)
        self.assertEqual(code, 0)
        self.assertEqual(doc["status"], "ok")

    def test_failed_pin_still_rejects(self):
        with (
            mock.patch.object(rt, "load_pin", return_value=([PIN], [])),
            mock.patch.object(rt, "run_one", return_value=(False, "boom")),
        ):
            code, doc = _run_gate([])
        self.assertEqual(code, 1)
        self.assertEqual(doc["status"], "reject")
        self.assertEqual(doc["detail"]["failed"], [PIN])
        self.assertIn("python", doc["detail"])
        self.assertIn("zstd", doc["detail"])

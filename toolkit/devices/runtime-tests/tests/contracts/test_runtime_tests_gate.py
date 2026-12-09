"""真机运行时门（runtime-tests）——环境读数可辨：python／zstd 两格如实。

覆盖（4 例）：
  ① 正例：门 JSON detail 带 python／zstd 两键，zstd＝门自己的环境读数（rt.env_readings）实值；
  ② 负例：zstd 后端缺席（真机制：SIH_BLOBSTORE_NO_ZSTD=1）时 zstd=false 如实（门不崩、不改判）；
  ③ 守门：钉面 run_one 判红时门仍 reject（本批只补环境，不改判定逻辑与退出码语义）；
  ④ 复现性：run_one 的 PATH 首段钉成门自己的解释器目录——子测试里裸 `python3`
     （如 test_health 的确认命令）命中同一解释器，`import tomllib` 必过。

子进程面打桩（load_pin／run_one／subprocess.run）只在本件内做替身：本件验的是
门 JSON 的环境读数、PATH 钉法与退出码语义，不把 46 件钉面再跑一遍（真跑由门本
身的验收读数覆盖）。
"""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock


import runtime_tests as rt  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")
# 指针：zstd 可用性的真身（sihruntime.blobstore）——门这侧经**本设备自己的读面**
# 取（rt.env_readings()：门 JSON 的 python／zstd 两格就是它给的），本件不再
# import sihruntime（那是一对 cross 对：真机运行时只作参照系、断言的被测对象
# 是门自己的环境读数——设计件 device-openings-design.md §3.3 栏三第八对，
# 归 runtime 自测面）。blobstore 那侧的「后端缺席 ⇒ zstd=false」在运行时自己的
# 自测面（runtime/tests/test_ctx_batch59_blobstore.py）。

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
        self.assertIs(doc["detail"]["zstd"], rt.env_readings()["zstd"],
                      "门报的 zstd 必须与环境读数同值（门的两格就是 env_readings 给的）")

    def test_zstd_false_when_backend_missing(self):
        """zstd 后端缺席时门如实报 zstd=false——门不崩、不改判。

        后端缺席走**真机制**（blobstore 的 SIH_BLOBSTORE_NO_ZSTD=1 环境位，
        非打桩）：门这侧只验「环境读数说 false ⇒ 门就报 false」。
        """
        with (
            mock.patch.object(rt, "load_pin", return_value=([PIN], [])),
            mock.patch.object(rt, "run_one", return_value=(True, "")),
            mock.patch.dict(os.environ, {"SIH_BLOBSTORE_NO_ZSTD": "1"}, clear=False),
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


class RunOnePathPin(unittest.TestCase):
    def test_path_head_pins_gate_interpreter(self):
        """run_one 的 PATH 首段＝sys.executable 父目录；子进程裸 python3 同解释器。"""
        seen: dict = {}

        def fake_run(cmd, **kwargs):
            seen["env"] = dict(kwargs["env"])
            return subprocess.CompletedProcess(cmd, 0, "OK", "")

        with mock.patch.object(rt.subprocess, "run", new=fake_run):
            ok, _ = rt.run_one(PIN)
        self.assertTrue(ok)
        path = seen["env"]["PATH"]
        self.assertEqual(path.split(os.pathsep)[0], str(Path(sys.executable).parent))
        probe = subprocess.run(
            ["python3", "-c", "import sys, tomllib; print(sys.version.split()[0])"],
            env=seen["env"], capture_output=True, text=True, timeout=120)
        self.assertEqual(probe.returncode, 0, probe.stdout + probe.stderr)
        self.assertEqual(probe.stdout.strip(), sys.version.split()[0])


class OwnerTableColumnAlignment(unittest.TestCase):
    """装表硬校验：行字段数 ≠ 表头字段数即红（列与列错位不许悄悄读过）。"""

    def _table(self, tmp: Path, body: str) -> Path:
        table = tmp / "ownership.csv"
        table.write_text(
            "path,owner,kind,current_runner,target_owner,evidence,notes,"
            "classification_status,import_keys,dispatch\n" + body,
            encoding="utf-8")
        return table

    def test_misaligned_row_is_rejected(self):
        """负例：`import_keys` 里的逗号没加引号 → 整行右移一格 → 装表即红。"""
        with tempfile.TemporaryDirectory() as tds:
            tmp = Path(tds)
            table = self._table(tmp, "alpha/beta.py,zeta/eta.py,unit,,,,e,m,desk_src,pathreg_src,selftest\n")
            out = tmp / "m.json"
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = rt.gen_manifest(owner_table=table, out=out)
            self.assertEqual(code, 1)
            self.assertFalse(out.exists())
            self.assertIn("字段数", buf.getvalue())

    def test_aligned_row_is_accepted(self):
        """正例：同一行加引号 → 字段数对上 → 装表绿。"""
        with tempfile.TemporaryDirectory() as tds:
            tmp = Path(tds)
            table = self._table(
                tmp, 'alpha/beta.py,zeta/eta.py,unit,,,,e,m,"desk_src,pathreg_src",selftest\n')
            out = tmp / "m.json"
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = rt.gen_manifest(owner_table=table, out=out)
            self.assertEqual(code, 0, buf.getvalue())
            doc = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(doc["entries"]["alpha/beta.py"]["import_keys"],
                             ["desk_src", "pathreg_src"])

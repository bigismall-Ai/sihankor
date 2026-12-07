#!/usr/bin/env python3
"""首写入口（tools/ledger_first_write.py）的考题。

钉的是 ZCode 2026-12-07 抽核出的那一处：命令里用 `python3 -c 'import enforcement_registry …'`
时导入路径第一位是**当前目录**，从仓根照抄即 `ModuleNotFoundError`。本件把导入路径绑到
**本文件位置**，所以从任何目录跑都成立。

三条：
  1. 从**仓根之外**的目录跑（cwd=/tmp 类），不带授权旗 → 必须走到写闸、被拒（exit 1），
     stdout 末行 JSON 的 error 是 LedgerError 一类，**绝不能是 ModuleNotFoundError**；
     —— 这一条同时证「导入路径已绑好」与「无旗即拒」。
  2. 从仓根跑同一条 → 同上（cwd 不影响结果）。
  3. 多给一个参数 → exit 2（用法错），且不落盘。

断言「不落盘」靠的是：库先造好（含种子行），跑完逐字节比对 sha 不变。
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]          # 仓根
ENTRY = ROOT / "tools" / "ledger_first_write.py"
PY = sys.executable


def _run(cwd: Path, args: list[str], extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    env = {
        "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    # 刻意**不设** PYTHONPATH：本件要自证不依赖它。
    env.pop("PYTHONPATH", None)
    if extra_env:
        env.update(extra_env)
    return subprocess.run([PY, str(ENTRY), *args], cwd=str(cwd), env=env,
                          capture_output=True, text=True)


def _last_json(proc: subprocess.CompletedProcess) -> dict:
    lines = [l for l in proc.stdout.strip().splitlines() if l.strip()]
    return json.loads(lines[-1]) if lines else {}


class FirstWriteEntryPoint(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory(prefix="first-write-")
        self.addCleanup(self.tmpdir.cleanup)
        self.outside = Path(self.tmpdir.name).resolve()
        # 库放在**该 HOME 下的缺省位**：写闸只对「缺省库」生效，这样才是真的在考写闸，
        # 而不是考一个不相干的库路径。
        self.phantom_db = self.outside / "home" / ".sih" / "sihankor" / "ledger.sqlite"
        self.phantom_home = self.outside / "home" / "workspaces" / "SiAgent" / "sihankor" / "ledger"
        self.phantom_db.parent.mkdir(parents=True, exist_ok=True)
        (self.outside / "home").mkdir(parents=True, exist_ok=True)
        (self.outside / "tmp").mkdir(parents=True, exist_ok=True)
        # 造一个真库（含一张真表），这样「零变化」可以逐字节比对。
        import sqlite3
        conn = sqlite3.connect(str(self.phantom_db))
        conn.execute("create table events(seq integer primary key, ts text)")
        conn.execute("insert into events(seq, ts) values (1, 'seed')")
        conn.commit()
        conn.close()
        self._seed_sha = hashlib.sha256(self.phantom_db.read_bytes()).hexdigest()
        self.env = {"SIH_LEDGER_DB": str(self.phantom_db),
                    "SIH_LEDGER_HOME": str(self.phantom_home),
                    "HOME": str(self.outside / "home"),
                    "TMPDIR": str(self.outside / "tmp")}

    def test_01_from_outside_repo_root_no_auth_is_refused_not_import_error(self) -> None:
        """cwd 在仓根之外、不带授权旗：必须走到写闸被拒，且不是 ModuleNotFoundError。"""
        proc = _run(self.outside, [], self.env)
        payload = _last_json(proc)
        self.assertEqual(proc.returncode, 1, f"应被写闸拒（exit 1）：{proc.stdout}{proc.stderr}")
        self.assertEqual(payload.get("status"), "red")
        error = str((payload.get("detail") or {}).get("error", ""))
        self.assertIn("LedgerError", error)
        self.assertNotIn("ModuleNotFoundError", proc.stdout + proc.stderr)
        self.assertNotIn("No module named", proc.stdout + proc.stderr)
        # 零写盘：幻影库路径不得出现
        # 零写盘：库逐字节未变
        self.assertEqual(hashlib.sha256(self.phantom_db.read_bytes()).hexdigest(), self._seed_sha,
                         "被拒时库必须零变化")

    def test_02_from_repo_root_same_verdict(self) -> None:
        """cwd＝仓根：与被拒口径一致（cwd 不影响结果）。"""
        proc = _run(ROOT, [], self.env)
        payload = _last_json(proc)
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(payload.get("status"), "red")
        self.assertEqual(hashlib.sha256(self.phantom_db.read_bytes()).hexdigest(), self._seed_sha)

    def test_03_too_many_args_is_usage_error(self) -> None:
        proc = _run(self.outside, ["labels", "extra"], self.env)
        self.assertEqual(proc.returncode, 2)
        payload = _last_json(proc)
        self.assertEqual(payload.get("status"), "usage")
        self.assertEqual(hashlib.sha256(self.phantom_db.read_bytes()).hexdigest(), self._seed_sha)

    def test_04_help_works_from_anywhere(self) -> None:
        proc = _run(self.outside, ["--help"], self.env)
        self.assertEqual(proc.returncode, 0)
        self.assertIn("ledger-first-write", proc.stdout)


if __name__ == "__main__":
    unittest.main()

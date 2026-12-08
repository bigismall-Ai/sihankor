#!/usr/bin/env python3
"""首写入口（tools/ledger_first_write.py）的考题。

钉两处 ZCode 2026-12-07 抽核出的问题：

  A. 命令里用 `python3 -c 'import enforcement_registry …'` 时导入路径第一位是**当前目录**，
     从仓根照抄即 `ModuleNotFoundError`。本件把导入路径绑到**本文件位置**，所以任何 cwd 都成立。
  B. 不经包装直接跑本件，双写没开，只会写库不发页——留下「库有行、页没有」
     的半截。本件在双写未开时直接退 2、零写盘。

四条：
  1. 不经包装（双写未开）、带授权旗、cwd 在仓根之外 → **退 2**，库逐字节零变化。
  2. 同上但 cwd＝仓根 → 退 2（cwd 不影响判定）。
  3. 模拟包装的环境（双写开着：会话覆盖凭票）但**不带授权旗** → 走到写闸被拒（exit 1），
     红单是 LedgerError，**绝不能是 ModuleNotFoundError**；库零变化。
  4. `--help` 从任何目录都成立。

「零写盘」的判法：库先造好并灌种子行，跑完比对 sha256。
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]          # 仓根
ENTRY = ROOT / "tools" / "ledger_first_write.py"
PY = sys.executable


def _run(cwd: Path, args: list[str], env_extra: dict[str, str]) -> subprocess.CompletedProcess:
    env = {
        "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    env.pop("PYTHONPATH", None)          # 本件要自证不依赖它
    env.update(env_extra)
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

        # 库放该 HOME 下的**缺省位**：写闸只对缺省库生效，这样才真在考写闸。
        self.home = self.outside / "home"
        self.db = self.home / ".sih" / "sihankor" / "ledger.sqlite"
        self.page_root = self.home / "workspaces" / "SiAgent" / "sihankor" / "ledger"
        self.db.parent.mkdir(parents=True, exist_ok=True)
        (self.outside / "tmp").mkdir(parents=True, exist_ok=True)
        # 页根在盘且可写（写页前置校验要它；旧口径下缺页根是「落库后发页失败」）。
        self.page_root.mkdir(parents=True, exist_ok=True)

        conn = sqlite3.connect(str(self.db))
        conn.execute("create table events(seq integer primary key, ts text)")
        conn.execute("insert into events(seq, ts) values (1, 'seed')")
        conn.commit()
        conn.close()
        self.seed_sha = hashlib.sha256(self.db.read_bytes()).hexdigest()

        self.base_env = {"HOME": str(self.home), "TMPDIR": str(self.outside / "tmp"),
                         "SIH_LEDGER_DB": str(self.db),
                         "SIH_LEDGER_HOME": str(self.page_root)}

    def _dual_write_env(self) -> dict:
        """双写开着的环境（会话覆盖凭票）——旧旗 SIH_PAGE_LEDGER 已作废（R97.1／R97.2）。"""
        return {"SIH_LEDGER_MODE_SESSION": json.dumps(
            {"write_mode": "dual_write", "ticket": "test-wrapper",
             "by": "test", "at": "2026-12-08T00:00:00Z"}, ensure_ascii=False)}

    def assert_db_untouched(self) -> None:
        self.assertEqual(hashlib.sha256(self.db.read_bytes()).hexdigest(), self.seed_sha,
                         "零写盘：库必须逐字节不变")

    def test_01_unwrapped_with_auth_from_outside_is_refused_before_writing(self) -> None:
        """不经包装、带授权旗、cwd 在仓根之外 → 退 2，一行不落。"""
        env = dict(self.base_env, SIH_LEDGER_WRITE_AUTHORIZED="1")
        proc = _run(self.outside, [], env)
        payload = _last_json(proc)
        self.assertEqual(proc.returncode, 2, f"应退 2：{proc.stdout}{proc.stderr}")
        self.assertEqual(payload.get("status"), "usage")
        self.assertIn("必须经 tools/ledger_writer.sh", payload["detail"]["reason"])
        self.assertNotIn("ModuleNotFound", proc.stdout + proc.stderr)
        self.assert_db_untouched()

    def test_02_unwrapped_from_repo_root_same_verdict(self) -> None:
        env = dict(self.base_env, SIH_LEDGER_WRITE_AUTHORIZED="1")
        proc = _run(ROOT, [], env)
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(_last_json(proc).get("status"), "usage")
        self.assert_db_untouched()

    def test_03_wrapper_env_without_auth_hits_write_fence_not_import_error(self) -> None:
        """模拟包装环境（双写已开）但缺授权旗：走到写闸被拒，且不是导入错误。"""
        # 包装环境＝双写开着（会话覆盖凭票；旧旗 SIH_PAGE_LEDGER 已作废）。
        env = dict(self.base_env, **self._dual_write_env())
        proc = _run(self.outside, [], env)
        payload = _last_json(proc)
        self.assertEqual(proc.returncode, 1, f"应被写闸拒（exit 1）：{proc.stdout}{proc.stderr}")
        self.assertEqual(payload.get("status"), "red")
        error = str((payload.get("detail") or {}).get("error", ""))
        self.assertIn("LedgerError", error)
        self.assertIn("SIH_LEDGER_WRITE_AUTHORIZED", error)
        self.assertNotIn("ModuleNotFound", proc.stdout + proc.stderr)
        self.assertNotIn("No module named", proc.stdout + proc.stderr)
        self.assert_db_untouched()

    def test_04_help_from_anywhere(self) -> None:
        proc = _run(self.outside, ["--help"], dict(self.base_env))
        self.assertEqual(proc.returncode, 0)
        self.assertIn("ledger-first-write", proc.stdout)

    def test_05_too_many_args_is_usage_error(self) -> None:
        env = dict(self.base_env, SIH_LEDGER_WRITE_AUTHORIZED="1", **self._dual_write_env())
        proc = _run(self.outside, ["label-a", "label-b"], env)
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(_last_json(proc).get("status"), "usage")
        self.assert_db_untouched()


if __name__ == "__main__":
    unittest.main()

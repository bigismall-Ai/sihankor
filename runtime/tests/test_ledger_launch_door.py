#!/usr/bin/env python3
"""总台正门 `ledger-launch` 的行为测试（子进程真跑）。

覆盖 R97.3 四件：
  ① 继承环境带旧模式旗／位置旗 ⇒ **先拒**（退 2、报旗名与改法、**不起子程序**）；
  ② 覆盖缺票／票空 ⇒ 用法错退 2；覆盖越闭集 ⇒ 用法错退 2；
  ③ 带票跑通：子程序回执带 `ledger_mode_override`；子进程 stderr 首行有留痕行；
  ④ 原样转发参数、透传退出码、不包 stdout（子程序 stdout 末行仍是子程序自己的回执）。

边界：只在临时目录里跑，**不碰生产**（不读 `/Users/moc/.sih/`、不写生产页根）；
被跑的子命令是本仓自造的临时 python 脚本（不是真写者），故不落任何账。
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
LAUNCH = REPO / "py" / "ledger_launch.py"

# 被转发的命令：**注册表里的真命令**（正门按注册表名找目标，不认路径）。
# 用 enforcement-registry 的只读子命令（scan/--help）验转发与留痕；它自己会打回执。
CHILD_CMD = "enforcement-registry"


class DoorBase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="ledger-door-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.child = CHILD_CMD

    def _run(self, args, env_extra=None):
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": str(self.root),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONPATH": str(REPO / "py"),
        }
        env.update(env_extra or {})
        return subprocess.run([sys.executable, str(LAUNCH), *args], cwd=str(REPO),
                              env=env, capture_output=True, text=True)

    def _last_json(self, proc) -> dict:
        lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
        return json.loads(lines[-1]) if lines else {}


class InheritedEnvRejectionTests(DoorBase):
    """① 继承环境带旗 ⇒ 先拒，不起子程序。"""

    def test_old_mode_flag_inherited_is_rejected(self) -> None:
        for name in ("SIH_PAGE_LEDGER", "SIH_PAGE_LEDGER_READ",
                     "SIH_SIGNOFF_PAGE_LEDGER", "SIH_SIGNOFF_PAGE_READ"):
            with self.subTest(flag=name):
                proc = self._run(["--ticket", "T-1", "--", self.child],
                                 {name: "1"})
                payload = self._last_json(proc)
                self.assertEqual(proc.returncode, 2)
                self.assertEqual(payload.get("status"), "reject")
                self.assertIn(name, payload["detail"]["flags"])
                # 不起子程序：子命令的输出不在 stdout 里。
                self.assertNotIn("\"argv\"", proc.stdout)

    def test_inherited_position_flag_is_rejected(self) -> None:
        for name in ("SIH_LEDGER_DB", "SIH_LEDGER_HOME"):
            with self.subTest(flag=name):
                proc = self._run(["--ticket", "T-1", "--", self.child],
                                 {name: str(self.root / "x")})
                payload = self._last_json(proc)
                self.assertEqual(proc.returncode, 2)
                self.assertEqual(payload.get("status"), "reject")
                self.assertIn(name, payload["detail"]["flags"])
                self.assertNotIn("\"argv\"", proc.stdout)

    def test_position_flag_via_door_option_is_accepted(self) -> None:
        proc = self._run(["--ledger-page-root", str(self.root / "pages"),
                          "--ledger-db", str(self.root / "ledger.sqlite"),
                          "--ticket", "T-1", "--", self.child, "no-such-subcommand"])
        # 位置旗经正门选项传给子程序：末行是**子命令自己的**回执（正门放行了它，
        # 退 2 是子命令的用法错，不是正门的拒）。
        payload = self._last_json(proc)
        self.assertEqual(payload.get("tool"), "enforcement-registry")
        self.assertNotIn("继承环境里有", proc.stdout + proc.stderr)
        self.assertNotEqual(payload.get("status"), "reject")


class TicketAndClosedSetTests(DoorBase):
    """② 覆盖缺票／票空／越闭集 ⇒ 用法错退 2。"""

    def test_override_without_ticket_is_usage_error(self) -> None:
        proc = self._run(["--ledger-mode", "read_mode=page_ledger", "--", self.child])
        payload = self._last_json(proc)
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(payload.get("status"), "usage")
        self.assertIn("ticket", str(payload.get("detail")))

    def test_position_option_without_ticket_is_usage_error(self) -> None:
        proc = self._run(["--ledger-page-root", str(self.root), "--", self.child])
        payload = self._last_json(proc)
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(payload.get("status"), "usage")

    def test_override_out_of_closed_set_is_usage_error(self) -> None:
        proc = self._run(["--ledger-mode", "read_mode=bogus", "--ticket", "T-1",
                          "--", self.child])
        payload = self._last_json(proc)
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(payload.get("status"), "usage")
        self.assertIn("闭集", str(payload.get("detail")))

    def test_page_only_write_mode_passes_door_after_wiring(self) -> None:
        """R98.5 接线后：`write_mode=page_ledger_only` 是合法值——正门放行（带票）。"""
        proc = self._run(["--ledger-mode", "write_mode=page_ledger_only",
                          "--ticket", "T-1", "--", self.child, "no-such-subcommand"])
        # 正门不拒：子命令收到覆盖并照常用法错退 2（末行是子命令自己的回执）。
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        payload = self._last_json(proc)
        self.assertEqual(payload.get("tool"), "enforcement-registry")
        self.assertNotIn("未接线", proc.stdout + proc.stderr)
        override = payload.get("ledger_mode_override") or {}
        self.assertEqual(override.get("write_mode"), "page_ledger_only")
        self.assertEqual(override.get("ticket"), "T-1")


class ForwardingAndTraceTests(DoorBase):
    """③ 带票跑通（留痕两处）＋④ 原样转发／透传退出码／不包 stdout。"""

    def test_ticket_override_runs_child_with_trace_and_receipt_field(self) -> None:
        proc = self._run(["--ledger-mode", "read_mode=page_ledger", "--ticket", "T-9",
                          "--", self.child, "no-such-subcommand"])
        # 子命令自身「用法错」退 2（正门透传，不改码）。
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        # 留痕一：子进程 stderr 有留痕行（求值点读到覆盖时印；行号不必是首行——
        # 子命令自己的 stderr 可能先输出）。
        stderr_lines = [ln for ln in proc.stderr.splitlines() if ln.strip()]
        trace_lines = [ln for ln in stderr_lines if "[账本模式·会话级覆盖]" in ln]
        self.assertTrue(trace_lines, f"子进程 stderr 应有留痕行：{stderr_lines}")
        self.assertIn("ticket=T-9", trace_lines[0])
        # 留痕二：子命令回执带 ledger_mode_override（子程序侧 helper 统一并入）。
        child = json.loads(proc.stdout.strip().splitlines()[-1])
        override = child.get("ledger_mode_override") or {}
        self.assertEqual(override.get("read_mode"), "page_ledger")
        # 只覆盖 read_mode 时，write_mode 沿用法源缺省（legacy_only＝今天的行为）。
        self.assertEqual(override.get("write_mode"), "legacy_only")
        self.assertEqual(override.get("ticket"), "T-9")
        # 原样转发参数：子命令收到的是 no-such-subcommand（它的用法错回执如实透出）。
        self.assertIn("enforcement-registry", proc.stdout + proc.stderr)

    def test_exit_code_passthrough(self) -> None:
        # 透传退出码：enforcement-registry 用错子命令退 2（正门照透传，不改码）。
        proc = self._run(["--ticket", "T-1", "--", self.child, "no-such-subcommand"])
        self.assertEqual(proc.returncode, 2)

    def test_stdout_not_wrapped(self) -> None:
        """子程序 stdout 末行仍是子程序自己的回执（正门不包 stdout）。"""
        proc = self._run(["--ledger-mode", "write_mode=dual_write", "--ticket", "T-1",
                          "--", self.child, "no-such-subcommand"])
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
        self.assertTrue(lines)
        last = json.loads(lines[-1])
        # 末行是**子命令自己的**回执（正门不包 stdout：没把子命令的 JSON 拆了重包）。
        self.assertEqual(last.get("tool"), "enforcement-registry")
        self.assertEqual(last.get("status"), "usage")


if __name__ == "__main__":
    unittest.main()

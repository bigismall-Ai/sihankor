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

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _ledger_mode import session_pin  # noqa: E402 形态钉住（R128.1）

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
        # R128.1：形态钉住（会话级覆盖＝登记过的唯一通道）要**进子进程**——
        # 否则被测的子程序读的是法源缺省（值支一并就翻成页账形态）。
        pinned = os.environ.get("SIH_LEDGER_MODE_SESSION")
        if pinned:
            env["SIH_LEDGER_MODE_SESSION"] = pinned
        env.update(env_extra or {})
        return subprocess.run([sys.executable, str(LAUNCH), *args], cwd=str(REPO),
                              env=env, capture_output=True, text=True)

    def _last_json(self, proc) -> dict:
        lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
        return json.loads(lines[-1]) if lines else {}

    def _capture_child_env(self, args):
        """跑正门 main() 并**截获它递给子进程的环境**（子进程不再真起）。

        为什么要有环境层断言：只断言 `_plan_page_root` 的返回值够不到「子进程环境」
        那一层（选项透传在旧路形态也写 env——那是有意裁定，须钉住原值）。
        """
        import unittest.mock
        import ledger_launch

        captured = {}

        def _fake_run(cmd, **kwargs):
            captured["cmd"] = cmd
            captured["env"] = dict(kwargs.get("env") or {})

            class _Proc:
                returncode = 0
            return _Proc()

        with unittest.mock.patch.object(ledger_launch.subprocess, "run", _fake_run):
            code = ledger_launch.main(list(args))
        return code, captured.get("env", {})


class InheritedEnvRejectionTests(DoorBase):
    def setUp(self) -> None:
        super().setUp()
        # R128.1：本类测的是**旧路**（位置旗走正门选项）⇒ 形态钉住 legacy／legacy_only
        # （值支一并时法源缺省是页账形态 ⇒ 选项与法源页根的一致性检查会红——
        # 那是页账形态的口径，不是本类要测的）。
        self._mode_pin = session_pin(read_mode="legacy", write_mode="legacy_only")
        self._mode_pin.__enter__()
        self.addCleanup(self._mode_pin.__exit__, None, None, None)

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
        # R128.1：本例钉**旧路有效形态**（值支一并时法源缺省是页账形态 ⇒ 选项与
        # 法源页根的一致性检查会红——那是页账形态的口径，不是本例要测的透传裁定）。
        pin = session_pin(read_mode="legacy", write_mode="legacy_only",
                          ticket="door-position-passthrough")
        pin.__enter__()
        self.addCleanup(pin.__exit__, None, None, None)
        option_root = str(self.root / "pages")
        proc = self._run(["--ledger-page-root", option_root,
                          "--ledger-db", str(self.root / "ledger.sqlite"),
                          "--ticket", "T-1", "--", self.child, "no-such-subcommand"])
        # 位置旗经正门选项传给子程序：末行是**子命令自己的**回执（正门放行了它，
        # 退 2 是子命令的用法错，不是正门的拒）。
        payload = self._last_json(proc)
        self.assertEqual(payload.get("tool"), "enforcement-registry")
        self.assertNotIn("继承环境里有", proc.stdout + proc.stderr)
        self.assertNotEqual(payload.get("status"), "reject")
        # 环境层（R130.3 补）：裁「显式位置旗带票即放行、原值透传」为有意行为——
        # 子进程环境里的 SIH_LEDGER_HOME／SIH_LEDGER_DB＝**选项给的值**（不是法源值；
        # 透传不看形态，法源注入才看形态）。
        code, child_env = self._capture_child_env(
            ["--ledger-page-root", option_root,
             "--ledger-db", str(self.root / "ledger.sqlite"),
             "--ticket", "T-1", "--", self.child, "no-such-subcommand"])
        self.assertEqual(code, 0)
        self.assertEqual(child_env.get("SIH_LEDGER_HOME"), option_root,
                         "显式位置旗应原值透传进子进程环境")
        self.assertEqual(child_env.get("SIH_LEDGER_DB"),
                         str(self.root / "ledger.sqlite"))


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


class ShellDelegationContract(unittest.TestCase):
    """R102.3 静态契约：正门只做「算模式、查旗、留痕」，起子程序交薄壳——
    正门不读注册表（cli_registry 零 import），薄壳路径在正门侧唯此一处。"""

    def test_door_has_no_registry_access_and_single_shell_pointer(self) -> None:
        import ast
        source = LAUNCH.read_text(encoding="utf-8")
        tree = ast.parse(source)
        imports = [n for n in ast.walk(tree)
                   if isinstance(n, (ast.Import, ast.ImportFrom))]
        for node in imports:
            names = ([a.name for a in node.names] if isinstance(node, ast.Import)
                     else [node.module or ""])
            for name in names:
                self.assertNotIn("cli_registry", name,
                                 "正门不得读注册表（R102.3：调度只在薄壳一处）")
        doc_end = tree.body[0].end_lineno or 0   # 模块 docstring 里提到薄壳不算（文档非接线）
        shell_mentions = [i for i, line in enumerate(source.splitlines(), start=1)
                          if "sih.py" in line and i > doc_end]
        self.assertEqual(len(shell_mentions), 1,
                         f"薄壳路径在正门代码侧只许出现一处：行 {shell_mentions}")
        def dotted(node):  # noqa: ANN202
            parts = []
            while isinstance(node, ast.Attribute):
                parts.append(node.attr)
                node = node.value
            if isinstance(node, ast.Name):
                parts.append(node.id)
            return ".".join(reversed(parts))

        spawn_calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
                       and dotted(n.func) == "subprocess.run"]
        self.assertEqual(len(spawn_calls), 1, "正门应恰一个起子程序点（经薄壳）")
        shell_defs = [n for n in ast.walk(tree) if isinstance(n, ast.Assign)
                      and any(getattr(t, "id", "") == "SHELL" for t in n.targets)]
        self.assertEqual(len(shell_defs), 1, "薄壳常量应恰一处声明")
        self.assertLess(shell_defs[0].lineno, spawn_calls[0].lineno,
                        "起子程序应引用薄壳常量（常量声明在起子程序之前）")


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
        # 只覆盖 read_mode 时，write_mode 沿法源现值（R98.7 值无关——不钉具体值）。
        import tomllib
        _declared = tomllib.loads((REPO / "core" / "law" / "ledger-policy.toml").read_text(
            encoding="utf-8"))["page"]["mode"]["write_mode"]
        self.assertEqual(override.get("write_mode"), _declared)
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


class EffectiveFormPageRootTests(DoorBase):
    """R126.4：页根注入按**有效形态**（法源 → 覆盖）判。

    有效形态碰页 ⇒ 取法源页根（并做一致性检查）；有效形态是旧路 ⇒ **不取不注入**
    ——否则「旧路会话」会把法源（生产）页根带进子进程。
    """

    ENV_KEYS = ("SIH_LEDGER_DB", "SIH_LEDGER_HOME", "SIH_PAGE_LEDGER",
                "SIH_PAGE_LEDGER_READ", "SIH_SIGNOFF_PAGE_LEDGER",
                "SIH_SIGNOFF_PAGE_READ", "SIH_LEDGER_MODE_SESSION")

    def _clean_env(self):
        saved = {k: os.environ.pop(k, None) for k in self.ENV_KEYS}
        self.addCleanup(lambda: [os.environ.pop(k, None) if v is None
                                 else os.environ.__setitem__(k, v)
                                 for k, v in saved.items()])

    def test_legacy_effective_form_injects_no_law_page_root(self) -> None:
        """旧路形态的有效形态 ⇒ 页根＝None（子进程环境里不得出现 SIH_LEDGER_HOME）。"""
        self._clean_env()
        import ledger_launch
        legacy = {"read_mode": "legacy", "write_mode": "legacy_only"}
        root, err = ledger_launch._plan_page_root(legacy, {})
        self.assertIsNone(err)
        self.assertIsNone(root, "旧路形态不得取法源页根（会带生产页根进沙箱会话）")

    def test_legacy_effective_form_child_env_has_no_page_root(self) -> None:
        """环境层（R130.3 补）：旧路有效形态、不给位置选项 ⇒ 起子程序的环境里
        **没有 SIH_LEDGER_HOME**（只断言 `_plan_page_root` 返回值够不到这一层）。"""
        self._clean_env()
        pin = session_pin(read_mode="legacy", write_mode="legacy_only",
                          ticket="door-legacy-env")
        pin.__enter__()
        self.addCleanup(pin.__exit__, None, None, None)
        code, child_env = self._capture_child_env(
            ["--ticket", "T-1", "--", self.child, "no-such-subcommand"])
        self.assertEqual(code, 0)
        self.assertNotIn("SIH_LEDGER_HOME", child_env,
                         "旧路有效形态不得把页根（法源生产页根）写进子进程环境")
        self.assertNotIn("SIH_LEDGER_DB", child_env)

    def test_page_effective_form_resolves_law_page_root(self) -> None:
        """页账形态的有效形态 ⇒ 取法源页根（路径串；只算路径不访问生产）。"""
        self._clean_env()
        import ledger_launch
        page = {"read_mode": "page_ledger", "write_mode": "page_ledger_only"}
        root, err = ledger_launch._plan_page_root(page, {})
        self.assertIsNone(err)
        self.assertTrue(str(root), "页账形态应取到法源页根")


if __name__ == "__main__":
    unittest.main()

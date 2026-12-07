#!/usr/bin/env python3
"""账本写者包装单测（test_ledger_writer_wrapper）——subprocess 真跑 tools/ledger_writer.sh。

覆盖面（工单交付 2 的五条自检）：
  ① `--plan` 只打印两旗、不执行子命令、退 0；
  ② 缺授权旗 → 子命令失败时人话提示出现、退出码不变；
  ③ 带 SIH_LEDGER_WRITE_AUTHORIZED=1 时提示不出现；
  ④ 包装自身不注入任何 `*_AUTHORIZED`（在子进程里 `env` 验）；
  ⑤ 参数透传（含带空格的参数）。

边界：本件只用临时目录里的假子命令（printf／python -c），**绝不开真库、不碰生产**；
环境隔离靠显式 env 传入（HOME／TMPDIR 指临时目录，不继承调用者的）。

跑法：:

    cd runtime && env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=.:../py python3 -B \\
      -m unittest tests.test_ledger_writer_wrapper -v
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
WRAPPER = REPO / "tools" / "ledger_writer.sh"
FENCE_TEXT = "生产库红停未授权写：缺 SIH_LEDGER_WRITE_AUTHORIZED=1"
HINT_MARKER = "包装提示（人话）"
WRITE_AUTH = "SIH_LEDGER_WRITE_AUTHORIZED"


class LedgerWriterWrapperTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory(prefix="ledger-writer-")
        self.addCleanup(self.tmpdir.cleanup)
        self.tmp = Path(self.tmpdir.name).resolve()

    def _env(self, **extra: str) -> dict[str, str]:
        """最小 env：HOME／TMPDIR 指临时目录；不继承调用者的授权旗与页根。"""
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": str(self.tmp / "home"),
            "TMPDIR": str(self.tmp / "tmpdir"),
        }
        (self.tmp / "home").mkdir(exist_ok=True)
        (self.tmp / "tmpdir").mkdir(exist_ok=True)
        env.update(extra)
        return env

    def _run(self, args, **kwargs) -> subprocess.CompletedProcess:
        return subprocess.run([str(WRAPPER), *args], capture_output=True, text=True,
                              env=self._env(**kwargs.pop("extra_env", {})),
                              cwd=str(self.tmp), **kwargs)

    # ── ① --plan：只打印两旗、不执行、退 0 ──
    def test_plan_prints_two_flags_and_executes_nothing(self) -> None:
        # 后面的参数一律不许被跑：用一个会写文件的命令证明它没被执行
        marker = self.tmp / "should-not-exist"
        result = self._run(["--plan", "touch", str(marker)])
        self.assertEqual(result.returncode, 0)
        self.assertFalse(marker.exists(), "--plan 不许执行子命令")
        self.assertIn("SIH_PAGE_LEDGER=1", result.stdout)
        self.assertIn("SIH_LEDGER_HOME=/Users/moc/workspaces/SiAgent/sihankor/ledger",
                      result.stdout)
        self.assertEqual(result.stderr, "")

    # ── ② 缺授权旗：子命令失败 → 人话提示出现、退出码不变 ──
    def test_hint_appears_on_fenced_failure_and_exit_code_kept(self) -> None:
        failing = f"import sys; sys.stderr.write({FENCE_TEXT!r} + chr(10)); sys.exit(7)"
        result = self._run([sys.executable, "-c", failing])
        self.assertEqual(result.returncode, 7, "包装不许改写退出码")
        self.assertIn(FENCE_TEXT, result.stderr, "原始红线原文要原样留在 stderr")
        self.assertIn(HINT_MARKER, result.stderr, "被写闸拒时必须给一句人话提示")
        self.assertIn(f"{WRITE_AUTH}=1", result.stderr, "提示里要写清怎么补授权旗")
        self.assertIn("为什么不能长期 export", result.stderr)
        self.assertIn("ledger-cutover-authorization-20261207.md", result.stderr,
                      "提示要指向授权单 §窗口")

    # ── ②-b 失败但不是写闸（不给提示，不误报） ──
    def test_no_hint_for_unrelated_failure(self) -> None:
        result = self._run([sys.executable, "-c",
                            "import sys; sys.stderr.write('普通失败' + chr(10)); sys.exit(3)"])
        self.assertEqual(result.returncode, 3)
        self.assertNotIn(HINT_MARKER, result.stderr, "非写闸失败不许挂写闸提示")

    # ── ③ 带授权旗时提示不出现 ──
    def test_hint_absent_when_write_authorized(self) -> None:
        failing = f"import sys; sys.stderr.write({FENCE_TEXT!r} + chr(10)); sys.exit(7)"
        result = self._run([sys.executable, "-c", failing],
                           extra_env={WRITE_AUTH: "1"})
        self.assertEqual(result.returncode, 7)
        self.assertIn(FENCE_TEXT, result.stderr)
        self.assertNotIn(HINT_MARKER, result.stderr,
                         "已带授权旗就不该再给「怎么补授权旗」的提示")

    # ── ④ 包装自身不注入任何 *_AUTHORIZED（子进程 env 验） ──
    def test_wrapper_injects_no_authorization_flag(self) -> None:
        dump = "import os; [print(k + '=' + v) for k, v in os.environ.items()]"
        result = self._run([sys.executable, "-c", dump])
        self.assertEqual(result.returncode, 0)
        env_lines = [line for line in result.stdout.splitlines() if "=" in line]
        names = {line.split("=", 1)[0] for line in env_lines}
        authorized = {name for name in names if name.endswith("_AUTHORIZED")}
        self.assertEqual(authorized, set(),
                         f"包装不得注入授权旗，实得：{sorted(authorized)}")
        # 模式旗必须真到位
        self.assertIn("SIH_PAGE_LEDGER=1", result.stdout)
        self.assertIn("SIH_LEDGER_HOME=/Users/moc/workspaces/SiAgent/sihankor/ledger",
                      result.stdout)
        # 清点：本件脚本源码里也不许出现授权旗赋值
        source = WRAPPER.read_text(encoding="utf-8")
        for forbidden in (f"{WRITE_AUTH}=1", "SIH_LEDGER_CUTOVER_AUTHORIZED=1",
                          "SIH_CUTOVER_EXECUTE=1"):
            self.assertNotIn(forbidden, source,
                             f"tools/ledger_writer.sh 源码里出现了 {forbidden}")

    # ── ⑤ 参数透传（含带空格的参数） ──
    def test_arguments_pass_through_including_spaces(self) -> None:
        argv_dump = ("import sys, json; print(json.dumps(sys.argv[1:], ensure_ascii=False))")
        args = ["--root", "/tmp/a b/pages", "--by", "带 空格 的名字", "尾巴-plain"]
        result = self._run([sys.executable, "-c", argv_dump, *args])
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), __import__("json").dumps(args, ensure_ascii=False),
                         "参数必须逐字透传（含空格）")

    # ── 退出码原样保留（成功路径） ──
    def test_exit_code_preserved_on_success(self) -> None:
        result = self._run([sys.executable, "-c", "print('ok'); raise SystemExit(0)"])
        self.assertEqual(result.returncode, 0)
        self.assertIn("ok", result.stdout)

    # ── 无参数＝用法错退 2（不静默空跑） ──
    def test_no_arguments_is_usage_error(self) -> None:
        result = self._run([])
        self.assertEqual(result.returncode, 2)
        self.assertIn("用法", result.stderr)

    # ── 库路护栏 ①：SIH_LEDGER_DB 未设 → 放行（正常态：走政策件缺省库） ──
    def test_db_env_unset_is_allowed(self) -> None:
        result = self._run([sys.executable, "-c", "print('ran')"])
        self.assertEqual(result.returncode, 0)
        self.assertIn("ran", result.stdout)

    # ── 库路护栏 ②：SIH_LEDGER_DB 等于生产库 → 放行 ──
    def test_db_env_pointing_to_production_is_allowed(self) -> None:
        result = self._run([sys.executable, "-c", "print('ran')"],
                           extra_env={"SIH_LEDGER_DB": "/Users/moc/.sih/sihankor/ledger.sqlite"})
        self.assertEqual(result.returncode, 0)
        self.assertIn("ran", result.stdout)

    # ── 库路护栏 ③：SIH_LEDGER_DB 指向别的库 → 退 2 且不执行子命令（防页污染生产） ──
    def test_db_env_pointing_elsewhere_refuses_to_run(self) -> None:
        marker = self.tmp / "should-not-exist-either"
        result = self._run(["touch", str(marker)],
                           extra_env={"SIH_LEDGER_DB": str(self.tmp / "copy" / "ledger.sqlite")})
        self.assertEqual(result.returncode, 2, "库路非生产时必须退 2（fail-closed）")
        self.assertFalse(marker.exists(), "被拒时不得执行任何子命令")
        self.assertIn("污染", result.stderr, "人话提示要说清这是污染不是演练")
        self.assertIn("SIH_LEDGER_DB", result.stderr)
        self.assertIn("env -u SIH_LEDGER_DB", result.stderr, "要给出走生产的正确做法")
        self.assertIn("演练", result.stderr, "要给出演练的正确做法")

    # ── 页根护栏 ④：调用方设了非生产页根 → 退 2（10:22Z 事故的负例） ──
    def test_page_root_env_pointing_elsewhere_refuses_to_run(self) -> None:
        marker = self.tmp / "should-not-exist-page"
        result = self._run(["touch", str(marker)],
                           extra_env={"SIH_LEDGER_HOME": str(self.tmp / "drill" / "pages")})
        self.assertEqual(result.returncode, 2, "页根错配时必须退 2（否则页会落进生产页根）")
        self.assertFalse(marker.exists(), "被拒时不得执行任何子命令")
        self.assertIn("SIH_LEDGER_HOME", result.stderr)
        self.assertIn("生产页根", result.stderr)
        self.assertIn("env -u SIH_LEDGER_HOME", result.stderr)

    # ── 页根护栏 ⑤：调用方把页根设成生产页根本身 → 放行 ──
    def test_page_root_env_equal_to_production_is_allowed(self) -> None:
        result = self._run([sys.executable, "-c", "print('ran')"],
                           extra_env={"SIH_LEDGER_HOME":
                                      "/Users/moc/workspaces/SiAgent/sihankor/ledger"})
        self.assertEqual(result.returncode, 0)
        self.assertIn("ran", result.stdout)


if __name__ == "__main__":
    unittest.main()

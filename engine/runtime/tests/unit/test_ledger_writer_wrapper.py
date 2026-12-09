#!/usr/bin/env python3
"""账本写者包装单测（test_ledger_writer_wrapper）——subprocess 真跑 tools/ledger_writer.sh。

覆盖面（工单交付 2 的五条自检＋2c 批演练模式）：
  ① `--plan` 只打印两旗、不执行子命令、退 0；
  ② 缺授权旗 → 子命令失败时人话提示出现、退出码不变；
  ③ 带 SIH_LEDGER_WRITE_AUTHORIZED=1 时提示不出现；
  ④ 包装自身不注入任何 `*_AUTHORIZED`（在子进程里 `env` 验），也不写生产对常量；
  ⑤ 参数透传（含带空格的参数）；
  ⑥ 2c 演练模式（SIH_LEDGER_WRITER_REHEARSAL=1）：缺任一变量退 2；库／页根不在
     演练根退 2；**符号链接指到生产库／生产页根**再解析也必须退 2（不真指生产——
     用临时目录里的哨兵路径造软链，只有「指向落点」按同样的物理解析口径判）；
     合规则尊重调用方的库／页根并放行到执行段。

边界：本件只用临时目录里的假子命令（printf／python -c），**绝不开真库、不碰生产**；
环境隔离靠显式 env 传入（HOME／TMPDIR 指临时目录，不继承调用者的）。

生产对一律从政策件现读（`_production_pair()`），本件不写真实生产路径字面量；
演练根同理从包装源码现取（`_rig_root()`）——判的是包装的边界面，不是抄一份常量。

跑法：:

    cd runtime && env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=.:../py python3 -B \\
      -m unittest tests.test_ledger_writer_wrapper -v
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)
WRAPPER = REPO / "tools" / "ledger_writer.sh"
POLICY = PATHS.get("core_law") / "ledger-policy.toml"
FENCE_TEXT = "生产库红停未授权写：缺 SIH_LEDGER_WRITE_AUTHORIZED=1"
HINT_MARKER = "包装提示（人话）"
WRITE_AUTH = "SIH_LEDGER_WRITE_AUTHORIZED"
REHEARSAL_FLAG = "SIH_LEDGER_WRITER_REHEARSAL"


def _production_pair() -> tuple[str, str]:
    """生产对（页根, 库）——从政策件现读并按**声明的 home** 展开，本件零真实路径字面量。

    刻意**不用** ``Path.home()``／``expanduser()``：那会随进程 HOME 漂（Lead 复审缺陷的
    形态），考题自己也就不许依赖环境。
    """
    doc = tomllib.loads(POLICY.read_text(encoding="utf-8"))
    production = doc["page"]["production"]
    home = production["home"]

    def expand(value: str) -> str:
        if value == "~":
            return home
        if value.startswith("~/"):
            return str(Path(home) / value[2:])
        return value

    return expand(production["page_root"]), expand(production["db_path"])


def _rig_root() -> str:
    """演练根——从包装源码现取（包装的边界面，不是抄一份常量）。"""
    text = WRAPPER.read_text(encoding="utf-8")
    match = re.search(r'rig_root="([^"]+)"', text)
    if match is None:
        raise AssertionError("包装源码里找不到 rig_root 声明")
    return match.group(1)


class WrapperBase(unittest.TestCase):
    """最小 env：HOME／TMPDIR 指临时目录；不继承调用者的授权旗与页根。"""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory(prefix="ledger-writer-")
        self.addCleanup(self.tmpdir.cleanup)
        self.tmp = Path(self.tmpdir.name).resolve()
        self.prod_home, self.prod_db = _production_pair()
        self.rig = Path(_rig_root())

    def _env(self, **extra: str) -> dict[str, str]:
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
        import tomllib
        _mode = tomllib.loads((REPO / "core" / "law" / "ledger-policy.toml").read_text(
            encoding="utf-8"))["page"]["mode"]
        # R98.7：法源值无关——包装回执照政策件现值回显，不钉具体值。
        self.assertIn("ledger_mode=policy([page.mode].write_mode="
                      f"{_mode['write_mode']})", result.stdout)
        self.assertIn(f"SIH_LEDGER_HOME={self.prod_home}", result.stdout,
                      "生产页根须与政策件现读值一致（包装不再自带常量）")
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
        # 位置旗必须真到位（页根）；**旧模式旗不再装**（已作废，R97.1／R97.2）。
        self.assertIn(f"SIH_LEDGER_HOME={self.prod_home}", result.stdout)
        self.assertNotIn("SIH_PAGE_LEDGER=1", result.stdout,
                         "旧模式旗已作废：包装不得再装它")
        # 清点：本件脚本源码里也不许出现授权旗赋值
        source = WRAPPER.read_text(encoding="utf-8")
        for forbidden in (f"{WRITE_AUTH}=1", "SIH_LEDGER_CUTOVER_AUTHORIZED=1",
                          "SIH_CUTOVER_EXECUTE=1"):
            self.assertNotIn(forbidden, source,
                             f"tools/ledger_writer.sh 源码里出现了 {forbidden}")

    # ── ④-a 生产对不随进程 HOME 漂（Lead 复审缺陷的包装侧考题） ──
    def test_production_pair_is_home_independent(self) -> None:
        """把 HOME 指到任意别处，`--plan` 报的生产对必须一字不变（按声明 home 展开）。"""
        for bogus in (str(self.tmp / "bogus-home"), "/totally/not/a/home"):
            with self.subTest(HOME=bogus):
                result = self._run(["--plan"], extra_env={"HOME": bogus})
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(f"SIH_LEDGER_HOME={self.prod_home}", result.stdout)
                self.assertIn(f"SIH_LEDGER_DB(expected)={self.prod_db}", result.stdout)

    # ── ④-b 生产对唯一出处：包装源码里零生产路径字面量 ──
    def test_wrapper_source_holds_no_production_path_literal(self) -> None:
        """生产对只有一个出处（政策件）；包装里再写一份就是「两个真相」。"""
        source = WRAPPER.read_text(encoding="utf-8")
        self.assertNotIn(self.prod_home, source,
                         "包装源码出现生产页根字面量（应从政策件现读）")
        self.assertNotIn(self.prod_db, source,
                         "包装源码出现生产库字面量（应从政策件现读）")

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

    # ── ⑥ 2c 演练模式 ────────────────────────────────────────────────────
    def _rehearsal_env(self, **extra: str) -> dict[str, str]:
        """演练模式 env：库与页根都摆进演练根（临时演练根复制其形状）。"""
        root = self._rig_subtree()
        return {
            REHEARSAL_FLAG: "1",
            "SIH_LEDGER_DB": str(root / "home" / ".sih" / "sihankor" / "ledger.sqlite"),
            "SIH_LEDGER_HOME": str(root / "workspaces" / "SiAgent" / "sihankor" / "ledger"),
            **extra,
        }

    def _outside_root(self) -> Path:
        """造一棵**确定不在演练根下**的目录（负例要用真实越界路径）。

        不能拿 self.tmp 顶替：跑批器常把 TMPDIR 指向演练根内部（比如批次目录），
        那样「越界路径」其实还在演练根里，负例就变成假红/假绿。
        """
        candidates = [Path(tempfile.gettempdir()), Path("/private/tmp"), Path("/tmp")]
        for candidate in candidates:
            physical = Path(candidate).resolve()
            if str(physical) == self.rig or self.rig in physical.parents:
                continue
            try:
                root = Path(tempfile.mkdtemp(prefix="outside-", dir=str(physical)))
            except OSError:
                continue
            self.addCleanup(_rmtree, root)
            return root
        raise AssertionError("找不到确定在演练根之外的临时目录（负例无从构造）")

    def _rig_subtree(self) -> Path:
        """在**演练根之下**建一棵临时演练树（不碰真实三件套）。

        N-04 修（2d）：唯一目录名由 ``mkdtemp`` 生成，不再用 ``self.tmp.name`` 派生——
        后者在同一批测试里必然相同，并发跑同套测试会互删彼此的子���。
        目录名仍落在 `<演练根>/_wrapper-test/` 之下（演练模式的边界面不变）。
        """
        base = self.rig / "_wrapper-test"
        base.mkdir(parents=True, exist_ok=True)
        root = Path(tempfile.mkdtemp(prefix="rig-", dir=str(base)))
        self.addCleanup(_rmtree, root)
        (root / "home" / ".sih" / "sihankor").mkdir(parents=True, exist_ok=True)
        (root / "workspaces" / "SiAgent" / "sihankor" / "ledger").mkdir(parents=True,
                                                                        exist_ok=True)
        return root

    def test_rehearsal_requires_both_variables(self) -> None:
        cases = [
            ("缺库", {"SIH_LEDGER_HOME": str(self._rig_subtree() / "workspaces" /
                                             "SiAgent" / "sihankor" / "ledger")}),
            ("缺页根", {"SIH_LEDGER_DB": str(self._rig_subtree() / "home" / ".sih" /
                                             "sihankor" / "ledger.sqlite")}),
            ("两缺", {}),
        ]
        for label, env in cases:
            with self.subTest(label=label):
                marker = self.tmp / f"nope-{label}"
                result = self._run(["touch", str(marker)],
                                   extra_env={REHEARSAL_FLAG: "1", **env})
                self.assertEqual(result.returncode, 2,
                                 f"{label}：演练模式缺变量必须退 2")
                self.assertFalse(marker.exists(), "被拒时不得执行任何子命令")
                self.assertIn("演练模式", result.stderr)

    def test_rehearsal_rejects_db_outside_rig(self) -> None:
        env = self._rehearsal_env()
        outside = self._outside_root() / "ledger.sqlite"
        env["SIH_LEDGER_DB"] = str(outside)
        marker = self.tmp / "nope-db"
        result = self._run(["touch", str(marker)], extra_env=env)
        self.assertEqual(result.returncode, 2, "库不在演练根必须退 2（污染不是演练）")
        self.assertFalse(marker.exists())
        self.assertIn("演练根", result.stderr)

    def test_rehearsal_rejects_page_root_outside_rig(self) -> None:
        env = self._rehearsal_env()
        outside = self._outside_root() / "pages"
        outside.mkdir(parents=True, exist_ok=True)
        env["SIH_LEDGER_HOME"] = str(outside)
        marker = self.tmp / "nope-root"
        result = self._run(["touch", str(marker)], extra_env=env)
        self.assertEqual(result.returncode, 2, "页根不在演练根必须退 2")
        self.assertFalse(marker.exists())
        self.assertIn("2026-12-07T10:22Z", result.stderr,
                      "页根越界要连事故也点名（人话）")

    def test_rehearsal_rejects_symlink_pointing_to_production_db(self) -> None:
        """负例①：软链**指向生产库**——解析符号链接后必须退 2。

        不真指生产：造一条哨兵软链（链接目标写成生产库的**同名形态**，落点在临时树里），
        判的是「目标解析后不落在演练根」这一条口径（与生产落点同一判据）。
        """
        root = self._rig_subtree()
        sentinel = self._outside_root() / "sentinel-real-db.sqlite"
        sentinel.write_bytes(b"")
        link = root / "home" / ".sih" / "sihankor" / "linked.sqlite"
        link.symlink_to(sentinel)   # 软链叶子在演练根里、落点在外面
        env = self._rehearsal_env()
        env["SIH_LEDGER_DB"] = str(link)
        marker = self.tmp / "nope-linked-db"
        result = self._run(["touch", str(marker)], extra_env=env)
        self.assertEqual(result.returncode, 2, "软链落点不在演练根必须退 2")
        self.assertFalse(marker.exists())
        self.assertIn("解析符号链接后的物理路径", result.stderr)

    def test_rehearsal_rejects_symlink_pointing_outside_for_page_root(self) -> None:
        root = self._rig_subtree()
        outside = self._outside_root() / "outside-pages"
        outside.mkdir()
        link = root / "workspaces" / "SiAgent" / "sihankor" / "pages-link"
        link.symlink_to(outside)
        env = self._rehearsal_env()
        env["SIH_LEDGER_HOME"] = str(link)
        marker = self.tmp / "nope-linked-root"
        result = self._run(["touch", str(marker)], extra_env=env)
        self.assertEqual(result.returncode, 2)
        self.assertFalse(marker.exists())

    def test_rehearsal_inside_rig_runs_and_respects_caller_paths(self) -> None:
        """正例：库与页根都在演练根内 → 放行到执行段，且不改写调用方的两条路径。"""
        env = self._rehearsal_env()
        dump = ("import os; print('DB=' + os.environ['SIH_LEDGER_DB']);"
                "print('HOME=' + os.environ['SIH_LEDGER_HOME']);"
                "print('SESSION=' + os.environ.get('SIH_LEDGER_MODE_SESSION',''))")
        result = self._run([sys.executable, "-c", dump], extra_env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"DB={env['SIH_LEDGER_DB']}", result.stdout,
                      "演练模式必须尊重调用方的库（不许覆盖）")
        self.assertIn(f"HOME={env['SIH_LEDGER_HOME']}", result.stdout,
                      "演练模式必须尊重调用方的页根（不许覆盖成生产页根）")
        # 旧旗 SIH_PAGE_LEDGER 已作废：包装**不再装它**；双写开否由法源 [page.mode] 段
        # 决定（演练模式下段写 dual_write 时才写会话覆盖）。
        self.assertNotIn("SIH_PAGE_LEDGER=1", result.stdout)

    def test_rehearsal_plan_reports_rehearsal_mode(self) -> None:
        env = self._rehearsal_env()
        result = self._run(["--plan", "touch", str(self.tmp / "never")], extra_env=env)
        self.assertEqual(result.returncode, 0)
        self.assertIn("SIH_LEDGER_WRITER_REHEARSAL=1", result.stdout)
        self.assertIn(f"SIH_LEDGER_DB(rehearsal)={env['SIH_LEDGER_DB']}", result.stdout)

    def test_rehearsal_off_keeps_production_guard(self) -> None:
        """关（缺省）＝旧口径：副本库＋副本页根仍退 2（2c 之前的行为一字不变）。"""
        marker = self.tmp / "nope-off"
        result = self._run(["touch", str(marker)],
                           extra_env={REHEARSAL_FLAG: "0",
                                      "SIH_LEDGER_DB": str(self.tmp / "c.sqlite"),
                                      "SIH_LEDGER_HOME": str(self.tmp / "p")})
        self.assertEqual(result.returncode, 2, "关时仍只认生产那一对")
        self.assertFalse(marker.exists())


def _rmtree(path: Path) -> None:
    if not path.exists():
        return
    for child in sorted(path.rglob("*"), reverse=True):
        if child.is_symlink() or child.is_file():
            child.unlink()
        elif child.is_dir():
            child.rmdir()
    path.rmdir()


if __name__ == "__main__":
    unittest.main()

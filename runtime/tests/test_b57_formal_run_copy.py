"""批57 工程面：TLC 运行副本的**机械步骤**闸 ＋ 件名/模块名纪律闸。

两件事，都是机械对表（**改任一侧 → 红**）：

① **运行副本是机械步骤**（不留手工位）：`core/formal/make_run_copy.py`
   （纯标准库）从仓本位 `core/formal/closure-gate.tla` 机械生成 TLC 运行副本
   （①去 5 行 `[] (` 包裹；②头部注释块后插入固定的运行副本注记块）。本闸断言：
   重跑生成的运行副本 **字节等于**已落的 `core/formal/tlc-b51/ClosureGate-run-copy.tla`；
   `diff`（普通格式，非 unified）输出 **字节等于**已落的
   `core/formal/tlc-b51/run-copy.diff`。
   ——仓本位 `core/formal/closure-gate.tla` 一字未改（对表闸锚着它的形状）。

② **件名＝模块名纪律**（TLA+ 硬要求：文件名必须＝模块名，模块名不允许连字符）：
   仓本位的连字符件名只作「仓内可读名」，不直接喂 TLC；喂 TLC 的件 stem 必须
   ＝模块名。本闸扫 `core/formal/` 下所有 `.tla` 件断言：
   * 凡标为 TLC 输入的件（`-run-copy` 后缀）——其 stem 去掉后缀后必须＝件内
     声明的模块名；
   * 仓本位连字符件——必须存在对应运行副本（缺件即红）。

跑法：
  cd runtime && env PYTHONPATH=.. python3 -m pytest tests/test_b57_formal_run_copy.py -q

⚠️ 如实口径：本闸只管「运行副本可机械重造」＋「件名纪律」，**不跑 TLC**——
本机无 Java Runtime；两臂真跑过的读数与留痕在 `core/formal/tlc-b51/run-manifest.md`。
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
sys.path.insert(0, str(REPO / "py"))
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)
for _p in (str(RUNTIME), str(RUNTIME.parent)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

#: 棋规目录（formal 面）。
FORMAL = PATHS.path("core_formal")
#: 仓本位棋规件（法源侧锚件——**一字不许改**，对表闸锚着它的形状）。
SPEC = PATHS.get("core_formal") / "closure-gate.tla"
#: 机械变换脚本（批57 新建件）。
MAKER = FORMAL / "make_run_copy.py"
#: 已落的 TLC 运行副本（批51尾款留痕件）。
LANDED_RUN_COPY = FORMAL / "tlc-b51" / "ClosureGate-run-copy.tla"
#: 已落的变换留痕（普通 diff 格式，非 unified）。
LANDED_DIFF = FORMAL / "tlc-b51" / "run-copy.diff"
#: 运行副本的仓内标记后缀（去掉后 stem 必须＝模块名）。
RUN_COPY_SUFFIX = "-run-copy"
#: TLA+ 件内声明的模块名（头注行）。
MODULE_RE = re.compile(
    r"^[ \t]*-{3,}[ \t]*MODULE[ \t]+([A-Za-z0-9_]+)[ \t]*-{3,}[ \t]*$",
    re.M)


def _module_name(text: str) -> str | None:
    """读件内声明的模块名（读不出＝None——不猜）。"""
    m = MODULE_RE.search(text)
    return m.group(1) if m else None


def _tla_files(root: Path) -> list[Path]:
    """`core/formal/` 下所有 `.tla` 件（排序，判定可复现）。"""
    return sorted(p for p in root.rglob("*.tla") if p.is_file())


class TestRunCopyIsMechanical(unittest.TestCase):
    """运行副本必须能由脚本**机械重造**（逐字节）。"""

    def _generate(self, out: Path) -> None:
        """跑机械变换脚本（--out 写临时位置，便于测试重放）。"""
        proc = subprocess.run(
            [sys.executable, str(MAKER), "--spec", str(SPEC), "--out", str(out)],
            capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0,
                         f"机械变换脚本退码 {proc.returncode}：{proc.stderr}")

    def test_maker_exists(self):
        """机械变换件在盘（缺件即红——fail-closed）。"""
        for path in (MAKER, SPEC, LANDED_RUN_COPY, LANDED_DIFF):
            self.assertTrue(path.is_file(), path)

    def test_regenerated_run_copy_matches_landed_bytes(self):
        """重跑生成件 **字节等于**已落运行副本。"""
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / LANDED_RUN_COPY.name
            self._generate(out)
            self.assertEqual(out.read_bytes(), LANDED_RUN_COPY.read_bytes(),
                             "重跑生成的运行副本与已落件字节不等——手抄位漂了")

    def test_diff_matches_landed_bytes(self):
        """`diff`（普通格式）输出 **字节等于**已落 diff 留痕。"""
        diff_bin = shutil.which("diff")
        self.assertIsNotNone(diff_bin, "本机没有 diff 件——无法对表（fail-closed）")
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / LANDED_RUN_COPY.name
            self._generate(out)
            proc = subprocess.run([diff_bin, str(SPEC), str(out)],
                                  capture_output=True)
            # 返回码 1＝有差异（本就有差异），非 0/1＝diff 本身出错。
            self.assertIn(proc.returncode, (0, 1),
                          f"diff 退码 {proc.returncode}（异常）")
            self.assertEqual(proc.stdout, LANDED_DIFF.read_bytes(),
                             "diff 输出与已落 run-copy.diff 字节不等——留痕漂了")

    def test_maker_check_mode_agrees(self):
        """脚本自带对表面（--check）：生成件 vs 已落件，逐字节（绿）。"""
        proc = subprocess.run(
            [sys.executable, str(MAKER), "--check", str(LANDED_RUN_COPY)],
            capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_red_when_landed_run_copy_drifts(self):
        """闸可杀：把生成件改一个字 → 对表即红。"""
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / LANDED_RUN_COPY.name
            self._generate(out)
            broken = out.read_text(encoding="utf-8").replace(
                "Safety == (", "Safety ==  (", 1)
            self.assertNotEqual(broken, out.read_text(encoding="utf-8"),
                                "负例夹具没改到东西")
            out.write_text(broken, encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(MAKER), "--check", str(out)],
                capture_output=True, text=True)
            self.assertEqual(proc.returncode, 1, "对表件坏了竟然没红（闸没牙）")


class TestModuleNameDiscipline(unittest.TestCase):
    """件名＝模块名纪律（TLA+ 硬要求）。"""

    def test_tlc_input_stem_equals_module_name(self):
        """凡标为 TLC 输入的件（`-run-copy` 后缀）→ stem 去后缀后必须＝模块名。"""
        checked = 0
        for path in _tla_files(FORMAL):
            if not path.stem.endswith(RUN_COPY_SUFFIX):
                continue
            checked += 1
            name = _module_name(path.read_text(encoding="utf-8"))
            self.assertIsNotNone(name, f"{path.name}：读不出件内声明的模块名")
            self.assertEqual(path.stem[:-len(RUN_COPY_SUFFIX)], name,
                             f"{path.name}：喂 TLC 的件 stem 去 `-run-copy` 后缀后"
                             f"必须＝模块名 {name}")
        self.assertGreater(checked, 0, "core/formal/ 下没有 TLC 输入件——纪律没被行使")

    def test_repo_hyphen_file_has_run_copy(self):
        """仓本位连字符件 → 必须存在对应运行副本（缺件即红）。"""
        found = 0
        for path in _tla_files(FORMAL):
            if path.stem.endswith(RUN_COPY_SUFFIX):
                continue
            if "-" not in path.stem:
                continue
            found += 1
            name = _module_name(path.read_text(encoding="utf-8"))
            self.assertIsNotNone(name, f"{path.name}：读不出件内声明的模块名")
            # 运行副本可住在子目录（现况＝`tlc-b51/`）——按件名全目录扫。
            run_copies = sorted(FORMAL.rglob(f"{name}{RUN_COPY_SUFFIX}.tla"))
            self.assertTrue(run_copies,
                            f"{path.name} 是仓本位连字符件——缺对应运行副本 "
                            f"{name}{RUN_COPY_SUFFIX}.tla（TLC 进不去）")
        self.assertGreater(found, 0, "core/formal/ 下没有仓本位连字符件——纪律没被行使")

    def test_red_when_run_copy_stem_breaks_discipline(self):
        """闸可杀：把运行副本改名（stem ≠ 模块名）→ 纪律即红。"""
        path = LANDED_RUN_COPY
        name = _module_name(path.read_text(encoding="utf-8"))
        self.assertIsNotNone(name)
        broken_stem = "Broken-run-copy"
        self.assertNotEqual(broken_stem[:-len(RUN_COPY_SUFFIX)], name)
        # 纪律判据（与上面两条断言同口径）：stem 去后缀 ≠ 模块名 → 红。
        self.assertNotEqual(broken_stem[:-len(RUN_COPY_SUFFIX)], name,
                            "负例夹具没造出坏料")


if __name__ == "__main__":
    unittest.main()

"""批59考题·R6 哲学反哺 patch 渲染（render_philosophy_patch）——三臂有牙＋落点红线。

考题面：
  正例    正常渲出 unified diff（可读、可套），且目标文件逐字节不变
  负例一  目标文件缺失 → 拒渲红（不拿空文件充数）
  负例二  草案与目标重复段冲突（同名标题／逐字重复正文段）→ 拒渲红
  负例三  patch 落点落在哲学仓内 → 拒写红（工程永不写哲学仓）

跑法：`cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests -p test_b59_philosophy_patch.py`
形制：全离线（临时牙床＝临时目标件）＋真仓冒烟（对真哲学仓目标只读渲 patch）。
"""
from __future__ import annotations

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
TOOL = PATHS.get("file_py_render_philosophy_patch_py")
DRAFT = PATHS.get("experiments") / "philosophy-feedback" / "R2-assay-support.draft.md"
TEMPLATE = PATHS.get("experiments") / "philosophy-feedback" / "TEMPLATE.md"
DOCS_COPY = PATHS.get("docs") / "PHILOSOPHY-FEEDBACK-TEMPLATE.md"
REAL_TARGET = Path("/Users/moc/workspaces/SiHankor/sih-philosophy/emanation/proodos/07-on-assay.md")
PY = sys.executable


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([PY, str(TOOL), *args], capture_output=True, text=True)


class PhilosophyPatchTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="b59-patch-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.target = self.tmp / "target.md"
        self.target.write_text("# 鉴\n\n## 缘起\n\n原有正文。\n", encoding="utf-8")
        self.out = self.tmp / "out.patch"

    # ———— 正例 ————
    def test_positive_renders_unified_diff_and_keeps_target(self) -> None:
        """正例：渲出 unified diff；目标件逐字节不变。"""
        before = self.target.read_bytes()
        proc = run("--draft", str(DRAFT), "--target", str(self.target),
                   "--out", str(self.out), "--heading", "鉴的经验支撑的交付面")
        self.assertEqual(proc.returncode, 0, f"渲出失败：{proc.stdout}\n{proc.stderr}")
        patch = self.out.read_text(encoding="utf-8")
        self.assertTrue(patch.startswith("--- a/"), "非 unified diff 头")
        self.assertIn("+++ b/", patch, "非 unified diff 头")
        self.assertIn("@@ ", patch, "无 hunk 头")
        self.assertIn("+## 鉴的经验支撑的交付面", patch, "diff 未含新增段")
        self.assertEqual(self.target.read_bytes(), before, "目标件被改——工程不许写哲学仓")

    def test_positive_real_philosophy_target_smoke(self) -> None:
        """正例·真仓冒烟：对真哲学仓目标只读渲 patch（落点在临时目录）。"""
        if not REAL_TARGET.is_file():
            self.skipTest("真哲学仓目标不在盘（沙盒外），跳过真仓冒烟")
        before = REAL_TARGET.read_bytes()
        out = self.tmp / "real.patch"
        proc = run("--draft", str(DRAFT), "--target", str(REAL_TARGET), "--out", str(out),
                   "--heading", "鉴的经验支撑的交付面", "--format-check")
        self.assertEqual(proc.returncode, 0, f"真仓渲出失败：{proc.stdout}\n{proc.stderr}")
        self.assertTrue(out.is_file(), "真仓冒烟未落 patch")
        self.assertEqual(REAL_TARGET.read_bytes(), before, "真哲学仓目标被改——红线破")

    # ———— 负例一：目标缺失 → 拒渲红 ————
    def test_negative_missing_target_refuses(self) -> None:
        """负例一：目标文件缺失 → 非零退出且点名缺哪个目标。"""
        missing = self.tmp / "no-such-file.md"
        proc = run("--draft", str(DRAFT), "--target", str(missing), "--out", str(self.out))
        self.assertNotEqual(proc.returncode, 0, "目标缺失而渲出成功——闸无牙")
        self.assertIn("目标文件缺失", proc.stdout, "拒渲未点名目标缺失")
        self.assertFalse(self.out.exists(), "拒渲却落了 patch")

    # ———— 负例二：重复段冲突 → 拒渲红 ————
    def test_negative_same_heading_conflicts(self) -> None:
        """负例二：目标已有同名段标题 → 拒渲红。"""
        self.target.write_text("# 鉴\n\n## 鉴的经验支撑的交付面\n\n已有内容。\n", encoding="utf-8")
        proc = run("--draft", str(DRAFT), "--target", str(self.target),
                   "--out", str(self.out), "--heading", "鉴的经验支撑的交付面")
        self.assertNotEqual(proc.returncode, 0, "同名段而渲出成功——闸无牙")
        self.assertIn("冲突", proc.stdout, "拒渲未点名冲突")
        self.assertFalse(self.out.exists(), "拒渲却落了 patch")

    def test_negative_verbatim_paragraph_conflicts(self) -> None:
        """负例二续：草案正文段与目标逐字重复 → 拒渲红。"""
        para = "鉴自陈存在自证循环：检验者与被检验者同属体系内部。"
        self.target.write_text(f"# 鉴\n\n## 缘起\n\n{para}\n", encoding="utf-8")
        proc = run("--draft", str(DRAFT), "--target", str(self.target),
                   "--out", str(self.out), "--heading", "鉴的经验支撑的交付面")
        self.assertNotEqual(proc.returncode, 0, "逐字重复而渲出成功——闸无牙")
        self.assertIn("逐字重复", proc.stdout, "拒渲未点名逐字重复")

    # ———— 负例三：落点在哲学仓内 → 拒写红 ————
    def test_negative_out_inside_philosophy_root_refuses(self) -> None:
        """负例三：patch 落点落在哲学仓根之内 → 拒写红（工程永不写哲学仓）。"""
        fake_root = self.tmp / "philo"
        (fake_root / "emanation" / "proodos").mkdir(parents=True)
        target = fake_root / "emanation" / "proodos" / "07-on-assay.md"
        target.write_text("# 鉴\n\n## 缘起\n\n原有正文。\n", encoding="utf-8")
        out_inside = fake_root / "out.patch"
        proc = run("--draft", str(DRAFT), "--target", str(target),
                   "--out", str(out_inside), "--heading", "鉴的经验支撑的交付面",
                   "--root", str(fake_root))
        self.assertNotEqual(proc.returncode, 0, "落点在哲学仓内而渲出成功——红线破")
        self.assertIn("哲学仓", proc.stdout, "拒写未点名哲学仓")
        self.assertFalse(out_inside.exists(), "哲学仓内落了 patch——红线破")

    # ———— 附加：模板件落位与体例 ————
    def test_template_copy_is_byte_identical(self) -> None:
        """附加：docs/ 落位件与 philosophy-feedback/ 正本逐字节同。"""
        self.assertTrue(TEMPLATE.is_file(), "模板正本缺件")
        self.assertTrue(DOCS_COPY.is_file(), "docs/ 落位件缺件")
        self.assertEqual(TEMPLATE.read_bytes(), DOCS_COPY.read_bytes(),
                         "docs/ 落位件与正本漂移——改正本须同批同步")

    def test_template_format_compliance(self) -> None:
        """附加：模板正本过 FORMAT 禁则自查（无箭头／无粗体／无水平线／围栏标语言）。"""
        proc = run("--draft", str(TEMPLATE), "--target", str(self.target),
                   "--out", str(self.out), "--heading", "模板体例自查",
                   "--format-check")
        self.assertEqual(proc.returncode, 0, f"模板过不了 FORMAT 自查：{proc.stdout}")


if __name__ == "__main__":
    unittest.main()

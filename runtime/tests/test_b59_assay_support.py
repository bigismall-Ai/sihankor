"""批59考题·R2 鉴之经验支撑交付面（assay-support）——正例＋负例三臂有牙。

考题面：
  正例    两渲字节同（同一源态两次渲必字节同——D 规矩「确定」）
  负例一  改一处源（登记册改一行）→投影必变（有牙：投影不是写死的）
  负例二  删一处源（反馈账删件）→该格标缺、不造数（D 规矩「不编造」）
  负例三  篡改投影头部源哈希→闸红（D 规矩「零指纹漂移」）

跑法：`cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests -p test_b59_assay_support.py`
形制：全离线 mock（临时牙床＝仓内 tmp 副本＋改源副本）＋真仓冒烟（只读跑真仓源件）。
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

import assay_support  # noqa: E402  投影生成器（只读采集＋机械渲染）
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

TOOL = PATHS.get("assay_support_src")
PY = sys.executable

# 采集面依赖的源件（相对仓根）——牙床副本照此清单搬。
NEEDED_FILES = [
    "core/law/enforcement-registry.toml",
    "core/law/gate-ledger.ndjson",
    "core/law/feedback.ndjson",
    "core/law/feedback-queue.ndjson",
    "core/law/feedback-policy.toml",
    "py/gates.py",
    "generated/selftest/ledger.ndjson",
    "generated/selftest/tide-report.md",
]
NEEDED_DIRS = [
    "py/witness",
    "core/formal",
]


def make_bed(tmp: Path) -> Path:
    """牙床：把采集面依赖的源件搬进临时仓根（只读源件原样拷贝，不改仓内真件）。"""
    root = tmp / "bed"
    for rel in NEEDED_FILES:
        src = REPO / rel
        dst = root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    for rel in NEEDED_DIRS:
        src = REPO / rel
        dst = root / rel
        shutil.copytree(src, dst)
    return root


def render(root: Path, out: Path) -> str:
    """跑一次渲染（子进程，真跑 CLI 面），返回落点文本。"""
    proc = subprocess.run(
        [PY, str(TOOL), "--root", str(root), "--out", str(out)],
        capture_output=True, text=True)
    if proc.returncode != 0:
        raise AssertionError(f"渲染退出码 {proc.returncode}：{proc.stdout}\n{proc.stderr}")
    return out.read_text(encoding="utf-8")


class AssaySupportTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="b59-assay-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    # ———— 正例 ————
    def test_positive_two_renders_byte_identical(self) -> None:
        """正例：同一源态两渲字节同（确定性）。"""
        root = make_bed(self.tmp)
        out_a = self.tmp / "a.md"
        out_b = self.tmp / "b.md"
        text_a = render(root, out_a)
        text_b = render(root, out_b)
        self.assertEqual(out_a.read_bytes(), out_b.read_bytes(),
                         "两渲字节不同——违反 D 规矩「确定」")
        self.assertTrue(text_a.startswith("<!-- source:"), "缺源哈希头")
        self.assertIn("## 批源指纹（源哈希）", text_a, "缺批源指纹段")

    def test_positive_real_repo_smoke(self) -> None:
        """正例·真仓冒烟：读真仓源件渲一份，读数落位且无缺格。"""
        out = self.tmp / "real.md"
        text = render(REPO, out)
        self.assertIn("执法登记册四态与分册分布", text)
        self.assertIn("witness 夹具与负例计数", text)
        self.assertIn("门禁逐门状态与红因分类", text)
        self.assertIn("潮汐自检计数", text)
        self.assertIn("反馈五段管道穿越实数", text)
        self.assertIn("TLC 证据在位性", text)
        # 登记册总数现算断言（批55 改号同款裁定处置，2026-11-27 主编排授权）：
        # 原断言钉死 rig 时代总数 "209"，主仓源面前进到 218 后失配——改为先现算
        # 条数再断言该数在文中，意图一字不变（读数应现算、不得写死）且可移植。
        import tomllib
        reg_doc = tomllib.loads(
            (REPO / "core/law/enforcement-registry.toml").read_text(encoding="utf-8"))
        reg_total = len(reg_doc.get("entry", []))
        self.assertGreater(reg_total, 0, "登记册现算条数为零——源件异常")
        self.assertIn(str(reg_total), text, "登记册读数应现算，不得写死")

    # ———— 负例一：改一处源 → 投影变 ————
    def test_negative_change_source_changes_projection(self) -> None:
        """负例一：改登记册一处（一条 note 改字）→投影必变。"""
        root = make_bed(self.tmp)
        out_a = self.tmp / "before.md"
        out_b = self.tmp / "after.md"
        render(root, out_a)
        reg = root / "core/law/enforcement-registry.toml"
        text = reg.read_text(encoding="utf-8")
        self.assertIn("status = \"enforced\"", text)
        reg.write_text(text.replace('status = "enforced"', 'status = "enforced"  # 批59负例改一处',
                                    1), encoding="utf-8")
        render(root, out_b)
        self.assertNotEqual(out_a.read_bytes(), out_b.read_bytes(),
                            "改了一处源而投影字节不变——闸无牙")

    # ———— 负例二：删一处源 → 缺格标缺，不造数 ————
    def test_negative_delete_source_marks_missing_no_fabrication(self) -> None:
        """负例二：删反馈账 →该面标缺，且缺格表点名缺什么；不得补数。"""
        root = make_bed(self.tmp)
        (root / "core/law/feedback.ndjson").unlink()
        out = self.tmp / "missing.md"
        text = render(root, out)
        self.assertIn("缺格", text, "删源后无缺格标记")
        self.assertIn("core/law/feedback.ndjson", text, "缺格未点名源路径")
        # 该面不得出现真仓读数（五段全穿 2 件／反馈项 3 件）——那叫编造
        self.assertNotIn("五段全穿 2 件", text, "删源后仍吐真读数＝编造")
        self.assertIn("反馈五段管道穿越实数", text, "该面整段消失（应标缺）")

    # ———— 负例三：篡改投影头部哈希 → 闸红 ————
    def test_negative_tamper_header_hash_turns_gate_red(self) -> None:
        """负例三：篡投影头部源哈希 → --check 必红（非零退出＋点名）。"""
        root = make_bed(self.tmp)
        out = self.tmp / "tamper.md"
        render(root, out)
        text = out.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("<!-- source:"))
        tampered = text.replace("core/law/enforcement-registry.toml@",
                                 "core/law/enforcement-registry.toml@dead", 1)
        out.write_text(tampered, encoding="utf-8")
        proc = subprocess.run([PY, str(TOOL), "--root", str(root), "--check", "--out", str(out)],
                              capture_output=True, text=True)
        self.assertNotEqual(proc.returncode, 0, "篡改头部哈希而闸不红——闸无牙")
        self.assertIn("头部源哈希不合", proc.stdout, "闸红未点名头部哈希不合")

    # ———— 附加：只读纪律 ————
    def test_no_writeback_to_sources(self) -> None:
        """附加：渲完一遍后，采集面源件逐字节不变（不回流）。"""
        root = make_bed(self.tmp)
        before = {}
        for rel in NEEDED_FILES:
            before[rel] = (root / rel).read_bytes()
        out = self.tmp / "wb.md"
        render(root, out)
        for rel, blob in before.items():
            self.assertEqual((root / rel).read_bytes(), blob, f"源件被回写：{rel}")
        self.assertTrue(out.is_file(), "投影未落盘")


if __name__ == "__main__":
    unittest.main()

"""裁定归一化（ruling）自测：真跑 parse／render_draft／normalize_text，正负各证。

导入面：卡上 acceptance_cmd 只给本设备 src，故本件按 cwd（从仓根跑）把 py 喂进
导入面，经 boot／desk_wake 唤醒后由 boot.import_surface_dirs 取装配好的导入面；
不写仓内位置字面。裁定件只在 tempfile 里造。
"""
from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest
from pathlib import Path

_ROOT = pathlib.Path.cwd()
sys.path.insert(0, str(_ROOT.joinpath("py")))

import boot
import desk_wake

if not desk_wake.is_awake():
    desk_wake.wake(project_dir=boot.repo_root(), paths=boot.paths(boot.repo_root()))
sys.path[:0] = boot.import_surface_dirs(_ROOT)

import ruling

_GOOD = """# 样例裁定（待签）

本件是裁定叙事的冷档；法源件只留裁定指针。签发即生效，签发前为草稿。

## 一、判断

- 只判形状

## 二、做法

- 机械执法

## 附件 A · 清单

- 甲

来源：夹具来源句
"""


def _write(directory: str, name: str, text: str) -> Path:
    path = Path(directory) / name
    path.write_text(text, encoding="utf-8")
    return path


class ParseTest(unittest.TestCase):
    def test_good_document_is_clean_and_pending(self):
        with tempfile.TemporaryDirectory() as td:
            info = ruling.parse(_write(td, "sample.md", _GOOD))
        self.assertEqual(info["problems"], [])
        self.assertEqual(info["status"], "待签")
        self.assertEqual(info["title"], "样例裁定")
        self.assertEqual(info["sections"], ["一", "二"])
        self.assertTrue(info["has_source"])

    def test_signed_document_has_no_pending_suffix(self):
        with tempfile.TemporaryDirectory() as td:
            info = ruling.parse(_write(td, "sample.md", _GOOD.replace("（待签）", "")))
        self.assertEqual(info["status"], "已签发")
        self.assertEqual(info["problems"], [])

    def test_missing_source_line_is_rejected(self):
        text = _GOOD.replace("来源：夹具来源句\n", "")
        with tempfile.TemporaryDirectory() as td:
            info = ruling.parse(_write(td, "sample.md", text))
        self.assertTrue(any("末行缺" in p for p in info["problems"]), info["problems"])

    def test_section_order_is_rejected_when_gap(self):
        text = _GOOD.replace("## 二、做法", "## 三、做法")
        with tempfile.TemporaryDirectory() as td:
            info = ruling.parse(_write(td, "sample.md", text))
        self.assertTrue(any("节序不连续" in p for p in info["problems"]), info["problems"])

    def test_bad_file_name_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            info = ruling.parse(_write(td, "BadName.md", _GOOD))
        self.assertTrue(any("文件名不合" in p for p in info["problems"]), info["problems"])

    def test_missing_heading_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            info = ruling.parse(_write(td, "sample.md", _GOOD.replace("# 样例裁定（待签）", "样例裁定")))
        self.assertTrue(any("首行不合" in p for p in info["problems"]), info["problems"])


class RenderDraftTest(unittest.TestCase):
    _DRAFT = {
        "slug": "demo-ruling",
        "title": "样例",
        "status": "待签",
        "section": [{"heading": "判断", "bullets": ["甲", "乙"]}],
        "appendix": [{"name": "清单", "lines": ["- x"]}],
        "source": "来源句",
    }

    def test_render_shape(self):
        text, name = ruling.render_draft(self._DRAFT)
        self.assertEqual(name, "demo-ruling.md")
        self.assertTrue(text.startswith("# 样例（待签）\n"), text[:40])
        self.assertIn("## 一、判断", text)
        self.assertIn("- 甲", text)
        self.assertIn("## 附件 A · 清单", text)
        self.assertTrue(text.rstrip().endswith("来源：来源句"), text[-30:])

    def test_rendered_text_passes_parser(self):
        text, name = ruling.render_draft(self._DRAFT)
        with tempfile.TemporaryDirectory() as td:
            info = ruling.parse(_write(td, name, text))
        self.assertEqual(info["problems"], [])

    def test_bad_slug_is_rejected(self):
        with self.assertRaises(ValueError):
            ruling.render_draft({**self._DRAFT, "slug": "Bad Slug"})

    def test_bad_status_is_rejected(self):
        with self.assertRaises(ValueError):
            ruling.render_draft({**self._DRAFT, "status": "草稿"})


class NormalizeTest(unittest.TestCase):
    def test_bullets_fences_and_intro_are_normalized(self):
        text = ("# 标题（待签）\n\n旧引言句。\n\n## 一、甲\n\n• 条目一\n```py\nx = 1\n```\n\n来源：夹具\n")
        new, changes = ruling.normalize_text(text, "待签")
        self.assertIn("- 条目一", new)
        self.assertNotIn("•", new)
        self.assertNotIn("```", new)
        self.assertIn(ruling.canonical_intro("待签"), new)
        self.assertTrue(changes, "归一必须报出改动项")

    def test_already_canonical_text_reports_no_change(self):
        text = "# 标题（待签）\n\n" + ruling.canonical_intro("待签") + "\n\n## 一、甲\n\n- 条目\n\n来源：夹具\n"
        new, changes = ruling.normalize_text(text, "待签")
        self.assertEqual(changes, [])
        self.assertEqual(new, text)

#: 跑测器子进程的账本语境自述（本件不碰账本：ledger=none）。
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'none'}


if __name__ == "__main__":
    unittest.main()

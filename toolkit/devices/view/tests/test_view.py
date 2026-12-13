"""总览视图（view）自测：真跑模板校验器的四条闸与确定性指纹。

导入面：卡上 acceptance_cmd 只给本设备 src，故本件按 cwd（从仓根跑）把 py 喂进
导入面，经 boot／desk_wake 唤醒后由 boot.import_surface_dirs 取装配好的导入面；
不写仓内位置字面。模板 doc 与在盘书名集全在内存给，不读真模板、不渲真视图。
"""
from __future__ import annotations

import pathlib
import sys
import unittest

_ROOT = pathlib.Path.cwd()
sys.path.insert(0, str(_ROOT.joinpath("py")))

import boot
import desk_wake

if not desk_wake.is_awake():
    desk_wake.wake(project_dir=boot.repo_root(), paths=boot.paths(boot.repo_root()))
sys.path[:0] = boot.import_surface_dirs(_ROOT)

import view

_BOOKS = {"intent", "agent"}
_HEAD = {"template": {"ruling": "view-template", "title": "夹具视图"}}


def _doc(*sections):
    return {**_HEAD, "section": list(sections)}


_GOOD = _doc(
    {"id": "cards-top", "kind": "cards", "title": "点面"},
    {"id": "book-intent", "kind": "book", "title": "意图书", "book": "intent"},
    {"id": "material-all", "kind": "material", "title": "材料"},
)


class ValidateTemplateTest(unittest.TestCase):
    def test_good_template_is_clean(self):
        self.assertEqual(view.validate_template_doc(_GOOD, _BOOKS), [])

    def test_missing_head_is_red(self):
        problems = view.validate_template_doc({"section": [{"id": "x", "kind": "cards", "title": "t"}]}, _BOOKS)
        self.assertIn("缺 [template] 头（ruling／title）", problems)

    def test_unknown_kind_is_red(self):
        doc = _doc({"id": "t", "kind": "timeline", "title": "t"},
                   {"id": "b", "kind": "book", "title": "t", "book": "intent"})
        problems = view.validate_template_doc(doc, _BOOKS)
        self.assertTrue(any("不认识" in p and "timeline" in p for p in problems), problems)

    def test_extra_key_is_red(self):
        doc = _doc({"id": "c", "kind": "cards", "title": "t", "color": "red"},
                   {"id": "b", "kind": "book", "title": "t", "book": "intent"})
        problems = view.validate_template_doc(doc, _BOOKS)
        self.assertTrue(any("多余键" in p and "color" in p for p in problems), problems)

    def test_book_not_on_disk_is_red(self):
        doc = _doc({"id": "b", "kind": "book", "title": "t", "book": "no-such-book"})
        problems = view.validate_template_doc(doc, _BOOKS)
        self.assertTrue(any("对不上盘" in p for p in problems), problems)

    def test_duplicate_section_id_is_red(self):
        doc = _doc({"id": "same", "kind": "cards", "title": "t"},
                   {"id": "same", "kind": "alerts", "title": "t"},
                   {"id": "b", "kind": "book", "title": "t", "book": "intent"})
        problems = view.validate_template_doc(doc, _BOOKS)
        self.assertTrue(any("章节 id 重复" in p for p in problems), problems)

    def test_template_without_book_section_is_red(self):
        doc = _doc({"id": "c", "kind": "cards", "title": "t"})
        problems = view.validate_template_doc(doc, _BOOKS)
        self.assertTrue(any("没有一节 book" in p for p in problems), problems)

    def test_empty_title_is_red(self):
        doc = _doc({"id": "c", "kind": "cards", "title": " "},
                   {"id": "b", "kind": "book", "title": "t", "book": "intent"})
        problems = view.validate_template_doc(doc, _BOOKS)
        self.assertTrue(any("缺 title" in p for p in problems), problems)


class FingerprintTest(unittest.TestCase):
    def test_template_version_is_deterministic_and_prefixed(self):
        first = view.template_version("a = 1\n")
        second = view.template_version("a = 1\n")
        self.assertEqual(first, second)
        self.assertTrue(first.startswith("vt:"))
        self.assertEqual(len(first), 19)

    def test_different_text_gives_different_version(self):
        self.assertNotEqual(view.template_version("a = 1\n"), view.template_version("a = 2\n"))

#: 跑测器子进程的账本语境自述（本件不碰账本：ledger=none）。
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'none'}


if __name__ == "__main__":
    unittest.main()

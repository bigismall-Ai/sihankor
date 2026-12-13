"""词册门禁（terms）自测：真跑 check_rows 的五查，正例与负例各证一次。

导入面：卡上 acceptance_cmd 只给本设备 src，故本件按 cwd（从仓根跑）把 py 喂进
导入面，经 boot／desk_wake 唤醒后由 boot.import_surface_dirs 取装配好的导入面；
不写仓内位置字面。测的是纯函数（词条行内存给），不碰生产页根、不写账。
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

import terms


def _row(tid, cn, aliases=(), definition="一句定义", status="stable", anchor="内部术语"):
    return {"id": tid, "cn": cn, "aliases": list(aliases), "definition": definition,
            "status": status, "anchor": anchor}


class CheckRowsTest(unittest.TestCase):
    def test_good_rows_have_no_problems_and_lookup_resolves(self):
        rows = [_row("gate", "闸", ["关口"]), _row("card", "设备卡", [])]
        problems, lookup = terms.check_rows(rows)
        self.assertEqual(problems, [])
        self.assertEqual(lookup["闸"], "gate")
        self.assertEqual(lookup["关口"], "gate")
        self.assertEqual(lookup["gate"], "gate")
        self.assertEqual(lookup["设备卡"], "card")

    def test_bad_id_is_rejected(self):
        problems, _ = terms.check_rows([_row("Gate", "闸")])
        self.assertTrue(any("id 不合法" in p for p in problems), problems)

    def test_duplicate_id_is_rejected(self):
        problems, _ = terms.check_rows([_row("gate", "闸"), _row("gate", "另一闸")])
        self.assertTrue(any("id 重复" in p for p in problems), problems)

    def test_duplicate_cn_is_rejected(self):
        problems, _ = terms.check_rows([_row("a-gate", "闸"), _row("b-gate", "闸")])
        self.assertTrue(any("cn 重复" in p for p in problems), problems)

    def test_alias_hitting_another_cn_is_rejected(self):
        problems, _ = terms.check_rows([_row("a-gate", "闸", ["设备卡"]), _row("card", "设备卡")])
        self.assertTrue(any("别名" in p and "与 cn 撞" in p for p in problems), problems)

    def test_status_out_of_closed_set_is_rejected(self):
        problems, _ = terms.check_rows([_row("gate", "闸", status="draft")])
        self.assertTrue(any("status 越界" in p for p in problems), problems)

    def test_definition_over_limit_is_rejected(self):
        problems, _ = terms.check_rows([_row("gate", "闸", definition="字" * (terms.DEF_MAX + 1))])
        self.assertTrue(any("definition 超长" in p for p in problems), problems)

    def test_empty_definition_is_rejected(self):
        problems, _ = terms.check_rows([_row("gate", "闸", definition="   ")])
        self.assertTrue(any("definition 为空" in p for p in problems), problems)

    def test_missing_field_is_rejected(self):
        row = _row("gate", "闸")
        row.pop("anchor")
        problems, _ = terms.check_rows([row])
        self.assertTrue(any("缺字段" in p and "anchor" in p for p in problems), problems)

    def test_aliases_must_be_string_list(self):
        row = _row("gate", "闸")
        row["aliases"] = "关口"
        problems, _ = terms.check_rows([row])
        self.assertTrue(any("aliases 必须是字符串数组" in p for p in problems), problems)

#: 跑测器子进程的账本语境自述（本件不碰账本：ledger=none）。
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'none'}


if __name__ == "__main__":
    unittest.main()

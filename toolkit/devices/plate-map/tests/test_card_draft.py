"""起草器自测（unittest；导入环境由命令给：PYTHONPATH=toolkit/devices/plate-map/src）。

四型：①有命令行册条目的草稿旗标面＝code_flags；②库件 entrypoints 为空；
③无 tests 的草稿带「无验收面」注；④草稿键集合规且过得了门的 key_set_problems。
只造内存树——不碰生产、不写账、不改法源，也不含仓内位置字面。
"""
from __future__ import annotations

import unittest

import card_draft
import device_cards as dc

REG_REL = dc.FIX_REGISTRY
DEV = "fx/devices"
_j = dc._j


def _fixture():
    src = _j(DEV, "alpha", "src", "alpha.py")
    body = "\n".join([
        "import sys",
        "",
        "def main(argv):",
        "    for arg in argv:",
        "        if arg == '--x':",
        "            pass",
        "        if arg.startswith('--root'):",
        "            pass",
        "    out = _arg_value(argv, '--report')",
        "    print({'forms_pending': []})",
        "    return 0",
        "",
        "if __name__ == '__main__':",
        "    sys.exit(main(sys.argv[1:]))",
        "",
    ])
    lib = _j(DEV, "libdev", "src", "util.py")
    files = {
        src: body,
        lib: "def helper(x):\n    return x\n",
        _j(DEV, "alpha", "tests", "test_alpha.py"): "import unittest\n",
        _j(DEV, "libdev", "tests", "test_lib.py"): "import unittest\n",
        REG_REL: "\n".join(["[[cli]]", 'name = "alpha"', f'path = "{src}"',
                            'usage = "甲设备：一句话职责。"', "in_gates = false", ""]),
    }
    return dc.DictTree(files), src, body


class CardDraftTest(unittest.TestCase):
    def test_selftest_all_cases_green(self):
        self.assertTrue(card_draft.selftest(verbose=False))

    def test_type1_flags_equal_code_flags(self):
        tree, src, body = _fixture()
        card, _heads = card_draft.draft_card(tree, "alpha", REG_REL, DEV)
        self.assertEqual({i["name"] for i in card["inputs"]},
                         {f[2:] for f in dc.code_flags(body)})
        self.assertEqual([e["path"] for e in card["entrypoints"]], [src])

    def test_type2_library_has_no_entrypoints(self):
        tree, _src, _body = _fixture()
        card, _heads = card_draft.draft_card(tree, "libdev", REG_REL, DEV)
        self.assertEqual(card["entrypoints"], [])
        self.assertEqual(card["responsibility"], "库件：无命令行入口")

    def test_type3_no_tests_note(self):
        bare = _j(DEV, "bare", "src", "bare.py")
        files = {bare: "import sys\n\nif __name__ == '__main__':\n    sys.exit(0)\n",
                 REG_REL: "\n".join(["[[cli]]", 'name = "bare"', f'path = "{bare}"',
                                     'usage = "乙设备：无验收面。"', "in_gates = false", ""])}
        card, heads = card_draft.draft_card(dc.DictTree(files), "bare", REG_REL, DEV)
        self.assertIn("无验收面：tests 目录缺／空", "\n".join(heads))
        self.assertIn(f'-s {_j(DEV, "bare", "tests")}', card["acceptance_cmd"])

    def test_type4_key_set_is_the_closed_set(self):
        tree, _src, _body = _fixture()
        for dev in ("alpha", "libdev"):
            card, _heads = card_draft.draft_card(tree, dev, REG_REL, DEV)
            self.assertEqual(set(card), dc.KEYS)
            self.assertEqual(dc.key_set_problems(card), [])


if __name__ == "__main__":
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

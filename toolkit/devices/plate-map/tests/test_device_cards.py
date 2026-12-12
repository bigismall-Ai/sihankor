"""设备判重门自测（unittest；导入环境由命令给：PYTHONPATH=py:toolkit/devices/plate-map/src）。

只跑纯函数面：内存树造设备、走判据、比红单/同身份/棘轮——不碰生产、不写账、不改法源。
本件不含任何仓内位置字面：设备面与类型表都由测试自己指定的相对根（devs／core）给。
"""
from __future__ import annotations

import unittest

import device_cards as dc


def _ident(card, dev):
    return dc.identity_grid(card), dc.ident_tokens(dev, card)


class DeviceCardGateTest(unittest.TestCase):
    def test_selftest_all_cases_green(self):
        self.assertTrue(dc.selftest(verbose=False))

    def test_rename_rebuild_is_same_identity(self):
        flags = [("x", "cli-text@1")]
        owner = dc._mk_card("alpha", flags)
        copy = dc._mk_card("beta", flags, device_id="beta")
        tree = dc.DictTree(dc._scenario({"alpha": owner, "beta": copy}))
        result = dc.analyse(tree, dc.FIX_DEVICES, dc.FIX_TYPES,
                            dc.FIX_REGISTRY, baseline_path=dc.BASELINE_FIXTURE)
        self.assertEqual([(d["a"], d["b"]) for d in result["duplicates"]], [("alpha", "beta")])
        self.assertEqual(result["problems"], [])

    def test_missing_card_is_red(self):
        owner = dc._mk_card("alpha", [("x", "cli-text@1")])
        files = dc._scenario({"alpha": owner})
        files[dc._j("devs", "zz-nocard", "src", "zz.py")] = "import sys\n"
        tree = dc.DictTree(files)
        result = dc.analyse(tree, dc.FIX_DEVICES, dc.FIX_TYPES,
                            dc.FIX_REGISTRY, baseline_path=dc.BASELINE_FIXTURE)
        self.assertIn("new_device_without_card", " ".join(result["problems"]))

    def test_baseline_must_not_grow(self):
        owner = dc._mk_card("alpha", [("x", "cli-text@1")])
        tree = dc.DictTree(dc._scenario({"alpha": owner}, cardless=["ghost-device"]))
        result = dc.analyse(tree, dc.FIX_DEVICES, dc.FIX_TYPES,
                            dc.FIX_REGISTRY, baseline_path=dc.BASELINE_FIXTURE)
        self.assertIn("baseline_stale", " ".join(result["problems"]))

    def test_card_flag_not_in_code_is_red(self):
        card = dc._mk_card("alpha", [("x", "cli-text@1"), ("ghost", "cli-switch@1")])
        files = dc._scenario({"alpha": card})
        files[dc._j("devs", "alpha", "src", "alpha.py")] = dc._impl(["x"])
        tree = dc.DictTree(files)
        result = dc.analyse(tree, dc.FIX_DEVICES, dc.FIX_TYPES,
                            dc.FIX_REGISTRY, baseline_path=dc.BASELINE_FIXTURE)
        self.assertIn("card_not_admissible", " ".join(result["problems"]))

    def test_contract_table_rejects_lying_negative(self):
        table = ("schema = \"sih/contract-types@1\"\n"
                 "[[type]]\nid = \"x@1\"\ncn = \"x\"\nside = \"input\"\n"
                 "payload = \"x\"\ncheck = \"enum\"\nvalues = [\"a\"]\nnegative = \"a\"\n")
        tree = dc.DictTree({"types.toml": table})
        loaded, problems = dc.load_types(tree, "types.toml")
        self.assertEqual(loaded, {})
        self.assertTrue(any("negative" in p for p in problems))


if __name__ == "__main__":
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

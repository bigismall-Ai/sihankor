"""R39-DUP3c 乙·铁鸟组件身份判重（装载即验，失败关闭）。

覆盖：
  一 同身份两件（同一组件改名复制）→ GateReject，点出是哪两件；
  二 现树两件组件身份不同 → 不过判（load_plans 照常装载）；
  三 现树组件册装载不拒，组件数与身份数一致。

跑法（导入环境由命令给：仓根 py ／ ironbird src ／ tide-poc src 都在 PYTHONPATH）：
    env PYTHONPATH=py:toolkit/devices/ironbird/src:toolkit/devices/tide-poc/src \
        python3 -m unittest discover -s toolkit/devices/ironbird/tests -p test_gateway_identity.py
"""
from __future__ import annotations

import unittest

import boot
import desk_wake

if not desk_wake.is_awake():
    _root = boot.repo_root()
    desk_wake.wake(project_dir=_root, paths=boot.paths(_root))

import ironbird.gateway as gw


class ComponentIdentityTest(unittest.TestCase):
    def test_same_identity_rejected(self):
        comps = gw.load_plans()
        base = comps["find_card_hits"]
        copy = json_clone(base, "find_card_hits_copy")
        with self.assertRaises(gw.GateReject) as caught:
            gw.check_identities({"find_card_hits": base, "find_card_hits_copy": copy})
        message = str(caught.exception)
        self.assertIn("find_card_hits", message)
        self.assertIn("find_card_hits_copy", message)

    def test_different_identity_passes(self):
        comps = gw.load_plans()
        gw.check_identities(comps)  # 现树两件身份不同，不过判

    def test_current_book_loads(self):
        comps = gw.load_plans()
        self.assertEqual(sorted(comps), ["clock_age_check", "find_card_hits"])
        idents = {gw.component_identity(c) for c in comps.values()}
        self.assertEqual(len(idents), len(comps))


def json_clone(comp: dict, new_id: str) -> dict:
    """深拷一件组件、换 id（模拟「改名复制」）。"""
    import copy

    dup = copy.deepcopy(comp)
    dup["id"] = new_id
    return dup


if __name__ == "__main__":
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

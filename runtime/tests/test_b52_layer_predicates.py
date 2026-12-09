"""册驱动谓词通用层（批52 甲方案蒸馏）——声明数据 → 机械生成 AST 结构检查。

对象：core/law/layer-boundary-loading.toml 的 [[predicate]] 声明面（册侧声明数据）
与 py/layer_loading.py 的通用装载器（读声明 → 建实现图 → 展开检查 → 求值）。
判卷零 LLM；只验不改：runtime/sihruntime/gateway.py 与 devices.py 运行时行为一字不动。

收编法条（本文件钉住 ONT-25／ONT-26／ONT-27 三条；门跑的时候得真跑它们）：
  ONT-25 结构谓词只以声明数据住册（声明↔机械生成的检查一一对应，漏一条即红）
  ONT-26 活边即谓词红（源∈A ∧ 目标∈B 的活边在 ⇒ 谓词红）
  ONT-27 铭牌与实现同键（每张铭牌都得有同名的实现条目）

牙（两臂都有牙）：
  一 正例：真盘过闸——谓词面全绿（声明↔检查一一对应，devices 面 IMPL 侧同键）。
  二 册侧臂：册里改一处谓词声明（「铭牌↔实现同键」改成禁对）→ 闸必红。
  三 码侧臂：码里造一处结构偏离（IMPL 多出一个无铭牌的条目）→ 闸必红。
  四 devices 盲区闭合：IMPL 侧少一个实现／直连总台 → 对应谓词必红。
  五 自对表：册里每条声明 ↔ 机械生成的检查一一对应，漏一条即红。
  六 闸可杀不自证：闸自带负例自证（--selftest 五型）必须绿。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path


import layer_loading as ll  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

DEV_REL = "runtime/sihruntime/devices.py"


class BookDrivenPredicateLayerTest(unittest.TestCase):
    """册驱动谓词通用层：正例绿＋两臂负例红＋devices 盲区闭合。"""

    def setUp(self):
        self.law, law_problems = ll.load_law()
        self.assertEqual(law_problems, [], "装载对表册自身有红——判据面没了")
        self.decls = [p for p in self.law.get("predicate") or [] if isinstance(p, dict)]
        self.assertTrue(self.decls, "册里没有谓词声明——声明面没了")
        self.dev_text = (REPO / DEV_REL).read_text(encoding="utf-8")

    def _check(self, **kw):
        return ll.check_loading(REPO, law=self.law, **kw)

    # 一 正例：真盘过闸（谓词面全绿）
    def test_real_repo_green(self):
        problems = self._check()
        self.assertEqual(problems, [], f"真盘本应无红：{problems}")

    # 五 自对表：册里每条声明 ↔ 机械生成的检查一一对应（漏一条即红）
    def test_ont25_declarations_map_to_generated_checks_one_by_one(self):
        checks, problems = ll.generate_predicate_checks(self.law, REPO)
        self.assertEqual(problems, [], f"通用装载器自对表有红：{problems}")
        self.assertEqual(len(checks), len(self.decls),
                         "声明条数 ≠ 机械生成检查条数（漏一条即红）")
        ids = [c["decl_id"] for c in checks]
        self.assertEqual(len(set(ids)), len(ids), "生成检查的声明编号重复（一条声明生成多件）")
        for chk in checks:
            self.assertTrue(chk["src"], "检查的 src 名集合为空——声明没落地")
            self.assertTrue(chk["dst"], "检查的 dst 名集合为空——声明没落地")

    # 二 册侧臂：册里改一处谓词声明 → 闸红
    def test_ont26_book_arm_predicate_declaration_changed_red(self):
        mutated = copy.deepcopy(self.law)
        mutated["predicate"][0]["deny"] = True
        problems = ll.check_loading(REPO, law=mutated)
        self.assertTrue(problems, "册侧谓词声明改了而闸不红＝闸没牙")
        self.assertTrue(any("活边违规" in p for p in problems), problems)

    # 三 码侧臂：码里造一处结构偏离（IMPL 多出一个无铭牌的条目）→ 闸红
    def test_ont26_code_arm_impl_drift_red(self):
        mutated = self.dev_text.replace('IMPL = {\n    "read_file": read_file,',
                                         'IMPL = {\n    "read_file": read_file,\n'
                                         '    "ghost_device": read_file,', 1)
        self.assertNotEqual(mutated, self.dev_text, "码里找不到可改的实现表")
        problems = self._check(code_texts={DEV_REL: mutated})
        self.assertTrue(problems, "码侧结构偏离而闸不红＝闸没牙")
        self.assertTrue(any("缺活边" in p for p in problems), problems)

    # 四a devices 盲区闭合：IMPL 侧少一个实现 → 铭牌侧缺活边红
    def test_ont27_devices_impl_missing_entry_red(self):
        mutated = self.dev_text.replace('    "dump": dump,\n', '', 1)
        self.assertNotEqual(mutated, self.dev_text, "码里找不到可删的实现条目")
        problems = self._check(code_texts={DEV_REL: mutated})
        self.assertTrue(problems, "IMPL 少一个实现而闸不红＝盲区没闭合")
        self.assertTrue(any("缺活边" in p for p in problems), problems)

    # 四b devices 盲区闭合：设备面直连总台 → 禁对谓词红
    def test_devices_direct_gateway_dependency_red(self):
        mutated = self.dev_text.replace("PLATES: dict[str, dict] = {",
                                         "from .gateway import Gateway\n\n"
                                         "PLATES: dict[str, dict] = {", 1)
        self.assertNotEqual(mutated, self.dev_text, "码里找不到可改的依赖面")
        problems = self._check(code_texts={DEV_REL: mutated})
        self.assertTrue(problems, "设备面直连总台而闸不红＝盲区没闭合")
        self.assertTrue(any("活边违规" in p for p in problems), problems)

    # 五b 声明面闭集：谓词 kind 越闭集 → 册面红（fail-closed）
    def test_predicate_kind_closed_set_red(self):
        mutated = copy.deepcopy(self.law)
        mutated["predicate"][0]["kind"] = "telepathy"
        problems = ll.validate_predicates(mutated)
        self.assertTrue(problems, "谓词 kind 越闭集而册面不红＝走私口子")
        self.assertTrue(any("kind 越闭集" in p for p in problems), problems)

    # 六 闸可杀不自证：自带负例自证（五型）必须绿
    def test_gate_selftest_green(self):
        problems = ll.selftest(REPO)
        self.assertEqual(problems, [], f"负例自证有红：{problems}")


if __name__ == "__main__":
    unittest.main()

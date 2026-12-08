"""批⑳乙（法册 context-kinds@8，用户裁定 2026-11-21）：测试结果段上户口——`verify-result` 第 19 种。

用户裁定原话：「工人写完后的测试是引擎的事情，会有测试员的工位，然后测试的结果也是一个段上下文，
回灌给工人。这个是我们sihankor引擎的循环核心。」——本件钉**形制**（立户、闸的形状、
投递路径），零题目知识。

病根（背景）：打回循环（2026-11-13 批立）运转着，但回灌的测试结果**在装配法册里没有户口**——
它焊在 task 段的投递通知里，用临时字符帽（打回通知输出尾部上限 2000）管着，超长走
evidence_ref 指针（AGT-20）。按裁定，测试结果应是**一等段类**：有来源标记、信任级、自己的
单元预算、超限处置。

六考题（本文件的红绿主线）：
  ① 打回场景装配：verify-result 段在场、预算内全文可见（不再被 2000 字符帽切）；
  ② 打回证据超单元预算 → 转指针卡（ref／preview／kind 三样断言）；
  ③ 首轮无打回 → 无该段（空段不占预算）；
  ④ 份额合计超限 → drop 留痕照旧（why=over-share）；
  ⑤ 法册加载校验：新类字段闭集合规（坏值拒载）；
  ⑥ 引擎投递面：ctx 面（有装配面）证据走段不走通知；非 ctx 面照旧走通知（逐字节不变）。

跑法：`cd runtime && env PYTHONPATH=. python3 -m unittest discover -s tests -p "test_ctx_batch20b_verify_result.py" -v`
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
sys.path.insert(0, str(REPO / "py"))
for p in (str(RUNTIME), str(REPO / "py")):
    if p not in sys.path:
        sys.path.insert(0, p)

import context_assembler as ca  # noqa: E402  法源侧装配器（只求值、不私设规则）
# 待开口：context_assembler 的函数级读面（assemble／load_registry／
# declare_slots／read_ref）无命令口——CLI 注册表「context-assembler」行只认
# 装配单文件（--registry／--artifacts／--out），给不出库内函数级调用；
# 待设备开口「可指定装配单的读命令口」。
from sihruntime import context as ctxmod  # noqa: E402
from sihruntime.artifacts import Artifacts  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

#: 法册定标值（context-kinds@8；建议值，待主编排复核）。
VERIFY_UNIT = 12000
VERIFY_SHARE = 0.12
VERIFY_PREVIEW = 300

#: 打回证据原文（照引擎 `_retry_text` 的四件：命令＋退出码／输出／引用／包线）。
EVIDENCE = (
    "【验收打回】第 1 次验收不过（累计含 fail 批数 1，上限 2），打回重做——剩余可重试 1 次。\n"
    "失败命令与退出码：\n"
    "- pytest -q tests/test_x.py::test_y → 退出码 1\n"
    "验收输出（全文）：\n"
    "E   AssertionError: assert 1 == 2\n"
    "FAILED tests/test_x.py::test_y"
)
#: 节点名＋状态行＋失败摘录（批⑲ 保证是真证据）。
NODE_EVIDENCE = (
    "tests/test_x.py::test_y → status=failed\n"
    "AssertionError: assert 1 == 2"
)


class VerifyResultLawTest(unittest.TestCase):
    """法册面（读原件，不自造数）。"""

    def test_law_has_the_kind_with_the_ruled_values(self):
        reg = ca.load_registry()
        self.assertIn("verify-result", reg["kinds"])
        row = reg["kinds"]["verify-result"]
        self.assertEqual(row["source"], "验收工位")
        self.assertEqual(row["loading"], "filtered")
        self.assertEqual(row["trust"], "untrusted")
        self.assertEqual(row["budget_share"], VERIFY_SHARE)
        self.assertEqual(row["drop"], "summarize")
        self.assertEqual(row["verify"], "independent")
        self.assertEqual(row["unit_budget_tokens"], VERIFY_UNIT)
        self.assertEqual(row["pointer_preview_tokens"], VERIFY_PREVIEW)

    def test_law_share_total_still_one(self):
        """份额约束句：全书合计=1.00——新类的 12% 是让渡得来的，不是凭空多出来的。"""
        reg = ca.load_registry()
        total = sum(float(r["budget_share"]) for r in reg["kinds"].values())
        self.assertAlmostEqual(total, 1.0, places=6)

    def test_task_share_not_squeezed(self):
        """「与 task 0.10 并存不挤」：task 一分未动。"""
        reg = ca.load_registry()
        self.assertEqual(float(reg["kinds"]["task"]["budget_share"]), 0.10)

    def test_law_header_records_the_ruling(self):
        text = (PATHS.get("core_law") / "context-kinds.toml").read_text(encoding="utf-8")
        self.assertIn("verify-result", text)
        self.assertIn("2026-11-21", text)
        self.assertIn("验收工位", text)
        self.assertIn("循环核心", text)

    def test_registry_loading_is_fail_closed_for_bad_values(self):
        """⑤ 加载即验：新类的坏值即拒载（缺字段／多字段／坏闭集值／份额越界）。"""
        src = (PATHS.get("core_law") / "context-kinds.toml").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as td:
            base = Path(td) / "kinds.toml"

            def write(text: str) -> Path:
                base.write_text(text, encoding="utf-8")
                return base

            good = src
            # 缺字段（删掉 unit_budget_tokens 行）→ 拒载。
            bad = good.replace("unit_budget_tokens = 12000\npointer_preview_tokens = 300\nexpand_tool = \"expand\"\nnote = \"验收结果", "pointer_preview_tokens = 300\nexpand_tool = \"expand\"\nnote = \"验收结果", 1)
            self.assertNotEqual(bad, good, "夹具没改到（unit_budget_tokens 行没删掉）")
            with self.assertRaises(ca.AssembleError):
                ca.load_registry(write(bad))
            # 多字段（键闭集）→ 拒载。
            bad2 = good.replace('id = "verify-result"\n', 'id = "verify-result"\ntypo_key = 1\n', 1)
            with self.assertRaises(ca.AssembleError):
                ca.load_registry(write(bad2))
            # 坏闭集值（trust 不在闭集）→ 拒载。
            bad3 = good.replace('trust = "untrusted"\nbudget_share = 0.12', 'trust = "trust-me"\nbudget_share = 0.12', 1)
            with self.assertRaises(ca.AssembleError):
                ca.load_registry(write(bad3))
            # untrusted 却 verify=none → 拒载（不可信必须有人验）。
            bad4 = good.replace('verify = "independent"\nunit_budget_tokens = 12000', 'verify = "none"\nunit_budget_tokens = 12000', 1)
            with self.assertRaises(ca.AssembleError):
                ca.load_registry(write(bad4))
            # 单元 ≤ 预览 → 拒载（指针卡会比原文还大）。
            bad5 = good.replace("unit_budget_tokens = 12000\npointer_preview_tokens = 300", "unit_budget_tokens = 100\npointer_preview_tokens = 300", 1)
            with self.assertRaises(ca.AssembleError):
                ca.load_registry(write(bad5))
            # 份额越界（合计 > 1）→ 拒载。
            bad6 = good.replace("budget_share = 0.12\ndrop = \"summarize\"", "budget_share = 0.92\ndrop = \"summarize\"", 1)
            with self.assertRaises(ca.AssembleError):
                ca.load_registry(write(bad6))
            # 正例：原件照旧可载。
            self.assertIn("verify-result", ca.load_registry(write(good))["kinds"])


class VerifyResultAssemblyTest(unittest.TestCase):
    """装配面（法册立户不是新造机关：走既有求值路径）。"""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.art_dir = Path(cls.tmp.name) / "artifacts"
        cls.art_dir.mkdir()
        cls.store = Artifacts(cls.art_dir)
        cls.reg = ca.load_registry()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def _section(self, text: str) -> dict:
        sec = ctxmod.verify_result_section(text, self.store)
        self.assertIsNotNone(sec)
        return sec

    def _plan(self, budget: int, sections: list[dict]) -> dict:
        return {"task": {"budget": budget, "agent": "fixture"},
                "section": [{"id": "charter", "kind": "charter", "tokens": 10,
                             "source": "章程", "content": "你是夹具写手。"}] + sections}

    def _assemble(self, budget: int, sections: list[dict]) -> dict:
        plan = ca.declare_slots(self._plan(budget, sections), self.reg)
        return ca.assemble(plan, self.reg, self.art_dir, allow_foreign=True)

    def _cards(self, res: dict) -> list[dict]:
        return [c for c in res["sections"] if c["kind"] == "verify-result"]

    # ---- ① 打回场景装配：段在场、预算内全文可见 ----
    def test_reject_evidence_is_a_first_class_section(self):
        """打回证据装成 verify-result 段：预算内全文可见（不再被 2000 字符帽切）。"""
        sec = self._section(EVIDENCE)
        self.assertEqual(sec["kind"], "verify-result")
        self.assertEqual(sec["source"], "验收工位")
        res = self._assemble(200000, [sec])
        cards = self._cards(res)
        self.assertEqual(len(cards), 1)
        card = cards[0]
        self.assertEqual(card["mode"], "inline")
        self.assertEqual(card["kind"], "verify-result")
        self.assertEqual(card["trust"], "untrusted")
        # 全文可见：卡上正文解码回打回通知原文（节点名＋状态行＋失败摘录都在）。
        text = json.loads(card["content"])
        self.assertIn("【验收打回】", text)
        self.assertIn("pytest -q tests/test_x.py::test_y", text)
        self.assertIn("退出码 1", text)
        self.assertIn("AssertionError", text)
        # 原文落物件库（filtered 装载：content 逐字出自 filtered_from 原文）。
        self.assertTrue(sec["filtered_from"].startswith("artifact:"))
        self.assertEqual(sec["filtered_from"], sec["ref"])

    def test_node_name_status_and_excerpt_survive_in_the_section(self):
        """批⑲ 的真证据（节点名＋状态行＋失败摘录）逐字在段里。"""
        sec = self._section(NODE_EVIDENCE)
        res = self._assemble(200000, [sec])
        text = json.loads(self._cards(res)[0]["content"])
        self.assertIn("tests/test_x.py::test_y", text)
        self.assertIn("status=failed", text)
        self.assertIn("AssertionError", text)

    # ---- ② 超单元预算 → 转指针卡 ----
    def test_over_unit_becomes_pointer_card(self):
        """超单元（>12000 token）→ 指针卡：ref／preview／kind 三样都在，kind 不换装。"""
        big = "E" * ((VERIFY_UNIT + 6000) * 4)
        sec = self._section(big)
        res = self._assemble(200000, [sec])
        card = self._cards(res)[0]
        self.assertEqual(card["mode"], "pointer")
        self.assertEqual(card["kind"], "verify-result")        # kind 不换装
        self.assertTrue(card["ref"].startswith("artifact:"))
        self.assertTrue(card["preview"])
        self.assertLessEqual(len(card["preview"]), VERIFY_PREVIEW * 4)
        # 预览逐字出自 ref 原文（CTX-16：调用方不许自造）。
        original = ca.read_ref(card["ref"], self.art_dir)
        self.assertIn(card["preview"], original)

    def test_min_unit_semantics_share_binds_in_small_box(self):
        """批⑳甲 口径：生效上限＝min(单元, 份额×本轮预算)——小箱里份额侧先绑。"""
        # 预算 32000 → 份额 .12 → cap 3840；单元 12000 → min 选 3840。
        text = "E" * (5000 * 4)
        sec = self._section(text)
        res = self._assemble(32000, [sec])
        card = self._cards(res)[0]
        self.assertEqual(card["mode"], "pointer")               # 5000 > 3840
        # 大箱里份额侧放行（12000×.12×200000＝24000 > 单元 12000 → min 选单元）。
        sec2 = self._section(text)
        res2 = self._assemble(200000, [sec2])
        self.assertEqual(self._cards(res2)[0]["mode"], "inline")

    # ---- ③ 首轮无打回 → 无该段 ----
    def test_no_reject_means_no_section(self):
        """首轮无打回：不出该段（空段不占预算，也不占份额）。"""
        self.assertIsNone(ctxmod.verify_result_section("", self.store))
        self.assertIsNone(ctxmod.verify_result_section("   \n ", self.store))
        self.assertIsNone(ctxmod.verify_result_section(EVIDENCE, None))
        res = self._assemble(200000, [])
        self.assertEqual(self._cards(res), [])

    # ---- ④ 份额合计超限 → drop 留痕照旧 ----
    def test_share_overflow_drops_with_why(self):
        """该类合计超 share×budget → 按法册 drop 策略逐条留痕（why=over-share）。"""
        budget = 32000                       # cap＝.12×32000＝3840
        # 每节约 2000 token（8000 字符 ≈ 2000 token，一 token≈4 字符）：两节即超 cap。
        secs = [self._section(f"证据{i}" + "E" * 8000) for i in range(3)]
        res = self._assemble(budget, secs)
        dropped = [d for d in res["dropped"] if d["kind"] == "verify-result"]
        self.assertTrue(dropped, res["dropped"])
        for row in dropped:
            self.assertEqual(row["why"], "over-share")
            self.assertEqual(row["policy"], "summarize")      # 法册 drop 策略照旧
        self.assertLessEqual(len(self._cards(res)), 2)

    # ---- 交付面：模型看到的是纯文本（不是 JSON 转义形） ----
    def test_model_view_decodes_to_plain_text(self):
        """卡上存规范 JSON 文本（filtered 装载要求），模型视图解码回纯文本。"""
        sec = self._section(EVIDENCE)
        res = self._assemble(200000, [sec])
        cards = res["sections"]
        view = ctxmod._model_view(cards)
        vr = [c for c in view if c["kind"] == "verify-result"][0]
        self.assertIn("【验收打回】", vr["content"])
        self.assertNotIn("\\n", vr["content"])                 # 不是 JSON 转义形
        # 复核面逐字不动：res["sections"] 里仍是规范 JSON 文本。
        raw = [c for c in cards if c["kind"] == "verify-result"][0]
        self.assertEqual(raw["content"], json.dumps(EVIDENCE, ensure_ascii=False))


class VerifyResultRenderTest(unittest.TestCase):
    """渲染面：新种类必须有去向（政策件里没声明的 kind → 渲染失败关闭）。"""

    def test_render_policy_declares_the_kind(self):
        from sihruntime import renderpolicy
        policy = renderpolicy.load()
        self.assertIn("verify-result", policy)
        self.assertEqual(policy["verify-result"]["to"], "history")

    def test_render_policy_allows_the_new_kind(self):
        """政策件装载即验：kind 指向合法槽即可（不因新种类红）。"""
        from sihruntime import renderpolicy
        for row in renderpolicy.load().values():
            self.assertIn(row["to"], renderpolicy.SLOTS)


if __name__ == "__main__":
    unittest.main()

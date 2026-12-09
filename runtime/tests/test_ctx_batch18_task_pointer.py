"""批 18：task 小节超单元预算转指针卡——把「开局闷杀」那颗雷拆掉。

实测背景（2026-11-20 真基准烟考，django-10097 会话 s6008ab059f）：SWE-bench
Verified 的 django 题面普遍极长（该题 task 文 12630 token），而 task 小节的单元
预算只有 4000 token（注册表 `core/law/context-kinds.toml` 的 task 行）——装配器
按 CTX-16 判「超单元预算却无 ref（指针指空）」即拒装，整轮 0 产出。django 占
Verified 231/500：这颗雷不拆，全量近半数题开局闷杀。

本批是**形制通用**行为（零题目知识——长题面只是出处，不是规则），覆盖七件事：
  一 超预算 → 装配**成功**，task 转成指针卡（kind 照旧是 task，不洗成别的）；
  二 卡的 preview 与 ref 原文**逐字一致**（CTX-16：预览必须是原文子串，不许自造）；
  三 工人可用既有 expand 通道把指定行段取回（取回的是任务原文，不是 JSON 壳）；
  四 预算内的任务**逐字节不变**（回归：同一张内联小节，请求里没有指针痕迹）；
  五 物件库不可写（真异常）→ **仍拒装**（fail-closed 保留）；
  六 转指针的事实与字节数**照实落账**（请求＋账上产物）；
  七 其余小节（charter／tool-def）行为逐字节不变。
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path


from sihruntime import context as ctxmod  # noqa: E402
from sihruntime.artifacts import Artifacts  # noqa: E402
from sihruntime.canon import canonical_json, sha16  # noqa: E402
from sihruntime.devices import expand  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

AGENT = {
    "id": "writer", "charter": "写手", "provider": "scripted-writer", "model": "demo",
    "tools": ["read_file", "expand"],
    "budget": {"calls": 30, "tokens": 200000, "context_tokens": 4000},
}

#: 单元预算（注册表 task 行）——本批不写死判据，测试里现读。
TASK_UNIT = int(ctxmod.registry()["kinds"]["task"]["unit_budget_tokens"])


def _long_task(lines: int = 900) -> str:
    """造一份超单元预算的长题面（形制通用：纯文本，不带任何题目知识）。"""
    return "".join(f"第 {i:04d} 行：任务正文的一行，含上下文与回溯。\n"
                   for i in range(1, lines + 1))


def _build(tmp: Path, task: str, store=None, budget: int = 32000) -> dict:
    """装一轮上下文（走真装配器＋真物件库）。"""
    store = store if store is not None else Artifacts(tmp / "artifacts")
    return ctxmod.assemble_for_turn(
        agent=AGENT, task=task, history=[], session="s", turn=0, step="investigate",
        artifacts_dir=tmp / "artifacts", budget=budget, store=store)


def _task_card(built: dict) -> dict:
    cards = [c for c in built["blob"]["sections"] if c["id"] == "task"]
    assert len(cards) == 1, cards
    return cards[0]


class LongTaskPointer(unittest.TestCase):
    """一～三：超预算 → 指针卡；预览逐字；expand 取回原文。"""

    def test_long_task_assembles_into_pointer_card(self):
        """2 万字题面 → 装配成功，task 转指针卡（ref／preview 在场，kind 照旧 task）。"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            task = _long_task()
            self.assertGreater(ctxmod.section_tokens(task, "user"), TASK_UNIT)

            built = _build(tmp, task)                    # 不抛＝装成了（此前是拒装）

            card = _task_card(built)
            self.assertEqual(card["kind"], "task")        # 不洗成别的（CTX-09 精神）
            self.assertEqual(card["mode"], "pointer")
            self.assertTrue(card["pointer"]["ref"].startswith("artifact:"), card)
            self.assertTrue(built["request"]["task_pointer"]["preview"], card)
            # 指针卡自身很小：真正的全文在 ref 后面
            self.assertLessEqual(card["tokens"], TASK_UNIT)
            # 别的节照旧在（装配没塌）
            kinds = {c["kind"] for c in built["blob"]["sections"]}
            self.assertIn("charter", kinds)

    def test_preview_is_verbatim_prefix_of_ref_original(self):
        """CTX-16：预览逐字截自 ref 原文（原文子串，不许调用方自造）。"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            task = _long_task()
            built = _build(tmp, task)
            card = _task_card(built)

            mod = ctxmod._assembler()
            original = mod.read_ref(card["pointer"]["ref"], tmp / "artifacts")
            preview = built["request"]["task_pointer"]["preview"]

            self.assertEqual(preview, original[:ctxmod.POINTER_PREVIEW].strip())
            self.assertIn(preview, original)             # 原文子串
            self.assertLessEqual(len(preview), ctxmod.POINTER_PREVIEW)
            # 物件库里那份原文确实带着任务全文（不是空壳）
            self.assertGreater(len(original), len(task))

    def test_expand_channel_retrieves_task_text_lines(self):
        """既有 expand 通道照旧能按行取回任务原文（CTX-22 展开计费不动）。"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            task = _long_task()
            built = _build(tmp, task)
            card = _task_card(built)
            ref = card["pointer"]["ref"]
            art = Artifacts(tmp / "artifacts")

            got = expand(tmp, ref, 10, 12, store=art)
            self.assertEqual(got["text"], "\n".join(task.splitlines()[9:12]))
            self.assertEqual(got["total_lines"], len(task.splitlines()))
            self.assertIn(got["text"], task)

    def test_pointer_card_records_size_and_expand_tool(self):
        """卡上带大小与取回通道（模型据此知道全文多长、按哪条路取回）。"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            task = _long_task()
            built = _build(tmp, task)
            ptr = built["request"]["task_pointer"]

            self.assertTrue(ptr["pointer"].startswith("artifact:"), ptr)
            self.assertEqual(ptr["size_bytes"], len(task.encode("utf-8")))
            self.assertEqual(ptr["total_lines"], len(task.splitlines()))
            self.assertEqual(ptr["expand_tool"], "expand")
            # 指针卡自报的大小不得低于按 ref 原文折算的下界（CTX-10）
            self.assertGreaterEqual(ptr["size_tokens"],
                                    -(-len(canonical_json(task)) // 4))


class InBudgetUnchanged(unittest.TestCase):
    """四／七：预算内逐字节不变；其余小节照旧。"""

    def test_short_task_section_is_byte_identical(self):
        """预算内的 task 小节与批 18 之前逐字节一致（无 mode／ref／preview）。"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            task = "统计这个文件"
            sec = ctxmod.task_section(task, store=Artifacts(tmp / "artifacts"))
            self.assertEqual(sec, {
                "id": "task", "kind": "task",
                "tokens": ctxmod.section_tokens(task, "user"),
                "source": "user", "content": task, "version": sha16(task)})

    def test_short_task_assembles_inline_unchanged(self):
        """预算内 → 内联小节；请求里 task 正文照旧；没有指针痕迹。"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            task = "统计这个文件"
            built = _build(tmp, task)

            card = _task_card(built)
            self.assertEqual(card["mode"], "inline")
            self.assertNotIn("pointer", card)
            self.assertEqual(built["request"]["task"], task)
            self.assertNotIn("task_pointer", built["request"])

    def test_other_sections_unchanged_when_task_goes_pointer(self):
        """task 转指针时，charter／tool-def 等其余小节一字不改。"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            art = Artifacts(tmp / "artifacts")
            short = ctxmod.build_sections(AGENT, "短任务", [], store=art)
            long_ = ctxmod.build_sections(AGENT, _long_task(), [], store=art)

            def rest(sections):
                return [s for s in sections if s["id"] != "task"]

            self.assertEqual(rest(short), rest(long_))


class FailClosed(unittest.TestCase):
    """五：物件库不可写 → 仍拒装（超预算本身不再是拒装理由，真异常仍是）。"""

    def test_assembler_still_refuses_refless_over_budget_task(self):
        """病根对照：装配器对「超限却无 ref」的 task 小节**仍然拒装**（指针指空）。

        本批补的是「把全文落库、补上 ref」——不是把法源侧的闸松掉：法源侧一行未改，
        缺 ref 的超限小节照样拒装。
        """
        mod = ctxmod._assembler()
        reg = ctxmod.registry()
        task = _long_task()
        sec = {"id": "task", "kind": "task",
               "tokens": ctxmod.section_tokens(task, "user"),
               "source": "user", "content": task, "version": sha16(task)}
        with tempfile.TemporaryDirectory() as tmp:
            plan = {"task": {"budget": 32000, "agent": "writer", "round": 0},
                    "section": [sec]}
            mod.declare_slots(plan, reg)
            with self.assertRaises(mod.AssembleError) as cm:
                mod.assemble(plan, reg, Path(tmp), allow_foreign=True)
        self.assertIn("指针指空", str(cm.exception))

    def test_store_error_refuses(self):
        """物件库写不进去（真异常）→ ContextError，不许静默退回内联。"""
        class BrokenStore:
            def put(self, obj):
                raise OSError("物件库写不进：磁盘满")

        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            with self.assertRaises(ctxmod.ContextError) as cm:
                _build(tmp, _long_task(), store=BrokenStore())
            self.assertIn("落不了", str(cm.exception))

    def test_unwritable_store_refuses(self):
        """真把库根写成只读 → 拒装（跑在 root 下时跳过：权限不拦得住）。"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            root = tmp / "artifacts"
            root.mkdir()
            art = Artifacts(root)
            os.chmod(root, 0o500)
            try:
                try:
                    built = _build(tmp, _long_task(), store=art)
                except ctxmod.ContextError:
                    return                          # 拒装＝本批要的
                self.fail(f"只读库竟装成了：{built['blob']['sections']}")
            finally:
                os.chmod(root, 0o700)

    def test_no_store_refuses(self):
        """没有物件库 → 拒装（落不了全文即拒装，fail-closed 保留）。"""
        with self.assertRaises(ctxmod.ContextError) as cm:
            ctxmod.task_section(_long_task(), store=None)
        self.assertIn("拒装", str(cm.exception))


class LedgerAccounting(unittest.TestCase):
    """六：转指针的事实与字节数照实落账。"""

    def test_blob_records_pointer_fact_and_bytes(self):
        """账上产物里看得见「task 成了指针卡＋多少字节」。"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            task = _long_task()
            built = _build(tmp, task)
            card = _task_card(built)

            self.assertEqual(card["pointer"]["size_bytes"],
                             len(task.encode("utf-8")))
            self.assertTrue(card["pointer"]["ref"].startswith("artifact:"), card)
            self.assertGreater(card["pointer"]["size_tokens"], TASK_UNIT)

    def test_in_budget_blob_has_no_pointer_key(self):
        """预算内：产物字节不因本批漂移（没有 pointer 键）。"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            built = _build(tmp, "统计这个文件")
            card = _task_card(built)
            self.assertEqual(set(card), {"id", "kind", "mode", "tokens",
                                         "version", "trust", "derivation",
                                         "slot", "declared_slot"})


if __name__ == "__main__":
    unittest.main()

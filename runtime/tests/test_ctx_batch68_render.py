"""批 68：装配即送达——装配单上的小节正文必须真的进模型所见 payload。

病根（两次同形）：批 17 的 `locator`、批 67 的 `memory` 都在装配单与账本里，
`build_messages` 却从没读它们——模型一次也没见过。这不是两个 bug，是装配
（assemble）与渲染（render）之间没有契约。

本批立一条不变量并把它做成测得到的断言：

    装配即送达：凡装配单上 mode="inline" 的小节，若其 kind 在
    render_policy.toml 里指定了消息槽（system／user／user_prefix／history），
    其正文必须**逐字**出现在最终 payload 的消息正文里；指针卡给 ref＋preview，
    不给正文。kind 未在政策件声明 → 渲染失败关闭（不静默丢）。

覆盖：
  一 五种 kind 的块 → 每种正文逐字出现在 payload；
  二 未声明的 kind → 拒（失败关闭）；
  三 不传 blocks → 老路径 payload 与改前逐字节一致（快照 hash，两例）；
  四 memory 正文进 payload（直接针对批 67 的病）；
  五 policy 的 order 小的先出现（打乱块序也一样）；
  六 指针卡：正文不要求出现，ref／preview 必须在；
  七 channel 种类不进消息面（豁免是政策件里的数据，不是隐藏分支）；
  八 政策件覆盖装配适配器会产出的全部 kind；
  九 assemble_for_turn 产出的 blocks 与 inline 小节正文逐字对齐；
  十 blocks 形状（kind／text／order）与 order 单调；
  十一 政策件坏件即拒（未知槽／消息槽缺 order／同 kind 写两次）；
  十二 user_prefix／history 两个槽真按政策件生效；
  十三 政策件路径读不了 → 渲染失败关闭。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


from sihruntime import context as ctxmod  # noqa: E402
from sihruntime import devices  # noqa: E402
from sihruntime.artifacts import Artifacts  # noqa: E402
from sihruntime.providers import (  # noqa: E402
    RenderError, build_messages, render_request)
from sihruntime.renderpolicy import RenderPolicyError  # noqa: E402
from sihruntime.renderpolicy import load as load_policy  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

#: 改前快照（批 68 之前用同一份固定请求现算），用来钉住老路径逐字节不变。
LEGACY_BODY_SHA256 = "d2d7b75fa968e24e8f08253a3dfc032d43a73ccbba5c844a05094582d5fd55f8"
LEGACY_LOCATOR_BODY_SHA256 = (
    "941531b8b313f4efddadeaa230186775947a127c2b0151adafb451732f623b37")

CHARTER = "你是写手。先看再改。"
RULE = "第三轮前交第一版补丁。"
MEMORY = "- ab12cd34 [project/0d raw:manual] calc.py 的 add 是唯一要改的地方。"
LOCATOR = "calc.py:add:1 [1-2] 任务词命中"
TASK = "修 calc.py 的 add"
UNIQUE_MEMORY_PHRASE = "唯一要改的地方"


def _legacy_request(**extra) -> dict:
    req = {
        "agent": "writer", "charter": CHARTER, "task": TASK,
        "turn": 0, "step": "investigate", "session": "s1",
        "history": [{"tool": "read_file", "args": {"path": "calc.py"},
                     "result": {"text": "def add(a, b):\n    return a - b\n"},
                     "out_hash": "abc12345"}],
        "tools": ["read_file"], "estimate_tokens": 120,
    }
    req.update(extra)
    return req


def _blocks(order=(("charter", CHARTER), ("project-rule", RULE),
                   ("memory", MEMORY), ("locator", LOCATOR), ("task", TASK))):
    return [{"kind": kind, "text": text, "order": i}
            for i, (kind, text) in enumerate(order)]


def _payload_text(request: dict, model: str = "demo") -> str:
    """payload 里模型能读到的一切正文（解码后的消息正文，不是 JSON 转义字节）。"""
    out = render_request(request, model)
    return "\n".join(str(m.get("content", "")) for m in out["payload"]["messages"])


class InvariantTest(unittest.TestCase):
    """一／四：装配即送达——五种 kind 的正文逐字进 payload。"""

    def test_five_kinds_verbatim_in_payload(self):
        text = _payload_text(_legacy_request(blocks=_blocks()))
        for kind, body in (("charter", CHARTER), ("project-rule", RULE),
                           ("memory", MEMORY), ("locator", LOCATOR),
                           ("task", TASK)):
            self.assertIn(body, text, f"kind={kind} 的正文没进 payload")

    def test_memory_body_reaches_payload(self):
        # 批 67 的病：memory 小节 9/9 轮都在装配单里，body 9/9 份都没有正文。
        req = _legacy_request(blocks=_blocks())
        req["memory"] = {"ids": ["ab12cd34"], "tokens": 20, "text": MEMORY}
        body = render_request(req, "demo")["body"]
        self.assertIn(UNIQUE_MEMORY_PHRASE, body)      # 单行正文，字节面也命中
        self.assertIn(MEMORY, _payload_text(req))

    def test_no_block_is_silently_dropped(self):
        # 每种声明在消息槽的块都必须在消息正文里出现一次（不许重复、不许丢）。
        text = _payload_text(_legacy_request(blocks=_blocks()))
        for body in (CHARTER, RULE, MEMORY, LOCATOR, TASK):
            self.assertEqual(text.count(body), 1, body)


class FailClosedTest(unittest.TestCase):
    """二：未声明的 kind → 拒（不静默丢）。"""

    def test_undeclared_kind_rejected(self):
        req = _legacy_request(blocks=[{"kind": "mystery", "text": "秘密", "order": 0}])
        with self.assertRaises(RenderError) as ctx:
            build_messages(req)
        self.assertIn("mystery", str(ctx.exception))
        self.assertIn("render_policy", str(ctx.exception))

    def test_bad_block_shape_rejected(self):
        with self.assertRaises(RenderError):
            build_messages(_legacy_request(blocks=["not-a-dict"]))
        with self.assertRaises(RenderError):
            build_messages(_legacy_request(blocks=[{"kind": "charter"}]))
        with self.assertRaises(RenderError):
            build_messages(_legacy_request(blocks={"kind": "charter"}))

    def test_missing_policy_file_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "nope.toml"
            with mock.patch.dict(os.environ, {"SIH_RENDER_POLICY": str(missing)}):
                with self.assertRaises(RenderError):
                    build_messages(_legacy_request(blocks=_blocks()))


class LegacyByteIdenticalTest(unittest.TestCase):
    """三：不传 blocks → 老路径 payload 与改前逐字节一致。"""

    def test_plain_request_hash_unchanged(self):
        out = render_request(_legacy_request(), "deepseek-v4.1-flash")
        self.assertEqual(out["body_hash"], LEGACY_BODY_SHA256)

    def test_locator_request_hash_unchanged(self):
        # 批 17 的老特例（locator 拼进 system）在无 blocks 时必须原样保留。
        req = _legacy_request(locator={"text": "calc.py:add:1 [1-2] 任务词命中",
                                       "derivation": "ev:r1"})
        out = render_request(req, "deepseek-v4.1-flash")
        self.assertEqual(out["body_hash"], LEGACY_LOCATOR_BODY_SHA256)


class OrderTest(unittest.TestCase):
    """五：policy 的 order 小的先出现，与块在列表里的先后无关。"""

    def test_policy_order_wins_over_block_order(self):
        shuffled = _blocks(order=(("locator", LOCATOR), ("task", TASK),
                                  ("memory", MEMORY), ("charter", CHARTER),
                                  ("project-rule", RULE)))
        messages, _, _ = build_messages(_legacy_request(blocks=shuffled))
        system = messages[0]["content"]
        pos = [system.index(x) for x in (CHARTER, RULE, MEMORY, LOCATOR)]
        self.assertEqual(pos, sorted(pos), system)
        self.assertEqual(messages[1]["content"], TASK)

    def test_same_kind_keeps_assembly_order(self):
        rules = [{"kind": "project-rule", "text": f"规矩{i}", "order": i}
                 for i in range(3)]
        blocks = _blocks() + rules
        system = build_messages(_legacy_request(blocks=blocks))[0][0]["content"]
        self.assertLess(system.index("规矩0"), system.index("规矩1"))
        self.assertLess(system.index("规矩1"), system.index("规矩2"))
        self.assertEqual(system.count("【本步约束】"), 1)   # 表头只出一次


class PointerTest(unittest.TestCase):
    """六：指针卡——正文不要求出现，ref／preview 必须在。"""

    def _pointer_card(self, tmp: Path) -> dict:
        art = Artifacts(tmp / "artifacts")
        entries = [{"path": "src/" + "a" * 90 + f"{i}.py", "symbol": "f" * 90,
                    "lineno": 10, "span": [9, 10], "reason": "堆栈命中"}
                   for i in range(3)]
        card = ctxmod.locator_section(entries, "0123456789abcdef", art)
        self.assertEqual(card["mode"], "pointer")
        return card

    def test_pointer_gives_ref_and_preview_not_body(self):
        with tempfile.TemporaryDirectory() as tmp:
            card = self._pointer_card(Path(tmp))
            blocks = ctxmod._blocks_of([card])
            self.assertEqual(len(blocks), 1)
            text = _payload_text(_legacy_request(blocks=blocks))
            self.assertTrue(card["ref"].startswith("artifact:"))
            self.assertTrue(card["preview"].strip())
            self.assertIn(card["ref"], text)
            self.assertIn(card["preview"], text)
            self.assertNotIn(card["content"], text)     # 正文不进（只在 ref 后面）


class ChannelTest(unittest.TestCase):
    """七：channel 种类不进消息面（豁免是政策件里的数据）。"""

    def test_channel_kinds_not_rendered(self):
        blocks = _blocks() + [
            {"kind": "tool-result", "text": "长结果原文不该重复进 system", "order": 5},
            {"kind": "tool-def", "text": "read_file｜sig｜spec", "order": 6},
            {"kind": "history", "text": "history:summary 摘要", "order": 7},
        ]
        text = _payload_text(_legacy_request(blocks=blocks))
        for body in ("长结果原文不该重复进 system", "read_file｜sig｜spec",
                     "history:summary 摘要"):
            self.assertNotIn(body, text)
        self.assertIn(CHARTER, text)                    # 消息槽照常送达

    def test_policy_declares_three_channels(self):
        policy = load_policy()
        for kind in ("tool-def", "tool-result", "history"):
            self.assertEqual(policy[kind]["to"], "channel", kind)


class PolicyCoverageTest(unittest.TestCase):
    """八：政策件覆盖装配适配器会产出的全部 kind。"""

    def _rich_sections(self, tmp: Path) -> list[dict]:
        art = Artifacts(tmp / "artifacts")
        history = [{"tool": "read_file", "args": {"path": "calc.py"},
                    "result": {"text": "def add(a, b):\n    return a - b\n"},
                    "out_hash": "abc12345"}]
        evidence = {"path": "test/test_calc.py", "symbol": "test_add",
                    "source_text": "def test_add():\n    assert add(1, 2) == 3\n",
                    "span": {"start": 1, "end": 2}}
        return ctxmod.build_sections(
            {"id": "writer", "charter": CHARTER, "tools": ["read_file"]},
            TASK, history, store=art,
            locator={"entries": [{"path": "calc.py", "symbol": "add",
                                  "lineno": 1, "span": [1, 2],
                                  "reason": "任务词命中"}],
                     "source_run": "0123456789abcdef"},
            test_evidence=evidence,
            constraints=[{"id": "scope", "text": RULE}])

    def test_every_produced_kind_is_declared(self):
        policy = load_policy()
        with tempfile.TemporaryDirectory() as tmp:
            sections = self._rich_sections(Path(tmp))
        kinds = {sec["kind"] for sec in sections}
        self.assertTrue({"charter", "task", "project-rule", "locator",
                         "tool-def", "tool-result", "history"} <= kinds, kinds)
        undeclared = sorted(k for k in kinds if k not in policy)
        self.assertEqual(undeclared, [])
        for kind in kinds:
            if policy[kind]["to"] != "channel":
                self.assertIsInstance(policy[kind]["order"], int)


class AssembledBlocksTest(unittest.TestCase):
    """九／十：assemble_for_turn 产出的 blocks 与 inline 小节正文逐字对齐。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.root = self.tmp / "workspace"
        self.root.mkdir()
        self._old_dir = os.environ.get("SIH_MEMORY_DIR")
        os.environ["SIH_MEMORY_DIR"] = str(self.tmp / "memory")

    def tearDown(self):
        if self._old_dir is None:
            os.environ.pop("SIH_MEMORY_DIR", None)
        else:
            os.environ["SIH_MEMORY_DIR"] = self._old_dir
        self._tmp.cleanup()

    def _assemble(self) -> dict:
        art = Artifacts(self.tmp / "artifacts")
        devices.memory(self.root, "append", "agent",
                       text="pytest fixture discovery uses conftest.py",
                       kind="fact", confidence=0.9)
        return ctxmod.assemble_for_turn(
            agent={"id": "writer", "charter": CHARTER, "tools": ["read_file"]},
            task=TASK, history=[], session="s", turn=0,
            step="investigate", artifacts_dir=self.tmp / "artifacts",
            budget=8000, store=art,
            constraints=[{"id": "scope", "text": RULE}],
            locators={"entries": [{"path": "calc.py", "symbol": "add",
                                   "lineno": 1, "span": [1, 2],
                                   "reason": "任务词命中"}],
                      "source_run": "0123456789abcdef"},
            memory_root=self.root, memory_query="pytest fixture discovery")

    def test_blocks_cover_inline_sections_verbatim(self):
        built = self._assemble()
        cards = built["blob"]["sections"]
        blocks = built["request"]["blocks"]
        policy = load_policy()
        inline_kinds = [c["kind"] for c in cards
                        if c["mode"] == "inline"
                        and policy[c["kind"]]["to"] != "channel"]
        self.assertGreaterEqual(len(inline_kinds), 5,
                                "夹具应产出 charter/rule/task/memory/locator")
        self.assertEqual([b["kind"] for b in blocks], inline_kinds)
        text = _payload_text(built["request"])
        for blk in blocks:                      # 装配即送达（真装配单 → 真 payload）
            self.assertIn(blk["text"], text, blk["kind"])

    def test_blocks_shape_and_order(self):
        blocks = self._assemble()["request"]["blocks"]
        for i, blk in enumerate(blocks):
            self.assertEqual(set(blk), {"kind", "text", "order"})
            self.assertIsInstance(blk["order"], int)
            self.assertEqual(blk["order"], i)
            self.assertTrue(blk["text"].strip())

    def test_memory_block_renders_into_payload(self):
        built = self._assemble()
        mem = next(b for b in built["request"]["blocks"] if b["kind"] == "memory")
        self.assertIn("pytest fixture discovery", mem["text"])
        text = _payload_text(built["request"])
        self.assertIn(mem["text"], text)                 # 批 67 的病根在这里钉住
        self.assertIn("【记忆】", text)


class PolicyFileTest(unittest.TestCase):
    """十一：政策件坏件即拒（失败关闭，不猜默认值）。"""

    def _load_with(self, body: str):
        tmp = tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False,
                                          encoding="utf-8")
        tmp.write(body)
        tmp.close()
        self.addCleanup(lambda: os.unlink(tmp.name))
        with mock.patch.dict(os.environ, {"SIH_RENDER_POLICY": tmp.name}):
            return load_policy()

    def test_unknown_slot_rejected(self):
        with self.assertRaises(RenderPolicyError):
            self._load_with('[[slot]]\nkind = "charter"\nto = "nowhere"\norder = 1\n')

    def test_message_slot_requires_order(self):
        with self.assertRaises(RenderPolicyError):
            self._load_with('[[slot]]\nkind = "charter"\nto = "system"\n')

    def test_duplicate_kind_rejected(self):
        with self.assertRaises(RenderPolicyError):
            self._load_with('[[slot]]\nkind = "a"\nto = "system"\norder = 1\n'
                            '[[slot]]\nkind = "a"\nto = "system"\norder = 2\n')

    def test_empty_policy_rejected(self):
        with self.assertRaises(RenderPolicyError):
            self._load_with("# 空政策件\n")


class OptionalSlotsTest(unittest.TestCase):
    """十二：user_prefix／history 两槽真按政策件生效（渲染器零 if/else 特例）。"""

    def _run_with(self, body: str, request: dict) -> list[dict]:
        tmp = tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False,
                                          encoding="utf-8")
        tmp.write(body)
        tmp.close()
        self.addCleanup(lambda: os.unlink(tmp.name))
        with mock.patch.dict(os.environ, {"SIH_RENDER_POLICY": tmp.name}):
            return build_messages(request)[0]

    def test_user_prefix_goes_before_task(self):
        policy = ('[[slot]]\nkind = "memory"\nto = "user_prefix"\norder = 1\n'
                  '[[slot]]\nkind = "task"\nto = "user"\norder = 1\n')
        blocks = [{"kind": "memory", "text": MEMORY, "order": 0},
                  {"kind": "task", "text": TASK, "order": 1}]
        msgs = self._run_with(policy, _legacy_request(blocks=blocks))
        user = msgs[1]["content"]
        self.assertLess(user.index(MEMORY), user.index(TASK))
        self.assertEqual(msgs[0]["content"], "")          # 未声明的种类不猜

    def test_history_slot_goes_after_history_messages(self):
        policy = ('[[slot]]\nkind = "memory"\nto = "history"\norder = 1\n'
                  '[[slot]]\nkind = "task"\nto = "user"\norder = 1\n')
        blocks = [{"kind": "memory", "text": MEMORY, "order": 0},
                  {"kind": "task", "text": TASK, "order": 1}]
        msgs = self._run_with(policy, _legacy_request(blocks=blocks))
        roles = [m["role"] for m in msgs]
        # system, user, 工具问答, 历史槽（memory）, 阶段提示
        self.assertEqual(roles, ["system", "user", "assistant", "tool",
                                 "user", "user"])
        self.assertIn(MEMORY, msgs[4]["content"])
        self.assertNotIn(MEMORY, msgs[5]["content"])

    def test_unused_task_block_falls_back_to_request_task(self):
        # 只补几块（没有 task 块）时，任务正文仍从 request["task"] 进 user 消息。
        policy = '[[slot]]\nkind = "memory"\nto = "system"\norder = 1\n'
        blocks = [{"kind": "memory", "text": MEMORY, "order": 0}]
        msgs = self._run_with(policy, _legacy_request(blocks=blocks))
        self.assertIn(MEMORY, msgs[0]["content"])
        self.assertEqual(msgs[1]["content"], TASK)


if __name__ == "__main__":
    unittest.main()

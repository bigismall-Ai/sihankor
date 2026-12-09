"""批 29A：工具面 schema 驱动（外部 tool_specs）＋未知工具名不再静默丢弃。

覆盖：
  一 不传 `tool_specs` → 请求体与改前**逐字节一致**（固定请求的快照哈希）；
  二 传自定义 `tool_specs`（3 个假工具）→ 原样出现在请求里（不查白名单、不改写）；
  三 未知工具名（老路径）→ `ProviderError`，错误里点名；
  四 任务类别带 `tool_specs` 文件 → 加载成功，`session.opened.tool_specs_source`
     记文件名，模型请求里真出现外部工具表；
  五 文件缺失／JSON 坏／形状不对／文件与内联同给 → 加载即拒（失败关闭）；
  六 自定义工具调用返回 → 正确渲染成 assistant tool_call ＋ tool 结果；
  七 OpenAI 兼容端口能解析自定义工具调用。

注意：本批只解决「发得出去、渲染得对」；工具**执行**仍归引擎既有分派。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime import gates as gatesmod  # noqa: E402
from sihruntime.devices import PLATES  # noqa: E402
from sihruntime.engine import Engine  # noqa: E402
from sihruntime.policy import PolicyError, load_tasks  # noqa: E402
from sihruntime.providers import (  # noqa: E402
    ENGINE_ONLY_TOOLS, TOOL_SCHEMAS, OpenAICompatible, ProviderError,
    _final, render_request, tool_specs,
)
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

#: 改前快照（批 29A 之前，用同一份固定请求现算）：请求体 sha256 与渲染器指纹。
GOLDEN_BODY_SHA256 = "84afe0925ab65fac83f27012facf176fe79c5a0d8869eaa635e2632db023261d"
# 批 40-A：TOOL_SCHEMAS 新增 present／task_done（工具说明书是渲染器指纹的组成部分），
# 版本随说明书换；固定请求不含这两件，故 body 哈希逐字节不变（上面那行仍是旧值）。
# 批 40-B：再添 shell／background_job／ask_user 三件；同理，固定请求不含它们，
# body 哈希不变，只有说明书指纹换版。
# 批 46：websearch 增 packs／lang，webindex 增 pack（跨包检索与包卷）；同理。
# 批 48：新增 write_file／edit_file（构建工的两只手）；固定请求不含它们，
# body 哈希仍逐字节不变，只有说明书指纹换版。
# 批 63：新增 worktree 三件与 symbol_search；固定请求不含它们，body 哈希
# 仍逐字节不变，只有说明书指纹换版。
# 批 64：新增 memory；同理，固定请求不含它，body 哈希不变，只有指纹换版。
# 批 65：memory 增 verify 动作与 archive 参数、compact 写明归档；固定请求不含
# memory，body 哈希仍逐字节不变，只有说明书指纹换版。
# 批 68：渲染判据面新增 `render_policy`（kind→槽的去向表）；固定请求不带
# `blocks`（老路径），body 哈希仍逐字节不变，只有判据面指纹换版。
# B4（2026-11-10）：`render_policy` 加 intent-tree 一行（树 → user_prefix）；固定请求
# 不只不带 blocks，也没有树，body 哈希仍逐字节不变，只有判据面指纹换版。
# 真跑修复批二（live2 phase2 现场，2026-11-13）：task_done 说明书补 validation 形状
# 正反例（判法不动）；固定请求不含 task_done，body 哈希仍逐字节不变，只有指纹换版。
# 冷热面一批（law/ctx-cold-hot）：渲染去向政策件新增 `cold-summary` 一行（冷面摘要 →
# system／order 50）——固定请求不带 blocks，正文仍逐字节不变，只有判据面指纹换版。
# 批 78：渲染去向政策件新增 `progress-mirror` 一行（进步镜 → system／order 55）——同理：
# 固定请求不带 blocks，body 哈希仍逐字节不变，只有判据面指纹换版。
#: 批 81：探针通道批新增两支笔（write_probe／run_probe）进**工具说明书**
#: （TOOL_SCHEMAS）⇒ 渲染器**判据面指纹**换版（同批78 先例：render_policy 加一行
#: 也是同一处置）——**正文哈希仍逐字节不变**（固定请求不带那两支笔；本测试第一行
#: 的 body_hash 断言照旧成立，即「请求体没变」由机器钉着）。
GOLDEN_RENDERER_VERSION = "5e565aec2f2858dc"  # bench 引擎修复批（2026-12-04）：render_policy 加 session-legacy 行（park 遗产 → system／order 56）→判据面指纹换版（照批78／批81 同款处置）；正文哈希不变（固定请求不带 blocks）

FIXED_REQUEST = {
    "agent": "writer",
    "charter": "你是写手。",
    "task": "修 add 函数",
    "turn": 0,
    "step": "investigate",
    "session": "s-deadbeef",
    "history": [],
    # 故意混入两个引擎专用名（git_status／git_diff）：它们是旧请求体里被静默跳过
    # 的那一类，改后仍不许出现在请求里，也不许报错。
    "tools": ["read_file", "search", "git_status", "git_diff", "propose_patch"],
}

FAKE_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "lookup_order",
            "description": "按订单号查订单状态",
            "parameters": {
                "type": "object",
                "properties": {"order_id": {"type": "string"}},
                "required": ["order_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "refund_order",
            "description": "发起退款（外部系统）",
            "parameters": {
                "type": "object",
                "properties": {"order_id": {"type": "string"},
                               "amount": {"type": "number"}},
                "required": ["order_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "weather",
            "description": "查天气",
            "parameters": {
                "type": "object",
                "properties": {"city": {"type": "string"}},
                "required": ["city"],
            },
        },
    },
]

AGENTS_MIN = """\
[agent.writer]
charter = "写手：先看再改。"
provider = "test-b29-final"
model = "demo"
tools = ["read_file", "search", "git_status"]
budget = { calls = 5, tokens = 10000, context_tokens = 4000 }
max_turns = 2
"""

PLAN_MIN = """\
[plan.p]
description = "批 29A 外部工具表夹具"

[[plan.p.step]]
id = "investigate"
agent = "writer"
needs = []
"""

TASKS_WITH_SPECS = """\
[task.t29]
description = "客服非代码任务（工具由任务传入）"
plan = "p"
profile = "default"
gate = "tests_pass"
tool_specs = "tools.json"
"""

TASKS_INLINE = """\
[task.t29]
description = "内联工具表"
plan = "fix_bug"
profile = "default"
gate = "tests_pass"
tool_specs_inline = [
  { type = "function", function = { name = "weather", description = "查天气", parameters = { type = "object", properties = { city = { type = "string" } } } } },
]
"""


class _FinalProvider:
    """第一轮就 final（工具表只关心发出去什么，不关心执行）。"""

    last_request: dict | None = None

    def complete(self, request: dict) -> dict:
        type(self).last_request = json.loads(json.dumps(request))
        return _final("已交卷")


def _register_final():
    from sihruntime.providers import PROVIDERS
    PROVIDERS.setdefault("test-b29-final", _FinalProvider)


def _clean_env():
    for key in ("SIH_TASK", "SIH_PLAN", "SIH_TEST_SELECTOR", "SIH_TEST_PYTHON",
                "SIH_PROVIDER", "SIH_MODEL"):
        os.environ.pop(key, None)


def _make_plain_repo(tmp: Path) -> Path:
    repo = tmp / "repo"
    repo.mkdir()
    (repo / "README.md").write_text("非代码任务夹具\n", encoding="utf-8")
    return repo


def _run_engine(tmp: Path) -> tuple[Engine, str]:
    _register_final()
    _clean_env()
    _FinalProvider.last_request = None
    repo = _make_plain_repo(tmp)
    (tmp / "agents.toml").write_text(AGENTS_MIN, encoding="utf-8")
    (tmp / "plan.toml").write_text(PLAN_MIN, encoding="utf-8")
    (tmp / "tasks.toml").write_text(TASKS_WITH_SPECS, encoding="utf-8")
    (tmp / "tools.json").write_text(
        json.dumps(FAKE_TOOLS, ensure_ascii=False), encoding="utf-8")
    eng = Engine(tmp / "run", agents_path=tmp / "agents.toml",
                 plans_path=tmp / "plan.toml", demo_src=repo)
    sid = eng.create("查一下订单 42", arm="C", task_class="t29")
    return eng, sid


def _opened(eng: Engine, sid: str) -> dict:
    return next(ev["payload"] for ev in eng.session(sid).ledger.events
                if ev["type"] == "session.opened")


class DefaultPathByteIdentical(unittest.TestCase):
    """一 不传 tool_specs：请求体逐字节等于改前快照。"""

    def test_fixed_request_unchanged(self):
        out = render_request(dict(FIXED_REQUEST), "demo")
        self.assertEqual(out["body_hash"], GOLDEN_BODY_SHA256)
        self.assertEqual(out["renderer_version"], GOLDEN_RENDERER_VERSION)
        # 引擎专用工具名照旧不发（旧行为），认识的三个照旧发。
        names = [t["function"]["name"] for t in out["payload"]["tools"]]
        self.assertEqual(names, ["read_file", "search", "propose_patch"])

    def test_engine_only_names_are_not_errors(self):
        # git_status／git_diff 等仍在册，只是不进模型面——不许被当成未知名字。
        self.assertEqual(tool_specs(["git_status", "git_diff", "apply_patch"]), [])

    def test_registry_partition_covers_every_plate(self):
        # 铭牌册的每个名字都被显式分类：发模型（TOOL_SCHEMAS）或引擎专用。
        self.assertEqual(set(PLATES), set(TOOL_SCHEMAS) | set(ENGINE_ONLY_TOOLS))


class ExternalToolSpecs(unittest.TestCase):
    """二 自定义工具表原样进请求。"""

    def test_custom_specs_passthrough(self):
        request = dict(FIXED_REQUEST, tool_specs=FAKE_TOOLS)
        out = render_request(request, "demo")
        self.assertEqual(out["payload"]["tools"], FAKE_TOOLS)
        self.assertEqual(out["payload"]["tool_choice"], "auto")
        names = [t["function"]["name"] for t in out["payload"]["tools"]]
        self.assertEqual(names, ["lookup_order", "refund_order", "weather"])
        # 内置工具不再混进来（原样发出＝不并表）。
        self.assertNotIn("read_file", names)

    def test_empty_external_specs_means_no_tools(self):
        # 显式空表＝「不给工具」，不能被回落成内置白名单。
        out = render_request(dict(FIXED_REQUEST, tool_specs=[]), "demo")
        self.assertNotIn("tools", out["payload"])


class UnknownToolName(unittest.TestCase):
    """三 老路径的未知名字不再静默丢弃。"""

    def test_unknown_name_raises_with_name(self):
        with self.assertRaises(ProviderError) as caught:
            tool_specs(["read_file", "frobnicate"])
        self.assertIn("frobnicate", str(caught.exception))
        self.assertNotIn("read_file", str(caught.exception))

    def test_render_request_surfaces_unknown_name(self):
        request = dict(FIXED_REQUEST, tools=["read_file", "no_such_tool"])
        with self.assertRaises(ProviderError) as caught:
            render_request(request, "demo")
        self.assertIn("no_such_tool", str(caught.exception))


class TaskClassToolSpecs(unittest.TestCase):
    """四 任务类别带 tool_specs 文件：加载、落账、真发出去。"""

    def setUp(self):
        _clean_env()

    def tearDown(self):
        _clean_env()

    def test_file_loaded_and_source_recorded(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng, sid = _run_engine(Path(tmp))
            opened = _opened(eng, sid)
            self.assertEqual(opened["tool_specs_source"], "tools.json")
            self.assertEqual(eng.state(sid)["tool_specs_source"], "tools.json")
            sent = _FinalProvider.last_request
            self.assertIsNotNone(sent)
            self.assertEqual(sent["tool_specs"], FAKE_TOOLS)
            # 「所见即所发」：最终 payload 的 tools 就是外部表原样。
            payload = render_request(sent, "demo")["payload"]
            self.assertEqual(payload["tools"], FAKE_TOOLS)
            self.assertNotIn("read_file",
                             [t["function"]["name"] for t in payload["tools"]])

    def test_inline_specs_loaded(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng = Engine(tmp / "run")
            path = tmp / "tasks.toml"
            path.write_text(TASKS_INLINE, encoding="utf-8")
            tasks = load_tasks(path, eng.plans, eng.ctx_profiles,
                               gatesmod.gate_names())
            self.assertEqual(tasks["t29"]["tool_specs_source"], "inline")
            self.assertEqual(tasks["t29"]["tool_specs"][0]["function"]["name"],
                             "weather")

    def test_builtin_when_class_has_no_specs(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng = Engine(Path(tmp) / "run")
            tasks = load_tasks(RUNTIME / "agents" / "tasks.toml", eng.plans,
                               eng.ctx_profiles, gatesmod.gate_names())
            self.assertEqual(tasks["bugfix"]["tool_specs"], None)
            self.assertEqual(tasks["bugfix"]["tool_specs_source"], "")


#: 坏件夹具用默认计划件里的 fix_bug（load_tasks 先验 plan／profile／gate，
#: 计划指向错了就测不到 tool_specs 这一关）。
TASKS_WITH_SPECS_DEFAULT_PLAN = TASKS_WITH_SPECS.replace('plan = "p"',
                                                        'plan = "fix_bug"')


class FailClosedLoading(unittest.TestCase):
    """五 坏件加载即拒。"""

    def setUp(self):
        _clean_env()

    def _load(self, tmp: Path, body: str) -> dict:
        eng = Engine(tmp / "run")
        path = tmp / "tasks.toml"
        path.write_text(body, encoding="utf-8")
        return load_tasks(path, eng.plans, eng.ctx_profiles, gatesmod.gate_names())

    def test_missing_file_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            with self.assertRaises(PolicyError) as caught:
                self._load(tmp, TASKS_WITH_SPECS_DEFAULT_PLAN)
            self.assertIn("tools.json", str(caught.exception))

    def test_bad_json_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "tools.json").write_text("{not json", encoding="utf-8")
            with self.assertRaises(PolicyError):
                self._load(tmp, TASKS_WITH_SPECS_DEFAULT_PLAN)

    def test_wrong_shape_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "tools.json").write_text(
                json.dumps([{"type": "function", "function": {"name": ""}}]),
                encoding="utf-8")
            with self.assertRaises(PolicyError):
                self._load(tmp, TASKS_WITH_SPECS_DEFAULT_PLAN)

    def test_duplicate_names_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "tools.json").write_text(
                json.dumps([FAKE_TOOLS[0], FAKE_TOOLS[0]]), encoding="utf-8")
            with self.assertRaises(PolicyError):
                self._load(tmp, TASKS_WITH_SPECS_DEFAULT_PLAN)

    def test_file_and_inline_together_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "tools.json").write_text(json.dumps(FAKE_TOOLS),
                                            encoding="utf-8")
            body = TASKS_WITH_SPECS_DEFAULT_PLAN + "tool_specs_inline = []\n"
            with self.assertRaises(PolicyError):
                self._load(tmp, body)

    def test_absolute_path_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            body = TASKS_WITH_SPECS_DEFAULT_PLAN.replace(
                '"tools.json"', '"/tmp/tools.json"')
            with self.assertRaises(PolicyError):
                self._load(tmp, body)


class RenderCustomToolCall(unittest.TestCase):
    """六 自定义工具调用与结果能渲染回消息面（不要求执行）。"""

    def test_history_renders_assistant_call_and_tool_result(self):
        history = [{
            "tool": "weather",
            "args": {"city": "杭州"},
            "result": {"temp": 21, "unit": "C"},
            "out_hash": "x",
        }]
        request = dict(FIXED_REQUEST, history=history, tool_specs=FAKE_TOOLS)
        messages = render_request(request, "demo")["payload"]["messages"]
        calls = [m for m in messages if m.get("tool_calls")]
        self.assertEqual(len(calls), 1)
        fn = calls[0]["tool_calls"][0]["function"]
        self.assertEqual(fn["name"], "weather")
        self.assertEqual(json.loads(fn["arguments"]), {"city": "杭州"})
        results = [m for m in messages if m["role"] == "tool"]
        self.assertEqual(len(results), 1)
        self.assertEqual(json.loads(results[0]["content"]),
                         {"temp": 21, "unit": "C"})

    def test_openai_adapter_parses_custom_tool_call(self):
        captured: dict = {}

        def transport(url, headers, payload, timeout=120):
            captured.update(payload)
            return {
                "choices": [{"message": {
                    "content": "查一下天气",
                    "tool_calls": [{"id": "call_0", "type": "function",
                                    "function": {"name": "weather",
                                                 "arguments": "{\"city\": \"杭州\"}"}}],
                }}],
                "usage": {"total_tokens": 12},
            }

        provider = OpenAICompatible("http://fixture", "k", "demo",
                                    transport=transport)
        response = provider.complete(dict(FIXED_REQUEST, tool_specs=FAKE_TOOLS))
        self.assertEqual(captured["tools"], FAKE_TOOLS)
        self.assertEqual(response["action"], "tool")
        self.assertEqual(response["tool"], "weather")
        self.assertEqual(response["args"], {"city": "杭州"})
        self.assertTrue(provider.last_body_hash)


if __name__ == "__main__":
    unittest.main()

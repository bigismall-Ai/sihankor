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
import desk_wake as _wake
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
import _control_env
from sihruntime import gates as gatesmod
from sihruntime.devices import PLATES
from sihruntime.engine import Engine
from sihruntime.policy import PolicyError, load_tasks
from sihruntime.providers import ENGINE_ONLY_TOOLS, TOOL_SCHEMAS, OpenAICompatible, ProviderError, _final, render_request, tool_specs
REPO = _wake.project_dir(Path(__file__))
RUNTIME = _wake.path('engine_runtime')
GOLDEN_BODY_SHA256 = '84afe0925ab65fac83f27012facf176fe79c5a0d8869eaa635e2632db023261d'
GOLDEN_RENDERER_VERSION = '5e565aec2f2858dc'
FIXED_REQUEST = {'agent': 'writer', 'charter': '你是写手。', 'task': '修 add 函数', 'turn': 0, 'step': 'investigate', 'session': 's-deadbeef', 'history': [], 'tools': ['read_file', 'search', 'git_status', 'git_diff', 'propose_patch']}
FAKE_TOOLS = [{'type': 'function', 'function': {'name': 'lookup_order', 'description': '按订单号查订单状态', 'parameters': {'type': 'object', 'properties': {'order_id': {'type': 'string'}}, 'required': ['order_id']}}}, {'type': 'function', 'function': {'name': 'refund_order', 'description': '发起退款（外部系统）', 'parameters': {'type': 'object', 'properties': {'order_id': {'type': 'string'}, 'amount': {'type': 'number'}}, 'required': ['order_id']}}}, {'type': 'function', 'function': {'name': 'weather', 'description': '查天气', 'parameters': {'type': 'object', 'properties': {'city': {'type': 'string'}}, 'required': ['city']}}}]
AGENTS_MIN = '[agent.writer]\ncharter = "写手：先看再改。"\nprovider = "test-b29-final"\nmodel = "demo"\ntools = ["read_file", "search", "git_status"]\nbudget = { calls = 5, tokens = 10000, context_tokens = 4000 }\nmax_turns = 2\n'
PLAN_MIN = '[plan.p]\ndescription = "批 29A 外部工具表夹具"\n\n[[plan.p.step]]\nid = "investigate"\nagent = "writer"\nneeds = []\n'
TASKS_WITH_SPECS = '[task.t29]\ndescription = "客服非代码任务（工具由任务传入）"\nplan = "p"\nprofile = "default"\ngate = "tests_pass"\ntool_specs = "tools.json"\n'
TASKS_INLINE = '[task.t29]\ndescription = "内联工具表"\nplan = "fix_bug"\nprofile = "default"\ngate = "tests_pass"\ntool_specs_inline = [\n  { type = "function", function = { name = "weather", description = "查天气", parameters = { type = "object", properties = { city = { type = "string" } } } } },\n]\n'

class _FinalProvider:
    """第一轮就 final（工具表只关心发出去什么，不关心执行）。"""
    last_request: dict | None = None

    def complete(self, request: dict) -> dict:
        type(self).last_request = json.loads(json.dumps(request))
        return _final('已交卷')

def _register_final():
    from sihruntime.providers import PROVIDERS
    PROVIDERS.setdefault('test-b29-final', _FinalProvider)

def _clean_env():
    for key in ('SIH_TASK', 'SIH_PLAN', 'SIH_TEST_SELECTOR', 'SIH_TEST_PYTHON', 'SIH_PROVIDER', 'SIH_MODEL'):
        os.environ.pop(key, None)

def _make_plain_repo(tmp: Path) -> Path:
    repo = tmp / 'repo'
    repo.mkdir()
    (repo / 'README.md').write_text('非代码任务夹具\n', encoding='utf-8')
    return repo

def _run_engine(tmp: Path) -> tuple[Engine, str]:
    _register_final()
    _clean_env()
    _FinalProvider.last_request = None
    repo = _make_plain_repo(tmp)
    (tmp / 'agents.toml').write_text(AGENTS_MIN, encoding='utf-8')
    (tmp / 'plan.toml').write_text(PLAN_MIN, encoding='utf-8')
    (tmp / 'tasks.toml').write_text(TASKS_WITH_SPECS, encoding='utf-8')
    (tmp / 'tools.json').write_text(json.dumps(FAKE_TOOLS, ensure_ascii=False), encoding='utf-8')
    eng = Engine(tmp / 'run', agents_path=tmp / 'agents.toml', plans_path=tmp / 'plan.toml', demo_src=repo)
    sid = eng.create('查一下订单 42', arm='C', task_class='t29')
    return (eng, sid)

def _opened(eng: Engine, sid: str) -> dict:
    return next((ev['payload'] for ev in eng.session(sid).ledger.events if ev['type'] == 'session.opened'))

class DefaultPathByteIdentical(unittest.TestCase):
    """一 不传 tool_specs：请求体逐字节等于改前快照。"""

    def test_fixed_request_unchanged(self):
        out = render_request(dict(FIXED_REQUEST), 'demo')
        self.assertEqual(out['body_hash'], GOLDEN_BODY_SHA256)
        self.assertEqual(out['renderer_version'], GOLDEN_RENDERER_VERSION)
        names = [t['function']['name'] for t in out['payload']['tools']]
        self.assertEqual(names, ['read_file', 'search', 'propose_patch'])

    def test_engine_only_names_are_not_errors(self):
        self.assertEqual(tool_specs(['git_status', 'git_diff', 'apply_patch']), [])

    def test_registry_partition_covers_every_plate(self):
        self.assertEqual(set(PLATES), set(TOOL_SCHEMAS) | set(ENGINE_ONLY_TOOLS))

class ExternalToolSpecs(unittest.TestCase):
    """二 自定义工具表原样进请求。"""

    def test_custom_specs_passthrough(self):
        request = dict(FIXED_REQUEST, tool_specs=FAKE_TOOLS)
        out = render_request(request, 'demo')
        self.assertEqual(out['payload']['tools'], FAKE_TOOLS)
        self.assertEqual(out['payload']['tool_choice'], 'auto')
        names = [t['function']['name'] for t in out['payload']['tools']]
        self.assertEqual(names, ['lookup_order', 'refund_order', 'weather'])
        self.assertNotIn('read_file', names)

    def test_empty_external_specs_means_no_tools(self):
        out = render_request(dict(FIXED_REQUEST, tool_specs=[]), 'demo')
        self.assertNotIn('tools', out['payload'])

class UnknownToolName(unittest.TestCase):
    """三 老路径的未知名字不再静默丢弃。"""

    def test_unknown_name_raises_with_name(self):
        with self.assertRaises(ProviderError) as caught:
            tool_specs(['read_file', 'frobnicate'])
        self.assertIn('frobnicate', str(caught.exception))
        self.assertNotIn('read_file', str(caught.exception))

    def test_render_request_surfaces_unknown_name(self):
        request = dict(FIXED_REQUEST, tools=['read_file', 'no_such_tool'])
        with self.assertRaises(ProviderError) as caught:
            render_request(request, 'demo')
        self.assertIn('no_such_tool', str(caught.exception))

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
            self.assertEqual(opened['tool_specs_source'], 'tools.json')
            self.assertEqual(eng.state(sid)['tool_specs_source'], 'tools.json')
            sent = _FinalProvider.last_request
            self.assertIsNotNone(sent)
            self.assertEqual(sent['tool_specs'], FAKE_TOOLS)
            payload = render_request(sent, 'demo')['payload']
            self.assertEqual(payload['tools'], FAKE_TOOLS)
            self.assertNotIn('read_file', [t['function']['name'] for t in payload['tools']])

    def test_inline_specs_loaded(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng = Engine(tmp / 'run')
            path = tmp / 'tasks.toml'
            path.write_text(TASKS_INLINE, encoding='utf-8')
            tasks = load_tasks(path, eng.plans, eng.ctx_profiles, gatesmod.gate_names())
            self.assertEqual(tasks['t29']['tool_specs_source'], 'inline')
            self.assertEqual(tasks['t29']['tool_specs'][0]['function']['name'], 'weather')

    def test_builtin_when_class_has_no_specs(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng = Engine(Path(tmp) / 'run')
            tasks = load_tasks(RUNTIME / 'agents' / 'tasks.toml', eng.plans, eng.ctx_profiles, gatesmod.gate_names())
            self.assertEqual(tasks['bugfix']['tool_specs'], None)
            self.assertEqual(tasks['bugfix']['tool_specs_source'], '')
TASKS_WITH_SPECS_DEFAULT_PLAN = TASKS_WITH_SPECS.replace('plan = "p"', 'plan = "fix_bug"')

class FailClosedLoading(unittest.TestCase):
    """五 坏件加载即拒。"""

    def setUp(self):
        _clean_env()

    def _load(self, tmp: Path, body: str) -> dict:
        eng = Engine(tmp / 'run')
        path = tmp / 'tasks.toml'
        path.write_text(body, encoding='utf-8')
        return load_tasks(path, eng.plans, eng.ctx_profiles, gatesmod.gate_names())

    def test_missing_file_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            with self.assertRaises(PolicyError) as caught:
                self._load(tmp, TASKS_WITH_SPECS_DEFAULT_PLAN)
            self.assertIn('tools.json', str(caught.exception))

    def test_bad_json_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / 'tools.json').write_text('{not json', encoding='utf-8')
            with self.assertRaises(PolicyError):
                self._load(tmp, TASKS_WITH_SPECS_DEFAULT_PLAN)

    def test_wrong_shape_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / 'tools.json').write_text(json.dumps([{'type': 'function', 'function': {'name': ''}}]), encoding='utf-8')
            with self.assertRaises(PolicyError):
                self._load(tmp, TASKS_WITH_SPECS_DEFAULT_PLAN)

    def test_duplicate_names_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / 'tools.json').write_text(json.dumps([FAKE_TOOLS[0], FAKE_TOOLS[0]]), encoding='utf-8')
            with self.assertRaises(PolicyError):
                self._load(tmp, TASKS_WITH_SPECS_DEFAULT_PLAN)

    def test_file_and_inline_together_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / 'tools.json').write_text(json.dumps(FAKE_TOOLS), encoding='utf-8')
            body = TASKS_WITH_SPECS_DEFAULT_PLAN + 'tool_specs_inline = []\n'
            with self.assertRaises(PolicyError):
                self._load(tmp, body)

    def test_absolute_path_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            body = TASKS_WITH_SPECS_DEFAULT_PLAN.replace('"tools.json"', '"/tmp/tools.json"')
            with self.assertRaises(PolicyError):
                self._load(tmp, body)

class RenderCustomToolCall(unittest.TestCase):
    """六 自定义工具调用与结果能渲染回消息面（不要求执行）。"""

    def test_history_renders_assistant_call_and_tool_result(self):
        history = [{'tool': 'weather', 'args': {'city': '杭州'}, 'result': {'temp': 21, 'unit': 'C'}, 'out_hash': 'x'}]
        request = dict(FIXED_REQUEST, history=history, tool_specs=FAKE_TOOLS)
        messages = render_request(request, 'demo')['payload']['messages']
        calls = [m for m in messages if m.get('tool_calls')]
        self.assertEqual(len(calls), 1)
        fn = calls[0]['tool_calls'][0]['function']
        self.assertEqual(fn['name'], 'weather')
        self.assertEqual(json.loads(fn['arguments']), {'city': '杭州'})
        results = [m for m in messages if m['role'] == 'tool']
        self.assertEqual(len(results), 1)
        self.assertEqual(json.loads(results[0]['content']), {'temp': 21, 'unit': 'C'})

    def test_openai_adapter_parses_custom_tool_call(self):
        captured: dict = {}

        def transport(url, headers, payload, timeout=120):
            captured.update(payload)
            return {'choices': [{'message': {'content': '查一下天气', 'tool_calls': [{'id': 'call_0', 'type': 'function', 'function': {'name': 'weather', 'arguments': '{"city": "杭州"}'}}]}}], 'usage': {'total_tokens': 12}}
        provider = OpenAICompatible('http://fixture', 'k', 'demo', transport=transport)
        response = provider.complete(dict(FIXED_REQUEST, tool_specs=FAKE_TOOLS))
        self.assertEqual(captured['tools'], FAKE_TOOLS)
        self.assertEqual(response['action'], 'tool')
        self.assertEqual(response['tool'], 'weather')
        self.assertEqual(response['args'], {'city': '杭州'})
        self.assertTrue(provider.last_body_hash)
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'target': 'engine/runtime/tests/unit/test_ctx_batch29_toolspecs.py', 'env': {}, 'ledger': 'sandbox'}

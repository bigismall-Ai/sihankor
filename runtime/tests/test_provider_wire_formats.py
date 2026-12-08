"""批 62：引擎传输层多格式（openai 双态＋anthropic Messages 形）——拼装与出口归一。

考题（全 mock 离线）：
  ① OpenAI SSE 拼装单测：`data:` 行／`tool_calls` 的 index 分片聚合／多 chunk
     content／`[DONE]` 哨兵／残流判错 → 与非流式同形；
  ② Anthropic 拼装单测：`message_start`／`content_block_start`／
     `content_block_delta`／`content_block_stop`／`message_delta`／`message_stop`
     事件序列、tool_use 块增量、多 content 块、残流判错 → 归一同形；
  ③ wire×stream 四组合矩阵（openai/anthropic × 流/非流）：同一逻辑响应经四组合
     产出 **message dict 逐字段同形**（机器断言，不靠肉眼）；
  ④ provider 声明开关：缺省零行为变化（非流式 openai 路径请求 URL／头／体与
     现状逐字节同形）；
  ⑤ 探针退役硬编码模型映射（改读 provider 行的 model 键）。

跑法：`cd runtime && env PYTHONPATH=.. python3 -m pytest tests/test_provider_wire_formats.py -q`
"""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

RUNTIME = Path(__file__).resolve().parents[1]
ROOT = RUNTIME.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sihruntime import providers  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)


# --- 夹具：同一逻辑响应（「看完了。」＋一次 read_file 工具调用）----------------

#: 非流式 openai 回包（现状形＋P0-5 身份面：真回包头都带 `model`——服务端回的
#:   模型名是快照身份的证据之一，四组合矩阵逐字段同形要求各路夹具身份对齐）。
OPENAI_RAW = {
    "model": "deepseek-v4.1-flash",
    "choices": [{
        "index": 0,
        "message": {
            "role": "assistant",
            "content": "看完了。",
            "tool_calls": [{
                "id": "call_0",
                "type": "function",
                "function": {"name": "read_file", "arguments": "{\"path\": \"a.txt\"}"},
            }],
        },
        "finish_reason": "tool_calls",
    }],
    "usage": {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18},
}

#: 同一逻辑响应的 openai SSE 流形（工具参数**分两片**、正文**分两片**、带 [DONE]；
#:   流片头照真回包带 `model`——P0-5 身份面从片里照抄）。
OPENAI_SSE_LINES = [
    'data: {"model":"deepseek-v4.1-flash","choices":[{"index":0,'
    '"delta":{"role":"assistant","content":"看"}}]}',
    'data: {"choices":[{"index":0,"delta":{"content":"完了。"}}]}',
    'data: {"choices":[{"index":0,"delta":{"tool_calls":[{"index":0,"id":"call_0",'
    '"type":"function","function":{"name":"read_file","arguments":""}}]}}]}',
    'data: {"choices":[{"index":0,"delta":{"tool_calls":[{"index":0,'
    '"function":{"arguments":"{\\"path\\":"}}]}}]}',
    'data: {"choices":[{"index":0,"delta":{"tool_calls":[{"index":0,'
    '"function":{"arguments":" \\"a.txt\\"}"}}]}}]}',
    'data: {"choices":[{"index":0,"delta":{},"finish_reason":"tool_calls"}],'
    '"usage":{"prompt_tokens":11,"completion_tokens":7,"total_tokens":18}}',
    "data: [DONE]",
    "",
]

#: 非流式 anthropic 回包（Messages 形）。
ANTHROPIC_RAW = {
    "id": "msg_1",
    "type": "message",
    "role": "assistant",
    "model": "deepseek-v4.1-flash",
    "content": [
        {"type": "text", "text": "看完了。"},
        {"type": "tool_use", "id": "call_0", "name": "read_file",
         "input": {"path": "a.txt"}},
    ],
    "stop_reason": "tool_use",
    "usage": {"input_tokens": 11, "output_tokens": 7},
}

#: 同一逻辑响应的 anthropic SSE 事件流（多 content 块＋tool_use 块增量）。
ANTHROPIC_SSE_LINES = [
    "event: message_start",
    'data: {"type":"message_start","message":{"id":"msg_1","type":"message",'
    '"role":"assistant","model":"deepseek-v4.1-flash","content":[],'
    '"stop_reason":null,"stop_sequence":null,'
    '"usage":{"input_tokens":11,"output_tokens":1}}}',
    "",
    "event: content_block_start",
    'data: {"type":"content_block_start","index":0,'
    '"content_block":{"type":"text","text":""}}',
    "",
    "event: content_block_delta",
    'data: {"type":"content_block_delta","index":0,'
    '"delta":{"type":"text_delta","text":"看"}}',
    "",
    "event: content_block_delta",
    'data: {"type":"content_block_delta","index":0,'
    '"delta":{"type":"text_delta","text":"完了。"}}',
    "",
    "event: content_block_stop",
    'data: {"type":"content_block_stop","index":0}',
    "",
    "event: content_block_start",
    'data: {"type":"content_block_start","index":1,'
    '"content_block":{"type":"tool_use","id":"call_0","name":"read_file","input":{}}}',
    "",
    "event: content_block_delta",
    'data: {"type":"content_block_delta","index":1,'
    '"delta":{"type":"input_json_delta","partial_json":"{\\"path\\":"}}',
    "",
    "event: content_block_delta",
    'data: {"type":"content_block_delta","index":1,'
    '"delta":{"type":"input_json_delta","partial_json":" \\"a.txt\\"}"}}',
    "",
    "event: content_block_stop",
    'data: {"type":"content_block_stop","index":1}',
    "",
    "event: message_delta",
    'data: {"type":"message_delta","delta":{"stop_reason":"tool_use",'
    '"stop_sequence":null},"usage":{"output_tokens":7}}',
    "",
    "event: message_stop",
    'data: {"type":"message_stop"}',
    "",
]

REQUEST = {
    "agent": "writer",
    "charter": "你是写手。",
    "task": "读一下 a.txt 再说。",
    "turn": 1,
    "history": [],
    "tools": [],
}


class _FakeResp:
    """假回包（只给 `.read()`——urllib 的 with 协议够用）。"""

    def __init__(self, body: bytes):
        self._body = body

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _fake_urlopen(body: bytes, recorder: list):
    """假 urlopen：把请求录下来，回固定字节。"""
    def fake(req, timeout=None):
        recorder.append({
            "url": req.full_url,
            "headers": {k.lower(): v for k, v in req.header_items()},
            "data": req.data,
        })
        return _FakeResp(body)
    return fake


def _sse_bytes(lines: list[str]) -> bytes:
    return ("\n".join(lines) + "\n").encode("utf-8")


def _provider(wire: str = "", stream: bool = False):
    """按声明造端口（不注入 transport——让真传输层跑，夹具在 urlopen 上拦）。"""
    kwargs = {}
    if wire:
        kwargs["wire"] = wire
    if stream:
        kwargs["stream"] = True
    return providers.OpenAICompatible(base_url="https://wire.test/v1", api_key="K",
                                     model="deepseek-v4.1-flash", **kwargs)


class OpenAISseAssemblyTest(unittest.TestCase):
    """考题①：OpenAI SSE 拼装。"""

    def test_tool_call_index_shards_aggregate(self):
        """tool_calls 的 index 分片聚合：id／name 取首片，arguments 逐片接龙。"""
        events = providers._sse_events(OPENAI_SSE_LINES)
        raw = providers._assemble_openai_sse(events)
        message = raw["choices"][0]["message"]
        self.assertEqual(message["content"], "看完了。")
        self.assertEqual(len(message["tool_calls"]), 1)
        call = message["tool_calls"][0]
        self.assertEqual(call["id"], "call_0")
        self.assertEqual(call["type"], "function")
        self.assertEqual(call["function"]["name"], "read_file")
        self.assertEqual(call["function"]["arguments"], "{\"path\": \"a.txt\"}")
        self.assertEqual(json.loads(call["function"]["arguments"]), {"path": "a.txt"})

    def test_assembled_equals_non_stream_shape(self):
        """拼装结果与非流式 openai 回包**同形**（逐字段）。"""
        raw = providers._assemble_openai_sse(providers._sse_events(OPENAI_SSE_LINES))
        self.assertEqual(raw["choices"][0]["message"],
                         OPENAI_RAW["choices"][0]["message"])
        self.assertEqual(raw["choices"][0]["finish_reason"],
                         OPENAI_RAW["choices"][0]["finish_reason"])
        self.assertEqual(raw["usage"], OPENAI_RAW["usage"])

    def test_done_sentinel_and_usage(self):
        """`[DONE]` 哨兵收尾；末块的 usage 照抄。"""
        raw = providers._assemble_openai_sse(providers._sse_events(OPENAI_SSE_LINES))
        self.assertEqual(raw["usage"], {"prompt_tokens": 11, "completion_tokens": 7,
                                        "total_tokens": 18})

    def test_truncated_stream_is_judged_error(self):
        """残流判错：既无 `[DONE]` 又无 finish_reason → 破包（不是空回交卷）。"""
        broken = [ln for ln in OPENAI_SSE_LINES if ln not in ("data: [DONE]",)]
        broken = [ln for ln in broken if "finish_reason" not in ln]
        raw = providers._assemble_openai_sse(providers._sse_events(broken))
        self.assertEqual(raw.get("choices"), [])
        self.assertIn("残流", str(raw.get("_stream_error")))


class AnthropicAssemblyTest(unittest.TestCase):
    """考题②：Anthropic 拼装。"""

    def test_event_sequence_assembles(self):
        """事件序列拼装 → anthropic 形回包 → 归一成 openai 形（与非流式同形）。"""
        anth = providers._assemble_anthropic_sse(
            providers._sse_events(ANTHROPIC_SSE_LINES))
        self.assertEqual(anth["stop_reason"], "tool_use")
        self.assertEqual(len(anth["content"]), 2)
        self.assertEqual(anth["content"][0], {"type": "text", "text": "看完了。"})
        self.assertEqual(anth["content"][1], {"type": "tool_use", "id": "call_0",
                                              "name": "read_file",
                                              "input": {"path": "a.txt"}})
        raw = providers._from_anthropic_message(anth)
        self.assertEqual(raw["choices"][0]["message"],
                         OPENAI_RAW["choices"][0]["message"])
        self.assertEqual(raw["choices"][0]["finish_reason"],
                         OPENAI_RAW["choices"][0]["finish_reason"])
        self.assertEqual(raw["usage"], OPENAI_RAW["usage"])

    def test_tool_use_input_json_delta_join(self):
        """tool_use 块的 `input_json_delta` 半截 JSON 在收块时合成对象。"""
        anth = providers._assemble_anthropic_sse(
            providers._sse_events(ANTHROPIC_SSE_LINES))
        self.assertEqual(anth["content"][1]["input"], {"path": "a.txt"})

    def test_non_stream_anthropic_translates(self):
        """非流式 anthropic 回包 → openai 形（与非流式 openai 同形）。"""
        raw = providers._from_anthropic_message(ANTHROPIC_RAW)
        self.assertEqual(raw["choices"][0]["message"],
                         OPENAI_RAW["choices"][0]["message"])
        self.assertEqual(raw["usage"], OPENAI_RAW["usage"])

    def test_truncated_stream_is_judged_error(self):
        """残流判错：缺 message_stop 且无 stop_reason → 破包。"""
        broken = [ln for ln in ANTHROPIC_SSE_LINES
                  if "message_stop" not in ln and "message_delta" not in ln]
        raw = providers._assemble_anthropic_sse(providers._sse_events(broken))
        self.assertEqual(raw.get("content"), [])
        self.assertIn("残流", str(raw.get("_stream_error")))


class WireStreamMatrixTest(unittest.TestCase):
    """考题③：wire×stream 四组合矩阵——出口归一的机器断言。"""

    def _run(self, wire: str, stream: bool, body: bytes) -> tuple[dict, list]:
        calls: list = []
        provider = _provider(wire, stream)
        with mock.patch.object(providers.urllib.request, "urlopen",
                               _fake_urlopen(body, calls)):
            response = provider.complete(REQUEST)
        return response, calls

    def test_four_combinations_same_message_dict(self):
        """openai/anthropic × 流/非流 → message dict **逐字段同形**。"""
        combos = {
            ("openai", False): json.dumps(OPENAI_RAW).encode("utf-8"),
            ("openai", True): _sse_bytes(OPENAI_SSE_LINES),
            ("anthropic", False): json.dumps(ANTHROPIC_RAW).encode("utf-8"),
            ("anthropic", True): _sse_bytes(ANTHROPIC_SSE_LINES),
        }
        results = {}
        for (wire, stream), body in combos.items():
            response, calls = self._run(wire, stream, body)
            self.assertEqual(len(calls), 1, f"{wire}×{stream} 应当只发一次")
            results[(wire, stream)] = response
        base = results[("openai", False)]
        for key, response in results.items():
            self.assertEqual(response["action"], base["action"], key)
            self.assertEqual(response["tool"], base["tool"], key)
            self.assertEqual(response["args"], base["args"], key)
            self.assertEqual(response["say"], base["say"], key)
            self.assertEqual(response["call_id"], base["call_id"], key)
            self.assertEqual(response["usage"], base["usage"], key)
            self.assertEqual(response["responded"], base["responded"], key)
        # 四组合的完整响应 dict 逐字段同形（拼装确定性）。
        for key, response in results.items():
            self.assertEqual(response, base, key)

    def test_request_shapes_per_wire(self):
        """请求形随 wire 变：anthropic 形走 `/v1/messages`＋`x-api-key`＋`system` 顶字段。"""
        _, calls = self._run("anthropic", False, json.dumps(ANTHROPIC_RAW).encode())
        call = calls[0]
        self.assertEqual(call["url"], "https://wire.test/v1/messages")
        self.assertEqual(call["headers"].get("x-api-key"), "K")
        self.assertNotIn("authorization", call["headers"])
        self.assertEqual(call["headers"].get("anthropic-version"),
                         providers.ANTHROPIC_VERSION)
        body = json.loads(call["data"])
        self.assertIn("system", body)
        self.assertNotIn("system", [m.get("role") for m in body["messages"]])
        self.assertTrue(body["max_tokens"])

    def test_stream_request_carries_stream_flag(self):
        """openai×流：请求体带 `"stream": true`。"""
        _, calls = self._run("openai", True, _sse_bytes(OPENAI_SSE_LINES))
        self.assertTrue(json.loads(calls[0]["data"]).get("stream"))
        _, calls = self._run("anthropic", True, _sse_bytes(ANTHROPIC_SSE_LINES))
        self.assertTrue(json.loads(calls[0]["data"]).get("stream"))

    def test_tool_table_translates_to_input_schema(self):
        """工具表：openai 形 → anthropic `input_schema` 形。"""
        payload = {"model": "m", "messages": [], "tools": [{
            "type": "function",
            "function": {"name": "read_file", "description": "读文件",
                         "parameters": {"type": "object", "properties": {}}},
        }]}
        out = providers._anthropic_payload(payload)
        self.assertEqual(out["tools"], [{
            "name": "read_file", "description": "读文件",
            "input_schema": {"type": "object", "properties": {}}}])


class DefaultPathUnchangedTest(unittest.TestCase):
    """考题④：缺省零行为变化——非流式 openai 路径逐字节同形。"""

    def test_default_request_bytes_unchanged(self):
        """不声明 wire/stream：URL／头／体与现状逐字节同形。"""
        calls: list = []
        provider = providers.OpenAICompatible(base_url="https://wire.test/v1",
                                              api_key="K", model="deepseek-v4.1-flash")
        self.assertIs(provider.transport, providers._http_json)
        with mock.patch.object(providers.urllib.request, "urlopen",
                               _fake_urlopen(json.dumps(OPENAI_RAW).encode(), calls)):
            provider.complete(REQUEST)
        call = calls[0]
        self.assertEqual(call["url"], "https://wire.test/v1/chat/completions")
        expected = providers.render_request(REQUEST, "deepseek-v4.1-flash")
        self.assertEqual(call["data"], expected["body"].encode("utf-8"))
        self.assertEqual(call["headers"].get("authorization"), "Bearer K")
        self.assertEqual(call["headers"].get("content-type"), "application/json")
        self.assertNotIn("x-api-key", call["headers"])
        self.assertNotIn("anthropic-version", call["headers"])
        self.assertNotIn("stream", json.loads(call["data"]))

    def test_default_render_body_unchanged(self):
        """不声明 wire/stream：`render()` 的 body 与 `render_request` 逐字节同。"""
        provider = providers.OpenAICompatible(base_url="https://wire.test/v1",
                                              api_key="K", model="deepseek-v4.1-flash")
        expected = providers.render_request(REQUEST, "deepseek-v4.1-flash")
        built = provider.render(REQUEST)
        self.assertEqual(built["body"], expected["body"])
        self.assertEqual(built["body_hash"], expected["body_hash"])
        self.assertEqual(built["payload"], expected["payload"])

    def test_default_response_unchanged(self):
        """不声明 wire/stream：回包解析与现状同形（工具调用／call_id／usage）。"""
        calls: list = []
        provider = providers.OpenAICompatible(base_url="https://wire.test/v1",
                                              api_key="K", model="deepseek-v4.1-flash")
        with mock.patch.object(providers.urllib.request, "urlopen",
                               _fake_urlopen(json.dumps(OPENAI_RAW).encode(), calls)):
            response = provider.complete(REQUEST)
        self.assertEqual(response["action"], "tool")
        self.assertEqual(response["tool"], "read_file")
        self.assertEqual(response["args"], {"path": "a.txt"})
        self.assertEqual(response["call_id"], "call_0")
        self.assertEqual(response["say"], "看完了。")


class ProbeRetirementTest(unittest.TestCase):
    """考题⑤：探针退役硬编码模型映射（改读 provider 行的 model 键）。"""

    def test_probe_reads_provider_row_model(self):
        """探针目标按 provider 行的 model 键取模型名。"""
        row = {"base_url": "https://wire.test/v1", "api_key_env": "",
               "auth": "none",   # P0-3：显式无鉴权端口（本地行）——不需 broker
               "model": "deepseek-v4.1-flash"}
        url, headers, body, transport = providers.probe_target(row, "m-not-used")
        self.assertEqual(body["model"], "m-not-used")
        url, headers, body, transport = providers.probe_target(
            row, "", wire="openai", stream=False)
        self.assertEqual(body["model"], "deepseek-v4.1-flash")
        self.assertIs(transport, providers._http_json)

    def test_probe_wire_stream_transports(self):
        """探针按声明选传输层：openai 流 → `_http_sse`；anthropic → `_http_anthropic`。"""
        row = {"base_url": "https://wire.test/v1", "api_key_env": "",
               "auth": "none",   # P0-3：显式无鉴权端口（本地行）——不需 broker
               "model": "deepseek-v4.1-flash"}
        _, _, _, transport = providers.probe_target(row, "m", wire="openai", stream=True)
        self.assertIs(transport, providers._http_sse)
        _, _, body, transport = providers.probe_target(row, "m", wire="anthropic")
        self.assertIs(transport, providers._http_anthropic)
        self.assertTrue(body["max_tokens"])    # anthropic 协议要求
        # anthropic 形：消息内容是块数组（openai 形是裸字符串）
        self.assertEqual(body["messages"][0]["content"],
                         [{"type": "text", "text": "ping"}])

    def test_hardcoded_model_map_retired(self):
        """cli.py 里那张硬编码模型映射表已退役（模型名只有 provider 行一个账）。"""
        src = (PATHS.get("runtime_sihruntime") / "cli.py").read_text(encoding="utf-8")
        self.assertNotIn('"opencode-go": "deepseek-v4.1-flash"', src)
        self.assertNotIn('"minimax": "MiniMax-M3.1-Flash"', src)
        self.assertNotIn('"local-qwen": "qwen3.8-27b"', src)


class ProviderDeclarationTest(unittest.TestCase):
    """provider 行的 wire/stream 声明从行现读（engine 装载面）。"""

    def test_load_providers_reads_wire_and_stream(self):
        from sihruntime.engine import Engine
        with tempfile_dir() as tmp:
            path = Path(tmp) / "providers.toml"
            path.write_text(
                '[provider.p1]\nbase_url = "https://a/v1"\n'
                '[provider.p2]\nbase_url = "https://b/v1"\nwire = "anthropic"\n'
                'stream = true\n', encoding="utf-8")
            rows = Engine._load_providers(path)
        self.assertEqual(rows["p1"]["wire"], "openai")
        self.assertFalse(rows["p1"]["stream"])
        self.assertEqual(rows["p2"]["wire"], "anthropic")
        self.assertTrue(rows["p2"]["stream"])

    def test_wire_closed_set(self):
        self.assertEqual(providers.WIRE_KINDS, ("openai", "anthropic"))


class tempfile_dir:
    """极简临时目录（避免把 fixture 落进仓里）。"""

    def __enter__(self):
        import tempfile
        self._td = tempfile.TemporaryDirectory()
        return self._td.name

    def __exit__(self, *exc):
        self._td.cleanup()
        return False


if __name__ == "__main__":
    unittest.main()

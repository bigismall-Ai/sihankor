"""批 62：TB 近失两处的运行时修复。

  一 工具参数 JSON 截断 → 同一轮再问一次（带缩短提示），第二次成功即照常返回；
  二 两次都截断才抛 ProviderError（不静默、不无限重试）；
  三 读超时最多两次尝试（首发＋1 次重试），与 429/5xx 的重试上限分开。
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest import mock


from sihruntime import providers  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")


def _reply(arguments: str, name: str = "write_file"):
    return {
        "choices": [{"message": {"tool_calls": [{
            "function": {"name": name, "arguments": arguments},
        }]}}],
        "usage": {"total_tokens": 7},
    }


class ToolArgsTruncationRetry(unittest.TestCase):
    def test_truncated_then_ok(self):
        seen = []

        def fake(url, headers, payload, timeout=120):
            seen.append(payload)
            if len(seen) == 1:
                return _reply('{"path": "out.txt", "content": "abc')
            return _reply('{"path": "out.txt", "content": "abc"}')

        provider = providers.OpenAICompatible("http://x/v1", "k", "m",
                                              transport=fake)
        resp = provider.complete({"agent": "builder", "charter": "c",
                                  "task": "t", "history": [],
                                  "tools": ["write_file"]})
        self.assertEqual(resp["action"], "tool")
        self.assertEqual(resp["args"]["path"], "out.txt")
        self.assertEqual(len(seen), 2)
        self.assertTrue(resp.get("tool_args_retried"))
        # 第二次请求末尾带一条「截断」提示（同一轮，不是新会话）。
        last_msg = seen[1]["messages"][-1]
        self.assertIn("工具参数被截断", last_msg["content"])
        self.assertNotIn("工具参数被截断",
                         json.dumps(seen[0]["messages"], ensure_ascii=False))

    def test_truncated_twice_raises(self):
        calls = {"n": 0}

        def fake(url, headers, payload, timeout=120):
            calls["n"] += 1
            return _reply('{"path": "out.txt", "content": "abc')

        provider = providers.OpenAICompatible("http://x/v1", "k", "m",
                                              transport=fake)
        with self.assertRaises(providers.ProviderError):
            provider.complete({"agent": "builder", "charter": "c",
                               "task": "t", "history": [],
                               "tools": ["write_file"]})
        self.assertEqual(calls["n"], 2)   # 首发＋1 次重试，绝不无限


class ReadTimeoutRetry(unittest.TestCase):
    def test_timeout_retried_once_only(self):
        calls = {"n": 0}

        def boom(*a, **k):
            calls["n"] += 1
            raise TimeoutError("The read operation timed out")

        with mock.patch.object(providers.urllib.request, "urlopen", boom):
            with self.assertRaises(TimeoutError):
                providers._http_json("http://x", {}, {"model": "m"},
                                     _sleep=lambda s: None)
        self.assertEqual(calls["n"], providers.TIMEOUT_RETRY_LIMIT)

    def test_http_retries_still_wider_than_timeouts(self):
        """429/5xx 的重试上限不受 timeout 的 2 次上限影响。"""
        calls = {"n": 0}

        def boom(*a, **k):
            calls["n"] += 1
            raise TimeoutError("timeout")

        with mock.patch.object(providers.urllib.request, "urlopen", boom):
            with self.assertRaises(TimeoutError):
                providers._http_json("http://x", {}, {"model": "m"},
                                     _sleep=lambda s: None, _retry=5)
        self.assertEqual(calls["n"], 2)


if __name__ == "__main__":
    unittest.main()

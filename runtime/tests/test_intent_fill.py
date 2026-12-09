"""intent 家族·fill 面（填卡组件）——2026-11-25 用户裁定的执法面。

裁定原话：「我们引擎不设关于模型本身输出的 max tokens 的限制，那个是模型提供方的事情。」
⇒ 填卡组件**不带输出上限**：请求体不含 `max_tokens` 键；截断重试逻辑保留，改由
端口回报的 `finish_reason=length`／`stop_reason=max_tokens` 触发（不再靠设上限触发）。

全 mock（零网络零真模型）：回包形状由测试自带的 transport/端口演员给。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path


from sihruntime.intentpipe import fill as fillmod  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")


class FillRequestShape(unittest.TestCase):
    """请求体形状：不含 `max_tokens`（引擎不替模型定输出额度）。"""

    def test_build_request_carries_no_max_tokens(self):
        request = fillmod.build_request("题面")
        self.assertNotIn("max_tokens", request)
        self.assertEqual(request["agent"], "intent-fill")
        self.assertEqual(request["task"], "题面")

    def test_fill_card_request_carries_no_max_tokens(self):
        seen: list[dict] = []

        def transport(request: dict) -> dict:
            seen.append(request)
            return {"action": "final", "text": '{"ok": true}',
                    "usage": {"tokens": 7}}

        out = fillmod.fill_card("题面", transport=transport)
        self.assertEqual(len(seen), 1)
        self.assertNotIn("max_tokens", seen[0])
        self.assertFalse(out["truncated"])
        self.assertEqual(out["tokens"], 7)

    def test_no_default_max_tokens_constant_remains(self):
        """组件面上不留「默认输出上限」——那个常量已撤（撤了就不许复活）。"""
        self.assertFalse(hasattr(fillmod, "DEFAULT_MAX_TOKENS"))


class FillTruncationRetry(unittest.TestCase):
    """截断重试仍可被端口回报触发（不再靠设上限触发）。"""

    def test_length_triggers_one_retry(self):
        seen: list[dict] = []

        def transport(request: dict) -> dict:
            seen.append(request)
            if len(seen) == 1:
                return {"choices": [{"message": {"content": '{"title": "半截'},
                                                "finish_reason": "length"}],
                        "usage": {"completion_tokens": 4096}}
            return {"action": "final", "text": '{"ok": true}',
                    "usage": {"tokens": 11}}

        out = fillmod.fill_card("题面", transport=transport)
        self.assertEqual(out["attempts"], 2, out)
        self.assertFalse(out["truncated"], out)
        self.assertIn("精简", seen[1]["task"])
        for request in seen:
            self.assertNotIn("max_tokens", request)

    def test_stop_reason_max_tokens_triggers_one_retry(self):
        calls = {"n": 0}

        def transport(request: dict) -> dict:
            calls["n"] += 1
            if calls["n"] == 1:
                return {"action": "final", "text": '{"title": "半截',
                        "usage": {"tokens": 4096}, "stop_reason": "max_tokens"}
            return {"action": "final", "text": '{"ok": true}',
                    "usage": {"tokens": 9}}

        out = fillmod.fill_card("题面", transport=transport)
        self.assertEqual(out["attempts"], 2, out)
        self.assertFalse(out["truncated"], out)

    def test_two_truncations_report_truncated_truthfully(self):
        def transport(request: dict) -> dict:
            return {"action": "final", "text": '{"title": "半截',
                    "usage": {"tokens": 4096}, "stop_reason": "max_tokens"}

        out = fillmod.fill_card("题面", transport=transport)
        self.assertTrue(out["truncated"], out)
        self.assertEqual(out["attempts"], 2, out)


if __name__ == "__main__":
    unittest.main()

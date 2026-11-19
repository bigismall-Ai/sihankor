"""批 ⑦ 考题（provider 侧）：HTTP 404 入传输重试名单。

D 臂（opencode-go 云端）第九场 28 局里约三分之一死于传输：`HTTP Error 404: Not
Found`（网关抖动形态之一）与 `Remote end closed connection without response`。
逐步验排除代理嫌疑（带代理／直连对照探针 12/12 全通）。这里钉住 404 的新口径：

  ① 404 且请求体是 chat/completions 形 → 按传输抖动重试（**小额度**：固定 2 次，
     退避照 RETRY_SLEEPS）；2 次后 200 → 成功，且 LAST_HTTP_RETRIES==2（账上可数）；
  ② 连续 3 次 404 → 如实 raise（重试**恰 2 次**——配置型 404——URL 真错——不会被
     两次退避救活，不会拖成慢死）；
  ③ 其余 4xx（400/401/403/422…）→ **不重试**，当场 raise（语义型错误，重试无意义）；
  ④ 429 老路回归不变（限流照旧走指数退避／Retry-After）；
  ⑤ 非 chat/completions 形的 404 → 也不重试（这条专治「把真配置错拖成慢死」）。

跑法：cd runtime && PYTHONPATH=. python3 -m unittest discover -s tests \
          -p "test_provider_transport_retry.py" -v
"""
import io
import json
import unittest
import urllib.error
from unittest import mock

from sihruntime import providers


class _FakeResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _http_error(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("http://x", code, "boom", {}, None)


#: chat/completions 形请求体（真渲染器的 payload 形状：model ＋ messages）。
CHAT_PAYLOAD = {"model": "m", "messages": []}


class NotFoundRetryTest(unittest.TestCase):
    """404 通道：小额度（固定 2 次）、只对 chat/completions 形、计数可数。"""

    def test_404_twice_then_ok_succeeds_with_two_retries(self):
        """404 前 2 次重试后 200 → 成功且 LAST_HTTP_RETRIES==2（账上可数）。"""
        slept: list[float] = []
        calls = {"n": 0}

        def boom(*a, **k):
            calls["n"] += 1
            if calls["n"] <= 2:
                raise _http_error(404)
            return _FakeResp(json.dumps({"ok": True}).encode())

        with mock.patch.object(providers.urllib.request, "urlopen", boom):
            out = providers._http_json("http://x", {}, CHAT_PAYLOAD,
                                       _sleep=slept.append, _retry=6)
        self.assertEqual(out, {"ok": True})
        self.assertEqual(calls["n"], 3)           # 首发 ＋ 2 次重试
        self.assertEqual(slept, [5, 10])          # 退避照 RETRY_SLEEPS
        self.assertEqual(providers.LAST_HTTP_RETRIES, 2)

    def test_three_404s_raise_after_exactly_two_retries(self):
        """连续 3 次 404 → 如实 raise（重试恰 2 次——不静默死循环）。"""
        slept: list[float] = []
        calls = {"n": 0}

        def boom(*a, **k):
            calls["n"] += 1
            raise _http_error(404)

        with mock.patch.object(providers.urllib.request, "urlopen", boom):
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                providers._http_json("http://x", {}, CHAT_PAYLOAD,
                                     _sleep=slept.append, _retry=6)
        self.assertEqual(ctx.exception.code, 404)
        self.assertEqual(calls["n"], 3)           # 首发 ＋ 2 次重试，第三次起 raise
        self.assertEqual(len(slept), 2)
        self.assertEqual(providers.LAST_HTTP_RETRIES, 2)

    def test_404_limit_is_two_not_more(self):
        """额度从紧：NOT_FOUND_RETRY_LIMIT==2（防把真配置错拖成慢死）。"""
        self.assertEqual(providers.NOT_FOUND_RETRY_LIMIT, 2)

    def test_404_outside_chat_shape_is_not_retried(self):
        """非 chat/completions 形的 404 → 当场 raise，不重试（这一条只给形请求体放行）。"""
        slept: list[float] = []
        calls = {"n": 0}

        def boom(*a, **k):
            calls["n"] += 1
            raise _http_error(404)

        with mock.patch.object(providers.urllib.request, "urlopen", boom):
            with self.assertRaises(urllib.error.HTTPError):
                providers._http_json("http://x", {}, {"query": "ping"},
                                     _sleep=slept.append, _retry=6)
        self.assertEqual(calls["n"], 1)
        self.assertEqual(slept, [])

    def test_chat_shape_probe_is_protocol_only(self):
        """形判据只看协议形状（model ＋ messages）——零任务知识。"""
        self.assertTrue(providers._is_chat_completions(CHAT_PAYLOAD))
        self.assertTrue(providers._is_chat_completions(
            {"model": "m", "messages": [{"role": "user", "content": "x"}]}))
        self.assertFalse(providers._is_chat_completions({"messages": []}))
        self.assertFalse(providers._is_chat_completions({"model": "m"}))
        self.assertFalse(providers._is_chat_completions("not-a-dict"))
        self.assertFalse(providers._is_chat_completions(None))


class Other4xxNoRetryTest(unittest.TestCase):
    """其余 4xx 是语义型错误：当场 raise，不睡不重试（白名单外逐字节不变）。"""

    def test_4xx_codes_raise_immediately(self):
        for code in (400, 401, 403, 422):
            with self.subTest(code=code):
                slept: list[float] = []
                calls = {"n": 0}

                def boom(*a, **k):
                    calls["n"] += 1
                    raise _http_error(code)

                with mock.patch.object(providers.urllib.request, "urlopen", boom):
                    with self.assertRaises(urllib.error.HTTPError) as ctx:
                        providers._http_json("http://x", {}, CHAT_PAYLOAD,
                                             _sleep=slept.append, _retry=6)
                self.assertEqual(ctx.exception.code, code)
                self.assertEqual(calls["n"], 1)   # 一次就抛
                self.assertEqual(slept, [])
                self.assertEqual(providers.LAST_HTTP_RETRIES, 0)


class LimitPathRegressionTest(unittest.TestCase):
    """429 老路回归不变（限流语义照旧：指数退避＋Retry-After 优先）。"""

    def test_429_then_ok_unchanged(self):
        slept: list[float] = []
        calls = {"n": 0}

        def boom(*a, **k):
            calls["n"] += 1
            if calls["n"] <= 2:
                raise _http_error(429)
            return _FakeResp(json.dumps({"ok": True}).encode())

        with mock.patch.object(providers.urllib.request, "urlopen", boom):
            out = providers._http_json("http://x", {}, CHAT_PAYLOAD,
                                       _sleep=slept.append, _retry=6)
        self.assertEqual(out, {"ok": True})
        self.assertEqual(calls["n"], 3)
        self.assertEqual(slept, [5, 10])
        self.assertEqual(providers.LAST_HTTP_RETRIES, 2)

    def test_404_does_not_disturb_the_limit_budget(self):
        """404 通道与限流通道各记各的账：404 用掉 2 次后，429 仍按自己的上限走。"""
        slept: list[float] = []
        calls = {"n": 0}

        def boom(*a, **k):
            calls["n"] += 1
            if calls["n"] <= 2:
                raise _http_error(404)
            if calls["n"] <= 4:
                raise _http_error(429)
            return _FakeResp(json.dumps({"ok": True}).encode())

        with mock.patch.object(providers.urllib.request, "urlopen", boom):
            out = providers._http_json("http://x", {}, CHAT_PAYLOAD,
                                       _sleep=slept.append, _retry=6)
        self.assertEqual(out, {"ok": True})
        self.assertEqual(calls["n"], 5)
        self.assertEqual(providers.LAST_HTTP_RETRIES, 4)   # 2 次 404 ＋ 2 次 429


class CompleteLayerCountTest(unittest.TestCase):
    """complete() 层：重试次数抄进响应（账上可数——网关按需落账）。"""

    def test_http_retries_reported_in_response(self):
        calls = {"n": 0}
        answer = {"choices": [{"message": {"role": "assistant", "content": "ok"}}],
                  "usage": {"completion_tokens": 1, "total_tokens": 1}}

        def boom(*a, **k):
            calls["n"] += 1
            if calls["n"] <= 2:
                raise _http_error(404)
            return _FakeResp(json.dumps(answer).encode())

        prov = providers.OpenAICompatible("http://x/v1", "k", "m")
        # 退避表缩到毫秒级（测试不等真退避；机制照旧走 RETRY_SLEEPS）。
        with mock.patch.object(providers, "RETRY_SLEEPS", (0.01, 0.02)):
            with mock.patch.object(providers.urllib.request, "urlopen", boom):
                response = prov.complete({"task": "t", "history": [], "charter": "c",
                                          "tools": [], "agent": "builder", "turn": 0,
                                          "step": "s"})
        self.assertEqual(calls["n"], 3)
        self.assertEqual(response.get("http_retries"), 2)


if __name__ == "__main__":
    unittest.main()

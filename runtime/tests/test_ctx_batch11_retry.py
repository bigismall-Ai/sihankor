"""批 11：限流重试（传输层，不是策略层）。

F4–F6 有 7 单死在 HTTP 429 上，分母被污染。这里钉住三条：
  1. 429 重试后成功 → 返回结果，睡眠按 5/10 递增；
  2. 4xx 非限流（如 400）立刻抛，不重试、不睡；
  3. 重试次数用尽 → 抛最后一错（不许无限重试）。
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


class RetryTest(unittest.TestCase):
    def _payload(self):
        return {"model": "m", "messages": []}

    def test_429_then_ok(self):
        slept: list[float] = []
        calls = {"n": 0}

        def boom(*a, **k):
            calls["n"] += 1
            if calls["n"] <= 2:
                raise _http_error(429)
            return _FakeResp(json.dumps({"ok": True}).encode())

        with mock.patch.object(providers.urllib.request, "urlopen", boom):
            out = providers._http_json("http://x", {}, self._payload(),
                                       _sleep=slept.append, _retry=3)
        self.assertEqual(out, {"ok": True})
        self.assertEqual(calls["n"], 3)
        self.assertEqual(slept, [5, 10])          # 指数退避：5 → 10

    def test_400_no_retry(self):
        slept: list[float] = []
        calls = {"n": 0}

        def boom(*a, **k):
            calls["n"] += 1
            raise _http_error(400)

        with mock.patch.object(providers.urllib.request, "urlopen", boom):
            with self.assertRaises(urllib.error.HTTPError):
                providers._http_json("http://x", {}, self._payload(),
                                     _sleep=slept.append, _retry=3)
        self.assertEqual(calls["n"], 1)           # 400＝真错，重试无意义
        self.assertEqual(slept, [])

    def test_exhausted_raises(self):
        slept: list[float] = []
        calls = {"n": 0}

        def boom(*a, **k):
            calls["n"] += 1
            raise _http_error(429)

        with mock.patch.object(providers.urllib.request, "urlopen", boom):
            with self.assertRaises(urllib.error.HTTPError):
                providers._http_json("http://x", {}, self._payload(),
                                     _sleep=slept.append, _retry=2)
        self.assertEqual(calls["n"], 3)           # 1 次首发 ＋ 2 次重试
        self.assertEqual(len(slept), 2)

    def test_retry_zero_env(self):
        """SIH_HTTP_RETRY=0 ⇒ 不重试（测试与批跑都可关）。"""
        calls = {"n": 0}

        def boom(*a, **k):
            calls["n"] += 1
            raise _http_error(429)

        env = {"SIH_HTTP_RETRY": "0"}
        with mock.patch.dict(providers.os.environ, env):
            with mock.patch.object(providers.urllib.request, "urlopen", boom):
                with self.assertRaises(urllib.error.HTTPError):
                    providers._http_json("http://x", {}, self._payload(),
                                         _sleep=lambda s: None)
        self.assertEqual(calls["n"], 1)


if __name__ == "__main__":
    unittest.main()

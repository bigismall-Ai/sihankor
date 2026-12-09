"""批 13：供应商名录（多家接同一个 OpenAI 兼容适配器）。

钉三件事：
  1. 名录能载入（opencode-go／minimax／local-qwen），钥匙只写环境变量名；
  2. 工牌写名录里的名字 → 端口指向对应 base_url，钥匙从环境变量取；
  3. `SIH_PROVIDER` 整局覆盖优先于工牌（不改工牌就能换供应商，便于两臂同换）。
"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sihruntime.engine import Engine
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")



class ProviderRegistryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.engine = Engine(Path(cls.tmp.name),
                            agents_path=RUNTIME / "agents" / "agents.go.toml")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_registry_loaded(self):
        names = set(self.engine.providers)
        self.assertIn("opencode-go", names)
        self.assertIn("minimax", names)
        self.assertIn("local-qwen", names)
        # 钥匙只写变量名，不许把钥匙抄进数据件
        for row in self.engine.providers.values():
            self.assertNotIn("sk-", row.get("api_key_env", ""))

    def test_card_name_resolves_to_registry(self):
        with mock.patch.dict(os.environ, {"MINIMAX_API_KEY": "k-test"}):
            prov = self.engine._provider({"provider": "minimax",
                                          "model": "MiniMax-M3.1-Flash"})
        self.assertEqual(prov.base_url, "https://api.minimax.cn/v1")  # 官方地址（控制台给的）
        self.assertEqual(prov.api_key, "k-test")
        self.assertEqual(prov.model, "MiniMax-M3.1-Flash")

    def test_override_wins_over_card(self):
        eng = Engine(Path(self.tmp.name),
                     agents_path=RUNTIME / "agents" / "agents.go.toml",
                     provider_override="local-qwen")
        prov = eng._provider({"provider": "opencode-go", "model": "whatever"})
        # 指位修正批（d63a4a0）：Q 席卡从环回改指 SiInfer 服务器——期望随法走。
        self.assertEqual(prov.base_url, "http://10.0.2.6:8220/v1")
        self.assertEqual(prov.api_key, "")   # 本地不验钥匙

    def test_card_timeout_s_wires_to_transport(self):
        """盖章批随修（2026-11-15）：工位卡 timeout_s 进传输层——Q 席 900s
        （重思考单回合超 120s 全局缺省即 AGT-05 判死，cageq3 实证）；不声明
        timeout_s 的卡照旧 120s（旧行为逐字节不变）。"""
        from sihruntime.providers import OpenAICompatible

        eng = Engine(Path(self.tmp.name),
                     agents_path=RUNTIME / "agents" / "agents.go.toml",
                     provider_override="local-qwen")
        prov = eng._provider({"provider": "opencode-go", "model": "whatever"})
        self.assertEqual(prov.timeout, 900)

        captured = {}

        MIN_RESPONSE = {"choices": [{"message": {"role": "assistant",
                                                 "content": "ok"}}],
                        "usage": {"completion_tokens": 1, "total_tokens": 1}}

        def fake_transport(url, headers, payload, timeout=120):
            captured["timeout"] = timeout
            return MIN_RESPONSE

        direct = OpenAICompatible("http://x/v1", "", "m", transport=fake_transport,
                                  timeout=900)
        direct.complete({"task": "t", "history": [], "charter": "c",
                         "tools": [], "agent": "builder", "turn": 0, "step": "s"})
        self.assertEqual(captured["timeout"], 900)

        legacy = OpenAICompatible("http://x/v1", "", "m", transport=fake_transport)
        legacy.complete({"task": "t", "history": [], "charter": "c",
                         "tools": [], "agent": "builder", "turn": 0, "step": "s"})
        self.assertEqual(captured["timeout"], 120)

    def test_unknown_name_still_falls_back_to_env_path(self):
        eng = Engine(Path(self.tmp.name),
                     agents_path=RUNTIME / "agents" / "agents.go.toml",
                     provider_options={"openai-compatible": {
                         "base_url": "http://example.invalid/v1", "api_key": "k"}})
        prov = eng._provider({"provider": "openai-compatible", "model": "m"})
        self.assertEqual(prov.base_url, "http://example.invalid/v1")


class ProviderOverrideB6Test(unittest.TestCase):
    """B6（2026-11-10）：覆盖名必须真生效，不许静默退回剧本演员（B5-LIVE §5.2）。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _engine(self, **kw):
        return Engine(Path(self.tmp.name),
                      agents_path=RUNTIME / "agents" / "capabilities.toml", **kw)

    def test_override_openai_compatible_beats_scripted_card(self):
        # 工牌写 scripted-writer（剧本演员），整局覆盖成 openai-compatible +
        # provider_options：此前拿到的是 ScriptedWriter（静默退回），现在必须真端口。
        from sihruntime.providers import OpenAICompatible
        eng = self._engine(provider_override="openai-compatible",
                           provider_options={"openai-compatible": {
                               "base_url": "http://127.0.0.1:8791/v1",
                               "api_key": "k-shim"}})
        with mock.patch.dict(os.environ, {"SIH_MODEL": "MiniMax-M3.1-Flash"}, clear=False):
            prov = eng._provider({"provider": "scripted-writer", "model": "demo"})
        self.assertIsInstance(prov, OpenAICompatible)
        self.assertEqual(prov.base_url, "http://127.0.0.1:8791/v1")
        self.assertEqual(prov.api_key, "k-shim")
        self.assertEqual(prov.model, "MiniMax-M3.1-Flash")

    def test_no_override_behaviour_unchanged(self):
        from sihruntime.providers import ScriptedWriter
        eng = self._engine(provider_options={"openai-compatible": {
            "base_url": "http://127.0.0.1:8791/v1", "api_key": "k"}})
        prov = eng._provider({"provider": "scripted-writer", "model": "demo"})
        self.assertIsInstance(prov, ScriptedWriter)

    def test_override_openai_compatible_falls_back_to_env_base_url(self):
        from sihruntime.providers import OpenAICompatible
        eng = self._engine(provider_override="openai-compatible")
        with mock.patch.dict(os.environ, {"SIH_BASE_URL": "http://env.invalid/v1",
                                          "SIH_API_KEY": "k-env"}, clear=False):
            prov = eng._provider({"provider": "scripted-writer", "model": "demo"})
        self.assertIsInstance(prov, OpenAICompatible)
        self.assertEqual(prov.base_url, "http://env.invalid/v1")
        self.assertEqual(prov.api_key, "k-env")

    def test_unknown_override_fails_closed(self):
        from sihruntime.providers import ProviderError
        eng = self._engine(provider_override="no-such-provider")
        with self.assertRaises(ProviderError):
            eng._provider({"provider": "scripted-writer", "model": "demo"})


if __name__ == "__main__":
    unittest.main()

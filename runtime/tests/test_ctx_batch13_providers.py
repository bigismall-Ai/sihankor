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

RUNTIME = Path(__file__).resolve().parents[1]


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
        self.assertEqual(prov.base_url, "http://127.0.0.1:8220/v1")
        self.assertEqual(prov.api_key, "")   # 本地不验钥匙

    def test_unknown_name_still_falls_back_to_env_path(self):
        eng = Engine(Path(self.tmp.name),
                     agents_path=RUNTIME / "agents" / "agents.go.toml",
                     provider_options={"openai-compatible": {
                         "base_url": "http://example.invalid/v1", "api_key": "k"}})
        prov = eng._provider({"provider": "openai-compatible", "model": "m"})
        self.assertEqual(prov.base_url, "http://example.invalid/v1")


if __name__ == "__main__":
    unittest.main()

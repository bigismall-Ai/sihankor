"""席位对表（席位配置批，RUL model-seats-law）：providers.toml ↔ model-seats.toml 双向盯。

钉两件事（只读两张数据件，runtime 内部装载机制不动）：
  1. providers 行引用的 seat（seat 注记）必在席位注册件在册——引用未注册席位即红；
  2. 反之，注册件里带 engine 角色的席位必有 providers 同名行对应——engine 干活席
     两本账各说各话即红（openai-compatible 的地址/钥匙变量名同对表：注册件 base_url
     非空时须与 providers 同值、auth_env 须与 api_key_env 同名——半私密留空的地址
     不强对）。
"""
import tomllib
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
ROOT = RUNTIME.parent


def _providers() -> dict[str, dict]:
    doc = tomllib.loads((RUNTIME / "agents" / "providers.toml").read_text(encoding="utf-8"))
    return doc.get("provider") or {}


def _seats() -> dict[str, dict]:
    doc = tomllib.loads((ROOT / "core" / "law" / "model-seats.toml").read_text(encoding="utf-8"))
    return {row["name"]: row for row in doc.get("seat", [])}


class SeatParityTest(unittest.TestCase):
    def test_provider_seat_refs_exist_in_registry(self):
        seats = _seats()
        for name, row in _providers().items():
            seat = row.get("seat", "")
            self.assertTrue(seat, f"provider {name!r} 缺 seat 注记（对表走裁定口径，不许漏）")
            self.assertIn(seat, seats,
                          f"provider {name!r} 引用未注册席位 {seat!r}")

    def test_engine_role_seats_have_provider_rows(self):
        provs = _providers()
        by_seat = {row.get("seat", ""): (name, row) for name, row in provs.items()}
        for name, row in _seats().items():
            if "engine" not in row.get("roles", []):
                continue
            self.assertIn(name, by_seat,
                          f"engine 角色席位 {name!r} 在 providers.toml 无对应行（两本账各说各话）")
            pname, prow = by_seat[name]
            # 地址对表：注册件 base_url 非空（公开地址）时须与 providers 同值
            if row.get("base_url"):
                self.assertEqual(row["base_url"], prow["base_url"],
                                 f"{name!r} 地址两本账不同数（providers={pname!r}）")
            # 钥匙变量名对表：auth_env 须与 api_key_env 同名（都只写名不写值）
            self.assertEqual(row.get("auth_env", ""), prow.get("api_key_env", ""),
                             f"{name!r} 钥匙环境变量名两本账不同名")

    def test_non_engine_seats_not_required_in_providers(self):
        # 本地三件套（local-runner）不进 providers（runtime 不装载本地模型件）——如实不要求对应
        provs = _providers()
        for name, row in _seats().items():
            if row["kind"] == "local-runner":
                self.assertNotIn(name, provs,
                                 f"local-runner 席位 {name!r} 不该出现在 providers（runtime 不装载本地模型件）")


if __name__ == "__main__":
    unittest.main()

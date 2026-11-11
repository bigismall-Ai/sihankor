"""席位对表（席位配置批，RUL model-seats-law；2026-11-11 搬家批修订、钥匙件批再修订）：providers.toml ↔ 席位册双向盯。

搬家批之后**席位册住 .sih/seats.toml**（机器本地·整件不进 git），law 侧只留薄政策
core/law/seat-policy.toml；克隆态（无 .sih 无 legacy）＝零席位＝如实缺席。故本测试分两段：

  ① 盘上对表——册子在场（.sih/seats.toml 或 legacy core/law/model-seats.toml）就真对表；
     册子不在场＝如实记「无册可比」（跳过，不拿空集自称绿）。
  ② 夹具对表——永远跑：自造册子（临时目录·不进 git）跑同一套对表函数，坏册必红
     （闸可杀，不自证）。

钥匙件批（2026-11-11）后**职责二分**：.sih/seats.toml＝配置面（名/类别/模型/端点/角色/
钥匙引用），.sih/keys.toml＝凭据面（只有钥匙值）。本测试盯三件事：
  A. 薄政策声明两面落点与职责二分闭集（keys_rel ＋ [split]）；
  B. 夹具席位册是**纯配置面**——带钥匙值字段即违（职责二分，装载拒）；
  C. providers ↔ 席位册双向对表（口径同旧，源换新）。

对表两向（口径同旧，源换新）：
  1. providers 行引用的 seat 注记必在席位册在册——引用未注册席位即红；
  2. 反之，册里带 engine 角色的席位必有 providers 同名行对应（engine 干活席两本账各说
     各话即红）；地址与钥匙环境变量名同对表（册里 base_url 非空时须与 providers 同值、
     auth_env 须与 api_key_env 同名——半私密留空的地址不强对）。

跑法：`cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests`
"""
import tempfile
import tomllib
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
ROOT = RUNTIME.parent

# 册子落点（搬家批）：仓配置面 .sih/seats.toml → 兼容道 legacy core/law/model-seats.toml
# → 皆不在场＝克隆态零席位。
REGISTRY_REL = ".sih/seats.toml"
LEGACY_REL = "core/law/model-seats.toml"
# 钥匙件落点（钥匙件批）：凭据面 .sih/keys.toml——只有钥匙值，无端点无模型。
KEYS_REL = ".sih/keys.toml"

# 夹具席位册（合成件：端点与 providers 同值以便对表；整件只在临时目录，不进 git）。
FIXTURE_REGISTRY = """[defaults]
seat_of_role = { chat-decomposer = "minimax", "eye-llm" = "minimax" }

[[seat]]
name = "opencode-go"
kind = "openai-compatible"
model = "fx-model"
base_url = ""
auth_env = "OPENCODE_GO_KEY"
roles = ["chat-decomposer", "chat-worker", "eye-llm"]
enabled = true

[[seat]]
name = "minimax"
kind = "openai-compatible"
model = "fx-model"
base_url = "https://api.minimax.cn/v1"
auth_env = "MINIMAX_API_KEY"
roles = ["engine"]
enabled = true

[[seat]]
name = "local-qwen"
kind = "openai-compatible"
model = "fx-model"
base_url = "http://127.0.0.1:8220/v1"
auth_env = ""
roles = ["engine"]
enabled = true
"""


def _providers() -> dict[str, dict]:
    doc = tomllib.loads((RUNTIME / "agents" / "providers.toml").read_text(encoding="utf-8"))
    return doc.get("provider") or {}


def _registry_path() -> Path | None:
    """本机席位册落点（在场才找得到；克隆态＝None）。"""
    for rel in (REGISTRY_REL, LEGACY_REL):
        p = ROOT / rel
        if p.is_file():
            return p
    return None


def _seats_from(path: Path) -> dict[str, dict]:
    doc = tomllib.loads(path.read_text(encoding="utf-8"))
    return {row["name"]: row for row in doc.get("seat", [])}


def parity_problems(providers: dict[str, dict], seats: dict[str, dict]) -> list[str]:
    """providers ↔ 席位册 双向对表（返回问题清单；空＝对得上）。"""
    problems: list[str] = []
    for name, row in providers.items():
        seat = row.get("seat", "")
        if not seat:
            problems.append(f"provider {name!r} 缺 seat 注记（对表走裁定口径，不许漏）")
        elif seat not in seats:
            problems.append(f"provider {name!r} 引用未注册席位 {seat!r}")
    by_seat = {row.get("seat", ""): (name, row) for name, row in providers.items()}
    for name, row in seats.items():
        if "engine" not in row.get("roles", []):
            continue
        if name not in by_seat:
            problems.append(f"engine 角色席位 {name!r} 在 providers.toml 无对应行（两本账各说各话）")
            continue
        pname, prow = by_seat[name]
        if row.get("base_url") and row["base_url"] != prow.get("base_url"):
            problems.append(f"{name!r} 地址两本账不同数（providers={pname!r}）")
        if row.get("auth_env", "") != prow.get("api_key_env", ""):
            problems.append(f"{name!r} 钥匙环境变量名两本账不同名")
    for name, row in seats.items():
        if row.get("kind") == "local-runner" and name in providers:
            problems.append(f"local-runner 席位 {name!r} 不该出现在 providers"
                            "（runtime 不装载本地模型件）")
    return problems


class SeatParityTest(unittest.TestCase):
    # ① 盘上对表

    def test_law_side_registry_removed(self):
        """席位数据行不进 git：law 侧旧席位册须已搬走（只剩薄政策）。"""
        self.assertFalse((ROOT / LEGACY_REL).is_file(),
                         "core/law/model-seats.toml 还在册（席位数据行不许进 git——搬家批未落地？）")

    def test_seat_policy_declares_registry_landing(self):
        """薄政策住 law 侧：册子落点（仓配置面 .sih/ 与兼容道 legacy）由政策声明。"""
        pol = tomllib.loads((ROOT / "core" / "law" / "seat-policy.toml").read_text(encoding="utf-8"))
        self.assertEqual(pol["schema"]["registry_rel"], REGISTRY_REL)
        self.assertEqual(pol["schema"]["legacy_rel"], LEGACY_REL)

    def test_seat_policy_declares_keys_landing_and_split(self):
        """钥匙件批：钥匙件落点与职责二分闭集由政策声明（两面各管一面）。"""
        pol = tomllib.loads((ROOT / "core" / "law" / "seat-policy.toml").read_text(encoding="utf-8"))
        self.assertEqual(pol["schema"]["keys_rel"], KEYS_REL)
        split = pol["split"]
        self.assertIn("api_key", split["registry_forbidden_fields"])
        self.assertEqual(split["keys_allowed_fields"], ["api_key"])
        self.assertEqual(split["keys_section_prefix"], "seat")
        # 解析序两级：env → 钥匙件；钥匙来源与端点来源分两张闭集
        self.assertEqual(pol["resolution"]["order"], ["env", "keys"])
        self.assertIn("keys-file", pol["schema"]["key_sources"])
        self.assertNotIn("local-file", pol["schema"]["sources"])

    def test_fixture_registry_is_config_surface_only(self):
        """职责二分：席位册是纯配置面——夹具席位行不得带钥匙值字段。"""
        forbidden = {"api_key", "apikey", "api-token", "token", "secret", "password"}
        for name, row in self._fixture_seats().items():
            for field in forbidden:
                self.assertNotIn(field, row,
                                 f"席位 {name!r} 带钥匙值字段 {field!r}（职责二分：钥匙住 {KEYS_REL}）")

    def test_live_registry_matches_providers(self):
        path = _registry_path()
        if path is None:
            self.skipTest("本机无席位册（克隆态·零席位）——盘上无可比；夹具段另跑")
        seats = _seats_from(path)
        self.assertEqual(parity_problems(_providers(), seats), [])

    # ② 夹具对表（永远跑，闸可杀）

    def _fixture_seats(self, text: str = FIXTURE_REGISTRY) -> dict[str, dict]:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "seats.toml"
            p.write_text(text, encoding="utf-8")
            return _seats_from(p)

    def test_fixture_registry_matches_providers(self):
        self.assertEqual(parity_problems(_providers(), self._fixture_seats()), [])

    def test_kills_engine_seat_without_provider_row(self):
        bad = self._fixture_seats(FIXTURE_REGISTRY + """
[[seat]]
name = "fx-ghost-engine"
kind = "openai-compatible"
model = "fx-model"
base_url = ""
auth_env = ""
roles = ["engine"]
enabled = true
""")
        problems = parity_problems(_providers(), bad)
        self.assertTrue(problems, "engine 席位无 provider 行却自称对得上（闸不自证）")
        self.assertTrue(any("fx-ghost-engine" in p for p in problems), problems)

    def test_kills_provider_referencing_unregistered_seat(self):
        provs = dict(_providers())
        provs["fx-ghost-provider"] = {"seat": "not-registered-seat", "kind": "openai-compatible",
                                      "base_url": "", "api_key_env": ""}
        problems = parity_problems(provs, self._fixture_seats())
        self.assertTrue(problems, "provider 引用未注册席位却自称对得上（闸不自证）")
        self.assertTrue(any("not-registered-seat" in p for p in problems), problems)

    def test_kills_address_and_key_env_mismatch(self):
        bad = self._fixture_seats(FIXTURE_REGISTRY.replace(
            'base_url = "https://api.minimax.cn/v1"', 'base_url = "https://other.example/v1"'))
        problems = parity_problems(_providers(), bad)
        self.assertTrue(problems, "地址两本账不同数却自称对得上（闸不自证）")
        bad2 = self._fixture_seats(FIXTURE_REGISTRY.replace(
            'auth_env = "MINIMAX_API_KEY"', 'auth_env = "OTHER_KEY"'))
        problems2 = parity_problems(_providers(), bad2)
        self.assertTrue(problems2, "钥匙环境变量名两本账不同名却自称对得上（闸不自证）")


if __name__ == "__main__":
    unittest.main()

"""席位对表（模型接入件批，RUL model-seats-law；2026-11-11 搬家批、钥匙件批、接入件批三修订）：providers.toml ↔ 席位册双向盯。

搬家批之后**席位册住 .sih/seats.toml**（机器本地·整件不进 git），law 侧只留薄政策
core/law/seat-policy.toml；克隆态（无 .sih）＝零席位＝如实缺席。故本测试分两段：

  ① 盘上对表——册子在场（.sih/seats.toml）就真对表；
     册子不在场＝如实记「无册可比」（跳过，不拿空集自称绿）。
  ② 夹具对表——永远跑：自造册子＋自造接入件（临时目录·不进 git）跑同一套对表函数，
     坏册必红（闸可杀，不自证）。

接入件批（2026-11-11）后**两件模型升格**：.sih/keys.toml＝接入件（一条＝一家完整接入：
厂家／协议／端点／模型／钥匙五键齐）；.sih/seats.toml＝席位册（纯派席：哪条接入干什么活，
端点与模型不再住席位册）。本测试盯三件事：
  A. 薄政策声明两件落点与两件职责（五键齐／席位册越界拒／解析序两级）；
  B. 夹具席位册是**纯派席**——带端点/模型/钥匙/厂家/协议任一即违（越界，装载拒）；
  C. providers ↔ 席位册双向对表（口径同旧，源换新：地址比接入件，钥匙变量名比席位）。

对表两向（口径同旧，源换新）：
  1. providers 行引用的 seat 注记必在席位册在册——引用未注册席位即红；
  2. 反之，册里带 engine 角色的席位必有 providers 同名行对应（engine 干活席两本账各说
     各话即红）；地址（接入件里的 base_url）与钥匙环境变量名同对表（地址留空时不强对，
     半私密的地址不强对——同旧口径）；席位的 access 引用须在接入件在册。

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
# 接入件落点（接入件批）：.sih/keys.toml——一条＝一家完整接入（厂家/协议/端点/模型/钥匙）。
KEYS_REL = ".sih/keys.toml"

# 夹具席位册（合成件：纯派席——只说哪条接入干什么活；整件只在临时目录，不进 git）。
FIXTURE_REGISTRY = """[defaults]
seat_of_role = { chat-decomposer = "minimax", "eye-llm" = "minimax" }

[[seat]]
name = "opencode-go"
kind = "openai-compatible"
access = "opencode-go"
roles = ["chat-decomposer", "chat-worker", "eye-llm"]
enabled = true
auth_env = "OPENCODE_GO_KEY"

[[seat]]
name = "minimax"
kind = "openai-compatible"
access = "minimax"
roles = ["engine"]
enabled = true
auth_env = "MINIMAX_API_KEY"

[[seat]]
name = "local-qwen"
kind = "openai-compatible"
access = "local-qwen"
roles = ["engine"]
enabled = true
auth_env = ""
"""

# 夹具接入件（合成件：一条＝一家完整接入；端点与 providers 同值以便对表；不进 git）。
FIXTURE_ACCESS = """[opencode-go]
vendor = "FxVendor"
protocol = "openai-compatible"
base_url = ""
model = "fx-model"
api_key = ""

[minimax]
vendor = "FxVendor"
protocol = "openai-compatible"
base_url = "https://api.minimax.cn/v1"
model = "fx-model"
api_key = ""

[local-qwen]
vendor = "FxVendor"
protocol = "openai-compatible"
base_url = "http://127.0.0.1:8220/v1"
model = "fx-model"
api_key = ""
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


def _access_from(text: str = FIXTURE_ACCESS) -> dict[str, dict]:
    doc = tomllib.loads(text)
    return {name: body for name, body in doc.items() if isinstance(body, dict)}


def parity_problems(providers: dict[str, dict], seats: dict[str, dict],
                     access: dict[str, dict]) -> list[str]:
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
        # 纯派席：席位必须自报接入引用，且引用须在接入件在册
        ref = row.get("access", "")
        if not ref:
            problems.append(f"席位 {name!r} 缺 access 引用（纯派席：须指明哪条接入干活）")
        elif ref not in access:
            problems.append(f"席位 {name!r} 引用不在接入件在册的接入条目 {ref!r}")
        if "engine" not in row.get("roles", []):
            continue
        if name not in by_seat:
            problems.append(f"engine 角色席位 {name!r} 在 providers.toml 无对应行（两本账各说各话）")
            continue
        pname, prow = by_seat[name]
        entry = access.get(row.get("access", "")) or {}
        base = str(entry.get("base_url", ""))
        if base and base != prow.get("base_url"):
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

    def test_seat_policy_declares_access_landing_and_split(self):
        """接入件批：两件落点与两件职责（五键齐／席位册越界拒）由政策声明。"""
        pol = tomllib.loads((ROOT / "core" / "law" / "seat-policy.toml").read_text(encoding="utf-8"))
        self.assertEqual(pol["schema"]["keys_rel"], KEYS_REL)
        split = pol["split"]
        self.assertIn("api_key", split["registry_forbidden_fields"])
        self.assertEqual(split["access_required_fields"],
                         ["vendor", "protocol", "base_url", "model", "api_key"])
        self.assertEqual(split["access_allowed_fields"],
                         ["vendor", "protocol", "base_url", "model", "api_key"])
        for field in ("base_url", "model", "vendor", "protocol"):
            self.assertIn(field, split["openai_forbidden_fields"])
        # 解析序两级：env → 接入件；来源闭集 env/access-file/absent（两级＋缺席如实）
        self.assertEqual(pol["resolution"]["order"], ["env", "access"])
        self.assertEqual(pol["resolution"]["endpoint_order"], ["env", "access"])
        self.assertEqual(pol["schema"]["sources"], ["env", "access-file", "absent"])
        self.assertEqual(pol["schema"]["key_sources"], ["env", "access-file", "absent"])
        self.assertNotIn("local-file", pol["schema"]["sources"])

    def test_fixture_registry_is_pure_dispatch_only(self):
        """纯派席：席位行不得带端点/模型/钥匙/厂家/协议（住接入件）。"""
        forbidden = {"api_key", "apikey", "api-token", "token", "secret", "password",
                     "base_url", "model", "vendor", "protocol"}
        for name, row in self._fixture_seats().items():
            for field in forbidden:
                self.assertNotIn(field, row,
                                 f"席位 {name!r} 带接入件字段 {field!r}"
                                 f"（纯派席：接入件住 {KEYS_REL}）")

    def test_fixture_access_has_five_keys(self):
        """接入件：一条＝一家完整接入，五键齐（缺一即违）。"""
        for name, entry in self._fixture_access().items():
            for field in ("vendor", "protocol", "base_url", "model", "api_key"):
                self.assertIn(field, entry, f"接入条目 {name!r} 缺 {field!r}（五键齐）")

    def test_live_registry_matches_providers(self):
        path = _registry_path()
        if path is None:
            self.skipTest("本机无席位册（克隆态·零席位）——盘上无可比；夹具段另跑")
        seats = _seats_from(path)
        access = self._live_access()
        self.assertEqual(parity_problems(_providers(), seats, access), [])

    # ② 夹具对表（永远跑，闸可杀）

    def _fixture_seats(self, text: str = FIXTURE_REGISTRY) -> dict[str, dict]:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "seats.toml"
            p.write_text(text, encoding="utf-8")
            return _seats_from(p)

    def _fixture_access(self, text: str = FIXTURE_ACCESS) -> dict[str, dict]:
        return _access_from(text)

    def _live_access(self) -> dict[str, dict]:
        """盘上接入件（如在）——机器本地·不进 git；不在场＝空表（盘上对表跳过）。"""
        p = ROOT / KEYS_REL
        if not p.is_file():
            return {}
        return _access_from(p.read_text(encoding="utf-8"))

    def test_fixture_registry_matches_providers(self):
        self.assertEqual(parity_problems(_providers(), self._fixture_seats(),
                                          self._fixture_access()), [])

    def test_kills_engine_seat_without_provider_row(self):
        bad = self._fixture_seats(FIXTURE_REGISTRY + """
[[seat]]
name = "fx-ghost-engine"
kind = "openai-compatible"
access = "fx-cloud"
roles = ["engine"]
enabled = true
""")
        problems = parity_problems(_providers(), bad, self._fixture_access())
        self.assertTrue(problems, "engine 席位无 provider 行却自称对得上（闸不自证）")
        self.assertTrue(any("fx-ghost-engine" in p for p in problems), problems)

    def test_kills_provider_referencing_unregistered_seat(self):
        provs = dict(_providers())
        provs["fx-ghost-provider"] = {"seat": "not-registered-seat", "kind": "openai-compatible",
                                      "base_url": "", "api_key_env": ""}
        problems = parity_problems(provs, self._fixture_seats(), self._fixture_access())
        self.assertTrue(problems, "provider 引用未注册席位却自称对得上（闸不自证）")
        self.assertTrue(any("not-registered-seat" in p for p in problems), problems)

    def test_kills_address_and_key_env_mismatch(self):
        """地址两本账不同数（接入件里的地址 vs providers）＝红。"""
        bad_access = self._fixture_access(FIXTURE_ACCESS.replace(
            'base_url = "https://api.minimax.cn/v1"', 'base_url = "https://other.example/v1"'))
        problems = parity_problems(_providers(), self._fixture_seats(), bad_access)
        self.assertTrue(problems, "地址两本账不同数却自称对得上（闸不自证）")
        self.assertTrue(any("地址两本账不同数" in p for p in problems), problems)
        bad2 = self._fixture_seats(FIXTURE_REGISTRY.replace(
            'auth_env = "MINIMAX_API_KEY"', 'auth_env = "OTHER_KEY"'))
        problems2 = parity_problems(_providers(), bad2, self._fixture_access())
        self.assertTrue(problems2, "钥匙环境变量名两本账不同名却自称对得上（闸不自证）")

    def test_kills_seat_referencing_unknown_access(self):
        """席位引用不在接入件在册的接入条目＝两本账对不上（闸不自证）。"""
        bad = self._fixture_seats(FIXTURE_REGISTRY.replace(
            'access = "minimax"', 'access = "not-registered-access"'))
        problems = parity_problems(_providers(), bad, self._fixture_access())
        self.assertTrue(problems, "席位引用未注册接入条目却自称对得上（闸不自证）")
        self.assertTrue(any("not-registered-access" in p for p in problems), problems)


if __name__ == "__main__":
    unittest.main()

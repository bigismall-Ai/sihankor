"""接入件对表（接入件格式终版批，RUL model-seats-law；2026-11-11 搬家批、钥匙件批、接入件批、格式终版批四修订）：providers.toml ↔ 接入件双向盯。

搬家批之后**席位册住 .sih/seats.toml**（机器本地·整件不进 git），law 侧只留薄政策
core/law/seat-policy.toml；克隆态（无 .sih）＝零席位＝如实缺席。故本测试分两段：

  ① 盘上对表——接入件在场（.sih/keys.toml）就真对表；
     不在场＝如实记「无册可比」（跳过，不拿空集自称绿）。
  ② 夹具对表——永远跑：自造接入件＋自造派席表（临时目录·不进 git）跑同一套对表函数，
     坏件必红（闸可杀，不自证）。

接入件格式终版批（2026-11-11）后**两件终版模型**：
  · .sih/keys.toml＝接入件，**一段＝一条通道**（厂家/协议/端点/模型/钥匙；模型嵌在段的
    `model` 子表下，带点模型名用引号键）；本地件＝同构接入段（protocol=local-runner，
    files 声明模型件路径）；
  · .sih/seats.toml＝**派席表**，只有 [seats] 一张 KV 映射：角色→"接入名"或"接入名/模型名"
    （旧 [[seat]] 数组形随终版批退役）。
本测试盯四件事：
  A. 薄政策声明两件落点、接入段结构与派席表结构；
  B. 夹具接入件五件齐＋模型子表在段下；夹具派席表是纯映射表；
  C. providers ↔ 接入件双向对表（地址比接入段 base_url；钥匙变量名比接入段 auth_env）；
  D. 派席表引用的接入段须在接入件在册；engine 角色所指的接入段须有 providers 同名行。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
import desk_wake as _wake
import tempfile
import tomllib
import unittest
from pathlib import Path
import sys
REPO = _wake.project_dir(Path(__file__))
RUNTIME = _wake.path('engine_runtime')
ROOT = REPO
REGISTRY_REL = _wake.rel('state_config_seats')
KEYS_REL = _wake.rel('state_config_secrets')
FIXTURE_ACCESS = '[opencode-go]\nvendor        = "FxVendor"\nprotocol      = "openai-compatible"\nbase_url      = ""\napi_key       = ""\ndefault_model = "fx-model"\n\n[opencode-go.model."fx-model"]\nnote = "主力"\n\n[minimax]\nvendor        = "FxVendor"\nprotocol      = "openai-compatible"\nbase_url      = "https://api.minimax.cn/v1"\napi_key       = ""\ndefault_model = "fx-model"\nauth_env      = "MINIMAX_API_KEY"\n\n[minimax.model."fx-model"]\nnote = "主力"\n\n[local-qwen]\nvendor        = "FxVendor"\nprotocol      = "openai-compatible"\nbase_url      = "http://127.0.0.1:8220/v1"\napi_key       = ""\ndefault_model = "fx-model"\n\n[local-qwen.model."fx-model"]\nnote = "主力"\n\n# 批 62：providers.toml 新增第四行 opendesign-go（wire/stream 由 provider 行声明）\n# ——夹具接入件是 providers 行的**镜像**，新行落地后镜像也得跟着长一段（否则\n# 「provider 引用未注册接入段」这条对表差异是镜像失真，不是真的缺段）。\n[opendesign-go]\nvendor        = "FxVendor"\nprotocol      = "openai-compatible"\nbase_url      = "https://amr-link.open-design.ai/v1"\napi_key       = ""\ndefault_model = "fx-model"\nauth_env      = "OPENDESIGN_GO_KEY"\n\n[opendesign-go.model."fx-model"]\nnote = "主力"\n'
FIXTURE_SEATS = '[seats]\nchat-decomposer = "opencode-go"\nchat-worker     = "opencode-go"\neye-llm         = "opencode-go"\nengine          = "minimax"\n'

def _providers() -> dict[str, dict]:
    doc = tomllib.loads((_wake.path_join('runtime_config', 'providers.toml')).read_text(encoding='utf-8'))
    return doc.get('provider') or {}

def _access_path() -> Path | None:
    """本机接入件落点（在场才找得到；克隆态＝None）。"""
    p = ROOT / KEYS_REL
    return p if p.is_file() else None

def _segments_from(path: Path) -> dict[str, dict]:
    doc = tomllib.loads(path.read_text(encoding='utf-8'))
    return {name: body for name, body in doc.items() if isinstance(body, dict)}

def _dispatch_from(path: Path) -> dict[str, str]:
    doc = tomllib.loads(path.read_text(encoding='utf-8'))
    seats = doc.get('seats') or {}
    return {k: v for k, v in seats.items() if isinstance(v, str)}

def parity_problems(providers: dict[str, dict], segments: dict[str, dict], dispatch: dict[str, str]) -> list[str]:
    """providers ↔ 接入件 双向对表（返回问题清单；空＝对得上）。"""
    problems: list[str] = []
    for name, row in providers.items():
        seat = row.get('seat', '')
        if not seat:
            problems.append(f'provider {name!r} 缺 seat 注记（对表走裁定口径，不许漏）')
        elif seat not in segments:
            problems.append(f'provider {name!r} 引用未注册接入段 {seat!r}')
    by_segment = {row.get('seat', ''): (name, row) for name, row in providers.items()}
    for role, ref in dispatch.items():
        access = ref.split('/', 1)[0]
        if access not in segments:
            problems.append(f'角色 {role!r} 派席引用未注册接入段 {access!r}')
    for role, ref in dispatch.items():
        if role != 'engine':
            continue
        access = ref.split('/', 1)[0]
        if access not in by_segment:
            problems.append(f'engine 角色派段 {access!r} 在 providers.toml 无对应行（两本账各说各话）')
            continue
        pname, prow = by_segment[access]
        entry = segments.get(access) or {}
        base = str(entry.get('base_url', ''))
        if base and base != prow.get('base_url'):
            problems.append(f'{access!r} 地址两本账不同数（providers={pname!r}）')
        if str(entry.get('auth_env', '')) != prow.get('api_key_env', ''):
            problems.append(f'{access!r} 钥匙环境变量名两本账不同名')
    for name, row in segments.items():
        if row.get('protocol') == 'local-runner' and name in providers:
            problems.append(f'local-runner 接入段 {name!r} 不该出现在 providers（runtime 不装载本地模型件）')
    return problems

class SeatParityTest(unittest.TestCase):

    def test_law_side_registry_removed(self):
        """席位数据行不进 git：law 侧旧席位册须已搬走（只剩薄政策）。"""
        self.assertFalse((ROOT / 'core/law/model-seats.toml').is_file(), 'core/law/model-seats.toml 还在册（席位数据行不许进 git——搬家批未落地？）')

    def test_seat_policy_declares_two_lands(self):
        """薄政策住 law 侧：两件落点（派席面 .sih/seats.toml＋接入件 .sih/keys.toml）由政策声明。"""
        pol = tomllib.loads((_wake.path('core_law') / 'seat-policy.toml').read_text(encoding='utf-8'))
        self.assertEqual(pol['schema']['registry_rel'], REGISTRY_REL)
        self.assertEqual(pol['schema']['keys_rel'], KEYS_REL)

    def test_seat_policy_declares_segment_and_dispatch_structure(self):
        """终版批：接入段结构（分段必键）与派席表结构（单段映射表）由政策声明。"""
        pol = tomllib.loads((_wake.path('core_law') / 'seat-policy.toml').read_text(encoding='utf-8'))
        seg = pol['segment']
        self.assertIn('openai-compatible', seg['required_by_protocol'])
        self.assertIn('local-runner', seg['required_by_protocol'])
        for field in ('vendor', 'protocol', 'base_url', 'api_key'):
            self.assertIn(field, seg['required_by_protocol']['openai-compatible'])
        for field in ('vendor', 'protocol', 'files'):
            self.assertIn(field, seg['required_by_protocol']['local-runner'])
        for field in ('model', 'default_model', 'files', 'auth_env', 'legacy_env'):
            self.assertIn(field, seg['allowed_fields'])
        self.assertEqual(pol['dispatch']['table'], 'seats')
        self.assertEqual(pol['dispatch']['ref_separator'], '/')
        self.assertEqual(pol['resolution']['order'], ['env', 'access'])
        self.assertEqual(pol['resolution']['endpoint_order'], ['env', 'access'])
        self.assertEqual(pol['schema']['sources'], ['env', 'access-file', 'absent'])
        self.assertEqual(pol['schema']['key_sources'], ['env', 'access-file', 'absent'])

    def test_fixture_access_has_five_keys_and_models_under_segment(self):
        """接入件：一条＝一条通道（五件齐）；模型嵌在段的 model 子表下。"""
        for name, entry in self._fixture_segments().items():
            for field in ('vendor', 'protocol', 'base_url', 'api_key'):
                self.assertIn(field, entry, f'接入段 {name!r} 缺 {field!r}（五件齐）')
            self.assertIn('model', entry, f'接入段 {name!r} 缺 model 子表（模型嵌段下）')

    def test_fixture_dispatch_is_pure_map(self):
        """派席表：纯映射表（角色→接入名 或 接入名/模型名）；旧 [[seat]] 数组形不在册。"""
        dispatch = self._fixture_dispatch()
        self.assertTrue(dispatch)
        for role, ref in dispatch.items():
            self.assertIsInstance(ref, str)
            self.assertTrue(ref, f'角色 {role!r} 派席引用为空')

    def test_live_access_matches_providers(self):
        path = _access_path()
        if path is None:
            self.skipTest('本机无接入件（克隆态·零席位）——盘上无可比；夹具段另跑')
        segments = _segments_from(path)
        dispatch = _dispatch_from(ROOT / REGISTRY_REL) if (ROOT / REGISTRY_REL).is_file() else {}
        self.assertEqual(parity_problems(_providers(), segments, dispatch), [])

    def _fixture_segments(self, text: str=FIXTURE_ACCESS) -> dict[str, dict]:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / 'keys.toml'
            p.write_text(text, encoding='utf-8')
            return _segments_from(p)

    def _fixture_dispatch(self, text: str=FIXTURE_SEATS) -> dict[str, str]:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / 'seats.toml'
            p.write_text(text, encoding='utf-8')
            return _dispatch_from(p)

    def test_fixture_access_matches_providers(self):
        self.assertEqual(parity_problems(_providers(), self._fixture_segments(), self._fixture_dispatch()), [])

    def test_kills_engine_segment_without_provider_row(self):
        bad = self._fixture_dispatch(FIXTURE_SEATS.replace('engine          = "minimax"', 'engine          = "fx-ghost"'))
        problems = parity_problems(_providers(), self._fixture_segments(), bad)
        self.assertTrue(problems, 'engine 角色派段无 provider 行却自称对得上（闸不自证）')
        self.assertTrue(any(('fx-ghost' in p for p in problems)), problems)

    def test_kills_provider_referencing_unregistered_segment(self):
        provs = dict(_providers())
        provs['fx-ghost-provider'] = {'seat': 'not-registered-access', 'kind': 'openai-compatible', 'base_url': '', 'api_key_env': ''}
        problems = parity_problems(provs, self._fixture_segments(), self._fixture_dispatch())
        self.assertTrue(problems, 'provider 引用未注册接入段却自称对得上（闸不自证）')
        self.assertTrue(any(('not-registered-access' in p for p in problems)), problems)

    def test_kills_address_and_key_env_mismatch(self):
        bad = self._fixture_segments(FIXTURE_ACCESS.replace('base_url      = "https://api.minimax.cn/v1"', 'base_url      = "https://other.example/v1"'))
        problems = parity_problems(_providers(), bad, self._fixture_dispatch())
        self.assertTrue(problems, '地址两本账不同数却自称对得上（闸不自证）')
        self.assertTrue(any(('地址两本账不同数' in p for p in problems)), problems)
        bad2 = self._fixture_segments(FIXTURE_ACCESS.replace('auth_env      = "MINIMAX_API_KEY"', 'auth_env      = "OTHER_KEY"'))
        problems2 = parity_problems(_providers(), bad2, self._fixture_dispatch())
        self.assertTrue(problems2, '钥匙环境变量名两本账不同名却自称对得上（闸不自证）')

    def test_kills_dispatch_referencing_unknown_segment(self):
        """派席引用不在接入件在册的接入段＝两本账对不上（闸不自证）。"""
        bad = self._fixture_dispatch(FIXTURE_SEATS.replace('engine          = "minimax"', 'engine          = "not-registered-access"'))
        problems = parity_problems(_providers(), self._fixture_segments(), bad)
        self.assertTrue(problems, '派席引用未注册接入段却自称对得上（闸不自证）')
        self.assertTrue(any(('not-registered-access' in p for p in problems)), problems)

    def test_kills_policy_load_from_non_repo_tree(self):
        """非仓树里装载薄政策件必须失败关闭（根由引导件判，不数层级）。

        洞：装载器按唤醒面取根（忽略入参路径），外来树里的同文政策件会被当真件信、
        且把席位册根指到本仓。反转实验：把装载器改回按唤醒面取根，本例必红。
        """
        import seats
        src = seats.POLICY_FILE.read_text(encoding='utf-8')
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / seats.POLICY_FILE.name
            p.write_text(src, encoding='utf-8')
            with self.assertRaises(SystemExit) as ctx:
                seats.load_policy(p)
            self.assertIn('root_not_found', str(ctx.exception))
            self.assertIn('非仓树', str(ctx.exception))
        self.assertEqual(Path(seats.load_policy()['_root']).resolve(), ROOT.resolve(), '仓树里正常装载的政策件根应＝仓根')
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

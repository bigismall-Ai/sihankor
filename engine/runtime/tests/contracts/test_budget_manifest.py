"""预算册归一批考题（2026-11-14，用户裁定：预算数值归一到一张册）。

册＝``core/law/budget-policy.toml``（场景×代理矩阵）；原址（能力面工牌／bench 册子
[run]／chat SessionBudget 缺省）只留指针，数值不再散落。行为零变化是金标——迁移是
纯搬家：同剧本同账逐字节同。

七考题（照施工图）：
  ① 迁移零行为变化：同一剧本，指针形（读册）与迁移前的内联形产出**同一条账本
     哈希**，且等于改动前抓的基线（AGT-06 判死时机零漂移）；
  ② 灰测：改册 builder tokens 数值 → 判死时机随变（判据住册不走码）；
  ③ bench writer 0＝不设：runner 读册后内层写作预算仍 0（账上无 AGT-06），外层
     护栏仍执法（超 max_tokens 夹具仍拒）；
  ④ chat 读册：缺省构造读册（4/8000 同值）、改册值 → over_line 时机随变（py 面
     补笔在 ``py/chat_entry.py --selftest``；本件钉 runtime 面同口径）；
  ⑤ fail-closed：册缺席／段缺席／代理段缺席／缺键／值负数 → 拒载点名（各一例）；
  ⑥ 零残留：消费面（engine 装配／runner／chat_worker 缺省构造）无预算数值字面量，
     capabilities/bank 原址只剩指针；
  ⑦ 两面同式：py 面与 runtime 面读册器核心段逐字节相同、读同一册出同一值。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

（零真模型调用——全用夹具 provider／剧本演员。）
"""
from __future__ import annotations
import desk_wake as _wake
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock
import _control_env
from sihruntime.budget_policy import BudgetPolicyError, agent_budget, bench_writer_budget, chat_session_budget, load_budget_policy, reset_cache, resolve_budget_pointer
from sihruntime.engine import DEFAULT_CAPABILITIES, Engine
from sihruntime.policy import PolicyError, load_capability_set
from sihruntime.providers import PROVIDERS
from bench import bank as bankmod
from bench import runner as runnermod
REPO = _wake.project_dir(Path(__file__))
RUNTIME = _wake.path('engine_runtime')
REAL_BANK = _wake.path_join('bank_assets', 'bank.toml')
REAL_MANIFEST = _wake.path('core_law') / 'budget-policy.toml'
REAL_CAPS = DEFAULT_CAPABILITIES
REAL_ALIAS = _wake.path_join('runtime_config', 'agents.toml')
RULING_QUOTE_ZERO = '预算不可越的数值可以改成 0，就是不设预算。'
RULING_QUOTE_UNIFY = '所有的跟预算相关的地方的预算需要归一到某一个具体的设置'
RULING_DATE = '2026-11-14'
PRE_MIGRATION_BUDGETS: dict[str, dict[str, int]] = {'writer': {'calls': 30, 'tokens': 300000, 'context_tokens': 12000}, 'writer_self': {'calls': 40, 'tokens': 400000, 'context_tokens': 12000}, 'applier': {'calls': 8, 'tokens': 100, 'context_tokens': 2000}, 'verifier': {'calls': 20, 'tokens': 200000, 'context_tokens': 8000}, 'builder': {'calls': 80, 'tokens': 1200000, 'context_tokens': 12000, 'external_call_tokens': 0, 'external_session_tokens': 0}, 'preflight': {'calls': 4, 'tokens': 300000, 'context_tokens': 2000}}
B30_BUDGETS: dict[str, dict[str, int]] = {'writer': {'calls': 30, 'tokens': 0, 'context_tokens': 12000}, 'writer_self': {'calls': 40, 'tokens': 0, 'context_tokens': 12000}, 'applier': {'calls': 8, 'tokens': 0, 'context_tokens': 2000}, 'verifier': {'calls': 20, 'tokens': 0, 'context_tokens': 8000}, 'builder': {'calls': 80, 'tokens': 0, 'context_tokens': 12000, 'external_call_tokens': 0, 'external_session_tokens': 0}, 'preflight': {'calls': 4, 'tokens': 0, 'context_tokens': 2000}}
B34_BUDGETS: dict[str, dict[str, int]] = {'writer': {'calls': 0, 'tokens': 0, 'context_tokens': 12000}, 'writer_self': {'calls': 0, 'tokens': 0, 'context_tokens': 12000}, 'applier': {'calls': 0, 'tokens': 0, 'context_tokens': 2000}, 'verifier': {'calls': 0, 'tokens': 0, 'context_tokens': 8000}, 'builder': {'calls': 0, 'tokens': 0, 'context_tokens': 12000, 'external_call_tokens': 0, 'external_session_tokens': 0}, 'preflight': {'calls': 0, 'tokens': 0, 'context_tokens': 2000}}
PRE_MIGRATION_SCENES = {'bench.writer': {'calls': 0, 'tokens': 0}, 'chat.session': {'calls': 4, 'tokens': 8000}}
B30_SCENES = {'bench.writer': {'calls': 0, 'tokens': 0}, 'chat.session': {'calls': 4, 'tokens': 0}}
B34_SCENES = {'bench.writer': {'calls': 0, 'tokens': 0}, 'chat.session': {'calls': 0, 'tokens': 0}}
BASELINE_DIGEST = '9839c449033a26d03b1256bf11c1fbec2af2095e10b98490a9bad562d7501ca4'
# 重钉史：1a819e31c6753821fb4e827bcb1bbbf8fb632f330b752278e6154dee4ecf1719（原基线）
# → a6860a4c…（R43-W30 检索返回面变更，2026-12-15；事件数仍 179）
# → 9839c449…（R43-W31 合并后 tools._summary 新增摘要键，2026-12-15；事件数仍 179）
BASELINE_EVENTS = 179
# 重钉史：25465（原基线）→ 35580（R43-W30 结果体变大，上下文估算读数随之升；预算判定未变）
# → 35580（R43-W31 合并后摘要键不影响上下文估算读数，tokens 未变）
BASELINE_IN_TOKENS = 35580

def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(['git', *args], cwd=str(cwd), capture_output=True, text=True, check=True)
    return proc.stdout.strip()

def _repo(tmp: Path, name: str='repo') -> Path:
    """夹具靶仓：提交日期钉死（起点 commit 逐次可比）。"""
    repo = tmp / name
    repo.mkdir()
    _git(repo, 'init', '-q', '-b', 'main')
    _git(repo, 'config', 'user.name', 'fixture')
    _git(repo, 'config', 'user.email', 'fixture@localhost')
    (repo / '.gitignore').write_text('__pycache__/\n', encoding='utf-8')
    (repo / 'base.txt').write_text('base\n', encoding='utf-8')
    (repo / 'add.py').write_text('x = 1\n', encoding='utf-8')
    _git(repo, 'add', '-A')
    env = dict(os.environ, GIT_AUTHOR_DATE='2026-01-01T00:00:00+00:00', GIT_COMMITTER_DATE='2026-01-01T00:00:00+00:00')
    subprocess.run(['git', 'commit', '-q', '-m', '初始版本'], cwd=str(repo), env=env, check=True)
    return repo
PLAN = '[plan.budget_zero]\ndescription = "预算零值夹具：单步调查"\nprofile = "long_horizon_bugfix"\n\n[[plan.budget_zero.step]]\nid = "investigate"\ncapability = "implementer"\nneeds = []\n'
TASK_TEXT = '预算零值夹具：调查一下'

class _LoopSearch:
    """剧本演员：每轮重复同一个搜索、从不提补丁——用来数轮数。"""
    name = 'budget-zero-loop'

    def complete(self, request: dict) -> dict:
        return {'action': 'tool', 'tool': 'search', 'args': {'pattern': 'add', 'glob': '*.py'}, 'unc': 0.0}

def _caps_inline(budget: str, name: str='writer', max_turns: int=35) -> str:
    """迁移前形：预算行内联在能力面件里（对照臂）。"""
    return f'[capability.{name}]\ncharter = "夹具写手。"\nprovider = "{_LoopSearch.name}"\nmodel = "demo"\ntools = ["read_file", "search"]\nbudget = {budget}\nmax_turns = {max_turns}\n'

def _caps_pointer(pointer: str, name: str='writer', max_turns: int=35) -> str:
    """迁移后形：能力面件只留指针（数值住册）。"""
    return f'[capability.{name}]\ncharter = "夹具写手。"\nprovider = "{_LoopSearch.name}"\nmodel = "demo"\ntools = ["read_file", "search"]\nbudget_pointer = "{pointer}"\nmax_turns = {max_turns}\n'

def _caps_two(pointer_writer: str, pointer_builder: str) -> str:
    """灰测夹具能力面件：writer（引擎开档要用）＋builder（被测段），两段各留指针。"""
    return f'[capability.writer]\ncharter = "夹具写手。"\nprovider = "{_LoopSearch.name}"\nmodel = "demo"\ntools = ["read_file", "search"]\nbudget_pointer = "{pointer_writer}"\nmax_turns = 35\n\n[capability.builder]\ncharter = "夹具构建工。"\nprovider = "{_LoopSearch.name}"\nmodel = "demo"\ntools = ["read_file", "search"]\nbudget_pointer = "{pointer_builder}"\nmax_turns = 35\n'

def _manifest_text(agents: dict[str, dict[str, int]], scenes: dict[str, dict[str, int]] | None=None) -> str:
    """夹具册：同构于生产册（[meta]＋[[agent]]＋[scene.*]）。"""
    lines = ['[meta]', f'ruling_date = "{RULING_DATE}"', f'ruling_quotes = ["{RULING_QUOTE_ZERO}"]', 'calibration = "未校准 v1"', 'zero_semantics = "任一档 0＝该档不设"']
    for name, budget in agents.items():
        body = ', '.join((f'{k} = {v}' for k, v in budget.items()))
        lines += ['', '[[agent]]', f'name = "{name}"', f'budget = {{ {body} }}']
    for scene, budget in (scenes or {}).items():
        group, _, label = scene.partition('.')
        body = ', '.join((f'{k} = {v}' for k, v in budget.items()))
        lines += ['', f'[scene.{group}.{label}]', f'budget = {{ {body} }}']
    return '\n'.join(lines) + '\n'

def _normalize_epoch(value) -> str:
    """纪元名 → 规整形（剥哈希段，留纪元型）。

    `exec@2:<16位十六进制>` ⇒ `exec@2:<HASH>`。哈希段＝铭牌表指纹＝**派生量**
    （新增任何工具都会变它，行为不变）；纪元**型**（`exec@2:`／`exec@0:`／
    `exec@ctl:*`）**照原样留在比对面**——型变了照样红。
    （批81 探针通道批：加两支探针笔⇒铭牌表哈希变⇒纪元名变；零行为漂移——
    HEAD 树与本批树同场景跑，归一化后 179 事件逐条同形，唯一差异＝那两处纪元名。）
    """
    text = str(value or '')
    if re.fullmatch('exec@2:[0-9a-f]{16}', text):
        return 'exec@2:<HASH>'
    return text

def _normalize(events: list[dict], tmp: Path) -> list[dict]:
    """账本规范化：只剥代码版本钉（`runtime_commit`）、临时目录路径与**纪元名
    的哈希段**。

    临时目录剥**两种形**：`str(tmp)` 与其 resolve()——macOS 的 /var 是 /private/var
    符号链接，引擎存 source 时已 resolve，只剥未解析形会在 Mac 留下 `/private<TMP>`
    前缀（Linux 无此链接剥得干净）——基线摘要把文件系布局烤进去＝跨平台必红
    （siinfer 部署批 2026-11-16 实证，双侧探针逐事件 diff 定位到 session.opened
    `source` 键）。

    **纪元名规整（批81，2026-11-30）**：纪元名的哈希段是「铭牌表长什么样」的
    指纹＝**派生量**——新增任何工具都会变它，**行为不变**。故比对面只剥哈希段，
    **纪元型 `exec@2:` 仍被钉住**（型变了照样红——那才是行为漂移）。

    **R43-W30 检索返回面（2026-12-15）**：`search` 返回体补 `total`／`truncated`／
    `form`／`fallback`／每条命中 `sha16`，`count` 改回「本次返回条数」
    （RET-01／RET-02）。同剧本账本的 `tool.returned` search 摘要与结果体哈希随之变，
    输入估算读数据由 25465 升到 35580（估算按上下文文本算，预算判定未变）。
    照前例**只重钉比对面**（哈希 `1a819e31…` → `a6860a4c…`；输入读数 25465 → 35580），
    断言一条不删、一条不放宽。
    """
    out = []
    forms = {str(tmp), str(Path(tmp).resolve())}
    for ev in events:
        payload = {k: v for k, v in ev['payload'].items() if k not in ('runtime_commit', 'approval_nonce')}
        for key in ('exec_schema', 'epoch'):
            if key in payload:
                payload[key] = _normalize_epoch(payload[key])
        text = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        for form in sorted(forms, key=len, reverse=True):
            text = text.replace(form, '<TMP>')
        out.append({'type': ev['type'], 'payload': json.loads(text)})
    return out

def _digest(events: list[dict], tmp: Path) -> str:
    blob = json.dumps(_normalize(events, tmp), ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(blob.encode('utf-8')).hexdigest()

def _use_manifest(self, path: Path):
    """把读册面指向另一本册（灰测面）——用完还原。"""
    old = os.environ.get('SIH_BUDGET_POLICY')
    os.environ['SIH_BUDGET_POLICY'] = str(path)
    reset_cache()

    def _restore():
        if old is None:
            os.environ.pop('SIH_BUDGET_POLICY', None)
        else:
            os.environ['SIH_BUDGET_POLICY'] = old
        reset_cache()
    self.addCleanup(_restore)

class ManifestLaw(unittest.TestCase):
    """册面：裁定原话、0＝不设语义句、沿革注释随迁、数值一字未改。"""

    def test_manifest_records_ruling_verbatim(self):
        """册头原样记着用户裁定原话两句＋日期（语义不许走样）。"""
        text = REAL_MANIFEST.read_text(encoding='utf-8')
        self.assertIn(RULING_QUOTE_ZERO, text, '预算册缺用户裁定原话（0＝不设）')
        self.assertIn(RULING_QUOTE_UNIFY, text, '预算册缺用户裁定原话（归一）')
        self.assertIn(RULING_DATE, text, '预算册缺裁定日期')
        self.assertIn('未校准 v1', text, '预算册缺「未校准 v1」标注')
        self.assertIn('0＝不设', text, '预算册缺「0＝不设」的语义记述')

    def test_manifest_meta_declares_zero_semantics(self):
        """[meta] 声明 0＝不设，并写明执法面 scope（仅 tokens／calls 两档短路）。"""
        meta = load_budget_policy()['meta']
        self.assertIn('0＝', meta['zero_semantics'])
        self.assertIn('tokens', meta['zero_semantics'])
        self.assertIn('calls', meta['zero_semantics'])
        self.assertEqual(meta['ruling_date'], RULING_DATE)
        self.assertIn(RULING_QUOTE_ZERO, meta['ruling_quotes'])
        self.assertIn(RULING_QUOTE_UNIFY, meta['ruling_quotes'])

    def test_manifest_lists_out_of_scope(self):
        """「非本册辖域」留置点名四项在册（候裁定再动）。"""
        text = REAL_MANIFEST.read_text(encoding='utf-8')
        for item in ('eye-policy.toml', 'context-kinds.toml', 'max_tokens', 'grant'):
            self.assertIn(item, text, f'册头没点名留置面：{item}')
        out = '、'.join(load_budget_policy()['meta']['out_of_scope'])
        for item in ('eye-policy.toml', 'context-kinds.toml', 'bank.toml', 'grant'):
            self.assertIn(item, out, f'[meta].out_of_scope 漏点名：{item}')

    def test_agent_matrix_equals_pre_migration_values(self):
        """六张能力面的预算＝现行册值（批㉚后 tokens 归 0；calls／context／
        external_* 照旧）——迁移前的旧值只作沿革留证（PRE_MIGRATION_BUDGETS）。"""
        policy = load_budget_policy()
        self.assertEqual(sorted(policy['agent']), sorted(B34_BUDGETS))
        for name, budget in B34_BUDGETS.items():
            self.assertEqual(agent_budget(name), budget, f'{name} 的预算与现行册不同')

    def test_scene_matrix_equals_pre_migration_values(self):
        """两个场景的预算＝现行册值（bench 内层双 0／chat 会话 calls 4・tokens 0）。"""
        self.assertEqual(bench_writer_budget(), B34_SCENES['bench.writer'])
        self.assertEqual(chat_session_budget(), B34_SCENES['chat.session'])

    def test_manifest_carries_migrated_provenance_comments(self):
        """沿革注释随迁：builder 的 live3 现场裁定与 preflight 的 B6 记在册里。"""
        text = REAL_MANIFEST.read_text(encoding='utf-8')
        self.assertIn('live3 现场裁定', text, 'builder 的沿革注释没随迁')
        self.assertIn('800000→1200000', text, 'builder 的沿革注释没随迁')
        self.assertIn('B6', text, 'preflight 的沿革注释没随迁')
        self.assertIn('300000', text, 'preflight 的沿革注释没随迁')

    def test_pointer_resolution(self):
        """指针回读：agent.<name> 与 scene.<组>.<名> 两种形都能读出同一值。"""
        self.assertEqual(resolve_budget_pointer('budget-policy:agent.builder'), B34_BUDGETS['builder'])
        self.assertEqual(resolve_budget_pointer('budget-policy:scene.chat.session'), B34_SCENES['chat.session'])

class PointerSites(unittest.TestCase):
    """原址：能力面件与 bench 册子只剩指针，数值住册。"""

    def _cap_rows(self, path: Path) -> dict[str, dict]:
        doc = tomllib.loads(path.read_text(encoding='utf-8'))
        rows = dict(doc.get('capability') or {})
        rows.update(dict(doc.get('agent') or {}))
        return rows

    def test_capabilities_budget_rows_are_pointers(self):
        """capabilities.toml：各能力面行改 budget_pointer，budget 行不再有数值。"""
        rows = self._cap_rows(REAL_CAPS)
        self.assertTrue(rows)
        for name, row in rows.items():
            self.assertNotIn('budget', row, f'{name} 的预算数值还留在原址')
            self.assertEqual(row.get('budget_pointer'), f'budget-policy:agent.{name}', f'{name} 的指针形不对')

    def test_alias_budget_rows_are_pointers(self):
        """agents.toml（兼容别名）同批同形：只剩指针。"""
        rows = self._cap_rows(REAL_ALIAS)
        self.assertTrue(rows)
        for name, row in rows.items():
            self.assertNotIn('budget', row, f'{name} 的预算数值还留在兼容别名件')
            self.assertEqual(row.get('budget_pointer'), f'budget-policy:agent.{name}', f'{name} 的指针形不对')

    def test_bank_run_row_is_pointer(self):
        """bank.toml [run]：内层写作预算改指针，数值不再留在册子。"""
        text = REAL_BANK.read_text(encoding='utf-8')
        self.assertNotIn('writer_budget_override', text, '旧形 writer_budget_override 还留在 bench 册子')
        doc = tomllib.loads(text)
        run = doc['run']
        self.assertEqual(run.get('writer_budget_pointer'), 'budget-policy:scene.bench.writer')

    def test_capability_loader_resolves_pointer(self):
        """装载面读册：能力面拿到的是册里的预算（与迁移前同值）。"""
        caps, _notice = load_capability_set(REAL_CAPS.parent)
        for name, budget in B34_BUDGETS.items():
            self.assertEqual(caps[name]['budget'], budget, f'{name} 读册后的预算与现行册不同')

    def test_pointer_and_inline_cannot_mix(self):
        """两种写法不许混用（失败关闭，不猜以哪个为准）。"""
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / 'caps.toml'
            path.write_text('[capability.writer]\ncharter = "夹具。"\nprovider = "p"\nmodel = "m"\ntools = ["read_file"]\nbudget = { calls = 1, tokens = 1, context_tokens = 1 }\nbudget_pointer = "budget-policy:agent.writer"\nmax_turns = 1\n', encoding='utf-8')
            with self.assertRaises(PolicyError):
                load_capability_set(path.parent)

class FailClosed(unittest.TestCase):
    """装载即验：册缺席／段缺席／代理段缺席／缺键／值非法＝拒载。"""

    def test_missing_manifest_rejected(self):
        """册缺席＝拒载点名。"""
        with self.assertRaises(BudgetPolicyError) as ctx:
            load_budget_policy(Path(tempfile.gettempdir()) / 'no-such-budget-policy.toml')
        self.assertIn('缺件', str(ctx.exception))

    def test_missing_meta_section_rejected(self):
        """[meta] 段缺席＝拒载点名。"""
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / 'budget-policy.toml'
            path.write_text(_manifest_text({'writer': {'calls': 1, 'tokens': 1, 'context_tokens': 1}}).split('[meta]', 1)[1].split('[[agent]]', 1)[0].join(['[[agent]]\nname = "writer"\nbudget = { calls = 1, tokens = 1, context_tokens = 1 }\n']), encoding='utf-8')
            with self.assertRaises(BudgetPolicyError) as ctx:
                load_budget_policy(path)
            self.assertIn('[meta]', str(ctx.exception))

    def test_missing_agent_section_rejected(self):
        """[[agent]] 段缺席＝拒载点名。"""
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / 'budget-policy.toml'
            path.write_text('[meta]\nruling_date = "2026-11-14"\nruling_quotes = ["x"]\ncalibration = "未校准 v1"\nzero_semantics = "0＝不设"\n', encoding='utf-8')
            with self.assertRaises(BudgetPolicyError) as ctx:
                load_budget_policy(path)
            self.assertIn('[[agent]]', str(ctx.exception))

    def test_missing_agent_segment_rejected(self):
        """代理段缺席＝拒载点名（指名字段级）。"""
        with self.assertRaises(BudgetPolicyError) as ctx:
            agent_budget('no-such-agent')
        self.assertIn('no-such-agent', str(ctx.exception))

    def test_missing_key_rejected(self):
        """缺键＝拒载点名（预算缺 calls／context_tokens）。"""
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / 'budget-policy.toml'
            path.write_text(_manifest_text({'writer': {'calls': 1}}), encoding='utf-8')
            with self.assertRaises(BudgetPolicyError) as ctx:
                load_budget_policy(path)
            self.assertIn('tokens', str(ctx.exception))

    def test_negative_value_rejected(self):
        """负数不是「不设」＝拒载点名。"""
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / 'budget-policy.toml'
            path.write_text(_manifest_text({'writer': {'calls': -1, 'tokens': 1, 'context_tokens': 1}}), encoding='utf-8')
            with self.assertRaises(BudgetPolicyError) as ctx:
                load_budget_policy(path)
            self.assertIn('负', str(ctx.exception))

    def test_non_integer_value_rejected(self):
        """非整数＝拒载点名（布尔也不是整数）。"""
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / 'budget-policy.toml'
            path.write_text(_manifest_text({'writer': {'calls': 'many', 'tokens': 1, 'context_tokens': 1}}), encoding='utf-8')
            with self.assertRaises(BudgetPolicyError):
                load_budget_policy(path)

    def test_non_table_budget_rejected(self):
        """预算不是表＝拒载点名。"""
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / 'budget-policy.toml'
            path.write_text('[meta]\nruling_date = "2026-11-14"\nruling_quotes = ["x"]\ncalibration = "未校准 v1"\nzero_semantics = "0＝不设"\n\n[[agent]]\nname = "writer"\nbudget = 7\n', encoding='utf-8')
            with self.assertRaises(BudgetPolicyError) as ctx:
                load_budget_policy(path)
            self.assertIn('表', str(ctx.exception))

    def test_bad_pointer_rejected(self):
        """指针形不合＝拒载点名。"""
        with self.assertRaises(BudgetPolicyError):
            resolve_budget_pointer('budget-policy:agent')
        with self.assertRaises(BudgetPolicyError):
            resolve_budget_pointer('other-policy:agent.writer')
        with self.assertRaises(BudgetPolicyError):
            resolve_budget_pointer('')

    def test_loader_is_memoized_but_refreshes_on_change(self):
        """装载结果记忆化（不每轮重读）；册子一改即换血（灰测面）。"""
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / 'budget-policy.toml'
            path.write_text(_manifest_text({'writer': {'calls': 1, 'tokens': 1, 'context_tokens': 1}}), encoding='utf-8')
            first = load_budget_policy(path)
            self.assertIs(first, load_budget_policy(path), '装载结果没记忆化')
            path.write_text(_manifest_text({'writer': {'calls': 2, 'tokens': 2, 'context_tokens': 2}}), encoding='utf-8')
            self.assertEqual(load_budget_policy(path)['agent']['writer']['calls'], 2, '册子改了没换血')

class MigrationParity(unittest.TestCase):
    """① 迁移是纯搬家：指针形与内联形产出同一条账本（同哈希）——AGT-06 零漂移。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        PROVIDERS.setdefault(_LoopSearch.name, _LoopSearch)

    def _arm(self, caps_text: str, manifest: Path | None=None) -> tuple[list[dict], Path]:
        """一臂＝一个独立 tmp 目录（相对名同款：repo／plan.toml／caps.toml／run）。

        两臂的目录名不同、相对名同款——账本规范化后逐字节可比（路径差异不算行为差异）。
        """
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        repo = _repo(tmp, 'repo')
        (tmp / 'plan.toml').write_text(PLAN, encoding='utf-8')
        (tmp / 'caps.toml').write_text(caps_text, encoding='utf-8')
        if manifest is not None:
            _use_manifest(self, manifest)
        engine = Engine(tmp / 'run', agents_path=tmp / 'caps.toml', plans_path=tmp / 'plan.toml', demo_src=repo, provider_override=_LoopSearch.name)
        with mock.patch('sihruntime.engine.time.time_ns', return_value=1700000000000000000):
            sid = engine.create(TASK_TEXT, plan_id='budget_zero', source=repo, ctx=False)
        return (engine.session(sid).ledger.events, tmp)

    @staticmethod
    def _death_turn(events: list[dict]) -> int | None:
        """AGT-06 判死发生在第几次模型调用之后（None＝没判死）。"""
        for idx, ev in enumerate(events):
            if ev['type'] == 'task.failed' and ev['payload'].get('rule') == 'AGT-06':
                return sum((1 for e in events[:idx + 1] if e['type'] == 'model.requested'))
        return None

    def test_pointer_form_matches_inline_form_byte_for_byte(self):
        """指针形（读册）与内联形（迁移前）同剧本同账——逐字节同一条哈希。"""
        inline, inline_tmp = self._arm(_caps_inline('{ calls = 40, tokens = 1200000, context_tokens = 12000 }'))
        manifest = self.tmp / 'manifest.toml'
        manifest.write_text(_manifest_text({'writer': {'calls': 40, 'tokens': 1200000, 'context_tokens': 12000}}), encoding='utf-8')
        pointed, pointed_tmp = self._arm(_caps_pointer('budget-policy:agent.writer'), manifest=manifest)
        self.assertEqual(len(inline), len(pointed))
        self.assertEqual(_digest(inline, inline_tmp), _digest(pointed, pointed_tmp), '迁移不是纯搬家：指针形与内联形账本不同')

    def test_ledger_matches_pre_change_baseline(self):
        """内联臂（迁移前形＋迁移前的值）账本与**改动前**抓的基线逐字节同。"""
        events, tmp = self._arm(_caps_inline('{ calls = 40, tokens = 1200000, context_tokens = 12000 }'))
        self.assertEqual(len(events), BASELINE_EVENTS)
        self.assertEqual(_digest(events, tmp), BASELINE_DIGEST)
        spent = sum((int(ev['payload'].get('input_tokens', 0)) for ev in events if ev['type'] == 'model.requested'))
        self.assertEqual(spent, BASELINE_IN_TOKENS)

    def test_agt06_death_timing_zero_drift(self):
        """AGT-06 判死时机零漂移：小档判死的轮次，迁移前后逐次同。"""
        small = '{ calls = 40, tokens = 8000, context_tokens = 12000 }'
        inline, inline_tmp = self._arm(_caps_inline(small))
        manifest = self.tmp / 'manifest-dead.toml'
        manifest.write_text(_manifest_text({'writer': {'calls': 40, 'tokens': 8000, 'context_tokens': 12000}}), encoding='utf-8')
        pointed, pointed_tmp = self._arm(_caps_pointer('budget-policy:agent.writer'), manifest=manifest)
        self.assertIsNotNone(self._death_turn(inline), '小档该判死')
        self.assertEqual(self._death_turn(inline), self._death_turn(pointed), 'AGT-06 判死时机漂移了')
        self.assertEqual(_digest(inline, inline_tmp), _digest(pointed, pointed_tmp), '判死档的账本也该逐字节同')

class GreyTest(unittest.TestCase):
    """② 判据住册不走码：改册里的 tokens 数值，判死时机随变。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        PROVIDERS.setdefault(_LoopSearch.name, _LoopSearch)

    def _session(self, manifest: Path, name: str='builder', tag: str='g') -> list[dict]:
        repo = _repo(self.tmp, tag)
        (self.tmp / f'plan-{tag}.toml').write_text(PLAN.replace('implementer', name), encoding='utf-8')
        (self.tmp / f'caps-{tag}.toml').write_text(_caps_two('budget-policy:agent.writer', f'budget-policy:agent.{name}'), encoding='utf-8')
        _use_manifest(self, manifest)
        engine = Engine(self.tmp / f'run-{tag}', agents_path=self.tmp / f'caps-{tag}.toml', plans_path=self.tmp / f'plan-{tag}.toml', demo_src=repo, provider_override=_LoopSearch.name)
        sid = engine.create('预算册灰测：调查一下', plan_id='budget_zero', source=repo, ctx=False)
        return engine.session(sid).ledger.events

    @staticmethod
    def _death_turn(events: list[dict]) -> int | None:
        """AGT-06 判死发生在第几次模型调用之后（None＝没判死）。"""
        for idx, ev in enumerate(events):
            if ev['type'] == 'task.failed' and ev['payload'].get('rule') == 'AGT-06':
                return sum((1 for e in events[:idx + 1] if e['type'] == 'model.requested'))
        return None

    def test_death_timing_follows_manifest(self):
        """改册 builder tokens → 判死时机随变（册内大档不判死、小档早判死）。"""
        loose = self.tmp / 'loose.toml'
        loose.write_text(_manifest_text({'writer': {'calls': 80, 'tokens': 1200000, 'context_tokens': 12000}, 'builder': {'calls': 80, 'tokens': 1200000, 'context_tokens': 12000}}), encoding='utf-8')
        tight = self.tmp / 'tight.toml'
        tight.write_text(_manifest_text({'writer': {'calls': 80, 'tokens': 1200000, 'context_tokens': 12000}, 'builder': {'calls': 80, 'tokens': 5000, 'context_tokens': 12000}}), encoding='utf-8')
        loose_death = self._death_turn(self._session(loose, tag='loose'))
        tight_death = self._death_turn(self._session(tight, tag='tight'))
        self.assertIsNone(loose_death, '大档不该判死')
        self.assertIsNotNone(tight_death, '小档该判死（判据没住册？）')
        self.assertLess(tight_death, 35, '小档判死太晚')

    def test_real_manifest_value_drives_engine(self):
        """现册 builder 值（120 万）经装配面生效——判死时机随现册走。"""
        events = self._session(REAL_MANIFEST, tag='real')
        self.assertIsNone(self._death_turn(events), '现册 builder 档不该在 35 轮内判死')
MINI_SCHEMA = '[bank]\nid = "probe-bank"\nruling = "bench-law"\n\n[schema]\ncategories = ["bugfix_nodes", "bugfix", "gui_web", "recreate"]\nenv_forms = ["local-venv", "remote-docker"]\ngates = ["nodes_pass", "command"]\nsource_fields = ["origin", "license", "fingerprint"]\ngate_params = { nodes_pass = ["fail_to_pass"], command = ["accept_cmds"] }\nenv_params = { local-venv = ["repo_url", "base_commit", "install_cmd"], remote-docker = ["host", "image"] }\ncategory_map = { bugfix_nodes = "bugfix_nodes", bugfix = "bugfix", gui_web = "gui_web", recreate = "task.recreate" }\n\n[run]\nmax_tokens = 1500000\nmax_rounds = 60\nscorecard_fields = ["question", "round", "tokens", "tokens_in", "tokens_out", "verdict", "source", "wall_seconds", "session_id", "diff", "reason", "abort_kind", "ts"]\nabort_kinds = ["crash", "guardrail", "copy_pollution"]\nskip_terminals = []\nverdicts = ["pass", "fail", "aborted", "rejected", "pending", "awaiting_input"]\nwriter_budget_pointer = "budget-policy:scene.bench.writer"\n\n[terminals]\nstates = { pending = "pending", awaiting_input = "pending_input" }\n'
MINI_QUESTION = '[question]\nid = "probe/mini"\nsource = { origin = "self:probe", license = "MIT", fingerprint = "sha256:deadbeef" }\ncategory = "bugfix_nodes"\nenabled = true\n\n[question.judge]\ngate = "nodes_pass"\nfail_to_pass = ["test_calc.py::TestAdd::test_add"]\n\n[question.env]\nform = "local-venv"\nrepo_url = "file:///probe/mini"\nbase_commit = "0000000000000000000000000000000000000000"\ninstall_cmd = "true"\n\n[task]\ntext = "calc.add 应做加法，现在做的是减法；请修好它，让 test_calc.py 里的用例通过。"\n\n[material]\ngold_dir = "{gold_dir}"\n'
CALC_BUG = 'def add(a, b):\n    return a - b   # BUG：这里应该是加法\n'
TEST_CALC = "import unittest\n\nfrom calc import add\n\n\nclass TestAdd(unittest.TestCase):\n    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n\n\nif __name__ == '__main__':\n    unittest.main()\n"

def _write_mini_bank(root: Path) -> Path:
    """探针题库（册子＋题目册＋金标面）——[run] 段带 writer_budget_pointer。"""
    book_dir = root / 'questions'
    book_dir.mkdir(parents=True, exist_ok=True)
    gold_dir = root / 'gold' / 'mini'
    gold_dir.mkdir(parents=True, exist_ok=True)
    (gold_dir / 'calc.py').write_text('def add(a, b):\n    return a + b\n', encoding='utf-8')
    (book_dir / 'mini.toml').write_text(MINI_QUESTION.replace('{gold_dir}', str(gold_dir)), encoding='utf-8')
    path = root / 'bank.toml'
    path.write_text(MINI_SCHEMA + '\n[[question]]\nid = "probe/mini"\nbook = "questions/mini.toml"\n', encoding='utf-8')
    return path

def _make_range(bench_root: Path, qid: str) -> Path:
    """迷你靶场（真 git 仓：会话要 clone 它）。"""
    repo = bench_root / 'ranges' / runnermod.slug(qid) / 'repo'
    repo.mkdir(parents=True, exist_ok=True)
    (repo / 'calc.py').write_text(CALC_BUG, encoding='utf-8')
    (repo / 'test_calc.py').write_text(TEST_CALC, encoding='utf-8')
    subprocess.run(['git', 'init', '-q'], cwd=str(repo), check=True)
    subprocess.run(['git', 'add', '-A'], cwd=str(repo), check=True)
    subprocess.run(['git', '-c', 'user.name=bench', '-c', 'user.email=bench@localhost', 'commit', '-qm', 'probe'], cwd=str(repo), check=True)
    return repo

class _SpyEngine:
    """引擎间谍：真跑档构造引擎时留个把柄（查内层预算到底注没注）。"""
    instances: list = []

    def __new__(cls, *args, **kwargs):
        eng = Engine(*args, **kwargs)
        cls.instances.append(eng)
        return eng

class BenchScene(unittest.TestCase):
    """③ runner 读册：内层写作预算仍 0（账上无 AGT-06），外层护栏仍执法。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='budget-manifest-bench-'))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.bench_root = self.tmp / 'bench'
        self.bench_root.mkdir(parents=True, exist_ok=True)
        old = os.environ.get('SIH_BENCH_ROOT')
        os.environ['SIH_BENCH_ROOT'] = str(self.bench_root)

        def _restore():
            if old is None:
                os.environ.pop('SIH_BENCH_ROOT', None)
            else:
                os.environ['SIH_BENCH_ROOT'] = old
        self.addCleanup(_restore)
        self.bank_path = _write_mini_bank(self.tmp)
        self.bank = bankmod.load_bank(self.bank_path)
        self.qid = 'probe/mini'
        self.repo = _make_range(self.bench_root, self.qid)

    def _run(self, **kwargs) -> dict:
        _SpyEngine.instances = []
        with mock.patch.object(runnermod, 'Engine', _SpyEngine):
            return runnermod.run_real(self.bank, self.qid, provider='scripted-writer', **kwargs)

    def test_runner_reads_budget_manifest(self):
        """runner 读册：内层写作预算＝册 [scene.bench.writer]（calls/tokens 双 0）。"""
        override = runnermod.writer_budget_override(self.bank)
        self.assertEqual(override, PRE_MIGRATION_SCENES['bench.writer'])
        # B-077：真题库走**缺省装载**（册＝bank_assets 键、题面数据根＝bench_data 键）——
        # 传路径会把数据根切成册子所在目录，题面件（datasets/bench/questions/…）取不到
        real = bankmod.load_bank()
        self.assertEqual(runnermod.writer_budget_override(real), PRE_MIGRATION_SCENES['bench.writer'])

    def test_inner_writer_budget_is_zero_in_bench_run(self):
        """真跑档：写作工牌的 budget.tokens／budget.calls 被掐成 0（全局件不动）。"""
        self._run()
        self.assertTrue(_SpyEngine.instances, '没抓到引擎实例')
        eng = _SpyEngine.instances[-1]
        self.assertEqual(eng.agents['writer']['budget']['tokens'], 0)
        self.assertEqual(eng.agents['builder']['budget']['tokens'], 0)
        self.assertEqual(eng.agents['writer']['budget']['calls'], 0)
        self.assertEqual(eng.agents['builder']['budget']['calls'], 0)
        self.assertEqual(eng.agents['verifier']['budget']['calls'], 0)
        self.assertEqual(eng.agents['verifier']['budget']['tokens'], 0)

    def test_bench_session_has_no_agt06(self):
        """真跑档会话账上无 AGT-06（内层不设预算）。"""
        out = self._run()
        ledger = Path(out['session_dir']) / 'ledger.ndjson'
        text = ledger.read_text(encoding='utf-8')
        self.assertNotIn('AGT-06', text, '内层预算仍把 bench 会话判死了')
        self.assertGreater(out['tokens'], 0, out)

    def test_outer_guardrail_still_enforces(self):
        """外层护栏独扛收口：token 越线即中止（内层不设，外层照拒）。"""
        out = self._run(max_tokens=1)
        self.assertEqual(out['status'], 'aborted', out)
        self.assertIn('护栏越线', out['reason'], out)
        self.assertIn('token', out['reason'], out)

    def test_override_only_touches_bench_scope(self):
        """内层退役：全局能力面件的 **calls 档** 批㉞后亦归 0＝不设。

        批㉚后全局 tokens 档归零；批㉞（2026-11-25 用户裁定「内层过程限制全撤」）
        后全局 calls 档也归零——两档皆不设，bench 档的 0 化已与全局同值。
        """
        caps, _notice = load_capability_set(REAL_CAPS.parent)
        self.assertEqual(caps['builder']['budget']['tokens'], 0)
        self.assertEqual(caps['builder']['budget']['calls'], 0)
        engine = Engine(self.tmp / 'plain')
        self.assertEqual(engine.agents['builder']['budget']['tokens'], 0)
        self.assertEqual(engine.agents['builder']['budget']['calls'], 0)
        self.assertEqual(engine.agents['writer']['budget']['tokens'], 0)
        self.assertEqual(engine.agents['writer']['budget']['calls'], 0)
BIG_NUMBER = re.compile('\\d{3,}')
NOISE = re.compile('noqa:\\s*\\w+|\\bE\\d{3}\\b|\\d{4}-\\d{2}-\\d{2}')

class ZeroResidue(unittest.TestCase):
    """⑥ 数值只在册：消费面与原址不许留预算数值字面量。"""

    def test_capabilities_and_alias_have_no_budget_numbers(self):
        """能力面件（两份）里不许再出现 budget 数值行。"""
        for path in (REAL_CAPS, REAL_ALIAS):
            text = path.read_text(encoding='utf-8')
            self.assertNotRegex(text, '(?m)^\\s*budget\\s*=', f'{path.name} 还留着 budget 数值行')

    def test_bank_has_no_writer_budget_number(self):
        """bench 册子不许留内层写作预算数值。"""
        text = REAL_BANK.read_text(encoding='utf-8')
        self.assertNotRegex(text, '(?m)^\\s*writer_budget_override\\s*=\\s*\\d', 'bench 册子还留着内层写作预算数值')

    def test_consumption_surfaces_have_no_budget_literals(self):
        """消费面（engine 装配／runner）无预算数值字面量。"""
        surfaces = {'engine 装配面': _wake.path('runtime_sihruntime') / 'policy.py', 'engine 运行时': _wake.path('runtime_sihruntime') / 'engine.py', 'bench runner': _wake.path('runtime_bench') / 'runner.py'}
        for label, path in surfaces.items():
            for num, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
                if 'budget' not in line.lower():
                    continue
                self.assertIsNone(BIG_NUMBER.search(NOISE.sub(' ', line)), f'{label} {path.name}:{num} 还有预算数值字面量：{line.strip()}')

    def test_chat_worker_default_has_no_budget_literal(self):
        """chat_worker 缺省构造无预算数值字面量（数值住册）。"""
        text = _wake.path('file_py_chat_worker_py').read_text(encoding='utf-8')
        self.assertNotIn('budget_calls: int = 4', text)
        self.assertNotIn('budget_tokens: int = 8000', text)
        block = text[text.index('class SessionBudget:'):]
        block = block[:block.index('\nclass ')] if '\nclass ' in block else block
        sig = [ln for ln in block.splitlines() if 'def __init__' in ln]
        self.assertTrue(sig, '找不到 SessionBudget.__init__')
        self.assertIsNone(BIG_NUMBER.search(sig[0]), f'缺省构造还带数值字面量：{sig[0].strip()}')

    def test_chat_worker_reads_manifest(self):
        """chat_worker 的缺省构造确实读册（不是换了别的默认值）。"""
        text = _wake.path('file_py_chat_worker_py').read_text(encoding='utf-8')
        self.assertIn('budget_policy', text, 'chat_worker 没接预算册读册面')

def _core_text(path: Path) -> str:
    text = path.read_text(encoding='utf-8')
    return text[text.index('# ==== CORE-BEGIN ===='):text.index('# ==== CORE-END ====')]

def _load_py_face():
    """按路径加载 py 侧副本（测试面跨面装载；代码面不跨面 import）。"""
    # B-077：py 面（chat 设备 src）现位按登记键取——老位 py/ 已搬
    path = _wake.path('file_py_chat_worker_py').parent / 'budget_policy.py'
    spec = importlib.util.spec_from_file_location('py_budget_policy_face', path)
    module = importlib.util.module_from_spec(spec)
    sys.modules['py_budget_policy_face'] = module
    spec.loader.exec_module(module)
    return module

class TwoFaceParity(unittest.TestCase):
    """⑦ 两面同式：核心段逐字节同、读同一册出同一值、零跨面 import。"""

    def test_core_sections_are_byte_identical(self):
        """两面核心段逐字节相同（改一面必须同批改另一面）。"""
        a = _core_text(_wake.path('file_py_chat_worker_py').parent / 'budget_policy.py')
        b = _core_text(_wake.path('runtime_sihruntime') / 'budget_policy.py')
        self.assertEqual(a, b, '两面核心段不同式了')

    def test_no_cross_face_import(self):
        """代码面零跨面 import。"""
        rt_src = (_wake.path('runtime_sihruntime') / 'budget_policy.py').read_text(encoding='utf-8')
        py_src = (_wake.path('file_py_chat_worker_py').parent / 'budget_policy.py').read_text(encoding='utf-8')
        for bad in ('import sihruntime', 'from sihruntime', 'runtime.'):
            self.assertNotIn(bad, rt_src, f'runtime 面不该出现 {bad!r}')
        for bad in ('import sihruntime', 'from sihruntime'):
            self.assertNotIn(bad, py_src, f'py 面不该出现 {bad!r}')

    def test_same_values_on_both_faces(self):
        """两面读同一册出同一值（代理段／场景段／指针）。"""
        py_face = _load_py_face()
        for name, budget in B34_BUDGETS.items():
            self.assertEqual(py_face.agent_budget(name), budget)
            self.assertEqual(py_face.agent_budget(name), agent_budget(name))
        self.assertEqual(py_face.chat_session_budget(), chat_session_budget())
        self.assertEqual(py_face.bench_writer_budget(), bench_writer_budget())
        self.assertEqual(py_face.resolve_budget_pointer('budget-policy:agent.builder'), resolve_budget_pointer('budget-policy:agent.builder'))

    def test_same_refusal_on_both_faces(self):
        """两面同拒：坏册／坏指针都在两面拒载（fail-closed 方向一致）。"""
        py_face = _load_py_face()
        with self.assertRaises(BudgetPolicyError):
            agent_budget('no-such-agent')
        with self.assertRaises(py_face.BudgetPolicyError):
            py_face.agent_budget('no-such-agent')
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

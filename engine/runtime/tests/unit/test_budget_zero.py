"""预算零值批（2026-11-14，用户裁定：预算不可越的数值可以改成 0，就是不设预算）。

一 语义立法：工牌 budget 任一档数值 **0＝该档不设**（AGT-06 对该档不执法）；
    正值行为逐字节不变。判据落能力面工牌（`runtime/agents/capabilities.toml`
    头部注释＋`runtime/agents/agents.toml` 兼容别名同批同记），加载器放行 0。
二 执法面：网关两处短路——token 档（`model_call`）与 calls 档（`invoke`）：
    档值为 0 → 该档不执法；档值为正 → 判定式逐字节不变。
三 bench 面：册子 `[run]` 现读内层写作预算指针——真跑档的内层写作预算
    现读法源册 core/law/budget-policy.toml 的 [scene.bench.writer]（calls 0／tokens 0
    ＝不设），外层护栏（`max_tokens`／`max_rounds`）独扛收口；全局数据件
    （chat/live 装配面）一字不动。

五考题（照施工图）：
  ① tokens=0：scripted 会话 writer 跑 30+ 轮（每轮 input 估算 1 万）全程无
     AGT-06 拒；负例：同剧本在正档（30 万）下照旧判死。
  ② calls=0：同理调用次数不拒；负例：正档（3 次）照旧第 4 次判死。
  ③ 正值行为逐字节不变：tokens=1200000 的会话账本对照基线（同剧本同账，
     规范化后逐字节同一条哈希）。
  ④ bench 场景实跑：`run_real` 会话里 writer budget.tokens=0 生效（账上无
     AGT-06）且外层护栏仍执法（造超 max_tokens 的夹具断言外层仍拒）。
  ⑤ override 只影响 bench：chat/live 装配的 builder 预算仍 120 万（全局
     数据件未动）。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

（零真模型调用——全用夹具 provider／剧本演员。）
"""
from __future__ import annotations
import desk_wake as _wake
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
import _control_env
from sihruntime.artifacts import Artifacts
from sihruntime.engine import DEFAULT_CAPABILITIES, Engine
from sihruntime.tools import Tools, Reject
from sihruntime.ledger import Ledger
from sihruntime.policy import PolicyError, load_agents, load_capability_set
from sihruntime.providers import PROVIDERS
from bench import bank as bankmod
from bench import runner as runnermod
REPO = _wake.project_dir(Path(__file__))
RUNTIME = _wake.path('engine_runtime')
REAL_BANK = _wake.path_join('bank_assets', 'bank.toml')
REAL_CAPS = DEFAULT_CAPABILITIES
REAL_ALIAS = _wake.path_join('runtime_config', 'agents.toml')
RULING_QUOTE = '预算不可越的数值可以改成 0，就是不设预算'
RULING_DATE = '2026-11-14'
BASELINE_DIGEST = '9839c449033a26d03b1256bf11c1fbec2af2095e10b98490a9bad562d7501ca4'
# 重钉史：1a819e31c6753821fb4e827bcb1bbbf8fb632f330b752278e6154dee4ecf1719（原基线）
# → a6860a4c…（R43-W30 检索返回面变更，2026-12-15；事件数仍 179，只 hash 重钉）
# → 9839c449…（R43-W31 合并后 tools._summary 新增摘要键，2026-12-15；事件数仍 179）
BASELINE_EVENTS = 179
BASELINE_IN_TOKENS = 35580
# 重钉史：25465（原基线）→ 35580（R43-W30 结果体变大，上下文估算读数随之升；预算判定未变）
# → 35580（R43-W31 合并后摘要键不影响上下文估算读数，tokens 未变）

def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(['git', *args], cwd=str(cwd), capture_output=True, text=True, check=True)
    return proc.stdout.strip()

def _repo(tmp: Path) -> Path:
    """夹具靶仓：提交日期钉死（起点 commit 逐次可比）。"""
    repo = tmp / 'repo'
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

def _caps(budget: str, max_turns: int=35) -> str:
    """夹具能力面件：一张写手工牌（预算行现给，语义待验）。"""
    return f'[capability.writer]\ncharter = "夹具写手。"\nprovider = "budget-zero-loop"\nmodel = "demo"\ntools = ["read_file", "search"]\nbudget = {budget}\nmax_turns = {max_turns}\n'
PLAN = '[plan.budget_zero]\ndescription = "预算零值夹具：单步调查"\nprofile = "long_horizon_bugfix"\n\n[[plan.budget_zero.step]]\nid = "investigate"\ncapability = "implementer"\nneeds = []\n'

class _LoopSearch:
    """剧本演员：每轮重复同一个搜索、从不提补丁——用来数轮数。"""
    name = 'budget-zero-loop'

    def complete(self, request: dict) -> dict:
        return {'action': 'tool', 'tool': 'search', 'args': {'pattern': 'add', 'glob': '*.py'}, 'unc': 0.0}

class _Echo:
    """零输出的模型替身（输出 token 记 0——只让输入档说话）。"""

    def complete(self, request: dict) -> dict:
        return {'action': 'final', 'text': '好', 'usage': {'tokens': 0}, 'unc': 0.0}

class _Payer:
    """实付型模型替身（每轮账面实付 usage 恒 paid token——实付制的演员）。"""

    def __init__(self, paid: int):
        self.paid = int(paid)

    def complete(self, request: dict) -> dict:
        return {'action': 'final', 'text': '好', 'unc': 0.0, 'usage': {'tokens': self.paid}}

def _normalize_epoch(value) -> str:
    """纪元名 → 规整形（剥哈希段，留纪元型）。

    `exec@2:<16位十六进制>` ⇒ `exec@2:<HASH>`。哈希段＝铭牌表指纹＝**派生量**
    （新增任何工具都会变它，行为不变）；纪元**型**（`exec@2:`／`exec@0:`／
    `exec@ctl:*`）**照原样留在比对面**——型变了照样红。
    """
    text = str(value or '')
    if re.fullmatch('exec@2:[0-9a-f]{16}', text):
        return 'exec@2:<HASH>'
    return text

def _normalize(events: list[dict], tmp: Path) -> list[dict]:
    """账本规范化：只剥代码版本钉（`runtime_commit`）、临时目录路径与**纪元名
    的哈希段**。

    会话 id／分支／起点 commit 都钉死（固定时钟＋固定提交日期），留在比对面里。
    临时目录剥双形（str(tmp) 与 resolve()）——macOS /var→/private/var 符号链接
    会让只剥未解析形的摘要带 /private<TMP> 前缀（跨平台必红，siinfer 部署批
    2026-11-16 与 test_budget_manifest 同修）。

    **P0-1 审批认证键（2026-12-01）**：`session.opened` 多两个键——
    `approval_auth`（认证方案版本，常量）与 `approval_nonce`（**每会话随机**）。
    随机量不能进摘要（否则每跑一次摘要就变＝红得没道理），故比对面只剥
    `approval_nonce`；`approval_auth` 留在比对面里（常量，摘要因此显式钉住
    本次形状变更，摘要随比对面变更**重钉**，留痕见 BASELINE_DIGEST 行注）。

    **纪元名规整（批81，2026-11-30）**：纪元名 `exec@2:<铭牌表哈希>` 里的**哈希段
    是派生量**——它只是「铭牌表长什么样」的指纹，**新增任何工具都会变它**（批81
    加两支探针笔即如此）。它**不是行为**：记账行为、预算判定、事件序列一概不受
    影响（批81 机械证明：HEAD 树与本批树同场景跑，归一化后 179 事件逐条同形，
    唯一差异＝那两处纪元名）。故比对面只剥哈希段，**纪元型 `exec@2:` 仍被钉住**
    （型变了照样红——那才是行为漂移）。

    **R43-W30 检索返回面（2026-12-15）**：`search` 返回体补 `total`／`truncated`／
    `form`／`fallback`／每条命中 `sha16`，`count` 改回「本次返回条数」
    （RET-01／RET-02）。同剧本账本随之变形的只有 `tool.returned` 的 search 摘要
    与结果体哈希；另因结果体变大，本轮输入的估算读数据由 25465 升到 35580
    （估算按上下文文本算，属派生量，不是预算判定变了）。照前例**只重钉比对面**
    （哈希 `1a819e31…` → `a6860a4c…`；输入读数 25465 → 35580），断言一条不删、
    一条不放宽。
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

class SemanticLaw(unittest.TestCase):
    """判据住数据件：能力面工牌记着裁定原话，0 档能装、负档拒载。"""

    def test_capability_plate_records_ruling_verbatim(self):
        """工牌头部记着用户裁定原话＋日期（语义注释不许走样）。"""
        text = REAL_CAPS.read_text(encoding='utf-8')
        self.assertIn(RULING_QUOTE, text, '能力面工牌缺用户裁定原话')
        self.assertIn(RULING_DATE, text, '能力面工牌缺裁定日期')
        self.assertIn('0＝不设', text, '能力面工牌缺「0＝不设」的语义记述')

    def test_alias_plate_records_same_ruling(self):
        """兼容别名 agents.toml 同批同记（两处不许漂）。"""
        text = REAL_ALIAS.read_text(encoding='utf-8')
        self.assertIn(RULING_QUOTE, text, '兼容别名件缺用户裁定原话')
        self.assertIn(RULING_DATE, text, '兼容别名件缺裁定日期')

    def _load(self, budget: str):
        path = Path(tempfile.mkdtemp()) / 'agents.toml'
        self.addCleanup(shutil.rmtree, path.parent, ignore_errors=True)
        path.write_text(f'[capability.writer]\ncharter = "夹具。"\nprovider = "scripted-writer"\nmodel = "demo"\ntools = ["read_file"]\nbudget = {budget}\nmax_turns = 10\n', encoding='utf-8')
        return load_agents(path)

    def test_loader_accepts_zero_budget(self):
        """0 档能装（这才是裁定落地——不然人改数据件就被拒载）。"""
        caps = self._load('{ calls = 0, tokens = 0, context_tokens = 12000 }')
        self.assertEqual(caps['writer']['budget']['calls'], 0)
        self.assertEqual(caps['writer']['budget']['tokens'], 0)

    def test_loader_rejects_negative_budget(self):
        """负数不是「不设」——负档一律拒载（fail-closed）。"""
        with self.assertRaises(PolicyError):
            self._load('{ calls = -1, tokens = 0, context_tokens = 12000 }')
        with self.assertRaises(PolicyError):
            self._load('{ calls = 0, tokens = -5, context_tokens = 12000 }')

    def test_context_tokens_still_must_be_positive(self):
        """单轮上下文上限不是本批裁定对象——照旧要正数。"""
        with self.assertRaises(PolicyError):
            self._load('{ calls = 1, tokens = 1, context_tokens = 0 }')

class TokenZero(unittest.TestCase):
    """① tokens=0：每轮 input 估算 1 万、跑 30+ 轮，全程无 AGT-06 拒。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def _gateway(self, tokens: int) -> Tools:
        work = self.tmp / 'work'
        work.mkdir(parents=True, exist_ok=True)
        agents = {'writer': {'tools': ['search'], 'budget': {'calls': 30, 'tokens': tokens}}}
        return Tools(Ledger(self.tmp / 'ledger.ndjson'), Artifacts(self.tmp / 'artifacts'), agents, work)

    def test_zero_token_budget_never_rejects(self):
        """0 档：35 轮 × 每轮 1 万 input（合计 35 万 > 写手正档 30 万）全程不拒。"""
        gw = self._gateway(0)
        for turn in range(35):
            gw.model_call('writer', turn, _Echo(), {'agent': 'writer'}, ctx={'tokens': 10000})
        requests = [ev for ev in gw.ledger.events if ev['type'] == 'model.requested']
        self.assertEqual(len(requests), 35)
        self.assertEqual(gw._spent_tokens('writer'), 0)
        estimated = sum((int(ev['payload'].get('input_tokens', 0)) for ev in requests))
        self.assertEqual(estimated, 350000)
        self.assertFalse([ev for ev in gw.ledger.events if ev['type'] == 'denied'], gw.ledger.events)

    def test_positive_budget_still_kills(self):
        """负例（闸可杀）：正档 30 万下实付越线照旧 AGT-06 判死。

        预算口径批（实付制，2026-11-15）补刀：原夹具 Echo 实付恒 0——实付制下
        永不越线，改用实付型演员（每轮实付 1 万）证闸没拆；判死轮次如实＝实付
        越线后的第一次调用（31 轮实付 31 万 > 30 万线，第 32 次尝试拒）。
        """
        gw = self._gateway(300000)
        with self.assertRaises(Reject) as ctx:
            for turn in range(35):
                gw.model_call('writer', turn, _Payer(10000), {'agent': 'writer'}, ctx={'tokens': 10000})
        self.assertEqual(ctx.exception.rule, 'AGT-06')
        self.assertIn('token', ctx.exception.detail)
        requested = [ev for ev in gw.ledger.events if ev['type'] == 'model.requested']
        self.assertEqual(len(requested), 31)

    def test_scripted_session_with_zero_token_budget(self):
        """scripted 会话：writer 跑 35 轮（每轮 input 估算入账），全程无 AGT-06。"""
        PROVIDERS.setdefault(_LoopSearch.name, _LoopSearch)
        repo = _repo(self.tmp)
        (self.tmp / 'plan.toml').write_text(PLAN, encoding='utf-8')
        (self.tmp / 'caps.toml').write_text(_caps('{ calls = 40, tokens = 0, context_tokens = 12000 }'), encoding='utf-8')
        engine = Engine(self.tmp / 'run', agents_path=self.tmp / 'caps.toml', plans_path=self.tmp / 'plan.toml', demo_src=repo, provider_override=_LoopSearch.name)
        sid = engine.create('预算零值夹具：调查一下', plan_id='budget_zero', source=repo, ctx=False)
        ledger = engine.session(sid).ledger
        requests = [ev for ev in ledger.events if ev['type'] == 'model.requested']
        self.assertEqual(len(requests), 35, '写手没跑满 35 轮')
        failed = [ev for ev in ledger.events if ev['type'] == 'task.failed']
        self.assertTrue(failed, '轮数用尽应当按 AGT-07 收口')
        self.assertTrue(all((ev['payload'].get('rule') != 'AGT-06' for ev in failed)), failed)

class CallsZero(unittest.TestCase):
    """② calls=0：调用次数不拒（30+ 次照走）。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def _gateway(self, calls: int) -> Tools:
        work = self.tmp / 'work'
        work.mkdir(parents=True, exist_ok=True)
        agents = {'writer': {'tools': ['search'], 'budget': {'calls': calls, 'tokens': 300000}}}
        return Tools(Ledger(self.tmp / 'ledger.ndjson'), Artifacts(self.tmp / 'artifacts'), agents, work)

    def test_zero_call_budget_never_rejects(self):
        """0 档：35 次工具调用全程不拒。"""
        gw = self._gateway(0)
        for turn in range(35):
            gw.invoke('writer', 'search', {'pattern': 'add'}, turn=turn, step='investigate')
        invoked = [ev for ev in gw.ledger.events if ev['type'] == 'tool.invoked']
        self.assertEqual(len(invoked), 35)
        self.assertFalse([ev for ev in gw.ledger.events if ev['type'] == 'denied'], gw.ledger.events)

    def test_positive_call_budget_still_kills(self):
        """负例（闸可杀）：正档 3 次 → 第 4 次照旧 AGT-06 判死。"""
        gw = self._gateway(3)
        for turn in range(3):
            gw.invoke('writer', 'search', {'pattern': 'add'}, turn=turn, step='investigate')
        with self.assertRaises(Reject) as ctx:
            gw.invoke('writer', 'search', {'pattern': 'add'}, turn=3, step='investigate')
        self.assertEqual(ctx.exception.rule, 'AGT-06')
        self.assertIn('调用次数', ctx.exception.detail)

    def test_scripted_session_with_zero_call_budget(self):
        """scripted 会话：writer 跑 35 轮（每轮一次工具调用），全程无 AGT-06。"""
        PROVIDERS.setdefault(_LoopSearch.name, _LoopSearch)
        repo = _repo(self.tmp)
        (self.tmp / 'plan.toml').write_text(PLAN, encoding='utf-8')
        (self.tmp / 'caps.toml').write_text(_caps('{ calls = 0, tokens = 300000, context_tokens = 12000 }'), encoding='utf-8')
        engine = Engine(self.tmp / 'run', agents_path=self.tmp / 'caps.toml', plans_path=self.tmp / 'plan.toml', demo_src=repo, provider_override=_LoopSearch.name)
        sid = engine.create('预算零值夹具：调查一下', plan_id='budget_zero', source=repo, ctx=False)
        ledger = engine.session(sid).ledger
        invoked = [ev for ev in ledger.events if ev['type'] == 'tool.invoked']
        self.assertEqual(len(invoked), 35, '写手没跑满 35 轮')
        failed = [ev for ev in ledger.events if ev['type'] == 'task.failed']
        self.assertTrue(all((ev['payload'].get('rule') != 'AGT-06' for ev in failed)), failed)

class PositiveUnchanged(unittest.TestCase):
    """③ tokens=1200000 的会话账本对照基线：同剧本同账（逐字节同一条哈希）。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        PROVIDERS.setdefault(_LoopSearch.name, _LoopSearch)

    def _session(self) -> list[dict]:
        repo = _repo(self.tmp)
        (self.tmp / 'plan.toml').write_text(PLAN, encoding='utf-8')
        (self.tmp / 'caps.toml').write_text(_caps('{ calls = 40, tokens = 1200000, context_tokens = 12000 }'), encoding='utf-8')
        engine = Engine(self.tmp / 'run', agents_path=self.tmp / 'caps.toml', plans_path=self.tmp / 'plan.toml', demo_src=repo, provider_override=_LoopSearch.name)
        with mock.patch('sihruntime.engine.time.time_ns', return_value=1700000000000000000):
            sid = engine.create('预算零值夹具：调查一下', plan_id='budget_zero', source=repo, ctx=False)
        return engine.session(sid).ledger.events

    def test_ledger_matches_pre_change_baseline(self):
        """改完再跑，账本规范化后的哈希必须与**改动前**抓的基线一模一样。"""
        events = self._session()
        self.assertEqual(len(events), BASELINE_EVENTS)
        self.assertEqual(_digest(events, self.tmp), BASELINE_DIGEST)
        spent = sum((int(ev['payload'].get('input_tokens', 0)) for ev in events if ev['type'] == 'model.requested'))
        self.assertEqual(spent, BASELINE_IN_TOKENS)
MINI_SCHEMA = '[bank]\nid = "probe-bank"\nruling = "bench-law"\n\n[schema]\ncategories = ["bugfix_nodes", "bugfix", "gui_web", "recreate"]\nenv_forms = ["local-venv", "remote-docker"]\ngates = ["nodes_pass", "command"]\nsource_fields = ["origin", "license", "fingerprint"]\ngate_params = { nodes_pass = ["fail_to_pass"], command = ["accept_cmds"] }\nenv_params = { local-venv = ["repo_url", "base_commit", "install_cmd"], remote-docker = ["host", "image"] }\ncategory_map = { bugfix_nodes = "bugfix_nodes", bugfix = "bugfix", gui_web = "gui_web", recreate = "task.recreate" }\n\n[run]\nmax_tokens = 1500000\nmax_rounds = 60\nscorecard_fields = ["question", "round", "tokens", "tokens_in", "tokens_out", "verdict", "source", "wall_seconds", "session_id", "diff", "reason", "abort_kind", "ts"]\nabort_kinds = ["crash", "guardrail", "copy_pollution"]\nskip_terminals = []\nverdicts = ["pass", "fail", "aborted", "rejected", "pending", "awaiting_input"]\nwriter_budget_pointer = "budget-policy:scene.bench.writer"\n\n[terminals]\nstates = { pending = "pending", awaiting_input = "pending_input" }\n'
MINI_QUESTION = '[question]\nid = "probe/mini"\nsource = { origin = "self:probe", license = "MIT", fingerprint = "sha256:deadbeef" }\ncategory = "bugfix_nodes"\nenabled = true\n\n[question.judge]\ngate = "nodes_pass"\nfail_to_pass = ["test_calc.py::TestAdd::test_add"]\n\n[question.env]\nform = "local-venv"\nrepo_url = "file:///probe/mini"\nbase_commit = "0000000000000000000000000000000000000000"\ninstall_cmd = "true"\n\n[task]\ntext = "calc.add 应做加法，现在做的是减法；请修好它，让 test_calc.py 里的用例通过。"\n\n[material]\ngold_dir = "{gold_dir}"\n'
CALC_BUG = 'def add(a, b):\n    return a - b   # BUG：这里应该是加法\n'
TEST_CALC = "import unittest\n\nfrom calc import add\n\n\nclass TestAdd(unittest.TestCase):\n    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n\n\nif __name__ == '__main__':\n    unittest.main()\n"

def _write_mini_bank(root: Path) -> Path:
    """探针题库（册子＋题目册＋金标面）——[run] 段带 writer_budget_pointer（数值住册）。"""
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

class BenchInnerBudgetOff(unittest.TestCase):
    """④ 真跑档：内层写作预算 0 化生效；外层护栏仍执法。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='budget-zero-bench-'))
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

    def test_bank_declares_inner_budget_off(self):
        """册子 [run] 现读：内层写作预算走指针（数值住法源册 core/law/budget-policy.toml）。"""
        self.assertEqual(self.bank.run['writer_budget_pointer'], 'budget-policy:scene.bench.writer')
        # B-077：真题库走**缺省装载**（册＝bank_assets 键、题面数据根＝bench_data 键）——
        # 传路径会把数据根切成册子所在目录，题面件（datasets/bench/questions/…）取不到
        real = bankmod.load_bank()
        self.assertEqual(real.run['writer_budget_pointer'], 'budget-policy:scene.bench.writer')
        self.assertEqual(runnermod.writer_budget_override(real), {'calls': 0, 'tokens': 0})

    def test_inner_writer_budget_is_zero_in_bench_run(self):
        """真跑档：写作工牌的 budget.tokens 被掐成 0（全局数据件不动）。"""
        out = self._run()
        self.assertTrue(_SpyEngine.instances, '没抓到引擎实例')
        eng = _SpyEngine.instances[-1]
        self.assertEqual(eng.agents['writer']['budget']['tokens'], 0)
        self.assertEqual(eng.agents['builder']['budget']['tokens'], 0)
        self.assertEqual(eng.agents['verifier']['budget']['calls'], 0)
        self.assertEqual(eng.agents['verifier']['budget']['tokens'], 0)

    def test_bench_session_has_no_agt06(self):
        """真跑档会话账上无 AGT-06（内层不拒了）。"""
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
        """⑤ override 只影响 bench 档：全局能力面件的 **calls 档** 批㉞后亦归 0。

        批㉚（2026-11-25 用户裁定）后全局六张工牌的 tokens 档归零；批㉞（同日
        裁定「内层过程限制全撤」）后 calls 档也归零＝不设——两档皆不设，bench 档
        的 0 化已与全局同值。
        """
        caps, _notice = load_capability_set(REAL_CAPS.parent)
        self.assertEqual(caps['builder']['budget']['tokens'], 0)
        self.assertEqual(caps['builder']['budget']['calls'], 0)
        engine = Engine(self.tmp / 'plain')
        self.assertEqual(engine.agents['builder']['budget']['tokens'], 0)
        self.assertEqual(engine.agents['builder']['budget']['calls'], 0)
        self.assertEqual(engine.agents['writer']['budget']['tokens'], 0)
        self.assertEqual(engine.agents['writer']['budget']['calls'], 0)

    def test_inner_calls_budget_also_off(self):
        """主编排补刀考题：override 同时退役 calls 档——终考实证（s398b32f3b6，
        2026-11-14）calls=30 先于轮数掐死 29 轮会话；tokens/calls 都属内层预算。"""
        self._run()
        from bench import runner as r
        eng = _SpyEngine.instances[-1] if _SpyEngine.instances else None
        self.assertIsNotNone(eng, '先跑一把真跑档（self._run()）留实例再验')
        for name, agent in eng.agents.items():
            if not set(agent.get('tools') or []) & set(r.WRITE_TOOLS):
                continue
            self.assertEqual(int(agent['budget']['tokens']), 0)
            self.assertEqual(int(agent['budget']['calls']), 0, f'{name} 的 calls 档也属内层预算，应一并 0 化')
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

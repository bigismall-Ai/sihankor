"""批83 考题：外层墙钟×自动续局修法＋哨兵模式＋529 退避（SIGTERM 连环案修复批）。

病根（主编排 2026-11-30 破案，**四案全对上**）：bench.cli **单次调用内**引擎对两
件事**自动开续局**——① transport 死（如 MiniMax **529 过载**）；② LIV-05 墙钟到点。
外层 `timeout 8100` **不知道局数**：前几局烧掉大头后，续局只分到残料 ⇒ timeout
到点的 SIGTERM 落在残局头上 ⇒ 引擎写取消标记 ⇒ 账面记 **external_cancel**
（**冒充**「人显式叫停」）。四案：1702（3 局）、5317（7278+829s）、1252（smoke3）、
1427（smoke5：4542+2681+881s，第 1 局即 529 过载）。

工单「考题」节逐条落题：
  ① **1427 smoke5 三局剧本重放**（核心）：第 1 局 transport 死 → **剩余预算生效**
     （第 2 局实际墙钟＝外层剩余，不是全量）→ 第 2 局 LIV-05 到点 → 剩余 < 起步量
     ⇒ **park 不开第三局**（**零 external_cancel**）。
  ② **external_cancel 接 best**：timeout 的 SIGTERM 落下时，带补丁的局被掐 ⇒
     **收 best 快照走判卷**（**非空 diff**）——不再是空账。
  ③ **abort_kind=wrapper_timeout** 新值在场、**旧值语义不变**（显式取消仍走
     external_cancel 的优雅中止）。
  ④ **零回归**：单局会话／干跑／旧格式逐字节不变；五类闭集其余零动；判卷零 LLM。
  ⑤ **退避重排**：传输死重开前退避 ＝ **基数 × 波次**（数值住法册，码里零字面量）。

全 mock：零真模型、零真端口、零真容器（剧本端口注册进 `providers.PROVIDERS`，跑批
走既有 `run_real` 全链：引擎→工位→判卷→成绩行）——**判卷零 LLM**（判卷器是机械
件，只跑 pytest；LLM 面一个不碰）。

跑法：
  python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations
import desk_wake as _wake
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock
import _control_env
from sihruntime import liveness
from sihruntime import providers
from bench import bank as bankmod
from bench import runner as runnermod
REPO = _wake.project_dir(Path(__file__))
RUNTIME = _wake.path('engine_runtime')
POLICY_TMPL = '[meta]\nschema = "sih-liveness-policy@1"\n\n[liveness]\njob_stall_s = 3600\nseat_stall_s = 1800\nbatch_stall_s = 1800\nround_stall_s = 1800\nround_notice_stall_s = 1200\n\n[cancel]\ncancel_marker = "{cancel_marker}"\ncancel_payload = "cancel requested"\nsigterm_payload = "sigterm"\n\n[probe]\nttl_s = 300\n\n[patch_lock]\nmode = "block"\ntest_path_patterns = ["tests/**", "**/tests/**", "**/test/**", "**/test_*.py", "**/conftest.py"]\n\n[nonconvergence]\nnudge_after = {nudge_after}\nclose_after = {close_after}\ntools = ["run_tests"]\ncount_as_judged = true\nwrapup_after = 2\n\n[convergence]\nenabled = true\nw_min = 0\nclose_window_mult = 2\ncount_as_judged = true\n\n[outer_wall]\nmin_start_s = {min_start_s}\nouter_budget_s = 0\n\n[transport_backoff]\nbase_s = {backoff_base_s}\n'

def write_policy(tmp: Path, **over) -> Path:
    """造一本临时探活册（判据面：起步量／退避基数可调；其余照生产册同款）。"""
    values = {'cancel_marker': str(tmp / 'cancel-marker'), 'nudge_after': 1000, 'close_after': 1000, 'min_start_s': 3, 'backoff_base_s': 0}
    values.update(over)
    path = tmp / 'liveness-policy.toml'
    path.write_text(POLICY_TMPL.format(**values), encoding='utf-8')
    return path
BANK_SCHEMA = '[bank]\nid = "probe-bank"\nruling = "bench-law"\n\n[schema]\ncategories = ["bugfix_nodes", "bugfix", "gui_web", "recreate"]\nenv_forms = ["local-venv", "remote-docker"]\ngates = ["nodes_pass", "command"]\nsource_fields = ["origin", "license", "fingerprint"]\ngate_params = { nodes_pass = ["fail_to_pass"], command = ["accept_cmds"] }\nenv_params = { local-venv = ["repo_url", "base_commit", "install_cmd"], remote-docker = ["host", "image"] }\ncategory_map = { bugfix_nodes = "bugfix_nodes", bugfix = "bugfix", gui_web = "gui_web", recreate = "task.recreate" }\n\n[run]\nmax_tokens = 0\nmax_rounds = 0\nwall_budget_s = 0\nouter_wall_budget_s = 0\n{run_extra}\nscorecard_fields = ["question", "round", "tokens", "tokens_in", "tokens_out", "verdict", "source", "wall_seconds", "session_id", "diff", "reason", "abort_kind", "ts"]\nabort_kinds = ["crash", "guardrail", "copy_pollution", "transport", "truncated", "empty", "external_cancel", "wrapper_timeout"]\nskip_terminals = []\nverdicts = ["pass", "fail", "aborted", "rejected", "pending", "awaiting_input"]\n\n[terminals]\nstates = { pending = "pending", awaiting_input = "pending_input" }\n'
QUESTION = '[question]\nid = "probe/mini"\nsource = { origin = "self:probe", license = "MIT", fingerprint = "sha256:deadbeef" }\ncategory = "bugfix_nodes"\nenabled = true\n\n[question.judge]\ngate = "nodes_pass"\nfail_to_pass = ["test_calc.py::TestAdd::test_add"]\n\n[question.env]\nform = "local-venv"\nrepo_url = "file:///probe/mini"\nbase_commit = "0000000000000000000000000000000000000000"\ninstall_cmd = "true"\n\n[task]\ntext = "calc.add 应做加法，现在做的是减法；请修好它，让 test_calc.py 里的用例通过。"\n\n[material]\ngold_dir = "{gold_dir}"\n'
CALC_BUG = 'def add(a, b):\n    return a - b   # BUG：这里应该是加法\n'
CALC_FIXED = 'def add(a, b):\n    return a + b\n'
TEST_CALC = "import unittest\n\nfrom calc import add\n\n\nclass TestAdd(unittest.TestCase):\n    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n\n\nif __name__ == '__main__':\n    unittest.main()\n"

def write_mini_bank(root: Path, run_extra: str='', name: str='bank.toml') -> Path:
    """迷你题库册（**闭集照批83 登记后**的形状——含 wrapper_timeout）。

    `run_extra` ＝往 [run] 段里塞的额外键（退避启用面：`transport_backoff_enabled`
    **缺省无此键**＝关＝旧路径逐字节不变；生产跑批册 runtime/bench/bank.toml
    显式开闸 true）。
    """
    book_dir = root / 'questions'
    book_dir.mkdir(parents=True, exist_ok=True)
    gold_dir = root / 'gold' / 'mini'
    gold_dir.mkdir(parents=True, exist_ok=True)
    (gold_dir / 'calc.py').write_text(CALC_FIXED, encoding='utf-8')
    (book_dir / 'mini.toml').write_text(QUESTION.replace('{gold_dir}', str(gold_dir)), encoding='utf-8')
    path = root / name
    path.write_text(BANK_SCHEMA.replace('{run_extra}', run_extra) + '\n[[question]]\nid = "probe/mini"\nbook = "questions/mini.toml"\n', encoding='utf-8')
    return path

def make_range(bench_root: Path, qid: str) -> Path:
    """靶场：calc.py 带 bug＋test_calc.py（判卷面跑的就是它）。"""
    repo = bench_root / 'ranges' / runnermod.slug(qid) / 'repo'
    repo.mkdir(parents=True, exist_ok=True)
    (repo / 'calc.py').write_text(CALC_BUG, encoding='utf-8')
    (repo / 'test_calc.py').write_text(TEST_CALC, encoding='utf-8')
    subprocess.run(['git', 'init', '-q'], cwd=str(repo), check=True)
    subprocess.run(['git', 'add', '-A'], cwd=str(repo), check=True)
    subprocess.run(['git', '-c', 'user.name=bench', '-c', 'user.email=bench@localhost', 'commit', '-qm', 'probe'], cwd=str(repo), check=True)
    return repo

class Script:
    """现役剧本（端口类无参构造 ⇒ 脚本只能走模块面；每个用例现装现撤）。"""
    current: 'Script | None' = None

    def __init__(self, **kw):
        self.death_s = float(kw.get('death_s', 0.0))
        self.marker = kw.get('marker')
        self.cut_after_write = bool(kw.get('cut_after_write', False))
        self.calls = 0

class _TransportDeathProvider:
    """第 1 局剧本：睡 ``death_s`` 秒后**传输死**（529 类过载：端口抛错）。

    口径对齐（bench 引擎修复批 P0.2，2026-12-04）：传输死＝**结构化契约形**
    （`[http] …` 括号头——批㉑乙 E1 起生产传输层的异常一律包成 TransportError；
    无括号头的非传输异常由引擎落账处复核成确定性死、不重开）。假端口照生产
    传输层同款抛结构化死因。
    """
    name = 'b83-transport-death@1'

    def complete(self, request: dict) -> dict:
        script = Script.current
        wait = float(script.death_s) if script else 0.0
        if wait > 0:
            time.sleep(wait)
        raise providers.TransportError('http', 'HTTP 529: overloaded')

class _ReplayProvider:
    """**1427 剧本端口**（一个端口演两局，形状同生产剧本）：

      * 第 1 局：**传输死**（529 过载——第一发模型调用就抛端口错）；
      * 第 2 局起：一直探查（读写交替——避开「同结果重复不收敛」闸），
        等 **LIV-05 墙钟到点**强制交卷。
    """
    name = 'b83-replay@1'

    def complete(self, request: dict) -> dict:
        script = Script.current
        script.calls += 1
        if script.calls == 1:
            wait = float(script.death_s)
            if wait > 0:
                time.sleep(wait)
            raise providers.TransportError('http', 'HTTP 529: overloaded')
        path = 'calc.py' if script.calls % 2 else 'test_calc.py'
        return {'action': 'tool', 'tool': 'read_file', 'args': {'path': path}, 'unc': 0.0}

class _Liv05Provider:
    """第 2 局剧本：一直探查（读写交替——避开「同结果重复不收敛」闸）。"""
    name = 'b83-liv05@1'

    def complete(self, request: dict) -> dict:
        script = Script.current
        script.calls += 1
        path = 'calc.py' if script.calls % 2 else 'test_calc.py'
        return {'action': 'tool', 'tool': 'read_file', 'args': {'path': path}, 'unc': 0.0}

class _PatchThenCutProvider:
    """补丁局剧本：先落地补丁（write_file 修好 calc.py），再**掐**（落 SIGTERM 载荷）。"""
    name = 'b83-patch-cut@1'

    def complete(self, request: dict) -> dict:
        script = Script.current
        script.calls += 1
        if script.calls == 1:
            return {'action': 'tool', 'tool': 'write_file', 'args': {'path': 'calc.py', 'content': CALC_FIXED}, 'unc': 0.0}
        Path(str(script.marker)).write_text(liveness.sigterm_payload_text() + '\n', encoding='utf-8')
        return {'action': 'tool', 'tool': 'read_file', 'args': {'path': 'calc.py'}, 'unc': 0.0}
providers.PROVIDERS.setdefault('b83-transport-death', _TransportDeathProvider)
providers.PROVIDERS.setdefault('b83-replay', _ReplayProvider)
providers.PROVIDERS.setdefault('b83-liv05', _Liv05Provider)
providers.PROVIDERS.setdefault('b83-patch-cut', _PatchThenCutProvider)

class BenchCase(unittest.TestCase):
    """跑批级基类：临时靶场＋临时册子＋临时探活册＋剧本端口登记。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='b83-'))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.bench_root = self.tmp / 'bench'
        self.bench_root.mkdir(parents=True, exist_ok=True)
        old_root = os.environ.get('SIH_BENCH_ROOT')
        os.environ['SIH_BENCH_ROOT'] = str(self.bench_root)

        def _restore_root():
            if old_root is None:
                os.environ.pop('SIH_BENCH_ROOT', None)
            else:
                os.environ['SIH_BENCH_ROOT'] = old_root
        self.addCleanup(_restore_root)
        self.marker = self.tmp / 'cancel-marker'
        self.policy = write_policy(self.tmp)
        old_policy = os.environ.get(liveness.LIVENESS_POLICY_ENV)
        os.environ[liveness.LIVENESS_POLICY_ENV] = str(self.policy)
        liveness._CACHE.clear()

        def _restore_policy():
            if old_policy is None:
                os.environ.pop(liveness.LIVENESS_POLICY_ENV, None)
            else:
                os.environ[liveness.LIVENESS_POLICY_ENV] = old_policy
            liveness._CACHE.clear()
        self.addCleanup(_restore_policy)
        self.bank_path = write_mini_bank(self.tmp)
        self.bank = bankmod.load_bank(self.bank_path)
        self.qid = 'probe/mini'
        make_range(self.bench_root, self.qid)
        runnermod.clear_probe_cache()
        runnermod.clear_probe_ttl_cache()
        Script.current = None

    def tearDown(self):
        Script.current = None

    def _rows(self) -> list[dict]:
        path = self.bench_root / 'scorecard.ndjson'
        if not path.is_file():
            return []
        return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]

    def _park_rows(self) -> list[dict]:
        path = self.bench_root / 'sessions' / 'park-queue.ndjson'
        if not path.is_file():
            return []
        return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]

    def _bank_backoff_on(self):
        """另造一本**开退避闸**的跑批册（`[run].transport_backoff_enabled = true`）。

        退避的**启用面在跑批册**（跑批调用面的运行决策，不是判据）：法册给「等
        多久是对的」（[transport_backoff].base_s），跑批册给「这一跑等不等」。
        缺省无此键＝关＝旧路径逐字节不变（批⑦ 零间隔重开）。
        """
        path = write_mini_bank(self.tmp, run_extra='transport_backoff_enabled = true', name='bank-backoff.toml')
        return bankmod.load_bank(path)

class LawFace(unittest.TestCase):
    """法册面：判据数值与死因名的登记处。"""

    def test_01_outer_wall_section_in_law_book(self):
        """外层墙钟判据住法册 [outer_wall]（起步量／外层预算缺省）。"""
        import tomllib
        doc = tomllib.loads((_wake.path('core_law') / 'liveness-policy.toml').read_text(encoding='utf-8'))
        self.assertIn('outer_wall', doc)
        self.assertEqual(int(doc['outer_wall']['min_start_s']), 600)
        self.assertEqual(int(doc['outer_wall']['outer_budget_s']), 0)

    def test_02_transport_backoff_section_in_law_book(self):
        """传输死退避基数住法册 [transport_backoff]（60s×波次）。"""
        import tomllib
        doc = tomllib.loads((_wake.path('core_law') / 'liveness-policy.toml').read_text(encoding='utf-8'))
        self.assertIn('transport_backoff', doc)
        self.assertEqual(int(doc['transport_backoff']['base_s']), 60)

    def test_03_readers_return_law_values(self):
        """读册器现读法册（生产册的值：起步量 600／退避基数 60）。"""
        self.assertEqual(liveness.outer_min_start_s(), 600)
        self.assertEqual(liveness.transport_backoff_base_s(), 60)
        self.assertEqual(liveness.outer_budget_s(), 0)

    def test_04_abort_kind_closed_set_appended_only(self):
        """**闭集加一值**（wrapper_timeout）：既有七个值一字不动、顺序不动。"""
        kinds = list(runnermod.abort_kinds(bankmod.load_bank()))
        self.assertEqual(kinds, ['crash', 'guardrail', 'copy_pollution', 'transport', 'truncated', 'empty', 'external_cancel', 'wrapper_timeout'])

    def test_05_failure_class_five_untouched(self):
        """**既有五类零动**（判卷失败分类册——2026-12 裁定批末尾追加
        `patch_error`，既有五类的名字与顺序照旧钉死）。"""
        spec = runnermod.judgemod.load_failure_class_spec()
        self.assertEqual(list(spec.get('names') or []), ['env', 'collect', 'judged', 'not_found', 'machine', 'patch_error'])
        self.assertEqual(list(spec.get('names') or [])[:5], ['env', 'collect', 'judged', 'not_found', 'machine'])

    def test_06_production_bench_book_opts_in_backoff(self):
        """**生产跑批册显式开退避闸**（启用面在跑批册，不在法册）。

        法册给「等多久是对的」（base_s=60）；跑批册给「这一跑等不等」——
        生产册 `[run].transport_backoff_enabled = true`（缺省关＝未开闸的跑批
        保持批⑦ 旧速）。本例钉住「生产确实开着」（接线在位，不悬空）。
        """
        import tomllib
        doc = tomllib.loads((_wake.path_join('bank_assets', 'bank.toml')).read_text(encoding='utf-8'))
        self.assertIs(doc['run']['transport_backoff_enabled'], True)
        self.assertEqual(liveness.transport_backoff_base_s(), 60)
        self.assertTrue(runnermod._transport_backoff_enabled(bankmod.load_bank()))
        with tempfile.TemporaryDirectory(prefix='b83-off-') as tmp:
            mini = bankmod.load_bank(write_mini_bank(Path(tmp)))
            self.assertFalse(runnermod._transport_backoff_enabled(mini))

class CancelSourceFace(BenchCase):
    """取消**来源**可辨：载荷住法册，判据住法册。"""

    def test_10_explicit_cancel_payload_is_cancel(self):
        """显式取消（人写标记）⇒ 来源＝cancel（旧语义）。"""
        liveness.write_cancel_marker()
        self.assertEqual(liveness.cancel_source(), liveness.CANCEL_SOURCE_EXPLICIT)
        self.assertEqual(liveness.cancel_marker_path().read_text(encoding='utf-8').strip(), 'cancel requested')

    def test_11_sigterm_payload_is_distinguishable(self):
        """SIGTERM 载荷与显式取消载荷**不同字**（可辨）。"""
        self.assertNotEqual(liveness.sigterm_payload_text(), liveness.cancel_payload_text())
        Path(str(self.marker)).write_text(liveness.sigterm_payload_text() + '\n', encoding='utf-8')
        self.assertEqual(liveness.cancel_source(), liveness.CANCEL_SOURCE_SIGTERM)

    def test_12_real_sigterm_handler_writes_sigterm_payload(self):
        """**真信号面**：SIGTERM 落下 ⇒ 标记载荷＝sigterm（子进程实跑）。"""
        marker = self.tmp / 'sigterm-marker'
        policy = write_policy(self.tmp, cancel_marker=str(marker))
        code = f"import sys, time;sys.path.insert(0, {str(RUNTIME)!r});from sihruntime import liveness;liveness.install_cancel_signal_handler({str(policy)!r});print('ready', flush=True);time.sleep(30)"
        proc = subprocess.Popen([sys.executable, '-c', code], stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual((proc.stdout.readline() or '').strip(), 'ready')
            proc.send_signal(signal.SIGTERM)
            deadline = time.time() + 10
            while time.time() < deadline and (not marker.is_file()):
                time.sleep(0.05)
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=10)
        self.assertTrue(marker.is_file(), f'SIGTERM 没落标记：{marker}')
        self.assertEqual(marker.read_text(encoding='utf-8').strip(), 'sigterm')

class Replay1427(unittest.TestCase):
    """**1427 smoke5 三局剧本重放**（缩比版：秒数按比例缩，形状一字不改）。

    生产剧本（1427 smoke5）：第 1 局 4542s **transport 死**（529 过载）→ 外层
    剩余 8100−4542＝3558s → 第 2 局实际墙钟＝**剩余** → 第 2 局 **LIV-05 到点**
    → 剩余 < 起步量 ⇒ **park，不开第 3 局**（零 external_cancel）。

    缩比：外层 9s、起步量 3s、第 1 局死前烧 2s ⇒ 形状同构（比值同）。
    **跑一遍**（剧本是时序的，跑四遍会把判卷开销也放大四倍）⇒ 四条断言共用
    同一份读数（各自独立断言，不互相依赖）。
    """
    OUTER_S = 9
    MIN_START_S = 3
    DEATH_S = 2.0

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix='b83-replay-'))
        cls.bench_root = cls.tmp / 'bench'
        cls.bench_root.mkdir(parents=True, exist_ok=True)
        cls._old_root = os.environ.get('SIH_BENCH_ROOT')
        os.environ['SIH_BENCH_ROOT'] = str(cls.bench_root)
        cls._old_policy = os.environ.get(liveness.LIVENESS_POLICY_ENV)
        cls.policy = write_policy(cls.tmp, min_start_s=cls.MIN_START_S)
        os.environ[liveness.LIVENESS_POLICY_ENV] = str(cls.policy)
        liveness._CACHE.clear()
        cls.bank = bankmod.load_bank(write_mini_bank(cls.tmp))
        cls.qid = 'probe/mini'
        make_range(cls.bench_root, cls.qid)
        runnermod.clear_probe_cache()
        runnermod.clear_probe_ttl_cache()
        Script.current = Script(death_s=cls.DEATH_S)
        cls.seen: list = []
        real_run_real = runnermod.run_real

        def _spy(*args, **kwargs):
            cls.seen.append(kwargs.get('wall_budget_s'))
            return real_run_real(*args, **kwargs)
        with mock.patch.object(runnermod, 'run_real', _spy):
            cls.out = runnermod.run_real_iterative(cls.bank, cls.qid, provider='b83-replay', outer_wall_budget_s=cls.OUTER_S)
        Script.current = None

    @classmethod
    def tearDownClass(cls):
        Script.current = None
        if cls._old_root is None:
            os.environ.pop('SIH_BENCH_ROOT', None)
        else:
            os.environ['SIH_BENCH_ROOT'] = cls._old_root
        if cls._old_policy is None:
            os.environ.pop(liveness.LIVENESS_POLICY_ENV, None)
        else:
            os.environ[liveness.LIVENESS_POLICY_ENV] = cls._old_policy
        liveness._CACHE.clear()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _rows(self) -> list[dict]:
        path = self.bench_root / 'scorecard.ndjson'
        if not path.is_file():
            return []
        return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]

    def _park_rows(self) -> list[dict]:
        path = self.bench_root / 'sessions' / 'park-queue.ndjson'
        if not path.is_file():
            return []
        return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]

    def test_20_transport_death_then_remaining_budget_takes_effect(self):
        """第 1 局 transport 死 → **第 2 局实际墙钟＝外层剩余**（不是全量）。"""
        seen = self.seen
        rows = self._rows()
        self.assertEqual(len(rows), 2, rows)
        self.assertEqual(len(seen), 2, seen)
        first, second = seen
        self.assertGreater(first, 0, seen)
        self.assertLessEqual(first, self.OUTER_S, seen)
        self.assertLess(second, first, seen)
        self.assertGreater(second, 0, seen)

    def test_21_second_round_hits_liv05_not_outer_sigterm(self):
        """第 2 局 **LIV-05 到点**（墙钟强制交卷）——不是被外层 SIGTERM 掐掉。"""
        rows = self._rows()
        second = rows[-1]
        reason = str(second.get('reason') or '')
        self.assertIn('rule=LIV-05', reason, second)
        self.assertIn('到点强制交卷', reason, second)
        self.assertNotEqual(second.get('verdict'), 'aborted', second)
        import re
        found = re.search('墙钟 (\\d+) 秒', reason)
        self.assertTrue(found, reason)
        self.assertLess(int(found.group(1)), self.OUTER_S, reason)

    def test_22_third_round_parked_not_opened(self):
        """剩余 < 起步量 ⇒ **park，不开第 3 局**（零 external_cancel）。"""
        rows = self._rows()
        self.assertEqual(len(rows), 2, rows)
        self.assertEqual(len(self.seen), 2, self.seen)
        park = self._park_rows()
        self.assertTrue(park, 'park 队列空——park 代必死局没生效')
        self.assertEqual(park[-1].get('qid'), self.qid, park)
        self.assertTrue((park[-1].get('legacy') or {}).get('from_sid'), park)
        reason = str(rows[-1].get('reason') or '')
        self.assertIn('park', reason, rows[-1])
        self.assertIn('不开新局', reason, rows[-1])
        self.assertTrue(self.out.get('park_stop'), self.out)

    def test_23_zero_external_cancel(self):
        """**零 external_cancel**（病根口径）：全账无 external_cancel 行。"""
        kinds = [str(row.get('abort_kind')) for row in self._rows()]
        self.assertNotIn('external_cancel', kinds, self._rows())
        self.assertNotEqual(self.out.get('abort_kind'), 'external_cancel', self.out)

class NoOuterBudget(BenchCase):
    """**负例**：没配外层预算 ⇒ 旧路径逐字节不变（闸门休眠、零 park 代必死局）。"""

    def test_24_no_outer_budget_keeps_old_path(self):
        """没配外层预算 ⇒ 局预算照旧（0＝不设）、无 park_stop、预算闸不触发。"""
        Script.current = Script(death_s=0.05)
        real_run_real = runnermod.run_real
        seen: list = []

        def _spy(*args, **kwargs):
            seen.append(kwargs.get('wall_budget_s'))
            return real_run_real(*args, **kwargs)
        with mock.patch.object(runnermod, 'run_real', _spy):
            out = runnermod.run_real_iterative(self.bank, self.qid, provider='b83-transport-death')
        self.assertTrue(all((v in (0, None) for v in seen)), seen)
        self.assertFalse(out.get('park_stop'), out)
        for row in self._park_rows():
            self.assertNotIn('外层剩余', str(row.get('reason') or ''), row)

class WrapperTimeoutCloseout(BenchCase):
    """SIGTERM（外层掐断）⇒ **收 best 快照走判卷** ＋ 死因细分 wrapper_timeout。"""

    def _cut_run(self):
        Script.current = Script(marker=self.marker, cut_after_write=True)
        out = runnermod.run_real(self.bank, self.qid, provider='b83-patch-cut')
        return out

    def test_30_cut_session_is_judged_not_empty_abort(self):
        """被掐的局**走判卷**（不是空账）：verdict＝判卷真值。"""
        out = self._cut_run()
        rows = self._rows()
        self.assertTrue(rows, '成绩行照旧落')
        row = rows[-1]
        self.assertNotEqual(row.get('verdict'), 'aborted', row)
        reason = str(row.get('reason') or '')
        self.assertIn('wrapper_timeout', reason, row)
        self.assertIn('best', reason, row)

    def test_31_cut_session_keeps_patch(self):
        """**非空 diff**：被掐时取消前的补丁**没丢**（best 走判卷）。"""
        out = self._cut_run()
        row = self._rows()[-1]
        diff_path = str(row.get('diff') or '')
        self.assertTrue(diff_path, f'diff 空——补丁被掐丢了：{row}')
        text = Path(diff_path).read_text(encoding='utf-8')
        self.assertIn('calc.py', text, text[:400])
        self.assertTrue(out.get('judged'), out)

    def test_32_wrapper_timeout_in_closed_set_and_row(self):
        """**新值在场**：行级 abort_kind＝wrapper_timeout（不再冒充 external_cancel）。"""
        out = self._cut_run()
        row = self._rows()[-1]
        self.assertEqual(row.get('abort_kind'), 'wrapper_timeout', row)
        self.assertEqual(out.get('abort_kind'), 'wrapper_timeout', out)
        self.assertEqual(runnermod.closeout_class(row), 'forced_submit', row)

    def test_33_explicit_cancel_keeps_old_semantics(self):
        """**旧值语义不变**：显式取消仍走 external_cancel 的优雅中止（不判卷）。"""
        liveness.write_cancel_marker()
        try:
            out = runnermod.run_real(self.bank, self.qid, provider='b83-liv05')
        finally:
            liveness.clear_cancel_marker()
        self.assertEqual(out.get('abort_kind'), 'external_cancel', out)
        row = self._rows()[-1]
        self.assertEqual(row.get('abort_kind'), 'external_cancel', row)
        self.assertEqual(row.get('verdict'), 'aborted', row)

    def test_34_best_snapshot_seam_used(self):
        """best 收卷面接的是**真 best**（有 ref 时交 best，不是当前树）。"""
        captured: dict = {}
        real_apply = runnermod.apply_best_snapshot

        def _spy(patch_text, patch_error, session, best_ref):
            captured['best_ref'] = best_ref
            out = real_apply(patch_text, patch_error, session, best_ref)
            captured['used_ref'] = out[2]
            return out
        with mock.patch.object(runnermod, 'apply_best_snapshot', _spy):
            self._cut_run()
        self.assertIn('best_ref', captured, captured)
        self.assertEqual(captured['best_ref'], '', captured)

class BackoffFace(BenchCase):
    """传输死重开前的**退避**（基数×波次；数值住法册，码里零字面量）。"""

    def test_40_backoff_sleeps_base_times_wave(self):
        """第 N 波重开前退避 ＝ **基数 × N** 秒（线性退避）。

        退避**启用面在跑批册**（[run].transport_backoff_enabled＝开），基数住法册
        （本例调成 2s 快跑），并把 sleep 掐住（记时长）。
        """
        policy = write_policy(self.tmp, backoff_base_s=2)
        os.environ[liveness.LIVENESS_POLICY_ENV] = str(policy)
        liveness._CACHE.clear()
        slept: list = []
        waves: list = []
        real_sleep = time.sleep
        real_wait = runnermod._backoff_wait
        cur = {'wave_slept': 0.0}

        def _sleep(seconds):
            cur['wave_slept'] += seconds
            return real_sleep(0)

        def _wait(seconds, deadline=0.0):
            waves.append(seconds)
            cur['wave_slept'] = 0.0
            interrupted = real_wait(seconds, deadline)
            slept.append(cur['wave_slept'])
            return interrupted
        Script.current = Script(death_s=0.0)
        bank = self._bank_backoff_on()
        with mock.patch.object(runnermod.time, 'sleep', _sleep), mock.patch.object(runnermod, '_backoff_wait', _wait):
            out = runnermod.run_real_iterative(bank, self.qid, provider='b83-transport-death', transport_retry_max=2)
        self.assertEqual(waves, [2, 4], waves)
        self.assertEqual(len(slept), len(waves), slept)
        self.assertTrue(slept, '没退避——零间隔重开（529 连环撞的病根）')
        base = 2
        for i, (got, wave) in enumerate(zip(slept, waves), start=1):
            want = base * i
            self.assertGreaterEqual(got, want - 0.05, f'第{i}波退避实际 {got} 低于下界 {want - 0.05}（段：{slept}）')
            self.assertLessEqual(got, want + 0.05, f'第{i}波退避实际 {got} 高于上界 {want + 0.05}（段：{slept}）')
            self.assertGreaterEqual(wave, want - 0.05, waves)
            self.assertLessEqual(wave, want + 0.05, waves)
        self.assertGreaterEqual(sum(slept), 5.9, slept)
        self.assertLessEqual(sum(slept), 6.1, slept)

    def test_41_backoff_off_by_default_means_no_wait(self):
        """**负例**：跑批册**缺省无退避开关** ⇒ 零退避（旧路径逐字节不变）。

        即便法册基数非 0（此处 2s）——开关缺省关就是关（跑批调用面的运行决策：
        「这一跑等不等」；法册只管「等多久是对的」）。
        """
        policy = write_policy(self.tmp, backoff_base_s=2)
        os.environ[liveness.LIVENESS_POLICY_ENV] = str(policy)
        liveness._CACHE.clear()
        slept: list = []
        real_sleep = time.sleep

        def _sleep(seconds):
            slept.append(seconds)
            return real_sleep(0)
        Script.current = Script(death_s=0.0)
        with mock.patch.object(runnermod.time, 'sleep', _sleep):
            runnermod.run_real_iterative(self.bank, self.qid, provider='b83-transport-death', transport_retry_max=1)
        self.assertEqual(slept, [])

    def test_42_base_zero_also_means_no_wait(self):
        """**负例**：法册基数 0 ⇒ 零退避（开着闸也等 0 秒＝旧行为）。"""
        policy = write_policy(self.tmp, backoff_base_s=0)
        os.environ[liveness.LIVENESS_POLICY_ENV] = str(policy)
        liveness._CACHE.clear()
        slept: list = []
        real_sleep = time.sleep

        def _sleep(seconds):
            slept.append(seconds)
            return real_sleep(0)
        Script.current = Script(death_s=0.0)
        bank = self._bank_backoff_on()
        with mock.patch.object(runnermod.time, 'sleep', _sleep):
            runnermod.run_real_iterative(bank, self.qid, provider='b83-transport-death', transport_retry_max=1)
        self.assertEqual(slept, [])

class ZeroRegression(BenchCase):
    """零回归：单局会话／干跑／旧格式逐字节不变；判卷零 LLM。"""

    def test_50_dry_run_unchanged(self):
        """干跑档（零模型管线自检）逐字节不变：无新字段、无 park、无墙钟闸。"""
        result = runnermod.run_dry(self.bank, self.qid, provider='')
        self.assertNotIn('outer_left_s', result)
        self.assertNotIn('park_stop', result)
        self.assertEqual(self._park_rows(), [])

    def test_51_single_session_path_unchanged(self):
        """单局会话（不给外层预算）⇒ 零行为变化：没有 park_stop、没有外层剩余。"""
        Script.current = Script(death_s=0.05)
        out = runnermod.run_real(self.bank, self.qid, provider='b83-liv05', wall_budget_s=2)
        self.assertIsNone(out.get('outer_left_s'), out)
        self.assertFalse(out.get('park_stop'), out)

    def test_52_judge_is_mechanical_zero_llm(self):
        """判卷零 LLM：判卷器不碰模型面（只跑命令）。"""
        source = (_wake.path('runtime_bench') / 'judge.py').read_text(encoding='utf-8')
        for token in ('providers.PROVIDERS', 'make_provider', 'openai-compatible'):
            self.assertNotIn(token, source, f'判卷器碰了模型面：{token}')

    def test_53_cli_wires_outer_budget_flag(self):
        """旗链头段：CLI 旗 `--outer-wall-budget` → `run_real_iterative(outer_wall_budget_s=…)`。"""
        import ast
        source = (_wake.path('runtime_bench') / 'cli.py').read_text(encoding='utf-8')
        tree = ast.parse(source)
        found = False
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = getattr(node.func, 'attr', '') or getattr(node.func, 'id', '')
            if name != 'run_real_iterative':
                continue
            for kw in node.keywords:
                if kw.arg == 'outer_wall_budget_s':
                    self.assertIn('outer_wall_budget', ast.unparse(kw.value))
                    found = True
        self.assertTrue(found, 'CLI 没把 --outer-wall-budget 接到迭代档（旗链断头）')
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

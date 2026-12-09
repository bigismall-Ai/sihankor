"""bench 冒烟缺口修复批（smoke 2026-12-03T141721Z 三处实锤）——考题先写后码。

本件是**考题先写后码**的落点：先跑红，再修实现转绿。四处考题：

  ① prepare git 起点：local-venv 形 file:// 本地件靶场——prepare 后
     `repo/.git` 在场、`git rev-parse HEAD` 可用、工作树干净（判卷对账门）、
     prepared state／meta 记 `git_base_commit`、二次 prepare 幂等（同 sha）。
     冒烟实锤：拷贝出来的靶场无 .git → 引擎开档走拷贝路 → 会话无 base_commit
     → 交付闸 present 永远对不了账 → 模型 29 轮白干、awaiting_input、无成绩。
  ② present 对账：照引擎开档形（clone＋起分支）在会话工作区改文件，交付闸
     `present` 对着 prepared 的 git 起点提交能过（proof="git-verified"）。
  ③ 真跑开档基线：local-venv 形会话基线取 prepared state 的
     `git_base_commit`（无则回退旧口径）；remote-docker 形一字不改（取不到）。
  ④ scorecard replay：覆盖不足 ⇒ score=null——CLI 回放不再
     `TypeError: unsupported format string passed to NoneType.__format__`，
     人面打印「未出分」，JSON 里 score 如实 null、score_status
     =insufficient_judge_coverage。冒烟实锤：smoke 账 replay 直接崩。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations
import desk_wake as _wake
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from bench import bank as bankmod
from bench import cli as climod
from bench import runner as runnermod
REPO = _wake.project_dir(Path(__file__))
RUNTIME = _wake.path('engine_runtime')
BANK_PATH = _wake.path('runtime_bench') / 'bank.toml'
MINIMAL_BANK = '[bank]\nid = "probe-bank"\nruling = "bench-law"\n\n[schema]\ncategories = ["bugfix_nodes", "bugfix", "gui_web", "recreate"]\nenv_forms = ["local-venv", "remote-docker"]\ngates = ["nodes_pass", "command"]\nsource_fields = ["origin", "license", "fingerprint"]\ngate_params = { nodes_pass = ["fail_to_pass"], command = ["accept_cmds"] }\nenv_params = { local-venv = ["repo_url", "base_commit", "install_cmd"], remote-docker = ["host", "image"] }\ncategory_map = { bugfix_nodes = "bugfix_nodes", bugfix = "bugfix", gui_web = "gui_web", recreate = "task.recreate" }\n\n[run]\nmax_tokens = 0\nmax_rounds = 0\nscorecard_fields = ["question", "round", "tokens", "tokens_in", "tokens_out", "verdict", "source", "wall_seconds", "session_id", "diff", "reason", "abort_kind", "ts"]\nabort_kinds = ["crash", "guardrail", "copy_pollution"]\nskip_terminals = ["pending", "awaiting_input"]\nverdicts = ["pass", "fail", "aborted", "rejected", "pending", "awaiting_input"]\n\n[terminals]\nstates = { pending = "pending", awaiting_input = "pending_input" }\n'

def _py_ver() -> str:
    return f'{sys.version_info.major}.{sys.version_info.minor}'

def _git(repo: Path, *argv: str) -> subprocess.CompletedProcess:
    return subprocess.run(['git', *argv], cwd=str(repo), capture_output=True, text=True, timeout=120)

def _make_fixture(src: Path) -> Path:
    """造一个 file:// 本地件（无 .git——冒烟里 slugify 靶场的原样）。"""
    (src / 'toolkit').mkdir(parents=True, exist_ok=True)
    (src / 'toolkit' / '__init__.py').write_text('', encoding='utf-8')
    (src / 'toolkit' / 'calc.py').write_text('def add(a, b):\n    return a - b   # BUG：这里应该是加法\n', encoding='utf-8')
    (src / 'README.md').write_text('探针本地件\n', encoding='utf-8')
    return src
PROBE_QUESTION = '[question]\nid = "probe/one"\nsource = { origin = "self:probe", license = "MIT", fingerprint = "sha256:deadbeef" }\ncategory = "recreate"\nenabled = true\n\n[question.judge]\ngate = "command"\naccept_cmds = ["{python} -m pytest tests/test_calc.py -q"]\n\n[question.env]\nform = "local-venv"\nrepo_url = "file://{fixture}"\nbase_commit = "{base_commit}"\ninstall_cmd = "true"\npython = "{pyver}"\n\n[task]\ntext = "探针题面"\n\n[material]\ntest_patch = "gold/self/slugify/solution/tests/test_slugify.py"\ntest_path = "tests/test_slugify.py"\n'

def _write_bank(tmp: Path, fixture: Path) -> Path:
    """写临时题库（册子＋题目册），file:// 指向临时本地件。"""
    book_dir = tmp / 'questions'
    book_dir.mkdir(parents=True, exist_ok=True)
    body = PROBE_QUESTION.replace('{fixture}', str(fixture)).replace('{base_commit}', 'sha256:' + '0' * 64).replace('{pyver}', _py_ver())
    (book_dir / 'probe.toml').write_text(body, encoding='utf-8')
    path = tmp / 'bank.toml'
    path.write_text(MINIMAL_BANK + '\n[[question]]\nid = "probe/one"\nbook = "questions/probe.toml"\n', encoding='utf-8')
    return path

class PrepareGitBase(unittest.TestCase):
    """① prepare 对 local-venv 靶场统一保 git 仓＋起点提交（幂等）。"""

    def setUp(self):
        self._old_root = os.environ.get(runnermod.ROOT_ENV)
        self._tmp = tempfile.TemporaryDirectory(prefix='bench-gitbase-')
        root = Path(self._tmp.name)
        os.environ[runnermod.ROOT_ENV] = str(root / 'benchroot')
        self.root = root
        self.fixture = _make_fixture(root / 'fixture')
        self.bank_path = _write_bank(root / 'bankdir', self.fixture)
        self.bank = bankmod.load_bank(self.bank_path)
        self.target = runnermod.range_dir('probe/one')
        self.repo = self.target / 'repo'

    def tearDown(self):
        if self._old_root is None:
            os.environ.pop(runnermod.ROOT_ENV, None)
        else:
            os.environ[runnermod.ROOT_ENV] = self._old_root
        self._tmp.cleanup()

    def test_prepare_local_file_source_builds_git_base(self):
        out = runnermod.prepare(self.bank, 'probe/one')
        self.assertEqual(out.get('status'), 'ok', out)
        self.assertTrue((self.repo / '.git').exists(), 'prepare 后靶场必须是 git 仓（冒烟实锤：无 .git＝present 永远对不了账）')
        head = _git(self.repo, 'rev-parse', 'HEAD')
        self.assertEqual(head.returncode, 0, head.stderr)
        base = head.stdout.strip()
        self.assertTrue(base, 'git rev-parse HEAD 要给得出起点提交')
        dirty = _git(self.repo, 'status', '--porcelain')
        self.assertEqual(dirty.stdout.strip(), '', dirty.stdout)
        self.assertTrue((self.repo / 'tests' / 'test_slugify.py').is_file())
        in_tree = _git(self.repo, 'ls-tree', '-r', '--name-only', 'HEAD')
        self.assertIn('tests/test_slugify.py', in_tree.stdout)
        self.assertIn('toolkit/calc.py', in_tree.stdout)
        state = runnermod._read_state(self.target)
        self.assertEqual(state.get('git_base_commit'), base)
        meta = json.loads((self.target / 'meta.json').read_text(encoding='utf-8'))
        self.assertEqual(meta.get('git_base_commit'), base)

    def test_prepare_idempotent_reuses_base_commit(self):
        first = runnermod.prepare(self.bank, 'probe/one')
        self.assertEqual(first.get('status'), 'ok', first)
        base1 = runnermod._read_state(self.target).get('git_base_commit')
        second = runnermod.prepare(self.bank, 'probe/one')
        self.assertEqual(second.get('status'), 'ok', second)
        base2 = runnermod._read_state(self.target).get('git_base_commit')
        self.assertTrue(base1 and base2)
        self.assertEqual(base1, base2, '二次 prepare 要复用同一枚起点提交（幂等）')

    def test_prepare_clone_path_records_git_base(self):
        seed = _make_fixture(self.root / 'seed')
        _git(seed, 'init', '-q')
        _git(seed, 'add', '-A')
        _git(seed, '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-qm', 'seed')
        seed_sha = _git(seed, 'rev-parse', 'HEAD').stdout.strip()
        bare = self.root / 'remote.git'
        _git(seed, 'clone', '-q', '--bare', str(seed), str(bare))
        body = PROBE_QUESTION.replace('{fixture}', '').replace('repo_url = "file://"', f'repo_url = "{bare}"').replace('{base_commit}', seed_sha).replace('{pyver}', _py_ver())
        book = self.bank_path.parent / 'questions' / 'probe.toml'
        book.write_text(body, encoding='utf-8')
        bank = bankmod.load_bank(self.bank_path)
        out = runnermod.prepare(bank, 'probe/one', force=True)
        self.assertEqual(out.get('status'), 'ok', out)
        head = _git(self.repo, 'rev-parse', 'HEAD')
        self.assertEqual(head.returncode, 0)
        state = runnermod._read_state(self.target)
        self.assertEqual(state.get('git_base_commit'), head.stdout.strip())
        self.assertEqual(state.get('git_base_commit'), seed_sha, 'clone 路起点＝checkout 的题目基底提交')

class PresentReconciliation(unittest.TestCase):
    """② 照引擎开档形建会话工作区——交付闸 present 对 prepared 起点能过。"""

    def setUp(self):
        PrepareGitBase.setUp(self)

    def tearDown(self):
        PrepareGitBase.tearDown(self)

    def test_present_passes_against_prepared_git_base(self):
        from sihruntime import devices
        out = runnermod.prepare(self.bank, 'probe/one')
        self.assertEqual(out.get('status'), 'ok', out)
        base = runnermod._read_state(self.target).get('git_base_commit')
        self.assertTrue(base)
        work = self.root / 'work'
        _git(self.root, 'clone', '-q', str(self.repo), str(work))
        _git(work, 'config', 'user.name', 'probe')
        _git(work, 'config', 'user.email', 'probe@localhost')
        _git(work, 'checkout', '-q', '-b', 'sih/probe')
        (work / 'toolkit' / 'calc.py').write_text('def add(a, b):\n    return a + b\n', encoding='utf-8')
        (work / 'toolkit' / 'slugify.py').write_text('def slugify(t):\n    return "zhong-wen-biao-ti"\n', encoding='utf-8')
        row = devices.present(work, [{'path': 'toolkit/calc.py', 'kind': 'modified'}, {'path': 'toolkit/slugify.py', 'kind': 'created'}], note='冒烟修复批考题', base_commit=base)
        self.assertEqual(row.get('presented'), 2, row)
        self.assertEqual(row.get('unmatched'), [], row)

class SessionBaseHelper(unittest.TestCase):
    """③ 真跑开档基线：local-venv 取 prepared git_base_commit；remote-docker 不取。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix='bench-sessionbase-')
        self.target = Path(self._tmp.name) / 'range'

    def tearDown(self):
        self._tmp.cleanup()

    def test_local_venv_reads_prepared_git_base(self):
        self.target.mkdir(parents=True)
        runnermod._write_state(self.target, {'git_base_commit': 'abc123'})
        self.assertEqual(runnermod._prepared_git_base(self.target, 'local-venv'), 'abc123')

    def test_local_venv_falls_back_empty(self):
        self.target.mkdir(parents=True)
        self.assertEqual(runnermod._prepared_git_base(self.target, 'local-venv'), '')

    def test_remote_docker_never_reads_it(self):
        self.target.mkdir(parents=True)
        runnermod._write_state(self.target, {'git_base_commit': 'abc123'})
        self.assertEqual(runnermod._prepared_git_base(self.target, 'remote-docker'), '')
        self.assertEqual(runnermod._prepared_git_base(self.target, ''), '')

    def test_accumulation_refreshes_git_base_state(self):
        repo = self.target / 'repo'
        repo.mkdir(parents=True)
        _git(repo, 'init', '-q')
        (repo / 'a.txt').write_text('one\n', encoding='utf-8')
        _git(repo, 'add', '-A')
        _git(repo, '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-qm', 'bench base (prepared)')
        base1 = _git(repo, 'rev-parse', 'HEAD').stdout.strip()
        runnermod._write_state(self.target, {'git_base_commit': base1})
        (repo / 'a.txt').write_text('one\ntwo\n', encoding='utf-8')
        _git(repo, '-c', 'user.name=bench-iter', '-c', 'user.email=bench@iter', 'commit', '-qam', 'bench 打回累积（attempt 1）')
        base2 = _git(repo, 'rev-parse', 'HEAD').stdout.strip()
        self.assertNotEqual(base1, base2)
        runnermod._refresh_git_base_state(self.target, repo)
        self.assertEqual(runnermod._read_state(self.target).get('git_base_commit'), base2)
        runnermod._write_state(self.target, {})
        runnermod._refresh_git_base_state(self.target, repo)
        self.assertEqual(runnermod._read_state(self.target).get('git_base_commit', ''), '')
SCORE_ROW = {'question': 'probe/one', 'round': 1, 'tokens': 100, 'tokens_in': 60, 'tokens_out': 40, 'verdict': 'fail', 'source': 'self:probe', 'wall_seconds': 1.0, 'session_id': 'sprobe', 'diff': '', 'reason': '考题行', 'abort_kind': None, 'ts': '2026-12-03T22:00:00+0800'}

class ReplayNoneScore(unittest.TestCase):
    """④ 覆盖不足 ⇒ score=null——CLI 回放不崩、人面「未出分」、JSON score null。"""

    def setUp(self):
        self._old_root = os.environ.get(runnermod.ROOT_ENV)
        self._tmp = tempfile.TemporaryDirectory(prefix='bench-replay-')
        root = Path(self._tmp.name)
        os.environ[runnermod.ROOT_ENV] = str(root / 'benchroot')
        self.root = root
        bank_path = root / 'bank.toml'
        book_dir = root / 'questions'
        book_dir.mkdir(parents=True, exist_ok=True)
        (book_dir / 'probe.toml').write_text(PROBE_QUESTION.replace('{fixture}', str(root / 'fixture')).replace('{base_commit}', 'sha256:' + '0' * 64).replace('{pyver}', _py_ver()), encoding='utf-8')
        bank_path.write_text(MINIMAL_BANK + '\n[[question]]\nid = "probe/one"\nbook = "questions/probe.toml"\n', encoding='utf-8')
        self.bank_path = bank_path
        ledger = runnermod.scorecard_path(None)
        ledger.parent.mkdir(parents=True, exist_ok=True)
        with ledger.open('a', encoding='utf-8') as fh:
            fh.write(json.dumps(SCORE_ROW, ensure_ascii=False) + '\n')

    def tearDown(self):
        if self._old_root is None:
            os.environ.pop(runnermod.ROOT_ENV, None)
        else:
            os.environ[runnermod.ROOT_ENV] = self._old_root
        self._tmp.cleanup()

    def _replay(self) -> tuple[int, str]:
        lines: list[str] = []
        code = climod.main(['--bank', str(self.bank_path), 'scorecard', '--replay'], out=lines.append)
        text = ''.join((ln + '\n' for ln in lines))
        return (code, text)

    def test_replay_does_not_crash_on_null_score(self):
        code, text = self._replay()
        self.assertNotIn('TypeError', text, text)
        self.assertIn('未出分', text, text)

    def test_json_keeps_score_null_with_status(self):
        code, text = self._replay()
        rows = [ln for ln in text.splitlines() if ln.strip().startswith('{')]
        self.assertTrue(rows, '末行要出单行 JSON')
        payload = json.loads(rows[-1])
        self.assertIsNone(payload['detail'].get('score'), 'JSON 里 score 如实 null')
        self.assertEqual(payload['detail'].get('score_status'), 'insufficient_judge_coverage')

    def test_replay_scored_path_still_formats(self):
        cov = runnermod.coverage_ledger_path(None)
        cov.parent.mkdir(parents=True, exist_ok=True)
        with cov.open('a', encoding='utf-8') as fh:
            fh.write(json.dumps({'score_ref': runnermod.score_ref_of(SCORE_ROW), 'coverage_class': 'judged'}, ensure_ascii=False) + '\n')
        code, text = self._replay()
        self.assertNotIn('TypeError', text, text)
        self.assertIn('0.0000', text, text)
        rows = [ln for ln in text.splitlines() if ln.strip().startswith('{')]
        payload = json.loads(rows[-1])
        self.assertEqual(payload['detail'].get('score_status'), 'scored')
        self.assertIsNotNone(payload['detail'].get('score'))
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'target': 'engine/runtime/bench/tests/properties/test_bench_prepare_git_base.py', 'env': {}, 'ledger': 'sandbox'}

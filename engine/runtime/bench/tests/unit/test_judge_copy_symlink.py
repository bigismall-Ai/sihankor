"""判卷副本保留 symlink——考卷（先红后绿）。

Bug（swe-lite 全量首分跑批实证）：`_copy_repo` 的 shutil.copytree 没带
symlinks=True → Python 默认把 symlink 解引用成普通文件 → pylint 仓测试树的
symlink 夹具（tests/functional/s/symlink/_binding/__init__.py 等，git 里记为
symlink 类型）复制后成 typechange → `git status --porcelain` 报 ` T` →
判卷副本干净门 fail-closed 拒判——pylint 三题（6506/7993/7114）全部误拒
「rejected：判卷副本污染：副本工作树不干净」。

selfcheck 为何没抓住（真根因，机械复现坐实）：`selfcheck_one` 三臂直调
`judgemod.judge`，**不走判卷路径的副本干净门**（`_judge_model_patch` 里
`_git_porcelain(work)` 那道）；symlink 解引用只脏 git 元数据（typechange）、
不脏内容（解引用后的文件与目标逐字节一致），判据照跑全绿 → 自验绿而判卷拒。
不是「rejected 被吞」——selfcheck 根本不产 rejected 态；是「判卷装了门、
selfcheck 没装同款门」。修法：selfcheck 与判卷同口径——副本脏即 fail-closed
（verdict=fail、reason 点名「判卷副本污染」），不再吞。

考题三组：
  ① symlink 夹具假仓：`_copy_repo` 复制 → 副本 porcelain 空且 symlink 仍是
     symlink（`os.path.islink`）；
  ② 真靶场复现：pylint-7114 仓（generated/ 只读；缺场跳过，不因靶场不在场
     而不稳）→ 副本 porcelain 空；
  ③ selfcheck 口径：注入解引用污染 → selfcheck 必 fail 且点名「判卷副本污染」
     （不得吞）；symlink 夹具仓真跑 selfcheck 三向 → 金标→pass／无补丁→fail／
     错补丁→fail，三臂判据态 ∈ {pass, fail}（不得是 rejected——那是判卷路径的
     拒判态，自验面复现它＝又开了新洞）。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations
import desk_wake as _wake
import desk_gateway as _desk
import json
import os
import pathreg
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from bench import runner as runnermod
REPO = _wake.project_dir(Path(__file__))
RUNTIME = _wake.path('engine_runtime')
PYLINT_7114_REPO = REPO / 'generated' / 'bench' / 'ranges' / 'swe-lite__pylint-dev__pylint-7114' / 'repo'

def _run_git(cwd: Path, *args: str) -> None:
    subprocess.run(['git', '-C', str(cwd), *args], check=True, capture_output=True, text=True)

def _symlink_repo(root: Path) -> Path:
    """symlink 夹具假仓：普通文件＋指向它的 symlink，一并提交进 git。"""
    root.mkdir(parents=True, exist_ok=True)
    _run_git(root, 'init', '-q')
    (root / 'README.md').write_text('probe\n', encoding='utf-8')
    pkg = root / 'pkg'
    pkg.mkdir()
    (pkg / 'target.py').write_text('VALUE = 1\n', encoding='utf-8')
    os.symlink('target.py', pkg / 'link.py')
    _run_git(root, 'add', '-A')
    _run_git(root, '-c', 'user.email=bench@example.com', '-c', 'user.name=bench', 'commit', '-q', '-m', 'symlink fixture')
    return root

def _dereferencing_copy(repo: Path, dest: Path) -> None:
    """旧版 `_copy_repo` 原样（无 symlinks=True）——解引用污染注入器（考题夹具）。"""
    shutil.copytree(repo, dest, ignore=shutil.ignore_patterns('__pycache__', '.pytest_cache', '*.pyc'))

class CopyRepoKeepsSymlink(unittest.TestCase):
    """① 副本必须 git 干净（无 typechange）且 symlink 夹具原样保留。"""

    def test_copy_leaves_porcelain_empty_and_symlink_intact(self):
        with tempfile.TemporaryDirectory() as td:
            src = _symlink_repo(Path(td) / 'src')
            self.assertEqual(runnermod._git_porcelain(src), '')
            self.assertTrue((src / 'pkg' / 'link.py').is_symlink())
            work = Path(td) / 'judge'
            runnermod._copy_repo(src, work)
            self.assertEqual(runnermod._git_porcelain(work), '', '副本工作树必须干净（` T`＝symlink 被解引用成 typechange）')
            link = work / 'pkg' / 'link.py'
            self.assertTrue(link.is_symlink(), 'symlink 夹具被解引用成普通文件')
            self.assertTrue(link.is_file(), 'symlink 指向的目标要在（悬空不算过）')

class CopyPylintRangeStaysClean(unittest.TestCase):
    """② pylint-7114 仓复制后 porcelain 必须空——判卷不会再因 typechange 拒判。"""

    def test_pylint_7114_copy_is_clean(self):
        if not PYLINT_7114_REPO.is_dir():
            self.skipTest('pylint-7114 靶场不在场（先跑 `sih bench prepare`）：跳过')
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / 'judge'
            runnermod._copy_repo(PYLINT_7114_REPO, work)
            self.assertEqual(runnermod._git_porcelain(work), '', '副本工作树必须干净（` T`＝symlink 被解引用成 typechange，判卷会拒：rejected 判卷副本污染）')
BUGGY_CALC = 'def add(a, b):\n    return a - b   # BUG：这里应该是加法\n'
FIXED_CALC = 'def add(a, b):\n    return a + b\n'
TEST_CALC = "import unittest\n\nfrom calc import add\n\n\nclass TestAdd(unittest.TestCase):\n    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n\n\nif __name__ == '__main__':\n    unittest.main()\n"

class _ProbeQuestion:
    """selfcheck_one 会问到的最小题目面（env／material／judge 三段）。"""
    id = 'probe/symlink'

    def __init__(self) -> None:
        self.env = {'form': 'local-venv'}
        self.material = {'gold_dir': 'gold/symlink-probe'}
        self.judge = {'gate': 'nodes_pass', 'fail_to_pass': ['test_calc.py::TestAdd::test_add']}
        self.task_text = '探针题面'
        self.category = 'bugfix_nodes'

class _ProbeBank:
    """假题库：只会答那一道探针题。"""

    def question(self, qid: str) -> _ProbeQuestion:
        if qid != _ProbeQuestion.id:
            raise KeyError(qid)
        return _ProbeQuestion()

def _selfcheck_fixture(tmp: Path) -> dict:
    """搭 selfcheck 假靶场：带 bug＋单测＋symlink 夹具的 git 仓＋金标目录。

    返回 {"root": SIH_BENCH_ROOT, "material": BENCH_DIR}（两个口都要指到临时面）。
    """
    src = _symlink_repo(tmp / 'seed')
    (src / 'calc.py').write_text(BUGGY_CALC, encoding='utf-8')
    (src / 'test_calc.py').write_text(TEST_CALC, encoding='utf-8')
    _run_git(src, 'add', '-A')
    _run_git(src, '-c', 'user.email=bench@example.com', '-c', 'user.name=bench', 'commit', '-q', '-m', 'bug + test')
    repo = tmp / 'root' / 'ranges' / 'probe__symlink' / 'repo'
    shutil.copytree(src, repo, symlinks=True)
    gold = tmp / 'material' / 'gold' / 'symlink-probe'
    gold.mkdir(parents=True)
    (gold / 'calc.py').write_text(FIXED_CALC, encoding='utf-8')
    return {'root': tmp / 'root', 'material': tmp / 'material'}

#: 探针题库（judge 三向自检的合成册；字段闭集照 bench 装载面）
_PROBE_BANK = '[bank]\nid = "probe-bank"\nruling = "bench-law"\n\n[schema]\ncategories = ["bugfix_nodes", "bugfix", "gui_web", "recreate"]\nenv_forms = ["local-venv", "remote-docker"]\ngates = ["nodes_pass", "command"]\nsource_fields = ["origin", "license", "fingerprint"]\ngate_params = { nodes_pass = ["fail_to_pass"], command = ["accept_cmds"] }\nenv_params = { local-venv = ["repo_url", "base_commit", "install_cmd"], remote-docker = ["host", "image"] }\ncategory_map = { bugfix_nodes = "bugfix_nodes", bugfix = "bugfix", gui_web = "gui_web", recreate = "task.recreate" }\n\n[run]\nmax_tokens = 1500000\nmax_rounds = 60\nscorecard_fields = ["question", "round", "tokens", "tokens_in", "tokens_out", "verdict", "source", "wall_seconds", "session_id", "diff", "reason", "abort_kind", "ts"]\nabort_kinds = ["crash", "guardrail", "copy_pollution"]\nskip_terminals = []\nverdicts = ["pass", "fail", "aborted", "rejected", "pending", "awaiting_input"]\n\n[terminals]\nstates = { pending = "pending", awaiting_input = "pending_input" }\n'
_PROBE_BOOK = '[question]\nid = "probe/symlink"\nsource = { origin = "self:probe-symlink", license = "MIT", fingerprint = "sha256:deadbeef" }\ncategory = "bugfix_nodes"\nenabled = true\n\n[question.judge]\ngate = "nodes_pass"\nfail_to_pass = ["test_calc.py::TestAdd::test_add"]\n\n[question.env]\nform = "local-venv"\nrepo_url = "file:///probe/symlink"\nbase_commit = "0000000000000000000000000000000000000000"\ninstall_cmd = "true"\n\n[task]\ntext = "探针题面"\n\n[material]\ngold_dir = "gold/symlink-probe"\n'

def _judge_sandbox(root: Path) -> dict:
    """造 judge 三向沙箱（树外）：一次性共享克隆（代码＋登记面）＋靶场＋金标＋探针题库。

    数据位全落在 ``bench_data``（datasets/bench）与 ``bench_generated_compat``
    （generated/bench）两键解析到的位；不设 ``SIH_BENCH_ROOT``、不 patch 老 seam。
    """
    sha = subprocess.run(['git', '-C', str(REPO), 'rev-parse', 'HEAD'], check=True,
                         capture_output=True, text=True).stdout.strip()
    subprocess.run(['git', 'clone', '--quiet', '--shared', '--no-checkout', str(REPO), str(root)],
                   check=True, capture_output=True, text=True)
    subprocess.run(['git', '-C', str(root), 'checkout', '--quiet', '--detach', sha],
                   check=True, capture_output=True, text=True)
    src = _symlink_repo(root / 'seed')
    (src / 'calc.py').write_text(BUGGY_CALC, encoding='utf-8')
    (src / 'test_calc.py').write_text(TEST_CALC, encoding='utf-8')
    _run_git(src, 'add', '-A')
    _run_git(src, '-c', 'user.email=bench@example.com', '-c', 'user.name=bench', 'commit', '-q', '-m', 'bug + test')
    reg = pathreg.Registry(root)
    repo = reg.path('bench_generated_compat') / 'ranges' / 'probe__symlink' / 'repo'
    repo.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, repo, symlinks=True)
    gold = reg.path('bench_data') / 'gold' / 'symlink-probe'
    gold.mkdir(parents=True, exist_ok=True)
    (gold / 'calc.py').write_text(FIXED_CALC, encoding='utf-8')
    bankdir = root / 'bankdir'
    bankdir.mkdir()
    (bankdir / 'question.toml').write_text(_PROBE_BOOK, encoding='utf-8')
    bank = bankdir / 'bank.toml'
    bank.write_text(_PROBE_BANK + '\n[[question]]\nid = "probe/symlink"\nbook = "question.toml"\n', encoding='utf-8')
    return {'root': root, 'bank': bank}

def _desk_selfcheck(sandbox: Path, bank: Path) -> dict:
    """经总台把沙箱根作为项目目录起 ``bench selfcheck``，回探针那一行（判据态照读）。"""
    envelope = _desk.spawn({'tool': 'bench',
                            'argv': ['--bank', str(bank), 'selfcheck', '--id', 'probe/symlink'],
                            'project_dir': str(sandbox),
                            'env': {'SIH_BENCH_ROOT': None},
                            'timeout': 300})
    if envelope.get('status') != 'ok':
        raise AssertionError(f'总台没转成（{envelope.get("status")}）：{envelope.get("reason")}')
    device = envelope.get('device_envelope') or {}
    rows = (device.get('detail') or {}).get('rows') or []
    if not rows:
        raise AssertionError(f'bench selfcheck 没出行：{envelope}')
    return rows[0]

class SelfcheckHonorsCopyCleanlinessGate(unittest.TestCase):
    """③ selfcheck 与判卷同口径：副本脏 → 必 fail 且点名，不得吞。"""

    def test_dirty_copy_fails_closed_with_reason(self):
        """注入解引用污染（旧版 copytree）→ selfcheck verdict=fail、reason 点名。

        判卷路径遇此污染会拒判（rejected）；自验不得比判卷宽松——同款污染
        在自验面必须显式红（fail＋点名），而不是判据照跑全绿吞掉。
        """
        with tempfile.TemporaryDirectory() as td:
            fx = _selfcheck_fixture(Path(td))
            with mock.patch.dict(os.environ, {'SIH_BENCH_ROOT': str(fx['root'])}), mock.patch.object(runnermod, 'BENCH_DIR', fx['material']), mock.patch.object(runnermod, '_copy_repo', side_effect=_dereferencing_copy):
                out = runnermod.selfcheck_one(_ProbeBank(), _ProbeQuestion.id)
        self.assertEqual(out['verdict'], 'fail', out)
        self.assertIn('判卷副本污染', str(out.get('reason')), out)

    def test_symlink_fixture_repo_selfcheck_three_way(self):
        """symlink 夹具仓三向自验：金标→pass／无补丁→fail／错补丁→fail。

        三臂判据态只许 pass/fail——不得是 rejected（那是判卷路径的拒判态，
        自验面复现它＝副本脏被当成了题没做对）。
        """
        with tempfile.TemporaryDirectory() as td:
            fx = _judge_sandbox(Path(td) / 'sandbox')
            out = _desk_selfcheck(fx['root'], fx['bank'])
        self.assertEqual(out['verdict'], 'pass', out)
        self.assertTrue(out['gold_pass'], out)
        self.assertTrue(out['nopatch_fail'], out)
        self.assertTrue(out['wrongpatch_fail'], out)
        self.assertEqual(out['gold']['verdict'], 'pass', out)
        self.assertEqual(out['nopatch']['verdict'], 'fail', out)
        self.assertEqual(out['wrong']['verdict'], 'fail', out)
        for arm in ('gold', 'nopatch', 'wrong'):
            self.assertIn(out[arm]['verdict'], ('pass', 'fail'), f'{arm} 臂判据态越闭集（不得是 rejected）：{out[arm]}')
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

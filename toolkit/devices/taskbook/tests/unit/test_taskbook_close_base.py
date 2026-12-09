"""收稿比较基线闸（P-225 纠正）：正常分支对 master，已合并旧活才按建场基线补办。"""
from __future__ import annotations
import desk_wake as _wake
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
import taskbook
REPO = _wake.project_dir(Path(__file__))

def _git(repo: Path, *args: str) -> str:
    p = subprocess.run(['git', '-C', str(repo), *args], capture_output=True, text=True, check=True)
    return p.stdout.strip()

class CloseBaseFor(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name) / 'repo'
        self.repo.mkdir()
        _git(self.repo, 'init', '-q', '-b', 'master')
        _git(self.repo, 'config', 'user.email', 'tb-base@test.local')
        _git(self.repo, 'config', 'user.name', 'tb-base')
        (self.repo / 'work.txt').write_text('base\n', encoding='utf-8')
        _git(self.repo, 'add', '-A')
        _git(self.repo, 'commit', '-q', '-m', 'base')
        self.base = _git(self.repo, 'rev-parse', 'HEAD')
        _git(self.repo, 'checkout', '-q', '-b', 'law/feature')
        (self.repo / 'work.txt').write_text('feature\n', encoding='utf-8')
        _git(self.repo, 'commit', '-q', '-am', 'feature')
        _git(self.repo, 'checkout', '-q', 'master')
        (self.repo / 'other.txt').write_text('master advanced\n', encoding='utf-8')
        _git(self.repo, 'add', '-A')
        _git(self.repo, 'commit', '-q', '-m', 'master advanced')
        self.master = _git(self.repo, 'rev-parse', 'HEAD')

    def tearDown(self):
        self.tmp.cleanup()

    def test_unmerged_branch_compares_to_master_not_dispatch_base(self):
        got = taskbook.close_base_for(base='master', branch='law/feature', lease_base=self.base, already_collected=False, repo=self.repo)
        self.assertEqual(got, 'master', '正常未合并分支被错误地按建场基线收稿')

    def test_merged_old_branch_regularizes_from_dispatch_base(self):
        _git(self.repo, 'merge', '--no-ff', '-m', 'merge feature', 'law/feature')
        got = taskbook.close_base_for(base='master', branch='law/feature', lease_base=self.base, already_collected=False, repo=self.repo)
        self.assertEqual(got, self.base, '已合并旧活未按建场基线补办')

    def test_already_collected_stays_on_master(self):
        _git(self.repo, 'merge', '--no-ff', '-m', 'merge feature', 'law/feature')
        got = taskbook.close_base_for(base='master', branch='law/feature', lease_base=self.base, already_collected=True, repo=self.repo)
        self.assertEqual(got, 'master', '重收路径被误改成补办基线')
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'target': 'toolkit/devices/taskbook/tests/unit/test_taskbook_close_base.py', 'env': {}, 'ledger': 'sandbox'}

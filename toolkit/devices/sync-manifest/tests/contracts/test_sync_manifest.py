"""批 b58：同步对表器（py/sync_manifest.py）考题——正例＋三类有牙，全离线 mock。

钉六件事（FB-003 执行面；工作单 WORKORDER-b58.md §② 照 b52 有牙形制）：
  一 正例（清单与 git diff 全集一致）→ 绿，且出 scp 清单＋md5 校验清单；
  二 有牙·缺件（清单少一件）→ 红，点名缺哪件；
  三 有牙·多件（清单多一件 HEAD diff 里没有）→ 红，点名多哪件；
  四 有牙·路径拼错（显式目标 ≠ 机械推导 dest-root/rel）→ 红，给出推导值；
  五 相对路径形不合（绝对路径／..／非规范形）→ 红；
  六 工作区≠HEAD（未提交改动）→ 红，逐件点名。

全部考题住临时 git 仓（tempfile + git init + 两笔提交），不碰真仓历史、零网络。
"""
from __future__ import annotations
import desk_wake as _wake
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
REPO = _wake.project_dir(Path(__file__))
TOOL = _wake.path('file_py_sync_manifest_py')

def _git(root: Path, *args: str) -> None:
    r = subprocess.run(['git', '-C', str(root), *args], capture_output=True, text=True)
    if r.returncode != 0:
        raise AssertionError(f'git {args} 失败：{r.stderr.strip()}')

class SyncManifestExam(unittest.TestCase):

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix='sync-manifest-mock-')
        self.root = Path(self._tmp.name)
        _git(self.root, 'init', '-q', '-b', 'main')
        _git(self.root, 'config', 'user.email', 'mock@example.invalid')
        _git(self.root, 'config', 'user.name', 'mock')
        (self.root / 'runtime').mkdir()
        (self.root / 'runtime' / 'engine.py').write_text('v1\n', encoding='utf-8')
        (self.root / 'core').mkdir()
        (self.root / 'core' / 'law.toml').write_text('a=1\n', encoding='utf-8')
        (self.root / 'core' / 'gone.toml').write_text('bye\n', encoding='utf-8')
        _git(self.root, 'add', '-A')
        _git(self.root, 'commit', '-q', '-m', 'baseline')
        (self.root / 'runtime' / 'engine.py').write_text('v2\n', encoding='utf-8')
        (self.root / 'runtime' / 'tests').mkdir()
        (self.root / 'runtime' / 'tests' / 'test_new.py').write_text('ok\n', encoding='utf-8')
        _git(self.root, 'add', '-A')
        _git(self.root, 'commit', '-q', '-m', 'head')
        _git(self.root, 'rm', '-q', 'core/gone.toml')
        _git(self.root, 'commit', '-q', '-m', 'drop gone')
        self.baseline = 'HEAD~2'
        self.diff_set = ['core/gone.toml', 'runtime/engine.py', 'runtime/tests/test_new.py']
        self.manifest = self.root / 'manifest.txt'

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _run(self, manifest_text: str, *extra: str):
        self.manifest.write_text(manifest_text, encoding='utf-8')
        argv = [sys.executable, str(TOOL), str(self.root), '--baseline', self.baseline, '--manifest', str(self.manifest), '--dest-root', '/srv/siagent/engine', *extra]
        return subprocess.run(argv, capture_output=True, text=True)

    def _json_last(self, proc: subprocess.CompletedProcess) -> dict:
        lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
        self.assertTrue(lines, 'stdout 空（非预期）')
        return json.loads(lines[-1])

    def test_positive_green_with_scp_and_md5(self) -> None:
        proc = self._run('\n'.join(self.diff_set) + '\n')
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        doc = self._json_last(proc)
        self.assertEqual(doc['status'], 'ok')
        self.assertEqual(doc['detail']['missing'], [])
        self.assertEqual(doc['detail']['extra'], [])
        self.assertEqual(doc['detail']['deleted'], ['core/gone.toml'])
        root = self.root.resolve()
        self.assertEqual(doc['detail']['scp'], ['scp "%s/runtime/engine.py" "/srv/siagent/engine/runtime/engine.py"' % root, 'scp "%s/runtime/tests/test_new.py" "/srv/siagent/engine/runtime/tests/test_new.py"' % root])
        self.assertEqual(len(doc['detail']['md5']), 2)
        import hashlib
        for line in doc['detail']['md5']:
            digest, rel = line.split('  ', 1)
            self.assertEqual(digest, hashlib.md5((self.root / rel).read_bytes()).hexdigest())

    def test_tooth_missing_one(self) -> None:
        proc = self._run('runtime/engine.py\nruntime/tests/test_new.py\n')
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        doc = self._json_last(proc)
        self.assertEqual(doc['status'], 'reject')
        self.assertEqual(doc['detail']['missing'], ['core/gone.toml'])
        self.assertIn('清单少一件：HEAD diff 有而清单无——core/gone.toml', doc['detail']['problems'])

    def test_tooth_extra_one(self) -> None:
        proc = self._run('\n'.join(self.diff_set + ['py/no_such_change.py']) + '\n')
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        doc = self._json_last(proc)
        self.assertEqual(doc['status'], 'reject')
        self.assertEqual(doc['detail']['extra'], ['py/no_such_change.py'])
        self.assertIn('清单多一件：清单有而 HEAD diff 无——py/no_such_change.py', doc['detail']['problems'])

    def test_tooth_bad_target(self) -> None:
        proc = self._run('core/gone.toml\nruntime/engine.py -> /srv/siagent/engine/engine/runtime/engine.py\nruntime/tests/test_new.py\n')
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        doc = self._json_last(proc)
        self.assertEqual(doc['status'], 'reject')
        self.assertTrue(any(('目标路径拼接错' in p and '/srv/siagent/engine/runtime/engine.py' in p for p in doc['detail']['problems'])), doc['detail']['problems'])

    def test_tooth_malformed_relpath(self) -> None:
        proc = self._run('core/gone.toml\nruntime/engine.py\nruntime/tests/test_new.py\n/abs/path.py\n')
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        doc = self._json_last(proc)
        self.assertTrue(any(('相对路径形不合' in p for p in doc['detail']['problems'])), doc['detail']['problems'])

    def test_tooth_worktree_drift(self) -> None:
        (self.root / 'runtime' / 'engine.py').write_text('v3-uncommitted\n', encoding='utf-8')
        proc = self._run('\n'.join(self.diff_set) + '\n')
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        doc = self._json_last(proc)
        self.assertTrue(any(('工作区≠HEAD：runtime/engine.py' in p for p in doc['detail']['problems'])), doc['detail']['problems'])
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'target': 'toolkit/devices/sync-manifest/tests/contracts/test_sync_manifest.py', 'env': {}, 'ledger': 'sandbox'}

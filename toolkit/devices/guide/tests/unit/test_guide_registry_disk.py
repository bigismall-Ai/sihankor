"""guide --check 的册盘对表判据自测：三种情形钉死（不在盘／在盘无守卫／在盘有守卫）。

判据住 py/guide.py 的 ``registry_disk_problems``（自报门「册盘对表」那条）：
  1. 登记的 path 在盘上不存在 → 红「注册表指空：在册却不在盘」；
  2. 登记的 path 在盘上存在但没有 ``__main__``／``__name__`` 守卫 → 红「注册表指空：… 丢了 __main__ 守卫」；
  3. 登记的 path 在盘上存在且带守卫（设备面 ``toolkit/devices/*/src/`` 的行属于这一类）→ 不红。

跑法（导入环境由命令给）：
    python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations
import desk_wake as _wake
import sys
import tomllib
import unittest
from pathlib import Path
import guide
REPO = _wake.project_dir(Path(__file__))
_KEY_ROWS = {str(r['id']): r for r in tomllib.loads(_wake.registry_path().read_text(encoding='utf-8'))['paths']}
PY_REL = _wake.rel('toolkit_devices')
DEV_REL = str(_KEY_ROWS['toolkit_devices']['target'])
GUARDED = '"""件头注释。"""\n\nif __name__ == "__main__":\n    print("x")\n'
UNGUARDED = '"""件头注释。"""\n\nprint("x")\n'

class RegistryDiskProblemsTest(unittest.TestCase):
    """三种情形各一例（不弱化检查器：三种情形都钉住）。"""

    def _row(self, path: str) -> dict:
        return {'name': 'probe', 'path': path, 'usage': 'u', 'in_gates': False, 'note': '', 'scope': 'repo'}

    def _sandbox(self, root: Path, *parts: str) -> Path:
        """沙箱里的件位：键表派生的相对串拼根（不写仓内位置字面量）。"""
        return root.joinpath(*parts)

    def test_missing_file_is_red(self):
        """情形一：在册却不在盘 → 红。"""
        problems = guide.registry_disk_problems([self._row(f'{PY_REL}/definitely_absent_cli.py')])
        self.assertTrue(any(('注册表指空' in p and '在册却不在盘' in p for p in problems)), problems)

    def test_on_disk_without_main_guard_is_red(self):
        """情形二：在盘但丢了 __main__ 守卫 → 仍红。"""
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # 产品面 disk_cli_paths 仍扫 py/ 段（沙箱给出该目录，免 iterdir 起不来）。
            (root / _wake.rel('py_face')).mkdir(parents=True, exist_ok=True)
            self._sandbox(root, *PY_REL.split('/')).mkdir(parents=True)
            self._sandbox(root, *PY_REL.split('/'), 'unguarded_cli.py').write_text(UNGUARDED, encoding='utf-8')
            original_root = guide.ROOT
            original_target = guide.declared_target
            guide.ROOT = root
            guide.declared_target = lambda rel: root.joinpath(*rel.split('/'))
            try:
                problems = guide.registry_disk_problems([self._row(f'{PY_REL}/unguarded_cli.py')])
            finally:
                guide.ROOT = original_root
                guide.declared_target = original_target
        self.assertTrue(any(('注册表指空' in p and '__main__' in p for p in problems)), problems)

    def test_on_disk_with_main_guard_is_not_red(self):
        """情形三：在盘且带守卫（设备面行属此类）→ 不红。"""
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / _wake.rel('py_face')).mkdir(parents=True, exist_ok=True)
            self._sandbox(root, *PY_REL.split('/')).mkdir(parents=True)
            self._sandbox(root, *DEV_REL.split('/'), 'probe', 'src').mkdir(parents=True)
            self._sandbox(root, *DEV_REL.split('/'), 'probe', 'src', 'probe_cli.py').write_text(GUARDED, encoding='utf-8')
            original_root = guide.ROOT
            original_target = guide.declared_target
            guide.ROOT = root
            guide.declared_target = lambda rel: root.joinpath(*rel.split('/'))
            try:
                problems = guide.registry_disk_problems([self._row(f'{DEV_REL}/probe/src/probe_cli.py')])
            finally:
                guide.ROOT = original_root
                guide.declared_target = original_target
        self.assertEqual([p for p in problems if '注册表指空' in p], [], problems)

    def test_deleting_on_disk_py_row_is_red(self):
        """负例型一起点：删一条 py 面在册行 → 册盘对表必红「册外有 CLI」。

        这是 check() 负例型一的成立条件——挑的必须是一条盘上真扫得到的行，
        删掉后 on_disk - in_book 非空，registry_disk_problems 才红。
        """
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            py_face = _wake.rel('py_face')
            (root / py_face).mkdir(parents=True, exist_ok=True)
            (root / py_face / 'guarded_cli.py').write_text(GUARDED, encoding='utf-8')
            rel = f'{py_face}/guarded_cli.py'
            original_root = guide.ROOT
            guide.ROOT = root
            try:
                rows = [self._row(rel)]
                kept = [p for p in guide.registry_disk_problems(rows) if '册外有 CLI' in p]
                dropped = list(rows)
                dropped.pop(0)
                problems = guide.registry_disk_problems(dropped)
            finally:
                guide.ROOT = original_root
            self.assertEqual(kept, [], problems)
            self.assertTrue(any('册外有 CLI' in p for p in problems), problems)
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

"""lawcov 快照驱动选择考题（R40-G2）——唤醒件在不在决定启动方式，两种都起不来即红。

钉住三件：
  一、临时树里只有引导件、没有唤醒件 ⇒ 选**老布局**驱动（修前按引导件判成现布局，
      启动即缺 ``desk_wake``——57e58f1c 实锤）；
  二、引导件与唤醒件都在 ⇒ 选**现布局**驱动；
  三、两种驱动都起不来 ⇒ 抛 :class:`lawcov.LawcovError`（失败关闭），错里带两种
      各自的末行错。

口径不动：仍用**该提交自身代码**在临时树里现算，不拿新代码读旧法。
夹具的目录段与件名一律取自键表（``_wake.path``／``_wake.path_join``），不写位置字面。
"""
from __future__ import annotations
import desk_wake as _wake
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
REPO = _wake.project_dir()
#: py 面与三件引导件的位／名：只从键表取（仓内逻辑路径唯一源），不落位置字面。
_PY = _wake.path('py_face')
_BOOT = _wake.path_join('py_face', 'boot.py')
_SIGNOFF = _wake.path_join('py_face', 'signoff.py')
_WAKE = _wake.path_join('py_face', 'desk_wake.py')
sys.path.insert(0, str(_PY))
import lawcov

class PickDriverTests(unittest.TestCase):
    """一、二：选驱动的判据只看唤醒件在不在。"""

    def test_boot_only_picks_legacy_driver(self) -> None:
        """只有引导件（无唤醒件）⇒ 老布局。"""
        with tempfile.TemporaryDirectory(prefix='lawcov-pick-') as tmp:
            py_dir = Path(tmp) / _PY.name
            py_dir.mkdir()
            (py_dir / _BOOT.name).write_text('', encoding='utf-8')
            picked = lawcov._pick_driver(Path(tmp))
        self.assertEqual(picked, lawcov._LEGACY_DRIVER, '没有唤醒件就不能选现布局驱动')

    def test_wake_present_picks_current_driver(self) -> None:
        """引导件与唤醒件都在 ⇒ 现布局。"""
        with tempfile.TemporaryDirectory(prefix='lawcov-pick-') as tmp:
            py_dir = Path(tmp) / _PY.name
            py_dir.mkdir()
            (py_dir / _BOOT.name).write_text('', encoding='utf-8')
            (py_dir / _WAKE.name).write_text('', encoding='utf-8')
            picked = lawcov._pick_driver(Path(tmp))
        self.assertEqual(picked, lawcov._DRIVER, '唤醒件在就按总台同一套引导起')

class BothDriversFailTests(unittest.TestCase):
    """三：两种驱动都起不来 ⇒ 工具异常（失败关闭）。"""

    def test_both_drivers_down_raises(self) -> None:
        """造一棵「有引导件、无唤醒件、签核件自身起不来」的树。

        现布局驱动缺 ``desk_wake`` 起不来；老布局驱动导入签核件时桩件自己抛错——
        两种都起不来，必须抛 LawcovError 且点明两种各自的末行错。
        """
        with tempfile.TemporaryDirectory(prefix='lawcov-fixture-') as tmp:
            repo = Path(tmp)
            py_dir = repo / _PY.name
            py_dir.mkdir()
            (py_dir / _BOOT.name).write_text('', encoding='utf-8')
            (py_dir / _SIGNOFF.name).write_text('raise ImportError("boom-signoff")\n', encoding='utf-8')
            git = ['git', '-c', 'user.email=lawcov@example.com', '-c', 'user.name=lawcov']
            subprocess.run(['git', 'init', '-q'], cwd=str(repo), check=True, capture_output=True)
            subprocess.run([*git, 'add', py_dir.name], cwd=str(repo), check=True, capture_output=True)
            subprocess.run([*git, 'commit', '-q', '-m', 'fixture'], cwd=str(repo), check=True, capture_output=True)
            rev = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=str(repo), check=True, capture_output=True, text=True).stdout.strip()
            saved_root = lawcov.ROOT
            lawcov.ROOT = repo
            try:
                with self.assertRaises(lawcov.LawcovError) as ctx:
                    lawcov.snapshot(rev)
            finally:
                lawcov.ROOT = saved_root
        msg = str(ctx.exception)
        self.assertIn('算不出', msg)
        self.assertIn('现布局=', msg, f'应报现布局驱动的末行错：{msg}')
        self.assertIn('老布局=', msg, f'应报老布局驱动的末行错：{msg}')
        self.assertIn('boom-signoff', msg, f'老布局驱动的真错应原样带出：{msg}')

if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

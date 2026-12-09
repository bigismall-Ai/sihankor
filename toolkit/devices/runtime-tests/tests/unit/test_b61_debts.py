"""批61 件7：历史欠件——考题。

工单件7 口径（终版）：①runner 基底取法修补（记录头撞名污染→以 base_commit 为
准或告警降级）＋污染世界考题（M2/M3 负例，批64 点名漏网位）；②marshmallow
1702/1810 pip.conf（镜像面——候办 P-196 在案，本件不考）；③打回机制（文本型
final 无补丁→打回一次）＋越册模型确认（不拒、醒目确认行＋落账）＋开工暂名容器
防撞（唯一后缀）；④known-reds.toml 立法；⑤probe 硬编码模型映射退役（批62 已
并——本件核验现态）。

考题面：
  ① **M2 污染世界**：记录头被残场污染（resolve 得了的错误提交）＋ base_commit
    在场 → 基线**必取 base_commit**、why 带告警（批64 1252 幻影 82 文件 diff
    → R7 误拒的回归防护）；
  ② **M3 降级世界**：base_commit 解不出 → 回落记录头，why 带告警降级注记
    （漂移可见非静默）；
  ③ 记录头与 base_commit 同值 → 无告警（常态逐字兼容）；
  ④ 打回面：voluntary_final 判据（task.completed 在场＝模型自愿交卷；
    LIV 收口的 task.failed 不算）＋打回通知在册；
  ⑤ 越册面：席卡缺行 → seat_card 空 dict（越册确认的触发形；不拒——放行
    由 probe 判据管，确认行走 stderr＋成绩行 reason）；
  ⑥ known-reds 面：装载 20 条零腐烂；坏条目（考题件不在盘）fail-closed 拒载。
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
from bench import runner as rn
from sihruntime.artifacts import Artifacts
from sihruntime.engine import Session
from sihruntime.ledger import Ledger
import runtime_tests as rtmod
REPO = _wake.project_dir(Path(__file__))

def _git(repo: Path, *argv: str) -> None:
    subprocess.run(['git', '-C', str(repo), *argv], check=True, capture_output=True, text=True)

class BaselineExams(unittest.TestCase):
    """①②③ 基底取法（批64 污染实锤的回归防护）。"""

    def _world(self) -> tuple[Path, str, str, str]:
        """污染世界：A=fat initial（残场头）→ B=任务基底 → C=工人提交。"""
        tmp = Path(tempfile.mkdtemp(prefix='b61-base-'))
        repo = tmp / 'repo'
        repo.mkdir()
        _git(repo, 'init', '-q')
        _git(repo, 'config', 'user.email', 't@t')
        _git(repo, 'config', 'user.name', 't')
        (repo / 'a.txt').write_text('base\n', encoding='utf-8')
        _git(repo, 'add', '-A')
        _git(repo, 'commit', '-qm', 'fat initial (mirror root)')
        a = subprocess.run(['git', '-C', str(repo), 'rev-parse', 'HEAD'], capture_output=True, text=True).stdout.strip()
        (repo / 'b.txt').write_text('task base file\n', encoding='utf-8')
        _git(repo, 'add', '-A')
        _git(repo, 'commit', '-qm', 'task base')
        b = subprocess.run(['git', '-C', str(repo), 'rev-parse', 'HEAD'], capture_output=True, text=True).stdout.strip()
        (repo / 'c.txt').write_text('worker change\n', encoding='utf-8')
        _git(repo, 'add', '-A')
        _git(repo, 'commit', '-qm', 'worker fix')
        c = subprocess.run(['git', '-C', str(repo), 'rev-parse', 'HEAD'], capture_output=True, text=True).stdout.strip()
        return (repo, a, b, c)

    def test_10_m2_polluted_recorded_head(self):
        """M2：记录头（残场 A）压不过任务基底 B——基线必取 base_commit＋告警。"""
        repo, a, b, _c = self._world()
        head, why = rn._resolve_baseline_head(repo, recorded_head=a, base_commit=b)
        self.assertEqual(head, b, '污染头被取成了基线（批64 幻影 diff 回归）')
        self.assertIn('告警', why)
        d = subprocess.run(['git', '-C', str(repo), 'diff', '--cached', head], capture_output=True, text=True)
        self.assertNotIn('AssertionError', d.stderr)

    def test_11_m3_base_unresolvable_degrades(self):
        """M3：base_commit 解不出 → 回落记录头＋告警降级注记（不静默）。"""
        repo, a, _b, _c = self._world()
        head, why = rn._resolve_baseline_head(repo, recorded_head=a, base_commit='deadbeefdead')
        self.assertEqual(head, a)
        self.assertIn('告警降级', why)

    def test_12_same_value_no_warning(self):
        """记录头＝任务基底（常态）→ 无告警（旧行为逐字兼容）。"""
        repo, _a, b, _c = self._world()
        head, why = rn._resolve_baseline_head(repo, recorded_head=b, base_commit=b)
        self.assertEqual(head, b)
        self.assertNotIn('告警', why)

    def test_13_diff_covers_worker_changes(self):
        """M2 后续：按 base_commit 抽的 diff 罩住工人改动（判卷打得上）。"""
        repo, a, b, _c = self._world()
        head, _why = rn._resolve_baseline_head(repo, recorded_head=a, base_commit=b)
        subprocess.run(['git', '-C', str(repo), 'add', '-A', '-N'], check=True, capture_output=True)
        d = subprocess.run(['git', '-C', str(repo), 'diff', head], capture_output=True, text=True).stdout
        self.assertIn('worker change', d)

class BounceExams(unittest.TestCase):
    """④ 打回面：文本型 final 判据＋通知在册。"""

    def _session(self, completed: bool) -> Session:
        tmp = Path(tempfile.mkdtemp(prefix='b61-bounce-'))
        s = Session(tmp / 's', Artifacts(tmp / 's' / 'artifacts'))
        s.ledger.append('session.opened', {'task': 't', 'base_commit': ''})
        if completed:
            s.ledger.append('task.completed', {'rule': ''})
        else:
            s.ledger.append('task.failed', {'rule': 'LIV-05', 'reason_code': 'real'})
        return s

    def test_20_voluntary_final_detection(self):
        """task.completed 在场＝模型自愿交卷；LIV 收口的 task.failed 不算。"""
        self.assertTrue(rn.voluntary_final(self._session(True).dir))
        self.assertFalse(rn.voluntary_final(self._session(False).dir))
        self.assertFalse(rn.voluntary_final('/nonexistent/dir'))

    def test_21_bounce_notice_in_place(self):
        """打回通知点名「没有补丁」（一次性打回的新信息——同起点重跑的理由）。"""
        self.assertIn('没有补丁', rn.TEXT_FINAL_BOUNCE_NOTICE)
        self.assertIn('打回', rn.TEXT_FINAL_BOUNCE_NOTICE)

class OutOfBookExams(unittest.TestCase):
    """⑤ 越册面：席卡缺行＝空卡（确认行的触发形；不拒）。"""

    def test_30_unknown_provider_empty_card(self):
        self.assertEqual(rn.seat_card('no-such-provider'), {})
        self.assertEqual(rn.seat_card(''), {})
        card = rn.seat_card('local-qwen')
        self.assertTrue(card.get('model'))

class KnownRedsExams(unittest.TestCase):
    """⑥ known-reds 面：装载／腐烂拒载。"""

    def test_40_load_real_registry(self):
        known, problems = rtmod.load_known_reds(_wake.path_join('runtime_tests_config', 'known-reds.toml'))
        self.assertEqual(problems, [])
        self.assertTrue(known)
        self.assertIn('gate:核签', known)

    def test_41_rotten_entry_rejected(self):
        """考题件不在盘的条目＝腐烂——fail-closed 拒载（点名器不装假名单）。"""
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / 'kr.toml'
            p.write_text('[registry]\nschema = "known-reds@1"\n\n[[red]]\ntest = "tests/test_no_such_file_zz.py::test_x"\nsurface = "regression-family"\nreason = "假条目"\n', encoding='utf-8')
            known, problems = rtmod.load_known_reds(p)
            self.assertEqual(known, {})
            self.assertTrue(any(('腐烂' in x for x in problems)))

    def test_42_missing_registry_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / 'kr.toml'
            p.write_text('[[red]]\ntest = "gate:核签"\n', encoding='utf-8')
            known, problems = rtmod.load_known_reds(p)
            self.assertEqual(known, {})
            self.assertTrue(any(('registry' in x for x in problems)))

class ProbeMapExams(unittest.TestCase):
    """⑤ probe 硬编码退役核验（批62 已并——现态核验）。"""

    def test_50_provider_rows_carry_model(self):
        """provider 行是唯一的账：四行全部自带 model 键（无第二本账）。"""
        import tomllib
        doc = tomllib.loads((_wake.path_join('runtime_config', 'providers.toml')).read_text(encoding='utf-8'))
        rows = doc.get('provider') or {}
        self.assertGreaterEqual(len(rows), 4)
        for name, row in rows.items():
            self.assertTrue(str(row.get('model') or '').strip(), f'provider {name} 缺 model 键')
class RunnerWakeBootstrapExams(unittest.TestCase):
    """跑测器自己的唤醒引导面：形态＝**件**（不是 ``-c`` 字符串）。

    为什么：multiprocessing 的 spawn 子进程会重放主模块（``_fixup_main_from_path``）——
    主模块是件时，重放把引导件的模块级唤醒在子进程里也跑一遍（子进程因此也醒）；
    ``-c`` 形态没有这个效果（子进程只继承 PYTHONPATH，拿不到唤醒上下文）。
    """

    def test_70_bootstrap_is_a_file(self):
        """引导件在盘（形态＝件）。"""
        self.assertTrue(rtmod._WAKE_CHILD_FILE.is_file())
        self.assertTrue(str(rtmod._WAKE_CHILD_FILE).endswith('_wake_child.py'))

    def test_71_mp_spawn_child_is_awake(self):
        """端到端：经引导件起的测试件里，multiprocessing spawn 子进程是醒的。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / 'mpcase.py').write_text(
                "import desk_wake\n"
                "def _w(q):\n"
                "    q.put(bool(desk_wake.is_awake()))\n", encoding='utf-8')
            (root / 'test_mp_wake_case.py').write_text(
                "import multiprocessing as mp\n"
                "import unittest\n"
                "import mpcase\n"
                "class T(unittest.TestCase):\n"
                "    def test_child_awake(self):\n"
                "        ctx = mp.get_context('spawn')\n"
                "        q = ctx.Queue()\n"
                "        p = ctx.Process(target=mpcase._w, args=(q,))\n"
                "        p.start()\n"
                "        p.join(60)\n"
                "        self.assertEqual(p.exitcode, 0)\n"
                "        self.assertTrue(q.get(timeout=10), 'mp spawn 子进程没醒（唤醒上下文没传下去）')\n",
                encoding='utf-8')
            env = dict(os.environ)
            env['SIH_DESK_PROJECT_DIR'] = str(REPO)
            env['PYTHONPATH'] = rtmod._test_import_path([], start_dir=root)
            proc = subprocess.run([sys.executable, str(rtmod._WAKE_CHILD_FILE),
                                   'discover', '-s', str(root), '-t', str(root),
                                   '-p', 'test_mp_wake_case.py', '-v'],
                                  cwd=str(REPO), env=env, capture_output=True, text=True, timeout=300)
        self.assertEqual(proc.returncode, 0, proc.stdout[-3000:] + proc.stderr[-2000:])
        self.assertIn('test_child_awake', proc.stdout + proc.stderr)

class HomeTestsRootExams(unittest.TestCase):
    """R209：测试子进程的搜索路径装**本家**的 tests 根（家由归属表说了算）。"""

    OWN = 'toolkit/devices/runtime-tests/tests/unit/test_b61_debts.py'
    OTHER = 'toolkit/devices/lease/tests/unit/test_lease.py'

    def _path_for(self, rel: str) -> str:
        return rtmod._test_import_path([], start_dir=Path(rel).parent, rel=rel)

    def test_72_own_home_tests_root_is_installed(self):
        """同家跨目录取得到：自己那个家的 tests 根进了子进程搜索路径。"""
        roots, why = rtmod.home_tests_roots(self.OWN)
        self.assertEqual(why, '')
        self.assertTrue(roots, '本家 roots 为空')
        self.assertIn(str(roots[0]), self._path_for(self.OWN))

    def test_73_other_home_is_not_installed(self):
        """别家的取不到（负例：证明确实没开跨家的路）。"""
        other, why = rtmod.home_tests_roots(self.OTHER)
        self.assertEqual(why, '')
        self.assertTrue(other)
        self.assertNotIn(str(other[0]), self._path_for(self.OWN))

    def test_74_no_ownership_row_is_red(self):
        """没有归属行 ⇒ 不加，且记红（家不许测试件自报）。"""
        roots, why = rtmod.home_tests_roots('no/such/test_file.py')
        self.assertEqual(roots, [])
        self.assertIn('归属', why)

    def test_75_cross_context_row_gets_two_homes(self):
        """归属表写两个家（cross-context）的，两个都加。"""
        rows = rtmod.ownership_rows()
        cross = [rel for rel, row in rows.items()
                 if str(row.get('owner') or '').startswith('cross-context:')]
        self.assertTrue(cross, '归属表里没有 cross-context 行')
        for rel in cross:
            roots, why = rtmod.home_tests_roots(rel)
            self.assertEqual(why, '', rel)
            self.assertTrue(roots, rel)
            for root in roots:
                self.assertTrue(root.is_dir(), f'{rel}：家根不在盘 {root}')
                self.assertIn(str(root), self._path_for(rel))

if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

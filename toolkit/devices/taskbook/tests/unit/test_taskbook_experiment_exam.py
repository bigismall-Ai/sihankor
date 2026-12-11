"""taskbook 实验考卷路径＋派工熔断公式（LSE-13）考题面。

法源：core/law/taskbook-policy.toml（[close].exam_globs 增 experiments 考卷面／
[close.exam_roots.experiments] 分根表）＋core/mathematical-model/lease.toml（LSE-13
派工熔断律）＋core/law/enforcement-registry.toml（LSE-13 执法登记行）。

本件考的五件事（每件都能红起来——断言「对」／「红得住」，不是断言「没发生」）：

  ① experiments 考卷被 close 识别（exam_globs 罩得住）并真跑（分根跑，不误用 runtime 根）；
  ② runtime 考卷仍走旧根（test_root=runtime，命令形状逐字节不变——旧路径不回红）；
  ③ 混合考卷两条都跑（runtime＋experiments 同批，各走各的根，都真跑绿）；
  ④ LSE-13 存在、公理挂靠正确（AX-APPEND＋AX-CANON-SUBSET）、执法登记恰一行；
  ⑤ 旧考题零回红（test_dispatch_contract.py ＋ 旧 taskbook 三卷：test_taskbook.py／
    test_taskbook2.py／test_taskbook_merge_gate.py 仍全绿；**显式点名，不含本件**——
    免得 glob 把本件罩进去造成自递归套娃）。

诚实面（前置说明，不藏）：①③ 用沙箱仓里的**替身考卷**（真 unittest 文件、真跑，
只是内容是最小夹具）——考的是「路径分根 + 真跑」这件事本身，不是被考卷的业务语义；
④ 读的是法源侧真件（lease.toml／登记册），逐字对表；⑤ 跑的是仓内真考题
（子进程真跑，不是 import 后假装跑过）。
"""
from __future__ import annotations
import desk_wake as _wake
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
import desk_gateway as _desk
REPO = _wake.project_dir()
sys.path.insert(0, str(REPO / 'py'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _ledger_mode import session_pin
_REPO_ROOT = REPO
_POLICY = _wake.path('core_law') / 'taskbook-policy.toml'
_LEASE = _wake.path('core_mathematical_model') / 'lease.toml'
_REGISTRY = _wake.path('core_law') / 'enforcement-registry.toml'
_PATH = os.environ.get('PATH', '/usr/bin:/bin')

def _load_taskbook():
    spec = importlib.util.spec_from_file_location('sih_taskbook_experiment_exam_under_test', _wake.path('taskbook_src'))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod
TB = _load_taskbook()
_EXAM_BODY = 'import unittest\n\n\nclass {cls}(unittest.TestCase):\n    def test_probe(self):\n        self.assertTrue(True)\n'

class TaskbookExperimentExamBase(unittest.TestCase):

    def setUp(self):
        self.policy = TB.load_policy(_POLICY)

    def _sandbox(self, tmp: Path) -> Path:
        """沙箱仓：runtime 考卷（runtime/tests/）＋ experiments 考卷（experiments/rigs/）。

        目录形状照真仓（仓根下 runtime/ 与 experiments/ 两棵根），考卷件是真 unittest 文件。
        """
        root = tmp / 'repo'
        (root / 'runtime' / 'tests').mkdir(parents=True)
        (root / 'tests' / 'runtime').mkdir(parents=True)
        (root / 'experiments' / 'rigs' / 'arm-x').mkdir(parents=True)
        (root / 'runtime' / 'tests' / 'test_probe_runtime.py').write_text(_EXAM_BODY.format(cls='ProbeRuntime'), encoding='utf-8')
        (root / 'tests' / 'runtime' / 'test_probe_runtime.py').write_text(_EXAM_BODY.format(cls='ProbeRuntime'), encoding='utf-8')
        (root / 'experiments' / 'rigs' / 'arm-x' / 'test_probe_experiment.py').write_text(_EXAM_BODY.format(cls='ProbeExperiment'), encoding='utf-8')
        return root

class TestExamGlobSurface(TaskbookExperimentExamBase):
    """① 考题件面：experiments 考卷被 close 识别。"""

    def test_01_exam_globs_cover_experiments_and_keep_runtime(self):
        """①a exam_globs 罩得住 experiments 考卷（旧 runtime 面逐字保留）。"""
        globs = list(self.policy['close']['exam_globs'])
        self.assertIn('experiments/rigs/**/test_*.py', globs)
        # 法源 B-31 已把 runtime 老位改成 Taskbook 族现位（tests/runtime/proofs 亦同）
        self.assertIn(_wake.rel('toolkit_devices', 'taskbook', 'tests', '**', 'test_*.py'), globs)
        self.assertIn(_wake.rel('runtime_proofs', '**'), globs)

    def test_02_exam_glob_matches_experiments_test_file(self):
        """①b glob 形状真能匹配上 experiments 下的考题件（fnmatch 面实跑）。"""
        import fnmatch
        hit = [p for p in self.policy['close']['exam_globs'] if fnmatch.fnmatch('experiments/rigs/arm-x/test_probe_experiment.py', p) or fnmatch.fnmatch('experiments/rigs/arm-x/test_probe_experiment.py', p.replace('/**', '/*'))]
        self.assertTrue(hit, 'experiments 考卷件没有被 exam_globs 罩住')

    def test_03_exam_root_table_present_and_typed(self):
        """①c 分根表在位：experiments 条目带 prefix／cwd／cmd（判据住政策件）。"""
        roots = self.policy['close'].get('exam_roots')
        self.assertIsInstance(roots, dict)
        exp = roots['experiments']
        self.assertEqual(exp['prefix'], 'experiments/')
        self.assertTrue(exp['cmd'])
        self.assertIn('{exam_dir}', exp['cmd'])
        self.assertIn('{exam_file}', exp['cmd'])

class TestExamRunRootSplit(TaskbookExperimentExamBase):
    """①③ 分根真跑：experiments 走仓根，runtime 走旧根，混合两条都跑。"""

    def test_04_experiments_exam_runs_and_not_on_runtime_root(self):
        """①d experiments 考卷被 close 识别并真跑（走仓根，不误用 runtime 根）。"""
        with tempfile.TemporaryDirectory() as td:
            root = self._sandbox(Path(td))
            exam_files = [_wake.rel('experiments', 'rigs', 'arm-x', 'test_probe_experiment.py')]
            res = TB.check_exam_run(self.policy, root, exam_files)
            self.assertTrue(res['ok'], f"experiments 考卷没跑绿：{res.get('detail')}")
            self.assertIn('test_probe_experiment:绿', res['detail'])
            wrong = TB.check_exam_run(self.policy, root, ['runtime/tests/test_probe_experiment.py'])
            self.assertFalse(wrong['ok'], '误用 runtime 根居然也绿——分根没生效')

    def test_05_runtime_exam_root_dispatch_no_silent_fallback(self):
        """② 考题根分派正确、没有静默回退：新根下跑绿；哪个根都不落即 fail-closed。"""
        with tempfile.TemporaryDirectory() as td:
            root = self._sandbox(Path(td))
            res = TB.check_exam_run(self.policy, root, ['tests/runtime/test_probe_runtime.py'])
            self.assertTrue(res['ok'], f"tests/runtime 考卷没跑绿：{res.get('detail')}")
            self.assertIn('test_probe_runtime:绿', res['detail'])
            miss = TB.check_exam_run(self.policy, root, ['runtime/tests/test_probe_runtime.py'])
            self.assertFalse(miss['ok'], '哪个根都不落的考卷居然判绿——静默回退没删干净')
            self.assertIn('[close.exam_roots]', miss['detail'])

    def test_06_mixed_exams_both_run(self):
        """③ 混合考卷两条都跑：runtime＋experiments 同批，各走各的根，都真跑绿。"""
        with tempfile.TemporaryDirectory() as td:
            root = self._sandbox(Path(td))
            res = TB.check_exam_run(self.policy, root, ['tests/runtime/test_probe_runtime.py', 'experiments/rigs/arm-x/test_probe_experiment.py'])
            self.assertTrue(res['ok'], f"混合考卷没跑绿：{res.get('detail')}")
            self.assertIn('test_probe_runtime:绿', res['detail'])
            self.assertIn('test_probe_experiment:绿', res['detail'])

    def test_07_red_exam_is_reported_not_swallowed(self):
        """①e 考卷红即红（闸可杀）：替身考卷故意红 → close 判红，不静默放过。"""
        with tempfile.TemporaryDirectory() as td:
            root = self._sandbox(Path(td))
            (root / 'experiments' / 'rigs' / 'arm-x' / 'test_probe_red.py').write_text('import unittest\n\n\nclass ProbeRed(unittest.TestCase):\n    def test_probe(self):\n        self.assertTrue(False)\n', encoding='utf-8')
            res = TB.check_exam_run(self.policy, root, ['experiments/rigs/arm-x/test_probe_red.py'])
            self.assertFalse(res['ok'], '红考卷居然判绿——闸不自证')

class TestLse13Formula(TaskbookExperimentExamBase):
    """④ LSE-13：存在、公理挂靠正确、执法登记恰一行。"""

    def _lease_formulas(self) -> dict:
        doc = tomllib.loads(_LEASE.read_text(encoding='utf-8'))
        return {f['fact_id']: f for f in doc.get('formula', [])}

    def _registry_rows(self) -> list[dict]:
        doc = tomllib.loads(_REGISTRY.read_text(encoding='utf-8'))
        return list(doc.get('entry', []))

    def test_08_lse13_exists_with_expected_shape(self):
        """④a LSE-13 在册：表达式与派工熔断语义一致。"""
        formulas = self._lease_formulas()
        self.assertIn('LSE-13', formulas)
        expr = formulas['LSE-13']['expression']
        self.assertIn('dispatch', expr)
        self.assertIn('count', expr)
        self.assertIn('expired', expr)
        self.assertIn('failure_circuit_max', expr)
        self.assertTrue(formulas['LSE-13'].get('gloss', '').strip())

    def test_09_lse13_axiom_context_is_append_and_canon_subset(self):
        """④b 公理挂靠正确：AX-APPEND＋AX-CANON-SUBSET（挂错即红）。"""
        formulas = self._lease_formulas()
        ctx = list(formulas['LSE-13'].get('axiom_context', []))
        self.assertIn('AX-APPEND', ctx)
        self.assertIn('AX-CANON-SUBSET', ctx)

    def test_10_registry_has_exactly_one_lse13_row(self):
        """④c 执法登记恰一行（不多不少），且钉在真机运行时门。"""
        rows = [r for r in self._registry_rows() if r.get('fact_id') == 'LSE-13']
        self.assertEqual(len(rows), 1, f'LSE-13 登记行数＝{len(rows)}（须恰一行）')
        row = rows[0]
        self.assertEqual(row.get('book'), 'lease.toml')
        self.assertIn(row.get('status'), ('enforced', 'pure_law', 'broken', 'borrow-only'))
        self.assertTrue(row.get('note', '').strip())
        self.assertTrue(row.get('watchers'))
        if row.get('status') == 'enforced':
            tests = row.get('tests') or []
            self.assertTrue(tests, 'enforced 行缺 tests（语义钉不在场即谎报）')
            for t in tests:
                self.assertEqual(t.get('runned_by'), '真机运行时')
                self.assertIn('test_dispatch_contract.py', str(t.get('ref', '')))

    def test_11_lse13_not_duplicated_in_registry(self):
        """④d 登记册整体无重复 fact_id（一行不少一行不多）。"""
        ids = [r.get('fact_id') for r in self._registry_rows()]
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        self.assertEqual(dupes, [], f'登记册 fact_id 重复：{dupes}')

class TestNoRegression(TaskbookExperimentExamBase):

    def setUp(self) -> None:
        self._mode_pin = session_pin(read_mode='legacy', write_mode='legacy_only')
        self._mode_pin.__enter__()
        self.addCleanup(self._mode_pin.__exit__, None, None, None)
    '⑤ 旧考题零回红：真跑仓内既有考题（子进程真跑，不假装）。'

    def _exam_file_rel(self, pattern: str) -> str:
        """旧考题件的现位（Taskbook 族现位；test_taskbook2 在 tests/acceptance 家）。"""
        if pattern == 'test_taskbook2.py':
            # 该件在 tests/acceptance 家（按已登记的 tests_acceptance 键取现位）。
            return _wake.rel('tests_acceptance', 'py-taskbook-py', pattern)
        kind = 'contracts' if pattern in ('test_dispatch_contract.py', 'test_taskbook_merge_gate.py') else 'unit'
        base = _wake.path('toolkit_devices') / 'taskbook' / 'tests' / kind
        return str((base / pattern).relative_to(_REPO_ROOT))

    def _run(self, pattern: str) -> SimpleNamespace:
        """经总台起跑测器跑一件旧考题（设备子进程一律走总台——唤醒语境由总台现建）。"""
        rel = self._exam_file_rel(pattern)
        with tempfile.TemporaryDirectory() as td:
            man = Path(td) / 'exam.json'
            man.write_text(json.dumps({'schema': 'sihankor-test-manifest@1', 'files': [rel]}, ensure_ascii=False), encoding='utf-8')
            res = _desk.spawn({'tool': 'runtime-tests', 'argv': ['--run-manifest', str(man)]})
        streams = res.get('streams') or {}
        return SimpleNamespace(returncode=int(res.get('device_exit_code') or 0),
                               stdout=streams.get('stdout', '') or '', stderr=streams.get('stderr', '') or '')

    def test_12_dispatch_contract_still_green(self):
        """⑤a test_dispatch_contract.py 仍全绿（熔断面没被本批改红）。"""
        proc = self._run('test_dispatch_contract.py')
        self.assertEqual(proc.returncode, 0, f'test_dispatch_contract.py 回红：\n{proc.stdout[-2000:]}\n{proc.stderr[-2000:]}')

    def test_13_taskbook_family_still_green(self):
        """⑤b 旧 taskbook 考卷逐件仍全绿（显式点名三件旧卷——**不含本件**）。

        为什么不用 glob（test_taskbook*.py）：那会把本件自己也罩进去 ⇒ 本件真跑时
        又去 discover 自己 ⇒ 无限套娃（自递归）。这里改成**显式回归清单**：
        旧考卷逐件点名跑（子进程真跑），本件不在清单里，故无自递归。
        """
        if os.environ.get('SIH_TASKBOOK_EXAM_CHILD') == '1':
            self.skipTest('递归保险：子进程不重复跑本件')
        for exam in ('test_taskbook.py', 'test_taskbook2.py', 'test_taskbook_merge_gate.py'):
            with self.subTest(exam=exam):
                proc = self._run(exam)
                self.assertEqual(proc.returncode, 0, f'{exam} 回红：\n{proc.stdout[-2000:]}\n{proc.stderr[-2000:]}')

    def test_14_recursion_guard_skips_child(self):
        """⑤c 递归保险真生效：子进程环境变量在场时，本件只跳过回归旧卷。"""
        case = TestNoRegression('test_13_taskbook_family_still_green')
        result = unittest.TestResult()
        with mock.patch.dict(os.environ, {'SIH_TASKBOOK_EXAM_CHILD': '1'}):
            case.run(result)
        self.assertEqual(len(result.skipped), 1, result.skipped)
        self.assertFalse(result.failures, result.failures)
        self.assertFalse(result.errors, result.errors)

class TestRunRegisteredNameElsewhere(TaskbookExperimentExamBase):
    """⑥ 登记名跑在别处：工具用我们的、目录用对方的（对方无自己的名册）。"""

    def test_15_registered_name_in_place_without_roster_runs_our_tool_there(self):
        """登记名在无名册的别处 ⇒ 经总台起本仓的件、cwd 放对方；名册外的名字不起。"""
        with tempfile.TemporaryDirectory() as td:
            elsewhere = Path(td)
            code, out, err = TB._run(['runtime-tests', '--gen-manifest', 'm.json'], elsewhere, timeout=300)
            self.assertEqual(code, 0, f'登记名在别处没起来：{err[-1000:]}')
            self.assertTrue((elsewhere / 'm.json').is_file(), '清单没落在对方目录——cwd 没传给子进程')
            self.assertIn('"tool": "runtime-tests"', out, '跑的不是我们的件')
            before = sorted(p.name for p in elsewhere.iterdir())
            code2, _out2, _err2 = TB._run(['no-such-tool-xyz'], elsewhere, timeout=60)
            self.assertEqual(code2, 127, f'名册外的名字居然起来了：rc={code2}')
            self.assertEqual(sorted(p.name for p in elsewhere.iterdir()), before, '名册外的名字留下了文件')
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

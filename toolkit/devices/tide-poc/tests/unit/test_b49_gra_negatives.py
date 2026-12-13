"""GRA 族负例考题（批㊾ 第二件）——违反公式的输入必须被执法面拒绝。

对象：core/mathematical-model/tide-transaction.toml 的 GRA 族（实数 11 条）里抽 6 条，
执法面＝py/tide_poc.py 的装载/校验面（load_and_register → validate_records）。
红蓝两臂：合规输入绿、违规输入红；负例走离线路径（内存夹具，取模型书真记录改一处，
零外部依赖、不碰考场机、不碰 docker）。

  GRA-01 三族一张图   —— 多册合并成一个图；重名即整目录拒、零注册。
  GRA-04 锁死无环     —— 编排出环当场拒绝；无环通过。
  GRA-06 有环         —— 有一条边出去又能绕回自己＝有环（判环器真判出环路径）。
  GRA-07 无环         —— 绕不回自己＝无环（判环器判无环，且拓扑序成立）。
  GRA-10 血缘认上游   —— 悬空上游当场拒；派生必落在血缘闭包里（正反两臂）。
  GRA-03 不存倒表     —— 反查现算，不存倒着的表（结构面断言＋负臂自证有牙）。

另附（R40-L2，RUL npl03-07-retirement-landing 第二节）：退役申报面五例——
  ① 未申报的删除红；② 已申报且真删过（三态清、账图对账不点名）；③ 申报未删红；
  ④ 搁掉申报即被账图对账点名（放行只来自申报）；⑤ 申报位只认 [[retire]]。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations
import desk_wake as _wake
import ast
import copy
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
import tide_poc
REPO = _wake.project_dir(Path(__file__))
RUNTIME = _wake.path('engine_runtime')
REVERSE_HINTS = ('reverse', 'rev_', 'inverted', 'backward', 'upstream_index')

def _book_records(name: str) -> list[dict]:
    """模型书真记录（夹具取真货，不自造式子——自造会撞第二规范形判重）。"""
    path = REPO / 'core' / 'mathematical-model' / name
    return tomllib.loads(path.read_text(encoding='utf-8'))['formula']

def _by_id(name: str) -> dict[str, dict]:
    return {r['fact_id']: r for r in _book_records(name)}

def _stored_reverse_findings(source: str) -> list[str]:
    """模块层是否存了疑似倒表（GRA-03：反查现算，不存倒着的表）。"""
    findings: list[str] = []
    tree = ast.parse(source)
    for node in tree.body:
        targets: list[ast.AST] = []
        if isinstance(node, ast.Assign):
            targets = list(node.targets)
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
        for target in targets:
            if isinstance(target, ast.Name) and any((h in target.id.lower() for h in REVERSE_HINTS)):
                findings.append(f'模块层存了疑似倒表：{target.id}')
    return findings

def _consumers_reads_edges(source: str) -> bool:
    """consumers_of 的反查面是否现算（函数体读 EDGES，不读任何存量表）。"""
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == 'consumers_of':
            names = {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
            return 'EDGES' in names
    return False

class GraNegativeExamTest(unittest.TestCase):
    """GRA 族：合规绿、违规红。"""

    def setUp(self):
        tide_poc.reset_state()
        tide_poc.load_axioms()
        self.tide_source = _wake.path('file_py_tide_poc_py').read_text(encoding='utf-8')
        self.tide = _by_id('tide-transaction.toml')

    def tearDown(self):
        tide_poc.reset_state()

    def _load(self, recs):
        tide_poc.reset_state()
        tide_poc.load_axioms()
        return tide_poc.load_and_register(recs)

    def test_gra01_three_books_merge_blue(self):
        """蓝臂：三册各取一条，合并成一张图，全部注册。"""
        picked = []
        for name in ('agent-runtime.toml', 'anchor-algebra.toml', 'evidence.toml'):
            picked.append(next((r for r in _book_records(name) if r['fact_id'])))
        by_id, _tiers = self._load(picked)
        self.assertEqual(len(by_id), 3, '三册各一条应当全注册')
        self.assertEqual(set(tide_poc.REG), set(by_id), '有记录没注册＝门破')

    def test_gra01_duplicate_fact_id_red(self):
        """红臂：同名（跨册重名）即整目录拒、零注册。"""
        rec = copy.deepcopy(self.tide['GRA-06'])
        dup = copy.deepcopy(self.tide['GRA-07'])
        dup['fact_id'] = rec['fact_id']
        with self.assertRaises(tide_poc.LoadReject) as caught:
            self._load([rec, dup])
        self.assertEqual(caught.exception.reason, 'DUP_FACT_ID')
        self.assertEqual(len(tide_poc.REG), 0, '拒了还注册＝门破')

    def test_gra04_gra06_cycle_rejected_red(self):
        """红臂：成环当场拒绝（整目录拒、零注册），且报出的是环路径。"""
        up = copy.deepcopy(self.tide['GRA-06'])
        down = copy.deepcopy(self.tide['GRA-07'])
        up['derived_from'] = ['GRA-07']
        with self.assertRaises(tide_poc.LoadReject) as caught:
            self._load([up, down])
        self.assertEqual(caught.exception.reason, 'CYCLE')
        self.assertIn('GRA-06', caught.exception.detail)
        self.assertIn('GRA-07', caught.exception.detail)
        self.assertEqual(len(tide_poc.REG), 0, '拒了还注册＝门破')

    def test_gra04_gra07_acyclic_blue(self):
        """蓝臂：无环通过（注册齐全，且拓扑序成立＝绕不回自己）。"""
        by_id, _tiers = self._load([copy.deepcopy(self.tide['GRA-06']), copy.deepcopy(self.tide['GRA-07'])])
        self.assertEqual(set(by_id), {'GRA-06', 'GRA-07'})
        self.assertEqual(set(tide_poc.REG), {'GRA-06', 'GRA-07'})
        tide_poc.rebuild_edges()
        order = tide_poc.topo(list(by_id))
        self.assertLess(order.index('GRA-06'), order.index('GRA-07'), '拓扑序必须上游在前')

    def test_gra10_dangling_upstream_red(self):
        """红臂：悬空上游当场拒、零注册。"""
        rec = copy.deepcopy(self.tide['GRA-07'])
        rec['derived_from'] = ['NOPE-NOT-IN-BOOK']
        with self.assertRaises(tide_poc.LoadReject) as caught:
            self._load([rec])
        self.assertEqual(caught.exception.reason, 'DANGLING_UPSTREAM')
        self.assertEqual(len(tide_poc.REG), 0, '拒了还注册＝门破')

    def test_gra10_closure_blue_and_red(self):
        """蓝臂：派生落在血缘闭包里；红臂：不在闭包里的不得混进去。"""
        chain = ['GRA-02', 'GRA-06', 'GRA-07', 'GRA-08']
        by_id, _tiers = self._load([copy.deepcopy(self.tide[fid]) for fid in chain])
        tide_poc.rebuild_edges()
        closure = tide_poc.affect({'GRA-06'})
        self.assertIn('GRA-07', closure, '直接派生必在闭包里')
        self.assertIn('GRA-08', closure, '间接派生必在闭包里')
        self.assertNotIn('GRA-01', closure, '无关节点混进闭包＝破')

    def test_gra03_reverse_is_computed_live_blue(self):
        """蓝臂：反查现算——模块层无存量倒表，且 consumers_of 现读 EDGES。"""
        self.assertEqual(_stored_reverse_findings(self.tide_source), [], '模块层存了倒表＝违反 GRA-03')
        self.assertTrue(_consumers_reads_edges(self.tide_source), 'consumers_of 不现读 EDGES＝倒表嫌疑')

    def test_gra03_stored_reverse_table_red(self):
        """红臂：一旦模块层存了倒表，结构面必须抓到（闸可杀不自证）。"""
        mutated = self.tide_source + '\nREVERSE_INDEX = {}\n'
        findings = _stored_reverse_findings(mutated)
        self.assertTrue(findings, '存了倒表而抓不到＝检查没牙')
        mutated2 = self.tide_source.replace('return [c for c, p in EDGES if p == node]', 'return list(STORED_REVERSE.get(node, []))')
        self.assertFalse(_consumers_reads_edges(mutated2), '反查改成读存量表而没被抓到＝检查没牙')
RETIRED = {'reason': '甲第六节乙案整条退役', 'ruling': 'device-identity-by-mount'}

class RetireDeclarationTest(unittest.TestCase):
    """退役申报面（R40-L2）：删条目须显式申报，申报只对「申报且真删」的放行。"""

    def test_undeclared_removal_red(self):
        """① 未申报的删除：消失条目落在 undeclared，门必须红。"""
        fates = tide_poc.retire_findings(['NPL-99'], {'NPL-01'}, {})
        self.assertEqual(fates['undeclared'], ['NPL-99'])
        self.assertEqual(fates['stale'], [])
        self.assertEqual(fates['freed'], [])

    def test_declared_and_deleted_pass(self):
        """② 已申报且真删：三态全清，账图对账对退役条目不点名。"""
        fates = tide_poc.retire_findings(['NPL-99'], {'NPL-01'}, {'NPL-99': dict(RETIRED)})
        self.assertEqual(fates, {'undeclared': [], 'stale': [], 'freed': ['NPL-99']})
        baseline = {'NPL-99': ('alpha_normalized', 'si:' + 'a' * 16),
                    'NPL-01': ('alpha_normalized', 'si:' + 'b' * 16)}
        events = [{'type': 'formula_registered',
                   'payload': {'fact_id': 'NPL-01', 'identity': 'si:' + 'b' * 16}}]
        problems = tide_poc.reconcile_identities(baseline, events, {}, retired=set(fates['freed']))
        self.assertEqual(problems, [])

    def test_declared_but_not_deleted_red(self):
        """③ 已申报却没删：仍现条目落在 stale，门必须红。"""
        fates = tide_poc.retire_findings([], {'NPL-99'}, {'NPL-99': dict(RETIRED)})
        self.assertEqual(fates['stale'], ['NPL-99'])
        self.assertEqual(fates['undeclared'], [])
        self.assertEqual(fates['freed'], [])

    def test_reconcile_reds_without_declaration(self):
        """④ 闸可杀：同一条目，申报缺席即由账图对账点名（放行只来自申报）。"""
        baseline = {'NPL-99': ('alpha_normalized', 'si:' + 'a' * 16)}
        problems = tide_poc.reconcile_identities(baseline, [], {})
        self.assertEqual(len(problems), 1)
        self.assertIn('NPL-99', problems[0])

    def test_load_retires_reads_retire_rows_only(self):
        """⑤ 申报位读法：只认 [[retire]] 三字段，[[rebase]] 不混进来。"""
        text = ('[[rebase]]\nfact_id = "X-1"\nold = "si:1"\nnew = "si:2"\n'
                'reason = "换血"\nruling = "canon-type"\n\n'
                '[[retire]]\nfact_id = "NPL-99"\nreason = "甲第六节乙案整条退役"\n'
                'ruling = "device-identity-by-mount"\n')
        old = tide_poc.REBASE_DIR
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'device-identity-retire.toml').write_text(text, encoding='utf-8')
            tide_poc.REBASE_DIR = Path(d)
            try:
                self.assertEqual(tide_poc.load_retires(), {'NPL-99': dict(RETIRED)})
            finally:
                tide_poc.REBASE_DIR = old

if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

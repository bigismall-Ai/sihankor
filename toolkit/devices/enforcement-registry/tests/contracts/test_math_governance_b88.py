"""批88 数学治理补批：覆盖率闸与意图工单桥入公式册/执法登记（AGT-40、INT-27）。

一句话：把**已落地**的判卷覆盖率闸与批88a 意图工单桥补进既有公式册和执法登记，
挂回既有公理；不改产品行为。

五组考题（先红后绿）：

  ① 两条公式在册、公理挂靠正确（AGT-40→AX-CANON-SUBSET＋AX-APPEND；
     INT-27→AX-HASH＋AX-CANON-SUBSET）；
  ② 执法登记两条**恰一行**、status=enforced、enforcer／test／runned_by 齐；
  ③ 机械扫描读数：formulas=326、hit=326、每条公式恰一行登记；
  ④ 旧公式 ID／表达式逐字节不变（只允许尾部新增——前缀 sha256 钉死基线读数）；
  ⑤ 既有 coverage 考卷与 b88a 桥考卷零回红（两个既有考卷真跑）。

跑法：
  python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations
import desk_wake as _wake
import hashlib
import os
import subprocess
import sys
import tomllib
import unittest
from pathlib import Path
import enforcement_registry as er
REPO = _wake.project_dir(Path(__file__))
RUNTIME = _wake.path('engine_runtime')
FORMULA_TOTAL = 326
# 现值 326（2026-12-15 自算三面同数：core/mathematical-model 23 本共 326 条 formula、
# core/law/enforcement-registry.toml 326 行 entry、generated/model/identities.tsv 326 行数据）。
# 旧写法 318（2026-12-13 旧值）；R43-W29 新书 retrieval.toml 8 条（318→326）。
# 更早旧写法 320 是 NPL-03／NPL-07 整条退役前的数；两条按已签裁定
# core/law/rulings/npl03-07-retirement-landing.md（落地提交 82852b89）退役，差额 2 条。
PREFIX_SHA256 = {'core/mathematical-model/agent-runtime.toml': ('\n# ── AGT-40 ', 'dd57000a800587613c5e9950c6f432469e1376b1a87a05837bc624f7de2caa6b'), 'core/mathematical-model/intent.toml': ('\n# ── INT-27 ', '7ef775d307141a41dc306f54fea67fa170873414fa13cd2dd9acd0c0b9ea7e08')}
AXIOM_CONTEXT = {'AGT-40': {'AX-CANON-SUBSET', 'AX-APPEND'}, 'INT-27': {'AX-HASH', 'AX-CANON-SUBSET'}}
BOOK_OF = {'AGT-40': 'agent-runtime.toml', 'INT-27': 'intent.toml'}
EXISTING_SUITES = ('test_judge_coverage_gate.py', 'test_b88a_intent_workorder_bridge.py')

def load_formulas() -> dict[str, dict]:
    """两册公式按 fact_id 收集（真读 TOML，不抄快照）。"""
    out: dict[str, dict] = {}
    model = _wake.path('core_mathematical_model')
    for book in sorted(model.glob('*.toml')):
        doc = tomllib.loads(book.read_text(encoding='utf-8'))
        for f in doc.get('formula', []):
            out[f['fact_id']] = dict(f, book=book.name)
    return out

def registry_entries() -> list[dict]:
    doc = tomllib.loads((_wake.path('core_law') / 'enforcement-registry.toml').read_text(encoding='utf-8'))
    return list(doc.get('entry', []))

def behavior_pin_files(fid: str) -> list[str]:
    """该公式的行为钉件（法源登记册 ``tests[].ref`` 声明的仓根相对位）。

    位置跟法源现值走——不写死老位（那两个既有考卷搬后换了家）。
    """
    rows = [e for e in registry_entries() if e.get('fact_id') == fid]
    out: list[str] = []
    for t in ((rows[0].get('tests') or []) if rows else []):
        rel = str(t.get('ref') or '').split('::')[0]
        if rel and rel not in out:
            out.append(rel)
    return out

class FormulaBook(unittest.TestCase):
    """① 两条公式在册、公理挂靠正确。"""

    def setUp(self):
        self.formulas = load_formulas()

    def test_both_formulas_exist(self):
        self.assertIn('AGT-40', self.formulas)
        self.assertIn('INT-27', self.formulas)

    def test_axiom_context_pinned(self):
        for fid, want in AXIOM_CONTEXT.items():
            got = set(self.formulas[fid].get('axiom_context') or [])
            self.assertEqual(got, want, f'{fid} 公理挂靠不合')

    def test_book_and_semantics(self):
        self.assertEqual(self.formulas['AGT-40']['book'], BOOK_OF['AGT-40'])
        self.assertEqual(self.formulas['INT-27']['book'], BOOK_OF['INT-27'])
        self.assertEqual(self.formulas['AGT-40']['semantic_label'], '判卷分数定义域')
        self.assertEqual(self.formulas['INT-27']['semantic_label'], '意图树与工单同会话绑定')

    def test_gloss_mentions_both_lanes(self):
        gloss = self.formulas['INT-27'].get('gloss', '')
        self.assertIn('chat', gloss)
        self.assertIn('bench', gloss)
        self.assertIn('封口', gloss)

    def test_expressions_are_witness_evaluable(self):
        """两条表达式的符号在见证符号表内（法源侧表达式闭集可解析）。"""
        for fid in ('AGT-40', 'INT-27'):
            tier, _ = __import__('tide_poc').canonical(self.formulas[fid]['expression'])
            self.assertEqual(tier, 'alpha_normalized', f'{fid} 式子解析不了')

class EnforcementEntry(unittest.TestCase):
    """② 执法登记两条恰一行、status=enforced、enforcer／test／runned_by 齐。"""

    def setUp(self):
        self.entries = registry_entries()

    def rows(self, fid: str) -> list[dict]:
        return [e for e in self.entries if e.get('fact_id') == fid]

    def test_exactly_one_row_each(self):
        for fid in ('AGT-40', 'INT-27'):
            self.assertEqual(len(self.rows(fid)), 1, f'{fid} 登记行数不合（须恰一行）')

    def test_status_enforced(self):
        for fid in ('AGT-40', 'INT-27'):
            row = self.rows(fid)[0]
            self.assertEqual(row.get('status'), 'enforced', f'{fid} status 不合')
            self.assertEqual(row.get('book'), BOOK_OF[fid])

    def test_enforcers_present(self):
        for fid in ('AGT-40', 'INT-27'):
            row = self.rows(fid)[0]
            self.assertTrue(row.get('enforcers'), f'{fid} 缺执法点')
            self.assertEqual(er.enforcer_problems(row, root=REPO), [], f'{fid} 执法点不在场')

    def test_tests_and_runned_by(self):
        for fid in ('AGT-40', 'INT-27'):
            row = self.rows(fid)[0]
            tests = row.get('tests') or []
            self.assertTrue(tests, f'{fid} 缺行为钉')
            for t in tests:
                self.assertIn(t.get('type'), ('gate-selftest', 'claim-check'))
                self.assertTrue((REPO / str(t.get('ref', '')).split('::')[0]).is_file(), f"{fid} 行为钉件不在盘：{t.get('ref')}")
                self.assertEqual(t.get('runned_by'), '真机运行时')

    def test_expected_enforcers(self):
        # 钉面期望里的位置按 R222 取法：父目录的键＋一段一个参数（不写字面现位）。
        # AGT-40 的四处执法点住 <runtime_bench>/runner.py；INT-27 的两处同法取
        # （<runtime_sihruntime>/workorder.py ＋ 键 file_py_chat_entry_py）——
        # 法源登记册现值（core/law/enforcement-registry.toml 的 INT-27 行 enforcers
        # 栏）与盘上实况一致，期望跟法源现值走。
        _runner = _wake.rel('runtime_bench', 'runner.py')
        _workorder = _wake.rel('runtime_sihruntime', 'workorder.py')
        _chat_entry = _wake.rel('file_py_chat_entry_py')
        want = {'AGT-40': [f'{_runner}:coverage_spec', f'{_runner}:append_coverage',
                            f'{_runner}:judge_coverage', f'{_runner}:replay_score'],
                'INT-27': [f'{_workorder}:validate_envelope', f'{_chat_entry}:ChatEngine']}
        for fid, refs in want.items():
            self.assertEqual(self.rows(fid)[0].get('enforcers'), refs, f'{fid} 执法点清单不合')

class ScanReading(unittest.TestCase):
    """③ 机械扫描读数：formulas=326、hit=326、每条公式恰一行登记。"""

    def test_scan_counts(self):
        books, stats = er.scan_formulas()
        self.assertEqual(len(books), FORMULA_TOTAL)
        hit = sum((1 for s in stats.values() if s['hits'] > 0))
        self.assertEqual(hit, FORMULA_TOTAL, '有公式在码面零命中（＝无消费者）')

    def test_every_formula_has_exactly_one_entry(self):
        books, _ = er.scan_formulas()
        rows = registry_entries()
        ids = [e.get('fact_id') for e in rows]
        self.assertEqual(len(ids), len(set(ids)), '登记册有重复行')
        self.assertEqual(sorted(ids), sorted(books), '登记册与公式册不同形（双向覆盖破口）')

class AppendOnly(unittest.TestCase):
    """④ 旧公式逐字节不变（只允许尾部新增）。"""

    def test_prefix_digests_pinned(self):
        for rel, (marker, want) in PREFIX_SHA256.items():
            text = (REPO / rel).read_text(encoding='utf-8')
            self.assertIn(marker, text, f'{rel} 缺尾部新增标记')
            prefix = text.split(marker)[0]
            got = hashlib.sha256(prefix.encode('utf-8')).hexdigest()
            self.assertEqual(got, want, f'{rel} 既有内容被改写（旧公式字节漂移）')

class NoRegression(unittest.TestCase):
    """⑤ 既有 coverage 考卷与 b88a 桥考卷零回红（真跑）。"""

    def _pinned_suite(self, name: str) -> str:
        """按法源登记册的行为钉（``tests[].ref``）取那件既有考卷的仓根相对位。"""
        for fid in ('AGT-40', 'INT-27'):
            for rel in behavior_pin_files(fid):
                if Path(rel).name == name:
                    return rel
        return ''

    def _assert_suite_green(self, name: str) -> None:
        """**经总台**起一次性小算子真跑那一件既有考卷（设备间不互引）。

        唤醒上下文与导入面由总台给；件位照法源行为钉走（不写死老位）。
        """
        import desk_gateway as _desk
        rel = self._pinned_suite(name)
        self.assertTrue(rel, f'{name} 不在法源登记册的行为钉里')
        res = _desk.spawn({'file': str(_wake.resolve_declared(rel)), 'cwd': str(REPO)})
        streams = res.get('streams') or {}
        out = (streams.get('stdout') or '') + (streams.get('stderr') or '')
        self.assertEqual(res.get('device_exit_code'), 0, f"{name} 回红：{out[-400:]}")

    def test_judge_coverage_gate_suite_green(self):
        """既有 coverage 考卷零回红（真跑）。"""
        self._assert_suite_green(EXISTING_SUITES[0])

    def test_b88a_bridge_suite_green(self):
        """既有 b88a 桥考卷零回红（真跑）。"""
        self._assert_suite_green(EXISTING_SUITES[1])
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

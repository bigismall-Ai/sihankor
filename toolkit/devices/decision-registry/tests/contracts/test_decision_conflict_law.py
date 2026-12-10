"""决策冲突/冗余法条考题（AGT-42/43）——先红后绿。

考题五道：
  1. AGT-42/43 在册、表达式与公理挂靠逐字符合设计；
  2. 见证件正反例齐、可被 witness 门读取（真跑）；
  3. 执法登记恰各一行、status=enforced、行为钉在位；
  4. scan 读数 formulas/hit 均等于盘上真实公式数；
  5. 旧公式 ID/表达式逐字节不变（对 git HEAD 基线）。
"""
from __future__ import annotations
import desk_wake as _wake
import json
import subprocess
import sys
import tomllib
import unittest
from pathlib import Path
import desk_gateway as _desk
REPO = _wake.project_dir(Path(__file__))
ROOT = REPO
MODEL = _wake.path('core_mathematical_model')
BOOK = 'agent-runtime.toml'
REGISTRY = _wake.path('core_law') / 'enforcement-registry.toml'
WITNESS_DIR = _wake.path('witness_fixtures')
EXPECT = {'AGT-42': {'expression': 'decision.conflict(d1,d2) ⟺ same_scope(d1,d2) ∧ same_precondition(d1,d2) ∧ effects(d1) ≠ effects(d2)', 'axiom_context': ['AX-CANON-SUBSET', 'AX-HASH']}, 'AGT-43': {'expression': 'decision.redundant(d1,d2) ⟺ decision.subsumes(d1,d2) ∧ decision.subsumes(d2,d1)', 'axiom_context': ['AX-CANON-SUBSET']}, 'AGT-44': {'expression': 'decision.subsumes(d1,d2) ⟺ same_scope(d1,d2) ∧ precondition(d2) ⊆ precondition(d1) ∧ effects(d1) ⊆ effects(d2)', 'axiom_context': ['AX-CANON-SUBSET']}}

def formulas_by_book() -> dict[str, dict]:
    out: dict[str, dict] = {}
    for path in sorted(MODEL.glob('*.toml')):
        doc = tomllib.loads(path.read_text(encoding='utf-8'))
        for rec in doc.get('formula', []):
            out[rec['fact_id']] = rec
    return out

def registry_entries() -> dict[str, list[dict]]:
    doc = tomllib.loads(REGISTRY.read_text(encoding='utf-8'))
    out: dict[str, list[dict]] = {}
    for row in doc.get('entry', []):
        out.setdefault(row['fact_id'], []).append(row)
    return out

def baseline_counts() -> tuple[int, int]:
    """基线公式数与命中数——机械取自 git HEAD^（本批父提交，不数常数）。

    公式数＝HEAD^ 版模型书里的 [[formula]] 条数；命中数＝HEAD^ 版扫描器读到的
    有命中条数（扫描器口径：法 ID 出现在代码面或见证件里）。基线数随盘走，
    不写死 245/247——先并入别的批次（taskbook LSE-13）后基线即变。
    """
    rels = subprocess.run(['git', 'ls-tree', '-r', '--name-only', 'HEAD^', 'core/mathematical-model'], cwd=str(ROOT), capture_output=True, text=True).stdout.split()
    formulas = 0
    for rel in rels:
        if not rel.endswith('.toml'):
            continue
        proc = subprocess.run(['git', 'show', f'HEAD^:{rel}'], cwd=str(ROOT), capture_output=True, text=True)
        if proc.returncode != 0:
            continue
        formulas += len(tomllib.loads(proc.stdout).get('formula', []))
    hit = 0
    for rel in rels:
        if not rel.endswith('.toml'):
            continue
        proc = subprocess.run(['git', 'show', f'HEAD^:{rel}'], cwd=str(ROOT), capture_output=True, text=True)
        if proc.returncode != 0:
            continue
        for rec in tomllib.loads(proc.stdout).get('formula', []):
            fid = rec['fact_id']
            found = subprocess.run(['git', 'grep', '-l', '-E', f'(^|[^A-Za-z0-9-]){fid}([^0-9]|$)', 'HEAD^', '--', 'py', 'runtime/sihruntime'], cwd=str(ROOT), capture_output=True, text=True)
            if found.returncode == 0 and found.stdout.strip():
                hit += 1
    return (formulas, hit)

class TestDecisionConflictLaw(unittest.TestCase):

    def test_formulas_exist_with_design_shape(self) -> None:
        recs = formulas_by_book()
        for fid, want in EXPECT.items():
            self.assertIn(fid, recs, f'{fid} 未入册')
            rec = recs[fid]
            self.assertEqual(rec['expression'], want['expression'], f'{fid} 表达式不符')
            self.assertEqual(sorted(rec.get('axiom_context', [])), sorted(want['axiom_context']), f'{fid} 公理挂靠不符')
            self.assertTrue(rec.get('gloss'), f'{fid} 缺人话')
            self.assertTrue(rec.get('semantic_label'), f'{fid} 缺语义标签')

    def test_witness_fixtures_have_both_arms(self) -> None:
        for fid in EXPECT:
            path = WITNESS_DIR / f'{fid}.toml'
            self.assertTrue(path.is_file(), f'缺见证件 {path.name}')
            doc = tomllib.loads(path.read_text(encoding='utf-8'))
            cases = doc.get('case', [])
            self.assertTrue(cases, f'{fid} 见证件为空')
            self.assertTrue(any((c['expected'] is True for c in cases)), f'{fid} 见证件缺正例')
            self.assertTrue(any((c['expected'] is False for c in cases)), f'{fid} 见证件缺负例')
            for c in cases:
                self.assertEqual(c['fact'], fid, f'{fid} 见证件有他条夹具')

    def test_witness_gate_reads_new_fixtures(self) -> None:
        for fid in EXPECT:
            # 器件子进程一律经总台起（唤醒上下文由总台在子进程里现建——本件不自己拼环境）
            res = _desk.spawn({'file': str(_wake.path('file_py_witness_py')),
                               'argv': ['--fact', fid]})
            out = (res.get('streams') or {}).get('stdout', '') or ''
            err = (res.get('streams') or {}).get('stderr', '') or ''
            self.assertEqual(res.get('device_exit_code'), 0, f'witness 门读 {fid} 红：{out[-800:]}{err[-400:]}')

    def test_registry_rows_are_enforced_with_behavior_pins(self) -> None:
        entries = registry_entries()
        for fid in EXPECT:
            rows = entries.get(fid, [])
            self.assertEqual(len(rows), 1, f'{fid} 登记行数应恰为 1，实为 {len(rows)}')
            row = rows[0]
            self.assertEqual(row['status'], 'enforced', f'{fid} status 必须 enforced')
            self.assertTrue(row.get('enforcers'), f'{fid} 缺执法点')
            self.assertTrue(row.get('tests'), f'{fid} 缺行为钉')
            self.assertTrue(row.get('note'), f'{fid} 缺 note')
            self.assertIn('真机运行时', row.get('watchers', []), f'{fid} 缺真机运行时 watcher')

    def test_scan_counts(self) -> None:
        import tempfile  # 临时位只在本例用（不新增件级 import）
        real = _wake.path_join('generated', 'model', 'enforcement-candidates.tsv')
        before = real.read_bytes()
        with tempfile.TemporaryDirectory() as tmp:
            res = _desk.spawn({'file': str(_wake.path('enforcement_registry_src')),
                               'argv': ['scan', '--candidates', str(Path(tmp) / 'enforcement-candidates.tsv')]})
            out = (res.get('streams') or {}).get('stdout', '') or ''
            self.assertEqual(res.get('device_exit_code'), 0, f'scan 红：{out[-600:]}')
            last = [ln for ln in out.strip().splitlines() if ln.startswith('{')]
            self.assertTrue(last, 'scan 无 JSON 行')
            detail = json.loads(last[-1])['detail']
            expected = len(formulas_by_book())
            self.assertEqual(detail['formulas'], expected, f'公式数应等于盘上真实公式数 {expected}')
            self.assertEqual(detail['hit'], expected, f'命中数应等于盘上真实公式数 {expected}')
        self.assertEqual(real.read_bytes(), before, 'scan 例写脏了真仓生成物（应写临时位）')

    def test_old_formulas_unchanged(self) -> None:
        parents = subprocess.run(['git', 'rev-list', '--parents', '-n', '1', 'HEAD'], cwd=str(ROOT), capture_output=True, text=True).stdout.split()
        bases = ['HEAD^'] if len(parents) <= 2 else ['HEAD^', 'HEAD^2']
        changed = []
        for path in sorted(MODEL.glob('*.toml')):
            rel = path.relative_to(ROOT).as_posix()
            olds: list[dict[str, str]] = []
            for b in bases:
                proc = subprocess.run(['git', 'show', f'{b}:{rel}'], cwd=str(ROOT), capture_output=True, text=True)
                if proc.returncode != 0:
                    continue
                olds.append({r['fact_id']: r['expression'] for r in tomllib.loads(proc.stdout).get('formula', [])})
            if not olds:
                continue
            new = {r['fact_id']: r['expression'] for r in tomllib.loads(path.read_text(encoding='utf-8')).get('formula', [])}
            all_old: set[str] = set()
            for old in olds:
                all_old |= set(old)
            for fid in sorted(all_old):
                if fid not in new:
                    changed.append(f'{rel}:{fid} 消失')
                elif not any((o.get(fid) == new[fid] for o in olds)):
                    changed.append(f'{rel}:{fid} 表达式被改')
            added = sorted(set(new) - all_old)
            enforced = {fid for fid, rows in registry_entries().items() if any((r.get('status') == 'enforced' for r in rows))}
            for fid in added:
                if fid not in EXPECT and fid not in enforced:
                    changed.append(f'{rel}:{fid} 越权新增')
        self.assertEqual(changed, [], f'旧公式被动过：{changed}')
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

"""AGT-42、AGT-43、AGT-44：结构化决策登记与冲突/冗余机械执法。"""
from __future__ import annotations
import desk_wake as _wake
import json
import sys
import tempfile
import unittest
from pathlib import Path
import decision_registry as dr
REPO = _wake.project_dir(Path(__file__))
POLICY_PATH = _wake.path('core_law') / 'decision-policy.toml'

def _repo(tmp: Path) -> Path:
    repo = tmp / 'repo'
    (repo / 'core' / 'law').mkdir(parents=True)
    (repo / 'core' / 'law' / 'decisions.ndjson').write_text('', encoding='utf-8')
    return repo

def _record(decision_id: str, scope: str='build', precondition=None, effect=None) -> dict:
    return {'decision_id': decision_id, 'scope': scope, 'precondition': precondition or ['spec.sealed'], 'effect': effect or ['run.tests'], 'note': 'fixture'}

class DecisionRegistryTest(unittest.TestCase):

    def setUp(self):
        self.policy = dr.load_policy(POLICY_PATH)

    def test_register_and_idempotent_replay(self):
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(Path(td))
            first = dr.register(_record('D-1'), policy=self.policy, repo=repo)
            second = dr.register(_record('D-1'), policy=self.policy, repo=repo)
            self.assertEqual(first['hash'], second['hash'])
            rows, problems = dr.load_ledger(repo / self.policy['ledger']['path'], self.policy)
            self.assertEqual(problems, [])
            self.assertEqual(len(rows), 1)

    def test_same_id_changed_content_refused(self):
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(Path(td))
            dr.register(_record('D-1'), policy=self.policy, repo=repo)
            with self.assertRaises(dr.DecisionError) as ctx:
                dr.register(_record('D-1', effect=['run.lint']), policy=self.policy, repo=repo)
            self.assertIn('同键', str(ctx.exception))

    def test_same_scope_precondition_different_effect_is_conflict(self):
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(Path(td))
            dr.register(_record('D-1', effect=['run.tests']), policy=self.policy, repo=repo)
        a = _record('D-1', effect=['run.tests'])
        b = _record('D-2', effect=['run.lint'])
        self.assertTrue(dr.conflict(a, b, self.policy))
        report = dr.check([a, b], self.policy)
        self.assertEqual([x['decision_ids'] for x in report['conflicts']], [['D-1', 'D-2']])

    def test_different_scope_or_precondition_not_conflict(self):
        a = _record('D-1')
        self.assertFalse(dr.conflict(a, _record('D-2', scope='review'), self.policy))
        self.assertFalse(dr.conflict(a, _record('D-2', precondition=['spec.draft']), self.policy))

    def test_identical_decisions_are_redundant(self):
        a = _record('D-1')
        b = _record('D-2')
        self.assertTrue(dr.redundant(a, b, self.policy))
        self.assertEqual(dr.check([a, b], self.policy)['redundancies'][0]['decision_ids'], ['D-1', 'D-2'])

    def test_one_way_subsumption_is_not_redundant(self):
        broad = _record('D-1', precondition=['spec.sealed', 'budget.ok'], effect=['run.tests'])
        narrow = _record('D-2', precondition=['spec.sealed'], effect=['run.tests', 'run.lint'])
        self.assertTrue(dr.subsumes(broad, narrow, self.policy))
        self.assertFalse(dr.subsumes(narrow, broad, self.policy))
        self.assertFalse(dr.redundant(broad, narrow, self.policy))

    def test_register_rejects_new_conflict_without_writing(self):
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(Path(td))
            dr.register(_record('D-1', effect=['run.tests']), policy=self.policy, repo=repo)
            with self.assertRaises(dr.DecisionError) as ctx:
                dr.register(_record('D-2', effect=['run.lint']), policy=self.policy, repo=repo)
            self.assertIn('冲突', str(ctx.exception))
            rows, _ = dr.load_ledger(repo / self.policy['ledger']['path'], self.policy)
            self.assertEqual(len(rows), 1)

    def test_chain_tamper_is_red(self):
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(Path(td))
            dr.register(_record('D-1'), policy=self.policy, repo=repo)
            path = repo / self.policy['ledger']['path']
            row = json.loads(path.read_text(encoding='utf-8').splitlines()[0])
            row['scope'] = 'tampered'
            path.write_text(json.dumps(row, ensure_ascii=False) + '\n', encoding='utf-8')
            rows, problems = dr.load_ledger(path, self.policy)
            self.assertTrue(any(('hash' in p for p in problems)), problems)

    def test_policy_missing_section_refused(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / 'bad.toml'
            path.write_text("[schema]\nid='bad'\n", encoding='utf-8')
            with self.assertRaises(dr.DecisionError):
                dr.load_policy(path)
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'target': 'toolkit/devices/decision-registry/tests/contracts/test_decision_registry.py', 'env': {}, 'ledger': 'sandbox'}

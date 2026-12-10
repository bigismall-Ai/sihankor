"""病灶台账开口考题面（test_lesion_openings）——开口三面的自测。

三型（P4-B12·K-P2·lesion）：
  一、policy（读面）：现读政策件（源闭集／条目字段闭集／状态机／账字段闭集）。
  二、machine（读面）：机器四路病灶现算（读源件现况，不落账；不含人报账）。
  三、human（读面）：人报病灶现势（从事件账单遍推导，不落账）。

跑法（导入环境由命令/runner 给，本文件不改 sys.path）：
    python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）


全件在临时沙箱仓里跑（真政策件照抄＋夹具源件），不碰仓内主检出、不写生产病灶账。
"""
from __future__ import annotations
import desk_wake as _wake
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
import desk_gateway as _desk
import lesion
REPO = _wake.project_dir(Path(__file__))
TOOL = 'lesion'
LAW_PARTS = Path(_wake.rel('core_law')).parts
POLICY_SRC = _wake.path('core_law') / 'lesion-policy.toml'
FIX_MC = '[registry]\nschema = "model-coverage@1"\n\n[[unit]]\nname = "tool-alpha"\nkind = "tool"\ncoverage = "provisional"\nsince = "2026-11-20"\nreason = "夹具：待补数学模型"\n'
FIX_REG = '[registry]\nschema = "enforcement-registry@1"\n\n[[entry]]\nfact_id = "AGT-02"\nstatus = "broken"\n\n[[entry]]\nfact_id = "AGT-03"\nstatus = "broken"\n'
FIX_FB = json.dumps({'fb_id': 'fb-1', 'finding': '夹具：验尸发现一条', 'ts': '2026-11-20T00:00:00Z'}, ensure_ascii=False) + '\n'
FIX_MUT = '[mutation]\nname = "mut-alpha"\nstatus = "red"\n'

def _last_json(stdout: str) -> dict:
    for line in reversed(stdout.splitlines()):
        text = line.strip()
        if not text:
            continue
        return json.loads(text)
    raise AssertionError(f'命令无回执行：stdout={stdout!r}')

def _run(*argv: str) -> dict:
    """经总台跑 lesion；回执＝末行 JSON＋exit＋stdout＋stderr。"""
    env = dict(os.environ) if None is None else dict(None)
    res = _desk.call({'tool': TOOL, 'face': 'cli',
                      'payload': {'project_dir': str(_wake.project_dir()),
                                  'return_streams': True},
                      'cli': {'argv': [str(a) for a in argv], 'env': env}})
    out = (res.get('streams') or {}).get('stdout', '') or ''
    err = (res.get('streams') or {}).get('stderr', '') or ''
    return {'exit': res.get('device_exit_code'), 'json': _last_json(out),
            'stdout': out, 'stderr': err, 'envelope': res}

def _human_row(ledger_id: str='le-fix-01', source: str='human-report') -> str:
    """一行坏的人报账（字段闭集齐全，hash 是占位——负例夹具用）。"""
    return json.dumps({'id': ledger_id, 'event': 'reported', 'source': source, 'evidence_ref': 'docs:fix-1', 'found_at': '2026-11-20T00:00:00Z', 'state': 'open', 'prev_state': '', 'note': '夹具：人报一条', 'ts': '2026-11-20T00:00:00Z', 'prev': '0000000000000000', 'hash': '0' * 16}, ensure_ascii=False) + '\n'

class OpeningsBase(unittest.TestCase):
    """共用夹具：临时沙箱仓（真政策件＋四路夹具源件）。"""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix='lesion-openings-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = self.tmp / 'repo'
        law = self.root.joinpath(*LAW_PARTS)
        law.mkdir(parents=True)
        (law / 'mutations').mkdir()
        shutil.copy(POLICY_SRC, law / 'lesion-policy.toml')
        (law / 'model-coverage.toml').write_text(FIX_MC, encoding='utf-8')
        (law / 'enforcement-registry.toml').write_text(FIX_REG, encoding='utf-8')
        (law / 'feedback-queue.ndjson').write_text(FIX_FB, encoding='utf-8')
        (law / 'mut-alpha.mutations').write_text(FIX_MUT, encoding='utf-8')

    def run_face(self, face: str, root: Path | None=None) -> dict:
        return _run(face, '--root', str(root or self.root))

    def report_human(self, evidence: str='docs:fix-1') -> dict:
        """经设备自己的写面落一行人报记录（hash 链由设备算——测试不手抄）。"""
        return _run('report', '--root', str(self.root), 'human-report', '--evidence', evidence)

    def snapshot(self, root: Path | None=None) -> list[str]:
        base = root or self.root
        return sorted((str(p.relative_to(base)) for p in base.rglob('*')))

class PolicyFaceTest(OpeningsBase):
    """型一：policy 读面。"""

    def test_10_policy_lists_closed_sets(self):
        res = self.run_face('policy')
        self.assertEqual(res['exit'], 0, res['stdout'])
        self.assertEqual(res['json']['status'], 'ok')
        policy = res['json']['detail']['policy']
        self.assertIn('human-report', policy['schema']['sources'])
        self.assertIn('open', policy['entry']['states'])
        self.assertIn('fields', policy['ledger'])

    def test_11_policy_rejects_extra_argument(self):
        """负例：policy 是零参命令——多给参数即用法错（退 2）。"""
        res = _run('policy', '--root', str(self.root), '多余')
        self.assertEqual(res['exit'], 2, res['stdout'])
        self.assertEqual(res['json']['status'], 'reject')

    def test_12_policy_fails_closed_when_policy_file_absent(self):
        """负例：政策件缺件即红（退 1，fail-closed）——不许当空政策读。"""
        empty = self.tmp / 'empty-repo'
        empty.joinpath(*LAW_PARTS).mkdir(parents=True)
        res = self.run_face('policy', root=empty)
        self.assertEqual(res['exit'], 1, res['stdout'])
        self.assertEqual(res['json']['status'], 'reject')

class MachineFaceTest(OpeningsBase):
    """型二：machine 读面。"""

    def test_20_machine_reports_four_machine_sources(self):
        res = self.run_face('machine')
        self.assertEqual(res['exit'], 0, res['stdout'])
        self.assertEqual(res['json']['status'], 'ok')
        detail = res['json']['detail']
        self.assertEqual(detail['count'], len(detail['lesions']))
        ids = {row['id'] for row in detail['lesions']}
        self.assertIn('model-coverage-yellow/tool-alpha', ids)
        self.assertIn('registry-broken/AGT-02', ids)
        self.assertFalse([r for r in detail['lesions'] if r['source'] == 'human-report'])

    def test_21_machine_is_index_not_copy(self):
        """负例（真能杀）：机器面是索引不是拷贝——改源件即改聚合。"""
        mc = self.root.joinpath(*LAW_PARTS, 'model-coverage.toml')
        mc.write_text(mc.read_text(encoding='utf-8') + '\n[[unit]]\nname = "tool-delta"\nkind = "tool"\ncoverage = "provisional"\nreason = "夹具：再来一条"\n', encoding='utf-8')
        res = self.run_face('machine')
        self.assertEqual(res['exit'], 0, res['stdout'])
        ids = {row['id'] for row in res['json']['detail']['lesions']}
        self.assertIn('model-coverage-yellow/tool-delta', ids)

    def test_22_machine_never_writes(self):
        before = self.snapshot()
        self.run_face('machine')
        self.assertEqual(before, self.snapshot(), '只读面竟在盘上落了件')

class HumanFaceTest(OpeningsBase):
    """型三：human 读面。"""

    def test_30_human_derives_from_ledger(self):
        """人报行经设备自己的写面落账，读面从账单遍推导现势。"""
        w = self.report_human()
        self.assertEqual(w['exit'], 0, w['stdout'])
        res = self.run_face('human')
        self.assertEqual(res['exit'], 0, res['stdout'])
        self.assertEqual(res['json']['status'], 'ok')
        detail = res['json']['detail']
        self.assertEqual(detail['count'], 1)
        row = detail['lesions'][0]
        self.assertEqual(row['source'], 'human-report')
        self.assertEqual(row['state'], 'open')
        self.assertEqual(row['evidence_ref'], 'docs:fix-1')

    def test_31_human_rejects_ledger_row_outside_closed_set(self):
        """负例（真能杀）：账行 source 越闭集即红（退 1）——不许静默吞掉。"""
        policy = lesion.load_policy(self.root / 'core' / 'law' / 'lesion-policy.toml')
        ledger = lesion.ledger_path(self.root, policy)
        ledger.parent.mkdir(parents=True, exist_ok=True)
        ledger.write_text(_human_row('le-fix-02', source='not-a-source'), encoding='utf-8')
        res = self.run_face('human')
        self.assertEqual(res['exit'], 1, res['stdout'])
        self.assertEqual(res['json']['status'], 'reject')
        self.assertTrue(res['json']['detail']['problems'], '越闭集却没带红单')

    def test_32_human_rejects_extra_argument(self):
        """负例：human 是零参命令——多给参数即用法错（退 2）。"""
        res = _run('human', '--root', str(self.root), '多余')
        self.assertEqual(res['exit'], 2, res['stdout'])
        self.assertEqual(res['json']['status'], 'reject')

    def test_33_human_never_writes(self):
        self.report_human()
        before = self.snapshot()
        self.run_face('human')
        self.assertEqual(before, self.snapshot(), '只读面竟在盘上落了件')
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

"""执法登记册开口考题面（test_enforcement_registry_openings）——开口三面的自测。

三型（P3-B11-OPENINGS 第一批·enforcement_registry）：
  一、verify-at（读面·可传仓根与账路）：在指定登记册／模型目录／账路下做全判读；
      判读面读不了即红（fail-closed，防 jam）。
  二、ledger-read（读面·可指定账路）：装载指定账路的门禁台账。
  三、ledger-append（写面·可指定账路）：追一行门禁台账（只追加）。

跑法（导入环境由命令/runner 给，本文件不改 sys.path）：
    python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）


替身账路一律落临时目录（不碰生产门禁账 core/law/gate-ledger.ndjson）。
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
REPO = _wake.project_dir(Path(__file__))
TOOL = 'enforcement-registry'

def _last_json(stdout: str) -> dict:
    for line in reversed(stdout.splitlines()):
        text = line.strip()
        if not text:
            continue
        return json.loads(text)
    raise AssertionError(f'命令无回执行：stdout={stdout!r}')

def _run(*argv: str) -> dict:
    """经总台跑 enforcement-registry；回执＝末行 JSON＋exit＋stderr。"""
    env = dict(os.environ) if None is None else dict(None)
    res = _desk.call({'tool': TOOL, 'face': 'cli',
                      'payload': {'project_dir': str(_wake.project_dir()),
                                  'return_streams': True},
                      'cli': {'argv': [str(a) for a in argv], 'env': env}})
    out = (res.get('streams') or {}).get('stdout', '') or ''
    err = (res.get('streams') or {}).get('stderr', '') or ''
    return {'exit': res.get('device_exit_code'), 'json': _last_json(out),
            'stdout': out, 'stderr': err, 'envelope': res}

class OpeningsBase(unittest.TestCase):
    """共用夹具：临时替身账路。"""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix='er-openings-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.ledger = self.tmp / 'gate.ndjson'

class VerifyAtFaceTest(OpeningsBase):
    """型一：verify-at 读面（可传仓根与账路）。"""

    def test_10_verify_at_reports_judgement_face(self):
        """判读面（登记册／模型目录／账路）随回执带出——调用方看得见判在哪。"""
        res = _run('verify-at')
        self.assertIn('exit', res)
        detail = res['json']['detail']
        for key in ('registry', 'model_dir', 'ledger', 'problems', 'counts'):
            self.assertIn(key, detail, f'判读面缺键 {key}')

    def test_11_verify_at_with_missing_registry_refuses(self):
        """登记册缺件 ⇒ 判读面读不了即红（fail-closed，防 jam，不返回空结果冒充绿）。"""
        res = _run('verify-at', '--registry', str(self.tmp / 'nope.toml'))
        self.assertNotEqual(res['exit'], 0, '缺登记册竟绿了')
        detail = res['json']['detail']
        self.assertTrue(detail.get('problems'), '缺登记册没带红单')

    def test_12_verify_at_matches_plain_verify_on_same_face(self):
        """同一判读面下，verify-at 与既有 verify 的判读结论一致（不另立一套口径）。"""
        at = _run('verify-at')
        plain = _run('verify')
        self.assertEqual(at['json']['detail']['problems'], plain['json']['detail']['problems'], 'verify-at 与 verify 的判读结论不一致')
        self.assertEqual(at['exit'], plain['exit'])

class LedgerReadFaceTest(OpeningsBase):
    """型二：ledger-read 读面。"""

    def test_20_ledger_read_returns_written_row(self):
        _run('ledger-append', '--ledger', str(self.ledger), '--results', '{"自检":"ok"}')
        res = _run('ledger-read', '--ledger', str(self.ledger))
        self.assertEqual(res['exit'], 0, res['stdout'])
        detail = res['json']['detail']
        self.assertEqual(detail['rows'], 1)
        self.assertEqual(detail['events'][0]['gates'], {'自检': 'ok'})

    def test_21_ledger_read_on_missing_ledger_refuses(self):
        """账路缺件即红（fail-closed，不当空账读）。"""
        res = _run('ledger-read', '--ledger', str(self.tmp / 'nothing.ndjson'))
        self.assertNotEqual(res['exit'], 0, '缺账路竟绿了')

class LedgerAppendFaceTest(OpeningsBase):
    """型三：ledger-append 写面。"""

    def test_30_ledger_append_writes_one_row(self):
        res = _run('ledger-append', '--ledger', str(self.ledger), '--results', '{"自检":"ok","覆盖":"ok"}')
        self.assertEqual(res['exit'], 0, res['stdout'])
        row = res['json']['detail']['row']
        self.assertEqual(row['gates'], {'自检': 'ok', '覆盖': 'ok'})
        self.assertIn('gates_sha', row)

    def test_31_ledger_append_rejects_broken_json(self):
        res = _run('ledger-append', '--ledger', str(self.ledger), '--results', 'not-json')
        self.assertNotEqual(res['exit'], 0, '坏 JSON 竟绿了')
        blob = res['stdout'] + res['stderr']
        self.assertIn('JSON', blob)

    def test_32_ledger_append_requires_results(self):
        res = _run('ledger-append', '--ledger', str(self.ledger))
        self.assertNotEqual(res['exit'], 0, '缺参数竟绿了')
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

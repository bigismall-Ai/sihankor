"""租约工具开口考题面（test_lease_openings）——开口四面的自测。

四型（P3-B11-OPENINGS 第一批·lease）：
  一、read（读面·可指定账路）：装载即验；账链红随回执带出。
  二、append（写面·可指定账路）：追一行租约账（只追加、prev/hash 由本件补）。
  三、derive（读面）：按账路推导租约现势（状态＋漂移；纯函数，不写账）。
  四、policy（读面）：现读政策件（状态／事件／账字段闭集）。

跑法（导入环境由命令/runner 给，本文件不改 sys.path）：
    python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）


替身账路一律落临时目录（不碰生产租约账 core/law/lease.ndjson）。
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
TOOL = 'lease'
BODY_FIELDS = ('lease_id', 'event', 'ts', 'branch', 'base_commit', 'worktree', 'holder', 'sealed_at', 'run_id', 'note')

def _last_json(stdout: str) -> dict:
    for line in reversed(stdout.splitlines()):
        text = line.strip()
        if not text:
            continue
        return json.loads(text)
    raise AssertionError(f'命令无回执行：stdout={stdout!r}')
_DEVICE_TICKET = json.dumps({'read_mode': 'legacy', 'write_mode': 'legacy_only', 'ticket': 'b035-lease-openings', 'by': 'test', 'at': '2026-12-09T00:00:00Z'}, ensure_ascii=False, sort_keys=True)
_DEVICE_ENV = {'SIH_LEDGER_MODE_SESSION': _DEVICE_TICKET}

def _run(*argv: str) -> dict:
    """经总台跑 lease；回执＝末行 JSON＋exit＋stderr（沙盒约定随调用带过去）。"""
    env = dict(_DEVICE_ENV)
    res = _desk.call({'tool': TOOL, 'face': 'cli',
                      'payload': {'project_dir': str(_wake.project_dir()),
                                  'return_streams': True},
                      'cli': {'argv': [str(a) for a in argv], 'env': env}})
    out = (res.get('streams') or {}).get('stdout', '') or ''
    err = (res.get('streams') or {}).get('stderr', '') or ''
    return {'exit': res.get('device_exit_code'), 'json': _last_json(out),
            'stdout': out, 'stderr': err, 'envelope': res}

def _row(lease_id: str='ls-1', event: str='sealed') -> dict:
    """一行租约账（字段闭集齐全——照政策件的字段闭集）。"""
    return {'lease_id': lease_id, 'event': event, 'ts': '2026-12-08T00:00:00Z', 'branch': 'law/probe', 'base_commit': '0' * 40, 'worktree': '', 'holder': 'tester', 'sealed_at': '2026-12-08T00:00:00Z', 'run_id': 'r1', 'note': '开口考题'}

class OpeningsBase(unittest.TestCase):
    """共用夹具：临时替身账路。"""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix='lease-openings-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.ledger = self.tmp / 'lease.ndjson'

    def append(self, row: dict, ledger: Path | None=None) -> dict:
        return _run('append', '--ledger', str(ledger or self.ledger), '--row', json.dumps(row, ensure_ascii=False))

class ReadFaceTest(OpeningsBase):
    """型一：read 读面。"""

    def test_10_read_returns_written_row(self):
        self.append(_row())
        res = _run('read', '--ledger', str(self.ledger))
        self.assertEqual(res['exit'], 0, res['stdout'])
        detail = res['json']['detail']
        self.assertEqual(detail['rows'], 1)
        self.assertEqual(detail['events'][0]['lease_id'], 'ls-1')
        self.assertEqual(detail['events'][0]['event'], 'sealed')
        self.assertEqual(detail['problems'], [])

    def test_11_read_on_missing_ledger_is_empty_and_green(self):
        res = _run('read', '--ledger', str(self.tmp / 'nothing-here.ndjson'))
        self.assertEqual(res['exit'], 0, res['stdout'])
        self.assertEqual(res['json']['detail']['rows'], 0)

    def test_12_read_reports_tampered_chain(self):
        """账链被改过 ⇒ 读面带红单（不静默当好账读）。"""
        self.append(_row())
        text = self.ledger.read_text(encoding='utf-8')
        self.ledger.write_text(text.replace('law/probe', 'law/tampered'), encoding='utf-8')
        res = _run('read', '--ledger', str(self.ledger))
        self.assertNotEqual(res['exit'], 0, '篡改账竟绿了')
        self.assertTrue(res['json']['detail']['problems'], '篡改账没带红单')

class AppendWriteFaceTest(OpeningsBase):
    """型二：append 写面。"""

    def test_20_append_writes_one_row(self):
        res = self.append(_row())
        self.assertEqual(res['exit'], 0, res['stdout'])
        self.assertEqual(res['json']['detail']['lease_id'], 'ls-1')
        self.assertEqual(res['json']['detail']['event'], 'sealed')
        read = _run('read', '--ledger', str(self.ledger))
        self.assertEqual(read['json']['detail']['rows'], 1)

    def test_21_append_second_row_chains_on_first(self):
        self.append(_row('ls-1', 'sealed'))
        self.append(_row('ls-1', 'renewed'))
        read = _run('read', '--ledger', str(self.ledger))
        events = read['json']['detail']['events']
        self.assertEqual(len(events), 2)
        self.assertEqual(events[1]['prev'], events[0]['hash'], '第二行没接第一行的链')

    def test_22_append_rejects_field_outside_closed_set(self):
        bad = _row()
        del bad['holder']
        res = self.append(bad)
        self.assertNotEqual(res['exit'], 0, '字段闭集越型竟绿了')
        blob = res['stdout'] + res['stderr']
        self.assertIn('闭集', blob)

    def test_23_append_rejects_event_outside_closed_set(self):
        bad = _row()
        bad['event'] = 'no-such-event'
        res = self.append(bad)
        self.assertNotEqual(res['exit'], 0, '事件闭集越型竟绿了')
        blob = res['stdout'] + res['stderr']
        self.assertIn('闭集', blob)

    def test_24_append_rejects_broken_json(self):
        res = _run('append', '--ledger', str(self.ledger), '--row', 'not-json')
        self.assertNotEqual(res['exit'], 0, '坏 JSON 竟绿了')
        blob = res['stdout'] + res['stderr']
        self.assertIn('JSON', blob)

class DeriveFaceTest(OpeningsBase):
    """型三：derive 读面。"""

    def test_30_derive_reports_state_and_drift(self):
        self.append(_row())
        res = _run('derive', '--ledger', str(self.ledger), '--repo', str(self.tmp))
        self.assertEqual(res['exit'], 0, res['stdout'])
        leases = res['json']['detail']['leases']
        self.assertEqual(len(leases), 1)
        self.assertEqual(leases[0]['lease_id'], 'ls-1')
        self.assertEqual(leases[0]['state'], 'sealed')
        self.assertIn('drift', leases[0])

    def test_31_derive_never_writes(self):
        before = sorted((p.name for p in self.tmp.iterdir()))
        _run('derive', '--ledger', str(self.tmp / 'absent.ndjson'), '--repo', str(self.tmp))
        after = sorted((p.name for p in self.tmp.iterdir()))
        self.assertEqual(before, after, '只读面竟在盘上落了件')

class PolicyFaceTest(OpeningsBase):
    """型四：policy 读面。"""

    def test_40_policy_lists_closed_sets(self):
        res = _run('policy')
        self.assertEqual(res['exit'], 0, res['stdout'])
        detail = res['json']['detail']
        self.assertIn('sealed', detail['states']['closed_set'])
        self.assertIn('sealed', detail['events']['closed_set'])
        self.assertIn('fields', detail['ledger'])

    def test_41_policy_creates_no_database(self):
        before = sorted((p.name for p in self.tmp.iterdir()))
        _run('policy')
        after = sorted((p.name for p in self.tmp.iterdir()))
        self.assertEqual(before, after, '只读面竟在盘上落了件')
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

"""台账底座开口考题面（test_ledgerdb_openings）——开口三面的自测。

三型（P3-B11-OPENINGS 第一批·ledgerdb）：
  一、events（读面）：可指定账路读事件行；行形照 EVENT_COLUMNS；库不在盘即红（不建空库）。
  二、append（写面）：可指定账路追一行；只追加、哈希链接现有链；流名越政策声明即拒。
  三、policy（读面）：现读政策件——流声明／链参数／库路缺省，调用方据此知道能往哪写。

跑法（导入环境由命令/runner 给，本文件不改 sys.path）：
    python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）


本件只验**开口面**（命令级）；底座本身的七型考题在 runtime/tests/test_ledgerdb.py。
库路一律显式临时路径（不碰生产库 ~/.sih/sihankor/ledger.sqlite）。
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
TOOL = 'ledgerdb'

def _last_json(stdout: str) -> dict:
    """末行单行 JSON（开口面的回执契约；解析不出即红）。"""
    for line in reversed(stdout.splitlines()):
        text = line.strip()
        if not text:
            continue
        return json.loads(text)
    raise AssertionError(f'命令无回执行：stdout={stdout!r}')

class OpeningsBase(unittest.TestCase):
    """共用夹具：临时库路（显式 --db）＋经总台跑开口命令。"""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix='ledgerdb-openings-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.db = self.tmp / 'ledger.sqlite'

    def run_cli(self, *argv: str) -> dict:
        """经总台（boot.call）跑 ledgerdb；回执＝末行 JSON＋exit。"""
        res = _desk.call({'tool': TOOL, 'face': 'cli',
                          'payload': {'project_dir': str(_wake.project_dir()),
                                      'return_streams': True},
                          'cli': {'argv': [str(a) for a in argv], 'env': dict(os.environ)}})
        self.addCleanup(lambda: None)
        out = (res.get('streams') or {}).get('stdout', '') or ''
        err = (res.get('streams') or {}).get('stderr', '') or ''
        return {'exit': res.get('device_exit_code'), 'json': _last_json(out),
                'stdout': out, 'stderr': err, 'envelope': res}

    def append(self, stream: str, kind: str, entity: str, payload: dict) -> dict:
        return self.run_cli('append', '--db', str(self.db), '--stream', stream, '--kind', kind, '--entity', entity, '--payload', json.dumps(payload, ensure_ascii=False))

class EventsReadFaceTest(OpeningsBase):
    """型一：events 读面——可指定账路、行形照面、缺库即红。"""

    def test_10_events_reads_written_row(self):
        self.append('lease', 'sealed', 'ls-1', {'note': '读面行'})
        res = self.run_cli('events', '--db', str(self.db))
        self.assertEqual(res['exit'], 0, res['stdout'])
        detail = res['json']['detail']
        self.assertEqual(detail['count'], 1)
        row = detail['rows'][0]
        for key in ('seq', 'ts', 'stream', 'kind', 'entity_key', 'payload', 'prev_hash', 'hash', 'origin', 'legacy_line', 'dedup_key'):
            self.assertIn(key, row, f'行形缺键 {key}')
        self.assertEqual(row['stream'], 'lease')
        self.assertEqual(row['entity_key'], 'ls-1')
        self.assertEqual(row['payload'], {'note': '读面行'})

    def test_11_events_filters_by_stream(self):
        self.append('lease', 'sealed', 'ls-1', {})
        self.append('gate', 'gate_run', 'c-1', {})
        res = self.run_cli('events', '--db', str(self.db), '--stream', 'lease')
        self.assertEqual(res['exit'], 0, res['stdout'])
        detail = res['json']['detail']
        self.assertEqual(detail['count'], 1)
        self.assertEqual(detail['rows'][0]['stream'], 'lease')

    def test_12_events_on_missing_db_refuses_and_creates_nothing(self):
        missing = self.tmp / 'not-there.sqlite'
        res = self.run_cli('events', '--db', str(missing))
        self.assertNotEqual(res['exit'], 0, '缺库竟绿了')
        self.assertFalse(missing.exists(), '只读面竟建了空库')

    def test_13_events_rejects_stream_outside_policy(self):
        self.append('lease', 'sealed', 'ls-1', {})
        res = self.run_cli('events', '--db', str(self.db), '--stream', 'no-such-stream')
        self.assertNotEqual(res['exit'], 0, '越闭集流名竟绿了')
        self.assertIn('流名不在政策声明内', res['stdout'] + res['stderr'])

class AppendWriteFaceTest(OpeningsBase):
    """型二：append 写面——只追加、链接着、越型即拒。"""

    def test_20_append_writes_one_row_with_chain(self):
        res = self.append('lease', 'sealed', 'ls-1', {'note': '写面行'})
        self.assertEqual(res['exit'], 0, res['stdout'])
        detail = res['json']['detail']
        self.assertEqual(detail['seq'], 1)
        self.assertEqual(detail['stream'], 'lease')
        self.assertEqual(detail['entity_key'], 'ls-1')
        self.assertTrue(detail['hash'])
        read = self.run_cli('events', '--db', str(self.db))
        row = read['json']['detail']['rows'][0]
        self.assertEqual(row['prev_hash'], 'GENESIS-LEDGER')
        self.assertEqual(row['hash'], detail['hash'])

    def test_21_append_second_row_chains_on_first(self):
        self.append('lease', 'sealed', 'ls-1', {})
        second = self.append('lease', 'returned', 'ls-1', {})
        self.assertEqual(second['json']['detail']['seq'], 2)
        read = self.run_cli('events', '--db', str(self.db))
        rows = read['json']['detail']['rows']
        self.assertEqual(rows[1]['prev_hash'], rows[0]['hash'], '第二行没接第一行的链')

    def test_22_append_rejects_stream_outside_policy(self):
        res = self.run_cli('append', '--db', str(self.db), '--stream', 'no-such-stream', '--kind', 'sealed', '--entity', 'x', '--payload', '{}')
        self.assertNotEqual(res['exit'], 0, '越闭集流名竟绿了')
        self.assertIn('流名不在政策声明内', res['stdout'] + res['stderr'])

    def test_23_append_rejects_broken_payload(self):
        res = self.run_cli('append', '--db', str(self.db), '--stream', 'lease', '--kind', 'sealed', '--entity', 'x', '--payload', 'not-json')
        self.assertNotEqual(res['exit'], 0, '坏 payload 竟绿了')
        self.assertIn('--payload 不是合法 JSON', res['stdout'] + res['stderr'])

    def test_24_append_requires_its_arguments(self):
        res = self.run_cli('append', '--db', str(self.db), '--stream', 'lease')
        self.assertNotEqual(res['exit'], 0, '缺参数竟绿了')

class PolicyReadFaceTest(OpeningsBase):
    """型三：policy 读面——现读政策件（流声明／链参数／库路缺省）。"""

    def test_30_policy_lists_streams_and_chain(self):
        res = self.run_cli('policy')
        self.assertEqual(res['exit'], 0, res['stdout'])
        detail = res['json']['detail']
        for stream in ('gate', 'lease', 'signoffs', 'taskbook-runs'):
            self.assertIn(stream, detail['streams'], f'流声明缺 {stream}')
        self.assertEqual(detail['chain']['algorithm'], 'sha256')
        self.assertIn('default_path', detail['db'])

    def test_31_policy_creates_no_database(self):
        before = sorted((p.name for p in self.tmp.iterdir()))
        self.run_cli('policy')
        after = sorted((p.name for p in self.tmp.iterdir()))
        self.assertEqual(before, after, '只读面竟在盘上落了件')
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}

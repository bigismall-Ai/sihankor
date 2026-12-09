"""基线快照工具单测（test_ledger_baseline_snapshot）——副本夹具上跑正例、负例、零写。

夹具＝一份合成的旧库副本（真实 prod-copy 的副本只在本机 B 线用到；考题件自造小库
保证不依赖外部件）。核心断言：快照工具**零写源库**（前后 sha 相同）、输出面字段齐、
档案面同拍、负例（缺件／坏档案／缺 out）失败关闭。

跑法：:

    python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）
"""
from __future__ import annotations
import desk_wake as _wake
import contextlib
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
REPO = _wake.project_dir(Path(__file__))
sys.path.insert(0, str(REPO / 'tools'))
import ledgerdb
import ledger_baseline_snapshot as bl
TS = '2026-12-07T00:00:00Z'

def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()

class BaselineSnapshotTest(unittest.TestCase):

    def setUp(self) -> None:
        self.tmp_ctx = tempfile.TemporaryDirectory(prefix='baseline-snap-')
        self.addCleanup(self.tmp_ctx.cleanup)
        self.tmp = Path(self.tmp_ctx.name).resolve()
        self.db = self.tmp / 'ledger.sqlite'
        self.archive = self.tmp / 'epoch-x.ndjson'
        self._make_db()
        self.archive.write_text('{"seq":1}\n{"seq":2}\n', encoding='utf-8')

    def _make_db(self) -> None:
        conn = ledgerdb.connect(self.db)
        try:
            ledgerdb.init_db(conn)
            ledgerdb.append_event(conn, 'gate', 'gate_run', 'c1', {'ts': TS}, ts=TS)
            ledgerdb.append_event(conn, 'lease', 'lease_event', 'l1', {'ts': TS}, ts=TS)
        finally:
            conn.close()

    def _run(self, argv: list[str]) -> tuple[int, dict]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = bl.main(argv)
        return (code, json.loads(out.getvalue().splitlines()[-1]))

    def test_positive_snapshot_fields_and_zero_write(self) -> None:
        before = _sha256(self.db)
        out = self.tmp / 'out' / 'baseline.json'
        code, payload = self._run(['--db', str(self.db), '--out', str(out), '--archive', str(self.archive)])
        self.assertEqual(code, 0, payload)
        self.assertEqual(_sha256(self.db), before, '快照必须零写源库')
        face = json.loads(out.read_text(encoding='utf-8'))['detail']
        for key in ('bytes', 'sha256', 'user_version', 'integrity', 'columns', 'rows', 'counts'):
            self.assertIn(key, face)
        self.assertEqual(face['sha256'], before)
        self.assertEqual(face['integrity'], ['ok'])
        self.assertEqual(face['rows'], 2)
        self.assertEqual(face['counts'], {'gate': 1, 'lease': 1})
        self.assertIn(str(self.archive), face['archives'])
        self.assertEqual(face['archives'][str(self.archive)]['rows'], 2)

    def test_plan_touches_nothing(self) -> None:
        before_db = _sha256(self.db)
        code, payload = self._run(['--plan'])
        self.assertEqual(code, 2)
        self.assertEqual(payload['status'], 'plan')
        self.assertEqual(_sha256(self.db), before_db)

    def test_negative_missing_out_arg(self) -> None:
        code, payload = self._run(['--db', str(self.db)])
        self.assertEqual(code, 2)
        self.assertEqual(payload['status'], 'usage')

    def test_negative_absent_db(self) -> None:
        code, payload = self._run(['--db', str(self.tmp / 'nope.sqlite'), '--out', str(self.tmp / 'o.json')])
        self.assertEqual(code, 1)
        self.assertEqual(payload['status'], 'red')
        self.assertFalse((self.tmp / 'o.json').exists(), '红即不写 out')

    def test_negative_absent_archive(self) -> None:
        code, payload = self._run(['--db', str(self.db), '--out', str(self.tmp / 'o.json'), '--archive', str(self.tmp / 'missing.ndjson')])
        self.assertEqual(code, 1)
        self.assertEqual(payload['status'], 'red')
        self.assertTrue(any(('档案缺件' in p for p in payload['detail']['problems'])))

    def test_negative_nonempty_wal(self) -> None:
        before = _sha256(self.db)
        Path(str(self.db) + '-wal').write_bytes(b'x' * 4)
        code, payload = self._run(['--db', str(self.db), '--out', str(self.tmp / 'o.json')])
        self.assertEqual(code, 1)
        self.assertTrue(any(('WAL 非空' in p for p in payload['detail']['problems'])))
        self.assertEqual(_sha256(self.db), before)

    def test_source_never_written_via_shm_absence(self) -> None:
        shm = Path(str(self.db) + '-shm')
        if shm.is_file():
            os.unlink(shm)
        code, _ = self._run(['--db', str(self.db), '--out', str(self.tmp / 'o.json')])
        self.assertEqual(code, 0)
        self.assertFalse(shm.exists(), 'immutable 只读打开不应新建 -shm')
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'target': 'toolkit/devices/ledgerdb/tests/unit/test_ledger_baseline_snapshot.py', 'env': {}, 'ledger': 'sandbox'}

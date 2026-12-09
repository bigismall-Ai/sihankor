"""共享夹具 `_page_ledger_cutover`——冻结切正的**共用夹具**（一件当夹具用）。

为什么有这一份：冻结切正的共用夹具（临时旧库＋临时页根＋仓外档案路径＋跑 CLI
取末行 JSON）被 page-ledger 的一件当夹具用——搬后跨家 import 落空。规矩（R204／
R209）：**测试件不许 import 别的家的测试件**；被多家共用的那部分抽进**唯一登记的
夹具家**（``toolkit/devices/runtime-tests/tests/``），各家从这儿取。

本件只放**被共用的那部分**；**用例**留在原家（用例不许搬家）。

取法：裸名（夹具家本身在搜索路径上，见登记面 ``[homes] runtime_tests``）。

跑法（导入环境由命令/runner 给，本文件不改 sys.path）：
    python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations
import contextlib
import hashlib
import io
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock
import ledgerdb
from page_ledger import cli
from page_ledger.canon import canonical_json
from page_ledger.migrate import MIGRATED_STREAMS, freeze, migrate
from page_ledger.policy import load_policy
from page_ledger.store import PageStore

POLICY = load_policy()

TS = '2026-12-04T00:00:00Z'

def run_cli(argv: list[str]) -> tuple[int, dict]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = cli.main(argv)
    lines = [line for line in out.getvalue().splitlines() if line.strip()]
    return (code, json.loads(lines[-1]))

def gate_event(conn, commit: str, *, ts: str=TS, sha: str | None=None, origin: str='legacy') -> None:
    ledgerdb.append_event(conn, 'gate', 'gate_run', commit, {'ts': ts, 'commit': commit, 'dirty': False, 'gates': {'自检': 'ok'}, 'gates_sha': sha or 'gs-' + hashlib.sha256(commit.encode()).hexdigest()[:12]}, ts=ts, origin=origin)

def lease_event(conn, lease_id: str, event: str='sealed', *, ts: str=TS, origin: str='legacy') -> None:
    ledgerdb.append_event(conn, 'lease', event, lease_id, {'lease_id': lease_id, 'event': event, 'ts': ts}, ts=ts, origin=origin)

def run_event(conn, run_id: str, event: str='dispatched', *, ts: str=TS, origin: str='legacy') -> None:
    ledgerdb.append_event(conn, 'taskbook-runs', event, run_id, {'run_id': run_id, 'event': event, 'ts': ts}, ts=ts, origin=origin)

class CutoverBase(unittest.TestCase):
    """共用夹具：临时旧库（三流各若干 legacy 行）＋临时页根＋仓外档案路径。"""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix='page-ledger-cutover-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.old_db = self.tmp / 'sb' / 'old.sqlite'
        self.old_db.parent.mkdir(parents=True, exist_ok=True)
        self.root = self.tmp / 'ledger'
        self.archive = self.tmp / 'archive-out' / 'epoch-0.ndjson'
        self._seed_old_db()

    def _seed_old_db(self) -> None:
        conn = ledgerdb.connect(self.old_db, ledgerdb.load_policy())
        try:
            ledgerdb.init_db(conn)
            for commit in ('c1', 'c2', 'c3'):
                gate_event(conn, commit)
            gate_event(conn, 'live-c1', ts='2026-12-04T00:00:01Z', origin='live')
            for lid in ('ls1', 'ls2'):
                lease_event(conn, lid)
            lease_event(conn, 'ls-live', ts='2026-12-04T00:00:02Z', origin='live')
            for rid in ('r1', 'r2'):
                run_event(conn, rid)
            run_event(conn, 'r-live', ts='2026-12-04T00:00:03Z', origin='live')
        finally:
            conn.close()

    def append_gate(self, commit: str, *, ts: str, sha: str | None=None) -> None:
        conn = ledgerdb.connect(self.old_db, ledgerdb.load_policy())
        try:
            ledgerdb.init_db(conn)
            gate_event(conn, commit, ts=ts, sha=sha, origin='live')
        finally:
            conn.close()

    def seed_genesis(self) -> dict:
        return migrate(db_path=self.old_db, root=self.root, archive_path=self.archive)

    def authorized_freeze(self, **kwargs) -> dict:
        """只在合法临时 freeze/refreeze 窗口显式授权；窗口外不继承授权。"""
        with mock.patch.dict(os.environ, {'SIH_LEDGER_CUTOVER_AUTHORIZED': '1'}):
            return freeze(db_path=self.old_db, root=self.root, **kwargs)

    def pages(self) -> list[dict]:
        return list(PageStore(self.root, policy=POLICY).iter_pages())

    def expected_archive_bytes(self) -> bytes:
        """按 (stream, seq) 排序的规范 JSONL（与 freeze 同算式独立复算）。"""
        conn = ledgerdb.connect(self.old_db, ledgerdb.load_policy())
        rows: list[dict] = []
        try:
            for stream in MIGRATED_STREAMS:
                rows.extend(ledgerdb.iter_events(conn, stream))
        finally:
            conn.close()
        rows.sort(key=lambda row: (str(row.get('stream')), int(row.get('seq', 0))))
        return ''.join((canonical_json(row) + '\n' for row in rows)).encode('utf-8')

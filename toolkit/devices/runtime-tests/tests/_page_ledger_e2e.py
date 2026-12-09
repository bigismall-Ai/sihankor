"""共享夹具 `_page_ledger_e2e`——活页账 e2e 的**共用帮手**（三家当夹具用）。

为什么有这一份：e2e 的共用帮手（跑 CLI 取末行 JSON／落页／落 cutover 冻结水位线页／
题库时间戳与钥）被三件当夹具用（page-ledger 的两件＋runtime 的一件）——搬后跨家
import 落空。规矩（R204／R209）：**测试件不许 import 别的家的测试件**；被多家共用的
那部分抽进**唯一登记的夹具家**（``toolkit/devices/runtime-tests/tests/``），各家从这儿取。

本件只放**被共用的那部分**；e2e 的**用例**仍在
``tests/acceptance/py-page-ledger/test_page_ledger_e2e.py``（用例不许搬家）。

取法：``from _page_ledger_e2e import run_cli, emit_cutover, …``（裸名——夹具家本身在
搜索路径上，见登记面 ``[homes] runtime_tests``）。

跑法（导入环境由命令/runner 给，本文件不改 sys.path）：
    python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations
import contextlib
import hashlib
import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from page_ledger import cli, dag, writer
from page_ledger.index import PageIndex
from page_ledger.policy import load_policy
from page_ledger.store import PageStore
from page_ledger.writer import close_batch
POLICY = load_policy()
TEST_NOW = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(minutes=10)

def fixture_ts(offset_seconds: int=0) -> str:
    return (TEST_NOW + timedelta(seconds=offset_seconds)).strftime('%Y-%m-%dT%H:%M:%SZ')
TS = fixture_ts()
BATCH = 'batch:e2e-1'
KEY = bytes.fromhex('ab' * 32)

def run_cli(argv: list[str]) -> tuple[int, dict]:
    """跑 cli.main(argv)，捕获输出，返回（退出码, 末行 JSON）。"""
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = cli.main(argv)
    lines = [line for line in out.getvalue().splitlines() if line.strip()]
    return (code, json.loads(lines[-1]))

def write_page(root: Path, page: dict) -> Path:
    """测试用落页小件（store.write＋index.upsert，与 writer.emit 同序）。"""
    store = PageStore(root, policy=POLICY)
    path = store.write(page)
    index = PageIndex(root / 'index.sqlite')
    try:
        index.upsert(page, str(path))
    finally:
        index.close()
    return path

def emit_cutover(root: Path, genesis_page: dict, *, parents=None, ts: str=TS, name: str='epoch-e2e.ndjson', close: bool=True) -> dict:
    """诚实门（W3）前置：落一张 cutover 冻结水位线页＋在盘档案（显式 opt-in 才摊平）。

    与 migrate.freeze 同形：档案内容寻址、水位三流齐、refs 记 `page:<genesis>`。
    close=True 时立即收口（清单＋检查点，让该页被覆盖）；close=False 只发页。
    """
    directory = root.parent / 'archive'
    directory.mkdir(parents=True, exist_ok=True)
    archive_path = directory / name
    body = b'{"stream":"gate","seq":1}\n'
    archive_path.write_bytes(body)
    archive_root = 'ar:' + hashlib.sha256(body).hexdigest()
    rows = len(body.splitlines())
    watermarks = [{'stream': stream, 'rows': rows, 'legacy_rows': rows, 'max_seq': rows, 'last_hash': 'GENESIS-LEDGER'} for stream in ('gate', 'lease', 'taskbook-runs')]
    public = {'archive_root': archive_root, 'archive_page_count': rows, 'frozen_at': ts, 'watermarks': watermarks}
    refs = [f'archive:{archive_root}', f"page:{genesis_page['page_id']}"]
    batch_id = f'batch:cutover:{ts}:{archive_root[3:15]}'
    page = writer.emit(root=root, kind='cutover', entity_key=archive_root, semantic_key={'archive_root': archive_root}, decision=dict(public), payload=dict(public), parents=parents if parents is not None else dag.heads(list(PageStore(root, policy=POLICY).iter_pages())), refs=refs, by='moc', via='page_ledger e2e', batch_id=batch_id, ts=ts, policy=POLICY)
    if close:
        close_batch(root=root, batch_id=batch_id, by='moc', via='page_ledger e2e', ts=ts, policy=POLICY)
    return {'cutover': page, 'archive': archive_path, 'archive_root': archive_root}

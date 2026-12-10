"""共享夹具 `_page_ledger_adapters`——活页账适配器的**共用夹具**（三家当夹具用）。

为什么有这一份：适配器的共用夹具（临时库／页根／抽屉根＋双写模式开关＋冻结与
读面帮手）被三件当夹具用（page-ledger 的读投影件＋runtime 的两件）——搬后跨家
import 落空。规矩（R204／R209）：**测试件不许 import 别的家的测试件**；被多家
共用的那部分抽进**唯一登记的夹具家**（``toolkit/devices/runtime-tests/tests/``），
各家从这儿取。

本件只放**被共用的那部分**；适配器的**用例**仍在
``toolkit/devices/page-ledger/tests/unit/test_page_ledger_adapters.py``（用例不许搬家）。

取法：``from _page_ledger_adapters import AdapterBase, DEFAULT_LEDGER_LEASE, …``（裸名
——夹具家本身在搜索路径上，见登记面 ``[homes] runtime_tests``）。

跑法（导入环境由命令/runner 给，本文件不改 sys.path）：
    python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations
import desk_wake as _wake
import os
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
from _shared_lock import shared_test_lock
import enforcement_registry as er
import lease
import ledgerdb
import taskbook
from page_ledger.migrate import freeze as freeze_old_ledger
from page_ledger.migrate import migrate as migrate_old_ledger
from page_ledger.store import PageStore
from tests._ledger_mode import ModeSwitch
LEASE_POLICY_PATH = _wake.path('core_law') / 'lease-policy.toml'
TASKBOOK_POLICY_PATH = _wake.path('core_law') / 'taskbook-policy.toml'
DEFAULT_LEDGER_GATE = _wake.path('gate_ledger')
DEFAULT_LEDGER_LEASE = _wake.path('lease')
DEFAULT_LEDGER_RUNS = _wake.path('taskbook_runs')
KEY = 'ab' * 32
ENV_KEYS = ('SIH_LEDGER_DB', 'SIH_PAGE_LEDGER', 'SIH_LEDGER_HOME', 'SIH_BATCH_ID', 'SIH_SESSION_ID', 'SIH_DRAWER_KEY', 'SIH_DRAWER_ROOT', 'SIH_DRAWER_KEY_FILE', 'SIH_LEDGER_MODE_SESSION')

def fresh_ts(offset_seconds: int=0) -> str:
    """相对当前时间生成的「新鲜」时间戳（跨日运行不撞 48 小时 pending 过期窗）。"""
    stamp = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(seconds=offset_seconds)
    return stamp.strftime('%Y-%m-%dT%H:%M:%SZ')

class AdapterBase(unittest.TestCase):
    """共用夹具：临时库/页根/抽屉根，全部经环境指路；收尾逐键还原环境。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls._lock_ctx = shared_test_lock()
        cls._lock_ctx.__enter__()

    @classmethod
    def tearDownClass(cls) -> None:
        cls._lock_ctx.__exit__(None, None, None)

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix='page-ledger-adapt-')).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.db = self.tmp / 'ledger.sqlite'
        self.page_root = self.tmp / 'pageroot'
        self.drawer_root = self.tmp / 'drawer'
        self._saved = {key: os.environ.get(key) for key in ENV_KEYS}
        self._mode_switch = ModeSwitch()
        self.addCleanup(self._mode_switch.close)
        self.addCleanup(self._restore_env)
        # 跑测器按 __wake__.ledger=sandbox 注入会话票（dual_write/page_ledger）；夹具自带
        # 沙箱模式面（ModeSwitch），会话票若留着会盖过夹具——清掉，让夹具的环境与它注入的一致。
        # 会话模式覆盖是登记过的唯一通道；夹具自己不吃继承来的会话形态——
        # 模式一律由本夹具的 ModeSwitch（沙箱政策件 [page.mode]）显式声明。
        self.setenv('SIH_LEDGER_MODE_SESSION', None)
        self.setenv('SIH_LEDGER_DB', str(self.db))
        self.lease_policy = lease.load_policy(LEASE_POLICY_PATH)
        self.taskbook_policy = taskbook.load_policy(TASKBOOK_POLICY_PATH)

    def _restore_env(self) -> None:
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def setenv(self, key: str, value: str | None) -> None:
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value

    def flag_on(self) -> None:
        """双写开着——模式判据走**沙箱政策件**的 [page.mode] 段（旧旗 SIH_PAGE_LEDGER 已作废）。"""
        self._mode_switch.on()
        self.setenv('SIH_LEDGER_HOME', str(self.page_root))
        self.setenv('SIH_BATCH_ID', 'batch:adapt-1')
        self.setenv('SIH_DRAWER_KEY', KEY)
        self.setenv('SIH_DRAWER_ROOT', str(self.drawer_root))

    def flag_off(self) -> None:
        self._mode_switch.off()
        for key in ('SIH_LEDGER_HOME', 'SIH_BATCH_ID', 'SIH_SESSION_ID', 'SIH_DRAWER_KEY', 'SIH_DRAWER_ROOT', 'SIH_DRAWER_KEY_FILE'):
            self.setenv(key, None)

    def db_count(self, stream: str) -> int:
        """当前临时库某流行数（直连底座；表不在先建——空表＝0）。"""
        pol = ledgerdb.load_policy()
        conn = ledgerdb.connect(self.db, pol)
        try:
            ledgerdb.init_db(conn)
            return ledgerdb.count_events(conn, stream)
        finally:
            conn.close()

    def page_count(self) -> int:
        pages_dir = self.page_root / 'pages'
        if not pages_dir.is_dir():
            return 0
        return sum((1 for entry in pages_dir.iterdir() if entry.is_file()))

    def all_pages(self) -> list[dict]:
        return list(PageStore(self.page_root).iter_pages())

    def seed_genesis(self) -> None:
        """给页根先落 genesis（迁移空库）——双写前提（空账只允许 genesis）。"""
        if not self.db.is_file():
            pol = ledgerdb.load_policy()
            conn = ledgerdb.connect(self.db, pol)
            try:
                ledgerdb.init_db(conn)
            finally:
                conn.close()
        migrate_old_ledger(db_path=self.db, root=self.page_root, archive_path=self.tmp / 'archive.ndjson')

    def freeze_ledger(self) -> dict:
        """诚实门（W3）绿账前提：旧库→档案→cutover 页（立即收口＋贴检查点）。

        时序口径＝真实搬账顺序：**先让旧账 legacy 行导入旧库**（第一次读/写触发），
        再 freeze（legacy 归档案面），**之后**的业务行归活动面（须条条有页）。
        这避免两个方向的假红：冻结太晚⇒活动面里页在账而旧库缺页；冻结太早⇒
        legacy 行在冻结后才出现，被当成 live 行无页。
        档案落旧库同目录 archive/（verify 缺省候选面）。
        """
        er.load_ledger(er.LEDGER)
        lease.load_ledger(DEFAULT_LEDGER_LEASE, self.lease_policy)
        taskbook.load_runs(DEFAULT_LEDGER_RUNS, self.taskbook_policy)
        with mock.patch.dict(os.environ, {'SIH_LEDGER_CUTOVER_AUTHORIZED': '1'}):
            return freeze_old_ledger(db_path=self.db, root=self.page_root, by='moc')

    def lease_draft(self, lease_id: str, event: str='sealed', *, worktree: str='/tmp/wt-adapt', note: str='适配器考题', ts: str|None=None) -> dict:
        stamp = ts or '2026-12-03T00:00:00Z'
        return {'lease_id': lease_id, 'event': event, 'ts': stamp, 'branch': 'law/adapt', 'base_commit': '0' * 40, 'worktree': worktree, 'holder': 'test', 'sealed_at': stamp, 'run_id': 'run-adapt', 'note': note}

    def run_draft(self, run_id: str, event: str='dispatched', *, ts: str|None=None) -> dict:
        stamp = ts or '2026-12-03T00:01:00Z'
        return {'run_id': run_id, 'event': event, 'ts': stamp, 'spec_path': '/tmp/spec-adapt.md', 'spec_sha256': 'f' * 64, 'branch': 'law/adapt', 'worktree': '/tmp/wt-adapt', 'backend': 'local', 'seat': 'G', 'session_pid': 424242, 'output_file': '/tmp/out-adapt.md', 'note': '适配器考题', 'steps': []}


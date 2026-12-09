"""共享夹具 `_page_ledger_readover`——读投影/影子对表的**共用夹具**（三家当夹具用）。

为什么有这一份：读投影的共用夹具（适配器全套＋读旗的保存还原＋直改工作台）被三件
当夹具用（page-ledger 的读投影件＋runtime 的两件）——搬后跨家 import 落空。规矩
（R204／R209）：**测试件不许 import 别的家的测试件**；被多家共用的那部分抽进**唯一
登记的夹具家**（``toolkit/devices/runtime-tests/tests/``），各家从这儿取。

本件只放**被共用的那部分**；读投影的**用例**仍在
``toolkit/devices/page-ledger/tests/unit/test_page_ledger_readover.py``（用例不许搬家）。

取法：``from _page_ledger_readover import ReadoverBase``（裸名——夹具家本身在搜索
路径上，见登记面 ``[homes] runtime_tests``）。

跑法（导入环境由命令/runner 给，本文件不改 sys.path）：
    python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations
import os
import sqlite3
from _page_ledger_adapters import AdapterBase
class ReadoverBase(AdapterBase):
    """共用夹具：AdapterBase 全套（临时库/页根/env 还原）＋读旗的保存还原。"""

    def setUp(self) -> None:
        super().setUp()
        self._saved['SIH_PAGE_LEDGER_READ'] = os.environ.get('SIH_PAGE_LEDGER_READ')
        self.read_flag_on()

    def read_flag_on(self) -> None:
        """读面切页账——模式判据走**沙箱政策件**的 [page.mode] 段（旧旗已作废）。

        旧口径两旗独立（读切页 ≠ 双写开着）；用例里需要双写时用 flag_on() 显式开，
        两者互不牵动——故这里只切读面，写面沿用当前值。
        """
        self._mode_switch.read_pages()

    def read_flag_off(self) -> None:
        self._mode_switch.off()

    def set_ops(self, page_id: str, ops: dict) -> None:
        """直改本机工作台（篡改考题用；值按索引库口径 JSON 化落 TEXT）。"""
        import json
        conn = sqlite3.connect(str(self.page_root / 'index.sqlite'))
        try:
            conn.execute('DELETE FROM ops WHERE page_id = ?', (page_id,))
            for key, value in ops.items():
                conn.execute('INSERT INTO ops (page_id, key, value) VALUES (?, ?, ?)', (page_id, key, json.dumps(value)))
            conn.commit()
        finally:
            conn.close()

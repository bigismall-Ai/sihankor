"""共享夹具 `_page_ledger_migrate_signoffs`——签核迁移的**落账帮手**（一件当夹具用）。

为什么有这一份：签核迁移的落账帮手（按 canonical 行写签核账）被 runtime 的一件当
夹具用——搬后跨家 import 落空。规矩（R204／R209）：**测试件不许 import 别的家的
测试件**；被多家共用的那部分抽进**唯一登记的夹具家**
（``toolkit/devices/runtime-tests/tests/``），各家从这儿取。

本件只放**被共用的那部分**；**用例**留在原家（用例不许搬家）。

取法：裸名（夹具家本身在搜索路径上，见登记面 ``[homes] runtime_tests``）。

跑法（导入环境由命令/runner 给，本文件不改 sys.path）：
    python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations
from pathlib import Path
from _page_ledger_signoff_pages import _canon

def _write_ledger(path: Path, rows: list[dict]) -> bytes:
    raw = ''.join((_canon(row) + '\n' for row in rows)).encode('utf-8')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return raw

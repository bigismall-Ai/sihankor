"""跑测器的子进程唤醒引导（**件**形态，不是 ``-c`` 字符串）。

为什么是件（不是一行 ``-c``）：**multiprocessing 的 spawn 子进程会重放主模块**
（``multiprocessing.spawn._fixup_main_from_path``：把主模块按 ``__mp_main__`` 再跑一遍）。
主模块是**文件**时，重放会把本件的模块级唤醒引导在子进程里也跑一遍——子进程因此也拿到
唤醒上下文（它 import 产品件时不再 ``not_woken``）；``-c`` 形态没有这个效果
（子进程只继承 ``PYTHONPATH``，拿不到唤醒上下文——唤醒上下文是进程内状态，不随环境继承）。

本件只做两件事（**不私设规则**）：
  ① 建唤醒上下文（项目目录／路径面／账本语境——全从唤醒者的给件取，不猜、不扫）；
  ② 跑 unittest（只有 ``__main__`` 时跑；被重放时（``__mp_main__``）不跑）。

跑法（跑测器起子进程）：``python3 <本件> discover -s <目录> -t <目录> -p <件名> -v``
环境（跑测器给）：``SIH_DESK_PROJECT_DIR``（项目目录）｜``SIH_DESK_LEDGER``（账本语境 JSON）
｜``SIH_DESK_TICKET``（票 id）。
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

#: 项目目录只从唤醒者给的环境取（唤醒面不读环境变量——这一层是唤醒者的通道）。
_ROOT = Path(os.environ["SIH_DESK_PROJECT_DIR"]).resolve()

sys.path.insert(0, str(_ROOT / "py"))
import boot  # noqa: E402 同仓引导件（导入面靠它建）

_DIRS = [str(_ROOT / "py"), *boot.import_surface_dirs(_ROOT), str(_ROOT / "engine" / "runtime")]
for _d in reversed(_DIRS):
    if _d not in sys.path:
        sys.path.insert(0, _d)

import desk_wake  # noqa: E402 唤醒面（只求值）
import pathreg  # noqa: E402 路径取值面

desk_wake.wake(project_dir=_ROOT, paths=pathreg.Registry(_ROOT),
               ledger=json.loads(os.environ.get("SIH_DESK_LEDGER") or "{}"),
               ticket=os.environ.get("SIH_DESK_TICKET") or None)


def main() -> int:
    """跑 unittest（清单行给的 discover 参数原样转交）。"""
    import unittest
    unittest.main(module=None, argv=["unittest"] + sys.argv[1:])
    return 0


if __name__ == "__main__":
    sys.exit(main())

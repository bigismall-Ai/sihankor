#!/usr/bin/env python3
"""首写入口（ledger-first-write）——「用户第一条真实写入」的最小、可预期、不派工命令。

用法（生产，经包装；授权旗逐条前缀，包装本身不装）：

    SIH_LEDGER_WRITE_AUTHORIZED=1 env -u SIH_LEDGER_DB -u SIH_LEDGER_HOME \
      <仓根>/tools/ledger_writer.sh python3 <仓根>/tools/ledger_first_write.py

用法（演练，开关＋演练根内的库与页根）：

    SIH_LEDGER_WRITER_REHEARSAL=1 \
    SIH_LEDGER_DB=<演练根>/home/.sih/sihankor/ledger.sqlite \
    SIH_LEDGER_HOME=<演练根>/workspaces/SiAgent/sihankor/ledger \
    SIH_LEDGER_WRITE_AUTHORIZED=1 PYTHONDONTWRITEBYTECODE=1 \
      <仓根>/tools/ledger_writer.sh python3 <仓根>/tools/ledger_first_write.py

为什么有本件（2d 后补，ZCode 2026-12-07 抽核）：
    命令里用 `python3 -c 'import enforcement_registry …'` 的写法，导入路径第一位是
    **当前目录**；包装只设模式旗、不设 PYTHONPATH、也不改 cwd。用户从仓根照抄就会
    `ModuleNotFoundError: No module named 'enforcement_registry'`。本件把导入路径
    绑到**本文件自己的位置**（`<仓根>/py`），所以从任何目录跑都成立，且没有
    「别忘了写 PYTHONPATH」这种会抄错的地方。

只做一件事：往门禁账落**一行**（经 `enforcement_registry.append_ledger_row`，与真门跑
同一条写径），随后由双写落 gate_run 页＋批清单＋检查点。**不跑门、不派工**——所以页增量
恒为 3（若跑门，`真机运行时` 门会真派工多落 4 张 work_dispatch 页）。

边界：本件不设任何授权旗、不改页根；写闸与配对护栏照旧由 `ledgerdb`／`page_ledger` 判
（缺 `SIH_LEDGER_WRITE_AUTHORIZED=1` 即被写闸拒；库与页根错配即被配对护栏拒）。
stdout 末行单行 JSON；退出码 0＝落行成功，1＝被拒（红），2＝用法错。

**必须经包装（2d 后补第二闸）**：本件先看**模式**是否开着双写（判据＝法源政策件的
`[page.mode].write_mode`，或总台正门给的会话覆盖；旧旗 `SIH_PAGE_LEDGER` 已作废）。
未开时直接退 2、一行不落一页不发——不经包装直接跑会**只写库不发页**，留下「库有行、
页没有」的半截（今天最怕的状态）。
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

# 导入路径绑到本文件位置（不依赖 cwd、不依赖调用方设 PYTHONPATH）。
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "py"))



def _require_wrapper(argv: list[str]) -> int | None:
    """不经包装（双写未开）即拒：退 2，零写盘。返回 None＝放行。

    判据＝**模式**（法源政策件 [page.mode].write_mode ＝ dual_write，或总台正门给的
    会话覆盖）——旧旗 `SIH_PAGE_LEDGER` 已作废（模式不再由环境变量决定，R97.1／R97.2）。
    """
    from page_ledger.policy import resolve_mode  # noqa: PLC0415 晚加载：避免装载期循环
    mode = resolve_mode()
    if mode["write_mode"] == "dual_write":
        return None
    print(json.dumps({
        "tool": "ledger-first-write",
        "status": "usage",
        "detail": {
            "reason": "必须经 tools/ledger_writer.sh 跑（双写未开）",
            "hint": (
                "本件只该在包装里跑：包装按法源 [page.mode] 的 write_mode 决定双写，"
                "库与页才会一起落。直接跑会只写库、不发页，留下「库有行、页没有」的半截。"
            ),
            "correct_form": (
                "SIH_LEDGER_WRITE_AUTHORIZED=1 env -u SIH_LEDGER_DB -u SIH_LEDGER_HOME "
                "<仓根>/tools/ledger_writer.sh python3 <仓根>/tools/ledger_first_write.py"
            ),
            "argv": argv[1:],
            "write_mode": mode["write_mode"],
            "mode_source": mode["source"],
        },
    }, ensure_ascii=False))
    return 2

LABEL = "first-write"


def main(argv: list[str]) -> int:
    if any(arg in ("-h", "--help") for arg in argv[1:]):
        print(__doc__)
        return 0
    if len(argv) > 2:
        print(json.dumps({"tool": "ledger-first-write", "status": "usage",
                          "detail": {"reason": "本件只接受可选的 <标签> 一个参数",
                                     "argv": argv[1:]}}, ensure_ascii=False))
        return 2
    refused = _require_wrapper(argv)
    if refused is not None:
        return refused
    label = argv[1] if len(argv) == 2 else LABEL

    import enforcement_registry as er  # noqa: PLC0415  导入路径已在上方绑好

    try:
        row = er.append_ledger_row({str(label): "ok"})
    except Exception as exc:  # noqa: BLE001  被写闸／配对护栏拒＝红，原文照出
        print(json.dumps({"tool": "ledger-first-write", "status": "red",
                          "detail": {"label": str(label),
                                     "error": f"{type(exc).__name__}: {exc}"}},
                         ensure_ascii=False))
        return 1

    print(json.dumps({"tool": "ledger-first-write", "status": "ok",
                      "detail": {"label": str(label), "ts": row.get("ts"),
                                 "commit": row.get("commit"),
                                 "dirty": row.get("dirty"),
                                 "gates": row.get("gates")}},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

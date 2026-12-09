#!/usr/bin/env python3
"""共享帮手 `_tb_cli`——经总台跑 taskbook 子命令（四处重复并成这一份）。

P3-B11-OPENINGS 第一批：taskbook 开口（替身后端注入＋可指定账路）配套。

**为什么并成一份**：runtime/tests 下四件（test_lease／test_lease_cancel／
test_page_ledger_readover／test_page_ledger_work_gate）各抄了一份同款帮手，
抄漏处会各自漂。实现只此一份，调用点只 import。

**回执契约（四格）**：
    exit    —— 被跑设备的进程退出码（0 绿；1 红；2 用法错）
    status  —— 回执里的 status 字段（设备自报）
    detail  —— 回执里的 detail（设备自报）
    stderr  —— 设备的 stderr 全文（诊断用）

**末行 JSON 解析不出＝当场断言失败**（带 argv／exit／stdout 尾段／stderr 全文）：
命令崩了、输出不是 JSON、末行 JSON 不是对象——都算「设备没给出回执」。
**不许悄悄变成空串**（旧实现 `res.get("last_json") or {}` 会把「没回执」洗成
「status 空、detail 空」，测试据此断言等于在断言空气）。

跑法（导入环境由命令/runner 给，本文件不改 sys.path）：
    python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import sys
from pathlib import Path


from tests._dev_cli import dev_cli  # noqa: E402  共享帮手（经总台跑设备命令面·第十二批并一份）
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))

TOOL = "taskbook"


def tb_cli(*argv: str) -> dict:
    """经总台（boot.call）跑 taskbook 子命令；回执四格（exit／status／detail／stderr）。

    末行 JSON 解析不出 → 当场 AssertionError（消息带 argv／exit／stdout 尾段／stderr 全文）。
    （实现并入共享帮手 `_dev_cli`——第十一批四处抄一份会各自漂，第十二批并一份。）
    """
    return dev_cli(TOOL, *argv)


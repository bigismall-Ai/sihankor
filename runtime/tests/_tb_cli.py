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
    cd runtime && env PYTHONPATH=.:../py python3 -m unittest tests.test_ledgerdb_openings
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO / "py") not in sys.path:
    sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（按名取命令句柄／按名跑设备）

TOOL = "taskbook"


def _last_json(stdout: str) -> dict:
    """末行单行 JSON 对象；解析不出／不是对象＝当场断言失败（带 stderr 由调用方补）。"""
    for line in reversed(stdout.splitlines()):
        text = line.strip()
        if not text:
            continue
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise AssertionError(
                f"设备末行不是合法 JSON：{exc}｜末行原文={text[:200]!r}") from exc
        if not isinstance(payload, dict):
            raise AssertionError(
                f"设备末行 JSON 不是对象（实为 {type(payload).__name__}）：{text[:200]!r}")
        return payload
    raise AssertionError("设备无回执行（stdout 为空）")


def tb_cli(*argv: str) -> dict:
    """经总台（boot.call）跑 taskbook 子命令；回执四格（exit／status／detail／stderr）。

    末行 JSON 解析不出 → 当场 AssertionError（消息带 argv／exit／stdout 尾段／stderr 全文）。
    """
    args = [str(a) for a in argv]
    res = boot.call(TOOL, args)
    exit_code = int(res["exit"])
    stdout = res["stdout"] or ""
    stderr = res["stderr"] or ""
    try:
        payload = _last_json(stdout)
    except AssertionError as exc:
        raise AssertionError(
            f"{exc}｜argv={args}｜exit={exit_code}"
            f"｜stdout 尾段={stdout[-200:]!r}｜stderr={stderr!r}") from exc
    if "status" not in payload:
        raise AssertionError(
            f"设备回执缺 status 字段｜argv={args}｜exit={exit_code}"
            f"｜回执={payload!r}｜stderr={stderr!r}")
    return {"exit": exit_code,
            "status": str(payload.get("status", "")),
            "detail": payload.get("detail", {}),
            "stderr": stderr}

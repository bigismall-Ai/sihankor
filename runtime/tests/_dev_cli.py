#!/usr/bin/env python3
"""共享帮手 `_dev_cli`——**经总台**跑任一设备的具名子命令（第十二批·乙一段）。

为什么有这一份：§3.3 那批 cross 对的正解是「**就地改写成命令级断言**」——
测试不再 import 别的设备的函数，改成经总台（`boot.call`）起设备的命令面。
命令面的回执形状一致（末行单行 JSON），解析逻辑只此一份，别处抄一遍就会漂
（第十一批 `_tb_cli` 的教训：四处抄同一份helper，抄漏处各自漂）。
`_tb_cli`（taskbook 专用）现在转调本件。

**回执契约（四格）**：
    exit    —— 被跑设备的进程退出码（0 绿；1 红；2 用法错）
    status  —— 回执里的 status 字段（设备自报）
    detail  —— 回执里的 detail（设备自报）
    stderr  —— 设备的 stderr 全文（诊断用）

**末行 JSON 解析不出＝当场断言失败**（带 argv／exit／stdout 尾段／stderr 全文）：
命令崩了、输出不是 JSON、末行 JSON 不是对象——都算「设备没给出回执」。

跑法（导入环境由命令/runner 给，本文件不改 sys.path）：
    cd runtime && env PYTHONPATH=.:../py python3 -m unittest tests.test_ledgerdb_openings
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)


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


def dev_cli(tool: str, *argv: str) -> dict:
    """经总台（`boot.call`）跑设备的具名子命令；回执四格（exit／status／detail／stderr）。

    末行 JSON 解析不出 → 当场 AssertionError（消息带 argv／exit／stdout 尾段／stderr 全文）。
    """
    args = [str(a) for a in argv]
    res = boot.call(tool, args)
    exit_code = int(res["exit"])
    stdout = res["stdout"] or ""
    stderr = res["stderr"] or ""
    try:
        payload = _last_json(stdout)
    except AssertionError as exc:
        raise AssertionError(
            f"{exc}｜tool={tool}｜argv={args}｜exit={exit_code}"
            f"｜stdout 尾段={stdout[-200:]!r}｜stderr={stderr!r}") from exc
    if "status" not in payload:
        raise AssertionError(
            f"设备回执缺 status 字段｜tool={tool}｜argv={args}｜exit={exit_code}"
            f"｜回执={payload!r}｜stderr={stderr!r}")
    return {"exit": exit_code,
            "status": str(payload.get("status", "")),
            "detail": payload.get("detail", {}),
            "stderr": stderr}

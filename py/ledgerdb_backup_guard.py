#!/usr/bin/env python3
"""台账 SQLite backup 的缺省目标库撤销授权守卫。

只按目标身份设防：``is_default_target=True`` 时，backup 开始前、progress
回调前后都现查授权；授权被撤销立即 fail-closed。缺省库若只是只读源，或目标
是非缺省库，则保持 SQLite 原生 backup 行为。本件不引入密码学。
"""
from __future__ import annotations

import os
import sqlite3

DEFAULT_AUTH_ENV = "SIH_LEDGER_WRITE_AUTHORIZED"
BACKUP_AUTH_ERROR = "生产库红停未授权写"

# 显式取原生入口，避免接线后经 connection.backup 递归回本守卫。
_NATIVE_BACKUP = sqlite3.Connection.backup


def _authorized(auth_env: str) -> bool:
    """与 ledgerdb 写闸同口径：只有字面量 ``1`` 算授权。"""
    return os.environ.get(auth_env) == "1"


def _require_authorized(auth_env: str) -> None:
    if _authorized(auth_env):
        return
    # 延迟导入，允许 ledgerdb 在模块顶层引用本守卫而不形成循环导入。
    from ledgerdb import LedgerError

    raise LedgerError(f"{BACKUP_AUTH_ERROR}：缺 {auth_env}=1")


def authorized_backup(
    connection,
    target,
    *,
    is_default_target: bool,
    auth_env: str = DEFAULT_AUTH_ENV,
    pages: int = -1,
    progress=None,
    name: str = "main",
    sleep: float = 0.250,
):
    """执行 backup，并在缺省目标库的每个写批次边界现查授权。

    ``pages``／``progress``／``name``／``sleep`` 原样透传 SQLite backup API。
    非缺省目标直接走原生入口，不包装 progress、不读取授权环境变量。
    """
    if not is_default_target:
        return _NATIVE_BACKUP(connection, target, pages=pages, progress=progress,
                              name=name, sleep=sleep)

    # 第一批写入前先核授权。
    _require_authorized(auth_env)

    def checked_progress(status, remaining, total):
        # 每次回调先核：上一批结束到下一批开始之间撤销，也不能继续写。
        _require_authorized(auth_env)
        result = progress(status, remaining, total) if progress is not None else None
        # 用户回调可能刚撤销授权；在返回 SQLite 继续下一批前再核一次。
        _require_authorized(auth_env)
        return result

    try:
        return _NATIVE_BACKUP(connection, target, pages=pages, progress=checked_progress,
                              name=name, sleep=sleep)
    except sqlite3.Error as exc:
        # 某些 Python/SQLite 组合会把 progress 回调异常包装成 interrupted；
        # 只要授权已撤销，对外仍统一抛 LedgerError，不泄漏实现差异。
        if not _authorized(auth_env):
            _require_authorized(auth_env)
        raise


__all__ = ["authorized_backup"]

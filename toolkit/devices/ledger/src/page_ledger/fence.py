"""迁移／冻结写入路径护栏（page_ledger.fence）。

只供 cli 的 migrate 与 freeze 两个入口调用；直接 Python API 与 emit／checkpoint／
export 等日常命令不经本件。护栏只读路径与政策件，不建目录、不开数据库、不落锁。

命中任一条件时，必须显式设置 SIH_LEDGER_CUTOVER_AUTHORIZED=1：
  - 页根非空；
  - 档案落在旧库缺省目录之下；
  - --db 指向缺省生产库。
空页根＋临时路径演练不需要授权。缺省生产库只取政策件 [db].default_path，
不取 SIH_LEDGER_DB 的环境覆盖，避免隔离测试把临时库误认成生产库。
"""
from __future__ import annotations

import os
from pathlib import Path

import ledgerdb

from .errors import PageLedgerError

AUTH_ENV = "SIH_LEDGER_CUTOVER_AUTHORIZED"


def _resolved(path) -> Path:
    """展开用户目录并解析现存符号链接；目标可不存在。"""
    return Path(path).expanduser().resolve(strict=False)


def _root_nonempty(root) -> bool:
    """页根只要已有任一条目即算非空（含隐藏文件、索引、锁与临时残留）。"""
    path = Path(root).expanduser()
    try:
        if not path.exists():
            return False
        if not path.is_dir():
            return True
        return next(path.iterdir(), None) is not None
    except OSError as exc:
        raise PageLedgerError(f"页根非空性不可判定（fail-closed）：{path}（{exc}）") from exc


def _within(path: Path, directory: Path) -> bool:
    """path 是否等于 directory 或居其下。"""
    return path == directory or directory in path.parents


def authorization_problems(*, db_path, root, archive_path=None, policy=None) -> list[str]:
    """返回未授权时的红单；授权或四平八稳时返回空表。

    policy 可为测试注入的临时政策件全文；缺省只读装载仓内政策件。freeze 未给
    archive_path 时，其缺省档案目录＝旧库旁 archive/，按该目录判定第二条。
    """
    if policy is None:
        try:
            policy = ledgerdb.load_policy()
        except ledgerdb.LedgerError as exc:
            raise PageLedgerError(f"写入护栏政策件装载红（fail-closed）：{exc}") from exc

    default_db = _resolved(policy["db"]["default_path"])
    default_dir = default_db.parent
    running_db = _resolved(db_path)
    archive = (_resolved(archive_path) if archive_path is not None
               else running_db.parent / "archive")

    problems: list[str] = []
    if _root_nonempty(root):
        problems.append(f"页根非空（migrate/freeze 写入护栏）：{Path(root).expanduser()}")
    if _within(archive, default_dir):
        problems.append(
            "档案落在旧库缺省目录之下（migrate/freeze 写入护栏）："
            f"{archive}（缺省目录 {default_dir}）")
    if running_db == default_db:
        problems.append(
            f"--db 指向缺省生产库（migrate/freeze 写入护栏）：{running_db}")

    if problems and os.environ.get(AUTH_ENV) != "1":
        problems.append(
            f"迁移写入护栏拒绝：命中以上条件，须设置 {AUTH_ENV}=1 后才放行")
    return [] if os.environ.get(AUTH_ENV) == "1" else problems

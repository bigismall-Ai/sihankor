#!/usr/bin/env python3
"""旧账迁移（page_ledger.migrate）——旧 SQLite 各流 → 规范档 → genesis 锚页（F 席）。

按施工契约 §11（experiments/rigs/spec-page-ledger-v1.md）实现三步（步步 fail-closed）：
  1. 只读旧 SQLite（URI mode=ro 开库，逐流 ledgerdb.iter_events）——gate/lease/
     taskbook-runs 三流（signoffs 留 v2）；旧行不解析改写、不导入页集合；
  2. 导出规范 JSONL 档案（每行 canonical_json(整行)，按 (stream, seq) 排序），
     archive_root ＝ "ar:" + sha256(档案字节)；
  3. 建 genesis 页锚住档案：parents=[]、by=人、via="page_ledger migrate"、
     batch:control、refs=["archive:<archive_root>"]、public/decision 按政策件
     genesis 行（archive_root／archive_page_count／ledger_version／created_at）。

失败关闭（不猜、不兜底）：旧库缺件/坏表／档案已存在且字节不同/页账非空——一律
PageLedgerError 拒迁。旧库与旧 ndjson 原件一字不改（只读源）；页账非空即拒（宁可
不迁也不叠账）。写档案与写页都走原子落盘（临时文件 fsync 后 os.replace）。

授权链：用户裁定 2026-12-02「台账需要优化，并行推进是常态」（活页账 v1）
→ experiments/rigs/spec-page-ledger-v1.md §11 → 本件
→ runtime/tests/test_page_ledger_migrate.py（考题面）。
"""
from __future__ import annotations

import hashlib
import os
import sqlite3
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import ledgerdb

from .errors import PageLedgerError
from .policy import load_policy
from .store import PageStore
from .writer import emit

# v1 迁移的三条流（spec §11；signoffs 签收账迁移留 v2，不在本面）。
MIGRATED_STREAMS: tuple[str, ...] = ("gate", "lease", "taskbook-runs")

MIGRATE_VIA = "page_ledger migrate"
MIGRATE_BY = "moc"


# ── 只读开库（旧库一字不改的机械保证：mode=ro 打不开写路径） ────────────────
def _connect_ro(db_path) -> sqlite3.Connection:
    """只读开旧库（SQLite URI mode=ro）：缺件/打不开即 PageLedgerError。"""
    path = Path(db_path).expanduser()
    if not path.is_file():
        raise PageLedgerError(f"旧库缺件（fail-closed 拒迁）：{path}")
    uri = path.resolve().as_uri() + "?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True)
    except sqlite3.Error as exc:
        raise PageLedgerError(f"旧库不可开（只读）：{path}（{exc}）") from exc
    conn.row_factory = sqlite3.Row
    return conn


def _iter_rows(db_path) -> list[dict]:
    """逐流读旧行（payload 已解析），按 (stream, seq) 排序；坏表即拒。"""
    conn = _connect_ro(db_path)
    rows: list[dict] = []
    try:
        for stream in MIGRATED_STREAMS:
            try:
                for row in ledgerdb.iter_events(conn, stream):
                    rows.append(row)
            except sqlite3.Error as exc:
                raise PageLedgerError(f"旧库流 {stream!r} 不可读（坏表？）：{exc}") from exc
    finally:
        conn.close()
    rows.sort(key=lambda row: (str(row.get("stream")), int(row.get("seq", 0))))
    return rows


# ── 档案落盘（原子、幂等、异字节拒） ──────────────────────────────────────
def _write_archive(archive_path, rows: list[dict]) -> tuple[Path, str]:
    """写规范 JSONL 档案；返回（路径, archive_root）。已存在同字节＝幂等复用。"""
    path = Path(archive_path).expanduser()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise PageLedgerError(f"档案目录不可建：{path.parent}（{exc}）") from exc
    body = "".join(
        ledgerdb.canonical_json(row) + "\n" for row in rows
    ).encode("utf-8")
    if path.exists():
        try:
            existing = path.read_bytes()
        except OSError as exc:
            raise PageLedgerError(f"档案不可读（{path}）：{exc}") from exc
        if existing != body:
            raise PageLedgerError(
                f"档案已存在且字节不同（拒绝覆盖，fail-closed）：{path}")
    else:
        fd, tmp_name = tempfile.mkstemp(
            dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
        placed = False
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(body)
                handle.flush()
                os.fsync(handle.fileno())
            if path.exists():
                # 竞态守恒：落位前他人已放同件且字节不同即拒（同字节＝幂等）。
                if path.read_bytes() != body:
                    raise PageLedgerError(
                        f"档案已存在且字节不同（拒绝覆盖，fail-closed）：{path}")
            else:
                os.replace(tmp_name, path)
                placed = True
        finally:
            if not placed:
                try:
                    os.unlink(tmp_name)
                except FileNotFoundError:
                    pass
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return path, "ar:" + digest


def _page_ledger_nonempty(root, policy: dict) -> bool:
    """页账是否已有页（pages/ 目录有任何条目即视为非空——宁严不宽）。"""
    pages_dir = PageStore(root, policy=policy).pages_dir
    if not pages_dir.exists():
        return False
    if not pages_dir.is_dir():
        raise PageLedgerError(f"页根不是目录：{pages_dir}")
    return any(pages_dir.iterdir())


# ── 迁移主面 ──────────────────────────────────────────────────────────────
def migrate(*, db_path, root, archive_path, policy=None, by=MIGRATE_BY,
            ts=None) -> dict:
    """旧库 → 档案 → genesis 锚页；返回读数（archive_root／rows／genesis 等）。

    - 页账非空即拒（fail-closed：迁移只对空账做一次，绝不叠账）；
    - 旧库只读、旧 ndjson 不碰、旧行不导入页集合；
    - genesis 经 writer.emit 落盘并进索引（唯一写路径，不另起灶）。
    """
    policy = policy if policy is not None else load_policy()
    if _page_ledger_nonempty(root, policy):
        raise PageLedgerError(
            f"页账非空，拒迁（fail-closed：迁移只对空账做）：{Path(root).expanduser()}")

    rows = _iter_rows(db_path)
    archive, archive_root = _write_archive(archive_path, rows)
    per_stream: dict[str, int] = {}
    for row in rows:
        stream = str(row.get("stream"))
        per_stream[stream] = per_stream.get(stream, 0) + 1

    if ts is None:
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    page_cfg = policy.get("page") if isinstance(policy.get("page"), dict) else policy
    ledger_version = str(page_cfg.get("version", "page-v1")) if isinstance(page_cfg, dict) \
        else "page-v1"
    genesis = emit(
        root=root,
        kind="genesis",
        entity_key=archive_root,
        semantic_key={"archive_root": archive_root},
        decision={"archive_root": archive_root, "archive_page_count": len(rows)},
        payload={
            "archive_root": archive_root,
            "archive_page_count": len(rows),
            "ledger_version": ledger_version,
            "created_at": ts,
        },
        parents=[],
        refs=[f"archive:{archive_root}"],
        by=by,
        via=MIGRATE_VIA,
        batch_id="batch:control",
        ts=ts,
        policy=policy,
    )
    return {
        "db": str(Path(db_path).expanduser()),
        "archive": str(archive),
        "archive_root": archive_root,
        "rows": len(rows),
        "streams": per_stream,
        "genesis": genesis,
    }

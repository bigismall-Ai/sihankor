"""活页账 v1 本机索引（index）——SQLite 派生面：pages／edges／refs／meta／ops。

按施工契约 §5 实现（experiments/rigs/spec-page-ledger-v1.md）：
    <ledger_root>/index.sqlite（不入 git）；表
        pages(page_id PK, semantic_id, kind, entity_key, decision_hash, by, via, ts,
              origin, batch_id, body, path)
        edges(child, parent)
        refs(page_id, ref)
        meta(key, value)
        ops(page_id, key, value)   【v2】本机工作台小表：操作字段（worktree/PID/
                                   output_file/sealed_at 等），只本机、不共享、
                                   不导出、不加密——不是页的派生物，rebuild 不清。
    rebuild(store)  扫页全量重建（先全量读验再清库，坏页不入库、旧索引不动；
                    只清 pages/edges/refs/meta 派生面，ops 本机工作台原样保留）
    upsert(page, path, ops=None)  单页落索引（谁改谁重插：该页旧边/旧 refs 先删
                    后插；ops 给了则同事务整组替换该页操作字段）
    upsert_many(items)  【v2】批量单事务落索引（emit_many／close_batch 用）
    set_ops(page_id, ops) / read_ops(page_id)  【v2】操作字段整组写／读
    get / iter(kind, entity_key, batch_id) / children(page_id) / heads() /
    count() / close()

v2 连接面（spec-page-ledger-v2.md §3.1）：开库即设 busy_timeout=5000 与
journal_mode=WAL（写写不互斥，双进程并发 emit 的底座）；锁竞态有界重试，
耗尽即 PageLedgerError（fail-closed）。

派生面不是权威：任何时刻可由页文件 rebuild 重建；查询按 page_id 字典序，
保证同集合同序（对表可复算）。本件不存敏感原文（body 即页文件原文，页文件本身
只有公开面＋承诺）。零第三方依赖（sqlite3 为标准库）。

授权链：用户裁定 2026-12-02「台账需要优化，并行推进是常态」（活页账 v1）
→ experiments/rigs/spec-page-ledger-v1.md §5（B 席）→ 本件
→ v2：用户裁定 2026-12-03「只脱敏，不锁」（操作字段放本机工作台，spec §2／§3.1）
→ runtime/tests/test_page_ledger_store.py ＋ test_page_ledger_v2_write.py（考题面）。
"""
from __future__ import annotations

import json
import os
import sqlite3
import stat
import time
from collections import deque
from collections.abc import Iterator
from pathlib import Path

from . import dag
from .canon import canonical_json
from .errors import PageLedgerError
from .page import PAGE_ID_FIELD

SCHEMA_VERSION = "page-index-v1"

# schema 就位标记（PRAGMA user_version）：>0 即表已建过，重开库不再跑 executescript
# （快路径省一次全脚本解析）。建表语句全部 IF NOT EXISTS，竞态双跑幂等。
SCHEMA_USER_VERSION = 1

# v2 并发底座（spec §3.1）：写锁等待与 WAL；锁竞态重试（同旧底座 [db] 段口径）。
BUSY_TIMEOUT_MS = 5000
SETUP_RETRY_ATTEMPTS = 10
SETUP_RETRY_BACKOFF_S = 0.05

# WAL 下提交档位（W4 性能批 2026-12-04）：NORMAL＝每次提交不 fsync（只写 WAL），
# 库进入检查点时才落盘。**只对索引（派生面）适用**——页文件自身的原子写与 fsync
# 一字不动（见 store.write）。索引可由页目录 rebuild 重建：进程崩溃最多丢最近
# 几条索引行，账本对表（index.count() vs 页文件数）一破即全扫回正，故不弱化账本
# 持久性。断电级丢索引同样自愈。
INDEX_SYNC_MODE = "NORMAL"

# 页行上必须非空的索引字段（decision_hash 可为 None）。
_INDEX_STR_FIELDS: tuple[str, ...] = (
    "semantic_id", "kind", "entity_key", "by", "via", "ts", "origin", "batch_id",
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS pages (
    page_id TEXT PRIMARY KEY,
    semantic_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    entity_key TEXT NOT NULL,
    decision_hash TEXT,
    by TEXT NOT NULL,
    via TEXT NOT NULL,
    ts TEXT NOT NULL,
    origin TEXT NOT NULL,
    batch_id TEXT NOT NULL,
    body TEXT NOT NULL,
    path TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS edges (
    child TEXT NOT NULL,
    parent TEXT NOT NULL,
    PRIMARY KEY (child, parent)
);
CREATE TABLE IF NOT EXISTS refs (
    page_id TEXT NOT NULL,
    ref TEXT NOT NULL,
    PRIMARY KEY (page_id, ref)
);
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ops (
    page_id TEXT NOT NULL,
    key TEXT NOT NULL,
    value TEXT NOT NULL,
    PRIMARY KEY (page_id, key)
);
CREATE INDEX IF NOT EXISTS pages_kind_idx ON pages (kind);
CREATE INDEX IF NOT EXISTS pages_entity_idx ON pages (entity_key);
CREATE INDEX IF NOT EXISTS pages_batch_idx ON pages (batch_id);
CREATE INDEX IF NOT EXISTS edges_parent_idx ON edges (parent);
"""


def _prepare_index_path(db_path: Path) -> None:
    """确保索引库只落在真实普通目录下，且目标只能是普通文件或缺席。

    父目录逐级以 ``O_DIRECTORY｜O_NOFOLLOW`` 打开；缺级只建普通目录，任何一级
    符号链接、普通文件或其它非目录都在 SQLite 打开前拒绝。目标用不跟随符号链接的
    ``stat`` 定类型，目录、FIFO、socket、设备等一律拒绝。``:memory:`` 保持 SQLite
    原有内存库语义，不经文件路径检查。
    """
    raw = os.fspath(db_path)
    if raw == ":memory:":
        return
    if not raw or "\x00" in raw:
        raise PageLedgerError(f"索引库路径非法：{db_path!r}")
    parts = raw.split(os.path.sep)
    if parts[-1] in ("", ".", ".."):
        raise PageLedgerError(f"索引库路径不是普通文件路径：{db_path}")

    directory_flag = getattr(os, "O_DIRECTORY", 0)
    nofollow_flag = getattr(os, "O_NOFOLLOW", 0)
    if not directory_flag or not nofollow_flag:
        raise PageLedgerError("当前平台不支持索引库安全路径遍历")
    flags = os.O_RDONLY | directory_flag | nofollow_flag
    try:
        dir_fd = os.open(os.path.sep if os.path.isabs(raw) else ".", flags)
    except OSError as exc:
        raise PageLedgerError(f"索引库起始目录不可安全打开：{db_path}（{exc}）") from exc

    try:
        for part in parts[:-1]:
            if part in ("", "."):
                continue
            try:
                next_fd = os.open(part, flags, dir_fd=dir_fd)
            except FileNotFoundError:
                try:
                    os.mkdir(part, dir_fd=dir_fd)
                except FileExistsError:
                    pass
                except OSError as exc:
                    raise PageLedgerError(
                        f"索引库父目录不可建：{db_path}（{exc}）"
                    ) from exc
                try:
                    next_fd = os.open(part, flags, dir_fd=dir_fd)
                except OSError as exc:
                    raise PageLedgerError(
                        f"索引库父目录不是真实普通目录：{db_path}（{exc}）"
                    ) from exc
            except OSError as exc:
                raise PageLedgerError(
                    f"索引库父目录含符号链接或非普通目录：{db_path}（{exc}）"
                ) from exc
            os.close(dir_fd)
            dir_fd = next_fd

        try:
            target_stat = os.stat(parts[-1], dir_fd=dir_fd, follow_symlinks=False)
        except FileNotFoundError:
            return
        except OSError as exc:
            raise PageLedgerError(f"索引库路径不可判定：{db_path}（{exc}）") from exc
        if stat.S_ISLNK(target_stat.st_mode):
            raise PageLedgerError(f"索引库路径是符号链接，拒绝打开：{db_path}")
        if not stat.S_ISREG(target_stat.st_mode):
            raise PageLedgerError(f"索引库路径不是普通文件，拒绝打开：{db_path}")
    finally:
        os.close(dir_fd)


def _check_index_sidecars(db_path: Path) -> None:
    """拒绝索引库的非普通 SQLite 侧车，不做删除、截断或改写。

    SQLite 会自行管理 ``-wal``／``-shm``／``-journal``；这里只在连接前后核验
    路径类型。符号链接（含悬空链接）、目录、FIFO、socket、设备等一律拒绝，
    已存在的合法普通文件放行，缺席则放行由 SQLite 正常创建。``:memory:`` 不碰文件。
    """
    raw = os.fspath(db_path)
    if raw == ":memory:":
        return
    for suffix in ("-wal", "-shm", "-journal"):
        sidecar = raw + suffix
        try:
            sidecar_stat = os.stat(sidecar, follow_symlinks=False)
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise PageLedgerError(
                f"索引库侧车路径不可判定：{sidecar}（{exc}）"
            ) from exc
        if stat.S_ISLNK(sidecar_stat.st_mode):
            raise PageLedgerError(f"索引库侧车路径是符号链接，拒绝打开：{sidecar}")
        if not stat.S_ISREG(sidecar_stat.st_mode):
            raise PageLedgerError(f"索引库侧车路径不是普通文件，拒绝打开：{sidecar}")


def _index_parts(page: dict) -> dict:
    """从页体取索引所需字段并做浅校验（深校验归 store 写前 validate_page）。

    返回 {page_id, 索引字段..., parents, refs, body}；坏形即抛 PageLedgerError，
    不静默补空——索引是派生物，宁可不建也不建一张假表。
    """
    if not isinstance(page, dict):
        raise PageLedgerError(f"页必须是对象（实得 {type(page).__name__}）")
    page_id = page.get(PAGE_ID_FIELD)
    if not isinstance(page_id, str) or not page_id:
        raise PageLedgerError("页缺 page_id，不能入索引")
    fields: dict[str, str] = {"page_id": page_id}
    for name in _INDEX_STR_FIELDS:
        value = page.get(name)
        if not isinstance(value, str) or not value:
            raise PageLedgerError(f"页缺索引字段 {name!r}（page_id={page_id}）")
        fields[name] = value
    decision_hash = page.get("decision_hash")
    if decision_hash is not None and not isinstance(decision_hash, str):
        raise PageLedgerError(f"decision_hash 必须是字符串或 None（page_id={page_id}）")
    fields["decision_hash"] = decision_hash
    parents = page.get("parents")
    refs = page.get("refs")
    for name, value in (("parents", parents), ("refs", refs)):
        if not isinstance(value, list) or not all(
            isinstance(item, str) and item for item in value
        ):
            raise PageLedgerError(
                f"页的 {name} 必须是字符串列表（page_id={page_id}）"
            )
    try:
        body = canonical_json(page)
    except (TypeError, ValueError) as exc:
        raise PageLedgerError(f"页含不可规范化值：{exc}") from exc
    fields["parents"] = list(parents)
    fields["refs"] = list(refs)
    fields["body"] = body
    return fields


def _reject_reference_cycles(pages: list[dict]) -> None:
    """复用 dag.validate 的环检测，拒自环、两页环及祖先环。

    索引历史上只做浅字段校验，不代行父缺失／空父等页账规则；因此这里只继承
    dag.validate 的「环：」红单，不把其它结构问题变成索引写入的新增门槛。
    """
    cycle_problems = [
        problem for problem in dag.validate(pages) if problem.startswith("环：")
    ]
    if cycle_problems:
        raise PageLedgerError("页引用成环，拒入索引：" + "；".join(cycle_problems))


# ── 本机工作台 ops（v2：操作字段只本机、不共享、不导出；spec v2 §2） ─────────
def _write_ops(conn: sqlite3.Connection, page_id: str, ops: dict) -> None:
    """（事务内）整组替换某页操作字段：键闭集＝非空字符串，值 JSON 化落 TEXT。"""
    if not isinstance(page_id, str) or not page_id:
        raise PageLedgerError(f"ops 的 page_id 必须是非空字符串，实得 {page_id!r}")
    if not isinstance(ops, dict):
        raise PageLedgerError(f"ops 必须是对象（page_id={page_id}，实得 {type(ops).__name__}）")
    rows: list[tuple[str, str, str]] = []
    for key, value in ops.items():
        if not isinstance(key, str) or not key:
            raise PageLedgerError(f"ops 键必须是非空字符串（page_id={page_id}），实得 {key!r}")
        try:
            rows.append((page_id, key, canonical_json(value)))
        except (TypeError, ValueError) as exc:
            raise PageLedgerError(
                f"ops 值不可 JSON 化（page_id={page_id}，key={key!r}）：{exc}") from exc
    conn.execute("DELETE FROM ops WHERE page_id = ?", (page_id,))
    conn.executemany("INSERT INTO ops (page_id, key, value) VALUES (?, ?, ?)", rows)


class PageIndex:
    """SQLite 本机索引：页表＋边表＋refs 表＋meta；派生面，可重建。"""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        _prepare_index_path(self.db_path)
        _check_index_sidecars(self.db_path)
        try:
            self._conn: sqlite3.Connection | None = sqlite3.connect(str(self.db_path))
        except sqlite3.Error as exc:
            raise PageLedgerError(f"索引库不可打开：{self.db_path}（{exc}）") from exc
        # 连接期间路径可能被换名；在任何 PRAGMA／建表写入前再核一次侧车。
        try:
            _check_index_sidecars(self.db_path)
        except PageLedgerError:
            conn = self._conn
            self._conn = None
            if conn is not None:
                try:
                    conn.close()
                except sqlite3.Error:
                    pass  # 保留原始路径拒绝原因，不因关库次生错误改报。
            raise
        self._setup_pragmas()
        self._ensure_schema()

    # ── 连接面（v2：busy_timeout＋WAL，锁竞态有界重试） ────────────────────
    def _setup_pragmas(self) -> None:
        """开库即设 busy_timeout 与 journal_mode=WAL（spec v2 §3.1）。

        先设 busy_timeout（写锁排队等它），再切 WAL——两进程同时开新库设 PRAGMA
        可能撞 database is locked（日志模式切换会绕过 busy 处理器直接返回 BUSY），
        对锁竞态有界重试；耗尽即 PageLedgerError（fail-closed，不静默降级）。
        WAL 是库级持久属性，已在 WAL 的库再设一次是无操作成功。
        """
        conn = self._db()
        try:
            conn.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
        except sqlite3.Error as exc:
            raise PageLedgerError(f"索引库设 busy_timeout 失败：{self.db_path}（{exc}）") from exc
        last_exc: sqlite3.Error | None = None
        for _ in range(SETUP_RETRY_ATTEMPTS):
            try:
                conn.execute("PRAGMA journal_mode = WAL")
                # 索引库用 NORMAL：WAL 下不逐提交 fsync（只落 WAL）；页文件的
                # 持久性不在此档——见 INDEX_SYNC_MODE 注释。
                conn.execute(f"PRAGMA synchronous = {INDEX_SYNC_MODE}")
                return
            except sqlite3.Error as exc:
                last_exc = exc
                time.sleep(SETUP_RETRY_BACKOFF_S)
        raise PageLedgerError(
            f"索引库切 WAL 失败（重试 {SETUP_RETRY_ATTEMPTS} 次仍锁）："
            f"{self.db_path}（{last_exc}）")

    # ── 建表 ──────────────────────────────────────────────────────────────
    def _ensure_schema(self) -> None:
        """幂等建全表；已建过（user_version 达标）即一键跳过（重开库快路径）。"""
        conn = self._db()
        try:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if isinstance(version, int) and version >= SCHEMA_USER_VERSION:
                return
            with conn as c:
                c.executescript(_SCHEMA)
                c.execute(f"PRAGMA user_version = {SCHEMA_USER_VERSION}")
        except sqlite3.Error as exc:
            raise PageLedgerError(f"索引库建表失败：{self.db_path}（{exc}）") from exc

    def _db(self) -> sqlite3.Connection:
        if self._conn is None:
            raise PageLedgerError("索引已关闭（close 后不可再用）")
        return self._conn

    # ── 单页落库 ──────────────────────────────────────────────────────────
    def _write_row(self, page: dict, path: str, parts: dict | None = None) -> None:
        """（事务内）删该页旧行/旧边/旧 refs 后重插——upsert 语义。"""
        if not isinstance(path, str) or not path:
            raise PageLedgerError(f"页文件路径必须是非空字符串（page_id={page.get(PAGE_ID_FIELD)!r}）")
        if parts is None:
            parts = _index_parts(page)
        conn = self._db()
        page_id = parts["page_id"]
        conn.execute("DELETE FROM pages WHERE page_id = ?", (page_id,))
        conn.execute(
            "INSERT INTO pages (page_id, semantic_id, kind, entity_key, decision_hash,"
            " by, via, ts, origin, batch_id, body, path)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                page_id, parts["semantic_id"], parts["kind"], parts["entity_key"],
                parts["decision_hash"], parts["by"], parts["via"], parts["ts"],
                parts["origin"], parts["batch_id"], parts["body"], path,
            ),
        )
        conn.execute("DELETE FROM edges WHERE child = ?", (page_id,))
        conn.executemany(
            "INSERT INTO edges (child, parent) VALUES (?, ?)",
            [(page_id, parent) for parent in parts["parents"]],
        )
        conn.execute("DELETE FROM refs WHERE page_id = ?", (page_id,))
        conn.executemany(
            "INSERT INTO refs (page_id, ref) VALUES (?, ?)",
            [(page_id, ref) for ref in parts["refs"]],
        )

    def _validate_replacements(self, replacements: list[dict]) -> None:
        """精确验待写页是否引入环；常见顺序追加不展开全部祖先。

        新环必然经过至少一张待写页。先只对批内页判自环／互环；再用边表与
        引用表查是否存在批外在册页指向批内页。没有批外入边时，新环只能完整
        落在批内，已由前一步覆盖，可直接放行；有入边时才展开可达现有页做全量
        环检测。rebuild 仍对整页集做全量环校验。
        """
        candidate: dict[str, dict] = {
            page[PAGE_ID_FIELD]: page for page in replacements
        }
        if not candidate:
            return
        _reject_reference_cycles(list(candidate.values()))

        conn = self._db()
        batch_ids = tuple(candidate)
        placeholders = ",".join("?" for _ in batch_ids)
        params = batch_ids + batch_ids
        inbound = conn.execute(
            f"SELECT 1 FROM edges WHERE parent IN ({placeholders})"
            f" AND child NOT IN ({placeholders}) LIMIT 1",
            params,
        ).fetchone()
        if inbound is None:
            inbound = conn.execute(
                f"SELECT 1 FROM refs WHERE ref IN ({placeholders})"
                f" AND page_id NOT IN ({placeholders}) LIMIT 1",
                params,
            ).fetchone()
        if inbound is None:
            return

        queue = deque(candidate.values())
        while queue:
            page = queue.popleft()
            # dag._out_refs 是 dag.validate 同一套出边口径（parents＋五个页引用字段）。
            for ref in dag._out_refs(page):
                if ref in candidate:
                    continue
                row = conn.execute(
                    "SELECT body FROM pages WHERE page_id = ?", (ref,)
                ).fetchone()
                if row is None:
                    continue
                try:
                    target = json.loads(row[0])
                except json.JSONDecodeError as exc:
                    raise PageLedgerError(
                        f"索引 body 不是合法 JSON（page_id={ref}）：{exc}"
                    ) from exc
                if not isinstance(target, dict) or target.get(PAGE_ID_FIELD) != ref:
                    raise PageLedgerError(
                        f"索引 body 与页行主键不符（page_id={ref}）"
                    )
                candidate[ref] = target
                queue.append(target)
        _reject_reference_cycles(list(candidate.values()))

    def upsert(self, page: dict, path: str, ops: dict | None = None) -> None:
        """单页 upsert：同名页_id 旧行、旧边、旧 refs 先删后插（整事务）。

        ops 不为 None 时同事务整组替换该页操作字段（None＝不动 ops——重放同页
        不误清既有工作台字段；显式清空传 {}）。写入前精确判定本页是否引入
        自环、两页环或祖先环；坏页不落索引。
        """
        parts = _index_parts(page)
        with self._db() as conn:
            # 先取写锁再验最终页图，避免两个并发 upsert 各自读到旧图后交叠成环。
            conn.execute("BEGIN IMMEDIATE")
            self._validate_replacements([page])
            self._write_row(page, path, parts)
            if ops is not None:
                _write_ops(conn, page[PAGE_ID_FIELD], ops)

    def upsert_many(self, items: list[tuple[dict, str, dict | None]]) -> None:
        """批量单事务落索引（emit_many／close_batch 用；spec v2 §3.3）。

        items 每项＝(page, path, ops)；ops 为 None 不动该页操作字段。任一项坏形
        即整体拒（事务回滚，不留半批）；写入前精确判定整批是否引入环，批内
        自环／两页环／祖先环同样在零写入时拒绝。
        """
        if not isinstance(items, list):
            raise PageLedgerError("upsert_many 的 items 必须是列表")
        prepared: list[tuple[dict, str, dict | None, dict]] = []
        for page, path, ops in items:
            parts = _index_parts(page)
            prepared.append((page, path, ops, parts))
        with self._db() as conn:
            # 与单页 upsert 同口径：写锁内做整批最终页图校验，杜绝并发交叠成环。
            conn.execute("BEGIN IMMEDIATE")
            self._validate_replacements(
                [page for page, _path, _ops, _parts in prepared]
            )
            for page, path, ops, parts in prepared:
                self._write_row(page, path, parts)
                if ops is not None:
                    _write_ops(conn, page[PAGE_ID_FIELD], ops)

    # ── 全量重建 ──────────────────────────────────────────────────────────
    def rebuild(self, store) -> dict:
        """扫 store 全量重建索引。

        先 list(store.iter_pages()) 全量读验（坏页即抛，旧索引原样不动），
        再在一个事务内清库重插。返回 {"pages","edges","refs"} 计数。
        只清派生面（pages/edges/refs/meta）；ops 本机工作台不是页的派生物，原样保留。
        """
        # 开库后路径也可能被换名；重建前重新过同一路径护栏，拒改路径不碰旧索引。
        _prepare_index_path(self.db_path)
        pages = list(store.iter_pages())
        edge_count = 0
        ref_count = 0
        # 先预算路径与计数，路径坏形在清库前就拒（rebuild 前半段零写）。
        rows: list[tuple[dict, str]] = []
        for page in pages:
            page_id = page[PAGE_ID_FIELD]
            path = str(store.path_for(page_id))
            rows.append((page, path))
            edge_count += len(page.get("parents") or [])
            ref_count += len(page.get("refs") or [])
        # 装载（rebuild）同样先验整页引用图：坏页不入库，旧索引原样保留。
        _reject_reference_cycles(pages)
        with self._db() as conn:
            conn.execute("DELETE FROM pages")
            conn.execute("DELETE FROM edges")
            conn.execute("DELETE FROM refs")
            conn.execute("DELETE FROM meta")
            for page, path in rows:
                self._write_row(page, path)
            meta = {
                "schema_version": SCHEMA_VERSION,
                "source_root": str(store.root),
                "page_count": str(len(pages)),
                "edge_count": str(edge_count),
                "ref_count": str(ref_count),
            }
            conn.executemany(
                "INSERT INTO meta (key, value) VALUES (?, ?)", list(meta.items())
            )
        return {"pages": len(pages), "edges": edge_count, "refs": ref_count}

    # ── 查询 ──────────────────────────────────────────────────────────────
    def _validate_point_read_graph(
        self, page_id: str, *, include_children: bool = False
    ) -> None:
        """只验点读目标沿页引用／边表可达的子图。

        `get`／`is_head` 的答案只由目标及其出边可达页决定；`children` 还要跟
        目标的反向父边（子页），否则目标下游的坏环或悬空父会漏验。遍历同时跟
        页体引用和 `edges`，因此边表单独接出的坏环、悬空父或页体／边表分叉仍会
        在可达范围内失败关闭。全图查询继续走 `_validate_read_graph`，不复用这
        条窄闸。
        """
        conn = self._db()
        try:
            target_row = conn.execute(
                "SELECT body FROM pages WHERE page_id = ?", (page_id,)
            ).fetchone()
        except sqlite3.Error as exc:
            raise PageLedgerError(f"索引页表不可读，拒绝查询：{exc}") from exc

        if target_row is None:
            # 缺页本身仍是查询语义；但若有边表断言该父存在，就是与本点读直接
            # 相关的悬空父，不能把坏图静默读成「不存在」。
            try:
                inbound = conn.execute(
                    "SELECT child FROM edges WHERE parent = ? LIMIT 1", (page_id,)
                ).fetchone()
            except sqlite3.Error as exc:
                raise PageLedgerError(f"索引边表不可读，拒绝查询：{exc}") from exc
            if inbound is not None:
                raise PageLedgerError(
                    f"父缺失：索引边 {inbound[0]} 引用不存在的父 {page_id}，拒绝查询"
                )
            return

        pages: dict[str, dict] = {}
        edge_rows: dict[str, list[str]] = {}
        child_reached: set[str] = set()
        seen: set[str] = set()
        queue = deque([page_id])
        while queue:
            current_id = queue.popleft()
            if current_id in seen:
                continue
            seen.add(current_id)
            row = target_row if current_id == page_id else None
            if row is None:
                try:
                    row = conn.execute(
                        "SELECT body FROM pages WHERE page_id = ?", (current_id,)
                    ).fetchone()
                except sqlite3.Error as exc:
                    raise PageLedgerError(f"索引页表不可读，拒绝查询：{exc}") from exc
            if row is None:
                if current_id in child_reached:
                    raise PageLedgerError(
                        "索引边表悬空，拒绝查询："
                        f"child {current_id} 不在 pages"
                    )
                # 页体父缺失由 dag.validate 统一点名；五类非父引用缺失沿用旧口径，
                # 不新增点读门槛。
                continue
            try:
                page = json.loads(row[0])
            except (json.JSONDecodeError, TypeError) as exc:
                raise PageLedgerError(
                    f"索引 body 不是合法 JSON（page_id={current_id}）：{exc}"
                ) from exc
            if not isinstance(page, dict) or page.get(PAGE_ID_FIELD) != current_id:
                raise PageLedgerError(
                    f"索引 body 与页行主键不符（page_id={current_id}），拒绝查询"
                )
            pages[current_id] = page
            raw_parents = page.get("parents", [])
            if not isinstance(raw_parents, (list, tuple)):
                raise PageLedgerError(
                    "索引页引用图不可信，拒绝查询："
                    f"parents 不是列表：{current_id}"
                )
            try:
                refs = dag._out_refs(page)
            except PageLedgerError as exc:
                raise PageLedgerError(
                    f"索引页引用图不可信，拒绝查询：{exc}"
                ) from exc
            try:
                parents = [
                    parent for (parent,) in conn.execute(
                        "SELECT parent FROM edges WHERE child = ? ORDER BY parent",
                        (current_id,),
                    )
                ]
                children = [
                    child for (child,) in conn.execute(
                        "SELECT child FROM edges WHERE parent = ? ORDER BY child",
                        (current_id,),
                    )
                ] if include_children else []
            except sqlite3.Error as exc:
                raise PageLedgerError(f"索引边表不可读，拒绝查询：{exc}") from exc
            edge_rows[current_id] = parents
            queue.extend(refs)
            queue.extend(parents)
            if include_children:
                child_reached.update(children)
                queue.extend(children)

        problems = [
            problem for problem in dag.validate(list(pages.values()))
            if problem.startswith(("父缺失：", "环：", "parents 不是列表："))
        ]
        if problems:
            raise PageLedgerError(
                "索引页引用图不可信，拒绝查询：" + "；".join(problems)
            )
        try:
            body_edges = {
                (current_id, parent)
                for current_id, page in pages.items()
                for parent in dag.parents(page)
            }
        except PageLedgerError as exc:
            raise PageLedgerError(
                f"索引页引用图不可信，拒绝查询：{exc}"
            ) from exc

        graph: dict[str, set[str]] = {current_id: set() for current_id in pages}
        edge_set: set[tuple[str, str]] = set()
        for child, parents in edge_rows.items():
            for parent in parents:
                if parent not in pages:
                    raise PageLedgerError(
                        f"父缺失：索引边 {child} 引用不存在的父 {parent}，拒绝查询"
                    )
                edge_set.add((child, parent))
                graph[child].add(parent)

        cyclic = dag._nodes_in_cycles(graph)
        if cyclic:
            raise PageLedgerError(
                "索引边表成环，拒绝查询：环：" + "、".join(cyclic)
            )
        if edge_set != body_edges:
            missing = sorted(body_edges - edge_set)
            extra = sorted(edge_set - body_edges)
            raise PageLedgerError(
                "索引边表与页体父指针不一致，拒绝查询："
                f"缺边={missing}；多边={extra}"
            )

    def _validate_read_graph(self) -> None:
        """读前验整张索引父图：坏环、悬空父或页体／边表分叉即拒绝。

        `pages.body` 是查询页的来源，`edges` 是 children／heads 的来源；二者都是
        派生面，手改或半写都可能让其中一边单独变坏。因此读路径同时验两边，并
        要求父指针逐边一致。`count` 不调用本闸，保留索引缺口检测与 rebuild 自愈。
        """
        conn = self._db()
        try:
            rows = conn.execute(
                "SELECT page_id, body FROM pages ORDER BY page_id"
            ).fetchall()
        except sqlite3.Error as exc:
            raise PageLedgerError(f"索引页表不可读，拒绝查询：{exc}") from exc

        pages: list[dict] = []
        page_ids: set[str] = set()
        for page_id, body in rows:
            try:
                page = json.loads(body)
            except (json.JSONDecodeError, TypeError) as exc:
                raise PageLedgerError(
                    f"索引 body 不是合法 JSON（page_id={page_id}）：{exc}"
                ) from exc
            if not isinstance(page, dict) or page.get(PAGE_ID_FIELD) != page_id:
                raise PageLedgerError(
                    f"索引 body 与页行主键不符（page_id={page_id}），拒绝查询"
                )
            pages.append(page)
            page_ids.add(page_id)

        # 只继承父图结构红单；索引历史上允许非 genesis 空父，也不把五个引用字段的
        # 缺失存在性规则新增成读门槛。环检测仍覆盖 dag.validate 的全部页引用边。
        problems = [
            problem for problem in dag.validate(pages)
            if problem.startswith(("父缺失：", "环：", "parents 不是列表："))
        ]
        if problems:
            raise PageLedgerError(
                "索引页引用图不可信，拒绝查询：" + "；".join(problems)
            )
        try:
            body_edges = {
                (page[PAGE_ID_FIELD], parent)
                for page in pages
                for parent in dag.parents(page)
            }
        except PageLedgerError as exc:
            raise PageLedgerError(
                f"索引页引用图不可信，拒绝查询：{exc}"
            ) from exc

        try:
            edge_rows = conn.execute(
                "SELECT child, parent FROM edges ORDER BY child, parent"
            ).fetchall()
        except sqlite3.Error as exc:
            raise PageLedgerError(f"索引边表不可读，拒绝查询：{exc}") from exc

        graph: dict[str, set[str]] = {page_id: set() for page_id in page_ids}
        edge_set: set[tuple[str, str]] = set()
        for child, parent in edge_rows:
            if child not in page_ids:
                raise PageLedgerError(
                    f"索引边表悬空，拒绝查询：child {child} 不在 pages"
                )
            if parent not in page_ids:
                raise PageLedgerError(
                    f"父缺失：索引边 {child} 引用不存在的父 {parent}，拒绝查询"
                )
            edge_set.add((child, parent))
            graph[child].add(parent)

        cyclic = dag._nodes_in_cycles(graph)
        if cyclic:
            raise PageLedgerError(
                "索引边表成环，拒绝查询：环：" + "、".join(cyclic)
            )
        if edge_set != body_edges:
            missing = sorted(body_edges - edge_set)
            extra = sorted(edge_set - body_edges)
            raise PageLedgerError(
                "索引边表与页体父指针不一致，拒绝查询："
                f"缺边={missing}；多边={extra}"
            )

    def get(self, page_id: str) -> dict | None:
        """按页 ID 取回页体；先只验目标可达子图，不存在返回 None。"""
        self._validate_point_read_graph(page_id)
        row = self._db().execute(
            "SELECT body FROM pages WHERE page_id = ?", (page_id,)
        ).fetchone()
        if row is None:
            return None
        try:
            return json.loads(row[0])
        except json.JSONDecodeError as exc:  # 索引库被手改坏 = fail-closed
            raise PageLedgerError(f"索引 body 不是合法 JSON（page_id={page_id}）：{exc}") from exc

    def iter(self, kind=None, entity_key=None, batch_id=None) -> Iterator[dict]:
        """按 kind／entity_key／batch_id 过滤逐页产出（page_id 字典序）。"""
        self._validate_read_graph()
        clauses: list[str] = []
        params: list[str] = []
        for name, value in (("kind", kind), ("entity_key", entity_key), ("batch_id", batch_id)):
            if value is None:
                continue
            if not isinstance(value, str) or not value:
                raise PageLedgerError(f"过滤值 {name} 必须是非空字符串，实得 {value!r}")
            clauses.append(f"{name} = ?")
            params.append(value)
        query = "SELECT body FROM pages"
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY page_id"
        for (body,) in self._db().execute(query, params):
            try:
                yield json.loads(body)
            except json.JSONDecodeError as exc:
                raise PageLedgerError(f"索引 body 不是合法 JSON：{exc}") from exc

    def children(self, page_id: str) -> list[str]:
        """直接子页（以该页为 parent 的页），按 page_id 字典序。"""
        if not isinstance(page_id, str) or not page_id:
            raise PageLedgerError(f"page_id 必须是非空字符串，实得 {page_id!r}")
        self._validate_point_read_graph(page_id, include_children=True)
        rows = self._db().execute(
            "SELECT child FROM edges WHERE parent = ? ORDER BY child", (page_id,)
        ).fetchall()
        return [row[0] for row in rows]

    def heads(self) -> list[str]:
        """当前头页＝未被任何页的 parents 引用者，按 page_id 字典序。"""
        self._validate_read_graph()
        rows = self._db().execute(
            "SELECT page_id FROM pages"
            " WHERE page_id NOT IN (SELECT parent FROM edges)"
            " ORDER BY page_id"
        ).fetchall()
        return [row[0] for row in rows]

    def count(self) -> int:
        """索引页数（快路径新鲜度对表用：与页目录页文件数比，等才可信）。"""
        row = self._db().execute("SELECT COUNT(*) FROM pages").fetchone()
        return int(row[0])

    def _is_head_exact(self, page_id: str) -> bool:
        """内部精确头查询：只判在册且无子页，不遍历可达子图。

        供 writer 的热路径头提示复核使用；一条 SQL 同时查 pages 与 edges。
        索引异常由调用方捕获后回退全扫，不在这里重复做点读图校验。
        """
        if not isinstance(page_id, str) or not page_id:
            raise PageLedgerError(f"page_id 必须是非空字符串，实得 {page_id!r}")
        row = self._db().execute(
            "SELECT 1 FROM pages WHERE page_id = ?"
            " AND NOT EXISTS (SELECT 1 FROM edges WHERE parent = pages.page_id)",
            (page_id,),
        ).fetchone()
        return row is not None

    def is_head(self, page_id: str) -> bool:
        """该页是否在册且无子页（快路径头提示的二次验真，W4 性能批）。

        头提示只信「目录签名＋页数」两层，再加这一层索引级必查：提示页若已被
        他笔接上子页（父引用在 edges），就不再是头——提示作废、调用方真查 heads()。
        查询本身走 edges_parent_idx；调用前只验目标可达子图，不做全图扫描。
        """
        if not isinstance(page_id, str) or not page_id:
            raise PageLedgerError(f"page_id 必须是非空字符串，实得 {page_id!r}")
        self._validate_point_read_graph(page_id)
        return self._is_head_exact(page_id)

    # ── 本机工作台 ops（v2） ──────────────────────────────────────────────
    def set_ops(self, page_id: str, ops: dict) -> None:
        """整组替换某页操作字段（emit 落操作字段用；整事务）。"""
        with self._db() as conn:
            _write_ops(conn, page_id, ops)

    def read_ops(self, page_id: str) -> dict:
        """读某页操作字段（值 JSON 反序列化回原形）；无记录返回 {}（查询语义）。"""
        if not isinstance(page_id, str) or not page_id:
            raise PageLedgerError(f"page_id 必须是非空字符串，实得 {page_id!r}")
        rows = self._db().execute(
            "SELECT key, value FROM ops WHERE page_id = ? ORDER BY key", (page_id,)
        ).fetchall()
        result: dict = {}
        for key, raw in rows:
            try:
                result[key] = json.loads(raw)
            except json.JSONDecodeError as exc:  # 工作台被手改坏＝fail-closed
                raise PageLedgerError(
                    f"ops 值不是合法 JSON（page_id={page_id}，key={key!r}）：{exc}") from exc
        return result

    def close(self) -> None:
        """关库；可重复调用（第二次起无操作）。"""
        conn = self._conn
        self._conn = None
        if conn is not None:
            conn.close()

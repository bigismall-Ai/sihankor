"""活页账 v1 本机索引（index）——SQLite 派生面：pages／edges／refs／meta。

按施工契约 §5 实现（experiments/rigs/spec-page-ledger-v1.md）：
    <ledger_root>/index.sqlite（不入 git）；表
        pages(page_id PK, semantic_id, kind, entity_key, decision_hash, by, via, ts,
              origin, batch_id, body, path)
        edges(child, parent)
        refs(page_id, ref)
        meta(key, value)
    rebuild(store)  扫页全量重建（先全量读验再清库，坏页不入库、旧索引不动）
    upsert(page, path)  单页落索引（谁改谁重插：该页旧边/旧 refs 先删后插）
    get / iter(kind, entity_key, batch_id) / children(page_id) / heads() / close()

派生面不是权威：任何时刻可由页文件 rebuild 重建；查询按 page_id 字典序，
保证同集合同序（对表可复算）。本件不存敏感原文（body 即页文件原文，页文件本身
只有公开面＋承诺）。零第三方依赖（sqlite3 为标准库）。

授权链：用户裁定 2026-12-02「台账需要优化，并行推进是常态」（活页账 v1）
→ experiments/rigs/spec-page-ledger-v1.md §5（B 席）→ 本件
→ runtime/tests/test_page_ledger_store.py（考题面）。
"""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from pathlib import Path

from .canon import canonical_json
from .errors import PageLedgerError
from .page import PAGE_ID_FIELD

SCHEMA_VERSION = "page-index-v1"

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
CREATE INDEX IF NOT EXISTS pages_kind_idx ON pages (kind);
CREATE INDEX IF NOT EXISTS pages_entity_idx ON pages (entity_key);
CREATE INDEX IF NOT EXISTS pages_batch_idx ON pages (batch_id);
CREATE INDEX IF NOT EXISTS edges_parent_idx ON edges (parent);
"""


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


class PageIndex:
    """SQLite 本机索引：页表＋边表＋refs 表＋meta；派生面，可重建。"""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        try:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise PageLedgerError(f"索引库目录不可建：{self.db_path.parent}（{exc}）") from exc
        try:
            self._conn: sqlite3.Connection | None = sqlite3.connect(str(self.db_path))
        except sqlite3.Error as exc:
            raise PageLedgerError(f"索引库不可打开：{self.db_path}（{exc}）") from exc
        self._ensure_schema()

    # ── 建表 ──────────────────────────────────────────────────────────────
    def _ensure_schema(self) -> None:
        try:
            with self._db() as conn:
                conn.executescript(_SCHEMA)
        except sqlite3.Error as exc:
            raise PageLedgerError(f"索引库建表失败：{self.db_path}（{exc}）") from exc

    def _db(self) -> sqlite3.Connection:
        if self._conn is None:
            raise PageLedgerError("索引已关闭（close 后不可再用）")
        return self._conn

    # ── 单页落库 ──────────────────────────────────────────────────────────
    def _write_row(self, page: dict, path: str) -> None:
        """（事务内）删该页旧行/旧边/旧 refs 后重插——upsert 语义。"""
        if not isinstance(path, str) or not path:
            raise PageLedgerError(f"页文件路径必须是非空字符串（page_id={page.get(PAGE_ID_FIELD)!r}）")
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

    def upsert(self, page: dict, path: str) -> None:
        """单页 upsert：同名页_id 旧行、旧边、旧 refs 先删后插（整事务）。"""
        with self._db():
            self._write_row(page, path)

    # ── 全量重建 ──────────────────────────────────────────────────────────
    def rebuild(self, store) -> dict:
        """扫 store 全量重建索引。

        先 list(store.iter_pages()) 全量读验（坏页即抛，旧索引原样不动），
        再在一个事务内清库重插。返回 {"pages","edges","refs"} 计数。
        """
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
    def get(self, page_id: str) -> dict | None:
        """按页 ID 取回页体（body 反序列化）；不存在返回 None（查询语义，不是红）。"""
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
        rows = self._db().execute(
            "SELECT child FROM edges WHERE parent = ? ORDER BY child", (page_id,)
        ).fetchall()
        return [row[0] for row in rows]

    def heads(self) -> list[str]:
        """当前头页＝未被任何页的 parents 引用者，按 page_id 字典序。"""
        rows = self._db().execute(
            "SELECT page_id FROM pages"
            " WHERE page_id NOT IN (SELECT parent FROM edges)"
            " ORDER BY page_id"
        ).fetchall()
        return [row[0] for row in rows]

    def close(self) -> None:
        """关库；可重复调用（第二次起无操作）。"""
        conn = self._conn
        self._conn = None
        if conn is not None:
            conn.close()

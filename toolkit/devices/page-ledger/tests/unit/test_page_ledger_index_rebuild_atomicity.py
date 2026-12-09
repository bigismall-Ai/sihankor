#!/usr/bin/env python3
"""PageIndex.rebuild 失败原子性回归（test_page_ledger_index_rebuild_atomicity）——A61。

覆盖三类 rebuild 失败：
  - 清库后第二张新页的 SQL INSERT 被标准库 sqlite3 触发器中止；
  - 第二张新页缺索引必填字段；
  - 新页集中的两张页互相引用成环。

每种故障后，旧 pages／edges／refs／meta／ops 五张表与公开查询读数必须逐值不变；
解除故障后，同一页集必须能 rebuild 成功。写入只走生产 API PageIndex.rebuild／set_ops，
SQL 故障只由 sqlite3 触发器注入，不 mock 私有方法、不引密码学。
"""
from __future__ import annotations

import contextlib
import copy
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path


from page_ledger.errors import PageLedgerError  # noqa: E402
from page_ledger.index import PageIndex  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))

OLD_ROOT = "pg:" + "1" * 64
OLD_CHILD = "pg:" + "2" * 64
OLD_OPS_ONLY = "pg:" + "6" * 64
NEW_ROOT = "pg:" + "3" * 64
NEW_CHILD = "pg:" + "4" * 64
NEW_LEAF = "pg:" + "5" * 64
TS = "2026-12-06T00:00:00Z"


def make_page(page_id: str, parents: list[str], *, kind: str = "gate_run",
              marker: str = "page") -> dict:
    """造 index 浅校验可接受的最小页体；图关系只由 parents 表达。"""
    return {
        "page_id": page_id,
        "semantic_id": f"sem:{page_id}",
        "kind": kind,
        "entity_key": f"entity:{page_id}",
        "decision_hash": None,
        "by": "A61",
        "via": "test_page_ledger_index_rebuild_atomicity",
        "ts": TS,
        "origin": "test",
        "batch_id": f"batch:{marker}",
        "parents": list(parents),
        "refs": [f"ref:{marker}"],
        "marker": marker,
    }


class _Store:
    """rebuild 最小 store 面：只提供 iter_pages／path_for／root。"""

    def __init__(self, root: Path, pages: list[dict]):
        self.root = root
        self._pages = pages

    def iter_pages(self):
        return iter(self._pages)

    def path_for(self, page_id: str) -> Path:
        return self.root / "pages" / f"pg-{page_id[3:]}.json"


class IndexRebuildAtomicityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(
            prefix="a61-index-rebuild-", dir=os.environ.get("TMPDIR") or None)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.db_path = self.root / "index.sqlite"
        self.index = PageIndex(self.db_path)
        self.addCleanup(self.index.close)

        self.old_root = make_page(OLD_ROOT, [], kind="genesis", marker="old-root")
        self.old_child = make_page(OLD_CHILD, [OLD_ROOT], marker="old-child")
        self.assertEqual(
            self.index.rebuild(_Store(self.root, [self.old_root, self.old_child])),
            {"pages": 2, "edges": 1, "refs": 2},
        )
        self.index.set_ops(OLD_ROOT, {"keep": "root-old", "pid": 61})
        self.index.set_ops(OLD_CHILD, {"keep": "child-old"})
        # ops 不是页的派生物；即使 page_id 已不在新页集，也必须原样保留。
        self.index.set_ops(OLD_OPS_ONLY, {"keep": "ops-only"})

        self.valid_pages = [
            make_page(NEW_ROOT, [], kind="genesis", marker="new-root"),
            make_page(NEW_CHILD, [NEW_ROOT], marker="new-child"),
            make_page(NEW_LEAF, [NEW_CHILD], marker="new-leaf"),
        ]

    def _snapshot_tables(self) -> dict[str, list[tuple]]:
        """用独立只读连接快照五张表，避免借用 PageIndex 私有连接。"""
        queries = {
            "pages": (
                "SELECT page_id, semantic_id, kind, entity_key, decision_hash, "
                "by, via, ts, origin, batch_id, body, path "
                "FROM pages ORDER BY page_id"
            ),
            "edges": "SELECT child, parent FROM edges ORDER BY child, parent",
            "refs": "SELECT page_id, ref FROM refs ORDER BY page_id, ref",
            "meta": "SELECT key, value FROM meta ORDER BY key",
            "ops": "SELECT page_id, key, value FROM ops ORDER BY page_id, key",
        }
        uri = self.db_path.absolute().as_uri() + "?mode=ro"
        with contextlib.closing(sqlite3.connect(uri, uri=True)) as conn:
            conn.execute("PRAGMA query_only = ON")
            return {name: conn.execute(sql).fetchall()
                    for name, sql in queries.items()}

    def _snapshot_api(self) -> dict:
        pages = list(self.index.iter())
        watched_ids = (OLD_ROOT, OLD_CHILD, OLD_OPS_ONLY,
                       NEW_ROOT, NEW_CHILD, NEW_LEAF)
        return {
            "count": self.index.count(),
            "pages": pages,
            "heads": self.index.heads(),
            "children": {
                page["page_id"]: self.index.children(page["page_id"])
                for page in pages
            },
            "ops": {page_id: self.index.read_ops(page_id)
                    for page_id in watched_ids},
        }

    def _assert_failure_preserved_old_state(self, before_tables: dict,
                                            before_api: dict) -> None:
        self.assertEqual(self._snapshot_tables(), before_tables)
        self.assertEqual(self._snapshot_api(), before_api)

    def _assert_rebuild_success(self, store: _Store,
                                before_tables: dict[str, list[tuple]]) -> None:
        self.assertEqual(
            self.index.rebuild(store),
            {"pages": 3, "edges": 2, "refs": 3},
        )
        self.assertEqual(self.index.count(), 3)
        self.assertIsNone(self.index.get(OLD_ROOT))
        self.assertIsNone(self.index.get(OLD_CHILD))
        self.assertEqual(self.index.get(NEW_ROOT), self.valid_pages[0])
        self.assertEqual(self.index.get(NEW_CHILD), self.valid_pages[1])
        self.assertEqual(self.index.get(NEW_LEAF), self.valid_pages[2])
        self.assertEqual(self.index.children(NEW_ROOT), [NEW_CHILD])
        self.assertEqual(self.index.children(NEW_CHILD), [NEW_LEAF])
        self.assertEqual(self.index.heads(), [NEW_LEAF])

        after_tables = self._snapshot_tables()
        self.assertEqual(after_tables["ops"], before_tables["ops"])
        self.assertEqual(dict(after_tables["meta"]), {
            "schema_version": "page-index-v1",
            "source_root": str(self.root),
            "page_count": "3",
            "edge_count": "2",
            "ref_count": "3",
        })

    def _install_second_page_sql_failure(self) -> None:
        """第二张新页 INSERT 前要求 pages 恰有第一张新页，证明清库已发生。"""
        with contextlib.closing(sqlite3.connect(self.db_path)) as conn:
            with conn:
                conn.execute(
                    "CREATE TRIGGER a61_fail_second_page "
                    "BEFORE INSERT ON pages "
                    f"WHEN NEW.page_id = '{NEW_CHILD}' "
                    "AND (SELECT COUNT(*) FROM pages) = 1 "
                    "BEGIN "
                    "SELECT RAISE(ABORT, 'A61 injected SQL failure after clear'); "
                    "END"
                )

    def _clear_second_page_sql_failure(self) -> None:
        with contextlib.closing(sqlite3.connect(self.db_path)) as conn:
            with conn:
                conn.execute("DROP TRIGGER IF EXISTS a61_fail_second_page")

    def test_sql_failure_after_clear_rolls_back_all_derived_tables(self) -> None:
        before_tables = self._snapshot_tables()
        before_api = self._snapshot_api()
        store = _Store(self.root, copy.deepcopy(self.valid_pages))
        self._install_second_page_sql_failure()

        with self.assertRaisesRegex(sqlite3.IntegrityError, "A61 injected"):
            self.index.rebuild(store)

        self._assert_failure_preserved_old_state(before_tables, before_api)
        self._clear_second_page_sql_failure()
        self._assert_rebuild_success(store, before_tables)

    def test_bad_second_page_rolls_back_all_derived_tables(self) -> None:
        before_tables = self._snapshot_tables()
        before_api = self._snapshot_api()
        pages = copy.deepcopy(self.valid_pages)
        store = _Store(self.root, pages)
        pages[1]["semantic_id"] = ""

        with self.assertRaisesRegex(PageLedgerError, "semantic_id"):
            self.index.rebuild(store)

        self._assert_failure_preserved_old_state(before_tables, before_api)
        pages[1]["semantic_id"] = self.valid_pages[1]["semantic_id"]
        self._assert_rebuild_success(store, before_tables)

    def test_cycle_keeps_old_index_and_derived_tables_then_recovers(self) -> None:
        before_tables = self._snapshot_tables()
        before_api = self._snapshot_api()
        pages = copy.deepcopy(self.valid_pages)
        store = _Store(self.root, pages)
        pages[1]["parents"] = [NEW_LEAF]
        pages[2]["parents"] = [NEW_CHILD]

        with self.assertRaisesRegex(PageLedgerError, "环："):
            self.index.rebuild(store)

        self._assert_failure_preserved_old_state(before_tables, before_api)
        pages[1]["parents"] = [NEW_ROOT]
        pages[2]["parents"] = [NEW_CHILD]
        self._assert_rebuild_success(store, before_tables)


if __name__ == "__main__":
    unittest.main()

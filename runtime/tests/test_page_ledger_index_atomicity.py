#!/usr/bin/env python3
"""PageIndex.upsert_many 失败原子性回归（test_page_ledger_index_atomicity）——A58。

覆盖第二页 SQL 失败、第二页坏形、第二页引用成环三种故障：
  - 第一张好页（新页）不得落库；
  - 旧 pages／edges／refs／meta／ops 数据逐值不变；
  - 故障解除后，同一批重试成功。

写入只走生产 API（rebuild／set_ops／upsert_many）；SQL 故障由标准库 sqlite3
在第二页 page_id 上安装 BEFORE INSERT 触发器注入，不 mock 私有方法、不引密码学。
快照通过独立只读连接机械比对五张表；临时库与 TMPDIR 均由调用方隔离。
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

OLD_ROOT = "pg:" + "a" * 64
OLD_CHILD = "pg:" + "b" * 64
NEW_PAGE = "pg:" + "c" * 64
TS = "2026-12-06T00:00:00Z"


def page(page_id: str, parents: list[str], *, kind: str = "gate_run",
         refs: list[str] | None = None, marker: str = "old") -> dict:
    """造 index 浅校验可接受的最小页体；marker 用于识别是否发生更新。"""
    return {
        "page_id": page_id,
        "semantic_id": f"sem:{page_id}",
        "kind": kind,
        "entity_key": f"entity:{page_id}",
        "decision_hash": None,
        "by": "A58",
        "via": "test_page_ledger_index_atomicity",
        "ts": TS,
        "origin": "test",
        "batch_id": "batch:A58",
        "parents": list(parents),
        "refs": list(refs or []),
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
        return self.root / "pages" / f"{page_id.replace(':', '-')}.json"


class IndexUpsertManyAtomicityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(
            prefix="a58-index-atomicity-", dir=os.environ.get("TMPDIR") or None)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.index = PageIndex(self.root / "index.sqlite")
        self.addCleanup(self.index.close)

        self.old_root = page(
            OLD_ROOT, [], kind="genesis", refs=["ref:root-old"],
            marker="root-old")
        self.old_child = page(
            OLD_CHILD, [OLD_ROOT], refs=["ref:child-old"],
            marker="child-old")
        self.assertEqual(
            self.index.rebuild(_Store(self.root, [self.old_root, self.old_child])),
            {"pages": 2, "edges": 1, "refs": 2},
        )
        self.index.set_ops(OLD_ROOT, {"keep": "root-old"})
        self.index.set_ops(OLD_CHILD, {"keep": "child-old"})

        self.good = page(
            NEW_PAGE, [OLD_ROOT], refs=["ref:new"], marker="new")
        self.valid_second = page(
            OLD_ROOT, [], kind="genesis", refs=["ref:root-new"],
            marker="root-new")

    def _path(self, page_id: str) -> str:
        return str(self.root / "pages" / f"{page_id.replace(':', '-')}.json")

    def _item(self, body: dict, ops: dict | None = None) -> tuple[dict, str, dict | None]:
        return (body, self._path(body["page_id"]), ops)

    def _snapshot(self) -> dict[str, list[tuple]]:
        """独立只读连接快照五张表，避免借用 PageIndex 私有连接。"""
        queries = {
            "pages": "SELECT * FROM pages ORDER BY page_id",
            "edges": "SELECT * FROM edges ORDER BY child, parent",
            "refs": "SELECT * FROM refs ORDER BY page_id, ref",
            "meta": "SELECT * FROM meta ORDER BY key",
            "ops": "SELECT * FROM ops ORDER BY page_id, key",
        }
        with contextlib.closing(sqlite3.connect(self.index.db_path)) as conn:
            conn.execute("PRAGMA query_only = ON")
            return {name: conn.execute(sql).fetchall()
                    for name, sql in queries.items()}

    def _assert_old_index_unchanged(self, before: dict[str, list[tuple]]) -> None:
        self.assertEqual(self._snapshot(), before)
        self.assertEqual(self.index.count(), 2)
        self.assertIsNone(self.index.get(NEW_PAGE))
        self.assertEqual(self.index.get(OLD_ROOT), self.old_root)
        self.assertEqual(self.index.get(OLD_CHILD), self.old_child)
        self.assertEqual(self.index.children(OLD_ROOT), [OLD_CHILD])
        self.assertEqual(self.index.heads(), [OLD_CHILD])
        self.assertEqual(self.index.read_ops(OLD_ROOT), {"keep": "root-old"})
        self.assertEqual(self.index.read_ops(OLD_CHILD), {"keep": "child-old"})
        self.assertEqual(self.index.read_ops(NEW_PAGE), {})

    def _assert_retry_success(self, items: list[tuple[dict, str, dict | None]],
                              before: dict[str, list[tuple]]) -> None:
        self.index.upsert_many(items)

        self.assertEqual(self.index.count(), 3)
        self.assertEqual(self.index.get(NEW_PAGE), self.good)
        self.assertEqual(self.index.get(OLD_ROOT), self.valid_second)
        self.assertEqual(self.index.get(OLD_CHILD), self.old_child)
        self.assertEqual(self.index.children(OLD_ROOT), [OLD_CHILD, NEW_PAGE])
        self.assertEqual(self.index.heads(), [OLD_CHILD, NEW_PAGE])
        self.assertEqual(self.index.read_ops(NEW_PAGE), {"keep": "new"})
        self.assertEqual(self.index.read_ops(OLD_ROOT), {"keep": "root-new"})
        self.assertEqual(self.index.read_ops(OLD_CHILD), {"keep": "child-old"})

        after = self._snapshot()
        self.assertEqual(after["meta"], before["meta"])
        self.assertEqual(
            after["edges"],
            [(OLD_CHILD, OLD_ROOT), (NEW_PAGE, OLD_ROOT)],
        )
        self.assertEqual(
            after["refs"],
            [(OLD_ROOT, "ref:root-new"),
             (OLD_CHILD, "ref:child-old"),
             (NEW_PAGE, "ref:new")],
        )

    def _install_second_page_sql_failure(self) -> None:
        """只让第二页 page_id 的 INSERT 失败；第一张好页仍会先执行写入。"""
        with contextlib.closing(sqlite3.connect(self.index.db_path)) as conn:
            with conn:
                conn.execute(
                    "CREATE TRIGGER a58_fail_second_page "
                    "BEFORE INSERT ON pages "
                    f"WHEN NEW.page_id = '{OLD_ROOT}' "
                    "BEGIN "
                    "SELECT RAISE(ABORT, 'A58 injected second-page SQL failure'); "
                    "END"
                )

    def _clear_second_page_sql_failure(self) -> None:
        with contextlib.closing(sqlite3.connect(self.index.db_path)) as conn:
            with conn:
                conn.execute("DROP TRIGGER a58_fail_second_page")

    def test_second_page_sql_failure_rolls_back_first_page_and_old_tables(self) -> None:
        before = self._snapshot()
        items = [
            self._item(self.good, {"keep": "new"}),
            self._item(self.valid_second, {"keep": "root-new"}),
        ]
        self._install_second_page_sql_failure()

        with self.assertRaisesRegex(sqlite3.IntegrityError, "A58 injected"):
            self.index.upsert_many(items)

        self._assert_old_index_unchanged(before)
        self._clear_second_page_sql_failure()
        self._assert_retry_success(items, before)

    def test_second_page_bad_shape_leaves_first_page_and_old_tables_untouched(self) -> None:
        before = self._snapshot()
        bad_second = copy.deepcopy(self.valid_second)
        bad_second["refs"] = "not-a-list"
        items = [
            self._item(self.good, {"keep": "new"}),
            self._item(bad_second, {"keep": "root-new"}),
        ]

        with self.assertRaisesRegex(PageLedgerError, "refs 必须是字符串列表"):
            self.index.upsert_many(items)

        self._assert_old_index_unchanged(before)
        items[1] = self._item(self.valid_second, {"keep": "root-new"})
        self._assert_retry_success(items, before)

    def test_second_page_cycle_leaves_first_page_and_old_tables_untouched(self) -> None:
        before = self._snapshot()
        cyclic_second = page(
            OLD_ROOT, [OLD_CHILD], kind="genesis",
            refs=["ref:root-cycle"], marker="root-cycle")
        items = [
            self._item(self.good, {"keep": "new"}),
            self._item(cyclic_second, {"keep": "root-new"}),
        ]

        with self.assertRaisesRegex(PageLedgerError, "环："):
            self.index.upsert_many(items)

        self._assert_old_index_unchanged(before)
        items[1] = self._item(self.valid_second, {"keep": "root-new"})
        self._assert_retry_success(items, before)


if __name__ == "__main__":
    unittest.main()

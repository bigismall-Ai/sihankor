#!/usr/bin/env python3
"""索引页引用环防御考题（test_page_ledger_index_cycle_guard）——A27。

覆盖：自环拒绝、两页环拒绝、祖先环拒绝、批内环零写入、rebuild 坏页不换旧索引，
以及合法 DAG 正常接受。页体只需满足 index 的浅字段契约，不写页文件、不碰生产账本。
"""
from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


from page_ledger.canon import canonical_json  # noqa: E402
from page_ledger.errors import PageLedgerError  # noqa: E402
from page_ledger.index import PageIndex  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))

A = "pg:" + "a" * 64
B = "pg:" + "b" * 64
C = "pg:" + "c" * 64
D = "pg:" + "d" * 64
E = "pg:" + "e" * 64


def page(page_id: str, parents: list[str], *, kind: str = "gate_run") -> dict:
    """造 index 浅校验可接受的最小页体；图关系由 parents 表达。"""
    return {
        "page_id": page_id,
        "semantic_id": f"sem:{page_id}",
        "kind": kind,
        "entity_key": f"entity:{page_id}",
        "decision_hash": None,
        "by": "A27",
        "via": "test_page_ledger_index_cycle_guard",
        "ts": "2026-12-06T00:00:00Z",
        "origin": "test",
        "batch_id": "batch:A27",
        "parents": list(parents),
        "refs": [],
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


class IndexCycleGuardTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="a27-index-cycle-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.index = PageIndex(self.root / "index.sqlite")
        self.addCleanup(self.index.close)

    def upsert(self, item: dict) -> None:
        self.index.upsert(item, str(self.root / f"{item['page_id']}.json"))

    def test_self_cycle_rejected_and_not_indexed(self) -> None:
        bad = page(A, [A])
        with self.assertRaisesRegex(PageLedgerError, "环："):
            self.upsert(bad)
        self.assertEqual(self.index.count(), 0)
        self.assertIsNone(self.index.get(A))

    def test_two_page_cycle_rejected_and_bad_page_not_indexed(self) -> None:
        first = page(A, [B])
        self.upsert(first)
        bad = page(B, [A])
        with self.assertRaisesRegex(PageLedgerError, "环："):
            self.upsert(bad)
        self.assertEqual(self.index.count(), 1)
        # 留下的半张图中 A 的父 B 尚未入库；按 A65 读路径纪律必须失败关闭。
        with self.assertRaisesRegex(PageLedgerError, "父缺失："):
            self.index.get(A)
        with self.assertRaisesRegex(PageLedgerError, "父缺失："):
            self.index.get(B)

    def test_ancestor_cycle_rejected_and_original_row_kept(self) -> None:
        root = page(A, [], kind="genesis")
        child = page(B, [A])
        grandchild = page(C, [B])
        for item in (root, child, grandchild):
            self.upsert(item)
        bad_root = page(A, [C], kind="genesis")
        with self.assertRaisesRegex(PageLedgerError, "环："):
            self.upsert(bad_root)
        self.assertEqual(self.index.get(A), root)
        self.assertEqual(self.index.count(), 3)

    def test_upsert_many_cycle_rejected_without_partial_writes(self) -> None:
        good = page(C, [], kind="genesis")
        items = [(good, str(self.root / "c.json"), None),
                 (page(A, [B]), str(self.root / "a.json"), None),
                 (page(B, [A]), str(self.root / "b.json"), None)]
        with self.assertRaisesRegex(PageLedgerError, "环："):
            self.index.upsert_many(items)
        self.assertEqual(self.index.count(), 0)
        self.assertIsNone(self.index.get(A))
        self.assertIsNone(self.index.get(B))
        self.assertIsNone(self.index.get(C))

    def test_rebuild_cycle_keeps_old_index_and_bad_pages_out(self) -> None:
        root = page(A, [], kind="genesis")
        child = page(B, [A])
        self.assertEqual(
            self.index.rebuild(_Store(self.root, [root, child])),
            {"pages": 2, "edges": 1, "refs": 0},
        )
        cyclic = [page(C, [D]), page(D, [C])]
        with self.assertRaisesRegex(PageLedgerError, "环："):
            self.index.rebuild(_Store(self.root, cyclic))
        self.assertEqual(self.index.count(), 2)
        self.assertEqual(self.index.get(A), root)
        self.assertEqual(self.index.get(B), child)
        self.assertIsNone(self.index.get(C))
        self.assertIsNone(self.index.get(D))

    def test_legal_dag_accepted_regardless_of_batch_order(self) -> None:
        root = page(A, [], kind="genesis")
        child = page(B, [A])
        grandchild = page(C, [B])
        items = [(grandchild, str(self.root / "c.json"), None),
                 (root, str(self.root / "a.json"), None),
                 (child, str(self.root / "b.json"), None)]
        self.index.upsert_many(items)
        self.assertEqual(self.index.count(), 3)
        self.assertEqual(self.index.get(A), root)
        self.assertEqual(self.index.get(B), child)
        self.assertEqual(self.index.get(C), grandchild)
        self.assertEqual(self.index.children(A), [B])
        self.assertEqual(self.index.children(B), [C])
        self.assertEqual(self.index.heads(), [C])


class IndexPathFenceTests(unittest.TestCase):
    """索引 SQLite 路径护栏：只接受真实普通目录下的普通文件。"""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="a39-index-path-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_symlink_index_is_rejected(self) -> None:
        outside = self.root / "outside.sqlite"
        outside.write_bytes(b"outside-must-not-change")
        target = self.root / "index.sqlite"
        target.symlink_to(outside)

        with self.assertRaisesRegex(PageLedgerError, "符号链接"):
            PageIndex(target)

        self.assertTrue(target.is_symlink())
        self.assertEqual(outside.read_bytes(), b"outside-must-not-change")

    def test_directory_index_is_rejected(self) -> None:
        target = self.root / "index.sqlite"
        target.mkdir()

        with self.assertRaisesRegex(PageLedgerError, "不是普通文件"):
            PageIndex(target)

        self.assertTrue(target.is_dir())

    @unittest.skipUnless(hasattr(os, "mkfifo"), "当前平台不支持 FIFO")
    def test_special_file_index_is_rejected(self) -> None:
        target = self.root / "index.sqlite"
        os.mkfifo(target)

        with self.assertRaisesRegex(PageLedgerError, "不是普通文件"):
            PageIndex(target)

        self.assertTrue(target.exists())

    def test_symlink_parent_is_rejected_without_creating_index(self) -> None:
        real_parent = self.root / "real-parent"
        real_parent.mkdir()
        linked_parent = self.root / "linked-parent"
        linked_parent.symlink_to(real_parent, target_is_directory=True)

        with self.assertRaisesRegex(PageLedgerError, "父目录"):
            PageIndex(linked_parent / "index.sqlite")

        self.assertEqual(list(real_parent.iterdir()), [])

    def test_regular_temporary_index_passes_and_creates_normal_parents(self) -> None:
        target = self.root / "new" / "nested" / "index.sqlite"
        index = PageIndex(target)
        self.addCleanup(index.close)

        self.assertTrue(target.is_file())
        self.assertFalse(target.is_symlink())
        self.assertTrue(target.parent.is_dir())
        self.assertFalse(target.parent.is_symlink())
        self.assertEqual(index.count(), 0)

    def test_rebuild_rejects_symlink_swap_without_touching_target(self) -> None:
        target = self.root / "index.sqlite"
        index = PageIndex(target)
        self.addCleanup(index.close)
        target.unlink()
        outside = self.root / "outside.sqlite"
        outside.write_bytes(b"outside-must-not-change")
        target.symlink_to(outside)

        with self.assertRaisesRegex(PageLedgerError, "符号链接"):
            index.rebuild(_Store(self.root, []))

        self.assertEqual(outside.read_bytes(), b"outside-must-not-change")


def _tree_snapshot(root: Path) -> dict:
    """记录隔离目录的名称、类型、mtime 与普通文件字节；FIFO 不读取，避免阻塞。"""
    result = {".": ("dir", root.stat().st_mtime_ns)}
    for path in sorted(root.rglob("*")):
        info = path.lstat()
        rel = path.relative_to(root).as_posix()
        if path.is_symlink():
            result[rel] = ("symlink", os.readlink(path), info.st_mtime_ns)
        elif path.is_dir():
            result[rel] = ("dir", info.st_mtime_ns)
        elif path.is_file():
            result[rel] = ("file", info.st_size, info.st_mtime_ns, path.read_bytes())
        else:
            result[rel] = ("special", info.st_mode, info.st_mtime_ns)
    return result


class IndexSidecarFenceTests(unittest.TestCase):
    """SQLite 侧车路径护栏：坏类型开库前零写拒绝，普通侧车正常放行。"""

    SUFFIXES = ("-wal", "-shm", "-journal")

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="a43-index-sidecar-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def make_bad_sidecar(self, kind: str, sidecar: Path, outside: Path) -> None:
        if kind == "symlink":
            outside.write_bytes(b"outside-must-not-change")
            sidecar.symlink_to(outside)
        elif kind == "directory":
            sidecar.mkdir()
        elif kind == "fifo":
            os.mkfifo(sidecar)
        else:  # pragma: no cover - 考题夹具自身防呆
            raise AssertionError(kind)

    def test_symlink_sidecars_rejected(self) -> None:
        for suffix in self.SUFFIXES:
            with self.subTest(suffix=suffix):
                case = self.root / f"symlink{suffix}"
                case.mkdir()
                target = case / "index.sqlite"
                outside = case / "outside.sqlite"
                self.make_bad_sidecar("symlink", Path(str(target) + suffix), outside)

                with self.assertRaisesRegex(PageLedgerError, "侧车.*符号链接"):
                    PageIndex(target)

                self.assertFalse(target.exists())
                self.assertTrue(Path(str(target) + suffix).is_symlink())
                self.assertEqual(outside.read_bytes(), b"outside-must-not-change")

    def test_directory_sidecars_rejected(self) -> None:
        for suffix in self.SUFFIXES:
            with self.subTest(suffix=suffix):
                case = self.root / f"directory{suffix}"
                case.mkdir()
                target = case / "index.sqlite"
                sidecar = Path(str(target) + suffix)
                self.make_bad_sidecar("directory", sidecar, case / "outside.sqlite")

                with self.assertRaisesRegex(PageLedgerError, "侧车.*不是普通文件"):
                    PageIndex(target)

                self.assertFalse(target.exists())
                self.assertTrue(sidecar.is_dir())

    @unittest.skipUnless(hasattr(os, "mkfifo"), "当前平台不支持 FIFO")
    def test_fifo_sidecars_rejected(self) -> None:
        for suffix in self.SUFFIXES:
            with self.subTest(suffix=suffix):
                case = self.root / f"fifo{suffix}"
                case.mkdir()
                target = case / "index.sqlite"
                sidecar = Path(str(target) + suffix)
                self.make_bad_sidecar("fifo", sidecar, case / "outside.sqlite")

                with self.assertRaisesRegex(PageLedgerError, "侧车.*不是普通文件"):
                    PageIndex(target)

                self.assertFalse(target.exists())
                self.assertTrue(sidecar.exists())

    def test_regular_sidecars_pass(self) -> None:
        target = self.root / "index.sqlite"
        keeper = sqlite3.connect(target)
        self.addCleanup(keeper.close)
        keeper.execute("PRAGMA journal_mode = WAL")
        keeper.execute("CREATE TABLE keeper (value TEXT)")
        keeper.execute("INSERT INTO keeper VALUES ('keep')")
        keeper.commit()
        # WAL/SHM 是 SQLite 正在使用的真实普通侧车；空 journal 也是普通文件。
        Path(str(target) + "-journal").write_bytes(b"")
        for suffix in self.SUFFIXES:
            self.assertTrue(Path(str(target) + suffix).is_file())

        index = PageIndex(target)
        self.addCleanup(index.close)

        self.assertEqual(index.count(), 0)
        self.assertEqual(keeper.execute("SELECT value FROM keeper").fetchone()[0], "keep")

    def test_bad_sidecars_zero_writes(self) -> None:
        kinds = ["symlink", "directory"]
        if hasattr(os, "mkfifo"):
            kinds.append("fifo")
        for kind in kinds:
            for suffix in self.SUFFIXES:
                with self.subTest(kind=kind, suffix=suffix):
                    case = self.root / f"zero-{kind}{suffix}"
                    case.mkdir()
                    target = case / "index.sqlite"
                    seeded = sqlite3.connect(target)
                    seeded.execute("CREATE TABLE seed (value TEXT)")
                    seeded.commit()
                    seeded.close()
                    self.make_bad_sidecar(
                        kind, Path(str(target) + suffix), case / "outside.sqlite")
                    before = _tree_snapshot(case)

                    with self.assertRaises(PageLedgerError):
                        PageIndex(target)

                    self.assertEqual(_tree_snapshot(case), before)

    def test_sidecar_planted_during_connect_is_rejected_before_schema(self) -> None:
        target = self.root / "race.sqlite"
        outside = self.root / "outside.sqlite"
        outside.write_bytes(b"outside-must-not-change")
        real_connect = sqlite3.connect
        opened: list[sqlite3.Connection] = []

        def connect_then_plant(path: str, *args, **kwargs):
            conn = real_connect(path, *args, **kwargs)
            opened.append(conn)
            Path(path + "-wal").symlink_to(outside)
            return conn

        with mock.patch("page_ledger.index.sqlite3.connect", side_effect=connect_then_plant):
            with self.assertRaisesRegex(PageLedgerError, "侧车.*符号链接"):
                PageIndex(target)

        self.assertEqual(len(opened), 1)
        self.addCleanup(opened[0].close)
        self.assertTrue(Path(str(target) + "-wal").is_symlink())
        self.assertEqual(outside.read_bytes(), b"outside-must-not-change")
        self.assertFalse(Path(str(target) + "-shm").exists())
        self.assertFalse(Path(str(target) + "-journal").exists())
        self.assertEqual(target.read_bytes(), b"", "连接后拒绝不得建表或写主库")


class IndexReadGraphFenceTests(unittest.TestCase):
    """A65/A69：全量读验整图；点读只验目标可达子图，二者均失败关闭。"""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(
            prefix="a65-index-read-graph-", dir=os.environ.get("TMPDIR") or None)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.index = PageIndex(self.root / "index.sqlite")
        self.addCleanup(self.index.close)
        self.pages = {
            A: page(A, [], kind="genesis"),
            B: page(B, [A]),
            C: page(C, [B]),
        }

    def _seed_dag(self) -> None:
        self.assertEqual(
            self.index.rebuild(_Store(self.root, list(self.pages.values()))),
            {
                "pages": len(self.pages),
                "edges": sum(len(item["parents"]) for item in self.pages.values()),
                "refs": 0,
            },
        )

    def _set_parents(self, updates: dict[str, list[str]]) -> None:
        """绕过写防御，直接改页体与边表，模拟被手改坏的派生索引。"""
        with sqlite3.connect(self.index.db_path) as conn:
            for page_id, parents in updates.items():
                body = dict(self.pages[page_id])
                body["parents"] = list(parents)
                conn.execute(
                    "UPDATE pages SET body = ? WHERE page_id = ?",
                    (canonical_json(body), page_id),
                )
                conn.execute("DELETE FROM edges WHERE child = ?", (page_id,))
                conn.executemany(
                    "INSERT INTO edges (child, parent) VALUES (?, ?)",
                    [(page_id, parent) for parent in parents],
                )

    def _assert_full_reads_rejected(self, pattern: str) -> None:
        # children 已收窄为目标可达子图；全量拒绝只由 iter／heads 承重。
        with self.assertRaisesRegex(PageLedgerError, pattern):
            list(self.index.iter())
        with self.assertRaisesRegex(PageLedgerError, pattern):
            self.index.heads()

    def _assert_point_reads_rejected(self, pattern: str, page_id: str) -> None:
        with self.assertRaisesRegex(PageLedgerError, pattern):
            self.index.get(page_id)
        with self.assertRaisesRegex(PageLedgerError, pattern):
            self.index.is_head(page_id)

    def _assert_reads_rejected(self, pattern: str, point_id: str) -> None:
        self._assert_point_reads_rejected(pattern, point_id)
        self._assert_full_reads_rejected(pattern)

    def test_bad_cycle_index_reads_fail_closed(self) -> None:
        cases = {
            "self": {A: [A]},
            "two_page": {B: [C], C: [B]},
            "ancestor": {A: [C], B: [A], C: [B]},
        }
        for name, updates in cases.items():
            with self.subTest(cycle=name):
                self._seed_dag()
                self._set_parents(updates)
                point_id = B if name == "two_page" else A
                self._assert_reads_rejected("环：", point_id)

    def test_edge_only_cycle_reads_fail_closed(self) -> None:
        self._seed_dag()
        with sqlite3.connect(self.index.db_path) as conn:
            conn.execute("INSERT INTO edges (child, parent) VALUES (?, ?)", (A, C))
        self._assert_reads_rejected("环：", A)

    def test_dangling_parent_reads_fail_closed(self) -> None:
        with self.subTest(face="body_and_edges"):
            self._seed_dag()
            self._set_parents({C: [D]})
            self._assert_reads_rejected("父缺失：", C)

        with self.subTest(face="edges_only"):
            self._seed_dag()
            with sqlite3.connect(self.index.db_path) as conn:
                conn.execute(
                    "INSERT INTO edges (child, parent) VALUES (?, ?)", (C, D))
            self._assert_reads_rejected("父缺失：", C)

    def test_point_read_rejects_reachable_cycle(self) -> None:
        self._seed_dag()
        self._set_parents({B: [C], C: [B]})
        self._assert_point_reads_rejected("环：", B)
        # A 只在这张坏环的上游，不在 B 的出边可达子图里；点读不应被它误伤。
        self.assertEqual(self.index.get(A), self.pages[A])
        self._assert_full_reads_rejected("环：")

    def test_unreachable_old_cycle_does_not_block_point_reads(self) -> None:
        self.pages[D] = page(D, [], kind="genesis")
        self.pages[E] = page(E, [D])
        self._seed_dag()
        self._set_parents({D: [E], E: [D]})

        self.assertEqual(self.index.get(A), self.pages[A])
        self.assertEqual(self.index.get(C), self.pages[C])
        self.assertTrue(self.index.is_head(C))
        self.assertFalse(self.index.is_head(A))
        # 全量遍历仍必须看见并拒绝旧坏环。
        self._assert_full_reads_rejected("环：")

    def test_children_rejects_target_reachable_cycle(self) -> None:
        self._seed_dag()
        # 保留 A→B 的子边，同时把 A／B／C 接成环；children(A) 必须看见下游坏环。
        self._set_parents({A: [C], B: [A], C: [B]})
        with self.assertRaisesRegex(PageLedgerError, "环："):
            self.index.children(A)
        with self.assertRaisesRegex(PageLedgerError, "环："):
            self.index.children(B)
        self._assert_full_reads_rejected("环：")

    def test_children_ignores_unreachable_old_cycle(self) -> None:
        self.pages[D] = page(D, [], kind="genesis")
        self.pages[E] = page(E, [D])
        self._seed_dag()
        self._set_parents({D: [E], E: [D]})

        self.assertEqual(self.index.children(A), [B])
        self.assertEqual(self.index.children(B), [C])
        self.assertEqual(self.index.children(C), [])
        # heads 仍是全量查询，必须看见并拒绝旧坏环。
        self._assert_full_reads_rejected("环：")

    def test_children_rejects_target_reachable_dangling_parent(self) -> None:
        self._seed_dag()
        # 保留 B→C 的子边，另给可达的 C 接一个不存在的父。
        self._set_parents({C: [B, D]})
        with self.assertRaisesRegex(PageLedgerError, "父缺失："):
            self.index.children(A)
        with self.assertRaisesRegex(PageLedgerError, "父缺失："):
            self.index.children(B)

    def test_children_rejects_dangling_child_edge(self) -> None:
        self._seed_dag()
        with sqlite3.connect(self.index.db_path) as conn:
            conn.execute(
                "INSERT INTO edges (child, parent) VALUES (?, ?)", (D, A))
        with self.assertRaisesRegex(PageLedgerError, "悬空"):
            self.index.children(A)

    def test_legal_dag_children_pass(self) -> None:
        self._seed_dag()
        self.assertEqual(self.index.children(A), [B])
        self.assertEqual(self.index.children(B), [C])
        self.assertEqual(self.index.children(C), [])
        self.assertEqual(self.index.children(D), [])

    def test_legal_dag_point_reads_pass(self) -> None:
        self._seed_dag()
        self.assertEqual(self.index.get(C), self.pages[C])
        self.assertTrue(self.index.is_head(C))
        self.assertFalse(self.index.is_head(A))
        self.assertIsNone(self.index.get(D))

    def test_legal_dag_reads_unchanged(self) -> None:
        self._seed_dag()
        self.assertEqual(self.index.get(A), self.pages[A])
        self.assertEqual(self.index.get(B), self.pages[B])
        self.assertEqual(self.index.get(C), self.pages[C])
        self.assertIsNone(self.index.get(D))
        self.assertEqual(
            [item["page_id"] for item in self.index.iter()], [A, B, C])
        self.assertEqual(self.index.children(A), [B])
        self.assertEqual(self.index.children(B), [C])
        self.assertEqual(self.index.children(C), [])
        self.assertEqual(self.index.heads(), [C])
        self.assertTrue(self.index.is_head(C))
        self.assertFalse(self.index.is_head(A))


if __name__ == "__main__":
    unittest.main()

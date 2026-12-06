#!/usr/bin/env python3
"""PageIndex 确定性图属性回归（test_page_ledger_graph_properties）——A40。

只考 index 的浅页契约与图性质，不考页文件 canonical／page_id 重算：
  - 固定随机种子生成多张合法 DAG（根、链、分叉、多父混合）；
  - 批量、单页、rebuild 三条写径接受同一页集，且读数和派生表一致；
  - 同一页集注入自环、两页环、祖先环后，三条写径均拒绝；
  - 拒绝后旧索引逐值不变，批内先行好页／rebuild 新好页也不落索引。

页 ID 由 seed＋节点号定宽十六进制拼出，不使用密码学随机或哈希；唯一随机源是
``random.Random(seed)``。所有 SQLite 库均由 ``TMPDIR`` 下的 TemporaryDirectory 隔离。

跑法（串行单文件；调用方须先隔离 SIH_LEDGER_DB／SIH_LEDGER_HOME／HOME／TMPDIR）：
  env PYTHONPATH=.:../py python3 -m unittest discover -s tests \
      -p 'test_page_ledger_graph_properties.py' -v
"""
from __future__ import annotations

import contextlib
import copy
import random
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

from page_ledger import dag  # noqa: E402
from page_ledger.errors import PageLedgerError  # noqa: E402
from page_ledger.index import PageIndex  # noqa: E402

SEEDS = (0, 1, 2, 3, 5, 8, 13, 21, 34, 55, 89, 144)
TS = "2026-12-06T00:00:00Z"


def page_id(seed: int, node: int) -> str:
    """稳定、非密码学的页 ID：seed 与节点号各占 8 位，余位补 0。"""
    return "pg:" + f"{seed:08x}{node:08x}" + "0" * 48


def make_page(seed: int, node: int, parents: list[str], *, kind: str = "gate_run") -> dict:
    """造 index 浅校验可接受的最小页；图关系只由 parents 表达。"""
    pid = page_id(seed, node)
    return {
        "page_id": pid,
        "semantic_id": f"sem:{pid}",
        "kind": kind,
        "entity_key": f"entity:{pid}",
        "decision_hash": None,
        "by": "A40",
        "via": "test_page_ledger_graph_properties",
        "ts": TS,
        "origin": "test",
        "batch_id": f"batch:graph-{seed}",
        "parents": sorted(parents),
        "refs": [f"commit:{pid}"],
    }


def generate_dag(seed: int) -> list[dict]:
    """生成一张合法 DAG：前四点为链，后续点随机选 1..3 个更早父点。"""
    rng = random.Random(seed)
    node_count = 5 + seed % 8
    pages = [make_page(seed, 0, [], kind="genesis")]
    for node in range(1, node_count):
        if node <= 3:
            parents = [page_id(seed, node - 1)]
        else:
            parent_count = rng.randint(1, min(3, node))
            parent_nodes = sorted(rng.sample(range(node), parent_count))
            parents = [page_id(seed, parent) for parent in parent_nodes]
        pages.append(make_page(seed, node, parents))
    return pages


class _MemoryStore:
    """rebuild 最小 store 面：只提供 iter_pages／path_for／root。"""

    def __init__(self, root: Path, pages: list[dict]):
        self.root = root
        self._pages = pages

    def iter_pages(self):
        return iter(self._pages)

    def path_for(self, pid: str) -> Path:
        return self.root / "pages" / f"pg-{pid[3:]}.json"


@contextlib.contextmanager
def open_index(path: Path):
    index = PageIndex(path)
    try:
        yield index
    finally:
        index.close()


def shuffled(pages: list[dict], seed: int) -> list[dict]:
    out = list(pages)
    random.Random(seed ^ 0xA40).shuffle(out)
    return out


def items_for(pages: list[dict], store: _MemoryStore) -> list[tuple[dict, str, None]]:
    return [(page, str(store.path_for(page["page_id"])), None) for page in pages]


def expected_api(pages: list[dict]) -> dict:
    ordered = sorted(pages, key=lambda page: page["page_id"])
    referenced = {parent for page in pages for parent in page["parents"]}
    children = {
        page["page_id"]: sorted(
            child["page_id"] for child in pages if page["page_id"] in child["parents"]
        )
        for page in ordered
    }
    return {
        "count": len(pages),
        "pages": ordered,
        "heads": sorted(page["page_id"] for page in pages
                        if page["page_id"] not in referenced),
        "children": children,
    }


def api_snapshot(index: PageIndex) -> dict:
    pages = list(index.iter())
    return {
        "count": index.count(),
        "pages": pages,
        "heads": index.heads(),
        "children": {page["page_id"]: index.children(page["page_id"])
                     for page in pages},
    }


def derived_tables(db_path: Path) -> dict:
    """只比三张页集派生表；meta 是 rebuild 专属审计面，不参与跨写径读数。"""
    conn = sqlite3.connect(str(db_path))
    try:
        return {
            "pages": conn.execute("SELECT * FROM pages ORDER BY page_id").fetchall(),
            "edges": conn.execute(
                "SELECT * FROM edges ORDER BY child, parent"
            ).fetchall(),
            "refs": conn.execute("SELECT * FROM refs ORDER BY page_id, ref").fetchall(),
        }
    finally:
        conn.close()


def expected_summary(pages: list[dict]) -> dict:
    return {
        "pages": len(pages),
        "edges": sum(len(page["parents"]) for page in pages),
        "refs": sum(len(page["refs"]) for page in pages),
    }


def inject_cycle(pages: list[dict], cycle_kind: str) -> list[dict]:
    """在节点 1 上注环；节点 1 是 0→1→2→3 链中的中间点。"""
    bad = copy.deepcopy(pages)
    target = bad[1]
    if cycle_kind == "self":
        target["parents"] = [target["page_id"]]
    elif cycle_kind == "two_page":
        target["parents"] = [bad[2]["page_id"]]
    elif cycle_kind == "ancestor":
        target["parents"] = [bad[3]["page_id"]]
    else:  # pragma: no cover - 调用方只传闭集三型
        raise AssertionError(f"未知环型：{cycle_kind}")
    return bad


class PageLedgerGraphProperties(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="a40-graph-properties-")
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)

    def assert_index_matches(self, index: PageIndex, pages: list[dict]) -> None:
        self.assertEqual(api_snapshot(index), expected_api(pages))

    def test_generated_legal_dags_are_accepted_by_batch_and_rebuild(self) -> None:
        for seed in SEEDS:
            with self.subTest(seed=seed):
                pages = generate_dag(seed)
                self.assertEqual(dag.validate(pages), [])
                root = self.base / f"accept-{seed}"
                store = _MemoryStore(root, pages)

                with open_index(root / "batch.sqlite") as index:
                    index.upsert_many(items_for(shuffled(pages, seed), store))
                    self.assert_index_matches(index, pages)

                with open_index(root / "rebuild.sqlite") as index:
                    self.assertEqual(index.rebuild(store), expected_summary(pages))
                    self.assert_index_matches(index, pages)

    def test_generated_legal_dags_are_accepted_by_single_upsert(self) -> None:
        for seed in SEEDS:
            with self.subTest(seed=seed):
                pages = generate_dag(seed)
                self.assertEqual(dag.validate(pages), [])
                root = self.base / f"single-{seed}"
                store = _MemoryStore(root, pages)

                with open_index(root / "single.sqlite") as index:
                    for page in pages:  # 生成顺序即拓扑序：父先于子
                        index.upsert(page, str(store.path_for(page["page_id"])))
                    self.assert_index_matches(index, pages)

    def test_batch_single_and_rebuild_readings_match(self) -> None:
        for seed in SEEDS:
            with self.subTest(seed=seed):
                pages = generate_dag(seed)
                root = self.base / f"paths-{seed}"
                store = _MemoryStore(root, pages)
                db_paths = {
                    "batch": root / "batch.sqlite",
                    "single": root / "single.sqlite",
                    "rebuild": root / "rebuild.sqlite",
                }

                with contextlib.ExitStack() as stack:
                    indexes = {
                        name: stack.enter_context(open_index(path))
                        for name, path in db_paths.items()
                    }
                    indexes["batch"].upsert_many(
                        items_for(shuffled(pages, seed), store)
                    )
                    for page in pages:
                        indexes["single"].upsert(
                            page, str(store.path_for(page["page_id"]))
                        )
                    self.assertEqual(
                        indexes["rebuild"].rebuild(store), expected_summary(pages)
                    )

                    expected = expected_api(pages)
                    for name, index in indexes.items():
                        self.assertEqual(api_snapshot(index), expected, name)

                    tables = {name: derived_tables(path)
                              for name, path in db_paths.items()}
                    self.assertEqual(tables["batch"], tables["single"])
                    self.assertEqual(tables["batch"], tables["rebuild"])

    def assert_cycle_rejected_without_writes(self, cycle_kind: str) -> None:
        for seed in SEEDS:
            with self.subTest(seed=seed, cycle=cycle_kind):
                pages = generate_dag(seed)
                root = self.base / f"cycle-{cycle_kind}-{seed}"
                store = _MemoryStore(root, pages)
                db_path = root / "index.sqlite"
                bad_pages = inject_cycle(pages, cycle_kind)
                bad = bad_pages[1]
                new_good = make_page(seed, 999, [pages[-1]["page_id"]])

                with open_index(db_path) as index:
                    index.upsert_many(items_for(shuffled(pages, seed), store))
                    before_api = api_snapshot(index)
                    before_tables = derived_tables(db_path)
                    self.assertEqual(before_api, expected_api(pages))

                    with self.assertRaisesRegex(PageLedgerError, "环："):
                        index.upsert(bad, str(store.path_for(bad["page_id"])))
                    self.assertEqual(api_snapshot(index), before_api)
                    self.assertEqual(derived_tables(db_path), before_tables)

                    # 好页排在坏页前，证明批量拒绝不是“写一半后回滚”。
                    batch = [
                        (new_good, str(store.path_for(new_good["page_id"])), None),
                        (bad, str(store.path_for(bad["page_id"])), None),
                    ]
                    with self.assertRaisesRegex(PageLedgerError, "环："):
                        index.upsert_many(batch)
                    self.assertEqual(api_snapshot(index), before_api)
                    self.assertEqual(derived_tables(db_path), before_tables)

                    # rebuild 的坏页集也夹一张新好页，证明清库前已完成全图校验。
                    rebuild_store = _MemoryStore(root, bad_pages + [new_good])
                    with self.assertRaisesRegex(PageLedgerError, "环："):
                        index.rebuild(rebuild_store)
                    self.assertEqual(api_snapshot(index), before_api)
                    self.assertEqual(derived_tables(db_path), before_tables)
                    self.assertIsNone(index.get(new_good["page_id"]))

    def test_self_cycle_rejected_without_writes(self) -> None:
        self.assert_cycle_rejected_without_writes("self")

    def test_two_page_cycle_rejected_without_writes(self) -> None:
        self.assert_cycle_rejected_without_writes("two_page")

    def test_ancestor_cycle_rejected_without_writes(self) -> None:
        self.assert_cycle_rejected_without_writes("ancestor")


if __name__ == "__main__":
    unittest.main()

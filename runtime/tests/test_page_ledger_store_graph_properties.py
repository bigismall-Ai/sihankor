#!/usr/bin/env python3
"""PageStore 确定性图性质回归（test_page_ledger_store_graph_properties）——A44。

只考页文件存储，不考索引、写径编排、并发或崩溃恢复：
  - 固定种子生成多组合法 DAG（链、分叉、多父混合），逐页写后读回；
  - 页文件字节必须恰为 canonical_json(page).encode("utf-8")，且 page_id 可按页体重算；
  - 篡改 page_id、父引用或页体字节时，写面／读面必须 fail-closed；
  - 合法页幂等重写后，文件集合、逐文件字节与 iter_pages 读数保持一致。

唯一随机源是 random.Random(seed)；测试件自身只使用标准库与仓内生产模块，不引入
密码学随机或第三方库。所有页根与临时目录均由 TMPDIR 下的 TemporaryDirectory 隔离。

跑法（串行单文件；调用方须先隔离 SIH_LEDGER_DB／SIH_LEDGER_HOME／HOME／TMPDIR）：
  env PYTHONPATH=.:../py python3 -m unittest discover -s tests \
      -p 'test_page_ledger_store_graph_properties.py' -v
"""
from __future__ import annotations

import copy
import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

from page_ledger import dag  # noqa: E402
from page_ledger.canon import canonical_json  # noqa: E402
from page_ledger.errors import PageLedgerError  # noqa: E402
from page_ledger.page import build_page, compute_page_id  # noqa: E402
from page_ledger.policy import load_policy  # noqa: E402
from page_ledger.store import PageStore  # noqa: E402

POLICY = load_policy()
SEEDS = (0, 1, 2, 3, 5, 8, 13, 21, 34, 55, 89, 144)
TS = "2026-12-06T00:00:00Z"


def page_body(page: dict) -> dict:
    return {key: value for key, value in page.items() if key != "page_id"}


def make_genesis(seed: int) -> dict:
    archive_root = "ar:" + f"{seed:064x}"
    return build_page(
        policy=POLICY,
        kind="genesis",
        entity_key=archive_root,
        semantic_key={"archive_root": archive_root},
        decision={"archive_root": archive_root, "archive_page_count": 0},
        public={
            "archive_root": archive_root,
            "archive_page_count": 0,
            "ledger_version": "page-v1",
            "created_at": TS,
        },
        commitment=None,
        content_ref=None,
        refs=(f"archive:{archive_root}",),
        parents=(),
        by="moc",
        via="test_page_ledger_store_graph_properties.py",
        ts=TS,
        batch_id="batch:control",
    )


def make_gate(seed: int, node: int, parents: list[str]) -> dict:
    commit = f"{seed:04x}{node:04x}"
    gates_sha = f"gates-{seed:04x}{node:04x}"
    return build_page(
        policy=POLICY,
        kind="gate_run",
        entity_key=f"commit:{commit}",
        semantic_key={"commit": commit, "gates_sha": gates_sha},
        decision={"dirty": False, "gates": ["unit:ok"]},
        public={
            "commit": commit,
            "dirty": False,
            "gates": ["unit:ok"],
            "gates_sha": gates_sha,
        },
        commitment=None,
        content_ref=None,
        refs=(f"commit:{commit}", f"gates_sha:{gates_sha}"),
        parents=tuple(parents),
        by="gate",
        via="test_page_ledger_store_graph_properties.py",
        ts=TS,
        batch_id=f"batch:store-graph-{seed}",
    )


def generate_dag(seed: int) -> list[dict]:
    """生成一张合法 DAG：前四点强制成链，后续点随机选 1..3 个更早父点。"""
    rng = random.Random(seed)
    node_count = 5 + seed % 8
    pages = [make_genesis(seed)]
    for node in range(1, node_count):
        if node <= 3:
            parent_nodes = [node - 1]
        else:
            parent_count = rng.randint(1, min(3, node))
            parent_nodes = sorted(rng.sample(range(node), parent_count))
        parents = [pages[parent]["page_id"] for parent in parent_nodes]
        pages.append(make_gate(seed, node, parents))
    return pages


def different_page_id(page: dict, pages: list[dict]) -> str:
    """返回一个格式合法、与页集内所有 ID 都不同的确定性替代 ID。"""
    used = {item["page_id"] for item in pages}
    value = int(page["page_id"][3:], 16)
    for bit in range(64):
        candidate = f"pg:{value ^ (1 << bit):064x}"
        if candidate not in used:
            return candidate
    raise AssertionError("无法生成不同的合法 page_id")


def changed_parent_page(pages: list[dict]) -> dict:
    """返回一张父引用已变、但 page_id 仍保持原值的页。"""
    target = pages[-1]
    current = set(target["parents"])
    replacements = [
        page["page_id"] for page in pages[:-1] if page["page_id"] not in current
    ]
    if not replacements:
        raise AssertionError("测试图没有可替换的父引用")
    tampered = copy.deepcopy(target)
    tampered["parents"] = [replacements[0]]
    return tampered


class PageStoreGraphProperties(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="a44-store-graph-")
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)

    def store_for(self, seed: int) -> PageStore:
        return PageStore(self.base / f"seed-{seed}", policy=POLICY)

    def write_graph(self, store: PageStore, pages: list[dict], seed: int) -> None:
        """打乱候选后按拓扑序落盘：父页必须先于子页在位。"""
        pending = list(pages)
        random.Random(seed ^ 0xA44).shuffle(pending)
        written: set[str] = set()
        while pending:
            for index, page in enumerate(pending):
                if all(parent in written for parent in page["parents"]):
                    store.write(page)
                    written.add(page["page_id"])
                    pending.pop(index)
                    break
            else:
                raise AssertionError("测试图不是可按父先子后写入的 DAG")

    def write_cycle_scan_graph(self, store: PageStore,
                               edges: dict[str, list[str]]) -> None:
        """写真环夹具；自寻址哈希由调用方在扫描时替换，仍走真实文件与 canonical 校验。"""
        pages_dir = store.root / "pages"
        pages_dir.mkdir(parents=True)
        for page_id, parents in edges.items():
            page = {"page_id": page_id, "entity_key": page_id[3:],
                    "parents": parents}
            path = pages_dir / f"pg-{page_id[3:]}.json"
            path.write_bytes(canonical_json(page).encode("utf-8"))

    def page_file_bytes(self, store: PageStore) -> dict[str, bytes]:
        """页目录直接子项的名称与字节快照，用于证明坏环拒绝零写。"""
        return {
            path.name: path.read_bytes()
            for path in (store.root / "pages").iterdir()
        }

    def assert_write_accepts_cycle_fixture(self, store: PageStore, candidate: dict, *,
                                           forced_page_id: str | None = None) -> None:
        """R16：写只验直接父；既有坏图由 iter 面统一拒绝。"""
        before = self.page_file_bytes(store)
        if forced_page_id is None:
            path = store.write(candidate)
        else:
            # 真环无法由自寻址 SHA 直接生成；只替换待写页的 ID 求值，
            # 字段闭集、canonical、直接父存在与路径防御仍走生产代码。
            with mock.patch("page_ledger.page.compute_page_id",
                            return_value=forced_page_id):
                path = store.write(candidate)
        self.assertEqual(path, store.path_for(candidate["page_id"]))
        self.assertTrue(store.has(candidate["page_id"]))
        after = self.page_file_bytes(store)
        for name, raw in before.items():
            self.assertEqual(after[name], raw)
        self.assertEqual(set(after) - set(before), {path.name})
        self.assert_iter_rejects_cycle(
            store, forced_body=candidate, forced_page_id=forced_page_id)

    def assert_iter_rejects_cycle(self, store: PageStore, *,
                                  forced_body: dict | None = None,
                                  forced_page_id: str | None = None) -> None:
        # 真环无法由自寻址 SHA 构造；最小环夹具以 entity_key 代算 ID，强制 ID 的
        # 真实候选页按页体精确映射，其余真实页仍走原哈希。文件读取、canonical、
        # 文件名与 page_id 对齐、路径防御及整图扫描仍走生产代码。
        forced_canon = (canonical_json(page_body(forced_body))
                        if forced_body is not None and forced_page_id is not None
                        else None)

        def fixture_or_real_id(body: dict) -> str:
            if forced_canon is not None and canonical_json(body) == forced_canon:
                return forced_page_id
            entity_key = body.get("entity_key")
            if (isinstance(entity_key, str) and len(entity_key) == 64
                    and all(char in "0123456789abcdef" for char in entity_key)):
                return "pg:" + entity_key
            return compute_page_id(body)

        with mock.patch("page_ledger.store.compute_page_id",
                        side_effect=fixture_or_real_id):
            with self.assertRaisesRegex(PageLedgerError, "父页环"):
                next(store.iter_pages())  # 首页交付前就必须失败关闭。

    def assert_roundtrip(self, store: PageStore, pages: list[dict]) -> None:
        for page in pages:
            path = store.path_for(page["page_id"])
            raw = path.read_bytes()
            self.assertEqual(raw, canonical_json(page).encode("utf-8"))
            self.assertFalse(raw.endswith(b"\n"))
            self.assertEqual(compute_page_id(page_body(page)), page["page_id"])
            self.assertEqual(store.read(page["page_id"]), page)
        read_back = list(store.iter_pages())
        self.assertEqual(read_back, sorted(pages, key=lambda item: item["page_id"]))
        self.assertEqual(dag.validate(read_back), [])

    def test_generated_legal_dags_roundtrip_canonical_bytes_and_page_ids(self) -> None:
        for seed in SEEDS:
            with self.subTest(seed=seed):
                pages = generate_dag(seed)
                self.assertEqual(dag.validate(pages), [])
                store = self.store_for(seed)
                self.write_graph(store, pages, seed)
                self.assert_roundtrip(store, pages)

    def test_tampered_page_id_is_rejected_on_write(self) -> None:
        for seed in SEEDS:
            with self.subTest(seed=seed):
                pages = generate_dag(seed)
                store = self.store_for(seed)
                self.write_graph(store, pages, seed)
                target = pages[-1]
                tampered = copy.deepcopy(target)
                tampered["page_id"] = different_page_id(target, pages)
                original_path = store.path_for(target["page_id"])
                before = original_path.read_bytes()

                with self.assertRaisesRegex(PageLedgerError, "page_id"):
                    store.write(tampered)

                self.assertFalse(store.has(tampered["page_id"]))
                self.assertEqual(original_path.read_bytes(), before)

    def test_tampered_page_id_is_rejected_on_read(self) -> None:
        for seed in SEEDS:
            with self.subTest(seed=seed):
                pages = generate_dag(seed)
                store = self.store_for(seed)
                self.write_graph(store, pages, seed)
                target = pages[-1]
                tampered = copy.deepcopy(target)
                tampered["page_id"] = different_page_id(target, pages)
                tampered_path = store.path_for(tampered["page_id"])
                tampered_path.write_bytes(canonical_json(tampered).encode("utf-8"))

                with self.assertRaisesRegex(PageLedgerError, "page_id"):
                    store.read(tampered["page_id"])
                with self.assertRaisesRegex(PageLedgerError, "page_id"):
                    list(store.iter_pages())

    def test_tampered_parent_reference_is_rejected_on_write(self) -> None:
        for seed in SEEDS:
            with self.subTest(seed=seed):
                pages = generate_dag(seed)
                store = self.store_for(seed)
                self.write_graph(store, pages, seed)
                tampered = changed_parent_page(pages)
                original_path = store.path_for(tampered["page_id"])
                before = original_path.read_bytes()

                with self.assertRaisesRegex(PageLedgerError, "page_id"):
                    store.write(tampered)

                self.assertEqual(original_path.read_bytes(), before)

    def test_tampered_parent_reference_is_rejected_on_read(self) -> None:
        for seed in SEEDS:
            with self.subTest(seed=seed):
                pages = generate_dag(seed)
                store = self.store_for(seed)
                self.write_graph(store, pages, seed)
                tampered = changed_parent_page(pages)
                path = store.path_for(tampered["page_id"])
                path.write_bytes(canonical_json(tampered).encode("utf-8"))

                with self.assertRaisesRegex(PageLedgerError, "page_id"):
                    store.read(tampered["page_id"])
                with self.assertRaisesRegex(PageLedgerError, "page_id"):
                    list(store.iter_pages())

    def test_tampered_page_body_is_rejected_on_write(self) -> None:
        for seed in SEEDS:
            with self.subTest(seed=seed):
                pages = generate_dag(seed)
                store = self.store_for(seed)
                self.write_graph(store, pages, seed)
                tampered = copy.deepcopy(pages[-1])
                tampered["public"]["gates"] = ["unit:no"]
                path = store.path_for(tampered["page_id"])
                before = path.read_bytes()

                with self.assertRaises(PageLedgerError):
                    store.write(tampered)

                self.assertEqual(path.read_bytes(), before)

    def test_tampered_page_body_bytes_are_rejected_on_read(self) -> None:
        for seed in SEEDS:
            with self.subTest(seed=seed):
                pages = generate_dag(seed)
                store = self.store_for(seed)
                self.write_graph(store, pages, seed)
                target = pages[-1]
                path = store.path_for(target["page_id"])
                raw = path.read_bytes()
                tampered = raw.replace(b'"origin":"live"', b'"origin":"livo"')
                self.assertNotEqual(tampered, raw)
                path.write_bytes(tampered)

                with self.assertRaisesRegex(PageLedgerError, "page_id"):
                    store.read(target["page_id"])
                with self.assertRaisesRegex(PageLedgerError, "page_id"):
                    list(store.iter_pages())

    def test_idempotent_rewrite_keeps_bytes_and_readings(self) -> None:
        for seed in SEEDS:
            with self.subTest(seed=seed):
                pages = generate_dag(seed)
                store = self.store_for(seed)
                self.write_graph(store, pages, seed)
                pages_dir = store.root / "pages"
                before_files = {
                    path.name: path.read_bytes() for path in pages_dir.iterdir()
                }
                before_pages = list(store.iter_pages())

                for page in reversed(pages):
                    self.assertEqual(
                        store.write(copy.deepcopy(page)),
                        store.path_for(page["page_id"]),
                    )

                after_files = {
                    path.name: path.read_bytes() for path in pages_dir.iterdir()
                }
                self.assertEqual(after_files, before_files)
                self.assertEqual(list(store.iter_pages()), before_pages)
                self.assertEqual(len(before_pages), len(pages))
                self.assertTrue(all(store.has(page["page_id"]) for page in pages))

    def test_idempotent_rewrite_accepts_legal_graph_without_changing_files(self) -> None:
        seed = 205
        pages = generate_dag(seed)
        store = self.store_for(seed)
        self.write_graph(store, pages, seed)
        target = pages[-1]
        pages_dir = store.root / "pages"
        before_files = self.page_file_bytes(store)
        before_mtimes = {
            path.name: path.stat().st_mtime_ns for path in pages_dir.iterdir()
        }
        before_pages = list(store.iter_pages())

        self.assertEqual(
            store.write(copy.deepcopy(target)),
            store.path_for(target["page_id"]),
        )

        self.assertEqual(self.page_file_bytes(store), before_files)
        self.assertEqual(
            {path.name: path.stat().st_mtime_ns for path in pages_dir.iterdir()},
            before_mtimes,
        )
        self.assertEqual(list(store.iter_pages()), before_pages)

    def test_idempotent_rewrite_accepts_existing_cycle_without_changing_files(self) -> None:
        seed = 206
        store = self.store_for(seed)
        root_id = "pg:" + "a" * 64
        candidate = make_gate(seed, 1, [root_id])
        candidate["page_id"] = root_id
        path = store.path_for(root_id)
        path.parent.mkdir(parents=True)
        path.write_bytes(canonical_json(candidate).encode("utf-8"))
        before = self.page_file_bytes(store)

        # R16：同字节幂等只验直接父；既有自环不在写面重扫，交给 iter 面拒绝。
        with mock.patch("page_ledger.page.compute_page_id", return_value=root_id):
            self.assertEqual(store.write(candidate), path)

        self.assertEqual(self.page_file_bytes(store), before)
        self.assert_iter_rejects_cycle(
            store, forced_body=candidate, forced_page_id=root_id)

    def test_idempotent_rewrite_rejects_missing_parent_without_changing_files(self) -> None:
        seed = 207
        pages = generate_dag(seed)
        store = self.store_for(seed)
        self.write_graph(store, pages, seed)
        parent, child = pages[0], pages[1]
        self.assertEqual(child["parents"], [parent["page_id"]])
        store.path_for(parent["page_id"]).unlink()
        before = self.page_file_bytes(store)

        with self.assertRaisesRegex(PageLedgerError, "父页不存在"):
            store.write(copy.deepcopy(child))

        self.assertEqual(self.page_file_bytes(store), before)

    def test_write_rejects_missing_parent(self) -> None:
        pages = generate_dag(7)
        store = self.store_for(7)
        child = pages[1]

        with self.assertRaisesRegex(PageLedgerError, "父页不存在"):
            store.write(child)

        self.assertFalse(store.has(child["page_id"]))
        self.assertEqual(list(store.iter_pages()), [])

    def test_read_and_iter_reject_dangling_parent(self) -> None:
        pages = generate_dag(8)
        store = self.store_for(8)
        self.write_graph(store, pages, 8)
        parent = pages[0]
        child = pages[1]
        store.path_for(parent["page_id"]).unlink()

        with self.assertRaisesRegex(PageLedgerError, "父页不存在"):
            store.read(child["page_id"])
        with self.assertRaisesRegex(PageLedgerError, "父页不存在"):
            next(store.iter_pages())  # 整图未过校验前不得交付第一页
        with self.assertRaisesRegex(PageLedgerError, "父页不存在"):
            list(store.iter_pages())

    def test_read_accepts_missing_grandparent_when_direct_parent_exists(self) -> None:
        pages = generate_dag(8)
        store = self.store_for(8)
        self.write_graph(store, pages, 8)
        grandparent, parent, child = pages[0], pages[1], pages[2]
        self.assertEqual(parent["parents"], [grandparent["page_id"]])
        self.assertEqual(child["parents"], [parent["page_id"]])
        store.path_for(grandparent["page_id"]).unlink()

        # R16：read 只验直接父；缺祖父由整图 iter 面发现。
        self.assertEqual(store.read(child["page_id"]), child)
        with self.assertRaisesRegex(PageLedgerError, "父页不存在"):
            next(store.iter_pages())

    def test_iter_rejects_ancestor_cycle_while_read_checks_only_direct_parent(self) -> None:
        store = self.store_for(101)
        pages_dir = store.root / "pages"
        pages_dir.mkdir(parents=True)
        root_id = "pg:" + "a" * 64
        ancestor_id = "pg:" + "b" * 64
        root = {"page_id": root_id, "entity_key": "a" * 64,
                "parents": [ancestor_id]}
        ancestor = {"page_id": ancestor_id, "entity_key": "b" * 64,
                    "parents": [root_id]}
        for page in (root, ancestor):
            path = pages_dir / f"pg-{page['page_id'][3:]}.json"
            path.write_bytes(canonical_json(page).encode("utf-8"))

        # R16：真环无法由自寻址 SHA 构造；read 只验直接父，环检出归 iter 面。
        with mock.patch("page_ledger.store.compute_page_id",
                        side_effect=lambda body: "pg:" + body["entity_key"]):
            self.assertEqual(store.read(root_id), root)
            with self.assertRaisesRegex(PageLedgerError, "父页环"):
                next(store.iter_pages())

    def test_read_accepts_legal_chain_fork_and_multi_parent(self) -> None:
        seed = 77
        genesis = make_genesis(seed)
        left = make_gate(seed, 1, [genesis["page_id"]])
        right = make_gate(seed, 2, [genesis["page_id"]])
        join = make_gate(seed, 3, [left["page_id"], right["page_id"]])
        tip = make_gate(seed, 4, [join["page_id"]])
        pages = [genesis, left, right, join, tip]
        self.assertEqual(dag.validate(pages), [])
        store = self.store_for(seed)

        for page in pages:
            store.write(page)
        for page in pages:
            self.assertEqual(store.read(page["page_id"]), page)

    def test_legal_genesis_without_parents_roundtrips(self) -> None:
        page = make_genesis(99)
        store = self.store_for(99)

        store.write(page)

        self.assertEqual(store.read(page["page_id"]), page)
        self.assertEqual(list(store.iter_pages()), [page])

    def test_legal_dag_writes_and_reads_in_parent_order(self) -> None:
        pages = generate_dag(34)
        store = self.store_for(34)

        for page in pages:
            self.assertTrue(all(store.has(parent) for parent in page["parents"]))
            store.write(page)

        for page in pages:
            self.assertEqual(store.read(page["page_id"]), page)
        read_back = list(store.iter_pages())
        self.assertEqual(read_back, sorted(pages, key=lambda item: item["page_id"]))
        self.assertEqual(dag.validate(read_back), [])

    def test_write_accepts_child_of_existing_self_cycle(self) -> None:
        seed = 201
        root_id = "pg:" + "a" * 64
        store = self.store_for(seed)
        self.write_cycle_scan_graph(store, {root_id: [root_id]})
        child = make_gate(seed, 1, [root_id])

        self.assert_write_accepts_cycle_fixture(store, child)

    def test_write_accepts_candidate_completing_two_page_cycle(self) -> None:
        seed = 202
        left_id = "pg:" + "a" * 64
        right_id = "pg:" + "b" * 64
        store = self.store_for(seed)
        self.write_cycle_scan_graph(store, {left_id: [right_id]})
        candidate = make_gate(seed, 1, [left_id])
        candidate["page_id"] = right_id

        self.assert_write_accepts_cycle_fixture(store, candidate, forced_page_id=right_id)

    def test_write_accepts_candidate_completing_ancestor_cycle(self) -> None:
        seed = 203
        root_id = "pg:" + "a" * 64
        middle_id = "pg:" + "b" * 64
        tip_id = "pg:" + "c" * 64
        store = self.store_for(seed)
        self.write_cycle_scan_graph(store, {
            middle_id: [tip_id],
            tip_id: [root_id],
        })
        candidate = make_gate(seed, 1, [middle_id])
        candidate["page_id"] = root_id

        self.assert_write_accepts_cycle_fixture(store, candidate, forced_page_id=root_id)

    def test_write_accepts_legal_dag_and_keeps_idempotency(self) -> None:
        seed = 204
        pages = generate_dag(seed)
        store = self.store_for(seed)
        self.write_graph(store, pages, seed)
        before = self.page_file_bytes(store)

        for page in reversed(pages):
            self.assertEqual(
                store.write(copy.deepcopy(page)),
                store.path_for(page["page_id"]),
            )

        self.assertEqual(self.page_file_bytes(store), before)
        read_back = list(store.iter_pages())
        self.assertEqual(read_back, sorted(pages, key=lambda item: item["page_id"]))
        self.assertEqual(dag.validate(read_back), [])

    def test_iter_rejects_self_cycle_before_yield(self) -> None:
        page_id = "pg:" + "a" * 64
        store = self.store_for(55)
        self.write_cycle_scan_graph(store, {page_id: [page_id]})

        self.assert_iter_rejects_cycle(store)

    def test_iter_rejects_two_page_cycle_before_yield(self) -> None:
        left_id = "pg:" + "a" * 64
        right_id = "pg:" + "b" * 64
        store = self.store_for(55)
        self.write_cycle_scan_graph(
            store, {left_id: [right_id], right_id: [left_id]}
        )

        self.assert_iter_rejects_cycle(store)

    def test_iter_rejects_ancestor_cycle_before_yield(self) -> None:
        root_id = "pg:" + "d" * 64
        left_id = "pg:" + "a" * 64
        middle_id = "pg:" + "b" * 64
        right_id = "pg:" + "c" * 64
        store = self.store_for(55)
        self.write_cycle_scan_graph(store, {
            root_id: [left_id],
            left_id: [middle_id],
            middle_id: [right_id],
            right_id: [left_id],
        })

        self.assert_iter_rejects_cycle(store)

    def test_iter_accepts_legal_dag(self) -> None:
        pages = generate_dag(55)
        store = self.store_for(55)
        self.write_graph(store, pages, 55)

        read_back = list(store.iter_pages())

        self.assertEqual(read_back, sorted(pages, key=lambda item: item["page_id"]))
        self.assertEqual(dag.validate(read_back), [])

    def write_legal_chain(self, store: PageStore, node_count: int = 5000) -> list[dict]:
        """写一条真实合法线性链；父先子后，逐页走生产写径。"""
        pages = [make_genesis(906)]
        for node in range(1, node_count):
            pages.append(make_gate(906, node, [pages[-1]["page_id"]]))
        for page in pages:
            store.write(page)
        return pages

    def test_5000_page_linear_chain_is_writable(self) -> None:
        store = self.store_for(906)

        pages = self.write_legal_chain(store, 5000)

        self.assertEqual(len(pages), 5000)
        self.assertEqual(len(list((store.root / "pages").iterdir())), 5000)
        self.assertTrue(all(store.has(page["page_id"]) for page in pages))

    def test_5000_page_linear_chain_is_readable(self) -> None:
        store = self.store_for(906)
        pages = self.write_legal_chain(store, 5000)

        for page in pages:
            self.assertEqual(store.read(page["page_id"]), page)

    def test_5000_page_linear_chain_is_iterable(self) -> None:
        store = self.store_for(906)
        pages = self.write_legal_chain(store, 5000)

        read_back = list(store.iter_pages())

        self.assertEqual(read_back, sorted(pages, key=lambda item: item["page_id"]))
        self.assertEqual(dag.validate(read_back), [])


if __name__ == "__main__":
    unittest.main()

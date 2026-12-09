"""活页账 v1 存储／索引考题面（test_page_ledger_store）——B 席验收口径。

覆盖（spec-page-ledger-v1.md §5／§13 的 B 行）：
  一、存储原子写：页文件 canonical 字节无尾换行、无临时残留、坏页不落盘；
  二、同页幂等：同字节重复写返回同路径不再落盘；异字节已存在＝拒且不被覆盖；
  三、读面失败关闭：坏 JSON、尾换行（非 canonical）、文件名与页内 ID 不符、缺页、
      坏 page_id 形——一律 PageLedgerError；iter_pages 逐文件验 canonical＋page_id；
  四、索引对表：rebuild 后 pages／edges／refs 与页集合逐行相等；get／iter 过滤；
  五、heads／children：头＝未被任何 parents 引用者；重插换父则旧边清掉；
  六、CLI：reindex 扫页重建并对 SQLite 表；verify-pages 绿 0／红 1／用法 2，
      删父页与坏页使 verify 红，页目录异物红。

全部测试用临时根（tempfile.TemporaryDirectory），不写 ~/.sih、不碰生产 ledger.sqlite。
政策件用仓内真件（load_policy），页体由 build_page 组装；不依赖 A2 测试 fixture。

授权链：用户裁定 2026-12-02「台账需要优化，并行推进是常态」（活页账 v1）
→ experiments/rigs/spec-page-ledger-v1.md §5／§13（B 席）→ 本件。
"""
from __future__ import annotations

import contextlib
import io
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


from page_ledger import cli  # noqa: E402
from page_ledger.canon import canonical_json  # noqa: E402
from page_ledger.errors import PageLedgerError  # noqa: E402
from page_ledger.index import PageIndex  # noqa: E402
from page_ledger.page import build_page, compute_page_id  # noqa: E402
from page_ledger.policy import load_policy  # noqa: E402
from page_ledger.store import PageStore  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))

POLICY = load_policy()
TS = "2026-12-03T00:00:00Z"
AR = "ar:" + "a" * 64
MISSING_PARENT = "pg:" + "f" * 64
ZERO_ID = "pg:" + "0" * 64


# ── 页体组装（真政策件；build_page 全量校验过） ─────────────────────────────
def genesis_page() -> dict:
    return build_page(
        policy=POLICY,
        kind="genesis",
        entity_key=AR,
        semantic_key={"archive_root": AR},
        decision={"archive_root": AR, "archive_page_count": 0},
        public={"archive_root": AR, "archive_page_count": 0,
                "ledger_version": "page-v1", "created_at": TS},
        commitment=None,
        content_ref=None,
        refs=(f"archive:{AR}",),
        parents=(),
        by="moc",
        via="migrate.py",
        ts=TS,
        batch_id="batch:control",
    )


def gate_page(commit: str, parents) -> dict:
    return build_page(
        policy=POLICY,
        kind="gate_run",
        entity_key=f"commit:{commit}",
        semantic_key={"commit": commit, "gates_sha": f"gates-{commit}"},
        decision={"dirty": False, "gates": ["unit:ok"]},
        public={"commit": commit, "dirty": False, "gates": ["unit:ok"],
                "gates_sha": f"gates-{commit}"},
        commitment=None,
        content_ref=None,
        refs=(f"gates_sha:gates-{commit}",),
        parents=tuple(parents),
        by="gate",
        via="gates.py",
        ts=TS,
        batch_id="batch:b1",
    )


def page_file_name(page: dict) -> str:
    return f"pg-{page['page_id'][3:]}.json"


# ── CLI 跑测小件 ──────────────────────────────────────────────────────────
class _CliCase(unittest.TestCase):
    def run_cli(self, argv) -> tuple[int, dict]:
        """跑 cli.main(argv)，捕获 stdout/stderr，返回（退出码, 末行 JSON）。"""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(argv)
        lines = [line for line in out.getvalue().splitlines() if line.strip()]
        self.assertTrue(lines, f"stdout 无 JSON 行；stderr={err.getvalue()!r}")
        return code, json.loads(lines[-1])


# ── 一／二：写面（原子、幂等、异字节拒、坏页拒） ────────────────────────────
class TestPageStoreWrite(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = PageStore(self.root, policy=POLICY)

    def tearDown(self):
        self.tmp.cleanup()

    def test_atomic_write_canonical_bytes_no_trailing_newline_no_temp(self):
        page = genesis_page()
        path = self.store.write(page)
        self.assertEqual(path, self.root / "pages" / page_file_name(page))
        raw = path.read_bytes()
        self.assertEqual(raw, canonical_json(page).encode("utf-8"))
        self.assertFalse(raw.endswith(b"\n"))
        entries = sorted(item.name for item in (self.root / "pages").iterdir())
        self.assertEqual(entries, [page_file_name(page)], f"临时残留：{entries}")

    def test_same_page_write_is_idempotent(self):
        page = genesis_page()
        first = self.store.write(page)
        second = self.store.write(dict(page))
        self.assertEqual(first, second)
        entries = sorted(item.name for item in (self.root / "pages").iterdir())
        self.assertEqual(entries, [page_file_name(page)])
        self.assertEqual(first.read_bytes(), canonical_json(page).encode("utf-8"))
        self.assertTrue(self.store.has(page["page_id"]))

    def test_conflicting_bytes_rejected_and_never_overwritten(self):
        page = genesis_page()
        path = self.store.write(page)
        spoof = b'{"spoof":1}'
        path.write_bytes(spoof)
        with self.assertRaises(PageLedgerError):
            self.store.write(page)
        self.assertEqual(path.read_bytes(), spoof, "异字节已存在页被覆盖了")
        entries = [item.name for item in (self.root / "pages").iterdir()]
        self.assertEqual(sorted(entries), [page_file_name(page)], f"临时残留：{entries}")

    def test_invalid_page_rejected_before_touching_disk(self):
        page = genesis_page()
        broken_id = dict(page)
        broken_id["page_id"] = ZERO_ID  # 格式合法但重算不符
        with self.assertRaises(PageLedgerError):
            self.store.write(broken_id)
        broken_by = dict(page)
        broken_by["by"] = "intruder"  # 不在 by_names
        with self.assertRaises(PageLedgerError):
            self.store.write(broken_by)
        broken_public = dict(page)
        broken_public["public"] = {"archive_root": AR}  # public 闭集缺字段
        with self.assertRaises(PageLedgerError):
            self.store.write(broken_public)
        self.assertFalse((self.root / "pages").exists(), "坏页校验失败后仍落了盘")

    def test_replace_failure_leaves_no_temp_and_original_intact(self):
        page = genesis_page()
        original = self.store.write(page)
        other = gate_page("aaa", (page["page_id"],))
        with mock.patch("page_ledger.store.os.replace", side_effect=OSError("boom")):
            with self.assertRaises(OSError):
                self.store.write(other)
        entries = sorted(item.name for item in (self.root / "pages").iterdir())
        self.assertEqual(entries, [page_file_name(page)], f"失败残留：{entries}")
        self.assertEqual(original.read_bytes(), canonical_json(page).encode("utf-8"))

    def test_read_roundtrip_equals_written_page(self):
        page = genesis_page()
        self.store.write(page)
        self.assertEqual(self.store.read(page["page_id"]), page)

    def test_default_policy_is_loaded_from_repo(self):
        # 不给 policy＝首次写前装载仓内政策件；真件页应能落盘。
        PageStore(self.root).write(genesis_page())
        self.assertTrue(self.store.has(genesis_page()["page_id"]))


# ── 三：读面失败关闭 ─────────────────────────────────────────────────────
class TestPageStoreReadFailClosed(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = PageStore(self.root, policy=POLICY)
        self.page = genesis_page()
        self.path = self.store.write(self.page)

    def tearDown(self):
        self.tmp.cleanup()

    def test_bad_json_rejected_on_read_and_iter(self):
        self.path.write_bytes(b"{not-json")
        with self.assertRaises(PageLedgerError):
            self.store.read(self.page["page_id"])
        with self.assertRaises(PageLedgerError):
            list(self.store.iter_pages())

    def test_trailing_newline_rejected_as_noncanonical(self):
        self.path.write_bytes(self.path.read_bytes() + b"\n")
        with self.assertRaises(PageLedgerError) as caught:
            self.store.read(self.page["page_id"])
        self.assertIn("canonical", str(caught.exception))
        with self.assertRaises(PageLedgerError):
            list(self.store.iter_pages())

    def test_filename_must_match_embedded_page_id(self):
        renamed = self.path.parent / f"pg-{ZERO_ID[3:]}.json"
        self.path.rename(renamed)
        with self.assertRaises(PageLedgerError):
            self.store.read(ZERO_ID)  # 文件名与页内 ID 不符
        with self.assertRaises(PageLedgerError):
            list(self.store.iter_pages())

    def test_missing_page_raises(self):
        with self.assertRaises(PageLedgerError):
            self.store.read(ZERO_ID)

    def test_bad_page_id_shape_raises_before_path_join(self):
        for bad in ("../../etc/passwd", "pg:" + "Z" * 64, "pg:" + "a" * 63, ""):
            with self.assertRaises(PageLedgerError):
                self.store.read(bad)
            with self.assertRaises(PageLedgerError):
                self.store.path_for(bad)

    def test_iter_pages_ignores_non_page_entries(self):
        (self.path.parent / "notes.txt").write_text("x", encoding="utf-8")
        (self.path.parent / ".pg-keep.json.abc.tmp").write_bytes(b"tmp")
        pages = list(self.store.iter_pages())
        self.assertEqual([p["page_id"] for p in pages], [self.page["page_id"]])


# ── 四／五：索引（rebuild 对表、get／iter、heads／children、upsert） ─────────
class TestPageIndex(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = PageStore(self.root, policy=POLICY)
        self.genesis = genesis_page()
        self.gate_a = gate_page("aaa", (self.genesis["page_id"],))
        self.gate_b = gate_page("bbb", (self.genesis["page_id"],))
        for page in (self.genesis, self.gate_a, self.gate_b):
            self.store.write(page)
        self.db_path = self.root / "index.sqlite"
        self.index = PageIndex(self.db_path)

    def tearDown(self):
        self.index.close()
        self.tmp.cleanup()

    def test_rebuild_matches_store_table_by_table(self):
        summary = self.index.rebuild(self.store)
        self.assertEqual(summary, {"pages": 3, "edges": 2, "refs": 3})
        # get＝页文件原文
        self.assertEqual(self.index.get(self.gate_a["page_id"]), self.gate_a)
        self.assertIsNone(self.index.get(ZERO_ID))
        # 表对页集合：pages／edges／refs 逐行相等
        conn = sqlite3.connect(str(self.db_path))
        try:
            page_rows = conn.execute(
                "SELECT page_id, body FROM pages ORDER BY page_id").fetchall()
            self.assertEqual(
                list(page_rows),
                sorted((page["page_id"], canonical_json(page))
                       for page in (self.genesis, self.gate_a, self.gate_b)),
            )
            edge_rows = conn.execute(
                "SELECT child, parent FROM edges ORDER BY child, parent").fetchall()
            self.assertEqual(
                edge_rows,
                sorted((page["page_id"], parent)
                       for page in (self.genesis, self.gate_a, self.gate_b)
                       for parent in page["parents"]),
            )
            ref_rows = conn.execute(
                "SELECT page_id, ref FROM refs ORDER BY page_id, ref").fetchall()
            self.assertEqual(
                ref_rows,
                sorted((page["page_id"], ref)
                       for page in (self.genesis, self.gate_a, self.gate_b)
                       for ref in page["refs"]),
            )
            meta = dict(conn.execute("SELECT key, value FROM meta").fetchall())
            self.assertEqual(meta.get("schema_version"), "page-index-v1")
            self.assertEqual(meta.get("page_count"), "3")
        finally:
            conn.close()

    def test_iter_filters(self):
        self.index.rebuild(self.store)
        gates = [page["page_id"] for page in self.index.iter(kind="gate_run")]
        self.assertEqual(gates, sorted([self.gate_a["page_id"], self.gate_b["page_id"]]))
        control = [page["page_id"] for page in self.index.iter(batch_id="batch:control")]
        self.assertEqual(control, [self.genesis["page_id"]])
        by_entity = [page["page_id"] for page in
                     self.index.iter(entity_key="commit:aaa")]
        self.assertEqual(by_entity, [self.gate_a["page_id"]])

    def test_heads_and_children(self):
        self.index.rebuild(self.store)
        self.assertEqual(
            self.index.heads(),
            sorted([self.gate_a["page_id"], self.gate_b["page_id"]]),
        )
        self.assertEqual(
            self.index.children(self.genesis["page_id"]),
            sorted([self.gate_a["page_id"], self.gate_b["page_id"]]),
        )
        self.assertEqual(self.index.children(self.gate_a["page_id"]), [])

    def test_upsert_twice_keeps_single_edges_and_replaces_parents(self):
        self.index.upsert(self.genesis, str(self.store.path_for(self.genesis["page_id"])))
        self.index.upsert(self.gate_a, str(self.store.path_for(self.gate_a["page_id"])))
        self.index.upsert(self.gate_a, str(self.store.path_for(self.gate_a["page_id"])))
        self.assertEqual(
            self.index.children(self.genesis["page_id"]), [self.gate_a["page_id"]]
        )
        # 换父重插前把新父页一并入索引，供 children 的父存在性校验查询。
        self.index.upsert(self.gate_b, str(self.store.path_for(self.gate_b["page_id"])))
        # 同一 page_id 换父重插（索引面机制）：旧边必须清掉，不留死边。
        dispatch_like = gate_page("ccc", (self.gate_a["page_id"],))
        self.index.upsert(dispatch_like, str(self.store.path_for(dispatch_like["page_id"])))
        self.assertIn(dispatch_like["page_id"], self.index.children(self.gate_a["page_id"]))
        replaced = dict(dispatch_like)
        replaced["parents"] = [self.gate_b["page_id"]]
        self.index.upsert(replaced, str(self.store.path_for(dispatch_like["page_id"])))
        self.assertEqual(self.index.children(self.gate_a["page_id"]), [])
        self.assertEqual(
            self.index.children(self.gate_b["page_id"]), [dispatch_like["page_id"]]
        )

    def test_rebuild_fail_closed_keeps_old_index(self):
        self.index.rebuild(self.store)
        self.store.path_for(self.gate_a["page_id"]).write_bytes(b"{broken")
        with self.assertRaises(PageLedgerError):
            self.index.rebuild(self.store)
        self.assertEqual(self.index.get(self.gate_a["page_id"]), self.gate_a)

    def test_close_idempotent_and_closed_index_rejects_use(self):
        self.index.close()
        self.index.close()
        with self.assertRaises(PageLedgerError):
            self.index.get(self.genesis["page_id"])


# ── 六：CLI（reindex 对表；verify-pages 绿/红/用法） ────────────────────────
class TestReindexCli(_CliCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = PageStore(self.root, policy=POLICY)
        self.genesis = genesis_page()
        self.gate_a = gate_page("aaa", (self.genesis["page_id"],))
        self.gate_b = gate_page("bbb", (self.genesis["page_id"],))
        for page in (self.genesis, self.gate_a, self.gate_b):
            self.store.write(page)
        self.db_path = self.root / "index.sqlite"

    def tearDown(self):
        self.tmp.cleanup()

    def test_reindex_green_and_table_matches_pages(self):
        code, payload = self.run_cli(
            ["reindex", "--root", str(self.root), "--db", str(self.db_path)]
        )
        self.assertEqual(code, 0)
        self.assertEqual(payload["tool"], "page-ledger")
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["detail"]["pages"], 3)
        self.assertEqual(payload["detail"]["edges"], 2)
        self.assertEqual(payload["detail"]["refs"], 3)
        conn = sqlite3.connect(str(self.db_path))
        try:
            page_ids = [row[0] for row in conn.execute(
                "SELECT page_id FROM pages ORDER BY page_id")]
            self.assertEqual(
                page_ids,
                sorted([self.genesis["page_id"], self.gate_a["page_id"],
                        self.gate_b["page_id"]]),
            )
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM edges").fetchone()[0], 2)
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM refs").fetchone()[0], 3)
        finally:
            conn.close()
        index = PageIndex(self.db_path)
        try:
            self.assertEqual(index.get(self.gate_a["page_id"]), self.gate_a)
            self.assertEqual(index.heads(),
                             sorted([self.gate_a["page_id"], self.gate_b["page_id"]]))
        finally:
            index.close()

    def test_reindex_bad_page_is_tool_error_exit_2(self):
        self.store.path_for(self.gate_a["page_id"]).write_bytes(b"{broken")
        code, payload = self.run_cli(
            ["reindex", "--root", str(self.root), "--db", str(self.db_path)]
        )
        self.assertEqual(code, 2)
        self.assertEqual(payload["status"], "error")

    def test_reindex_missing_root_is_usage_exit_2(self):
        code, payload = self.run_cli(
            ["reindex", "--root", str(self.root / "nope"), "--db", str(self.db_path)]
        )
        self.assertEqual(code, 2)
        self.assertEqual(payload["status"], "usage")


class TestVerifyPagesCli(_CliCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = PageStore(self.root, policy=POLICY)
        self.genesis = genesis_page()
        self.gate_a = gate_page("aaa", (self.genesis["page_id"],))
        self.gate_b = gate_page("bbb", (self.genesis["page_id"],))
        for page in (self.genesis, self.gate_a, self.gate_b):
            self.store.write(page)

    def tearDown(self):
        self.tmp.cleanup()

    def test_verify_green(self):
        code, payload = self.run_cli(["verify-pages", "--root", str(self.root)])
        self.assertEqual(code, 0)
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["detail"]["pages"], 3)
        self.assertEqual(payload["detail"]["problems"], [])

    def test_empty_ledger_is_green(self):
        empty = Path(self.tmp.name) / "empty"
        empty.mkdir()
        code, payload = self.run_cli(["verify-pages", "--root", str(empty)])
        self.assertEqual(code, 0)
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["detail"]["pages"], 0)

    def test_deleted_parent_page_turns_red(self):
        self.store.path_for(self.genesis["page_id"]).unlink()
        code, payload = self.run_cli(["verify-pages", "--root", str(self.root)])
        self.assertEqual(code, 1)
        self.assertEqual(payload["status"], "red")
        self.assertTrue(payload["detail"]["problems"])
        self.assertTrue(
            any("父页不存在" in problem for problem in payload["detail"]["problems"]),
            payload["detail"]["problems"],
        )

    def test_missing_parent_reference_turns_red(self):
        orphan = gate_page("orphan", (MISSING_PARENT,))
        # 孤儿页绕过 store 的父存在性校验，直接落 canonical 字节；verify-pages 负责报红。
        (self.root / "pages" / page_file_name(orphan)).write_bytes(
            canonical_json(orphan).encode("utf-8")
        )
        code, payload = self.run_cli(["verify-pages", "--root", str(self.root)])
        self.assertEqual(code, 1)
        self.assertTrue(
            any("父页不存在" in problem for problem in payload["detail"]["problems"]),
            payload["detail"]["problems"],
        )

    def test_bad_json_turns_red(self):
        self.store.path_for(self.gate_a["page_id"]).write_bytes(b"{broken")
        code, payload = self.run_cli(["verify-pages", "--root", str(self.root)])
        self.assertEqual(code, 1)
        self.assertTrue(any("JSON" in problem for problem in payload["detail"]["problems"]))

    def test_field_closure_violation_turns_red(self):
        # 造一张 canonical 合法（字节与 page_id 都自恰）但多出闭集外字段的页。
        body = {key: value for key, value in self.genesis.items() if key != "page_id"}
        body["extra_field"] = 1
        tampered = dict(body)
        tampered["page_id"] = compute_page_id(body)
        path = self.root / "pages" / page_file_name(tampered)
        path.write_bytes(canonical_json(tampered).encode("utf-8"))
        code, payload = self.run_cli(["verify-pages", "--root", str(self.root)])
        self.assertEqual(code, 1)
        self.assertTrue(
            any("闭集" in problem for problem in payload["detail"]["problems"]),
            payload["detail"]["problems"],
        )

    def test_stray_entries_turn_red(self):
        (self.root / "pages" / "notes.txt").write_text("x", encoding="utf-8")
        (self.root / "pages" / ".pg-keep.json.abc.tmp").write_bytes(b"tmp")
        code, payload = self.run_cli(["verify-pages", "--root", str(self.root)])
        self.assertEqual(code, 1)
        problems = "\n".join(payload["detail"]["problems"])
        self.assertIn("非页文件", problems)

    def test_usage_exit_2_when_args_missing(self):
        for argv in (["verify-pages"], [], ["verify-pages", "--root",
                                            str(self.root / "nope")]):
            code, payload = self.run_cli(argv)
            self.assertEqual(code, 2)
            self.assertEqual(payload["status"], "usage")


if __name__ == "__main__":
    unittest.main()

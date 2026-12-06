#!/usr/bin/env python3
"""索引缺席自愈考题面（test_page_ledger_indexboot）——W6 席验收口径。

缺陷（主编排亲测，非猜测）：index.sqlite 是页根的派生面且在 ledger/.gitignore 里
（不跟踪）。fresh clone／换设备／手工清缓存都会得到「页文件都在、索引不在」的盘面。
旧面下写页会静默丢索引行：init→emit 一页→删索引→再 emit ⇒ 索引 1 行、盘 2 页
（老页从索引里消失）。后果二：reconcile 恒红（索引页集与页文件不符），且
_fast_head 的可信判据（count == 页文件数）永远不成立 ⇒ 每发全扫（性能退化）。

修法（用户裁定 2026-12-04）：索引缺席或有缺口时，写页前必须先全量重建索引，而
不是把新页塞进空库。守卫 _ensure_index_complete 接在所有写径（emit／emit_many／
close_batch）；判据＝index.count() 与页目录页文件数不等。不进 PageIndex.__init__
（读径不为全扫付账），不放宽 _fast_head 判据。

考题十二例（W6 九例＋W5 签收直写径＋W4 目录计数缓存失效/连接所有权；坏料全住 tempfile；
不写 ~/.sih、不碰生产库与生产页根）：
  一、fresh clone 复现：删索引再写 ⇒ 索引行数 == 盘页数，新页父指向老页；
  二、删索引后 reconcile --db 不再报「索引页集与页文件不符」（合成旧库＋冻结）；
  三、索引有缺口（手删一行、页不动）⇒ 下一次写触发重建补齐；
  四、索引多出行（塞一条盘上没有的页）⇒ 下一次写触发重建清掉；
  五、重建遇坏页 ⇒ 拒写（PageLedgerError），且旧索引 pages/edges/refs/meta 逐值
      不变（证明重建前半段零写、没有半写），页目录也未新增合法页；
  六、索引完整时写不发重建（打桩统计 rebuild 调用次数，连写 N 次为 0）；
  七、close_batch 路径也自愈：删索引后直接收口一批 ⇒ 清单与批页都在索引里、
      verify-pages 绿；
  八、emit_many 路径也自愈：删索引／制造缺口后直接批量发 ⇒ 索引行数==盘页数、
      批内链式父正确、verify-pages 绿；
  九、W5 签收直写径也自愈：删索引后直接 emit_signoff_page ⇒ 索引==盘页数、
      新建连接登记 W4 缓存、签收 verifier 绿；
  十、W4 目录计数缓存失效：盘外删页改变目录签名 ⇒ 下一发真数并重建，不吃陈旧计数；
  十一、W4 连接所有权：连发复用同一缓存连接、finally 不关它、头提示仍生效。

跑法：`cd runtime && env PYTHONPATH=.:../py python3.12 -m unittest discover -s tests -p 'test_page_ledger_indexboot.py' -v`

授权链：用户裁定 2026-12-04「索引缺席不许把新页塞空库」
→ py/page_ledger/writer.py（_ensure_index_complete＋三条写径接线）
→ W8 合流补 W5 签收直写径与 W4 目录计数缓存失效考题 → 本件。
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
TEST_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(REPO / "py"))
if str(TEST_DIR) not in sys.path:
    sys.path.insert(0, str(TEST_DIR))

from _shared_lock import shared_test_lock  # noqa: E402

import ledgerdb  # noqa: E402
from page_ledger import cli, writer  # noqa: E402
from page_ledger import migrate_signoffs as MS  # noqa: E402
from page_ledger import signoff_pages as SP  # noqa: E402
from page_ledger.errors import PageLedgerError  # noqa: E402
from page_ledger.index import PageIndex  # noqa: E402
from page_ledger.init import init_root  # noqa: E402
from page_ledger.migrate import freeze, migrate  # noqa: E402
from page_ledger.policy import load_policy  # noqa: E402
from page_ledger.store import PAGE_FILE_RE, PageStore  # noqa: E402

POLICY = load_policy()
TS = "2026-12-06T00:00:00Z"


def run_cli(argv: list[str]) -> tuple[int, dict]:
    """跑 cli.main(argv)，捕获输出，返回（退出码, 末行 JSON）。"""
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = cli.main(argv)
    lines = [line for line in out.getvalue().splitlines() if line.strip()]
    return code, json.loads(lines[-1]) if lines else {}


def page_file_count(root: Path) -> int:
    pages_dir = Path(root) / "pages"
    if not pages_dir.is_dir():
        return 0
    return sum(1 for name in os.listdir(pages_dir)
               if PAGE_FILE_RE.fullmatch(name))


def index_count(root: Path) -> int:
    index = PageIndex(Path(root) / "index.sqlite")
    try:
        return index.count()
    finally:
        index.close()


def index_snapshot(root: Path) -> dict:
    """索引四张派生表（pages/edges/refs/meta）的逐值快照（证「重建没半写」用）。"""
    conn = sqlite3.connect(str(Path(root) / "index.sqlite"))
    try:
        return {
            "pages": conn.execute("SELECT * FROM pages ORDER BY page_id").fetchall(),
            "edges": conn.execute("SELECT * FROM edges ORDER BY child, parent").fetchall(),
            "refs": conn.execute("SELECT * FROM refs ORDER BY page_id, ref").fetchall(),
            "meta": conn.execute("SELECT * FROM meta ORDER BY key").fetchall(),
        }
    finally:
        conn.close()


def genesis(root: Path, *, ts: str = TS) -> dict:
    ar = "ar:" + "a" * 64
    return writer.emit(
        root=root, kind="genesis", entity_key=ar,
        semantic_key={"archive_root": ar},
        decision={"archive_root": ar, "archive_page_count": 0},
        payload={"archive_root": ar, "archive_page_count": 0,
                 "ledger_version": "page-v1", "created_at": ts},
        parents=[], by="moc", via="v2-write-test", batch_id="batch:control",
        ts=ts, policy=POLICY,
    )


def gate_draft(commit: str, *, batch: str = "batch:run:boot", ts: str = TS) -> dict:
    return {
        "kind": "gate_run", "entity_key": commit,
        "semantic_key": {"commit": commit, "gates_sha": f"gs-{commit}"},
        "decision": {"dirty": False, "gates": ["unit:ok"]},
        "payload": {"commit": commit, "dirty": False,
                    "gates": ["unit:ok"], "gates_sha": f"gs-{commit}"},
        "refs": [f"commit:{commit}", f"gates_sha:gs-{commit}"],
        "by": "gate", "via": "v2-write-test", "batch_id": batch, "ts": ts,
    }


def gate_emit(root: Path, commit: str, *, batch: str = "batch:run:boot",
              ts: str = TS, parents=None) -> dict:
    draft = gate_draft(commit, batch=batch, ts=ts)
    return writer.emit(
        root=root, kind=draft["kind"], entity_key=draft["entity_key"],
        semantic_key=draft["semantic_key"], decision=draft["decision"],
        payload=draft["payload"], refs=draft["refs"], by=draft["by"],
        via=draft["via"], batch_id=batch, ts=ts, parents=parents, policy=POLICY,
    )


class IndexBootBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._lock_ctx = shared_test_lock()
        cls._lock_ctx.__enter__()

    @classmethod
    def tearDownClass(cls) -> None:
        cls._lock_ctx.__exit__(None, None, None)

    def setUp(self) -> None:
        # macOS 的 /var 是符号链接；迁移输入护栏要求父链全为真实目录。
        self.tmp = Path(tempfile.mkdtemp(prefix="page-ledger-indexboot-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = self.tmp / "ledger"
        init_root(self.root)


# ── 一、fresh clone 复现 ──────────────────────────────────────────────────
class FreshClone(IndexBootBase):
    def test_00_dropped_index_does_not_lose_old_pages(self) -> None:
        """删索引后再写：索引行数 == 盘页数（=2），新页父指向老页（缺陷原形）。"""
        first = genesis(self.root)
        self.assertEqual(index_count(self.root), 1)
        self.assertEqual(page_file_count(self.root), 1)
        (self.root / "index.sqlite").unlink()  # fresh clone：页在、索引不在
        second = gate_emit(self.root, "c1")
        # 修前：索引 1 行（只新页）、盘 2 页、老页从索引消失。
        self.assertEqual(index_count(self.root), 2, "老页必须在索引里")
        self.assertEqual(page_file_count(self.root), 2)
        self.assertEqual(second["parents"], [first["page_id"]],
                         "新页父必须是老页（定父未因索引缺席而错）")
        # 再写一页：索引仍与盘相等，且父接上一次（快路径此后重新可信）。
        third = gate_emit(self.root, "c2")
        self.assertEqual(third["parents"], [second["page_id"]])
        self.assertEqual(index_count(self.root), page_file_count(self.root))


# ── 二、reconcile --db 不再报索引不符 ──────────────────────────────────────
class ReconcileClean(IndexBootBase):
    def _seed_old_db(self, db_path: Path) -> None:
        conn = ledgerdb.connect(db_path, ledgerdb.load_policy())
        try:
            ledgerdb.init_db(conn)
            for commit in ("c1", "c2"):
                ledgerdb.append_event(
                    conn, "gate", "gate_run", commit,
                    {"ts": TS, "commit": commit, "dirty": False,
                     "gates": {"自检": "ok"},
                     "gates_sha": "gs-" + hashlib.sha256(commit.encode()).hexdigest()[:12]},
                    ts=TS, origin="legacy")
            ledgerdb.append_event(
                conn, "lease", "sealed", "ls1",
                {"lease_id": "ls1", "event": "sealed", "ts": TS},
                ts=TS, origin="legacy")
            ledgerdb.append_event(
                conn, "taskbook-runs", "dispatched", "r1",
                {"run_id": "r1", "event": "dispatched", "ts": TS},
                ts=TS, origin="legacy")
        finally:
            conn.close()

    def test_10_reconcile_no_index_mismatch_after_dropped_index(self) -> None:
        """删索引→写一页（自愈）→ reconcile --db：problems 无「索引页集与页文件不符」。"""
        old_db = self.tmp / "old" / "old.sqlite"
        old_db.parent.mkdir(parents=True, exist_ok=True)
        self._seed_old_db(old_db)
        with mock.patch.dict(os.environ, {"SIH_LEDGER_CUTOVER_AUTHORIZED": "1"}):
            migrate(db_path=old_db, root=self.root,
                    archive_path=self.tmp / "arc" / "e0.ndjson")
            freeze(db_path=old_db, root=self.root, by="moc")
        # 冻结后新增一行 live 数据并补页（正常双写流）。
        conn = ledgerdb.connect(old_db, ledgerdb.load_policy())
        try:
            ledgerdb.init_db(conn)
            ledgerdb.append_event(
                conn, "gate", "gate_run", "pf1",
                {"ts": "2026-12-06T00:00:01Z", "commit": "pf1", "dirty": False,
                 "gates": {"自检": "ok"}, "gates_sha": "gs-pf1deadbeef"},
                ts="2026-12-06T00:00:01Z", origin="live")
        finally:
            conn.close()
        (self.root / "index.sqlite").unlink()  # fresh clone 形
        # 补页草稿的公开面与旧库行面逐字同形（比较口径按 face 相等）。
        pf_ts = "2026-12-06T00:00:01Z"
        draft = {
            "kind": "gate_run", "entity_key": "pf1",
            "semantic_key": {"commit": "pf1", "gates_sha": "gs-pf1deadbeef"},
            "decision": {"dirty": False, "gates": {"自检": "ok"}},
            "payload": {"commit": "pf1", "dirty": False, "gates": {"自检": "ok"},
                        "gates_sha": "gs-pf1deadbeef"},
            "refs": ["commit:pf1", "gates_sha:gs-pf1deadbeef"],
            "by": "gate", "via": "gates.py", "ts": pf_ts,
            "batch_id": writer.batch_key_gate(pf_ts, "gs-pf1deadbeef"),
        }
        writer.emit(root=self.root, policy=POLICY, **draft)
        writer.close_batch(root=self.root, batch_id=draft["batch_id"],
                           replay=[draft], by="gate", via="gates.py", policy=POLICY)
        code, detail = run_cli(["reconcile", "--root", str(self.root),
                                "--db", str(old_db)])
        self.assertEqual(code, 0, detail)
        self.assertEqual(detail["detail"]["index"]["state"], "ok")
        self.assertFalse(
            any("索引页集与页文件不符" in p for p in detail["detail"]["problems"]),
            detail["detail"]["problems"])


# ── 三、缺口（索引少行） ───────────────────────────────────────────────────
class IndexGap(IndexBootBase):
    def _db_conn(self):
        return sqlite3.connect(str(self.root / "index.sqlite"))

    def test_20_gap_heals_on_next_write(self) -> None:
        genesis(self.root)
        page = gate_emit(self.root, "g1")
        victim = page["page_id"]
        # 手删索引里一行（页文件不动）⇒ 索引少一行。
        conn = self._db_conn()
        try:
            conn.execute("DELETE FROM pages WHERE page_id = ?", (victim,))
            conn.commit()
        finally:
            conn.close()
        self.assertEqual(index_count(self.root), 1, "已造出缺口：索引 1 行、盘 2 页")
        self.assertEqual(page_file_count(self.root), 2)
        # 下一次写触发重建：缺口补齐、页数相符。
        gate_emit(self.root, "g2")
        self.assertEqual(index_count(self.root), page_file_count(self.root))
        index = PageIndex(self.root / "index.sqlite")
        try:
            self.assertIsNotNone(index.get(victim), "被删的索引行必须重建回来")
        finally:
            index.close()


# ── 四、索引多出行 ─────────────────────────────────────────────────────────
class IndexExtra(IndexBootBase):
    def test_30_extra_rows_cleared_on_next_write(self) -> None:
        genesis(self.root)
        gate_emit(self.root, "x1")
        ghost = "pg:" + "d" * 64
        conn = sqlite3.connect(str(self.root / "index.sqlite"))
        try:
            conn.execute(
                "INSERT INTO pages (page_id, semantic_id, kind, entity_key,"
                " decision_hash, by, via, ts, origin, batch_id, body, path)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (ghost, "sid-ghost", "gate_run", "ghost", None, "gate", "v2",
                 TS, "legacy", "batch:ghost", "{}", "/nowhere"))
            conn.commit()
        finally:
            conn.close()
        self.assertEqual(index_count(self.root), 3, "已造出多行：索引 3、盘 2")
        self.assertEqual(page_file_count(self.root), 2)
        gate_emit(self.root, "x2")
        self.assertEqual(index_count(self.root), page_file_count(self.root))
        index = PageIndex(self.root / "index.sqlite")
        try:
            self.assertIsNone(index.get(ghost), "盘上没有的多行必须被清掉")
        finally:
            index.close()


# ── 五、坏页 ⇒ 拒写且页目录不新增 ─────────────────────────────────────────
class BadPageFailClosed(IndexBootBase):
    def test_40_bad_page_refuses_write_and_adds_no_file(self) -> None:
        base = genesis(self.root)
        gate_emit(self.root, "b1")
        before_files = {p.name for p in (self.root / "pages").iterdir()}
        before_index = index_snapshot(self.root)  # 旧索引四表逐值快照
        # 盘外塞一个页形文件名但坏 JSON 的异物 ⇒ 缺口（盘 3、索引 2），重建必爆。
        bad = self.root / "pages" / ("pg-" + "e" * 64 + ".json")
        bad.write_text("{not a page", encoding="utf-8")
        self.assertEqual(page_file_count(self.root), 3)
        self.assertEqual(index_count(self.root), 2)
        with self.assertRaises(PageLedgerError):
            gate_emit(self.root, "b2", parents=[base["page_id"]])
        after_files = {p.name for p in (self.root / "pages").iterdir()}
        self.assertEqual(after_files, before_files | {bad.name},
                         "拒写后页目录不得新增合法页文件")
        # 旧索引四表逐值不变：重建先全量读验、坏页即抛，前半段零写——
        # 没有 pages 被清空、没有 edges/refs/meta 被半途改写。
        self.assertEqual(index_snapshot(self.root), before_index,
                         "重建失败后旧索引不得被半写（pages/edges/refs/meta 逐值不变）")
        # 清掉坏页后可正常写（自愈路径未被永久打坏）。
        bad.unlink()
        gate_emit(self.root, "b3")
        self.assertEqual(index_count(self.root), page_file_count(self.root))


# ── 六、性能不退：索引完整时零重建 ─────────────────────────────────────────
class NoRebuildWhenComplete(IndexBootBase):
    def test_50_complete_index_triggers_zero_rebuilds(self) -> None:
        calls = {"rebuild": 0}
        original = PageIndex.rebuild

        def counting(self, store, *args, **kwargs):
            calls["rebuild"] += 1
            return original(self, store, *args, **kwargs)

        PageIndex.rebuild = counting
        try:
            genesis(self.root)
            for i in range(25):
                gate_emit(self.root, f"n{i}")
        finally:
            PageIndex.rebuild = original
        self.assertEqual(calls["rebuild"], 0,
                         "索引完整时写径不得触发重建（10k 快路径不退化成每发全扫）")
        self.assertEqual(index_count(self.root), page_file_count(self.root),
                         "写后索引仍与盘相等（否则「可信」判据无从成立）")


# ── 七、close_batch 路径也自愈 ─────────────────────────────────────────────
class CloseBatchSelfHeal(IndexBootBase):
    def test_60_close_batch_after_dropped_index(self) -> None:
        genesis(self.root)
        gate_emit(self.root, "k1", batch="batch:run:close")
        gate_emit(self.root, "k2", batch="batch:run:close")
        (self.root / "index.sqlite").unlink()  # fresh clone 形
        result = writer.close_batch(root=self.root, batch_id="batch:run:close",
                                    by="gate", via="v2-write-test", policy=POLICY)
        self.assertIsNotNone(result["manifest"])
        index = PageIndex(self.root / "index.sqlite")
        try:
            self.assertIsNotNone(index.get(result["manifest"]),
                                 "清单必须在索引里")
            for page in PageStore(self.root, policy=POLICY).iter_pages():
                if page.get("batch_id") == "batch:run:close":
                    self.assertIsNotNone(index.get(page["page_id"]),
                                         "批内页必须都在索引里")
        finally:
            index.close()
        self.assertEqual(index_count(self.root), page_file_count(self.root))
        code, detail = run_cli(["verify-pages", "--root", str(self.root)])
        self.assertEqual(code, 0, detail)


# ── 八、emit_many 路径也自愈 ───────────────────────────────────────────────
class EmitManySelfHeal(IndexBootBase):
    def _batch_drafts(self, batch: str, commits) -> list[dict]:
        return [gate_draft(commit, batch=batch) for commit in commits]

    def test_70_emit_many_after_dropped_index(self) -> None:
        """删索引后直接 emit_many：索引==盘、批内链式父正确、verify-pages 绿。"""
        anchor = genesis(self.root)
        (self.root / "index.sqlite").unlink()  # fresh clone 形
        drafts = self._batch_drafts("batch:run:many-boot", ("m1", "m2", "m3"))
        pages = writer.emit_many(root=self.root, drafts=drafts, policy=POLICY)
        self.assertEqual(len(pages), 3)
        # 首张接老页（回退全扫找真头），其后逐张接前一张（链式）。
        self.assertEqual(pages[0]["parents"], [anchor["page_id"]])
        self.assertEqual(pages[1]["parents"], [pages[0]["page_id"]])
        self.assertEqual(pages[2]["parents"], [pages[1]["page_id"]])
        self.assertEqual(index_count(self.root), page_file_count(self.root),
                         "emit_many 后索引必须与盘页相等（老页未丢、新页全在）")
        self.assertEqual(index_count(self.root), 1 + 3)
        code, detail = run_cli(["verify-pages", "--root", str(self.root)])
        self.assertEqual(code, 0, detail)

    def test_71_emit_many_heals_gap(self) -> None:
        """索引有缺口（手删一行、页不动）后 emit_many：缺口补齐、索引==盘。"""
        anchor = genesis(self.root)
        gate_emit(self.root, "g0", batch="batch:run:gapmany")
        victim = gate_emit(self.root, "g1", batch="batch:run:gapmany")["page_id"]
        conn = sqlite3.connect(str(self.root / "index.sqlite"))
        try:
            conn.execute("DELETE FROM pages WHERE page_id = ?", (victim,))
            conn.commit()
        finally:
            conn.close()
        self.assertEqual(index_count(self.root), 2, "已造缺口：索引 2、盘 3")
        self.assertEqual(page_file_count(self.root), 3)
        drafts = self._batch_drafts("batch:run:gapmany2", ("h1", "h2"))
        pages = writer.emit_many(root=self.root, drafts=drafts, policy=POLICY)
        self.assertEqual(index_count(self.root), page_file_count(self.root))
        self.assertEqual(index_count(self.root), 1 + 2 + 2)
        index = PageIndex(self.root / "index.sqlite")
        try:
            self.assertIsNotNone(index.get(victim), "被删的索引行必须重建回来")
            self.assertIsNotNone(index.get(anchor["page_id"]), "老页必须在索引里")
        finally:
            index.close()
        code, detail = run_cli(["verify-pages", "--root", str(self.root)])
        self.assertEqual(code, 0, detail)


# ── 九、W5 签收直写径也走同一守卫 ──────────────────────────────────────────
class SignoffDirectSelfHeal(IndexBootBase):
    def test_80_signoff_direct_write_after_dropped_index(self) -> None:
        """删索引后直接 emit_signoff_page：老页回索引、新页入索引、verifier 绿。"""
        anchor = genesis(self.root)
        (self.root / "index.sqlite").unlink()
        row = {
            "kind": "neighbor_escalated",
            "policy": {"id": "signoff-policy", "version": "sp:fixture"},
            "packet_hash": "ph:" + "1" * 16,
            "signer": "ZCode",
            "reason": "转待人裁",
            "prev": "0" * 16,
            "neighbors": [],
        }
        source = SP.legacy_line_digest(row)
        draft = SP.event_to_page_draft(
            row=row, source=source, by=SP.MACHINE_BY, via=SP.LEGACY_AGENT_VIA,
            ts=TS, batch_id="batch:signoff:" + source[3:],
        )
        page = MS.emit_signoff_page(root=self.root, draft=draft, policy=POLICY)
        self.assertEqual(page["parents"], [anchor["page_id"]])
        self.assertEqual(index_count(self.root), page_file_count(self.root))
        # 新建索引必须登记 W4 缓存，且连接仍开着（不能留悬空 fd）。
        cached = writer._index_cache().get(str(self.root / "index.sqlite"))
        self.assertIsNotNone(cached, "直写径新建索引未登记缓存")
        self.assertIsNotNone(cached[1]._conn, "直写径把缓存持有的连接关掉了")
        ledger = self.tmp / "signoffs.ndjson"
        ledger.write_text(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n",
                          encoding="utf-8")
        reds, stats = SP.verify_signoff_pages(
            list(PageStore(self.root, policy=POLICY).iter_pages()),
            policy=POLICY, ledger_path=ledger,
        )
        self.assertEqual(reds, [])
        self.assertEqual(stats["pages"], 1)


# ── 十、W4 目录计数缓存不得漏判盘外改页 ────────────────────────────────────
class CountCacheInvalidation(IndexBootBase):
    def test_81_external_page_delete_invalidates_cached_count(self) -> None:
        """盘外删页改变目录签名：下一发必须真数并重建，不能吃 W4 陈旧计数。"""
        anchor = genesis(self.root)
        removed = gate_emit(self.root, "d1")
        key = str(self.root / "pages")
        self.assertEqual(writer._COUNT_CACHE[key][1], 2)
        store = PageStore(self.root, policy=POLICY)
        store.path_for(removed["page_id"]).unlink()
        self.assertNotEqual(writer._dir_signature(self.root / "pages"),
                            writer._COUNT_CACHE[key][0])
        page = gate_emit(self.root, "d2")
        self.assertEqual(page["parents"], [anchor["page_id"]])
        self.assertEqual(index_count(self.root), page_file_count(self.root))
        self.assertEqual(writer._COUNT_CACHE[key][1], 2)


class W4CacheOwnership(IndexBootBase):
    def test_82_emit_reuses_pooled_connection_and_head_hint(self) -> None:
        """W4 所有权不退：连发复用同一缓存连接，finally 不关它，头提示仍生效。"""
        genesis(self.root)
        key = str(self.root / "index.sqlite")
        first = writer._index_cache()[key][1]
        page = gate_emit(self.root, "w4")
        second = writer._index_cache()[key][1]
        self.assertIs(first, second)
        self.assertIsNotNone(second._conn)
        self.assertEqual(writer._head_hints()[str(self.root / "pages")][2],
                         page["page_id"])


if __name__ == "__main__":
    unittest.main()

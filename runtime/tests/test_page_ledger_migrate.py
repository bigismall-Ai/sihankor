#!/usr/bin/env python3
"""旧账迁移考题面（test_page_ledger_migrate）——F 席验收口径（spec §11 迁移面）。

七型：
  一、三流迁移绿：gate/lease/taskbook-runs 各 N 行 → 规范 JSONL 档案（按 stream,seq
      排序、canonical 逐行）、archive_root＝"ar:"+sha256(档案字节)、genesis 锚页
      （parents=[]、by=moc、via=page_ledger migrate、batch:control、refs=archive:）；
  二、旧库一字不动：迁移前后旧库字节相同、行数相同（signoffs 不迁，留 v2）；
      旧 ndjson（gate-ledger.ndjson）字节不变（迁移只读旧库，根本不碰 ndjson）；
  三、页账非空拒迁（fail-closed：模块面与 CLI 面各红一次）；
  四、空库迁移：零行档案（空字节）→ genesis archive_page_count=0；
  五、档案幂等：同库同档案重迁新根 → 档案字节不变；异字节档案拒覆盖；
  六、旧库缺件拒迁；
  七、CLI：migrate 绿 0／拒迁红 1／缺参用法 2。

跑法：`cd runtime && env PYTHONPATH=.:../py python3.12 -m unittest tests.test_page_ledger_migrate`
坏料全住 tempfile——不写 ~/.sih、不碰生产库；旧 ndjson 只读不写。

授权链：用户裁定 2026-12-02「台账需要优化，并行推进是常态」（活页账 v1）
→ experiments/rigs/spec-page-ledger-v1.md §11（F 席）→ 本件。
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import ledgerdb  # noqa: E402
# 待开口：ledgerdb 的函数级读面（load_policy／connect／init_db／append_event／
# count_events／iter_events／verify_chain）无命令口——CLI 注册表「ledgerdb」行
# 只有 init／import／verify 三口（且账路只认本仓默认库）；待设备开口
# 「可指定账路的读写命令口」。
from page_ledger import cli  # noqa: E402
from page_ledger.canon import canonical_json  # noqa: E402
from page_ledger.errors import PageLedgerError  # noqa: E402
from page_ledger.migrate import (  # noqa: E402
    MIGRATED_STREAMS,
    freeze,
    migrate,
)
from page_ledger.policy import load_policy  # noqa: E402
from page_ledger.store import PageStore  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

POLICY = load_policy()
TS = "2026-12-03T00:00:00Z"
LEGACY_GATE_NDJSON = PATHS.get("gate_ledger")


def run_cli(argv: list[str]) -> tuple[int, dict]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = cli.main(argv)
    lines = [line for line in out.getvalue().splitlines() if line.strip()]
    return code, json.loads(lines[-1])


class MigrateBase(unittest.TestCase):
    """共用夹具：临时旧库（三流各若干行＋一条 signoffs 不迁）＋临时页根。"""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="page-ledger-migrate-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.old_db = self.tmp / "old.sqlite"
        self.root = self.tmp / "pageroot"
        self.archive = self.tmp / "archive" / "epoch-0.ndjson"
        self._seed_old_db()

    def _seed_old_db(self) -> None:
        pol = ledgerdb.load_policy()
        conn = ledgerdb.connect(self.old_db, pol)
        try:
            ledgerdb.init_db(conn)
            for i, commit in enumerate(("c1", "c2", "c3"), start=1):
                ledgerdb.append_event(
                    conn, "gate", "gate_run", commit,
                    {"ts": TS, "commit": commit, "dirty": False,
                     "gates": {"自检": "ok"}, "gates_sha": f"gs{i}"}, ts=TS)
            for i, lid in enumerate(("ls1", "ls2"), start=1):
                ledgerdb.append_event(
                    conn, "lease", "sealed", lid,
                    {"lease_id": lid, "event": "sealed", "ts": TS}, ts=TS)
            for i, rid in enumerate(("r1", "r2"), start=1):
                ledgerdb.append_event(
                    conn, "taskbook-runs", "dispatched", rid,
                    {"run_id": rid, "event": "dispatched", "ts": TS}, ts=TS)
            ledgerdb.append_event(  # signoffs：v1 不迁（留 v2）
                conn, "signoffs", "auto_signed", "pk1",
                {"packet_hash": "pk1", "kind": "auto_signed", "ts": TS}, ts=TS)
        finally:
            conn.close()

    def _readonly_counts(self) -> dict[str, int]:
        conn = ledgerdb.connect(self.old_db, ledgerdb.load_policy())
        try:
            return {stream: ledgerdb.count_events(conn, stream)
                    for stream in ("gate", "lease", "taskbook-runs", "signoffs")}
        finally:
            conn.close()

    def authorized_migrate(self, **kwargs) -> dict:
        """合法迁移夹具显式授权；授权只覆盖本次调用。"""
        with mock.patch.dict(os.environ, {"SIH_LEDGER_CUTOVER_AUTHORIZED": "1"}):
            return migrate(**kwargs)

    def authorized_freeze(self, **kwargs) -> dict:
        """合法冻结夹具显式授权；授权只覆盖本次调用。"""
        with mock.patch.dict(os.environ, {"SIH_LEDGER_CUTOVER_AUTHORIZED": "1"}):
            return freeze(**kwargs)

    @contextlib.contextmanager
    def cutover_unauthorized(self):
        """负例显式移除切换授权，同时保留其余隔离环境变量。"""
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("SIH_LEDGER_CUTOVER_AUTHORIZED", None)
            yield

    def _expected_archive_bytes(self) -> bytes:
        """按 (stream, seq) 排序的规范 JSONL（与 migrate 同算式独立复算）。"""
        pol = ledgerdb.load_policy()
        conn = ledgerdb.connect(self.old_db, pol)
        rows: list[dict] = []
        try:
            for stream in MIGRATED_STREAMS:
                rows.extend(ledgerdb.iter_events(conn, stream))
        finally:
            conn.close()
        rows.sort(key=lambda row: (str(row.get("stream")), int(row.get("seq", 0))))
        return "".join(canonical_json(row) + "\n" for row in rows).encode("utf-8")


class MigrateFlow(MigrateBase):
    """型一/二：迁移绿＋旧库/旧 ndjson 一字不动。"""

    def test_10_migrate_three_streams_green_and_archive_root(self) -> None:
        before = self.old_db.read_bytes()
        legacy_before = LEGACY_GATE_NDJSON.read_bytes()

        result = self.authorized_migrate(db_path=self.old_db, root=self.root,
                                         archive_path=self.archive)

        # 档案字节＝独立复算的规范 JSONL；archive_root＝ar:+sha256(字节)。
        expected = self._expected_archive_bytes()
        actual = self.archive.read_bytes()
        self.assertEqual(actual, expected)
        archive_root = "ar:" + hashlib.sha256(actual).hexdigest()
        self.assertEqual(result["archive_root"], archive_root)
        self.assertEqual(result["rows"], 7)
        self.assertEqual(result["streams"], {"gate": 3, "lease": 2, "taskbook-runs": 2})

        # genesis 锚页：空父、人签、控制批、refs 锚住档案、页数对表。
        genesis = result["genesis"]
        self.assertEqual(genesis["kind"], "genesis")
        self.assertEqual(genesis["parents"], [])
        self.assertEqual(genesis["by"], "moc")
        self.assertEqual(genesis["via"], "page_ledger migrate")
        self.assertEqual(genesis["batch_id"], "batch:control")
        self.assertEqual(genesis["refs"], [f"archive:{archive_root}"])
        self.assertEqual(genesis["public"]["archive_root"], archive_root)
        self.assertEqual(genesis["public"]["archive_page_count"], 7)
        self.assertEqual(genesis["public"]["ledger_version"], "page-v1")

        # 页账恰一页、索引在位。
        pages = list(PageStore(self.root, policy=POLICY).iter_pages())
        self.assertEqual([p["page_id"] for p in pages], [genesis["page_id"]])
        self.assertTrue((self.root / "index.sqlite").is_file())

        # 旧库一字不动：字节相同、四流行数相同（signoffs 原样在库）。
        self.assertEqual(self.old_db.read_bytes(), before, "旧库被迁移改写了")
        self.assertEqual(self._readonly_counts(),
                         {"gate": 3, "lease": 2, "taskbook-runs": 2, "signoffs": 1})
        self.assertEqual(LEGACY_GATE_NDJSON.read_bytes(), legacy_before,
                         "旧 ndjson 被碰了（迁移只读旧库，不碰 ndjson）")

    def test_11_genesis_passes_cli_verify(self) -> None:
        self.authorized_migrate(db_path=self.old_db, root=self.root,
                                archive_path=self.archive)
        # 诚实门（W3）：无 cutover 即红（字面判据）。先冻结切正（旧库→档案→cutover
        # 页＋收口＋贴封条），再验全账绿。冻结前只有 genesis，故水位＝全库、活动面零行。
        self.authorized_freeze(db_path=self.old_db, root=self.root, by="moc")
        code, detail = run_cli(["verify", "--root", str(self.root)])
        self.assertEqual(code, 0, detail)
        code, detail = run_cli(["reconcile", "--root", str(self.root)])
        self.assertEqual(code, 0, detail)


class MigrateRefusals(MigrateBase):
    """型三/五/六：拒迁面（页账非空／档案异字节／旧库缺件）。"""

    def test_20_nonempty_page_ledger_refuses(self) -> None:
        self.authorized_migrate(db_path=self.old_db, root=self.root,
                                archive_path=self.archive)
        with self.cutover_unauthorized(), self.assertRaises(PageLedgerError) as caught:
            migrate(db_path=self.old_db, root=self.root,
                    archive_path=self.tmp / "another.ndjson")
        self.assertIn("页账非空", str(caught.exception))

    def test_30_empty_old_db_zero_rows(self) -> None:
        empty_db = self.tmp / "empty.sqlite"
        pol = ledgerdb.load_policy()
        conn = ledgerdb.connect(empty_db, pol)
        try:
            ledgerdb.init_db(conn)
        finally:
            conn.close()
        root2 = self.tmp / "pageroot-empty"
        result = self.authorized_migrate(
            db_path=empty_db, root=root2,
            archive_path=self.tmp / "empty-archive.ndjson")
        self.assertEqual(result["rows"], 0)
        self.assertEqual(self.tmp.joinpath("empty-archive.ndjson").read_bytes(), b"")
        self.assertEqual(result["archive_root"],
                         "ar:" + hashlib.sha256(b"").hexdigest())
        self.assertEqual(result["genesis"]["public"]["archive_page_count"], 0)

    def test_31_same_archive_bytes_reused_on_new_root(self) -> None:
        self.authorized_migrate(db_path=self.old_db, root=self.root,
                                archive_path=self.archive)
        before = self.archive.read_bytes()
        root2 = self.tmp / "pageroot-2"
        result = self.authorized_migrate(
            db_path=self.old_db, root=root2,
            archive_path=self.archive)  # 同字节档案＝幂等复用
        self.assertEqual(self.archive.read_bytes(), before)
        self.assertEqual(result["genesis"]["parents"], [])

    def test_32_conflicting_archive_bytes_refused(self) -> None:
        self.archive.parent.mkdir(parents=True, exist_ok=True)
        self.archive.write_text("不是本库的档案\n", encoding="utf-8")
        with self.cutover_unauthorized(), self.assertRaises(PageLedgerError) as caught:
            migrate(db_path=self.old_db, root=self.root,
                    archive_path=self.archive)
        self.assertIn("档案已存在且字节不同", str(caught.exception))
        self.assertFalse(self.root.joinpath("pages").exists(), "拒迁不落页")

    def test_40_missing_old_db_refused(self) -> None:
        with self.cutover_unauthorized(), self.assertRaises(PageLedgerError) as caught:
            migrate(db_path=self.tmp / "nope.sqlite", root=self.root,
                    archive_path=self.archive)
        self.assertIn("旧库缺件", str(caught.exception))


class MigrateCli(MigrateBase):
    """型七：CLI 面（绿 0／拒迁红 1／缺参 2）。"""

    @mock.patch.dict(os.environ, {"SIH_LEDGER_CUTOVER_AUTHORIZED": "1"})
    def test_50_cli_migrate_ok_then_nonempty_red(self) -> None:
        code, detail = run_cli(["migrate", "--db", str(self.old_db),
                                "--root", str(self.root),
                                "--archive", str(self.archive)])
        self.assertEqual(code, 0, detail)
        self.assertEqual(detail["status"], "ok")
        self.assertEqual(detail["detail"]["rows"], 7)
        self.assertTrue(detail["detail"]["genesis"].startswith("pg:"))

        code, detail = run_cli(["migrate", "--db", str(self.old_db),
                                "--root", str(self.root),
                                "--archive", str(self.tmp / "again.ndjson")])
        self.assertEqual(code, 1, detail)
        self.assertEqual(detail["status"], "red")
        self.assertTrue(any("页账非空" in p for p in detail["detail"]["problems"]),
                        detail)

    def test_51_cli_migrate_missing_args_usage(self) -> None:
        code, detail = run_cli(["migrate", "--db", str(self.old_db),
                                "--root", str(self.root)])
        self.assertEqual(code, 2, detail)
        self.assertEqual(detail["status"], "usage")


if __name__ == "__main__":
    unittest.main()

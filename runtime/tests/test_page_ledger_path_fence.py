#!/usr/bin/env python3
"""迁移／冻结写入路径护栏考题（test_page_ledger_path_fence）。

migrate／freeze 路径护栏各拒一次，并在拒绝前后对整棵临时目录做名称／类型／mtime／
字节快照，确保锁、索引 WAL/SHM、临时件与档案均零新增写；freeze 面覆盖缺省库、
缺省档案、缺省目录子路径／符号链接／相对路径与非空页根；另验授权放行与空根临时演练免授权。
生产缺省库路径由临时 policy 注入，测试不接触真实用户目录。临时根由
SIH_TEST_TMP_ROOT 指定；缺省落在仓旁 final-audit/fix-tmp 下以本测试文件命名的子目录。
"""
from __future__ import annotations

import contextlib
import copy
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


import ledgerdb  # noqa: E402
from page_ledger import cli  # noqa: E402
from page_ledger.fence import AUTH_ENV  # noqa: E402
from page_ledger.index import PageIndex  # noqa: E402
from page_ledger.migrate import migrate  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))

DEFAULT_FIX_TMP = (REPO.parent / "experiments" / "rigs" / "ledger-migration-rehearsal"
                   / "final-audit" / "fix-tmp" / Path(__file__).name)
FIX_TMP = Path(os.environ.get("SIH_TEST_TMP_ROOT", DEFAULT_FIX_TMP)).expanduser().resolve()
TS = "2026-12-06T00:00:00Z"


def run_cli(argv: list[str]) -> tuple[int, dict]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = cli.main(argv)
    lines = [line for line in out.getvalue().splitlines() if line.strip()]
    return code, json.loads(lines[-1])


def snapshot(root: Path) -> dict:
    """整棵目录树快照：含隐藏项、目录 mtime、文件字节与侧车临时件。"""
    if not root.exists():
        return {".": ("missing",)}
    result = {".": ("dir", root.stat().st_mtime_ns)}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        stat = path.lstat()
        if path.is_symlink():
            result[rel] = ("symlink", os.readlink(path), stat.st_mtime_ns)
        elif path.is_dir():
            result[rel] = ("dir", stat.st_mtime_ns)
        else:
            result[rel] = ("file", stat.st_size, stat.st_mtime_ns, path.read_bytes())
    return result


class PageLedgerPathFence(unittest.TestCase):
    def setUp(self) -> None:
        FIX_TMP.mkdir(parents=True, exist_ok=True)
        self.tmp = Path(tempfile.mkdtemp(prefix="page-ledger-fence-", dir=FIX_TMP))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.old_db = self.tmp / "old.sqlite"
        self.default_db = self.tmp / "policy-default" / "ledger.sqlite"
        self.default_dir = self.default_db.parent
        self.root = self.tmp / "ledger"
        self.archive = self.tmp / "archive" / "epoch.ndjson"

        # 只把缺省生产库改指临时目录；其余流／链／页政策保持原样。
        self.policy = copy.deepcopy(ledgerdb.load_policy())
        self.policy["db"]["default_path"] = str(self.default_db)
        policy_patch = mock.patch(
            "page_ledger.fence.ledgerdb.load_policy", return_value=self.policy)
        policy_patch.start()
        self.addCleanup(policy_patch.stop)
        env_patch = mock.patch.dict(os.environ, {
            "SIH_LEDGER_DB": str(self.tmp / "fence.sqlite"),
            "SIH_LEDGER_HOME": str(self.tmp / "home"),
        })
        env_patch.start()
        self.addCleanup(env_patch.stop)
        os.environ.pop(AUTH_ENV, None)

    def seed_db(self, path: Path) -> None:
        # 仅在造料窗口显式授权；退出即恢复，后续拒写快照仍按未授权环境取。
        with mock.patch.dict(os.environ, {"SIH_LEDGER_WRITE_AUTHORIZED": "1"}):
            conn = ledgerdb.connect(path, self.policy)
            try:
                ledgerdb.init_db(conn)
                ledgerdb.append_event(
                    conn, "gate", "gate_run", "c1",
                    {"ts": TS, "commit": "c1", "dirty": False,
                     "gates": {"自检": "ok"}, "gates_sha": "gs1"},
                    ts=TS, policy=self.policy)
                ledgerdb.append_event(
                    conn, "lease", "sealed", "ls1",
                    {"ts": TS, "lease_id": "ls1", "event": "sealed"},
                    ts=TS, policy=self.policy)
                ledgerdb.append_event(
                    conn, "taskbook-runs", "dispatched", "r1",
                    {"ts": TS, "run_id": "r1", "event": "dispatched"},
                    ts=TS, policy=self.policy)
            finally:
                conn.close()

    def prepare_root(self, db_path: Path | None = None) -> None:
        migrate(db_path=db_path or self.old_db, root=self.root,
                archive_path=self.archive, policy=self.policy)

    def hold_db_open(self, db_path: Path):
        """保持一条授权写连接，使真实 WAL/SHM 在只读对表前后都在场。"""
        with mock.patch.dict(os.environ, {"SIH_LEDGER_WRITE_AUTHORIZED": "1"}):
            conn = ledgerdb.connect(db_path, self.policy)
            conn.execute("SELECT COUNT(*) FROM events").fetchone()
        self.addCleanup(conn.close)
        return conn

    @staticmethod
    def sqlite_file_bytes(db_path: Path) -> dict[str, bytes | None]:
        return {
            suffix: (Path(str(db_path) + suffix).read_bytes()
                     if Path(str(db_path) + suffix).is_file() else None)
            for suffix in ("", "-wal", "-shm")
        }

    def freeze_root(self, db_path: Path) -> dict:
        archive = self.tmp / "cutover.ndjson"
        with mock.patch.dict(os.environ, {AUTH_ENV: "1"}):
            code, detail = run_cli([
                "freeze", "--db", str(db_path), "--root", str(self.root),
                "--archive", str(archive), "--by", "moc",
            ])
        self.assertEqual(code, 0, detail)
        return detail

    def assert_rejected_without_writes(self, argv: list[str], needle: str) -> dict:
        before = snapshot(self.tmp)
        code, detail = run_cli(argv)
        after = snapshot(self.tmp)
        self.assertEqual(code, 1, detail)
        self.assertTrue(any(needle in problem for problem in detail["detail"]["problems"]),
                        detail)
        self.assertTrue(any(AUTH_ENV in problem for problem in detail["detail"]["problems"]),
                        detail)
        self.assertEqual(after, before, "拒绝后整棵目录树发生新增写")
        return detail

    def test_01_nonempty_root_migrate_rejected_without_writes(self) -> None:
        self.seed_db(self.old_db)
        self.prepare_root()
        index = PageIndex(self.root / "index.sqlite")
        self.addCleanup(index.close)
        index.count()  # 保持连接，快照覆盖真实索引 WAL/SHM。
        self.assertTrue((self.root / "index.sqlite-wal").is_file())
        self.assertTrue((self.root / "index.sqlite-shm").is_file())
        (self.root / ".emit-lock").write_bytes(b"lock")
        (self.root / ".fence.tmp").write_bytes(b"tmp")
        self.assert_rejected_without_writes([
            "migrate", "--db", str(self.old_db), "--root", str(self.root),
            "--archive", str(self.tmp / "again.ndjson"),
        ], "页根非空")

    def test_02_archive_under_default_directory_rejected_without_writes(self) -> None:
        self.seed_db(self.old_db)
        archive = self.default_dir / "archive" / "epoch.ndjson"
        self.assert_rejected_without_writes([
            "migrate", "--db", str(self.old_db), "--root", str(self.root),
            "--archive", str(archive),
        ], "档案落在旧库缺省目录之下")

    def test_03_freeze_default_db_rejected_without_writes(self) -> None:
        self.seed_db(self.default_db)
        # 仅造料窗口授权缺省库迁移；负例仍在未授权环境执行。
        with mock.patch.dict(os.environ, {AUTH_ENV: "1"}):
            self.prepare_root(self.default_db)
        self.assertNotIn(AUTH_ENV, os.environ)
        self.assert_rejected_without_writes([
            "freeze", "--db", str(self.default_db), "--root", str(self.root),
            "--archive", str(self.tmp / "freeze.ndjson"), "--by", "moc",
        ], "--db 指向缺省生产库")

    def test_04_authorized_nonempty_root_freeze_allowed(self) -> None:
        self.seed_db(self.old_db)
        self.prepare_root()
        with mock.patch.dict(os.environ, {AUTH_ENV: "1"}):
            code, detail = run_cli([
                "freeze", "--db", str(self.old_db), "--root", str(self.root),
                "--archive", str(self.tmp / "freeze.ndjson"), "--by", "moc",
            ])
        self.assertEqual(code, 0, detail)
        self.assertTrue((self.tmp / "freeze.ndjson").is_file())
        self.assertTrue(str(detail["detail"]["cutover"]).startswith("pg:"))

    def test_05_authorized_default_directory_archive_allowed(self) -> None:
        self.seed_db(self.old_db)
        archive = self.default_dir / "archive" / "epoch.ndjson"
        with mock.patch.dict(os.environ, {AUTH_ENV: "1"}):
            code, detail = run_cli([
                "migrate", "--db", str(self.old_db), "--root", str(self.root),
                "--archive", str(archive),
            ])
        self.assertEqual(code, 0, detail)
        self.assertTrue(archive.is_file())

    def test_06_authorized_default_db_allowed(self) -> None:
        self.seed_db(self.default_db)
        with mock.patch.dict(os.environ, {AUTH_ENV: "1"}):
            code, detail = run_cli([
                "migrate", "--db", str(self.default_db), "--root", str(self.root),
                "--archive", str(self.tmp / "archive" / "epoch.ndjson"),
            ])
        self.assertEqual(code, 0, detail)

    def test_07_temp_empty_root_rehearsal_needs_no_authorization(self) -> None:
        self.seed_db(self.old_db)
        self.root.mkdir()
        code, detail = run_cli([
            "migrate", "--db", str(self.old_db), "--root", str(self.root),
            "--archive", str(self.archive),
        ])
        self.assertEqual(code, 0, detail)
        self.assertTrue((self.root / "index.sqlite").is_file())

    def test_08_freeze_default_archive_rejected_without_writes(self) -> None:
        # 旧库位于缺省库目录时，freeze 不传 --archive 的缺省落点也在该目录下。
        db = self.default_dir / "old.sqlite"
        self.seed_db(db)
        self.prepare_root(db)
        self.assert_rejected_without_writes([
            "freeze", "--db", str(db), "--root", str(self.root), "--by", "moc",
        ], "档案落在旧库缺省目录之下")

    def test_09_freeze_archive_default_directory_child_rejected_without_writes(self) -> None:
        self.seed_db(self.old_db)
        self.prepare_root()
        archive = self.default_dir / "nested" / "epoch.ndjson"
        self.assert_rejected_without_writes([
            "freeze", "--db", str(self.old_db), "--root", str(self.root),
            "--archive", str(archive), "--by", "moc",
        ], "档案落在旧库缺省目录之下")

    def test_10_freeze_archive_default_directory_symlink_rejected_without_writes(self) -> None:
        self.seed_db(self.old_db)
        self.prepare_root()
        self.default_dir.mkdir(parents=True, exist_ok=True)
        link = self.tmp / "default-dir-link"
        link.symlink_to(self.default_dir, target_is_directory=True)
        self.assertTrue(link.is_symlink())
        self.assert_rejected_without_writes([
            "freeze", "--db", str(self.old_db), "--root", str(self.root),
            "--archive", str(link / "epoch.ndjson"), "--by", "moc",
        ], "档案落在旧库缺省目录之下")

    def test_11_freeze_archive_default_directory_relative_rejected_without_writes(self) -> None:
        self.seed_db(self.old_db)
        self.prepare_root()
        archive = self.default_dir / "relative" / "epoch.ndjson"
        relative_archive = os.path.relpath(archive, Path.cwd())
        self.assertFalse(Path(relative_archive).is_absolute())
        self.assert_rejected_without_writes([
            "freeze", "--db", str(self.old_db), "--root", str(self.root),
            "--archive", relative_archive, "--by", "moc",
        ], "档案落在旧库缺省目录之下")

    def test_12_freeze_nonempty_root_rejected_without_writes(self) -> None:
        self.seed_db(self.old_db)
        self.prepare_root()
        index = PageIndex(self.root / "index.sqlite")
        self.addCleanup(index.close)
        index.count()  # 保持连接，快照覆盖真实索引 WAL/SHM。
        self.assertTrue((self.root / "index.sqlite-wal").is_file())
        self.assertTrue((self.root / "index.sqlite-shm").is_file())
        (self.root / ".emit-lock").write_bytes(b"lock")
        (self.root / ".fence.tmp").write_bytes(b"tmp")
        self.assert_rejected_without_writes([
            "freeze", "--db", str(self.old_db), "--root", str(self.root),
            "--archive", str(self.tmp / "freeze.ndjson"), "--by", "moc",
        ], "页根非空")

    def test_13_retire_old_unauthorized_rejected_without_writes(self) -> None:
        self.seed_db(self.old_db)
        self.prepare_root()
        self.freeze_root(self.old_db)
        marker = Path(str(self.old_db) + ".retired")
        self.assertFalse(marker.exists())
        self.assert_rejected_without_writes([
            "retire-old", "--db", str(self.old_db), "--root", str(self.root),
        ], "页根非空")
        self.assertFalse(marker.exists())

    def test_14_reconcile_default_db_read_only_without_write_authorization(self) -> None:
        self.seed_db(self.default_db)
        self.hold_db_open(self.default_db)
        self.assertTrue(Path(str(self.default_db) + "-wal").is_file())
        self.assertTrue(Path(str(self.default_db) + "-shm").is_file())
        # 仅造料窗口授权缺省库迁移；reconcile 仍按未授权只读面验证。
        with mock.patch.dict(os.environ, {AUTH_ENV: "1"}):
            self.prepare_root(self.default_db)
        self.freeze_root(self.default_db)
        self.assertNotIn(AUTH_ENV, os.environ)
        self.assertNotIn("SIH_LEDGER_WRITE_AUTHORIZED", os.environ)
        before = self.sqlite_file_bytes(self.default_db)
        code, detail = run_cli([
            "reconcile", "--root", str(self.root), "--db", str(self.default_db),
            "--archive", str(self.archive),
            "--archive", str(self.tmp / "cutover.ndjson"),
        ])
        self.assertEqual(code, 0, detail)
        self.assertEqual(self.sqlite_file_bytes(self.default_db), before)

    def test_15_retire_default_db_read_only_without_write_authorization(self) -> None:
        self.seed_db(self.default_db)
        self.hold_db_open(self.default_db)
        self.assertTrue(Path(str(self.default_db) + "-wal").is_file())
        self.assertTrue(Path(str(self.default_db) + "-shm").is_file())
        # 仅造料窗口授权缺省库迁移；退役授权只包住命令本身。
        with mock.patch.dict(os.environ, {AUTH_ENV: "1"}):
            self.prepare_root(self.default_db)
        self.freeze_root(self.default_db)
        self.assertNotIn(AUTH_ENV, os.environ)
        self.assertNotIn("SIH_LEDGER_WRITE_AUTHORIZED", os.environ)
        before = self.sqlite_file_bytes(self.default_db)
        with mock.patch.dict(os.environ, {AUTH_ENV: "1"}):
            code, detail = run_cli([
                "retire-old", "--db", str(self.default_db), "--root", str(self.root),
            ])
        self.assertEqual(code, 0, detail)
        self.assertTrue(Path(str(self.default_db) + ".retired").is_file())
        self.assertEqual(self.sqlite_file_bytes(self.default_db), before)

    def test_16_missing_events_table_fails_closed_without_creating_it(self) -> None:
        empty = self.tmp / "missing-events.sqlite"
        conn = sqlite3.connect(empty)
        try:
            conn.execute("CREATE TABLE marker (value TEXT)")
            conn.commit()
        finally:
            conn.close()
        before = empty.read_bytes()
        with self.assertRaisesRegex(ledgerdb.LedgerError, "缺表或坏库.*no such table"):
            cli._db_stream_rows(
                empty, "gate", cli._stream_face_keys(self.policy, "gate"))
        self.assertEqual(empty.read_bytes(), before)
        check = sqlite3.connect(empty)
        try:
            tables = {row[0] for row in check.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
        finally:
            check.close()
        self.assertEqual(tables, {"marker"})


if __name__ == "__main__":
    unittest.main()

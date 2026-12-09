#!/usr/bin/env python3
"""旧账生产库红停拒写闸考题面（test_ledgerdb_redstop_fence）。

生产缺省库一律由本件注入的临时 policy 冒充；未授权负例显式删除授权变量，
并断言主库字节不变。临时根由 SIH_TEST_TMP_ROOT 指定；缺省落在仓旁
final-audit/fix-tmp 下以本测试文件命名的子目录。
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import ledgerdb  # noqa: E402
from ledgerdb import (  # noqa: E402
    LedgerError, append_event, connect, count_events, import_legacy, init_db,
    iter_events, load_policy, verify_chain,
)

DEFAULT_FIX_TMP = (REPO.parent / "experiments" / "rigs" / "ledger-migration-rehearsal"
                   / "final-audit" / "fix-tmp" / Path(__file__).name)
FIX_TMP = Path(os.environ.get("SIH_TEST_TMP_ROOT", DEFAULT_FIX_TMP)).expanduser().resolve()
FENCE_ERROR = "生产库红停未授权写"


class RedStopFenceTest(unittest.TestCase):
    def setUp(self) -> None:
        FIX_TMP.mkdir(parents=True, exist_ok=True)
        self.tmp_ctx = tempfile.TemporaryDirectory(prefix="redstop-", dir=FIX_TMP)
        self.addCleanup(self.tmp_ctx.cleanup)
        self.tmp = Path(self.tmp_ctx.name)
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.production = self.home / "production.sqlite"
        self.legacy = self.tmp / "legacy.ndjson"
        self.legacy.write_text("", encoding="utf-8")
        self.policy_path = self.tmp / "ledger-policy.toml"
        self.policy_path.write_text(
            "[db]\n"
            'path_env = "SIH_LEDGER_DB"\n'
            'default_path = "~/production.sqlite"\n'
            'journal_mode = "delete"\n'
            "busy_timeout_ms = 5000\n\n"
            "[chain]\n"
            'genesis = "GENESIS-LEDGER"\n'
            'algorithm = "sha256"\n\n'
            "[streams.gate]\n"
            f"legacy_path = {json.dumps(str(self.legacy))}\n"
            'kind_key = ""\n'
            'default_kind = "gate_run"\n'
            'entity_key = "commit"\n',
            encoding="utf-8",
        )
        self.env_patch = patch.dict(os.environ, {"HOME": str(self.home)}, clear=False)
        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)
        os.environ.pop("SIH_LEDGER_DB", None)
        os.environ.pop("SIH_LEDGER_WRITE_AUTHORIZED", None)
        self.policy = load_policy(self.policy_path)

    def _seed_production(self) -> None:
        os.environ["SIH_LEDGER_WRITE_AUTHORIZED"] = "1"
        conn = connect(None, self.policy)
        try:
            init_db(conn)
            append_event(conn, "gate", "gate_run", "seed", {"seed": True},
                         ts="2026-12-06T00:00:00Z", policy=self.policy)
        finally:
            conn.close()
        os.environ.pop("SIH_LEDGER_WRITE_AUTHORIZED", None)

    def test_01_unauthorized_append_refused_and_bytes_unchanged(self):
        self._seed_production()
        before = self.production.read_bytes()
        conn = connect(None, self.policy)
        self.addCleanup(conn.close)
        self.assertEqual(conn.execute("PRAGMA query_only").fetchone()[0], 1)
        self.assertEqual(count_events(conn, "gate"), 1)
        with self.assertRaisesRegex(LedgerError, FENCE_ERROR):
            append_event(conn, "gate", "gate_run", "blocked", {"blocked": True},
                         policy=self.policy)
        self.assertEqual(self.production.read_bytes(), before)
        self.assertEqual(count_events(conn, "gate"), 1)

    def test_02_authorized_append_writes(self):
        self._seed_production()
        os.environ["SIH_LEDGER_WRITE_AUTHORIZED"] = "1"
        conn = connect(None, self.policy)
        self.addCleanup(conn.close)
        append_event(conn, "gate", "gate_run", "allowed", {"allowed": True},
                     ts="2026-12-06T00:00:01Z", policy=self.policy)
        self.assertEqual(count_events(conn, "gate"), 2)
        self.assertEqual(verify_chain(conn, "gate", self.policy), [])

    def test_03_explicit_relative_and_env_same_default_are_refused(self):
        self._seed_production()
        before = self.production.read_bytes()
        relative = os.path.relpath(self.production, Path.cwd())
        cases = (
            ("explicit-absolute", str(self.production), None),
            ("explicit-relative", relative, None),
            ("env-absolute", None, str(self.production)),
            ("env-tilde", None, "~/production.sqlite"),
        )
        for name, explicit, env_value in cases:
            with self.subTest(name=name):
                os.environ.pop("SIH_LEDGER_DB", None)
                if env_value is not None:
                    os.environ["SIH_LEDGER_DB"] = env_value
                conn = connect(explicit, self.policy)
                try:
                    with self.assertRaisesRegex(LedgerError, FENCE_ERROR):
                        append_event(conn, "gate", "gate_run", name, {"name": name},
                                     policy=self.policy)
                finally:
                    conn.close()
                self.assertEqual(self.production.read_bytes(), before)

    def test_04_nondefault_temp_database_remains_writable(self):
        other = self.tmp / "other.sqlite"
        os.environ["SIH_LEDGER_DB"] = str(other)
        conn = connect(None, self.policy)
        self.addCleanup(conn.close)
        init_db(conn)
        append_event(conn, "gate", "gate_run", "other", {"other": True}, policy=self.policy)
        self.assertEqual(count_events(conn, "gate"), 1)
        self.assertEqual([row["entity_key"] for row in iter_events(conn, "gate")], ["other"])

    def test_05_init_and_direct_sql_writes_named_as_redstop(self):
        """只读连接上：写路径 init_db **仍**红停（写闸不松开），直接 SQL 写**也**红停。

        R97.5② 放开的是**读**（读路径用 init_db(for_write=False) 只核验结构在位），
        不是写闸本身——写闸照旧「生产库红停未授权写」。
        """
        self._seed_production()
        conn = connect(None, self.policy)
        self.addCleanup(conn.close)
        # 写路径：只读连接上 init_db 仍红停（写闸不因「只读核验」而松开；R97.5② 放开的是读）。
        with self.assertRaisesRegex(LedgerError, FENCE_ERROR):
            init_db(conn)
        with self.assertRaisesRegex(LedgerError, FENCE_ERROR):
            conn.execute("CREATE TABLE bypass_attempt (x INTEGER)")

    def test_06_verify_read_path_still_works(self):
        self._seed_production()
        output = io.StringIO()
        with patch.object(ledgerdb, "load_policy", return_value=self.policy):
            with contextlib.redirect_stdout(output):
                rc = ledgerdb.main(["verify", "--stream", "gate"])
        self.assertEqual(rc, 0, output.getvalue())
        self.assertIn('"ok":true', output.getvalue())

    def test_07_revoked_authorization_blocks_open_connection(self):
        self.legacy.write_text('{"legacy_after_revoke": true}\n', encoding="utf-8")
        self._seed_production()
        os.environ["SIH_LEDGER_WRITE_AUTHORIZED"] = "1"
        conn = connect(None, self.policy)
        self.addCleanup(conn.close)
        append_event(conn, "gate", "gate_run", "before-revoke", {"allowed": True},
                     ts="2026-12-06T00:00:02Z", policy=self.policy)
        self.assertEqual(count_events(conn, "gate"), 2)
        before = self.production.read_bytes()

        os.environ.pop("SIH_LEDGER_WRITE_AUTHORIZED", None)
        with self.assertRaisesRegex(LedgerError, FENCE_ERROR):
            append_event(conn, "gate", "gate_run", "after-revoke", {"blocked": True},
                         ts="2026-12-06T00:00:03Z", policy=self.policy)
        with self.assertRaisesRegex(LedgerError, FENCE_ERROR):
            conn.execute(
                "INSERT INTO events (ts,stream,kind,entity_key,payload,prev_hash,hash,"
                "origin,legacy_line,dedup_key) VALUES (?,?,?,?,?,?,?,?,?,?)",
                ("2026-12-06T00:00:03Z", "gate", "gate_run", "direct-after-revoke",
                 '{"blocked":true}', "GENESIS-LEDGER", "0" * 64, "live", None,
                 "direct:after-revoke"),
            )
        with self.assertRaisesRegex(LedgerError, FENCE_ERROR):
            conn.execute("PRAGMA journal_mode=WAL")
        with self.assertRaisesRegex(LedgerError, FENCE_ERROR):
            import_legacy(conn, "gate", self.legacy, self.policy)
        self.assertEqual(self.production.read_bytes(), before)
        self.assertEqual(count_events(conn, "gate"), 2)
        self.assertEqual(verify_chain(conn, "gate", self.policy), [])

    def _independent_marker_count(self, marker: str) -> int:
        """绕过 ledgerdb 连接与授权逻辑，独立重开同一文件核对落行。"""
        raw = ledgerdb._NATIVE_CONNECT(str(self.production))
        try:
            return int(raw.execute(
                "SELECT COUNT(*) FROM events WHERE entity_key=?", (marker,)
            ).fetchone()[0])
        finally:
            raw.close()

    def test_08_backup_default_target_after_revoke_refused(self):
        self._seed_production()
        os.environ["SIH_LEDGER_WRITE_AUTHORIZED"] = "1"
        conn = connect(None, self.policy)
        self.addCleanup(conn.close)
        source_path = self.tmp / "backup-source.sqlite"
        source = sqlite3.connect(str(source_path), isolation_level=None)
        self.addCleanup(source.close)
        source.execute(
            "CREATE TABLE events (seq INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, stream TEXT, "
            "kind TEXT, entity_key TEXT, payload TEXT, prev_hash TEXT, hash TEXT, origin TEXT, "
            "legacy_line INTEGER, dedup_key TEXT)"
        )
        source.execute(
            "INSERT INTO events(ts,stream,kind,entity_key,payload,prev_hash,hash,origin,"
            "legacy_line,dedup_key) VALUES (?,?,?,?,?,?,?,?,?,?)",
            ("2026-12-06T00:00:03Z", "gate", "gate_run", "backup-after-revoke", "{}",
             "GENESIS-LEDGER", "1" * 64, "live", None, None),
        )
        before = self.production.read_bytes()
        os.environ.pop("SIH_LEDGER_WRITE_AUTHORIZED", None)
        with self.assertRaisesRegex(LedgerError, FENCE_ERROR):
            source.backup(conn)
        self.assertEqual(self.production.read_bytes(), before)
        self.assertEqual(self._independent_marker_count("backup-after-revoke"), 0)
        self.assertEqual(self._independent_marker_count("seed"), 1)

    def test_09_queued_insert_commit_after_revoke_refused_and_rolled_back(self):
        self._seed_production()
        os.environ["SIH_LEDGER_WRITE_AUTHORIZED"] = "1"
        conn = connect(None, self.policy)
        self.addCleanup(conn.close)
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            "INSERT INTO events (ts,stream,kind,entity_key,payload,prev_hash,hash,"
            "origin,legacy_line,dedup_key) VALUES (?,?,?,?,?,?,?,?,?,?)",
            ("2026-12-06T00:00:04Z", "gate", "gate_run", "queued-after-revoke",
             '{"blocked":true}', "GENESIS-LEDGER", "0" * 64, "live", None,
             "queued:after-revoke"),
        )
        before = self.production.read_bytes()
        os.environ.pop("SIH_LEDGER_WRITE_AUTHORIZED", None)
        with self.assertRaisesRegex(LedgerError, FENCE_ERROR):
            conn.execute("COMMIT")
        self.assertFalse(conn.in_transaction)
        self.assertEqual(self.production.read_bytes(), before)
        self.assertEqual(self._independent_marker_count("queued-after-revoke"), 0)
        self.assertEqual(self._independent_marker_count("seed"), 1)

    def test_10_post_import_ordinary_connect_unauthorized_insert_refused(self):
        self._seed_production()
        before = self.production.read_bytes()
        conn = sqlite3.connect(str(self.production))
        self.addCleanup(conn.close)
        self.assertTrue(conn._sih_ledger_write_authorization_required)
        with self.assertRaisesRegex(LedgerError, FENCE_ERROR):
            conn.execute("INSERT INTO events(ts,stream,kind,entity_key,payload,prev_hash,hash,"
                         "origin,legacy_line,dedup_key) VALUES (?,?,?,?,?,?,?,?,?,?)",
                         ("2026-12-06T00:00:05Z", "gate", "gate_run", "ordinary-no-auth", "{}",
                          "GENESIS-LEDGER", "0" * 64, "live", None, None))
        self.assertFalse(conn.in_transaction)
        self.assertEqual(self.production.read_bytes(), before)
        self.assertEqual(self._independent_marker_count("ordinary-no-auth"), 0)

    def test_11_ordinary_connect_path_aliases_all_fenced(self):
        self._seed_production()
        before = self.production.read_bytes()
        link = self.tmp / "default-link.sqlite"
        link.symlink_to(self.production)
        cases = (
            ("absolute", str(self.production), False),
            ("pathlike", self.production, False),
            ("relative", os.path.relpath(self.production, Path.cwd()), False),
            ("symlink", str(link), False),
            ("uri", self.production.as_uri() + "?mode=rw", True),
            ("relative-uri", "file:" + os.path.relpath(self.production, Path.cwd()) + "?mode=rw", True),
        )
        for name, target, uri in cases:
            with self.subTest(name=name):
                conn = sqlite3.connect(target, uri=uri)
                try:
                    self.assertTrue(conn._sih_ledger_write_authorization_required)
                    with self.assertRaisesRegex(LedgerError, FENCE_ERROR):
                        conn.execute("INSERT INTO events(ts,stream,kind,entity_key,payload,prev_hash,"
                                     "hash,origin,legacy_line,dedup_key) VALUES (?,?,?,?,?,?,?,?,?,?)",
                                     ("2026-12-06T00:00:05Z", "gate", "gate_run", name, "{}",
                                      "GENESIS-LEDGER", "0" * 64, "live", None, None))
                finally:
                    conn.close()
                self.assertEqual(self.production.read_bytes(), before)

    def test_12_ordinary_backup_target_unauthorized_refused(self):
        self._seed_production()
        target = sqlite3.connect(str(self.production))
        self.addCleanup(target.close)
        source = sqlite3.connect(str(self.tmp / "ordinary-backup-source.sqlite"))
        self.addCleanup(source.close)
        source.execute("CREATE TABLE marker(value TEXT)")
        source.execute("INSERT INTO marker VALUES ('ordinary-backup-no-auth')")
        source.commit()
        before = self.production.read_bytes()
        with self.assertRaisesRegex(LedgerError, FENCE_ERROR):
            source.backup(target)
        self.assertEqual(self.production.read_bytes(), before)
        self.assertEqual(self._independent_marker_count("ordinary-backup-no-auth"), 0)

    def test_13_ordinary_queued_commit_after_revoke_refused(self):
        self._seed_production()
        os.environ["SIH_LEDGER_WRITE_AUTHORIZED"] = "1"
        conn = sqlite3.connect(str(self.production))
        self.addCleanup(conn.close)
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("INSERT INTO events(ts,stream,kind,entity_key,payload,prev_hash,hash,origin,"
                     "legacy_line,dedup_key) VALUES (?,?,?,?,?,?,?,?,?,?)",
                     ("2026-12-06T00:00:06Z", "gate", "gate_run", "ordinary-queued-no-auth", "{}",
                      "GENESIS-LEDGER", "0" * 64, "live", None, "ordinary-queued-no-auth"))
        before = self.production.read_bytes()
        os.environ.pop("SIH_LEDGER_WRITE_AUTHORIZED", None)
        with self.assertRaisesRegex(LedgerError, FENCE_ERROR):
            conn.execute("COMMIT")
        self.assertFalse(conn.in_transaction)
        self.assertEqual(self.production.read_bytes(), before)
        self.assertEqual(self._independent_marker_count("ordinary-queued-no-auth"), 0)
        self.assertEqual(self._independent_marker_count("seed"), 1)

    def test_14_real_backup_progress_revoke_aborts_without_rows_or_byte_change(self):
        self._seed_production()
        os.environ["SIH_LEDGER_WRITE_AUTHORIZED"] = "1"
        target = connect(None, self.policy)
        self.addCleanup(target.close)
        source = sqlite3.connect(str(self.tmp / "progress-revoke-source.sqlite"),
                                 isolation_level=None)
        self.addCleanup(source.close)
        source.execute("CREATE TABLE events(seq INTEGER PRIMARY KEY, value TEXT)")
        source.executemany("INSERT INTO events(value) VALUES (?)",
                           [(f"blocked-{i:04d}-" + "x" * 4096,) for i in range(256)])
        before = self.production.read_bytes()
        before_count = count_events(target, "gate")
        progress_calls = []

        def revoke(status, remaining, total):
            progress_calls.append((status, remaining, total))
            os.environ.pop("SIH_LEDGER_WRITE_AUTHORIZED", None)
            return None

        with self.assertRaisesRegex(LedgerError, FENCE_ERROR):
            source.backup(target, pages=1, progress=revoke)

        self.assertTrue(progress_calls)
        self.assertNotIn("SIH_LEDGER_WRITE_AUTHORIZED", os.environ)
        raw = ledgerdb._NATIVE_CONNECT(str(self.production))
        try:
            self.assertEqual(raw.execute("SELECT COUNT(*) FROM events").fetchone()[0],
                             before_count)
            self.assertEqual(raw.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        finally:
            raw.close()
        self.assertEqual(self.production.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()

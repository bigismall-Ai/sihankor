#!/usr/bin/env python3
"""B26 recovery-generation review regressions (isolated, single-process).

By default this review loads the integration tree itself.  Set
SIH_B26_LEDGER_ROOT to review another tree with the same recovery-generation API.
No production path, gate, signoff, or source-tree file is written.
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

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）

REPO = boot.repo_root(Path(__file__))
# 本件手工改（B020）：LEDGER_ROOT 是可 env 选树的数据锚（iii 类，SIH_B26_LEDGER_ROOT
# 指另一棵被审树）——不是找根，保持 env 优先语义原样；只把缺省 REPO 换登记形。
LEDGER_ROOT = Path(os.environ.get(
    "SIH_B26_LEDGER_ROOT", str(REPO)
)).expanduser().resolve()
_DEFAULT_TMP = Path(os.environ.get("TMPDIR") or tempfile.gettempdir()).expanduser()
FIX_TMP = Path(os.environ.get(
    "SIH_TEST_TMP_ROOT", str(_DEFAULT_TMP)
)).expanduser().resolve()
TS = "2026-12-06T00:00:00Z"

# Load code and page-ledger helpers from the same selected tree.  The selected
# root is read-only input; all databases, policies, archives and pages are tmp.
_SAVED_MODULES = {
    name: module for name, module in sys.modules.items()
    if name == "ledgerdb" or name == "ledgerdb_backup_guard"
    or name == "page_ledger" or name.startswith("page_ledger.")
}
_SAVED_CONNECT = sqlite3.connect
for _name in _SAVED_MODULES:
    sys.modules.pop(_name, None)
sys.path.insert(0, str(LEDGER_ROOT / "py"))

import ledgerdb  # noqa: E402
from page_ledger import cli as page_cli  # noqa: E402
from page_ledger.migrate import (  # noqa: E402
    _iter_rows,
    _write_archive,
    freeze,
    latest_cutover,
    migrate,
)
from page_ledger.policy import WATERMARK_KEYS, load_policy as load_page_policy  # noqa: E402
from page_ledger.store import PageStore  # noqa: E402


def tearDownModule() -> None:
    """Do not leak the selected module tree into other test modules."""
    for name in list(sys.modules):
        if (name == "ledgerdb" or name == "ledgerdb_backup_guard"
                or name == "page_ledger" or name.startswith("page_ledger.")):
            sys.modules.pop(name, None)
    sys.modules.update(_SAVED_MODULES)
    sqlite3.connect = _SAVED_CONNECT
    try:
        sys.path.remove(str(LEDGER_ROOT / "py"))
    except ValueError:
        pass


def run_page_cli(argv: list[str]) -> tuple[int, dict]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = page_cli.main(argv)
    lines = [line for line in out.getvalue().splitlines() if line.strip()]
    return code, json.loads(lines[-1])


class RecoveryGenerationReviewTest(unittest.TestCase):
    def setUp(self) -> None:
        FIX_TMP.mkdir(parents=True, exist_ok=True)
        self.tmp_ctx = tempfile.TemporaryDirectory(prefix="b26-recovery-", dir=FIX_TMP)
        self.addCleanup(self.tmp_ctx.cleanup)
        self.tmp = Path(self.tmp_ctx.name)
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.db = self.tmp / "ledger.sqlite"
        self.legacy = self.tmp / "legacy.ndjson"
        self.legacy.write_text("", encoding="utf-8")
        self.policy_path = self.tmp / "ledger-policy.toml"
        self.policy_path.write_text(self._policy_text(), encoding="utf-8")
        env = {
            "HOME": str(self.home),
            "TMPDIR": str(self.tmp),
            "SIH_LEDGER_HOME": str(self.tmp / "ledger-home"),
            "SIH_LEDGER_DB": str(self.db),
            "SIH_LEDGER_WRITE_AUTHORIZED": "1",
        }
        env_patch = patch.dict(os.environ, env, clear=False)
        env_patch.start()
        self.addCleanup(env_patch.stop)
        self.policy = ledgerdb.load_policy(self.policy_path)

    def _policy_text(self) -> str:
        streams = []
        for name in ("gate", "lease", "taskbook-runs", "signoffs"):
            streams.append(
                f"[streams.{name}]\n"
                f"legacy_path = {json.dumps(str(self.legacy))}\n"
                'kind_key = ""\n'
                'default_kind = "event"\n'
                'entity_key = "commit"\n'
            )
        return (
            "[db]\n"
            'path_env = "SIH_LEDGER_DB"\n'
            f"default_path = {json.dumps(str(self.db))}\n"
            'journal_mode = "delete"\n'
            "busy_timeout_ms = 5000\n\n"
            "[chain]\n"
            'genesis = "GENESIS-LEDGER"\n'
            'algorithm = "sha256"\n\n'
            + "\n".join(streams)
        )

    def open_db(self, path: Path | None = None):
        conn = ledgerdb.connect(path or self.db, self.policy)
        self.addCleanup(conn.close)
        ledgerdb.init_db(conn)
        return conn

    def _create_old_schema_db(self) -> None:
        """One old row at seq=1441, with sqlite_sequence=1443 (tail gap)."""
        raw = ledgerdb._NATIVE_CONNECT(str(self.db))
        try:
            raw.execute(
                "CREATE TABLE events ("
                "seq INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, stream TEXT NOT NULL,"
                "kind TEXT NOT NULL, entity_key TEXT NOT NULL DEFAULT '', payload TEXT NOT NULL,"
                "prev_hash TEXT NOT NULL, hash TEXT NOT NULL, origin TEXT NOT NULL DEFAULT 'live',"
                "legacy_line INTEGER, dedup_key TEXT)"
            )
            payload_text = ledgerdb.canonical_json({"old": True})
            row = {
                "stream": "gate", "kind": "event", "entity_key": "old",
                "payload": payload_text, "ts": TS, "origin": "live", "legacy_line": None,
            }
            digest = ledgerdb.compute_hash("GENESIS-LEDGER", row, "sha256")
            raw.execute(
                "INSERT INTO events (seq, ts, stream, kind, entity_key, payload, prev_hash, hash,"
                " origin, legacy_line, dedup_key) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (1441, TS, "gate", "event", "old", payload_text, "GENESIS-LEDGER",
                 digest, "live", None, None),
            )
            raw.execute("INSERT INTO sqlite_sequence(name, seq) VALUES ('events', 1443)")
            raw.commit()
        finally:
            raw.close()

    def test_01_old_bytes_generation_zero_high_water_and_rebuild(self) -> None:
        self._create_old_schema_db()
        old_archive = self.tmp / "old.ndjson"
        _write_archive(old_archive, _iter_rows(self.db))
        old_bytes = old_archive.read_bytes()

        conn = self.open_db()
        old = list(ledgerdb.iter_events(conn, "gate", include_generation=True))
        self.assertEqual(
            (old[0]["seq"], old[0]["recovery_generation"], old[0]["event_uid"]),
            (1441, 0, "g0:s1441"),
        )
        self.assertEqual(ledgerdb._read_state(conn)["seq_high_water"], 1443)
        self.assertEqual(ledgerdb.verify_chain(conn, "gate", self.policy), [])

        first = ledgerdb.recover_generation(conn, 1, 1443)
        self.assertEqual(ledgerdb.recover_generation(conn, 1, 1443), first)
        with self.assertRaisesRegex(ledgerdb.LedgerError, "代次回退"):
            ledgerdb.recover_generation(conn, 0, 1443)
        self.assertEqual(ledgerdb._read_state(conn), first)

        appended = ledgerdb.append_event(
            conn, "gate", "event", "after-restore", {"ok": True}, ts=TS,
            policy=self.policy, include_generation=True,
        )
        self.assertEqual(
            (appended["seq"], appended["recovery_generation"], appended["event_uid"]),
            (1444, 1, "g1:s1444"),
        )
        mixed_archive = self.tmp / "mixed.ndjson"
        _write_archive(mixed_archive, _iter_rows(self.db))
        mixed_bytes = mixed_archive.read_bytes()
        self.assertTrue(mixed_bytes.startswith(old_bytes))
        records = [json.loads(line) for line in mixed_bytes.splitlines()]
        self.assertNotIn("recovery_generation", records[0])
        self.assertEqual(records[-1]["recovery_generation"], 1)
        self.assertNotIn("event_uid", records[-1])

        rebuilt = self.open_db(self.tmp / "rebuilt.sqlite")
        result = ledgerdb.import_archive(rebuilt, mixed_archive, self.policy)
        self.assertEqual((result["max_seq"], result["current_generation"]), (1444, 1))
        got = list(ledgerdb.iter_events(rebuilt, "gate", include_generation=True))
        self.assertEqual(
            [(row["seq"], row["recovery_generation"], row["hash"]) for row in got],
            [(row["seq"], row.get("recovery_generation", 0), row["hash"])
             for row in records],
        )
        self.assertEqual(ledgerdb.verify_chain(rebuilt, "gate", self.policy), [])
        next_row = ledgerdb.append_event(
            rebuilt, "gate", "event", "after-rebuild", {"ok": True}, ts=TS,
            policy=self.policy, include_generation=True,
        )
        self.assertEqual((next_row["seq"], next_row["event_uid"]), (1445, "g1:s1445"))

    def test_02_append_and_finalize_roll_back_state_and_do_not_burn_seq(self) -> None:
        conn = self.open_db()
        ledgerdb.append_event(conn, "gate", "event", "seed", {"n": 1}, ts=TS,
                              policy=self.policy)
        before = ledgerdb._read_state(conn)
        conn.execute(
            "CREATE TRIGGER fail_state_update BEFORE UPDATE ON ledger_state "
            "BEGIN SELECT RAISE(ABORT, 'injected state failure'); END"
        )
        with self.assertRaises(sqlite3.IntegrityError):
            ledgerdb.append_event(conn, "gate", "event", "must-rollback", {"n": 2},
                                  ts=TS, policy=self.policy)
        self.assertEqual(ledgerdb.count_events(conn, "gate"), 1)
        self.assertEqual(ledgerdb._read_state(conn), before)
        with self.assertRaises(sqlite3.IntegrityError):
            ledgerdb.recover_generation(conn, 1, 1443)
        self.assertEqual(ledgerdb._read_state(conn), before)
        conn.execute("DROP TRIGGER fail_state_update")

        row = ledgerdb.append_event(conn, "gate", "event", "retry", {"n": 3}, ts=TS,
                                    policy=self.policy, include_generation=True)
        self.assertEqual((row["seq"], row["recovery_generation"]), (2, 0))
        state = ledgerdb.recover_generation(conn, 1, 1443)
        self.assertEqual(state["seq_high_water"], 1443)
        self.assertEqual(ledgerdb.verify_chain(conn, "gate", self.policy), [])

    def test_03_failed_schema_upgrade_rolls_back_ddl(self) -> None:
        self._create_old_schema_db()
        conn = ledgerdb.connect(self.db, self.policy)
        self.addCleanup(conn.close)
        with patch.object(ledgerdb, "_read_state",
                          side_effect=ledgerdb.LedgerError("injected upgrade failure")):
            with self.assertRaisesRegex(ledgerdb.LedgerError, "injected upgrade failure"):
                ledgerdb.init_db(conn)
        columns = {row[1] for row in conn.execute("PRAGMA table_info(events)")}
        self.assertNotIn("recovery_generation", columns)
        self.assertIsNone(conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='ledger_state'"
        ).fetchone())
        ledgerdb.init_db(conn)
        self.assertEqual(ledgerdb._read_state(conn)["seq_high_water"], 1443)

    def test_04_archive_import_failure_rolls_back_rows_and_state(self) -> None:
        source = self.open_db()
        ledgerdb.append_event(source, "gate", "event", "one", {"n": 1}, ts=TS,
                              policy=self.policy)
        ledgerdb.append_event(source, "gate", "event", "two", {"n": 2}, ts=TS,
                              policy=self.policy)
        archive = self.tmp / "two.ndjson"
        _write_archive(archive, _iter_rows(self.db))

        rebuilt = self.open_db(self.tmp / "rebuilt.sqlite")
        before = ledgerdb._read_state(rebuilt)
        rebuilt.execute(
            "CREATE TRIGGER fail_second BEFORE INSERT ON events "
            "WHEN NEW.entity_key='two' BEGIN SELECT RAISE(ABORT, 'injected'); END"
        )
        with self.assertRaises(sqlite3.IntegrityError):
            ledgerdb.import_archive(rebuilt, archive, self.policy)
        self.assertEqual(ledgerdb.count_events(rebuilt), 0)
        self.assertEqual(ledgerdb._read_state(rebuilt), before)
        rebuilt.execute("DROP TRIGGER fail_second")
        self.assertEqual(ledgerdb.import_archive(rebuilt, archive, self.policy)["imported"], 2)
        self.assertEqual(ledgerdb.verify_chain(rebuilt, "gate", self.policy), [])

    def test_05_old_five_key_cutover_page_survives_finalize(self) -> None:
        conn = self.open_db()
        for stream in ("gate", "lease", "taskbook-runs"):
            ledgerdb.append_event(conn, stream, "event", stream, {"stream": stream},
                                  ts=TS, policy=self.policy)
        root = self.tmp / "pages"
        genesis = self.tmp / "genesis.ndjson"
        cutover_archive = self.tmp / "cutover.ndjson"
        migrate(db_path=self.db, root=root, archive_path=genesis)
        with patch.dict(os.environ, {"SIH_LEDGER_CUTOVER_AUTHORIZED": "1"}):
            freeze(db_path=self.db, root=root, by="moc", ts=TS,
                   archive_path=cutover_archive)
        page_policy = load_page_policy()
        store = PageStore(root, policy=page_policy)
        cutover = latest_cutover(list(store.iter_pages()), page_policy)
        self.assertIsNotNone(cutover)
        for mark in cutover["public"]["watermarks"]:
            self.assertEqual(set(mark), set(WATERMARK_KEYS))
        paths = [store.path_for(cutover["page_id"]), genesis, cutover_archive]
        before = [path.read_bytes() for path in paths]

        ledgerdb.recover_generation(conn, 1, 1443)
        code, detail = run_page_cli([
            "verify", "--root", str(root), "--require-checkpoint",
            "--archive", str(genesis), "--archive", str(cutover_archive),
        ])
        self.assertEqual(code, 0, detail)
        code, detail = run_page_cli([
            "reconcile", "--root", str(root), "--db", str(self.db),
            "--archive", str(genesis), "--archive", str(cutover_archive),
        ])
        self.assertEqual(code, 0, detail)
        self.assertEqual([path.read_bytes() for path in paths], before)

    def test_06_archive_roundtrip_accepts_every_json_payload_the_writer_accepts(self) -> None:
        """Archive rebuild accepts every JSON payload shape the writer accepts."""
        conn = self.open_db()
        ledgerdb.append_event(conn, "gate", "event", "list-payload", [1, {"x": 2}],
                              ts=TS, policy=self.policy)
        archive = self.tmp / "list-payload.ndjson"
        _write_archive(archive, _iter_rows(self.db))
        rebuilt = self.open_db(self.tmp / "rebuilt.sqlite")
        result = ledgerdb.import_archive(rebuilt, archive, self.policy)
        self.assertEqual(result["imported"], 1)
        row = list(ledgerdb.iter_events(rebuilt, "gate", include_generation=True))[0]
        self.assertEqual(row["payload"], [1, {"x": 2}])
        self.assertEqual(ledgerdb.verify_chain(rebuilt, "gate", self.policy), [])


if __name__ == "__main__":
    unittest.main()

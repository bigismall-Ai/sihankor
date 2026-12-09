#!/usr/bin/env python3
"""恢复代次与全库序号高水位考题面（test_ledger_recovery_generation）。

只跑隔离临时库；不读生产、不跑门禁。覆盖：
- 旧 events 表事务升级后旧行＝代次 0，高水位取 sqlite_sequence；
- recover_generation finalize 幂等、代次回退被拒；
- 恢复后追加从高地板之上分配 seq，event_uid 为派生读视图；
- 事件插入与 ledger_state 更新同事务回滚；
- 旧 NDJSON 整批导入在高水位上分配序号；
- 档案代次感知投影保持代次 0 旧字节，重建保留 seq／代次；
- 既有五键 cutover 水位页无需迁移即可 reconcile；
- 端到端：1441 行合成旧库 → 恢复 finalize → 追加 → 档案重建 → 继续追加；
- 端到端：旧档案与旧五键 cutover 页字节不变，finalize 后 CLI verify/reconcile 绿。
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
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))

FIX_TMP = Path(os.environ.get(
    "SIH_TEST_TMP_ROOT",
    REPO.parent / "experiments" / "rigs" / "ledger-migration-rehearsal"
    / "final-audit" / "fix-tmp" / "A33",
)).expanduser().resolve()
TS = "2026-12-06T00:00:00Z"


def run_page_cli(argv: list[str]) -> tuple[int, dict]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = page_cli.main(argv)
    lines = [line for line in out.getvalue().splitlines() if line.strip()]
    return code, json.loads(lines[-1])


class RecoveryGenerationTest(unittest.TestCase):
    def setUp(self) -> None:
        FIX_TMP.mkdir(parents=True, exist_ok=True)
        self.tmp_ctx = tempfile.TemporaryDirectory(prefix="recovery-generation-", dir=FIX_TMP)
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
            "SIH_LEDGER_CUTOVER_AUTHORIZED": "1",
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

    def _create_old_schema_db(self, *, max_seq: int = 1441, sequence: int = 1443) -> None:
        """造旧 11 列库；只有一行但 sqlite_sequence 高于 MAX(seq)。"""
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
            chain_row = {
                "stream": "gate", "kind": "gate_run", "entity_key": "old",
                "payload": payload_text, "ts": TS, "origin": "live", "legacy_line": None,
            }
            digest = ledgerdb.compute_hash("GENESIS-LEDGER", chain_row, "sha256")
            raw.execute(
                "INSERT INTO events (seq, ts, stream, kind, entity_key, payload, prev_hash, hash,"
                " origin, legacy_line, dedup_key) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (max_seq, TS, "gate", "gate_run", "old", payload_text, "GENESIS-LEDGER",
                 digest, "live", None, None),
            )
            raw.execute(
                "INSERT INTO sqlite_sequence(name, seq) VALUES ('events', ?)", (sequence,)
            )
            raw.commit()
        finally:
            raw.close()

    def _create_old_schema_chain_db(self, *, rows: int = 1441, sequence: int = 1443) -> None:
        """造 1441 行合成旧库；链真实可验，sqlite_sequence 高两格模拟恢复前尾部缺口。"""
        raw = ledgerdb._NATIVE_CONNECT(str(self.db))
        try:
            raw.execute(
                "CREATE TABLE events ("
                "seq INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, stream TEXT NOT NULL,"
                "kind TEXT NOT NULL, entity_key TEXT NOT NULL DEFAULT '', payload TEXT NOT NULL,"
                "prev_hash TEXT NOT NULL, hash TEXT NOT NULL, origin TEXT NOT NULL DEFAULT 'live',"
                "legacy_line INTEGER, dedup_key TEXT)"
            )
            prev_hash = "GENESIS-LEDGER"
            for seq in range(1, rows + 1):
                payload_text = ledgerdb.canonical_json({"synthetic": True, "seq": seq})
                chain_row = {
                    "stream": "gate", "kind": "gate_run", "entity_key": f"synthetic-{seq}",
                    "payload": payload_text, "ts": TS, "origin": "legacy", "legacy_line": seq,
                }
                digest = ledgerdb.compute_hash(prev_hash, chain_row, "sha256")
                raw.execute(
                    "INSERT INTO events (seq, ts, stream, kind, entity_key, payload, prev_hash,"
                    " hash, origin, legacy_line, dedup_key) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (seq, TS, "gate", "gate_run", f"synthetic-{seq}", payload_text, prev_hash,
                     digest, "legacy", seq, None),
                )
                prev_hash = digest
            changed = raw.execute(
                "UPDATE sqlite_sequence SET seq=? WHERE name='events'", (sequence,)
            ).rowcount
            self.assertEqual(changed, 1)
            raw.commit()
        finally:
            raw.close()

    def test_01_old_schema_upgrade_defaults_generation_zero_and_uses_sequence(self):
        self._create_old_schema_db()
        conn = self.open_db()
        columns = {row[1] for row in conn.execute("PRAGMA table_info(events)")}
        self.assertIn("recovery_generation", columns)
        old = list(ledgerdb.iter_events(conn, "gate", include_generation=True))
        self.assertEqual(len(old), 1)
        self.assertEqual(old[0]["seq"], 1441)
        self.assertEqual(old[0]["recovery_generation"], 0)
        self.assertEqual(old[0]["event_uid"], "g0:s1441")
        self.assertEqual(ledgerdb._read_state(conn)["seq_high_water"], 1443)
        self.assertEqual(ledgerdb.event_uid({"seq": 7}), "g0:s7")
        self.assertEqual(ledgerdb.verify_chain(conn, "gate", self.policy), [])

    def test_02_recover_finalize_idempotent_and_append_above_floor(self):
        self._create_old_schema_db()
        conn = self.open_db()
        first = ledgerdb.recover_generation(conn, 1, 1443)
        self.assertEqual(first["current_generation"], 1)
        self.assertEqual(first["seq_high_water"], 1443)
        second = ledgerdb.recover_generation(conn, 1, 1443)
        self.assertEqual(second, first)
        with self.assertRaisesRegex(ledgerdb.LedgerError, "代次回退"):
            ledgerdb.recover_generation(conn, 0, 1443)

        row = ledgerdb.append_event(
            conn, "gate", "gate_run", "after-restore", {"ok": True}, ts=TS,
            policy=self.policy, include_generation=True,
        )
        self.assertEqual(row["seq"], 1444)
        self.assertEqual(row["recovery_generation"], 1)
        self.assertEqual(row["event_uid"], "g1:s1444")
        default_row = ledgerdb.append_event(
            conn, "gate", "gate_run", "default-shape", {"ok": True}, ts=TS,
            policy=self.policy,
        )
        self.assertEqual(set(default_row), set(ledgerdb.EVENT_COLUMNS))
        self.assertNotIn("event_uid", default_row)
        self.assertEqual(ledgerdb.verify_chain(conn, "gate", self.policy), [])

    def test_03_state_and_event_rollback_together_on_failure(self):
        conn = self.open_db()
        ledgerdb.append_event(conn, "gate", "gate_run", "seed", {"n": 1}, ts=TS,
                              policy=self.policy)
        before = ledgerdb._read_state(conn)
        conn.execute(
            "CREATE TRIGGER fail_state_update BEFORE UPDATE ON ledger_state "
            "BEGIN SELECT RAISE(ABORT, 'injected state failure'); END"
        )
        with self.assertRaises(sqlite3.DatabaseError):
            ledgerdb.append_event(conn, "gate", "gate_run", "must-rollback", {"n": 2},
                                  ts=TS, policy=self.policy)
        self.assertEqual(ledgerdb.count_events(conn, "gate"), 1)
        self.assertEqual(ledgerdb._read_state(conn), before)
        with self.assertRaises(sqlite3.DatabaseError):
            ledgerdb.recover_generation(conn, 1, 1443)
        self.assertEqual(ledgerdb._read_state(conn), before)
        conn.execute("DROP TRIGGER fail_state_update")
        self.assertEqual(ledgerdb.verify_chain(conn, "gate", self.policy), [])

    def test_04_legacy_import_is_one_atomic_batch_above_high_water(self):
        conn = self.open_db()
        ledgerdb.recover_generation(conn, 1, 1443)
        source = self.tmp / "legacy-three.ndjson"
        source.write_text(
            '{"commit":"c1"}\n{"commit":"c2"}\n{"commit":"c3"}\n', encoding="utf-8"
        )
        conn.execute(
            "CREATE TRIGGER fail_second_import BEFORE INSERT ON events "
            "WHEN NEW.entity_key='c2' BEGIN SELECT RAISE(ABORT, 'injected import failure'); END"
        )
        with self.assertRaises(sqlite3.DatabaseError):
            ledgerdb.import_legacy(conn, "gate", source, self.policy)
        self.assertEqual(ledgerdb.count_events(conn, "gate"), 0)
        self.assertEqual(ledgerdb._read_state(conn)["seq_high_water"], 1443)
        conn.execute("DROP TRIGGER fail_second_import")

        result = ledgerdb.import_legacy(conn, "gate", source, self.policy)
        self.assertEqual(result["imported"], 3)
        rows = list(ledgerdb.iter_events(conn, "gate", include_generation=True))
        self.assertEqual([row["seq"] for row in rows], [1444, 1445, 1446])
        self.assertEqual([row["recovery_generation"] for row in rows], [1, 1, 1])
        self.assertEqual(ledgerdb.verify_chain(conn, "gate", self.policy), [])

    def test_05_archive_projection_preserves_old_bytes_and_rebuilds_seq(self):
        conn = self.open_db()
        ledgerdb.append_event(conn, "gate", "gate_run", "g0", {"n": 0}, ts=TS,
                              policy=self.policy)
        old_rows = list(ledgerdb.iter_events(conn, "gate"))
        expected_old = "".join(
            ledgerdb.canonical_json(row) + "\n" for row in old_rows
        ).encode("utf-8")
        archive = self.tmp / "generation.ndjson"
        _write_archive(archive, _iter_rows(self.db))
        self.assertEqual(archive.read_bytes(), expected_old)

        ledgerdb.recover_generation(conn, 1, 0)
        ledgerdb.append_event(conn, "gate", "gate_run", "g1", {"n": 1}, ts=TS,
                              policy=self.policy)
        archive = self.tmp / "generation-with-g1.ndjson"
        _write_archive(archive, _iter_rows(self.db))
        records = [json.loads(line) for line in archive.read_text(encoding="utf-8").splitlines()]
        self.assertNotIn("recovery_generation", records[0])
        self.assertEqual(records[1]["recovery_generation"], 1)
        self.assertNotIn("event_uid", records[1])

        rebuilt_path = self.tmp / "rebuilt.sqlite"
        rebuilt = self.open_db(rebuilt_path)
        result = ledgerdb.import_archive(rebuilt, archive, self.policy)
        self.assertEqual(result["imported"], 2)
        got = list(ledgerdb.iter_events(rebuilt, "gate", include_generation=True))
        self.assertEqual([(row["seq"], row["recovery_generation"]) for row in got],
                         [(row["seq"], row.get("recovery_generation", 0)) for row in records])
        self.assertEqual(ledgerdb.verify_chain(rebuilt, "gate", self.policy), [])

    def test_06_archive_roundtrip_accepts_every_json_payload_the_writer_accepts(self):
        payloads = [
            ["list", 1, None, {"nested": True}],
            "string-payload",
            3.5,
            False,
            None,
        ]
        source = self.open_db()
        for index, payload in enumerate(payloads, start=1):
            ledgerdb.append_event(
                source, "gate", "gate_run", f"payload-{index}", payload,
                ts=TS, policy=self.policy,
            )
        source.close()

        archive = self.tmp / "all-json-payloads.ndjson"
        _write_archive(archive, _iter_rows(self.db))
        archive_bytes = archive.read_bytes()
        archive_lines = archive_bytes.splitlines()
        self.assertEqual(len(archive_lines), len(payloads))

        rebuilt = self.open_db(self.tmp / "rebuilt-json-payloads.sqlite")
        result = ledgerdb.import_archive(rebuilt, archive, self.policy)
        self.assertEqual(result["imported"], len(payloads))
        rows = list(ledgerdb.iter_events(rebuilt, "gate", include_generation=True))
        self.assertEqual([row["payload"] for row in rows], payloads)
        self.assertEqual([row["seq"] for row in rows], list(range(1, len(payloads) + 1)))
        self.assertEqual(ledgerdb.verify_chain(rebuilt, "gate", self.policy), [])

        rebuilt_archive = self.tmp / "rebuilt-all-json-payloads.ndjson"
        _write_archive(rebuilt_archive, _iter_rows(self.tmp / "rebuilt-json-payloads.sqlite"))
        self.assertEqual(rebuilt_archive.read_bytes(), archive_bytes)
        self.assertEqual(rebuilt_archive.read_bytes().splitlines(), archive_lines)

    def test_09_old_five_key_cutover_page_reconciles_after_finalize(self):
        conn = self.open_db()
        for stream in ("gate", "lease", "taskbook-runs"):
            ledgerdb.append_event(conn, stream, "event", f"{stream}-1", {"stream": stream},
                                  ts=TS, policy=self.policy)
        root = self.tmp / "pages"
        migrate(db_path=self.db, root=root, archive_path=self.tmp / "genesis.ndjson")
        freeze(db_path=self.db, root=root, by="moc", ts=TS)
        page_policy = load_page_policy()
        cutover = latest_cutover(list(PageStore(root, policy=page_policy).iter_pages()),
                                 page_policy)
        self.assertIsNotNone(cutover)
        for mark in cutover["public"]["watermarks"]:
            self.assertEqual(set(mark), set(WATERMARK_KEYS))
            self.assertNotIn("recovery_generation", mark)

        ledgerdb.recover_generation(conn, 1, 1443)
        code, detail = run_page_cli(["reconcile", "--root", str(root), "--db", str(self.db)])
        self.assertEqual(code, 0, detail)

    def test_07_restore_archive_rebuild_end_to_end(self):
        """1441 行合成旧库完整走一遍：升级、finalize、追加、档案重建、继续追加。"""
        self._create_old_schema_chain_db()
        restored = self.tmp / "restored.sqlite"
        restored.write_bytes(self.db.read_bytes())

        old_archive = self.tmp / "old-1441.ndjson"
        _write_archive(old_archive, _iter_rows(self.db))
        old_bytes = old_archive.read_bytes()
        self.assertEqual(len(old_bytes.splitlines()), 1441)

        conn = self.open_db(restored)
        old_rows = list(ledgerdb.iter_events(conn, "gate", include_generation=True))
        self.assertEqual(len(old_rows), 1441)
        self.assertEqual({row["recovery_generation"] for row in old_rows}, {0})
        self.assertEqual(old_rows[-1]["event_uid"], "g0:s1441")
        self.assertEqual(ledgerdb._read_state(conn)["seq_high_water"], 1443)

        first = ledgerdb.recover_generation(conn, 1, 1443)
        second = ledgerdb.recover_generation(conn, 1, 1443)
        self.assertEqual((first["current_generation"], first["seq_high_water"]), (1, 1443))
        self.assertEqual(second, first)
        with self.assertRaisesRegex(ledgerdb.LedgerError, "代次回退"):
            ledgerdb.recover_generation(conn, 0, 1443)
        self.assertEqual(ledgerdb._read_state(conn), second)

        appended = ledgerdb.append_event(
            conn, "gate", "gate_run", "after-restore", {"ok": True}, ts=TS,
            policy=self.policy, include_generation=True,
        )
        self.assertEqual(
            (appended["seq"], appended["recovery_generation"], appended["event_uid"]),
            (1444, 1, "g1:s1444"),
        )
        self.assertEqual(ledgerdb.verify_chain(conn, "gate", self.policy), [])

        mixed_archive = self.tmp / "restored-1442.ndjson"
        _write_archive(mixed_archive, _iter_rows(restored))
        mixed_bytes = mixed_archive.read_bytes()
        self.assertTrue(mixed_bytes.startswith(old_bytes), "代次 0 旧档案前缀必须逐字节不变")
        records = [json.loads(line) for line in mixed_bytes.splitlines()]
        self.assertEqual(len(records), 1442)
        self.assertNotIn("recovery_generation", records[0])
        self.assertEqual(records[-1]["seq"], 1444)
        self.assertEqual(records[-1]["recovery_generation"], 1)
        self.assertNotIn("event_uid", records[-1])

        rebuilt = self.open_db(self.tmp / "rebuilt.sqlite")
        result = ledgerdb.import_archive(rebuilt, mixed_archive, self.policy)
        self.assertEqual(result["imported"], 1442)
        self.assertEqual(result["max_seq"], 1444)
        self.assertEqual(result["current_generation"], 1)
        got = list(ledgerdb.iter_events(rebuilt, "gate", include_generation=True))
        self.assertEqual(
            [(row["seq"], row["recovery_generation"]) for row in got],
            [(row["seq"], row.get("recovery_generation", 0)) for row in records],
        )
        self.assertEqual(got[-1]["hash"], records[-1]["hash"])
        self.assertEqual(got[-1]["event_uid"], "g1:s1444")
        self.assertEqual(ledgerdb.verify_chain(rebuilt, "gate", self.policy), [])

        next_row = ledgerdb.append_event(
            rebuilt, "gate", "gate_run", "after-rebuild", {"ok": True}, ts=TS,
            policy=self.policy, include_generation=True,
        )
        self.assertEqual(
            (next_row["seq"], next_row["recovery_generation"], next_row["event_uid"]),
            (1445, 1, "g1:s1445"),
        )
        self.assertEqual(ledgerdb.verify_chain(rebuilt, "gate", self.policy), [])

    def test_08_legacy_archive_and_cutover_bytes_survive_finalize(self):
        """旧档案／旧五键 cutover 页不迁移、不改字节，finalize 后 CLI 仍绿。"""
        conn = self.open_db()
        for stream in ("gate", "lease", "taskbook-runs"):
            ledgerdb.append_event(
                conn, stream, "event", f"{stream}-legacy", {"stream": stream}, ts=TS,
                policy=self.policy,
            )
        root = self.tmp / "legacy-pages"
        genesis_archive = self.tmp / "legacy-genesis.ndjson"
        migration = migrate(
            db_path=self.db, root=root, archive_path=genesis_archive,
        )
        frozen = freeze(
            db_path=self.db, root=root, by="moc", ts=TS,
            archive_path=self.tmp / "legacy-cutover.ndjson",
        )
        page_policy = load_page_policy()
        store = PageStore(root, policy=page_policy)
        cutover = latest_cutover(list(store.iter_pages()), page_policy)
        self.assertIsNotNone(cutover)
        for mark in cutover["public"]["watermarks"]:
            self.assertEqual(set(mark), set(WATERMARK_KEYS))
            self.assertNotIn("recovery_generation", mark)

        cutover_path = store.path_for(cutover["page_id"])
        genesis_path = Path(migration["archive"])
        cutover_archive_path = Path(frozen["archive"])
        cutover_before = cutover_path.read_bytes()
        genesis_before = genesis_path.read_bytes()
        cutover_archive_before = cutover_archive_path.read_bytes()
        pages_before = len(list(store.iter_pages()))

        state = ledgerdb.recover_generation(conn, 1, 1443)
        self.assertEqual(state["seq_high_water"], 1443)

        code, detail = run_page_cli([
            "verify", "--root", str(root), "--require-checkpoint",
            "--archive", str(genesis_path), "--archive", str(cutover_archive_path),
        ])
        self.assertEqual(code, 0, detail)
        code, detail = run_page_cli([
            "reconcile", "--root", str(root), "--db", str(self.db),
            "--archive", str(genesis_path), "--archive", str(cutover_archive_path),
        ])
        self.assertEqual(code, 0, detail)
        self.assertTrue(detail["detail"]["watermark"]["present"])
        for stream in ("gate", "lease", "taskbook-runs"):
            self.assertEqual(detail["detail"]["streams"][stream]["problems"], [])

        self.assertEqual(cutover_path.read_bytes(), cutover_before)
        self.assertEqual(genesis_path.read_bytes(), genesis_before)
        self.assertEqual(cutover_archive_path.read_bytes(), cutover_archive_before)
        self.assertEqual(len(list(store.iter_pages())), pages_before)


if __name__ == "__main__":
    unittest.main()

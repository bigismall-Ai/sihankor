#!/usr/bin/env python3
"""event_uid 属性回归：旧行、代次派生、唯一性与档案重建一致性。

只跑隔离临时库；生产操作全部经 ledgerdb／page_ledger 公开 API。
旧库夹具仅用 sqlite3 建真实旧 schema，不伪造 event_uid 或恢复代次字段。
"""
from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


import ledgerdb  # noqa: E402
from page_ledger.migrate import migrate  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))

DEFAULT_ISOLATED_ROOT = (
    REPO.parent / "experiments" / "rigs" / "ledger-migration-rehearsal"
    / "final-audit" / "fix-tmp" / "A54"
)
ISOLATED_ROOT = Path(os.environ.get(
    "SIH_TEST_TMP_ROOT", DEFAULT_ISOLATED_ROOT,
)).expanduser().resolve()
TS = "2026-12-06T00:00:00Z"


class RecoveryGenerationEventUidTest(unittest.TestCase):
    def setUp(self) -> None:
        ISOLATED_ROOT.mkdir(parents=True, exist_ok=True)
        tmp_ctx = tempfile.TemporaryDirectory(prefix="a54-event-uid-", dir=ISOLATED_ROOT)
        self.addCleanup(tmp_ctx.cleanup)
        self.tmp = Path(tmp_ctx.name)
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.tmpdir = self.tmp / "tmp"
        self.tmpdir.mkdir()
        self.db = self.tmp / "ledger.sqlite"
        env_patch = patch.dict(os.environ, {
            "SIH_LEDGER_DB": str(self.db),
            "SIH_LEDGER_HOME": str(self.tmp / "ledger-home"),
            "HOME": str(self.home),
            "TMPDIR": str(self.tmpdir),
            "SIH_LEDGER_WRITE_AUTHORIZED": "1",
        }, clear=False)
        env_patch.start()
        self.addCleanup(env_patch.stop)
        self.policy = ledgerdb.load_policy()

    def _open_db(self, path: Path | None = None, *, initialize: bool = True):
        conn = ledgerdb.connect(path or self.db, self.policy)
        self.addCleanup(conn.close)
        if initialize:
            ledgerdb.init_db(conn)
        return conn

    def _create_legacy_db(self, rows: list[dict]) -> None:
        """建真实旧 11 列 events 表；行内容全部走生产哈希算法。"""
        raw = sqlite3.connect(self.db)
        try:
            raw.execute(
                "CREATE TABLE events ("
                "seq INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, stream TEXT NOT NULL,"
                "kind TEXT NOT NULL, entity_key TEXT NOT NULL DEFAULT '', payload TEXT NOT NULL,"
                "prev_hash TEXT NOT NULL, hash TEXT NOT NULL, origin TEXT NOT NULL DEFAULT 'live',"
                "legacy_line INTEGER, dedup_key TEXT)"
            )
            prev_by_stream: dict[str, str] = {}
            for item in rows:
                stream = item["stream"]
                payload_text = ledgerdb.canonical_json(item["payload"])
                prev_hash = prev_by_stream.get(stream, self.policy["chain"]["genesis"])
                chain_row = {
                    "stream": stream,
                    "kind": item["kind"],
                    "entity_key": item["entity_key"],
                    "payload": payload_text,
                    "ts": TS,
                    "origin": "legacy",
                    "legacy_line": item["seq"],
                }
                digest = ledgerdb.compute_hash(
                    prev_hash, chain_row, self.policy["chain"]["algorithm"]
                )
                raw.execute(
                    "INSERT INTO events (seq, ts, stream, kind, entity_key, payload, prev_hash,"
                    " hash, origin, legacy_line, dedup_key) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        item["seq"], TS, stream, item["kind"], item["entity_key"],
                        payload_text, prev_hash, digest, "legacy", item["seq"], None,
                    ),
                )
                prev_by_stream[stream] = digest
            raw.commit()
        finally:
            raw.close()

    @staticmethod
    def _legacy_rows() -> list[dict]:
        return [
            {
                "seq": 41,
                "stream": "gate",
                "kind": "gate_run",
                "entity_key": "old-gate",
                "payload": {"old": True, "stream": "gate"},
            },
            {
                "seq": 42,
                "stream": "lease",
                "kind": "lease_event",
                "entity_key": "old-lease",
                "payload": {"old": True, "stream": "lease"},
            },
            {
                "seq": 43,
                "stream": "taskbook-runs",
                "kind": "taskbook_run",
                "entity_key": "old-taskbook",
                "payload": {"old": True, "stream": "taskbook-runs"},
            },
        ]

    @staticmethod
    def _uid_pairs(rows) -> list[tuple[str, int, str]]:
        return [(row["stream"], row["seq"], row["event_uid"]) for row in rows]

    def test_legacy_rows_and_missing_generation_default_to_zero(self) -> None:
        self._create_legacy_db(self._legacy_rows())

        raw = sqlite3.connect(self.db)
        raw.row_factory = sqlite3.Row
        try:
            old_rows = raw.execute("SELECT * FROM events ORDER BY seq").fetchall()
            self.assertTrue(all("recovery_generation" not in row.keys() for row in old_rows))
            old_uids = [ledgerdb.event_uid(row) for row in old_rows]
        finally:
            raw.close()
        self.assertEqual(old_uids, ["g0:s41", "g0:s42", "g0:s43"])

        conn = self._open_db()
        upgraded = list(ledgerdb.iter_events(conn, include_generation=True))
        self.assertEqual([row["recovery_generation"] for row in upgraded], [0, 0, 0])
        self.assertEqual([row["event_uid"] for row in upgraded], old_uids)

        default_rows = list(ledgerdb.iter_events(conn))
        self.assertTrue(all("recovery_generation" not in row for row in default_rows))
        self.assertTrue(all("event_uid" not in row for row in default_rows))
        self.assertEqual([ledgerdb.event_uid(row) for row in default_rows], old_uids)

    def test_event_uid_is_stable_plain_derivation_and_unique_within_generation(self) -> None:
        conn = self._open_db()
        ledgerdb.recover_generation(conn, 1, 0)
        rows = [
            ledgerdb.append_event(
                conn, "gate", "gate_run", f"same-generation-{index}", {"index": index},
                ts=TS, policy=self.policy, include_generation=True,
            )
            for index in range(4)
        ]

        self.assertEqual([row["seq"] for row in rows], [1, 2, 3, 4])
        self.assertEqual([row["recovery_generation"] for row in rows], [1, 1, 1, 1])
        self.assertEqual([row["event_uid"] for row in rows],
                         ["g1:s1", "g1:s2", "g1:s3", "g1:s4"])
        self.assertEqual(len({row["event_uid"] for row in rows}), len(rows))
        for row in rows:
            with self.subTest(seq=row["seq"]):
                before = dict(row)
                expected = f"g{row['recovery_generation']}:s{row['seq']}"
                self.assertEqual(row["event_uid"], expected)
                self.assertEqual(ledgerdb.event_uid(row), expected)
                self.assertEqual(ledgerdb.event_uid(row), ledgerdb.event_uid(row))
                self.assertRegex(row["event_uid"], r"^g[0-9]+:s[0-9]+$")
                self.assertEqual(row, before)

    def test_same_seq_across_generations_does_not_collide(self) -> None:
        rows = []
        for generation in range(3):
            conn = self._open_db(self.tmp / f"generation-{generation}.sqlite")
            if generation:
                ledgerdb.recover_generation(conn, generation, 0)
            rows.append(ledgerdb.append_event(
                conn, "gate", "gate_run", f"generation-{generation}", {"generation": generation},
                ts=TS, policy=self.policy, include_generation=True,
            ))

        self.assertEqual([row["seq"] for row in rows], [1, 1, 1])
        self.assertEqual([row["recovery_generation"] for row in rows], [0, 1, 2])
        self.assertEqual([row["event_uid"] for row in rows], ["g0:s1", "g1:s1", "g2:s1"])
        self.assertEqual(len({row["event_uid"] for row in rows}), 3)

    def test_upgrade_recovery_append_and_archive_rebuild_keep_event_uids(self) -> None:
        self._create_legacy_db(self._legacy_rows())

        old_archive = self.tmp / "old-archive.ndjson"
        migrate(
            db_path=self.db,
            root=self.tmp / "old-pages",
            archive_path=old_archive,
            ts=TS,
        )
        old_rebuilt = self._open_db(self.tmp / "old-rebuilt.sqlite")
        ledgerdb.import_archive(old_rebuilt, old_archive, self.policy)
        old_rebuilt_rows = list(ledgerdb.iter_events(old_rebuilt, include_generation=True))
        self.assertEqual([row["event_uid"] for row in old_rebuilt_rows],
                         ["g0:s41", "g0:s42", "g0:s43"])

        conn = self._open_db()
        before_recover = list(ledgerdb.iter_events(conn, include_generation=True))
        ledgerdb.recover_generation(conn, 1, 100)
        after_recover = list(ledgerdb.iter_events(conn, include_generation=True))
        self.assertEqual(self._uid_pairs(after_recover), self._uid_pairs(before_recover))

        appended = []
        for stream, kind, entity_key in (
            ("gate", "gate_run", "after-recover-gate"),
            ("lease", "lease_event", "after-recover-lease"),
            ("taskbook-runs", "taskbook_run", "after-recover-taskbook"),
        ):
            appended.append(ledgerdb.append_event(
                conn, stream, kind, entity_key, {"after_recover": True},
                ts=TS, policy=self.policy, include_generation=True,
            ))
        self.assertEqual([row["seq"] for row in appended], [101, 102, 103])
        self.assertEqual([row["event_uid"] for row in appended],
                         ["g1:s101", "g1:s102", "g1:s103"])

        mixed_archive = self.tmp / "mixed-archive.ndjson"
        migrate(
            db_path=self.db,
            root=self.tmp / "mixed-pages",
            archive_path=mixed_archive,
            ts=TS,
        )
        rebuilt = self._open_db(self.tmp / "mixed-rebuilt.sqlite")
        ledgerdb.import_archive(rebuilt, mixed_archive, self.policy)
        source_rows = list(ledgerdb.iter_events(conn, include_generation=True))
        rebuilt_rows = list(ledgerdb.iter_events(rebuilt, include_generation=True))
        self.assertEqual(self._uid_pairs(rebuilt_rows), self._uid_pairs(source_rows))
        self.assertEqual([row["event_uid"] for row in rebuilt_rows], [
            "g0:s41", "g0:s42", "g0:s43", "g1:s101", "g1:s102", "g1:s103",
        ])
        self.assertEqual(ledgerdb.verify_chain(rebuilt, "gate", self.policy), [])
        self.assertEqual(ledgerdb.verify_chain(rebuilt, "lease", self.policy), [])
        self.assertEqual(ledgerdb.verify_chain(rebuilt, "taskbook-runs", self.policy), [])


if __name__ == "__main__":
    unittest.main()

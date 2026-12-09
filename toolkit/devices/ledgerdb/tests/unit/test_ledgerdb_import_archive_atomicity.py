#!/usr/bin/env python3
"""import_archive 失败原子性回归（test_ledgerdb_import_archive_atomicity）——A66。

覆盖三类失败：合法首行已写入后，第二行 INSERT 被标准库 sqlite3 触发器中止；
两行事件已写入后，ledger_state 更新被触发器中止；第二行链校验失败。每种失败后，
events／ledger_state／sqlite_sequence 三张表必须逐值不变且事务已回滚；解除故障后，
同一档案重试必须成功，序号不得重复，继续追加必须从高水位之上取号。

档案由生产 append_event／recover_generation API 生成，再按 EVENT_COLUMNS 投影；
测试不自行计算哈希、不 mock 私有方法、不引密码学。隔离目录固定为
experiments/rigs/ledger-migration-rehearsal/final-audit/fix-tmp/A66/。
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.dont_write_bytecode = True

import ledgerdb  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))

DEFAULT_ISOLATED_ROOT = (
    REPO.parent / "experiments" / "rigs" / "ledger-migration-rehearsal"
    / "final-audit" / "fix-tmp" / "A66"
)
ISOLATED_ROOT = Path(os.environ.get(
    "SIH_TEST_TMP_ROOT", DEFAULT_ISOLATED_ROOT,
)).expanduser().resolve()
STREAM = "gate"
KIND = "gate_run"
TS = "2026-12-06T00:00:00Z"
GENERATION = 2
FIRST_SEQ = 41
SECOND_SEQ = 43


class ImportArchiveAtomicityTests(unittest.TestCase):
    def setUp(self) -> None:
        ISOLATED_ROOT.mkdir(parents=True, exist_ok=True)
        case_ctx = tempfile.TemporaryDirectory(prefix="a66-", dir=ISOLATED_ROOT)
        self.addCleanup(case_ctx.cleanup)
        self.tmp = Path(case_ctx.name)

        self.source_db = self.tmp / "source.sqlite"
        self.target_db = self.tmp / "target.sqlite"
        self.archive = self.tmp / "archive.ndjson"
        legacy = self.tmp / "legacy.ndjson"
        legacy.write_text("", encoding="utf-8")
        policy_path = self.tmp / "policy.toml"
        policy_path.write_text(
            "[db]\n"
            'path_env = "SIH_LEDGER_DB"\n'
            f"default_path = {json.dumps(str(self.target_db))}\n"
            'journal_mode = "delete"\n'
            "busy_timeout_ms = 5000\n\n"
            "[chain]\n"
            'genesis = "GENESIS-LEDGER"\n'
            'algorithm = "sha256"\n\n'
            "[streams.gate]\n"
            f"legacy_path = {json.dumps(str(legacy))}\n"
            'kind_key = ""\n'
            f'default_kind = "{KIND}"\n'
            'entity_key = "commit"\n',
            encoding="utf-8",
        )

        env_patch = patch.dict(os.environ, {
            "SIH_LEDGER_DB": str(ISOLATED_ROOT / "ledger.sqlite"),
            "SIH_LEDGER_HOME": str(ISOLATED_ROOT),
            "HOME": str(ISOLATED_ROOT),
            "TMPDIR": str(ISOLATED_ROOT),
            "SIH_LEDGER_WRITE_AUTHORIZED": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
        }, clear=False)
        env_patch.start()
        self.addCleanup(env_patch.stop)

        self.policy = ledgerdb.load_policy(policy_path)
        self.rows = self._make_archive_rows()
        self._write_archive(self.rows)

        self.conn = ledgerdb.connect(self.target_db, self.policy)
        self.addCleanup(self.conn.close)
        ledgerdb.init_db(self.conn)
        self.assertEqual(ledgerdb.count_events(self.conn), 0)

    def _make_archive_rows(self) -> list[dict]:
        """用生产写入 API 造两行合法链；中间抬高一次水位形成 seq 空洞。"""
        source = ledgerdb.connect(self.source_db, self.policy)
        try:
            ledgerdb.init_db(source)
            ledgerdb.recover_generation(source, GENERATION, 40)
            first = ledgerdb.append_event(
                source, STREAM, KIND, "first", {"n": 1}, ts=TS,
                origin="archive", dedup_key="a66:first", policy=self.policy,
                include_generation=True,
            )
            ledgerdb.recover_generation(source, GENERATION, 42)
            second = ledgerdb.append_event(
                source, STREAM, KIND, "second", {"n": 2}, ts=TS,
                origin="archive", dedup_key="a66:second", policy=self.policy,
                include_generation=True,
            )
            self.assertEqual((first["seq"], second["seq"]), (FIRST_SEQ, SECOND_SEQ))
            self.assertEqual(
                (first["recovery_generation"], second["recovery_generation"]),
                (GENERATION, GENERATION),
            )
            self.assertEqual(ledgerdb.verify_chain(source, STREAM, self.policy), [])

            rows = []
            for row in ledgerdb.iter_events(source, STREAM, include_generation=True):
                projected = {key: row[key] for key in ledgerdb.EVENT_COLUMNS}
                projected["recovery_generation"] = row["recovery_generation"]
                rows.append(projected)
            return rows
        finally:
            source.close()

    def _write_archive(self, rows: list[dict]) -> None:
        self.archive.write_text(
            "".join(ledgerdb.canonical_json(row) + "\n" for row in rows),
            encoding="utf-8",
        )

    def _snapshot(self) -> dict[str, list[tuple]]:
        """逐值快照三张承重表；sqlite_sequence 也按原始行比较。"""
        return {
            "events": [tuple(row) for row in self.conn.execute(
                "SELECT * FROM events ORDER BY seq"
            )],
            "ledger_state": [tuple(row) for row in self.conn.execute(
                "SELECT * FROM ledger_state ORDER BY id"
            )],
            "sqlite_sequence": [tuple(row) for row in self.conn.execute(
                "SELECT * FROM sqlite_sequence ORDER BY name"
            )],
        }

    def _assert_failed_atomically(self, before: dict[str, list[tuple]]) -> None:
        self.assertEqual(self._snapshot(), before)
        self.assertFalse(self.conn.in_transaction, "失败后不得留下未回滚事务")

    def _assert_retry_succeeds_without_duplicate_seq(self) -> None:
        result = ledgerdb.import_archive(self.conn, self.archive, self.policy)
        self.assertEqual(
            (result["lines"], result["imported"], result["max_seq"],
             result["current_generation"], result["seq_high_water"]),
            (2, 2, SECOND_SEQ, GENERATION, SECOND_SEQ),
        )
        rows = list(ledgerdb.iter_events(self.conn, STREAM, include_generation=True))
        self.assertEqual(
            [(row["seq"], row["recovery_generation"], row["entity_key"])
             for row in rows],
            [(FIRST_SEQ, GENERATION, "first"), (SECOND_SEQ, GENERATION, "second")],
        )
        seqs = [row["seq"] for row in rows]
        self.assertEqual(len(seqs), len(set(seqs)), "重试后事件序号不得重复")
        self.assertEqual(ledgerdb.verify_chain(self.conn, STREAM, self.policy), [])

        after = self._snapshot()
        self.assertEqual(
            after["ledger_state"],
            [(1, GENERATION, SECOND_SEQ, ledgerdb.LEDGER_SCHEMA_VERSION)],
        )
        self.assertEqual(after["sqlite_sequence"], [("events", SECOND_SEQ)])

        continued = ledgerdb.append_event(
            self.conn, STREAM, KIND, "after-retry", {"n": 3}, ts=TS,
            origin="live", dedup_key="a66:after-retry", policy=self.policy,
            include_generation=True,
        )
        self.assertEqual(
            (continued["seq"], continued["recovery_generation"], continued["event_uid"]),
            (SECOND_SEQ + 1, GENERATION, f"g{GENERATION}:s{SECOND_SEQ + 1}"),
        )
        all_seqs = [row["seq"] for row in ledgerdb.iter_events(self.conn, STREAM)]
        self.assertEqual(all_seqs, [FIRST_SEQ, SECOND_SEQ, SECOND_SEQ + 1])
        self.assertEqual(len(all_seqs), len(set(all_seqs)))
        self.assertEqual(ledgerdb.verify_chain(self.conn, STREAM, self.policy), [])

    def test_second_row_sql_failure_rolls_back_events_state_and_sequence(self) -> None:
        before = self._snapshot()
        self.assertEqual(before["events"], [])
        self.assertEqual(
            before["ledger_state"],
            [(1, 0, 0, ledgerdb.LEDGER_SCHEMA_VERSION)],
        )
        self.assertEqual(before["sqlite_sequence"], [])

        self.conn.execute(
            "CREATE TRIGGER a66_fail_second_insert BEFORE INSERT ON events "
            "WHEN NEW.entity_key='second' AND (SELECT COUNT(*) FROM events)=1 "
            "BEGIN SELECT RAISE(ABORT, 'A66 injected second INSERT failure'); END"
        )
        with self.assertRaisesRegex(
            (sqlite3.IntegrityError, ledgerdb.LedgerError),
            "A66 injected second INSERT failure",
        ):
            ledgerdb.import_archive(self.conn, self.archive, self.policy)
        self._assert_failed_atomically(before)

        self.conn.execute("DROP TRIGGER a66_fail_second_insert")
        self._assert_retry_succeeds_without_duplicate_seq()

    def test_state_update_failure_rolls_back_events_state_and_sequence(self) -> None:
        before = self._snapshot()
        self.conn.execute(
            "CREATE TRIGGER a66_fail_state_update BEFORE UPDATE ON ledger_state "
            "WHEN (SELECT COUNT(*) FROM events)=2 "
            "BEGIN SELECT RAISE(ABORT, 'A66 injected ledger_state update failure'); END"
        )
        with self.assertRaisesRegex(
            (sqlite3.IntegrityError, ledgerdb.LedgerError),
            "A66 injected ledger_state update failure",
        ):
            ledgerdb.import_archive(self.conn, self.archive, self.policy)
        self._assert_failed_atomically(before)

        self.conn.execute("DROP TRIGGER a66_fail_state_update")
        self._assert_retry_succeeds_without_duplicate_seq()

    def test_second_row_chain_failure_rolls_back_events_state_and_sequence(self) -> None:
        before = self._snapshot()
        bad_rows = [dict(row) for row in self.rows]
        bad_rows[1]["hash"] = "0" * 64
        self._write_archive(bad_rows)

        with self.assertRaisesRegex(ledgerdb.LedgerError, "hash 对不上"):
            ledgerdb.import_archive(self.conn, self.archive, self.policy)
        self._assert_failed_atomically(before)

        self._write_archive(self.rows)
        self._assert_retry_succeeds_without_duplicate_seq()


if __name__ == "__main__":
    unittest.main()

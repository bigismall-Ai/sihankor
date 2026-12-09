#!/usr/bin/env python3
"""ledger_state 失败关闭回归（A38）。

只使用 final-audit/fix-tmp/A38 下的隔离库，不读生产、不跑门禁。覆盖：
- ledger_state 缺表、id 不为 1、非单例行时拒绝追加；
- current_generation 低于 events 已见代次时拒绝追加；
- seq_high_water 低于 MAX(events.seq) 时拒绝追加（含“下一序号恰好是空洞”的放行陷阱）；
- schema_version 为负数、旧版、未来版或非整数时拒绝追加；
- 状态表缺列、状态更新触发器失败、连接已关闭时，事件／状态／sqlite_sequence 整体不变；
- ensure_schema／recover_generation 不静默修复回退的高水位，失败后状态不变；
- 故障解除后下一次成功追加使用原下一序号，证明失败没有消费序号。

这些是回归闸，不用 expectedFailure 掩盖实现缺陷；实现仍放行时本件应真实报红。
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

FIX_TMP = Path(os.environ.get(
    "SIH_TEST_TMP_ROOT",
    REPO.parent / "experiments" / "rigs" / "ledger-migration-rehearsal"
    / "final-audit" / "fix-tmp" / "A38",
)).expanduser().resolve()
TS = "2026-12-06T00:00:00Z"


class LedgerStateFailClosedTest(unittest.TestCase):
    def setUp(self) -> None:
        FIX_TMP.mkdir(parents=True, exist_ok=True)
        tmp_ctx = tempfile.TemporaryDirectory(prefix="ledger-state-failclosed-", dir=FIX_TMP)
        self.addCleanup(tmp_ctx.cleanup)
        self.tmp = Path(tmp_ctx.name)
        self.home = self.tmp / "home"
        self.ledger_home = self.tmp / "ledger-home"
        self.tmpdir = self.tmp / "tmp"
        for path in (self.home, self.ledger_home, self.tmpdir):
            path.mkdir()
        self.db = self.tmp / "ledger.sqlite"
        self.legacy = self.tmp / "legacy.ndjson"
        self.legacy.write_text("", encoding="utf-8")
        self.policy_path = self.tmp / "ledger-policy.toml"
        self.policy_path.write_text(self._policy_text(), encoding="utf-8")

        env_patch = patch.dict(os.environ, {
            "HOME": str(self.home),
            "TMPDIR": str(self.tmpdir),
            "SIH_LEDGER_HOME": str(self.ledger_home),
            "SIH_LEDGER_DB": str(self.db),
            "SIH_LEDGER_WRITE_AUTHORIZED": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
        }, clear=False)
        env_patch.start()
        self.addCleanup(env_patch.stop)
        self.policy = ledgerdb.load_policy(self.policy_path)

    def _policy_text(self) -> str:
        return (
            "[db]\n"
            'path_env = "SIH_LEDGER_DB"\n'
            f"default_path = {json.dumps(str(self.db))}\n"
            'journal_mode = "delete"\n'
            "busy_timeout_ms = 5000\n\n"
            "[chain]\n"
            'genesis = "GENESIS-LEDGER"\n'
            'algorithm = "sha256"\n\n'
            "[streams.gate]\n"
            f"legacy_path = {json.dumps(str(self.legacy))}\n"
            'kind_key = ""\n'
            'default_kind = "gate_run"\n'
            'entity_key = "commit"\n'
        )

    def _connect(self, *, init: bool = True):
        conn = ledgerdb.connect(self.db, self.policy)
        self.addCleanup(conn.close)
        if init:
            ledgerdb.init_db(conn)
        return conn

    def _append(self, conn, entity_key: str):
        return ledgerdb.append_event(
            conn, "gate", "gate_run", entity_key, {"entity_key": entity_key},
            ts=TS, policy=self.policy, include_generation=True,
        )

    def _sequence(self, conn) -> int | None:
        row = conn.execute(
            "SELECT seq FROM sqlite_sequence WHERE name='events'"
        ).fetchone()
        return None if row is None else int(row[0])

    def _storage_snapshot(self, conn) -> dict:
        return {
            "events": [tuple(row) for row in conn.execute(
                "SELECT * FROM events ORDER BY seq"
            )],
            "sequence": self._sequence(conn),
        }

    def _snapshot(self, conn) -> dict:
        snapshot = self._storage_snapshot(conn)
        snapshot["state"] = [tuple(row) for row in conn.execute(
            "SELECT id, current_generation, seq_high_water, schema_version"
            " FROM ledger_state ORDER BY id"
        )]
        return snapshot

    def _assert_storage_unchanged(self, conn, before: dict) -> None:
        after = self._storage_snapshot(conn)
        self.assertEqual(after["events"], before["events"])
        self.assertEqual(after["sequence"], before["sequence"])
        self.assertFalse(conn.in_transaction, "失败后不得留下未回滚事务")

    def _assert_unchanged(self, conn, before: dict) -> None:
        self._assert_storage_unchanged(conn, before)
        self.assertEqual([
            tuple(row) for row in conn.execute(
                "SELECT id, current_generation, seq_high_water, schema_version"
                " FROM ledger_state ORDER BY id"
            )
        ], before["state"])

    def test_01_missing_state_table_refuses_append_without_consuming_seq(self):
        conn = self._connect()
        self._append(conn, "seed")
        conn.execute("DROP TABLE ledger_state")
        before = self._storage_snapshot(conn)

        with self.assertRaises(ledgerdb.LedgerError):
            self._append(conn, "missing-state")

        self._assert_storage_unchanged(conn, before)

    def test_02_state_id_other_than_one_refuses_append_without_consuming_seq(self):
        conn = self._connect()
        self._append(conn, "seed")
        conn.execute("UPDATE ledger_state SET id=2 WHERE id=1")
        before = self._snapshot(conn)

        with self.assertRaises(ledgerdb.LedgerError):
            self._append(conn, "bad-id")

        self._assert_unchanged(conn, before)

    def test_03_multiple_state_rows_refuse_append_without_consuming_seq(self):
        conn = self._connect()
        self._append(conn, "seed")
        conn.execute(
            "INSERT INTO ledger_state"
            " (id, current_generation, seq_high_water, schema_version)"
            " SELECT 2, current_generation, seq_high_water, schema_version"
            " FROM ledger_state WHERE id=1"
        )
        before = self._snapshot(conn)

        with self.assertRaises(ledgerdb.LedgerError):
            self._append(conn, "not-singleton")

        self._assert_unchanged(conn, before)

    def test_04_generation_regression_refuses_append_without_rewriting_history(self):
        conn = self._connect()
        ledgerdb.recover_generation(conn, 1, 0)
        seeded = self._append(conn, "generation-one")
        self.assertEqual((seeded["seq"], seeded["recovery_generation"]), (1, 1))
        conn.execute("UPDATE ledger_state SET current_generation=0 WHERE id=1")
        before = self._snapshot(conn)

        with self.assertRaises(ledgerdb.LedgerError):
            self._append(conn, "must-not-regress-generation")

        self._assert_unchanged(conn, before)

    def test_05_high_water_below_max_seq_refuses_append_and_keeps_next_seq(self):
        conn = self._connect()
        self._append(conn, "seed-1")
        self._append(conn, "seed-2")
        conn.execute("UPDATE ledger_state SET seq_high_water=1 WHERE id=1")
        before = self._snapshot(conn)

        with self.assertRaises((ledgerdb.LedgerError, sqlite3.Error)):
            self._append(conn, "below-max")

        self._assert_unchanged(conn, before)
        conn.execute("UPDATE ledger_state SET seq_high_water=2 WHERE id=1")
        recovered = self._append(conn, "after-repair")
        self.assertEqual(recovered["seq"], 3, "失败不得消费序号")

    def test_06_high_water_below_max_seq_cannot_fill_a_hole(self):
        conn = self._connect()
        self._append(conn, "seed-1")
        ledgerdb.recover_generation(conn, 1, 3)
        seated = self._append(conn, "seed-4")
        self.assertEqual(seated["seq"], 4)
        # 2、3 是授权地板造成的合法空洞；状态回退到 2 后，next_seq=3 会插入旧区。
        conn.execute("UPDATE ledger_state SET seq_high_water=2 WHERE id=1")
        before = self._snapshot(conn)

        with self.assertRaises(ledgerdb.LedgerError):
            self._append(conn, "must-not-fill-hole")

        self._assert_unchanged(conn, before)

    def test_07_invalid_schema_versions_refuse_append_without_consuming_seq(self):
        conn = self._connect()
        self._append(conn, "seed")
        for schema_version in (-1, 0, 1, ledgerdb.LEDGER_SCHEMA_VERSION + 1, "not-an-int"):
            with self.subTest(schema_version=schema_version):
                conn.execute(
                    "UPDATE ledger_state SET schema_version=? WHERE id=1",
                    (schema_version,),
                )
                before = self._snapshot(conn)
                with self.assertRaises(ledgerdb.LedgerError):
                    self._append(conn, f"bad-schema-{schema_version}")
                self._assert_unchanged(conn, before)

        conn.execute(
            "UPDATE ledger_state SET schema_version=? WHERE id=1",
            (ledgerdb.LEDGER_SCHEMA_VERSION,),
        )
        recovered = self._append(conn, "after-schema-repair")
        self.assertEqual(recovered["seq"], 2, "失败不得消费序号")

    def test_08_state_update_sql_failure_rolls_back_event_state_and_sequence(self):
        conn = self._connect()
        self._append(conn, "seed")
        before = self._snapshot(conn)
        conn.execute(
            "CREATE TRIGGER fail_state_update BEFORE UPDATE ON ledger_state "
            "BEGIN SELECT RAISE(ABORT, 'injected state failure'); END"
        )

        with self.assertRaises(sqlite3.Error):
            self._append(conn, "state-update-fails")

        self._assert_unchanged(conn, before)
        conn.execute("DROP TRIGGER fail_state_update")
        recovered = self._append(conn, "after-trigger-repair")
        self.assertEqual(recovered["seq"], 2, "失败不得消费序号")

    def test_09_malformed_state_table_sql_refuses_append_without_consuming_seq(self):
        conn = self._connect()
        self._append(conn, "seed")
        conn.execute("DROP TABLE ledger_state")
        conn.execute(
            "CREATE TABLE ledger_state ("
            "id INTEGER PRIMARY KEY, current_generation INTEGER NOT NULL)"
        )
        before = self._storage_snapshot(conn)

        with self.assertRaises(ledgerdb.LedgerError):
            self._append(conn, "malformed-state")

        self._assert_storage_unchanged(conn, before)

    def test_10_closed_connection_refuses_append_and_reopen_keeps_next_seq(self):
        conn = self._connect()
        self._append(conn, "seed")
        before = self._snapshot(conn)
        conn.close()

        with self.assertRaises(sqlite3.Error):
            self._append(conn, "closed-connection")

        reopened = self._connect(init=False)
        self._assert_unchanged(reopened, before)
        recovered = self._append(reopened, "after-reopen")
        self.assertEqual(recovered["seq"], 2, "失败不得消费序号")

    def test_11_ensure_schema_refuses_high_water_regression_without_repair(self):
        conn = self._connect()
        self._append(conn, "seed-1")
        self._append(conn, "seed-2")
        conn.execute("UPDATE ledger_state SET seq_high_water=1 WHERE id=1")
        before = self._snapshot(conn)

        with self.assertRaisesRegex(ledgerdb.LedgerError, "序号高于 ledger_state"):
            ledgerdb.ensure_schema(conn)

        self._assert_unchanged(conn, before)
        conn.execute("UPDATE ledger_state SET seq_high_water=2 WHERE id=1")
        recovered = self._append(conn, "after-ensure-repair")
        self.assertEqual(recovered["seq"], 3, "失败不得消费序号")

    def test_12_recover_generation_refuses_high_water_regression_without_repair(self):
        conn = self._connect()
        self._append(conn, "seed-1")
        self._append(conn, "seed-2")
        conn.execute("UPDATE ledger_state SET seq_high_water=1 WHERE id=1")
        before = self._snapshot(conn)

        with self.assertRaisesRegex(ledgerdb.LedgerError, "序号高于 ledger_state"):
            ledgerdb.recover_generation(conn, 1, 0)

        self._assert_unchanged(conn, before)
        conn.execute("UPDATE ledger_state SET seq_high_water=2 WHERE id=1")
        recovered = self._append(conn, "after-recover-repair")
        self.assertEqual(recovered["seq"], 3, "失败不得消费序号")


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""import_archive 跨流／跨代次行序属性回归（A64）。

明确规则：档案物理行序中，同一 stream 的 seq 必须严格递增；不同 stream 可以交错。
当前 SQLite 事件表以 seq 为全库主键，因此同一 seq 即使出现在不同 stream 也必须
整批拒绝。进口不得先按 (stream, seq) 排序再掩盖同流倒退。代次 1 的档案重建后，
继续追加必须从高地板之上取号。

只调用生产 API：load_policy／connect／init_db／append_event／recover_generation／
iter_events／canonical_json／import_archive／count_events／verify_chain。夹具行全部由
生产追加 API 产生，再按公开 EVENT_COLUMNS 投影成档案；不直接写 SQLite 内部字段。

隔离：SIH_LEDGER_DB／SIH_LEDGER_HOME／HOME／TMPDIR 全部指向
SIH_TEST_TMP_ROOT 指定的隔离目录，缺省为
experiments/rigs/ledger-migration-rehearsal/final-audit/fix-tmp/A64/。
串行单文件跑法：
    python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）
"""
from __future__ import annotations

import contextlib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


import ledgerdb  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))

DEFAULT_ISOLATED_ROOT = (
    REPO.parent / "experiments" / "rigs" / "ledger-migration-rehearsal"
    / "final-audit" / "fix-tmp" / "A64"
)
ISOLATED_ROOT = Path(os.environ.get(
    "SIH_TEST_TMP_ROOT", DEFAULT_ISOLATED_ROOT,
)).expanduser().resolve()
TS = "2026-12-06T00:00:00Z"
GATE = "gate"
LEASE = "lease"
GATE_KIND = "gate_run"
LEASE_KIND = "lease_event"


class ImportArchiveOrderPropertyTests(unittest.TestCase):
    def setUp(self) -> None:
        ISOLATED_ROOT.mkdir(parents=True, exist_ok=True)
        for name in ("ledger-home", "home", "tmp"):
            (ISOLATED_ROOT / name).mkdir(parents=True, exist_ok=True)
        case_ctx = tempfile.TemporaryDirectory(prefix="a64-", dir=ISOLATED_ROOT)
        self.addCleanup(case_ctx.cleanup)
        self.tmp = Path(case_ctx.name)
        env_patch = patch.dict(os.environ, {
            "SIH_LEDGER_DB": str(ISOLATED_ROOT / "ledger.sqlite"),
            "SIH_LEDGER_HOME": str(ISOLATED_ROOT / "ledger-home"),
            "HOME": str(ISOLATED_ROOT / "home"),
            "TMPDIR": str(ISOLATED_ROOT / "tmp"),
            "SIH_LEDGER_WRITE_AUTHORIZED": "1",
        })
        env_patch.start()
        self.addCleanup(env_patch.stop)
        self.policy = ledgerdb.load_policy()

    @contextlib.contextmanager
    def empty_db(self, name: str):
        """每个场景独立空库；连接关闭由上下文负责。"""
        db = self.tmp / f"{name}.sqlite"
        conn = ledgerdb.connect(db, self.policy)
        try:
            ledgerdb.init_db(conn)
            self.assertEqual(ledgerdb.count_events(conn), 0)
            yield conn, self.tmp
        finally:
            conn.close()

    @staticmethod
    def archive_row(row: dict) -> dict:
        """按生产档案形状投影；代次 0 保持旧 11 列字节。"""
        projected = {key: row[key] for key in ledgerdb.EVENT_COLUMNS}
        if int(row["recovery_generation"]) > 0:
            projected["recovery_generation"] = int(row["recovery_generation"])
        return projected

    def export_rows(self, conn, stream: str | None = None) -> list[dict]:
        return [
            self.archive_row(row)
            for row in ledgerdb.iter_events(conn, stream, include_generation=True)
        ]

    @staticmethod
    def write_archive(path: Path, rows: list[dict]) -> None:
        path.write_text(
            "".join(ledgerdb.canonical_json(row) + "\n" for row in rows),
            encoding="utf-8",
        )

    def append(self, conn, stream: str, entity_key: str, payload: dict) -> dict:
        kind = GATE_KIND if stream == GATE else LEASE_KIND
        return ledgerdb.append_event(
            conn, stream, kind, entity_key, payload,
            ts=TS, policy=self.policy, include_generation=True,
        )

    def assert_stream_seqs(self, conn, expected: dict[str, list[int]]) -> None:
        for stream, seqs in expected.items():
            with self.subTest(stream=stream):
                got = [row["seq"] for row in ledgerdb.iter_events(conn, stream)]
                self.assertEqual(got, seqs)
                self.assertTrue(all(left < right for left, right in zip(got, got[1:])))
                self.assertEqual(ledgerdb.verify_chain(conn, stream, self.policy), [])

    def test_interleaved_streams_with_strict_per_stream_order_are_accepted(self) -> None:
        with self.empty_db("gate-source") as (gate_source, tmp):
            ledgerdb.recover_generation(gate_source, 0, 10)
            self.append(gate_source, GATE, "gate-11", {"n": 1})
            self.append(gate_source, GATE, "gate-12", {"n": 2})
            gate_rows = self.export_rows(gate_source, GATE)

        with self.empty_db("lease-source") as (_lease_source, _tmp):
            self.append(_lease_source, LEASE, "lease-1", {"n": 3})
            self.append(_lease_source, LEASE, "lease-2", {"n": 4})
            lease_rows = self.export_rows(_lease_source, LEASE)

        # 物理行序跨流交错，且全局 seq 并非递增；只要求各流自身严格递增。
        interleaved = [gate_rows[0], lease_rows[0], gate_rows[1], lease_rows[1]]
        self.assertEqual(
            [(row["stream"], row["seq"]) for row in interleaved],
            [(GATE, 11), (LEASE, 1), (GATE, 12), (LEASE, 2)],
        )
        archive = tmp / "interleaved.ndjson"
        self.write_archive(archive, interleaved)

        with self.empty_db("rebuilt") as (rebuilt, _tmp):
            result = ledgerdb.import_archive(rebuilt, archive, self.policy)
            self.assertEqual(
                (result["lines"], result["imported"], result["max_seq"],
                 result["seq_high_water"]),
                (4, 4, 12, 12),
            )
            self.assert_stream_seqs(rebuilt, {GATE: [11, 12], LEASE: [1, 2]})

    def test_same_seq_in_different_streams_is_rejected_atomically(self) -> None:
        with self.empty_db("gate-source") as (gate_source, tmp):
            gate_row = self.append(gate_source, GATE, "gate-seq-1", {"stream": GATE})
            gate_rows = self.export_rows(gate_source, GATE)

        with self.empty_db("lease-source") as (_lease_source, _tmp):
            ledgerdb.recover_generation(_lease_source, 1, 0)
            lease_row = self.append(_lease_source, LEASE, "lease-seq-1", {"stream": LEASE})
            lease_rows = self.export_rows(_lease_source, LEASE)

        self.assertEqual((gate_row["seq"], lease_row["seq"]), (1, 1))
        archive = tmp / "same-seq-cross-stream.ndjson"
        self.write_archive(archive, gate_rows + lease_rows)

        with self.empty_db("rebuilt") as (rebuilt, _tmp):
            with self.assertRaisesRegex(ledgerdb.LedgerError, "seq 重复"):
                ledgerdb.import_archive(rebuilt, archive, self.policy)
            self.assertEqual(ledgerdb.count_events(rebuilt), 0)
            probe = self.append(rebuilt, GATE, "after-reject", {"probe": True})
            self.assertEqual(probe["seq"], 1)

    def test_duplicate_seq_in_same_stream_is_rejected_atomically(self) -> None:
        with self.empty_db("first-source") as (first_source, tmp):
            self.append(first_source, GATE, "gate-first", {"copy": 1})
            first_rows = self.export_rows(first_source, GATE)

        with self.empty_db("second-source") as (_second_source, _tmp):
            self.append(_second_source, GATE, "gate-second", {"copy": 2})
            second_rows = self.export_rows(_second_source, GATE)

        archive = tmp / "duplicate-same-stream.ndjson"
        self.write_archive(archive, first_rows + second_rows)

        with self.empty_db("rebuilt") as (rebuilt, _tmp):
            with self.assertRaisesRegex(ledgerdb.LedgerError, "seq 重复"):
                ledgerdb.import_archive(rebuilt, archive, self.policy)
            self.assertEqual(ledgerdb.count_events(rebuilt), 0)
            probe = self.append(rebuilt, GATE, "after-reject", {"probe": True})
            self.assertEqual(probe["seq"], 1)

    def test_reversed_rows_in_one_stream_are_rejected_even_when_interleaved(self) -> None:
        with self.empty_db("source") as (source, tmp):
            self.append(source, GATE, "gate-1", {"n": 1})
            self.append(source, LEASE, "lease-1", {"n": 2})
            self.append(source, GATE, "gate-2", {"n": 3})
            self.append(source, LEASE, "lease-2", {"n": 4})
            rows = self.export_rows(source)
            by_identity = {(row["stream"], row["seq"]): row for row in rows}
            disordered = [
                by_identity[(LEASE, 2)],
                by_identity[(GATE, 3)],
                by_identity[(GATE, 1)],
                by_identity[(LEASE, 4)],
            ]
            archive = tmp / "reversed-interleaved.ndjson"
            self.write_archive(archive, disordered)

            with self.empty_db("rebuilt") as (rebuilt, _tmp):
                with self.assertRaisesRegex(ledgerdb.LedgerError, "seq 倒退"):
                    ledgerdb.import_archive(rebuilt, archive, self.policy)
                self.assertEqual(ledgerdb.count_events(rebuilt), 0)
                probe = self.append(rebuilt, GATE, "after-reject", {"probe": True})
                self.assertEqual(probe["seq"], 1)

    def test_generation_one_rebuild_continues_above_high_water(self) -> None:
        with self.empty_db("source") as (source, tmp):
            self.append(source, GATE, "gate-g0", {"generation": 0})
            self.append(source, LEASE, "lease-g0", {"generation": 0})
            ledgerdb.recover_generation(source, 1, 100)
            gate_g1 = self.append(source, GATE, "gate-g1", {"generation": 1})
            lease_g1 = self.append(source, LEASE, "lease-g1", {"generation": 1})
            self.assertEqual((gate_g1["seq"], lease_g1["seq"]), (101, 102))
            rows = self.export_rows(source)
            archive = tmp / "mixed-generation.ndjson"
            self.write_archive(archive, rows)

            with self.empty_db("rebuilt") as (rebuilt, _tmp):
                result = ledgerdb.import_archive(rebuilt, archive, self.policy)
                self.assertEqual(
                    (result["lines"], result["imported"], result["max_seq"],
                     result["current_generation"], result["seq_high_water"]),
                    (4, 4, 102, 1, 102),
                )
                self.assert_stream_seqs(rebuilt, {GATE: [1, 101], LEASE: [2, 102]})
                got = list(ledgerdb.iter_events(rebuilt, include_generation=True))
                self.assertEqual(
                    [(row["stream"], row["seq"], row["recovery_generation"],
                      row["event_uid"]) for row in got],
                    [
                        (GATE, 1, 0, "g0:s1"),
                        (LEASE, 2, 0, "g0:s2"),
                        (GATE, 101, 1, "g1:s101"),
                        (LEASE, 102, 1, "g1:s102"),
                    ],
                )
                continued = self.append(rebuilt, GATE, "after-rebuild", {"generation": 1})
                self.assertEqual(
                    (continued["seq"], continued["recovery_generation"],
                     continued["event_uid"]),
                    (103, 1, "g1:s103"),
                )
                self.assert_stream_seqs(rebuilt, {GATE: [1, 101, 103], LEASE: [2, 102]})


if __name__ == "__main__":
    unittest.main()

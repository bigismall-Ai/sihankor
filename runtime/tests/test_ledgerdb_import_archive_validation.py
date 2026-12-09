#!/usr/bin/env python3
"""import_archive 外层行校验回归（test_ledgerdb_import_archive_validation）——A63。

只走生产 API：load_policy／connect／init_db／canonical_json／compute_hash／
import_archive／count_events／iter_events／append_event／verify_chain。
覆盖非对象行、必需键缺失、seq 类型／重复／倒退、recovery_generation 非法、
hash 不符、canonical payload 哈希不符，以及合法档案重建。每个拒绝用例都从
新的空库开始，并在拒绝后确认零事件、事务可继续、首个追加序号仍为 1。

隔离：SIH_LEDGER_DB／SIH_LEDGER_HOME／HOME／TMPDIR 全部指向
experiments/rigs/ledger-migration-rehearsal/final-audit/fix-tmp/A63/。
串行单文件跑法：
    python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）
"""
from __future__ import annotations

import contextlib
import json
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
    / "final-audit" / "fix-tmp" / "A63"
)
ISOLATED_ROOT = Path(os.environ.get(
    "SIH_TEST_TMP_ROOT", DEFAULT_ISOLATED_ROOT,
)).expanduser().resolve()
STREAM = "gate"
KIND = "gate_run"
TS = "2026-12-06T00:00:00Z"
GENESIS = "GENESIS-LEDGER"
_MISSING = object()


class ImportArchiveRowValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        ISOLATED_ROOT.mkdir(parents=True, exist_ok=True)
        env_patch = patch.dict(os.environ, {
            "SIH_LEDGER_DB": str(ISOLATED_ROOT / "ledger.sqlite"),
            "SIH_LEDGER_HOME": str(ISOLATED_ROOT),
            "HOME": str(ISOLATED_ROOT),
            "TMPDIR": str(ISOLATED_ROOT),
            "SIH_LEDGER_WRITE_AUTHORIZED": "1",
        })
        env_patch.start()
        self.addCleanup(env_patch.stop)

    @contextlib.contextmanager
    def empty_db(self):
        """每个用例独立空库，避免前一个拒绝用例污染后一个用例。"""
        with tempfile.TemporaryDirectory(prefix="a63-", dir=ISOLATED_ROOT) as tmp_text:
            tmp = Path(tmp_text)
            legacy = tmp / "legacy.ndjson"
            legacy.write_text("", encoding="utf-8")
            db = tmp / "ledger.sqlite"
            archive = tmp / "archive.ndjson"
            policy_path = tmp / "policy.toml"
            policy_path.write_text(
                "[db]\n"
                'path_env = "SIH_LEDGER_DB"\n'
                f"default_path = {json.dumps(str(db))}\n"
                'journal_mode = "delete"\n'
                "busy_timeout_ms = 5000\n\n"
                "[chain]\n"
                f'genesis = "{GENESIS}"\n'
                'algorithm = "sha256"\n\n'
                "[streams.gate]\n"
                f"legacy_path = {json.dumps(str(legacy))}\n"
                'kind_key = ""\n'
                f'default_kind = "{KIND}"\n'
                'entity_key = "commit"\n',
                encoding="utf-8",
            )
            policy = ledgerdb.load_policy(policy_path)
            conn = ledgerdb.connect(db, policy)
            try:
                ledgerdb.init_db(conn)
                self.assertEqual(ledgerdb.count_events(conn), 0)
                yield conn, policy, archive
            finally:
                conn.close()

    def chain_body(self, payload_text: str) -> dict:
        return {
            "stream": STREAM,
            "kind": KIND,
            "entity_key": "archive-1",
            "payload": payload_text,
            "ts": TS,
            "origin": "archive",
            "legacy_line": None,
        }

    def make_row(self, policy: dict, seq, *, prev_hash: str = GENESIS,
                 payload=None, generation=_MISSING, entity_key: str = "archive-1") -> dict:
        if payload is None:
            payload = {"archive": True, "seq": seq}
        payload_text = ledgerdb.canonical_json(payload)
        body = self.chain_body(payload_text)
        body["entity_key"] = entity_key
        row = {
            "seq": seq,
            "ts": TS,
            "stream": STREAM,
            "kind": KIND,
            "entity_key": entity_key,
            "payload": payload,
            "prev_hash": prev_hash,
            "hash": ledgerdb.compute_hash(
                prev_hash, body, str(policy["chain"]["algorithm"])
            ),
            "origin": "archive",
            "legacy_line": None,
            "dedup_key": f"archive:{seq}",
        }
        if generation is not _MISSING:
            row["recovery_generation"] = generation
        return row

    def write_rows(self, archive: Path, rows: list[dict]) -> None:
        archive.write_text(
            "".join(ledgerdb.canonical_json(row) + "\n" for row in rows),
            encoding="utf-8",
        )

    def assert_rejected_without_write(self, content: str) -> None:
        with self.empty_db() as (conn, policy, archive):
            archive.write_text(content, encoding="utf-8")
            with self.assertRaises(ledgerdb.LedgerError):
                ledgerdb.import_archive(conn, archive, policy)
            self.assertEqual(ledgerdb.count_events(conn), 0)
            self.assertEqual(list(ledgerdb.iter_events(conn)), [])
            # 公开追加 API 同时探针事务已回滚、seq 高水位未被坏档抬高。
            probe = ledgerdb.append_event(
                conn, STREAM, KIND, "after-reject", {"probe": True},
                ts=TS, policy=policy,
            )
            self.assertEqual(probe["seq"], 1)
            self.assertEqual(ledgerdb.count_events(conn), 1)

    def assert_rows_rejected(self, rows: list[dict]) -> None:
        self.assert_rejected_without_write(
            "".join(ledgerdb.canonical_json(row) + "\n" for row in rows)
        )

    def test_non_object_rows_rejected(self) -> None:
        for value in ([], "text", 7, 1.5, True, None):
            with self.subTest(value=value):
                self.assert_rejected_without_write(ledgerdb.canonical_json(value) + "\n")

    def test_missing_required_keys_rejected(self) -> None:
        required = (
            "seq", "ts", "stream", "kind", "entity_key", "payload", "prev_hash",
            "hash", "origin", "legacy_line", "dedup_key",
        )
        with self.empty_db() as (_conn, policy, _archive):
            valid = self.make_row(policy, 1)
        for key in required:
            with self.subTest(key=key):
                row = dict(valid)
                row.pop(key)
                self.assert_rows_rejected([row])

    def test_non_integer_or_negative_seq_rejected(self) -> None:
        for value in (True, False, "1", 1.0, 1.5, None, -1):
            with self.subTest(value=value):
                with self.empty_db() as (_conn, policy, _archive):
                    row = self.make_row(policy, value)
                self.assert_rows_rejected([row])

    def test_duplicate_seq_rejected(self) -> None:
        with self.empty_db() as (_conn, policy, _archive):
            first = self.make_row(policy, 1)
            second = self.make_row(
                policy, 1, prev_hash=first["hash"], entity_key="archive-2"
            )
        self.assert_rows_rejected([first, second])

    def test_backward_seq_order_rejected(self) -> None:
        with self.empty_db() as (_conn, policy, _archive):
            first = self.make_row(policy, 1)
            second = self.make_row(
                policy, 2, prev_hash=first["hash"], entity_key="archive-2"
            )
        # 两行各自哈希与升序链都合法，只把档案行序颠倒；进口不得靠排序掩盖倒退。
        self.assert_rows_rejected([second, first])

    def test_invalid_recovery_generation_rejected(self) -> None:
        for value in (True, False, "0", 0.0, 1.5, None, -1, [], {}):
            with self.subTest(value=value):
                with self.empty_db() as (_conn, policy, _archive):
                    row = self.make_row(policy, 1, generation=value)
                self.assert_rows_rejected([row])

    def test_hash_mismatch_rejected(self) -> None:
        with self.empty_db() as (_conn, policy, _archive):
            row = self.make_row(policy, 1)
            row["hash"] = "0" * 64
        self.assert_rows_rejected([row])

    def test_noncanonical_payload_hash_rejected(self) -> None:
        payload = {"z": 1, "a": 2}
        noncanonical_payload_text = json.dumps(payload, ensure_ascii=False)
        self.assertNotEqual(
            noncanonical_payload_text, ledgerdb.canonical_json(payload)
        )
        with self.empty_db() as (_conn, policy, _archive):
            body = self.chain_body(noncanonical_payload_text)
            row = {
                "seq": 1,
                "ts": TS,
                "stream": STREAM,
                "kind": KIND,
                "entity_key": "archive-1",
                "payload": payload,
                "prev_hash": GENESIS,
                "hash": ledgerdb.compute_hash(
                    GENESIS, body, str(policy["chain"]["algorithm"])
                ),
                "origin": "archive",
                "legacy_line": None,
                "dedup_key": "archive:1",
                "recovery_generation": 0,
            }
        # 外层 JSON 保留 payload 的原始非规范文本；hash 却承诺该文本，必须拒绝。
        line = json.dumps(row, ensure_ascii=False)
        self.assertIn('"payload": {"z": 1, "a": 2}', line)
        self.assert_rejected_without_write(line + "\n")

    def test_bad_row_after_valid_prefix_rolls_back(self) -> None:
        with self.empty_db() as (_conn, policy, _archive):
            first = self.make_row(policy, 1)
            second = self.make_row(
                policy, 2, prev_hash=first["hash"], entity_key="archive-2"
            )
            second["hash"] = "0" * 64
        self.assert_rows_rejected([first, second])

    def test_valid_archive_imports_and_verifies(self) -> None:
        with self.empty_db() as (conn, policy, archive):
            first = self.make_row(policy, 41, payload={"archive": True, "n": 1})
            second = self.make_row(
                policy, 43, prev_hash=first["hash"], payload=["雪", 2, None],
                generation=3, entity_key="archive-2",
            )
            self.write_rows(archive, [first, second])
            before = archive.read_bytes()
            result = ledgerdb.import_archive(conn, archive, policy)
            self.assertEqual(
                (result["lines"], result["imported"], result["max_seq"],
                 result["current_generation"], result["seq_high_water"]),
                (2, 2, 43, 3, 43),
            )
            rows = list(ledgerdb.iter_events(conn, STREAM, include_generation=True))
            self.assertEqual(
                [(row["seq"], row["recovery_generation"], row["event_uid"])
                 for row in rows],
                [(41, 0, "g0:s41"), (43, 3, "g3:s43")],
            )
            self.assertEqual(rows[0]["payload"], {"archive": True, "n": 1})
            self.assertEqual(rows[1]["payload"], ["雪", 2, None])
            self.assertEqual(ledgerdb.verify_chain(conn, STREAM, policy), [])
            self.assertEqual(archive.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()

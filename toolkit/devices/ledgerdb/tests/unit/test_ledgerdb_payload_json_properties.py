#!/usr/bin/env python3
"""append_event 全 JSON payload 属性回归（test_ledgerdb_payload_json_properties）——A56。

只走生产 API：append_event／iter_events／canonical_json／compute_hash／
import_archive／verify_chain。覆盖 list、string、number、bool、null、嵌套对象、
Unicode 与空容器；每条 payload 都走「写档 → 空库重建 → 逐行／逐字节对表」。
看起来像 JSON 的字符串必须始终保持字符串，不能被二次解析；规范化 payload
重算的链哈希必须与旧行及重建行一致。

隔离：SIH_LEDGER_DB／SIH_LEDGER_HOME／HOME／TMPDIR 全部指向
experiments/rigs/ledger-migration-rehearsal/final-audit/fix-tmp/A56/。
串行单文件跑法：
    python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）
"""
from __future__ import annotations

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
    / "final-audit" / "fix-tmp" / "A56"
)
ISOLATED_ROOT = Path(os.environ.get(
    "SIH_TEST_TMP_ROOT", DEFAULT_ISOLATED_ROOT,
)).expanduser().resolve()
STREAM = "gate"
KIND = "gate_run"
TS = "2026-12-06T00:00:00Z"


def archive_bytes(rows: list[dict]) -> bytes:
    """用生产 canonical_json 生成规范 JSONL；不触碰 SQLite 内部字段。"""
    return b"".join(
        (ledgerdb.canonical_json(row) + "\n").encode("utf-8") for row in rows
    )


class AppendEventPayloadJsonProperties(unittest.TestCase):
    def setUp(self) -> None:
        ISOLATED_ROOT.mkdir(parents=True, exist_ok=True)
        env_patch = patch.dict(os.environ, {
            "SIH_LEDGER_DB": str(ISOLATED_ROOT / "ledger.sqlite"),
            "SIH_LEDGER_HOME": str(ISOLATED_ROOT),
            "HOME": str(ISOLATED_ROOT),
            "TMPDIR": str(ISOLATED_ROOT),
            "SIH_TEST_TMP_ROOT": str(ISOLATED_ROOT),
        })
        env_patch.start()
        self.addCleanup(env_patch.stop)

        tmp_ctx = tempfile.TemporaryDirectory(prefix="a56-", dir=ISOLATED_ROOT)
        self.addCleanup(tmp_ctx.cleanup)
        self.tmp = Path(tmp_ctx.name)
        self.db = self.tmp / "source.sqlite"
        self.policy = ledgerdb.load_policy()
        self.conn = ledgerdb.connect(self.db, self.policy)
        self.addCleanup(self.conn.close)
        ledgerdb.init_db(self.conn)

    def assert_json_equal(self, got, want, label: str) -> None:
        """类型与规范化 JSON 都比：防止 True 被 1 冒充、字符串被对象冒充。"""
        self.assertIs(type(got), type(want), label)
        self.assertEqual(
            ledgerdb.canonical_json(got), ledgerdb.canonical_json(want), label
        )

    def append_payloads(self, payloads: list, *, include_generation: bool = False) -> list[dict]:
        appended = []
        for index, payload in enumerate(payloads, start=1):
            appended.append(ledgerdb.append_event(
                self.conn,
                STREAM,
                KIND,
                f"payload-{index}",
                payload,
                ts=TS,
                origin="live",
                dedup_key=f"payload:{index}",
                policy=self.policy,
                include_generation=include_generation,
            ))
        return appended

    def write_archive(self, name: str, rows: list[dict]) -> Path:
        path = self.tmp / name
        path.write_bytes(archive_bytes(rows))
        return path

    def rebuild_empty_db(self, archive: Path):
        rebuilt_path = self.tmp / "rebuilt.sqlite"
        rebuilt = ledgerdb.connect(rebuilt_path, self.policy)
        self.addCleanup(rebuilt.close)
        ledgerdb.init_db(rebuilt)
        self.assertEqual(ledgerdb.count_events(rebuilt), 0, "重建目标必须是空库")
        result = ledgerdb.import_archive(rebuilt, archive, self.policy)
        return rebuilt, result

    def roundtrip(self, payloads: list, *, include_generation: bool = False):
        appended = self.append_payloads(payloads, include_generation=include_generation)
        source_rows = list(ledgerdb.iter_events(self.conn, STREAM))
        source_archive = self.write_archive("source.ndjson", source_rows)
        source_bytes = source_archive.read_bytes()

        rebuilt, result = self.rebuild_empty_db(source_archive)
        rebuilt_rows = list(ledgerdb.iter_events(rebuilt, STREAM))
        rebuilt_archive = self.write_archive("rebuilt.ndjson", rebuilt_rows)
        return (
            appended,
            source_rows,
            source_bytes,
            rebuilt,
            result,
            rebuilt_rows,
            rebuilt_archive.read_bytes(),
        )

    def expected_hash(self, row: dict, payload) -> str:
        """用公开行字段＋原始 payload 的规范文本独立复算链哈希。"""
        body = {
            "stream": row["stream"],
            "kind": row["kind"],
            "entity_key": row["entity_key"],
            "payload": ledgerdb.canonical_json(payload),
            "ts": row["ts"],
            "origin": row["origin"],
            "legacy_line": row["legacy_line"],
        }
        return ledgerdb.compute_hash(
            row["prev_hash"], body, str(self.policy["chain"]["algorithm"])
        )

    def test_all_json_payloads_roundtrip_row_and_byte_identical(self) -> None:
        payloads = [
            ["list", 1, True, False, None, {"nested": ["雪", 3.5]}],
            "plain string",
            0,
            -17,
            3.5,
            1.0,
            2**70,
            True,
            False,
            None,
            {
                "nested": {"items": [1, True, None, {"雪": "☃️🙂"}]},
                "empty_list": [],
                "empty_object": {},
            },
            "雪☃️🙂",
            [],
            {},
            "",
        ]
        (
            appended,
            source_rows,
            source_bytes,
            rebuilt,
            result,
            rebuilt_rows,
            rebuilt_bytes,
        ) = self.roundtrip(payloads)

        self.assertEqual(result["imported"], len(payloads))
        self.assertEqual(len(source_rows), len(payloads))
        self.assertEqual(len(rebuilt_rows), len(payloads))
        self.assertEqual(
            [row["seq"] for row in source_rows], list(range(1, len(payloads) + 1))
        )
        for index, (got, want) in enumerate(zip(appended, payloads), start=1):
            self.assert_json_equal(got["payload"], want, f"append 返回值 {index}")
        for index, (got, want) in enumerate(zip(source_rows, payloads), start=1):
            self.assert_json_equal(got["payload"], want, f"源库读值 {index}")
        for index, (got, want) in enumerate(zip(rebuilt_rows, payloads), start=1):
            self.assert_json_equal(got["payload"], want, f"重建库读值 {index}")
        for index, (old, new) in enumerate(zip(source_rows, rebuilt_rows), start=1):
            self.assertEqual(
                ledgerdb.canonical_json(old), ledgerdb.canonical_json(new),
                f"第 {index} 行不等价",
            )
            self.assertEqual(old["hash"], new["hash"], f"第 {index} 行哈希漂移")
        self.assertEqual(source_bytes, rebuilt_bytes, "重建前后档案必须逐字节相同")
        self.assertIn("雪".encode("utf-8"), source_bytes, "Unicode 必须原样落档")
        self.assertNotIn(b"\\u96ea", source_bytes, "Unicode 不得被转义")
        self.assertEqual(ledgerdb.verify_chain(self.conn, STREAM, self.policy), [])
        self.assertEqual(ledgerdb.verify_chain(rebuilt, STREAM, self.policy), [])

    def test_json_looking_strings_are_not_parsed_twice(self) -> None:
        payloads = [
            '{"a":1}',
            "[1,2,3]",
            "null",
            "true",
            "false",
            "123",
            "1.5",
            '"quoted"',
            "",
        ]
        (
            appended,
            source_rows,
            source_bytes,
            rebuilt,
            result,
            rebuilt_rows,
            rebuilt_bytes,
        ) = self.roundtrip(payloads, include_generation=True)

        self.assertEqual(result["imported"], len(payloads))
        for index, want in enumerate(payloads, start=1):
            self.assertIs(type(appended[index - 1]["payload"]), str)
            self.assertEqual(appended[index - 1]["payload"], want)
            self.assertIs(type(source_rows[index - 1]["payload"]), str)
            self.assertEqual(source_rows[index - 1]["payload"], want)
            self.assertIs(type(rebuilt_rows[index - 1]["payload"]), str)
            self.assertEqual(rebuilt_rows[index - 1]["payload"], want)
            self.assertIn(
                ledgerdb.canonical_json(want).encode("utf-8"),
                source_bytes,
                f"字符串 {index} 必须以 JSON 字符串形态落档",
            )
        self.assertEqual(source_bytes, rebuilt_bytes, "字符串档案重建后必须逐字节相同")
        self.assertEqual(ledgerdb.verify_chain(self.conn, STREAM, self.policy), [])
        self.assertEqual(ledgerdb.verify_chain(rebuilt, STREAM, self.policy), [])

    def test_canonical_payload_hash_matches_old_and_rebuilt_rows(self) -> None:
        payloads = [
            [],
            {},
            "",
            "雪☃️🙂",
            0,
            1.5,
            True,
            False,
            None,
            {"nested": [1, True, None, {"x": "雪"}]},
            '{"not":"parsed"}',
        ]
        (
            _appended,
            source_rows,
            _source_bytes,
            rebuilt,
            result,
            rebuilt_rows,
            _rebuilt_bytes,
        ) = self.roundtrip(payloads)

        self.assertEqual(result["imported"], len(payloads))
        for index, (old, new, payload) in enumerate(
            zip(source_rows, rebuilt_rows, payloads), start=1
        ):
            expected = self.expected_hash(old, payload)
            self.assertEqual(old["hash"], expected, f"旧行 {index} 哈希不合")
            self.assertEqual(new["hash"], old["hash"], f"重建行 {index} 哈希漂移")
            self.assertEqual(new["hash"], expected, f"重建行 {index} 哈希不合")
            self.assertEqual(new["prev_hash"], old["prev_hash"])
        self.assertEqual(ledgerdb.verify_chain(self.conn, STREAM, self.policy), [])
        self.assertEqual(ledgerdb.verify_chain(rebuilt, STREAM, self.policy), [])


if __name__ == "__main__":
    unittest.main()

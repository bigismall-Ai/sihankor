#!/usr/bin/env python3
"""台账 SQLite 底座考题面（test_ledgerdb）——七型。

七型（S1 批次书原文口径）：
  一、政策件 fail-closed：缺 [db]／缺 [streams]／路径坏 → 拒载；
  二、两进程并发追加（各 100 条同流）→ 总行数 200、seq 连续、链全过、零丢失；
  三、只追加触发器负例：UPDATE／DELETE 被拒；
  四、幂等：同 dedup_key 第二次 append 返回已有行、行数不变；不同 dedup_key 各成行；
  五、链负例：篡改一行 payload → verify_chain 必红；删行 → 链断；
  六、旧账导入对表：全量导入 core/law/gate-ledger.ndjson → payload 逐条等于原行对象、条数相等、链绿；
  七、重放确定性：同库同查询两次，序列化结果逐字节同。

本件是 S1 基建批的考题面：只验新底座（py/ledgerdb.py），不切任何读者——既有账读者
（test_lease 等）零回红。并发型走 subprocess 两个真子进程（受阻协议：沙箱下 multiprocessing
fork 受限时的替代路径）；库路一律显式 tmp 路径（生产缺省路径只做装载校验，不真建）。
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import ledgerdb  # noqa: E402
from ledgerdb import (  # noqa: E402
    LedgerError, append_event, canonical_json, connect, count_events, import_legacy,
    init_db, iter_events, load_policy, verify_chain,
)
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

LEGACY_GATE = PATHS.get("gate_ledger")
PY_DIR = str(PATHS.get("toolkit_devices"))

APPEND_SCRIPT = r"""
import sys
sys.path.insert(0, sys.argv[1])
import ledgerdb
py_dir, db_path, stream, tag, n, ts = sys.argv[1:7]
policy = ledgerdb.load_policy()
conn = ledgerdb.connect(db_path, policy)
ledgerdb.init_db(conn)
for i in range(int(n)):
    ledgerdb.append_event(conn, stream, "gate_run", tag + "-" + str(i),
                          {"tag": tag, "i": i}, ts=ts, origin="live",
                          dedup_key=tag + ":" + str(i), policy=policy)
conn.close()
"""


def _mp_worker(db_path: str, stream: str, tag: str, n: int, ts: str) -> None:
    """multiprocessing（spawn 上下文）子进程工作件——模块级函数，spawn 须能重导入本模块。"""
    policy = ledgerdb.load_policy()
    conn = ledgerdb.connect(db_path, policy)
    ledgerdb.init_db(conn)
    for i in range(n):
        ledgerdb.append_event(conn, stream, "gate_run", f"{tag}-{i}",
                              {"tag": tag, "i": i}, ts=ts, origin="live",
                              dedup_key=f"{tag}:{i}", policy=policy)
    conn.close()


class LedgerBase(unittest.TestCase):
    """共用夹具：tmp 库路＋可改动的政策件（政策件副本落 tmp，改它不碰仓内件）。"""

    def setUp(self) -> None:
        # 本件 policy 的 default_path 就是临时 self.db：显式授权既有写路径，不放宽生产闸。
        auth_patch = patch.dict(os.environ, {"SIH_LEDGER_WRITE_AUTHORIZED": "1"})
        auth_patch.start()
        self.addCleanup(auth_patch.stop)
        self.tmp = Path(tempfile.mkdtemp(prefix="ledgerdb-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.db = self.tmp / "ledger.sqlite"

    def policy_text(self, *, with_db: bool = True, with_streams: bool = True,
                    legacy_path: str | None = None, default_path: str | None = None) -> str:
        db_block = ""
        if with_db:
            dp = default_path if default_path is not None else str(self.db)
            db_block = (
                "[db]\n"
                'path_env = "SIH_LEDGER_DB"\n'
                f'default_path = "{dp}"\n'
                'journal_mode = "wal"\n'
                "busy_timeout_ms = 5000\n\n"
            )
        chain_block = (
            "[chain]\n"
            'genesis = "GENESIS-LEDGER"\n'
            'algorithm = "sha256"\n\n'
        )
        streams_block = ""
        if with_streams:
            lp = legacy_path if legacy_path is not None else str(LEGACY_GATE)
            streams_block = (
                "[streams.gate]\n"
                f'legacy_path = "{lp}"\n'
                'kind_key = ""\n'
                'default_kind = "gate_run"\n'
                'entity_key = "commit"\n'
            )
        return db_block + chain_block + streams_block

    def write_policy(self, text: str | None = None, **kw) -> Path:
        p = self.tmp / "ledger-policy.toml"
        p.write_text(text if text is not None else self.policy_text(**kw), encoding="utf-8")
        return p

    def open_db(self, policy_path: Path | None = None):
        policy = load_policy(policy_path) if policy_path is not None else load_policy()
        conn = connect(self.db, policy)
        self.addCleanup(conn.close)
        init_db(conn)
        return conn, policy


class PolicyFailClosedTest(LedgerBase):
    """型一：政策件缺段／缺键／路径坏 → 拒载（fail-closed，不返回半份政策）。"""

    def test_01_valid_policy_loads(self):
        p = self.write_policy()
        doc = load_policy(p)
        self.assertEqual(doc["chain"]["genesis"], "GENESIS-LEDGER")
        self.assertEqual(doc["db"]["journal_mode"], "wal")
        self.assertIn("gate", doc["streams"])

    def test_02_missing_db_section_refused(self):
        p = self.write_policy(self.policy_text(with_db=False))
        with self.assertRaises(LedgerError) as cm:
            load_policy(p)
        self.assertIn("[db]", str(cm.exception))

    def test_03_missing_streams_section_refused(self):
        p = self.write_policy(self.policy_text(with_streams=False))
        with self.assertRaises(LedgerError) as cm:
            load_policy(p)
        self.assertIn("[streams]", str(cm.exception))

    def test_04_missing_key_refused(self):
        text = self.policy_text().replace('busy_timeout_ms = 5000\n', "")
        p = self.write_policy(text)
        with self.assertRaises(LedgerError) as cm:
            load_policy(p)
        self.assertIn("busy_timeout_ms", str(cm.exception))

    def test_05_bad_path_refused(self):
        p = self.write_policy(self.policy_text(legacy_path=str(self.tmp / "nope.ndjson")))
        with self.assertRaises(LedgerError) as cm:
            load_policy(p)
        self.assertIn("legacy_path", str(cm.exception))

    def test_06_unresolvable_default_path_refused(self):
        p = self.write_policy(self.policy_text(default_path="~nosuchuser999/ledger.sqlite"))
        with self.assertRaises(LedgerError) as cm:
            load_policy(p)
        self.assertIn("default_path", str(cm.exception))

    def test_07_bad_algorithm_refused(self):
        text = self.policy_text().replace('algorithm = "sha256"', 'algorithm = "md5"')
        p = self.write_policy(text)
        with self.assertRaises(LedgerError) as cm:
            load_policy(p)
        self.assertIn("algorithm", str(cm.exception))


class ConcurrentAppendTest(LedgerBase):
    """型二：两进程并发追加（各 100 条同流）→ 200 行、seq 连续、链全过、零丢失。

    走 subprocess 两个真子进程（受阻协议替代路径：沙箱下 multiprocessing fork 受限）。
    """

    def test_10_two_processes_append_200_rows_chain_green(self):
        conn, policy = self.open_db()
        env = dict(os.environ)
        env["PYTHONPATH"] = PY_DIR + os.pathsep + env.get("PYTHONPATH", "")
        procs = []
        for tag in ("A", "B"):
            procs.append(subprocess.Popen(
                [sys.executable, "-c", APPEND_SCRIPT, PY_DIR, str(self.db), "gate", tag,
                 "100", "2026-12-02T00:00:00Z"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, text=True))
        outs = []
        for pr in procs:
            so, se = pr.communicate(timeout=180)
            self.assertEqual(pr.returncode, 0, f"子进程红：{se}")
            outs.append((so, se))
        rows = list(iter_events(conn, "gate"))
        self.assertEqual(len(rows), 200)
        seqs = [r["seq"] for r in rows]
        self.assertEqual(seqs, list(range(seqs[0], seqs[0] + 200)))
        self.assertEqual(len(set(seqs)), 200)
        self.assertEqual(verify_chain(conn, "gate", policy), [])
        for tag in ("A", "B"):
            got = [r for r in rows if r["payload"]["tag"] == tag]
            self.assertEqual(len(got), 100, f"{tag} 丢行")
            self.assertEqual(sorted(r["payload"]["i"] for r in got), list(range(100)))
        keys = [r["dedup_key"] for r in rows]
        self.assertEqual(len(set(keys)), 200)

    def test_11_multiprocessing_two_processes_append_200_rows_chain_green(self):
        """同型二的 multiprocessing 面（spawn 上下文；批次书原口径的机制）。"""
        import multiprocessing as mp
        ctx = mp.get_context("spawn")
        procs = [ctx.Process(target=_mp_worker,
                             args=(str(self.db), "gate", tag, 100, "2026-12-02T00:00:00Z"))
                 for tag in ("A", "B")]
        for pr in procs:
            pr.start()
        for pr in procs:
            pr.join(timeout=180)
            self.assertEqual(pr.exitcode, 0, f"子进程红（exit={pr.exitcode}）")
        conn, policy = self.open_db()
        rows = list(iter_events(conn, "gate"))
        self.assertEqual(len(rows), 200)
        seqs = [r["seq"] for r in rows]
        self.assertEqual(seqs, list(range(seqs[0], seqs[0] + 200)))
        self.assertEqual(verify_chain(conn, "gate", policy), [])
        for tag in ("A", "B"):
            self.assertEqual(sum(1 for r in rows if r["payload"]["tag"] == tag), 100)


class AppendOnlyTriggerTest(LedgerBase):
    """型三：只追加触发器负例——UPDATE／DELETE 被拒（闸可杀）。"""

    def setUp(self):
        super().setUp()
        self.conn, self.policy = self.open_db()
        append_event(self.conn, "gate", "gate_run", "c1", {"a": 1}, policy=self.policy)
        append_event(self.conn, "gate", "gate_run", "c2", {"a": 2}, policy=self.policy)
        append_event(self.conn, "gate", "gate_run", "c3", {"a": 3}, policy=self.policy)

    def test_20_update_refused(self):
        with self.assertRaises(sqlite3.DatabaseError) as cm:
            self.conn.execute("UPDATE events SET payload='{\"tampered\":1}' WHERE seq=1")
        self.assertIn("只追加", str(cm.exception))
        self.assertEqual(count_events(self.conn, "gate"), 3)

    def test_21_delete_refused(self):
        with self.assertRaises(sqlite3.DatabaseError) as cm:
            self.conn.execute("DELETE FROM events WHERE seq=2")
        self.assertIn("只追加", str(cm.exception))
        self.assertEqual(count_events(self.conn, "gate"), 3)


class IdempotencyTest(LedgerBase):
    """型四：幂等——同 dedup_key 第二次 append 返回已有行、行数不变；不同 dedup_key 各成行。"""

    def test_30_same_dedup_key_returns_existing_row(self):
        conn, policy = self.open_db()
        r1 = append_event(conn, "gate", "gate_run", "c1", {"a": 1}, dedup_key="k1", policy=policy)
        r2 = append_event(conn, "gate", "gate_run", "c1", {"a": 1}, dedup_key="k1", policy=policy)
        self.assertEqual(r1["seq"], r2["seq"])
        self.assertEqual(r1["hash"], r2["hash"])
        self.assertEqual(count_events(conn, "gate"), 1)

    def test_31_distinct_dedup_keys_make_distinct_rows(self):
        conn, policy = self.open_db()
        r1 = append_event(conn, "gate", "gate_run", "c1", {"a": 1}, dedup_key="k1", policy=policy)
        r2 = append_event(conn, "gate", "gate_run", "c1", {"a": 1}, dedup_key="k2", policy=policy)
        self.assertNotEqual(r1["seq"], r2["seq"])
        self.assertEqual(count_events(conn, "gate"), 2)
        self.assertEqual(verify_chain(conn, "gate", policy), [])

    def test_32_null_dedup_key_allows_many_rows_same_commit(self):
        conn, policy = self.open_db()
        for i in range(3):
            append_event(conn, "gate", "gate_run", "samecommit", {"i": i}, policy=policy)
        self.assertEqual(count_events(conn, "gate"), 3)
        self.assertEqual(verify_chain(conn, "gate", policy), [])


class ChainNegativeTest(LedgerBase):
    """型五：链负例——篡改一行 payload → 必红；删行 → 链断。

    触发器挡着改删，所以篡改面走「先落触发器再改」的旁路（模拟有人绕过只追加约束下手）：
    拷贝一份库、拆触发器、改一行，然后 verify_chain 必须抓到。
    """

    def setUp(self):
        super().setUp()
        self.conn, self.policy = self.open_db()
        for i in range(5):
            append_event(self.conn, "gate", "gate_run", f"c{i}", {"i": i},
                         ts=f"2026-12-02T00:00:0{i}Z", policy=self.policy)
        self.assertEqual(verify_chain(self.conn, "gate", self.policy), [])

    def _copy_db(self, name: str) -> Path:
        """一致拷贝（WAL 模式下裸拷贝主文件会丢 WAL 里的行——用 SQLite backup API）。"""
        dst = self.tmp / name
        src = sqlite3.connect(str(self.db))
        out = sqlite3.connect(str(dst))
        src.backup(out)
        out.close()
        src.close()
        return dst

    def test_40_tampered_payload_makes_chain_red(self):
        dst = self._copy_db("tampered.sqlite")
        raw = sqlite3.connect(str(dst))
        raw.execute("DROP TRIGGER IF EXISTS trg_events_block_update")
        raw.execute("UPDATE events SET payload='{\"i\":999}' WHERE seq=3")
        raw.commit()
        raw.close()
        conn2 = connect(dst, self.policy)
        self.addCleanup(conn2.close)
        problems = verify_chain(conn2, "gate", self.policy)
        self.assertTrue(problems)
        self.assertTrue(any("hash 对不上" in p for p in problems), problems)

    def test_41_deleted_row_breaks_chain(self):
        dst = self._copy_db("deleted.sqlite")
        raw = sqlite3.connect(str(dst))
        raw.execute("DROP TRIGGER IF EXISTS trg_events_block_delete")
        raw.execute("DELETE FROM events WHERE seq=3")
        raw.commit()
        raw.close()
        conn2 = connect(dst, self.policy)
        self.addCleanup(conn2.close)
        problems = verify_chain(conn2, "gate", self.policy)
        self.assertTrue(problems)
        self.assertTrue(any("链断" in p for p in problems), problems)

    def test_42_clean_copy_stays_green(self):
        dst = self._copy_db("clean.sqlite")
        conn2 = connect(dst, self.policy)
        self.addCleanup(conn2.close)
        self.assertEqual(verify_chain(conn2, "gate", self.policy), [])


class LegacyImportTest(LedgerBase):
    """型六：旧账导入对表——全量导入 gate-ledger.ndjson，逐条 payload 相等、条数相等、链绿。"""

    def test_50_full_import_payload_equals_source_objects(self):
        conn, policy = self.open_db()
        out = import_legacy(conn, "gate", LEGACY_GATE, policy)
        src = [json.loads(l) for l in LEGACY_GATE.read_text(encoding="utf-8").splitlines()
               if l.strip()]
        rows = list(iter_events(conn, "gate"))
        self.assertEqual(out["lines"], len(src))
        self.assertEqual(len(rows), len(src))
        for got, want in zip(rows, src):
            self.assertEqual(got["payload"], want)
        self.assertEqual(verify_chain(conn, "gate", policy), [])

    def test_51_import_records_legacy_line_and_origin(self):
        conn, policy = self.open_db()
        import_legacy(conn, "gate", LEGACY_GATE, policy)
        rows = list(iter_events(conn, "gate"))
        self.assertEqual([r["legacy_line"] for r in rows],
                         list(range(1, len(rows) + 1)))
        self.assertTrue(all(r["origin"] == "legacy" for r in rows))

    def test_52_reimport_is_idempotent(self):
        conn, policy = self.open_db()
        first = import_legacy(conn, "gate", LEGACY_GATE, policy)
        second = import_legacy(conn, "gate", LEGACY_GATE, policy)
        self.assertEqual(first["total"], second["total"])
        self.assertEqual(count_events(conn, "gate"), first["total"])

    def test_53_bad_legacy_line_refuses_whole_import(self):
        conn, policy = self.open_db()
        bad = self.tmp / "bad.ndjson"
        bad.write_text('{"a": 1}\nnot-json\n{"b": 2}\n', encoding="utf-8")
        with self.assertRaises(LedgerError) as cm:
            import_legacy(conn, "gate", bad, policy)
        self.assertIn("拒载", str(cm.exception))
        self.assertEqual(count_events(conn, "gate"), 0)


class ReplayDeterminismTest(LedgerBase):
    """型七：重放确定性——同库同查询两次，序列化结果逐字节同。"""

    def test_60_two_reads_byte_identical(self):
        conn, policy = self.open_db()
        for i in range(8):
            append_event(conn, "gate", "gate_run", f"c{i}", {"i": i, "z": ["b", "a"]},
                         ts=f"2026-12-02T00:00:0{i}Z", policy=policy)
        first = canonical_json(list(iter_events(conn, "gate"))).encode("utf-8")
        second = canonical_json(list(iter_events(conn, "gate"))).encode("utf-8")
        self.assertEqual(first, second)

    def test_61_replay_after_reconnect_byte_identical(self):
        conn, policy = self.open_db()
        for i in range(5):
            append_event(conn, "gate", "gate_run", f"c{i}", {"i": i}, policy=policy)
        snap = canonical_json(list(iter_events(conn, "gate")))
        conn.close()
        conn2 = connect(self.db, policy)
        self.addCleanup(conn2.close)
        self.assertEqual(snap, canonical_json(list(iter_events(conn2, "gate"))))

    def test_62_canonical_form_matches_law_spec(self):
        """规范形＝法源定的字节形（core/law/ledger-policy.toml：canonical_json ＝
        UTF-8、键序升序、无空格分隔符、非 ASCII 不转义）——本件（台账底座）与
        活页账（runtime/tests/test_page_ledger_page.py）各自按同一条法自证，
        两边不互 import（规范形是法源契约，不是两台之间的私约）。
        """
        sample = {"b": 1, "a": [2, 3], "中": "文"}
        self.assertEqual(canonical_json(sample), '{"a":[2,3],"b":1,"中":"文"}')
        self.assertIn("中", canonical_json(sample))
        self.assertNotIn("\\u4e2d", canonical_json(sample))


if __name__ == "__main__":
    unittest.main()

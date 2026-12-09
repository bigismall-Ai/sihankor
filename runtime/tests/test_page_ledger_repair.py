#!/usr/bin/env python3
"""双写补偿面考题（test_page_ledger_repair）——F5 第 4 条：库行已落、页没落/没收口。

四型：
  一、empty 批（库行在、页零张）⇒ repair 补页＋清单＋检查点 ⇒ settled；
  二、open 批（有页无清单）⇒ repair 只收口（不重复补页）；
  三、settled 批重跑 ⇒ 零动作（幂等，页数与清单数不变）；
  四、grown 批（收口后又长页）⇒ **拒**（不造第二份清单），并点名存量清单。
另附：批号算不出来的存货行只计数跳过（不静默、不猜批号）。

全部用临时目录；不写 ~/.sih、不碰生产库。
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


import ledgerdb  # noqa: E402
import enforcement_registry as er  # noqa: E402
from page_ledger import repair, writer  # noqa: E402
from page_ledger.fence import AUTH_ENV  # noqa: E402
from page_ledger.errors import PageLedgerError  # noqa: E402
from page_ledger.init import init_root  # noqa: E402
from page_ledger.policy import load_policy  # noqa: E402
from page_ledger.store import PageStore  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))

POLICY = load_policy()


def seed_genesis(root: Path) -> dict:
    ar = "ar:" + "a" * 64
    return writer.emit(
        root=root, kind="genesis", entity_key=ar,
        semantic_key={"archive_root": ar},
        decision={"archive_root": ar, "archive_page_count": 0},
        payload={"archive_root": ar, "archive_page_count": 0,
                 "ledger_version": "page-v1", "created_at": "2026-12-03T00:00:00Z"},
        parents=[], by="moc", via="repair-test", batch_id="batch:control",
        ts="2026-12-03T00:00:00Z", policy=POLICY)


def append_db_row(db: Path, gates: dict) -> dict:
    """往临时库落一行 gate（模拟「库行已落」）。"""
    pol = ledgerdb.load_policy()
    conn = ledgerdb.connect(db, pol)
    try:
        ledgerdb.init_db(conn)
        row = {"ts": "2026-12-03T00:00:10Z", "commit": "a" * 40, "dirty": False,
               "gates": dict(gates), "gates_sha": "b9fb7896deadbeef"}
        ledgerdb.append_event(conn, "gate", "gate_run", row["commit"], row,
                              ts=row["ts"], origin="live")
    finally:
        conn.close()
    return row


class RepairBatch(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="repair-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        # 2d B-02：写盘须显式 execute=True 且过授权围栏（页根非空即命中）。
        # 临时页根演练在配对上是「副本↔副本」照旧放行；围栏只需一枚授权旗。
        env = mock.patch.dict(os.environ, {AUTH_ENV: "1"})
        env.start()
        self.addCleanup(env.stop)
        self.root = self.tmp / "pageroot"
        init_root(self.root)
        seed_genesis(self.root)
        self.db = self.tmp / "ledger.sqlite"

    def pages(self) -> list[dict]:
        return list(PageStore(self.root, policy=POLICY).iter_pages())

    def manifests(self, batch: str) -> list[dict]:
        return [p for p in self.pages()
                if p.get("kind") == "batch_manifest" and p.get("batch_id") == batch]

    def test_10_empty_batch_emits_page_and_closes(self) -> None:
        row = append_db_row(self.db, {"probe": "ok"})
        batch = er.gate_batch_key(row)
        self.assertEqual(writer.batch_settlement_state(
            root=self.root, batch_id=batch, policy=POLICY), "empty")
        result = repair.repair_batch(root=self.root, db_path=self.db,
                                     batch_id=batch, stream="gate", policy=POLICY, execute=True)
        self.assertEqual(result["state_before"], "empty")
        self.assertEqual(result["state_after"], "settled")
        self.assertEqual(len(result["emitted"]), 1)
        self.assertIsNotNone(result["manifest"])
        self.assertEqual(len(self.manifests(batch)), 1)
        self.assertIsNotNone(result["checkpoint"], "checkpoint_every_batches=1 应贴封条")

    def test_11_open_batch_only_closes(self) -> None:
        row = append_db_row(self.db, {"probe": "ok"})
        batch = er.gate_batch_key(row)
        draft = er._gate_page_draft(row)
        writer.emit(root=self.root, **{**draft, "policy": POLICY})
        self.assertEqual(writer.batch_settlement_state(
            root=self.root, batch_id=batch, policy=POLICY), "open")
        before = len(self.pages())
        result = repair.repair_batch(root=self.root, db_path=self.db,
                                     batch_id=batch, stream="gate", policy=POLICY, execute=True)
        self.assertEqual(result["state_before"], "open")
        self.assertEqual(result["emitted"], [], "页已在账，不重复补")
        self.assertEqual(len(self.pages()), before + 2,
                         "只新增清单＋检查点两页")
        self.assertEqual(result["state_after"], "settled")

    def test_12_settled_rerun_is_noop(self) -> None:
        row = append_db_row(self.db, {"probe": "ok"})
        batch = er.gate_batch_key(row)
        first = repair.repair_batch(root=self.root, db_path=self.db,
                                    batch_id=batch, stream="gate", policy=POLICY, execute=True)
        pages_after_first = len(self.pages())
        again = repair.repair_batch(root=self.root, db_path=self.db,
                                    batch_id=batch, stream="gate", policy=POLICY, execute=True)
        self.assertEqual(again["action"], "none")
        self.assertEqual(again["state_before"], "settled")
        self.assertEqual(len(self.pages()), pages_after_first, "重跑零写")
        self.assertEqual(len(self.manifests(batch)), 1)

    def test_13_grown_batch_refused(self) -> None:
        row = append_db_row(self.db, {"probe": "ok"})
        batch = er.gate_batch_key(row)
        repair.repair_batch(root=self.root, db_path=self.db,
                            batch_id=batch, stream="gate", policy=POLICY, execute=True)
        # 收口后硬塞一张同批页（人为误用／存量撞批）：直接给 batch_id 塞，
        # 不走 _gate_page_draft（后者按行指纹算批，天然不会撞）。
        writer.emit(
            root=self.root, kind="gate_run", entity_key="c" * 40,
            semantic_key={"commit": "c" * 40, "gates_sha": "b9fb7896deadbeef"},
            decision={"dirty": False, "gates": {"probe": "second"}},
            payload={"commit": "c" * 40, "dirty": False,
                     "gates": {"probe": "second"},
                     "gates_sha": "b9fb7896deadbeef"},
            refs=[f"commit:{'c' * 40}", "gates_sha:b9fb7896deadbeef"],
            by="gate", via="repair-test", batch_id=batch,
            ts="2026-12-03T00:00:11Z", policy=POLICY)
        self.assertEqual(writer.batch_settlement_state(
            root=self.root, batch_id=batch, policy=POLICY), "grown")
        with self.assertRaises(PageLedgerError) as caught:
            repair.repair_batch(root=self.root, db_path=self.db,
                                batch_id=batch, stream="gate", policy=POLICY, execute=True)
        self.assertIn("第二份清单", str(caught.exception))
        self.assertEqual(len(self.manifests(batch)), 1, "拒补后清单仍恰一份")

    def test_14_unknown_batch_refused(self) -> None:
        append_db_row(self.db, {"probe": "ok"})
        with self.assertRaises(PageLedgerError) as caught:
            repair.repair_batch(root=self.root, db_path=self.db,
                                batch_id="batch:gate:2026-12-03T00:00:99Z-x-00000000",
                                stream="gate", policy=POLICY, execute=True)
        self.assertIn("拒绝凭空补页", str(caught.exception))


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""B18 旧账读者迁移考题：冻结档案＋活动页必须经合并读投影到达消费者。

覆盖：
  1. 三流默认读面在 SIH_PAGE_LEDGER_READ=1 时返回「档案行＋活动页行」，
     且全程不调用 ledgerdb.iter_events；
  2. 租约取消的在跑会话判定同样走合并读投影，档案里的 dispatched 与活动页
     的 session_pid 都可判；
  3. 档案被篡改时失败关闭，不静默退回旧库。

夹具全部使用临时 SQLite／临时页根；不写 ~/.sih、不碰生产账本。
"""
from __future__ import annotations

import os
import unittest
from pathlib import Path
from unittest import mock

import enforcement_registry as er  # noqa: E402
import lease  # noqa: E402
import ledgerdb  # noqa: E402
import taskbook  # noqa: E402
from page_ledger import writer  # noqa: E402
from tests.test_page_ledger_adapters import (  # noqa: E402
    DEFAULT_LEDGER_LEASE,
    DEFAULT_LEDGER_RUNS,
)
from tests.test_page_ledger_readover import ReadoverBase  # noqa: E402


class B18MergedReadProjection(ReadoverBase):
    """造一条冻结前旧行，再造一条冻结后活动页，验证读者看见两段历史。"""

    def seed_archive_and_live(self, *, live_dispatched: bool = False) -> dict:
        self.flag_on()
        self.seed_genesis()
        # 旧行只进 SQLite；随后 freeze 把它们封进规范档案。
        self._mode_switch.write_only_off()   # 只关写面（旧口径：双写旗 unset，读面旗不动）
        old_lease = self.lease_draft("ls-b18-archive")
        old_run = self.run_draft("r-b18-archive")
        old_gate = er.append_ledger_row({"B18旧档": "ok"})
        lease.append_event(old_lease, DEFAULT_LEDGER_LEASE, self.lease_policy)
        taskbook.append_run_event(old_run, DEFAULT_LEDGER_RUNS, self.taskbook_policy)
        self.freeze_ledger()

        # 冻结后只落活动页，不再写旧库——读者必须同时看见档案与页。
        self.flag_on()
        page_policy = writer.load_policy()
        live_lease = self.lease_draft("ls-b18-archive", event="returned")
        live_run = self.run_draft("r-b18-archive", event="merged")
        live_gate = er._gate_page_draft({
            "ts": "2026-12-06T00:00:00Z",
            "commit": old_gate["commit"],
            "dirty": False,
            "gates": {"B18活动页": "ok"},
            "gates_sha": "b18-live-gates-sha",
        })
        for draft in (
            lease._lease_page_draft(live_lease),
            taskbook._taskbook_page_draft(live_run),
            live_gate,
        ):
            writer.emit(root=self.page_root, policy=page_policy, **draft)
        if live_dispatched:
            live = self.run_draft("r-b18-live")
            live["session_pid"] = os.getpid()
            writer.emit(root=self.page_root, policy=page_policy,
                        **taskbook._taskbook_page_draft(live))
        return {
            "old_lease": old_lease,
            "old_run": old_run,
            "old_gate": old_gate,
            "live_lease": live_lease,
            "live_run": live_run,
            "live_gate": live_gate,
        }

    def test_10_default_readers_merge_archive_and_live_without_old_db(self) -> None:
        seeded = self.seed_archive_and_live()
        with mock.patch.object(
                ledgerdb, "iter_events",
                side_effect=AssertionError("B18：读旗开时不得直读旧账 events")):
            lease_rows, lease_problems = lease._load_rows_default(
                DEFAULT_LEDGER_LEASE, self.lease_policy)
            run_rows, run_problems = taskbook._load_rows_default(
                DEFAULT_LEDGER_RUNS, self.taskbook_policy)
            gate_rows = er._load_rows_default(er.LEDGER)

        self.assertEqual(lease_problems, [])
        lease_rows = [row for row in lease_rows
                      if str(row.get("lease_id")) == "ls-b18-archive"]
        self.assertEqual(
            [(row["lease_id"], row["event"]) for row in lease_rows],
            [("ls-b18-archive", "sealed"), ("ls-b18-archive", "returned")])
        self.assertEqual(lease_rows[0]["worktree"], seeded["old_lease"]["worktree"])
        self.assertEqual(lease_rows[1]["sealed_at"], seeded["live_lease"]["sealed_at"])

        self.assertEqual(run_problems, [])
        run_rows = [row for row in run_rows
                    if str(row.get("run_id")) == "r-b18-archive"]
        self.assertEqual(
            [(row["run_id"], row["event"]) for row in run_rows],
            [("r-b18-archive", "dispatched"), ("r-b18-archive", "merged")])
        self.assertEqual(run_rows[0]["spec_path"], seeded["old_run"]["spec_path"])
        self.assertEqual(run_rows[1]["output_file"], seeded["live_run"]["output_file"])

        old_gate_rows = [row for row in gate_rows
                         if row.get("gates_sha") == seeded["old_gate"]["gates_sha"]]
        live_gate_rows = [row for row in gate_rows
                          if row.get("gates_sha") == "b18-live-gates-sha"]
        self.assertEqual(len(old_gate_rows), 1)
        self.assertEqual(old_gate_rows[0]["gates"], seeded["old_gate"]["gates"])
        self.assertEqual(len(live_gate_rows), 1)
        self.assertEqual(live_gate_rows[0]["gates"], {"B18活动页": "ok"})

    def test_11_cancel_reader_uses_archive_and_live_ops_without_old_db(self) -> None:
        self.seed_archive_and_live(live_dispatched=True)
        with mock.patch.object(
                ledgerdb, "iter_events",
                side_effect=AssertionError("B18：取消判定不得直读旧账 events")):
            archived = lease._runs_db_dispatched("r-b18-archive")
            live = lease._runs_db_dispatched("r-b18-live")

        self.assertEqual(len(archived), 1)
        self.assertEqual(archived[0]["event"], "dispatched")
        self.assertEqual(archived[0]["spec_path"], "/tmp/spec-adapt.md")
        self.assertEqual(len(live), 1)
        self.assertEqual(live[0]["session_pid"], os.getpid())

    def test_12_archive_only_streams_remain_readable_after_old_db_retire(self) -> None:
        self.flag_on()
        self.seed_genesis()
        self._mode_switch.write_only_off()   # 只关写面（旧口径：双写旗 unset，读面旗不动）
        old_lease = self.lease_draft("ls-b18-archive-only")
        old_run = self.run_draft("r-b18-archive-only")
        old_gate = er.append_ledger_row({"B18仅档案": "ok"})
        lease.append_event(old_lease, DEFAULT_LEDGER_LEASE, self.lease_policy)
        taskbook.append_run_event(old_run, DEFAULT_LEDGER_RUNS, self.taskbook_policy)
        self.freeze_ledger()
        Path(str(self.db) + ".retired").write_text(
            '{"retired": true}\n', encoding="utf-8"
        )

        with mock.patch.object(
                ledgerdb, "iter_events",
                side_effect=AssertionError("B18：退役后不得直读旧账 events")):
            lease_rows, lease_problems = lease._load_rows_default(
                DEFAULT_LEDGER_LEASE, self.lease_policy)
            run_rows, run_problems = taskbook._load_rows_default(
                DEFAULT_LEDGER_RUNS, self.taskbook_policy)
            gate_rows = er._load_rows_default(er.LEDGER)
            dispatched = lease._runs_db_dispatched("r-b18-archive-only")

        self.assertEqual(lease_problems, [])
        self.assertEqual(
            [(row["lease_id"], row["event"]) for row in lease_rows
             if row.get("lease_id") == "ls-b18-archive-only"],
            [("ls-b18-archive-only", "sealed")],
        )
        self.assertEqual(run_problems, [])
        self.assertEqual(
            [(row["run_id"], row["event"]) for row in run_rows
             if row.get("run_id") == "r-b18-archive-only"],
            [("r-b18-archive-only", "dispatched")],
        )
        self.assertEqual(len(dispatched), 1)
        self.assertEqual(dispatched[0]["spec_path"], old_run["spec_path"])
        self.assertEqual(
            [row for row in gate_rows if row.get("gates_sha") == old_gate["gates_sha"]],
            [old_gate],
        )

    def test_20_archive_tamper_fails_closed_for_every_reader(self) -> None:
        self.seed_archive_and_live(live_dispatched=True)
        archives = sorted((self.db.parent / "archive").glob("*.ndjson"))
        self.assertEqual(len(archives), 1)
        archives[0].write_bytes(archives[0].read_bytes() + b"tampered\n")

        with self.assertRaises(lease.LeaseError):
            lease._load_rows_default(DEFAULT_LEDGER_LEASE, self.lease_policy)
        with self.assertRaises(taskbook.PolicyError):
            taskbook._load_rows_default(DEFAULT_LEDGER_RUNS, self.taskbook_policy)
        with self.assertRaises(ledgerdb.LedgerError):
            er._load_rows_default(er.LEDGER)
        with self.assertRaises(lease.LeaseError):
            lease._runs_db_dispatched("r-b18-live")


if __name__ == "__main__":
    unittest.main()

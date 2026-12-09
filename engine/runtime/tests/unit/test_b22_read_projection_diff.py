#!/usr/bin/env python3
"""B22 旧读法 vs 合并读投影逐行对拍考题。

数据源＝B15 验收留下的 1442 行隔离副本（ADR-005 current-1442-accident）。
测试只以 SQLite ``mode=ro&immutable=1`` 打开源件，再备份到临时域；源件不写、不改。
临时副本先冻结成档案，再补冻结后的活动页，最后把 gate／lease／taskbook-runs
三流的旧库读法与 ``rows_if_available`` 合并读投影按行序、逐内容对拍。

跑法（须先持 teamb-test.lock，单进程串行）：::

    python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import hashlib
import os
import sqlite3
import unittest
from pathlib import Path
from unittest import mock

import enforcement_registry as er  # noqa: E402
import lease  # noqa: E402
import ledgerdb  # noqa: E402
import taskbook  # noqa: E402
from page_ledger import archive_read, read as page_read  # noqa: E402
from page_ledger.canon import canonical_json  # noqa: E402
from page_ledger.migrate import freeze as freeze_old_ledger  # noqa: E402
from page_ledger.migrate import migrate as migrate_old_ledger  # noqa: E402
from tests.test_page_ledger_adapters import (  # noqa: E402
    DEFAULT_LEDGER_LEASE,
    DEFAULT_LEDGER_RUNS,
)
from tests.test_page_ledger_readover import ReadoverBase  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))

WORKSPACE = REPO.parent
DEFAULT_B15_LEDGER = (
    WORKSPACE
    / "sihankor-wt-arch-prep"
    / "experiments"
    / "rigs"
    / "architecture-prep"
    / "adjudications"
    / "evidence"
    / "ADR-005"
    / "current-1442-accident"
    / "ledger.sqlite"
)
EXPECTED_B15_SHA256 = "e157ccb492bec4f361d81a2cbde797d1c1b10676e7a561c60975a262464948c9"
EXPECTED_B15_COUNTS = {"gate": 917, "lease": 321, "taskbook-runs": 204}
STREAMS = ("gate", "lease", "taskbook-runs")

# 独立写出的期望行形：页面公开面＋ts＋本机 ops。故意不导入生产 OPS_FIELDS，
# 以免读投影实现与期望值共用同一处字段遗漏而互相掩盖。
EXPECTED_ROW_FIELDS = {
    "gate": ("commit", "dirty", "gates", "gates_sha", "ts"),
    "lease": (
        "lease_id", "event", "branch", "base_commit", "holder", "run_id", "ts",
        "worktree", "sealed_at",
    ),
    "taskbook-runs": (
        "run_id", "event", "branch", "spec_sha256", "backend", "seat", "ts",
        "spec_path", "worktree", "output_file", "session_pid",
        "model", "model_snapshot",
    ),
}


class B22ReadProjectionDiff(ReadoverBase):
    """1442 行真档副本＋冻结档案＋冻结后活动页的机械对拍。"""

    def setUp(self) -> None:
        super().setUp()
        configured = os.environ.get("SIH_B22_B15_LEDGER")
        self.source_db = Path(configured).expanduser().resolve() if configured \
            else DEFAULT_B15_LEDGER
        self.source_sha256 = hashlib.sha256(self.source_db.read_bytes()).hexdigest()
        self._copy_b15_snapshot_read_only()

    def _copy_b15_snapshot_read_only(self) -> None:
        """源件 immutable 只读开库，SQLite backup 到临时域；绝不 cp 后写回源件。"""
        source = sqlite3.connect(
            self.source_db.as_uri() + "?mode=ro&immutable=1", uri=True)
        target = sqlite3.connect(str(self.db))
        try:
            source.backup(target)
            # 源库为 WAL 形态；备份后把临时副本收成单文件 DELETE 形态，避免
            # mode=ro 首次开库时撞上尚未收口的 -wal/-shm 瞬态。
            target.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            target.execute("PRAGMA journal_mode=DELETE")
            target.commit()
        finally:
            target.close()
            source.close()

    @staticmethod
    def _counts(db_path: Path) -> dict[str, int]:
        conn = sqlite3.connect(db_path.as_uri() + "?mode=ro&immutable=1", uri=True)
        try:
            rows = conn.execute(
                "SELECT stream, COUNT(*) FROM events GROUP BY stream ORDER BY stream"
            ).fetchall()
        finally:
            conn.close()
        return {str(stream): int(count) for stream, count in rows}

    def _old_rows(self, stream: str) -> list[dict]:
        """旧读法：读旗关闭，直接走既有 SQLite 读者。"""
        self.read_flag_off()
        if stream == "gate":
            return er.load_ledger(er.LEDGER)
        if stream == "lease":
            rows, problems = lease.load_ledger(DEFAULT_LEDGER_LEASE, self.lease_policy)
        else:
            rows, problems = taskbook.load_runs(DEFAULT_LEDGER_RUNS, self.taskbook_policy)
        self.assertEqual(problems, [], f"{stream} 旧读法自身校验必须绿")
        return rows

    def _merged_rows(self, stream: str) -> list[dict]:
        """新读法：读旗开启；任何直读旧库 events 的行为都立即红。"""
        self.read_flag_on()
        with mock.patch.object(
                ledgerdb, "iter_events",
                side_effect=AssertionError("B22：合并读投影不得直读旧库 events")):
            if stream == "gate":
                return er._load_rows_default(er.LEDGER)
            if stream == "lease":
                rows, problems = lease._load_rows_default(
                    DEFAULT_LEDGER_LEASE, self.lease_policy)
            else:
                rows, problems = taskbook._load_rows_default(
                    DEFAULT_LEDGER_RUNS, self.taskbook_policy)
        self.assertEqual(problems, [], f"{stream} 合并读投影问题单必须为空")
        return rows

    @staticmethod
    def _project_old_rows(stream: str, rows: list[dict]) -> list[dict]:
        """把旧 payload 折到公开面＋ts＋ops；原文字段按 v2 口径不入读投影。"""
        fields = EXPECTED_ROW_FIELDS[stream]
        return [{key: row[key] for key in fields if key in row} for row in rows]

    def _assert_stream_equal(self, stream: str) -> list[dict]:
        expected = self._project_old_rows(stream, self._old_rows(stream))
        actual = self._merged_rows(stream)
        self.assertEqual(
            len(expected), len(actual),
            f"{stream} 行数不符：旧读法 {len(expected)} / 合并投影 {len(actual)}")
        for lineno, (want, got) in enumerate(zip(expected, actual), start=1):
            self.assertEqual(
                canonical_json(want), canonical_json(got),
                f"{stream} 第 {lineno} 行内容或顺序不符")
        return actual

    def _freeze_snapshot(self) -> dict:
        """先把 1442 行封进档案，再留出冻结后的活动面。"""
        self.setenv("SIH_PAGE_LEDGER", None)
        self.setenv("SIH_LEDGER_HOME", str(self.page_root))
        archive_dir = self.db.parent / "archive"
        with mock.patch.dict(os.environ, {"SIH_LEDGER_CUTOVER_AUTHORIZED": "1"}):
            migrate_old_ledger(
                db_path=self.db,
                root=self.page_root,
                archive_path=archive_dir / "genesis.ndjson",
                ts="2026-12-06T00:00:00Z",
            )
            return freeze_old_ledger(
                db_path=self.db,
                root=self.page_root,
                archive_path=archive_dir / "frozen.ndjson",
                by="moc",
                ts="2026-12-06T00:00:01Z",
            )

    def _append_live_rows(self) -> None:
        """冻结后只走正式双写入口：gate 1 行、lease 2 行、run 2 行。"""
        self.flag_on()
        er.append_ledger_row({"B22活动页": "ok"})
        lease.append_event(
            self.lease_draft("ls-b22-live"), DEFAULT_LEDGER_LEASE, self.lease_policy)
        lease.append_event(
            self.lease_draft("ls-b22-live", event="returned"),
            DEFAULT_LEDGER_LEASE, self.lease_policy)
        taskbook.append_run_event(
            self.run_draft("r-b22-live"), DEFAULT_LEDGER_RUNS, self.taskbook_policy)
        taskbook.append_run_event(
            self.run_draft("r-b22-live", event="merged"),
            DEFAULT_LEDGER_RUNS, self.taskbook_policy)
        taskbook._page_ledger_close_run("r-b22-live", policy=self.taskbook_policy)

    def test_01_b15_snapshot_is_1442_rows_and_source_stays_read_only(self) -> None:
        self.assertEqual(self.source_sha256, EXPECTED_B15_SHA256)
        self.assertEqual(self._counts(self.source_db), EXPECTED_B15_COUNTS)
        self.assertEqual(self._counts(self.db), EXPECTED_B15_COUNTS)
        self.assertEqual(sum(self._counts(self.db).values()), 1442)
        self.assertEqual(
            hashlib.sha256(self.source_db.read_bytes()).hexdigest(),
            EXPECTED_B15_SHA256,
            "B15 源件被测试改写")

    def test_10_gate_old_and_merged_projection_match_line_by_line(self) -> None:
        frozen = self._freeze_snapshot()
        self.assertEqual(frozen["archive_page_count"], 1442)
        self.assertEqual(len(self._assert_stream_equal("gate")), EXPECTED_B15_COUNTS["gate"])

    def test_11_lease_old_and_merged_projection_match_line_by_line(self) -> None:
        self._freeze_snapshot()
        self.assertEqual(
            len(self._assert_stream_equal("lease")), EXPECTED_B15_COUNTS["lease"])

    def test_12_taskbook_runs_old_and_merged_projection_match_line_by_line(self) -> None:
        self._freeze_snapshot()
        self.assertEqual(
            len(self._assert_stream_equal("taskbook-runs")),
            EXPECTED_B15_COUNTS["taskbook-runs"])

    def test_20_archive_plus_live_pages_preserve_order_content_and_repeatability(self) -> None:
        self._freeze_snapshot()
        self._append_live_rows()
        expected_live_counts = {"gate": 1, "lease": 2, "taskbook-runs": 2}
        first = {stream: self._assert_stream_equal(stream) for stream in STREAMS}

        for stream in STREAMS:
            archived = archive_read.archive_rows_for_stream(self.page_root, stream)
            live = page_read.read_rows_for_stream(self.page_root, stream)
            self.assertEqual(len(archived), EXPECTED_B15_COUNTS[stream])
            self.assertEqual(len(live), expected_live_counts[stream])
            self.assertEqual(
                [canonical_json(row) for row in first[stream]],
                [canonical_json(row) for row in archived + live],
                f"{stream} 合并结果必须＝冻结档案行＋冻结后页行")

        second = {stream: self._merged_rows(stream) for stream in STREAMS}
        for stream in STREAMS:
            self.assertEqual(
                [canonical_json(row) for row in first[stream]],
                [canonical_json(row) for row in second[stream]],
                f"{stream} 合并读投影重复运行必须逐行同形同序")


if __name__ == "__main__":
    unittest.main()

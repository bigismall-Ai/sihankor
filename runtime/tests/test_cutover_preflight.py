#!/usr/bin/env python3
"""B28 切换前只读预检考题。

正例使用 B15 的 1442 行隔离副本与临时页根；负例分别打旧库哈希、三流行数、
页字节、档案锚与空页根。所有被检旧库／页根在预检前后做文件树指纹对表，
确保预检本身零写入。

跑法（须先持 teamb-test.lock，单进程串行）::

    env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=.:../py python3 -B -m unittest \
      tests.test_cutover_preflight
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
TEST_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(REPO / "tools"))
if str(TEST_DIR) not in sys.path:
    sys.path.insert(0, str(TEST_DIR))

from _shared_lock import shared_test_lock  # noqa: E402

import cutover_preflight as preflight  # noqa: E402
import enforcement_registry as er  # noqa: E402
import lease  # noqa: E402
import taskbook  # noqa: E402
from page_ledger import writer  # noqa: E402
from page_ledger.migrate import freeze as freeze_old_ledger  # noqa: E402
from page_ledger.migrate import migrate as migrate_old_ledger  # noqa: E402

DEFAULT_B15_LEDGER = (
    REPO.parent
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
STREAMS = ("gate", "lease", "taskbook-runs")
TS = "2026-12-06T00:00:00Z"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _tree_fingerprint(root: Path) -> tuple[tuple[str, ...], dict[str, tuple[int, int, str]]]:
    directories = tuple(
        sorted(str(path.relative_to(root)) for path in root.rglob("*") if path.is_dir())
    )
    files = {
        str(path.relative_to(root)): (
            path.stat().st_size,
            path.stat().st_mtime_ns,
            _sha256(path),
        )
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }
    return directories, files


class CutoverPreflightTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._lock_ctx = shared_test_lock()
        cls._lock_ctx.__enter__()

    @classmethod
    def tearDownClass(cls) -> None:
        cls._lock_ctx.__exit__(None, None, None)

    def setUp(self) -> None:
        self.tmp_ctx = tempfile.TemporaryDirectory(prefix="b28-cutover-")
        self.addCleanup(self.tmp_ctx.cleanup)
        # macOS 的 /var 是符号链接；迁移输入护栏要求父链全为真实目录。
        self.tmp = Path(self.tmp_ctx.name).resolve()
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.db = self.tmp / "ledger.sqlite"
        self.page_root = self.tmp / "pageroot"
        self.archive_dir = self.tmp / "archive"

        env_patch = mock.patch.dict(
            os.environ,
            {
                "HOME": str(self.home),
                "TMPDIR": str(self.tmp),
                "SIH_LEDGER_DB": str(self.db),
                "SIH_LEDGER_HOME": str(self.page_root),
                "SIH_PAGE_LEDGER_READ": "1",
                "SIH_DRAWER_ROOT": str(self.tmp / "drawer"),
            },
            clear=False,
        )
        env_patch.start()
        self.addCleanup(env_patch.stop)
        os.environ.pop("SIH_PAGE_LEDGER", None)
        self.addCleanup(self._close_writer_indexes)
        self._copy_b15_snapshot()

    def _close_writer_indexes(self) -> None:
        cache = writer._index_cache()
        for _identity, index in list(cache.values()):
            index.close()
        cache.clear()

    def _copy_b15_snapshot(self) -> None:
        configured = os.environ.get("SIH_B28_B15_LEDGER")
        self.source_db = (
            Path(configured).expanduser().resolve()
            if configured
            else DEFAULT_B15_LEDGER
        )
        self.assertEqual(
            _sha256(self.source_db),
            preflight.EXPECTED_B15_SHA256,
            "B15 源件指纹不符，禁止拿别档代替",
        )
        # B15 主文件头是 WAL 形态；把空 WAL／SHM 旁挂件一起隔离，mode=ro 才能开库。
        for suffix in ("", "-wal", "-shm"):
            shutil.copyfile(Path(str(self.source_db) + suffix), Path(str(self.db) + suffix))
        self.assertEqual(_sha256(self.db), preflight.EXPECTED_B15_SHA256)

    def _freeze(self, *, expected_hash: str = preflight.EXPECTED_B15_SHA256) -> None:
        migrate_old_ledger(
            db_path=self.db,
            root=self.page_root,
            archive_path=self.archive_dir / "genesis.ndjson",
            ts=TS,
        )
        with mock.patch.dict(os.environ, {"SIH_LEDGER_CUTOVER_AUTHORIZED": "1"}):
            freeze_old_ledger(
                db_path=self.db,
                root=self.page_root,
                archive_path=self.archive_dir / "frozen.ndjson",
                by="moc",
                ts="2026-12-06T00:00:01Z",
            )
        self.assertEqual(_sha256(self.db), expected_hash)

    def _emit_live_pages(self) -> None:
        policy = writer.load_policy()
        drafts = [
            er._gate_page_draft({
                "ts": "2026-12-06T00:00:02Z",
                "commit": "a" * 40,
                "dirty": False,
                "gates": {"B28活动页": "ok"},
                "gates_sha": "b28-live-gate-sha",
            }),
            lease._lease_page_draft({
                "lease_id": "ls-b28-live",
                "event": "sealed",
                "ts": "2026-12-06T00:00:02Z",
                "branch": "law/b28",
                "base_commit": "b" * 40,
                "holder": "moc",
                "run_id": "r-b28-live",
                "worktree": str(self.tmp / "worktree"),
                "sealed_at": "2026-12-06T00:00:02Z",
            }),
            taskbook._taskbook_page_draft({
                "run_id": "r-b28-live",
                "event": "dispatched",
                "ts": "2026-12-06T00:00:02Z",
                "branch": "law/b28",
                "spec_sha256": "c" * 64,
                "backend": "local",
                "seat": "G",
                "spec_path": str(self.tmp / "spec.md"),
                "worktree": str(self.tmp / "worktree"),
                "output_file": str(self.tmp / "out.md"),
                "session_pid": 424242,
            }),
        ]
        for draft in drafts:
            writer.emit(root=self.page_root, policy=policy, **draft)

    def _run(self, *extra: str) -> tuple[int, dict]:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = preflight.main([
                "--db", str(self.db),
                "--page-root", str(self.page_root),
                *extra,
            ])
        lines = [line for line in stdout.getvalue().splitlines() if line.strip()]
        self.assertTrue(lines, f"预检未输出 JSON：{stderr.getvalue()}")
        return code, json.loads(lines[-1])

    def test_01_b15_archive_only_positive_and_zero_write(self) -> None:
        self._freeze()
        before = _tree_fingerprint(self.tmp)
        source_before = _sha256(self.source_db)

        code, payload = self._run()

        self.assertEqual(code, 0, payload)
        self.assertEqual(payload["status"], "ok")
        detail = payload["detail"]
        self.assertEqual(detail["db"]["sha256"], preflight.EXPECTED_B15_SHA256)
        self.assertEqual(detail["db"]["rows"], 1442)
        self.assertEqual(detail["db"]["counts"], preflight.EXPECTED_B15_COUNTS)
        self.assertEqual(detail["pages"]["exit_code"], 0)
        self.assertEqual(
            {name: item["rows"] for name, item in detail["read_projection"]["streams"].items()},
            preflight.EXPECTED_B15_COUNTS,
        )
        self.assertTrue(detail["archive"]["cutover_anchors"])
        self.assertEqual(detail["problems"], [])
        self.assertEqual(_tree_fingerprint(self.tmp), before, "预检写改了旧库、页根或档案")
        self.assertEqual(_sha256(self.source_db), source_before, "B15 源件被改写")

    def test_02_live_pages_merge_through_read_only_index_copy(self) -> None:
        self._freeze()
        self._emit_live_pages()
        before = _tree_fingerprint(self.tmp)

        code, payload = self._run()

        self.assertEqual(code, 0, payload)
        counts = {
            name: item["rows"]
            for name, item in payload["detail"]["read_projection"]["streams"].items()
        }
        self.assertEqual(counts, {"gate": 918, "lease": 322, "taskbook-runs": 205})
        self.assertEqual(_tree_fingerprint(self.tmp), before, "活动页预检写改了页根索引")

    def test_03_old_db_hash_mismatch_is_red(self) -> None:
        self._freeze()
        conn = sqlite3.connect(str(self.db))
        try:
            conn.execute("DROP TRIGGER trg_events_block_update")
            conn.execute(
                "UPDATE events SET entity_key = entity_key || '-changed' WHERE seq = 1"
            )
            conn.commit()
            conn.execute("PRAGMA journal_mode = DELETE")
            conn.commit()
        finally:
            conn.close()

        code, payload = self._run()

        self.assertEqual(code, 1)
        self.assertEqual(payload["status"], "red")
        self.assertTrue(any("SHA-256 不符" in item for item in payload["detail"]["problems"]))

    def test_04_stream_count_mismatch_is_red_even_with_matching_hash(self) -> None:
        conn = sqlite3.connect(str(self.db))
        try:
            conn.execute("DROP TRIGGER trg_events_block_delete")
            conn.execute(
                "DELETE FROM events WHERE seq = "
                "(SELECT MAX(seq) FROM events WHERE stream = 'taskbook-runs')"
            )
            conn.commit()
            conn.execute("PRAGMA journal_mode = DELETE")
            conn.commit()
        finally:
            conn.close()
        actual_hash = _sha256(self.db)
        self._freeze(expected_hash=actual_hash)

        code, payload = self._run("--expect-sha256", actual_hash)

        self.assertEqual(code, 1)
        self.assertEqual(payload["status"], "red")
        problems = payload["detail"]["problems"]
        self.assertTrue(any("总行数不符" in item for item in problems))
        self.assertTrue(any("taskbook-runs" in item and "计数不符" in item for item in problems))

    def test_05_page_tamper_is_red(self) -> None:
        self._freeze()
        page = next((self.page_root / "pages").glob("pg-*.json"))
        with page.open("ab") as handle:
            handle.write(b" ")

        code, payload = self._run()

        self.assertEqual(code, 1)
        self.assertEqual(payload["status"], "red")
        self.assertNotEqual(payload["detail"]["pages"]["exit_code"], 0)
        self.assertTrue(payload["detail"]["pages"]["problems"])
        self.assertTrue(payload["detail"]["read_projection"]["problems"])

    def test_06_missing_cutover_archive_is_red(self) -> None:
        self._freeze()
        # migrate 与 freeze 在纯档场景导出同字节档案；两份都移除才是真锚缺席。
        (self.archive_dir / "genesis.ndjson").unlink()
        (self.archive_dir / "frozen.ndjson").unlink()

        code, payload = self._run()

        self.assertEqual(code, 1)
        self.assertEqual(payload["status"], "red")
        self.assertEqual(payload["detail"]["pages"]["exit_code"], 0)
        self.assertTrue(any("档案" in item for item in payload["detail"]["archive"]["problems"]))
        self.assertTrue(payload["detail"]["read_projection"]["problems"])

    def test_07_empty_page_root_is_red(self) -> None:
        self.page_root.mkdir()

        code, payload = self._run()

        self.assertEqual(code, 1)
        self.assertEqual(payload["status"], "red")
        self.assertTrue(any("cutover" in item for item in payload["detail"]["archive"]["problems"]))
        self.assertEqual(len(payload["detail"]["read_projection"]["problems"]), 3)

    def test_08_expected_db_path_mismatch_is_red(self) -> None:
        self._freeze()

        code, payload = self._run("--expect-db", str(self.tmp / "another.sqlite"))

        self.assertEqual(code, 1)
        self.assertEqual(payload["status"], "red")
        self.assertTrue(any("旧库路径不符" in item for item in payload["detail"]["problems"]))


if __name__ == "__main__":
    unittest.main()

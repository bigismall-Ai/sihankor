"""retire-old 退役标记写入路径护栏考题（A47）。

标记已存在时只接受普通文件：符号链接、目录、FIFO 一律拒绝；标记父目录逐级
no-follow，禁止符号链接逃逸；合法写入原子落位后重新打开核对普通文件与字节。
所有临时环境限在 final-audit/fix-tmp/A47/ 下，串行单进程运行。
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import signal
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


import ledgerdb  # noqa: E402
from page_ledger import cli  # noqa: E402
from page_ledger.errors import PageLedgerError  # noqa: E402
from page_ledger.migrate import freeze, migrate  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))

DEFAULT_FIX_TMP = (REPO.parent / "experiments" / "rigs" / "ledger-migration-rehearsal"
                   / "final-audit" / "fix-tmp" / "A47")
FIX_TMP = Path(os.environ.get("SIH_TEST_TMP_ROOT", DEFAULT_FIX_TMP)).expanduser().resolve()
TS = "2026-12-06T00:00:00Z"


def run_cli(argv: list[str]) -> tuple[int, dict]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = cli.main(argv)
    lines = [line for line in out.getvalue().splitlines() if line.strip()]
    return code, json.loads(lines[-1])


class RetireMarkerPathFence(unittest.TestCase):
    def setUp(self) -> None:
        FIX_TMP.mkdir(parents=True, exist_ok=True)
        self.tmp = Path(tempfile.mkdtemp(prefix="a47-retire-marker-", dir=FIX_TMP))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = self.tmp / "home"
        self.tmpdir = self.tmp / "tmp"
        self.home.mkdir()
        self.tmpdir.mkdir()
        env_patch = mock.patch.dict(os.environ, {
            "SIH_LEDGER_DB": str(self.tmp / "isolated.sqlite"),
            "SIH_LEDGER_HOME": str(self.home),
            "HOME": str(self.home),
            "TMPDIR": str(self.tmpdir),
            "SIH_LEDGER_CUTOVER_AUTHORIZED": "1",
            "SIH_LEDGER_WRITE_AUTHORIZED": "0",
        })
        env_patch.start()
        self.addCleanup(env_patch.stop)
        old_tempdir = tempfile.tempdir
        tempfile.tempdir = str(self.tmpdir)
        self.addCleanup(setattr, tempfile, "tempdir", old_tempdir)

        self.policy = ledgerdb.load_policy()
        self.old_db = self.tmp / "old.sqlite"
        self.root = self.tmp / "ledger"
        self.archive = self.tmp / "archive-out" / "epoch.ndjson"
        self.marker = Path(str(self.old_db) + ".retired")
        self._seed_old_db()

    def _seed_old_db(self) -> None:
        conn = ledgerdb.connect(self.old_db, self.policy)
        try:
            ledgerdb.init_db(conn)
            ledgerdb.append_event(
                conn, "gate", "gate_run", "c1",
                {"ts": TS, "commit": "c1", "dirty": False,
                 "gates": {"自检": "ok"}, "gates_sha": "gs1"},
                ts=TS, origin="legacy", policy=self.policy)
            ledgerdb.append_event(
                conn, "lease", "sealed", "ls1",
                {"lease_id": "ls1", "event": "sealed", "ts": TS},
                ts=TS, origin="legacy", policy=self.policy)
            ledgerdb.append_event(
                conn, "taskbook-runs", "dispatched", "r1",
                {"run_id": "r1", "event": "dispatched", "ts": TS},
                ts=TS, origin="legacy", policy=self.policy)
        finally:
            conn.close()

    def _prepare_retirable(self) -> None:
        migrate(db_path=self.old_db, root=self.root, archive_path=self.archive,
                policy=self.policy)
        freeze(db_path=self.old_db, root=self.root, by="moc", policy=self.policy)

    def _retire(self) -> tuple[int, dict]:
        return run_cli(["retire-old", "--root", str(self.root),
                        "--db", str(self.old_db), "--by", "moc"])

    def test_symlink_marker_is_rejected_and_target_unchanged(self) -> None:
        self._prepare_retirable()
        outside = self.tmp / "outside.json"
        outside.write_text(json.dumps({"retired": True, "by": "outside"}) + "\n",
                           encoding="utf-8")
        before = outside.read_bytes()
        self.marker.symlink_to(outside)

        code, detail = self._retire()

        self.assertEqual(code, 1, detail)
        self.assertEqual(detail["status"], "red", detail)
        self.assertTrue(any("符号链接" in problem for problem in detail["detail"]["problems"]),
                        detail)
        self.assertTrue(self.marker.is_symlink())
        self.assertEqual(outside.read_bytes(), before)

    def test_directory_marker_is_rejected(self) -> None:
        self._prepare_retirable()
        self.marker.mkdir()
        sentinel = self.marker / "keep"
        sentinel.write_bytes(b"keep")

        code, detail = self._retire()

        self.assertEqual(code, 1, detail)
        self.assertTrue(any("不是普通文件" in problem
                            for problem in detail["detail"]["problems"]), detail)
        self.assertTrue(self.marker.is_dir())
        self.assertEqual(sentinel.read_bytes(), b"keep")

    def test_fifo_marker_is_rejected_without_opening(self) -> None:
        self._prepare_retirable()
        os.mkfifo(self.marker)

        def timeout(_signum, _frame) -> None:
            raise TimeoutError("FIFO 标记被打开，退役调用阻塞")

        old_handler = signal.signal(signal.SIGALRM, timeout)
        signal.setitimer(signal.ITIMER_REAL, 2.0)
        try:
            code, detail = self._retire()
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, old_handler)

        self.assertEqual(code, 1, detail)
        self.assertTrue(any("不是普通文件" in problem
                            for problem in detail["detail"]["problems"]), detail)
        self.assertTrue(stat.S_ISFIFO(self.marker.lstat().st_mode))

    def test_parent_directory_symlink_is_rejected(self) -> None:
        outside = self.tmp / "outside"
        outside.mkdir()
        link = self.tmp / "linked-parent"
        link.symlink_to(outside, target_is_directory=True)
        marker = link / "old.sqlite.retired"

        with self.assertRaises(PageLedgerError) as caught:
            cli._write_retire_marker(marker, b'{"retired":true}\n')

        self.assertIn("父目录含符号链接", str(caught.exception))
        self.assertTrue(link.is_symlink())
        self.assertEqual(list(outside.iterdir()), [])

    def test_regular_marker_write_and_idempotent_retire_pass(self) -> None:
        self._prepare_retirable()
        db_before = self.old_db.read_bytes()

        code, detail = self._retire()

        self.assertEqual(code, 0, detail)
        self.assertFalse(detail["detail"]["already_retired"])
        self.assertFalse(self.marker.is_symlink())
        self.assertTrue(stat.S_ISREG(self.marker.lstat().st_mode))
        raw = self.marker.read_bytes()
        self.assertTrue(raw.endswith(b"\n"))
        self.assertTrue(json.loads(raw.decode("utf-8"))["retired"])
        self.assertEqual(self.old_db.read_bytes(), db_before)
        before = self.marker.stat()

        code, detail = self._retire()

        self.assertEqual(code, 0, detail)
        self.assertTrue(detail["detail"]["already_retired"])
        self.assertEqual(self.marker.read_bytes(), raw)
        after = self.marker.stat()
        self.assertEqual((after.st_dev, after.st_ino, after.st_mtime_ns),
                         (before.st_dev, before.st_ino, before.st_mtime_ns))
        self.assertFalse(list(self.tmp.glob(".old.sqlite.retired.*.tmp")))


if __name__ == "__main__":
    unittest.main()

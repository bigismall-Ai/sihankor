#!/usr/bin/env python3
"""旧账 SQLite 输入路径护栏考题（A41）。

四个旧库入口 migrate／freeze／reconcile／retire-old 在读取前必须拒绝：
符号链接旧库、目录旧库、父目录符号链接与特殊文件；合法普通旧库仍按只读
语义通过。测试只使用验收命令指定的 A41 隔离目录，不接触真实用户目录。
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import sys
import unittest
from pathlib import Path
from unittest import mock


import ledgerdb  # noqa: E402
from page_ledger import cli  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))

DEFAULT_FIX_TMP = (REPO.parent / "experiments" / "rigs" / "ledger-migration-rehearsal"
                   / "final-audit" / "fix-tmp" / "A41")
FIX_TMP = Path(os.environ.get("SIH_TEST_TMP_ROOT", DEFAULT_FIX_TMP)).expanduser().resolve()
TS = "2026-12-06T00:00:00Z"


def run_cli(argv: list[str]) -> tuple[int, dict]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = cli.main(argv)
    lines = [line for line in out.getvalue().splitlines() if line.strip()]
    return code, json.loads(lines[-1])


class LegacyDbInputFence(unittest.TestCase):
    def setUp(self) -> None:
        FIX_TMP.mkdir(parents=True, exist_ok=True)
        self.tmp = FIX_TMP / f"case-{self.id().rsplit('.', 1)[-1]}"
        if self.tmp.exists():
            shutil.rmtree(self.tmp)
        self.tmp.mkdir(parents=True)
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
        self.policy = ledgerdb.load_policy()

    def seed_db(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with mock.patch.dict(os.environ, {"SIH_LEDGER_WRITE_AUTHORIZED": "1"}):
            conn = ledgerdb.connect(path, self.policy)
            try:
                ledgerdb.init_db(conn)
                ledgerdb.append_event(
                    conn, "gate", "gate_run", "c1",
                    {"ts": TS, "commit": "c1", "dirty": False,
                     "gates": {"自检": "ok"}, "gates_sha": "gs1"},
                    ts=TS, policy=self.policy)
                ledgerdb.append_event(
                    conn, "lease", "sealed", "ls1",
                    {"ts": TS, "lease_id": "ls1", "event": "sealed"},
                    ts=TS, policy=self.policy)
                ledgerdb.append_event(
                    conn, "taskbook-runs", "dispatched", "r1",
                    {"ts": TS, "run_id": "r1", "event": "dispatched"},
                    ts=TS, policy=self.policy)
            finally:
                conn.close()

    def argv_for(self, command: str, db: Path, root: Path) -> list[str]:
        root.mkdir(parents=True, exist_ok=True)
        if command == "migrate":
            return ["migrate", "--db", str(db), "--root", str(root),
                    "--archive", str(self.tmp / f"{root.name}.ndjson")]
        if command == "freeze":
            return ["freeze", "--db", str(db), "--root", str(root), "--by", "moc",
                    "--archive", str(self.tmp / f"{root.name}-freeze.ndjson")]
        if command == "reconcile":
            return ["reconcile", "--db", str(db), "--root", str(root)]
        if command == "retire-old":
            return ["retire-old", "--db", str(db), "--root", str(root)]
        raise AssertionError(command)

    def assert_all_entries_reject(self, db: Path, needle: str) -> None:
        for command in ("migrate", "freeze", "reconcile", "retire-old"):
            with self.subTest(command=command):
                root = self.tmp / f"root-{command}"
                code, detail = run_cli(self.argv_for(command, db, root))
                self.assertEqual(code, 1, detail)
                self.assertEqual(detail["status"], "red", detail)
                self.assertTrue(any(needle in problem for problem in detail["detail"]["problems"]),
                                detail)
                self.assertFalse(Path(str(db) + ".retired").exists())

    def test_symlink_old_db_is_rejected(self) -> None:
        real = self.tmp / "real.sqlite"
        self.seed_db(real)
        link = self.tmp / "old.sqlite"
        link.symlink_to(real)
        self.assert_all_entries_reject(link, "符号链接")

    def test_directory_old_db_is_rejected(self) -> None:
        directory = self.tmp / "old.sqlite"
        directory.mkdir()
        self.assert_all_entries_reject(directory, "不是普通文件")

    def test_symlink_parent_is_rejected(self) -> None:
        real_dir = self.tmp / "real-dir"
        self.seed_db(real_dir / "old.sqlite")
        link_dir = self.tmp / "link-dir"
        link_dir.symlink_to(real_dir, target_is_directory=True)
        self.assert_all_entries_reject(link_dir / "old.sqlite", "父目录含符号链接")

    def test_special_file_old_db_is_rejected_without_blocking(self) -> None:
        fifo = self.tmp / "old.sqlite"
        os.mkfifo(fifo)
        self.assert_all_entries_reject(fifo, "不是普通文件")

    def test_regular_old_db_passes_read_only_flow(self) -> None:
        old_db = self.tmp / "old.sqlite"
        self.seed_db(old_db)
        before = old_db.read_bytes()
        root = self.tmp / "root-legal"
        archive = self.tmp / "legal.ndjson"

        code, detail = run_cli(["migrate", "--db", str(old_db), "--root", str(root),
                                "--archive", str(archive)])
        self.assertEqual(code, 0, detail)
        code, detail = run_cli(["freeze", "--db", str(old_db), "--root", str(root),
                                "--by", "moc"])
        self.assertEqual(code, 0, detail)
        code, detail = run_cli(["reconcile", "--db", str(old_db), "--root", str(root)])
        self.assertEqual(code, 0, detail)
        code, detail = run_cli(["retire-old", "--db", str(old_db), "--root", str(root)])
        self.assertEqual(code, 0, detail)
        self.assertTrue(Path(str(old_db) + ".retired").is_file())
        self.assertEqual(old_db.read_bytes(), before, "合法旧库被只读流程改写")

    def test_missing_table_still_fails_closed_without_creating_it(self) -> None:
        empty = self.tmp / "missing-events.sqlite"
        conn = ledgerdb.connect(empty, self.policy)
        try:
            conn.execute("CREATE TABLE marker (value TEXT)")
        finally:
            conn.close()
        before = empty.read_bytes()
        with self.assertRaisesRegex(ledgerdb.LedgerError, "缺表或坏库.*no such table"):
            cli._db_stream_rows(empty, "gate", cli._stream_face_keys(self.policy, "gate"))
        self.assertEqual(empty.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()

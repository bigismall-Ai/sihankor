#!/usr/bin/env python3
"""直接 Python API 的迁移／冻结写入护栏考题（A52）。

CLI 已在入口调用 fence.authorization_problems；本件专测绕过 CLI 直接调用
migrate／freeze 时同样 fail-closed：未授权红单必须在任何写盘前抛出，授权后
原有迁移／冻结仍可继续，空临时页根演练仍免授权。

隔离环境：SIH_LEDGER_DB／SIH_LEDGER_HOME／HOME／TMPDIR 全部指向
experiments/rigs/ledger-migration-rehearsal/final-audit/fix-tmp/A52/。
"""
from __future__ import annotations

import copy
import hashlib
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


import ledgerdb  # noqa: E402
from page_ledger.errors import PageLedgerError  # noqa: E402
from page_ledger.fence import AUTH_ENV  # noqa: E402
from page_ledger.migrate import freeze, migrate  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))

DEFAULT_FIX_TMP = (REPO.parent / "experiments" / "rigs" / "ledger-migration-rehearsal"
                   / "final-audit" / "fix-tmp" / "A52")
FIX_TMP = Path(os.environ.get("SIH_TEST_TMP_ROOT", DEFAULT_FIX_TMP)).expanduser().resolve()
TS = "2026-12-06T00:00:00Z"
_ENV_PATCH = None


def setUpModule() -> None:
    global _ENV_PATCH
    FIX_TMP.mkdir(parents=True, exist_ok=True)
    _ENV_PATCH = mock.patch.dict(os.environ, {
        "SIH_LEDGER_DB": str(FIX_TMP / "ledger.sqlite"),
        "SIH_LEDGER_HOME": str(FIX_TMP / "home"),
        "HOME": str(FIX_TMP / "home"),
        "TMPDIR": str(FIX_TMP),
    })
    _ENV_PATCH.start()
    tempfile.tempdir = str(FIX_TMP)


def tearDownModule() -> None:
    if _ENV_PATCH is not None:
        _ENV_PATCH.stop()


def snapshot(root: Path) -> dict:
    """整棵目录树快照：目录 mtime、文件字节、隐藏项与临时件都纳入。"""
    if not root.exists():
        return {".": ("missing",)}
    result = {".": ("dir", root.stat().st_mtime_ns)}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        info = path.lstat()
        if path.is_symlink():
            result[rel] = ("symlink", os.readlink(path), info.st_mtime_ns)
        elif path.is_dir():
            result[rel] = ("dir", info.st_mtime_ns)
        else:
            result[rel] = ("file", info.st_size, info.st_mtime_ns, path.read_bytes())
    return result


class MigrateApiAuthFence(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="api-auth-fence-", dir=FIX_TMP))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.old_db = self.tmp / "old.sqlite"
        self.default_db = self.tmp / "policy-default" / "ledger.sqlite"
        self.default_dir = self.default_db.parent
        self.root = self.tmp / "ledger"
        self.archive = self.tmp / "archive" / "epoch.ndjson"
        self.policy = copy.deepcopy(ledgerdb.load_policy())
        self.policy["db"]["default_path"] = str(self.default_db)
        policy_patch = mock.patch("ledgerdb.load_policy", return_value=self.policy)
        policy_patch.start()
        self.addCleanup(policy_patch.stop)
        os.environ.pop(AUTH_ENV, None)

    def seed_db(self, path: Path) -> None:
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

    def prepare_root(self, db_path: Path | None = None) -> dict:
        return migrate(db_path=db_path or self.old_db, root=self.root,
                       archive_path=self.archive, policy=self.policy)

    def assert_rejected_without_writes(self, call, needle: str) -> str:
        before = snapshot(self.tmp)
        with self.assertRaises(PageLedgerError) as caught:
            call()
        after = snapshot(self.tmp)
        message = str(caught.exception)
        self.assertIn(needle, message)
        self.assertIn(AUTH_ENV, message)
        self.assertEqual(after, before, "API 拒绝后整棵目录树发生新增写")
        return message

    def test_01_migrate_nonempty_root_unauthorized_zero_write(self) -> None:
        self.seed_db(self.old_db)
        self.root.mkdir()
        (self.root / ".sentinel").write_bytes(b"keep")
        self.assert_rejected_without_writes(
            lambda: migrate(db_path=self.old_db, root=self.root,
                            archive_path=self.archive, policy=self.policy),
            "页根非空")

    def test_02_migrate_default_archive_unauthorized_zero_write(self) -> None:
        self.seed_db(self.old_db)
        archive = self.default_dir / "archive" / "epoch.ndjson"
        self.assert_rejected_without_writes(
            lambda: migrate(db_path=self.old_db, root=self.root,
                            archive_path=archive, policy=self.policy),
            "档案落在旧库缺省目录之下")

    def test_03_migrate_default_db_unauthorized_zero_write(self) -> None:
        self.seed_db(self.default_db)
        self.assert_rejected_without_writes(
            lambda: migrate(db_path=self.default_db, root=self.root,
                            archive_path=self.archive, policy=self.policy),
            "--db 指向缺省生产库")

    def test_04_migrate_authorized_after_denial(self) -> None:
        self.seed_db(self.default_db)
        self.assert_rejected_without_writes(
            lambda: migrate(db_path=self.default_db, root=self.root,
                            archive_path=self.archive, policy=self.policy),
            "--db 指向缺省生产库")
        with mock.patch.dict(os.environ, {AUTH_ENV: "1"}):
            result = migrate(db_path=self.default_db, root=self.root,
                             archive_path=self.archive, policy=self.policy)
        body = self.archive.read_bytes()
        self.assertEqual(result["rows"], 3)
        self.assertEqual(result["archive_root"],
                         "ar:" + hashlib.sha256(body).hexdigest())
        self.assertEqual(result["genesis"]["public"]["archive_page_count"], 3)

    def test_05_migrate_empty_temp_root_needs_no_authorization(self) -> None:
        self.seed_db(self.old_db)
        self.root.mkdir()
        self.assertNotIn(AUTH_ENV, os.environ)
        result = migrate(db_path=self.old_db, root=self.root,
                         archive_path=self.archive, policy=self.policy)
        self.assertEqual(result["rows"], 3)
        self.assertTrue(self.archive.is_file())
        self.assertTrue((self.root / "index.sqlite").is_file())

    def test_06_freeze_nonempty_root_unauthorized_zero_write(self) -> None:
        self.seed_db(self.old_db)
        self.prepare_root()
        cutover_archive = self.tmp / "cutover.ndjson"
        self.assert_rejected_without_writes(
            lambda: freeze(db_path=self.old_db, root=self.root,
                           archive_path=cutover_archive, policy=self.policy),
            "页根非空")

    def test_07_freeze_default_archive_unauthorized_zero_write(self) -> None:
        db = self.default_dir / "old.sqlite"
        self.seed_db(db)
        self.prepare_root(db)
        message = self.assert_rejected_without_writes(
            lambda: freeze(db_path=db, root=self.root, archive_path=None,
                           policy=self.policy),
            "档案落在旧库缺省目录之下")
        self.assertIn("页根非空", message)

    def test_08_freeze_default_db_unauthorized_zero_write(self) -> None:
        self.seed_db(self.old_db)
        self.seed_db(self.default_db)
        self.prepare_root()
        cutover_archive = self.tmp / "cutover.ndjson"
        self.assert_rejected_without_writes(
            lambda: freeze(db_path=self.default_db, root=self.root,
                           archive_path=cutover_archive, policy=self.policy),
            "--db 指向缺省生产库")

    def test_09_freeze_authorized_after_denial(self) -> None:
        self.seed_db(self.old_db)
        self.prepare_root()
        cutover_archive = self.default_dir / "cutover" / "epoch.ndjson"
        self.assert_rejected_without_writes(
            lambda: freeze(db_path=self.old_db, root=self.root,
                           archive_path=cutover_archive, policy=self.policy),
            "档案落在旧库缺省目录之下")
        with mock.patch.dict(os.environ, {AUTH_ENV: "1"}):
            result = freeze(db_path=self.old_db, root=self.root,
                            archive_path=cutover_archive, policy=self.policy,
                            ts=TS)
        self.assertFalse(result["reused"])
        self.assertTrue(cutover_archive.is_file())
        self.assertTrue(str(result["cutover"]).startswith("pg:"))


if __name__ == "__main__":
    unittest.main()

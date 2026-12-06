#!/usr/bin/env python3
"""CLI 授权消费矩阵回归（A67）。

只验真实命令行入口实际读取的环境变量，不替换授权判断本身：
  - page-ledger migrate/freeze/reindex/retire-old 命中切换护栏时，只认
    SIH_LEDGER_CUTOVER_AUTHORIZED=1；
  - ledgerdb init/import 写缺省库时，只认 SIH_LEDGER_WRITE_AUTHORIZED=1；
  - page-ledger verify/verify-pages/reconcile/work-status 与 ledgerdb verify
    不要求写授权。

每个写命令都覆盖“目标授权缺失／0／true 均红”和“目标授权为 1 绿”；红例
同时把另一枚授权设为 1，防止两枚开关被误当成可互相替代。所有拒绝例都对
整棵隔离目录做名称／类型／mtime／字节快照，断言零新增写。

隔离根优先取 SIH_TEST_TMP_ROOT；缺省落在仓旁 final-audit/fix-tmp 下以本测试
文件命名的子目录。SIH_LEDGER_DB／SIH_LEDGER_HOME／HOME／TMPDIR 全部由本夹具
覆盖到用例隔离目录，避免调用方的默认库路径污染授权矩阵；未授权负例只清两枚授权变量。

跑法（仓根）：
  env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=py \
      SIH_TEST_TMP_ROOT=<隔离根> \
      python3 runtime/tests/test_page_ledger_cli_auth_matrix.py -v
"""
from __future__ import annotations

import contextlib
import copy
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import ledgerdb  # noqa: E402
from page_ledger import cli  # noqa: E402
from page_ledger.fence import AUTH_ENV as CUTOVER_AUTH  # noqa: E402

WRITE_AUTH = "SIH_LEDGER_WRITE_AUTHORIZED"
DEFAULT_FIX_TMP = (REPO.parent / "experiments" / "rigs" / "ledger-migration-rehearsal"
                   / "final-audit" / "fix-tmp" / Path(__file__).name)
FIX_TMP = Path(os.environ.get("SIH_TEST_TMP_ROOT", DEFAULT_FIX_TMP)).expanduser().resolve()
TEST_NOW = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(minutes=10)
TS = TEST_NOW.strftime("%Y-%m-%dT%H:%M:%SZ")


def run_page_cli(argv: list[str]) -> tuple[int, dict]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = cli.main(argv)
    lines = [line for line in out.getvalue().splitlines() if line.strip()]
    return code, json.loads(lines[-1])


def run_ledgerdb_cli(argv: list[str]) -> tuple[int, dict]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = ledgerdb.main(argv)
    lines = [line for line in out.getvalue().splitlines() if line.strip()]
    return code, json.loads(lines[-1])


def snapshot(root: Path) -> dict:
    """整树快照：隐藏项、目录 mtime、文件字节、模式与软链目标。"""
    if not root.exists():
        return {".": ("missing",)}
    result = {".": ("dir", root.stat().st_mode, root.stat().st_mtime_ns)}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        st = path.lstat()
        if path.is_symlink():
            result[rel] = ("symlink", os.readlink(path), st.st_mode, st.st_mtime_ns)
        elif path.is_dir():
            result[rel] = ("dir", st.st_mode, st.st_mtime_ns)
        else:
            result[rel] = ("file", st.st_mode, st.st_size, st.st_mtime_ns,
                           path.read_bytes())
    return result


class CliAuthMatrixBase(unittest.TestCase):
    def setUp(self) -> None:
        FIX_TMP.mkdir(parents=True, exist_ok=True)
        self.case = Path(tempfile.mkdtemp(prefix="a67-cli-auth-", dir=FIX_TMP))
        self.addCleanup(shutil.rmtree, self.case, True)

        self.home = self.case / "home"
        self.tmpdir = self.case / "tmp"
        self.sih_home = self.case / "sih-home"
        for directory in (self.home, self.tmpdir, self.sih_home):
            directory.mkdir()

        self.default_db = self.case / "production" / "ledger.sqlite"
        env_values = {
            "SIH_LEDGER_DB": str(self.default_db),
            "SIH_LEDGER_HOME": str(self.sih_home),
            "HOME": str(self.home),
            "TMPDIR": str(self.tmpdir),
        }
        env_patch = mock.patch.dict(os.environ, env_values, clear=False)
        env_patch.start()
        self.addCleanup(env_patch.stop)
        # 授权不在夹具保留面内：清目标开关，但四枚隔离变量仍原样保留。
        os.environ.pop(CUTOVER_AUTH, None)
        os.environ.pop(WRITE_AUTH, None)

        old_tempdir = tempfile.tempdir
        tempfile.tempdir = str(self.tmpdir)
        self.addCleanup(setattr, tempfile, "tempdir", old_tempdir)

        # 只把缺省库与日志模式改到隔离目录；页、链、流政策保持仓内原形。
        # delete 模式避免只读开库产生 WAL/SHM 侧车，令“零新增写”快照确定性可复算。
        self.policy = copy.deepcopy(ledgerdb.load_policy())
        self.policy["db"]["default_path"] = str(self.default_db)
        self.policy["db"]["journal_mode"] = "delete"
        for target in (
            "ledgerdb.load_policy",
            "page_ledger.cli.load_policy",
            "page_ledger.migrate.load_policy",
            "page_ledger.policy.load_policy",
            "page_ledger.writer.load_policy",
        ):
            policy_patch = mock.patch(target, return_value=self.policy)
            policy_patch.start()
            self.addCleanup(policy_patch.stop)

        self.old_db = self.case / "work" / "old.sqlite"
        self.root = self.case / "ledger"
        self.archive = self.case / "archive-out" / "epoch.ndjson"
        self.freeze_archive = self.case / "freeze-out" / "epoch.ndjson"

    def seed_old_db(self) -> None:
        self.old_db.parent.mkdir(parents=True, exist_ok=True)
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
                {"ts": TS, "lease_id": "ls1", "event": "sealed"},
                ts=TS, origin="legacy", policy=self.policy)
            ledgerdb.append_event(
                conn, "taskbook-runs", "dispatched", "r1",
                {"ts": TS, "run_id": "r1", "event": "dispatched"},
                ts=TS, origin="legacy", policy=self.policy)
        finally:
            conn.close()

    def seed_default_db(self) -> None:
        self.default_db.parent.mkdir(parents=True, exist_ok=True)
        with mock.patch.dict(os.environ, {WRITE_AUTH: "1"}):
            conn = ledgerdb.connect(None, self.policy)
            try:
                ledgerdb.init_db(conn)
                ledgerdb.append_event(
                    conn, "gate", "gate_run", "seed",
                    {"ts": TS, "commit": "seed", "dirty": False,
                     "gates": {"自检": "ok"}, "gates_sha": "gs-seed"},
                    ts=TS, origin="legacy", policy=self.policy)
            finally:
                conn.close()

    def prepare_genesis(self) -> dict:
        self.seed_old_db()
        with mock.patch.dict(os.environ, {CUTOVER_AUTH: "1"}):
            code, payload = run_page_cli([
                "migrate", "--db", str(self.old_db), "--root", str(self.root),
                "--archive", str(self.archive),
            ])
        self.assertEqual(code, 0, payload)
        self.assertEqual(payload["status"], "ok", payload)
        return payload

    def prepare_frozen(self) -> dict:
        self.prepare_genesis()
        with mock.patch.dict(os.environ, {CUTOVER_AUTH: "1"}):
            code, payload = run_page_cli([
                "freeze", "--db", str(self.old_db), "--root", str(self.root),
                "--archive", str(self.freeze_archive), "--by", "moc",
            ])
        self.assertEqual(code, 0, payload)
        self.assertEqual(payload["status"], "ok", payload)
        return payload

    def assert_rejected_without_writes(self, runner, argv: list[str], *,
                                       target_env: str, other_env: str) -> dict:
        """目标开关缺失／0／true 都必须红，且另一枚开关为 1 也不能代授权。"""
        last = None
        for value in (None, "0", "true"):
            with self.subTest(target_env=target_env, value=value):
                with mock.patch.dict(os.environ, {other_env: "1"}, clear=False):
                    os.environ.pop(target_env, None)
                    if value is not None:
                        os.environ[target_env] = value
                    before = snapshot(self.case)
                    code, payload = runner(argv)
                    after = snapshot(self.case)
                self.assertEqual(code, 1, payload)
                self.assertIn(target_env, json.dumps(payload, ensure_ascii=False))
                self.assertEqual(after, before, "拒绝后整棵 A67 目录树发生新增写")
                last = payload
        assert last is not None
        return last

    def assert_authorized_green(self, runner, argv: list[str], *,
                                target_env: str, other_env: str) -> dict:
        with mock.patch.dict(os.environ, {target_env: "1", other_env: "0"}):
            code, payload = runner(argv)
        self.assertEqual(code, 0, payload)
        return payload

    def assert_json_red_without_writes(self, argv: list[str], needle: str) -> dict:
        """预期拒绝必须落 JSON 红单，且整棵隔离目录树零新增写。"""
        before = snapshot(self.case)
        code, payload = run_page_cli(argv)
        after = snapshot(self.case)
        self.assertEqual(code, 1, payload)
        self.assertEqual(payload["status"], "red", payload)
        problems = payload["detail"].get("problems")
        self.assertIsInstance(problems, list, payload)
        self.assertTrue(problems, payload)
        self.assertTrue(any(needle in problem for problem in problems), payload)
        self.assertEqual(after, before, "拒绝后整棵 A67 目录树发生新增写")
        return payload


class CutoverAuthorizationMatrix(CliAuthMatrixBase):
    def test_migrate_default_directory_archive_requires_exact_cutover_auth(self) -> None:
        self.seed_old_db()
        archive = self.default_db.parent / "archive" / "epoch.ndjson"
        argv = ["migrate", "--db", str(self.old_db), "--root", str(self.root),
                "--archive", str(archive)]
        self.assert_rejected_without_writes(
            run_page_cli, argv, target_env=CUTOVER_AUTH, other_env=WRITE_AUTH)
        payload = self.assert_authorized_green(
            run_page_cli, argv, target_env=CUTOVER_AUTH, other_env=WRITE_AUTH)
        self.assertEqual(payload["status"], "ok", payload)
        self.assertTrue(archive.is_file())
        self.assertTrue((self.root / "pages").is_dir())

    def test_freeze_nonempty_root_requires_exact_cutover_auth(self) -> None:
        self.prepare_genesis()
        argv = ["freeze", "--db", str(self.old_db), "--root", str(self.root),
                "--archive", str(self.freeze_archive), "--by", "moc"]
        self.assert_rejected_without_writes(
            run_page_cli, argv, target_env=CUTOVER_AUTH, other_env=WRITE_AUTH)
        payload = self.assert_authorized_green(
            run_page_cli, argv, target_env=CUTOVER_AUTH, other_env=WRITE_AUTH)
        self.assertEqual(payload["status"], "ok", payload)
        self.assertTrue(str(payload["detail"]["cutover"]).startswith("pg:"))
        self.assertTrue(self.freeze_archive.is_file())

    def test_reindex_default_db_requires_exact_cutover_auth(self) -> None:
        self.root.mkdir()
        argv = ["reindex", "--root", str(self.root), "--db", str(self.default_db)]
        self.assert_rejected_without_writes(
            run_page_cli, argv, target_env=CUTOVER_AUTH, other_env=WRITE_AUTH)
        # 缺省库同时受 ledgerdb 的 SQLite 缺省库写护栏约束；绿例须两枚都授权。
        with mock.patch.dict(os.environ, {CUTOVER_AUTH: "1", WRITE_AUTH: "1"}):
            code, payload = run_page_cli(argv)
        self.assertEqual(code, 0, payload)
        self.assertEqual(payload["status"], "ok", payload)
        self.assertTrue(self.default_db.is_file())

    def test_reindex_default_db_cutover_only_is_json_red_without_writes(self) -> None:
        self.root.mkdir()
        argv = ["reindex", "--root", str(self.root), "--db", str(self.default_db)]
        with mock.patch.dict(os.environ, {CUTOVER_AUTH: "1"}, clear=False):
            os.environ.pop(WRITE_AUTH, None)
            before = snapshot(self.case)
            code, payload = run_page_cli(argv)
            after = snapshot(self.case)
        self.assertEqual(code, 1, payload)
        self.assertEqual(payload["status"], "red", payload)
        self.assertTrue(any(WRITE_AUTH in problem
                            for problem in payload["detail"]["problems"]), payload)
        self.assertEqual(after, before, "仅切换授权时拒绝后整棵隔离目录树发生新增写")

    def test_reindex_default_db_path_error_is_json_red_without_writes(self) -> None:
        self.root.mkdir()
        self.default_db.parent.write_text("not a directory\n", encoding="utf-8")
        argv = ["reindex", "--root", str(self.root), "--db", str(self.default_db)]
        with mock.patch.dict(os.environ, {CUTOVER_AUTH: "1", WRITE_AUTH: "1"}):
            before = snapshot(self.case)
            code, payload = run_page_cli(argv)
            after = snapshot(self.case)
        self.assertEqual(code, 1, payload)
        self.assertEqual(payload["status"], "red", payload)
        self.assertTrue(payload["detail"]["problems"], payload)
        self.assertEqual(after, before, "路径拒绝后整棵隔离目录树发生新增写")

    def test_migrate_archive_path_error_is_json_red_without_writes(self) -> None:
        self.seed_old_db()
        blocker = self.case / "archive-blocker"
        blocker.write_text("not a directory\n", encoding="utf-8")
        archive = blocker / "epoch.ndjson"
        with mock.patch.dict(os.environ, {CUTOVER_AUTH: "1"}):
            self.assert_json_red_without_writes([
                "migrate", "--db", str(self.old_db), "--root", str(self.root),
                "--archive", str(archive),
            ], "档案")

    def test_freeze_archive_path_error_is_json_red_without_writes(self) -> None:
        self.prepare_genesis()
        blocker = self.case / "freeze-archive-blocker"
        blocker.write_text("not a directory\n", encoding="utf-8")
        archive = blocker / "epoch.ndjson"
        with mock.patch.dict(os.environ, {CUTOVER_AUTH: "1"}):
            self.assert_json_red_without_writes([
                "freeze", "--db", str(self.old_db), "--root", str(self.root),
                "--archive", str(archive), "--by", "moc",
            ], "档案")

    def test_retire_old_marker_path_error_is_json_red_without_writes(self) -> None:
        self.prepare_frozen()
        marker = Path(str(self.old_db) + ".retired")
        target = self.case / "marker-target"
        target.write_text("{}\n", encoding="utf-8")
        marker.symlink_to(target)
        with mock.patch.dict(os.environ, {CUTOVER_AUTH: "1"}):
            self.assert_json_red_without_writes([
                "retire-old", "--db", str(self.old_db), "--root", str(self.root),
                "--by", "moc",
            ], "符号链接")

    def test_migrate_ledger_error_is_json_red_without_writes(self) -> None:
        self.seed_old_db()
        message = f"生产库红停未授权写：缺 {WRITE_AUTH}=1"
        with mock.patch("page_ledger.cli.migrate_old_ledger",
                        side_effect=ledgerdb.LedgerError(message)):
            with mock.patch.dict(os.environ, {CUTOVER_AUTH: "1"}):
                payload = self.assert_json_red_without_writes([
                    "migrate", "--db", str(self.old_db), "--root", str(self.root),
                    "--archive", str(self.archive),
                ], WRITE_AUTH)
        self.assertIn(message, payload["detail"]["problems"])

    def test_freeze_ledger_error_is_json_red_without_writes(self) -> None:
        self.prepare_genesis()
        message = f"生产库红停未授权写：缺 {WRITE_AUTH}=1"
        with mock.patch("page_ledger.migrate.freeze",
                        side_effect=ledgerdb.LedgerError(message)):
            with mock.patch.dict(os.environ, {CUTOVER_AUTH: "1"}):
                payload = self.assert_json_red_without_writes([
                    "freeze", "--db", str(self.old_db), "--root", str(self.root),
                    "--archive", str(self.freeze_archive), "--by", "moc",
                ], WRITE_AUTH)
        self.assertIn(message, payload["detail"]["problems"])

    def test_retire_old_ledger_error_is_json_red_without_writes(self) -> None:
        self.prepare_frozen()
        message = f"生产库红停未授权写：缺 {WRITE_AUTH}=1"
        with mock.patch("page_ledger.cli._streams_compare",
                        side_effect=ledgerdb.LedgerError(message)):
            with mock.patch.dict(os.environ, {CUTOVER_AUTH: "1"}):
                payload = self.assert_json_red_without_writes([
                    "retire-old", "--db", str(self.old_db), "--root", str(self.root),
                    "--by", "moc",
                ], WRITE_AUTH)
        self.assertIn(message, payload["detail"]["problems"])

    def test_retire_old_nonempty_root_requires_exact_cutover_auth(self) -> None:
        self.prepare_frozen()
        argv = ["retire-old", "--db", str(self.old_db), "--root", str(self.root),
                "--by", "moc"]
        marker = Path(str(self.old_db) + ".retired")
        self.assert_rejected_without_writes(
            run_page_cli, argv, target_env=CUTOVER_AUTH, other_env=WRITE_AUTH)
        payload = self.assert_authorized_green(
            run_page_cli, argv, target_env=CUTOVER_AUTH, other_env=WRITE_AUTH)
        self.assertEqual(payload["status"], "ok", payload)
        self.assertFalse(payload["detail"]["already_retired"])
        self.assertTrue(marker.is_file())
        self.assertTrue(json.loads(marker.read_text(encoding="utf-8"))["retired"])

    def test_migrate_empty_temp_root_is_exempt_from_cutover_auth(self) -> None:
        self.seed_old_db()
        self.root.mkdir()
        code, payload = run_page_cli([
            "migrate", "--db", str(self.old_db), "--root", str(self.root),
            "--archive", str(self.archive),
        ])
        self.assertEqual(code, 0, payload)
        self.assertEqual(payload["status"], "ok", payload)
        self.assertNotIn(CUTOVER_AUTH, os.environ)
        self.assertNotIn(WRITE_AUTH, os.environ)

    def test_reindex_nondefault_db_is_exempt_from_cutover_auth(self) -> None:
        self.root.mkdir()
        db = self.case / "scratch" / "index.sqlite"
        code, payload = run_page_cli([
            "reindex", "--root", str(self.root), "--db", str(db),
        ])
        self.assertEqual(code, 0, payload)
        self.assertEqual(payload["status"], "ok", payload)
        self.assertTrue(db.is_file())
        self.assertNotIn(CUTOVER_AUTH, os.environ)
        self.assertNotIn(WRITE_AUTH, os.environ)


class LedgerDbWriteAuthorizationMatrix(CliAuthMatrixBase):
    def test_ledgerdb_init_default_db_requires_exact_write_auth(self) -> None:
        self.seed_default_db()
        argv = ["init"]
        self.assert_rejected_without_writes(
            run_ledgerdb_cli, argv, target_env=WRITE_AUTH, other_env=CUTOVER_AUTH)
        payload = self.assert_authorized_green(
            run_ledgerdb_cli, argv, target_env=WRITE_AUTH, other_env=CUTOVER_AUTH)
        self.assertEqual(payload["db"], str(self.default_db))

    def test_ledgerdb_import_default_db_requires_exact_write_auth(self) -> None:
        self.seed_default_db()
        legacy = self.case / "legacy.ndjson"
        legacy.write_text(json.dumps({"commit": "legacy-1", "ts": TS}) + "\n",
                          encoding="utf-8")
        argv = ["import", "--stream", "gate", "--file", str(legacy)]
        self.assert_rejected_without_writes(
            run_ledgerdb_cli, argv, target_env=WRITE_AUTH, other_env=CUTOVER_AUTH)
        payload = self.assert_authorized_green(
            run_ledgerdb_cli, argv, target_env=WRITE_AUTH, other_env=CUTOVER_AUTH)
        self.assertEqual(payload["lines"], 1)
        self.assertEqual(payload["imported"], 1)

    def test_ledgerdb_nondefault_init_is_exempt_from_write_auth(self) -> None:
        db = self.case / "scratch" / "other.sqlite"
        code, payload = run_ledgerdb_cli(["init", "--db", str(db)])
        self.assertEqual(code, 0, payload)
        self.assertEqual(payload["db"], str(db))
        self.assertTrue(db.is_file())
        self.assertNotIn(WRITE_AUTH, os.environ)
        self.assertNotIn(CUTOVER_AUTH, os.environ)


class ReadOnlyAuthorizationMatrix(CliAuthMatrixBase):
    def test_page_ledger_verify_pages_needs_no_authorization(self) -> None:
        self.prepare_frozen()
        code, payload = run_page_cli(["verify-pages", "--root", str(self.root)])
        self.assertEqual(code, 0, payload)
        self.assertEqual(payload["status"], "ok", payload)
        self.assertNotIn(CUTOVER_AUTH, os.environ)
        self.assertNotIn(WRITE_AUTH, os.environ)

    def test_page_ledger_verify_pages_ignores_reindex_write_authorization(self) -> None:
        self.prepare_frozen()
        with mock.patch.dict(os.environ, {CUTOVER_AUTH: "1"}, clear=False):
            os.environ.pop(WRITE_AUTH, None)
            before = snapshot(self.case)
            code, payload = run_page_cli(["verify-pages", "--root", str(self.root)])
            after = snapshot(self.case)
        self.assertEqual(code, 0, payload)
        self.assertEqual(payload["status"], "ok", payload)
        self.assertEqual(after, before, "只读命令不应产生新增写")

    def test_page_ledger_verify_needs_no_authorization(self) -> None:
        self.prepare_frozen()
        code, payload = run_page_cli([
            "verify", "--root", str(self.root), "--db", str(self.old_db),
            "--archive", str(self.archive),
            "--archive", str(self.freeze_archive),
            "--require-checkpoint",
        ])
        self.assertEqual(code, 0, payload)
        self.assertEqual(payload["status"], "ok", payload)
        self.assertNotIn(CUTOVER_AUTH, os.environ)
        self.assertNotIn(WRITE_AUTH, os.environ)

    def test_page_ledger_reconcile_needs_no_write_authorization(self) -> None:
        self.prepare_frozen()
        code, payload = run_page_cli([
            "reconcile", "--root", str(self.root), "--db", str(self.old_db),
            "--archive", str(self.archive),
            "--archive", str(self.freeze_archive),
        ])
        self.assertEqual(code, 0, payload)
        self.assertEqual(payload["status"], "ok", payload)
        self.assertNotIn(CUTOVER_AUTH, os.environ)
        self.assertNotIn(WRITE_AUTH, os.environ)

    def test_page_ledger_work_status_needs_no_authorization(self) -> None:
        self.prepare_frozen()
        code, payload = run_page_cli([
            "work-status", "--root", str(self.root), "--key", "wk:" + "ab" * 32,
        ])
        self.assertEqual(code, 0, payload)
        self.assertEqual(payload["status"], "ok", payload)
        self.assertEqual(payload["detail"]["status"], "none")
        self.assertNotIn(CUTOVER_AUTH, os.environ)
        self.assertNotIn(WRITE_AUTH, os.environ)

    def test_ledgerdb_verify_needs_no_write_authorization(self) -> None:
        self.seed_default_db()
        before = self.default_db.read_bytes()
        code, payload = run_ledgerdb_cli(["verify", "--stream", "gate"])
        self.assertEqual(code, 0, payload)
        self.assertTrue(payload["ok"])
        self.assertEqual(self.default_db.read_bytes(), before)
        self.assertNotIn(CUTOVER_AUTH, os.environ)
        self.assertNotIn(WRITE_AUTH, os.environ)


if __name__ == "__main__":
    unittest.main()

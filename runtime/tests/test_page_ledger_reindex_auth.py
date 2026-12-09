#!/usr/bin/env python3
"""reindex 缺省生产库授权护栏考题（test_page_ledger_reindex_auth）。

只验 reindex：缺省库未授权时在任何写盘前拒绝，绝对／相对／软链／SQLite URI
等价写法均不能绕过；授权后可重建；非缺省临时库保持免授权。测试目录、HOME、
TMPDIR、SIH_LEDGER_DB 与 SIH_LEDGER_HOME 全部隔离在 final-audit/fix-tmp/A25/。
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
from pathlib import Path
from unittest import mock


from page_ledger import cli  # noqa: E402
from page_ledger.fence import AUTH_ENV  # noqa: E402
from page_ledger.index import PageIndex  # noqa: E402
from page_ledger.policy import load_policy  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))

DEFAULT_FIX_TMP = (REPO.parent / "experiments" / "rigs" / "ledger-migration-rehearsal"
                   / "final-audit" / "fix-tmp" / "A25")
FIX_TMP = Path(os.environ.get("SIH_TEST_TMP_ROOT", DEFAULT_FIX_TMP)).expanduser().resolve()


def run_cli(argv: list[str]) -> tuple[int, dict]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = cli.main(argv)
    lines = [line for line in out.getvalue().splitlines() if line.strip()]
    return code, json.loads(lines[-1])


def snapshot(root: Path) -> dict:
    """整棵隔离目录树快照：名称、类型、mtime、文件字节与软链目标。"""
    result = {".": ("dir", root.stat().st_mtime_ns)}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        stat = path.lstat()
        if path.is_symlink():
            result[rel] = ("symlink", os.readlink(path), stat.st_mtime_ns)
        elif path.is_dir():
            result[rel] = ("dir", stat.st_mtime_ns)
        else:
            result[rel] = ("file", stat.st_size, stat.st_mtime_ns, path.read_bytes())
    return result


class ReindexAuthorization(unittest.TestCase):
    def setUp(self) -> None:
        FIX_TMP.mkdir(parents=True, exist_ok=True)
        self.tmp = Path(tempfile.mkdtemp(prefix="reindex-auth-", dir=FIX_TMP))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = self.tmp / "home"
        self.tmpdir = self.tmp / "tmp"
        self.home.mkdir()
        self.tmpdir.mkdir()
        env_patch = mock.patch.dict(os.environ, {
            "SIH_LEDGER_DB": str(self.tmp / "env" / "ledger.sqlite"),
            "SIH_LEDGER_HOME": str(self.tmp / "sih-home"),
            "HOME": str(self.home),
            "TMPDIR": str(self.tmpdir),
        })
        env_patch.start()
        self.addCleanup(env_patch.stop)
        os.environ.pop(AUTH_ENV, None)
        os.environ.pop("SIH_LEDGER_WRITE_AUTHORIZED", None)

        self.root = self.tmp / "ledger"
        self.root.mkdir()
        (self.root / "marker").write_text("keep\n", encoding="utf-8")
        self.default_db = self.tmp / "production" / "ledger.sqlite"
        self.policy = copy.deepcopy(load_policy())
        self.policy["db"]["default_path"] = str(self.default_db)
        policy_patch = mock.patch("page_ledger.cli.load_policy", return_value=self.policy)
        policy_patch.start()
        self.addCleanup(policy_patch.stop)

    def test_01_default_db_unauthorized_rejected_without_writes(self) -> None:
        # 预置真实索引库，快照同时覆盖主库、WAL/SHM 与目录 mtime 的零变化。
        index = PageIndex(self.default_db)
        index.close()
        link = self.tmp / "default-link.sqlite"
        link.symlink_to(self.default_db)
        hardlink = self.tmp / "default-hardlink.sqlite"
        os.link(self.default_db, hardlink)
        relative = os.path.relpath(self.default_db, Path.cwd())
        aliases = {
            "absolute": str(self.default_db),
            "relative": relative,
            "symlink": str(link),
            "hardlink": str(hardlink),
            "uri": self.default_db.as_uri(),
            "uri-localhost": "file://localhost" + str(self.default_db),
            "uri-relative": "file:" + relative,
        }
        for name, alias in aliases.items():
            with self.subTest(alias=name):
                before = snapshot(self.tmp)
                code, payload = run_cli([
                    "reindex", "--root", str(self.root), "--db", alias,
                ])
                after = snapshot(self.tmp)
                self.assertEqual(code, 1, payload)
                self.assertEqual(payload["status"], "red")
                problems = payload["detail"]["problems"]
                self.assertTrue(any("缺省生产库" in problem and AUTH_ENV in problem
                                    for problem in problems), payload)
                self.assertEqual(payload["detail"]["default_db"],
                                 str(self.default_db.resolve(strict=False)))
                self.assertEqual(after, before, "拒绝后整棵隔离目录树发生新增写")

    def test_02_authorized_default_db_can_write(self) -> None:
        for alias in (str(self.default_db), self.default_db.as_uri()):
            with self.subTest(alias=alias), mock.patch.dict(os.environ, {AUTH_ENV: "1"}):
                code, payload = run_cli([
                    "reindex", "--root", str(self.root), "--db", alias,
                ])
                self.assertEqual(code, 0, payload)
                self.assertEqual(payload["status"], "ok")
        self.assertTrue(self.default_db.is_file())
        index = PageIndex(self.default_db)
        try:
            self.assertEqual(index.count(), 0)
        finally:
            index.close()

    def test_03_nondefault_temp_db_needs_no_authorization(self) -> None:
        db = self.tmp / "scratch" / "index.sqlite"
        code, payload = run_cli([
            "reindex", "--root", str(self.root), "--db", str(db),
        ])
        self.assertEqual(code, 0, payload)
        self.assertEqual(payload["status"], "ok")
        self.assertTrue(db.is_file())
        index = PageIndex(db)
        try:
            self.assertEqual(index.count(), 0)
        finally:
            index.close()

    def test_04_nondefault_file_uri_uses_uri_target(self) -> None:
        db = self.tmp / "scratch" / "uri-index.sqlite"
        code, payload = run_cli([
            "reindex", "--root", str(self.root), "--db", db.as_uri(),
        ])
        self.assertEqual(code, 0, payload)
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["detail"]["db"], str(db.resolve(strict=False)))
        self.assertTrue(db.is_file())
        index = PageIndex(db)
        try:
            self.assertEqual(index.count(), 0)
        finally:
            index.close()


if __name__ == "__main__":
    unittest.main()

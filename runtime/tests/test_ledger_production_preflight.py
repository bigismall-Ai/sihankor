#!/usr/bin/env python3
"""生产只读预检单测（test_ledger_production_preflight）——临时夹具上跑五项正例与逐项负例。

夹具＝一份完全合成的旧库（按政策件的 events 列面造表）＋一个最小页根（genesis＋cutover
＋archived 档案）。绝不读 /Users/moc/.sih、不碰生产页根；所有件落在 TemporaryDirectory。
零写核验：正例前后对夹具文件树取 sha 指纹，预检前后逐字相同。

跑法：:

    cd runtime && env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=.:../py:../tools python3 -B \\
      -m unittest tests.test_ledger_production_preflight -v
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))
sys.path.insert(0, str(REPO / "tools"))

import ledgerdb  # noqa: E402
import ledger_production_preflight as pp  # noqa: E402
from page_ledger import writer  # noqa: E402
from page_ledger.migrate import freeze as freeze_old_ledger  # noqa: E402
from page_ledger.migrate import migrate as migrate_old_ledger  # noqa: E402

TS = "2026-12-07T00:00:00Z"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _tree_fingerprint(root: Path) -> dict[str, tuple[int, str]]:
    return {
        str(path.relative_to(root)): (path.stat().st_size, _sha256(path))
        for path in sorted(root.rglob("*")) if path.is_file()
    }


class ProductionPreflightTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_ctx = tempfile.TemporaryDirectory(prefix="prod-preflight-")
        self.addCleanup(self.tmp_ctx.cleanup)
        self.tmp = Path(self.tmp_ctx.name).resolve()
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.db = self.tmp / "ledger.sqlite"
        self.page_root = self.tmp / "pages"
        self.archive_dir = self.tmp / "archive"
        self.env = mock.patch.dict(os.environ, {
            "HOME": str(self.home),
            "TMPDIR": str(self.tmp),
            "SIH_LEDGER_DB": str(self.db),
            "SIH_LEDGER_HOME": str(self.page_root),
            "SIH_DRAWER_ROOT": str(self.tmp / "drawer"),
        }, clear=False)
        self.env.start()
        self.addCleanup(self.env.stop)
        os.environ.pop("SIH_PAGE_LEDGER", None)
        os.environ.pop("SIH_PAGE_LEDGER_READ", None)
        self.addCleanup(self._close_writer_indexes)
        self._make_db()

    def _close_writer_indexes(self) -> None:
        cache = writer._index_cache()
        for _identity, index in list(cache.values()):
            index.close()
        cache.clear()

    # ── 合成旧库＋页根（不读生产、不借别档） ──
    def _make_db(self) -> None:
        policy = ledgerdb.load_policy()
        conn = ledgerdb.connect(self.db, policy)
        try:
            ledgerdb.init_db(conn)
            for stream, count in pp.EXPECTED_B15_COUNTS.items():
                for i in range(count):
                    ledgerdb.append_event(
                        conn, stream, "synthetic_run", f"e-{stream}-{i}",
                        {"ts": TS, "k": i}, ts=TS, origin="legacy",
                        dedup_key=f"{stream}:{i}",
                    )
        finally:
            conn.close()
        self.assertEqual(_sha256(self.db), _sha256(self.db))  # 稳定读一次
        self.sha = _sha256(self.db)
        self.rows = pp.EXPECTED_B15_ROWS

    def _freeze(self) -> None:
        migrate_old_ledger(db_path=self.db, root=self.page_root,
                           archive_path=self.archive_dir / "genesis.ndjson", ts=TS)
        with mock.patch.dict(os.environ, {"SIH_LEDGER_CUTOVER_AUTHORIZED": "1"}):
            freeze_old_ledger(db_path=self.db, root=self.page_root,
                              archive_path=self.archive_dir / "frozen.ndjson",
                              by="moc", ts="2026-12-07T00:00:01Z")
        # cutover 档案挪到页根旁 archive/（本预检的 master 项把 <root>/archive 当候选）
        dest = self.page_root / "archive" / "frozen.ndjson"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes((self.archive_dir / "frozen.ndjson").read_bytes())

    def _run(self, *extra: str) -> tuple[int, dict]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = pp.main(list(extra))
        lines = [line for line in out.getvalue().splitlines() if line.strip()]
        return code, json.loads(lines[-1])

    def _positive_args(self) -> list[str]:
        return ["--sentinel-sha256", self.sha, "--expect-rows", str(self.rows)]

    # ── 正例 ──
    def test_positive_all_five_ok(self) -> None:
        self._freeze()
        before = _tree_fingerprint(self.tmp)
        code, payload = self._run(*self._positive_args())
        after = _tree_fingerprint(self.tmp)
        self.assertEqual(before, after, "预检必须零写：夹具前后逐字节相同")
        self.assertEqual(code, 0, payload)
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["detail"]["failed"], [])
        for name in pp._ITEMS:
            self.assertTrue(payload["detail"]["items"][name]["ok"], name)

    def test_plan_mode_touches_nothing(self) -> None:
        before = _tree_fingerprint(self.tmp)
        code, payload = self._run("--plan")
        after = _tree_fingerprint(self.tmp)
        self.assertEqual(code, 2)
        self.assertEqual(before, after)
        self.assertEqual(payload["status"], "plan")
        self.assertEqual(payload["detail"]["items"], list(pp._ITEMS))

    # ── 逐项负例 ──
    def test_negative_sentinel_sha_mismatch(self) -> None:
        self._freeze()
        code, payload = self._run("--sentinel-sha256", "0" * 64,
                                  "--expect-rows", str(self.rows))
        self.assertEqual(code, 1)
        item = payload["detail"]["items"]["sentinel"]
        self.assertFalse(item["ok"])
        self.assertTrue(any("SHA-256" in p for p in item["problems"]))

    def test_negative_sentinel_row_count(self) -> None:
        self._freeze()
        code, payload = self._run("--sentinel-sha256", self.sha, "--expect-rows", "1")
        self.assertEqual(code, 1)
        item = payload["detail"]["items"]["sentinel"]
        self.assertFalse(item["ok"])
        self.assertTrue(any("总行数" in p for p in item["problems"]))

    def test_negative_sentinel_stream_count(self) -> None:
        self._freeze()
        code, payload = self._run(*self._positive_args(), "--expect-count", "gate=1")
        self.assertEqual(code, 1)
        self.assertFalse(payload["detail"]["items"]["sentinel"]["ok"])

    def test_negative_writer_lock_held(self) -> None:
        self._freeze()
        lock = self.page_root / pp.EMIT_LOCK
        lock.touch()
        import fcntl
        fd = os.open(str(lock), os.O_RDWR)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            code, payload = self._run(*self._positive_args())
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
        self.assertEqual(code, 1)
        item = payload["detail"]["items"]["writer_lock"]
        self.assertFalse(item["ok"])
        self.assertTrue(any("被持有" in p for p in item["problems"]))

    def test_negative_db_holder_nonempty_wal(self) -> None:
        self._freeze()
        wal = Path(str(self.db) + "-wal")
        wal.write_bytes(b"x" * 8)
        before = _tree_fingerprint(self.tmp)
        code, payload = self._run(*self._positive_args())
        after = _tree_fingerprint(self.tmp)
        self.assertEqual(before, after, "预检不许改 WAL")
        self.assertEqual(code, 1)
        item = payload["detail"]["items"]["db_holder"]
        self.assertFalse(item["ok"])
        self.assertTrue(any("WAL 非空" in p for p in item["problems"]))

    def test_negative_db_holder_external_process(self) -> None:
        self._freeze()
        fake = [{"pid": 999999, "command": "other-writer"}]
        with mock.patch.object(pp, "_lsof_holders", return_value=(fake, "")):
            code, payload = self._run(*self._positive_args())
        self.assertEqual(code, 1)
        item = payload["detail"]["items"]["db_holder"]
        self.assertFalse(item["ok"])
        self.assertTrue(any("外部进程" in p for p in item["problems"]))

    def test_negative_db_holder_lsof_unavailable(self) -> None:
        self._freeze()
        with mock.patch.object(pp, "_lsof_holders",
                               return_value=(None, "PATH 里没有 lsof")):
            code, payload = self._run(*self._positive_args())
        self.assertEqual(code, 1)
        self.assertFalse(payload["detail"]["items"]["db_holder"]["ok"])

    def test_negative_page_ledger_broken_page_bytes(self) -> None:
        self._freeze()
        pages = sorted((self.page_root / "pages").glob("*.json"))
        self.assertTrue(pages)
        pages[0].write_text("{ not json", encoding="utf-8")
        code, payload = self._run(*self._positive_args())
        self.assertEqual(code, 1)
        item = payload["detail"]["items"]["page_ledger"]
        self.assertFalse(item["ok"])
        self.assertTrue(item["problems"])

    def test_negative_page_ledger_missing_root(self) -> None:
        code, payload = self._run(*self._positive_args())
        self.assertEqual(code, 1)
        self.assertFalse(payload["detail"]["items"]["page_ledger"]["ok"])

    def test_negative_master_archive_absent(self) -> None:
        self._freeze()
        # 档案是内容寻址的：任一候选同字节即算「在盘」。负例要把**全部**候选改坏
        # （页根旁一份、旧库旁 genesis／frozen 两份同字节副本）——才真的锚悬空。
        for directory in (self.page_root / "archive", self.archive_dir):
            for entry in directory.glob("*.ndjson"):
                entry.write_bytes(b"")
        code, payload = self._run(*self._positive_args())
        self.assertEqual(code, 1)
        item = payload["detail"]["items"]["master"]
        self.assertFalse(item["ok"])
        self.assertTrue(item["problems"])

    # ── 用法错：缺参数、缺 env ──
    def test_usage_missing_db_and_root(self) -> None:
        self.env.stop()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = pp.main([], environ={})
        self.addCleanup(self.env.start)
        self.assertEqual(code, 2)
        payload = json.loads(out.getvalue().splitlines()[-1])
        self.assertEqual(payload["status"], "usage")

    def test_usage_bad_sha(self) -> None:
        code, payload = self._run("--sentinel-sha256", "zz")
        self.assertEqual(code, 2)
        self.assertEqual(payload["status"], "usage")


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""冻结崩溃续做考题：cutover／清单／检查点落盘后索引前三个断点。"""
from __future__ import annotations

import hashlib
import unittest
from unittest import mock

from test_page_ledger_cutover import (
    CutoverBase, POLICY, TS, run_cli,
)
from page_ledger.errors import PageLedgerError
from page_ledger.index import PageIndex
from page_ledger.migrate import cutover_watermarks
from page_ledger.store import PageStore


class FreezeRecovery(CutoverBase):
    def _green(self, archive: str) -> None:
        code, detail = run_cli([
            "verify", "--root", str(self.root), "--db", str(self.old_db),
            "--archive", archive, "--require-checkpoint"])
        self.assertEqual(code, 0, detail)
        code, detail = run_cli([
            "reconcile", "--root", str(self.root), "--db", str(self.old_db),
            "--archive", archive, "--require-checkpoint"])
        self.assertEqual(code, 0, detail)
        self.assertEqual(detail["detail"]["index"]["state"], "ok", detail)
        pages = self.pages()
        self.assertEqual(sum(p["kind"] == "cutover" for p in pages), 1)
        self.assertEqual(sum(p["kind"] == "batch_manifest" for p in pages), 1)
        self.assertGreaterEqual(sum(p["kind"] == "checkpoint" for p in pages), 1)

    def _crash_after_cutover(self) -> str:
        self.seed_genesis()
        archive = str(self.tmp / "recovery" / "epoch.ndjson")
        with mock.patch("page_ledger.migrate.close_batch",
                        side_effect=RuntimeError("crash after cutover")):
            with self.assertRaisesRegex(RuntimeError, "crash after cutover"):
                self.authorized_freeze(archive_path=archive, ts=TS)
        self.assertEqual(sum(p["kind"] == "cutover" for p in self.pages()), 1)
        self.assertEqual(sum(p["kind"] == "batch_manifest" for p in self.pages()), 0)
        return archive

    def test_cutover_then_crash_recovers_and_is_green(self) -> None:
        archive = self._crash_after_cutover()
        cutover_before = next(p for p in self.pages() if p["kind"] == "cutover")
        result = self.authorized_freeze(archive_path=archive, ts=TS)
        self.assertTrue(result["recovered"])
        self.assertIsNotNone(result["manifest"])
        self.assertIsNotNone(result["checkpoint"])
        self.assertEqual(result["cutover"], cutover_before["page_id"])
        self._green(archive)

    def test_manifest_breakpoint_without_checkpoint_recovers(self) -> None:
        archive = self._crash_after_cutover()
        from page_ledger.writer import close_batch
        from page_ledger.migrate import _cutover_kind
        pages = self.pages()
        cutover = next(p for p in pages if p["kind"] == "cutover")
        public = cutover["public"]
        close_batch(
            root=self.root, batch_id=cutover["batch_id"], replay=[{
                "kind": _cutover_kind(POLICY), "entity_key": public["archive_root"],
                "semantic_key": {"archive_root": public["archive_root"]},
                "decision": public, "payload": public, "by": "moc",
                "via": "page_ledger freeze", "batch_id": cutover["batch_id"],
                "ts": TS, "refs": cutover["refs"],
            }], by="moc", via="page_ledger freeze", ts=TS)
        self.assertEqual(sum(p["kind"] == "batch_manifest" for p in self.pages()), 1)
        # 模拟清单落盘后、索引未写的断点：索引只回到 cutover 之前。
        store = PageStore(self.root, policy=POLICY)
        index = PageIndex(store.root / "index.sqlite")
        try:
            kept = tuple(p["page_id"] for p in pages)
            # 只回滚索引派生页；边／引用随页一起回滚，避免制造悬空边夹具。
            index._db().execute(
                "DELETE FROM edges WHERE child NOT IN (?, ?) OR parent NOT IN (?, ?)",
                kept + kept)
            index._db().execute("DELETE FROM refs WHERE page_id NOT IN (?, ?)", kept)
            index._db().execute("DELETE FROM pages WHERE page_id NOT IN (?, ?)", kept)
            index._db().commit()
        finally:
            index.close()
        result = self.authorized_freeze(archive_path=archive, ts=TS)
        self.assertTrue(result["recovered"])
        self.assertIsNotNone(result["checkpoint"])
        self._green(archive)

    def test_checkpoint_breakpoint_before_index_recovers(self) -> None:
        self.seed_genesis()
        archive = str(self.tmp / "recovery" / "epoch.ndjson")
        first = self.authorized_freeze(archive_path=archive, ts=TS)
        pages = self.pages()
        genesis_id = next(p["page_id"] for p in pages if p["kind"] == "genesis")
        store = PageStore(self.root, policy=POLICY)
        index = PageIndex(store.root / "index.sqlite")
        try:
            # 只回滚索引派生页；边／引用随页一起回滚，避免制造悬空边夹具。
            index._db().execute(
                "DELETE FROM edges WHERE child != ? OR parent != ?",
                (genesis_id, genesis_id))
            index._db().execute("DELETE FROM refs WHERE page_id != ?", (genesis_id,))
            index._db().execute("DELETE FROM pages WHERE page_id != ?", (genesis_id,))
            index._db().commit()
        finally:
            index.close()
        result = self.authorized_freeze(archive_path=archive, ts=TS)
        self.assertTrue(result["recovered"])
        self.assertEqual(result["cutover"], first["cutover"])
        self.assertIsNotNone(result["manifest"])
        self.assertIsNotNone(result["checkpoint"])
        self._green(archive)

    @mock.patch.dict("os.environ", {"SIH_LEDGER_CUTOVER_AUTHORIZED": "1"})
    def test_atomic_temp_residue_cleanup_is_audited_and_verify_stays_strict(self) -> None:
        archive = self._crash_after_cutover()
        from page_ledger.cli import _freeze_recovery_expected_pages

        expected = _freeze_recovery_expected_pages(
            self.root, by="moc", via="page_ledger freeze")
        checkpoint_id = next(pid for pid, raw in expected.items()
                             if b'"kind":"checkpoint"' in raw)
        checkpoint_bytes = expected[checkpoint_id]
        name = f".pg-{checkpoint_id[3:]}.json.abcdefgh.tmp"
        residue = self.root / "pages" / name
        partial = checkpoint_bytes[:max(1, len(checkpoint_bytes) // 2)]
        residue.write_bytes(partial)

        # 同名文件在其它页根：本根清理不得越界。
        foreign_pages = self.tmp / "foreign" / "pages"
        foreign_pages.mkdir(parents=True)
        foreign = foreign_pages / name
        foreign.write_bytes(b"foreign-user-file")

        # 普通 verify 仍严格拒写；只有 freeze 入口做受限清理。
        code, detail = run_cli([
            "verify", "--root", str(self.root), "--require-checkpoint"])
        self.assertEqual(code, 1, detail)
        self.assertTrue(any("非页文件" in problem
                            for problem in detail["detail"]["problems"]), detail)

        code, detail = run_cli([
            "freeze", "--db", str(self.old_db), "--root", str(self.root),
            "--by", "moc", "--archive", archive])
        self.assertEqual(code, 0, detail)
        cleanup = detail["detail"]["temp_cleanup"]
        self.assertEqual(cleanup["removed_count"], 1, cleanup)
        self.assertEqual(cleanup["removed"][0]["name"], name)
        self.assertEqual(cleanup["removed"][0]["page_id"], checkpoint_id)
        self.assertEqual(cleanup["removed"][0]["bytes"], len(partial))
        self.assertEqual(cleanup["removed"][0]["sha256"],
                         hashlib.sha256(partial).hexdigest())
        self.assertFalse(residue.exists())
        self.assertEqual(foreign.read_bytes(), b"foreign-user-file")
        self._green(archive)

    @mock.patch.dict("os.environ", {"SIH_LEDGER_CUTOVER_AUTHORIZED": "1"})
    def test_same_name_user_file_directory_and_symlink_are_not_deleted(self) -> None:
        archive = self._crash_after_cutover()
        from page_ledger.cli import _freeze_recovery_expected_pages

        expected = _freeze_recovery_expected_pages(
            self.root, by="moc", via="page_ledger freeze")
        checkpoint_id = next(pid for pid, raw in expected.items()
                             if b'"kind":"checkpoint"' in raw)
        stem = f".pg-{checkpoint_id[3:]}.json."
        user_file = self.root / "pages" / f"{stem}abcdefgh.tmp"
        user_file.write_bytes(b"user-owned")
        directory = self.root / "pages" / f"{stem}ijklmnop.tmp"
        directory.mkdir()
        target = self.tmp / "user-target"
        target.write_bytes(b"symlink-target")
        symlink = self.root / "pages" / f"{stem}qrstuvwx.tmp"
        symlink.symlink_to(target)
        near_match = self.root / "pages" / f"{stem}abc.tmp"
        near_match.write_bytes(b"near-match-user-file")

        code, detail = run_cli([
            "freeze", "--db", str(self.old_db), "--root", str(self.root),
            "--by", "moc", "--archive", archive])
        self.assertEqual(code, 1, detail)
        self.assertEqual(user_file.read_bytes(), b"user-owned")
        self.assertTrue(directory.is_dir())
        self.assertTrue(symlink.is_symlink())
        self.assertEqual(target.read_bytes(), b"symlink-target")
        self.assertEqual(near_match.read_bytes(), b"near-match-user-file")
        cleanup = detail["detail"]["temp_cleanup"]
        self.assertEqual(cleanup["removed_count"], 0, cleanup)
        skipped = {item["name"]: item["reason"] for item in cleanup["skipped"]}
        self.assertEqual(skipped[user_file.name], "bytes_not_expected_page_prefix")
        self.assertEqual(skipped[directory.name], "not_regular_file")
        self.assertEqual(skipped[symlink.name], "not_regular_file")
        self.assertNotIn(near_match.name, skipped)

    def test_pending_filter_keeps_other_batch_and_unrelated_red(self) -> None:
        archive = self._crash_after_cutover()
        cutover = next(p for p in self.pages() if p["kind"] == "cutover")
        batch = cutover["batch_id"]
        problems = [
            f"批 {batch} pending 过期：本次续做要收口的红",
            f"批 {batch}:other pending 过期：前缀相近的其它批红",
            "unrelated red",
        ]
        with mock.patch("page_ledger.cli._verify_problems", return_value=problems):
            with self.assertRaises(PageLedgerError) as caught:
                self.authorized_freeze(archive_path=archive, ts=TS)
        message = str(caught.exception)
        self.assertIn(f"批 {batch}:other pending 过期", message)
        self.assertIn("unrelated red", message)
        self.assertEqual(sum(p["kind"] == "batch_manifest" for p in self.pages()), 0)

    def test_changed_watermarks_refreeze_does_not_bypass_open_batch_red(self) -> None:
        archive = self._crash_after_cutover()
        cutover = next(p for p in self.pages() if p["kind"] == "cutover")
        changed = cutover_watermarks(cutover, POLICY)
        changed["gate"]["rows"] += 1
        pending = f"批 {cutover['batch_id']} pending 过期：旧批未收口"
        with mock.patch("page_ledger.cli._verify_problems", return_value=[pending]), \
                mock.patch("page_ledger.migrate.stream_watermarks", return_value=changed):
            with self.assertRaisesRegex(PageLedgerError, "pending 过期"):
                self.authorized_freeze(archive_path=archive,
                                       ts=TS, refreeze=True)
        self.assertEqual(sum(p["kind"] == "cutover" for p in self.pages()), 1)
        self.assertEqual(sum(p["kind"] == "batch_manifest" for p in self.pages()), 0)

    def test_recovery_final_red_never_returns_ok(self) -> None:
        archive = self._crash_after_cutover()
        cutover = next(p for p in self.pages() if p["kind"] == "cutover")
        pending = f"批 {cutover['batch_id']} pending 过期：本次续做要收口的红"

        def verify_problems(*_args, require_checkpoint=False, **_kwargs):
            if require_checkpoint:
                return ["续做后强制复核红"]
            return [pending]

        with mock.patch("page_ledger.cli._verify_problems",
                        side_effect=verify_problems):
            with self.assertRaisesRegex(PageLedgerError, "续做后仍红"):
                self.authorized_freeze(archive_path=archive, ts=TS)

    def test_complete_refreeze_reuses_real_ids_and_stays_green(self) -> None:
        self.seed_genesis()
        archive = str(self.tmp / "recovery" / "epoch.ndjson")
        first = self.authorized_freeze(archive_path=archive, ts=TS)
        second = self.authorized_freeze(archive_path=archive, ts=TS)
        self.assertTrue(second["reused"])
        self.assertNotIn("recovered", second)
        self.assertEqual(second["manifest"], first["manifest"])
        self.assertEqual(second["checkpoint"], first["checkpoint"])
        self._green(archive)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""切页账后的档案＋页读投影考题（test_page_ledger_read_merge）。

跑法（仓根，串行单文件）：
    python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

临时根优先取 SIH_TEST_TMP_ROOT；缺省落在仓旁 final-audit/fix-tmp 下以本测试
文件命名的子目录。每个用例在临时根内开独占子目录，库、页根、档案均从该目录
派生；调用方环境变量不被覆盖。所有 unlink／rmtree 均先解析目标并断言其属于
本用例临时根，拒绝删除父目录或生产形态路径。
"""
from __future__ import annotations

import copy
import hashlib
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from page_ledger import archive_read
from page_ledger import read as page_read
from page_ledger import writer
from page_ledger.canon import canonical_json
from page_ledger.errors import PageLedgerError
from page_ledger.policy import load_policy
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))


DEFAULT_FIX_TMP = (REPO.parent / "experiments" / "rigs" / "ledger-migration-rehearsal"
                   / "final-audit" / "fix-tmp" / Path(__file__).name)
FIX_TMP = Path(os.environ.get("SIH_TEST_TMP_ROOT", DEFAULT_FIX_TMP)).expanduser().resolve()


class ReadMergeBase(unittest.TestCase):
    """隔离夹具：每个用例独占临时根内的一个子目录。"""

    def setUp(self) -> None:
        FIX_TMP.mkdir(parents=True, exist_ok=True)
        self.case_root = Path(
            tempfile.mkdtemp(prefix="read-merge-", dir=FIX_TMP)
        ).resolve()
        self.addCleanup(self._cleanup_case_root)
        self.db = self.case_root / "fence.sqlite"
        self.root = self.case_root / "home"
        self.base = self.case_root
        self.base.mkdir(parents=True, exist_ok=True)
        for suffix in ("", "-wal", "-shm", "-journal"):
            self._unlink_owned(Path(str(self.db) + suffix))
        self._rmtree_owned(self.root)
        self._rmtree_owned(self.base / "archive")
        self.policy = copy.deepcopy(load_policy())
        self.policy["db"]["default_path"] = str(self.db)
        # 本考题只扫描自己临时库旁的 archive；不得继承跑批器的 SIH_LEDGER_DB。
        self.policy["db"].pop("path_env", None)
        self.archive = self.base / "archive" / "epoch-test.ndjson"
        self.ts = "2026-12-06T00:00:00Z"

    def _owned_target(self, target: Path) -> Path:
        """把清理目标解析并限制在本用例独占临时根内。"""
        resolved = Path(target).expanduser().resolve()
        protected = {
            self.case_root.parent,
            FIX_TMP,
            REPO,
            Path.home().resolve(),
            Path(resolved.anchor),
        }
        if resolved in protected or ".sih" in resolved.parts:
            raise AssertionError(f"拒绝删除父目录或生产形态路径: {resolved}")
        try:
            resolved.relative_to(self.case_root)
        except ValueError as exc:
            raise AssertionError(
                f"拒绝删除本用例临时根外的路径: {resolved}"
            ) from exc
        return resolved

    def _unlink_owned(self, target: Path) -> None:
        self._owned_target(target).unlink(missing_ok=True)

    def _rmtree_owned(self, target: Path) -> None:
        shutil.rmtree(self._owned_target(target), ignore_errors=True)

    def _cleanup_case_root(self) -> None:
        self._rmtree_owned(self.case_root)

    def _gate_payload(self, commit: str, *, ts: str | None = None) -> dict:
        payload = {
            "commit": commit,
            "dirty": False,
            "gates": {"自检": "ok"},
            "gates_sha": "gs-" + commit,
        }
        if ts is not None:
            payload["ts"] = ts
        return payload

    def _record_hash(self, stream: str, seq: int) -> str:
        return hashlib.sha256(f"{stream}:{seq}".encode("utf-8")).hexdigest()

    def _archive_record(self, seq: int, commit: str) -> dict:
        return {
            "stream": "gate",
            "seq": seq,
            "kind": "gate_run",
            "entity_key": commit,
            "payload": self._gate_payload(commit, ts=self.ts),
            "ts": self.ts,
            "origin": "legacy",
            "hash": self._record_hash("gate", seq),
        }

    def _archive_bytes(self, records: list[dict]) -> bytes:
        return "".join(canonical_json(row) + "\n" for row in records).encode("utf-8")

    def _emit_genesis(self, archive_root: str, archive_count: int) -> dict:
        public = {
            "archive_root": archive_root,
            "archive_page_count": archive_count,
            "ledger_version": "page-v1",
            "created_at": self.ts,
        }
        return writer.emit(
            root=self.root,
            kind="genesis",
            entity_key=archive_root,
            semantic_key={"archive_root": archive_root},
            decision={
                "archive_root": archive_root,
                "archive_page_count": archive_count,
            },
            payload=public,
            parents=[],
            refs=[f"archive:{archive_root}"],
            by="moc",
            via="test-read-merge",
            batch_id="batch:control",
            ts=self.ts,
            policy=self.policy,
        )

    def _emit_cutover(self, archive_root: str, archive_count: int,
                      *, max_seq: int = 2,
                      stream_max_seq: dict[str, int] | None = None,
                      last_hashes: dict[str, str] | None = None,
                      watermark_overrides: dict[str, dict] | None = None,
                      omit_watermark_field: tuple[str, str] | None = None) -> dict:
        maxima = {"gate": max_seq, "lease": 0, "taskbook-runs": 0}
        if stream_max_seq is not None:
            maxima.update(stream_max_seq)
        genesis_hash = str(self.policy["chain"]["genesis"])
        last_hashes = last_hashes or {}
        watermarks = [
            {
                "stream": "gate",
                "rows": maxima["gate"],
                "legacy_rows": maxima["gate"],
                "max_seq": maxima["gate"],
                "last_hash": last_hashes.get("gate", genesis_hash),
            },
            {
                "stream": "lease",
                "rows": maxima["lease"],
                "legacy_rows": maxima["lease"],
                "max_seq": maxima["lease"],
                "last_hash": last_hashes.get("lease", genesis_hash),
            },
            {
                "stream": "taskbook-runs",
                "rows": maxima["taskbook-runs"],
                "legacy_rows": maxima["taskbook-runs"],
                "max_seq": maxima["taskbook-runs"],
                "last_hash": last_hashes.get("taskbook-runs", genesis_hash),
            },
        ]
        if watermark_overrides is not None:
            for entry in watermarks:
                entry.update(watermark_overrides.get(entry["stream"], {}))
        if omit_watermark_field is not None:
            stream, key = omit_watermark_field
            for entry in watermarks:
                if entry["stream"] == stream:
                    entry.pop(key, None)
        public = {
            "archive_root": archive_root,
            "archive_page_count": archive_count,
            "frozen_at": self.ts,
            "watermarks": watermarks,
        }
        return writer.emit(
            root=self.root,
            kind="cutover",
            entity_key=archive_root,
            semantic_key={"archive_root": archive_root},
            decision=dict(public),
            payload=public,
            parents=None,
            refs=[f"archive:{archive_root}"],
            by="moc",
            via="test-read-merge",
            batch_id="batch:cutover:test",
            ts=self.ts,
            policy=self.policy,
        )

    def _emit_gate(self, commit: str, parent: str, *, ts: str) -> dict:
        public = self._gate_payload(commit)
        return writer.emit(
            root=self.root,
            kind="gate_run",
            entity_key=commit,
            semantic_key={"commit": commit, "gates_sha": public["gates_sha"]},
            decision={"dirty": public["dirty"], "gates": public["gates"]},
            payload=public,
            parents=[parent],
            refs=[f"commit:{commit}", f"gates_sha:{public['gates_sha']}"],
            by="gate",
            via="test-read-merge",
            batch_id="batch:test",
            ts=ts,
            policy=self.policy,
        )

    def _lease_public(self, event: str) -> dict:
        return {
            "lease_id": "lease-merge",
            "event": event,
            "branch": "law/a2-lease",
            "base_commit": "base-lease",
            "holder": "moc",
            "run_id": "run-merge",
        }

    def _lease_archive_record(self, seq: int, event: str, *, worktree: str,
                              sealed_at: str, ts: str | None = None) -> dict:
        payload = self._lease_public(event)
        payload.update({"worktree": worktree, "sealed_at": sealed_at,
                        "ts": ts or self.ts})
        return {
            "stream": "lease",
            "seq": seq,
            "kind": "lease_event",
            "entity_key": "lease-merge",
            "payload": payload,
            "ts": payload["ts"],
            "origin": "legacy",
            "hash": self._record_hash("lease", seq),
        }

    def _emit_lease(self, event: str, parent: str, *, worktree: str,
                    sealed_at: str, ts: str) -> dict:
        public = self._lease_public(event)
        return writer.emit(
            root=self.root,
            kind="lease_event",
            entity_key="lease-merge",
            semantic_key={"lease_id": public["lease_id"], "event": event},
            decision={"lease_id": public["lease_id"], "event": event,
                      "branch": public["branch"], "base_commit": public["base_commit"]},
            payload=public,
            parents=[parent],
            refs=["lease:lease-merge", f"page:{parent}"],
            by="lease",
            via="test-read-merge",
            batch_id="batch:lease:lease-merge",
            ts=ts,
            policy=self.policy,
            ops={"worktree": worktree, "sealed_at": sealed_at},
        )

    def _run_public(self, event: str) -> dict:
        return {
            "run_id": "run-merge",
            "event": event,
            "branch": "law/a2-run",
            "spec_sha256": "spec-sha-run",
            "backend": "test-backend",
            "seat": "A2",
        }

    def _run_archive_record(self, seq: int, event: str, *, spec_path: str,
                            worktree: str, output_file: str, session_pid: int,
                            model: str | None = None,
                            model_snapshot: str | None = None,
                            ts: str | None = None) -> dict:
        payload = self._run_public(event)
        payload.update({
            "spec_path": spec_path,
            "worktree": worktree,
            "output_file": output_file,
            "session_pid": session_pid,
            "ts": ts or self.ts,
        })
        if model is not None:
            payload["model"] = model
        if model_snapshot is not None:
            payload["model_snapshot"] = model_snapshot
        return {
            "stream": "taskbook-runs",
            "seq": seq,
            "kind": "taskbook_run",
            "entity_key": "run-merge",
            "payload": payload,
            "ts": payload["ts"],
            "origin": "legacy",
            "hash": self._record_hash("taskbook-runs", seq),
        }

    def _emit_run(self, event: str, parent: str, *, spec_path: str,
                  worktree: str, output_file: str, session_pid: int,
                  model: str | None = None, model_snapshot: str | None = None,
                  ts: str) -> dict:
        public = self._run_public(event)
        ops = {
            "spec_path": spec_path,
            "worktree": worktree,
            "output_file": output_file,
            "session_pid": session_pid,
        }
        if model is not None:
            ops["model"] = model
        if model_snapshot is not None:
            ops["model_snapshot"] = model_snapshot
        return writer.emit(
            root=self.root,
            kind="taskbook_run",
            entity_key="run-merge",
            semantic_key={"run_id": public["run_id"], "event": event},
            decision={"run_id": public["run_id"], "event": event},
            payload=public,
            parents=[parent],
            refs=[f"run:{public['run_id']}", f"page:{parent}"],
            by="taskbook",
            via="test-read-merge",
            batch_id="batch:run:run-merge",
            ts=ts,
            policy=self.policy,
            ops=ops,
        )

    def _seed_merge(self, *, write_archive: bool = True,
                    body: bytes | None = None,
                    archive_count_delta: int = 0,
                    watermark_overrides: dict[str, dict] | None = None,
                    omit_watermark_field: tuple[str, str] | None = None) -> tuple[str, dict]:
        records = [
            self._archive_record(1, "archive-1"),
            self._archive_record(2, "archive-2"),
            self._archive_record(3, "over-watermark"),
        ]
        if body is None:
            body = self._archive_bytes(records)
        archive_root = "ar:" + hashlib.sha256(body).hexdigest()
        if write_archive:
            self.archive.parent.mkdir(parents=True, exist_ok=True)
            self.archive.write_bytes(body)
        archive_count = len(body.splitlines()) + archive_count_delta
        genesis = self._emit_genesis(archive_root, archive_count)
        cutover = self._emit_cutover(
            archive_root, archive_count, max_seq=2,
            last_hashes={"gate": records[1]["hash"]},
            watermark_overrides=watermark_overrides,
            omit_watermark_field=omit_watermark_field,
        )
        first = self._emit_gate("page-1", cutover["page_id"],
                                ts="2026-12-06T00:01:00Z")
        self._emit_gate("page-2", first["page_id"], ts="2026-12-06T00:02:00Z")
        return archive_root, genesis


class ReadMergeFlow(ReadMergeBase):
    """档案＋页合并、水位边界、失败关闭与零页回退。"""

    def test_01_archive_rows_then_page_rows_in_order(self) -> None:
        self._seed_merge()
        rows = page_read.rows_if_available(self.root, "gate", policy=self.policy)
        self.assertIsNotNone(rows)
        self.assertEqual(
            [row["commit"] for row in rows],
            ["archive-1", "archive-2", "page-1", "page-2"],
        )
        self.assertEqual(rows[0]["ts"], self.ts)
        self.assertNotIn("seq", rows[0])
        self.assertNotIn("payload", rows[0])

    def test_02_seq_equal_to_max_seq_stays_in_archive(self) -> None:
        self._seed_merge()
        rows = page_read.rows_if_available(self.root, "gate", policy=self.policy)
        self.assertEqual(rows[1]["commit"], "archive-2")
        self.assertNotIn("over-watermark", [row["commit"] for row in rows])

    def test_03_missing_archive_is_red(self) -> None:
        self._seed_merge(write_archive=False)
        with self.assertRaises(PageLedgerError) as caught:
            page_read.rows_if_available(self.root, "gate", policy=self.policy)
        self.assertIn("档案", str(caught.exception))

    def test_04_malformed_archive_is_red(self) -> None:
        self._seed_merge(body=b"{not-json}\n")
        with self.assertRaises(PageLedgerError) as caught:
            page_read.rows_if_available(self.root, "gate", policy=self.policy)
        self.assertIn("档案", str(caught.exception))
        self.assertIn("解析", str(caught.exception))

    def test_05_zero_pages_returns_none_without_cutover_or_archive(self) -> None:
        record = self._archive_record(1, "archive-1")
        body = self._archive_bytes([record])
        archive_root = "ar:" + hashlib.sha256(body).hexdigest()
        self._emit_genesis(archive_root, 1)
        self.assertIsNone(
            page_read.rows_if_available(self.root, "gate", policy=self.policy)
        )

    def test_06_lease_archive_and_page_merge_with_ops(self) -> None:
        records = [
            self._lease_archive_record(1, "renewed", worktree="wt-archive",
                                       sealed_at=self.ts),
            self._lease_archive_record(2, "returned", worktree="wt-over-watermark",
                                       sealed_at=self.ts),
        ]
        body = self._archive_bytes(records)
        archive_root = "ar:" + hashlib.sha256(body).hexdigest()
        self.archive.parent.mkdir(parents=True, exist_ok=True)
        self.archive.write_bytes(body)
        self._emit_genesis(archive_root, len(records))
        cutover = self._emit_cutover(
            archive_root, len(records), max_seq=0,
            stream_max_seq={"lease": 1},
            last_hashes={"lease": records[0]["hash"]},
        )
        page_ts = "2026-12-06T00:01:00Z"
        self._emit_lease("returned", cutover["page_id"], worktree="wt-page",
                         sealed_at=page_ts, ts=page_ts)

        rows = page_read.rows_if_available(self.root, "lease", policy=self.policy)
        self.assertIsNotNone(rows)
        self.assertEqual(rows, [
            {
                **self._lease_public("renewed"),
                "ts": self.ts,
                "worktree": "wt-archive",
                "sealed_at": self.ts,
            },
            {
                **self._lease_public("returned"),
                "ts": page_ts,
                "worktree": "wt-page",
                "sealed_at": page_ts,
            },
        ])

    def test_07_taskbook_archive_and_page_merge_with_ops(self) -> None:
        records = [
            self._run_archive_record(
                1, "dispatched", spec_path="spec/archive.md", worktree="wt-archive",
                output_file="out/archive.md", session_pid=101,
                model="model-archive", model_snapshot="snap-archive",
            ),
            self._run_archive_record(
                2, "merged", spec_path="spec/over.md", worktree="wt-over-watermark",
                output_file="out/over.md", session_pid=102,
            ),
        ]
        body = self._archive_bytes(records)
        archive_root = "ar:" + hashlib.sha256(body).hexdigest()
        self.archive.parent.mkdir(parents=True, exist_ok=True)
        self.archive.write_bytes(body)
        self._emit_genesis(archive_root, len(records))
        cutover = self._emit_cutover(
            archive_root, len(records), max_seq=0,
            stream_max_seq={"taskbook-runs": 1},
            last_hashes={"taskbook-runs": records[0]["hash"]},
        )
        page_ts = "2026-12-06T00:02:00Z"
        self._emit_run(
            "merged", cutover["page_id"], spec_path="spec/page.md",
            worktree="wt-page", output_file="out/page.md", session_pid=202,
            model="model-page", ts=page_ts,
        )

        rows = page_read.rows_if_available(
            self.root, "taskbook-runs", policy=self.policy,
        )
        self.assertIsNotNone(rows)
        self.assertEqual(rows, [
            {
                **self._run_public("dispatched"),
                "ts": self.ts,
                "spec_path": "spec/archive.md",
                "worktree": "wt-archive",
                "output_file": "out/archive.md",
                "session_pid": 101,
                "model": "model-archive",
                "model_snapshot": "snap-archive",
            },
            {
                **self._run_public("merged"),
                "ts": page_ts,
                "spec_path": "spec/page.md",
                "worktree": "wt-page",
                "output_file": "out/page.md",
                "session_pid": 202,
                "model": "model-page",
            },
        ])

    def test_08_duplicate_archive_seq_is_red(self) -> None:
        record = self._lease_archive_record(
            1, "renewed", worktree="wt-archive", sealed_at=self.ts,
        )
        body = self._archive_bytes([record, copy.deepcopy(record)])
        archive_root = "ar:" + hashlib.sha256(body).hexdigest()
        self.archive.parent.mkdir(parents=True, exist_ok=True)
        self.archive.write_bytes(body)
        self._emit_genesis(archive_root, 2)
        cutover = self._emit_cutover(
            archive_root, 2, max_seq=0, stream_max_seq={"lease": 1},
            last_hashes={"lease": record["hash"]},
        )
        self._emit_lease("returned", cutover["page_id"], worktree="wt-page",
                         sealed_at=self.ts, ts="2026-12-06T00:01:00Z")

        with self.assertRaises(PageLedgerError) as caught:
            page_read.rows_if_available(self.root, "lease", policy=self.policy)
        self.assertIn("seq 重复", str(caught.exception))

    def test_09_non_object_archive_line_is_red(self) -> None:
        self._seed_merge(body=b"[]\n")
        with self.assertRaises(PageLedgerError) as caught:
            page_read.rows_if_available(self.root, "gate", policy=self.policy)
        self.assertIn("不是对象", str(caught.exception))

    def test_10_non_utf8_archive_is_red(self) -> None:
        self._seed_merge(body=b"\xff\n")
        with self.assertRaises(PageLedgerError) as caught:
            page_read.rows_if_available(self.root, "gate", policy=self.policy)
        self.assertIn("不是 UTF-8", str(caught.exception))

    def test_11_archive_hash_mismatch_is_red(self) -> None:
        self._seed_merge()
        self.archive.write_bytes(self.archive.read_bytes() + b"tamper\n")
        with self.assertRaises(PageLedgerError) as caught:
            page_read.rows_if_available(self.root, "gate", policy=self.policy)
        self.assertIn("哈希不符", str(caught.exception))

    def test_12_archive_count_mismatch_is_red(self) -> None:
        self._seed_merge(archive_count_delta=1)
        with self.assertRaises(PageLedgerError) as caught:
            page_read.rows_if_available(self.root, "gate", policy=self.policy)
        self.assertIn("档案行数不符", str(caught.exception))

    def test_13_archive_watermark_rows_mismatch_is_red(self) -> None:
        self._seed_merge(watermark_overrides={"gate": {"rows": 3}})
        with self.assertRaises(PageLedgerError) as caught:
            page_read.rows_if_available(self.root, "gate", policy=self.policy)
        self.assertIn("档案水位不符", str(caught.exception))
        self.assertIn("rows", str(caught.exception))

    def test_14_archive_watermark_max_seq_mismatch_is_red(self) -> None:
        self._seed_merge(watermark_overrides={"gate": {"max_seq": 4}})
        with self.assertRaises(PageLedgerError) as caught:
            page_read.rows_if_available(self.root, "gate", policy=self.policy)
        self.assertIn("档案水位不符", str(caught.exception))
        self.assertIn("max_seq", str(caught.exception))

    def test_15_archive_watermark_last_hash_mismatch_is_red(self) -> None:
        self._seed_merge(
            watermark_overrides={"gate": {"last_hash": "f" * 64}},
        )
        with self.assertRaises(PageLedgerError) as caught:
            page_read.rows_if_available(self.root, "gate", policy=self.policy)
        self.assertIn("档案水位不符", str(caught.exception))
        self.assertIn("last_hash", str(caught.exception))

    def test_16_missing_watermark_field_is_red(self) -> None:
        self._seed_merge(omit_watermark_field=("gate", "max_seq"))
        with self.assertRaises(PageLedgerError) as caught:
            page_read.rows_if_available(self.root, "gate", policy=self.policy)
        self.assertIn("cutover 水位页不合规", str(caught.exception))
        self.assertIn("max_seq", str(caught.exception))

    def test_17_zero_pages_without_cutover_returns_none_even_with_bad_archive_contract(self) -> None:
        record = self._archive_record(1, "archive-1")
        body = self._archive_bytes([record])
        archive_root = "ar:" + hashlib.sha256(body).hexdigest()
        self._emit_genesis(archive_root, 99)
        self.assertIsNone(
            page_read.rows_if_available(self.root, "gate", policy=self.policy)
        )

    def test_18_archive_record_hash_missing_is_red(self) -> None:
        records = [
            self._archive_record(1, "archive-1"),
            self._archive_record(2, "archive-2"),
            self._archive_record(3, "over-watermark"),
        ]
        records[0].pop("hash")
        self._seed_merge(body=self._archive_bytes(records))
        with self.assertRaises(PageLedgerError) as caught:
            page_read.rows_if_available(self.root, "gate", policy=self.policy)
        self.assertIn("hash 坏", str(caught.exception))

    def test_19_archive_watermark_legacy_rows_mismatch_is_red(self) -> None:
        self._seed_merge(watermark_overrides={"gate": {"legacy_rows": 1}})
        with self.assertRaises(PageLedgerError) as caught:
            page_read.rows_if_available(self.root, "gate", policy=self.policy)
        self.assertIn("档案水位不符", str(caught.exception))
        self.assertIn("legacy_rows 水位 1 / 档案 2", str(caught.exception))

    def test_20_archive_candidate_scan_os_error_is_red(self) -> None:
        self._seed_merge()
        with mock.patch(
            "page_ledger.archive_read._candidate_paths",
            side_effect=PermissionError("scan denied"),
        ):
            with self.assertRaises(PageLedgerError) as caught:
                page_read.rows_if_available(self.root, "gate", policy=self.policy)
        self.assertIn("档案候选面不可读", str(caught.exception))
        self.assertIsInstance(caught.exception.__cause__, PermissionError)

    def test_21_archive_permission_error_is_not_skipped(self) -> None:
        self._seed_merge()
        unreadable = self.archive.parent / "a-unreadable.ndjson"
        unreadable.write_bytes(b"unreadable candidate\n")
        original_read_bytes = archive_read._read_candidate_bytes

        def read_bytes(path: Path) -> bytes:
            if path == unreadable:
                raise PermissionError("read denied")
            return original_read_bytes(path)

        with mock.patch.object(
            archive_read, "_read_candidate_bytes", autospec=True,
            side_effect=read_bytes,
        ):
            with self.assertRaises(PageLedgerError) as caught:
                page_read.rows_if_available(self.root, "gate", policy=self.policy)
        self.assertIn("档案不可读", str(caught.exception))
        self.assertIsInstance(caught.exception.__cause__, PermissionError)

    def test_22_archive_truncated_read_is_red(self) -> None:
        self._seed_merge()
        original_read_bytes = archive_read._read_candidate_bytes

        def truncated_read_bytes(path: Path) -> bytes:
            body = original_read_bytes(path)
            if path == self.archive:
                return body[:body.index(b"\n") + 1]
            return body

        with mock.patch.object(
            archive_read, "_read_candidate_bytes", autospec=True,
            side_effect=truncated_read_bytes,
        ):
            with self.assertRaises(PageLedgerError) as caught:
                page_read.rows_if_available(self.root, "gate", policy=self.policy)
        self.assertIn("档案缺席或哈希不符", str(caught.exception))

    def test_23_zero_pages_without_cutover_does_not_scan_or_read_archive(self) -> None:
        record = self._archive_record(1, "archive-1")
        body = self._archive_bytes([record])
        archive_root = "ar:" + hashlib.sha256(body).hexdigest()
        self._emit_genesis(archive_root, 1)
        with mock.patch(
            "page_ledger.archive_read._candidate_paths",
            side_effect=AssertionError("zero-page fallback must not scan archives"),
        ):
            self.assertIsNone(
                page_read.rows_if_available(self.root, "gate", policy=self.policy)
            )

    def test_24_archive_symlink_candidate_is_rejected_without_following(self) -> None:
        self._seed_merge()
        target = self.base / "symlink-target.ndjson"
        self.archive.replace(target)
        self.archive.symlink_to(target)
        with mock.patch.object(
            archive_read, "_read_candidate_bytes",
            side_effect=AssertionError("symlink candidate must not be read"),
        ) as read_candidate:
            with self.assertRaises(PageLedgerError) as caught:
                page_read.rows_if_available(self.root, "gate", policy=self.policy)
        self.assertIn("符号链接", str(caught.exception))
        self.assertIn("普通文件", str(caught.exception))
        read_candidate.assert_not_called()

    def test_25_archive_directory_candidate_is_rejected(self) -> None:
        self._seed_merge()
        directory_candidate = self.archive.parent / "a-directory.ndjson"
        directory_candidate.mkdir()
        with self.assertRaises(PageLedgerError) as caught:
            page_read.rows_if_available(self.root, "gate", policy=self.policy)
        self.assertIn("目录", str(caught.exception))
        self.assertIn("普通文件", str(caught.exception))

    def test_26_archive_special_file_candidate_is_rejected(self) -> None:
        self._seed_merge()
        special_candidate = self.archive.parent / "a-special.ndjson"
        os.mkfifo(special_candidate)
        with mock.patch.object(
            archive_read, "_read_candidate_bytes",
            side_effect=AssertionError("special candidate must not be read"),
        ) as read_candidate:
            with self.assertRaises(PageLedgerError) as caught:
                page_read.rows_if_available(self.root, "gate", policy=self.policy)
        self.assertIn("特殊文件", str(caught.exception))
        self.assertIn("普通文件", str(caught.exception))
        read_candidate.assert_not_called()

    def test_27_legal_plain_archive_still_passes(self) -> None:
        self._seed_merge()
        self.assertFalse(self.archive.is_symlink())
        rows = page_read.rows_if_available(self.root, "gate", policy=self.policy)
        self.assertIsNotNone(rows)
        self.assertEqual(
            [row["commit"] for row in rows],
            ["archive-1", "archive-2", "page-1", "page-2"],
        )

    def test_28_zero_pages_without_cutover_returns_none_with_symlink_archive_candidate(self) -> None:
        record = self._archive_record(1, "archive-1")
        body = self._archive_bytes([record])
        archive_root = "ar:" + hashlib.sha256(body).hexdigest()
        self._emit_genesis(archive_root, 1)
        self.archive.parent.mkdir(parents=True, exist_ok=True)
        target = self.base / "zero-page-target.ndjson"
        target.write_bytes(body)
        self.archive.symlink_to(target)
        with mock.patch(
            "page_ledger.archive_read._candidate_paths",
            side_effect=AssertionError("zero-page fallback must not scan archives"),
        ) as scan_candidates:
            self.assertIsNone(
                page_read.rows_if_available(self.root, "gate", policy=self.policy)
            )
        scan_candidates.assert_not_called()

    def test_29_candidate_swapped_to_fifo_before_open_is_rejected(self) -> None:
        self._seed_merge()
        original_open = archive_read.os.open

        def swap_then_open(path, flags, *args, **kwargs):
            if Path(path) == self.archive:
                self._unlink_owned(self.archive)
                os.mkfifo(self.archive)
                self.assertTrue(
                    flags & getattr(os, "O_NONBLOCK", 0),
                    "候选可能已换成 FIFO，open 必须带 O_NONBLOCK 以防阻塞",
                )
            return original_open(path, flags, *args, **kwargs)

        with mock.patch.object(archive_read.os, "open", side_effect=swap_then_open):
            with self.assertRaises(PageLedgerError) as caught:
                page_read.rows_if_available(self.root, "gate", policy=self.policy)
        self.assertIn("特殊文件", str(caught.exception))
        self.assertIn("普通文件", str(caught.exception))

    def test_30_archive_only_streams_remain_readable_after_old_db_retire(self) -> None:
        gate_record = self._archive_record(1, "archive-only-gate")
        lease_record = self._lease_archive_record(
            1, "sealed", worktree="wt-archive-only", sealed_at=self.ts,
        )
        run_record = self._run_archive_record(
            1, "dispatched", spec_path="spec/archive-only.md",
            worktree="wt-archive-only", output_file="out/archive-only.md",
            session_pid=303,
        )
        records = [gate_record, lease_record, run_record]
        body = self._archive_bytes(records)
        archive_root = "ar:" + hashlib.sha256(body).hexdigest()
        self.archive.parent.mkdir(parents=True, exist_ok=True)
        self.archive.write_bytes(body)
        self._emit_genesis(archive_root, len(records))
        self._emit_cutover(
            archive_root, len(records), max_seq=0,
            stream_max_seq={"gate": 1, "lease": 1, "taskbook-runs": 1},
            last_hashes={
                "gate": gate_record["hash"],
                "lease": lease_record["hash"],
                "taskbook-runs": run_record["hash"],
            },
        )
        Path(str(self.db) + ".retired").write_text(
            '{"retired": true}\n', encoding="utf-8",
        )
        self.assertTrue(page_read.is_retired(self.db))

        expected = {
            "gate": [gate_record["payload"]],
            "lease": [lease_record["payload"]],
            "taskbook-runs": [run_record["payload"]],
        }
        for stream, expected_rows in expected.items():
            with self.subTest(stream=stream):
                self.assertFalse(page_read.stream_has_pages(self.root, stream))
                rows = page_read.rows_if_available(
                    self.root, stream, policy=self.policy,
                )
                self.assertIsNotNone(rows)
                self.assertEqual(rows, expected_rows)


if __name__ == "__main__":
    unittest.main()

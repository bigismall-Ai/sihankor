#!/usr/bin/env python3
"""archive_read 水位属性回归（test_page_ledger_archive_read_properties）——A70。

固定种子生成多组合法档案／cutover，逐流独立复算 ``rows``、``legacy_rows``、
``max_seq``、``last_hash``，再走生产 ``archive_rows_for_stream`` 核对
``seq <= max_seq`` 投影。负例覆盖水位边界、缺字段／缺流／坏形、档案缺席、
行数不符及 legacy_rows 不符；另证零页回退不扫描档案、有页时缺席档案必须红。

跑法（串行单文件；调用方须先隔离 SIH_LEDGER_DB／SIH_LEDGER_HOME／HOME／TMPDIR）：
    env PYTHONPATH=.:../py python3 -m unittest discover -s tests \
        -p 'test_page_ledger_archive_read_properties.py' -v

所有页均由生产 ``writer.emit`` 落盘；不替换内部字段、不 monkeypatch 生产函数。
"""
from __future__ import annotations

import copy
import hashlib
import os
import random
import shutil
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

from page_ledger import archive_read, migrate, writer  # noqa: E402
from page_ledger.canon import canonical_json  # noqa: E402
from page_ledger.errors import PageLedgerError  # noqa: E402
from page_ledger.policy import load_policy  # noqa: E402
from page_ledger.read import (  # noqa: E402
    is_retired,
    rows_if_available,
    stream_has_pages,
)

STREAMS = ("gate", "lease", "taskbook-runs")
KINDS = {"gate": "gate_run", "lease": "lease_event",
         "taskbook-runs": "taskbook_run"}
SEEDS = (0xA70, 1, 2, 3, 5, 8, 13, 21, 34, 55, 89, 144)
TS = "2026-12-06T00:00:00Z"
VIA = "test_page_ledger_archive_read_properties"


class ArchiveReadWatermarkProperties(unittest.TestCase):
    def setUp(self) -> None:
        self.db = Path(os.environ["SIH_LEDGER_DB"]).resolve()
        self.root = Path(os.environ["SIH_LEDGER_HOME"]).resolve()
        self.base = self.db.parent
        self.archive = self.base / "archive" / "epoch-a70.ndjson"
        self.addCleanup(self._cleanup_case_paths)
        self.policy = copy.deepcopy(load_policy())
        # 显式旧库路径与政策缺省库分开，避免任何生产缺省库写授权歧义。
        self.policy["db"]["default_path"] = str(
            self.base / "policy-default" / "ledger.sqlite")
        self._reset_case()

    def _reset_case(self) -> None:
        self.base.mkdir(parents=True, exist_ok=True)
        for suffix in ("", "-wal", "-shm", "-journal"):
            Path(str(self.db) + suffix).unlink(missing_ok=True)
        shutil.rmtree(self.root, ignore_errors=True)
        shutil.rmtree(self.base / "archive", ignore_errors=True)

    def _cleanup_case_paths(self) -> None:
        """只清本考题在环境库同目录下创建的两个确切路径。"""
        base = self.db.parent.resolve()
        targets = (
            (base / "archive", "archive"),
            (base / "zero-page-target.ndjson", "zero-page-target.ndjson"),
        )
        for target, expected_name in targets:
            resolved = Path(target).expanduser().resolve()
            if resolved.parent != base or resolved.name != expected_name:
                raise AssertionError(f"拒绝清理环境库目录外的路径: {resolved}")
            if expected_name == "archive":
                shutil.rmtree(resolved, ignore_errors=True)
            else:
                resolved.unlink(missing_ok=True)

    def _payload(self, stream: str, seq: int, case: str) -> dict:
        tag = f"{case}-{stream}-{seq}"
        if stream == "gate":
            return {"commit": f"commit-{tag}", "dirty": False,
                    "gates": {"自检": "ok"}, "gates_sha": f"gs-{tag}",
                    "ts": TS}
        if stream == "lease":
            return {"lease_id": f"lease-{tag}", "event": "renewed",
                    "branch": "law/a70", "base_commit": f"base-{tag}",
                    "holder": "moc", "run_id": f"run-{tag}", "ts": TS,
                    "worktree": f"wt-{tag}", "sealed_at": TS}
        return {"run_id": f"run-{tag}", "event": "dispatched",
                "branch": "law/a70", "spec_sha256": f"spec-{tag}",
                "backend": "test-backend", "seat": "A70", "ts": TS,
                "spec_path": f"spec/{tag}.md", "worktree": f"wt-{tag}",
                "output_file": f"out/{tag}.md", "session_pid": 7000 + seq}

    def _record(self, stream: str, seq: int, origin: str, case: str) -> dict:
        payload = self._payload(stream, seq, case)
        return {
            "stream": stream,
            "seq": seq,
            "kind": KINDS[stream],
            "entity_key": f"entity-{case}-{stream}-{seq}",
            "payload": payload,
            "ts": TS,
            "origin": origin,
            "hash": hashlib.sha256(
                f"{case}:{stream}:{seq}".encode("utf-8")).hexdigest(),
        }

    def _body(self, records: list[dict]) -> bytes:
        ordered = sorted(records, key=lambda row: (row["stream"], row["seq"]))
        return "".join(canonical_json(row) + "\n" for row in ordered).encode("utf-8")

    def _expected_marks(self, records: list[dict],
                        max_seqs: dict[str, int]) -> dict[str, dict]:
        marks: dict[str, dict] = {}
        for stream in STREAMS:
            selected = sorted(
                (row for row in records
                 if row["stream"] == stream and row["seq"] <= max_seqs[stream]),
                key=lambda row: row["seq"],
            )
            marks[stream] = {
                "stream": stream,
                "rows": len(selected),
                "legacy_rows": sum(row["origin"] == "legacy" for row in selected),
                "max_seq": selected[-1]["seq"] if selected else 0,
                "last_hash": (selected[-1]["hash"] if selected
                              else self.policy["chain"]["genesis"]),
            }
        return marks

    def _emit_genesis(self, archive_root: str, archive_count: int) -> dict:
        public = {"archive_root": archive_root,
                  "archive_page_count": archive_count,
                  "ledger_version": "page-v1", "created_at": TS}
        return writer.emit(
            root=self.root, kind="genesis", entity_key=archive_root,
            semantic_key={"archive_root": archive_root},
            decision={"archive_root": archive_root,
                      "archive_page_count": archive_count},
            payload=public, parents=[], refs=[f"archive:{archive_root}"],
            by="moc", via=VIA, batch_id="batch:control", ts=TS,
            policy=self.policy,
        )

    def _seed(self, records: list[dict], max_seqs: dict[str, int], *,
              body: bytes | None = None, write_archive: bool = True,
              archive_count: int | None = None,
              mutate_marks=None) -> tuple[dict, dict[str, dict], bytes]:
        if body is None:
            body = self._body(records)
        archive_root = "ar:" + hashlib.sha256(body).hexdigest()
        if write_archive:
            self.archive.parent.mkdir(parents=True, exist_ok=True)
            self.archive.write_bytes(body)
        count = len(body.splitlines()) if archive_count is None else archive_count
        marks = self._expected_marks(records, max_seqs)
        if mutate_marks is not None:
            mutate_marks(marks)
        self._emit_genesis(archive_root, count)
        public = {"archive_root": archive_root, "archive_page_count": count,
                  "frozen_at": TS,
                  "watermarks": [marks[stream] for stream in STREAMS
                                 if stream in marks]}
        cutover = writer.emit(
            root=self.root, kind="cutover", entity_key=archive_root,
            semantic_key={"archive_root": archive_root},
            decision=dict(public), payload=public, parents=None,
            refs=[f"archive:{archive_root}"], by="moc", via=VIA,
            batch_id="batch:cutover:a70", ts=TS, policy=self.policy,
        )
        return cutover, marks, body

    def _emit_gate_page(self, parent: str, commit: str) -> dict:
        payload = {"commit": commit, "dirty": False,
                   "gates": {"自检": "ok"}, "gates_sha": f"gs-{commit}"}
        return writer.emit(
            root=self.root, kind="gate_run", entity_key=commit,
            semantic_key={"commit": commit, "gates_sha": payload["gates_sha"]},
            decision={"dirty": False, "gates": payload["gates"]},
            payload=payload, parents=[parent],
            refs=[f"commit:{commit}", f"gates_sha:{payload['gates_sha']}"],
            by="gate", via=VIA, batch_id="batch:gate:a70", ts=TS,
            policy=self.policy,
        )

    def _assert_read_error(self, fragment: str) -> None:
        with self.assertRaises(PageLedgerError) as caught:
            archive_read.archive_rows_for_stream(
                self.root, "gate", policy=self.policy)
        self.assertIn(fragment, str(caught.exception))

    def test_fixed_seed_multi_archive_cutover_properties(self) -> None:
        for seed in SEEDS:
            with self.subTest(seed=seed):
                self._reset_case()
                rng = random.Random(seed)
                case = f"seed-{seed}"
                records: list[dict] = []
                max_seqs: dict[str, int] = {}
                for stream_index, stream in enumerate(STREAMS):
                    count = rng.randint(0, 6)
                    seqs = sorted(rng.sample(range(1, 13), count))
                    for seq in seqs:
                        records.append(self._record(
                            stream, seq, rng.choice(("legacy", "live")), case))
                    if not seqs:
                        max_seqs[stream] = 0
                    elif (seed + stream_index) % 3 == 0:
                        max_seqs[stream] = max(seqs)
                    elif (seed + stream_index) % 3 == 1:
                        max_seqs[stream] = 0
                    else:
                        max_seqs[stream] = rng.choice(seqs)

                cutover, marks, _body = self._seed(records, max_seqs)
                expected_marks = {
                    stream: {key: value for key, value in mark.items()
                             if key != "stream"}
                    for stream, mark in marks.items()
                }
                self.assertEqual(
                    migrate.cutover_watermarks(cutover, self.policy),
                    expected_marks)
                for stream in STREAMS:
                    expected = sorted(
                        (row for row in records
                         if row["stream"] == stream
                         and row["seq"] <= max_seqs[stream]),
                        key=lambda row: row["seq"],
                    )
                    actual = archive_read.archive_rows_for_stream(
                        self.root, stream, policy=self.policy)
                    self.assertEqual(actual, [row["payload"] for row in expected])
                    self.assertTrue(all(row["seq"] <= max_seqs[stream]
                                        for row in expected))
                    self.assertEqual(
                        marks[stream]["legacy_rows"],
                        sum(row["origin"] == "legacy" for row in expected),
                    )

    def test_boundary_equal_is_included_and_greater_is_excluded(self) -> None:
        records = [self._record("gate", seq, "legacy", "boundary")
                   for seq in (1, 2, 3)]
        for max_seq, expected_seqs in ((0, []), (1, [1]), (2, [1, 2]), (3, [1, 2, 3])):
            with self.subTest(max_seq=max_seq):
                self._reset_case()
                self._seed(records, {"gate": max_seq, "lease": 0,
                                     "taskbook-runs": 0})
                rows = archive_read.archive_rows_for_stream(
                    self.root, "gate", policy=self.policy)
                self.assertEqual(
                    [row["commit"] for row in rows],
                    [f"commit-boundary-gate-{seq}" for seq in expected_seqs],
                )

    def test_legacy_rows_is_recomputed_only_inside_watermark(self) -> None:
        records = [
            self._record("gate", 1, "legacy", "legacy-count"),
            self._record("gate", 2, "live", "legacy-count"),
            self._record("gate", 3, "legacy", "legacy-count"),
        ]
        max_seqs = {"gate": 2, "lease": 0, "taskbook-runs": 0}
        cutover, marks, _body = self._seed(records, max_seqs)
        self.assertEqual(marks["gate"]["legacy_rows"], 1)
        self.assertEqual(
            migrate.cutover_watermarks(cutover, self.policy)["gate"]["legacy_rows"], 1)
        self.assertEqual(
            len(archive_read.archive_rows_for_stream(
                self.root, "gate", policy=self.policy)),
            2,
        )

    def test_each_watermark_value_mismatch_fails_closed(self) -> None:
        records = [
            self._record("gate", 1, "legacy", "mismatch"),
            self._record("gate", 2, "live", "mismatch"),
            self._record("gate", 3, "legacy", "mismatch"),
        ]
        max_seqs = {"gate": 2, "lease": 0, "taskbook-runs": 0}
        mutations = {
            "rows": lambda marks: marks["gate"].update(rows=3),
            "legacy_rows": lambda marks: marks["gate"].update(legacy_rows=2),
            "max_seq": lambda marks: marks["gate"].update(max_seq=4),
            "last_hash": lambda marks: marks["gate"].update(last_hash="f" * 64),
        }
        for key, mutate in mutations.items():
            with self.subTest(key=key):
                self._reset_case()
                self._seed(records, max_seqs, mutate_marks=mutate)
                self._assert_read_error(key)

    def test_missing_watermark_field_stream_and_bad_shape_fail_closed(self) -> None:
        records = [self._record("gate", 1, "legacy", "shape")]
        max_seqs = {"gate": 1, "lease": 0, "taskbook-runs": 0}

        def missing_field(marks):
            marks["gate"].pop("max_seq")

        def missing_stream(marks):
            marks.pop("lease")

        def bad_type(marks):
            marks["gate"]["rows"] = True

        def extra_key(marks):
            marks["gate"]["unexpected"] = 1

        cases = (("max_seq", missing_field), ("缺流", missing_stream),
                 ("rows", bad_type), ("多键", extra_key))
        for fragment, mutate in cases:
            with self.subTest(fragment=fragment):
                self._reset_case()
                self._seed(records, max_seqs, mutate_marks=mutate)
                self._assert_read_error(fragment)

    def test_missing_archive_and_count_mismatch_fail_closed(self) -> None:
        records = [self._record("gate", 1, "legacy", "missing")]
        max_seqs = {"gate": 1, "lease": 0, "taskbook-runs": 0}
        with self.subTest(case="missing archive"):
            self._reset_case()
            cutover, _marks, _body = self._seed(
                records, max_seqs, write_archive=False)
            self._emit_gate_page(cutover["page_id"], "active-page")
            with self.assertRaises(PageLedgerError) as caught:
                rows_if_available(self.root, "gate", policy=self.policy)
            self.assertIn("档案缺席", str(caught.exception))
        with self.subTest(case="count mismatch"):
            self._reset_case()
            self._seed(records, max_seqs, archive_count=2)
            self._assert_read_error("档案行数不符")

    def test_bad_archive_shapes_fail_closed(self) -> None:
        baseline = [self._record("gate", seq, "legacy", "bad-archive")
                    for seq in (1, 2, 3)]
        max_seqs = {"gate": 2, "lease": 0, "taskbook-runs": 0}
        bad_seq = copy.deepcopy(baseline)
        bad_seq[0]["seq"] = True
        bad_payload = copy.deepcopy(baseline)
        bad_payload[0]["payload"] = []
        missing_hash = copy.deepcopy(baseline)
        missing_hash[0].pop("hash")
        over_bad_payload = copy.deepcopy(baseline)
        over_bad_payload[2]["payload"] = []
        cases = (
            ("bad json", b"{not-json}\n", "JSON 坏"),
            ("non object", b"[]\n", "不是对象"),
            ("bad seq", self._body(bad_seq), "seq 坏"),
            ("bad payload", self._body(bad_payload), "payload 不是对象"),
            ("missing hash", self._body(missing_hash), "hash 坏"),
            ("over-watermark bad payload", self._body(over_bad_payload),
             "payload 不是对象"),
        )
        for name, body, fragment in cases:
            with self.subTest(case=name):
                self._reset_case()
                self._seed(baseline, max_seqs, body=body)
                self._assert_read_error(fragment)

    def test_all_archive_rows_validate_before_watermark_projection(self) -> None:
        baseline = [self._record("gate", seq, "legacy", "all-row-shape")
                    for seq in (1, 2, 3)]
        max_seqs = {"gate": 2, "lease": 0, "taskbook-runs": 0}

        def raw_body(records: list[dict]) -> bytes:
            return "".join(canonical_json(row) + "\n"
                           for row in records).encode("utf-8")

        cases: list[tuple[str, bytes, str]] = []
        for key in ("stream", "seq", "kind", "entity_key", "payload",
                    "ts", "origin", "hash"):
            bad = copy.deepcopy(baseline)
            bad[2].pop(key)
            cases.append((f"over-watermark missing {key}", raw_body(bad),
                          f"{key} 坏"))

        bad_values = {
            "stream": 7,
            "seq": True,
            "kind": [],
            "entity_key": 7,
            "payload": [],
            "ts": None,
            "origin": 7,
            "hash": [],
            "prev_hash": [],
            "legacy_line": True,
            "dedup_key": 7,
            "recovery_generation": True,
        }
        for key, value in bad_values.items():
            bad = copy.deepcopy(baseline)
            bad[2][key] = value
            fragment = ("payload 不是对象" if key == "payload"
                        else f"{key} 坏")
            cases.append((f"over-watermark bad {key}", raw_body(bad), fragment))

        for name, body, fragment in cases:
            with self.subTest(case=name):
                self._reset_case()
                self._seed(baseline, max_seqs, body=body)
                self._assert_read_error(fragment)

        other_stream = self._record("lease", 1, "legacy", "all-row-shape")
        records = baseline + [other_stream]
        for name, payload, fragment in (
                ("other stream over-watermark bad payload", [], "payload 不是对象"),
                ("other stream over-watermark missing ops", {}, "缺操作字段")):
            with self.subTest(case=name):
                bad = copy.deepcopy(records)
                bad[-1]["payload"] = payload
                self._reset_case()
                self._seed(records, max_seqs, body=raw_body(bad))
                self._assert_read_error(fragment)

    def test_zero_page_fallback_does_not_scan_bad_archive(self) -> None:
        records = [self._record("gate", 1, "legacy", "zero-page")]
        body = self._body(records)
        archive_root = "ar:" + hashlib.sha256(body).hexdigest()
        # 无 cutover 的影子期才允许零页回退；档案候选即使不合规也不应被扫描。
        self._emit_genesis(archive_root, 99)
        self.archive.parent.mkdir(parents=True, exist_ok=True)
        target = self.base / "zero-page-target.ndjson"
        target.write_bytes(body)
        self.archive.symlink_to(target)
        self.assertIsNone(rows_if_available(self.root, "gate", policy=self.policy))
        self.assertIsNone(rows_if_available(
            self.base / "absent-root", "gate", policy=self.policy))

    def test_archive_only_streams_remain_readable_after_old_db_retire(self) -> None:
        records = [
            self._record(stream, 1, "legacy", "archive-only-retire")
            for stream in STREAMS
        ]
        self._seed(records, {stream: 1 for stream in STREAMS})
        Path(str(self.db) + ".retired").write_text(
            '{"retired": true}\n', encoding="utf-8",
        )
        self.assertTrue(is_retired(self.db))

        expected = {record["stream"]: record["payload"] for record in records}
        for stream in STREAMS:
            with self.subTest(stream=stream):
                self.assertFalse(stream_has_pages(
                    self.root, stream, policy=self.policy,
                ))
                rows = rows_if_available(self.root, stream, policy=self.policy)
                self.assertIsNotNone(rows)
                self.assertEqual(rows, [expected[stream]])

    def test_active_page_merges_archive_then_page_rows(self) -> None:
        records = [self._record("gate", seq, "legacy", "merge")
                   for seq in (1, 2, 3)]
        cutover, _marks, _body = self._seed(
            records, {"gate": 2, "lease": 0, "taskbook-runs": 0})
        self._emit_gate_page(cutover["page_id"], "active-page")
        rows = rows_if_available(self.root, "gate", policy=self.policy)
        self.assertIsNotNone(rows)
        self.assertEqual(
            [row["commit"] for row in rows],
            ["commit-merge-gate-1", "commit-merge-gate-2", "active-page"],
        )


if __name__ == "__main__":
    unittest.main()

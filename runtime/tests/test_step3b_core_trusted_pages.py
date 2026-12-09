#!/usr/bin/env python3
"""Trusted-page serialization and checkpoint evidence for step3B closeout."""
from __future__ import annotations

import ast
import json
import os
import sqlite3
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

WORKSPACE = Path(__file__).resolve().parents[3]

from governance_integration.contracts import (  # noqa: E402
    NATIVE_PAGE_SCHEMA,
    CommittedPage,
)
from governance_ledger import Event  # noqa: E402
from governance_ledger import Ledger  # noqa: E402
from governance_recovery import RecoveryProtocol  # noqa: E402
from governance_recovery.markers import load_markers  # noqa: E402
from governance_replica.freeze import (  # noqa: E402
    CHECKPOINT_SCOPE,
    LedgerControlLedger,
)
from governance_replica.pages import (  # noqa: E402
    decode_event_page,
    event_payload,
    serialize_event_page,
)
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
PY_DIR = PATHS.get("toolkit_devices")


FIX_TMP = (
    WORKSPACE
    / "experiments"
    / "rigs"
    / "redesign-2026-12-05"
    / "fix-tmp"
    / "R14-hygiene"
    / "test_step3b_core_trusted_pages.py"
    / "A-R4"
)


def _temporary_root(prefix: str) -> tuple[Path, tempfile.TemporaryDirectory[str]]:
    root = Path(os.environ.get("SIH_LEDGER_HOME", str(FIX_TMP)))
    root.mkdir(parents=True, exist_ok=True)
    temporary = tempfile.TemporaryDirectory(prefix=prefix, dir=root)
    return Path(temporary.name), temporary


def _split_v2_page(page_bytes: bytes) -> tuple[dict[str, object], bytes]:
    magic = b"sihankor-event-page/v2\x00"
    if not page_bytes.startswith(magic):
        raise AssertionError("not a native v2 event page")
    header_start = len(magic) + 8
    header_length = struct.unpack(">Q", page_bytes[len(magic):header_start])[0]
    header_end = header_start + header_length
    header = json.loads(page_bytes[header_start:header_end].decode("utf-8"))
    return header, page_bytes[header_end:]


class Step3BCoreTrustedPageTests(unittest.TestCase):
    def committed_page(self, raw: bytes) -> tuple[CommittedPage, Event]:
        mutable_content = {"z": 1, "a": 2}
        event = Event(
            stream="stream-A",
            seq=1,
            op_id="op-trusted-page",
            actor="tester",
            device="device-A",
            auth_ref=None,
            expected_version=None,
            content=mutable_content,
            parents=(),
            event_class="synthetic",
            time="2026-12-06T00:00:00Z",
            event_type="test.trusted",
        )
        page = CommittedPage(
            schema_version=NATIVE_PAGE_SCHEMA,
            device_id=event.device,
            local_seq=1,
            stream=event.stream,
            seq=event.seq,
            op_id=event.op_id,
            event_type=event.event_type,
            actor=event.actor,
            event_class=event.event_class,
            auth_ref=event.auth_ref,
            expected_version=event.expected_version,
            parents=(),
            time=event.time,
            object_key=event.object_key,
            state="COMMITTED",
            external=False,
            target_op_id=None,
            source_anchor=None,
            resolution=None,
            content_type="json",
            content=raw,
        )
        return page, event

    def test_trusted_page_uses_persisted_bytes_after_event_content_mutation(self) -> None:
        raw = b'{ "z": 1, "a": 2 }'
        page, event = self.committed_page(raw)

        event.content["z"] = 999

        self.assertEqual(event_payload(page), (raw, "json"))
        self.assertEqual(serialize_event_page(page), page.page_bytes)
        header, payload = _split_v2_page(serialize_event_page(page))
        self.assertEqual(header["content_type"], "json")
        self.assertEqual(header["content_length"], len(raw))
        self.assertEqual(payload, raw)

    def test_legacy_v1_event_entry_remains_available(self) -> None:
        event = Event(
            stream="stream-A",
            seq=1,
            op_id="op-v1",
            actor="tester",
            device="device-A",
            auth_ref=None,
            expected_version=None,
            content=b"\x00\xffv1",
            parents=(),
            event_class="synthetic",
            time="2026-12-06T00:00:00Z",
        )

        page_bytes = serialize_event_page(event)

        self.assertTrue(page_bytes.startswith(b"sihankor-event-page/v1\x00"))
        self.assertEqual(decode_event_page(page_bytes)["payload_bytes"], b"\x00\xffv1")

    def test_untrusted_page_lookalike_is_rejected(self) -> None:
        page, _event = self.committed_page(b'{"value":1}')
        forged = SimpleNamespace(**vars(page))

        with self.assertRaises(TypeError):
            event_payload(forged)
        with self.assertRaises(TypeError):
            serialize_event_page(forged)


class Step3BCoreCheckpointEvidenceTests(unittest.TestCase):
    def test_i5_marker_path_only_allows_checkpoint_ref_reference(self) -> None:
        package = REPO / "py" / "governance_recovery"
        forbidden_calls = {"append_checkpoint", "read_checkpoint"}
        for path in package.glob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    if isinstance(node.func, ast.Attribute):
                        name = node.func.attr
                    elif isinstance(node.func, ast.Name):
                        name = node.func.id
                    else:
                        name = ""
                    self.assertNotIn(name, forbidden_calls, str(path))
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    modules = []
                    if isinstance(node, ast.Import):
                        modules = [alias.name for alias in node.names]
                    elif node.module is not None:
                        modules = [node.module]
                    self.assertFalse(
                        any(
                            module in {
                                "governance_replica.freeze",
                                "governance_integration.device_controller",
                            }
                            for module in modules
                        ),
                        str(path),
                    )

        root, temporary = _temporary_root("core-i5-ref-")
        self.addCleanup(temporary.cleanup)
        source = root / "generations" / "g0"
        for relative in ("pages", "index", "locks", "markers"):
            (source / relative).mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(source / "main.db")
        try:
            connection.execute(
                "CREATE TABLE governance (id INTEGER PRIMARY KEY, value TEXT)"
            )
            connection.execute("INSERT INTO governance(value) VALUES ('kept')")
            connection.commit()
        finally:
            connection.close()
        (source / "pages" / "p1.ndjson").write_text(
            json.dumps({"page_id": "p1", "parents": [], "value": "kept"}) + "\n",
            encoding="utf-8",
        )
        connection = sqlite3.connect(source / "index" / "index.db")
        try:
            connection.execute("CREATE TABLE projection (id INTEGER PRIMARY KEY)")
            connection.commit()
        finally:
            connection.close()
        (source / "locks" / "lock.json").write_text(
            json.dumps({"state": "released", "holder": None}) + "\n",
            encoding="utf-8",
        )
        (source / "markers" / "old.ndjson").write_text(
            json.dumps({"seq": 1, "state": "OLD", "actor": "archive"}) + "\n",
            encoding="utf-8",
        )
        (root / "ACTIVE").write_text("generations/g0\n", encoding="utf-8")

        protocol = RecoveryProtocol(root)
        actors = {
            "preparer": "alice",
            "approver": "bob",
            "switcher": "carol",
            "verifier": "dave",
            "closer": "erin",
        }
        self.assertTrue(
            protocol.begin(
                source_active="generations/g0", round_id="r1", actors=actors
            ).ok
        )
        self.assertTrue(protocol.backup("r1").ok)
        self.assertTrue(protocol.stage("r1").ok)
        self.assertTrue(protocol.authorize_switch("r1", approvals=["bob"]).ok)

        markers, errors = load_markers(root, "r1")
        self.assertFalse(errors)
        self.assertTrue(markers)
        for marker in markers:
            details = marker.get("details", {})
            self.assertIsInstance(details, dict)
            checkpoint_keys = {
                key for key in details if "checkpoint" in key.lower()
            }
            self.assertLessEqual(checkpoint_keys, {"checkpoint_ref"})
            self.assertNotIn("inventory_ref", details)
            self.assertNotIn("checkpoint_ref_json", details)
            self.assertNotIn("through_local_seq", details)

    def test_checkpoint_ref_is_idempotent_and_conflict_safe_across_restart(self) -> None:
        root, temporary = _temporary_root("core-checkpoint-restart-")
        self.addCleanup(temporary.cleanup)
        database = root / "ledger.sqlite"
        checkpoint = {
            "checkpoint_ref": {
                "copy_id": "copy-A",
                "source_id": "device-A",
                "local_id": "checkpoint-restart-1",
            },
            "device_id": "device-A",
            "scope": CHECKPOINT_SCOPE,
            "through_local_seq": 7,
            "inventory_ref": {
                "copy_id": "copy-A",
                "source_id": "device-A",
                "local_id": "inventory-restart-1",
            },
        }

        ledger = Ledger(database, writer_id="device-A", stream_id="stream-A")
        try:
            control = LedgerControlLedger(ledger)
            first = control.append_checkpoint(checkpoint)
            self.assertTrue(first["accepted"], first)
        finally:
            ledger.close()

        ledger = Ledger(database, writer_id="device-A", stream_id="stream-A")
        self.addCleanup(ledger.close)
        control = LedgerControlLedger(ledger)
        replay = control.append_checkpoint(checkpoint)
        self.assertTrue(replay["accepted"], replay)
        self.assertEqual(replay["reason_code"], "idempotent_replay")
        self.assertEqual(replay["control_seq"], first["control_seq"])
        self.assertEqual(replay["created_at"], first["created_at"])

        conflict = control.append_checkpoint(
            dict(checkpoint, through_local_seq=8)
        )
        self.assertIs(conflict["accepted"], False)
        self.assertEqual(conflict["reason_code"], "checkpoint_ref_conflict")

        stored = control.read_checkpoint(checkpoint["checkpoint_ref"], "device-A")
        self.assertEqual(stored["through_local_seq"], 7)
        self.assertEqual(stored["control_seq"], first["control_seq"])
        self.assertEqual(stored["created_at"], first["created_at"])
        connection = ledger.connect_readonly()
        try:
            count = connection.execute(
                "SELECT COUNT(*) FROM ledger_control WHERE action = 'checkpoint'"
            ).fetchone()[0]
        finally:
            connection.close()
        self.assertEqual(count, 1)


if __name__ == "__main__":
    unittest.main()

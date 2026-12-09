from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from governance_recovery import RecoveryProtocol, read_active, verify_generation
from governance_recovery.markers import append_marker, load_markers


ACTORS = {
    "preparer": "alice",
    "approver": "bob",
    "switcher": "carol",
    "verifier": "dave",
    "closer": "erin",
}


class GovernanceRecoveryTests(unittest.TestCase):
    def make_root(
        self,
        *,
        wal: bytes = b"",
        shm: bytes = b"stale-shm",
        corrupt_index: bool = False,
        unknown: bool = False,
        lock_state: str = "released",
        lock_holder: str | None = None,
    ) -> Path:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        source = root / "generations" / "g0"
        for relative in ("pages", "index", "locks", "markers"):
            (source / relative).mkdir(parents=True, exist_ok=True)

        connection = sqlite3.connect(source / "main.db")
        connection.execute("CREATE TABLE governance (id INTEGER PRIMARY KEY, value TEXT)")
        connection.execute("INSERT INTO governance(value) VALUES ('kept')")
        connection.commit()
        connection.close()
        (source / "main.db-wal").write_bytes(wal)
        (source / "main.db-shm").write_bytes(shm)
        (source / "pages" / "p1.ndjson").write_text(
            json.dumps({"page_id": "p1", "parents": [], "value": "kept"}) + "\n",
            encoding="utf-8",
        )
        if corrupt_index:
            (source / "index" / "index.db").write_bytes(b"not-a-sqlite-index")
        else:
            connection = sqlite3.connect(source / "index" / "index.db")
            connection.execute("CREATE TABLE projection (id INTEGER PRIMARY KEY)")
            connection.commit()
            connection.close()
        (source / "locks" / "lock.json").write_text(
            json.dumps({"state": lock_state, "holder": lock_holder}) + "\n",
            encoding="utf-8",
        )
        (source / "markers" / "old.ndjson").write_text(
            json.dumps({"seq": 1, "state": "OLD", "actor": "archive"}) + "\n",
            encoding="utf-8",
        )
        if unknown:
            (source / "mystery.bin").write_bytes(b"do-not-guess")
        (root / "ACTIVE").write_text("generations/g0\n", encoding="utf-8")
        return root

    @staticmethod
    def snapshot_tree(root: Path) -> dict[str, bytes]:
        return {
            path.relative_to(root).as_posix(): path.read_bytes()
            for path in sorted(root.rglob("*"))
            if path.is_file()
        }

    @staticmethod
    def marker_states(root: Path, round_id: str = "r1") -> list[str]:
        markers, errors = load_markers(root, round_id)
        if errors:
            raise AssertionError(errors)
        return [marker["state"] for marker in markers]

    def begin(self, root: Path, *, actors: dict[str, str] | None = None):
        return RecoveryProtocol(root).begin(
            source_active="generations/g0",
            round_id="r1",
            actors=actors or ACTORS,
        )

    def advance_to_auth(self, root: Path) -> RecoveryProtocol:
        protocol = RecoveryProtocol(root)
        self.assertTrue(self.begin(root).ok)
        self.assertTrue(protocol.backup("r1").ok)
        self.assertTrue(protocol.stage("r1").ok)
        self.assertTrue(
            protocol.authorize_switch("r1", approvals=["bob"]).ok
        )
        return protocol

    def advance_to_accept(self, root: Path) -> RecoveryProtocol:
        protocol = self.advance_to_auth(root)
        self.assertTrue(protocol.switch("r1").ok)
        return protocol

    @staticmethod
    def call_for_state(protocol: RecoveryProtocol, state: str):
        if state == "BACKUP_INTENT":
            return protocol.begin(
                source_active="generations/g0", round_id="r1", actors=ACTORS
            )
        if state == "BACKUP_COMPLETE":
            return protocol.backup("r1")
        if state == "STAGING_VERIFIED":
            return protocol.stage("r1")
        if state == "SWITCH_AUTHORIZED":
            return protocol.authorize_switch("r1", approvals=["bob"])
        if state in {"SWITCH_INTENT", "SWITCH_COMMITTED"}:
            return protocol.switch("r1")
        if state == "ACCEPTED":
            return protocol.accept("r1", verifier="dave")
        if state == "CLOSED":
            return protocol.close("r1", closer="erin")
        raise AssertionError(state)

    def test_normal_full_state_machine_and_byte_verification(self):
        root = self.make_root()
        old_scene = self.snapshot_tree(root / "generations" / "g0")
        protocol = RecoveryProtocol(root)

        begun = protocol.begin(
            source_active="generations/g0", round_id="r1", actors=ACTORS
        )
        self.assertTrue(begun.ok)
        self.assertEqual(begun.state, "BACKUP_INTENT")
        backup = protocol.backup("r1")
        self.assertTrue(backup.ok, backup.reason)
        self.assertTrue(Path(backup.manifest_path).is_file())
        staged = protocol.stage("r1")
        self.assertTrue(staged.ok, staged.reason)
        self.assertEqual(staged.gen_id, "r1-candidate")
        self.assertEqual(verify_generation(root, staged.gen_id), [])
        authorized = protocol.authorize_switch("r1", approvals=["bob"])
        self.assertTrue(authorized.ok, authorized.reason)
        switched = protocol.switch("r1")
        self.assertTrue(switched.ok, switched.reason)
        self.assertTrue(switched.committed)
        self.assertFalse(switched.uncertain)
        self.assertEqual(read_active(root), "generations/r1-candidate")
        accepted = protocol.accept("r1", verifier="dave")
        self.assertTrue(accepted.ok, accepted.reason)
        closed = protocol.close("r1", closer="erin")
        self.assertTrue(closed.ok, closed.reason)

        self.assertEqual(
            self.marker_states(root),
            [
                "BACKUP_INTENT",
                "BACKUP_COMPLETE",
                "STAGING_VERIFIED",
                "SWITCH_AUTHORIZED",
                "SWITCH_INTENT",
                "SWITCH_COMMITTED",
                "ACCEPTED",
                "CLOSED",
            ],
        )
        self.assertEqual(
            self.snapshot_tree(root / "generations" / "g0"), old_scene
        )
        self.assertEqual(verify_generation(root, "r1-candidate"), [])

    def test_acceptance_does_not_auto_close(self):
        root = self.make_root()
        protocol = self.advance_to_auth(root)
        self.assertTrue(protocol.switch("r1").ok)
        accepted = protocol.accept("r1", verifier="dave")
        self.assertTrue(accepted.ok, accepted.reason)
        self.assertEqual(self.marker_states(root)[-1], "ACCEPTED")
        self.assertNotIn("CLOSED", self.marker_states(root))
        self.assertTrue((root / "generations" / "g0" / "main.db").is_file())

    def test_crash_after_each_marker_halts_and_preserves_old_scene(self):
        targets = [
            "BACKUP_INTENT",
            "BACKUP_COMPLETE",
            "STAGING_VERIFIED",
            "SWITCH_AUTHORIZED",
            "SWITCH_INTENT",
            "SWITCH_COMMITTED",
            "ACCEPTED",
            "CLOSED",
        ]
        for target in targets:
            with self.subTest(target=target):
                root = self.make_root()
                old_scene = self.snapshot_tree(root / "generations" / "g0")
                protocol = RecoveryProtocol(root)
                if target == "BACKUP_INTENT":
                    pass
                elif target == "BACKUP_COMPLETE":
                    self.assertTrue(self.begin(root).ok)
                elif target == "STAGING_VERIFIED":
                    self.assertTrue(self.begin(root).ok)
                    self.assertTrue(protocol.backup("r1").ok)
                elif target == "SWITCH_AUTHORIZED":
                    self.assertTrue(self.begin(root).ok)
                    self.assertTrue(protocol.backup("r1").ok)
                    self.assertTrue(protocol.stage("r1").ok)
                elif target in {"SWITCH_INTENT", "SWITCH_COMMITTED"}:
                    self.advance_to_auth(root)
                    protocol = RecoveryProtocol(root)
                elif target == "ACCEPTED":
                    self.advance_to_auth(root)
                    self.assertTrue(protocol.switch("r1").ok)
                elif target == "CLOSED":
                    protocol = self.advance_to_accept(root)
                    self.assertTrue(protocol.accept("r1", verifier="dave").ok)

                from governance_recovery import protocol as protocol_module

                original = protocol_module.append_marker
                fired = {"value": False}

                def crash_after(*args, **kwargs):
                    marker = original(*args, **kwargs)
                    state = args[2] if len(args) > 2 else kwargs.get("state")
                    if state == target and not fired["value"]:
                        fired["value"] = True
                        raise RuntimeError(f"simulated crash after {target}")
                    return marker

                with mock.patch.object(
                    protocol_module, "append_marker", side_effect=crash_after
                ):
                    result = self.call_for_state(RecoveryProtocol(root), target)

                self.assertTrue(fired["value"])
                self.assertFalse(result.ok)
                self.assertEqual(result.state, "HALTED")
                states = self.marker_states(root)
                self.assertEqual(states[-2:], [target, "HALTED"])
                self.assertEqual(
                    self.snapshot_tree(root / "generations" / "g0"), old_scene
                )
                if target in {
                    "BACKUP_INTENT",
                    "BACKUP_COMPLETE",
                    "STAGING_VERIFIED",
                    "SWITCH_AUTHORIZED",
                    "SWITCH_INTENT",
                }:
                    self.assertEqual(read_active(root), "generations/g0")
                else:
                    self.assertEqual(read_active(root), "generations/r1-candidate")

    def test_crash_before_active_replace_halts_without_retry(self):
        root = self.make_root()
        protocol = self.advance_to_auth(root)
        old_active = (root / "ACTIVE").read_bytes()
        real_replace = os.replace

        def fail_before(source, destination):
            if Path(destination) == root / "ACTIVE":
                raise OSError("simulated crash before replace")
            return real_replace(source, destination)

        with mock.patch(
            "governance_recovery.protocol.os.replace", side_effect=fail_before
        ):
            result = protocol.switch("r1")

        self.assertFalse(result.ok)
        self.assertEqual(result.state, "HALTED")
        self.assertFalse(result.committed)
        self.assertFalse(result.uncertain)
        self.assertEqual((root / "ACTIVE").read_bytes(), old_active)
        self.assertEqual(self.marker_states(root)[-2:], ["SWITCH_INTENT", "HALTED"])
        self.assertTrue((root / ".ACTIVE.r1.tmp").exists())
        marker_bytes = (root / "markers" / "r1.ndjson").read_bytes()
        self.assertFalse(protocol.switch("r1").ok)
        self.assertEqual((root / "markers" / "r1.ndjson").read_bytes(), marker_bytes)
        self.assertEqual((root / "ACTIVE").read_bytes(), old_active)

    def test_crash_after_active_replace_is_uncertain_and_never_rolls_back(self):
        root = self.make_root()
        protocol = self.advance_to_auth(root)
        old_scene = self.snapshot_tree(root / "generations" / "g0")
        real_replace = os.replace

        def fail_after(source, destination):
            result = real_replace(source, destination)
            if Path(destination) == root / "ACTIVE":
                raise OSError("simulated crash after replace")
            return result

        with mock.patch(
            "governance_recovery.protocol.os.replace", side_effect=fail_after
        ):
            result = protocol.switch("r1")

        self.assertFalse(result.ok)
        self.assertEqual(result.state, "HALTED")
        self.assertTrue(result.uncertain)
        self.assertFalse(result.committed)
        self.assertEqual(read_active(root), "generations/r1-candidate")
        self.assertEqual(
            self.marker_states(root)[-3:],
            ["SWITCH_INTENT", "SWITCH_UNCERTAIN", "HALTED"],
        )
        marker_bytes = (root / "markers" / "r1.ndjson").read_bytes()
        active_bytes = (root / "ACTIVE").read_bytes()
        self.assertFalse(protocol.switch("r1").ok)
        self.assertEqual((root / "markers" / "r1.ndjson").read_bytes(), marker_bytes)
        self.assertEqual((root / "ACTIVE").read_bytes(), active_bytes)
        self.assertEqual(
            self.snapshot_tree(root / "generations" / "g0"), old_scene
        )

    def test_restart_detects_leftover_switch_window_as_uncertain(self):
        root = self.make_root()
        self.advance_to_auth(root)
        append_marker(
            root,
            "r1",
            "SWITCH_INTENT",
            actor="carol",
            details={"source_active": "generations/g0", "target": "generations/r1-candidate"},
        )
        session_path = root / ".recovery-state" / "r1.json"
        session = json.loads(session_path.read_text(encoding="utf-8"))
        session["status"] = "running"
        session["operation"] = "switch"
        session_path.write_text(json.dumps(session) + "\n", encoding="utf-8")
        (root / "ACTIVE").write_text("generations/r1-candidate\n", encoding="utf-8")

        result = RecoveryProtocol(root).switch("r1")
        self.assertFalse(result.ok)
        self.assertTrue(result.uncertain)
        self.assertEqual(
            self.marker_states(root)[-2:], ["SWITCH_UNCERTAIN", "HALTED"]
        )

    def test_marker_residual_gap_and_double_head_stop_without_rewrite(self):
        for anomaly in ("residual", "gap", "double-head"):
            with self.subTest(anomaly=anomaly):
                root = self.make_root()
                self.assertTrue(self.begin(root).ok)
                path = root / "markers" / "r1.ndjson"
                if anomaly == "residual":
                    with path.open("ab") as handle:
                        handle.write(b'{"seq":2')
                elif anomaly == "gap":
                    with path.open("a", encoding="utf-8") as handle:
                        handle.write(
                            json.dumps(
                                {
                                    "seq": 3,
                                    "round_id": "r1",
                                    "state": "BACKUP_COMPLETE",
                                    "actor": "alice",
                                }
                            )
                            + "\n"
                        )
                else:
                    duplicate = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
                    duplicate["state"] = "BACKUP_COMPLETE"
                    with path.open("a", encoding="utf-8") as handle:
                        handle.write(json.dumps(duplicate) + "\n")
                before = path.read_bytes()
                result = RecoveryProtocol(root).backup("r1")
                self.assertFalse(result.ok)
                self.assertEqual(result.state, "HALTED")
                self.assertEqual(path.read_bytes(), before)

    def test_two_person_authorization_and_independent_roles(self):
        root = self.make_root()
        bad_actors = dict(ACTORS, approver="alice")
        begun = self.begin(root, actors=bad_actors)
        self.assertFalse(begun.ok)
        self.assertEqual(begun.state, "HALTED")
        self.assertEqual(self.marker_states(root), ["HALTED"])

        root = self.make_root()
        bad_actors = dict(ACTORS, switcher="bob")
        self.assertFalse(self.begin(root, actors=bad_actors).ok)

        root = self.make_root()
        protocol = RecoveryProtocol(root)
        self.assertTrue(self.begin(root).ok)
        self.assertTrue(protocol.backup("r1").ok)
        self.assertTrue(protocol.stage("r1").ok)
        self.assertFalse(protocol.authorize_switch("r1", approvals=["alice"]).ok)

        root = self.make_root()
        protocol = self.advance_to_accept(root)
        self.assertFalse(protocol.accept("r1", verifier="alice").ok)

        root = self.make_root()
        protocol = self.advance_to_accept(root)
        self.assertTrue(protocol.accept("r1", verifier="dave").ok)
        self.assertFalse(protocol.close("r1", closer="dave").ok)

    def test_authorization_is_bound_to_exact_target(self):
        root = self.make_root()
        protocol = RecoveryProtocol(root)
        self.assertTrue(self.begin(root).ok)
        self.assertTrue(protocol.backup("r1").ok)
        self.assertTrue(protocol.stage("r1").ok)
        result = protocol.authorize_switch(
            "r1",
            approvals={"approvers": ["bob"], "target": "generations/other"},
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.state, "HALTED")

    def test_nonempty_wal_is_preserved_and_never_replayed(self):
        root = self.make_root(wal=b"committed-but-not-replayed")
        source_wal = (root / "generations" / "g0" / "main.db-wal").read_bytes()
        source_db = (root / "generations" / "g0" / "main.db").read_bytes()
        protocol = RecoveryProtocol(root)
        self.assertTrue(self.begin(root).ok)
        self.assertTrue(protocol.backup("r1").ok)
        result = protocol.stage("r1")
        self.assertFalse(result.ok)
        self.assertIn("WAL", result.reason)
        self.assertEqual(
            (root / "generations" / "g0" / "main.db-wal").read_bytes(), source_wal
        )
        self.assertEqual((root / "backup" / "r1" / "main.db-wal").read_bytes(), source_wal)
        self.assertEqual((root / "generations" / "g0" / "main.db").read_bytes(), source_db)
        self.assertFalse((root / "staging" / "r1").exists())

    def test_shm_and_index_anomalies_are_not_repaired(self):
        root = self.make_root(shm=b"stale-or-half-written")
        protocol = RecoveryProtocol(root)
        self.assertTrue(self.begin(root).ok)
        self.assertTrue(protocol.backup("r1").ok)
        staged = protocol.stage("r1")
        self.assertTrue(staged.ok, staged.reason)
        self.assertTrue(any("SHM" in item for item in staged.warnings))
        self.assertEqual(
            (root / "generations" / "g0" / "main.db-shm").read_bytes(),
            b"stale-or-half-written",
        )
        self.assertEqual(
            (root / "backup" / "r1" / "main.db-shm").read_bytes(),
            b"stale-or-half-written",
        )

        root = self.make_root(corrupt_index=True)
        protocol = RecoveryProtocol(root)
        self.assertTrue(self.begin(root).ok)
        self.assertTrue(protocol.backup("r1").ok)
        result = protocol.stage("r1")
        self.assertFalse(result.ok)
        self.assertIn("integrity_check", result.reason)
        self.assertEqual(
            (root / "generations" / "g0" / "index" / "index.db").read_bytes(),
            b"not-a-sqlite-index",
        )
        self.assertEqual(
            (root / "backup" / "r1" / "index" / "index.db").read_bytes(),
            b"not-a-sqlite-index",
        )

    def test_held_or_unknown_lock_is_not_forced_open(self):
        root = self.make_root(lock_state="held", lock_holder="someone-else")
        lock_path = root / "generations" / "g0" / "locks" / "lock.json"
        before = lock_path.read_bytes()
        protocol = RecoveryProtocol(root)
        self.assertTrue(self.begin(root).ok)
        self.assertTrue(protocol.backup("r1").ok)
        result = protocol.stage("r1")
        self.assertFalse(result.ok)
        self.assertIn("lock", result.reason.lower())
        self.assertEqual(lock_path.read_bytes(), before)
        self.assertEqual((root / "backup" / "r1" / "locks" / "lock.json").read_bytes(), before)

    def test_byte_comparison_detects_same_size_tampering(self):
        root = self.make_root()
        protocol = RecoveryProtocol(root)
        self.assertTrue(self.begin(root).ok)
        self.assertTrue(protocol.backup("r1").ok)
        source_db = root / "generations" / "g0" / "main.db"
        backup_db = root / "backup" / "r1" / "main.db"
        raw = bytearray(backup_db.read_bytes())
        raw[-1] ^= 0x01
        backup_db.write_bytes(raw)
        self.assertEqual(source_db.stat().st_size, backup_db.stat().st_size)
        source_before = source_db.read_bytes()
        result = protocol.stage("r1")
        self.assertFalse(result.ok)
        self.assertIn("byte mismatch", result.reason)
        self.assertEqual(source_db.read_bytes(), source_before)

        root = self.make_root()
        protocol = self.advance_to_auth(root)
        candidate_db = root / "generations" / "r1-candidate" / "main.db"
        raw = bytearray(candidate_db.read_bytes())
        raw[-1] ^= 0x01
        candidate_db.write_bytes(raw)
        errors = verify_generation(root, "r1-candidate")
        self.assertTrue(any("byte mismatch" in item for item in errors), errors)

    def test_sqlite_integrity_check_failure_halts(self):
        root = self.make_root()
        db = root / "generations" / "g0" / "main.db"
        db.write_bytes(b"this-is-not-a-sqlite-database")
        before = db.read_bytes()
        protocol = RecoveryProtocol(root)
        self.assertTrue(self.begin(root).ok)
        self.assertTrue(protocol.backup("r1").ok)
        result = protocol.stage("r1")
        self.assertFalse(result.ok)
        self.assertIn("integrity_check", result.reason)
        self.assertEqual(db.read_bytes(), before)
        self.assertEqual((root / "backup" / "r1" / "main.db").read_bytes(), before)

    def test_unknown_artifact_is_preserved_but_not_guessed(self):
        root = self.make_root(unknown=True)
        protocol = RecoveryProtocol(root)
        self.assertTrue(self.begin(root).ok)
        self.assertTrue(protocol.backup("r1").ok)
        result = protocol.stage("r1")
        self.assertFalse(result.ok)
        self.assertIn("unknown artifact", result.reason)
        self.assertEqual(
            (root / "generations" / "g0" / "mystery.bin").read_bytes(),
            b"do-not-guess",
        )
        self.assertEqual(
            (root / "backup" / "r1" / "mystery.bin").read_bytes(),
            b"do-not-guess",
        )

    def test_residual_backup_and_old_generation_are_never_deleted(self):
        root = self.make_root()
        protocol = RecoveryProtocol(root)
        self.assertTrue(self.begin(root).ok)
        residual = root / "backup" / "r1" / "partial.db"
        residual.parent.mkdir(parents=True)
        residual.write_bytes(b"residual")
        result = protocol.backup("r1")
        self.assertFalse(result.ok)
        self.assertEqual(residual.read_bytes(), b"residual")

        root = self.make_root()
        old_scene = self.snapshot_tree(root / "generations" / "g0")
        protocol = self.advance_to_accept(root)
        self.assertTrue(protocol.accept("r1", verifier="dave").ok)
        self.assertTrue(protocol.close("r1", closer="erin").ok)
        self.assertEqual(self.snapshot_tree(root / "generations" / "g0"), old_scene)

    def test_independent_process_failure_stops_before_commit(self):
        root = self.make_root()
        protocol = self.advance_to_auth(root)
        completed = mock.Mock(returncode=1, stdout="", stderr="probe unavailable")
        with mock.patch(
            "governance_recovery.protocol.subprocess.run", return_value=completed
        ):
            result = protocol.switch("r1")
        self.assertFalse(result.ok)
        self.assertEqual(result.state, "HALTED")
        self.assertEqual(read_active(root), "generations/g0")
        self.assertEqual(self.marker_states(root)[-2:], ["SWITCH_INTENT", "HALTED"])

    def test_marker_append_only_and_closed_round_cannot_be_replayed(self):
        root = self.make_root()
        protocol = self.advance_to_accept(root)
        self.assertTrue(protocol.accept("r1", verifier="dave").ok)
        self.assertTrue(protocol.close("r1", closer="erin").ok)
        marker_path = root / "markers" / "r1.ndjson"
        before = marker_path.read_bytes()
        self.assertFalse(protocol.switch("r1").ok)
        self.assertEqual(marker_path.read_bytes(), before)

    def test_read_active_and_missing_generation_fail_closed(self):
        root = self.make_root()
        self.assertEqual(read_active(root), "generations/g0")
        self.assertTrue(verify_generation(root, "missing"))
        (root / "ACTIVE").write_text("", encoding="utf-8")
        with self.assertRaises(ValueError):
            read_active(root)

    def test_core_has_no_cryptographic_dependency(self):
        package = Path(__file__).resolve().parents[2] / "py" / "governance_recovery"
        for path in package.glob("*.py"):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("import hashlib", text)
            self.assertNotIn("import hmac", text)
            self.assertNotIn("sha256", text.lower())
            self.assertNotIn("nonce", text.lower())


if __name__ == "__main__":
    unittest.main()

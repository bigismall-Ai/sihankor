"""Fail-stop generation recovery protocol with one atomic commit point."""

from __future__ import annotations

import fcntl
import json
import os
import subprocess
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator, Mapping, Sequence

from .contracts import (
    AcceptanceResult,
    AuthorizationResult,
    AlreadyHalted,
    BackupResult,
    CloseResult,
    RecoveryError,
    Round,
    StageResult,
    SwitchResult,
    SwitchUncertain,
)
from .generations import (
    CONTROL_MANIFEST,
    candidate_gen_id,
    compare_tree_bytes,
    copy_tree,
    make_manifest,
    validate_matrix,
    write_manifest,
)
from .markers import (
    ACCEPTED,
    BACKUP_COMPLETE,
    BACKUP_INTENT,
    CLOSED,
    HALTED,
    STAGING_VERIFIED,
    SWITCH_AUTHORIZED,
    SWITCH_COMMITTED,
    SWITCH_INTENT,
    SWITCH_UNCERTAIN,
    MarkerError,
    append_marker,
    current_head,
    current_state,
    load_markers,
    validate_round_id,
)
from .verify import read_active, verify_generation


_ACTOR_ALIASES: dict[str, tuple[str, ...]] = {
    "preparer": ("preparer", "prepare", "backup", "backup_preparer"),
    "approver": ("approver", "approve", "authorizer"),
    "switcher": ("switcher", "switch", "executor", "execute"),
    "verifier": ("verifier", "verify", "acceptor", "accept"),
    "closer": ("closer", "close"),
}


@dataclass
class _Operation:
    round_id: str
    markers: list[dict[str, Any]]
    state: str
    head: int
    actor: str
    details: dict[str, Any]


class RecoveryProtocol:
    """A serial, append-only recovery workflow.

    The object is deliberately conservative: a round is owned by one live
    operation/session.  A leftover ``running`` session is treated as a crash and
    halts the round; it is never resumed automatically.
    """

    def __init__(self, root: str | os.PathLike[str]):
        self.root = Path(root)

    # ------------------------------------------------------------------
    # Public frozen interface
    # ------------------------------------------------------------------
    def begin(
        self, *, source_active: str | os.PathLike[str], round_id: str, actors: Mapping[str, str]
    ) -> Round:
        try:
            validate_round_id(round_id)
        except MarkerError as exc:
            return Round(round_id=str(round_id), state=HALTED, reason=str(exc))
        if not self.root.is_dir():
            return Round(
                round_id=round_id,
                state=HALTED,
                reason=f"recovery root is not a directory: {self.root}",
            )

        actor_map, actor_errors = self._normalise_actors(actors)
        if actor_errors:
            reason = "; ".join(actor_errors)
            self._best_effort_initial_halt(round_id, reason)
            return Round(round_id=round_id, state=HALTED, reason=reason)

        preparer = actor_map["preparer"]
        lock_fd: int | None = None
        try:
            lock_fd = self._acquire_lock(round_id, preparer, "begin")
            markers, marker_errors = load_markers(self.root, round_id)
            if marker_errors:
                raise RecoveryError("; ".join(marker_errors))
            if markers:
                raise RecoveryError("round already has markers; it cannot be reused")

            residual_paths = [
                self.root / "backup" / round_id,
                self.root / "staging" / round_id,
                self.root / "generations" / candidate_gen_id(round_id),
                self._session_path(round_id),
            ]
            existing = [str(path) for path in residual_paths if path.exists()]
            if existing:
                raise RecoveryError(
                    "round has residual paths; refusing to overwrite: "
                    + ", ".join(existing)
                )

            source_ref = read_active(self.root)
            source_dir = self._resolve_source(source_active)
            active_dir = self._resolve_active(source_ref)
            if source_dir != active_dir:
                raise RecoveryError(
                    "source_active does not match the current ACTIVE pointer"
                )
            source_relative = source_dir.relative_to(self.root.resolve()).as_posix()

            self._write_session(round_id, "running", "begin", preparer)
            append_marker(
                self.root,
                round_id,
                BACKUP_INTENT,
                actor=preparer,
                details={
                    "source_active": source_ref,
                    "source_dir": source_relative,
                    "actors": actor_map,
                    "allowed_actions": [
                        "backup",
                        "stage",
                        "authorize_switch",
                        "switch",
                        "accept",
                        "close",
                    ],
                },
            )
            self._write_session(round_id, "ready", "begin", preparer)
            return Round(
                round_id=round_id,
                state=BACKUP_INTENT,
                source_active=source_ref,
                marker_head=1,
                actors=actor_map,
            )
        except AlreadyHalted as exc:
            return Round(round_id=round_id, state=HALTED, reason=str(exc))
        except Exception as exc:
            reason = str(exc)
            self._halt(round_id, reason)
            return Round(
                round_id=round_id,
                state=HALTED,
                source_active=None,
                reason=reason,
                marker_head=self._safe_head(round_id),
                actors=actor_map,
            )
        finally:
            if lock_fd is not None:
                self._release_lock(lock_fd, round_id, preparer)

    def backup(self, round_id: str) -> BackupResult:
        try:
            with self._operation(round_id, "backup", BACKUP_INTENT, "preparer") as op:
                source_ref = str(op.details["source_active"])
                source_dir = self._resolve_reference(str(op.details["source_dir"]))
                backup_dir = self.root / "backup" / round_id
                if backup_dir.exists():
                    raise RecoveryError(
                        f"backup path already exists; residual is preserved: {backup_dir}"
                    )

                errors = copy_tree(source_dir, backup_dir)
                if not errors:
                    errors.extend(
                        compare_tree_bytes(
                            source_dir, backup_dir, ignore_control_manifest=True
                        )
                    )
                manifest: dict[str, Any] = {}
                manifest_path: Path | None = None
                if backup_dir.is_dir():
                    manifest = make_manifest(
                        backup_dir,
                        kind="backup",
                        round_id=round_id,
                        source_active=source_ref,
                        origin=str(op.details["source_dir"]),
                        complete=not errors,
                        errors=errors,
                    )
                    manifest_path = write_manifest(backup_dir, manifest)
                if errors:
                    raise RecoveryError("; ".join(errors))
                if manifest_path is None:
                    raise RecoveryError("backup manifest was not written")

                append_marker(
                    self.root,
                    round_id,
                    BACKUP_COMPLETE,
                    actor=op.actor,
                    expected_head=op.head,
                    details={
                        "source_active": source_ref,
                        "backup": f"backup/{round_id}",
                        "manifest": f"backup/{round_id}/{CONTROL_MANIFEST}",
                        "file_count": len(manifest.get("files", [])),
                    },
                )
                self._write_session(round_id, "ready", "backup", op.actor)
                return BackupResult(
                    round_id=round_id,
                    state=BACKUP_COMPLETE,
                    ok=True,
                    backup_dir=str(backup_dir),
                    manifest_path=str(manifest_path),
                    manifest=manifest,
                    marker_head=op.head + 1,
                )
        except Exception as exc:
            return self._backup_failure(round_id, exc)

    def stage(self, round_id: str) -> StageResult:
        try:
            with self._operation(round_id, "stage", BACKUP_COMPLETE, "preparer") as op:
                source_ref = str(op.details["source_active"])
                source_dir = self._resolve_reference(str(op.details["source_dir"]))
                backup_dir = self.root / "backup" / round_id
                staging_dir = self.root / "staging" / round_id
                gen_id = candidate_gen_id(round_id)
                generation_dir = self.root / "generations" / gen_id

                errors = compare_tree_bytes(
                    source_dir, backup_dir, ignore_control_manifest=True
                )
                backup_errors, _warnings, _derived = validate_matrix(backup_dir)
                errors.extend(backup_errors)
                if errors:
                    raise RecoveryError("; ".join(errors))
                if staging_dir.exists():
                    raise RecoveryError(
                        f"staging path already exists; residual is preserved: {staging_dir}"
                    )

                errors = copy_tree(
                    backup_dir, staging_dir, ignore_control_manifest=True
                )
                if not errors:
                    errors.extend(
                        compare_tree_bytes(
                            backup_dir,
                            staging_dir,
                            ignore_control_manifest=True,
                        )
                    )
                staging_errors, warnings, _derived = validate_matrix(staging_dir)
                errors.extend(staging_errors)
                if staging_dir.is_dir():
                    staging_manifest = make_manifest(
                        staging_dir,
                        kind="staging",
                        round_id=round_id,
                        source_active=source_ref,
                        origin=f"backup/{round_id}",
                        complete=not errors,
                        errors=errors,
                    )
                    write_manifest(staging_dir, staging_manifest)
                if errors:
                    raise RecoveryError("; ".join(errors))

                if generation_dir.exists():
                    raise RecoveryError(
                        "generation path already exists; residual is preserved: "
                        f"{generation_dir}"
                    )
                errors = copy_tree(
                    staging_dir, generation_dir, ignore_control_manifest=True
                )
                if not errors:
                    errors.extend(
                        compare_tree_bytes(
                            staging_dir,
                            generation_dir,
                            ignore_control_manifest=True,
                        )
                    )
                generation_errors, generation_warnings, _derived = validate_matrix(
                    generation_dir
                )
                errors.extend(generation_errors)
                warnings.extend(generation_warnings)
                if generation_dir.is_dir():
                    generation_manifest = make_manifest(
                        generation_dir,
                        kind="generation",
                        round_id=round_id,
                        source_active=source_ref,
                        gen_id=gen_id,
                        origin=f"backup/{round_id}",
                        complete=not errors,
                        errors=errors,
                    )
                    write_manifest(generation_dir, generation_manifest)
                if errors:
                    raise RecoveryError("; ".join(errors))

                verification_errors = verify_generation(self.root, gen_id)
                if verification_errors:
                    raise RecoveryError("; ".join(verification_errors))

                append_marker(
                    self.root,
                    round_id,
                    STAGING_VERIFIED,
                    actor=op.actor,
                    expected_head=op.head,
                    details={
                        "source_active": source_ref,
                        "staging": f"staging/{round_id}",
                        "generation": f"generations/{gen_id}",
                        "manifest": f"generations/{gen_id}/{CONTROL_MANIFEST}",
                    },
                )
                self._write_session(round_id, "ready", "stage", op.actor)
                return StageResult(
                    round_id=round_id,
                    state=STAGING_VERIFIED,
                    ok=True,
                    staging_dir=str(staging_dir),
                    gen_id=gen_id,
                    generation_dir=str(generation_dir),
                    warnings=tuple(dict.fromkeys(warnings)),
                    marker_head=op.head + 1,
                )
        except Exception as exc:
            return self._stage_failure(round_id, exc)

    def authorize_switch(
        self, round_id: str, *, approvals: str | Sequence[str] | Mapping[str, Any]
    ) -> AuthorizationResult:
        try:
            with self._operation(
                round_id, "authorize_switch", STAGING_VERIFIED, "approver"
            ) as op:
                approvers, binding = self._normalise_approvals(approvals)
                actors = self._actors_from_details(op.details)
                designated = actors["approver"]
                if designated not in approvers:
                    raise RecoveryError(
                        f"designated approver {designated!r} did not approve"
                    )
                forbidden = {actors["preparer"], actors["switcher"]}
                conflicts = sorted(forbidden.intersection(approvers))
                if conflicts:
                    raise RecoveryError(
                        "approver/executor separation violated: "
                        + ", ".join(conflicts)
                    )

                gen_id = candidate_gen_id(round_id)
                source_ref = str(op.details["source_active"])
                if binding.get("gen_id", binding.get("target", gen_id)) != gen_id:
                    raise RecoveryError("authorization target does not match generation")
                if binding.get("source_active", source_ref) != source_ref:
                    raise RecoveryError("authorization source does not match ACTIVE")
                manifest_ref = f"generations/{gen_id}/{CONTROL_MANIFEST}"
                if binding.get("manifest_ref", manifest_ref) != manifest_ref:
                    raise RecoveryError("authorization manifest reference does not match")

                append_marker(
                    self.root,
                    round_id,
                    SWITCH_AUTHORIZED,
                    actor=designated,
                    expected_head=op.head,
                    details={
                        "source_active": source_ref,
                        "gen_id": gen_id,
                        "target": f"generations/{gen_id}",
                        "manifest_ref": manifest_ref,
                        "base_head": op.head,
                        "approvers": list(approvers),
                        "allowed_action": "switch",
                    },
                )
                self._write_session(round_id, "ready", "authorize_switch", designated)
                return AuthorizationResult(
                    round_id=round_id,
                    state=SWITCH_AUTHORIZED,
                    ok=True,
                    approvals=approvers,
                    source_active=source_ref,
                    gen_id=gen_id,
                    manifest_ref=manifest_ref,
                    marker_head=op.head + 1,
                )
        except Exception as exc:
            return self._authorization_failure(round_id, exc)

    def switch(self, round_id: str) -> SwitchResult:
        """Run the authorized switch through the single ACTIVE commit point."""

        return self._switch(round_id)

    def commit_active(
        self,
        *,
        round_id: str,
        gen_id: str,
        source_active: str,
        target_active: str,
    ) -> SwitchResult:
        """Atomically compare-and-swap ACTIVE and return the B33 result shape.

        This is the same operation used by :meth:`switch`; the explicit binding
        lets the integration adapter prove that the committed generation is the
        one it authorized.  A failed or uncertain commit is never retried here,
        and a committed ACTIVE pointer is never rolled back.
        """

        return self._switch(
            round_id,
            expected={
                "gen_id": gen_id,
                "source_active": source_active,
                "target_active": target_active,
            },
        )

    def _switch(
        self,
        round_id: str,
        *,
        expected: Mapping[str, str] | None = None,
    ) -> SwitchResult:
        try:
            with self._operation(
                round_id, "switch", SWITCH_AUTHORIZED, "switcher"
            ) as op:
                authorization = op.markers[-1].get("details", {})
                gen_id = candidate_gen_id(round_id)
                source_ref = str(op.details["source_active"])
                target_ref = f"generations/{gen_id}"
                if expected is not None:
                    bindings = {
                        "gen_id": gen_id,
                        "source_active": source_ref,
                        "target_active": target_ref,
                    }
                    for name, value in bindings.items():
                        if expected.get(name) != value:
                            raise RecoveryError(f"commit_active {name} mismatch")
                if authorization.get("source_active") != source_ref:
                    raise RecoveryError("authorization source drift")
                if authorization.get("gen_id") != gen_id:
                    raise RecoveryError("authorization target drift")
                if authorization.get("base_head") != op.head - 1:
                    raise RecoveryError("authorization head drift")

                verification_errors = verify_generation(self.root, gen_id)
                if verification_errors:
                    raise RecoveryError("; ".join(verification_errors))

                append_marker(
                    self.root,
                    round_id,
                    SWITCH_INTENT,
                    actor=op.actor,
                    expected_head=op.head,
                    details={
                        "source_active": source_ref,
                        "target": target_ref,
                        "gen_id": gen_id,
                        "authorization_head": op.head,
                    },
                )
                intent_head = op.head + 1
                probe = self._independent_probe(
                    round_id,
                    expected_active=source_ref,
                    expected_head=intent_head,
                    expected_state=SWITCH_INTENT,
                    expected_actor=op.actor,
                    gen_id=gen_id,
                )
                if probe.get("errors"):
                    raise RecoveryError(
                        "independent process review failed: "
                        + "; ".join(str(item) for item in probe["errors"])
                    )

                with self._active_guard():
                    if read_active(self.root) != source_ref:
                        raise SwitchUncertain("ACTIVE changed before the commit point")
                    try:
                        self._atomic_replace_active(round_id, target_ref)
                    except Exception as exc:
                        if self._active_or_none() == target_ref:
                            raise SwitchUncertain(
                                "ACTIVE replacement outcome is uncertain"
                            ) from exc
                        raise
                    if read_active(self.root) != target_ref:
                        raise SwitchUncertain("ACTIVE does not name the authorized target")
                    try:
                        append_marker(
                            self.root,
                            round_id,
                            SWITCH_COMMITTED,
                            actor=op.actor,
                            expected_head=intent_head,
                            details={
                                "source_active": source_ref,
                                "target": target_ref,
                                "gen_id": gen_id,
                                "commit_point": "ACTIVE",
                            },
                        )
                    except Exception as exc:
                        markers, errors = load_markers(self.root, round_id)
                        if not errors and any(
                            item.get("state") == SWITCH_COMMITTED for item in markers
                        ):
                            raise
                        raise SwitchUncertain(
                            "ACTIVE committed but SWITCH_COMMITTED marker is uncertain"
                        ) from exc
                self._write_session(
                    round_id, "ready", "switch", op.actor, best_effort=True
                )
                return SwitchResult(
                    round_id=round_id,
                    state=SWITCH_COMMITTED,
                    ok=True,
                    active=target_ref,
                    committed=True,
                    marker_head=intent_head + 1,
                )
        except Exception as exc:
            return self._switch_failure(round_id, exc)

    def accept(self, round_id: str, *, verifier: str) -> AcceptanceResult:
        try:
            with self._operation(
                round_id, "accept", SWITCH_COMMITTED, "verifier"
            ) as op:
                verifier_name = self._normalise_actor(verifier, "verifier")
                actors = self._actors_from_details(op.details)
                if verifier_name != actors["verifier"]:
                    raise RecoveryError("verifier does not match the round roster")
                if verifier_name in {
                    actors["preparer"],
                    actors["approver"],
                    actors["switcher"],
                }:
                    raise RecoveryError("independent verifier separation violated")
                gen_id = candidate_gen_id(round_id)
                target_ref = f"generations/{gen_id}"
                probe = self._independent_probe(
                    round_id,
                    expected_active=target_ref,
                    expected_head=op.head,
                    expected_state=SWITCH_COMMITTED,
                    expected_actor=verifier_name,
                    gen_id=gen_id,
                )
                if probe.get("errors"):
                    raise RecoveryError(
                        "independent acceptance failed: "
                        + "; ".join(str(item) for item in probe["errors"])
                    )
                append_marker(
                    self.root,
                    round_id,
                    ACCEPTED,
                    actor=verifier_name,
                    expected_head=op.head,
                    details={
                        "active": target_ref,
                        "gen_id": gen_id,
                        "verifier": verifier_name,
                        "verification": "independent-process-read-only",
                    },
                )
                self._write_session(round_id, "ready", "accept", verifier_name)
                return AcceptanceResult(
                    round_id=round_id,
                    state=ACCEPTED,
                    ok=True,
                    verifier=verifier_name,
                    active=target_ref,
                    gen_id=gen_id,
                    marker_head=op.head + 1,
                )
        except Exception as exc:
            return self._acceptance_failure(round_id, exc)

    def close(self, round_id: str, *, closer: str) -> CloseResult:
        try:
            with self._operation(round_id, "close", ACCEPTED, "closer") as op:
                closer_name = self._normalise_actor(closer, "closer")
                actors = self._actors_from_details(op.details)
                if closer_name != actors["closer"]:
                    raise RecoveryError("closer does not match the round roster")
                if closer_name in {
                    actors["preparer"],
                    actors["approver"],
                    actors["switcher"],
                    actors["verifier"],
                }:
                    raise RecoveryError("independent closer separation violated")
                gen_id = candidate_gen_id(round_id)
                target_ref = f"generations/{gen_id}"
                probe = self._independent_probe(
                    round_id,
                    expected_active=target_ref,
                    expected_head=op.head,
                    expected_state=ACCEPTED,
                    expected_actor=closer_name,
                    gen_id=gen_id,
                )
                if probe.get("errors"):
                    raise RecoveryError(
                        "independent close review failed: "
                        + "; ".join(str(item) for item in probe["errors"])
                    )
                append_marker(
                    self.root,
                    round_id,
                    CLOSED,
                    actor=closer_name,
                    expected_head=op.head,
                    details={
                        "active": target_ref,
                        "gen_id": gen_id,
                        "closer": closer_name,
                        "accepted_by": actors["verifier"],
                        "deletions": 0,
                    },
                )
                self._write_session(round_id, "ready", "close", closer_name)
                return CloseResult(
                    round_id=round_id,
                    state=CLOSED,
                    ok=True,
                    closer=closer_name,
                    active=target_ref,
                    marker_head=op.head + 1,
                )
        except Exception as exc:
            return self._close_failure(round_id, exc)

    # ------------------------------------------------------------------
    # Operation/session/lock machinery
    # ------------------------------------------------------------------
    @contextmanager
    def _operation(
        self,
        round_id: str,
        operation: str,
        expected_state: str,
        actor_role: str,
    ) -> Iterator[_Operation]:
        actor = self._actor_for_role(round_id, actor_role)
        lock_fd = self._acquire_lock(round_id, actor, operation)
        try:
            markers, marker_errors = load_markers(self.root, round_id)
            if marker_errors:
                raise RecoveryError("; ".join(marker_errors))
            if not markers:
                self._halt(round_id, "round has no BACKUP_INTENT marker")
                raise RecoveryError("round has no BACKUP_INTENT marker")
            state = current_state(markers)
            if state == HALTED:
                raise AlreadyHalted(self._halt_reason(markers))
            if state == CLOSED:
                raise RecoveryError("round is already CLOSED")
            if state == SWITCH_INTENT and self._active_or_none() != str(
                markers[0].get("details", {}).get("source_active")
            ):
                self._halt(
                    round_id,
                    "ACTIVE and marker disagree after SWITCH_INTENT",
                    uncertain=True,
                )
                raise RecoveryError("SWITCH_UNCERTAIN: ACTIVE/marker mismatch")

            session, session_errors = self._read_session(round_id)
            if session_errors:
                self._halt(round_id, "; ".join(session_errors))
                raise RecoveryError("; ".join(session_errors))
            if session.get("status") == "running":
                self._halt(
                    round_id,
                    f"previous operation {session.get('operation')!r} did not finish",
                )
                raise RecoveryError("previous operation crashed; round is halted")
            if session.get("status") == HALTED:
                raise AlreadyHalted(str(session.get("reason", "round is halted")))
            if session.get("status") != "ready":
                self._halt(round_id, "round session is not ready")
                raise RecoveryError("round session is not ready")
            if state != expected_state:
                self._halt(
                    round_id,
                    f"invalid state for {operation}: expected {expected_state}, found {state}",
                )
                raise RecoveryError(
                    f"invalid state for {operation}: expected {expected_state}, found {state}"
                )

            self._write_session(round_id, "running", operation, actor)
            op = _Operation(
                round_id=round_id,
                markers=markers,
                state=state,
                head=current_head(markers),
                actor=actor,
                details=dict(markers[0].get("details", {})),
            )
            try:
                yield op
            except AlreadyHalted:
                raise
            except BaseException as exc:
                self._halt(
                    round_id,
                    f"{operation} failed: {exc}",
                    uncertain=isinstance(exc, SwitchUncertain),
                )
                if isinstance(exc, Exception):
                    raise RecoveryError(str(exc)) from exc
                raise
        finally:
            self._release_lock(lock_fd, round_id, actor)

    def _halt(
        self, round_id: str, reason: str, *, uncertain: bool = False
    ) -> None:
        markers, errors = load_markers(self.root, round_id)
        if not errors and current_state(markers) != HALTED:
            try:
                if uncertain and current_state(markers) == SWITCH_INTENT:
                    append_marker(
                        self.root,
                        round_id,
                        SWITCH_UNCERTAIN,
                        actor="recovery",
                        details={"reason": reason},
                    )
                append_marker(
                    self.root,
                    round_id,
                    HALTED,
                    actor="recovery",
                    details={"reason": reason, "uncertain": uncertain},
                )
            except Exception:
                # A residual or unwritable marker log is itself the stop signal.
                pass
        try:
            self._write_session(
                round_id, HALTED, "halt", "recovery", reason=reason, best_effort=True
            )
        except Exception:
            pass

    def _best_effort_initial_halt(self, round_id: str, reason: str) -> None:
        try:
            append_marker(
                self.root,
                round_id,
                HALTED,
                actor="invalid-actors",
                details={"reason": reason},
            )
        except Exception:
            pass

    def _acquire_lock(self, round_id: str, actor: str, operation: str) -> int:
        lock_dir = self.root / ".recovery-locks"
        lock_dir.mkdir(parents=True, exist_ok=True)
        lock_path = lock_dir / f"{round_id}.lock"
        fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self._write_json_atomic(
                lock_dir / f"{round_id}.json",
                {
                    "state": "held",
                    "pid": os.getpid(),
                    "actor": actor,
                    "operation": operation,
                },
            )
            return fd
        except BaseException:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            except OSError:
                pass
            os.close(fd)
            raise

    def _release_lock(self, fd: int, round_id: str, actor: str) -> None:
        try:
            self._write_json_atomic(
                self.root / ".recovery-locks" / f"{round_id}.json",
                {
                    "state": "released",
                    "pid": os.getpid(),
                    "actor": actor,
                },
                best_effort=True,
            )
        finally:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            except OSError:
                pass
            os.close(fd)

    def _session_path(self, round_id: str) -> Path:
        return self.root / ".recovery-state" / f"{round_id}.json"

    def _read_session(self, round_id: str) -> tuple[dict[str, Any], list[str]]:
        path = self._session_path(round_id)
        if not path.exists():
            return {}, ["round session is missing"]
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            return {}, [f"round session is unreadable: {exc}"]
        if not isinstance(value, dict):
            return {}, ["round session is not an object"]
        return value, []

    def _write_session(
        self,
        round_id: str,
        status: str,
        operation: str,
        actor: str,
        *,
        reason: str | None = None,
        best_effort: bool = False,
    ) -> None:
        value: dict[str, Any] = {
            "status": status,
            "operation": operation,
            "actor": actor,
            "pid": os.getpid(),
        }
        if reason is not None:
            value["reason"] = reason
        try:
            self._write_json_atomic(self._session_path(round_id), value)
        except Exception:
            if not best_effort:
                raise

    def _write_json_atomic(
        self, path: Path, value: dict[str, Any], *, best_effort: bool = False
    ) -> None:
        temp = path.with_name(f".{path.name}.tmp")
        payload = (
            json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
        ).encode("utf-8")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            try:
                offset = 0
                while offset < len(payload):
                    written = os.write(fd, payload[offset:])
                    if written <= 0:
                        raise OSError("short metadata write")
                    offset += written
                os.fsync(fd)
            finally:
                os.close(fd)
            os.replace(temp, path)
            self._fsync_directory(path.parent)
        except Exception:
            if not best_effort:
                raise

    # ------------------------------------------------------------------
    # Actor and approval normalization
    # ------------------------------------------------------------------
    def _normalise_actors(
        self, actors: Mapping[str, str]
    ) -> tuple[dict[str, str], list[str]]:
        if not isinstance(actors, Mapping):
            return {}, ["actors must be a mapping"]
        result: dict[str, str] = {}
        errors: list[str] = []
        for role, aliases in _ACTOR_ALIASES.items():
            value = None
            for alias in aliases:
                if alias in actors:
                    value = actors[alias]
                    break
            if value is None:
                errors.append(f"missing actor role: {role}")
            elif not isinstance(value, str) or not value.strip():
                errors.append(f"actor role {role} must be a non-empty name")
            else:
                result[role] = value.strip()
        if not errors:
            if result["preparer"] == result["approver"]:
                errors.append("preparer cannot approve their own round")
            if result["approver"] == result["switcher"]:
                errors.append("approver and switcher must be different people")
            if result["verifier"] in {
                result["preparer"],
                result["approver"],
                result["switcher"],
            }:
                errors.append("verifier must be independent of preparation/approval/switch")
            if result["closer"] in {
                result["preparer"],
                result["approver"],
                result["switcher"],
                result["verifier"],
            }:
                errors.append("closer must be independent of all earlier roles")
        return result, errors

    @staticmethod
    def _normalise_actor(value: Any, role: str) -> str:
        if isinstance(value, str) and value.strip():
            return value.strip()
        if callable(value) and getattr(value, "__name__", None):
            return str(value.__name__)
        raise RecoveryError(f"{role} must be a non-empty actor name")

    @staticmethod
    def _actors_from_details(details: Mapping[str, Any]) -> dict[str, str]:
        actors = details.get("actors")
        if not isinstance(actors, dict):
            raise RecoveryError("round marker has no actor roster")
        required = set(_ACTOR_ALIASES)
        if not required.issubset(actors):
            raise RecoveryError("round marker actor roster is incomplete")
        return {role: str(actors[role]) for role in _ACTOR_ALIASES}

    @staticmethod
    def _normalise_approvals(
        approvals: str | Sequence[str] | Mapping[str, Any],
    ) -> tuple[tuple[str, ...], dict[str, Any]]:
        binding: dict[str, Any] = {}
        if isinstance(approvals, Mapping):
            raw = approvals.get(
                "approvers", approvals.get("approvals", approvals.get("approver"))
            )
            binding = dict(approvals)
        else:
            raw = approvals
        if isinstance(raw, str):
            values = [raw]
        elif isinstance(raw, Sequence):
            values = list(raw)
        else:
            raise RecoveryError("approvals must be a name or a sequence of names")
        if not values:
            raise RecoveryError("at least one approver is required")
        if any(not isinstance(item, str) or not item.strip() for item in values):
            raise RecoveryError("approver names must be non-empty strings")
        unique = tuple(dict.fromkeys(item.strip() for item in values))
        return unique, binding

    # ------------------------------------------------------------------
    # Path, probe, and result helpers
    # ------------------------------------------------------------------
    def _resolve_source(self, source_active: str | os.PathLike[str]) -> Path:
        raw = str(source_active)
        candidate = Path(raw)
        if candidate.is_absolute():
            resolved = candidate.resolve()
        else:
            direct = (self.root / candidate).resolve()
            if direct.exists():
                resolved = direct
            else:
                resolved = (self.root / "generations" / candidate).resolve()
        try:
            resolved.relative_to(self.root.resolve())
        except ValueError as exc:
            raise RecoveryError("source_active escapes the recovery root") from exc
        if not resolved.is_dir():
            raise RecoveryError(f"source_active is not a directory: {resolved}")
        return resolved

    def _resolve_active(self, reference: str) -> Path:
        return self._resolve_source(reference)

    def _resolve_reference(self, reference: str) -> Path:
        return self._resolve_source(reference)

    def _active_or_none(self) -> str | None:
        try:
            return read_active(self.root)
        except (OSError, ValueError):
            return None

    @contextmanager
    def _active_guard(self) -> Iterator[None]:
        """Serialize the source check and ACTIVE replacement across rounds."""

        lock_dir = self.root / ".recovery-locks"
        lock_dir.mkdir(parents=True, exist_ok=True)
        fd = os.open(lock_dir / "ACTIVE.lock", os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            finally:
                os.close(fd)

    def _atomic_replace_active(self, round_id: str, target_ref: str) -> None:
        active = self.root / "ACTIVE"
        if active.exists() and (not active.is_file() or active.is_symlink()):
            raise RecoveryError("ACTIVE is not a regular file")
        temp = self.root / f".ACTIVE.{round_id}.tmp"
        payload = (target_ref + "\n").encode("utf-8")
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            offset = 0
            while offset < len(payload):
                written = os.write(fd, payload[offset:])
                if written <= 0:
                    raise OSError("short ACTIVE write")
                offset += written
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(temp, active)
        self._fsync_directory(self.root)

    def _independent_probe(
        self,
        round_id: str,
        *,
        expected_active: str,
        expected_head: int,
        expected_state: str,
        expected_actor: str,
        gen_id: str,
    ) -> dict[str, Any]:
        command = [
            sys.executable,
            "-m",
            "governance_recovery.verify",
            "--root",
            str(self.root),
            "--round",
            round_id,
            "--expect-active",
            expected_active,
            "--expect-head",
            str(expected_head),
            "--expect-state",
            expected_state,
            "--expect-actor",
            expected_actor,
            "--verify-generation",
            gen_id,
        ]
        env = os.environ.copy()
        import desk_wake as _wake
        package_parent = str(_wake.path_join('governance_recovery_src'))
        env["PYTHONPATH"] = package_parent + (
            os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else ""
        )
        try:
            completed = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
                env=env,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return {"errors": [f"independent process could not run: {exc}"]}
        lines = [line for line in completed.stdout.splitlines() if line.strip()]
        if not lines:
            return {
                "errors": [
                    f"independent process returned no JSON (exit {completed.returncode}): "
                    + completed.stderr.strip()
                ]
            }
        try:
            result = json.loads(lines[-1])
        except json.JSONDecodeError:
            return {"errors": ["independent process returned malformed JSON"]}
        if not isinstance(result, dict):
            return {"errors": ["independent process result is not an object"]}
        if completed.returncode != 0 and not result.get("errors"):
            result["errors"] = [f"independent process exit {completed.returncode}"]
        return result

    def _actor_for_role(self, round_id: str, role: str) -> str:
        markers, errors = load_markers(self.root, round_id)
        if errors or not markers:
            return "unknown"
        try:
            return self._actors_from_details(dict(markers[0].get("details", {})))[role]
        except Exception:
            return "unknown"

    def _safe_head(self, round_id: str) -> int:
        markers, errors = load_markers(self.root, round_id)
        return 0 if errors else current_head(markers)

    @staticmethod
    def _halt_reason(markers: list[dict[str, Any]]) -> str:
        details = markers[-1].get("details", {})
        if isinstance(details, dict) and details.get("reason"):
            return str(details["reason"])
        return "round is halted"

    @staticmethod
    def _fsync_directory(path: Path) -> None:
        try:
            fd = os.open(path, os.O_RDONLY)
        except OSError:
            return
        try:
            os.fsync(fd)
        except OSError:
            pass
        finally:
            os.close(fd)

    # ------------------------------------------------------------------
    # Failure result constructors
    # ------------------------------------------------------------------
    def _backup_failure(self, round_id: str, exc: Exception) -> BackupResult:
        return BackupResult(
            round_id=round_id,
            state=HALTED,
            ok=False,
            reason=str(exc),
            errors=(str(exc),),
            marker_head=self._safe_head(round_id),
        )

    def _stage_failure(self, round_id: str, exc: Exception) -> StageResult:
        return StageResult(
            round_id=round_id,
            state=HALTED,
            ok=False,
            reason=str(exc),
            errors=(str(exc),),
            marker_head=self._safe_head(round_id),
        )

    def _authorization_failure(
        self, round_id: str, exc: Exception
    ) -> AuthorizationResult:
        return AuthorizationResult(
            round_id=round_id,
            state=HALTED,
            ok=False,
            reason=str(exc),
            marker_head=self._safe_head(round_id),
        )

    def _switch_failure(self, round_id: str, exc: Exception) -> SwitchResult:
        markers, errors = load_markers(self.root, round_id)
        committed = any(
            item.get("state") == SWITCH_COMMITTED for item in markers
        )
        uncertain = isinstance(exc, SwitchUncertain) or any(
            item.get("state") == SWITCH_UNCERTAIN for item in markers
        )
        return SwitchResult(
            round_id=round_id,
            state=HALTED,
            ok=False,
            reason=str(exc),
            active=self._active_or_none(),
            committed=committed,
            uncertain=uncertain,
            marker_head=self._safe_head(round_id),
        )

    def _acceptance_failure(
        self, round_id: str, exc: Exception
    ) -> AcceptanceResult:
        return AcceptanceResult(
            round_id=round_id,
            state=HALTED,
            ok=False,
            reason=str(exc),
            errors=(str(exc),),
            marker_head=self._safe_head(round_id),
        )

    def _close_failure(self, round_id: str, exc: Exception) -> CloseResult:
        return CloseResult(
            round_id=round_id,
            state=HALTED,
            ok=False,
            reason=str(exc),
            marker_head=self._safe_head(round_id),
        )

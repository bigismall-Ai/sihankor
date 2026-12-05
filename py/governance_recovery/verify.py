"""Read-only public verification helpers and the independent-process probe."""

from __future__ import annotations

import argparse
import fcntl
import json
import os
from pathlib import Path
from typing import Any

from .generations import verify_generation_dir
from .markers import current_head, current_state, load_markers, validate_round_id


def read_active(root: str | os.PathLike[str]) -> str:
    """Read the single ACTIVE pointer without interpreting or repairing it."""

    path = Path(root) / "ACTIVE"
    if not path.exists():
        raise FileNotFoundError(f"ACTIVE pointer is missing: {path}")
    if not path.is_file() or path.is_symlink():
        raise ValueError(f"ACTIVE is not a regular file: {path}")
    try:
        raw = path.read_bytes()
        text = raw.decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ValueError(f"ACTIVE is unreadable: {exc}") from exc
    value = text.strip()
    if not value:
        raise ValueError("ACTIVE pointer is empty")
    if "\n" in value or "\r" in value or "\x00" in value:
        raise ValueError("ACTIVE pointer must contain exactly one reference")
    return value


def verify_generation(root: str | os.PathLike[str], gen_id: str) -> list[str]:
    """Return all read-only verification errors for one generation."""

    return verify_generation_dir(root, gen_id)


def probe(
    root: str | os.PathLike[str],
    round_id: str,
    *,
    expected_active: str | None = None,
    expected_head: int | None = None,
    expected_state: str | None = None,
    expected_actor: str | None = None,
    gen_id: str | None = None,
) -> dict[str, Any]:
    """Inspect ACTIVE, marker head, and the live lock from a fresh process."""

    errors: list[str] = []
    result: dict[str, Any] = {
        "round_id": round_id,
        "active": None,
        "head": None,
        "state": None,
        "lock_held": False,
        "lock_pid": None,
        "lock_actor": None,
        "errors": errors,
    }
    try:
        validate_round_id(round_id)
    except Exception as exc:
        errors.append(str(exc))
        return result

    try:
        result["active"] = read_active(root)
    except (OSError, ValueError) as exc:
        errors.append(str(exc))
    if expected_active is not None and result["active"] != expected_active:
        errors.append(
            f"ACTIVE mismatch: expected {expected_active!r}, "
            f"found {result['active']!r}"
        )

    markers, marker_errors = load_markers(root, round_id)
    errors.extend(marker_errors)
    if not marker_errors:
        result["head"] = current_head(markers)
        result["state"] = current_state(markers)
        if expected_head is not None and result["head"] != expected_head:
            errors.append(
                f"marker head mismatch: expected {expected_head}, "
                f"found {result['head']}"
            )
        if expected_state is not None and result["state"] != expected_state:
            errors.append(
                f"marker state mismatch: expected {expected_state}, "
                f"found {result['state']}"
            )

    lock_path = Path(root) / ".recovery-locks" / f"{round_id}.lock"
    try:
        fd = os.open(lock_path, os.O_RDWR)
    except OSError as exc:
        errors.append(f"lock file is unavailable: {exc}")
    else:
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                result["lock_held"] = True
            else:
                result["lock_held"] = False
                fcntl.flock(fd, fcntl.LOCK_UN)
                errors.append("independent probe could acquire the round lock")
        finally:
            os.close(fd)

    metadata_path = Path(root) / ".recovery-locks" / f"{round_id}.json"
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        if not isinstance(metadata, dict):
            raise ValueError("lock metadata is not an object")
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        errors.append(f"lock metadata is unreadable: {exc}")
    else:
        result["lock_pid"] = metadata.get("pid")
        result["lock_actor"] = metadata.get("actor")
        if metadata.get("state") != "held":
            errors.append("lock metadata does not say held")
        pid = metadata.get("pid")
        if not isinstance(pid, int) or isinstance(pid, bool):
            errors.append("lock metadata has no valid pid")
        else:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                errors.append("lock owner process is not alive")
            except PermissionError:
                pass
            except OSError as exc:
                errors.append(f"cannot check lock owner process: {exc}")
        if expected_actor is not None and metadata.get("actor") != expected_actor:
            errors.append(
                f"lock actor mismatch: expected {expected_actor!r}, "
                f"found {metadata.get('actor')!r}"
            )

    if gen_id is not None:
        generation_errors = verify_generation(root, gen_id)
        result["generation_errors"] = generation_errors
        errors.extend(generation_errors)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only recovery probe")
    parser.add_argument("--root", required=True)
    parser.add_argument("--round", dest="round_id", required=True)
    parser.add_argument("--expect-active")
    parser.add_argument("--expect-head", type=int)
    parser.add_argument("--expect-state")
    parser.add_argument("--expect-actor")
    parser.add_argument("--verify-generation")
    args = parser.parse_args(argv)
    result = probe(
        args.root,
        args.round_id,
        expected_active=args.expect_active,
        expected_head=args.expect_head,
        expected_state=args.expect_state,
        expected_actor=args.expect_actor,
        gen_id=args.verify_generation,
    )
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 1 if result["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())

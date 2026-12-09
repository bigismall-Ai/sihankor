"""Generation directories, evidence classification, and byte-level checks."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import stat
from pathlib import Path
from typing import Any


CONTROL_MANIFEST = ".recovery-manifest.json"
MANIFEST_FORMAT = "sihankor-governance-generation-v1"
_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_DB_SUFFIXES = {".db", ".sqlite", ".sqlite3"}
_TEXT_SUFFIXES = {".json", ".ndjson", ".jsonl", ".txt", ".md"}


class GenerationError(RuntimeError):
    """A generation is incomplete, inconsistent, or unsafe to inspect."""


def candidate_gen_id(round_id: str) -> str:
    if not isinstance(round_id, str) or not _SAFE_ID.fullmatch(round_id):
        raise GenerationError("round_id must be a safe relative identifier")
    return f"{round_id}-candidate"


def _safe_gen_id(gen_id: str) -> str:
    if not isinstance(gen_id, str) or not _SAFE_ID.fullmatch(gen_id):
        raise GenerationError("gen_id must be a safe relative identifier")
    return gen_id


def classify(relative_path: str) -> str:
    """Classify known scene artifacts without interpreting unknown bytes."""

    path = Path(relative_path)
    parts = path.parts
    name = path.name.lower()
    suffix = path.suffix.lower()
    top = parts[0].lower() if len(parts) > 1 else ""

    if relative_path == CONTROL_MANIFEST:
        return "control"
    if relative_path == "manifest.json":
        return "control"
    if top in {"pages", "page"}:
        return "page"
    if (
        top in {"index", "indexes"}
        or name.startswith("index.")
        or suffix == ".index"
    ):
        return "index"
    if top in {"locks", "lock"} or suffix == ".lock":
        return "lock"
    if (
        top in {"markers", "marker"}
        or name in {"marker.ndjson", "markers.ndjson"}
        or "marker" in name
    ):
        return "marker"
    if name.endswith("-wal") or top == "wal":
        return "wal"
    if name.endswith("-shm") or top == "shm":
        return "shm"
    if suffix in _DB_SUFFIXES:
        return "main_db"
    return "unknown"


def is_temporary_page(relative_path: str) -> bool:
    path = Path(relative_path)
    lowered = path.name.lower()
    return (
        lowered.startswith(".")
        or lowered.startswith("tmp")
        or path.suffix.lower() in {".tmp", ".partial", ".part"}
    )


def scan_tree(
    directory: str | os.PathLike[str],
) -> tuple[list[str], list[str], list[str]]:
    """Return relative file paths, directory paths, and unsafe-entry errors."""

    root = Path(directory)
    if not root.exists() or not root.is_dir() or root.is_symlink():
        return [], [], [f"not a regular directory: {root}"]

    files: list[str] = []
    directories: list[str] = []
    errors: list[str] = []

    def visit(current: Path, relative: Path) -> None:
        try:
            entries = sorted(os.scandir(current), key=lambda item: item.name)
        except OSError as exc:
            errors.append(f"directory scan failed for {current}: {exc}")
            return
        for entry in entries:
            rel = relative / entry.name
            rel_text = rel.as_posix()
            try:
                if entry.is_symlink():
                    errors.append(f"symlink is not byte evidence: {rel_text}")
                elif entry.is_dir(follow_symlinks=False):
                    directories.append(rel_text)
                    visit(Path(entry.path), rel)
                elif entry.is_file(follow_symlinks=False):
                    files.append(rel_text)
                else:
                    errors.append(f"special file is not byte evidence: {rel_text}")
            except OSError as exc:
                errors.append(f"cannot classify {rel_text}: {exc}")

    visit(root, Path())
    return sorted(files), sorted(directories), errors


def files_equal(left: str | os.PathLike[str], right: str | os.PathLike[str]) -> bool:
    """Compare two files byte-for-byte without a digest."""

    a = Path(left)
    b = Path(right)
    try:
        if a.stat().st_size != b.stat().st_size:
            return False
        with a.open("rb") as left_handle, b.open("rb") as right_handle:
            while True:
                left_chunk = left_handle.read(1024 * 1024)
                right_chunk = right_handle.read(1024 * 1024)
                if left_chunk != right_chunk:
                    return False
                if not left_chunk:
                    return True
    except OSError:
        return False


def _copy_file(source: Path, destination: Path) -> None:
    mode = stat.S_IMODE(source.stat().st_mode)
    source_fd = os.open(source, os.O_RDONLY)
    try:
        destination_fd = os.open(
            destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode
        )
        try:
            while True:
                chunk = os.read(source_fd, 1024 * 1024)
                if not chunk:
                    break
                offset = 0
                while offset < len(chunk):
                    written = os.write(destination_fd, chunk[offset:])
                    if written <= 0:
                        raise GenerationError(
                            f"short copy write for {destination}"
                        )
                    offset += written
            os.fsync(destination_fd)
        finally:
            os.close(destination_fd)
    finally:
        os.close(source_fd)
    try:
        os.chmod(destination, mode)
    except OSError as exc:
        raise GenerationError(f"cannot preserve mode for {destination}: {exc}") from exc


def copy_tree(
    source: str | os.PathLike[str],
    destination: str | os.PathLike[str],
    *,
    ignore_control_manifest: bool = False,
) -> list[str]:
    """Copy a scene into a new directory and compare every copied byte.

    The destination is never reused.  On failure the partial destination is
    deliberately left in place as residual evidence.
    """

    source_root = Path(source)
    destination_root = Path(destination)
    files, directories, errors = scan_tree(source_root)
    if errors:
        return errors

    try:
        destination_root.mkdir(parents=True, exist_ok=False)
    except OSError as exc:
        return [f"cannot create residual destination {destination_root}: {exc}"]

    selected_files = [
        item
        for item in files
        if not (ignore_control_manifest and item == CONTROL_MANIFEST)
    ]
    selected_dirs = list(directories)
    if ignore_control_manifest and CONTROL_MANIFEST in selected_files:
        selected_files.remove(CONTROL_MANIFEST)

    for relative in sorted(selected_dirs, key=lambda item: (item.count("/"), item)):
        try:
            (destination_root / relative).mkdir(exist_ok=True)
        except OSError as exc:
            return [f"cannot create directory {relative}: {exc}"]

    for relative in selected_files:
        source_path = source_root / relative
        destination_path = destination_root / relative
        try:
            _copy_file(source_path, destination_path)
        except (OSError, GenerationError) as exc:
            return [f"copy failed for {relative}: {exc}"]
        if not files_equal(source_path, destination_path):
            return [f"byte comparison failed for {relative}"]
    return []


def compare_tree_bytes(
    left: str | os.PathLike[str],
    right: str | os.PathLike[str],
    *,
    ignore_control_manifest: bool = False,
) -> list[str]:
    """Compare two complete scene trees by path and by byte content."""

    left_files, left_dirs, left_errors = scan_tree(left)
    right_files, right_dirs, right_errors = scan_tree(right)
    errors = list(left_errors) + list(right_errors)
    if ignore_control_manifest:
        left_files = [item for item in left_files if item != CONTROL_MANIFEST]
        right_files = [item for item in right_files if item != CONTROL_MANIFEST]

    left_set = set(left_files)
    right_set = set(right_files)
    for relative in sorted(left_set - right_set):
        errors.append(f"missing from comparison target: {relative}")
    for relative in sorted(right_set - left_set):
        errors.append(f"unexpected in comparison target: {relative}")
    if set(left_dirs) != set(right_dirs):
        errors.append("directory sets differ")

    left_root = Path(left)
    right_root = Path(right)
    for relative in sorted(left_set & right_set):
        if not files_equal(left_root / relative, right_root / relative):
            errors.append(f"byte mismatch: {relative}")
    return errors


def _line_count(path: Path, kind: str) -> int | None:
    if kind not in {"page", "marker", "control"} and path.suffix.lower() not in _TEXT_SUFFIXES:
        return None
    try:
        raw = path.read_bytes()
        text = raw.decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    return len(text.splitlines())


def make_manifest(
    directory: str | os.PathLike[str],
    *,
    kind: str,
    round_id: str,
    source_active: str | None = None,
    gen_id: str | None = None,
    origin: str | None = None,
    complete: bool = True,
    errors: list[str] | None = None,
) -> dict[str, Any]:
    root = Path(directory)
    files, directories, scan_errors = scan_tree(root)
    entries: list[dict[str, Any]] = []
    for relative in files:
        if relative == CONTROL_MANIFEST:
            continue
        path = root / relative
        artifact_kind = classify(relative)
        try:
            size = path.stat().st_size
        except OSError as exc:
            scan_errors.append(f"cannot stat {relative}: {exc}")
            continue
        entry: dict[str, Any] = {
            "path": relative,
            "kind": artifact_kind,
            "size": size,
        }
        lines = _line_count(path, artifact_kind)
        if lines is not None:
            entry["lines"] = lines
        entries.append(entry)

    manifest: dict[str, Any] = {
        "format": MANIFEST_FORMAT,
        "kind": kind,
        "round_id": round_id,
        "gen_id": gen_id,
        "source_active": source_active,
        "origin": origin,
        "complete": complete,
        "files": entries,
        "directories": directories,
        "errors": list(errors or []),
    }
    if scan_errors:
        manifest["scan_errors"] = scan_errors
    return manifest


def write_manifest(directory: str | os.PathLike[str], manifest: dict[str, Any]) -> Path:
    path = Path(directory) / CONTROL_MANIFEST
    payload = (
        json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    ).encode("utf-8")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        offset = 0
        while offset < len(payload):
            written = os.write(fd, payload[offset:])
            if written <= 0:
                raise GenerationError(f"short manifest write: {path}")
            offset += written
        os.fsync(fd)
    finally:
        os.close(fd)
    return path


def read_manifest(directory: str | os.PathLike[str]) -> tuple[dict[str, Any], list[str]]:
    path = Path(directory) / CONTROL_MANIFEST
    if not path.exists():
        return {}, [f"missing control manifest: {path}"]
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return {}, [f"invalid control manifest {path}: {exc}"]
    if not isinstance(value, dict):
        return {}, [f"control manifest is not an object: {path}"]
    return value, []


def sqlite_integrity_errors(path: Path) -> list[str]:
    """Run SQLite's own integrity check without replaying WAL or writing SHM."""

    try:
        uri = path.resolve().as_uri() + "?mode=ro&immutable=1"
        connection = sqlite3.connect(uri, uri=True)
        try:
            connection.execute("PRAGMA query_only=ON")
            rows = connection.execute("PRAGMA integrity_check").fetchall()
        finally:
            connection.close()
    except sqlite3.Error as exc:
        return [f"SQLite integrity_check failed for {path.name}: {exc}"]
    if rows != [("ok",)]:
        return [
            f"SQLite integrity_check failed for {path.name}: "
            + "; ".join(str(row[0]) for row in rows)
        ]
    return []


def _validate_lock_artifact(path: Path, relative: str) -> list[str]:
    if path.suffix.lower() != ".json":
        return [f"lock artifact has unknown holder/state: {relative}"]
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return [f"lock artifact is unreadable: {relative}: {exc}"]
    if not isinstance(value, dict):
        return [f"lock artifact is not an object: {relative}"]
    if value.get("state") not in {"released", "free"}:
        return [f"lock artifact is held or has unknown state: {relative}"]
    holder = value.get("holder")
    if holder is not None and holder not in ("", "none"):
        return [f"lock artifact has a holder: {relative}"]
    return []


def _validate_marker_artifact(path: Path, relative: str) -> list[str]:
    if path.suffix.lower() not in {".ndjson", ".jsonl"}:
        return [f"marker artifact is not complete NDJSON: {relative}"]
    try:
        raw = path.read_bytes()
        text = raw.decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return [f"marker artifact is unreadable: {relative}: {exc}"]
    if raw and not raw.endswith(b"\n"):
        return [f"marker artifact has a residual tail: {relative}"]
    errors: list[str] = []
    for line_no, line in enumerate(text.splitlines(), start=1):
        if not line:
            errors.append(f"marker artifact {relative}:{line_no} is blank")
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            errors.append(f"marker artifact {relative}:{line_no} is not JSON")
            continue
        if not isinstance(value, dict):
            errors.append(f"marker artifact {relative}:{line_no} is not an object")
    return errors


def _validate_pages(
    root: Path, page_files: list[str]
) -> tuple[list[str], dict[str, str]]:
    errors: list[str] = []
    page_lines: dict[str, bytes] = {}
    parents: dict[str, list[str]] = {}

    for relative in page_files:
        if is_temporary_page(relative):
            errors.append(f"temporary/residual page is not committed: {relative}")
            continue
        path = root / relative
        if path.suffix.lower() not in {".json", ".ndjson", ".jsonl"}:
            # Opaque page bytes are preserved, but no semantic claim is made.
            try:
                page_lines[relative] = path.read_bytes()
            except OSError as exc:
                errors.append(f"page is unreadable: {relative}: {exc}")
            continue
        try:
            raw = path.read_bytes()
            text = raw.decode("utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            errors.append(f"page is unreadable: {relative}: {exc}")
            continue
        if raw and not raw.endswith(b"\n"):
            errors.append(f"page has a residual tail: {relative}")
        for line_no, line in enumerate(text.splitlines(), start=1):
            if not line:
                errors.append(f"page {relative}:{line_no} is blank")
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                errors.append(f"page {relative}:{line_no} is not JSON")
                continue
            if not isinstance(value, dict):
                errors.append(f"page {relative}:{line_no} is not an object")
                continue
            page_id = value.get("page_id", value.get("id", relative))
            if not isinstance(page_id, str) or not page_id:
                errors.append(f"page {relative}:{line_no} has invalid page_id")
                continue
            encoded = line.encode("utf-8")
            previous = page_lines.get(page_id)
            if previous is not None and previous != encoded:
                errors.append(f"same page_id has different bytes: {page_id}")
            else:
                page_lines[page_id] = encoded
            parent_value = value.get("parents", value.get("parent"))
            if parent_value is None:
                parents[page_id] = []
            elif isinstance(parent_value, list):
                parents[page_id] = [item for item in parent_value if isinstance(item, str)]
            elif isinstance(parent_value, str):
                parents[page_id] = [parent_value]
            else:
                errors.append(f"page {page_id} has invalid parent reference")

    known = set(page_lines)
    for page_id, page_parents in parents.items():
        for parent in page_parents:
            if parent not in known:
                errors.append(f"page {page_id} has missing parent {parent}")
    return errors, {key: "present" for key in sorted(known)}


def validate_matrix(
    directory: str | os.PathLike[str],
) -> tuple[list[str], list[str], dict[str, Any]]:
    """Validate the seven-class scene matrix without repairing any artifact."""

    root = Path(directory)
    files, _directories, errors = scan_tree(root)
    warnings: list[str] = []
    derived: dict[str, Any] = {"index": {}, "shm": [], "wal": [], "locks": []}
    pages: list[str] = []
    main_databases: list[str] = []

    for relative in files:
        if relative == CONTROL_MANIFEST:
            continue
        kind = classify(relative)
        path = root / relative
        if kind == "unknown":
            errors.append(f"unknown artifact is not guessed: {relative}")
            continue
        if kind == "page":
            pages.append(relative)
        elif kind == "main_db":
            main_databases.append(relative)
            errors.extend(sqlite_integrity_errors(path))
        elif kind == "wal":
            derived["wal"].append(relative)
            try:
                if path.stat().st_size != 0:
                    errors.append(
                        "non-empty WAL requires separate staging replay authorization: "
                        + relative
                    )
            except OSError as exc:
                errors.append(f"cannot stat WAL {relative}: {exc}")
        elif kind == "shm":
            # SHM is retained as scene evidence and is never promoted to authority.
            derived["shm"].append(relative)
        elif kind == "index":
            if path.suffix.lower() in _DB_SUFFIXES:
                integrity = sqlite_integrity_errors(path)
                if integrity:
                    derived["index"][relative] = "invalid"
                    errors.extend(integrity)
                else:
                    derived["index"][relative] = "valid"
            else:
                derived["index"][relative] = "opaque-derived"
        elif kind == "lock":
            derived["locks"].append(relative)
            errors.extend(_validate_lock_artifact(path, relative))
        elif kind == "marker":
            errors.extend(_validate_marker_artifact(path, relative))
        elif kind == "control":
            continue

    if not main_databases:
        errors.append("scene has no main SQLite database")
    page_errors, page_state = _validate_pages(root, pages)
    errors.extend(page_errors)
    derived["pages"] = page_state
    if derived["shm"]:
        warnings.append("SHM preserved as non-authoritative evidence")
    return errors, warnings, derived


def _safe_relative(relative: str) -> bool:
    if not isinstance(relative, str) or not relative or Path(relative).is_absolute():
        return False
    return all(part not in {"", ".", ".."} for part in Path(relative).parts)


def _resolve_inside(root: Path, relative: str) -> Path | None:
    if not _safe_relative(relative):
        return None
    candidate = (root / relative).resolve()
    try:
        candidate.relative_to(root.resolve())
    except ValueError:
        return None
    return candidate


def verify_generation_dir(root: str | os.PathLike[str], gen_id: str) -> list[str]:
    """Read-only verification of one candidate generation."""

    root_path = Path(root)
    try:
        safe_id = _safe_gen_id(gen_id)
    except GenerationError as exc:
        return [str(exc)]
    directory = root_path / "generations" / safe_id
    manifest, errors = read_manifest(directory)
    if errors:
        return errors
    if manifest.get("format") != MANIFEST_FORMAT:
        errors.append("unsupported generation manifest format")
    if manifest.get("kind") != "generation":
        errors.append("control manifest is not a generation manifest")
    if manifest.get("gen_id") != safe_id:
        errors.append("generation id does not match manifest")
    if manifest.get("complete") is not True:
        errors.append("generation manifest is not complete")
    if manifest.get("errors"):
        errors.append("generation manifest records unresolved errors")
    if manifest.get("scan_errors"):
        errors.append("generation manifest records scan errors")

    files, directories, scan_errors = scan_tree(directory)
    errors.extend(scan_errors)
    files = [item for item in files if item != CONTROL_MANIFEST]
    manifest_files = manifest.get("files")
    if not isinstance(manifest_files, list):
        errors.append("generation manifest has no file list")
        manifest_files = []
    declared: dict[str, dict[str, Any]] = {}
    for entry in manifest_files:
        if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
            errors.append("generation manifest has a malformed file entry")
            continue
        relative = entry["path"]
        if not _safe_relative(relative):
            errors.append(f"generation manifest has unsafe path: {relative!r}")
            continue
        if relative in declared:
            errors.append(f"generation manifest declares file twice: {relative}")
        declared[relative] = entry

    actual = set(files)
    for relative in sorted(set(declared) - actual):
        errors.append(f"generation file missing: {relative}")
    for relative in sorted(actual - set(declared)):
        errors.append(f"generation file is undeclared: {relative}")
    if manifest.get("directories") != directories:
        errors.append("generation directory set differs from manifest")

    for relative in sorted(actual & set(declared)):
        path = directory / relative
        entry = declared[relative]
        try:
            size = path.stat().st_size
        except OSError as exc:
            errors.append(f"cannot stat generation file {relative}: {exc}")
            continue
        if entry.get("size") != size:
            errors.append(
                f"generation size mismatch for {relative}: "
                f"declared {entry.get('size')}, found {size}"
            )
        if entry.get("kind") != classify(relative):
            errors.append(f"generation artifact class changed: {relative}")
        if "lines" in entry:
            actual_lines = _line_count(path, classify(relative))
            if actual_lines != entry["lines"]:
                errors.append(
                    f"generation line-count mismatch for {relative}: "
                    f"declared {entry['lines']}, found {actual_lines}"
                )

    origin = manifest.get("origin")
    if origin is not None:
        origin_path = _resolve_inside(root_path, origin)
        if origin_path is None or not origin_path.is_dir():
            errors.append("generation byte-comparison origin is missing or unsafe")
        else:
            errors.extend(
                compare_tree_bytes(
                    origin_path, directory, ignore_control_manifest=True
                )
            )

    matrix_errors, _warnings, _derived = validate_matrix(directory)
    errors.extend(matrix_errors)
    return errors

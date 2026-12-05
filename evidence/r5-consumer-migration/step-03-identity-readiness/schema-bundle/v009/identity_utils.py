"""Shared SHA-256 and single-fd file identity helpers for the v009 gates."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any


class IdentityChangedError(RuntimeError):
    pass


def canonical_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _stat_signature(stat: os.stat_result) -> tuple[int, int, int, int, int, int, int]:
    return (
        int(stat.st_dev),
        int(stat.st_ino),
        int(stat.st_mode),
        int(stat.st_size),
        int(stat.st_mtime_ns),
        int(stat.st_ctime_ns),
        int(stat.st_nlink),
    )


def identity_from_stat(stat: os.stat_result, relative_path: str, sha256: str) -> dict[str, Any]:
    return {
        "relative_path": relative_path,
        "sha256": sha256,
        "device_id": int(stat.st_dev),
        "inode": int(stat.st_ino),
        "mode": int(stat.st_mode),
        "size_bytes": int(stat.st_size),
        "mtime_ns": int(stat.st_mtime_ns),
        "ctime_ns": int(stat.st_ctime_ns),
        "nlink": int(stat.st_nlink),
    }


def read_fd_identity(path: Path, relative_path: str | None = None) -> tuple[bytes, dict[str, Any]]:
    """Read one file descriptor and reject before/after fstat drift."""
    resolved = path.resolve()
    relative = relative_path or resolved.name
    fd = os.open(resolved, os.O_RDONLY)
    try:
        before = os.fstat(fd)
        chunks: list[bytes] = []
        while True:
            chunk = os.read(fd, 1024 * 1024)
            if not chunk:
                break
            chunks.append(chunk)
        after = os.fstat(fd)
    finally:
        os.close(fd)
    if _stat_signature(before) != _stat_signature(after):
        raise IdentityChangedError(f"file identity changed while reading: {relative}")
    data = b"".join(chunks)
    return data, identity_from_stat(after, relative, sha256_bytes(data))


def governance_payload(manifest: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in manifest.items() if key != "schema_bundle_governance_sha256"}


def governance_sha256(manifest: dict[str, Any]) -> str:
    return sha256_bytes(canonical_bytes(governance_payload(manifest)))


def candidate_manifest_sha256(manifest: dict[str, Any]) -> str:
    payload = {
        key: value
        for key, value in manifest.items()
        if key not in {"schema_bundle_governance_sha256", "candidate_manifest_sha256"}
    }
    return sha256_bytes(canonical_bytes(payload))


def iter_artifacts(directory: Path) -> list[Path]:
    if not directory.exists():
        return []
    result = []
    for path in directory.rglob("*"):
        if not path.is_file():
            continue
        if "__pycache__" in path.parts or path.suffix == ".pyc":
            continue
        result.append(path)
    return sorted(result, key=lambda item: item.relative_to(directory.parent).as_posix())


def collect_external_artifacts(root: Path) -> list[dict[str, Any]]:
    artifacts: list[dict[str, Any]] = []
    for dirname in ("b1", "sidecar", "mappings", "integration"):
        for path in iter_artifacts(root / dirname):
            relative = path.relative_to(root).as_posix()
            _, identity = read_fd_identity(path, relative)
            artifacts.append({
                "path": relative,
                "sha256": identity["sha256"],
                "size_bytes": identity["size_bytes"],
                "file_identity": identity,
            })
    return sorted(artifacts, key=lambda item: item["path"])

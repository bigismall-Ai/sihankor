"""Fail-closed, read-only filesystem evidence view.

No write method is exposed.  Every component is opened without following
symlinks, and both directories and regular files must have zero write bits.
The check is deliberately based on mode bits, not the caller's uid/root powers.
"""
from __future__ import annotations

import os
from pathlib import Path
import stat
from typing import Iterator

from .contracts import (
    ContractViolation,
    EvidenceFace,
    EvidenceMissing,
    EvidenceRef,
    ReadOnlyViolation,
)

_WRITE_BITS = stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH


class EvidenceView:
    """A real evidence-tree view bound to an independent acceptor process."""

    def __init__(self, descriptor: EvidenceFace):
        if not isinstance(descriptor, EvidenceFace):
            raise ContractViolation("descriptor must be EvidenceFace")
        self.descriptor = descriptor

    @property
    def root(self) -> Path:
        return Path(self.descriptor.root).absolute()

    def _check_mode(self, info: os.stat_result, path: Path) -> None:
        if info.st_mode & _WRITE_BITS:
            raise ReadOnlyViolation(f"evidence path has write permission bits: {path}")
        if not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
            raise ReadOnlyViolation(f"evidence path is not a regular file/directory: {path}")

    def _walk(self) -> Iterator[Path]:
        """Walk without following links; lstat every ancestor including root."""
        root = self.root
        try:
            root_info = root.lstat()
        except OSError as exc:
            raise EvidenceMissing(f"evidence root is missing: {root}") from exc
        self._check_mode(root_info, root)
        if not stat.S_ISDIR(root_info.st_mode):
            raise ReadOnlyViolation(f"evidence root is not a real directory: {root}")
        yield root
        pending = [root]
        while pending:
            directory = pending.pop()
            try:
                with os.scandir(directory) as entries:
                    children = sorted(entries, key=lambda item: item.name)
            except OSError as exc:
                raise EvidenceMissing(f"cannot list evidence directory: {directory}") from exc
            for entry in children:
                path = Path(entry.path)
                try:
                    info = entry.stat(follow_symlinks=False)
                except OSError as exc:
                    raise EvidenceMissing(f"cannot stat evidence path: {path}") from exc
                self._check_mode(info, path)
                yield path
                if stat.S_ISDIR(info.st_mode):
                    pending.append(path)

    def assert_read_only(self) -> None:
        if not self.descriptor.read_only:
            raise ReadOnlyViolation("evidence face is declared writable")
        for _ in self._walk():
            pass

    def _open_parent(self, relative_path: str) -> int:
        parts = Path(relative_path).parts
        fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            for part in parts[:-1]:
                next_fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                os.close(fd)
                fd = next_fd
            return fd
        except OSError as exc:
            os.close(fd)
            raise EvidenceMissing(f"evidence directory is unavailable: {relative_path}") from exc

    def read_bytes(self, ref: EvidenceRef) -> bytes:
        if not isinstance(ref, EvidenceRef):
            raise ContractViolation("ref must be EvidenceRef")
        if ref.copy_id not in self.descriptor.copy_ids:
            raise ContractViolation("evidence ref copy is not declared by the face")
        relative = Path(ref.relative_path)
        if relative.is_absolute() or not relative.parts or ".." in relative.parts:
            raise ContractViolation("evidence path escapes the face")
        self.assert_read_only()
        parent_fd = self._open_parent(ref.relative_path)
        try:
            try:
                file_fd = os.open(
                    relative.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent_fd,
                )
            except OSError as exc:
                raise EvidenceMissing(f"missing evidence {ref.evidence_id!r}: {ref.relative_path}") from exc
            try:
                info = os.fstat(file_fd)
                self._check_mode(info, Path(ref.relative_path))
                if not stat.S_ISREG(info.st_mode):
                    raise ReadOnlyViolation(f"evidence is not a regular file: {ref.relative_path}")
                with os.fdopen(file_fd, "rb", closefd=False) as stream:
                    data = stream.read()
                # A concurrent chmod must not turn a completed read into a pass.
                self._check_mode(os.fstat(file_fd), Path(ref.relative_path))
                return data
            finally:
                os.close(file_fd)
        finally:
            os.close(parent_fd)

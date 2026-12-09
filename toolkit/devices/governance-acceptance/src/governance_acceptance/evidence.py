"""Fail-closed, read-only filesystem evidence view.

No write method is exposed.  The evidence root and every component below it are
opened relative to a pinned directory descriptor with ``O_NOFOLLOW``.  Each
open is checked against ``lstat``/``fstat`` device and inode identities before
and after use, so a path cannot be swapped between the check and the read.
"""
from __future__ import annotations

import errno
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
    _relative_path_parts,
)

_WRITE_BITS = stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH
_DIR_FLAGS = (
    os.O_RDONLY
    | getattr(os, "O_DIRECTORY", 0)
    | getattr(os, "O_NOFOLLOW", 0)
    | getattr(os, "O_CLOEXEC", 0)
)
_FILE_FLAGS = (
    os.O_RDONLY
    | getattr(os, "O_NOFOLLOW", 0)
    | getattr(os, "O_NONBLOCK", 0)
    | getattr(os, "O_CLOEXEC", 0)
)


def _identity(info: os.stat_result | tuple[int, int]) -> tuple[int, int]:
    if isinstance(info, os.stat_result):
        return info.st_dev, info.st_ino
    return info[0], info[1]


def _same_identity(left: os.stat_result | tuple[int, int],
                   right: os.stat_result | tuple[int, int]) -> bool:
    return _identity(left) == _identity(right)


class EvidenceView:
    """A real evidence-tree view bound to an independent acceptor process."""

    def __init__(self, descriptor: EvidenceFace):
        if not isinstance(descriptor, EvidenceFace):
            raise ContractViolation("descriptor must be EvidenceFace")
        self.descriptor = descriptor

    @property
    def root(self) -> Path:
        raw = self.descriptor.root
        if "\x00" in raw:
            raise ContractViolation("evidence root must not contain NUL")
        normalized = raw.replace(os.altsep, os.sep) if os.altsep else raw
        if normalized.startswith(os.sep * 2):
            raise ContractViolation("evidence root must not contain empty path components")
        raw_parts = normalized.split(os.sep)
        if ".." in raw_parts:
            raise ContractViolation("evidence root must not contain parent traversal")
        if any(part == "" for part in raw_parts[1:]):
            raise ContractViolation("evidence root must not contain empty path components")
        return Path(normalized).absolute()

    @staticmethod
    def _require_secure_open() -> None:
        if (
            not hasattr(os, "O_NOFOLLOW")
            or not hasattr(os, "O_DIRECTORY")
            or os.open not in os.supports_dir_fd
            or os.stat not in os.supports_dir_fd
            or os.listdir not in os.supports_fd
        ):
            raise ReadOnlyViolation("secure directory-relative evidence opens are unavailable")

    @staticmethod
    def _raise_open_error(exc: OSError, path: Path | str) -> None:
        if exc.errno in (errno.ELOOP, errno.ENOTDIR):
            raise ReadOnlyViolation(f"evidence path is not a safe file/directory: {path}") from exc
        raise EvidenceMissing(f"evidence path is unavailable: {path}") from exc

    def _check_mode(self, info: os.stat_result, path: Path) -> None:
        if stat.S_ISLNK(info.st_mode):
            raise ReadOnlyViolation(f"evidence path is a symlink: {path}")
        if info.st_mode & _WRITE_BITS:
            raise ReadOnlyViolation(f"evidence path has write permission bits: {path}")
        if not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
            raise ReadOnlyViolation(f"evidence path is not a regular file/directory: {path}")

    @staticmethod
    def _close_fds(fds: list[int]) -> None:
        for fd in reversed(fds):
            os.close(fd)

    def _open_root(self) -> tuple[int, tuple[int, int]]:
        self._require_secure_open()
        root = self.root
        try:
            before = os.lstat(root)
        except OSError as exc:
            self._raise_open_error(exc, root)
        self._check_mode(before, root)
        if not stat.S_ISDIR(before.st_mode):
            raise ReadOnlyViolation(f"evidence root is not a real directory: {root}")
        try:
            fd = os.open(root, _DIR_FLAGS)
        except OSError as exc:
            self._raise_open_error(exc, root)
        try:
            try:
                opened = os.fstat(fd)
            except OSError as exc:
                self._raise_open_error(exc, root)
            if not _same_identity(before, opened):
                raise ReadOnlyViolation(f"evidence root changed while opening: {root}")
            self._check_mode(opened, root)
            if not stat.S_ISDIR(opened.st_mode):
                raise ReadOnlyViolation(f"evidence root is not a real directory: {root}")
            try:
                after = os.lstat(root)
            except OSError as exc:
                self._raise_open_error(exc, root)
            if not _same_identity(opened, after):
                raise ReadOnlyViolation(f"evidence root changed while opening: {root}")
            self._check_mode(after, root)
            return fd, _identity(opened)
        except BaseException:
            os.close(fd)
            raise

    def _stat_at(self, name: str, parent_fd: int, path: Path) -> os.stat_result:
        try:
            return os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
        except OSError as exc:
            self._raise_open_error(exc, path)

    def _open_child_directory(self, parent_fd: int, name: str,
                              path: Path) -> tuple[int, tuple[int, int]]:
        before = self._stat_at(name, parent_fd, path)
        self._check_mode(before, path)
        if not stat.S_ISDIR(before.st_mode):
            raise ReadOnlyViolation(f"evidence path is not a real directory: {path}")
        try:
            fd = os.open(name, _DIR_FLAGS, dir_fd=parent_fd)
        except OSError as exc:
            self._raise_open_error(exc, path)
        try:
            try:
                opened = os.fstat(fd)
            except OSError as exc:
                self._raise_open_error(exc, path)
            if not _same_identity(before, opened):
                raise ReadOnlyViolation(f"evidence directory changed while opening: {path}")
            self._check_mode(opened, path)
            if not stat.S_ISDIR(opened.st_mode):
                raise ReadOnlyViolation(f"evidence path is not a real directory: {path}")
            after = self._stat_at(name, parent_fd, path)
            if not _same_identity(opened, after):
                raise ReadOnlyViolation(f"evidence directory changed while opening: {path}")
            self._check_mode(after, path)
            return fd, _identity(opened)
        except BaseException:
            os.close(fd)
            raise

    def _open_regular_file(self, parent_fd: int, name: str,
                           path: Path) -> tuple[int, tuple[int, int]]:
        before = self._stat_at(name, parent_fd, path)
        self._check_mode(before, path)
        if not stat.S_ISREG(before.st_mode):
            raise ReadOnlyViolation(f"evidence is not a regular file: {path}")
        try:
            fd = os.open(name, _FILE_FLAGS, dir_fd=parent_fd)
        except OSError as exc:
            self._raise_open_error(exc, path)
        try:
            try:
                opened = os.fstat(fd)
            except OSError as exc:
                self._raise_open_error(exc, path)
            if not _same_identity(before, opened):
                raise ReadOnlyViolation(f"evidence file changed while opening: {path}")
            self._check_mode(opened, path)
            if not stat.S_ISREG(opened.st_mode):
                raise ReadOnlyViolation(f"evidence is not a regular file: {path}")
            after = self._stat_at(name, parent_fd, path)
            if not _same_identity(opened, after):
                raise ReadOnlyViolation(f"evidence file changed while opening: {path}")
            self._check_mode(after, path)
            return fd, _identity(opened)
        except BaseException:
            os.close(fd)
            raise

    def _walk_fd(self, fd: int, path: Path, parent_fd: int | None,
                 name: str | None, expected: tuple[int, int]) -> Iterator[Path]:
        try:
            names = sorted(os.listdir(fd))
        except OSError as exc:
            self._raise_open_error(exc, path)
        seen: list[tuple[str, Path, tuple[int, int]]] = []
        for child_name in names:
            child_path = path / child_name
            info = self._stat_at(child_name, fd, child_path)
            self._check_mode(info, child_path)
            identity = _identity(info)
            seen.append((child_name, child_path, identity))
            yield child_path
            if stat.S_ISDIR(info.st_mode):
                child_fd, child_identity = self._open_child_directory(fd, child_name, child_path)
                try:
                    yield from self._walk_fd(child_fd, child_path, fd, child_name, child_identity)
                finally:
                    os.close(child_fd)
        for child_name, child_path, identity in seen:
            current = self._stat_at(child_name, fd, child_path)
            self._check_mode(current, child_path)
            if not _same_identity(identity, current):
                raise ReadOnlyViolation(f"evidence path changed during traversal: {child_path}")
        if parent_fd is not None and name is not None:
            current = self._stat_at(name, parent_fd, path)
            self._check_mode(current, path)
            if not _same_identity(expected, current):
                raise ReadOnlyViolation(f"evidence directory changed during traversal: {path}")

    def _walk(self) -> Iterator[Path]:
        """Walk using pinned directory descriptors and reject every link."""
        root_fd, root_identity = self._open_root()
        try:
            yield self.root
            yield from self._walk_fd(root_fd, self.root, None, None, root_identity)
            try:
                current = os.lstat(self.root)
            except OSError as exc:
                self._raise_open_error(exc, self.root)
            self._check_mode(current, self.root)
            if not _same_identity(root_identity, current):
                raise ReadOnlyViolation(f"evidence root changed during traversal: {self.root}")
        finally:
            os.close(root_fd)

    def assert_read_only(self) -> None:
        if not self.descriptor.read_only:
            raise ReadOnlyViolation("evidence face is declared writable")
        for _ in self._walk():
            pass

    def _verify_chain(self, parts: tuple[str, ...],
                      expected: tuple[tuple[int, int], ...]) -> None:
        """Re-open the complete chain and prove no ancestor changed during read."""
        fds: list[int] = []
        try:
            root_fd, root_identity = self._open_root()
            fds.append(root_fd)
            if root_identity != expected[0]:
                raise ReadOnlyViolation(f"evidence root changed during read: {self.root}")
            current_fd = root_fd
            current_path = self.root
            for index, part in enumerate(parts[:-1], start=1):
                current_path = current_path / part
                next_fd, identity = self._open_child_directory(current_fd, part, current_path)
                fds.append(next_fd)
                if identity != expected[index]:
                    raise ReadOnlyViolation(f"evidence ancestor changed during read: {current_path}")
                current_fd = next_fd
            file_path = self.root.joinpath(*parts)
            file_fd, file_identity = self._open_regular_file(current_fd, parts[-1], file_path)
            fds.append(file_fd)
            if file_identity != expected[-1]:
                raise ReadOnlyViolation(f"evidence file changed during read: {file_path}")
        finally:
            self._close_fds(fds)

    def read_bytes(self, ref: EvidenceRef) -> bytes:
        if not isinstance(ref, EvidenceRef):
            raise ContractViolation("ref must be EvidenceRef")
        if ref.copy_id not in self.descriptor.copy_ids:
            raise ContractViolation("evidence ref copy is not declared by the face")
        parts = _relative_path_parts(ref.relative_path)
        self.assert_read_only()
        fds: list[int] = []
        try:
            root_fd, root_identity = self._open_root()
            fds.append(root_fd)
            expected: list[tuple[int, int]] = [root_identity]
            current_fd = root_fd
            current_path = self.root
            for part in parts[:-1]:
                current_path = current_path / part
                next_fd, identity = self._open_child_directory(current_fd, part, current_path)
                fds.append(next_fd)
                expected.append(identity)
                current_fd = next_fd
            file_path = self.root.joinpath(*parts)
            file_fd, file_identity = self._open_regular_file(current_fd, parts[-1], file_path)
            fds.append(file_fd)
            expected.append(file_identity)
            try:
                with os.fdopen(file_fd, "rb", closefd=False) as stream:
                    data = stream.read()
            except OSError as exc:
                self._raise_open_error(exc, file_path)
            try:
                final_info = os.fstat(file_fd)
            except OSError as exc:
                self._raise_open_error(exc, file_path)
            self._check_mode(final_info, file_path)
            if not _same_identity(file_identity, final_info):
                raise ReadOnlyViolation(f"evidence file changed during read: {file_path}")
            path_info = self._stat_at(parts[-1], current_fd, file_path)
            self._check_mode(path_info, file_path)
            if not _same_identity(file_identity, path_info):
                raise ReadOnlyViolation(f"evidence file changed during read: {file_path}")
            self._verify_chain(parts, tuple(expected))
            return data
        finally:
            self._close_fds(fds)

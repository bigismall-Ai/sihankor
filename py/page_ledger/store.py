"""活页账 v1 页文件存储（store）——一页一文件、canonical 字节、原子写、绝不覆盖。

按施工契约 §3.3／§5 实现（experiments/rigs/spec-page-ledger-v1.md）：
    页根 <ledger_root>/pages/；文件 pg-<64hex>.json；内容＝canon(full_page) 的 UTF-8
    字节、无尾换行。写前 validate_page 全量校验（含 page_id 自寻址重算）；临时文件
    fsync 后 os.replace 原子落盘；文件已存在且字节相同＝幂等，字节不同＝PageLedgerError，
    绝不覆盖。read／iter_pages 逐文件验 canonical 字节与 page_id 重算；坏 JSON／非规范形／
    文件名与页内 ID 不符一律 fail-closed。

对外接口（spec §5；policy 参数为加法扩展：缺省读政策件，测试可注入）：
    PageStore(root: Path, *, policy: dict | None = None)
    write(page) -> Path         # 原子、幂等、异字节拒、写前全量校验
    read(page_id) -> dict       # 逐字节验 canonical＋page_id 重算；缺页即抛
    iter_pages() -> Iterator[dict]  # 逐文件验 canonical 字节与 page_id 重算
    has(page_id) -> bool
    path_for(page_id) -> Path   # 加法扩展：索引 rebuild 需要页文件落位（不抄目录算式）

边界：本件只读写页文件；不建索引（index），但父页必须在位，悬空父引用失败关闭。
写页前校验待写页可达的父指针图无环；单页 read 沿 parents 校验全部祖先存在且无环；
iter_pages 在交付前校验整图父存在与父指针无环。三类祖先 DFS 均受保守深度与
不同节点数上限约束，超限失败关闭。
不装载政策件以外的判据。索引库不入 git；本件不碰 ~/.sih 与生产库。

授权链：用户裁定 2026-12-02「台账需要优化，并行推进是常态」（活页账 v1）
→ experiments/rigs/spec-page-ledger-v1.md §3.3／§5（B 席）→ 本件
→ runtime/tests/test_page_ledger_store.py（考题面）。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import tempfile
from collections.abc import Iterator
from pathlib import Path

from .canon import canonical_json
from .errors import PageLedgerError
from .page import PAGE_ID_FIELD, compute_page_id, validate_page

# 页 ID 与页文件名闭集（小写 hex 恰 64 位）——坏形不落盘、不读盘。
PAGE_ID_RE = re.compile(r"pg:[0-9a-f]{64}")
PAGE_FILE_RE = re.compile(r"pg-[0-9a-f]{64}\.json")
# tempfile.mkstemp 的本库原子写临时件：.<页名>.<8 位随机名>.tmp。
# 随机名字符集与 CPython tempfile 默认一致；页名部分必须与本库页文件闭集同形。
ATOMIC_TMP_RE = re.compile(
    r"^\.pg-([0-9a-f]{64})\.json\.[a-z0-9_]{8}\.tmp$"
)

# 祖先 DFS 的保守资源上限：深度按父边数计（起点为 0），节点数按不同页 ID 计
# （含起点）。超限一律失败关闭；合法短链与普通 DAG 不受影响。真实签收账迁移会
# 形成三百余页的线性父链，256 的旧上限会把合法历史账误判为坏图，故保留有界
# 遍历的同时把深度上限调到 1024。
ANCESTOR_MAX_DEPTH = 1024
ANCESTOR_MAX_NODES = 4096

# 页目录扫描与单页读取的保守资源上限：目录项含非页文件；单页字节上限同时
# 约束读取累计量（不只信 st_size，避免读取中增长）。超限一律失败关闭。
PAGES_DIR_MAX_ENTRIES = 100_000
PAGE_FILE_MAX_BYTES = 8 * 1024 * 1024


def sweep_atomic_temps(root: Path, *, expected_pages: dict[str, bytes] | None = None) -> dict:
    """清理本库原子写临时件，并返回可审计读数。

    只扫 ``<root>/pages`` 这个真实目录的直接子项，且只认 ATOMIC_TMP_RE 的严格名字。
    每个候选在删除前都以 lstat／O_NOFOLLOW 再确认是普通文件、不是符号链接，且
    inode 未变化；子目录、符号链接与其它名字一律不删。

    expected_pages 非 None 时，还要求候选内嵌 page_id 有对应预期页，且候选字节是
    该页 canonical 字节的前缀（SIGKILL 可留下空文件、半截文件或完整但未 replace 的
    文件）。freeze 续做入口由此把“同名用户文件”与真正半截页区分开；None 则仅按
    严格保留名识别，供不掌握预期页的调用方使用。
    """
    root_path = Path(root).expanduser().resolve(strict=False)
    pages_dir = root_path / "pages"
    audit = {
        "state": "ok",
        "mode": "expected-page" if expected_pages is not None else "pattern-only",
        "pattern": ATOMIC_TMP_RE.pattern,
        "pages_dir": str(pages_dir),
        "non_candidates": 0,
        "removed": [],
        "skipped": [],
        "removed_count": 0,
        "skipped_count": 0,
    }
    try:
        pages_stat = pages_dir.lstat()
    except FileNotFoundError:
        audit["state"] = "missing"
        return audit
    except OSError as exc:
        raise PageLedgerError(f"原子临时件扫描：页目录不可判定：{pages_dir}（{exc}）") from exc
    if stat.S_ISLNK(pages_stat.st_mode) or not stat.S_ISDIR(pages_stat.st_mode):
        raise PageLedgerError(f"原子临时件扫描：页目录不是真实目录（拒绝清理）：{pages_dir}")

    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        dir_fd = os.open(pages_dir, flags)
    except OSError as exc:
        raise PageLedgerError(f"原子临时件扫描：页目录不可打开：{pages_dir}（{exc}）") from exc
    try:
        with os.scandir(dir_fd) as entries:
            ordered = sorted(entries, key=lambda item: item.name)
        for entry in ordered:
            match = ATOMIC_TMP_RE.fullmatch(entry.name)
            if match is None:
                audit["non_candidates"] += 1
                continue
            page_id = "pg:" + match.group(1)
            try:
                before = entry.stat(follow_symlinks=False)
            except FileNotFoundError:
                audit["skipped"].append({"name": entry.name, "reason": "vanished"})
                continue
            except OSError as exc:
                audit["skipped"].append({"name": entry.name, "reason": "stat_error",
                                         "detail": str(exc)})
                continue
            if stat.S_ISLNK(before.st_mode) or not stat.S_ISREG(before.st_mode):
                audit["skipped"].append({"name": entry.name, "reason": "not_regular_file"})
                continue

            open_flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
            try:
                file_fd = os.open(entry.name, open_flags, dir_fd=dir_fd)
            except OSError as exc:
                audit["skipped"].append({"name": entry.name, "reason": "open_error",
                                         "detail": str(exc)})
                continue
            try:
                opened = os.fstat(file_fd)
                if not stat.S_ISREG(opened.st_mode) or (
                        opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
                    audit["skipped"].append({"name": entry.name, "reason": "changed_before_read"})
                    continue
                chunks: list[bytes] = []
                while True:
                    chunk = os.read(file_fd, 1024 * 1024)
                    if not chunk:
                        break
                    chunks.append(chunk)
                raw = b"".join(chunks)
            finally:
                os.close(file_fd)

            if expected_pages is not None:
                expected = expected_pages.get(page_id)
                if expected is None:
                    audit["skipped"].append({"name": entry.name, "reason": "page_not_expected"})
                    continue
                if not expected.startswith(raw):
                    audit["skipped"].append({
                        "name": entry.name,
                        "reason": "bytes_not_expected_page_prefix",
                    })
                    continue

            try:
                current = os.stat(entry.name, dir_fd=dir_fd, follow_symlinks=False)
            except FileNotFoundError:
                audit["skipped"].append({"name": entry.name, "reason": "vanished_before_unlink"})
                continue
            except OSError as exc:
                audit["skipped"].append({"name": entry.name, "reason": "restat_error",
                                         "detail": str(exc)})
                continue
            if stat.S_ISLNK(current.st_mode) or not stat.S_ISREG(current.st_mode) or (
                    current.st_dev, current.st_ino, current.st_size, current.st_mtime_ns
                ) != (opened.st_dev, opened.st_ino, opened.st_size, opened.st_mtime_ns):
                audit["skipped"].append({"name": entry.name, "reason": "changed_before_unlink"})
                continue
            try:
                os.unlink(entry.name, dir_fd=dir_fd)
            except FileNotFoundError:
                audit["skipped"].append({"name": entry.name, "reason": "vanished_before_unlink"})
                continue
            except OSError as exc:
                audit["skipped"].append({"name": entry.name, "reason": "unlink_error",
                                         "detail": str(exc)})
                continue
            audit["removed"].append({
                "name": entry.name,
                "page_id": page_id,
                "bytes": len(raw),
                "sha256": hashlib.sha256(raw).hexdigest(),
                "mode": oct(stat.S_IMODE(opened.st_mode)),
                "uid": opened.st_uid,
                "dev": opened.st_dev,
                "inode": opened.st_ino,
            })
    finally:
        os.close(dir_fd)
    audit["removed_count"] = len(audit["removed"])
    audit["skipped_count"] = len(audit["skipped"])
    return audit


def _require_page_id(page_id) -> str:
    """page_id 必须是 pg:<64hex>；坏形即拒（防拼路径越界）。"""
    if not isinstance(page_id, str) or PAGE_ID_RE.fullmatch(page_id) is None:
        raise PageLedgerError(f"page_id 必须形如 pg:<64hex>，实得 {page_id!r}")
    return page_id


def _parent_ids(page: dict) -> list[str]:
    """取父页 ID；坏形即拒，不把坏引用静默当成无边。"""
    parents = page.get("parents")
    if not isinstance(parents, list):
        raise PageLedgerError(f"parents 必须是列表（页 {page.get(PAGE_ID_FIELD)!r}）")
    out: list[str] = []
    for parent in parents:
        try:
            out.append(_require_page_id(parent))
        except PageLedgerError as exc:
            raise PageLedgerError(
                f"父页引用不合法：页 {page.get(PAGE_ID_FIELD)!r} 引用 {parent!r}"
            ) from exc
    return out


def _require_parent_at(parent_id: str, *, child_id: str, pages_path: Path,
                       dir_fd: int) -> None:
    """要求父页是页目录内的普通文件；缺席、链接或特殊文件一律失败关闭。"""
    parent_id = _require_page_id(parent_id)
    name = f"pg-{parent_id[3:]}.json"
    display = pages_path / name
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        parent_fd = os.open(name, flags, dir_fd=dir_fd)
    except FileNotFoundError as exc:
        raise PageLedgerError(
            f"父页不存在：页 {child_id} 引用 {parent_id}（{display}）"
        ) from exc
    except OSError as exc:
        raise PageLedgerError(
            f"父页不可安全打开：页 {child_id} 引用 {parent_id}（{display}）：{exc}"
        ) from exc
    try:
        parent_stat = os.fstat(parent_fd)
    except OSError as exc:
        raise PageLedgerError(
            f"父页不可判定：页 {child_id} 引用 {parent_id}（{display}）：{exc}"
        ) from exc
    finally:
        os.close(parent_fd)
    if not stat.S_ISREG(parent_stat.st_mode):
        raise PageLedgerError(
            f"父页路径不是普通文件：页 {child_id} 引用 {parent_id}（{display}）"
        )


def _require_parents_at(page: dict, *, pages_path: Path, dir_fd: int) -> None:
    """逐父验在位；genesis 无父时自然通过。"""
    child_id = page.get(PAGE_ID_FIELD)
    for parent_id in _parent_ids(page):
        _require_parent_at(parent_id, child_id=child_id,
                           pages_path=pages_path, dir_fd=dir_fd)


def _validate_parent_graph(pages: list[dict]) -> None:
    """整图父存在与父指针无环校验；在任何页被 yield 前完成，避免半截读投影。"""
    page_ids = {page[PAGE_ID_FIELD] for page in pages}
    for page in pages:
        child_id = page[PAGE_ID_FIELD]
        for parent_id in _parent_ids(page):
            if parent_id not in page_ids:
                raise PageLedgerError(
                    f"父页不存在：页 {child_id} 引用不存在的父 {parent_id}"
                )

    pages_by_id = {page[PAGE_ID_FIELD]: page for page in pages}
    state: dict[str, int] = {}  # 1＝当前祖先路径，2＝已完整检查。
    path: list[str] = []
    path_index: dict[str, int] = {}
    visited_count = 0
    for start_id in sorted(pages_by_id):
        if state.get(start_id, 0) != 0:
            continue
        visited_count += 1
        if visited_count > ANCESTOR_MAX_NODES:
            raise PageLedgerError(
                f"祖先遍历节点数超限：{visited_count} > {ANCESTOR_MAX_NODES}"
            )
        state[start_id] = 1
        path_index[start_id] = len(path)
        path.append(start_id)
        stack = [(start_id, iter(_parent_ids(pages_by_id[start_id])))]
        while stack:
            child_id, parents = stack[-1]
            try:
                parent_id = next(parents)
            except StopIteration:
                stack.pop()
                path.pop()
                del path_index[child_id]
                state[child_id] = 2
                continue
            parent_state = state.get(parent_id, 0)
            if parent_state == 1:
                cycle = path[path_index[parent_id]:] + [parent_id]
                raise PageLedgerError("父页环：" + " -> ".join(cycle))
            if parent_state == 2:
                continue
            if len(path) > ANCESTOR_MAX_DEPTH:
                raise PageLedgerError(
                    f"祖先遍历深度超限：{len(path)} > {ANCESTOR_MAX_DEPTH}"
                )
            visited_count += 1
            if visited_count > ANCESTOR_MAX_NODES:
                raise PageLedgerError(
                    f"祖先遍历节点数超限：{visited_count} > {ANCESTOR_MAX_NODES}"
                )
            state[parent_id] = 1
            path_index[parent_id] = len(path)
            path.append(parent_id)
            stack.append((parent_id, iter(_parent_ids(pages_by_id[parent_id]))))


def _open_pages_dir(root: Path) -> tuple[Path, int]:
    """打开（必要时创建）真实页目录，并返回规范路径与目录句柄。

    根路径先规范化，之后逐级用 ``O_NOFOLLOW`` 打开；页目录本身是符号链接、
    任一后缀级件是符号链接或非目录，都在写盘前失败关闭。后续写操作全部相对
    这个目录句柄进行，避免路径串在检查后被换掉而逃出页根。
    """
    try:
        base = Path(root).expanduser().resolve(strict=False)
    except (OSError, RuntimeError) as exc:
        raise PageLedgerError(f"页根路径不可判定：{root}（{exc}）") from exc

    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        dir_fd = os.open(base.anchor, flags)
    except OSError as exc:
        raise PageLedgerError(f"页根不可打开：{base}（{exc}）") from exc
    try:
        parts = base.parts[1:] if base.is_absolute() else base.parts
        for part in parts:
            try:
                os.mkdir(part, dir_fd=dir_fd)
            except FileExistsError:
                pass
            except OSError as exc:
                raise PageLedgerError(f"页根目录不可创建：{base}（{exc}）") from exc
            try:
                next_fd = os.open(part, flags, dir_fd=dir_fd)
            except OSError as exc:
                raise PageLedgerError(
                    f"页根路径含符号链接或非目录，拒绝写入：{base}（{exc}）"
                ) from exc
            os.close(dir_fd)
            dir_fd = next_fd
        pages_path = base / "pages"
        try:
            os.mkdir("pages", dir_fd=dir_fd)
        except FileExistsError:
            pass
        except OSError as exc:
            raise PageLedgerError(f"页目录不可创建：{pages_path}（{exc}）") from exc
        try:
            pages_fd = os.open("pages", flags, dir_fd=dir_fd)
        except OSError as exc:
            raise PageLedgerError(
                f"页目录是符号链接或非目录，拒绝写入：{pages_path}（{exc}）"
            ) from exc
        return pages_path, pages_fd
    finally:
        os.close(dir_fd)


def _read_regular_at(dir_fd: int, name: str, display: Path, *,
                     missing_ok: bool = True) -> bytes | None:
    """在目录句柄内读普通文件；不跟随符号链接，不接受目录／设备／FIFO。"""
    try:
        before = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
    except FileNotFoundError:
        if missing_ok:
            return None
        raise PageLedgerError(f"页文件不存在：{display}")
    except OSError as exc:
        raise PageLedgerError(f"页路径不可判定：{display}（{exc}）") from exc
    if not stat.S_ISREG(before.st_mode):
        raise PageLedgerError(f"页路径不是普通文件，拒绝读写：{display}")
    if before.st_size > PAGE_FILE_MAX_BYTES:
        raise PageLedgerError(
            f"页文件字节数超限：{before.st_size} > {PAGE_FILE_MAX_BYTES}（{display}）"
        )

    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        file_fd = os.open(name, flags, dir_fd=dir_fd)
    except FileNotFoundError:
        if missing_ok:
            return None
        raise PageLedgerError(f"页文件不存在：{display}")
    except OSError as exc:
        raise PageLedgerError(f"页文件不可安全打开：{display}（{exc}）") from exc
    try:
        try:
            opened = os.fstat(file_fd)
            if not stat.S_ISREG(opened.st_mode) or (
                    opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
                raise PageLedgerError(f"页路径在检查后发生变化，拒绝读写：{display}")
            if opened.st_size > PAGE_FILE_MAX_BYTES:
                raise PageLedgerError(
                    f"页文件字节数超限：{opened.st_size} > {PAGE_FILE_MAX_BYTES}（{display}）"
                )
            chunks: list[bytes] = []
            total = 0
            while True:
                chunk = os.read(file_fd, min(1024 * 1024, PAGE_FILE_MAX_BYTES + 1 - total))
                if not chunk:
                    break
                total += len(chunk)
                if total > PAGE_FILE_MAX_BYTES:
                    raise PageLedgerError(
                        f"页文件字节数超限：{total} > {PAGE_FILE_MAX_BYTES}（{display}）"
                    )
                chunks.append(chunk)
            raw = b"".join(chunks)
            read_back = os.fstat(file_fd)
            if not stat.S_ISREG(read_back.st_mode) or (
                    read_back.st_dev, read_back.st_ino,
                    read_back.st_size, read_back.st_mtime_ns
            ) != (opened.st_dev, opened.st_ino, opened.st_size, opened.st_mtime_ns):
                raise PageLedgerError(f"页路径在读取期间发生变化，拒绝读写：{display}")
        except OSError as exc:
            raise PageLedgerError(f"页文件不可读：{display}（{exc}）") from exc
    finally:
        os.close(file_fd)
    try:
        after = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
    except OSError as exc:
        raise PageLedgerError(f"页路径读后不可复判定：{display}（{exc}）") from exc
    if not stat.S_ISREG(after.st_mode) or (
            after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns
    ) != (read_back.st_dev, read_back.st_ino,
          read_back.st_size, read_back.st_mtime_ns):
        raise PageLedgerError(f"页路径在读取期间发生变化，拒绝读写：{display}")
    return raw


def _validate_atomic_temp(fd: int, tmp_name: str, pages_path: Path, dir_fd: int) -> str:
    """确认 mkstemp 返回的是本页目录内的普通文件，且句柄与目录项同一 inode。"""
    tmp_path = Path(tmp_name)
    if tmp_path.parent != pages_path or ATOMIC_TMP_RE.fullmatch(tmp_path.name) is None:
        raise PageLedgerError(f"原子临时文件路径越界：{tmp_name}")
    try:
        linked = os.stat(tmp_path.name, dir_fd=dir_fd, follow_symlinks=False)
    except OSError as exc:
        raise PageLedgerError(f"原子临时文件不可判定：{tmp_name}（{exc}）") from exc
    opened = os.fstat(fd)
    if not stat.S_ISREG(linked.st_mode) or not stat.S_ISREG(opened.st_mode) or (
            linked.st_dev, linked.st_ino) != (opened.st_dev, opened.st_ino):
        raise PageLedgerError(f"原子临时文件不是普通文件或已变化，拒绝写入：{tmp_name}")
    return tmp_path.name


class PageStore:
    """页文件存储：<root>/pages/pg-<64hex>.json，canonical 字节、原子写、绝不覆盖。"""

    def __init__(self, root: Path, *, policy: dict | None = None):
        self.root = Path(root)
        self.pages_dir = self.root / "pages"
        # policy 缺省时在首次写入前装载盘上政策件（读路径不需要政策，不提前挡）。
        self._policy = policy

    # ── 政策 ──────────────────────────────────────────────────────────────
    def _policy_or_load(self) -> dict:
        if self._policy is None:
            # 延迟导入：import 期不碰盘，读/扫路径不需要政策件。
            from .policy import load_policy

            self._policy = load_policy()
        return self._policy

    # ── 路径 ──────────────────────────────────────────────────────────────
    def path_for(self, page_id: str) -> Path:
        """页 ID → 页文件路径（pg:<hex> → pages/pg-<hex>.json）；坏形即拒。"""
        page_id = _require_page_id(page_id)
        return self.pages_dir / f"pg-{page_id[3:]}.json"

    def has(self, page_id: str) -> bool:
        """页文件是否在位（坏 page_id 形即拒，不静默返回 False）。"""
        return self.path_for(page_id).is_file()

    # ── 写 ────────────────────────────────────────────────────────────────
    def write(self, page: dict) -> Path:
        """原子写一张页；返回页文件路径。

        - 写前 validate_page 全量校验（字段闭集／public 闭集／sid／dh／page_id 重算）；
        - parents 引用的父页必须已经在位，缺父即拒；
        - 父存在校验后，待写页可达图不得含自环、两页环或祖先环，发现环即零写拒绝；
        - 文件已存在且字节相同＝幂等返回；字节不同＝PageLedgerError，绝不覆盖；
        - 临时文件（同目录隐藏名）write→flush→fsync 后 os.replace 原子落位。
        """
        if not isinstance(page, dict):
            raise PageLedgerError(f"页必须是对象（实得 {type(page).__name__}）")
        problems = validate_page(page, self._policy_or_load())
        if problems:
            raise PageLedgerError("页不合规，拒写：" + "；".join(problems))
        page_id = page[PAGE_ID_FIELD]
        path = self.path_for(page_id)
        try:
            data = canonical_json(page).encode("utf-8")
        except (TypeError, ValueError) as exc:
            raise PageLedgerError(f"页含不可规范化值：{exc}") from exc

        pages_path, dir_fd = _open_pages_dir(self.root)
        tmp_base: str | None = None
        fd = -1
        placed = False
        try:
            _require_parents_at(page, pages_path=pages_path, dir_fd=dir_fd)
            existing = _read_regular_at(dir_fd, path.name, path)
            if existing is not None:
                if existing == data:
                    # 同字节幂等也须重扫可达图；坏环不得因“字节相同”被放行。
                    self._require_ancestors_at(page, pages_path=pages_path, dir_fd=dir_fd)
                    return path
                raise PageLedgerError(
                    f"同 page_id 页文件已存在且字节不同，拒绝覆盖：{path}"
                )
            # 父页已验在位；在创建临时件前展开待写页可达图，坏环零写拒绝。
            self._require_ancestors_at(page, pages_path=pages_path, dir_fd=dir_fd)

            fd, tmp_name = tempfile.mkstemp(
                dir=str(pages_path), prefix=f".{path.name}.", suffix=".tmp"
            )
            candidate = Path(tmp_name)
            if candidate.parent == pages_path and ATOMIC_TMP_RE.fullmatch(candidate.name):
                tmp_base = candidate.name  # 仅在路径已证安全时登记，供失败清理。
            _validate_atomic_temp(fd, tmp_name, pages_path, dir_fd)
            handle = os.fdopen(fd, "wb")
            fd = -1  # 句柄已交给 handle；失败分支不再重复 close。
            with handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            # 落位前再查一次：父页仍须在位；目标符号链接／非普通文件一律拒。
            _require_parents_at(page, pages_path=pages_path, dir_fd=dir_fd)
            existing = _read_regular_at(dir_fd, path.name, path)
            if existing is not None:
                if existing == data:
                    # 并发竞态下出现的同字节目标也走同一幂等图校验。
                    self._require_ancestors_at(page, pages_path=pages_path, dir_fd=dir_fd)
                    return path
                raise PageLedgerError(
                    f"同 page_id 页文件已存在且字节不同，拒绝覆盖：{path}"
                )
            # 临时件已写但尚未 replace；再验可达图，拦住检查后出现的祖先环。
            self._require_ancestors_at(page, pages_path=pages_path, dir_fd=dir_fd)
            os.replace(tmp_base, path.name, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
            placed = True
            # rename 不是终点：重新打开目标，确认落位的仍是普通文件且字节完全一致。
            read_back = _read_regular_at(dir_fd, path.name, path, missing_ok=False)
            if read_back != data:
                raise PageLedgerError(f"原子写后读回字节不一致，拒绝交付：{path}")
            return path
        finally:
            if fd >= 0:
                os.close(fd)
            if not placed and tmp_base is not None:
                try:
                    os.unlink(tmp_base, dir_fd=dir_fd)
                except FileNotFoundError:
                    pass
            os.close(dir_fd)

    # ── 读 ────────────────────────────────────────────────────────────────
    def read(self, page_id: str) -> dict:
        """按页 ID 读回页体；验 canonical＋page_id＋全部祖先在位且无环，缺页／坏页即抛。"""
        path = self.path_for(page_id)
        return self._load_file(path, expected_page_id=page_id)

    def iter_pages(self) -> Iterator[dict]:
        """按文件名序逐页读回；先验 canonical／page_id／整图父存在与无环，再开始 yield。

        页根不存在＝空集合（写时按需建）；页根里的非页文件（原子临时残留等）不在
        iter 面处理——目录卫生由 cli verify-pages 红单管。页名下的符号链接、目录与
        特殊文件不是可读页；任何悬空父引用或父指针环也会在任何页被交付前失败关闭。
        """
        flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
        try:
            dir_fd = os.open(self.pages_dir, flags)
        except FileNotFoundError:
            return
        except OSError as exc:
            raise PageLedgerError(f"页根不是可安全打开的真实目录：{self.pages_dir}（{exc}）") from exc
        try:
            try:
                with os.scandir(dir_fd) as entries:
                    names = []
                    for entry in entries:
                        names.append(entry.name)
                        if len(names) > PAGES_DIR_MAX_ENTRIES:
                            raise PageLedgerError(
                                f"页目录项数超限：{len(names)} > {PAGES_DIR_MAX_ENTRIES}"
                                f"（{self.pages_dir}）"
                            )
                    names.sort()
            except OSError as exc:
                raise PageLedgerError(f"页根不可扫描：{self.pages_dir}（{exc}）") from exc
            pages: list[dict] = []
            for name in names:
                if PAGE_FILE_RE.fullmatch(name) is None:
                    continue
                path = self.pages_dir / name
                raw = _read_regular_at(dir_fd, name, path, missing_ok=False)
                pages.append(self._load_bytes(raw, path))
            _validate_parent_graph(pages)
            yield from pages
        finally:
            os.close(dir_fd)

    # ── 内部：逐文件验 ────────────────────────────────────────────────────
    def _load_file(self, path: Path, *, expected_page_id: str | None = None) -> dict:
        """安全读取一个页文件，再交给统一校验面。"""
        flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
        try:
            dir_fd = os.open(path.parent, flags)
        except FileNotFoundError:
            raise PageLedgerError(f"页文件不存在：{path}")
        except OSError as exc:
            raise PageLedgerError(f"页目录不可安全打开：{path.parent}（{exc}）") from exc
        try:
            raw = _read_regular_at(dir_fd, path.name, path, missing_ok=False)
            page = self._load_bytes(raw, path, expected_page_id=expected_page_id)
            _require_parents_at(page, pages_path=path.parent, dir_fd=dir_fd)
            self._require_ancestors_at(page, pages_path=path.parent, dir_fd=dir_fd)
            return page
        finally:
            os.close(dir_fd)

    def _load_bytes(self, raw: bytes, path: Path, *,
                    expected_page_id: str | None = None) -> dict:
        """校验页字节：JSON 合法、对象、page_id 合法且与文件名/期望一致、
        字节恰为 canonical_json（无尾换行/非规范形皆拒）、page_id 与页体重算相符。"""
        try:
            obj = json.loads(raw)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise PageLedgerError(f"页文件不是合法 JSON：{path}（{exc}）") from exc
        if not isinstance(obj, dict):
            raise PageLedgerError(f"页文件不是对象：{path}")
        page_id = obj.get(PAGE_ID_FIELD)
        if not isinstance(page_id, str) or PAGE_ID_RE.fullmatch(page_id) is None:
            raise PageLedgerError(f"页文件缺合法 page_id：{path}")
        if path.name != f"pg-{page_id[3:]}.json":
            raise PageLedgerError(
                f"文件名与页内 page_id 不符：{path.name} ≠ {page_id}（{path}）"
            )
        if expected_page_id is not None and page_id != expected_page_id:
            raise PageLedgerError(
                f"页内 page_id 与请求不符：{page_id} ≠ {expected_page_id}（{path}）"
            )
        try:
            canonical = canonical_json(obj).encode("utf-8")
        except (TypeError, ValueError) as exc:
            raise PageLedgerError(f"页文件含不可规范化值：{path}（{exc}）") from exc
        if raw != canonical:
            raise PageLedgerError(
                f"页文件不是 canonical 字节（尾换行或非规范形）：{path}"
            )
        body = {key: value for key, value in obj.items() if key != PAGE_ID_FIELD}
        try:
            recomputed = compute_page_id(body)
        except PageLedgerError as exc:
            raise PageLedgerError(f"page_id 重算失败：{path}（{exc}）") from exc
        if recomputed != page_id:
            raise PageLedgerError(
                f"page_id 与页体重算不符：{path}（页内 {page_id}，重算 {recomputed}）"
            )
        return obj

    def _require_ancestors_at(self, page: dict, *, pages_path: Path,
                              dir_fd: int) -> None:
        """沿 parents 迭代遍历全部祖先；缺祖先或环一律失败关闭。"""
        root_id = page[PAGE_ID_FIELD]
        active = {root_id}
        visited: set[str] = set()
        visited_count = 1
        if visited_count > ANCESTOR_MAX_NODES:
            raise PageLedgerError(
                f"祖先遍历节点数超限：{visited_count} > {ANCESTOR_MAX_NODES}"
            )
        path = [root_id]
        stack = [(root_id, iter(_parent_ids(page)))]
        while stack:
            child_id, parents = stack[-1]
            try:
                ancestor_id = next(parents)
            except StopIteration:
                stack.pop()
                path.pop()
                active.remove(child_id)
                visited.add(child_id)
                continue
            if ancestor_id in active:
                start = path.index(ancestor_id)
                cycle = path[start:] + [ancestor_id]
                raise PageLedgerError("父页环：" + " -> ".join(cycle))
            if ancestor_id in visited:
                continue
            if len(path) > ANCESTOR_MAX_DEPTH:
                raise PageLedgerError(
                    f"祖先遍历深度超限：{len(path)} > {ANCESTOR_MAX_DEPTH}"
                )
            visited_count += 1
            if visited_count > ANCESTOR_MAX_NODES:
                raise PageLedgerError(
                    f"祖先遍历节点数超限：{visited_count} > {ANCESTOR_MAX_NODES}"
                )
            ancestor_path = pages_path / f"pg-{ancestor_id[3:]}.json"
            raw = _read_regular_at(dir_fd, ancestor_path.name, ancestor_path,
                                   missing_ok=True)
            if raw is None:
                raise PageLedgerError(
                    f"祖先页不存在：页 {child_id} 引用祖先 {ancestor_id}"
                    f"（{ancestor_path}）"
                )
            ancestor = self._load_bytes(raw, ancestor_path,
                                        expected_page_id=ancestor_id)
            active.add(ancestor_id)
            path.append(ancestor_id)
            stack.append((ancestor_id, iter(_parent_ids(ancestor))))

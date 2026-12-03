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

边界：本件只读写页文件；不建索引（index）、不判 DAG／父存在（dag／cli verify-pages）、
不装载政策件以外的判据。索引库不入 git；本件不碰 ~/.sih 与生产库。

授权链：用户裁定 2026-12-02「台账需要优化，并行推进是常态」（活页账 v1）
→ experiments/rigs/spec-page-ledger-v1.md §3.3／§5（B 席）→ 本件
→ runtime/tests/test_page_ledger_store.py（考题面）。
"""
from __future__ import annotations

import json
import os
import re
import tempfile
from collections.abc import Iterator
from pathlib import Path

from .canon import canonical_json
from .errors import PageLedgerError
from .page import PAGE_ID_FIELD, compute_page_id, validate_page

# 页 ID 与页文件名闭集（小写 hex 恰 64 位）——坏形不落盘、不读盘。
PAGE_ID_RE = re.compile(r"pg:[0-9a-f]{64}")
PAGE_FILE_RE = re.compile(r"pg-[0-9a-f]{64}\.json")


def _require_page_id(page_id) -> str:
    """page_id 必须是 pg:<64hex>；坏形即拒（防拼路径越界）。"""
    if not isinstance(page_id, str) or PAGE_ID_RE.fullmatch(page_id) is None:
        raise PageLedgerError(f"page_id 必须形如 pg:<64hex>，实得 {page_id!r}")
    return page_id


def _existing_bytes(path: Path) -> bytes | None:
    """读已存在页文件字节；不存在返回 None（竞态下文件消失也按不存在处理）。"""
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None
    except IsADirectoryError as exc:
        raise PageLedgerError(f"页路径已被目录占用，拒绝写入：{path}") from exc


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

        existing = _existing_bytes(path)
        if existing is not None:
            if existing == data:
                return path
            raise PageLedgerError(
                f"同 page_id 页文件已存在且字节不同，拒绝覆盖：{path}"
            )

        self.pages_dir.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(
            dir=str(self.pages_dir), prefix=f".{path.name}.", suffix=".tmp"
        )
        placed = False
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            # 落位前再查一次：并发下也守「绝不覆盖」（信任模型不防恶意者，只防手滑）。
            existing = _existing_bytes(path)
            if existing is not None:
                if existing == data:
                    return path
                raise PageLedgerError(
                    f"同 page_id 页文件已存在且字节不同，拒绝覆盖：{path}"
                )
            os.replace(tmp_name, path)
            placed = True
            return path
        finally:
            if not placed:
                try:
                    os.unlink(tmp_name)
                except FileNotFoundError:
                    pass

    # ── 读 ────────────────────────────────────────────────────────────────
    def read(self, page_id: str) -> dict:
        """按页 ID 读回页体；逐字节验 canonical＋page_id 重算，缺页／坏页即抛。"""
        path = self.path_for(page_id)
        if not path.is_file():
            raise PageLedgerError(f"页不存在：{page_id}（{path}）")
        return self._load_file(path, expected_page_id=page_id)

    def iter_pages(self) -> Iterator[dict]:
        """按文件名序逐页读回；逐文件验 canonical 字节与 page_id 重算，坏页即抛。

        页根不存在＝空集合（写时按需建）；页根里的非页文件（原子临时残留等）不在
        iter 面处理——目录卫生由 cli verify-pages 红单管。
        """
        if not self.pages_dir.exists():
            return
        if not self.pages_dir.is_dir():
            raise PageLedgerError(f"页根不是目录：{self.pages_dir}")
        for path in sorted(self.pages_dir.iterdir(), key=lambda item: item.name):
            if path.is_file() and PAGE_FILE_RE.fullmatch(path.name):
                yield self._load_file(path)

    # ── 内部：逐文件验 ────────────────────────────────────────────────────
    def _load_file(self, path: Path, *, expected_page_id: str | None = None) -> dict:
        """读一个页文件并验：JSON 合法、对象、page_id 合法且与文件名/期望一致、
        字节恰为 canonical_json（无尾换行/非规范形皆拒）、page_id 与页体重算相符。"""
        try:
            raw = path.read_bytes()
        except OSError as exc:
            raise PageLedgerError(f"页文件不可读：{path}（{exc}）") from exc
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

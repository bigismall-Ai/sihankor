"""活页账 v1 命令行骨架（B 只落 reindex 与 verify-pages；完整 CLI 由 F 扩）。

按施工契约 §5／§12（experiments/rigs/spec-page-ledger-v1.md）：

    python3 -m page_ledger.cli reindex --root <dir> --db <sqlite>
        扫 pages/ 重建 SQLite 本机索引；末行 JSON 报页/边/refs 计数。
    python3 -m page_ledger.cli verify-pages --root <dir>
        逐页验：JSON 合法、canonical 字节、page_id 重算、字段闭集（validate_page）、
        父引用存在、重复 page_id、页目录异物；红单非空退出 1，绿 0。

退出码：0 绿／1 红／2 用法错或工具异常；stdout 末行单行 JSON
{"tool":"page-ledger","status":"ok|red|usage|error","detail":...}。
status 取值在 spec 的 ok|red 之外补 usage／error 二态，仅用于退出码 2 面
（正常绿/红仍只出 ok|red）——留给 F 集成时按需收口。

授权链：用户裁定 2026-12-02「台账需要优化，并行推进是常态」（活页账 v1）
→ experiments/rigs/spec-page-ledger-v1.md §5／§12（B 席）→ 本件
→ runtime/tests/test_page_ledger_store.py（考题面）。
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from .errors import PageLedgerError
from .index import PageIndex
from .page import validate_page
from .policy import load_policy
from .store import PAGE_FILE_RE, PageStore

TOOL = "page-ledger"


# ── 输出与参数 ────────────────────────────────────────────────────────────
def _emit(status: str, detail) -> None:
    """stdout 末行单行 JSON（spec §12 机械面：tool／status／detail）。"""
    payload = {"tool": TOOL, "status": status, "detail": detail}
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")))


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="page_ledger.cli", description="活页账 v1 命令行（B 面：reindex／verify-pages）"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    reindex = sub.add_parser("reindex", help="扫页重建 SQLite 本机索引")
    reindex.add_argument("--root", required=True, help="活页账根（含 pages/）")
    reindex.add_argument("--db", required=True, help="索引库路径（<ledger_root>/index.sqlite）")
    verify = sub.add_parser("verify-pages", help="逐页验 canon／page_id／闭集／父引用")
    verify.add_argument("--root", required=True, help="活页账根（含 pages/）")
    return parser


def _require_root(raw: str) -> Path | None:
    """--root 必须是现存目录；否则返回 None（用法错，退出 2）。"""
    try:
        root = Path(raw)
        return root if root.exists() and root.is_dir() else None
    except OSError:
        return None


def _usage(message: str) -> int:
    _emit("usage", message)
    return 2


# ── reindex ───────────────────────────────────────────────────────────────
def _reindex(args) -> int:
    root = _require_root(args.root)
    if root is None:
        return _usage(f"--root 不是现存目录：{args.root!r}")
    store = PageStore(root)
    index = PageIndex(Path(args.db))
    try:
        summary = index.rebuild(store)
    finally:
        index.close()
    _emit(
        "ok",
        {
            "root": str(root),
            "db": str(Path(args.db)),
            "pages": summary["pages"],
            "edges": summary["edges"],
            "refs": summary["refs"],
        },
    )
    return 0


# ── verify-pages ──────────────────────────────────────────────────────────
def _scan_pages(store: PageStore, policy: dict) -> tuple[list[dict], list[str]]:
    """逐文件读验并收红单：坏 JSON／非 canonical／page_id 重算不合／字段闭集；
    读完后第二遍查父引用存在。返回（可读页列表, 红单）。"""
    pages: list[dict] = []
    problems: list[str] = []
    seen: dict[str, str] = {}
    pages_dir = store.pages_dir
    if not pages_dir.exists():
        return pages, problems  # 空账：零页即绿（写时按需建 pages/）
    if not pages_dir.is_dir():
        return pages, [f"页根不是目录：{pages_dir}"]

    for entry in sorted(pages_dir.iterdir(), key=lambda item: item.name):
        if entry.is_dir():
            problems.append(f"页目录含子目录（非页条目）：{entry.name}")
            continue
        if PAGE_FILE_RE.fullmatch(entry.name) is None:
            problems.append(f"页目录含非页文件（原子临时残留或异物）：{entry.name}")
            continue
        page_id = "pg:" + entry.name[3:-5]  # pg-<hex>.json → pg:<hex>
        try:
            page = store.read(page_id)
        except PageLedgerError as exc:
            problems.append(f"{entry.name}: {exc}")
            continue
        if page_id in seen:
            problems.append(
                f"{entry.name}: 重复 page_id（另见 {seen[page_id]}）"
            )
            continue
        seen[page_id] = entry.name
        pages.append(page)

    # 第二遍：字段闭集＋全格式（validate_page 会重算 sid/dh）＋父引用存在。
    all_ids = {page.get("page_id") for page in pages}
    for page in pages:
        name = f"pg-{page['page_id'][3:]}.json"
        for problem in validate_page(page, policy):
            problems.append(f"{name}: {problem}")
        parents = page.get("parents")
        if isinstance(parents, list):
            for parent in parents:
                if isinstance(parent, str) and parent not in all_ids:
                    problems.append(f"{name}: 缺父（引用不存在页 {parent}）")
    return pages, problems


def _verify_pages(args) -> int:
    root = _require_root(args.root)
    if root is None:
        return _usage(f"--root 不是现存目录：{args.root!r}")
    store = PageStore(root)
    policy = load_policy()
    pages, problems = _scan_pages(store, policy)
    if problems:
        _emit("red", {"root": str(root), "pages": len(pages), "problems": problems})
        return 1
    _emit("ok", {"root": str(root), "pages": len(pages), "problems": []})
    return 0


# ── 入口 ──────────────────────────────────────────────────────────────────
def main(argv=None) -> int:
    """跑一条子命令；返回退出码（0 绿／1 红／2 用法或工具异常）。"""
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:  # argparse 用法错/--help：仍保证末行 JSON
        code = exc.code if isinstance(exc.code, int) else 2
        if code == 0:
            return 0
        _emit("usage", "命令行参数不合（用法见 stderr）")
        return 2
    try:
        if args.command == "reindex":
            return _reindex(args)
        if args.command == "verify-pages":
            return _verify_pages(args)
        return _usage(f"未知子命令：{args.command!r}")
    except PageLedgerError as exc:
        _emit("error", str(exc))
        return 2
    except (OSError, sqlite3.Error) as exc:
        _emit("error", f"工具异常：{exc}")
        return 2


if __name__ == "__main__":
    sys.exit(main())

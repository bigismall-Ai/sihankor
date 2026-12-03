#!/usr/bin/env python3
"""活页账 v2 页根初始化（init）——建 pages/、index.sqlite 与 git 卫生两件（A1 席）。

按施工契约 §3.1 实现（experiments/rigs/spec-page-ledger-v2.md）：

    init_root(root) -> dict
        建 <root>/pages/、<root>/index.sqlite（PageIndex 开库即建全表含 ops）；
        在页根落 .gitattributes 与 .gitignore；幂等（重跑不重复行、不报错）。

git 卫生两件（W0：账本字节不因行尾归一而漂、本机面不入 git）：
    <root>/.gitattributes   恒有 `pages/** -text`（页文件是 canonical 字节账，
                            禁行尾归一）；
    页根居仓内子路径时      再往仓根 .gitattributes 追加 `<rel>/**/pages/** -text`
    （生产页根 <repo>/ledger/ 即得 spec 原文的 `ledger/**/pages/** -text`）；
    <root>/.gitignore       `index.sqlite`、`index.sqlite-*`（WAL/SHM）、
                            `.emit-lock`、`*.tmp`（原子写临时件）。

仓探测：从页根向上找 .git（目录或 worktree gitfile）；页根自身＝仓根（独立
worktree／独立仓）时不追加仓根段——页根自己的 .gitattributes 已覆盖。

幂等：目录 exist_ok；两件文件逐行查重（已有所需行不重写、不重排既有行）；
index.sqlite 已存在则只开库验 schema（CREATE IF NOT EXISTS）。

边界：本件只动页根与（页根居仓内时的）仓根 .gitattributes 追加行；不写 ~/.sih、
不碰生产库、不改任何账面内容。支持词根：SRE preflight（页根就绪检查）。

授权链：用户裁定 2026-12-03「只脱敏，不锁／旧账退役只有一本账」（活页账 v2）
→ experiments/rigs/spec-page-ledger-v2.md §3.1 → 本件
→ runtime/tests/test_page_ledger_v2_write.py（考题面）。
"""
from __future__ import annotations

from pathlib import Path

from .errors import PageLedgerError
from .index import PageIndex

# 页根 .gitattributes 恒有行：页文件＝canonical 字节账，禁 git 行尾归一。
ATTRIBUTES_PAGES_LINE = "pages/** -text"

# 页根 .gitignore 闭集：索引库（含 WAL/SHM 伴生件）、写锁、原子临时件。
IGNORE_LINES: tuple[str, ...] = (
    "index.sqlite",
    "index.sqlite-*",
    ".emit-lock",
    "*.tmp",
)


# ── 仓探测 ────────────────────────────────────────────────────────────────
def _find_repo_root(root: Path) -> Path | None:
    """从页根向上找 .git（目录＝普通仓，文件＝worktree／submodule 指针）。

    页根不存在也按路径字面向上探（resolve 缺省 strict=False，不要求在盘）。
    找不到返回 None（页根在仓外＝独立目录，两件只落页根）。
    """
    probe = root.resolve()
    for candidate in (probe, *probe.parents):
        if (candidate / ".git").exists():
            return candidate
    return None


def _ensure_line(path: Path, lines: tuple[str, ...] | list[str]) -> list[str]:
    """往文本文件逐行查重追加（文件不存在则建）；返回该文件最终全部行。

    幂等口径：已有行原样保留、不重排、不去重既有内容；只补缺失行。
    """
    existing: list[str] = []
    if path.is_file():
        try:
            existing = path.read_text(encoding="utf-8").splitlines()
        except OSError as exc:
            raise PageLedgerError(f"卫生件不可读：{path}（{exc}）") from exc
    have = {line.strip() for line in existing}
    added: list[str] = []
    for line in lines:
        if line not in have:
            existing.append(line)
            added.append(line)
    if added:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                "\n".join(existing) + "\n", encoding="utf-8")
        except OSError as exc:
            raise PageLedgerError(f"卫生件不可写：{path}（{exc}）") from exc
    return existing


# ── 初始化 ────────────────────────────────────────────────────────────────
def init_root(root) -> dict:
    """建页根：pages/、index.sqlite、.gitattributes、.gitignore；幂等，返回读数。

    - root 不存在即建（parents 一路建）；已存在且是文件即拒（fail-closed）；
    - index.sqlite 经 PageIndex 开库建全表（含 v2 ops 本机工作台表）；
    - git 卫生两件见模块注；页根居仓内子路径时仓根 .gitattributes 追加
      `<rel>/**/pages/** -text`（rel＝页根相对仓根的 posix 路径）。
    """
    root = Path(root).expanduser()
    if root.exists() and not root.is_dir():
        raise PageLedgerError(f"页根已被文件占用，拒绝初始化：{root}")
    try:
        (root / "pages").mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise PageLedgerError(f"页根目录不可建：{root}（{exc}）") from exc

    index_path = root / "index.sqlite"
    index = PageIndex(index_path)  # 开库即幂等建全表（含 v2 ops 本机工作台表）
    index.close()

    attributes_lines = _ensure_line(root / ".gitattributes", (ATTRIBUTES_PAGES_LINE,))
    ignore_lines = _ensure_line(root / ".gitignore", IGNORE_LINES)

    repo_root = _find_repo_root(root)
    repo_attributes_line: str | None = None
    if repo_root is not None:
        try:
            rel = root.resolve().relative_to(repo_root).as_posix()
        except ValueError:
            rel = ""
        if rel and rel != ".":
            repo_attributes_line = f"{rel}/**/pages/** -text"
            _ensure_line(repo_root / ".gitattributes", (repo_attributes_line,))

    return {
        "root": str(root),
        "pages_dir": str(root / "pages"),
        "index": str(index_path),
        "gitattributes": attributes_lines,
        "gitignore": ignore_lines,
        "repo_root": str(repo_root) if repo_root is not None else None,
        "repo_attributes_line": repo_attributes_line,
    }

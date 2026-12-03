"""活页账命令行（v1 六件＋v2 init；B 落 reindex／verify-pages 骨架，F 按 spec §12 补全）。

子命令闭集（spec v1 §5／§12；v2 §3.1 增 init）：

    python3 -m page_ledger.cli init --root <dir>
        【v2】建页根：pages/、index.sqlite（含 ops 本机工作台表）、.gitattributes
        （pages/** -text；页根居仓内子路径再往仓根追加 <rel>/**/pages/** -text）、
        .gitignore（index.sqlite、index.sqlite-*、.emit-lock、临时件）；幂等。（A1）
    python3 -m page_ledger.cli reindex --root <dir> --db <sqlite>
        扫 pages/ 重建 SQLite 本机索引；末行 JSON 报页/边/refs 计数。（B）
    python3 -m page_ledger.cli verify-pages --root <dir>
        逐页验：JSON 合法、canonical 字节、page_id 重算、字段闭集（validate_page）、
        父引用存在、重复 page_id、页目录异物；红单非空退出 1，绿 0。（B）
    python3 -m page_ledger.cli verify --root <dir> [--require-checkpoint]
        全账判定：逐页 validate_page ＋ dag.validate ＋ conflict.unresolved ＋
        每非控制批恰一份清单（verify_manifest，红单去重）＋ 每检查点
        verify_checkpoint ＋ verify_monotonic ＋ 可选 checkpoint.uncovered。（F）
    python3 -m page_ledger.cli reconcile --root <dir> [--require-checkpoint]
        verify 全套 ＋ 索引一致性对表（<root>/index.sqlite 在才对；无索引不凭空红）。（F）
    python3 -m page_ledger.cli checkpoint --root <dir> --by <name> --via <tool>
        取 dag.heads 建合并检查点：build_checkpoint → store.write → index.upsert。（F）
    python3 -m page_ledger.cli work-status --root <dir> --key <wk>
        work.work_status 折叠状态（none/active/done/conflict/unknown）。（F）
    python3 -m page_ledger.cli export-ext --root <dir> --out <dir>
        读页 → export.export_ext 写 <out>/pages.jsonl（命中禁词整批拒）。（F）
    python3 -m page_ledger.cli migrate --db <old.sqlite> --root <dir> --archive <file>
        旧库三流 → 规范 JSONL 档案 → genesis 锚页；页账非空即拒迁。（F）

退出码：0 绿／1 红／2 用法错或工具异常；stdout 末行单行 JSON
{"tool":"page-ledger","status":"ok|red|usage|error","detail":...}。
status 取值在 spec 的 ok|red 之外补 usage／error 二态，仅用于退出码 2 面
（正常绿/红仍只出 ok|red）。

授权链：用户裁定 2026-12-02「台账需要优化，并行推进是常态」（活页账 v1）
→ experiments/rigs/spec-page-ledger-v1.md §5／§12（B 席骨架，F 席补全）→ 本件
→ 用户裁定 2026-12-03（v2 §3.1 页根 init）→ 本件 init 面
→ runtime/tests/test_page_ledger_store.py（B 面）＋ test_page_ledger_e2e.py（F 面）
＋ test_page_ledger_v2_write.py（init 面）。
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from . import dag
from .canon import canonical_json
from .checkpoint import (
    build_checkpoint,
    uncovered,
    verify_checkpoint,
    verify_monotonic,
)
from .conflict import unresolved
from .errors import PageLedgerError
from .export import export_ext
from .index import PageIndex
from .init import init_root
from .manifest import verify_manifest
from .migrate import migrate as migrate_old_ledger
from .page import validate_page
from .policy import load_policy
from .store import PAGE_FILE_RE, PageStore
from .work import work_status

TOOL = "page-ledger"


# ── 输出与参数 ────────────────────────────────────────────────────────────
def _emit(status: str, detail) -> None:
    """stdout 末行单行 JSON（spec §12 机械面：tool／status／detail）。"""
    payload = {"tool": TOOL, "status": status, "detail": detail}
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")))


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="page_ledger.cli",
        description="活页账命令行（init／reindex／verify-pages／verify／reconcile／"
                    "checkpoint／work-status／export-ext／migrate）",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init", help="建页根（pages/、index.sqlite、git 卫生两件；幂等）")
    init.add_argument("--root", required=True, help="活页账根（不存在即建）")
    reindex = sub.add_parser("reindex", help="扫页重建 SQLite 本机索引")
    reindex.add_argument("--root", required=True, help="活页账根（含 pages/）")
    reindex.add_argument("--db", required=True, help="索引库路径（<ledger_root>/index.sqlite）")
    verify = sub.add_parser("verify-pages", help="逐页验 canon／page_id／闭集／父引用")
    verify.add_argument("--root", required=True, help="活页账根（含 pages/）")

    verify_all = sub.add_parser("verify", help="全账判定（页／DAG／冲突／清单／检查点）")
    verify_all.add_argument("--root", required=True, help="活页账根（含 pages/）")
    verify_all.add_argument("--require-checkpoint", action="store_true",
                            help="每个非控制页必须是某检查点头的祖先，否则红")
    reconcile = sub.add_parser("reconcile", help="verify 全套＋索引一致性对表")
    reconcile.add_argument("--root", required=True, help="活页账根（含 pages/）")
    reconcile.add_argument("--require-checkpoint", action="store_true",
                           help="每个非控制页必须是某检查点头的祖先，否则红")
    checkpoint = sub.add_parser("checkpoint", help="按当前 DAG 头建合并检查点")
    checkpoint.add_argument("--root", required=True, help="活页账根（含 pages/）")
    checkpoint.add_argument("--by", required=True, help="落页人（须在政策件 by_names）")
    checkpoint.add_argument("--via", required=True, help="落页工具名（非空）")
    work = sub.add_parser("work-status", help="工作号折叠状态（none/active/done/conflict/unknown）")
    work.add_argument("--root", required=True, help="活页账根（含 pages/）")
    work.add_argument("--key", required=True, help="工作号 wk:<64hex>")
    export = sub.add_parser("export-ext", help="整页体外导（pages.jsonl，命中禁词整批拒）")
    export.add_argument("--root", required=True, help="活页账根（含 pages/）")
    export.add_argument("--out", required=True, help="导出目录（写 <out>/pages.jsonl）")
    migrate = sub.add_parser("migrate", help="旧库三流 → 规范档案 → genesis 锚页")
    migrate.add_argument("--db", required=True, help="旧 SQLite 库路径（只读）")
    migrate.add_argument("--root", required=True, help="活页账根（页账非空即拒迁）")
    migrate.add_argument("--archive", required=True, help="规范 JSONL 档案路径")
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


# ── init（v2 §3.1：页根初始化；幂等，root 不存在即建） ────────────────────
def _run_init(args) -> int:
    raw = str(args.root).strip()
    if not raw:
        return _usage("--root 不得为空")
    root = Path(raw).expanduser()
    if root.exists() and not root.is_dir():
        return _usage(f"--root 已被文件占用：{raw!r}")
    try:
        summary = init_root(root)
    except PageLedgerError as exc:
        _emit("red", {"root": str(root), "problems": [str(exc)]})
        return 1
    _emit("ok", summary)
    return 0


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


# ── verify（F：全账判定） ─────────────────────────────────────────────────
def _pointer(policy: dict, key: str, default: str) -> str:
    page = policy.get("page")
    if not isinstance(page, dict):
        return default
    return str(page.get(key, default))


def _verify_problems(root: Path, policy: dict, *, require_checkpoint: bool,
                     pages: list[dict], scan_problems: list[str]) -> list[str]:
    """全账红单收集（顺序稳定去重）：页面 → DAG → 冲突 → 清单 → 检查点 → 覆盖。"""
    problems: list[str] = []
    seen: set[str] = set()

    def add(items) -> None:
        for item in items:
            text = str(item)
            if text not in seen:
                seen.add(text)
                problems.append(text)

    add(scan_problems)
    add(dag.validate(pages))
    add(unresolved(pages, policy))

    manifest_kind = _pointer(policy, "manifest_kind", "batch_manifest")
    checkpoint_kind = _pointer(policy, "checkpoint_kind", "checkpoint")
    control_batch = _pointer(policy, "batch_control", "batch:control")
    manifests = [p for p in pages if p.get("kind") == manifest_kind]
    if manifests:
        # 每份清单各验一遍（含「每非控制批恰一份」全账面），红单去重。
        for manifest in manifests:
            add(verify_manifest(manifest, pages, policy))
    else:
        # 账本里一份清单都没有：非控制批直接点名缺清单（verify_manifest 无从谈起）。
        batches = sorted({
            p.get("batch_id") for p in pages
            if isinstance(p.get("batch_id"), str)
            and p.get("batch_id").startswith("batch:")
            and p.get("batch_id") != control_batch
        })
        add(f"批 {batch} 缺清单（账本无任何清单页）" for batch in batches)

    checkpoints = [p for p in pages if p.get("kind") == checkpoint_kind]
    for checkpoint in checkpoints:
        add(verify_checkpoint(checkpoint, pages, policy))
    add(verify_monotonic(pages, policy))
    if require_checkpoint:
        add(uncovered(pages, policy))
    return problems


def _run_verify(args) -> int:
    root = _require_root(args.root)
    if root is None:
        return _usage(f"--root 不是现存目录：{args.root!r}")
    policy = load_policy()
    pages, scan_problems = _scan_pages(PageStore(root), policy)
    problems = _verify_problems(root, policy, require_checkpoint=args.require_checkpoint,
                                pages=pages, scan_problems=scan_problems)
    detail = {
        "root": str(root),
        "pages": len(pages),
        "checkpoints": sum(1 for p in pages
                           if p.get("kind") == _pointer(policy, "checkpoint_kind", "checkpoint")),
        "require_checkpoint": bool(args.require_checkpoint),
        "problems": problems,
    }
    if problems:
        _emit("red", detail)
        return 1
    _emit("ok", detail)
    return 0


# ── reconcile（F：verify＋索引一致性；无索引不凭空红） ─────────────────────
def _index_consistency(root: Path, pages: list[dict]) -> dict:
    """对表 <root>/index.sqlite 与页文件集合；索引不在＝missing（不算红）。"""
    db_path = Path(root) / "index.sqlite"
    if not db_path.is_file():
        return {"state": "missing", "pages": None, "problems": []}
    index = PageIndex(db_path)
    try:
        problems: list[str] = []
        indexed = {p["page_id"]: p for p in index.iter()}
        local = {p["page_id"]: p for p in pages}
        only_index = sorted(set(indexed) - set(local))
        only_pages = sorted(set(local) - set(indexed))
        if only_index or only_pages:
            problems.append(
                f"索引页集与页文件不符（索引多 {only_index}；页多 {only_pages}）")
        children_cache: dict[str, set[str]] = {}
        for pid in sorted(set(indexed) & set(local)):
            if canonical_json(indexed[pid]) != canonical_json(local[pid]):
                problems.append(f"索引 body 与页文件不符：{pid}")
            for parent in (local[pid].get("parents") or []):
                kids = children_cache.get(parent)
                if kids is None:
                    kids = set(index.children(parent))
                    children_cache[parent] = kids
                if pid not in kids:
                    problems.append(f"索引边缺失：{pid} → {parent}")
        heads_index = index.heads()
        heads_pages = sorted(dag.heads(pages))
        if heads_index != heads_pages:
            problems.append(f"索引头与页集头不符：{heads_index} ≠ {heads_pages}")
        return {
            "state": "red" if problems else "ok",
            "pages": len(indexed),
            "problems": problems,
        }
    finally:
        index.close()


def _run_reconcile(args) -> int:
    root = _require_root(args.root)
    if root is None:
        return _usage(f"--root 不是现存目录：{args.root!r}")
    policy = load_policy()
    pages, scan_problems = _scan_pages(PageStore(root), policy)
    problems = _verify_problems(root, policy, require_checkpoint=args.require_checkpoint,
                                pages=pages, scan_problems=scan_problems)
    index_face = _index_consistency(root, pages)
    problems = problems + [p for p in index_face["problems"] if p not in set(problems)]
    detail = {
        "root": str(root),
        "pages": len(pages),
        "require_checkpoint": bool(args.require_checkpoint),
        "index": {"state": index_face["state"], "pages": index_face["pages"]},
        "problems": problems,
    }
    if problems:
        _emit("red", detail)
        return 1
    _emit("ok", detail)
    return 0


# ── checkpoint（F：取头建合并检查点） ──────────────────────────────────────
def _write_with_index(root: Path, page: dict, policy: dict) -> Path:
    """store.write ＋ index.upsert（<root>/index.sqlite）；返回页文件路径。"""
    store = PageStore(root, policy=policy)
    path = store.write(page)
    index = PageIndex(root / "index.sqlite")
    try:
        index.upsert(page, str(path))
    finally:
        index.close()
    return path


def _run_checkpoint(args) -> int:
    root = _require_root(args.root)
    if root is None:
        return _usage(f"--root 不是现存目录：{args.root!r}")
    policy = load_policy()
    try:
        pages = list(PageStore(root, policy=policy).iter_pages())
        heads = dag.heads(pages)
        checkpoint = build_checkpoint(pages=pages, heads=heads, by=args.by,
                                      via=args.via, ts=None, policy=policy)
        path = _write_with_index(root, checkpoint, policy)
    except PageLedgerError as exc:
        _emit("red", {"root": str(root), "problems": [str(exc)]})
        return 1
    _emit("ok", {
        "root": str(root),
        "checkpoint": checkpoint["page_id"],
        "path": str(path),
        "heads": heads,
        "set_root": checkpoint["public"]["set_root"],
        "page_count": checkpoint["public"]["page_count"],
    })
    return 0


# ── work-status（F） ──────────────────────────────────────────────────────
def _run_work_status(args) -> int:
    root = _require_root(args.root)
    if root is None:
        return _usage(f"--root 不是现存目录：{args.root!r}")
    policy = load_policy()
    try:
        pages = list(PageStore(root, policy=policy).iter_pages())
    except PageLedgerError as exc:
        _emit("red", {"root": str(root), "key": args.key, "problems": [str(exc)]})
        return 1
    status = work_status(pages, args.key, policy)
    _emit("ok", {"root": str(root), "key": args.key, "status": status})
    return 0


# ── export-ext（F；导出拒＝红 1） ──────────────────────────────────────────
def _run_export_ext(args) -> int:
    root = _require_root(args.root)
    if root is None:
        return _usage(f"--root 不是现存目录：{args.root!r}")
    policy = load_policy()
    try:
        pages = list(PageStore(root, policy=policy).iter_pages())
        out_path = export_ext(pages, Path(args.out).expanduser(), policy)
    except PageLedgerError as exc:
        _emit("red", {"root": str(root), "out": str(args.out),
                      "problems": [str(exc)]})
        return 1
    _emit("ok", {"root": str(root), "out": str(out_path), "pages": len(pages)})
    return 0


# ── migrate（F；拒迁＝红 1） ───────────────────────────────────────────────
def _run_migrate(args) -> int:
    try:
        result = migrate_old_ledger(db_path=args.db, root=Path(args.root).expanduser(),
                                    archive_path=Path(args.archive).expanduser())
    except PageLedgerError as exc:
        _emit("red", {"db": str(args.db), "root": str(args.root),
                      "archive": str(args.archive), "problems": [str(exc)]})
        return 1
    _emit("ok", {
        "db": result["db"],
        "root": str(args.root),
        "archive": result["archive"],
        "archive_root": result["archive_root"],
        "rows": result["rows"],
        "streams": result["streams"],
        "genesis": result["genesis"]["page_id"],
    })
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
        if args.command == "init":
            return _run_init(args)
        if args.command == "reindex":
            return _reindex(args)
        if args.command == "verify-pages":
            return _verify_pages(args)
        if args.command == "verify":
            return _run_verify(args)
        if args.command == "reconcile":
            return _run_reconcile(args)
        if args.command == "checkpoint":
            return _run_checkpoint(args)
        if args.command == "work-status":
            return _run_work_status(args)
        if args.command == "export-ext":
            return _run_export_ext(args)
        if args.command == "migrate":
            return _run_migrate(args)
        return _usage(f"未知子命令：{args.command!r}")
    except PageLedgerError as exc:
        _emit("error", str(exc))
        return 2
    except (OSError, sqlite3.Error) as exc:
        _emit("error", f"工具异常：{exc}")
        return 2


if __name__ == "__main__":
    sys.exit(main())

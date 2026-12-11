"""活页账命令行（v1 六件＋v2 init＋影子对表/退役；B 落 reindex／verify-pages 骨架，F 按 spec §12 补全）。

子命令闭集（spec v1 §5／§12；v2 §3.1 增 init，§4 增 reconcile --db/--streams 与 retire-old）：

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
        【W3 诚实门】判据不依赖旧库在盘（换机／fresh clone 也要能判）：
        ① 空账永不绿——无 genesis 锚页即红（零页／无锚账不判绿）；
        ② 无 cutover 冻结水位线页 ⇒ 红「尚未切正」（生产账仍是影子／空壳）。
           **字面判据、无例外**：不分严格面／普通面、不看 archive_page_count 大小
           （生来页账也未切正）——只有 freeze 自身（造 cutover 页者）不走此红；
        ③ 档案锚由 detail.archive_check 现判：cutover 活锚缺席／重算不符即红；
           **只有真被 cutover 接管的 genesis** 悬空才只点名 detail.superseded_anchors
           不判红，**未被接管却悬空的 genesis 照红**（真缺底稿）；
           --require-archive 升级为连被接管史锚也红；
        ④ --db 给出且旧库未退役而本账无 cutover ⇒ 影子期 no_watermark 即红
           （verify 与 reconcile 两调用面同口径）。
        【v2 波三 F 在途批口径】已开未收口批（批内无终局事件、无清单）不判
        「缺清单」红，列 pending（detail.pending 如实报数）；批内最新页 ts 距今
        超 [pending].max_age_hours（政策件）即红（开批不收口＝账面漂移）；
        已收口批（含终局事件）「恰一份清单＋集合相等＋后代汇合」一字不弱化。
    python3 -m page_ledger.cli reconcile --root <dir> [--require-checkpoint]
        verify 全套 ＋ 索引一致性对表（<root>/index.sqlite 在才对；无索引不凭空红）。（F）
    python3 -m page_ledger.cli reconcile --root <dir> --db <old.sqlite> [--streams gate,lease,taskbook]
        【v2 A2】影子对表：verify 全套 ＋ 三流两本对表（行数/键面/逐行/终态；旧库
        origin=legacy 且无页的实体只计数不判红——legacy 行不回填页，genesis 锚兜史）。
        两本分叉逐条红、退出 1。（A2）
    python3 -m page_ledger.cli retire-old --root <dir> --db <old.sqlite> [--streams …] [--by n] [--via t]
        【v2 A2】旧库退役：先对表（红即拒退），零差写 <db>.retired 旁挂标记；
        此后旧 DB 只作只读档案——读面（SIH_PAGE_LEDGER_READ 开且页账缺席时）
        见标记即红退人，不再回退读源；标记在册重复执行幂等 ok。（A2）
    python3 -m page_ledger.cli checkpoint --root <dir> --by <name> --via <tool>
        取 dag.heads 建合并检查点：build_checkpoint → store.write → index.upsert。（F）
    python3 -m page_ledger.cli work-status --root <dir> --key <wk>
        work.work_status 折叠状态（none/active/done/conflict/unknown）。（F）
    python3 -m page_ledger.cli export-ext --root <dir> --out <dir>
        读页 → export.export_ext 写 <out>/pages.jsonl（命中禁词整批拒）。（F）
    python3 -m page_ledger.cli migrate --db <old.sqlite> --root <dir> --archive <file>
        旧库三流 → 规范 JSONL 档案 → genesis 锚页；页账非空即拒迁。（F）
    python3 -m page_ledger.cli repair-batch --root <dir> --db <old.sqlite> --batch <批号> [--execute]
        双写补偿：按库行补页并收口（幂等）。**缺省只报告**（打印补页计划，零写盘）；
        写盘须显式 --execute，且先过配对护栏（库↔页根同属一对）＋授权围栏
        （SIH_LEDGER_CUTOVER_AUTHORIZED=1；与 migrate／freeze 同口径）。（2d B-02）

退出码：0 绿／1 红／2 用法错或工具异常；stdout 末行单行 JSON
{"tool":"page-ledger","status":"ok|red|usage|error","detail":...}。
status 取值在 spec 的 ok|red 之外补 usage／error 二态，仅用于退出码 2 面
（正常绿/红仍只出 ok|red）。

授权链：用户裁定 2026-12-02「台账需要优化，并行推进是常态」（活页账 v1）
→ experiments/rigs/spec-page-ledger-v1.md §5／§12（B 席骨架，F 席补全）→ 本件
→ 用户裁定 2026-12-03（v2 §3.1 页根 init）→ 本件 init 面
→ 用户裁定 2026-12-03「旧账退役，只有一本账」（v2 §4 影子对表/退役）→ 本件 A2 面
→ runtime/tests/test_page_ledger_store.py（B 面）＋ test_page_ledger_e2e.py（F 面）
＋ test_page_ledger_v2_write.py（init 面）＋ test_page_ledger_readover.py（A2 面）。
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import stat
import sys
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from . import dag
from . import read as page_read
from . import writer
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
from .migrate import (
    cutover_watermarks,
    latest_cutover,
    migrate as migrate_old_ledger,
)
from .page import validate_page
from .policy import load_policy, public_fields
from .store import PAGE_FILE_RE, PageStore, sweep_atomic_temps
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
        description="活页账命令行（init／reindex／verify-pages／verify／reconcile"
                    "［--db 影子对表］／retire-old／checkpoint／work-status／"
                    "export-ext／migrate）",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init", help="建页根（pages/、index.sqlite、git 卫生两件；幂等）")
    init.add_argument("--root", required=True, help="活页账根（不存在即建）")
    reindex = sub.add_parser("reindex", help="扫页重建 SQLite 本机索引")
    reindex.add_argument("--root", required=True, help="活页账根（含 pages/）")
    reindex.add_argument("--db", required=True, help="索引库路径（<ledger_root>/index.sqlite）")
    verify = sub.add_parser("verify-pages", help="逐页验 canon／page_id／闭集／父引用")
    verify.add_argument("--root", required=True, help="活页账根（含 pages/）")

    verify_all = sub.add_parser("verify", help="全账判定（页／DAG／冲突／清单／检查点／档案锚）")
    verify_all.add_argument("--root", required=True, help="活页账根（含 pages/）")
    verify_all.add_argument("--require-checkpoint", action="store_true",
                            help="每个非控制页必须是某检查点头的祖先，否则红")
    verify_all.add_argument("--archive", action="append", default=None,
                            help="档案候选路径（可重复）；缺省扫旧库同目录与页根旁 archive/")
    verify_all.add_argument("--db", default=None,
                            help="档案候选源：旧 SQLite 库路径（只用于定位库旁 archive/，不读库）")
    verify_all.add_argument("--require-archive", action="store_true",
                            help="史锚（genesis）档案缺席也算红（缺省只点名 dangling_history）")
    reconcile = sub.add_parser("reconcile", help="verify 全套＋索引一致性对表（--db 加冻结水位对表）")
    reconcile.add_argument("--root", required=True, help="活页账根（含 pages/）")
    reconcile.add_argument("--require-checkpoint", action="store_true",
                           help="每个非控制页必须是某检查点头的祖先，否则红")
    reconcile.add_argument("--db", default=None,
                           help="冻结水位对表：旧 SQLite 库路径（给出即按 cutover 水位分面比）")
    reconcile.add_argument("--streams", default="gate,lease,taskbook",
                           help="对表流闭集（逗号分隔；taskbook＝taskbook-runs 缩写）")
    reconcile.add_argument("--archive", action="append", default=None,
                           help="档案候选路径（可重复）")
    reconcile.add_argument("--require-archive", action="store_true",
                           help="史锚档案缺席也算红")
    retire = sub.add_parser("retire-old",
                            help="冻结后活动面零差即退役旧库（写 <db>.retired 旁挂标记）")
    retire.add_argument("--root", required=True, help="活页账根（含 pages/）")
    retire.add_argument("--db", required=True, help="旧 SQLite 库路径（只读档案）")
    retire.add_argument("--streams", default="gate,lease,taskbook",
                        help="对表流闭集（逗号分隔；taskbook＝taskbook-runs 缩写）")
    retire.add_argument("--by", default="moc", help="执行退役的人（留标记）")
    retire.add_argument("--via", default="page-ledger.cli", help="执行退役的工具（留标记）")
    freeze = sub.add_parser("freeze",
                            help="冻结＋水位线：旧库三流 → 档案 → cutover 锚页 → 清单／检查点")
    freeze.add_argument("--db", required=True, help="旧 SQLite 库路径（只读）")
    freeze.add_argument("--root", required=True, help="活页账根（须已有 genesis 锚）")
    freeze.add_argument("--archive", default=None,
                        help="规范 JSONL 档案路径（缺省落旧库同目录 archive/epoch-<ts>-<内容哈希前12位>.ndjson）")
    freeze.add_argument("--by", default="moc", help="落页人（须在政策件 by_names／human_names）")
    freeze.add_argument("--via", default="page_ledger freeze", help="落页工具名")
    freeze.add_argument("--refreeze", action="store_true",
                        help="水位已变时显式重冻（旧 cutover 留史；默认拒冻）")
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
    repair = sub.add_parser("repair-batch",
                            help="双写补偿：库行已落而页缺／未收口时按库行补页并收口（幂等）")
    repair.add_argument("--root", required=True, help="活页账根（含 pages/）")
    repair.add_argument("--db", required=True, help="库路径（只读；页按其行重建）")
    repair.add_argument("--batch", required=True,
                        help="批号（batch:gate:<ts>-<sha8>-<行指纹8>／batch:lease:<id>／batch:run:<id>）")
    repair.add_argument("--stream", default="gate",
                        help="流闭集 gate／lease／taskbook-runs（taskbook 可缩写）")
    repair.add_argument("--by", default="moc", help="补页人（须在政策件 by_names）")
    repair.add_argument("--via", default="page-ledger repair-batch", help="补页工具名")
    repair.add_argument("--execute", action="store_true",
                        help="真写盘（缺省只报告：算出该补什么并打印计划，零写盘）。"
                             "写盘另须过配对护栏＋授权围栏（SIH_LEDGER_CUTOVER_AUTHORIZED=1）")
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
    import os
    from urllib.parse import unquote, urlsplit

    from .fence import AUTH_ENV

    root = _require_root(args.root)
    if root is None:
        return _usage(f"--root 不是现存目录：{args.root!r}")

    raw_db = os.fspath(args.db)
    db_path = Path(raw_db)
    target = Path(raw_db).expanduser()
    is_file_uri = False
    try:
        parsed = urlsplit(raw_db)
        if parsed.scheme.lower() == "file" and (
                not parsed.netloc or parsed.netloc.lower() == "localhost"):
            target = Path(unquote(parsed.path)).expanduser()
            is_file_uri = True
        policy = load_policy()
        default_db = Path(str(policy["db"]["default_path"])).expanduser().resolve(strict=False)
        target = target.resolve(strict=False)
        is_default_db = target == default_db
        if not is_default_db:
            try:
                # 硬链接与软链指向同一 inode；只比规范路径会漏掉这类别名。
                is_default_db = os.path.samefile(target, default_db)
            except FileNotFoundError:
                pass
    except (KeyError, TypeError, ValueError, OSError, RuntimeError) as exc:
        _emit("red", {
            "root": str(root),
            "db": raw_db,
            "problems": [f"reindex 库路判定失败（fail-closed）：{exc}"],
        })
        return 1

    import ledgerdb  # noqa: PLC0415  晚加载：复用其缺省库同一性判定与异常类型

    if is_default_db:
        if os.environ.get(AUTH_ENV) != "1":
            _emit("red", {
                "root": str(root),
                "db": raw_db,
                "default_db": str(default_db),
                "problems": [
                    f"--db 指向缺省生产库（reindex 写入护栏）：{default_db}；"
                    f"未授权，须设置 {AUTH_ENV}=1 后才允许重建派生索引"
                ],
            })
            return 1
        try:
            ledgerdb_write_fence = ledgerdb._is_policy_default_path(str(default_db))
        except ledgerdb.LedgerError as exc:
            _emit("red", {
                "root": str(root),
                "db": raw_db,
                "default_db": str(default_db),
                "problems": [str(exc)],
            })
            return 1
        # ledgerdb 的真实写闸若适用，必须在原生 SQLite 开库前拒绝；否则空库场景
        # 会先被 sqlite3.connect 建出 0 字节文件，再因写授权缺失抛 LedgerError。
        if ledgerdb_write_fence and os.environ.get("SIH_LEDGER_WRITE_AUTHORIZED") != "1":
            _emit("red", {
                "root": str(root),
                "db": raw_db,
                "default_db": str(default_db),
                "problems": [
                    f"--db 指向缺省生产库（reindex 写入护栏）：{default_db}；"
                    "未授权，须设置 SIH_LEDGER_WRITE_AUTHORIZED=1 后才允许重建派生索引"
                ],
            })
            return 1
        db_path = default_db
    elif is_file_uri:
        # 非缺省 file: URI 也必须落到 URI 指向的文件，不能建成字面 ``file:...`` 路径。
        db_path = target

    store = PageStore(root)
    try:
        index = PageIndex(db_path)
        try:
            summary = index.rebuild(store)
        finally:
            index.close()
    except (PageLedgerError, ledgerdb.LedgerError) as exc:
        # 页内容／图结构红仍走既有工具异常面；这里只收索引库授权与路径拒绝。
        if isinstance(exc, PageLedgerError) and not str(exc).startswith("索引库"):
            raise
        _emit("red", {
            "root": str(root),
            "db": str(db_path),
            "problems": [str(exc)],
        })
        return 1
    _emit(
        "ok",
        {
            "root": str(root),
            "db": str(db_path),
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


# ── verify（F：全账判定；v2 波三 F 增在途批 pending 口径，spec §9） ────────
def _pointer(policy: dict, key: str, default: str) -> str:
    page = policy.get("page")
    if not isinstance(page, dict):
        return default
    return str(page.get(key, default))


def _terminal_events(policy: dict, kind: str) -> tuple[str, ...]:
    """某 kind 的终局事件闭集（政策件 [page.kinds.<kind>].terminal_events 现读）。

    未声明该键的 kind（如 gate_run/work_*）＝空表——其页永不判「终局」。
    """
    page = policy.get("page")
    if not isinstance(page, dict):
        page = policy
    kinds = page.get("kinds")
    rule = kinds.get(kind) if isinstance(kinds, dict) else None
    value = rule.get("terminal_events") if isinstance(rule, dict) else None
    if isinstance(value, list) and all(isinstance(x, str) for x in value):
        return tuple(value)
    return ()


def _batch_has_terminal(batch_pages: list[dict], policy: dict) -> bool:
    """批内是否含终局事件页（含终局＝已收口批：缺清单照旧红，不判 pending）。"""
    for page in batch_pages:
        events = _terminal_events(policy, str(page.get("kind")))
        if not events:
            continue
        public = page.get("public")
        event = public.get("event") if isinstance(public, dict) else None
        if isinstance(event, str) and event in events:
            return True
    return False


def _pending_max_hours(policy: dict):
    """在途批滞留阈值（政策件 [pending].max_age_hours 现读）；缺段/缺键/坏形＝None。"""
    section = policy.get("pending")
    if not isinstance(section, dict):
        return None
    value = section.get("max_age_hours")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        return None
    return float(value)


def _ts_age_hours(ts, now: datetime):
    """页 ts 距今小时数；缺/坏形＝None（调用方 fail-closed）。"""
    if not isinstance(ts, str):
        return None
    try:
        stamp = datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc)
    except ValueError:
        return None
    return (now - stamp).total_seconds() / 3600.0


def _pending_census(pages: list[dict], policy: dict) -> tuple[list[str], list[str],
                                                              list[str], str | None]:
    """批普查（在途批口径，spec v2 §9）。返回 (已收口缺清单批, 在途批, 过期在途批, 阈值红)。

    - 已收口缺清单批＝批内有页且含终局事件而无清单——照旧红（PGL-13 不弱化）；
    - 在途批＝批内有页、无终局事件、无清单——列 pending 不红（detail.pending 如实报）；
    - 过期在途批＝在途批里最新页 ts 距今超 [pending].max_age_hours——红（开批不收口）；
    - 阈值红＝政策件 [pending] 段缺/坏形（fail-closed：pending 无从判即不豁免任何批，
      全部无清单批照旧点名「缺清单」——不静默放行）。
    控制批（[page].batch_control）不入普查；已收口批的「恰一份清单＋集合相等＋
    后代汇合」检查一字不变（verify_manifest 只收到 pending/过期两桶豁免「缺清单」点名）。
    """
    manifest_kind = _pointer(policy, "manifest_kind", "batch_manifest")
    control_batch = _pointer(policy, "batch_control", "batch:control")
    batch_pages: dict[str, list[dict]] = {}
    for page in pages:
        batch = page.get("batch_id")
        if not isinstance(batch, str) or not batch.startswith("batch:") \
                or batch == control_batch:
            continue
        batch_pages.setdefault(batch, []).append(page)

    max_hours = _pending_max_hours(policy)
    threshold_problem: str | None = None
    if max_hours is None:
        threshold_problem = ("pending 阈值缺（政策件 [pending].max_age_hours 缺段/缺键/"
                             "坏形——fail-closed，在途批无从判过期）")
        max_hours = None

    terminal_missing: list[str] = []
    pending: list[str] = []
    expired: list[str] = []
    now = datetime.now(timezone.utc)
    for batch in sorted(batch_pages):
        pages_of = batch_pages[batch]
        if any(p.get("kind") == manifest_kind for p in pages_of):
            continue  # 已有清单的批归 verify_manifest 全套检查（恰一份/根/后代）
        if _batch_has_terminal(pages_of, policy):
            terminal_missing.append(batch)  # 已收口而缺清单——照旧红
            continue
        if threshold_problem is not None:
            continue  # 阈值坏形：不豁免（verify_manifest 普查照点），另有阈值红
        latest = max((_ts_age_hours(p.get("ts"), now) for p in pages_of
                      if _ts_age_hours(p.get("ts"), now) is not None),
                     default=None)
        if latest is None:
            terminal_missing.append(batch)  # ts 不可解析＝fail-closed，不豁免
            continue
        if latest > max_hours:
            expired.append(batch)
        else:
            pending.append(batch)
    return terminal_missing, pending, expired, threshold_problem


def _superseded_anchor_ids(pages: list[dict], policy: dict) -> set[str]:
    """被 cutover 页接管的锚页 ID 集合（旧锚当史的唯一凭据）。

    两条记法都认（皆属 W2 冻结合同）：cutover 页的 `supersedes` 字段（若在）与
    refs 里的 `page:<锚页ID>`（freeze 现写法：refs 记着在账 genesis 锚）。只认真在账
    的锚页（genesis／cutover kind）——普通页的 `page:` 引用不算「旧锚接管」。
    未被任何 cutover 接管的 genesis 不在集合内：它的档案悬空必须照红（审计阻断 3）。
    """
    cutover_kind = _pointer(policy, "cutover_kind", "cutover")
    genesis_kind = _pointer(policy, "genesis_kind", "genesis")
    anchor_ids = {str(page.get("page_id")) for page in pages
                  if page.get("kind") in (genesis_kind, cutover_kind)}
    superseded: set[str] = set()
    for page in pages:
        if page.get("kind") != cutover_kind:
            continue
        raw = page.get("supersedes")
        if isinstance(raw, list):
            superseded.update(item for item in raw if isinstance(item, str))
        refs = page.get("refs")
        if isinstance(refs, list):
            for ref in refs:
                if isinstance(ref, str) and ref.startswith("page:"):
                    candidate = ref[len("page:"):]
                    if candidate in anchor_ids:
                        superseded.add(candidate)
    return superseded


def _cutover_page_ids(pages: list[dict], policy: dict) -> set[str]:
    """在账 cutover 页 ID 集合（覆盖判定用：cutover 绝不受在途批豁免）。"""
    kind = _pointer(policy, "cutover_kind", "cutover")
    return {str(p.get("page_id")) for p in pages if p.get("kind") == kind}


def _verify_problems(root: Path, policy: dict, *, require_checkpoint: bool,
                     pages: list[dict], scan_problems: list[str],
                     db_path: Path | None = None,
                     require_cutover: bool = False) -> list[str]:
    """全账红单收集（顺序稳定去重）：页面 → DAG → 冲突 → 清单（含 pending）→ 检查点 → 覆盖
    → 诚实面（空账／尚未切正／档案锚／影子期无水位线；W3 诚实门）。"""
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
    terminal_missing, pending, expired, threshold_problem = _pending_census(pages, policy)
    if threshold_problem:
        add([threshold_problem])
    manifests = [p for p in pages if p.get("kind") == manifest_kind]
    if manifests:
        # 每份清单各验一遍（含「每非控制批恰一份」全账面），红单去重；
        # 在途批与过期在途批豁免普查的「缺清单」点名——在途列 pending 不红，
        # 过期由本面点带阈值读数的专红（verify_manifest 无阈值上下文）。
        for manifest in manifests:
            add(verify_manifest(manifest, pages, policy,
                                pending_batches=pending + expired))
    else:
        # 账本里一份清单都没有：已收口批直接点名缺清单；在途批归 pending／过期面。
        add(f"批 {batch} 缺清单（账本无任何清单页）" for batch in terminal_missing)
    max_hours = _pending_max_hours(policy)
    for batch in expired:
        latest = max((p.get("ts") for p in pages
                      if p.get("batch_id") == batch), default="?")
        add([f"批 {batch} pending 过期：批内最新页 {latest} 距今超 {max_hours:g} 小时"
             "（开批不收口＝账面漂移）"])

    checkpoints = [p for p in pages if p.get("kind") == checkpoint_kind]
    for checkpoint in checkpoints:
        add(verify_checkpoint(checkpoint, pages, policy))
    add(verify_monotonic(pages, policy))
    if require_checkpoint:
        # 覆盖判定豁免在途批（pending／过期 pending——它们已按在途口径列名或点名，
        # 不再逐页点覆盖红；已收口批的页照旧页页须被检查点覆盖，一字不弱化）。
        # **例外：cutover 页绝不受在途批豁免**——冻结水位线页没被检查点覆盖，
        # 就是「切正动作本身没贴封条」，必须红（审计阻断 1）。
        in_flight = set(pending) | set(expired)
        cutover_ids = _cutover_page_ids(pages, policy)
        add(uncovered([p for p in pages
                       if p.get("batch_id") not in in_flight
                       or p.get("page_id") in cutover_ids],
                      policy))
    # ── 诚实面（W3 诚实门：假绿整治；判据不依赖旧库在盘） ────────────────
    genesis_kind = _pointer(policy, "genesis_kind", "genesis")
    cutover = latest_cutover(pages, policy)
    if not any(p.get("kind") == genesis_kind for p in pages):
        add(["空账永不绿：账上无 genesis 锚页（页账未立或锚被删——不造空壳绿）"])
    if cutover is None and require_cutover:
        # 无 cutover ⇒ 红（字面判据，无严格面例外、无 count>0 例外；审计阻断 2）：
        # 任何账本（含空档案生来账）未切正就是影子账——不是「未来的事」。
        # 本判据对严格面与普通 verify 一视同仁：普通面也算「检查」，不能留影子绿出口。
        # 缺省 False 只为 freeze 自身留口（它正要造 cutover 页，若冻结前就把
        # 「无 cutover」当红，冻结动作永远无法起手＝死锁）；verify／reconcile 两调用面
        # 一律显式传 True（带不带 --require-checkpoint 都算）：审计阻断 2 去掉了
        # 「count>0」与「非严格面」两个例外——没有影子绿出口。
        add(["账本尚未切正：无 cutover 冻结水位线页（生产账仍是影子／空壳）"])
    if db_path is not None:
        retired = page_read.is_retired(db_path)
        if not retired and cutover is None:
            add([f"影子期无冻结水位线（no_watermark）：旧库 {db_path} 未退役而账无"
                 " cutover 页——冻结前先跑 freeze 切正"])
    if cutover is not None:
        # 水位页形状不合（口径无从取）＝红；形状只作「能取口径」的入场券，
        # 档案与水位数值的对表归 reconcile --db 与 cutover 考题面。
        try:
            cutover_watermarks(cutover, policy)
        except PageLedgerError as exc:
            add([f"cutover 水位页不合规（口径无从取）：{exc}"])
    return problems


def _run_verify(args) -> int:
    root = _require_root(args.root)
    if root is None:
        return _usage(f"--root 不是现存目录：{args.root!r}")
    policy = load_policy()
    pages, scan_problems = _scan_pages(PageStore(root), policy)
    db_path = (Path(args.db).expanduser() if getattr(args, "db", None) else None)
    archive_face = _archive_face(
        root, policy, db_path=db_path,
        explicit=getattr(args, "archive", None) or [],
        require_archive=bool(getattr(args, "require_archive", False)),
        pages=pages)
    problems = _verify_problems(root, policy, require_checkpoint=args.require_checkpoint,
                                pages=pages, scan_problems=scan_problems,
                                db_path=db_path, require_cutover=True)
    problems = problems + [p for p in archive_face["problems"]
                           if p not in set(problems)]
    _, pending, _, _ = _pending_census(pages, policy)
    cutover = latest_cutover(pages, policy)
    superseded = _superseded_anchor_ids(pages, policy)
    detail = {
        "root": str(root),
        "pages": len(pages),
        "checkpoints": sum(1 for p in pages
                           if p.get("kind") == _pointer(policy, "checkpoint_kind", "checkpoint")),
        "require_checkpoint": bool(args.require_checkpoint),
        "cutover": cutover["page_id"] if cutover is not None else None,
        "superseded_anchors": sorted(superseded),
        "pending": pending,
        "archive_check": archive_face,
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


def _parse_streams(raw: str) -> list[str] | None:
    """--streams 解析：逗号分隔、缩写归一、越三流闭集即 None（用法错）。"""
    names: list[str] = []
    for piece in str(raw or "").split(","):
        name = piece.strip()
        if not name:
            continue
        name = page_read.normalize_stream(name)
        if name not in writer.STREAM_KINDS:
            return None
        if name not in names:
            names.append(name)
    return names or None


def _stream_face_keys(policy: dict, stream: str, *,
                      include_raw_text: bool = True) -> list[str]:
    """对表行面＝页 public ∪ {ts} ∪ 工作台 ops 键（read.OPS_FIELDS 同源）。

    有 cutover（冻结后）⇒ 原文 ops（note／steps）不入行面，与读投影同形（R401）；
    影子期（无 cutover）⇒ 保留原文 ops，与旧库原文面对表。
    """
    kind = writer.STREAM_KINDS[stream]
    keys = list(public_fields(policy, kind)) + ["ts"]
    required, optional = page_read.OPS_FIELDS.get(stream, ((), ()))
    raw_text = page_read.RAW_TEXT_OPS.get(stream, frozenset())
    if not include_raw_text:
        optional = tuple(key for key in optional if key not in raw_text)
    return keys + list(required) + list(optional)


_LEGACY_DB_DIR_FLAGS = (os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
                        | getattr(os, "O_NOFOLLOW", 0))
_LEGACY_DB_READ_FLAGS = (os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
                         | getattr(os, "O_NONBLOCK", 0))


class _LegacyDbMissing(PageLedgerError):
    """旧库路径不存在；CLI 保留既有缺件用法码，直接读面仍失败关闭。"""


@contextmanager
def _legacy_db_input(db_path):
    """安全打开旧库输入并持有其只读句柄，直到调用方读完。

    父目录逐级 ``O_DIRECTORY｜O_NOFOLLOW``，目标先 ``lstat`` 再以
    ``O_RDONLY｜O_NOFOLLOW｜O_NONBLOCK`` 打开，随后 ``fstat`` 复核普通文件与
    同一 inode。符号链接、目录、特殊文件及检查后被换目标一律拒绝；不创建库或表。
    """
    display = Path(db_path).expanduser()
    raw = os.fspath(display)
    if "\x00" in raw:
        raise PageLedgerError(f"旧库路径含 NUL，拒绝读取：{display}")
    try:
        # 不做 abspath 的 ``..`` 折叠：``link/../db`` 的真实语义必须先逐级
        # no-follow 走完再判定，否则校验路径可能与 SQLite 实际路径不是同一个。
        absolute = display if display.is_absolute() else Path.cwd() / display
    except (OSError, RuntimeError) as exc:
        raise PageLedgerError(f"旧库路径不可判定（fail-closed）：{display}（{exc}）") from exc
    if not absolute.name:
        raise PageLedgerError(f"旧库路径不是普通文件路径，拒绝读取：{display}")
    if not getattr(os, "O_DIRECTORY", 0) or not getattr(os, "O_NOFOLLOW", 0):
        raise PageLedgerError(f"当前平台不支持旧库安全路径遍历，拒绝读取：{display}")

    dir_fd = -1
    file_fd = -1
    try:
        try:
            dir_fd = os.open(absolute.anchor, _LEGACY_DB_DIR_FLAGS)
        except OSError as exc:
            raise PageLedgerError(
                f"旧库根目录不可安全打开：{display}（{exc}）") from exc
        for part in absolute.parent.parts[1:]:
            try:
                next_fd = os.open(part, _LEGACY_DB_DIR_FLAGS, dir_fd=dir_fd)
            except FileNotFoundError as exc:
                raise _LegacyDbMissing(
                    f"旧库缺件（fail-closed 拒读）：{display}") from exc
            except OSError as exc:
                raise PageLedgerError(
                    f"旧库父目录含符号链接或不是真实目录，拒绝读取："
                    f"{display}（{exc}）") from exc
            os.close(dir_fd)
            dir_fd = next_fd

        try:
            before = os.stat(absolute.name, dir_fd=dir_fd, follow_symlinks=False)
        except FileNotFoundError as exc:
            raise _LegacyDbMissing(f"旧库缺件（fail-closed 拒读）：{display}") from exc
        except OSError as exc:
            raise PageLedgerError(
                f"旧库路径不可判定（fail-closed）：{display}（{exc}）") from exc
        if stat.S_ISLNK(before.st_mode):
            raise PageLedgerError(f"旧库路径是符号链接，拒绝读取：{display}")
        if not stat.S_ISREG(before.st_mode):
            raise PageLedgerError(f"旧库路径不是普通文件，拒绝读取：{display}")

        try:
            file_fd = os.open(absolute.name, _LEGACY_DB_READ_FLAGS, dir_fd=dir_fd)
        except FileNotFoundError as exc:
            raise _LegacyDbMissing(f"旧库缺件（fail-closed 拒读）：{display}") from exc
        except OSError as exc:
            raise PageLedgerError(
                f"旧库不可安全只读打开：{display}（{exc}）") from exc
        try:
            opened = os.fstat(file_fd)
        except OSError as exc:
            raise PageLedgerError(
                f"旧库只读打开后不可复核（fail-closed）：{display}（{exc}）") from exc
        if not stat.S_ISREG(opened.st_mode) or (
                opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
            raise PageLedgerError(
                f"旧库只读打开后不是同一普通文件，拒绝读取：{display}")

        def verify_current() -> None:
            """SQLite 只读连接前后复核路径仍指向刚打开的同一普通文件。"""
            try:
                current = os.stat(absolute.name, dir_fd=dir_fd, follow_symlinks=False)
            except OSError as exc:
                raise PageLedgerError(
                    f"旧库读取期间路径不可复核（fail-closed）：{display}（{exc}）") from exc
            if not stat.S_ISREG(current.st_mode) or (
                    current.st_dev, current.st_ino) != (opened.st_dev, opened.st_ino):
                raise PageLedgerError(
                    f"旧库读取期间被替换或不再是普通文件，拒绝读取：{display}")

        yield display, verify_current
    finally:
        if file_fd >= 0:
            os.close(file_fd)
        if dir_fd >= 0:
            os.close(dir_fd)


def _validate_legacy_db_input(db_path) -> None:
    """入口预检；真正读取时 _db_stream_rows 或迁移／冻结调用会再持有句柄复核。"""
    with _legacy_db_input(db_path):
        pass


def _db_stream_rows(db_path: Path, stream: str, face_keys: list[str], *,
                    with_chain: bool = False):
    """旧库某流的行面（face 投影＋origin＋entity_key）；流未声明＝None。库红＝抛。

    with_chain=True 时另带 seq／hash（冻结水位线对表用：按 seq 切档案面／活动面，
    last_hash 对旧库链末行；不带时保持旧行形，既有调用零变化）。
    """
    import ledgerdb  # noqa: PLC0415  晚加载：页账核心不硬依赖旧底座（对表面专用）
    pol = ledgerdb.load_policy()
    if stream not in (pol.get("streams") or {}):
        return None
    try:
        with _legacy_db_input(db_path) as (safe_db, verify_current):
            conn = ledgerdb.connect(safe_db, pol, read_only=True)
            try:
                verify_current()
                records = list(ledgerdb.iter_events(conn, stream))
            except sqlite3.Error as exc:
                raise ledgerdb.LedgerError(
                    f"旧库只读对表失败（缺表或坏库，拒绝建表）：{db_path}（{exc}）") from exc
            finally:
                conn.close()
            verify_current()
    except _LegacyDbMissing as exc:
        raise ledgerdb.LedgerError(str(exc)) from exc
    rows: list[dict] = []
    for record in records:
        payload = record.get("payload")
        if not isinstance(payload, dict):
            continue
        row = {
            "face": {key: payload[key] for key in face_keys if key in payload},
            "origin": str(record.get("origin") or ""),
            "entity": str(record.get("entity_key") or ""),
        }
        if with_chain:
            row["seq"] = int(record.get("seq", 0))
            row["hash"] = str(record.get("hash") or "")
        rows.append(row)
    return rows


def _dedup_faces(rows: list[dict]) -> list[dict]:
    """face 行去重（保首现）——gate 旧读法同口径，两本对表才同形。"""
    seen: set[str] = set()
    out: list[dict] = []
    for row in rows:
        key = canonical_json(row["face"])
        if key in seen:
            continue
        seen.add(key)
        out.append(row)
    return out


def _archive_face_verdict_db(rows: list[dict], watermark: dict) -> list[str]:
    """档案面口径（seq ≤ watermark.max_seq）：只核条数与 last_hash，不要求有页。"""
    problems: list[str] = []
    if len(rows) != watermark["rows"]:
        problems.append(
            f"档案面条数不符：水位冻结 {watermark['rows']} 行 vs 旧库现算 {len(rows)} 行")
    last_hash = str(rows[-1]["hash"]) if rows else ""
    if watermark["last_hash"] != last_hash:
        problems.append(
            "档案面最后哈希不符（旧库在同一水位上被改过或截断）："
            f"水位 {watermark['last_hash']} vs 旧库 {last_hash or '(空流)'}")
    legacy_now = sum(1 for row in rows if row["origin"] == "legacy")
    if legacy_now != watermark["legacy_rows"]:
        problems.append(
            f"档案面 legacy 条数不符：水位 {watermark['legacy_rows']} vs 旧库 {legacy_now}")
    return problems


def _same_entity(a: dict, b: dict, entity_field: str) -> bool:
    return str(a.get(entity_field) or "") == str(b.get(entity_field) or "")


def _live_face_problems(rows: list[dict], page_rows: list[dict],
                        entity_field: str, stream: str,
                        *, retired: bool = False) -> list[str]:
    """活动面口径（seq > watermark.max_seq）：每实体必须有页、行面与终态须与页账相等。

    退役态（retired=True，R⑤）：**只核到退役序号**——退役之后的账面事实只在页账，
    「页有旧库无」对旧库不算缺（这一向不报红）；「旧库有页无」与行面/终态相等照旧
    全红（退役前就该有页的行缺了页是真问题）。非退役态一字不变。
    """
    problems: list[str] = []
    live_entities = {str(row["entity"]) for row in rows}
    page_entities = {str(row.get(entity_field) or "") for row in page_rows}
    live_missing = sorted(live_entities - page_entities)
    page_only = sorted(page_entities - live_entities)
    if live_missing:
        problems.append(
            f"冻结后 live 行在旧库而页账缺（{len(live_missing)} 实体）：{live_missing[:8]}")
    if page_only and not retired:
        problems.append(
            f"页在账而冻结后旧库缺（{len(page_only)} 实体）：{page_only[:8]}")
    live_faces = [row["face"] for row in rows]
    page_faces = [dict(row) for row in page_rows
                  if str(row.get(entity_field) or "") in live_entities]
    if writer.STREAM_KINDS[stream] == "gate_run":
        # gate 旧读法按 canonical 去重——两边同口径再比。
        live_faces = [row["face"] for row in _dedup_faces(
            [{"face": face} for face in live_faces])]
        page_faces = [row["face"] for row in _dedup_faces(
            [{"face": face} for face in page_faces])]
    problems.extend(page_read.compare_rows(live_faces, page_faces))
    problems.extend(page_read.final_state_diffs(
        live_faces, page_faces,
        entity_of=lambda row: str(row.get(entity_field) or "")))
    return problems


def _streams_compare(root: Path, db_path: Path, streams: list[str],
                     policy: dict) -> dict:
    """对表（用户裁定 2026-12-04「冻结＋水位线」口径）：档案面／活动面分开判。

    口径（取代 v2 的 origin=legacy 豁免——那是临时口径，本批放弃）：
      - 读最近一张 cutover 页拿三流水位；seq ≤ watermark.max_seq 的行＝档案面
        （只核条数与 last_hash，不要求有页）；seq > watermark.max_seq 的行＝活动面
        （每实体必须有页、行面与终态须与页账相等）。
      - 没有 cutover 页而旧库在场：退回逐实体比（兼容影子期），detail 标
        "no_watermark": true，上层（W3 门）据此判红；旧库已退役（<db>.retired 在场）
        则不再索取 cutover 页。
      - 实体键字段名现读旧库政策件 [streams.<name>].entity_key——代码零私设。
    """
    import ledgerdb  # noqa: PLC0415  晚加载：页账核心不硬依赖旧底座（对表面专用）
    old_policy = ledgerdb.load_policy()
    from .migrate import latest_cutover, cutover_watermarks  # noqa: PLC0415

    archived = page_read.is_retired(db_path)
    all_pages = list(PageStore(root, policy=policy).iter_pages())
    cutover = latest_cutover(all_pages, policy)
    marks: dict[str, dict] | None = None
    watermark_problems: list[str] = []
    if cutover is not None:
        try:
            marks = cutover_watermarks(cutover, policy)
        except PageLedgerError as exc:
            watermark_problems = [f"cutover 水位页不合规（口径无从取）：{exc}"]

    detail: dict[str, dict] = {}
    problems: list[str] = list(watermark_problems)
    for stream in streams:
        face_keys = _stream_face_keys(policy, stream,
                                      include_raw_text=cutover is None)
        try:
            entity_field = str((old_policy.get("streams") or {})
                               .get(stream, {}).get("entity_key") or "")
        except Exception:  # noqa: BLE001  政策件形坏＝按空串（下游页行取不到即点红）
            entity_field = ""
        if not entity_field:
            detail[stream] = {"problems": ["流未在旧库政策件声明（entity_key 缺）"]}
            problems.append(f"{stream}：流未在旧库政策件声明（entity_key 缺）")
            continue
        try:
            db_rows = _db_stream_rows(db_path, stream, face_keys, with_chain=True)
        except Exception as exc:  # noqa: BLE001  库路坏／政策件不合＝该流红
            detail[stream] = {"problems": [f"旧库读红：{exc}"]}
            problems.append(f"{stream}：旧库读红：{exc}")
            continue
        if db_rows is None:
            detail[stream] = {"problems": ["流未在旧库政策件声明"]}
            problems.append(f"{stream}：流未在旧库政策件声明")
            continue
        try:
            page_rows = page_read.read_rows_for_stream(root, stream, policy=policy)
        except PageLedgerError as exc:
            detail[stream] = {"problems": [f"页账读红：{exc}"]}
            problems.append(f"{stream}：页账读红：{exc}")
            continue

        if marks is not None and stream in marks:
            watermark = marks[stream]
            archived_rows = [row for row in db_rows
                             if row["seq"] <= watermark["max_seq"]]
            live_rows = [row for row in db_rows
                         if row["seq"] > watermark["max_seq"]]
            stream_problems = _archive_face_verdict_db(archived_rows, watermark)
            stream_problems += _live_face_problems(live_rows, page_rows,
                                                   entity_field, stream,
                                                   retired=archived)
            detail[stream] = {
                "db_rows": len(db_rows),
                "page_rows": len(page_rows),
                "watermark": {"max_seq": watermark["max_seq"],
                              "rows": watermark["rows"],
                              "legacy_rows": watermark["legacy_rows"],
                              "last_hash": watermark["last_hash"]},
                "archive": {"rows": len(archived_rows),
                            "problems": [p for p in stream_problems
                                         if p.startswith(("档案面", "旧库在同一水位"))]},
                "post_freeze": {"rows": len(live_rows),
                                "missing_entities": len(
                                    {row["entity"] for row in live_rows} - {
                                        str(r.get(entity_field) or "") for r in page_rows})},
                "legacy_only_entities": len({
                    row["entity"] for row in archived_rows
                    if row["origin"] == "legacy"} - {
                        str(r.get(entity_field) or "") for r in page_rows}),
                "problems": stream_problems,
            }
            problems.extend(f"{stream}：{p}" for p in stream_problems)
            continue

        # 无水位线（影子期兼容）：逐实体比＋明标 no_watermark，交上层判红。
        def _page_entity(row: dict) -> str:
            return str(row.get(entity_field) or "")

        page_entities = {_page_entity(row) for row in page_rows}
        db_live = [row for row in db_rows if row["origin"] != "legacy"]
        live_missing = sorted({row["entity"] for row in db_live
                               if row["entity"] not in page_entities})
        page_only = sorted(entity for entity in page_entities
                           if not any(row["entity"] == entity for row in db_rows))
        shared_faces = [row["face"] for row in db_rows if row["entity"] in page_entities]
        page_faces = [dict(row) for row in page_rows if _page_entity(row) in page_entities]
        if writer.STREAM_KINDS[stream] == "gate_run":
            shared_faces = [row["face"] for row in _dedup_faces(
                [{"face": face} for face in shared_faces])]
            page_faces = [row["face"] for row in _dedup_faces(
                [{"face": face} for face in page_faces])]
        stream_problems = page_read.compare_rows(shared_faces, page_faces)
        stream_problems += page_read.final_state_diffs(
            shared_faces, page_faces, entity_of=_page_entity)
        if live_missing:
            stream_problems.append(
                f"live 行在旧库而页账缺（{len(live_missing)} 实体）：{live_missing[:8]}")
        if page_only and not archived:
            # 退役态（R⑤）不把「页有旧库无」当缺——退役后的新事实只在页账。
            stream_problems.append(
                f"页在账而旧库缺（{len(page_only)} 实体）：{page_only[:8]}")
        problems.extend(f"{stream}：{p}" for p in stream_problems)
        detail[stream] = {
            "db_rows": len(db_rows),
            "page_rows": len(page_rows),
            "no_watermark": True,
            "legacy_only_entities": len({
                row["entity"] for row in db_rows if row["origin"] == "legacy"
            } - page_entities),
            "problems": stream_problems,
        }

    return {
        "streams": detail,
        "problems": problems,
        "watermark": {
            "present": marks is not None,
            "page": cutover["page_id"] if cutover is not None else None,
            "retired": archived,
        },
    }


def _archive_candidates(root: Path, db_path: Path | None,
                        explicit: list[str]) -> list[str]:
    """档案候选面：（1）显式 --archive；（2..4）目录面**与读投影同口径**。

    目录顺序＝旧库同目录 ``archive/`` → **页根自己的``archive/``** → 页根上一级
    ``archive/``（字符串去重、先到先得）——**直接复用** ``archive_read``
    的 ``_candidate_directories``（唯一出处，本处不另写一套规则；2c 批 F3 的
    B-02 根因正是「两份候选面各写一套」，读投影修好了 CLI 还漏着）。

    页上不写档案路径（路径会泄绝对路径、撞导出禁词），所以可解析性靠「候选文件
    算 sha256 与页上 archive_root 对表」——候选面宁宽不含糊。旧库缺省位
    （政策件 [db].default_path 或 SIH_LEDGER_DB 解析出的路径）由同一函数解析，
    让 `verify --root ledger` 不带参也能找到生产档案（~/.sih/sihankor/archive/）。
    """
    from .archive_read import _candidate_directories, _policy_db_path  # noqa: PLC0415

    seen: list[str] = []
    for raw in explicit:
        path = str(Path(raw).expanduser())
        if path not in seen:
            seen.append(path)
    if db_path is not None:
        resolved_db = Path(db_path).expanduser()
    else:
        try:
            import ledgerdb  # noqa: PLC0415
            policy = ledgerdb.load_policy()
        except Exception:  # noqa: BLE001  旧底座政策件坏＝候选面退到「只按页根推」
            policy = None
        resolved_db = _policy_db_path(policy) if policy is not None else None
        if resolved_db is None:
            resolved_db = Path(root).expanduser()
    dirs: list[Path] = _candidate_directories(Path(root), resolved_db)
    for directory in dirs:
        if not directory.is_dir():
            continue
        for entry in sorted(directory.iterdir(), key=lambda item: item.name):
            if entry.is_file() and entry.suffix == ".ndjson":
                path = str(entry)
                if path not in seen:
                    seen.append(path)
    return seen


def _archive_face(root: Path, policy: dict, *, db_path, explicit,
                  require_archive: bool, pages=None) -> dict:
    """detail.archive_check（给 W3 诚实门接线）：锚页的档案是否在盘且同字节。

    W2 `archive_check` 把**所有** genesis 都当「史锚」（悬空只列 `dangling_history`、
    不判红）。W3 诚实门要收紧这一条（审计阻断 3）：**只有真被 cutover 接管的 genesis
    才算史锚**；未被任何 cutover 接管却档案悬空的 genesis 是真悬空，必须照红。
    判据仍在 CLI 侧一处收口（`migrate.archive_check` 本体的史锚口径不动、已交付
    四态合同不变），不另起第二套面。
    """
    from .migrate import archive_check  # noqa: PLC0415
    candidates = _archive_candidates(root, db_path, list(explicit or ()))
    face = archive_check(root, candidates, policy=policy,
                         require_archive=require_archive, pages=pages)
    if pages is not None and not require_archive:
        superseded = _superseded_anchor_ids(list(pages), policy)
        escalated: list[str] = []
        kept: list[dict] = []
        for item in face.get("dangling_history") or []:
            if item.get("kind") == "cutover" or item.get("page_id") in superseded:
                kept.append(item)
                continue
            reason = ("档案哈希不符（异字节／过时快照）"
                      if item.get("state") == "root_mismatch" else "档案缺席（锚悬空）")
            escalated.append(
                f"锚页 {item.get('page_id')}（genesis，未被 cutover 接管）{reason}："
                f"{item.get('archive_root')}")
        if escalated:
            problems = list(face.get("problems") or [])
            problems.extend(text for text in escalated if text not in set(problems))
            face["problems"] = problems
            face["state"] = "red"
            face["dangling_history"] = kept
    return face


def _run_reconcile(args) -> int:
    root = _require_root(args.root)
    if root is None:
        return _usage(f"--root 不是现存目录：{args.root!r}")
    streams: list[str] | None = None
    if getattr(args, "db", None):
        streams = _parse_streams(args.streams)
        if streams is None:
            return _usage(f"--streams 越三流闭集 {sorted(writer.STREAM_KINDS)}"
                          f"（taskbook 可作缩写）：{args.streams!r}")
        db_path = Path(args.db).expanduser()
        try:
            _validate_legacy_db_input(db_path)
        except _LegacyDbMissing:
            return _usage(f"--db 不是现存旧库文件（对表不凭空建库）：{args.db!r}")
        except PageLedgerError as exc:
            _emit("red", {"db": str(db_path), "root": str(root),
                          "problems": [str(exc)]})
            return 1
    policy = load_policy()
    pages, scan_problems = _scan_pages(PageStore(root), policy)
    db_path = (Path(args.db).expanduser() if getattr(args, "db", None) else None)
    problems = _verify_problems(root, policy, require_checkpoint=args.require_checkpoint,
                                pages=pages, scan_problems=scan_problems,
                                db_path=db_path, require_cutover=True)
    index_face = _index_consistency(root, pages)
    problems = problems + [p for p in index_face["problems"] if p not in set(problems)]
    archive_face = _archive_face(
        root, policy, db_path=db_path,
        explicit=getattr(args, "archive", None) or [],
        require_archive=bool(getattr(args, "require_archive", False)),
        pages=pages)
    problems = problems + [p for p in archive_face["problems"]
                           if p not in set(problems)]
    streams_face: dict = {}
    if streams is not None:
        streams_face = _streams_compare(root, Path(args.db).expanduser(), streams, policy)
        problems = problems + [p for p in streams_face["problems"]
                               if p not in set(problems)]
    _, pending, _, _ = _pending_census(pages, policy)
    cutover = latest_cutover(pages, policy)
    superseded = _superseded_anchor_ids(pages, policy)
    detail = {
        "root": str(root),
        "pages": len(pages),
        "require_checkpoint": bool(args.require_checkpoint),
        "cutover": cutover["page_id"] if cutover is not None else None,
        "superseded_anchors": sorted(superseded),
        "index": {"state": index_face["state"], "pages": index_face["pages"]},
        "archive_check": archive_face,
        "pending": pending,
        "problems": problems,
    }
    if streams is not None:
        detail["streams"] = streams_face["streams"]
        detail["watermark"] = streams_face["watermark"]
        detail["db"] = str(Path(args.db).expanduser())
    if problems:
        _emit("red", detail)
        return 1
    _emit("ok", detail)
    return 0


# ── retire-old（A2：影子零差后退役旧库——写 <db>.retired 旁挂标记） ─────────
_RETIRE_MARKER_DIR_FLAGS = (os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
                            | getattr(os, "O_NOFOLLOW", 0))
_RETIRE_MARKER_READ_FLAGS = (os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
                             | getattr(os, "O_NONBLOCK", 0))
_RETIRE_MARKER_TEMP_FLAGS = (os.O_WRONLY | os.O_CREAT | os.O_EXCL
                             | getattr(os, "O_NOFOLLOW", 0))


def _open_retire_marker_parent(marker: Path) -> tuple[int, str]:
    """逐级 no-follow 打开标记父目录；返回目录句柄与目标名。"""
    display = Path(marker).expanduser()
    if "\x00" in os.fspath(display):
        raise PageLedgerError(f"退役标记路径含 NUL，拒绝写入：{display}")
    try:
        # 与旧库输入同口径：先逐级走完 ``..``，不在校验前折叠路径。
        absolute = display if display.is_absolute() else Path.cwd() / display
    except (OSError, RuntimeError) as exc:
        raise PageLedgerError(f"退役标记路径不可判定：{display}（{exc}）") from exc
    if not absolute.name or absolute.name in (".", ".."):
        raise PageLedgerError(f"退役标记路径不是文件名，拒绝写入：{display}")
    if not getattr(os, "O_DIRECTORY", 0) or not getattr(os, "O_NOFOLLOW", 0):
        raise PageLedgerError(f"当前平台不支持退役标记安全路径遍历，拒绝写入：{display}")

    dir_fd = -1
    try:
        dir_fd = os.open(absolute.anchor, _RETIRE_MARKER_DIR_FLAGS)
        for part in absolute.parent.parts[1:]:
            next_fd = os.open(part, _RETIRE_MARKER_DIR_FLAGS, dir_fd=dir_fd)
            old_fd = dir_fd
            dir_fd = next_fd
            os.close(old_fd)
        return dir_fd, absolute.name
    except OSError as exc:
        if dir_fd >= 0:
            os.close(dir_fd)
        raise PageLedgerError(
            f"退役标记父目录含符号链接或不是真实目录，拒绝写入："
            f"{display}（{exc}）") from exc


def _read_retire_marker_at(dir_fd: int, name: str, marker: Path, *,
                           missing_ok: bool = True) -> bytes | None:
    """在已安全打开的父目录内只读普通标记；符号链接／特殊文件一律拒绝。"""
    try:
        before = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
    except FileNotFoundError:
        if missing_ok:
            return None
        raise PageLedgerError(f"退役标记不存在：{marker}")
    except OSError as exc:
        raise PageLedgerError(f"退役标记路径不可判定：{marker}（{exc}）") from exc
    if stat.S_ISLNK(before.st_mode):
        raise PageLedgerError(f"退役标记是符号链接，拒绝读写：{marker}")
    if not stat.S_ISREG(before.st_mode):
        raise PageLedgerError(f"退役标记不是普通文件，拒绝读写：{marker}")

    file_fd = -1
    try:
        file_fd = os.open(name, _RETIRE_MARKER_READ_FLAGS, dir_fd=dir_fd)
        opened = os.fstat(file_fd)
        if not stat.S_ISREG(opened.st_mode) or (
                opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
            raise PageLedgerError(f"退役标记在检查后发生变化，拒绝读写：{marker}")
        chunks: list[bytes] = []
        while True:
            chunk = os.read(file_fd, 1024 * 1024)
            if not chunk:
                break
            chunks.append(chunk)
        read_back = os.fstat(file_fd)
        if not stat.S_ISREG(read_back.st_mode) or (
                read_back.st_dev, read_back.st_ino,
                read_back.st_size, read_back.st_mtime_ns
        ) != (opened.st_dev, opened.st_ino,
              opened.st_size, opened.st_mtime_ns):
            raise PageLedgerError(f"退役标记在读取期间发生变化，拒绝读写：{marker}")
    except OSError as exc:
        raise PageLedgerError(f"退役标记不可安全读取：{marker}（{exc}）") from exc
    finally:
        if file_fd >= 0:
            os.close(file_fd)

    try:
        after = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
    except OSError as exc:
        raise PageLedgerError(f"退役标记读后不可复判定：{marker}（{exc}）") from exc
    if not stat.S_ISREG(after.st_mode) or (
            after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns
    ) != (read_back.st_dev, read_back.st_ino,
          read_back.st_size, read_back.st_mtime_ns):
        raise PageLedgerError(f"退役标记在读取期间发生变化，拒绝读写：{marker}")
    return b"".join(chunks)


def _read_retire_marker(marker: Path) -> bytes | None:
    """安全读标记；不存在返回 None，任何非普通文件或逃逸路径即红。"""
    dir_fd, name = _open_retire_marker_parent(marker)
    try:
        return _read_retire_marker_at(dir_fd, name, marker)
    finally:
        os.close(dir_fd)


def _write_retire_marker(marker: Path, body: bytes) -> None:
    """原子写普通标记，并在落位后重新打开核对普通文件与完整字节。"""
    dir_fd, name = _open_retire_marker_parent(marker)
    tmp_name: str | None = None
    tmp_fd = -1
    try:
        # 已有符号链接／目录／FIFO 在造临时件之前即拒，绝不跟随或打开特殊文件。
        _read_retire_marker_at(dir_fd, name, marker)
        for _ in range(16):
            candidate = f".{name}.{os.urandom(8).hex()}.tmp"
            try:
                tmp_fd = os.open(candidate, _RETIRE_MARKER_TEMP_FLAGS, 0o666,
                                 dir_fd=dir_fd)
                tmp_name = candidate
                break
            except FileExistsError:
                continue
        if tmp_fd < 0 or tmp_name is None:
            raise PageLedgerError(f"退役标记临时文件不可创建：{marker}")

        opened = os.fstat(tmp_fd)
        linked = os.stat(tmp_name, dir_fd=dir_fd, follow_symlinks=False)
        if not stat.S_ISREG(opened.st_mode) or not stat.S_ISREG(linked.st_mode) or (
                opened.st_dev, opened.st_ino) != (linked.st_dev, linked.st_ino):
            raise PageLedgerError(f"退役标记临时文件不是普通文件或已变化：{marker}")
        try:
            view = memoryview(body)
            while view:
                written = os.write(tmp_fd, view)
                if written <= 0:
                    raise OSError("短写")
                view = view[written:]
            os.fsync(tmp_fd)
        except OSError as exc:
            raise PageLedgerError(f"退役标记写不了：{marker}（{exc}）") from exc
        finally:
            os.close(tmp_fd)
            tmp_fd = -1

        # 落位前再查一次；若期间出现非普通文件，拒绝替换并清理临时件。
        _read_retire_marker_at(dir_fd, name, marker)
        os.replace(tmp_name, name, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
        tmp_name = None
        read_back = _read_retire_marker_at(dir_fd, name, marker, missing_ok=False)
        if read_back != body:
            raise PageLedgerError(f"退役标记原子写后读回字节不一致，拒绝交付：{marker}")
    except OSError as exc:
        raise PageLedgerError(f"退役标记写不了：{marker}（{exc}）") from exc
    finally:
        if tmp_fd >= 0:
            os.close(tmp_fd)
        if tmp_name is not None:
            try:
                os.unlink(tmp_name, dir_fd=dir_fd)
            except FileNotFoundError:
                pass
        os.close(dir_fd)


def _run_retire_old(args) -> int:
    import ledgerdb  # noqa: PLC0415  晚加载：归一化旧底座预期拒绝

    root = _require_root(args.root)
    if root is None:
        return _usage(f"--root 不是现存目录：{args.root!r}")
    streams = _parse_streams(args.streams)
    if streams is None:
        return _usage(f"--streams 越三流闭集 {sorted(writer.STREAM_KINDS)}"
                      f"（taskbook 可作缩写）：{args.streams!r}")
    db_path = Path(args.db).expanduser()
    try:
        _validate_legacy_db_input(db_path)
    except _LegacyDbMissing:
        return _usage(f"--db 不是现存文件：{args.db!r}")
    except PageLedgerError as exc:
        _emit("red", {"db": str(db_path), "root": str(root),
                      "problems": [str(exc)]})
        return 1
    by = str(args.by).strip()
    if not by:
        return _usage("--by 不得为空")
    try:
        policy = load_policy()
    except PageLedgerError as exc:
        _emit("red", {"db": str(db_path), "root": str(root),
                      "problems": [str(exc)]})
        return 1
    try:
        from .fence import authorization_problems  # noqa: PLC0415  退役入口与 freeze 同口径

        problems = authorization_problems(db_path=db_path, root=root, policy=policy)
    except (PageLedgerError, ledgerdb.LedgerError) as exc:
        _emit("red", {"db": str(db_path), "root": str(root),
                      "problems": [str(exc)]})
        return 1
    if problems:
        _emit("red", {"db": str(db_path), "root": str(root),
                      "problems": problems})
        return 1
    marker = page_read.retire_marker_path(db_path)
    try:
        marker_bytes = _read_retire_marker(marker)
    except (OSError, PageLedgerError) as exc:
        _emit("red", {"db": str(db_path), "marker": str(marker),
                      "problems": [str(exc)]})
        return 1
    if marker_bytes is not None:
        try:
            marker_detail = json.loads(marker_bytes.decode("utf-8"))
        except (TypeError, ValueError):
            marker_detail = None
        if isinstance(marker_detail, dict) and marker_detail.get("retired") is True:
            _emit("ok", {"db": str(db_path), "marker": str(marker),
                         "already_retired": True,
                         "marker_detail": marker_detail})
            return 0
    try:
        compare = _streams_compare(root, db_path, streams, policy)
    except (PageLedgerError, ledgerdb.LedgerError) as exc:
        _emit("red", {"db": str(db_path), "root": str(root),
                      "problems": [str(exc)]})
        return 1
    if compare["problems"]:
        _emit("red", {"db": str(db_path), "marker": str(marker),
                      "problems": compare["problems"],
                      "streams": compare["streams"],
                      "watermark": compare.get("watermark"),
                      "note": "活动面未零差——不许退役（先补页/对平再退）"})
        return 1
    # 冻结面与活动面两行读数（retire 报告口径，用户 2026-04 冻结＋水位线裁定）。
    frozen_rows = {stream: face.get("watermark", {}).get("rows", 0)
                   for stream, face in compare["streams"].items()}
    active_rows = {stream: face.get("post_freeze", {}).get("rows")
                   for stream, face in compare["streams"].items()}
    detail = {
        "retired": True,
        "retired_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "root": str(root),
        "db": str(db_path),
        "streams": streams,
        "by": by,
        "via": str(args.via),
        "frozen_face": frozen_rows,
        "active_face": active_rows,
        "watermark": compare.get("watermark"),
        "compare": compare["streams"],
    }
    body = (json.dumps(detail, ensure_ascii=False, sort_keys=True,
                       separators=(",", ":")) + "\n").encode("utf-8")
    try:
        _write_retire_marker(marker, body)
    except (OSError, PageLedgerError) as exc:
        _emit("red", {"db": str(db_path), "marker": str(marker),
                      "problems": [str(exc)]})
        return 1
    _emit("ok", {"db": str(db_path), "marker": str(marker),
                 "already_retired": False, "streams": streams, "by": by,
                 "frozen_face": frozen_rows, "active_face": active_rows,
                 "note": "旧库自此只作只读档案；读面只认页账（R102.1），页账该流缺席明报红不回退；对账只核到退役序号（R⑤）"})
    return 0


# ── freeze（W2：冻结＋水位线——档案锚页＋三流水位＋立即收口检查点） ──────────
def _freeze_recovery_expected_pages(root: Path, *, by: str, via: str) -> dict[str, bytes]:
    """算出本次 freeze 续做可能要新写的清单／检查点页（不落盘）。

    只用于原子临时件清理的预期字节对表：候选临时件必须内嵌其中某页 page_id，且
    字节是该页 canonical 字节的前缀，才准许删除。这样同名用户文件不会被误删；
    普通 verify／reconcile 的严格拒写语义完全不变。
    """
    policy = load_policy()
    store = PageStore(root, policy=policy)
    pages = list(store.iter_pages())
    previous = latest_cutover(pages, policy)
    if previous is None:
        return {}
    manifest_kind = _pointer(policy, "manifest_kind", "batch_manifest")
    batch_pages = [page for page in pages if page.get("batch_id") == previous.get("batch_id")]
    manifests = [page for page in batch_pages if page.get("kind") == manifest_kind]
    if len(manifests) > 1:
        return {}  # 多清单本身即红；不猜该删哪一份临时件，交 freeze 原闸拒绝。
    ts = previous["public"].get("frozen_at") or previous.get("ts")
    expected: dict[str, bytes] = {}
    if manifests:
        manifest = manifests[0]
    else:
        from .manifest import build_manifest  # noqa: PLC0415

        manifest = build_manifest(
            batch_id=previous["batch_id"], pages_in_batch=batch_pages,
            parents=sorted(page["page_id"] for page in batch_pages),
            by=by, via=via, ts=ts, policy=policy)
        expected[manifest["page_id"]] = canonical_json(manifest).encode("utf-8")
        pages.append(manifest)
    if uncovered(pages, policy):
        checkpoint = build_checkpoint(
            pages=pages, heads=dag.heads(pages), by=by, via=via, ts=ts, policy=policy)
        expected[checkpoint["page_id"]] = canonical_json(checkpoint).encode("utf-8")
    return expected


def _run_freeze(args) -> int:
    import ledgerdb  # noqa: PLC0415  晚加载：归一化旧底座预期拒绝
    from .migrate import freeze as freeze_old_ledger  # noqa: PLC0415
    db_path = Path(args.db).expanduser()
    try:
        _validate_legacy_db_input(db_path)
    except _LegacyDbMissing:
        return _usage(f"--db 不是现存旧库文件（冻结不凭空建库）：{args.db!r}")
    except PageLedgerError as exc:
        _emit("red", {"db": str(db_path), "root": str(args.root),
                      "problems": [str(exc)]})
        return 1
    root = Path(args.root).expanduser()
    if not root.is_dir():
        return _usage(f"--root 不是现存页根：{args.root!r}")
    by = str(args.by).strip()
    if not by:
        return _usage("--by 不得为空")
    temp_cleanup = {"state": "not_run", "removed": [], "skipped": []}
    try:
        from .fence import authorization_problems  # noqa: PLC0415  仅冻结入口接线

        archive_path = Path(args.archive).expanduser() if args.archive else None
        problems = authorization_problems(
            db_path=db_path, root=root, archive_path=archive_path)
        if problems:
            _emit("red", {"db": str(db_path), "root": str(root),
                          "archive": str(archive_path) if archive_path else None,
                          "problems": problems})
            return 1
        expected_pages = _freeze_recovery_expected_pages(
            root, by=by, via=str(args.via))
        temp_cleanup = sweep_atomic_temps(root, expected_pages=expected_pages)
        with _legacy_db_input(db_path) as (safe_db, verify_current):
            result = freeze_old_ledger(
                db_path=safe_db, root=root, archive_path=archive_path,
                by=by, via=str(args.via), refreeze=bool(args.refreeze))
            verify_current()
    except (PageLedgerError, ledgerdb.LedgerError) as exc:
        _emit("red", {"db": str(db_path), "root": str(root),
                      "archive": str(args.archive) if args.archive else None,
                      "temp_cleanup": temp_cleanup,
                      "problems": [str(exc)]})
        return 1
    detail = {
        "db": result["db"],
        "root": result["root"],
        "reused": bool(result.get("reused")),
        "archive": result.get("archive"),
        "archive_root": result.get("archive_root"),
        "archive_page_count": result.get("archive_page_count"),
        "frozen_at": result.get("frozen_at"),
        "watermarks": result.get("watermarks"),
        "post_freeze": result.get("post_freeze"),
        "cutover": result.get("cutover"),
        "manifest": result.get("manifest"),
        "checkpoint": result.get("checkpoint"),
        "supersedes": result.get("supersedes"),
        "temp_cleanup": temp_cleanup,
    }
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


# ── repair-batch（双写补偿面；F5 第 4 条） ────────────────────────────────
def _run_repair_batch(args) -> int:
    root = _require_root(args.root)
    if root is None:
        return _usage(f"--root 不是现存目录：{args.root!r}")
    db_path = Path(args.db).expanduser()
    if not db_path.is_file():
        return _usage(f"--db 不是现存库文件（不凭空补页）：{args.db!r}")
    from .repair import repair_batch  # noqa: PLC0415  仅本入口装载
    policy = load_policy()
    execute = bool(getattr(args, "execute", False))
    try:
        result = repair_batch(root=root, db_path=db_path, batch_id=str(args.batch),
                              stream=str(args.stream), by=str(args.by),
                              via=str(args.via), policy=policy, execute=execute)
    except PageLedgerError as exc:
        _emit("red", {"root": str(root), "batch": str(args.batch),
                      "stream": str(args.stream), "execute": execute,
                      "problems": [str(exc)]})
        return 1
    _emit("ok", {"root": str(root), **result,
                 **({} if execute else {
                     "report_only": True,
                     "note": "缺省只报告（零写盘）；写盘须显式 --execute 且过配对＋授权围栏"})})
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
    import ledgerdb  # noqa: PLC0415  晚加载：归一化旧底座预期拒绝

    db_path = Path(args.db).expanduser()
    root = Path(args.root).expanduser()
    archive_path = Path(args.archive).expanduser()
    try:
        with _legacy_db_input(db_path) as (safe_db, verify_current):
            from .fence import authorization_problems  # noqa: PLC0415  仅迁移入口接线

            problems = authorization_problems(
                db_path=safe_db, root=root, archive_path=archive_path)
            if problems:
                _emit("red", {"db": str(db_path), "root": str(args.root),
                              "archive": str(args.archive), "problems": problems})
                return 1
            result = migrate_old_ledger(db_path=safe_db, root=root,
                                        archive_path=archive_path)
            verify_current()
    except _LegacyDbMissing as exc:
        _emit("red", {"db": str(db_path), "root": str(args.root),
                      "archive": str(args.archive), "problems": [str(exc)]})
        return 1
    except (PageLedgerError, ledgerdb.LedgerError) as exc:
        _emit("red", {"db": str(db_path), "root": str(args.root),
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
        if args.command == "retire-old":
            return _run_retire_old(args)
        if args.command == "freeze":
            return _run_freeze(args)
        if args.command == "checkpoint":
            return _run_checkpoint(args)
        if args.command == "repair-batch":
            return _run_repair_batch(args)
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

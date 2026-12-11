#!/usr/bin/env python3
"""活页账读投影（page_ledger.read）——页 public＋本机工作台 ops 合并成旧读法同形的行。

授权链：用户裁定 2026-12-03「只脱敏，不锁／旧账退役只有一本账」（活页账 v2）
→ experiments/rigs/spec-page-ledger-v2.md §2／§4 → 本件
→ runtime/tests/test_page_ledger_readover.py（考题面）。

对外接口：
    read_enabled(environ=None) -> bool
        读分流旗：SIH_PAGE_LEDGER_READ ∈ {"1","on","true"} 才切页账读源；缺省 off
        ＝旧读路一字不动（三模块 _load_rows_default 的分流开关）。
    page_root(environ=None) -> Path
        页根＝SIH_LEDGER_HOME（缺／空白即 PageLedgerError——不猜路径，同 writer 口径）。
    normalize_stream(name) -> str
        流名归一："taskbook" → "taskbook-runs"（任务单缩写口）；其余原样。
    stream_has_pages(root, stream, *, policy=None) -> bool
        该流在页账里是否有页（页根缺席＝False）。
    read_rows_for_stream(root, stream, *, policy=None) -> list[dict]
        行投影：页 public ∪ {ts} ∪ 本机工作台 ops（spec v2 §2）。行序＝页 DAG
        拓扑序（因果序＝旧库 seq 序；并列以 (ts, page_id) 定序，确定性可复算）。
        gate 流按 canonical 行去重（与旧读法同口径）。工作台缺必需 ops 键
        ⇒ PageLedgerError（按公开引用点名——不静默读旧库，spec v2 §2「报红/退人」）。
    rows_if_available(root, stream, *, policy=None) -> list[dict] | None
        有 cutover→档案行（该流 seq ≤ 最近 cutover 水位 max_seq）＋页行；档案缺席／
        不可解析即红，不静默丢历史。无 cutover＝影子期，仅页行；页根缺席或既无
        cutover 又该流零页→None（调用方回退旧库，仅影子期；旧库已退役则调用方须红，
        见 is_retired）。有 cutover 时该流零活动页仍须返回档案行。
    is_retired(db_path) -> bool / retire_marker_path(db_path) -> Path
        旧库退役标记＝<db>.retired 旁挂文件（cli retire-old 写；页账缺席时禁止回退读旧库）。

行形（与旧库 payload 在「公开面＋ts＋ops」口径上同形）：
    gate          {commit, dirty, gates, gates_sha, ts}
    lease         {lease_id, event, branch, base_commit, holder, run_id, ts,
                   worktree, sealed_at}
    taskbook-runs {run_id, event, branch, spec_sha256, backend, seat, ts,
                   spec_path, worktree, output_file, session_pid[, model,
                   model_snapshot]}
  原文（note/steps/goal/action/summary/reason 等）不入行——留在原系统（旧账文件、
  任务书、证据包）；页与行只写公开字段＋refs（spec v2 §2「只脱敏，不锁」）。

边界：本件只读（页文件＋索引 ops 表）与退役标记文件；不写页、不写旧库、不碰 ~/.sih；
gate/lease/taskbook 三流闭集与 writer.STREAM_KINDS 同源。零第三方依赖。

python3.12 标准库实现。
"""
from __future__ import annotations

import heapq
import json
import os
from collections import defaultdict
from pathlib import Path

from .canon import canonical_json
from .errors import PageLedgerError
from .index import PageIndex
from .policy import load_policy
from .store import PageStore
from .writer import ENABLE_VALUES

# 读分流旗（spec v2 §4）：与双写旗同值域、不同名——读与写各一个开关，翻旗互不牵动。
READ_FLAG_ENV = "SIH_PAGE_LEDGER_READ"

# 三流闭集＝writer.STREAM_KINDS（gate／lease／taskbook-runs）；缩写口归一。
STREAM_ALIASES: dict[str, str] = {"taskbook": "taskbook-runs"}

# 本机工作台 ops 键面（spec v2 §2；操作字段只进每机 index.sqlite 的 ops 表）：
#   (必需键, 可选键)。必需键缺项＝读投影红（退人）；可选键有则并入、无则不冒充。
#   note（lease）与 note/steps（taskbook-runs）＝R108.2 不丢字段：新页必带（写面
#   必带键），读面列**可选**——既有历史页（R108.2 之前落的）缺这两键不红。
OPS_FIELDS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "gate": ((), ()),
    "lease": (("worktree", "sealed_at"), ("note",)),
    "taskbook-runs": (
        ("spec_path", "worktree", "output_file", "session_pid"),
        ("model", "model_snapshot", "note", "steps"),
    ),
}

# 原文 ops（note／steps）＝R108.2「只写页不丢字段」的落点：冻结前影子期读页仍逐键
# 可对（与旧库原文面对表）；一旦有 cutover（冻结成档案，旧库只作只读史），合并读投影
# 与旧读法逐行同形（R401）——档案行与冻结后活动页都不再带这两键。原文仍在页 ops 里。
RAW_TEXT_OPS: dict[str, frozenset[str]] = {
    "lease": frozenset(("note",)),
    "taskbook-runs": frozenset(("note", "steps")),
}


def read_enabled(environ=None) -> bool:
    """读面切不切页账——判据走**唯一求值点** `policy.resolve_mode()`（R97.2）。

    旧口径（读 SIH_PAGE_LEDGER_READ 环境变量）已作废；旧旗仍在环境里 ⇒ 求值点红停。
    法源 `[page.mode]` 段**不许缺席**（R98.4 缺席即红）；段在而未写 read_mode＝按字段
    缺省（读旧库，旧面一字不变）。
    """
    from .policy import resolve_mode  # noqa: PLC0415 晚加载：避免装载期循环
    return resolve_mode(environ=environ)["read_mode"] == "page_ledger"


def page_root(environ=None) -> Path:
    """页根＝SIH_LEDGER_HOME（复用 writer 的 fail-closed 口径：缺／空白即拒）。"""
    from .writer import shadow_root
    return shadow_root(environ)


def normalize_stream(name: str) -> str:
    """流名归一：任务单缩写口 "taskbook" → "taskbook-runs"；其余原样返回。"""
    return STREAM_ALIASES.get(name, name)


def _stream_kind(stream: str, policy: dict) -> str:
    from .writer import STREAM_KINDS
    name = normalize_stream(stream) if isinstance(stream, str) else stream
    if not isinstance(name, str) or name not in STREAM_KINDS:
        raise PageLedgerError(
            f"流越闭集 {sorted(STREAM_KINDS)}（可缩写 taskbook）：{stream!r}")
    return STREAM_KINDS[name]


# ── 行序：页 DAG 拓扑序（因果序；并列以 (ts, page_id) 定序） ────────────────
def _topo_order(pages: list[dict]) -> list[dict]:
    """Kahn 拓扑排序：父先子后；就绪集以 (ts, page_id) 小顶堆定序（确定性）。

    页账是因果链（每页接当前头），拓扑序＝发射序＝旧库 seq 序——lease/taskbook
    的「末事件定态」语义依赖行序，必须与旧读法同因果。环／缺父（坏账）即拒读：
    乱序行会把末事件判错，宁红不猜。
    """
    by_id: dict[str, dict] = {}
    for page in pages:
        pid = page.get("page_id")
        if isinstance(pid, str) and pid:
            by_id[pid] = page
    indegree: dict[str, int] = {}
    children: dict[str, list[str]] = defaultdict(list)
    for pid, page in by_id.items():
        parents = [q for q in (page.get("parents") or []) if q in by_id]
        indegree[pid] = len(parents)
        for q in parents:
            children[q].append(pid)
    ready = [(str(page.get("ts") or ""), pid) for pid, page in by_id.items()
             if indegree[pid] == 0]
    heapq.heapify(ready)
    out: list[dict] = []
    while ready:
        _, pid = heapq.heappop(ready)
        out.append(by_id[pid])
        for child in sorted(children.get(pid, ())):
            indegree[child] -= 1
            if indegree[child] == 0:
                heapq.heappush(ready, (str(by_id[child].get("ts") or ""), child))
    if len(out) != len(by_id):
        stuck = sorted(set(by_id) - {p.get("page_id") for p in out})
        raise PageLedgerError(
            f"页账 DAG 不闭合（环或缺父，{len(stuck)} 页无法定序：{stuck[:4]}…）"
            "——读投影拒（先修账：page-ledger verify-pages）")
    return out


# ── 行投影 ────────────────────────────────────────────────────────────────
def _page_rows(root, stream: str, policy: dict, *,
               include_raw_text: bool = True,
               pages: list[dict] | None = None) -> list[dict]:
    name = normalize_stream(stream)
    kind = _stream_kind(stream, policy)
    if pages is None:
        pages = list(PageStore(root, policy=policy).iter_pages())
    pages = [page for page in pages if page.get("kind") == kind]
    ordered = _topo_order(pages)
    required, optional = OPS_FIELDS.get(name, ((), ()))
    need_ops = bool(required) or bool(optional)
    raw_text = RAW_TEXT_OPS.get(name, frozenset())
    index: PageIndex | None = None
    if need_ops and (Path(root) / "index.sqlite").is_file():
        index = PageIndex(Path(root) / "index.sqlite")
    try:
        rows: list[dict] = []
        for page in ordered:
            public = page.get("public")
            if not isinstance(public, dict):
                raise PageLedgerError(
                    f"页 public 不是对象（page_id={page.get('page_id')!r}）")
            row = dict(public)
            row["ts"] = page.get("ts")
            if need_ops:
                page_id = page.get("page_id")
                ops = index.read_ops(page_id) if index is not None else {}
                missing = [key for key in required if key not in ops]
                if missing:
                    raise PageLedgerError(
                        f"页 {page_id}（{name} 流）本机工作台缺操作字段 "
                        f"{missing}（refs={page.get('refs')}）——按公开引用报红，不静默读旧库")
                for key in list(required) + list(optional):
                    if key in ops:
                        if not include_raw_text and key in raw_text:
                            continue
                        row[key] = ops[key]
            rows.append(row)
    finally:
        if index is not None:
            index.close()
    if name == "gate":
        rows = _dedup_rows(rows)
    return rows


def _dedup_rows(rows: list[dict]) -> list[dict]:
    """按 canonical 行去重（保首现）——gate 旧读法（_gate_rows_db）同口径。"""
    seen: set[str] = set()
    out: list[dict] = []
    for row in rows:
        key = canonical_json(row)
        if key in seen:
            continue
        seen.add(key)
        out.append(row)
    return out


def stream_has_pages(root, stream: str, *, policy=None) -> bool:
    """该流在页账里是否有页（页根/pages 目录缺席＝False，不算红）。"""
    try:
        root_path = Path(root)
    except (TypeError, ValueError, OSError):
        return False
    if not root_path.is_dir() or not (root_path / "pages").is_dir():
        return False
    policy = policy if policy is not None else load_policy()
    kind = _stream_kind(stream, policy)
    store = PageStore(root_path, policy=policy)
    for page in store.iter_pages():
        if page.get("kind") == kind:
            return True
    return False


def read_rows_for_stream(root, stream: str, *, policy=None) -> list[dict]:
    """页 public＋本机工作台 ops → 旧读法同形的行（spec v2 §4；ops 缺项即红）。

    有 cutover（已冻结成档案）⇒ 原文 ops（note／steps）不入行，与旧读法逐行同形
    （R401）；无 cutover（影子期）⇒ 照 R108.2 带原文 ops 逐键可对。
    """
    policy = policy if policy is not None else load_policy()
    _stream_kind(stream, policy)  # 流越闭集先拒
    pages: list[dict] = []
    try:
        pages = list(PageStore(Path(root), policy=policy).iter_pages())
    except OSError:
        pages = []
    from .migrate import latest_cutover  # noqa: PLC0415  避免模块期循环
    frozen = latest_cutover(pages, policy) is not None
    return _page_rows(root, stream, policy,
                      include_raw_text=not frozen, pages=pages)


def rows_if_available(root, stream: str, *, policy=None) -> list[dict] | None:
    """有 cutover→水位内档案行＋页行；无 cutover 且零页→None（仅影子期回退）。

    有 cutover 时档案是历史承重面：缺席／不可解析一律抛 PageLedgerError，
    不得静默只返回页；即使该流没有冻结后的活动页，也必须返回档案行。ops 缺项
    照旧红；无 cutover 的影子期仍只返回页行。
    """
    policy = policy if policy is not None else load_policy()
    if not stream_has_pages(root, stream, policy=policy):
        try:
            root_path = Path(root)
        except (TypeError, ValueError, OSError):
            return None
        if not root_path.is_dir() or not (root_path / "pages").is_dir():
            return None
        from .migrate import latest_cutover  # noqa: PLC0415  避免模块期循环

        if latest_cutover(list(PageStore(root_path, policy=policy).iter_pages()), policy) is None:
            return None
    from .archive_read import archive_rows_for_stream  # noqa: PLC0415  避免模块期循环

    rows = archive_rows_for_stream(root, stream, policy=policy)
    rows += read_rows_for_stream(root, stream, policy=policy)
    if normalize_stream(stream) == "gate":
        rows = _dedup_rows(rows)
    return rows


# ── 旧库退役标记（<db>.retired 旁挂文件；cli retire-old 写、读面查） ────────
def retire_marker_path(db_path) -> Path:
    """退役标记路径＝<db>.retired（与旧库同目录旁挂，不写旧库本体一字）。"""
    return Path(str(Path(db_path).expanduser()) + ".retired")


def is_retired(db_path) -> bool:
    """旧库是否已退役（标记文件在场）。标记坏 JSON 不算退役（fail-closed 不猜）。"""
    marker = retire_marker_path(db_path)
    if not marker.is_file():
        return False
    try:
        detail = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(detail, dict) and detail.get("retired") is True


def read_retire_marker(db_path) -> dict | None:
    """读退役标记内容（无标记／坏标记＝None——查询语义）。"""
    marker = retire_marker_path(db_path)
    if not marker.is_file():
        return None
    try:
        detail = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return detail if isinstance(detail, dict) else None


# ── 两本对表（cli reconcile --streams 用；纯函数） ─────────────────────────
def compare_rows(db_rows: list[dict], page_rows: list[dict]) -> list[str]:
    """行数／键面／逐行／终态四查；返回红单（空＝零差）。

    行序不判（两边因果序各自成立）；多重集判逐行同形；终态＝每实体最后一行。
    红单只点名与计数，不回显整行内容（行面可能含路径——对表报告不作泄露面）。
    """
    problems: list[str] = []
    db_rows = list(db_rows)
    page_rows = list(page_rows)
    if len(db_rows) != len(page_rows):
        problems.append(
            f"行数不符：旧库 {len(db_rows)} 行 vs 页账 {len(page_rows)} 行")
    keys_db = sorted({str(k) for row in db_rows for k in row})
    keys_pg = sorted({str(k) for row in page_rows for k in row})
    if keys_db != keys_pg:
        only_db = sorted(set(keys_db) - set(keys_pg))
        only_pg = sorted(set(keys_pg) - set(keys_db))
        problems.append(
            f"键面不符：仅旧库有 {only_db}；仅页账有 {only_pg}")
    count_db: dict[str, int] = {}
    for row in db_rows:
        key = canonical_json(row)
        count_db[key] = count_db.get(key, 0) + 1
    count_pg: dict[str, int] = {}
    for row in page_rows:
        key = canonical_json(row)
        count_pg[key] = count_pg.get(key, 0) + 1
    only_db_rows = sorted(set(count_db) - set(count_pg))
    only_pg_rows = sorted(set(count_pg) - set(count_db))
    if only_db_rows:
        problems.append(f"仅旧库有的行 {sum(count_db[k] for k in only_db_rows)} 行"
                        f"（{len(only_db_rows)} 形）")
    if only_pg_rows:
        problems.append(f"仅页账有的行 {sum(count_pg[k] for k in only_pg_rows)} 行"
                        f"（{len(only_pg_rows)} 形）")
    diff_counts = [k for k in set(count_db) & set(count_pg)
                   if count_db[k] != count_pg[k]]
    if diff_counts and not only_db_rows and not only_pg_rows:
        problems.append(f"同行数不同（重复行计数不符）：{len(diff_counts)} 形")
    return problems


def final_state_diffs(db_rows: list[dict], page_rows: list[dict],
                      *, entity_of) -> list[str]:
    """终态对表：每实体**最后一行** canonical 相等；返回不符实体名单（确定性排序）。

    「最后一行」的定序必须两边同口径（F4b 修，2026-12-07）：旧库侧的行按 seq 递增
    给出，页侧的行却按 **page_id 字典序**给出（page_id 是内容哈希，与时间无关）。
    原先直接「取列表末项」⇒ 两边的「最后」根本不是同一行：同一实体多行时结果随
    哈希顺序漂移（实测：同一演练根改变写者顺序即红绿互换，见
    experiments/rigs/…/BATCH2C/line-b/F4B-FINDING.md）。本件改为**两边都按
    (ts, canonical_json) 定序**再取末项：时间即因果序，canonical 作同 ts 的确定性
    决胜，与输入顺序彻底解耦。
    """
    def _order(row: dict) -> tuple[str, str]:
        return (str(row.get("ts") or ""), canonical_json(row))

    final_db: dict[str, str] = {}
    for row in sorted(db_rows, key=_order):
        final_db[str(entity_of(row))] = canonical_json(row)
    final_pg: dict[str, str] = {}
    for row in sorted(page_rows, key=_order):
        final_pg[str(entity_of(row))] = canonical_json(row)
    diffs = [entity for entity in sorted(set(final_db) | set(final_pg))
             if final_db.get(entity) != final_pg.get(entity)]
    return diffs

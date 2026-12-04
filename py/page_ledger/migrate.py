#!/usr/bin/env python3
"""旧账迁移与冻结（page_ledger.migrate）——旧 SQLite 各流 → 规范档 → 锚页（F 席＋W2）。

按施工契约 §11（experiments/rigs/spec-page-ledger-v1.md）实现迁移三步（步步 fail-closed）：
  1. 只读旧 SQLite（URI mode=ro 开库，逐流 ledgerdb.iter_events）——gate/lease/
     taskbook-runs 三流（signoffs 留 v2）；旧行不解析改写、不导入页集合；
  2. 导出规范 JSONL 档案（每行 canonical_json(整行)，按 (stream, seq) 排序），
     archive_root ＝ "ar:" + sha256(档案字节)；
  3. 建 genesis 页锚住档案：parents=[]、by=人、via="page_ledger migrate"、
     batch:control、refs=["archive:<archive_root>"]、public/decision 按政策件
     genesis 行（archive_root／archive_page_count／ledger_version／created_at）。

冻结＋水位线（W2 席，用户裁定 2026-12-04「冻结那一刻之前的全部行只进档案＋锚页；
冻结之后的行必须条条有页」）——`freeze()`：
  1. 只读旧库三流各算水位 {rows, legacy_rows, max_seq, last_hash}（链验过才认）；
  2. 三流全量导成规范 JSONL 档案（复用迁移的 _iter_rows／_write_archive，不另起灶）；
  3. 写一张 cutover 页锚住 archive_root＋三流水位，parents=当前全部头，批用自己的
     批并立即收口（清单＋合并检查点），使 verify --require-checkpoint 立即可过；
  4. 幂等：水位与档案字节全同＝复用不叠账；任何一处变了＝拒，重冻须显式 refreeze
     （旧 cutover 页留作史，新页接在它后面）。

档案可解析（给 W3 诚实门接线）：`archive_check()` 逐个锚页（genesis／cutover）核对
档案是否在盘、重算 sha256 是否等于页上 archive_root，出
present|missing|root_mismatch|bad_root 四态；cutover 锚悬空一律红，genesis 史锚
悬空默认点名豁免（可用 --require-archive 升级为红）。

失败关闭（不猜、不兜底）：旧库缺件/坏表／档案已存在且字节不同/页账非空——一律
PageLedgerError 拒迁。旧库与旧 ndjson 原件一字不改（只读源）；页账非空即拒（宁可
不迁也不叠账）。写档案与写页都走原子落盘（临时文件 fsync 后 os.replace）。

授权链：用户裁定 2026-12-02「台账需要优化，并行推进是常态」（活页账 v1）
→ experiments/rigs/spec-page-ledger-v1.md §11 → 本件
→ 用户裁定 2026-12-04「冻结＋水位线」（W2：死锁解开）→ 本件 freeze 面
→ runtime/tests/test_page_ledger_migrate.py ＋ test_page_ledger_cutover.py（考题面）。
"""
from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import ledgerdb

from .errors import PageLedgerError
from .policy import CUTOVER_STREAMS, WATERMARK_KEYS, load_policy
from .store import PageStore
from .writer import emit, close_batch

# v1 迁移的三条流（spec §11；signoffs 签收账迁移留 v2，不在本面）。
MIGRATED_STREAMS: tuple[str, ...] = ("gate", "lease", "taskbook-runs")

MIGRATE_VIA = "page_ledger migrate"
MIGRATE_BY = "moc"
FREEZE_VIA = "page_ledger freeze"
CUTOVER_KIND = "cutover"
ARCHIVE_STATES: tuple[str, ...] = ("present", "missing", "root_mismatch", "bad_root")


# ── 只读开库（旧库一字不改的机械保证：mode=ro 打不开写路径） ────────────────
def _connect_ro(db_path) -> sqlite3.Connection:
    """只读开旧库（SQLite URI mode=ro）：缺件/打不开即 PageLedgerError。"""
    path = Path(db_path).expanduser()
    if not path.is_file():
        raise PageLedgerError(f"旧库缺件（fail-closed 拒迁）：{path}")
    uri = path.resolve().as_uri() + "?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True)
    except sqlite3.Error as exc:
        raise PageLedgerError(f"旧库不可开（只读）：{path}（{exc}）") from exc
    conn.row_factory = sqlite3.Row
    return conn


def _iter_rows(db_path) -> list[dict]:
    """逐流读旧行（payload 已解析），按 (stream, seq) 排序；坏表即拒。"""
    conn = _connect_ro(db_path)
    rows: list[dict] = []
    try:
        for stream in MIGRATED_STREAMS:
            try:
                for row in ledgerdb.iter_events(conn, stream):
                    rows.append(row)
            except sqlite3.Error as exc:
                raise PageLedgerError(f"旧库流 {stream!r} 不可读（坏表？）：{exc}") from exc
    finally:
        conn.close()
    rows.sort(key=lambda row: (str(row.get("stream")), int(row.get("seq", 0))))
    return rows


# ── 档案落盘（原子、幂等、异字节拒） ──────────────────────────────────────
def _write_archive(archive_path, rows: list[dict]) -> tuple[Path, str]:
    """写规范 JSONL 档案；返回（路径, archive_root）。已存在同字节＝幂等复用。"""
    path = Path(archive_path).expanduser()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise PageLedgerError(f"档案目录不可建：{path.parent}（{exc}）") from exc
    body = "".join(
        ledgerdb.canonical_json(row) + "\n" for row in rows
    ).encode("utf-8")
    if path.exists():
        try:
            existing = path.read_bytes()
        except OSError as exc:
            raise PageLedgerError(f"档案不可读（{path}）：{exc}") from exc
        if existing != body:
            raise PageLedgerError(
                f"档案已存在且字节不同（拒绝覆盖，fail-closed）：{path}")
    else:
        fd, tmp_name = tempfile.mkstemp(
            dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
        placed = False
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(body)
                handle.flush()
                os.fsync(handle.fileno())
            if path.exists():
                # 竞态守恒：落位前他人已放同件且字节不同即拒（同字节＝幂等）。
                if path.read_bytes() != body:
                    raise PageLedgerError(
                        f"档案已存在且字节不同（拒绝覆盖，fail-closed）：{path}")
            else:
                os.replace(tmp_name, path)
                placed = True
        finally:
            if not placed:
                try:
                    os.unlink(tmp_name)
                except FileNotFoundError:
                    pass
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return path, "ar:" + digest


def _page_ledger_nonempty(root, policy: dict) -> bool:
    """页账是否已有页（pages/ 目录有任何条目即视为非空——宁严不宽）。"""
    pages_dir = PageStore(root, policy=policy).pages_dir
    if not pages_dir.exists():
        return False
    if not pages_dir.is_dir():
        raise PageLedgerError(f"页根不是目录：{pages_dir}")
    return any(pages_dir.iterdir())


# ── 迁移主面 ──────────────────────────────────────────────────────────────
def migrate(*, db_path, root, archive_path, policy=None, by=MIGRATE_BY,
            ts=None) -> dict:
    """旧库 → 档案 → genesis 锚页；返回读数（archive_root／rows／genesis 等）。

    - 页账非空即拒（fail-closed：迁移只对空账做一次，绝不叠账）；
    - 旧库只读、旧 ndjson 不碰、旧行不导入页集合；
    - genesis 经 writer.emit 落盘并进索引（唯一写路径，不另起灶）。
    """
    policy = policy if policy is not None else load_policy()
    if _page_ledger_nonempty(root, policy):
        raise PageLedgerError(
            f"页账非空，拒迁（fail-closed：迁移只对空账做）：{Path(root).expanduser()}")

    rows = _iter_rows(db_path)
    archive, archive_root = _write_archive(archive_path, rows)
    per_stream: dict[str, int] = {}
    for row in rows:
        stream = str(row.get("stream"))
        per_stream[stream] = per_stream.get(stream, 0) + 1

    if ts is None:
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    page_cfg = policy.get("page") if isinstance(policy.get("page"), dict) else policy
    ledger_version = str(page_cfg.get("version", "page-v1")) if isinstance(page_cfg, dict) \
        else "page-v1"
    genesis = emit(
        root=root,
        kind="genesis",
        entity_key=archive_root,
        semantic_key={"archive_root": archive_root},
        decision={"archive_root": archive_root, "archive_page_count": len(rows)},
        payload={
            "archive_root": archive_root,
            "archive_page_count": len(rows),
            "ledger_version": ledger_version,
            "created_at": ts,
        },
        parents=[],
        refs=[f"archive:{archive_root}"],
        by=by,
        via=MIGRATE_VIA,
        batch_id="batch:control",
        ts=ts,
        policy=policy,
    )
    return {
        "db": str(Path(db_path).expanduser()),
        "archive": str(archive),
        "archive_root": archive_root,
        "rows": len(rows),
        "streams": per_stream,
        "genesis": genesis,
    }


# ════════════════════════════════════════════════════════════════════════════
# 冻结＋水位线（W2 席；用户裁定 2026-12-04）
#   死锁：迁移只把旧行导成档案＋锚页（不逐条进页），对表却要求「旧库 live 行必页」，
#   575 条 live 行永远补不上页、旧库永远退不了。新口径＝冻结那一刻之前的行只进档案
#   ＋锚页；冻结之后的行条条有页。分界线就是本段的 cutover 水位线页。
# ════════════════════════════════════════════════════════════════════════════
def _cutover_kind(policy: dict) -> str:
    """cutover kind 指针（政策件 [page].cutover_kind 现读；缺键不猜、直接红）。"""
    page = policy.get("page")
    if isinstance(page, dict):
        value = page.get("cutover_kind")
    elif "kinds" in policy and "version" in policy:
        value = policy.get("cutover_kind")
    else:
        value = None
    if not isinstance(value, str) or not value.strip():
        raise PageLedgerError(
            "政策件 [page].cutover_kind 缺键或坏形（fail-closed：冻结水位线页无从认）")
    return value.strip()


def stream_watermarks(db_path) -> dict[str, dict]:
    """旧库三流各算水位 {stream, rows, legacy_rows, max_seq, last_hash}（只读）。

    - rows／legacy_rows／max_seq 逐流现算；last_hash ＝该流最后一行（seq 最大者）的
      链哈希，空流取 [chain].genesis 链头（空流的「最后哈希」就是链头，可复算）；
    - 链坏／流不可读／流未在旧库政策件声明 ⇒ PageLedgerError（不猜、不跳过）。
    """
    import ledgerdb  # noqa: PLC0415  晚加载：页账核心不硬依赖旧底座

    old_policy = ledgerdb.load_policy()
    declared = set((old_policy.get("streams") or {}).keys())
    running = Path(db_path).expanduser()
    if not running.is_file():
        raise PageLedgerError(f"旧库缺件（fail-closed 拒冻）：{running}")
    missing = [stream for stream in MIGRATED_STREAMS if stream not in declared]
    if missing:
        raise PageLedgerError(
            f"旧库政策件缺流声明（fail-closed 拒冻）：{missing}"
            f"（已声明 {sorted(declared)}）")
    uri = running.resolve().as_uri() + "?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True)
        conn.row_factory = sqlite3.Row
    except sqlite3.Error as exc:
        raise PageLedgerError(f"旧库不可开（只读）：{running}（{exc}）") from exc
    genesis_hash = str(old_policy["chain"]["genesis"])
    watermarks: dict[str, dict] = {}
    try:
        for stream in MIGRATED_STREAMS:
            try:
                chain_problems = ledgerdb.verify_chain(conn, stream, old_policy)
            except sqlite3.Error as exc:
                raise PageLedgerError(
                    f"旧库流 {stream!r} 不可读（坏表？）：{exc}") from exc
            if chain_problems:
                raise PageLedgerError(
                    f"旧库流 {stream!r} 哈希链坏（fail-closed 拒冻）："
                    + "；".join(chain_problems[:3]))
            rows = list(ledgerdb.iter_events(conn, stream))
            legacy = sum(1 for row in rows if str(row.get("origin")) == "legacy")
            max_seq = max((int(row.get("seq", 0)) for row in rows), default=0)
            last_hash = str(rows[-1]["hash"]) if rows else genesis_hash
            watermarks[stream] = {
                "stream": stream,
                "rows": len(rows),
                "legacy_rows": legacy,
                "max_seq": max_seq,
                "last_hash": last_hash,
            }
    finally:
        conn.close()
    return watermarks


def _archive_path_bytes(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError as exc:
        raise PageLedgerError(f"档案不可读（{path}）：{exc}") from exc


def _cutover_watermark_problems(page: dict, policy: dict) -> list[str]:
    """cutover 页的水位形状核对（键闭集／流闭集／类型），返回红单（空＝过）。"""
    problems: list[str] = []
    kind = _cutover_kind(policy)
    if not isinstance(page, dict) or page.get("kind") != kind:
        return [f"不是 {kind!r} 页"]
    public = page.get("public")
    if not isinstance(public, dict):
        return ["cutover public 不是对象"]
    raw = public.get("watermarks")
    if not isinstance(raw, list) or not raw:
        return ["cutover public.watermarks 缺键或为空"]
    seen: set[str] = set()
    for i, entry in enumerate(raw):
        where = f"watermarks[{i}]"
        if not isinstance(entry, dict):
            problems.append(f"{where} 不是对象")
            continue
        missing = [key for key in WATERMARK_KEYS if key not in entry]
        extra = sorted(set(entry) - set(WATERMARK_KEYS))
        if missing:
            problems.append(f"{where} 缺键 {missing}")
        if extra:
            problems.append(f"{where} 多键 {extra}（键闭集）")
        stream = entry.get("stream")
        if stream not in CUTOVER_STREAMS:
            problems.append(f"{where}.stream 越流闭集 {list(CUTOVER_STREAMS)}：{stream!r}")
        elif stream in seen:
            problems.append(f"{where}.stream 重复：{stream!r}")
        else:
            seen.add(stream)
        for key in ("rows", "legacy_rows", "max_seq"):
            value = entry.get(key)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                problems.append(f"{where}.{key} 须为非负整数：{value!r}")
        last_hash = entry.get("last_hash")
        if not isinstance(last_hash, str) or not last_hash.strip():
            problems.append(f"{where}.last_hash 须为非空字符串：{last_hash!r}")
    declared = {entry.get("stream") for entry in raw if isinstance(entry, dict)}
    lacking = sorted(set(CUTOVER_STREAMS) - declared)
    if lacking:
        problems.append(f"watermarks 缺流（三流须全）：{lacking}")
    return problems


def latest_cutover(pages: list[dict], policy: dict) -> dict | None:
    """取最近一张 cutover 页（ts 大者优先，同 ts 以 page_id 定序）；无则 None。"""
    kind = _cutover_kind(policy)
    candidates = [page for page in pages if page.get("kind") == kind]
    if not candidates:
        return None
    return max(candidates, key=lambda page: (str(page.get("ts") or ""),
                                             str(page.get("page_id") or "")))


def cutover_watermarks(page: dict, policy: dict) -> dict[str, dict]:
    """把 cutover 页的水位读成 {stream: {rows, legacy_rows, max_seq, last_hash}}。

    形状不合即 PageLedgerError（fail-closed：水位残页不能拿来当对表口径）。
    """
    problems = _cutover_watermark_problems(page, policy)
    if problems:
        raise PageLedgerError("cutover 水位页不合规：" + "；".join(problems))
    public = page["public"]
    out: dict[str, dict] = {}
    for entry in public["watermarks"]:
        out[str(entry["stream"])] = {
            "rows": int(entry["rows"]),
            "legacy_rows": int(entry["legacy_rows"]),
            "max_seq": int(entry["max_seq"]),
            "last_hash": str(entry["last_hash"]),
        }
    return out


# ── 档案可解析核对（detail.archive_check 面，给 W3 诚实门接线） ─────────────
def archive_check(root, candidates=(), *, policy=None,
                  require_archive: bool = False, pages=None) -> dict:
    """逐个锚页（genesis／cutover）核对档案可解析；返回 detail.archive_check。

    锚页的 archive_root 是内容寻址哈希（页上不写路径——路径会泄绝对路径、
    撞导出禁词）。本函数以「候选档案文件」做匹配：

        candidates  显式候选档案路径（CLI 的 --archive、旧库同目录 archive/、
                    页根旁 archive/，见 cli._archive_candidates）；每个算 sha256
                    后按 root 建索引。

    每锚页状态（detail.archive_check.anchors[]）：
        present           某候选档案的 sha256 恰等于页上 archive_root（在盘且同字节）；
        missing           锚的档案不在候选里（锚悬空）；
        root_mismatch     有候选在场，但没有一份哈希等于该锚（异字节／过时快照）；
        bad_root          页上 archive_root 本身不是 ar:<64hex> 形（页坏）。

    `problems` 口径（分活锚与史锚）：
      - cutover 锚（活锚）：missing／root_mismatch／bad_root 一律红——冻结后没有可解析
        档案，等于水位线没有可复核的底稿，对表无从谈起。
      - genesis 锚（史锚）：默认列 `dangling_history` **不判红**——内容寻址页不可改、
        只追加；生产那张悬空 genesis（ar:e0350737…／991 行，档案已不在盘）即此形，
        新 cutover 页把它当史接管。require_archive=True 时史锚也判红（W3 严格模式）。
      - 档案在盘但行数与页上 archive_page_count 不符 ⇒ 红（过时快照冒充冻结面）。
      - present 且条数符而 genesis 仍可解析 ⇒ 不红（但记 present）。

    返回 {"state": ok|red, "anchors": [...], "dangling_history": [...],
          "problems": [...], "candidates": [{path, sha256, rows}]}。
    """
    policy = policy if policy is not None else load_policy()
    if pages is None:
        store = PageStore(root, policy=policy)
        try:
            pages = list(store.iter_pages())
        except PageLedgerError as exc:
            # 页账读红（篡改页等）：档案面无从锚定——记红，不崩 CLI（verify 面已点名页红）。
            return {"state": "red", "anchors": [], "dangling_history": [],
                    "problems": [f"档案面跳过（页账读红）：{exc}"], "candidates": []}
    else:
        pages = list(pages)
    cutover_kind = _cutover_kind(policy)
    genesis_kind = str((policy.get("page") or policy).get("genesis_kind", "genesis"))

    candidate_index: list[dict] = []
    for raw in candidates:
        path = Path(raw).expanduser()
        if not path.is_file():
            candidate_index.append({"path": str(path), "sha256": None, "rows": None,
                                    "problems": ["候选档案不在盘"]})
            continue
        body = _archive_path_bytes(path)
        candidate_index.append({
            "path": str(path),
            "sha256": "ar:" + hashlib.sha256(body).hexdigest(),
            "rows": len(body.splitlines()),
            "problems": [],
        })

    anchors: list[dict] = []
    problems: list[str] = []
    dangling_history: list[dict] = []
    for page in pages:
        kind = page.get("kind")
        if kind not in (genesis_kind, cutover_kind):
            continue
        public = page.get("public")
        pid = str(page.get("page_id"))
        if not isinstance(public, dict):
            problems.append(f"锚页 {pid} public 不是对象")
            continue
        root_value = public.get("archive_root")
        count_value = public.get("archive_page_count")
        record = {"page_id": pid, "kind": kind, "archive_root": root_value,
                  "archive_page_count": count_value, "state": "missing",
                  "path": None, "historical": kind == genesis_kind}
        if (not isinstance(root_value, str)
                or re.fullmatch(r"ar:[0-9a-f]{64}", root_value) is None):
            record["state"] = "bad_root"
            problems.append(f"锚页 {pid}（{kind}）archive_root 形不合：{root_value!r}")
            anchors.append(record)
            continue
        match = next((item for item in candidate_index
                      if item.get("sha256") == root_value), None)
        if match is not None:
            record["state"] = "present"
            record["path"] = match["path"]
            if (isinstance(count_value, int) and not isinstance(count_value, bool)
                    and match.get("rows") is not None and match["rows"] != count_value):
                record["count_ok"] = False
                problems.append(
                    f"锚页 {pid}（{kind}）档案行数不符：页上 {count_value} 行，"
                    f"档案 {match['rows']} 行（过时快照？）")
            else:
                record["count_ok"] = True
        elif candidate_index:
            record["state"] = "root_mismatch"
            if record["historical"] and not require_archive:
                record["note"] = "史锚悬空（档案异字节/不在候选）——旧锚当史，不判红"
                dangling_history.append({"page_id": pid, "kind": kind,
                                         "archive_root": root_value,
                                         "state": "root_mismatch"})
            else:
                problems.append(
                    f"锚页 {pid}（{kind}）档案哈希不符：页上 {root_value}，"
                    f"候选档案 {[item.get('sha256') for item in candidate_index]}"
                    "（档案异字节或过时快照）")
        else:
            record["state"] = "missing"
            if record["historical"] and not require_archive:
                record["note"] = "史锚悬空（档案不在盘）——旧锚当史，不判红"
                dangling_history.append({"page_id": pid, "kind": kind,
                                         "archive_root": root_value,
                                         "state": "missing"})
            else:
                problems.append(
                    f"锚页 {pid}（{kind}）档案缺席（锚悬空）：{root_value}")
        anchors.append(record)

    return {
        "state": "red" if problems else "ok",
        "anchors": anchors,
        "dangling_history": dangling_history,
        "problems": problems,
        "candidates": candidate_index,
    }


# ── 冻结主面（freeze） ────────────────────────────────────────────────────
def freeze(*, db_path, root, archive_path=None, policy=None, by=MIGRATE_BY,
           via=FREEZE_VIA, ts=None, refreeze=False) -> dict:
    """冻结＋水位线：旧库 → 档案 → cutover 锚页 → 批清单 → 合并检查点。

    口径（用户裁定 2026-12-04）：
      - 只读旧库（URI mode=ro），三流各算水位；链坏／流缺／旧库缺件＝拒；
      - 三流全量导成规范 JSONL 档案（archive_root＝sha256(档案字节)）；
      - 写 cutover 页：parents＝当前全部头、batch＝batch:cutover:<ts>、supersedes＝
        在账的 genesis 锚（旧悬空锚当史，内容寻址页一字不改）；随后立即收口该批
        （清单＋合并检查点），使 verify --require-checkpoint 当场可过；
      - 幂等：水位与上次 cutover 全同＝复用（不叠账、不落新页）；水位变了＝拒，
        须显式 refreeze（旧 cutover 留史，新页接后）；
      - 页账不合规（verify 红单）＝拒（不往坏账上叠锚）。

    返回读数：archive／archive_root／watermarks／post_freeze（每流活动面读数）／
    cutover／manifest／checkpoint／reused。
    """
    policy = policy if policy is not None else load_policy()
    from . import cli as cli_mod  # noqa: PLC0415  晚加载：复用现成判定面，避免循环导入

    root_path = Path(root).expanduser()
    store = PageStore(root_path, policy=policy)
    pages = list(store.iter_pages())
    if not pages:
        raise PageLedgerError(
            f"页账为空，拒冻（fail-closed：先 migrate 建 genesis 锚）：{root_path}")

    # 1) 页账合规（不往坏账上叠锚）；verification 复用 cli 的判定面（不另起灶）。
    scan_pages, scan_problems = cli_mod._scan_pages(store, policy)
    if scan_problems:
        raise PageLedgerError(
            "页账不合规，拒冻（fail-closed）：" + "；".join(scan_problems[:5]))
    verify_problems = cli_mod._verify_problems(
        root_path, policy, require_checkpoint=False,
        pages=scan_pages, scan_problems=[])
    if verify_problems:
        raise PageLedgerError(
            "页账判定红，拒冻（fail-closed）：" + "；".join(verify_problems[:5]))
    pages = scan_pages

    # 2) 水位现算（旧库只读；链坏即拒）。
    watermarks = stream_watermarks(db_path)

    # 3) 幂等：与最近一张 cutover 页比对（水位全同＝复用，不碰档案不落新页）。
    previous = latest_cutover(pages, policy)
    if previous is not None:
        previous_marks = cutover_watermarks(previous, policy)
        same = all(
            previous_marks.get(stream) is not None
            and previous_marks[stream]["rows"] == watermarks[stream]["rows"]
            and previous_marks[stream]["legacy_rows"] == watermarks[stream]["legacy_rows"]
            and previous_marks[stream]["max_seq"] == watermarks[stream]["max_seq"]
            and previous_marks[stream]["last_hash"] == watermarks[stream]["last_hash"]
            for stream in MIGRATED_STREAMS)
        if same:
            if refreeze:
                raise PageLedgerError(
                    "水位与上次冻结全同，refreeze 无事可做（fail-closed：不叠账）")
            return {
                "db": str(Path(db_path).expanduser()),
                "root": str(root_path),
                "reused": True,
                "archive_root": previous["public"].get("archive_root"),
                "archive_page_count": previous["public"].get("archive_page_count"),
                "watermarks": previous_marks,
                "cutover": previous["page_id"],
                "manifest": None,
                "checkpoint": None,
            }
        if not refreeze:
            raise PageLedgerError(
                "旧库水位已变（冻结后又长了行）——拒冻（fail-closed）：先补页，"
                "或显式 --refreeze 重新冻结（旧 cutover 留史）")

    # 4) 档案（原子、幂等、异字节拒写）；默认落旧库同目录 archive/（仓外，不入 git）。
    #    文件名带内容哈希：同内容＝同名（幂等不覆盖），不同内容＝新文件（refreeze 不撞旧档）。
    rows = _iter_rows(db_path)
    body_digest = hashlib.sha256(
        "".join(ledgerdb.canonical_json(row) + "\n" for row in rows).encode("utf-8")
    ).hexdigest()
    if archive_path is None:
        stamp = (ts or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
        stem = stamp.translate(str.maketrans("", "", ":-"))
        archive_path = (Path(db_path).expanduser().parent / "archive"
                        / f"epoch-{stem}-{body_digest[:12]}.ndjson")
    archive, archive_root = _write_archive(archive_path, rows)
    archive_page_count = len(rows)
    if ts is None:
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # 5) cutover 页：parents＝当前全部头；refs 记着在账 genesis 锚（旧锚当史）。
    from .dag import heads as dag_heads  # noqa: PLC0415
    from .checkpoint import build_checkpoint  # noqa: PLC0415
    from .index import PageIndex  # noqa: PLC0415

    genesis_kind = str((policy.get("page") or policy).get("genesis_kind", "genesis"))
    prior_anchors = sorted(page["page_id"] for page in pages
                           if page.get("kind") == genesis_kind)
    current_heads = sorted(dag_heads(pages))
    if not current_heads:
        raise PageLedgerError("冻结时页账无头（fail-closed）：先修账")
    # 批号带档案内容哈希：同内容同批（二次冻结转 idempotent 复用路径、此时该批已有
    # 清单），refreeze 换内容＝换批——绝不在一批里落第二份清单（清单「恰一份」不破）。
    batch_id = f"batch:cutover:{ts}:{archive_root[3:15]}"
    marks = [watermarks[stream] for stream in MIGRATED_STREAMS]
    public = {
        "archive_root": archive_root,
        "archive_page_count": archive_page_count,
        "frozen_at": ts,
        "watermarks": marks,
    }
    decision = dict(public)
    cutover_kind = _cutover_kind(policy)
    refs = [f"archive:{archive_root}"]
    refs += [f"page:{pid}" for pid in prior_anchors]
    page = emit(
        root=root_path,
        kind=cutover_kind,
        entity_key=archive_root,
        semantic_key={"archive_root": archive_root},
        decision=decision,
        payload=public,
        parents=current_heads,
        refs=refs,
        by=by,
        via=via,
        batch_id=batch_id,
        ts=ts,
        policy=policy,
    )
    # 6) 立即收口（清单）；checkpoint_every_batches＝1 时 close_batch 已顺带建检查点，
    #    这里再显式兜一张（防政策件被改小时，冻结动作自带「可过 verify」的承诺）。
    settlement = close_batch(root=root_path, batch_id=batch_id, replay=[{
        "kind": cutover_kind,
        "entity_key": archive_root,
        "semantic_key": {"archive_root": archive_root},
        "decision": decision,
        "payload": public,
        "by": by,
        "via": via,
        "batch_id": batch_id,
        "ts": ts,
        "refs": refs,
    }], by=by, via=via, ts=ts, policy=policy)
    checkpoint_id = settlement.get("checkpoint")
    if checkpoint_id is None:
        all_pages = list(store.iter_pages())
        checkpoint = build_checkpoint(pages=all_pages, heads=dag_heads(all_pages),
                                      by=by, via=via, ts=ts, policy=policy)
        cp_path = store.write(checkpoint)
        index = PageIndex(store.root / "index.sqlite")
        try:
            index.upsert(checkpoint, str(cp_path))
        finally:
            index.close()
        checkpoint_id = checkpoint["page_id"]

    # 7) 冻结后活动面读数（每流条数，供报告与人读；实体级对表归 reconcile --db）。
    post_freeze = {stream: {"rows": watermarks[stream]["rows"]} for stream in MIGRATED_STREAMS}
    return {
        "db": str(Path(db_path).expanduser()),
        "root": str(root_path),
        "reused": False,
        "archive": str(archive),
        "archive_root": archive_root,
        "archive_page_count": archive_page_count,
        "watermarks": watermarks,
        "post_freeze": post_freeze,
        "cutover": page["page_id"],
        "frozen_at": ts,
        "manifest": settlement.get("manifest"),
        "checkpoint": checkpoint_id,
        "supersedes": prior_anchors,
    }

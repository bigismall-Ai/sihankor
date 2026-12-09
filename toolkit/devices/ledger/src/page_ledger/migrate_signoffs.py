#!/usr/bin/env python3
"""签收账迁移（page_ledger.migrate_signoffs）——旧签收台账 → 签收页（波三 E 席）。

按施工契约 §8（experiments/rigs/spec-page-ledger-v2.md）实现四步（步步 fail-closed）：
  1. 只读旧签收台账 core/law/signoffs.ndjson（原件一字不改；行数随真账走——迁移时冻结快照）；
  2. 把冻结字节写成档案 <root>/archive/signoffs-legacy.ndjson（archive_root＝"ar:"+sha256
     (字节)；已存在同字节＝幂等，异字节拒——旧账冻结的机械锚）；
  3. 逐行映射为签收页（映射表归 page_ledger.signoff_pages；本件只做归因与发射）：
     迁移页 origin="legacy"、ts 统一（缺省裁定日 2026-12-03T00:00:00Z）、
     批键 batch:legacy:signoffs、链式接父；页根空先发 genesis 锚档案（照 v1 migrate 口径）；
  4. 跑页 verifier（verify_signoff_pages）自验，红即整体拒迁（账不落半本）。

归因规则（用户 2026-12-03 只批当时账本 35 行 live 非 moc 直签 human_signed；回炉收窄
为**点名名单制**——批准范围住数据件 core/law/signoff-approval-scope.toml，本件只查表）：
  - human_signed 行：signer=="moc" → by=moc、via="signoff"、legacy_basis=""（本人直签）；
    signer=="ZCode" 或 "moc（用户批准，…）" 别名 → by=moc、via="ZCode"：live 未撤且
    **行指纹在批准名单内** → legacy_basis="user_confirmed_2026-12-03"；
    名单外（含账本后来新增的行）或已被撤 → legacy_basis="legacy_unverified"
    （不在批准范围）；其余 signer 拒迁（fail-closed）。
    名单件缺件／坏形 → PageLedgerError（绝不静默退回按形状判——形状判会把没批过的
    行算成批过的，2026-12-04 实锤：账本第 268 行 human_signed signer=ZCode 被自动记
    user_confirmed）。扩范围须改名单件并走用户裁定。
  - signoff_rejected 行：ZCode/别名 → by=moc、via="ZCode"、legacy_basis=
    "legacy_unverified"（驳回不在批准范围）。
  - 撤单行：ZCode/别名 → by=moc、via="ZCode"、legacy_basis="legacy_unverified"；
    本人撤单 → basis 空。
  - 过程行（blocked/escalated/disposition/drift_attributed）与 auto/evidence 行：
    by="signoff"（机器事件不记人名下），via=ZCode／signoff／signoff-check（drift 行
    是 check 工具自记归因，via 如实记工具通道），无 basis。
  - delegated 行：actor=="d" → by=d、on_behalf_of=moc、via="d"；其余 actor 拒迁。

幂等：全量已导（来源行指纹全在页账）→ 不动零发射；部分已导 → 拒（fail-closed，
绝不叠账）；档案同字节复用。对表按**唯一**行指纹集算（同 packet_hash 的 drift
过程行是合法多行——同包多因各成一页；逐字节重复行只发一次页，不叠账）。
旧 ndjson 冻结不碰；不写 ~/.sih、不碰生产库。

授权链：用户裁定 2026-12-03「35 行历史签收按批准过记」＋活页账 v2 波三签收迁移
→ experiments/rigs/spec-page-ledger-v2.md §8 → 本件
→ runtime/tests/test_page_ledger_migrate_signoffs.py（考题面）。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import tomllib
from pathlib import Path

from .errors import PageLedgerError
from .policy import load_policy
from .signoff_pages import (
    CHECKER_SIGNER, CHECKER_VIA, LEGACY_AGENT_VIA, LEGACY_BASIS_MARKER,
    LEGACY_BASIS_UNVERIFIED, MACHINE_BY, OLD_KIND_MAP, PAGE_KINDS, VIA_SIGNOFF,
    _row_retractions, effective_retractions, event_to_page_draft,
    legacy_line_digest, verify_signoff_pages,
)
from .store import PageStore
from .writer import batch_settlement_state, close_batch, emit

DEFAULT_LEGACY_LEDGER = Path(__file__).resolve().parents[2] / "core" / "law" / "signoffs.ndjson"

MIGRATE_VIA = "page_ledger migrate_signoffs"
LEGACY_BATCH_ID = "batch:legacy:signoffs"
LEGACY_TS = "2026-12-03T00:00:00Z"       # 用户裁定日（旧账行无时间戳，统一锚裁定日）
ARCHIVE_DIRNAME = "archive"
ARCHIVE_FILENAME = "signoffs-legacy.ndjson"


# ── 旧账只读与档案锚 ──────────────────────────────────────────────────────
def read_legacy(ledger_path) -> tuple[bytes, list[dict]]:
    """读旧签收台账：返回（冻结字节，行列表）。缺件/坏行即拒（不静默造空账）。"""
    path = Path(ledger_path)
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise PageLedgerError(f"旧签收台账缺件（fail-closed 拒迁）：{path}（{exc}）") from exc
    rows: list[dict] = []
    for no, line in enumerate(raw.decode("utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise PageLedgerError(f"旧签收台账第 {no} 行不是合法 JSON：{path}（{exc}）") from exc
        if not isinstance(row, dict) or not isinstance(row.get("kind"), str) \
                or row["kind"] not in OLD_KIND_MAP:
            raise PageLedgerError(f"旧签收台账第 {no} 行 kind 越闭集（不映射）")
        rows.append(row)
    return raw, rows


def _write_archive(root: Path, raw: bytes) -> tuple[Path, str]:
    """冻结字节 → <root>/archive/signoffs-legacy.ndjson；同字节幂等，异字节拒。"""
    archive_dir = root / ARCHIVE_DIRNAME
    try:
        archive_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise PageLedgerError(f"档案目录不可建：{archive_dir}（{exc}）") from exc
    path = archive_dir / ARCHIVE_FILENAME
    if path.exists():
        try:
            existing = path.read_bytes()
        except OSError as exc:
            raise PageLedgerError(f"档案不可读（{path}）：{exc}") from exc
        if existing != raw:
            raise PageLedgerError(
                f"档案已存在且字节不同（旧账冻结快照被换，拒绝覆盖，fail-closed）：{path}")
    else:
        fd, tmp_name = tempfile.mkstemp(dir=str(archive_dir), prefix=f".{path.name}.",
                                        suffix=".tmp")
        placed = False
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(raw)
                handle.flush()
                os.fsync(handle.fileno())
            if path.exists():
                # 竞态守恒：落位前他人已放同件且字节不同即拒（同字节＝幂等）。
                if path.read_bytes() != raw:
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
    return path, "ar:" + hashlib.sha256(raw).hexdigest()


# ── 批准范围（点名名单制，判据住数据件） ──────────────────────────────────
DEFAULT_APPROVAL_SCOPE = (Path(__file__).resolve().parents[2]
                          / "core" / "law" / "signoff-approval-scope.toml")
SCOPE_SCHEMA = "signoff-approval-scope-v1"
_EV_RE = re.compile(r"ev:[0-9a-f]{16}")
SCOPE_KEYS = frozenset({"schema", "approved_at", "approved_through_line",
                        "approved_basis", "approved_count", "rows"})


def load_approval_scope(path=None) -> dict:
    """装载批准范围名单（core/law/signoff-approval-scope.toml）；缺件／坏形即拒（fail-closed）。

    返回 {"rows": frozenset[str], "count": int, ...}。校验面（任一不合即 PageLedgerError）：
      - 文件缺件／不可读／不是合法 TOML；
      - 键闭集不符（多键少键都拒）、schema 不是 signoff-approval-scope-v1；
      - rows 非 list、任一项不是 ev:<16hex>、项重复；
      - approved_count 与 rows 实际条数不符、approved_through_line 非正整数；
      - approved_basis 为空。
    （不设 `ruling = "…"` 键：法源里该键的值必须指到真裁定 slug，本件只记
    approved_basis 标记与裁定日，判定依据的来龙去脉住注释。）
    缺件时**绝不**退化成按形状判——形状判会把没批过的行算成批过的（2026-12-04 实锤）。
    """
    scope_path = Path(path) if path is not None else DEFAULT_APPROVAL_SCOPE
    try:
        raw = scope_path.read_bytes()
    except OSError as exc:
        raise PageLedgerError(
            f"签收批准范围名单缺件（fail-closed 拒迁，不按形状推断）：{scope_path}（{exc}）"
        ) from exc
    try:
        doc = tomllib.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise PageLedgerError(
            f"签收批准范围名单不是合法 TOML（fail-closed）：{scope_path}（{exc}）") from exc
    if not isinstance(doc, dict):
        raise PageLedgerError(f"签收批准范围名单顶层不是表：{scope_path}")
    extra = set(doc) - SCOPE_KEYS
    missing = SCOPE_KEYS - set(doc)
    if extra or missing:
        raise PageLedgerError(
            f"签收批准范围名单键闭集不符（多 {sorted(extra)}／少 {sorted(missing)}）："
            f"{scope_path}")
    if doc["schema"] != SCOPE_SCHEMA:
        raise PageLedgerError(
            f"签收批准范围名单 schema 越闭集（应 {SCOPE_SCHEMA!r}）：{doc['schema']!r}")
    rows = doc["rows"]
    if not isinstance(rows, list):
        raise PageLedgerError(f"签收批准范围名单 rows 须为数组：{scope_path}")
    for item in rows:
        if not isinstance(item, str) or _EV_RE.fullmatch(item) is None:
            raise PageLedgerError(
                f"签收批准范围名单 rows 项不合形（须 ev:<16hex>）：{item!r}")
    if len(set(rows)) != len(rows):
        raise PageLedgerError(f"签收批准范围名单 rows 有重复指纹：{scope_path}")
    count = doc["approved_count"]
    if not isinstance(count, int) or isinstance(count, bool) or count != len(rows):
        raise PageLedgerError(
            f"签收批准范围名单 approved_count={count!r} 与 rows 条数 {len(rows)} 不符")
    through = doc["approved_through_line"]
    if not isinstance(through, int) or isinstance(through, bool) or through < 1:
        raise PageLedgerError(
            f"签收批准范围名单 approved_through_line 须为正整数：{through!r}")
    if not isinstance(doc["approved_basis"], str) or not doc["approved_basis"].strip():
        raise PageLedgerError(f"签收批准范围名单 approved_basis 须为非空字符串：{scope_path}")
    return {"path": str(scope_path), "schema": doc["schema"],
            "approved_at": doc["approved_at"], "approved_through_line": through,
            "approved_basis": doc["approved_basis"], "count": len(rows),
            "rows": frozenset(rows)}


# ── 归因 ──────────────────────────────────────────────────────────────────
_ALIAS_PREFIX = "moc（用户批准"


def _is_agent_recorded(signer) -> bool:
    """signer 是否机器代录形状（ZCode／moc（用户批准… 别名）。"""
    return isinstance(signer, str) and (signer == LEGACY_AGENT_VIA
                                        or signer.startswith(_ALIAS_PREFIX))


def _attribute(row: dict, line_no: int = 0, *, retracted: bool = False,
               live: bool = False, approval_scope: dict | None = None,
               source: str | None = None) -> dict:
    """旧行 → 页归因（by/via/on_behalf_of/legacy_basis）；越规则即拒（fail-closed）。

    批准范围＝**点名名单制**（判据住 core/law/signoff-approval-scope.toml）：
      - signoff_human：live 未撤、**行指纹在名单内**的 ZCode/别名直签 → user_confirmed；
        名单外（含账本后来新增的行）→ legacy_unverified；驳回、被撤 → legacy_unverified
        （不在批准范围）；本人直签 → 空。实时（live=True）的 ZCode/别名 human 形状 →
        fail-closed 拒写（只有 legacy 迁移可带 basis）。
        名单未给（approval_scope=None）而迁移行又是机器代录人签 → 拒（绝不按形状判）。
      - signoff_retract：ZCode/别名撤单 → legacy_unverified；本人撤单 → 空；
        实时 ZCode 撤单 → 拒（human_by_required，页模型也容不下 by=ZCode）。
      - 机器事件（process/auto/evidence）→ by="signoff"（不记到人名下），无 basis；
        过程行 signer：ZCode/别名 → via=ZCode、本人 → via=signoff、
        "signoff-check"（check 工具自记的 drift_attributed 归因行）→ via=signoff-check
        （工具通道如实记，不冒名 ZCode 也不记到人名下）；其余 signer 拒。
      - delegated：actor=d → by=d on_behalf_of=moc；其余拒。
    """
    kind = row["kind"]
    mapped = OLD_KIND_MAP[kind]
    out: dict = {"by": None, "via": None, "on_behalf_of": None, "legacy_basis": ""}
    if mapped["kind"] == "signoff_human":
        signer = row.get("signer")
        if live and _is_agent_recorded(signer):
            raise PageLedgerError(
                f"签收页双写：实时 human 事件 signer={signer!r} 是机器代录形状——"
                f"fail-closed 拒写（机器不落人签；只有 legacy 迁移可带回填依据）")
        if signer == "moc":
            out["by"], out["via"] = "moc", VIA_SIGNOFF
        elif _is_agent_recorded(signer):
            out["by"], out["via"] = "moc", LEGACY_AGENT_VIA
            if row["kind"] == "signoff_rejected" or retracted:
                out["legacy_basis"] = LEGACY_BASIS_UNVERIFIED      # 驳回／被撤不在批准范围
            else:
                # 批准范围只认名单点名：行指纹在名单内 → user_confirmed；
                # 名单外一律 legacy_unverified（不按形状自动获得用户批准）。
                if approval_scope is None:
                    raise PageLedgerError(
                        f"第 {line_no} 行机器代录人签须对批准名单判（approval_scope 未给）"
                        f"——fail-closed 拒迁，不按形状推断")
                digest = source if source is not None else legacy_line_digest(row)
                out["legacy_basis"] = (LEGACY_BASIS_MARKER
                                       if digest in approval_scope["rows"]
                                       else LEGACY_BASIS_UNVERIFIED)
        else:
            raise PageLedgerError(
                f"第 {line_no} 行 human 事件 signer 不在归因规则内（moc／ZCode／"
                f"{_ALIAS_PREFIX}… 别名）：{signer!r}——新别名须先裁定再迁")
    elif mapped["kind"] == "signoff_delegated":
        actor = row.get("actor")
        if actor == "d":
            out["by"], out["via"], out["on_behalf_of"] = "d", "d", "moc"
        else:
            raise PageLedgerError(
                f"第 {line_no} 行 delegated 行 actor {actor!r} 不在 by_names/agent_names"
                f"（现行只认 d）——扩名单须先改政策件再迁")
    elif mapped["kind"] in ("signoff_auto", "signoff_evidence"):
        out["by"], out["via"] = MACHINE_BY, VIA_SIGNOFF
    elif mapped["kind"] == "signoff_process":
        signer = row.get("signer")
        out["by"] = MACHINE_BY                                # 机器事件不记人名下
        if _is_agent_recorded(signer):
            out["via"] = LEGACY_AGENT_VIA
        elif signer == "moc":
            out["via"] = VIA_SIGNOFF
        elif signer == CHECKER_SIGNER:
            out["via"] = CHECKER_VIA     # drift_attributed 行：check 工具自记归因
        else:
            raise PageLedgerError(
                f"第 {line_no} 行 process 事件 signer 不在归因规则内：{signer!r}")
    else:  # signoff_retract（human_by_required，by 只认人）
        signer = row.get("signer")
        if live and _is_agent_recorded(signer):
            raise PageLedgerError(
                f"签收页双写：实时撤单 signer={signer!r} 是机器代录形状——"
                f"fail-closed 拒写（撤单须本人：by 只认 human_names）")
        if _is_agent_recorded(signer):
            out["by"], out["via"] = "moc", LEGACY_AGENT_VIA
            out["legacy_basis"] = LEGACY_BASIS_UNVERIFIED
        elif signer == "moc":
            out["by"], out["via"] = "moc", VIA_SIGNOFF
        else:
            raise PageLedgerError(
                f"第 {line_no} 行 retract 事件 signer 不在归因规则内：{signer!r}")
    return out


# ── 页账对表小件 ──────────────────────────────────────────────────────────
def emit_signoff_page(*, root, draft: dict, policy: dict, parents=None,
                      origin: str = "live", ops: dict | None = None) -> dict:
    """发射一张签收页（build_page＋store＋index 单页写路径；writer.emit 的同锁同定头）。

    为什么不走 writer.emit：emit 不收 attests（撤单页 attests/refs 须指向被撤页——
    spec §8「撤单页 attests/refs 指向 target」），而 writer 归 A1 席本批不动。本助手
    复用 writer 的包内件（_emit_lock／_open_write_index／_auto_parents／
    _check_explicit_parents——同锁、同写前索引自愈、同定头快路径、同缺父拒写），
    只补 attests／origin 两跳；敏感面恒空（签收页无抽屉依赖）。迁移传
    origin="legacy"，实时双写缺省 "live"。
    ops（R115.4a）：原文位——签收事件原文（reason/basis/changes/policy/fid/mandate/
    target 等）进本机工作台 ops（与 lease note／taskbook note+steps 同法），只写页
    形态下旧台账封存后原文以此为准；None＝不动 ops（迁移径不带）。
    """
    from .writer import (
        _auto_parents, _check_explicit_parents, _count_page_files,
        _emit_lock, _open_write_index, ensure_root_write_authorized,
    )
    from .page import build_page
    # 生产页根授权关（R115.3 下沉）：签收单页直写径与 writer.emit 同闸、写页之前判。
    ensure_root_write_authorized(policy, root)
    with _emit_lock(root):
        store = PageStore(root, policy=policy)
        # W5 直写径与 writer.emit 同锁、同写前自愈：索引缺席/有缺口先重建，
        # 失败时尚未落页；新建索引登记 W4 缓存，不能留悬空连接。
        file_count = _count_page_files(store)
        index, pooled = _open_write_index(store, file_count=file_count)
        try:
            if parents is None:
                parents = _auto_parents(store, policy, draft["kind"],
                                        index=index, file_count=file_count)
            else:
                _check_explicit_parents(store, parents)
            page = build_page(
                kind=draft["kind"],
                entity_key=draft["entity_key"],
                semantic_key=draft["semantic_key"],
                decision=draft["decision"],
                public=draft["payload"],
                commitment=None,
                content_ref=None,
                refs=draft["refs"],
                parents=parents,
                attests=draft.get("attests"),
                by=draft["by"],
                via=draft["via"],
                on_behalf_of=draft.get("on_behalf_of"),
                origin=origin,
                batch_id=draft["batch_id"],
                ts=draft["ts"],
                policy=policy,
            )
            path = store.write(page)
            index.upsert(page, str(path), ops)
            return page
        finally:
            if not pooled:
                index.close()


def _existing_sources(root, policy: dict) -> set[str]:
    """页账内已有签收页的来源行指纹集（幂等对表用）。"""
    store = PageStore(root, policy=policy)
    out: set[str] = set()
    for page in store.iter_pages():
        if page.get("kind") not in PAGE_KINDS:
            continue
        public = page.get("public")
        if isinstance(public, dict) and isinstance(public.get("source"), str):
            out.add(public["source"])
    return out


def _page_root_empty(root, policy: dict) -> bool:
    pages_dir = PageStore(root, policy=policy).pages_dir
    if not pages_dir.exists():
        return True
    if not pages_dir.is_dir():
        raise PageLedgerError(f"页根不是目录：{pages_dir}")
    return not any(pages_dir.iterdir())


# ── 迁移主面 ──────────────────────────────────────────────────────────────
def _check_scope_against_ledger(digests: list[str], approval_scope: dict) -> None:
    """名单 ↔ 账本自洽（fail-closed）：名单每条指纹必须在账本前 approved_through_line 行内。

    防两件事：①名单里混进快照之后的行（等于把新行算成批过的）；②名单里的行账本根本没有
    （名单被手改／账本被换）。任一不合即 PageLedgerError，账不落半本。
    """
    through = approval_scope["approved_through_line"]
    earliest: dict[str, int] = {}
    for line_no, digest in enumerate(digests, start=1):
        earliest.setdefault(digest, line_no)
    beyond = [d for d in approval_scope["rows"]
              if d in earliest and earliest[d] > through]
    if beyond:
        raise PageLedgerError(
            f"批准名单含快照之后的行（approved_through_line={through}）："
            + "、".join(f"{d}@第{earliest[d]}行" for d in sorted(beyond)[:5])
            + "——扩范围须改名单件并走用户裁定")
    missing = [d for d in approval_scope["rows"] if d not in earliest]
    if missing:
        raise PageLedgerError(
            "批准名单里的行在账本里找不到（名单与账本不自洽，fail-closed）："
            + "、".join(sorted(missing)[:5]))


def close_legacy_batch(*, root, policy, batch_id: str = LEGACY_BATCH_ID,
                       by: str = "moc", via: str = MIGRATE_VIA, replay=None) -> dict:
    """整本迁移批一次性收口（W5 批）：open 才 close_batch，其余态跳过。

    迁移把整本旧账迁成 **一个**批（batch:legacy:signoffs）——一批＝整本，故收口点在
    「全部页发完」之后一次。批结算态与 adapter 同口径（writer.batch_settlement_state）：
      - empty＝账里没有本批页（不该发生在迁完面，守一眼不建空清单）；
      - settled／grown＝已收口（含幂等重跑）——不二次收口（再收＝第二份清单，红上加红）；
      - open＝已发页未收口——调 writer.close_batch 建清单（replay 缺省空：页已由
        emit_signoff_page 逐张落账，收口只做清单＋对表，不重发；草稿形里的 attests
        也不在该助手 replay 的键闭集内，传空最安全）。
    收口失败（清单预验红）即抛——迁移 fail-closed 口径不变（已落页是内容寻址合法页，
    排错后重跑幂等，下一跑仍 open 会再收口）。
    """
    state = batch_settlement_state(root=root, batch_id=batch_id, policy=policy)
    if state in ("empty", "settled", "grown"):
        return {"batch_id": batch_id, "state": state, "manifest": None}
    result = close_batch(root=root, batch_id=batch_id, replay=replay,
                         by=by, via=via, policy=policy)
    return {"batch_id": batch_id, "state": state, "manifest": result.get("manifest"),
            "pages_in_batch": result.get("pages_in_batch")}


def migrate(*, ledger_path, root, policy=None, ts=LEGACY_TS,
            batch_id=LEGACY_BATCH_ID, verify=True, packet_dirs=(),
            mandate_ledger=None, by="moc", approval_scope_path=None) -> dict:
    """旧签收台账 → 档案锚 → genesis（空根时）→ 签收页；返回迁移读数。

    步序（旧账原件一字不改）：
      1. 只读旧行＋冻结字节；红（缺件/坏行/越闭集）即拒；
      2. 冻结字节写档案（同字节幂等，异字节拒）；
      3. 幂等对表：全量已导 → 零发射原样返回；部分已导 → 拒（fail-closed 绝不叠账）；
      4. 页根空 → 先发 genesis 锚档案（refs=[archive:…]）；随后按行序逐行发射签收页
         （撤单行的 target 取更早行的页 ID——行序乱即拒）；
      5. verify=True（缺省）：迁完跑 verify_signoff_pages（撤单生效集／一包一决／
         来源行解析），红即 PageLedgerError——已落页是内容寻址合法页，排错后重跑幂等。
      6. 整本迁移＝一个批（batch:legacy:signoffs），全部页发完后一次性收口
         （close_legacy_batch：open 才 close_batch，settled／grown 跳过）——批不落清单
         ＝开批不收口，48 小时后 verify 判 pending 过期红（W5 批）。

    批准范围：approval_scope_path 缺省读 core/law/signoff-approval-scope.toml（点名名单制）；
    缺件／坏形即 PageLedgerError（fail-closed，绝不退回按行形状判 user_confirmed）。
    """
    policy = policy if policy is not None else load_policy()
    root = Path(root)
    raw, rows = read_legacy(ledger_path)
    approval_scope = load_approval_scope(approval_scope_path)
    archive_path, archive_root = _write_archive(root, raw)
    archive_ref = f"archive:{archive_root}"
    digests = [legacy_line_digest(row) for row in rows]
    _check_scope_against_ledger(digests, approval_scope)

    existing = _existing_sources(root, policy)
    unique_digests = set(digests)   # 对表按唯一行指纹（同 packet_hash 的 drift 多行合法）
    overlap = existing & unique_digests
    if overlap and len(overlap) != len(unique_digests):
        raise PageLedgerError(
            f"页账已有 {len(overlap)}/{len(unique_digests)} 行签收页（部分导入，fail-closed 拒叠账）："
            f"{root}")
    if len(overlap) == len(unique_digests):
        reds: list[str] = []
        stats: dict = {}
        if verify:
            reds, stats = verify_signoff_pages(
                PageStore(root, policy=policy).iter_pages(), policy=policy,
                ledger_path=ledger_path,
                archive_path=root / ARCHIVE_DIRNAME / ARCHIVE_FILENAME,
                packet_dirs=packet_dirs, mandate_ledger=mandate_ledger,
                approval_scope=approval_scope)
            if reds:
                raise PageLedgerError(
                    "签收页账自验红（全量已导面不绿，fail-closed）："
                    + "；".join(reds[:5]))
        # 幂等重跑面：已发页但上次崩在收口前 ⇒ 本跑补收口（open 才收）；已收口则跳过。
        settlement = close_legacy_batch(root=root, policy=policy, batch_id=batch_id,
                                        by=by, via=MIGRATE_VIA)
        return {"ledger": str(Path(ledger_path)), "rows": len(rows), "imported": 0,
                "duplicate_rows": len(rows) - len(unique_digests),
                "archive": str(root / ARCHIVE_DIRNAME / ARCHIVE_FILENAME),
                "archive_root": archive_root, "genesis": None, "pages": [],
                "attribution": {}, "retracts_effective": stats.get("retracts", 0),
                "verify_reds": reds, "settlement": settlement}

    genesis_page = None
    if _page_root_empty(root, policy):
        page_cfg = policy.get("page") if isinstance(policy.get("page"), dict) else policy
        ledger_version = str(page_cfg.get("version", "page-v1")) \
            if isinstance(page_cfg, dict) else "page-v1"
        genesis_page = emit(
            root=root,
            kind="genesis",
            entity_key=archive_root,
            semantic_key={"archive_root": archive_root},
            decision={"archive_root": archive_root, "archive_page_count": len(rows)},
            payload={"archive_root": archive_root, "archive_page_count": len(rows),
                     "ledger_version": ledger_version, "created_at": ts},
            parents=[],
            refs=[archive_ref],
            by=by,
            via=MIGRATE_VIA,
            batch_id="batch:control",
            ts=ts,
            policy=policy,
        )

    emitted: list[dict] = []
    source_to_page: dict[str, dict] = {}
    attribution: dict[str, int] = {}
    duplicate_rows = 0
    retracted_rows, _rsrc, _rfail = _row_retractions(rows)   # 被撤行号集（批准范围判定入参）
    for line_no, (row, digest) in enumerate(zip(rows, digests), start=1):
        if digest in source_to_page:
            # 逐字节重复行：同页只发一次（该行指纹已被已发页盖住——不叠账不重发）。
            duplicate_rows += 1
            continue
        attr = _attribute(row, line_no, retracted=(line_no - 1) in retracted_rows,
                          approval_scope=approval_scope, source=digest)
        target_page_id = None
        if row["kind"] == "signoff_retracted":
            target = row.get("target")
            tdigest = target.get("digest") if isinstance(target, dict) else None
            target_page = source_to_page.get(tdigest) if isinstance(tdigest, str) else None
            if target_page is None:
                raise PageLedgerError(
                    f"第 {line_no} 行撤单引用的行指纹 {tdigest!r} 不在更早各行"
                    f"（迁移须按行序整本迁，fail-closed）")
            target_page_id = target_page["page_id"]
        draft = event_to_page_draft(
            row=row, source=digest, by=attr["by"], via=attr["via"], ts=ts,
            batch_id=batch_id, on_behalf_of=attr["on_behalf_of"],
            legacy_basis=attr["legacy_basis"], target_page_id=target_page_id,
            archive_ref=archive_ref)
        page = emit_signoff_page(root=root, draft=draft, policy=policy, origin="legacy")
        source_to_page[digest] = page
        emitted.append(page)
        attribution[draft["kind"]] = attribution.get(draft["kind"], 0) + 1

    # W5 批：整本迁移＝一个批（batch:legacy:signoffs），全部页发完后一次性收口——
    # 批不落地清单＝开批不收口，48 小时后 verify 判 pending 过期红。open 才收；
    # settled／grown（幂等重跑面）跳过，不二次收口（见 close_legacy_batch）。
    # 收口在自验之后：自验红即抛，账上不留清单（fail-closed 不落半本）。
    reds = []
    stats = {}
    if verify:
        pages_all = list(PageStore(root, policy=policy).iter_pages())
        reds, stats = verify_signoff_pages(
            pages_all, policy=policy, ledger_path=ledger_path,
            archive_path=root / ARCHIVE_DIRNAME / ARCHIVE_FILENAME,
            packet_dirs=packet_dirs, mandate_ledger=mandate_ledger,
            approval_scope=approval_scope)
        if reds:
            raise PageLedgerError(
                "签收迁移自验红（账不落半本；已落页为内容寻址合法页，排错后重跑幂等）："
                + "；".join(reds[:5]))
    settlement = close_legacy_batch(root=root, policy=policy, batch_id=batch_id,
                                    by=by, via=MIGRATE_VIA)

    retracted, _src, _fail = effective_retractions(emitted, policy)
    return {
        "ledger": str(Path(ledger_path)),
        "rows": len(rows),
        "imported": len(emitted),
        "archive": str(root / ARCHIVE_DIRNAME / ARCHIVE_FILENAME),
        "archive_root": archive_root,
        "genesis": genesis_page["page_id"] if genesis_page is not None else None,
        "pages": [page["page_id"] for page in emitted],
        "attribution": attribution,
        "duplicate_rows": duplicate_rows,
        "retracts_effective": len(retracted),
        "verify_reds": reds,
        "stats": stats,
        "settlement": settlement,
    }

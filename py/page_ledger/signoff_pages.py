#!/usr/bin/env python3
"""签收页（page_ledger.signoff_pages）——签收账 v2 页面：映射表、撤单生效集、一包一决、页 verifier。

按施工契约 §8（experiments/rigs/spec-page-ledger-v2.md 签收迁移，E 席）实现四面：

  一、旧账行 → 签收页的映射表（event_to_page_draft）：旧签收台账十种事件一比一映射
     六 kind 页（human_signed/signoff_rejected→signoff_human、auto_signed→signoff_auto、
     evidence_signed→signoff_evidence、delegated_signed→signoff_delegated、
     signoff_blocked_neighbor/neighbor_escalated/neighbor_disposition/
     drift_attributed→signoff_process、signoff_retracted→signoff_retract；
     drift_attributed 是过程事件（K1 身份漂移归因，不进裁决计数），process="drift"）；
     reason/changes/basis/evidence 原文一概不进页，
     页只带 reason 指纹（reason_ref="rf:<16hex>"）与来源行指针（source="ev:<16hex>"，
     旧账行指纹）——原文留旧签收台账与证据包（脱敏口径，用户 2026-12-03「只脱敏，不锁」）。
  二、撤单生效集（effective_retractions）：signoff_retract 页 attests/public.target 指向
     被撤页；生效四要件全过才撤得动——target 是更早（祖先）实存非撤单页、packet_hash
     对得上、未被更早撤单撤过、页模型合法；四负例（指空／撤撤单／重复撤／对不上）一律
     不生效并由 verify 报红（移植旧面 _resolve_retractions 语义）。
  三、一包一决（one_packet_reds／effective_decisions）：裁决四 kind（human/auto/evidence/
     delegated）跨 kind 按 packet_hash 判——生效集（未被撤）内同包第二张裁决页即红；
     被撤页退出生效集，撤后重签合法（旧面红线三同口）。过程页（signoff_process）不进
     判重面；auto 页 packet_hash 是事件体哈希（不在包仓），豁免包仓解析。
  四、页 verifier（verify_signoff_pages）：逐页 validate_page＋kind/slot/decision 值闭集＋
     撤单生效集＋一包一决＋来源行解析（页 reason_ref 必须等于旧账来源行的 reason 指纹，
     来源行指纹必须能在冻结台账/档案字节里找到——改 live 行的 signer/reason，行指纹变，
     页 source 对不上必红）＋包仓/授权状解析（packet_hash 指到包仓、mandate_id 指到
     授权状账本，指空即红）。

边界：本件零依赖旧面（不 import signoff.py——signoff.py 会反向依赖本件做双写；
行指纹/指纹公式在本件本地实现，一致性由考题面逐行对表钉死）；不写盘、不碰
~/.sih、不碰生产库；页根与台账路径由调用方给。

授权链：用户裁定 2026-12-03「只脱敏，不锁」＋活页账 v2 波三签收迁移
→ experiments/rigs/spec-page-ledger-v2.md §8 → 本件
→ runtime/tests/test_page_ledger_signoff_pages.py（考题面）。
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from .dag import ancestors
from .errors import PageLedgerError
from .page import validate_page

__all__ = [
    "PAGE_KINDS", "DECISION_KINDS", "PROCESS_KIND", "RETRACT_KIND",
    "SLOT_BY_KIND", "OLD_KIND_MAP", "LEGACY_BASIS_MARKER",
    "LEGACY_BASIS_UNVERIFIED", "MACHINE_BY", "VIA_SIGNOFF",
    "CHECKER_SIGNER", "CHECKER_VIA",
    "reason_fingerprint", "legacy_line_digest", "event_to_page_draft",
    "event_to_ops",
    "effective_retractions", "effective_decisions", "one_packet_reds",
    "verify_rows", "verify_signoff_pages",
]

# ── 常量与闭集 ────────────────────────────────────────────────────────────
PAGE_KINDS: tuple[str, ...] = (
    "signoff_human", "signoff_auto", "signoff_evidence",
    "signoff_delegated", "signoff_process", "signoff_retract",
)
DECISION_KINDS: tuple[str, ...] = (
    "signoff_human", "signoff_auto", "signoff_evidence", "signoff_delegated",
)
PROCESS_KIND = "signoff_process"
RETRACT_KIND = "signoff_retract"
SLOT_BY_KIND: dict[str, str] = {
    "signoff_human": "decision", "signoff_auto": "decision",
    "signoff_evidence": "decision", "signoff_delegated": "decision",
    "signoff_process": "process", "signoff_retract": "retract",
}
# 旧账事件种类 → 页 kind 与页上取件（decision/process 值、tier/mandate 有无）。
OLD_KIND_MAP: dict[str, dict] = {
    "human_signed": {"kind": "signoff_human", "decision": "sign"},
    "signoff_rejected": {"kind": "signoff_human", "decision": "reject"},
    "auto_signed": {"kind": "signoff_auto", "verdict": "sign"},
    "evidence_signed": {"kind": "signoff_evidence", "verdict": "sign"},
    "delegated_signed": {"kind": "signoff_delegated", "verdict": "sign"},
    "signoff_blocked_neighbor": {"kind": "signoff_process", "process": "blocked_neighbor"},
    "neighbor_escalated": {"kind": "signoff_process", "process": "escalated"},
    "neighbor_disposition": {"kind": "signoff_process", "process": "disposition"},
    "drift_attributed": {"kind": "signoff_process", "process": "drift"},
    "signoff_retracted": {"kind": "signoff_retract"},
}
HUMAN_DECISIONS: tuple[str, ...] = ("sign", "reject")
PROCESSES: tuple[str, ...] = ("blocked_neighbor", "escalated", "disposition", "drift")
# 撤单 by 只认人（human_by_required）；代理席只经 via 或 signoff_delegated 的 by=d。
VIA_SIGNOFF = "signoff"          # 本人在场直签（旧账 moc 直签行／实时人签）的 via
MACHINE_BY = "signoff"           # 机器事件（process/auto/evidence）的 by（不记人名下）
CHECKER_SIGNER = "signoff-check"  # drift_attributed 行的 signer（check 工具自记归因）
CHECKER_VIA = "signoff-check"    # drift 页的 via（check 工具通道，如实记不冒名）
LEGACY_BASIS_MARKER = "user_confirmed_2026-12-03"   # 用户批准过（恰 35 行 live 非 moc 直签）
LEGACY_BASIS_UNVERIFIED = "legacy_unverified"       # 批准范围外的历史行（驳回/被撤/撤单）
LEGACY_AGENT_VIA = "ZCode"       # ZCode/别名代录行的 via（按裁定回填 by=moc、via=ZCode）

_PH_RE = re.compile(r"(?:ph|mp):[0-9a-f]{16}")   # 模型书包 ph:／授权状包 mp:（human 行可引授权状包）
_RF_RE = re.compile(r"rf:[0-9a-f]{16}")
_EV_RE = re.compile(r"ev:[0-9a-f]{16}")
_PG_RE = re.compile(r"pg:[0-9a-f]{64}")
_M_RE = re.compile(r"m:[0-9a-f]{16}")


def _sha16(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def reason_fingerprint(text: str) -> str:
    """reason 指纹＝"rf:" + sha256(reason 原文 UTF-8) 前 16 hex（原文不进页，只进指纹）。"""
    if not isinstance(text, str):
        raise PageLedgerError(f"reason 须为字符串，实得 {type(text).__name__}")
    return "rf:" + _sha16(text)


def legacy_line_digest(row: dict) -> str:
    """旧账行指纹＝"ev:" + sha256(行规范 JSON) 前 16 hex。

    规范形与旧面完全一致：json.dumps(ensure_ascii=False, sort_keys=True)（默认分隔符）。
    与 py/signoff.py 的 event_digest 同公式；本件不 import 旧面（防循环依赖），
    一致性由考题面逐行对表钉死（行数随真账走）。
    """
    if not isinstance(row, dict):
        raise PageLedgerError(f"旧账行须为对象，实得 {type(row).__name__}")
    return "ev:" + _sha16(json.dumps(row, ensure_ascii=False, sort_keys=True))


def _public(page: dict) -> dict:
    value = page.get("public")
    return value if isinstance(value, dict) else {}


def _iter_pages(pages) -> list[dict]:
    if isinstance(pages, (dict, str, bytes)) or not hasattr(pages, "__iter__"):
        raise PageLedgerError("pages 必须是页序列")
    items = list(pages)
    for page in items:
        if not isinstance(page, dict):
            raise PageLedgerError(f"页必须是对象，实得 {type(page).__name__}")
    return items


# ── 一、旧账行 → 页草稿（emit 建页入参；migrate 与双写共用同一张映射表） ─────
def event_to_ops(row: dict) -> dict:
    """旧账行（实时事件）→ 本机工作台 ops 原文位（R115.4a）。

    去掉 kind（已映射为页 kind）与 packet_hash（已在页 public）两键，其余整行
    原样进 ops——reason/basis/changes/policy/fid/mandate/target/signer/prev 等
    原文逐键可对；只写页形态下旧台账封存后原文以此为准。值须 JSON 化（ops 表约束）。
    """
    if not isinstance(row, dict):
        raise PageLedgerError(f"签收原文 ops 行须为对象，实得 {type(row).__name__}")
    return {k: v for k, v in row.items() if k not in ("kind", "packet_hash")}


def event_to_page_draft(*, row: dict, source: str, by: str, via: str, ts: str,
                        batch_id: str, on_behalf_of: str | None = None,
                        legacy_basis: str = "", target_page_id: str | None = None,
                        archive_ref: str | None = None) -> dict:
    """旧签收台账一行 → 一张签收页的 emit 建页入参（kind/entity_key/semantic_key/decision/
    payload/refs/by/via/batch_id 等）；行 kind 越旧面闭集即拒。

    - source＝该行的旧账行指纹（ev:<16hex>），页必带——原文顺着指纹回冻结台账查；
    - by/via/on_behalf_of/legacy_basis 由调用方按归因规则给（迁移＝迁移归因，可带
      user_confirmed／legacy_unverified；双写＝实时归因，一律空 basis 且机器代签拒）；
      legacy_basis 只属 signoff_human（user_confirmed 恰限批准过的 35 行 live 人签；
      legacy_unverified 给范围外历史行）与 signoff_retract（legacy_unverified）两 kind；
    - 机器事件（process/auto/evidence）的 by 恒为 "signoff"（不记到人名下）；
    - retract 行须给 target_page_id（被撤页的 page_id）——进 public.target/decision 并落
      attests 与 refs（page: 前缀）；其余行不得给；
    - archive_ref 给了则进 refs（迁移页锚冻结档案；实时双写页不给）。
    """
    old_kind = row.get("kind")
    if not isinstance(old_kind, str) or old_kind not in OLD_KIND_MAP:
        raise PageLedgerError(f"旧账行 kind 越闭集（不映射）：{old_kind!r}")
    mapped = OLD_KIND_MAP[old_kind]
    kind = mapped["kind"]
    packet_hash = row.get("packet_hash")
    if not isinstance(packet_hash, str) or _PH_RE.fullmatch(packet_hash) is None:
        raise PageLedgerError(f"{old_kind} 行 packet_hash 不合形（ph:<16hex>）：{packet_hash!r}")
    if _EV_RE.fullmatch(source) is None:
        raise PageLedgerError(f"source 须为旧账行指纹（ev:<16hex>）：{source!r}")
    reason = row.get("reason")
    if not isinstance(reason, str):
        reason = ""
    slot = SLOT_BY_KIND[kind]
    semantic_key = {"packet_hash": packet_hash, "slot": slot}
    refs: list[str] = []
    attests: str | None = None
    if kind == "signoff_human":
        decision = mapped["decision"]
        public = {"packet_hash": packet_hash, "slot": slot, "decision": decision,
                  "reason_ref": reason_fingerprint(reason), "legacy_basis": legacy_basis,
                  "source": source}
        decision_key = {"decision": decision, "reason_ref": public["reason_ref"],
                        "legacy_basis": legacy_basis}
    elif kind in ("signoff_auto", "signoff_evidence"):
        tier = row.get("tier")
        if not isinstance(tier, str) or not tier:
            raise PageLedgerError(f"{old_kind} 行缺 tier（页 public 必带）：{tier!r}")
        public = {"packet_hash": packet_hash, "slot": slot, "verdict": mapped["verdict"],
                  "tier": tier, "source": source}
        decision_key = {"verdict": mapped["verdict"]}
    elif kind == "signoff_delegated":
        tier = row.get("tier")
        if not isinstance(tier, str) or not tier:
            raise PageLedgerError(f"{old_kind} 行缺 tier（页 public 必带）：{tier!r}")
        mandate = row.get("mandate")
        mandate_id = mandate.get("id") if isinstance(mandate, dict) else None
        if not isinstance(mandate_id, str) or _M_RE.fullmatch(mandate_id) is None:
            raise PageLedgerError(
                f"{old_kind} 行 mandate.id 不合形（m:<16hex>）：{mandate_id!r}")
        public = {"packet_hash": packet_hash, "slot": slot, "verdict": mapped["verdict"],
                  "tier": tier, "mandate_id": mandate_id,
                  "reason_ref": reason_fingerprint(reason), "source": source}
        decision_key = {"verdict": mapped["verdict"], "mandate_id": mandate_id,
                        "reason_ref": public["reason_ref"]}
    elif kind == "signoff_process":
        public = {"packet_hash": packet_hash, "slot": slot,
                  "process": mapped["process"],
                  "reason_ref": reason_fingerprint(reason), "source": source}
        decision_key = {"process": mapped["process"], "reason_ref": public["reason_ref"]}
    else:  # signoff_retract
        if target_page_id is None:
            raise PageLedgerError("signoff_retracted 行须给 target_page_id（被撤页 ID）")
        if _PG_RE.fullmatch(target_page_id) is None:
            raise PageLedgerError(f"被撤页 ID 不合形（pg:<64hex>）：{target_page_id!r}")
        public = {"packet_hash": packet_hash, "slot": slot, "target": target_page_id,
                  "reason_ref": reason_fingerprint(reason),
                  "legacy_basis": legacy_basis, "source": source}
        decision_key = {"target": target_page_id, "reason_ref": public["reason_ref"],
                        "legacy_basis": legacy_basis}
        attests = target_page_id
    if archive_ref is not None:
        refs.append(archive_ref)
    if attests is not None:
        refs.append(f"page:{attests}")
    draft: dict = {
        "kind": kind,
        "entity_key": packet_hash,
        "semantic_key": semantic_key,
        "decision": decision_key,
        "payload": dict(public),
        "by": by,
        "via": via,
        "batch_id": batch_id,
        "ts": ts,
    }
    if on_behalf_of is not None:
        draft["on_behalf_of"] = on_behalf_of
    if attests is not None:
        draft["attests"] = attests
    draft["refs"] = tuple(refs)
    return draft


# ── 二、撤单生效集（移植旧面 _resolve_retractions 语义到页面） ──────────────
def effective_retractions(pages, policy: dict | None = None) -> tuple[set[str], dict[str, str], dict[str, str]]:
    """单遍解析撤单生效集：返回（被撤页 ID 集，撤单页 ID→被撤页 ID，不生效撤单页 ID→红单）。

    生效四要件（全过才撤得动；任一不过即红且不产生撤效果）：
      一、撤单页自身过页模型且 target 形合（pg:<64hex>）、attests 与 public.target 一致、
          refs 带 page:<target>；
      二、target 指到**更早的**实存页（DAG 时间：target 是撤单页的祖先）——指空即红；
      三、被撤页不是撤单页（撤单不可撤——翻案走裁定）；
      四、被撤页未被更早生效撤单撤过（重复撤即红），且 packet_hash 与撤单页一致（对不上即红）。
    """
    from .policy import load_policy as _load
    pol = policy if policy is not None else _load()
    pages_list = _iter_pages(pages)
    by_id: dict[str, dict] = {}
    for page in pages_list:
        pid = page.get("page_id")
        if isinstance(pid, str):
            by_id[pid] = page
    retracted: set[str] = set()
    source: dict[str, str] = {}
    failed: dict[str, str] = {}
    # 祖先集一次算齐（DAG 时间序：target 须为撤单页祖先）。
    anc_cache: dict[str, set[str]] = {}
    for page in pages_list:
        if page.get("kind") != RETRACT_KIND:
            continue
        tag = page.get("page_id", "?")
        problems = validate_page(page, pol)
        public = _public(page)
        target = public.get("target")
        if problems:
            failed[tag] = f"撤单页 {tag} 不过页模型：{'；'.join(problems[:3])}"
            continue
        if not isinstance(target, str) or _PG_RE.fullmatch(target) is None:
            failed[tag] = f"撤单页 {tag} target 不合形（须 pg:<64hex>）：{target!r}"
            continue
        if page.get("attests") != target or f"page:{target}" not in (page.get("refs") or []):
            failed[tag] = (f"撤单页 {tag} attests/refs 未指向 target（attests={page.get('attests')!r}，"
                           f"target={target!r}）")
            continue
        if target not in by_id:
            failed[tag] = f"撤单页 {tag} 引用不存在的页（指空）：{target}"
            continue
        if tag not in anc_cache:
            anc_cache = {p["page_id"]: ancestors(pages_list, p["page_id"]) for p in pages_list}
        if target not in anc_cache[tag]:
            failed[tag] = f"撤单页 {tag} 的 target {target} 不是其祖先（撤单只能撤更早的页）"
            continue
        target_page = by_id[target]
        if target_page.get("kind") == RETRACT_KIND:
            failed[tag] = f"撤单页 {tag} 撤单不可撤（target {target} 也是撤单——翻案走裁定）"
            continue
        if target in retracted:
            failed[tag] = f"撤单页 {tag} 重复撤同一页（{target} 已被更早撤单撤过）"
            continue
        if _public(target_page).get("packet_hash") != public.get("packet_hash"):
            failed[tag] = (f"撤单页 {tag} 引用对不上（撤单记 {public.get('packet_hash')!r}，"
                           f"被撤页实为 {_public(target_page).get('packet_hash')!r}）")
            continue
        retracted.add(target)
        source[tag] = target
    return retracted, source, failed


# ── 三、一包一决（跨裁决 kind；生效集口径） ────────────────────────────────
def effective_decisions(pages, policy: dict | None = None) -> tuple[dict[str, list[dict]], dict[str, str]]:
    """裁决四 kind 的生效集：返回（packet_hash→生效裁决页列表，不生效撤单页 ID→红单）。

    被撤页退出生效集（撤后重签合法）；过程页（signoff_process）与撤单页不进本面。
    """
    pages_list = _iter_pages(pages)
    retracted, _src, failed = effective_retractions(pages_list, policy)
    decisions: dict[str, list[dict]] = {}
    for page in pages_list:
        if page.get("kind") not in DECISION_KINDS:
            continue
        if page.get("page_id") in retracted:
            continue
        packet_hash = _public(page).get("packet_hash")
        if isinstance(packet_hash, str):
            decisions.setdefault(packet_hash, []).append(page)
    return decisions, failed


def one_packet_reds(pages, policy: dict | None = None) -> list[str]:
    """一包一决红单：生效集内同 packet_hash 出现第二张裁决页（跨裁决 kind）即红。"""
    pages_list = _iter_pages(pages)
    decisions, failed = effective_decisions(pages_list, policy)
    reds = [failed[tag] for tag in sorted(failed)]
    for packet_hash in sorted(decisions):
        group = decisions[packet_hash]
        if len(group) < 2:
            continue
        group_sorted = sorted(group, key=lambda page: str(page.get("page_id")))
        names = "、".join(
            f"{page.get('kind')}@{str(page.get('page_id'))[:14]}…" for page in group_sorted)
        reds.append(f"packet_hash {packet_hash} 一包二决（生效集内 {len(group)} 张裁决页）：{names}")
    return reds


# ── 四、页 verifier（签收页全量面；影子对账的页侧读数） ────────────────────
def _load_legacy_rows(path: Path) -> tuple[list[dict], list[str]]:
    """读旧签收台账（ndjson）；坏 JSON 行进 bad（不静默跳过）。"""
    rows: list[dict] = []
    bad: list[str] = []
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise PageLedgerError(f"旧签收台账不可读：{path}（{exc}）") from exc
    for no, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            bad.append(f"{path} 第 {no} 行不是合法 JSON：{exc}")
            continue
        if isinstance(row, dict):
            rows.append(row)
        else:
            bad.append(f"{path} 第 {no} 行不是对象")
    return rows, bad


def _parse_packet_store(path: Path) -> dict[str, str]:
    """包仓目录 → packet_hash→包文件名（*.json；读 packet_hash 字段）。"""
    out: dict[str, str] = {}
    p = Path(path)
    if not p.is_dir():
        return out
    for item in sorted(p.glob("*.json")):
        try:
            doc = json.loads(item.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(doc, dict) and isinstance(doc.get("packet_hash"), str):
            out[doc["packet_hash"]] = item.name
    return out


# ── 行面（影子零差的行侧对齐：旧台账自身的链/重算/撤单/一包一决同判） ────────
ROW_GENESIS_PREV = "0" * 16     # 旧面 GENESIS（首行 prev）
_ROW_DECISION_KINDS = ("human_signed", "signoff_rejected", "auto_signed",
                       "evidence_signed", "delegated_signed")
_ROW_RETRACT_KEYS = frozenset({"kind", "policy", "packet_hash", "target", "signer",
                               "reason", "prev"})
_ROW_RETRACT_TARGET_KEYS = frozenset({"digest", "kind"})


def _body_hash(body: dict) -> str:
    """旧面事件体哈希（ph:<16hex>）——与旧面同公式：sha256(规范 JSON) 前 16 hex。"""
    return "ph:" + _sha16(json.dumps(body, ensure_ascii=False, sort_keys=True))


def _row_auto_hash_ok(row: dict) -> bool:
    """auto_signed 行 packet_hash 重算（事件体五件：policy/tier/disposition/basis/changes）。"""
    body = {k: row.get(k) for k in ("policy", "tier", "disposition", "basis", "changes")}
    return row.get("packet_hash") == _body_hash(body)


def _row_evidence_hash_ok(row: dict) -> bool:
    """evidence/delegated 证据行 packet_hash 重算（事件体＋evidence_digest）。"""
    evd = row.get("evidence")
    digest = evd.get("digest") if isinstance(evd, dict) else None
    if not isinstance(digest, str):
        return False
    body = {k: row.get(k) for k in ("policy", "tier", "disposition", "basis", "changes")}
    body["evidence_digest"] = digest
    return row.get("packet_hash") == _body_hash(body)


def _row_retractions(rows: list[dict]) -> tuple[set[int], dict[int, int], dict[int, str]]:
    """行级撤单生效集（移植旧面语义）：返回（被撤行号集，撤单行号→被撤行号，失效行号→原因）。"""
    retracted: set[int] = set()
    source: dict[int, int] = {}
    failed: dict[int, str] = {}
    digests = [legacy_line_digest(row) if isinstance(row, dict) else "" for row in rows]
    for i, row in enumerate(rows):
        if not isinstance(row, dict) or row.get("kind") != "signoff_retracted":
            continue
        target = row.get("target")
        if set(row) != _ROW_RETRACT_KEYS:
            failed[i] = f"行#{i} signoff_retracted 事件体不合 schema（字段闭集不符）"
            continue
        if not str(row.get("signer", "")).strip():
            failed[i] = f"行#{i} signoff_retracted 缺签发人"
            continue
        if not str(row.get("reason", "")).strip():
            failed[i] = f"行#{i} signoff_retracted 缺撤因"
            continue
        if not (isinstance(target, dict) and set(target) == _ROW_RETRACT_TARGET_KEYS
                and isinstance(target.get("digest"), str)
                and target["digest"].startswith("ev:") and len(target["digest"]) == 19
                and isinstance(target.get("kind"), str) and target["kind"]):
            failed[i] = f"行#{i} signoff_retracted target 不合形"
            continue
        j = next((k for k in range(i) if digests[k] == target["digest"]), None)
        if j is None:
            failed[i] = f"行#{i} signoff_retracted 引用不存在的行（{target['digest']}）"
            continue
        if rows[j].get("kind") == "signoff_retracted":
            failed[i] = f"行#{i} 撤单不可撤（target 行#{j} 也是撤单）"
            continue
        if j in retracted:
            failed[i] = f"行#{i} 重复撤同一行（#{j} 已被更早撤单撤过）"
            continue
        if (rows[j].get("kind") != target["kind"]
                or rows[j].get("packet_hash") != row.get("packet_hash")):
            failed[i] = f"行#{i} 引用对不上（kind/packet_hash 与被撤行不符）"
            continue
        retracted.add(j)
        source[i] = j
    return retracted, source, failed


def verify_rows(rows: list[dict], *, label: str = "台账") -> list[str]:
    """旧台账行面对齐（影子零差牙口）：链、重算、撤单、一包一决——与旧 check 同判。

    检查面（与旧面红线同形的行级部分）：
      一、kind 越旧面闭集（十种事件外一律红）；
      二、prev 链断（首行 prev 须为 16 零，其后 prev 须等于前一行 packet_hash）；
      三、auto 行 packet_hash 与事件体重算不符；evidence/delegated 证据行重算不符；
      四、行级撤单四负例（指空／撤撤单／重复撤／对不上——失效即红不生效）；
      五、一包一决（裁决五 kind，未被撤行内同包第二行即红）。
    人签行的 signer/reason 可改不红是旧面已知盲区（活页账迁移正是补这个洞）——
    行面不假装能判，页面的来源行解析补位（来源指纹对不上必红）。
    """
    reds: list[str] = []
    prev = ROW_GENESIS_PREV
    retracted, _src, retract_failed = _row_retractions(rows)
    reds.extend(f"{label}：{retract_failed[i]}" for i in sorted(retract_failed))
    seen: dict[str, int] = {}
    for i, row in enumerate(rows):
        kind = row.get("kind")
        if kind not in OLD_KIND_MAP:
            reds.append(f"{label}：行#{i} 事件种类越闭集：{kind!r}")
        if row.get("prev") != prev:
            reds.append(f"{label}：行#{i} prev 链断（对不上前一事件 packet_hash）")
        prev = row.get("packet_hash")
        if i in retracted:
            continue
        if kind == "auto_signed" and not _row_auto_hash_ok(row):
            reds.append(f"{label}：行#{i} auto_signed packet_hash 与重算不符（事件体被改）")
        if kind in ("evidence_signed", "delegated_signed") and not _row_evidence_hash_ok(row):
            reds.append(f"{label}：行#{i} {kind} packet_hash 与证据事件体重算不符")
        if kind in _ROW_DECISION_KINDS:
            ph = row.get("packet_hash")
            if ph in seen:
                reds.append(f"{label}：行#{i} packet_hash 重复（与 #{seen[ph]} 同包双签）")
            else:
                seen[ph] = i
    return reds


def _mandate_ids(path: Path) -> dict[str, str]:
    """授权状账本 → mandate_id→事件（granted/revoked/expired）。"""
    out: dict[str, str] = {}
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError:
        return out
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict) and isinstance(row.get("mandate_id"), str) \
                and isinstance(row.get("event"), str):
            out.setdefault(row["mandate_id"], row["event"])
    return out


def verify_signoff_pages(pages, *, policy: dict | None = None,
                         ledger_path=None, archive_path=None,
                         packet_dirs=(), mandate_ledger=None,
                         approval_scope=None) -> tuple[list[str], dict]:
    """签收页全量 verifier：返回（红单，统计）。空红单＝签收页零红。

    检查面（按序）：
      一、逐页 validate_page（内容寻址自洽——篡改页内任一字段重算必不符）；
      二、kind/slot/decision 值闭集（slot 恒值、decision∈{sign,reject}、verdict=sign、
          process 四值闭集、reason_ref/source/packet_hash/target/mandate_id 形合；
          legacy_basis 配对——非空须等于裁定依据标记且 origin=legacy，live 页须空）；
      三、撤单生效集四负例（指空／撤撤单／重复撤／对不上——effective_retractions）；
      四、一包一决（生效集内同包第二张裁决页——one_packet_reds）；
      五、来源行解析（给了 ledger_path／archive_path 才查）：每张签收页 source 指纹必须
          在冻结档案（legacy 页）或现台账（live 页）里找到，且该行的 reason 指纹、
          packet_hash、旧 kind 与页面一一相符——改 live 行的 signer/reason，行指纹变，
          source 对不上必红；
      六、包仓/授权状解析（给了 packet_dirs／mandate_ledger 才查）：human/process/
          delegated 页 packet_hash 必须指到包仓内包（auto/evidence 页 packet_hash 是
          事件体/证据体哈希，豁免）；delegated 页 mandate_id 必须指到授权状账本 granted 行；
      七、批准范围解析（给了 approval_scope 才查——点名名单制）：带 user_confirmed 标记的
          legacy 人签页，其来源行指纹必须在批准名单内（防「没批过的被算成批过的」）。
          完整的双向对应（名单内每条都恰好对上一张页——防「批过的漏记」）由迁移面
          按集合相等断言；本 verifier 也可被部分账调用，故只做单向安全校验。
    """
    from .policy import load_policy as _load
    pol = policy if policy is not None else _load()
    pages_list = _iter_pages(pages)
    reds: list[str] = []
    stats: dict = {"pages": 0, "by_kind": {}, "decisions_effective": 0, "retracts": 0}

    signoff_pages_all = []
    for page in pages_list:
        if page.get("kind") not in PAGE_KINDS:
            continue
        stats["pages"] += 1
        kind = page.get("kind")
        stats["by_kind"][kind] = stats["by_kind"].get(kind, 0) + 1
        problems = validate_page(page, pol)
        if problems:
            reds.append(f"页 {page.get('page_id', '?')} 不过页模型：{'；'.join(problems[:3])}")
            continue
        signoff_pages_all.append(page)
        public = _public(page)
        tag = str(page.get("page_id"))[:14] + "…"
        slot = SLOT_BY_KIND.get(kind)
        if public.get("slot") != slot:
            reds.append(f"页 {tag} slot 不合（应 {slot!r}）：{public.get('slot')!r}")
        if _PH_RE.fullmatch(str(public.get("packet_hash"))) is None:
            reds.append(f"页 {tag} packet_hash 不合形：{public.get('packet_hash')!r}")
        if kind == "signoff_human":
            if public.get("decision") not in HUMAN_DECISIONS:
                reds.append(f"页 {tag} decision 越闭集 {list(HUMAN_DECISIONS)}："
                            f"{public.get('decision')!r}")
            basis = public.get("legacy_basis")
            if basis not in ("", LEGACY_BASIS_MARKER, LEGACY_BASIS_UNVERIFIED):
                reds.append(f"页 {tag} legacy_basis 越闭集（应空／{LEGACY_BASIS_MARKER!r}／"
                            f"{LEGACY_BASIS_UNVERIFIED!r}）：{basis!r}")
            else:
                if basis == LEGACY_BASIS_MARKER and public.get("decision") != "sign":
                    reds.append(f"页 {tag} user_confirmed 只许人签页（驳回不在批准范围）")
                if basis and page.get("origin") != "legacy":
                    reds.append(f"页 {tag} legacy_basis 非空但 origin={page.get('origin')!r}"
                                f"（回填依据只许 legacy 页带——实时签为空串）")
                if not basis and page.get("origin") == "legacy" \
                        and page.get("via") == LEGACY_AGENT_VIA:
                    reds.append(f"页 {tag} legacy 形 by=moc via={LEGACY_AGENT_VIA} 但缺回填依据"
                                f"（user_confirmed／legacy_unverified 二值）")
                if page.get("origin") == "live" and page.get("via") == LEGACY_AGENT_VIA:
                    reds.append(f"页 {tag} live 页经 {LEGACY_AGENT_VIA} 通道"
                                f"（实时机器代签 fail-closed 拒写——出现即有人绕过闸）")
        if kind == RETRACT_KIND:
            basis = public.get("legacy_basis")
            if basis not in ("", LEGACY_BASIS_UNVERIFIED):
                reds.append(f"页 {tag} legacy_basis 越闭集（应空／{LEGACY_BASIS_UNVERIFIED!r}，"
                            f"撤单不在 user_confirmed 批准范围）：{basis!r}")
            elif basis and page.get("origin") != "legacy":
                reds.append(f"页 {tag} legacy_basis 非空但 origin={page.get('origin')!r}"
                            f"（回填依据只许 legacy 页带）")
        if kind in (PROCESS_KIND, "signoff_auto", "signoff_evidence") \
                and page.get("by") != MACHINE_BY:
            reds.append(f"页 {tag} {kind} 是机器事件，by 必须为 {MACHINE_BY!r}"
                        f"（不记到人名下）：{page.get('by')!r}")
        if kind in ("signoff_auto", "signoff_evidence") and public.get("verdict") != "sign":
            reds.append(f"页 {tag} verdict 应为 sign：{public.get('verdict')!r}")
        if kind == "signoff_delegated":
            if public.get("verdict") != "sign":
                reds.append(f"页 {tag} verdict 应为 sign：{public.get('verdict')!r}")
            if _M_RE.fullmatch(str(public.get("mandate_id"))) is None:
                reds.append(f"页 {tag} mandate_id 不合形：{public.get('mandate_id')!r}")
        if kind == "signoff_process" and public.get("process") not in PROCESSES:
            reds.append(f"页 {tag} process 越闭集 {list(PROCESSES)}：{public.get('process')!r}")
        if "reason_ref" in public and _RF_RE.fullmatch(str(public.get("reason_ref"))) is None:
            reds.append(f"页 {tag} reason_ref 不合形：{public.get('reason_ref')!r}")
        if _EV_RE.fullmatch(str(public.get("source"))) is None:
            reds.append(f"页 {tag} source 不合形（ev:<16hex>）：{public.get('source')!r}")

    # 三、四：撤单生效集＋一包一决。
    retracted, _src, retract_failed = effective_retractions(signoff_pages_all, pol)
    stats["retracts"] = len(retracted)
    reds.extend(retract_failed[tag] for tag in sorted(retract_failed))
    reds.extend(one_packet_reds(signoff_pages_all, pol))
    decisions, _f2 = effective_decisions(signoff_pages_all, pol)
    stats["decisions_effective"] = sum(len(v) for v in decisions.values())

    # 五：来源行解析（legacy 页查冻结档案；live 页查现台账）＋行面对齐。
    archive_rows: dict[str, dict] = {}
    if archive_path is not None:
        archive_list: list[dict] = []
        text = None
        try:
            text = Path(archive_path).read_text(encoding="utf-8")
        except OSError:
            reds.append(f"冻结档案缺件（legacy 页来源无从解析）：{archive_path}")
        if text is not None:
            for no, line in enumerate(text.splitlines(), start=1):
                if not line.strip():
                    continue
                try:
                    archive_list.append(json.loads(line))
                except json.JSONDecodeError:
                    reds.append(f"冻结档案第 {no} 行不是合法 JSON")
            archive_rows = {legacy_line_digest(r): r for r in archive_list if isinstance(r, dict)}
            reds.extend(verify_rows(archive_list, label="冻结档案"))
    live_rows: dict[str, dict] = {}
    if ledger_path is not None:
        rows, bad = _load_legacy_rows(Path(ledger_path))
        reds.extend(bad)
        for row in rows:
            live_rows[legacy_line_digest(row)] = row
        reds.extend(verify_rows(rows, label="现台账"))
        # 五之二（R108.3 硬条件）：旧台账有签收行、页账无对应页 ⇒ 报差——不许靠人记。
        # 「切页-only 前 D0 事件页补齐」由此机械执法（auto_signed 行无页即红）。
        # 边界（R⑤）：对账只核到退役序号——签收旧台账自退役起自然封存（页-only
        # 不写它），本面拿到的即退役前全量；「页多行」那向不在此核（DB 三流由
        # reconcile 的退役口径管，见 cli._streams_compare）。
        if live_rows:
            page_sources = set()
            for page in signoff_pages_all:
                source = _public(page).get("source")
                if isinstance(source, str):
                    page_sources.add(source)
            missing = sorted(set(live_rows) - page_sources)
            if missing:
                kinds = sorted({str(live_rows[s].get("kind")) for s in missing})
                reds.append(
                    f"旧台账有 {len(missing)} 行在页账无对应页（R108.3 硬条件，"
                    f"kind={kinds[:6]}）——切页-only 前必须补齐（migrate/补页）")
    if archive_rows or live_rows:
        for page in signoff_pages_all:
            public = _public(page)
            source = public.get("source")
            if not isinstance(source, str):
                continue
            pool = archive_rows if page.get("origin") == "legacy" and archive_rows else live_rows
            row = pool.get(source)
            tag = str(page.get("page_id"))[:14] + "…"
            if row is None:
                reds.append(f"页 {tag} 来源行指纹 {source} 在{'冻结档案' if pool is archive_rows else '现台账'}里"
                            f"找不到（行被改或删——来源解析红）")
                continue
            mapped = OLD_KIND_MAP.get(row.get("kind"))
            if mapped is None or mapped["kind"] != page.get("kind"):
                reds.append(f"页 {tag} 来源行旧 kind {row.get('kind')!r} 与页 kind 不符")
                continue
            if public.get("packet_hash") != row.get("packet_hash"):
                reds.append(f"页 {tag} 来源行 packet_hash 不符（行 {row.get('packet_hash')!r}）")
            if "reason_ref" in public and isinstance(row.get("reason"), str):
                if public.get("reason_ref") != reason_fingerprint(row["reason"]):
                    reds.append(f"页 {tag} reason_ref 与来源行 reason 指纹不符（原文被改）")

    # 六：包仓/授权状解析。
    packet_maps = [_parse_packet_store(Path(d)) for d in packet_dirs]
    mandates: dict[str, str] = {}
    mandates_given = mandate_ledger is not None
    if mandates_given:
        mandates = _mandate_ids(Path(mandate_ledger))
    for page in signoff_pages_all:
        kind = page.get("kind")
        public = _public(page)
        tag = str(page.get("page_id"))[:14] + "…"
        if kind == "signoff_delegated" and mandates_given:
            mid = public.get("mandate_id")
            if mandates.get(mid) != "granted":
                reds.append(f"页 {tag} mandate_id {mid!r} 不在授权状账本（或非 granted 行）")
        if kind in ("signoff_auto", "signoff_evidence"):
            continue  # auto/证据页 packet_hash 是事件/证据体哈希，不在包仓（豁免）
        if packet_maps and isinstance(public.get("packet_hash"), str):
            ph = public["packet_hash"]
            if ph != "ph:" + "0" * 16 and not any(ph in pm for pm in packet_maps):
                reds.append(f"页 {tag} {kind} 引用的 packet_hash {ph!r} 不在包仓（指空）")

    # 七：批准范围解析（给了 approval_scope 才查）：带 user_confirmed 标记的页，其来源
    #     行指纹必须在名单内（单向安全校验——防没批过的被算成批过的；完整双向对应由
    #     迁移面按集合相等断言，因本 verifier 也可被部分账调用）。
    if approval_scope is not None:
        scope_rows = approval_scope["rows"]
        for page in signoff_pages_all:
            public = _public(page)
            if public.get("legacy_basis") != LEGACY_BASIS_MARKER:
                continue
            source = public.get("source")
            if source not in scope_rows:
                reds.append(f"页来源行 {source} 带 user_confirmed 标记但不在批准名单内"
                            f"（没批过的被算成批过的）")

    return reds, stats

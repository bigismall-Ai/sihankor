"""活页账 v1 冲突检测与裁决（conflict）——并发异决定即冲突，裁决页只增不删。

授权链：用户裁定 2026-12-02「台账需要优化，并行推进是常态」（活页账 v1）
→ experiments/rigs/spec-page-ledger-v1.md §7 → 本件
→ runtime/tests/test_page_ledger_conflict.py。

口径（spec §7）：
- 通用：同 `semantic_id` 的页，两两并发（互不为祖先）且 `decision_hash` 不同 ⇒ 冲突；
  `attest` 合并模式除外（v1 政策件无此模式，保留前向守卫）。observation 与 decision
  两类都按此——观察类 semantic_fields 不含结果，故「同 commit 同 gates_sha 的 reject/ok
  必冲突」自然成立。work 科室按 §8 的 work 口径单独判（不套通用规则）。
- lease_event／taskbook_run：另按 `entity_key` 聚合，两页 event 落在政策件
  `conflict_pairs` 且并发 ⇒ 冲突（sid 因 event 不同而不同，通用规则看不见此类）。
- work：同 `work_key`，多个 active 派工并发且 fence 不同 ⇒ 冲突；并发结果 outcome 不同
  ⇒ 冲突（与 §8 work_status 的 conflict 判定同口）。
- 解除：存在 `conflict_resolved` 页，其 `resolves` 覆盖冲突双方，且该页是双方的后代
  （parents 汇合）⇒ 视为已裁；否则 `unresolved` 出红单。
- 冲突页不删；裁决页带 `resolves` 只增。

`conflicts` 的结构化条目：{"key": 冲突键, "pages": [冲突双方页 ID], "reason": 人读原因}。
冲突键口径：通用＝semantic_id、事件对＝entity_key、work＝work_key；条目按（键, 页, 原因）
字典序排序，确定性可复算。冲突按「两两」逐对列出（不做聚类），裁决页可一份覆盖多对。
"""
from __future__ import annotations

from collections import defaultdict

from .canon import canonical_json
from .dag import ancestors
from .errors import PageLedgerError
from .page import build_page

__all__ = ["build_resolution", "conflicts", "unresolved"]

WORK_KINDS: tuple[str, ...] = ("work_dispatch", "work_result")
# 通用语义冲突不适用的合并模式：work 走 §8 专门口径；attest 明示除外（spec §7）。
_GENERIC_EXCLUDED_MODES = ("work", "attest")


# ── 输入与政策件读取（fail-closed） ───────────────────────────────────────
def _page_cfg(policy) -> dict:
    if not isinstance(policy, dict):
        raise PageLedgerError("政策件不是对象")
    cfg = policy.get("page")
    if isinstance(cfg, dict):
        return cfg
    if "kinds" in policy and "version" in policy:
        return policy
    raise PageLedgerError("政策件缺 [page] 段")


def _pointer(policy, key: str, default: str) -> str:
    value = _page_cfg(policy).get(key, default)
    return str(value)


def _kind_rule(policy, kind) -> dict:
    cfg = _page_cfg(policy)
    kinds = cfg.get("kinds")
    if not isinstance(kinds, dict) or not isinstance(kind, str) or kind not in kinds:
        raise PageLedgerError(f"kind 不在政策件闭集：{kind!r}")
    rule = kinds[kind]
    if not isinstance(rule, dict):
        raise PageLedgerError(f"[page.kinds.{kind}] 不是表")
    return rule


def _iter_pages(pages) -> list[dict]:
    if isinstance(pages, (dict, str, bytes)) or not hasattr(pages, "__iter__"):
        raise PageLedgerError("pages 必须是页序列")
    items = list(pages)
    for page in items:
        if not isinstance(page, dict):
            raise PageLedgerError(f"页必须是对象，实得 {type(page).__name__}")
    return items


def _unique_pages(pages) -> list[dict]:
    """按 page_id 去重；同 ID 异字节即抛（账本已坏，冲突判定不可信）。"""
    merged: dict[str, dict] = {}
    for page in _iter_pages(pages):
        pid = page.get("page_id")
        if not isinstance(pid, str) or not pid:
            raise PageLedgerError("页缺合法 page_id")
        if pid in merged:
            try:
                same = canonical_json(merged[pid]) == canonical_json(page)
            except (TypeError, ValueError) as exc:
                raise PageLedgerError(f"页含不可规范化值：{exc}") from exc
            if not same:
                raise PageLedgerError(f"同 page_id 异字节，拒绝冲突判定：{pid}")
            continue
        merged[pid] = page
    return [merged[pid] for pid in sorted(merged)]


def _ancestor_cache(pages_list) -> dict[str, set[str]]:
    return {
        page["page_id"]: ancestors(pages_list, page["page_id"])
        for page in pages_list
    }


def _concurrent(anc: dict[str, set[str]], a_id: str, b_id: str) -> bool:
    """互不为祖先即并发（同页不自比；同 ID 的页在 _unique_pages 已归并）。"""
    return a_id != b_id and b_id not in anc[a_id] and a_id not in anc[b_id]


def _canon_equal(a, b) -> bool:
    try:
        return canonical_json(a) == canonical_json(b)
    except (TypeError, ValueError) as exc:
        raise PageLedgerError(f"字段含不可规范化值：{exc}") from exc


def _public(page: dict) -> dict:
    value = page.get("public")
    return value if isinstance(value, dict) else {}


def _entry(key: str, a: dict, b: dict, reason: str) -> dict:
    return {
        "key": key,
        "pages": sorted([a["page_id"], b["page_id"]]),
        "reason": reason,
    }


# ── 冲突枚举 ──────────────────────────────────────────────────────────────
def _generic_conflicts(pages_list, anc, policy) -> list[dict]:
    """同 semantic_id、并发、decision_hash 不同（attest/work 除外）。"""
    groups: dict[str, list[dict]] = defaultdict(list)
    for page in pages_list:
        rule = _kind_rule(policy, page.get("kind"))
        mode = rule.get("merge_mode")
        if mode in _GENERIC_EXCLUDED_MODES:
            continue
        sid = page.get("semantic_id")
        if not isinstance(sid, str) or not sid:
            continue
        groups[sid].append(page)
    entries: list[dict] = []
    for sid in sorted(groups):
        group = groups[sid]
        for i in range(len(group)):
            for j in range(i + 1, len(group)):
                a, b = group[i], group[j]
                if not _concurrent(anc, a["page_id"], b["page_id"]):
                    continue
                if a.get("decision_hash") == b.get("decision_hash"):
                    continue
                entries.append(_entry(
                    sid, a, b,
                    f"同 semantic_id 并发且 decision_hash 不同（{sid}）",
                ))
    return entries


def _event_conflicts(pages_list, anc, policy) -> list[dict]:
    """lease/taskbook：同 entity_key 且事件落在 conflict_pairs、并发 ⇒ 冲突。"""
    kinds = _page_cfg(policy).get("kinds")
    if not isinstance(kinds, dict):
        return []
    entries: list[dict] = []
    for kind in sorted(kinds):
        rule = kinds.get(kind)
        if not isinstance(rule, dict):
            continue
        raw_pairs = rule.get("conflict_pairs")
        if not isinstance(raw_pairs, list) or not raw_pairs:
            continue
        pairs: set[frozenset[str]] = set()
        for pair in raw_pairs:
            if (isinstance(pair, (list, tuple)) and len(pair) == 2
                    and all(isinstance(item, str) for item in pair)):
                pairs.add(frozenset(pair))
        groups: dict[str, list[dict]] = defaultdict(list)
        for page in pages_list:
            if page.get("kind") != kind:
                continue
            entity_key = page.get("entity_key")
            if isinstance(entity_key, str) and entity_key:
                groups[entity_key].append(page)
        for entity_key in sorted(groups):
            group = groups[entity_key]
            for i in range(len(group)):
                for j in range(i + 1, len(group)):
                    a, b = group[i], group[j]
                    if not _concurrent(anc, a["page_id"], b["page_id"]):
                        continue
                    event_a = _public(a).get("event")
                    event_b = _public(b).get("event")
                    if not isinstance(event_a, str) or not isinstance(event_b, str):
                        continue
                    if event_a == event_b:
                        continue
                    if frozenset((event_a, event_b)) not in pairs:
                        continue
                    entries.append(_entry(
                        entity_key, a, b,
                        f"{kind} 同实体并发落冲突事件对（{event_a}/{event_b}）",
                    ))
    return entries


def _work_conflicts(pages_list, anc) -> list[dict]:
    """work：多 active 并发且 fence 不同；并发结果 outcome 不同。"""
    dispatch_groups: dict[str, list[dict]] = defaultdict(list)
    result_groups: dict[str, list[dict]] = defaultdict(list)
    for page in pages_list:
        kind = page.get("kind")
        if kind not in WORK_KINDS:
            continue
        work_key = _public(page).get("work_key")
        if not isinstance(work_key, str) or not work_key:
            continue
        if kind == "work_dispatch":
            dispatch_groups[work_key].append(page)
        else:
            result_groups[work_key].append(page)
    entries: list[dict] = []
    for work_key in sorted(dispatch_groups):
        active = []
        for page in dispatch_groups[work_key]:
            status = _public(page).get("status")
            if isinstance(status, str) and status.casefold() == "active":
                active.append(page)
        for i in range(len(active)):
            for j in range(i + 1, len(active)):
                a, b = active[i], active[j]
                if not _concurrent(anc, a["page_id"], b["page_id"]):
                    continue
                fence_a = _public(a).get("fence")
                fence_b = _public(b).get("fence")
                if _canon_equal(fence_a, fence_b):
                    continue
                entries.append(_entry(
                    work_key, a, b,
                    "同 work_key 多个 active 并发且 fence 不同",
                ))
    for work_key in sorted(result_groups):
        group = result_groups[work_key]
        for i in range(len(group)):
            for j in range(i + 1, len(group)):
                a, b = group[i], group[j]
                if not _concurrent(anc, a["page_id"], b["page_id"]):
                    continue
                outcome_a = _public(a).get("outcome")
                outcome_b = _public(b).get("outcome")
                if not isinstance(outcome_a, str) or not isinstance(outcome_b, str):
                    continue
                if _canon_equal(outcome_a, outcome_b):
                    continue
                entries.append(_entry(
                    work_key, a, b,
                    "同 work_key 并发结果 outcome 不同",
                ))
    return entries


def conflicts(pages, policy) -> list[dict]:
    """枚举全部冲突（结构化条目：key、pages、reason）。

    页集含非法页（kind 越政策件闭集）即抛——冲突判定必须以政策件为唯一闭集口径。
    """
    pages_list = _unique_pages(pages)
    anc = _ancestor_cache(pages_list)
    entries = (
        _generic_conflicts(pages_list, anc, policy)
        + _event_conflicts(pages_list, anc, policy)
        + _work_conflicts(pages_list, anc)
    )
    entries.sort(key=lambda item: (item["key"], tuple(item["pages"]), item["reason"]))
    return entries


# ── 裁决是否成立 ──────────────────────────────────────────────────────────
def _resolves_entry(resolution: dict, entry: dict, pages_list) -> bool:
    """裁决页覆盖冲突双方且是双方后代（ancestors 含每个冲突页）。"""
    raw = resolution.get("resolves")
    if isinstance(raw, str):
        resolved_ids = {raw}
    elif isinstance(raw, (list, tuple)):
        resolved_ids = {item for item in raw if isinstance(item, str)}
    else:
        return False
    if not set(entry["pages"]) <= resolved_ids:
        return False
    resolution_ancestors = ancestors(pages_list, resolution["page_id"])
    return all(pid in resolution_ancestors for pid in entry["pages"])


def unresolved(pages, policy) -> list[str]:
    """未解除的冲突红单；空＝全部已裁。裁决页＝kind 为 conflict_kind 的页。"""
    pages_list = _unique_pages(pages)
    conflict_kind = _pointer(policy, "conflict_kind", "conflict_resolved")
    resolutions = [page for page in pages_list if page.get("kind") == conflict_kind]
    reds: list[str] = []
    for entry in conflicts(pages_list, policy):
        if any(_resolves_entry(resolution, entry, pages_list)
               for resolution in resolutions):
            continue
        reds.append(
            f"未裁冲突：{entry['key']} 页 {entry['pages']} 无冲突裁决页覆盖"
            f"（resolves 须覆盖双方且裁决页为双方后代）"
        )
    return reds


# ── 裁决页构建 ────────────────────────────────────────────────────────────
def build_resolution(*, conflict_key, resolved_pages, chosen, by, via, ts,
                     batch_id, parents, policy) -> dict:
    """按政策件组装 conflict_resolved 页：resolves／resolved 同为排序去重的被裁页集。"""
    if not isinstance(conflict_key, str) or not conflict_key:
        raise PageLedgerError("conflict_key 必须是非空字符串")
    if isinstance(resolved_pages, (str, bytes)) or not hasattr(resolved_pages, "__iter__"):
        raise PageLedgerError("resolved_pages 必须是页 ID 列表")
    resolved: list[str] = []
    for item in resolved_pages:
        if not isinstance(item, str) or not item:
            raise PageLedgerError(f"resolved_pages 含非字符串或空串元素：{item!r}")
        resolved.append(item)
    if not resolved:
        raise PageLedgerError("resolved_pages 不得为空")
    resolved_sorted = sorted(set(resolved))
    conflict_kind = _pointer(policy, "conflict_kind", "conflict_resolved")
    public = {
        "conflict_key": conflict_key,
        "chosen": chosen,
        "resolved": resolved_sorted,
    }
    decision = {
        "chosen": chosen,
        "resolved": resolved_sorted,
    }
    return build_page(
        kind=conflict_kind,
        entity_key=conflict_key,
        semantic_key={"conflict_key": conflict_key},
        decision=decision,
        public=public,
        commitment=None,
        content_ref=None,
        parents=parents,
        resolves=resolved_sorted,
        by=by,
        via=via,
        ts=ts,
        batch_id=batch_id,
        policy=policy,
    )

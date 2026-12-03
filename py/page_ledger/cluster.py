"""活页账 v2 G 席 work 簇（cluster）——人签的「同活并簇」页与派工路由。

授权链：用户裁定 2026-12-03（活页账 v2 波次表「G 语义/cluster」）
→ experiments/rigs/spec-page-ledger-v2.md §10 ＋ plan-page-ledger-v2-detailed.md W9
→ 本件 → runtime/tests/test_page_ledger_cluster.py。

口径（spec §10；R-B 研究定案「cluster 复用 conflict_resolved，AI 只提名、unknown 退人」）：
- kind 复用 `conflict_resolved`（政策件 [page.kinds.conflict_resolved]，human_by_required=true
  ——by 必须落在 [page].human_names，机器签不了），不新增事件型；
- `entity_key = work-cluster:<canonical work_key>`；
- public 恰三键 `{conflict_key, chosen, resolved}`：chosen 对象恰
  `{canonical, relation, confidence}`（relation ∈ {same, conflict}；confidence ∈ [0,1]
  数——人签的把握度声明）；resolved＝成员 work_key 列表（含 canonical，≥2）；
- `resolves`＝成员 work_dispatch 页 ID（可空＝纯前瞻并簇，无在跑活可指）；
- applied＝存在**后代页** refs 含 `page:<cluster 页 ID>`（现役发射点＝canonical 派工页）；
  无可变旗——状态只由页集折叠，同输入同页（页 ID 自寻址）幂等；
- 路由（`route`）：成员 work_key → 拒派并指路 canonical；canonical 未 applied → 放行并随发
  `page:<cluster 页 ID>` 引用（发射即施用＝applied）；canonical 已 applied → 不另设闸，
  D 精确闸照常判（在跑即 active 拒）——本件不复制 D 的判据；
- cluster 只改以后路由，**不取消在跑活**（成员的派工页/租约/会话一律不动）；
  AI 提名（work_dedupe）不是审计证据，无 cluster 页不产生任何路由效果。
"""
from __future__ import annotations

import re

from .dag import ancestors
from .errors import PageLedgerError
from .page import build_page, validate_page

__all__ = [
    "CLUSTER_PREFIX",
    "RELATIONS",
    "applied",
    "build_cluster",
    "clusters",
    "for_work",
    "route",
    "sign_cluster",
]

CLUSTER_PREFIX = "work-cluster:"
RELATIONS: tuple[str, ...] = ("same", "conflict")
_WK_RE = re.compile(r"wk:[0-9a-f]{64}")
_PG_RE = re.compile(r"pg:[0-9a-f]{64}")
_MIN_MEMBERS = 2


# ── 输入归一（fail-closed） ───────────────────────────────────────────────
def _iter_pages(pages) -> list[dict]:
    if isinstance(pages, (dict, str, bytes)) or not hasattr(pages, "__iter__"):
        raise PageLedgerError("pages 必须是页序列")
    items = list(pages)
    for page in items:
        if not isinstance(page, dict):
            raise PageLedgerError(f"页必须是对象，实得 {type(page).__name__}")
    return items


def _public(page: dict) -> dict:
    value = page.get("public")
    return value if isinstance(value, dict) else {}


def _conflict_kind(policy) -> str:
    if not isinstance(policy, dict):
        raise PageLedgerError("政策件不是对象")
    cfg = policy.get("page")
    if not isinstance(cfg, dict):
        raise PageLedgerError("政策件缺 [page] 段")
    return str(cfg.get("conflict_kind", "conflict_resolved"))


def _require_wk(value, what: str) -> str:
    if not isinstance(value, str) or _WK_RE.fullmatch(value) is None:
        raise PageLedgerError(f"{what} 不合 work_key 形（wk:<64hex>）：{value!r}")
    return value


# ── 构建与签发 ────────────────────────────────────────────────────────────
def cluster_key(canonical: str) -> str:
    """簇键＝entity_key＝conflict_key：work-cluster:<canonical work_key>。"""
    _require_wk(canonical, "canonical work_key")
    return CLUSTER_PREFIX + canonical


def build_cluster(*, canonical, relation, confidence, members, resolves=(),
                  by, via, ts, batch_id, parents, policy) -> dict:
    """组装一张 work 簇页（conflict_resolved kind；同输入同页幂等——页 ID 自寻址）。

    - canonical／members 全须合 work_key 形；members 排序去重后须含 canonical 且 ≥2；
    - relation ∈ {same, conflict}；confidence 须 [0,1] 内数（布尔不算数）；
    - resolves＝成员 work_dispatch 页 ID（可空）；refs 随 resolves 落 page: 引用；
    - by 必须人：kind human_by_required=true，build_page 按 [page].human_names 把关。
    """
    _require_wk(canonical, "canonical work_key")
    if relation not in RELATIONS:
        raise PageLedgerError(f"relation 越闭集 {list(RELATIONS)}：{relation!r}")
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) \
            or not 0.0 <= float(confidence) <= 1.0:
        raise PageLedgerError(f"confidence 须 [0,1] 内数，实得 {confidence!r}")
    if isinstance(members, (str, bytes)) or not hasattr(members, "__iter__"):
        raise PageLedgerError("members 必须是 work_key 列表")
    resolved = sorted({_require_wk(item, "成员 work_key") for item in members})
    if len(resolved) < _MIN_MEMBERS:
        raise PageLedgerError(f"簇成员须 ≥{_MIN_MEMBERS} 个 work_key，实得 {len(resolved)}")
    if canonical not in resolved:
        raise PageLedgerError("canonical 须在成员清单内（resolved 含 canonical）")
    if isinstance(resolves, (str, bytes)) or not hasattr(resolves, "__iter__"):
        raise PageLedgerError("resolves 必须是页 ID 列表")
    for item in resolves:
        if not isinstance(item, str) or _PG_RE.fullmatch(item) is None:
            raise PageLedgerError(f"resolves 含不合页 ID 形（pg:<64hex>）的元素：{item!r}")
    resolved_pages = sorted(set(resolves))
    chosen = {"canonical": canonical, "relation": relation,
              "confidence": round(float(confidence), 6)}
    key = cluster_key(canonical)
    public = {"conflict_key": key, "chosen": chosen, "resolved": resolved}
    decision = {"chosen": chosen, "resolved": resolved}
    return build_page(
        kind=_conflict_kind(policy),
        entity_key=key,
        semantic_key={"conflict_key": key},
        decision=decision,
        public=public,
        commitment=None,
        content_ref=None,
        refs=[f"page:{item}" for item in resolved_pages],
        parents=parents,
        resolves=resolved_pages or None,
        by=by,
        via=via,
        ts=ts,
        batch_id=batch_id,
        policy=policy,
    )


def sign_cluster(*, root, canonical, relation, confidence, members, resolves=(),
                 by, via, ts, batch_id, parents=None, policy=None) -> dict:
    """签发一张簇页入账（build_cluster＋落盘＋索引；writer.emit 的同锁同定头）。

    为什么不走 writer.emit：emit 不收 resolves（簇页 resolves 须指成员派工页——spec §10），
    而 writer 归 A1 席本批不动。本助手复用 writer 包内件（_emit_lock／_auto_parents／
    _check_explicit_parents——同锁、同定头快路径、同缺父拒写），只补 resolves 一跳。
    """
    from .index import PageIndex  # noqa: PLC0415 晚加载（同 migrate_signoffs 先例）
    from .store import PageStore  # noqa: PLC0415
    from .writer import _auto_parents, _check_explicit_parents, _emit_lock  # noqa: PLC0415
    if policy is None:
        from .policy import load_policy  # noqa: PLC0415
        policy = load_policy()
    with _emit_lock(root):
        store = PageStore(root, policy=policy)
        if parents is None:
            real_parents = _auto_parents(store, policy, _conflict_kind(policy))
        else:
            real_parents = parents
            _check_explicit_parents(store, real_parents)
        page = build_cluster(canonical=canonical, relation=relation,
                             confidence=confidence, members=members, resolves=resolves,
                             by=by, via=via, ts=ts, batch_id=batch_id,
                             parents=real_parents, policy=policy)
        path = store.write(page)
        db_path = store.root / "index.sqlite"
        index = PageIndex(db_path)
        try:
            index.upsert(page, str(path))
        finally:
            index.close()
        return page


# ── 查询与折叠 ────────────────────────────────────────────────────────────
def _parse_cluster(page: dict, policy) -> dict:
    """一张 conflict_resolved 页 → 簇语义对象（坏形即抛——entity_key 前缀认了簇语义）。"""
    problems = validate_page(page, policy)
    if problems:
        raise PageLedgerError(
            f"簇页不过页模型（{page.get('page_id', '?')}）：{'；'.join(problems[:3])}")
    key = page.get("entity_key", "")
    if not key.startswith(CLUSTER_PREFIX):
        raise PageLedgerError(f"簇页 entity_key 缺 {CLUSTER_PREFIX!r} 前缀：{key!r}")
    canonical = key[len(CLUSTER_PREFIX):]
    _require_wk(canonical, "entity_key 里的 canonical work_key")
    public = _public(page)
    chosen = public.get("chosen")
    if not isinstance(chosen, dict) or set(chosen) != {"canonical", "relation", "confidence"}:
        raise PageLedgerError(
            f"簇页 {page['page_id']} chosen 须恰为 canonical/relation/confidence 三键：{chosen!r}")
    if chosen["canonical"] != canonical:
        raise PageLedgerError(
            f"簇页 {page['page_id']} chosen.canonical 与 entity_key 不一致："
            f"{chosen['canonical']!r} ≠ {canonical!r}")
    if chosen["relation"] not in RELATIONS:
        raise PageLedgerError(
            f"簇页 {page['page_id']} relation 越闭集 {list(RELATIONS)}：{chosen['relation']!r}")
    conf = chosen["confidence"]
    if isinstance(conf, bool) or not isinstance(conf, (int, float)) \
            or not 0.0 <= float(conf) <= 1.0:
        raise PageLedgerError(f"簇页 {page['page_id']} confidence 须 [0,1] 内数：{conf!r}")
    resolved = public.get("resolved")
    if not isinstance(resolved, list) or len(resolved) < _MIN_MEMBERS:
        raise PageLedgerError(
            f"簇页 {page['page_id']} resolved 须是 ≥{_MIN_MEMBERS} 个 work_key 的列表：{resolved!r}")
    for item in resolved:
        _require_wk(item, f"簇页 {page['page_id']} 成员 work_key")
    if len(set(resolved)) != len(resolved) or sorted(resolved) != resolved:
        raise PageLedgerError(f"簇页 {page['page_id']} resolved 须排序去重")
    if canonical not in resolved:
        raise PageLedgerError(f"簇页 {page['page_id']} canonical 不在成员清单内")
    return page


def clusters(pages, policy=None) -> list[dict]:
    """账内全部簇页（kind=conflict_resolved 且 entity_key 带 work-cluster: 前缀）。

    按 page_id 字典序确定性排序；任一簇页坏形即抛（fail-closed——簇语义不可半信），
    含 resolves 指空／指向非成员派工页（resolves 须指成员 work_dispatch 页——spec §10）。
    """
    if policy is None:
        from .policy import load_policy  # noqa: PLC0415
        policy = load_policy()
    kind = _conflict_kind(policy)
    pages_list = _iter_pages(pages)
    by_id: dict[str, dict] = {}
    for page in pages_list:
        pid = page.get("page_id")
        if isinstance(pid, str) and pid:
            by_id[pid] = page
    hits = [page for page in pages_list
            if page.get("kind") == kind
            and isinstance(page.get("entity_key"), str)
            and page["entity_key"].startswith(CLUSTER_PREFIX)]
    for page in hits:
        _parse_cluster(page, policy)
        resolved = set(_public(page)["resolved"])
        for target in page.get("resolves") or ():
            pointed = by_id.get(target)
            if pointed is None:
                raise PageLedgerError(
                    f"簇页 {page['page_id']} resolves 指空（页不在账内）：{target}")
            if pointed.get("kind") != "work_dispatch":
                raise PageLedgerError(
                    f"簇页 {page['page_id']} resolves 须指 work_dispatch 页：{target}"
                    f"（实得 kind={pointed.get('kind')!r}）")
            wk = _public(pointed).get("work_key")
            if wk not in resolved:
                raise PageLedgerError(
                    f"簇页 {page['page_id']} resolves 指到非成员派工页：{target}"
                    f"（work_key={wk!r} 不在成员清单）")
    hits.sort(key=lambda page: str(page.get("page_id")))
    return hits


def for_work(pages, work_key: str, policy=None) -> dict:
    """某 work_key 的簇视角：{"member_of": [成员簇页], "canonical_of": [canonical 簇页]}。

    work_key 坏形（非 wk:<64hex>）＝不落在任何簇里（两清单皆空——不抛，D 精确闸
    对坏形自会 unknown 退人）。
    """
    if not isinstance(work_key, str) or _WK_RE.fullmatch(work_key) is None:
        return {"member_of": [], "canonical_of": []}
    member_of: list[dict] = []
    canonical_of: list[dict] = []
    for page in clusters(pages, policy):
        chosen = _public(page)["chosen"]
        resolved = _public(page)["resolved"]
        if chosen["canonical"] == work_key:
            canonical_of.append(page)
        elif work_key in resolved:
            member_of.append(page)
    return {"member_of": member_of, "canonical_of": canonical_of}


# ── applied（施用标记） ───────────────────────────────────────────────────
def _descendant_ids(pages_list: list[dict], root_id: str) -> set[str]:
    """root_id 的全部后代页 ID（parents 边正向下探；O(N)——不逐页算祖先闭包）。"""
    children: dict[str, list[str]] = {}
    for page in pages_list:
        pid = page.get("page_id")
        if not isinstance(pid, str) or not pid:
            continue
        for parent in page.get("parents") or ():
            children.setdefault(parent, []).append(pid)
    seen: set[str] = set()
    stack = [root_id]
    while stack:
        current = stack.pop()
        for child in children.get(current, ()):
            if child not in seen and child != root_id:
                seen.add(child)
                stack.append(child)
    return seen


def applied(pages, cluster_page: dict, policy=None) -> bool:
    """簇页是否已被施用：存在**后代页** refs 含 `page:<簇页 ID>`（spec §10）。

    现役发射点＝canonical 派工页（route 放行时随发该引用）。无可变旗——
    状态只由页集折叠；同一页集重复折叠同一结论（幂等）。
    """
    pages_list = _iter_pages(pages)
    cluster_id = cluster_page.get("page_id")
    if not isinstance(cluster_id, str) or not cluster_id:
        raise PageLedgerError("cluster_page 缺合法 page_id")
    ref = f"page:{cluster_id}"
    descendants = _descendant_ids(pages_list, cluster_id)
    for page in pages_list:
        pid = page.get("page_id")
        if pid in descendants and ref in (page.get("refs") or []):
            return True
    return False


# ── 派工路由（D 闸放行后的簇意见；D 的精确判据一字不改） ──────────────────
def route(work_key: str, pages, policy=None) -> dict:
    """派工前的簇路由读数。返回 {"verdict", "detail", "cluster_page_id", "applied"}。

    - 无簇页点名单 → pass（cluster_page_id=None）——无 cluster 页不改路由；
    - work_key 是成员（非 canonical）→ reject 指路 canonical（cluster-member）；
    - work_key 是 canonical：
        · 未 applied → pass 且带 cluster_page_id（派工页随发 page: 引用＝施用标记）；
        · 已 applied → pass 且 applied=true——不另设闸，D 精确闸照常判（在跑即 active 拒）；
    - 多份簇页点名同一 work_key 但指向不同 canonical（或同 canonical 多份异页）→
      reject 退人（并簇口径分歧，fail-closed，不猜哪份作数）；
    - 簇页读红（坏形）→ reject 退人（unknown 同口——fail-closed，不静默放行）。
    """
    empty = {"verdict": "pass", "detail": {}, "cluster_page_id": None, "applied": False}
    if not isinstance(work_key, str) or _WK_RE.fullmatch(work_key) is None:
        return empty  # 坏形不归本件管：D 精确闸对坏 work_key 自会 unknown 退人
    try:
        view = for_work(pages, work_key, policy)
    except PageLedgerError as exc:
        return {"verdict": "reject", "detail": {"reason": f"cluster 页读红（fail-closed）"
                                                          f"——退人：{exc}",
                                                 "work_key": work_key,
                                                 "status": "unknown"},
                "cluster_page_id": None, "applied": False}
    members = view["member_of"]
    canonicals = view["canonical_of"]
    if members:
        targets = {_public(page)["chosen"]["canonical"] for page in members}
        if len(targets) > 1:
            return {"verdict": "reject",
                    "detail": {"reason": "多份簇页指向不同 canonical——退人（并簇口径分歧）",
                               "work_key": work_key, "status": "unknown",
                               "canonicals": sorted(targets)},
                    "cluster_page_id": None, "applied": False}
        page = min(members, key=lambda item: str(item.get("page_id")))
        chosen = _public(page)["chosen"]
        return {"verdict": "reject",
                "detail": {"reason": f"同活已并簇（人签 cluster 页 {page['page_id']}）"
                                     f"——拒派：改派 canonical {chosen['canonical']}",
                           "work_key": work_key, "status": "cluster-member",
                           "cluster_page_id": page["page_id"],
                           "canonical": chosen["canonical"],
                           "relation": chosen["relation"],
                           "members": list(_public(page)["resolved"])},
                "cluster_page_id": page["page_id"], "applied": False}
    if canonicals:
        if len(canonicals) > 1:
            return {"verdict": "reject",
                    "detail": {"reason": f"同 canonical {work_key} 有多份簇页——退人"
                                         f"（并簇口径分歧，不猜哪份作数）",
                               "work_key": work_key, "status": "unknown",
                               "cluster_page_ids": sorted(str(p["page_id"])
                                                          for p in canonicals)},
                    "cluster_page_id": None, "applied": False}
        page = canonicals[0]
        is_applied = applied(pages, page, policy)
        chosen = _public(page)["chosen"]
        return {"verdict": "pass",
                "detail": {"work_key": work_key, "status": "cluster-canonical",
                           "cluster_page_id": page["page_id"],
                           "relation": chosen["relation"],
                           "members": list(_public(page)["resolved"]),
                           "applied": is_applied},
                "cluster_page_id": page["page_id"], "applied": is_applied}
    return empty

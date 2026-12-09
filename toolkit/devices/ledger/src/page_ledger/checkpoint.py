"""活页账 v1 检查点（checkpoint）——祖先集锚、分叉合流、单调与覆盖红单。

授权链：用户裁定 2026-12-02「台账需要优化，并行推进是常态」（活页账 v1）
→ experiments/rigs/spec-page-ledger-v1.md §9 → 本件
→ runtime/tests/test_page_ledger_manifest_checkpoint.py。

口径（spec §9）：
- 检查点页：kind=checkpoint；`parents=heads`（可多父）；`public={heads,set_root,page_count}`；
  `batch_id=batch:control`。`set_root="sr:"+sha256(canon(sorted(ancestor_page_ids)))`，
  覆盖沿 parents 可达的全部祖先页（含 heads 本身，不含检查点自身）；`page_count`＝祖先数。
- 后检查点必须把「当前检查点头」（未被别的检查点作为祖先的检查点）都包含在祖先里；
  多个检查点头即红「分叉检查点，需合并检查点」；合并检查点多父盖住两边后归一头。
- `uncovered`：`verify --require-checkpoint` 的覆盖红函数——每个非控制页必须是某个
  检查点头的祖先，未被覆盖即红（由 F 席接 CLI，本件只出判定）。
"""
from __future__ import annotations

from .canon import canonical_json, tagged_hash
from .dag import ancestors, heads as dag_heads
from .errors import PageLedgerError
from .page import build_page, validate_page

__all__ = [
    "build_checkpoint", "checkpoint_heads", "uncovered", "verify_checkpoint",
    "verify_monotonic",
]


# ── 政策件与输入读取（fail-closed） ───────────────────────────────────────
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
    return str(_page_cfg(policy).get(key, default))


def _iter_pages(pages) -> list[dict]:
    if isinstance(pages, (dict, str, bytes)) or not hasattr(pages, "__iter__"):
        raise PageLedgerError("pages 必须是页序列")
    items = list(pages)
    for page in items:
        if not isinstance(page, dict):
            raise PageLedgerError(f"页必须是对象，实得 {type(page).__name__}")
    return items


def _unique_pages(pages) -> list[dict]:
    """按 page_id 去重；同 ID 异字节即抛（判定必须以同一份页集为准）。"""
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
                raise PageLedgerError(f"同 page_id 异字节，拒绝检查点判定：{pid}")
            continue
        merged[pid] = page
    return [merged[pid] for pid in sorted(merged)]


def _checkpoint_pages(pages_list, checkpoint_kind: str) -> list[dict]:
    return [page for page in pages_list if page.get("kind") == checkpoint_kind]


# ── 检查点头与单调 ────────────────────────────────────────────────────────
def checkpoint_heads(pages, policy) -> list[str]:
    """当前检查点头：未被别的检查点作为祖先的检查点页 ID（排序）。"""
    pages_list = _unique_pages(pages)
    checkpoint_kind = _pointer(policy, "checkpoint_kind", "checkpoint")
    checkpoints = _checkpoint_pages(pages_list, checkpoint_kind)
    if not checkpoints:
        return []
    ancestor_sets = {
        page["page_id"]: ancestors(pages_list, page["page_id"])
        for page in checkpoints
    }
    result: list[str] = []
    for page in checkpoints:
        pid = page["page_id"]
        if not any(
            pid in ancestor_sets[other["page_id"]]
            for other in checkpoints
            if other["page_id"] != pid
        ):
            result.append(pid)
    return sorted(result)


def verify_monotonic(pages, policy) -> list[str]:
    """检查点单调性：存在多个检查点头 ⇒ 红「分叉检查点，需合并检查点」。"""
    heads = checkpoint_heads(pages, policy)
    if len(heads) > 1:
        return [f"分叉检查点，需合并检查点：{heads}"]
    return []


def uncovered(pages, policy) -> list[str]:
    """未被检查点覆盖的非控制页红单（`verify --require-checkpoint` 用；空＝全覆盖）。

    覆盖口径：页是某个检查点头的祖先（`ancestors` 闭包）。新页在下一张检查点之前
    未覆盖即红——这正是 require-checkpoint 要挡的口子。
    """
    pages_list = _unique_pages(pages)
    checkpoint_kind = _pointer(policy, "checkpoint_kind", "checkpoint")
    genesis_kind = _pointer(policy, "genesis_kind", "genesis")
    covered: set[str] = set()
    for head in checkpoint_heads(pages_list, policy):
        covered |= ancestors(pages_list, head)
    reds: list[str] = []
    for page in pages_list:
        pid = page["page_id"]
        kind = page.get("kind")
        if kind in (checkpoint_kind, genesis_kind):
            continue
        if pid not in covered:
            reds.append(
                f"未被检查点覆盖：{pid}（kind={kind}，batch={page.get('batch_id')}）")
    return reds


# ── 构建 ──────────────────────────────────────────────────────────────────
def build_checkpoint(*, pages, heads, by, via, ts, policy) -> dict:
    """按当前 DAG 头构建检查点；heads 必须恰为当前全部头（多父即合并检查点）。"""
    pages_list = _unique_pages(pages)
    if isinstance(heads, (str, bytes)) or not hasattr(heads, "__iter__"):
        raise PageLedgerError("heads 必须是页 ID 列表")
    raw_heads = list(heads)
    for head in raw_heads:
        if not isinstance(head, str) or not head:
            raise PageLedgerError(f"heads 含非字符串或空串元素：{head!r}")
    heads_sorted = sorted(set(raw_heads))
    if not heads_sorted:
        raise PageLedgerError("检查点必须有头（parents 不得为空）")

    current = dag_heads(pages_list)
    if set(heads_sorted) != set(current):
        raise PageLedgerError(
            f"检查点的头与当前 DAG 头不一致：给 {heads_sorted}，当前 {current}")

    pmap = {page["page_id"]: page for page in pages_list}
    missing = [head for head in heads_sorted if head not in pmap]
    if missing:
        raise PageLedgerError(f"检查点头缺失：{missing}")

    reachable: set[str] = set()
    for head in heads_sorted:
        reachable.add(head)
        reachable |= ancestors(pages_list, head)
    set_root = tagged_hash("sr", sorted(reachable))
    page_count = len(reachable)

    checkpoint_kind = _pointer(policy, "checkpoint_kind", "checkpoint")
    control_batch = _pointer(policy, "batch_control", "batch:control")
    public = {
        "heads": heads_sorted,
        "set_root": set_root,
        "page_count": page_count,
    }
    decision = {
        "heads": heads_sorted,
        "set_root": set_root,
        "page_count": page_count,
    }
    return build_page(
        kind=checkpoint_kind,
        entity_key=set_root,
        semantic_key={"set_root": set_root},
        decision=decision,
        public=public,
        commitment=None,
        content_ref=None,
        parents=heads_sorted,
        by=by,
        via=via,
        ts=ts,
        batch_id=control_batch,
        policy=policy,
    )


# ── 校验 ──────────────────────────────────────────────────────────────────
def verify_checkpoint(checkpoint, pages, policy) -> list[str]:
    """校验一张检查点页：页模型、parents=heads、set_root／page_count 重算、分叉未合。"""
    if not isinstance(checkpoint, dict):
        return ["检查点必须是对象"]
    problems: list[str] = list(validate_page(checkpoint, policy))

    checkpoint_kind = _pointer(policy, "checkpoint_kind", "checkpoint")
    control_batch = _pointer(policy, "batch_control", "batch:control")
    if checkpoint.get("kind") != checkpoint_kind:
        problems.append(
            f"kind 必须为 {checkpoint_kind!r}，实得 {checkpoint.get('kind')!r}")
    if checkpoint.get("batch_id") != control_batch:
        problems.append(
            f"检查点 batch_id 必须为 {control_batch!r}，实得 {checkpoint.get('batch_id')!r}")

    public = checkpoint.get("public")
    if not isinstance(public, dict):
        problems.append("检查点 public 必须是对象")
        return problems
    raw_heads = public.get("heads")
    if not isinstance(raw_heads, (list, tuple)):
        problems.append("public.heads 必须是列表")
        return problems
    if any(not isinstance(head, str) or not head for head in raw_heads):
        problems.append("public.heads 含非字符串或空串元素")
        return problems
    if len(set(raw_heads)) != len(raw_heads):
        problems.append("public.heads 含重复元素")
    heads = sorted(set(raw_heads))
    if not heads:
        problems.append("public.heads 不得为空")

    cp_id = checkpoint.get("page_id")
    if not isinstance(cp_id, str) or not cp_id:
        problems.append("检查点缺合法 page_id")
        return problems

    parents = checkpoint.get("parents")
    if isinstance(parents, (list, tuple)):
        if any(not isinstance(parent, str) or not parent for parent in parents):
            problems.append("检查点 parents 含非字符串或空串元素")
        elif sorted(set(parents)) != heads:
            problems.append("检查点 parents 必须与 public.heads 同集合（parents=heads）")
    else:
        problems.append("检查点 parents 必须是列表")

    try:
        pages_list = _unique_pages(pages)
    except PageLedgerError as exc:
        return problems + [str(exc)]
    pmap = {page["page_id"]: page for page in pages_list}
    for head in heads:
        if head == cp_id:
            problems.append("检查点不得以自身为父")
        elif head not in pmap:
            problems.append(f"检查点头缺失：{head}")

    reachable: set[str] = set()
    for head in heads:
        reachable.add(head)
        reachable |= ancestors(pages_list, head)
    missing_ancestors = sorted(pid for pid in reachable if pid not in pmap)
    if missing_ancestors:
        problems.append(f"检查点祖先缺失：{missing_ancestors}")

    expected_root = tagged_hash("sr", sorted(reachable))
    if public.get("set_root") != expected_root:
        problems.append(
            f"set_root 与祖先重算不符：{public.get('set_root')!r} ≠ {expected_root}")
    if public.get("page_count") != len(reachable):
        problems.append(
            f"page_count 与祖先数不符：{public.get('page_count')!r} ≠ {len(reachable)}")

    # 「后检查点必须包含当时全部检查点头」的后验口径：若本检查点仍是检查点头
    # （无别的检查点以它为祖先），则账本内所有其它检查点都必须是它的祖先；
    # 否则即分叉未合（若有后代检查点，则历史已被后续合并检查点接管，跳过本项）。
    other_checkpoints = [
        page for page in _checkpoint_pages(pages_list, checkpoint_kind)
        if page["page_id"] != cp_id
    ]
    is_checkpoint_head = True
    for other in other_checkpoints:
        if cp_id in ancestors(pages_list, other["page_id"]):
            is_checkpoint_head = False
            break
    if is_checkpoint_head:
        for other in other_checkpoints:
            other_id = other["page_id"]
            if other_id not in reachable:
                problems.append(
                    f"分叉未合：检查点未覆盖当前检查点头 {other_id}")
    return problems

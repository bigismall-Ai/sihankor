"""活页账 v1 批清单（manifest）——集合相等、后代汇合、每批恰一份。

授权链：用户裁定 2026-12-02「台账需要优化，并行推进是常态」（活页账 v1）
→ experiments/rigs/spec-page-ledger-v1.md §8 → 本件
→ runtime/tests/test_page_ledger_manifest_checkpoint.py。

口径（spec §8）：
- 清单页：kind=batch_manifest；`public={batch_id,page_count,page_ids_root}`；
  `page_ids_root="pr:"+sha256(canon(sorted(page_ids)))`，覆盖同 batch_id 除清单自身
  外的全部页；**集合相等**（以重算根＋条数判定，不是「列了的在就行」）。
- 清单必须是批内每页的后代（parents 汇合）；`page_count`＝覆盖页数。
- 每个非 `batch:control` 的 batch 恰一份清单；多份／缺份／条数或根不符 ⇒ 红；
  控制页不建清单（build 对控制批直接拒）。
- 本件只做页结构判定，不写盘、不索引；批内页集合以调用方给的页集为准。
"""
from __future__ import annotations

from collections import defaultdict

from .canon import canonical_json, tagged_hash
from .dag import ancestors
from .errors import PageLedgerError
from .page import build_page, validate_page

__all__ = ["build_manifest", "verify_manifest"]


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


def _merge_pages(pages_list) -> tuple[dict[str, dict], list[str]]:
    """合并页集：同 ID 同字节去重，同 ID 异字节记红（保留先到者）。"""
    merged: dict[str, dict] = {}
    problems: list[str] = []
    for page in pages_list:
        pid = page.get("page_id")
        if not isinstance(pid, str) or not pid:
            problems.append("页缺合法 page_id")
            continue
        if pid in merged:
            try:
                same = canonical_json(merged[pid]) == canonical_json(page)
            except (TypeError, ValueError) as exc:
                problems.append(f"页含不可规范化值：{exc}")
                continue
            if not same:
                problems.append(f"同 page_id 异字节：{pid}")
            continue
        merged[pid] = page
    return merged, problems


def _batch_or_none(page: dict, control_batch: str) -> str | None:
    batch_id = page.get("batch_id")
    if not isinstance(batch_id, str) or not batch_id.startswith("batch:"):
        return None
    if batch_id == control_batch:
        return None
    return batch_id


# ── 构建 ──────────────────────────────────────────────────────────────────
def build_manifest(*, batch_id, pages_in_batch, parents, by, via, ts,
                   policy) -> dict:
    """构建一张批清单页；覆盖页集的根与条数由本件重算，不信任调用方抄数。"""
    if not isinstance(batch_id, str) or not batch_id.startswith("batch:"):
        raise PageLedgerError(f"batch_id 必须形如 batch:<非空>：{batch_id!r}")
    if not batch_id[len("batch:"):].strip():
        raise PageLedgerError(f"batch_id 的批名不得为空：{batch_id!r}")
    control_batch = _pointer(policy, "batch_control", "batch:control")
    if batch_id == control_batch:
        raise PageLedgerError(f"控制批 {control_batch!r} 不建清单")
    manifest_kind = _pointer(policy, "manifest_kind", "batch_manifest")

    pages_list = _iter_pages(pages_in_batch)
    batch_page_ids: list[str] = []
    for page in pages_list:
        pid = page.get("page_id")
        if not isinstance(pid, str) or not pid:
            raise PageLedgerError("批内页缺合法 page_id")
        page_batch = page.get("batch_id")
        if page_batch != batch_id:
            raise PageLedgerError(
                f"批外页混入：{pid} 的 batch_id={page_batch!r}，应为 {batch_id!r}")
        if page.get("kind") == manifest_kind:
            # 清单自身不计入自己的覆盖面（重建/第二份清单时同样口径）。
            continue
        batch_page_ids.append(pid)
    ids = sorted(set(batch_page_ids))
    page_count = len(ids)
    page_ids_root = tagged_hash("pr", ids)

    public = {
        "batch_id": batch_id,
        "page_count": page_count,
        "page_ids_root": page_ids_root,
    }
    decision = {
        "page_count": page_count,
        "page_ids_root": page_ids_root,
    }
    return build_page(
        kind=manifest_kind,
        entity_key=batch_id,
        semantic_key={"batch_id": batch_id},
        decision=decision,
        public=public,
        commitment=None,
        content_ref=None,
        parents=parents,
        by=by,
        via=via,
        ts=ts,
        batch_id=batch_id,
        policy=policy,
    )


# ── 校验 ──────────────────────────────────────────────────────────────────
def verify_manifest(manifest, pages, policy, *, pending_batches=()) -> list[str]:
    """校验清单页本身及其所在账本的批清单面；返回红单（空＝过）。

    检查面：页模型合规、kind／batch 一致、每非控制批恰一份清单、根与条数按实有页集
    重算相等、清单是批内每页后代（parents 汇合）、父指针存在。

    pending_batches（v2 波三 F 在途批口径，spec §9）：在途批（已开未收口：批内
    无终局事件、无清单）的批号集合——普查对这些批免点「缺清单」（判 pending／
    过期是 cli verify 全账面的职责，过期的点名带阈值读数，不落「缺清单」文案）。
    缺省 ()＝逐字 v1 行为（close_batch 预验与既有考题不受影响）；已收口批的
    「恰一份清单＋集合相等＋后代汇合」不因本参弱化——在途批本无清单可验。
    """
    if not isinstance(manifest, dict):
        return ["清单必须是对象"]
    problems: list[str] = list(validate_page(manifest, policy))

    manifest_kind = _pointer(policy, "manifest_kind", "batch_manifest")
    control_batch = _pointer(policy, "batch_control", "batch:control")
    if manifest.get("kind") != manifest_kind:
        problems.append(
            f"kind 必须为 {manifest_kind!r}，实得 {manifest.get('kind')!r}")
    mid = manifest.get("page_id")
    if not isinstance(mid, str) or not mid:
        problems.append("清单缺合法 page_id")
        return problems

    try:
        base_pages = _iter_pages(pages)
    except PageLedgerError as exc:
        return problems + [str(exc)]
    ledger, merge_problems = _merge_pages(base_pages + [manifest])
    problems.extend(merge_problems)

    public = manifest.get("public")
    if not isinstance(public, dict):
        problems.append("清单 public 必须是对象")
        return problems
    page_batch = manifest.get("batch_id")
    if public.get("batch_id") != page_batch:
        problems.append(
            f"清单 public.batch_id={public.get('batch_id')!r} 与页 batch_id="
            f"{page_batch!r} 不一致")

    # 每非控制批恰一份清单（账本里出现过的批都要点名）。
    batches: set[str] = set()
    manifests_by_batch: dict[str, list[dict]] = defaultdict(list)
    for page in ledger.values():
        batch = _batch_or_none(page, control_batch)
        if batch is None:
            continue
        batches.add(batch)
        if page.get("kind") == manifest_kind:
            manifests_by_batch[batch].append(page)
    pending = set(pending_batches or ())
    for batch in sorted(batches):
        found = manifests_by_batch.get(batch, [])
        if not found:
            if batch in pending:
                continue  # 在途批：cli 全账面判 pending／过期，普查不点「缺清单」
            problems.append(f"批 {batch} 缺清单")
        elif len(found) > 1:
            problems.append(
                f"批 {batch} 多份清单：{sorted(page['page_id'] for page in found)}")

    # 根／条数／后代：只对恰一份的批做（多份歧义已红）。
    for batch in sorted(manifests_by_batch):
        found = manifests_by_batch[batch]
        if len(found) != 1:
            continue
        candidate = found[0]
        candidate_id = candidate.get("page_id")
        if not isinstance(candidate_id, str) or not candidate_id:
            problems.append(f"批 {batch} 的清单缺合法 page_id")
            continue
        candidate_public = candidate.get("public")
        if not isinstance(candidate_public, dict):
            problems.append(f"批 {batch} 的清单 public 不是对象")
            continue
        covered_ids = sorted(
            page["page_id"] for page in ledger.values()
            if page.get("batch_id") == batch and page.get("page_id") != candidate_id
        )
        expected_root = tagged_hash("pr", covered_ids)
        expected_count = len(covered_ids)
        if candidate_public.get("page_ids_root") != expected_root:
            problems.append(
                f"批 {batch} 清单根不符：{candidate_public.get('page_ids_root')!r}"
                f" ≠ 按实有页重算 {expected_root}")
        if candidate_public.get("page_count") != expected_count:
            problems.append(
                f"批 {batch} 清单条数不符：{candidate_public.get('page_count')!r}"
                f" ≠ 实有页数 {expected_count}")
        raw_parents = candidate.get("parents")
        if isinstance(raw_parents, (list, tuple)):
            for parent in raw_parents:
                if isinstance(parent, str) and parent and parent not in ledger:
                    problems.append(f"批 {batch} 清单父缺失：{parent}")
        candidate_ancestors = ancestors(list(ledger.values()), candidate_id)
        for pid in covered_ids:
            if pid not in candidate_ancestors:
                problems.append(
                    f"批 {batch} 清单不是页 {pid} 的后代（parents 未汇合）")
    return problems

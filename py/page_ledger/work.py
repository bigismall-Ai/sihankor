"""活页账 v1 工作号（work）——精确／规范判同、派工与结果折叠状态。

授权链：用户裁定 2026-12-02「台账需要优化，并行推进是常态」（活页账 v1）
→ experiments/rigs/spec-page-ledger-v1.md §8 → 本件
→ runtime/tests/test_page_ledger_work.py。

口径（spec §3.2／§8）：
- normalize：NFKC ＋ casefold ＋ 空白折叠 ＋ 尾标点剥离（Unicode 标点类 P*）。
- work_key = "wk:" + sha256(canon({"v":"wk-v1","intent_id":...,"goal":norm(goal),
  "action":norm(action)}))；v1 只做精确／规范判同，不做语义层。
- work_status 按 work_dispatch／work_result 折叠：
    none     无该 work_key 的派工／结果页；
    active   仅派工（含多个同 fence active）；
    done     有结果（同时存在未被结果收口的 active 时仍按 spec 字面记 done）；
    conflict 多个 active 并发且 fence 不同，或并发结果 outcome 不同；
    unknown  入参 work_key 坏形，或相关页不过页模型（坏形）。
"""
from __future__ import annotations

import re
import unicodedata

from .canon import canonical_json, tagged_hash
from .dag import ancestors
from .errors import PageLedgerError
from .page import validate_page

__all__ = ["normalize", "work_key", "work_status"]

WORK_KINDS: tuple[str, ...] = ("work_dispatch", "work_result")
WORK_KEY_VERSION = "wk-v1"
_WK_RE = re.compile(r"wk:[0-9a-f]{64}")
_WS_RE = re.compile(r"\s+")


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


# ── 规范化与工作号 ────────────────────────────────────────────────────────
def normalize(text: str) -> str:
    """NFKC → casefold → 空白折叠 → 尾标点剥离；返回规范形（可能为空串）。"""
    if not isinstance(text, str):
        raise PageLedgerError(f"normalize 只接受字符串，实得 {type(text).__name__}")
    value = unicodedata.normalize("NFKC", text).casefold()
    value = _WS_RE.sub(" ", value).strip()
    while value and (
        value[-1].isspace() or unicodedata.category(value[-1]).startswith("P")
    ):
        value = value[:-1]
    return value


def work_key(intent_id: str, goal: str, action: str) -> str:
    """work_key = "wk:" + sha256(canon({"v":"wk-v1",intent_id,goal,action}))。"""
    if not isinstance(intent_id, str) or not intent_id:
        raise PageLedgerError("intent_id 必须是非空字符串")
    if not isinstance(goal, str):
        raise PageLedgerError("goal 必须是字符串")
    if not isinstance(action, str):
        raise PageLedgerError("action 必须是字符串")
    return tagged_hash("wk", {
        "v": WORK_KEY_VERSION,
        "intent_id": intent_id,
        "goal": normalize(goal),
        "action": normalize(action),
    })


# ── 状态折叠 ──────────────────────────────────────────────────────────────
def _concurrent(ancestor_sets: dict[str, set[str]], a_id: str, b_id: str) -> bool:
    return a_id != b_id and b_id not in ancestor_sets[a_id] and a_id not in ancestor_sets[b_id]


def work_status(pages, work_key: str, policy) -> str:
    """按 work_dispatch／work_result 折叠出 none／active／done／conflict／unknown。"""
    if not isinstance(work_key, str) or _WK_RE.fullmatch(work_key) is None:
        return "unknown"
    pages_all = _iter_pages(pages)

    relevant: list[dict] = []
    for page in pages_all:
        if page.get("kind") not in WORK_KINDS:
            continue
        if _public(page).get("work_key") == work_key:
            relevant.append(page)
    if not relevant:
        return "none"
    for page in relevant:
        if validate_page(page, policy):
            return "unknown"

    dispatches = [page for page in relevant if page.get("kind") == "work_dispatch"]
    results = [page for page in relevant if page.get("kind") == "work_result"]
    for page in dispatches:
        if not isinstance(_public(page).get("status"), str):
            return "unknown"
    for page in results:
        if not isinstance(_public(page).get("outcome"), str):
            return "unknown"

    try:
        ancestor_sets = {
            page["page_id"]: ancestors(pages_all, page["page_id"])
            for page in relevant
        }
    except PageLedgerError:
        return "unknown"

    active = [
        page for page in dispatches
        if _public(page).get("status").casefold() == "active"
    ]
    for i in range(len(active)):
        for j in range(i + 1, len(active)):
            a, b = active[i], active[j]
            if not _concurrent(ancestor_sets, a["page_id"], b["page_id"]):
                continue
            if canonical_json(_public(a).get("fence")) != canonical_json(_public(b).get("fence")):
                return "conflict"
    for i in range(len(results)):
        for j in range(i + 1, len(results)):
            a, b = results[i], results[j]
            if not _concurrent(ancestor_sets, a["page_id"], b["page_id"]):
                continue
            if _public(a).get("outcome") != _public(b).get("outcome"):
                return "conflict"

    if results:
        return "done"
    # 走到这里必是「仅派工」（relevant 非空且无结果）。
    return "active"

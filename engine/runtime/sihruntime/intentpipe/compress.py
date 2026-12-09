"""树压成上下文小节文本：≤600 token，格式固定，超限从叶子开始丢。

计量口径与 `context.section_tokens` 完全一致（ceil(字数/4)，est:chars4@1），
不另起一套估算器——否则「小节里 600」与「预算里 600」会是两个 600。

固定格式（样例）：

    （已压缩，原 120 节点）        ← 仅压缩时出现
    intent-tree: 修登录超时（#root）
    - 定位原因（#a）〔枝〕
      - 看日志（#a1）〔叶〕

规则：
  一 根标题一行（`intent-tree: <title>（#<id>）`），其余每节点一行，叶子带〔叶〕；
  二 超预算时**从最深一层的节点整棵丢起**，根与一级节点不主动丢；
  三 丢过就在文本头标 `（已压缩，原 N 节点）`（N＝压缩前节点数）；
  四 极端情况（一级节点本身就撑爆）依次降级：先截标题，再从末位丢一级子树，
     最后硬截断——**任何输入都必须落回 ≤budget token**，不把超限文本交给装配器。
"""
from __future__ import annotations

from ..context import section_tokens
from .contract import ContractError, check_tree

BUDGET_TOKENS = 600
HEADER_PREFIX = "intent-tree: "
LEAF_MARK = "〔叶〕"
BRANCH_MARK = "〔枝〕"
TITLE_CAP = 40          # 单节点标题上限（只在压缩降级时截）
MIN_TITLE_CAP = 8
COMPRESSED_FMT = "（已压缩，原 {n} 节点）"


def _label(node: dict) -> str:
    return LEAF_MARK if node["leaf"] else BRANCH_MARK


def _line(node: dict, depth: int, title_cap: int = 0) -> str:
    title = node["title"]
    if title_cap and len(title) > title_cap:
        title = title[: max(1, title_cap - 1)] + "…"
    indent = "  " * max(0, depth - 1)
    return f"{indent}- {title}（#{node['id']}）{_label(node)}"


def render(tree, keep: set[str] | None = None, title_cap: int = 0) -> str:
    """按固定格式渲染（keep=None 全量）；行序＝从根深度优先、同级按 edges 顺序。"""
    info = check_tree(tree)
    kids, depth = info["children"], info["depth"]
    if keep is None:
        keep = set(info["order"])
    root = info["root"]
    root_node = info["nodes_by_id"][root]
    lines = [f"{HEADER_PREFIX}{root_node['title']}（#{root}）"]
    stack = [(root, 0)]
    while stack:
        nid, d = stack.pop()
        if nid != root and nid in keep:
            lines.append(_line(info["nodes_by_id"][nid], d, title_cap))
        for child in reversed(kids[nid]):
            if child in keep:
                stack.append((child, d + 1))
    return "\n".join(lines)


def compress_tree(tree, budget: int = BUDGET_TOKENS) -> dict:
    """压缩并渲染；返回 {ok,text,tokens,nodes,dropped,original_nodes,compressed}。"""
    if isinstance(budget, bool) or not isinstance(budget, int) or budget <= 0:
        return {"ok": False, "reason": "bad_input", "text": "",
                "tokens": 0, "nodes": 0, "dropped": [], "original_nodes": 0,
                "compressed": False,
                "errors": [{"code": "bad_input", "detail": "budget 须为正整数"}]}
    try:
        info = check_tree(tree)
    except ContractError as exc:
        return {"ok": False, "reason": exc.reason, "text": "", "tokens": 0,
                "nodes": 0, "dropped": [], "original_nodes": 0,
                "compressed": False,
                "errors": [{"code": exc.reason, "detail": exc.detail}]}

    order, kids, depth = info["order"], info["children"], info["depth"]
    root = info["root"]
    original_nodes = len(order)
    dropped: list[str] = []
    keep = set(order)
    title_cap = 0

    def drop_subtree(nid: str) -> None:
        stack = [nid]
        while stack:
            cur = stack.pop()
            if cur not in keep:
                continue
            keep.discard(cur)
            dropped.append(cur)
            stack.extend(kids[cur])

    def tokens_of() -> int:
        # 头标也算进小节：压过就有 `（已压缩，原 N 节点）` 那一行。
        head = section_tokens(COMPRESSED_FMT.format(n=original_nodes)) if dropped else 0
        return head + section_tokens(render(tree, keep, title_cap))

    # 一 从最深一层整棵丢起；根与一级（depth<=1）不主动丢。
    while tokens_of() > budget:
        candidates = [nid for nid in order if nid in keep and depth[nid] >= 2]
        if not candidates:
            break
        deepest = max(depth[nid] for nid in candidates)
        drop_subtree([nid for nid in candidates if depth[nid] == deepest][-1])

    # 二 只剩根与一级仍超：截标题（格式不变，只缩字）。
    if tokens_of() > budget:
        for cap in (TITLE_CAP, 20, 10, MIN_TITLE_CAP):
            title_cap = cap
            if tokens_of() <= budget:
                break

    # 三 还超：从末位丢一级子树（极端让步，但必须落回预算内）。
    if tokens_of() > budget:
        level1 = [nid for nid in order if depth[nid] == 1 and nid in keep]
        for nid in reversed(level1):
            if tokens_of() <= budget:
                break
            drop_subtree(nid)

    return _finish(tree, keep, dropped, original_nodes, title_cap, budget)


def _finish(tree, keep: set[str], dropped: list[str], original_nodes: int,
            title_cap: int, budget: int) -> dict:
    text = render(tree, keep, title_cap)
    if dropped:
        text = COMPRESSED_FMT.format(n=original_nodes) + "\n" + text
    tokens = section_tokens(text)
    # 四 兜底硬截断：已无可丢时也必须 ≤budget（超出即违约，不许交出去）。
    if tokens > budget:
        allowed = budget * 4
        text = text[: max(1, allowed - 1)] + "…"
        tokens = section_tokens(text)
    return {
        "ok": True,
        "text": text,
        "tokens": tokens,
        "nodes": len(keep),
        "dropped": dropped,
        "original_nodes": original_nodes,
        "compressed": bool(dropped),
    }

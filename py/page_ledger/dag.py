"""活页账 v1 父指针 DAG（dag）——祖先闭包、头、结构校验与账本并集。

授权链：用户裁定 2026-12-02「台账需要优化，并行推进是常态」（活页账 v1）
→ experiments/rigs/spec-page-ledger-v1.md §6 → 本件
→ runtime/tests/test_page_ledger_dag.py。

口径（spec §6）：
- 祖先只看 `parents` 边；`derived_from／attests／supersedes／resolves／rerun_of`
  不参与头计算（这五个字段只做引用存在性与无环校验，见 validate）。
- `heads`＝未被任何页的 `parents` 引用的页（genesis、检查点、清单等控制页同在 DAG 内）。
- `validate`：父缺失、环、非 genesis 空父，另按 spec §6 查五个页引用字段的存在性与无环；
  返回红单（空＝过）。
- `union`：按 `page_id` 并集；同 ID 异字节（规范形不同）即抛，绝不静默择一。
- 「写新页时多头未显式给父即拒」的写入闸归 writer（F 席）：本件只出「头与祖先」事实，
  不另立写入规则。
"""
from __future__ import annotations

from collections import deque

from .canon import canonical_json
from .errors import PageLedgerError

__all__ = ["ancestors", "heads", "is_ancestor", "parents", "union", "validate"]

# 只做引用存在性／无环校验的页引用字段（不参与 head 计算；spec §6）。
_REF_FIELDS: tuple[str, ...] = (
    "derived_from", "attests", "supersedes", "resolves", "rerun_of",
)


# ── 输入归一（fail-closed） ───────────────────────────────────────────────
def _iter_pages(pages) -> list:
    """把页序列材料化为列表；单页／字符串不算序列（防误用）。"""
    if isinstance(pages, (dict, str, bytes)) or not hasattr(pages, "__iter__"):
        raise PageLedgerError("pages 必须是页序列（不是单个页、字符串或非可迭代对象）")
    try:
        return list(pages)
    except TypeError as exc:  # pragma: no cover - hasattr 已挡大多数坏形
        raise PageLedgerError(f"pages 不是可迭代的页序列：{exc}") from exc


def _require_page(page) -> dict:
    if not isinstance(page, dict):
        raise PageLedgerError(f"页必须是对象，实得 {type(page).__name__}")
    return page


def _page_id(page) -> str:
    pid = _require_page(page).get("page_id")
    if not isinstance(pid, str) or not pid:
        raise PageLedgerError("页缺合法 page_id")
    return pid


def _same_page(a: dict, b: dict) -> bool:
    """同 page_id 的两页是否同字节（页文件内容＝canon(full_page)，以规范形比对）。"""
    try:
        return canonical_json(a) == canonical_json(b)
    except (TypeError, ValueError) as exc:
        raise PageLedgerError(f"页含不可规范化值：{exc}") from exc


def _unique_map(pages_list) -> dict[str, dict]:
    """page_id → 页；同 ID 异字节即抛，同字节重复只留一份。"""
    merged: dict[str, dict] = {}
    for page in pages_list:
        pid = _page_id(page)
        if pid in merged:
            if not _same_page(merged[pid], page):
                raise PageLedgerError(f"同 page_id 异字节，拒绝合并：{pid}")
            continue
        merged[pid] = page
    return merged


# ── 基本事实 ──────────────────────────────────────────────────────────────
def parents(page: dict) -> list[str]:
    """取页的父指针列表（原样，不排序；页模型保证已排序去重）。"""
    page = _require_page(page)
    value = page.get("parents", [])
    if not isinstance(value, (list, tuple)):
        raise PageLedgerError("parents 必须是字符串列表")
    out: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item:
            raise PageLedgerError(f"parents 含非字符串或空串元素：{item!r}")
        out.append(item)
    return out


def ancestors(pages, page_id: str) -> set[str]:
    """沿 parents 边可达的全部祖先 ID（不含自身；缺失父 ID 照计，父缺失另由 validate 红）。

    环上安全：visited 集保证终止，且不把自身回环算作自己的祖先。
    """
    if not isinstance(page_id, str) or not page_id:
        raise PageLedgerError("page_id 必须是非空字符串")
    pmap = _unique_map(_iter_pages(pages))
    root = pmap.get(page_id)
    if root is None:
        return set()
    seen: set[str] = set()
    stack = parents(root)
    while stack:
        pid = stack.pop()
        if pid == page_id or pid in seen:
            continue
        seen.add(pid)
        node = pmap.get(pid)
        if node is not None:
            stack.extend(parents(node))
    return seen


def is_ancestor(pages, ancestor_id: str, page_id: str) -> bool:
    """ancestor_id 是否 page_id 的祖先；同页不自认祖先（自身不算祖先）。"""
    if not isinstance(ancestor_id, str) or not ancestor_id:
        raise PageLedgerError("ancestor_id 必须是非空字符串")
    if not isinstance(page_id, str) or not page_id:
        raise PageLedgerError("page_id 必须是非空字符串")
    if ancestor_id == page_id:
        return False
    return ancestor_id in ancestors(pages, page_id)


def heads(pages) -> list[str]:
    """当前头：未被任何页的 parents 引用的页 ID（只看 parents 边）。"""
    pmap = _unique_map(_iter_pages(pages))
    referenced: set[str] = set()
    for page in pmap.values():
        referenced.update(parents(page))
    return sorted(pid for pid in pmap if pid not in referenced)


# ── 结构校验 ──────────────────────────────────────────────────────────────
def _out_refs(page: dict) -> list[str]:
    """parents ＋ 五个页引用字段的出边（只取合法字符串元素；坏形归页模型校验）。"""
    edges: list[str] = list(parents(page))
    for field in _REF_FIELDS:
        if field not in page:
            continue
        value = page[field]
        if isinstance(value, str):
            if value:
                edges.append(value)
        elif isinstance(value, (list, tuple)):
            edges.extend(item for item in value if isinstance(item, str) and item)
    return edges


def _nodes_in_cycles(graph: dict[str, set[str]]) -> list[str]:
    """Kahn 拓扑剥离；剩下的节点＝处在环上或依赖环的节点（确定性排序）。"""
    indegree = {node: 0 for node in graph}
    for node, targets in graph.items():
        for target in targets:
            indegree[target] += 1
    queue = deque(sorted(node for node, degree in indegree.items() if degree == 0))
    while queue:
        node = queue.popleft()
        for target in graph[node]:
            indegree[target] -= 1
            if indegree[target] == 0:
                queue.append(target)
    return sorted(node for node, degree in indegree.items() if degree > 0)


def validate(pages) -> list[str]:
    """父缺失／环／非 genesis 空父，外加五个页引用字段的存在性与无环校验。

    返回红单（空＝过）。页体自身的字段闭集／ID 重算归 page.validate_page，不在此件。
    """
    problems: list[str] = []
    try:
        items = _iter_pages(pages)
    except PageLedgerError as exc:
        return [str(exc)]

    pmap: dict[str, dict] = {}
    for index, page in enumerate(items):
        if not isinstance(page, dict):
            problems.append(f"第 {index} 页不是对象")
            continue
        pid = page.get("page_id")
        if not isinstance(pid, str) or not pid:
            problems.append(f"第 {index} 页缺合法 page_id")
            continue
        if pid in pmap:
            try:
                same = _same_page(pmap[pid], page)
            except PageLedgerError as exc:
                problems.append(str(exc))
                continue
            if not same:
                problems.append(f"同 page_id 异字节：{pid}")
            continue
        pmap[pid] = page

    id_set = set(pmap)
    graph: dict[str, set[str]] = {pid: set() for pid in pmap}
    for pid in sorted(pmap):
        page = pmap[pid]
        edges: list[str] = []
        raw_parents = page.get("parents", [])
        if not isinstance(raw_parents, (list, tuple)):
            problems.append(f"parents 不是列表：{pid}")
        else:
            plist = [p for p in raw_parents if isinstance(p, str) and p]
            edges.extend(plist)
            kind = page.get("kind")
            if kind != "genesis" and not plist:
                problems.append(f"非 genesis 空父：{pid}")
            for parent in plist:
                if parent not in id_set:
                    problems.append(f"父缺失：{pid} 引用不存在的父 {parent}")
        for field in _REF_FIELDS:
            if field not in page:
                continue
            value = page[field]
            if isinstance(value, str):
                refs = [value] if value else []
            elif isinstance(value, (list, tuple)):
                refs = [item for item in value if isinstance(item, str) and item]
            else:
                continue
            edges.extend(refs)
            for ref in refs:
                if ref not in id_set:
                    problems.append(f"引用缺失：{pid} 的 {field} 引用不存在的页 {ref}")
        for ref in edges:
            if ref in pmap:
                graph[pid].add(ref)

    cyclic = _nodes_in_cycles(graph)
    if cyclic:
        problems.append("环：" + "、".join(cyclic))
    return problems


# ── 离线并集 ──────────────────────────────────────────────────────────────
def union(a, b) -> list[dict]:
    """按 page_id 并集两份页序列；同 ID 同字节去重，同 ID 异字节即抛（不静默择一）。

    返回按 page_id 字典序排列的页列表（确定性，供两库离线并集与对表）。
    """
    merged: dict[str, dict] = {}
    for side in (a, b):
        for page in _iter_pages(side):
            page = _require_page(page)
            pid = _page_id(page)
            previous = merged.get(pid)
            if previous is not None:
                if not _same_page(previous, page):
                    raise PageLedgerError(f"同 page_id 异字节，拒绝并集：{pid}")
                continue
            merged[pid] = page
    return [merged[pid] for pid in sorted(merged)]

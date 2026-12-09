"""结构指标：树「好不好」的可复算读数（纯标准库、零外部 import、零子进程）。

三指标（M3 口径）：

    node_count     节点数＝`len(tree.nodes)`。过拆/漏拆的最朴素读数。
    fragmentation  粒度＝节点数 / 一级分支数（根的直系子节点数）。
                   公式：fragmentation = |nodes| / |children(root)|
                   人话：平均每条主干被拆成多少个节点；越大＝越碎。
                   **退化边界**：一级分支为 0（单节点树）时**公式无定义**，本件按
                   「没有发生拆解」记 0.0，并在返回值与注释里写明；这不是拿 0 冒充
                   未知——空树／未知输入一律抛 `MetricsError`，不返回数。
    edge_f1        边 F1（对银标树）：边集合定义＝`父 id → 子 id`（有序二元组）。
                   P＝|候选∩银标| / |候选|，R＝|候选∩银标| / |银标|，
                   F1＝2PR/(P+R)。空边集口径：两侧都空 → P=R=F1=1（同形）；
                   仅候选空 → P=1、R=0；仅银标空 → P=0、R=1（分母口径写死在下方）。

输入输出都过 `tree.py` 的模型：入参可给 `Tree` 或契约树 dict（走 `Tree.from_dict`
校验后现算），出参一律纯 dict／float／int，可直接进 `readings` 与 JSON。

未知或空树（None、非树对象、`nodes` 为空）→ `MetricsError`（带 `reason`），
绝不返回 0 冒充「健康的空树」——空树不是一个可评测的结构。

银标树来源：`assets/silver/*.json`（源件逐字节切片，出处见
`assets/ASSETS-PROVENANCE.md`）；`silver_tree()` 把银标案的 `groups`／`points`
机械展开成 `Tree`，只发生在内存，不写回资产。
"""
from __future__ import annotations

from .tree import Tree, TreeError


class MetricsError(ValueError):
    """指标算不出：带 `reason`（本件闭集）与一句人话 `detail`。"""

    def __init__(self, reason: str, detail: str):
        super().__init__(f"{reason}: {detail}")
        self.reason = reason
        self.detail = detail


EDGE_KEYS = ("id", "title")


def as_tree(tree) -> Tree:
    """收口成 `Tree`：`Tree` 原样（只核非空）；dict 过 `Tree.from_dict`；其余即错。"""
    if isinstance(tree, Tree):
        if not tree.nodes:
            raise MetricsError("empty_tree", "树为空（nodes=0），不可评测")
        return tree
    if isinstance(tree, dict):
        if not tree:
            raise MetricsError("empty_tree", "树为空（空对象），不可评测")
        nodes = tree.get("nodes")
        if isinstance(nodes, list) and not nodes:
            raise MetricsError("empty_tree", "树为空（nodes=[]），不可评测")
        try:
            return Tree.from_dict(tree)
        except TreeError as exc:
            raise MetricsError("structure_invalid", exc.detail) from exc
    raise MetricsError(
        "unknown_tree",
        f"不认识的树输入：{type(tree).__name__}（只收 Tree 或契约树 dict）")


def node_count(tree) -> int:
    """节点数。"""
    return len(as_tree(tree).nodes)


def branch_count(tree) -> int:
    """一级分支数＝根的直系子节点数（单节点树为 0）。"""
    t = as_tree(tree)
    return len(t.children_of(t.root_id))


def fragmentation(tree) -> float:
    """粒度＝节点数／一级分支数；单节点树（无分支）按定义记 0.0。"""
    t = as_tree(tree)
    branches = len(t.children_of(t.root_id))
    if branches == 0:
        # 退化：没有一级分支就没有「每条主干拆成几份」可言；记 0.0（未拆解）。
        return 0.0
    return len(t.nodes) / branches


def max_depth(tree) -> int:
    """最大深度（根＝0，与 `contract.check_tree` 的 depth 同口径）。"""
    t = as_tree(tree)
    return max(len(t.ancestors_of(nid)) for nid in t.nodes)


def leaf_count(tree) -> int:
    """叶子数（`leaf=true` 的节点数）。"""
    t = as_tree(tree)
    return sum(1 for node in t.nodes.values() if node.leaf)


def edge_set(tree, key: str = "id") -> set[tuple[str, str]]:
    """边集合＝`{(父, 子)}`；`key="title"` 时两端换成标题（跨树对表用）。"""
    t = as_tree(tree)
    if key not in EDGE_KEYS:
        raise MetricsError("bad_key", f"边对齐键只收 {'/'.join(EDGE_KEYS)}，实得 {key!r}")
    if key == "id":
        return {(src, dst) for src, dst in t.edges}
    return {(t.nodes[src].title.strip(), t.nodes[dst].title.strip())
            for src, dst in t.edges}


def edge_f1(tree, silver, *, key: str = "id") -> dict:
    """候选树 vs 银标树的边 P/R/F1（边＝父→子）。

    `key="id"` 是按 id 对齐（默认，M3 spec 口径）；`key="title"` 按去掉首尾空白的
    标题对齐（跨树对表用：产物树与银标树的 id 命名空间不同，标题才是共同身份）。
    空边集口径写死在 `_pr`：两侧都空→1/1/1；仅一侧空→空侧精确率/召回率记 1、另一侧 0。
    """
    cand = edge_set(tree, key)
    gold = edge_set(silver, key)
    common = cand & gold
    precision, recall = _pr(len(cand), len(gold), len(common))
    if precision + recall == 0:
        f1 = 0.0
    else:
        f1 = 2 * precision * recall / (precision + recall)
    return {
        "P": precision,
        "R": recall,
        "F1": f1,
        "n_candidate": len(cand),
        "n_silver": len(gold),
        "n_common": len(common),
        "key": key,
    }


def _pr(n_cand: int, n_gold: int, n_common: int) -> tuple[float, float]:
    """分母口径：候选空→精确率记 1（没多报）；银标空→召回率记 1（没漏报）。"""
    precision = (n_common / n_cand) if n_cand else 1.0
    recall = (n_common / n_gold) if n_gold else 1.0
    return precision, recall


def tree_metrics(tree) -> dict:
    """一次性出全部结构读数（readings.metrics 的载荷）。"""
    t = as_tree(tree)
    branches = len(t.children_of(t.root_id))
    return {
        "nodes": len(t.nodes),
        "edges": len(t.edges),
        "branches": branches,
        "leaves": sum(1 for node in t.nodes.values() if node.leaf),
        "depth": max(len(t.ancestors_of(nid)) for nid in t.nodes),
        "fragmentation": (len(t.nodes) / branches) if branches else 0.0,
        "tree_sha16": t.tree_sha(),
    }


def silver_tree(case: dict) -> Tree:
    """银标案（`{id, groups:[{label, points, children?}]}`）→ `Tree`（内存派生）。

    id 规则：根 `root`；顶层组 `g1..gN`；子组 `g1.1..`；要点 `g1.p1..`（均按源序）。
    标题＝组 `label`／要点原文（逐字不改）。派生完即过 `tree.py` 校验（坏形即错）。
    """
    if not isinstance(case, dict):
        raise MetricsError("bad_silver", f"银标案须为对象，实得 {type(case).__name__}")
    groups = case.get("groups")
    if not isinstance(groups, list) or not groups:
        raise MetricsError("bad_silver", "银标案缺非空 groups")

    t = Tree(root_id="root")
    t.add_node("root", "root", leaf=False)

    def walk(rows, parent, prefix):
        for i, group in enumerate(rows, start=1):
            gid = f"{prefix}{i}"
            label = group.get("label") if isinstance(group, dict) else None
            if not isinstance(label, str) or not label.strip():
                raise MetricsError("bad_silver", f"组 {gid} 缺 label")
            points = group.get("points") or []
            children = group.get("children") or []
            if not isinstance(points, list) or not isinstance(children, list):
                raise MetricsError("bad_silver", f"组 {gid} 的 points/children 须为列表")
            t.add_node(gid, label, leaf=not points and not children)
            t.add_edge(parent, gid)
            for j, point in enumerate(points, start=1):
                if not isinstance(point, str) or not point.strip():
                    raise MetricsError("bad_silver", f"组 {gid} 的要点 {j} 须为非空字符串")
                pid = f"{gid}.p{j}"
                t.add_node(pid, point, leaf=True)
                t.add_edge(gid, pid)
            walk(children, gid, f"{gid}.")

    walk(groups, "root", "g")
    t.validate()
    return t


__all__ = [
    "MetricsError", "EDGE_KEYS", "as_tree", "node_count", "branch_count",
    "fragmentation", "max_depth", "leaf_count", "edge_set", "edge_f1",
    "tree_metrics", "silver_tree",
]

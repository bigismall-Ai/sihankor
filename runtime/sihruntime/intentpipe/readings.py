"""读数装配：一次运行的结果（树、调用数、token、耗时）→ `readings` 字典。

字段与 `contract.py` 对齐（契约只要求 `readings` 是对象，并默认补 `tree_sha16`／
`nodes`；本件把这两个键**显式**算好，值同 `contract.tree_sha16`／`len(nodes)`），
其余键是本管线的运行账：

    nodes        节点数（契约默认键，值＝len(tree["nodes"])）
    edges        边数（顶层键，供 `intent.compiled` 等记账面直读）
    branches     一级分支数（根的直接子节点数）
    depth        最大深度（根＝0，与 `metrics` 同值）
    tree_sha16   树指纹（契约默认键，值＝contract.tree_sha16(tree)，16 位）
    calls        调模型次数（上游填卡累计，含重试）
    tokens       token 用量（上游累计）
    elapsed_ms   本单耗时（毫秒，可选；不传即不出键）
    metrics      结构指标块（metrics.tree_metrics：nodes/edges/branches/leaves/
                 depth/fragmentation/tree_sha16）
    silver_id    对表银标案号（未对表＝None）
    edge_f1      边 P/R/F1（未对表＝None；边定义＝父→子，跨树按标题对齐）

「与银标对表」＝传入银标案（`{id, groups, ...}`，来自 `assets/silver/*.json`）或
银标 `Tree`／契约树 dict；本件调 `metrics.edge_f1` 出 P/R/F1，并回填 `silver_id`。
判据（指标公式、银标快照口径）只在 `metrics.py` 与 `assets/ASSETS-PROVENANCE.md`，
本件不另立。

失败关闭：树为空／未知 → `MetricsError`（经 `metrics.as_tree`），不编读数。
"""
from __future__ import annotations

from . import metrics
from .contract import tree_sha16


def _silver_tree(silver, silver_id):
    """银标入参归一：案 dict（有 groups）→ 派生树；树／契约树 dict → 原样收口。"""
    if isinstance(silver, dict) and "groups" in silver:
        case = silver
        if silver_id is None:
            sid = case.get("id")
            silver_id = sid if isinstance(sid, str) and sid.strip() else None
        return metrics.silver_tree(case), silver_id
    return metrics.as_tree(silver), silver_id


def assemble(tree, *, calls: int = 0, tokens: int = 0,
             elapsed_ms: int | None = None, silver=None,
             silver_id: str | None = None) -> dict:
    """一次运行 → readings（结构指标＋token/calls/耗时＋银标对表）。"""
    t = metrics.as_tree(tree)
    metrics_block = metrics.tree_metrics(t)
    readings = {
        "nodes": metrics_block["nodes"],
        "edges": metrics_block["edges"],
        "branches": metrics_block["branches"],
        "depth": metrics_block["depth"],
        "tree_sha16": tree_sha16(t.to_dict()),
        "calls": int(calls),
        "tokens": int(tokens),
        "metrics": metrics_block,
        "silver_id": silver_id if isinstance(silver_id, str) and silver_id else None,
        "edge_f1": None,
    }
    if elapsed_ms is not None:
        readings["elapsed_ms"] = int(elapsed_ms)
    if silver is not None:
        gold, readings["silver_id"] = _silver_tree(silver, readings["silver_id"])
        readings["edge_f1"] = metrics.edge_f1(t, gold, key="title")
    return readings


def metric_fields() -> tuple[str, ...]:
    """`metrics` 块的字段闭集（测试与报表共用，防两处各写一份）。"""
    return ("nodes", "edges", "branches", "leaves", "depth", "fragmentation",
            "tree_sha16")


__all__ = ["assemble", "metric_fields"]

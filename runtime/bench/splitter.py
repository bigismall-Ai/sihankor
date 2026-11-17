"""机械拆分器（冻笔自动拆批循环 exp-freeze-split）——验收节点 → 微任务组。

纯函数、零 LLM、零私设数字（两参数全由调用方传——判据住册子 bank.toml [run]：
freeze_split_unit_nodes／freeze_split_max_units，缺省＝关，失败关闭）。
"""
from __future__ import annotations

import math


def split_units(nodes: list[str], unit_max_nodes: int, max_units: int) -> list[list[str]]:
    """验收节点顺序切块：每块至多 unit_max_nodes 个；块数超 max_units 时尾差
    并进末块（块数＝min(ceil(N/unit_max), max_units)，N>0 时恒 ≥1 块）。
    节点顺序保持；nodes 为空表回空表。"""
    nodes = list(nodes)
    n = len(nodes)
    if n == 0:
        return []
    k = min(math.ceil(n / unit_max_nodes), max_units)
    k = max(k, 1)
    units = [nodes[i * unit_max_nodes:(i + 1) * unit_max_nodes]
             for i in range(k - 1)]
    units.append(nodes[(k - 1) * unit_max_nodes:])
    return units

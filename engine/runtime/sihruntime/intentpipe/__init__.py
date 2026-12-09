"""意图管线：契约＋本地编排（M1 起不再依赖外部子进程）。

九件：
  contract  输入/输出形、失败枚举、树结构校验（fail-closed）
  tree      树模型与不变量（根唯一、无环、children 与 leaf 互斥）
  cards     卡协议（root/child）＋题面模板＋严格 JSON 答案解析
  fill      调 provider 填卡（不带 max_tokens——引擎不替模型定输出额度，2026-11-25 裁定；
            截断重试一次；transport 可注入）
  validate  收表三闸：格式／覆盖／矛盾（不过→打回重问，≤2 次）
  attach    挂枝规则表（BR2/BR4 等价：只挂父节点声明的承面、同面唯一、跨面拒）
  pipeline  一句话 → 一棵树（出根卡→填→收表→挂枝，复用 contract 输出形）
  compress  树压成 ≤600 token 的上下文小节文本
  adapter   外部命令子进程适配（默认不用；显式设 SIH_INTENTPIPE_CMD 才走）
"""
from __future__ import annotations

from .contract import (ContractError, REASONS, check_input, check_tree,
                       failure, normalize_output, tree_sha16)

__all__ = [
    "ContractError", "REASONS", "check_input", "check_tree", "failure",
    "normalize_output", "tree_sha16",
]

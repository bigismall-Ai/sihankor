"""意图管线消费侧（B1 契约）：只定形状与判据，不搬上游实现。

三件：
  contract  输入/输出形、失败枚举、树结构校验（fail-closed）
  adapter   外部命令子进程适配（不 import 对方代码）
  compress  树压成 ≤600 token 的上下文小节文本

上游（意图拆解工具）住在另一个仓，这里零 import、零拷贝，只经命令行 JSON 往返。
"""
from __future__ import annotations

from .contract import (ContractError, REASONS, check_input, check_tree,
                       failure, normalize_output, tree_sha16)

__all__ = [
    "ContractError", "REASONS", "check_input", "check_tree", "failure",
    "normalize_output", "tree_sha16",
]

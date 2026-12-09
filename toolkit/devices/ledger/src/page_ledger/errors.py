"""活页账 v1 失败关闭异常（errors）——页不合规／政策不合／ID 不符即拒，不猜不兜底。

授权链：用户裁定 2026-12-02「台账需要优化，并行推进是常态」（活页账 v1）
→ experiments/rigs/spec-page-ledger-v1.md §3.4 → 本件。
"""
from __future__ import annotations


class PageLedgerError(RuntimeError):
    """活页账失败关闭（fail-closed）：判据不合即拒，绝不静默降级或返回空结果冒充成功。"""

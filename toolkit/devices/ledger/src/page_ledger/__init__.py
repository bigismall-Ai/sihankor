"""活页账 v1（page_ledger）——审计账本核心的页模型地基。

本包当前只出 A1 页模型（canon/errors/page）；存储、索引、DAG、冲突、清单、
检查点、抽屉、导出由后续席按 experiments/rigs/spec-page-ledger-v1.md 各自补件。
各件导入面：`from page_ledger.page import build_page, validate_page, compute_page_id`。
"""
from __future__ import annotations

from .canon import canonical_json, sha256_hex, tagged_hash
from .errors import PageLedgerError
from .page import PAGE_FIELDS, build_page, compute_page_id, validate_page

__all__ = [
    "PAGE_FIELDS",
    "PageLedgerError",
    "build_page",
    "canonical_json",
    "compute_page_id",
    "sha256_hex",
    "tagged_hash",
    "validate_page",
]

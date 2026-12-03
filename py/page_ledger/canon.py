"""活页账 v1 规范形与哈希（canon）——规范形唯一算式复用 ledgerdb.canonical_json。

只做三件事：规范化 JSON 文本、sha256 hex、带前缀的标签哈希（"tg:" + sha256(canon)）。
规范形与旧台账底座逐字节一致（键升序／UTF-8／无多余空白／非 ASCII 不转义），
避免两套账在合并与对表时出现「同值不同字节」的假分叉。

授权链：用户裁定 2026-12-02「台账需要优化，并行推进是常态」（活页账 v1）
→ experiments/rigs/spec-page-ledger-v1.md §3.2 → 本件
→ runtime/tests/test_page_ledger_page.py。
"""
from __future__ import annotations

import hashlib

# 规范形唯一算式：复用旧台账底座的纯函数，不另立第二套规范形。
from ledgerdb import canonical_json as _ledgerdb_canonical_json


def canonical_json(obj) -> str:
    """规范化 JSON 文本：键序升序、无多余空白、非 ASCII 不转义。"""
    return _ledgerdb_canonical_json(obj)


def sha256_hex(text: str) -> str:
    """对 UTF-8 文本算 sha256 小写 hex。"""
    if not isinstance(text, str):
        raise TypeError("sha256_hex 只接受字符串")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def tagged_hash(prefix: str, obj) -> str:
    """带标签哈希：f"{prefix}:" + sha256(canonical_json(obj))。"""
    return f"{prefix}:" + sha256_hex(canonical_json(obj))

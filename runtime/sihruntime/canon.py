"""规范 JSON 与哈希链原语。

口径与 py/tide_poc.py 完全一致（账本哈希链复用同一公式，不另起一套）：
    body = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    hash = sha16(prev + "|" + type + "|" + body)
"""
from __future__ import annotations

import hashlib
import json

GENESIS = "0" * 16


def canonical_json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


def sha16(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def chain_hash(prev: str, type_: str, payload: dict) -> str:
    return sha16(prev + "|" + type_ + "|" + canonical_json(payload))

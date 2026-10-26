"""eye-ngram——定排者（ranker）：字符 n-gram 余弦，L5 v1 原班迁入（行为不变）。

role=ranker／determinism=deterministic／cost=free；落点 py/eyes/ngram.py；
铭牌 spec 串与哈希逐字承自 probe 批（RUL probe-layers §一/§四）——v2 换分意器＝
换实现＋换规格串＋换铭牌哈希，签核包与审计对铭牌自动对表（换装不静默）。
纯 Python、确定、离线（零外部依赖、禁调远端）；全册排序（同分按 fid 升序）。
"""
from __future__ import annotations

import math
from collections import Counter

NGRAM_SIZES = (2, 3, 4)

# 相似度器铭牌（RUL probe-layers §四换装口径）——规格串逐字承自 probe 批：
SIM_SPEC = "v1:char-ngram[2,3,4]:cosine:corpus=claims+label+gloss:join=·"


def ngrams(s: str, sizes=NGRAM_SIZES) -> Counter:
    out = Counter()
    for n in sizes:
        for i in range(len(s) - n + 1):
            out[s[i:i + n]] += 1
    return out


def cosine(a: Counter, b: Counter) -> float:
    if not a or not b:
        return 0.0
    dot = sum(w * b.get(g, 0) for g, w in a.items())
    if not dot:
        return 0.0
    na = math.sqrt(sum(w * w for w in a.values()))
    nb = math.sqrt(sum(w * w for w in b.values()))
    return dot / (na * nb)


def sim_fn(a: str, b: str) -> float:
    """字符 n-gram 余弦：2/3/4-gram 计数向量，cos 排序。纯 Python、确定、离线。"""
    return cosine(ngrams(a), ngrams(b))


from . import sha16  # noqa: E402  同一哈希式（tide_poc.sha16 同法）

SIM_NAMEPLATE = "sim:" + sha16(SIM_SPEC)


class NgramEye:
    id = "eye-ngram"
    role = "ranker"
    determinism = "deterministic"
    cost = "free"
    spec = SIM_SPEC

    def nominate(self, query: dict, corpus: list[dict]) -> list[dict]:
        """全册排序：查询文本对每条语料的 n-gram 余弦，降序（同分 fid 升序）——逐字节可重算。"""
        qvec = ngrams(query["text"])
        ranked = sorted(((c["fid"], cosine(qvec, c.get("vec") or ngrams(c["text"])))
                         for c in corpus), key=lambda t: (-t[1], t[0]))
        return [{"fid": fid, "score": s, "why": ""} for fid, s in ranked]

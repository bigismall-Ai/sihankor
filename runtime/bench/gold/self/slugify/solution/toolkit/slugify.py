"""把标题（中文/英文混排）转成 URL 安全的英文 slug。

规则：
1. 文本先做 NFKC 归一（全角转半角、兼容字符统一）。
2. 汉字转拼音（无声调，小写，ü -> v），非汉字原样保留。
3. 折叠为小写 ASCII：非字母数字的字符一律换成连字符 -。
4. 去掉首尾连字符；整串没有可保留字符时返回空串。
"""

from __future__ import annotations

import re
import unicodedata
from typing import List

from pypinyin import lazy_pinyin

__all__ = ["slugify"]

# 折叠后只保留小写字母、数字和连字符
_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def _to_pinyin(text: str) -> str:
    """汉字转拼音，其余字符原样保留。"""
    pieces: List[str] = lazy_pinyin(text, errors=lambda item: item)
    return " ".join(pieces)


def slugify(text: object, separator: str = "-") -> str:
    """生成 URL 安全的 slug。

    >>> slugify("中文标题")
    'zhong-wen-biao-ti'
    >>> slugify("Python 3.12 发布了！")
    'python-3-12-fa-bu-le'
    >>> slugify("Hello, World!")
    'hello-world'
    """
    if text is None:
        return ""

    normalized = unicodedata.normalize("NFKC", str(text))
    transliterated = _to_pinyin(normalized)
    # 去掉音调符号（NFKD 会把带音符字母拆成 "基础字母 + 组合符"）
    decomposed = unicodedata.normalize("NFKD", transliterated)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    ascii_only = stripped.encode("ascii", "ignore").decode("ascii").lower()

    slug = _NON_ALNUM.sub(separator, ascii_only).strip(separator)
    # 多余的连字符折叠（分隔符本身若是多字符则不参与折叠）
    if len(separator) == 1:
        slug = re.sub(r"%s+" % re.escape(separator), separator, slug)
    return slug

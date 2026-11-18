"""片段替换的模糊匹配回退（写饥饿家族批，2026-11-18）。

问题（第七场实证 sphinx-8474）：edit_file／propose_patch 要求 old 与文件实文
**逐字一致**；模型引用大段代码（567 字）必有微小漂移（空白／注释差池）——
逐字匹配失败 → 替换静默失败 → 空补丁判负。
解法（机械、任务无关）：old 逐字失败后，**空白不敏感**地找唯一匹配窗口——
把 old 与文件的每一行都做 strip 后比较，连续窗口完全一致且**唯一**才算命中；
命中才替换，零命中／多命中一律拒绝（不猜、不半改）。

骨架材料件：函数体待施工席填（考题桩 runtime/tests/test_fuzzy_replace.py 先红后绿）。
"""
from __future__ import annotations


def normalize_line(line: str) -> str:
    """行归一：strip 首尾空白（空白不敏感比较的原子操作）。"""
    return line.strip()


def find_fuzzy_window(content: str, old: str) -> tuple[int, int] | None:
    """在 content 里找 old 的**空白不敏感唯一连续窗口**。

    old 与 content 都按行拆分、逐行 strip 比较；old 的每一行都要按顺序出现在
    content 的连续行窗口里（strip 后逐行相等）。窗口在全文中**恰好出现一次**
    才返回 (起始行号 0 起, 结束行号含)；零命中／多命中 → None（不猜）。
    old 为空串／无实文行 → None。"""
    # 实文行＝strip 后非空的行；空行是空白噪声，两侧都不锚定（空白不敏感）
    old_sig = [norm for norm in (normalize_line(l) for l in old.split("\n")) if norm]
    if not old_sig:                       # old 无实文行 → 不猜
        return None
    content_lines = content.split("\n")
    content_sig: list[tuple[int, str]] = []
    for idx, line in enumerate(content_lines):
        norm = normalize_line(line)
        if norm:
            content_sig.append((idx, norm))
    width = len(old_sig)
    hits: list[tuple[int, int]] = []
    for pos in range(len(content_sig) - width + 1):
        if all(content_sig[pos + k][1] == old_sig[k] for k in range(width)):
            # 窗口跨度＝首尾命中实文行之间的原行（含其间空行）
            hits.append((content_sig[pos][0], content_sig[pos + width - 1][0]))
    if len(hits) != 1:                    # 零命中／多命中 → 不猜
        return None
    return hits[0]


def fuzzy_replace(content: str, old: str, new: str) -> str | None:
    """空白不敏感替换：find_fuzzy_window 命中 → 用 new 替换该窗口的行；
    new 按行拆开插回（保留窗口外的原行，含行尾换行结构）；未命中 → None。"""
    window = find_fuzzy_window(content, old)
    if window is None:                    # 未命中 → 拒（不半改）
        return None
    start, end = window
    content_lines = content.split("\n")
    new_lines = new.split("\n")
    if content_lines[start].endswith("\r"):   # CRLF 文件：保行尾结构
        tail = "\r" if content_lines[end].endswith("\r") else ""
        new_lines = [l + "\r" for l in new_lines[:-1]] + [new_lines[-1] + tail]
    # 窗口外的原行原样保留（含换行结构）
    return "\n".join(content_lines[:start] + new_lines + content_lines[end + 1:])

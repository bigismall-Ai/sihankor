"""两分复读判定（账面可复算）——被迫复读 vs 可选复读。

口径（施工图 §5②，金标协议同款定义）：
    被迫复读（forced）＝复读发生时，**该文件内容已不在上轮 inline sections**；
    可选复读（optional）＝内容仍在热面（还装在上一轮的 inline 小节里）。
判定是**纯函数**：入账本事件，出逐格读数；同账重放两次逐字节同。

不读模型输出、不猜意图、不读自由文本：只按账上机械字段判——
    谁（actor）／哪一轮（turn）／装了什么（context.assembled 的 sections 与 mode）／
    读过什么（tool.returned 的 summary.path 与 out_hash）。
「上轮」＝该角色**本次复读之前最近一次** context.assembled 的 inline 小节集合；
没有装配过就按空热面判（被迫复读）——不许拿更早的轮次充数。

读数口径与冷面账（runtime/sihruntime/coldface.py）同源：都只吃会话账，
一个是「死过的」，一个是「又读了一遍的」。
"""
from __future__ import annotations

FORCED = "forced"
OPTIONAL = "optional"

_READ_TOOLS = ("read_file", "dump")


def inline_ids(assembly: dict | None) -> set[str]:
    """一次装配面里**内联**的工具结果小节 id 集合（指针卡不算——指针不在热面正文里）。"""
    out: set[str] = set()
    if not isinstance(assembly, dict):
        return out
    for sec in assembly.get("sections") or []:
        if not isinstance(sec, dict):
            continue
        if str(sec.get("kind") or "") != "tool-result":
            continue
        if str(sec.get("mode") or "auto") != "inline":
            continue
        ident = str(sec.get("id") or "")
        if ident:
            out.add(ident)
    return out


def classify_rereads(events: list[dict]) -> list[dict]:
    """逐格判定：复读发生在哪一轮、被迫还是可选。

    返回 [{"turn", "path", "sha", "out_hash", "verdict", "reason"}...]，
    只有**第二次及以后**读同一文件才成行（第一次是首读，不算复读）。
    """
    pending: dict[str, list] = {}          # args_hash → [turn, ...]（按序配对）
    hot: dict[str, set[str]] = {}          # actor → 最近一次装配的内联工具结果 id
    seen_paths: dict[str, dict] = {}       # path → 首次读到的那一格
    rows: list[dict] = []
    for ev in events:
        etype = str(ev.get("type") or "")
        payload = ev.get("payload") or {}
        if etype == "tool.invoked":
            ah = str(payload.get("args_hash") or "")
            pending.setdefault(ah, []).append(payload.get("turn"))
            continue
        if etype == "context.assembled":
            actor = str(payload.get("actor") or "")
            hot[actor] = inline_ids(payload)
            continue
        if etype != "tool.returned":
            continue
        tool = str(payload.get("tool") or "")
        if tool not in _READ_TOOLS:
            continue
        summary = payload.get("summary") or {}
        path = str(summary.get("path") or "")
        if not path:
            continue
        ah = str(payload.get("args_hash") or "")
        turns = pending.get(ah) or []
        turn = turns.pop(0) if turns else None
        out_hash = str(payload.get("out_hash") or "")
        card_id = f"tool:{out_hash[:8]}"
        prior = seen_paths.get(path)
        if prior is None:
            seen_paths[path] = {"turn": turn, "out_hash": out_hash,
                                "card_id": card_id,
                                "sha": str(summary.get("sha") or "")}
            continue
        actor = str(payload.get("actor") or "")
        surface = hot.get(actor) or set()
        still_hot = prior["card_id"] in surface
        rows.append({
            "turn": turn,
            "path": path,
            "sha": str(summary.get("sha") or ""),
            "out_hash": out_hash,
            "verdict": OPTIONAL if still_hot else FORCED,
            "reason": ("内容仍在热面（上轮 inline sections 里还有它）" if still_hot
                       else "内容已不在上轮 inline sections（被迫重读）"),
        })
    return rows


def tally(rows: list[dict]) -> dict:
    """逐格读数汇总（forced／optional 各多少条）——金标协议读数用。"""
    out = {FORCED: 0, OPTIONAL: 0}
    for row in rows:
        v = str(row.get("verdict") or "")
        if v in out:
            out[v] += 1
    return out

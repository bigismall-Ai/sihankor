"""冷面账（会话账派生投影）——本会话已试过且已死的调用清单。

铁律一：**零新增事件型**。冷面不是新账，是既有会话账的**派生投影**（重放折叠）——
一切从既有事件算出，本件只落账不写盘。
铁律二：**禁迁移映射**。旧账自由文本 reason 永不反推闭集值；逐事件规则「无
reason_code 不进 real 类，永久如此」写死在本件（考题⑤重放确定性的前提）。

判据住数据件（core/law/context-kinds.toml）：
    [cold_face].source_whys  逐出留痕里算冷面源的那几个 why（duplicate-identical／cold-evidence）
    [cold_face].entry_cap    冷面条目上限（超了留最近的 N 条）
    [reason_codes].closed    reason_code 闭集（判定 task.failed 是不是 real 类）
代码零闭集字面量——闭集与节律一律现读数据件。

三源（圆桌 R2-6 收窄）：
    ① gate.evaluated 且 verdict == "fail"（终局类，现引擎多在会话收口落账）；
    ② task.failed 且 reason_code == "real"（终局类同上）；
    ③ 逐出留痕且 why ∈ 冷面族（**中程源**：活会话内主要靠它有量——同一调用指纹
       本会话已试过、结果被查重丢弃）。
    unknown verdict 一律不进冷面（钉死）：门判 unknown、task.failed 没带
    reason_code，都不是「死」，不许进冷面。

条目规格三件（纯机械，B5：无「为何死」自由文本）：
    tried   试过什么：工具＋参数指纹（args_hash）
    death   死状：事件型＋verdict＋退出码（或丢弃型）
    ledger  账面指针：out_hash／行号（账本事件序号 t）

同账重放两次逐字节同（考题⑤）：本件是纯函数——入账事件与配置版本，出冷面清单。
"""
from __future__ import annotations

from .canon import canonical_json, sha16

#: 冷面来源的三类死状事件型（事件型闭集在法源侧；这里只认这三型）。
GATE_EVENT = "gate.evaluated"
TASK_FAILED_EVENT = "task.failed"
DROPPED_EVENT = "dropped"
TOOL_RETURNED_EVENT = "tool.returned"
CONTEXT_EVENT = "context.assembled"

#: verdict 闭集（门判三值）：只有 fail 是「死」；unknown 是判不了，不是死。
FAIL_VERDICT = "fail"


def fold(events: list[dict], policy: dict, config_version: str = "") -> dict:
    """会话账 → 冷面清单（纯函数）。

    `policy` 取自数据件 [cold_face] 段：{"source_whys": [...], "entry_cap": N}。
    返回 {"entries": [...], "count": n, "config_version": ..., "version": "cf:<sha16>"}。
    """
    source_whys = set(policy.get("source_whys") or [])
    cap = int(policy.get("entry_cap") or 0)
    returns, by_hash = _index_returns(events)
    entries: list[dict] = []
    for idx, ev in enumerate(events):
        etype = str(ev.get("type") or "")
        payload = ev.get("payload") or {}
        if etype == GATE_EVENT:
            if str(payload.get("verdict") or "") != FAIL_VERDICT:
                continue                       # pass／unknown 不进冷面
            entries.append(_entry(
                event=GATE_EVENT, verdict=FAIL_VERDICT,
                tried=_tried_of_tool(payload, returns)
                or {"tool": f"gate:{str(payload.get('gate') or '')}",
                    "args_fp": sha16(canonical_json(payload.get("evidence") or []))},
                exit_code=_last_exit_code(events, idx),
                line=idx, out_hash=""))
        elif etype == TASK_FAILED_EVENT:
            if str(payload.get("reason_code") or "") != "real":
                continue                       # 无 reason_code／非 real 一律不进（永久如此）
            rule = str(payload.get("rule") or "")
            entries.append(_entry(
                event=TASK_FAILED_EVENT, verdict="real",
                tried=_tried_of_tool(payload, returns)
                or {"tool": f"rule:{rule}", "args_fp": sha16(rule)},
                exit_code=_last_exit_code(events, idx),
                line=idx, out_hash=""))
        elif etype == CONTEXT_EVENT:
            for row in payload.get("dropped") or []:
                if not isinstance(row, dict):
                    continue
                why = str(row.get("why") or "")
                if why not in source_whys:
                    continue
                ident = str(row.get("id") or "")
                out_hash = ident.split(":", 1)[1] if ":" in ident else ""
                tool_row = by_hash.get(out_hash)
                entries.append(_entry(
                    event=DROPPED_EVENT, verdict="dropped",
                    tried=(tool_row or {}).get("tried")
                    or {"tool": "", "args_fp": ""},
                    exit_code=None,
                    line=idx, out_hash=out_hash))
    if cap > 0 and len(entries) > cap:
        entries = entries[-cap:]               # 留最近的 N 条（重放同序 ⇒ 同结果）
    return {"entries": entries, "count": len(entries),
            "config_version": str(config_version or ""),
            "version": "cf:" + sha16(canonical_json(entries))}


def _index_returns(events: list[dict]) -> tuple[list[dict], dict]:
    """tool.returned 索引：按序的调用行 ＋ out_hash 前缀 → 调用行。

    逐出留痕里的小节 id 形如 `tool:<out_hash 前 8 位>`，据此回查被丢的那次调用。
    """
    rows: list[dict] = []
    by_hash: dict[str, dict] = {}
    for ev in events:
        if str(ev.get("type") or "") != TOOL_RETURNED_EVENT:
            continue
        p = ev.get("payload") or {}
        out_hash = str(p.get("out_hash") or "")
        if not out_hash:
            continue
        tool = str(p.get("tool") or "")
        args_hash = str(p.get("args_hash") or "")
        row = {"tool": tool, "args_hash": args_hash,
               "actor": str(p.get("actor") or ""),
               "turn": p.get("turn"),
               "tried": {"tool": tool, "args_fp": args_hash}}
        rows.append(row)
        by_hash[out_hash] = row
        by_hash[out_hash[:8]] = row
    return rows, by_hash


def _tried_of_tool(payload: dict, rows: list[dict]) -> dict | None:
    """「试过什么」的归属：同轮同人的最后一次工具调用；没有就退到账上最后一次。

    归属只按账上机械字段（actor／turn／事件序），不猜、不读自由文本。
    """
    actor = str(payload.get("actor") or "")
    turn = payload.get("turn")
    same = [r for r in rows
            if (not actor or r["actor"] == actor)
            and turn is not None and r["turn"] == turn]
    if same:
        return same[-1]["tried"]
    return rows[-1]["tried"] if rows else None


def _last_exit_code(events: list[dict], upto: int) -> int | None:
    """此前最近一次判卷失败批次的退出码（batch.judged 带 exit_code；没有就空）。"""
    code = None
    for ev in events[:upto]:
        if str(ev.get("type") or "") != "batch.judged":
            continue
        p = ev.get("payload") or {}
        if str(p.get("verdict") or "") != FAIL_VERDICT:
            continue
        raw = p.get("exit_code")
        code = raw if isinstance(raw, int) and not isinstance(raw, bool) else None
    return code


def _entry(*, event: str, verdict: str, tried: dict, exit_code, line: int,
           out_hash: str) -> dict:
    """一条冷面条目（三件规格，键序固定以免重放漂字节）。"""
    return {
        "tried": {"tool": str(tried.get("tool") or ""),
                  "args_fp": str(tried.get("args_fp") or "")},
        "death": {"event": event, "verdict": verdict, "exit_code": exit_code},
        "ledger": {"line": int(line), "out_hash": str(out_hash or "")},
    }


def summary_text(entries: list[dict], cap: int = 12) -> str:
    """冷面摘要正文（人话一行一条；纯机械，无模型自由文本）。

    每行＝「试过什么 → 怎么死的」；参数指纹取前 8 位，够认同一件事又不至于撑爆预算。
    """
    rows = []
    for e in entries[:max(1, int(cap or 1))]:
        tried = e.get("tried") or {}
        death = e.get("death") or {}
        tool = str(tried.get("tool") or "") or "(未记工具)"
        fp = str(tried.get("args_fp") or "")[:8]
        code = death.get("exit_code")
        tail = f"exit={code}" if isinstance(code, int) else ""
        rows.append(f"- {tool}#{fp}｜{death.get('event')}/{death.get('verdict')}"
                    + (f"｜{tail}" if tail else ""))
    return "\n".join(rows)

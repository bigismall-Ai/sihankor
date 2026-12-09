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

门 fail 的归属（两跳精确链——冷面归属批 2026-12-02）：
    gate.evaluated 的「试过什么」**不走启发式**（同轮同人的最后一次调用——
    真实账上会把门 fail 误归到 report_verdict），改走证据链两跳：
      ① payload.evidence（ev:<id> 列表）→ 账上 payload.id 匹配的
         evidence.produced 事件；
      ② 该证据 payload.refs（out_hash 列表）→ 账上 payload.out_hash 匹配的
         tool.returned，取 tool＋args_hash。
    两跳任一解析不出（evidence id 无对应 produced／refs 指空）⇒ **口径 b**
    窄门：tried 两格置空串（照 dropped 源无归属条目的既有形）——死状是账面
    事实，不许因归属解析失败而消失；但也不许静默误归属到别的调用上。
    task.failed 分支无证据链，仍走 `_tried_of_tool` 启发式（本批不删不扩）。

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

#: 证据产出事件型（**既有**事件型，非新增——门 fail 两跳精确链第一跳的锚；
#: 发射面在 gateway.py::record_evidence）。
EVIDENCE_PRODUCED_EVENT = "evidence.produced"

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
    evidence_index = _index_evidence(events)
    entries: list[dict] = []
    for idx, ev in enumerate(events):
        etype = str(ev.get("type") or "")
        payload = ev.get("payload") or {}
        if etype == GATE_EVENT:
            if str(payload.get("verdict") or "") != FAIL_VERDICT:
                continue                       # pass／unknown 不进冷面
            entries.append(_entry(
                event=GATE_EVENT, verdict=FAIL_VERDICT,
                tried=_tried_of_chain(payload, evidence_index, by_hash),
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
    # ---- 第四源（ctx-first 实验批 experimental/ctx-loop）：路标面 ----
    # 源事件型现读 `[cold_face].source_events`（开源白名单；代码零私设源）——
    # 打回路径只落 batch.judged 不落 task.failed ⇒ 旧三源恒空路标（B13）。
    # **不进 entries**：entries 的三件规格是冷面摘要节的料（chat-first 装配面
    # 逐字节不变），路标另列；ctx-first 装配面取它装 route-pointer 小节。
    routes = route_pointers(judged_batches(events, judged_kind(policy)), policy)
    return {"entries": entries, "count": len(entries),
            "route_pointers": routes, "route_count": len(routes),
            "config_version": str(config_version or ""),
            "version": "cf:" + sha16(canonical_json(entries))}


# ---------------------------------------------------------------------------
# 判卷指纹与路标（ctx-first 实验批：**唯一实现**——投影器与引擎面同口径调用）
# ---------------------------------------------------------------------------

#: 判卷事件型（缺省兜底；真源在数据件——政策件 [events].kinds）。
JUDGED_EVENT = "batch.judged"


def judged_kind(policy: dict) -> str:
    """判卷事件型：政策件 `[events].kinds` 现读 → 尾段 `.judged` 对应者。

    读不出＝回落本件常量（缺省兜底，不私设闭集：真源永远在数据件）。
    """
    for kind in (policy or {}).get("judged_kinds") or []:
        if str(kind).rsplit(".", 1)[-1] == "judged":
            return str(kind)
    return JUDGED_EVENT


def judged_batches(events: list[dict], judged_kind_: str) -> list[list[dict]]:
    """账上判卷批次：判卷事件按**相邻性**分组（一次判卷＝一组；批界不另立事件型）。"""
    batches: list[list[dict]] = []
    current: list[dict] = []
    for ev in events:
        if str(ev.get("type") or "") == judged_kind_:
            current.append(ev.get("payload") or {})
        elif current:
            batches.append(current)
            current = []
    if current:
        batches.append(current)
    return batches


def row_fp(payload: dict) -> str:
    """一行的判卷指纹（jf_fp 现读；无则按机械字段现算——不留自由文本）。"""
    fp = str((payload or {}).get("jf_fp") or "")
    if fp:
        return fp
    return sha16(canonical_json({
        "verdict": str(payload.get("verdict") or ""),
        "exit_code": payload.get("exit_code"),
        "evidence_ref": str(payload.get("evidence_ref") or ""),
    }))


def failed_set(payloads) -> list[str]:
    """一批判卷里「未过」的行指纹（排序——重放同序 ⇒ 同结果）。"""
    return sorted(row_fp(p) for p in (payloads or [])
                  if str(p.get("verdict") or "") == FAIL_VERDICT)


def batch_delta(prev_payloads, cur_payloads) -> dict:
    """机械 delta（判卷 diff 现算——判定权在机械源，模型不写结论）。

    fixed＝上批未过、这批过了；broken＝这批新坏的。
    """
    prev_failed = set(failed_set(list(prev_payloads or [])))
    cur_failed = set(failed_set(list(cur_payloads or [])))
    return {"fixed": sorted(prev_failed - cur_failed),
            "broken": sorted(cur_failed - prev_failed),
            "basis": "judged-diff"}


def route_pointers(batches: list[list[dict]], policy: dict) -> list[dict]:
    """路标条目：每批判卷的 fail 行 ⇒ 一条路标（带轮间差分：上轮→本轮失败位置）。

    第四源的源事件型现读 `[cold_face].source_events`（代码零私设源）；该段
    不含判卷事件型 ⇒ 第四源关闭（清单空；代码不与数据件打架）。
    **fail 以外一律不进**（unknown 不是「死」，钉死）。
    """
    raw = (policy or {}).get("source_events")
    if not raw:
        # 数据件未声明第四源 ⇒ 第四源关闭（老册不追改；代码不与数据件打架）。
        return []
    source_events = set(str(x) for x in raw)
    if JUDGED_EVENT not in source_events:
        return []
    entries: list[dict] = []
    prev_failed: list[str] = []
    for round_no, batch in enumerate(batches, start=1):
        cur_failed = failed_set(batch)
        fails = [p for p in batch if str(p.get("verdict") or "") == FAIL_VERDICT]
        if not fails:
            prev_failed = cur_failed
            continue
        for payload in fails:
            fp = row_fp(payload)
            prev_fp = prev_failed[0] if prev_failed else ""
            entries.append({
                "round": round_no,
                "jf_fp": fp,
                "prev_jf_fp": prev_fp,
                "moved": bool(prev_fp) and prev_fp != fp,
                "exit_code": payload.get("exit_code"),
                "evidence_ref": str(payload.get("evidence_ref") or ""),
            })
        prev_failed = cur_failed
    return entries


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


def _index_evidence(events: list[dict]) -> dict:
    """证据产出索引：证据 id → evidence.produced 的 payload（两跳精确链第一跳）。

    只认既有事件型 `evidence.produced`（发射面 gateway.py::record_evidence）；
    零新增载荷键——索引的键就是事件 payload 已有的 `id`。
    """
    index: dict[str, dict] = {}
    for ev in events:
        if str(ev.get("type") or "") != EVIDENCE_PRODUCED_EVENT:
            continue
        p = ev.get("payload") or {}
        ev_id = str(p.get("id") or "")
        if not ev_id:
            continue
        index[ev_id] = p
    return index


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


def _tried_of_chain(payload: dict, evidence_index: dict, by_hash: dict) -> dict:
    """门 fail 的「试过什么」：两跳精确链（证据 → 引用 → 调用）。

    第一跳：payload.evidence（ev:<id> 列表）→ 账上 payload.id 匹配的
            evidence.produced 事件；
    第二跳：该证据 payload.refs（out_hash 列表）→ 账上 payload.out_hash 匹配的
            tool.returned，取 tool＋args_hash。

    **fail-closed 窄门（口径 b）**：两跳任一解析不出（evidence id 无对应
    produced／refs 指空）⇒ 返回两格空串（照 dropped 源无归属条目的既有形）——
    死状是账面事实（不许条目消失），但也不许静默误归属到别的调用上。
    """
    for ev_id in (payload.get("evidence") or []):
        produced = evidence_index.get(str(ev_id))
        if not produced:
            continue
        for ref in (produced.get("refs") or []):
            row = by_hash.get(str(ref))
            if row:
                return dict(row["tried"])
    return {"tool": "", "args_fp": ""}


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

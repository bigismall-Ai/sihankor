"""投影器（账 → 投影集）——ctx-first 装配面的输入集。**纯函数**。

铁律一：**零新增事件型**。投影集不是新账，是既有会话账的**派生投影**（重放折叠）——
一切从既有事件算出，本件只落账不写盘（照 `coldface.py` 的纯函数声明形）。
铁律二：**判定权在机械源**。装配面里出现的「进展 delta」由本件从判卷 diff 现算，
绝不由模型写（VERDICT V9 的 b 案口径：结论进模型面，但须机械源生成）。
铁律三：**禁私设源**。判卷事件名、fail 判据、冷面第四源的源事件型一律现读数据件
（`core/law/context-kinds.toml` 的 `[cold_face].source_events`；`core/law/workorder-policy.toml`
的 `[events].kinds`），代码零闭集字面量。

投影集两面（照提案三段式的 ① 装配段）：
    热面 hot ＝上轮判卷输出（末批 fail 行的退出码＋证据引用）＋机械 delta
                 （判卷 diff 现算：上一批与本批的「未过集合」之差——修好了什么／新坏了什么）。
    冷面 cold＝路标清单（冷面账第四源：`batch.judged` 的 fail 批次——打回阶段的失败路标；
                 B13 的最硬咬合缺口：现行冷面三源不含它，打回路径只落 `batch.judged`
                 不落 `task.failed` ⇒ 路标恒空）。每条带轮间差分（上轮失败位置→本轮失败位置）。

同账重放两次逐字节同（考题①）：本件是纯函数——入账事件与配置版本，出投影集。
"""
from __future__ import annotations

from .canon import canonical_json, sha16

#: 判卷事件型（**现读数据件**；此处只作缺省兜底，数据件在场时以数据件为准）。
JUDGED_EVENT = "batch.judged"
#: fail 判据（门判三值闭集在政策件；此处只作缺省兜底）。
FAIL_VERDICT = "fail"


def fold(events: list[dict], policy: dict, config_version: str = "") -> dict:
    """会话账 → 投影集（纯函数）。

    `policy` 取自数据件：`{"source_events": [...], ...}`（`[cold_face]` 段）。
    返回 `{"hot": {...}, "cold": {...}, "config_version": ..., "version": "pj:<sha16>"}`。
    """
    judged_kind = _judged_kind(policy)
    batches = _judged_batches(events, judged_kind)
    hot = _hot_face(batches)
    cold = _cold_face(batches, policy)
    body = {"hot": hot, "cold": cold}
    return {"hot": hot, "cold": cold,
            "config_version": str(config_version or ""),
            "version": "pj:" + sha16(canonical_json(body))}


# ---------------------------------------------------------------------------
# 一、判卷批次（按相邻性分组＝一次判卷＝一组；批界不另立事件型）
# ---------------------------------------------------------------------------

def _judged_kind(policy: dict) -> str:
    """判卷事件型：政策件 `[events].kinds` 现读 → 尾段 `.judged` 对应者。

    读不出＝回落本件常量（缺省兜底，不私设闭集：真源永远在数据件）。
    """
    kinds = (policy or {}).get("judged_kinds") or []
    for kind in kinds:
        if str(kind).rsplit(".", 1)[-1] == "judged":
            return str(kind)
    return JUDGED_EVENT


def _judged_batches(events: list[dict], judged_kind: str) -> list[list[dict]]:
    """账上判卷批次：`batch.judged` 事件按**相邻性**分组（照 engine 的 judged_batches 同口径）。"""
    batches: list[list[dict]] = []
    current: list[dict] = []
    for ev in events:
        if str(ev.get("type") or "") == judged_kind:
            current.append(ev.get("payload") or {})
        elif current:
            batches.append(current)
            current = []
    if current:
        batches.append(current)
    return batches


# ---------------------------------------------------------------------------
# 二、热面：上轮判卷输出＋机械 delta
# ---------------------------------------------------------------------------

def _row_fp(payload: dict) -> str:
    """一行的判卷指纹（jf_fp 现读；无则按机械字段现算——不留自由文本）。"""
    fp = str(payload.get("jf_fp") or "")
    if fp:
        return fp
    return sha16(canonical_json({
        "verdict": str(payload.get("verdict") or ""),
        "exit_code": payload.get("exit_code"),
        "evidence_ref": str(payload.get("evidence_ref") or ""),
    }))


def _failed_set(batch: list[dict]) -> list[str]:
    """一批判卷里「未过」的行指纹（排序——重放同序 ⇒ 同结果）。"""
    return sorted(_row_fp(p) for p in batch
                  if str(p.get("verdict") or "") == FAIL_VERDICT)


def _hot_face(batches: list[list[dict]]) -> dict:
    """热面：上轮判卷输出＋机械 delta（判卷 diff 现算——判定权在机械源）。"""
    hot = {"last_batch": {"fails": [], "rows": 0},
           "delta": {"fixed": [], "broken": [], "basis": "none"}}
    if not batches:
        return hot
    last = batches[-1]
    hot["last_batch"] = {
        "fails": sorted(str(p.get("evidence_ref") or "") for p in last
                        if str(p.get("verdict") or "") == FAIL_VERDICT),
        "rows": len(last),
    }
    if len(batches) < 2:
        return hot
    prev_failed = set(_failed_set(batches[-2]))
    cur_failed = set(_failed_set(last))
    hot["delta"] = {
        "fixed": sorted(prev_failed - cur_failed),      # 上一批未过、这一批过了
        "broken": sorted(cur_failed - prev_failed),      # 这一批新坏的
        "basis": "judged-diff",
    }
    return hot


# ---------------------------------------------------------------------------
# 三、冷面：路标清单（第四源——打回阶段的失败路标）
# ---------------------------------------------------------------------------

def _cold_face(batches: list[list[dict]], policy: dict) -> dict:
    """冷面路标清单：每批判卷的 fail 行 ⇒ 一条路标（带轮间差分）。

    第四源的源事件型现读 `[cold_face].source_events`（代码零私设源）；该段缺省时
    回落本件常量（缺省兜底）。**fail 以外一律不进**（unknown 不是「死」，钉死）。
    """
    source_events = set((policy or {}).get("source_events") or [JUDGED_EVENT])
    entries: list[dict] = []
    prev_failed: list[str] = []
    for round_no, batch in enumerate(batches, start=1):
        cur_failed = _failed_set(batch)
        fails = [p for p in batch if str(p.get("verdict") or "") == FAIL_VERDICT]
        if not fails:
            prev_failed = cur_failed
            continue
        for payload in fails:
            fp = _row_fp(payload)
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
    if source_events and JUDGED_EVENT not in source_events:
        # 数据件声明的源不含判卷 ⇒ 第四源关闭（清单空；代码不与数据件打架）。
        entries = []
    body = {"entries": entries, "count": len(entries)}
    return {"entries": entries, "count": len(entries),
            "version": "pjcf:" + sha16(canonical_json(body))}

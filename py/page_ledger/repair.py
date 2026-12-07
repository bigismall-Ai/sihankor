#!/usr/bin/env python3
"""活页账双写补偿面（page_ledger.repair）——库行已落、页没落（或没收口）时按库行补页。

授权链：用户裁定 2026-12-02「台账需要优化，并行推进是常态」（活页账 v1）
→ experiments/rigs/spec-page-ledger-v2.md §11（双写失败语义）→ 本件
→ 2c 迁移演练 F5 第 4 条（库行先落、页后发，无补偿面）→ 本件。

口径（为什么是「按库行重建」而不是「回滚库行」）：
  · 库是**只追加**的持久事实面，页是它的**投影**（派生、内容寻址、可重建）；
  · 双写失败时把库行删掉＝篡改只追加史（哈希链断、seq 空洞），比账面分叉更坏；
  · 所以正确方向是「**让投影追上事实**」：按库行补页＋补清单，幂等可重跑。

三态处置（按批结算态，与 writer.batch_settlement_state 同口径）：
  empty  批内无页无清单 ⇒ 按库行 emit 页，再收口（清单）；
  open   有页无清单   ⇒ 收口（replay 对差会把缺的页一并补上）；
  settled 已收口且未增长 ⇒ 零动作（幂等；重跑保持绿）；
  grown  收口后又长了页 ⇒ **拒**（fail-closed）：追加第二份清单正是 verify 判红的面。
         此态在 F5 修（gate 每行一批）后不该再出现；存量批属「批号撞批」遗留，
         处置归人工裁定（重建批或立裁决页），本件不猜、不静默「修绿」。

边界：本件只读库（旧库只读打开）＋只写页根；不碰生产路径、不改政策件。
"""
from __future__ import annotations

from pathlib import Path

from .errors import PageLedgerError
from .policy import load_policy
from .store import PageStore
from . import writer

__all__ = ["repair_batch"]


# 流 → 批号前缀（与 writer.STREAM_KINDS 同源口径；taskbook 别名归一在 CLI 面）。
_STREAM_BATCH_PREFIX = {
    "gate": "batch:gate:",
    "lease": "batch:lease:",
    "taskbook-runs": "batch:run:",
    "signoffs": "batch:signoff:",
}


def _entity_of(batch_id: str, stream: str) -> str:
    """从批号取实体键（lease_id／run_id／事件指纹）；形不合即拒。"""
    prefix = _STREAM_BATCH_PREFIX[stream]
    if not batch_id.startswith(prefix):
        raise PageLedgerError(
            f"批号 {batch_id!r} 不是 {stream} 流的批（须以 {prefix!r} 开头）")
    entity = batch_id[len(prefix):]
    if not entity.strip():
        raise PageLedgerError(f"批号 {batch_id!r} 缺实体键（{prefix}<实体>）")
    return entity


def _drafts_from_db(db_path: Path, stream: str, batch_id: str) -> tuple[list[dict], int]:
    """按库行生成该批的页草稿（幂等：草稿自带确定性 ts，重放同字节）。

    返回 (草稿列表, 批号算不出来的存货行数)。各流草稿投影只有一个源（适配器自己的
    _*_page_draft），本件不另造一套字段口径。
    """
    import ledgerdb  # noqa: PLC0415 晚加载：页账核心不硬依赖旧底座

    db_stream = {"gate": "gate", "lease": "lease",
                 "taskbook-runs": "taskbook-runs",
                 "signoffs": "signoffs"}[stream]
    pol = ledgerdb.load_policy()
    if db_stream not in (pol.get("streams") or {}):
        raise PageLedgerError(f"流 {db_stream!r} 未在旧库政策件声明——无从补页")
    entity = _entity_of(batch_id, stream)
    conn = ledgerdb.connect(Path(db_path), pol, read_only=True)
    try:
        records = [rec.get("payload") for rec in ledgerdb.iter_events(conn, db_stream)]
    finally:
        conn.close()
    rows = [row for row in records if isinstance(row, dict)]

    if stream == "gate":
        import enforcement_registry as er  # noqa: PLC0415
        picked: list[dict] = []
        skipped = 0
        for row in rows:
            try:
                key = er.gate_batch_key(row)
            except PageLedgerError:
                # 旧存货行形坏（gates_sha 不足 8 位等）→ 批号算不出来，必然不属于本批。
                # 计数报出、不静默；不改行、不猜批号。
                skipped += 1
                continue
            if key == batch_id:
                picked.append(row)
        return [er._gate_page_draft(row) for row in picked], skipped
    if stream == "lease":
        import lease as lease_mod  # noqa: PLC0415
        rows = [row for row in rows if str(row.get("lease_id", "")) == entity]
        return [lease_mod._lease_page_draft(row) for row in rows], 0
    if stream == "taskbook-runs":
        import taskbook as taskbook_mod  # noqa: PLC0415
        rows = [row for row in rows if str(row.get("run_id", "")) == entity]
        return [taskbook_mod._taskbook_page_draft(row) for row in rows], 0
    # signoffs：批＝事件行指纹（一次签收事件一批＝单页批）
    from . import signoff_pages as sp  # noqa: PLC0415
    from .migrate_signoffs import _attribute  # noqa: PLC0415
    rows = [row for row in rows if sp.legacy_line_digest(row) == entity]
    drafts: list[dict] = []
    for row in rows:
        attr = _attribute(row, line_no=0, live=True)
        drafts.append(sp.event_to_page_draft(
            row=row, source=sp.legacy_line_digest(row),
            by=attr["by"], via=attr["via"], ts=str(row.get("ts") or ""),
            batch_id=batch_id, on_behalf_of=attr["on_behalf_of"],
            legacy_basis=attr["legacy_basis"]))
    return drafts, 0


def repair_batch(*, root, db_path, batch_id: str, stream: str,
                 by: str = "moc", via: str = "page-ledger repair-batch",
                 policy: dict | None = None) -> dict:
    """按库行补页并收口（幂等）；返回读数。grown 即拒（不造第二份清单）。"""
    policy = policy if policy is not None else load_policy()
    stream = "taskbook-runs" if stream == "taskbook" else stream
    if stream not in _STREAM_BATCH_PREFIX:
        raise PageLedgerError(
            f"流越闭集 {sorted(_STREAM_BATCH_PREFIX)}（taskbook 可作缩写）：{stream!r}")
    if stream == "signoffs":  # 签收流不在本批三流面（另有 migrate-signoffs 专口）
        raise PageLedgerError("签收流补页走 signoff 专口，本命令只补 gate／lease／taskbook")

    drafts, skipped = _drafts_from_db(Path(db_path), stream, str(batch_id))
    if not drafts:
        raise PageLedgerError(
            f"旧库里没有 {stream} 流批 {batch_id!r} 的行——批号写错或库不对（拒绝凭空补页）")

    state = writer.batch_settlement_state(root=root, batch_id=str(batch_id),
                                          policy=policy)
    detail = {"batch_id": str(batch_id), "stream": stream, "state_before": state,
              "db_rows": len(drafts), "unkeyable_rows_skipped": skipped}
    if state == "settled":
        detail.update({"state_after": "settled", "emitted": [], "manifest": None,
                       "action": "none"})
        return detail
    if state == "grown":
        store = PageStore(Path(root), policy=policy)
        manifests = [p for p in store.iter_pages()
                     if p.get("batch_id") == batch_id
                     and p.get("kind") == str((policy.get("page") or policy)
                                              .get("manifest_kind", "batch_manifest"))]
        raise PageLedgerError(
            f"批 {batch_id!r} 收口后又长了页（grown）——追加第二份清单正是 verify 判红的面，"
            f"拒绝补页。已存在的清单 {len(manifests)} 份："
            f"{[p['page_id'] for p in manifests]}；"
            "处置归人工裁定（F5 批号撞批的存量面：按批重建或立裁决页）")

    result = writer.close_batch(root=root, batch_id=str(batch_id), replay=drafts,
                                by=by, via=via, policy=policy)
    detail.update({"state_after": writer.batch_settlement_state(
        root=root, batch_id=str(batch_id), policy=policy),
        "emitted": result.get("emitted"), "manifest": result.get("manifest"),
        "checkpoint": result.get("checkpoint"),
        "pages_in_batch": result.get("pages_in_batch"),
        "action": "close" if state == "open" else "emit_and_close"})
    return detail

"""会话逐环验证器（`sih trace`）——机械重建每一步的**模型可见事实**。

为什么要有它（2026-11-18 深夜「送达判定验到模型可见层」＋2026-11-19 D 臂 17/20
被误读成「模型不行」两次手搓实证的固化）：

  - 工具结果喂回模型前要过 `providers._project_result` 的**字段白名单**——拒收回灌
    引导与 run_tests 失败摘录（failure_excerpt）两味药全部死在这一米：账上有、
    模型看不见（批③的旧病回归样）。
  - D 臂 17/20 被误读成「模型不行」，逐步验出三分之一是 opencode 网关**传输病**
    （404／断连死局）——只看结果（分数）判不出病在哪一环。

本件把「逐步验」固化成引擎正件：**判读不许只看分数，要能机械重建每一步的模型
可见事实**。全部机械重建、**零 LLM**、确定性（同账本同输出；不取当前时间、不设
随机）。

五环口径（每一味「药」逐环验，任一环 ✗ 即报断链位置）：

  ① 账本事件在 —— 产这味药的账本事件在账上（带定位：事件序号）。
  ② 工件在     —— 结果物件（或归档请求物件）取回得到，且原文逐字在件里。
  ③ 投影后含原文 —— 调**现仓** `providers._project_result` 对工件原样跑一遍，
                    原文须还在（被丢的字段名列在断链信息里）。
  ④ 渲染后含原文 —— 重建该轮 request（fold 出 history＋notices；优先用账上归档
                    的 request 原文工件，无归档则按账 fold）→ 套**现仓**
                    `providers.build_messages` → 对渲染出的 messages 全文 grep
                    目标字样。
  ⑤ 下一轮请求的上下文计划含对应节 —— ctx 工件 `sections` 有 id 即算
                    （tool-result 节 id 约定见 `context._tool_section`：
                    `tool:<out_hash 前 8 位>`）。

两条通道的差别（**只有这一处**，其余口径通用）：
  - tool_result 通道（拒收／失败摘录）：②查结果工件；③过现仓投影白名单；
    ⑤查 ctx 小节 id `tool:<hash8>`。
  - notices 通道（提醒）：提醒走 `request["notices"]`，**不进 ctx 小节**——
    ②查归档请求工件；③查 reminders 是否逐字在 notices 绑定里；⑤查该轮 ctx
    装配单在场且非空。

「下一轮请求」的取法：tool_result 通道＝调用之后**同一 actor**的下一轮模型请求
（结果进历史后的那轮）；notices 通道＝带标记的那一轮请求本身。

防过拟合纪律：
  - 药单的**标记名从引擎常量现读**（`engine.*_MARK`／`gateway.PEN_RESTRICT_MARK`），
    不硬编码题目知识；引擎加新提醒，本件自动认。
  - 五环口径**通用**：不针对某味药特判，只有「通道」（tool_result／notices）之分。

只读纪律：本件是**观测面**——只读账本与物件库，不改 providers／engine／ledger／
gateway 任何行为；不写盘（读工件走现仓 `Artifacts.get` 口径）。
"""
from __future__ import annotations

import json
from pathlib import Path

from .artifacts import Artifacts
from .canon import canonical_json
from .ledger import Ledger
from . import providers
from .engine import (CONVERGE_NUDGE_MARK, DELIVERY_NUDGE_MARK,
                     ENGINE_FAILURE_CODE, GATEWAY_TRANSPORT_MARK,
                     NO_PROPOSAL_NUDGE_MARK, RETRY_KICK_MARK,
                     STARVE_INVESTIGATE_MARK, STARVE_NUDGE_MARK,
                     STALL_NUDGE_MARK, WRAPUP_NUDGE_MARK)
from .gateway import PEN_RESTRICT_MARK
from .providers import TRANSPORT_ERROR_KINDS, transport_error_kind


class TraceError(Exception):
    """会话目录读不了（缺件／账坏）。"""


#: 提醒投递标记（**现读引擎常量**；键＝账上 `model.requested` 的标记名）。
NUDGE_MARKS: dict[str, str] = {
    STALL_NUDGE_MARK: "停滞提醒",
    STARVE_NUDGE_MARK: "写饥饿提醒",
    STARVE_INVESTIGATE_MARK: "写饥饿提醒（调查步）",
    NO_PROPOSAL_NUDGE_MARK: "无提案收口提醒",
    CONVERGE_NUDGE_MARK: "收敛提醒",
    WRAPUP_NUDGE_MARK: "催交提醒",
    DELIVERY_NUDGE_MARK: "交付提醒",
    RETRY_KICK_MARK: "打回通知",
    PEN_RESTRICT_MARK: "选笔执法提醒",
}

#: 五环的名字（顺序即断链排查顺序）。
RINGS = ("账本", "工件", "投影", "渲染", "上下文计划")

#: 死因分类：传输病（网关／端口病，不是模型的锅）。
TRANSPORT_CODES = ("network", "env")
#: 真判负的规则号。
TRUE_NEGATIVE_RULE = "AGT-08"
#: 传输病的理由特征（引擎发射点原文：网关 AGT-05 的文案）。
TRANSPORT_REASON_MARK = "模型调用失败"


def _text_of(value) -> str:
    """任意值 → 文本（对照用）。"""
    if isinstance(value, str):
        return value
    try:
        return canonical_json(value)
    except Exception:  # noqa: BLE001 —— 读数面不因一个怪物件整单失败
        return str(value)


def _json_escaped(text: str) -> str:
    """文本在 JSON 消息里的形态（换行等会被转义——对照渲染面必须用同一形态）。"""
    return json.dumps(str(text), ensure_ascii=False)[1:-1]


class SessionTrace:
    """会话账 → 逐环视图（只读；零 LLM；同账同输出）。"""

    def __init__(self, session_dir):
        self.dir = Path(session_dir).expanduser()
        ledger_path = self.dir / "ledger.ndjson"
        if not ledger_path.is_file():
            raise TraceError(f"不是会话目录（缺 ledger.ndjson）：{self.dir}")
        self.ledger = Ledger(ledger_path)
        self.artifacts = Artifacts(self.dir / "artifacts")
        self.events = list(self.ledger.events)
        self._fold()

    # ---- 折账（把事件流折成逐轮／逐调用视图）----

    def _fold(self) -> None:
        self.opened: dict = {}
        self.calls: list[dict] = []
        self.model_requests: list[dict] = []
        self.assembled: dict[tuple, dict] = {}
        self.rendered: dict[tuple, dict] = {}
        self.failures: list[dict] = []
        opened_inv: list[dict] = []
        # 重入形态配对面（bench 终批审计修复批 2026-12-04）：apply 拒收打回
        # （engine._bounce_apply_rejection）让产提案步**轮号从 0 重来**——同
        # (actor, turn) 键合法地出现两条装配两条请求。请求的归档原文必须按
        # **账本顺序**绑它前面最近的一条同 actor 装配；「首件占位」的键折叠
        # 会把重入请求错绑到打回前的旧装配上（grep 对 t0 归档请求串零命中的
        # 病根）。无重入的会话两条路同键同件，读数逐字节不漂。
        current_assembly: dict[str, dict] = {}
        for i, ev in enumerate(self.events):
            etype = str(ev.get("type") or "")
            payload = ev.get("payload") or {}
            if etype == "session.opened":
                self.opened = dict(payload)
            elif etype == "tool.invoked":
                opened_inv.append({
                    "index": i, "actor": str(payload.get("actor") or ""),
                    "tool": str(payload.get("tool") or ""),
                    "turn": int(payload.get("turn") or 0),
                    "step": str(payload.get("step") or ""),
                    "args_ref": str(payload.get("args_ref") or ""),
                    "args_hash": str(payload.get("args_hash") or ""),
                })
            elif etype in ("tool.returned", "tool.rejected"):
                row = {
                    "index": i, "result_index": i,
                    "actor": str(payload.get("actor") or ""),
                    "tool": str(payload.get("tool") or ""),
                    "turn": -1, "step": str(payload.get("step") or ""),
                    "args_ref": "", "args_hash": str(payload.get("args_hash") or ""),
                    "outcome": "ok" if etype == "tool.returned" else "rejected",
                    "out_hash": str(payload.get("out_hash") or ""),
                    "rule": str(payload.get("rule") or ""),
                    "reason_code": str(payload.get("reason_code") or ""),
                    "detail": str(payload.get("detail") or ""),
                    "summary": dict(payload.get("summary") or {}),
                }
                # 配对：最近一个同 actor／tool／args_hash 的未闭合 invoked
                for k in range(len(opened_inv) - 1, -1, -1):
                    cand = opened_inv[k]
                    if (cand["actor"] == row["actor"]
                            and cand["tool"] == row["tool"]
                            and cand["args_hash"] == row["args_hash"]):
                        row["turn"] = cand["turn"]
                        row["args_ref"] = cand["args_ref"]
                        row["index"] = cand["index"]
                        opened_inv.pop(k)
                        break
                self.calls.append(row)
            elif etype == "context.assembled":
                actor = str(payload.get("actor") or "")
                key = (actor, int(payload.get("turn") or 0))
                self.assembled.setdefault(key, dict(payload))
                current_assembly[actor] = dict(payload)
            elif etype == "model.requested":
                actor = str(payload.get("actor") or "")
                key = (actor, int(payload.get("turn") or 0))
                self.model_requests.append({"index": i, "key": key, "actor": actor,
                                      "turn": key[1], "payload": dict(payload),
                                      "asm": current_assembly.get(actor)})
            elif etype == "model.rendered":
                key = (str(payload.get("actor") or ""), int(payload.get("turn") or 0))
                self.rendered.setdefault(key, dict(payload))
            elif etype in ("task.failed", "task.completed"):
                self.failures.append({"index": i, "type": etype,
                                      "payload": dict(payload)})

    # ---- 读工件 ----

    def artifact(self, ref):
        """取工件（取不回即 None——调用方自己判，不猜）。"""
        if not str(ref or "").strip():
            return None
        try:
            return self.artifacts.get(str(ref))
        except Exception:  # noqa: BLE001 —— 物件坏了／被删＝读数面报缺，不整单炸
            return None

    def args_of(self, row: dict) -> dict:
        """调用入参（从账上 args_ref 取回；取不回即空表）。"""
        obj = self.artifact(row.get("args_ref"))
        return obj if isinstance(obj, dict) else {}

    # ---- 请求侧 ----

    def request_artifact(self, key: tuple) -> dict | None:
        """该轮归档的 request 原文（`context.assembled.payload_ref` 指向的物件）。

        旧键面 `(actor, turn)`：无重入的会话一键一装，读数不变；重入会话请用
        `request_artifact_of`（按请求事件绑它自己的装配，见 `_fold` 配对面）。
        """
        ctx = self.assembled.get(key)
        if not ctx:
            return None
        ref = str(ctx.get("payload_ref") or "")
        obj = self.artifact(ref) if ref else None
        return obj if isinstance(obj, dict) else None

    def request_artifact_of(self, req: dict | None) -> dict | None:
        """**这条请求**的归档原文——绑它前面最近的一条同 actor 装配（重入友好）。"""
        if not req:
            return None
        asm = req.get("asm") or {}
        ref = str(asm.get("payload_ref") or "")
        obj = self.artifact(ref) if ref else None
        return obj if isinstance(obj, dict) else None

    def notices_of(self, req: dict | None) -> list[str]:
        """这条请求的 notices 绑定（提醒走的唯一真送达通道）。"""
        req_obj = self.request_artifact_of(req)
        if not req_obj:
            return []
        out = []
        for item in req_obj.get("notices") or []:
            if isinstance(item, str) and item.strip():
                out.append(item)
        return out

    def next_request_after(self, index: int, actor: str) -> dict | None:
        """调用之后**同一 actor**的下一轮模型请求（结果进历史后的那一轮）。"""
        for req in self.model_requests:
            if req["index"] > index and req["actor"] == actor:
                return req
        return None

    def _dose_target(self, dose: dict) -> dict:
        """这味药对应的**那一轮请求**（请求事件本体，不是 (actor, turn) 键）。

        - tool_result 通道：调用之后同一 actor 的下一轮请求；
        - notices 通道：带标记的那一轮请求本身（event_index 即请求事件位）；
        - 找不到请求（该 actor 再无模型请求）→ 无装配的伪请求：渲染走按账
          fold 重建，与旧口径逐字节同。
        """
        if dose.get("channel") == "tool_result":
            req = self.next_request_after(int(dose["event_index"]),
                                          str(dose.get("actor") or ""))
            if req is not None:
                return req
        else:
            for req in self.model_requests:
                if req["index"] == int(dose["event_index"]):
                    return req
        actor = str(dose.get("actor") or "")
        return {"index": int(dose["event_index"]), "key": (actor, int(dose.get("turn") or 0)),
                "actor": actor, "turn": int(dose.get("turn") or 0),
                "payload": {}, "asm": None}

    def rebuild_request(self, key: tuple, before_index: int | None = None) -> dict:
        """按账 fold 重建一轮 request（无归档原文时的兜底口径）。"""
        actor = key[0]
        history = []
        for row in self.calls:
            if row["actor"] != actor:
                continue
            if before_index is not None and row["result_index"] > before_index:
                continue
            raw = self.artifact(row.get("out_hash"))
            if not isinstance(raw, dict):
                continue
            history.append({"tool": row["tool"], "args": self.args_of(row),
                            "result": raw, "out_hash": row["out_hash"]})
        return {"charter": "", "task": str(self.opened.get("task") or ""),
                "history": history, "notices": []}

    def request_for(self, req: dict, before_index: int | None = None) -> tuple[dict, str]:
        """该轮 request：归档原文优先（按请求绑自己的装配）；无归档则按账 fold 重建。"""
        archived = self.request_artifact_of(req)
        if archived:
            return archived, "archived"
        return self.rebuild_request(req["key"], before_index), "ledger"

    def render(self, req: dict, before_index: int | None = None) -> tuple[list[dict], str, str]:
        """重建该轮 request 并用**现仓**渲染器渲染 → `(messages, 来源, 错误)`。"""
        request, source = self.request_for(req, before_index)
        try:
            messages, _dropped, _reshaped = providers.build_messages(request)
        except Exception as exc:  # noqa: BLE001 —— 渲染炸了＝第④环断，报原文
            return [], source, str(exc)
        return messages, source, ""

    @staticmethod
    def messages_blob(messages: list[dict]) -> str:
        """渲染出的消息全文（模型可见层的机械对照面）。"""
        parts = []
        for msg in messages:
            if not isinstance(msg, dict):
                continue
            content = msg.get("content")
            parts.append(content if isinstance(content, str) else _text_of(content))
            calls = msg.get("tool_calls")
            if calls:
                parts.append(_text_of(calls))
        return "\n".join(parts)

    # ---- 药单 ----

    def doses(self) -> list[dict]:
        """会话里的每一味「药」（三来源面；无原文者不计入药单）。"""
        out: list[dict] = []
        # ① 拒收药：`tool.rejected` 事件（拒收原文）。
        for row in self.calls:
            if row["outcome"] != "rejected":
                continue
            raw = self.artifact(row.get("out_hash"))
            if isinstance(raw, dict):
                text = str(raw.get("error") or "")
            else:
                # 工件取不回（被删／坏了）——药单仍要列出这味药：断链正是要报的事。
                text = str(row.get("detail") or "")
            if not text.strip():
                continue
            out.append({
                "dose_id": f"rejected@{str(row['out_hash'])[:8]}",
                "kind": "rejected", "channel": "tool_result", "label": "拒收原文",
                "actor": row["actor"], "tool": row["tool"], "turn": row["turn"],
                "text": text, "out_hash": row["out_hash"],
                "event_index": row["index"], "mark": "", "rule": row["rule"],
            })
        # ② 失败摘录药：`tool.returned` 且 run_tests 且 fail（failure_excerpt）。
        for row in self.calls:
            if row["outcome"] != "ok" or row["tool"] != "run_tests":
                continue
            raw = self.artifact(row.get("out_hash"))
            if not isinstance(raw, dict):
                # 工件取不回（被删／坏了）：原文只在件里，无从定位——仍列进药单，
                # 断链由第②环报（审计不许把断链静默丢掉）。
                out.append({
                    "dose_id": f"excerpt@{str(row['out_hash'])[:8]}",
                    "kind": "excerpt", "channel": "tool_result", "label": "失败摘录",
                    "actor": row["actor"], "tool": row["tool"], "turn": row["turn"],
                    "text": "", "out_hash": row["out_hash"],
                    "event_index": row["index"], "mark": "", "rule": "",
                })
                continue
            if raw.get("passed") is not False:
                continue
            text = str(raw.get("failure_excerpt") or "")
            if not text.strip():
                continue          # pass 局／无摘录＝不是药
            out.append({
                "dose_id": f"excerpt@{str(row['out_hash'])[:8]}",
                "kind": "excerpt", "channel": "tool_result", "label": "失败摘录",
                "actor": row["actor"], "tool": row["tool"], "turn": row["turn"],
                "text": text, "out_hash": row["out_hash"],
                "event_index": row["index"], "mark": "", "rule": "",
            })
        # ③ 提醒药：带提醒标记的 `model.requested`（标记名现读引擎常量）。
        for req in self.model_requests:
            marks = [m for m in NUDGE_MARKS if req["payload"].get(m)]
            if not marks:
                continue
            notices = self.notices_of(req)
            text = "\n".join(notices)
            out.append({
                "dose_id": f"nudge@{req['actor']}t{req['turn']}:{marks[0]}",
                "kind": "nudge", "channel": "notices",
                "label": "／".join(NUDGE_MARKS[m] for m in marks),
                "actor": req["actor"], "tool": "", "turn": req["turn"],
                "text": text, "out_hash": "",
                "event_index": req["index"], "mark": marks[0], "rule": "",
                "marks": marks, "notices": notices,
            })
        out.sort(key=lambda d: (int(d["event_index"]), d["dose_id"]))
        return out

    # ---- 送达链审计（--chain）----

    def chain(self) -> list[dict]:
        """逐环验每一味药 → 五环各报 ✓／✗（任一环 ✗ 即断链）。"""
        return [self._chain_one(dose) for dose in self.doses()]

    def _chain_one(self, dose: dict) -> dict:
        rings: list[dict] = []
        text = str(dose.get("text") or "")
        channel = dose.get("channel")

        # ① 账本事件在
        ok1 = 0 <= int(dose["event_index"]) < len(self.events)
        rings.append({"ring": 1, "no": "①", "name": "账本", "ok": ok1,
                      "break_label": "①账本缺失",
                      "detail": f"事件 #{dose['event_index']} 在账上"
                                + (f"（标记 {dose['mark']}）" if dose.get("mark") else "")})

        # ② 工件在（照环④双形比对：物件是 JSON——多行原文在件里是转义形，
        #    只拿原文比对＝多行摘录药大量假阴性，bench 复核批 2026-12-04 实锤）
        if channel == "tool_result":
            raw = self.artifact(dose.get("out_hash"))
            raw_text = _text_of(raw) if isinstance(raw, dict) else ""
            ok2 = bool(raw_text) and bool(text) \
                and (text in raw_text or _json_escaped(text) in raw_text)
            detail2 = (f"工件 {str(dose.get('out_hash'))[:8]} 取回得到，原文在件里"
                       if ok2 else
                       f"工件 {str(dose.get('out_hash'))[:8]} 取不回或原文不在件里")
            raw_result = raw if isinstance(raw, dict) else {}
        else:
            req_obj = self.request_artifact_of(self._dose_target(dose))
            ok2 = isinstance(req_obj, dict)
            detail2 = ("归档请求原文取回得到" if ok2 else "该轮没有归档请求原文（取不回）")
            raw_result = {}
        rings.append({"ring": 2, "no": "②", "name": "工件", "ok": ok2,
                      "break_label": "②工件缺失", "detail": detail2})

        # ③ 投影后含原文（调现仓 _project_result／提醒绑定的原文逐字在；
        #    照环④双形比对——投影面是 JSON 序列化文本，多行原文以转义形在场）
        if channel == "tool_result":
            projected, dropped = providers._project_result(dose.get("tool", ""),
                                                            raw_result)
            proj_text = _text_of(projected)
            ok3 = bool(text) and (text in proj_text
                                  or _json_escaped(text) in proj_text)
            if not ok3:
                detail3 = (f"dropped=[{','.join(dropped)}]" if dropped
                           else ("原文无从定位（工件取不回）" if not text
                                 else "投影后原文不在（投影结果非表）"))
                break_label = "③投影丢弃" if dropped else "③投影丢失"
            else:
                detail3 = ("投影字段=" + ",".join(sorted(projected))
                           if isinstance(projected, dict) else "投影结果不是表")
                if dropped:
                    detail3 += f"｜丢弃={','.join(dropped)}"
                break_label = "③投影丢弃"
        else:
            notices = self.notices_of(self._dose_target(dose))
            ok3 = bool(text) and text in "\n".join(notices)
            detail3 = (f"提醒原文在请求 notices 绑定里（{len(notices)} 条）" if ok3 else
                       "提醒原文不在请求的 notices 绑定里（或该轮没有归档请求原文）")
            break_label = "③投影丢弃"
        rings.append({"ring": 3, "no": "③", "name": "投影", "ok": ok3,
                      "break_label": break_label, "detail": detail3})

        # ④ 渲染后含原文（重建该轮 request → 现仓 build_messages → 全文 grep）
        target = self._dose_target(dose)
        before = int(dose["event_index"])
        messages, source, err = self.render(target, before)
        if err:
            ok4 = False
            detail4 = f"渲染失败：{err}"
        else:
            blob = self.messages_blob(messages)
            ok4 = bool(text) and (text in blob or _json_escaped(text) in blob)
            detail4 = f"{source} request → 渲染 {len(messages)} 条消息"
        rings.append({"ring": 4, "no": "④", "name": "渲染", "ok": ok4,
                      "break_label": "④渲染丢失", "detail": detail4})

        # ⑤ 下一轮请求的上下文计划含对应节（ctx 工件 sections 有 id 即算）
        ctx = target.get("asm")
        if not ctx:
            rings.append({"ring": 5, "no": "⑤", "name": "上下文计划", "ok": None,
                          "break_label": "⑤上下文计划缺节",
                          "detail": "该轮没有 ctx 装配事件（本会话不用上下文装配）"})
        else:
            blob = self.artifact(ctx.get("ctx_ref"))
            sections = blob.get("sections") if isinstance(blob, dict) else None
            if channel == "tool_result":
                want = f"tool:{str(dose.get('out_hash'))[:8]}"
                ids = [str(s.get("id") or "") for s in (sections or [])
                       if isinstance(s, dict)]
                ok5 = want in ids
                detail5 = (f"含对应节 {want}" if ok5
                           else f"ctx 装配单没有对应节 {want}（现有 {len(ids)} 节）")
            else:
                # 提醒不进 ctx 小节（引擎把提醒装进 request["notices"]）——
                # 对应节判「该轮 ctx 装配单在场且非空」。
                ids = [str(s.get("id") or "") for s in (sections or [])
                       if isinstance(s, dict)]
                ok5 = bool(ids)
                detail5 = (f"该轮 ctx 装配单在场（{len(ids)} 节）" if ok5
                           else "该轮 ctx 装配单缺小节")
            rings.append({"ring": 5, "no": "⑤", "name": "上下文计划", "ok": ok5,
                          "break_label": "⑤上下文计划缺节", "detail": detail5})

        broken = None
        for ring in rings:
            if ring["ok"] is False:
                broken = ring
                break
        return {
            "dose_id": dose["dose_id"], "kind": dose["kind"],
            "channel": dose["channel"], "label": dose["label"],
            "actor": dose["actor"], "tool": dose.get("tool", ""),
            "turn": dose["turn"], "mark": dose.get("mark", ""),
            "out_hash": dose.get("out_hash", ""),
            "event_index": dose["event_index"],
            "text": text,
            "rings": rings,
            "delivered": broken is None,
            "break_at": (broken.get("break_label") or
                         f"{broken.get('no', '')}{broken['name']}环") if broken else "",
            "break_detail": (broken["detail"] if broken else ""),
        }

    # ---- 轮迹（--turns／--turn N）----

    def turns(self) -> list[dict]:
        """逐轮一行（轮号／工具／args 摘要／返回形态／模型可见字段名／测试结果）。"""
        rows = []
        for call in self.calls:
            raw = self.artifact(call.get("out_hash"))
            raw = raw if isinstance(raw, dict) else {}
            visible = []
            if raw:
                try:
                    projected, _dropped = providers._project_result(call["tool"], raw)
                    visible = sorted(projected) if isinstance(projected, dict) else []
                except Exception:  # noqa: BLE001
                    visible = []
            tests = ""
            if call["tool"] == "run_tests":
                passed = raw.get("passed")
                tests = "过" if passed is True else ("败" if passed is False else "？")
            rows.append({
                "turn": call["turn"],
                "actor": call["actor"],
                "tool": call["tool"],
                "args_summary": self.args_summary(self.args_of(call)),
                "outcome": call["outcome"],
                "reason_code": call.get("reason_code") or call.get("rule") or "",
                "visible_fields": visible,
                "tests": tests,
                "out_hash": call.get("out_hash", ""),
                "event_index": call["index"],
            })
        rows.sort(key=lambda r: (int(r["turn"]), int(r["event_index"])))
        return rows

    @staticmethod
    def args_summary(args: dict) -> str:
        """args 摘要（path／pattern／补丁 old 字节数等）。"""
        if not isinstance(args, dict) or not args:
            return ""
        bits = []
        for key in ("path", "pattern", "symbol", "label"):
            value = args.get(key)
            if isinstance(value, str) and value.strip():
                bits.append(f"{key}={value}")
        if "old" in args:
            bits.append(f"old={len(str(args.get('old')).encode('utf-8'))}B")
        if "new" in args:
            bits.append(f"new={len(str(args.get('new')).encode('utf-8'))}B")
        for key in ("cmd", "message", "content"):
            value = args.get(key)
            if isinstance(value, str) and value.strip():
                bits.append(f"{key}={value[:40]}")
        return " ".join(bits)

    def turn_detail(self, turn: int) -> dict:
        """某一轮的渲染消息全文（模型可见的 tool_result／prompt 段落逐条列）。"""
        rows = []
        for req in self.model_requests:
            if req["turn"] != int(turn):
                continue
            messages, source, err = self.render(req, req["index"])
            rows.append({
                "actor": req["actor"], "turn": req["turn"],
                "source": source, "error": err,
                "messages": [
                    {"role": str(m.get("role") or ""),
                     "content": (m.get("content") if isinstance(m.get("content"), str)
                                 else _text_of(m.get("content"))),
                     "tool_calls": _text_of(m.get("tool_calls")) if m.get("tool_calls") else ""}
                    for m in messages if isinstance(m, dict)
                ],
            })
        return {"turn": int(turn), "rows": rows}

    # ---- 查字（--grep）----

    def grep(self, text: str) -> dict:
        """查 TEXT 是否出现在模型可见层——逐轮报，列轮号。

        可搜面两块（bench 终批审计修复批 2026-12-04：归档请求纳入可搜面）：
          ① 渲染 messages（该轮 request 过现仓 build_messages 的渲染全文）；
          ② 该轮**归档请求原文**（archived request——它就是当时发出去的模型
            可见面本体；apply 打回的重入轮通知就住在重入轮归档请求的 notices
            里，「首件占位」的装配索引让这一轮整块漏出可搜面）。
        两块任一命中即算命中；两块都没有＝真缺失，照旧不命中。
        """
        needle = str(text)
        rows = []
        hits = []
        for req in self.model_requests:
            messages, source, err = self.render(req, req["index"])
            blob = self.messages_blob(messages)
            hit_render = (not err) and (needle in blob or _json_escaped(needle) in blob)
            archived = self.request_artifact_of(req)
            hit_archived = False
            if isinstance(archived, dict):
                arch_text = _text_of(archived)
                hit_archived = bool(needle) and \
                    (needle in arch_text or _json_escaped(needle) in arch_text)
            hit = bool(hit_render or hit_archived)
            if hit:
                hits.append({"actor": req["actor"], "turn": req["turn"]})
            rows.append({"actor": req["actor"], "turn": req["turn"],
                         "source": source, "hit": hit, "error": err,
                         "messages": len(messages)})
        return {"text": needle, "hits": hits, "rows": rows}

    # ---- 死因分类（--deaths）----

    @staticmethod
    def _is_transport_death(payload: dict, rule: str, reason: str, code: str) -> bool:
        """传输病判据（与 bench runner 死因判据同源，2026-12-04 修复批对齐）：

          ① 账上结构化 `transport_kind`（runner session_death_detail 的首选判据，
             引擎 transport_death_fields 落盘的结构化字段，值住 providers 闭集）；
          ② reason 摘掉网关「模型调用失败：」头后有传输契约括号头
             （providers.transport_error_kind——契约形，不是自由文本反推）；
          ③ 旧账启发（无结构化字段的年代）：AGT-05＋network/env 失败类，或
             reason 带网关 AGT-05 文案头。
        """
        if str(payload.get("transport_kind") or "") in TRANSPORT_ERROR_KINDS:
            return True
        body = reason.removeprefix(GATEWAY_TRANSPORT_MARK).strip()
        if transport_error_kind(body):
            return True
        return (rule == "AGT-05" and code in TRANSPORT_CODES) \
            or TRANSPORT_REASON_MARK in reason

    def deaths(self) -> dict:
        """终局死因分类（判据与 bench runner 死因分类同源）：

          - transport     传输病（网关／端口病，不是模型的锅）——判据见
            `_is_transport_death`；
          - deterministic 确定性引擎死（独立桶，bench 终批审计修复批新增）：
            rule=AGT-05 且 reason_code=real（`engine.ENGINE_FAILURE_CODE`——
            引擎落账复核后的签名，runner `engine_death` 同款）——渲染政策缺项、
            装配失败关闭这类确定性引擎故障，不冒标 transport、不混 other；
          - true_negative 真判负（AGT-08）；
          - 其余按 rule 原文列（other，如打回用尽／强制收口等真失败）。

        历史账字节不改：老账没有结构化字段与 real 复核签名时按旧启发如实归类。
        """
        rows = []
        transport = 0
        deterministic = 0
        true_negative = 0
        others: dict[str, int] = {}
        for row in self.failures:
            payload = row["payload"]
            rule = str(payload.get("rule") or "")
            reason = str(payload.get("reason") or "")
            code = str(payload.get("reason_code") or "")
            if row["type"] == "task.completed":
                kind = "completed"
            elif self._is_transport_death(payload, rule, reason, code):
                kind = "transport"
                transport += 1
            elif rule == "AGT-05" and code == ENGINE_FAILURE_CODE:
                kind = "deterministic"
                deterministic += 1
            elif rule == TRUE_NEGATIVE_RULE:
                kind = "true_negative"
                true_negative += 1
            else:
                kind = "other"
                others[rule or "（无规则号）"] = others.get(rule or "（无规则号）", 0) + 1
            rows.append({"index": row["index"], "type": row["type"], "kind": kind,
                         "rule": rule, "reason_code": code, "reason": reason})
        return {"deaths": rows, "transport": transport,
                "deterministic": deterministic,
                "true_negative": true_negative, "others": others,
                "terminals": len(rows)}


# ---------------------------------------------------------------------------
# 出口面：文本行 ＋ 同构 JSON
# ---------------------------------------------------------------------------

def _ring_mark(ring: dict) -> str:
    if ring["ok"] is True:
        return "✓"
    if ring["ok"] is False:
        return "✗"
    return "—"


def chain_text(rows: list[dict]) -> list[str]:
    """送达链审计的人读面。"""
    lines = ["【送达链审计】逐环五环：" + " ".join(
        f"{no}{name}" for no, name in zip("①②③④⑤", RINGS))]
    for row in rows:
        rings = " ".join(f"{_ring_mark(r)}{r['name']}" for r in row["rings"])
        head = (f"药 {row['dose_id']}｜{row['label']}"
                f"｜轮 {row['turn']}｜{row['actor']}"
                + (f"｜{row['tool']}" if row.get("tool") else "")
                + f"｜{rings}")
        lines.append(head)
        for ring in row["rings"]:
            lines.append(f"    {_ring_mark(ring)} {ring.get('no', '')}{ring['name']}：{ring['detail']}")
        if row["break_at"]:
            lines.append(f"    ⛔ 断链：{row['break_at']}——{row['break_detail']}")
    passed = sum(1 for r in rows if r["delivered"])
    broken = [r for r in rows if not r["delivered"]]
    lines.append(f"送达 {passed}/{len(rows)} 药全通")
    for row in broken:
        lines.append(f"断链清单：{row['dose_id']}｜{row['break_at']}｜{row['break_detail']}")
    if not broken:
        lines.append("断链清单：无")
    return lines


def turns_text(rows: list[dict]) -> list[str]:
    """轮迹的人读面。"""
    lines = ["【轮迹】轮号｜工具｜args｜返回形态｜模型可见字段｜测试"]
    for row in rows:
        outcome = row["outcome"] + (f"({row['reason_code']})" if row["reason_code"] else "")
        lines.append(
            f"{row['turn']}｜{row['tool']}｜{row['args_summary'] or '—'}"
            f"｜{outcome}｜{','.join(row['visible_fields']) or '—'}"
            f"｜{row['tests'] or '—'}")
    return lines


def turn_text(detail: dict) -> list[str]:
    """某一轮的渲染消息全文（人读面）。"""
    lines = [f"【第 {detail['turn']} 轮渲染消息】"]
    for row in detail["rows"]:
        lines.append(f"— {row['actor']} t{row['turn']}（来源 {row['source']}）")
        if row["error"]:
            lines.append(f"    渲染失败：{row['error']}")
        for msg in row["messages"]:
            body = msg["content"] or ""
            lines.append(f"    [{msg['role']}] {body}")
            if msg["tool_calls"]:
                lines.append(f"    [tool_calls] {msg['tool_calls']}")
    if not detail["rows"]:
        lines.append("（该轮没有模型请求）")
    return lines


def grep_lines(report: dict) -> list[str]:
    """查字的人读面。"""
    lines = [f"【模型可见层查字】{report['text']}"]
    for row in report["rows"]:
        lines.append(f"轮 {row['turn']}｜{row['actor']}｜"
                     + ("命中" if row["hit"] else "未命中")
                     + (f"（{row['error']}）" if row["error"] else ""))
    lines.append("命中轮号：" + ("、".join(str(h["turn"]) for h in report["hits"]) or "无"))
    return lines


#: 死因分类的人读标签（JSON 里仍用机器键）。
DEATH_LABELS = {"transport": "传输病", "deterministic": "确定性引擎死",
                "true_negative": "真判负",
                "other": "其余", "completed": "完成"}


def deaths_text(report: dict) -> list[str]:
    """死因分类的人读面。"""
    lines = ["【死因分类】"]
    for row in report["deaths"]:
        lines.append(f"#{row['index']} {row['type']}｜{DEATH_LABELS.get(row['kind'], row['kind'])}"
                     f"｜rule={row['rule'] or '—'}"
                     f"｜reason_code={row['reason_code'] or '—'}"
                     f"｜{row['reason']}")
    lines.append(f"汇总：传输病 {report['transport']}／确定性引擎死 "
                 f"{report.get('deterministic', 0)}／真判负 {report['true_negative']}"
                 f"／终局 {report['terminals']}")
    for rule, count in sorted(report["others"].items()):
        lines.append(f"其余（按 rule 原文）：{rule} × {count}")
    return lines


def run(session_dir, mode: str = "chain", turn: int | None = None,
        grep_text: str = "") -> dict:
    """跑一次审计 → `{"text": [行], "json": {...}}`（JSON 与文本同构，只加不减）。"""
    st = SessionTrace(session_dir)
    detail: dict = {
        "session_dir": str(st.dir),
        "mode": mode,
        "ledger_events": len(st.events),
        "calls": len(st.calls),
        "model_requests": len(st.model_requests),
        "doses": 0,
        "chain": None,
        "turns": None,
        "turn": None,
        "grep": None,
        "deaths": None,
        "verdict": "",
    }
    lines: list[str] = []
    if mode == "chain":
        rows = st.chain()
        detail["chain"] = {"rows": rows}
        detail["doses"] = len(rows)
        passed = sum(1 for r in rows if r["delivered"])
        detail["verdict"] = f"送达 {passed}/{len(rows)} 药全通"
        lines = chain_text(rows)
    elif mode == "turns":
        rows = st.turns()
        detail["turns"] = {"rows": rows}
        lines = turns_text(rows)
        detail["verdict"] = f"轮迹 {len(rows)} 行"
    elif mode == "turn":
        detail["turn"] = st.turn_detail(int(turn or 0))
        lines = turn_text(detail["turn"])
        detail["verdict"] = f"第 {int(turn or 0)} 轮渲染消息"
    elif mode == "grep":
        detail["grep"] = st.grep(grep_text)
        lines = grep_lines(detail["grep"])
        detail["verdict"] = (f"命中 {len(detail['grep']['hits'])} 轮")
    elif mode == "deaths":
        detail["deaths"] = st.deaths()
        lines = deaths_text(detail["deaths"])
        detail["verdict"] = (f"传输病 {detail['deaths']['transport']}"
                             f"／确定性引擎死 {detail['deaths'].get('deterministic', 0)}"
                             f"／真判负 {detail['deaths']['true_negative']}")
    else:
        raise TraceError(f"不认的子命令：{mode}")
    return {"text": lines, "json": detail}

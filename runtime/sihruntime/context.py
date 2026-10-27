"""上下文装配适配器（运行时侧）：把代理状态翻译成装配单，调法源侧装配器。

判据不进口：种类的装载面、单元预算、份额、丢弃策略全部住
`core/law/context-kinds.toml`，由 `py/context_assembler.py` 求值；本件只做三件事——
把 charter／task／工具定义／工具结果／历史摘要翻成小节、把工具结果机械过滤一遍、
把装配结果整理成请求与账本事件面。

用的法条：CTX-01 装配、CTX-02/14 预算、CTX-03 丢弃留痕、CTX-04 规范形、
CTX-05 入选有据、CTX-09 工具结果不可信、CTX-15 种类已声明、CTX-16 单元超限转指针。
"""
from __future__ import annotations

import importlib.util
import json
import math
import os
import sys
from pathlib import Path

from .canon import sha16
from .devices import PLATES

ROOT = Path(__file__).resolve().parents[2]          # sihankor/（仓根）
LAW_MODULE = Path(os.environ.get("SIH_CONTEXT_ASSEMBLER",
                                 ROOT / "py" / "context_assembler.py"))
KINDS = Path(os.environ.get("SIH_CONTEXT_KINDS",
                            ROOT / "core" / "law" / "context-kinds.toml"))
ESTIMATOR = "est:chars4@1"
LONG_TEXT = 16000        # 约等于 tool-result 单元预算（4000 token×4 字符）；再长即转指针

_MOD = None
_REG = None
_REG_MTIME = None


class ContextError(Exception):
    """装配不了：法源侧缺件、装配器拒装、或预算/种类不合口径（fail-closed）。"""


def est_tokens(text: str) -> int:
    """一 token 约四字符（估算器铭牌 est:chars4@1；只作估算，事件里如实记来源）。"""
    return max(1, int(math.ceil(len(text) / 4)))


def _assembler():
    global _MOD
    if _MOD is not None:
        return _MOD
    if not LAW_MODULE.is_file():
        raise ContextError(f"法源侧装配器不在场：{LAW_MODULE}（ctx@1 会话拒绝在无判据下开工）")
    spec = importlib.util.spec_from_file_location("sih_context_assembler", LAW_MODULE)
    if spec is None or spec.loader is None:
        raise ContextError(f"装配器加载失败：{LAW_MODULE}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("sih_context_assembler", mod)
    spec.loader.exec_module(mod)
    _MOD = mod
    return mod


def registry():
    """种类注册表（带 mtime 缓存；换册即重载，指纹随册走）。"""
    global _REG, _REG_MTIME
    mod = _assembler()
    try:
        mtime = KINDS.stat().st_mtime_ns
    except FileNotFoundError as exc:
        raise ContextError(f"种类注册表不在场：{KINDS}") from exc
    if _REG is None or _REG_MTIME != mtime:
        try:
            _REG = mod.load_registry(KINDS)
        except mod.AssembleError as exc:
            raise ContextError(f"种类注册表拒载：{exc}") from exc
        _REG_MTIME = mtime
    return _REG


def compact_result(result: dict) -> dict:
    """工具结果机械过滤 v1：标量与短文本留，长文本以占位回指物件库。"""
    out: dict = {}
    for key, val in result.items():
        if isinstance(val, str) and len(val) > LONG_TEXT:
            out[key] = f"…（长文已存物件库：{len(val)} 字符）"
        else:
            out[key] = val
    return out


def _short_args(args: dict) -> str:
    body = json.dumps(args, ensure_ascii=False, sort_keys=True)
    return body if len(body) <= 60 else body[:57] + "…"


def build_sections(agent: dict, task: str, history: list[dict]) -> list[dict]:
    sections: list[dict] = []
    charter = str(agent.get("charter", ""))
    sections.append({"id": f"charter:{agent['id']}", "kind": "charter",
                     "tokens": est_tokens(charter), "source": "agents.toml",
                     "content": charter, "version": sha16(charter)})
    sections.append({"id": "task", "kind": "task", "tokens": est_tokens(task),
                     "source": "user", "content": task, "version": sha16(task)})
    for name in agent.get("tools", []):
        plate = PLATES.get(name)
        if plate is None:
            continue
        text = f"{name}｜{plate['sig']}｜{plate['spec']}"
        sections.append({"id": f"tool-def:{name}", "kind": "tool-def",
                         "tokens": est_tokens(text), "source": "devices.PLATES",
                         "content": text, "match": "hit",
                         "query": f"charter:{agent['id']}", "version": sha16(text)})
    refs: list[str] = []
    for item in history:
        out_hash = str(item.get("out_hash", ""))
        if not out_hash:
            continue
        ref = f"artifact:{out_hash}.json"
        refs.append(ref)
        full = json.dumps(item.get("result", {}), ensure_ascii=False, sort_keys=True)
        body = json.dumps(compact_result(item.get("result", {})),
                          ensure_ascii=False, sort_keys=True)
        sections.append({"id": f"tool:{out_hash[:8]}", "kind": "tool-result",
                         "tokens": est_tokens(full), "source": str(item.get("tool", "")),
                         "content": body, "ref": ref, "filtered_from": ref,
                         "match": "hit", "trust": "untrusted", "version": out_hash,
                         "preview": body[:600]})
    if refs:
        lines = [f"{item.get('tool')}({_short_args(item.get('args', {}))}) → "
                 f"{_result_note(item.get('result', {}))}" for item in history[-6:]]
        summary = "\n".join(lines)
        sections.append({"id": "history:summary", "kind": "history",
                         "tokens": est_tokens(summary), "source": "ledger",
                         "content": summary, "refs": refs[-6:],
                         "version": sha16(summary)})
    return sections


def _result_note(result: dict) -> str:
    for key in ("passed", "applied", "returncode", "error", "sha", "path"):
        if key in result:
            return f"{key}={result[key]}"
    return "已返回"


def assemble_for_turn(*, agent: dict, task: str, history: list[dict], session: str,
                      turn: int, step: str, artifacts_dir: Path,
                      budget: int) -> dict:
    """装一轮上下文；返回 {blob, request}。拒装即抛 ContextError（不退回手拼上下文）。"""
    if not isinstance(budget, int) or budget <= 0:
        raise ContextError(f"代理 {agent['id']} 未声明每轮上下文预算（CTX-02／CTX-14）")
    mod = _assembler()
    reg = registry()
    plan = {"task": {"budget": budget, "agent": agent["id"], "round": turn},
            "section": build_sections(agent, task, history)}
    try:
        res = mod.assemble(plan, reg, Path(artifacts_dir))
    except mod.AssembleError as exc:
        raise ContextError(f"装配器拒装：{exc}") from exc

    cards = res["sections"]
    by_id = {c["id"]: c for c in cards}
    request_history: list[dict] = []
    for item in history:
        card = by_id.get(f"tool:{str(item.get('out_hash', ''))[:8]}")
        if card is None:
            continue                      # 被丢弃或被指针替换：模型看不到原文
        if card["mode"] == "pointer":
            payload = {"pointer": card["ref"], "size_tokens": card["size_tokens"],
                       "preview": card.get("preview", "")}
        else:
            payload = json.loads(card["content"])
        request_history.append({"tool": item.get("tool"), "args": item.get("args", {}),
                                "result": payload, "out_hash": item.get("out_hash")})
    charter_card = by_id.get(f"charter:{agent['id']}")
    task_card = by_id.get("task")
    request = {
        "agent": agent["id"],
        "charter": (charter_card.get("content", "") if charter_card
                    and charter_card["mode"] == "inline" else ""),
        "task": (task_card.get("content", "") if task_card
                 and task_card["mode"] == "inline" else ""),
        "turn": turn, "step": step, "session": session,
        "history": request_history,
        "tools": [name for name in agent.get("tools", [])
                  if f"tool-def:{name}" in by_id],
        "estimate_tokens": res["used_tokens"],
    }
    blob = {
        "ctx_version": res["ctx_version"],
        "kinds_version": res["kinds_version"],
        "estimator": ESTIMATOR,
        "tokens": res["used_tokens"],
        "budget": budget,
        "token_source": "estimate",
        "sections": [{"id": c["id"], "kind": c["kind"], "mode": c["mode"],
                      "tokens": c["tokens"], "version": c.get("version", ""),
                      "trust": c.get("trust", "")} for c in cards],
        "dropped": res["dropped"],
        "candidates": [s["id"] for s in plan["section"]],
    }
    return {"blob": blob, "request": request}


def verify_session(session, agent_budgets: dict[str, int]) -> list[str]:
    """ctx@1 会话的账本复核（RUL context-ledger §三）：空列表＝过。"""
    events = session.ledger.events
    problems: list[str] = []
    opened = next((e for e in events if e["type"] == "session.opened"), None)
    if opened is None or opened["payload"].get("ctx_schema") != "ctx@1":
        return problems                     # 旧会话豁免，不追改
    mod = _assembler()
    reg = registry()
    declared = set(reg["kinds"])
    assembled: dict[tuple[str, int], dict] = {}
    for i, ev in enumerate(events):
        if ev["type"] == "context.assembled":
            p = ev["payload"]
            key = (p.get("actor"), int(p.get("turn", -1)))
            if key in assembled:
                problems.append(f"#{i} 同一轮出现两条 context.assembled（{key[0]} t{key[1]}）")
            assembled[key] = p
            try:
                blob = session.artifacts.get(p.get("ctx_ref", ""))
            except Exception as exc:  # noqa: BLE001
                problems.append(f"#{i} ctx_ref 取不到正文：{exc}（AGT-13 指空）")
                continue
            if blob.get("ctx_version") != p.get("ctx_version"):
                problems.append(f"#{i} 物件里的 ctx_version 与事件所记不符")
            for sec in blob.get("sections", []):
                if sec.get("kind") not in declared:
                    problems.append(f"#{i} 小节 {sec.get('id')} 的种类 {sec.get('kind')!r} 未在注册表声明（CTX-15）")
            kept = {s.get("id") for s in blob.get("sections", [])}
            dropped = {d.get("id") for d in blob.get("dropped", [])}
            for sid in blob.get("candidates", []):
                if sid not in kept and sid not in dropped:
                    problems.append(f"#{i} 候选 {sid} 既没装也没留痕（CTX-03）")
    seen_req: dict[tuple[str, int], int] = {}
    spend: dict[str, int] = {}
    for i, ev in enumerate(events):
        if ev["type"] != "model.requested":
            continue
        p = ev["payload"]
        key = (p.get("actor"), int(p.get("turn", -1)))
        seen_req[key] = seen_req.get(key, 0) + 1
        if key not in assembled:
            problems.append(f"#{i} model.requested 无配对 context.assembled（{key[0]} t{key[1]}）")
        elif p.get("ctx_version") != assembled[key].get("ctx_version"):
            problems.append(f"#{i} 请求的 ctx_version 与装配事件不符")
        spend[p.get("actor")] = spend.get(p.get("actor"), 0) + int(
            p.get("input_tokens", p.get("estimate_tokens", 0)))
    for ev in events:
        if ev["type"] == "model.responded":
            a = ev["payload"].get("actor")
            spend[a] = spend.get(a, 0) + int(ev["payload"].get("tokens", 0))
    for actor, used in sorted(spend.items()):
        cap = int(agent_budgets.get(actor, 0))
        if cap and used > cap:
            problems.append(f"{actor} 花费 {used} 超 token 预算 {cap}（AGT-06／CTX-10）")
    return problems

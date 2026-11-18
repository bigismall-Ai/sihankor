"""意图拆解席适配层（exp-intent-loop 二期）——组件契约＋内置适配器＋机械回退。

输入红线（用户裁定 2026-11-18）：**只有人话（任务文/考卷）＋LLM 内容（上局输出）
＋验收节点清单**——除此之外零输入（防过拟合的结构保证）。
输出两形：
  入口形 list[leaf]：每叶 {leaf_id, nodes, acceptance_cmd, rationale}
  再过形 dict 改动卡：{claims_changed, verdict_per_node, leftover, pass}
拆解席不可用/越形 → 回退机械切块（splitter.split_units）＋fallback 标记如实记
（增强缺席不瘫痪、不静默冒充）。

施工面（②-a 收稿）：
  * decompose_entry 入口形：席在场 → 组结构化提示词→解析→校形（叶 nodes 并集
    恰为全节点／acceptance_cmd 非空／leaf_id 唯一）；席缺席或越形 → 机械切块
    回退（越形在本件内 raise IntentSeatError 并由本件自捕转回退——入口面必须
    永远交出一组可用的叶，增强缺席不瘫痪）。
  * recheck_step 再过形：席在场 → 组提示词→解析→校形（verdict_per_node 在场
    且逐个覆盖传入节点）；席缺席 → 缺席卡（pass=True＋gate_absent=True，如实
    记缺席，不静默冒充）；越形 → raise IntentSeatError（调用方打回本叶）。
  * make_builtin_seat 内置适配器：sihruntime.providers.make_provider 现役面
    造一个 request:str->str 的席（回模型 JSON 原文，解析归调用方）。

输入红线落法：公共入口的签名只收「人话＋LLM 内容＋验收节点」三源（签名即红线，
考题⑧⑨盯着）；提示词里除人话、节点与输出 JSON 形契约外零任务知识——判断面是
模型，编排面不加私货。
"""
from __future__ import annotations

import json

from . import splitter


class IntentSeatError(Exception):
    """拆解席输出不合形（越闭集/缺段/非 JSON）——调用方回退机械切块。"""


#: 机械切块的块数上限——同册 bank.toml [run] freeze_split_max_units（缺省 6）。
#: 回退面照册收口，不另立私数。
MECH_MAX_UNITS = 6

#: 机械叶号前缀——回退面自报来路，不冒充拆解席。
MECH_LEAF_PREFIX = "mech-"

#: 入口形叶字段闭集（判据在本件 docstring 的组件契约里，不另设）。
LEAF_FIELDS = ("leaf_id", "nodes", "acceptance_cmd", "rationale")

#: 再过形改动卡字段闭集。
CARD_FIELDS = ("claims_changed", "verdict_per_node", "leftover", "pass")

#: verdict_per_node 取值闭集（符合／不符／未声明）。
VERDICT_VALUES = ("符合", "不符", "未声明")

#: 输出 JSON 形契约——只给形，不给任务知识（除人话与节点外零知识）。
ENTRY_SHAPE = {"leaves": [{"leaf_id": "<叶号>", "nodes": ["<验收节点>"],
                           "acceptance_cmd": "<验收命令>",
                           "rationale": "<一句话>"}]}
CARD_SHAPE = {"claims_changed": ["<改动的文件或对象>"],
              "verdict_per_node": {"<验收节点>": "符合|不符|未声明"},
              "leftover": ["<遗留未报的事>"], "pass": True}


class MechLeaf(dict):
    """机械切块叶（回退面）——叶的节点清单即切块本体，叶字段旁挂。

    与 splitter.split_units 的切块**同构可判**：叶 == 节点清单（机械切块与切块
    器输出同源，两面不两套切法）；同时是普通 dict——下游按 leaf["nodes"]／
    leaf["acceptance_cmd"]／leaf["leaf_id"] 取值照常（回退面也守组件契约：
    每叶四字段齐、acceptance_cmd 留空串＝机械切块没有独立验收命令）。
    """

    def __init__(self, nodes, leaf_id: str, rationale: str):
        super().__init__(leaf_id=leaf_id, nodes=list(nodes),
                         acceptance_cmd="", rationale=rationale)

    def __eq__(self, other):
        if isinstance(other, (list, tuple)):
            return list(self.get("nodes") or []) == list(other)
        return dict.__eq__(self, other)

    def __ne__(self, other):
        result = self.__eq__(other)
        if result is NotImplemented:
            return result
        return not result

    __hash__ = None      # dict 本就不可哈希——别把老规矩改掉


# ---------------------------------------------------------------------------
# 提示词装配：人话＋节点＋输出 JSON 形契约（输入红线的落点）
# ---------------------------------------------------------------------------


def _nodes_block(nodes: list[str]) -> str:
    """验收节点清单 → 提示词里的清单段（一行一节点，照抄不加工）。"""
    return "\n".join(f"- {n}" for n in nodes) or "（空清单）"


def _entry_prompt(task_text: str, nodes: list[str]) -> str:
    """入口形提示词：人话任务文＋验收节点清单＋输出 JSON 形契约。

    除人话与节点外零任务知识——不塞任何领域判据、不暗示怎么拆；判断面是模型。
    """
    shape = json.dumps(ENTRY_SHAPE, ensure_ascii=False, indent=2)
    return (
        "【任务文】\n"
        f"{task_text}\n\n"
        "【验收节点清单】\n"
        f"{_nodes_block(nodes)}\n\n"
        "【输出 JSON 形契约】\n"
        f"{shape}\n\n"
        "约束：每叶 nodes 取自上面的验收节点清单；各叶 nodes 的并集恰为验收节点"
        "清单（不多不少）；acceptance_cmd 非空；leaf_id 唯一。\n"
    )


def _recheck_prompt(step_report: str, diff_summary: str, acceptance_cmd: str,
                    nodes: list[str]) -> str:
    """再过形提示词：本局输出说明＋diff 概要＋本叶验收命令＋节点清单＋形契约。

    LLM 内容（上局输出说明＋diff 概要）与验收面（本叶验收命令＋节点清单）齐；
    除此以外零输入。
    """
    shape = json.dumps(CARD_SHAPE, ensure_ascii=False, indent=2)
    return (
        "【本局输出说明】\n"
        f"{step_report}\n\n"
        "【diff 概要】\n"
        f"{diff_summary}\n\n"
        "【本叶验收命令】\n"
        f"{acceptance_cmd}\n\n"
        "【验收节点清单】\n"
        f"{_nodes_block(nodes)}\n\n"
        "【输出 JSON 形契约】\n"
        f"{shape}\n\n"
        "约束：verdict_per_node 必须在场且逐个覆盖上面的验收节点；取值域："
        "符合／不符／未声明。\n"
    )


# ---------------------------------------------------------------------------
# 席回文本 → JSON → 校形（机械判据，零 LLM）
# ---------------------------------------------------------------------------


def _parse_seat_json(raw, what: str):
    """席回文本 → JSON 值：只取 JSON 本体，一个字不改。

    模型常把 JSON 包在 ```json 围栏里或前后带一句人话——取第一对花括号之间
    的原文重解析；取不到就是非 JSON → IntentSeatError（不编造、不半猜）。
    """
    if not isinstance(raw, str):
        raise IntentSeatError(f"{what}：席回非文本（{type(raw).__name__}）")
    text = raw.strip()
    if not text:
        raise IntentSeatError(f"{what}：席回空")
    if text.startswith("```"):
        for fence in ("```json\n", "```json", "```\n", "```"):
            if text.startswith(fence):
                text = text[len(fence):]
                break
        if text.endswith("```"):
            text = text[:-3]
        text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        try:
            return json.loads(text[start:end + 1])
        except json.JSONDecodeError:
            pass
    raise IntentSeatError(f"{what}：席回非 JSON")


def _check_entry_leaves(payload, nodes: list[str]) -> list[dict]:
    """入口形校形：叶组结构齐＋nodes 并集恰为全节点＋acceptance_cmd 非空
    ＋leaf_id 唯一；不合形 raise IntentSeatError（调用方回退机械切块）。"""
    if not isinstance(payload, dict):
        raise IntentSeatError(f"入口形不是 JSON 对象（{type(payload).__name__}）")
    leaves = payload.get("leaves")
    if not isinstance(leaves, list):
        raise IntentSeatError("入口形缺 leaves 段")
    want = [str(n) for n in nodes]
    covered: list[str] = []
    leaf_ids: list[str] = []
    out: list[dict] = []
    for idx, leaf in enumerate(leaves):
        if not isinstance(leaf, dict):
            raise IntentSeatError(f"叶 {idx} 不是对象")
        leaf_id = str(leaf.get("leaf_id") or "").strip()
        if not leaf_id:
            raise IntentSeatError(f"叶 {idx} 缺 leaf_id")
        leaf_nodes = leaf.get("nodes")
        if not isinstance(leaf_nodes, list) or not leaf_nodes:
            raise IntentSeatError(f"叶 {leaf_id} 缺 nodes")
        names = [str(n) for n in leaf_nodes]
        cmd = leaf.get("acceptance_cmd")
        if not isinstance(cmd, str) or not cmd.strip():
            raise IntentSeatError(f"叶 {leaf_id} 缺 acceptance_cmd")
        leaf_ids.append(leaf_id)
        covered.extend(names)
        # 归一到叶字段闭集（席位多给的字段不外传——输出形只认契约里的四字段）
        values = {"leaf_id": leaf_id, "nodes": list(names), "acceptance_cmd": cmd,
                  "rationale": str(leaf.get("rationale") or "")}
        out.append({f: values[f] for f in LEAF_FIELDS})
    if len(set(leaf_ids)) != len(leaf_ids):
        raise IntentSeatError("leaf_id 不唯一")
    covered_set = set(covered)
    missing = [n for n in want if n not in covered_set]
    extra = sorted(covered_set - set(want))
    if missing or extra:
        raise IntentSeatError(
            "叶的 nodes 并集不恰为全节点"
            f"（缺：{'、'.join(missing) or '无'}；多：{'、'.join(extra) or '无'}）")
    return out


def _check_card(payload, nodes: list[str]) -> dict:
    """再过形校形：改动卡四段齐＋verdict_per_node 在场且逐个覆盖传入节点
    ＋取值在闭集内；不合形 raise IntentSeatError（调用方打回本叶）。"""
    if not isinstance(payload, dict):
        raise IntentSeatError(f"再过形不是 JSON 对象（{type(payload).__name__}）")
    missing = [f for f in CARD_FIELDS if f not in payload]
    if missing:
        raise IntentSeatError(f"改动卡缺段：{'、'.join(missing)}")
    claims = payload.get("claims_changed")
    if not isinstance(claims, list):
        raise IntentSeatError("改动卡 claims_changed 不是列表")
    leftover = payload.get("leftover")
    if not isinstance(leftover, list):
        raise IntentSeatError("改动卡 leftover 不是列表")
    if not isinstance(payload.get("pass"), bool):
        raise IntentSeatError("改动卡 pass 不是布尔")
    verdicts = payload.get("verdict_per_node")
    if not isinstance(verdicts, dict):
        raise IntentSeatError("改动卡 verdict_per_node 不是对象")
    want = [str(n) for n in nodes]
    gap = [n for n in want if n not in verdicts]
    if gap:
        raise IntentSeatError(f"verdict_per_node 缺节点：{'、'.join(gap)}")
    alien = [n for n in verdicts if str(n) not in set(want)]
    if alien:
        raise IntentSeatError(
            f"verdict_per_node 越闭集（外来节点：{'、'.join(str(n) for n in alien)}）")
    off = [f"{n}={verdicts[n]}" for n in want
           if str(verdicts[n]).strip() not in VERDICT_VALUES]
    if off:
        raise IntentSeatError(
            f"verdict 取值越闭集：{'、'.join(off)}"
            f"（闭集：{'／'.join(VERDICT_VALUES)}）")
    return {
        "claims_changed": [str(c) for c in claims],
        "verdict_per_node": {n: str(verdicts[n]).strip() for n in want},
        "leftover": [str(x) for x in leftover],
        "pass": bool(payload["pass"]),
    }


# ---------------------------------------------------------------------------
# 机械回退面（增强缺席不瘫痪）
# ---------------------------------------------------------------------------


def _mechanical_leaves(nodes: list[str], unit_max_nodes: int) -> list[dict]:
    """机械切块：splitter.split_units 切块 → 叶组；每叶 acceptance_cmd 留空
    串、leaf_id＝mech-i、rationale 如实记来路（自报机械面，不冒充拆解席）。"""
    units = splitter.split_units(list(nodes), max(1, int(unit_max_nodes)),
                                 MECH_MAX_UNITS)
    return [MechLeaf(unit, f"{MECH_LEAF_PREFIX}{idx}",
                     "机械切块：拆解席缺席，按切块器切分验收节点")
            for idx, unit in enumerate(units)]


def _fallback_entry(nodes: list[str], unit_max_nodes: int,
                    reason: str) -> dict:
    """入口形回退面：leaves＝机械切块、acceptance_cmd 留空串、fallback=True、
    reason 如实记来路。"""
    return {"leaves": _mechanical_leaves(nodes, unit_max_nodes),
            "fallback": True, "reason": reason}


# ---------------------------------------------------------------------------
# 公共面
# ---------------------------------------------------------------------------


def decompose_entry(task_text: str, nodes: list[str], *, seat=None,
                    unit_max_nodes: int = 3) -> dict:
    """入口形：人话任务文＋验收节点 → 意图叶组（或机械回退）。

    seat：可调用（request: str -> str JSON）——内置适配器由 make_builtin_seat
    造出；None ＝拆解席缺席面 → 直接机械回退。
    返回 {"leaves": [...], "fallback": bool, "reason": str}——每叶
    {leaf_id, nodes, acceptance_cmd, rationale}，nodes 并集必须恰为全节点，
    acceptance_cmd 非空；越形 raise IntentSeatError（调用方回退）。
    机械回退形 leaves＝splitter.split_units 切块、acceptance_cmd 留空串、
    fallback=True、reason 记「拆解席缺席/越形，回退机械切块」。

    实现口径：越形在本件内 raise IntentSeatError 并由本件自捕 → 转机械回退
    （入口面必须永远交出一组可用的叶——增强缺席不瘫痪）；reason 如实记来路，
    success 面 reason 留空串（无回退，无缘由可记）。
    """
    node_list = [str(n) for n in (nodes or [])]
    if seat is None:
        return _fallback_entry(node_list, unit_max_nodes,
                               "拆解席缺席，回退机械切块")
    request = _entry_prompt(task_text, node_list)
    try:
        payload = _parse_seat_json(seat(request), "入口形")
        leaves = _check_entry_leaves(payload, node_list)
    except IntentSeatError as exc:
        return _fallback_entry(node_list, unit_max_nodes,
                               f"拆解席越形，回退机械切块：{exc}")
    except Exception as exc:            # 席调用本身炸了＝异常型缺席
        return _fallback_entry(node_list, unit_max_nodes,
                               f"拆解席缺席（调用失败），回退机械切块：{exc}")
    return {"leaves": leaves, "fallback": False, "reason": ""}


def recheck_step(step_report: str, diff_summary: str, acceptance_cmd: str,
                 nodes: list[str], *, seat=None) -> dict:
    """再过形：本局 LLM 输出说明＋diff 概要＋本叶验收命令 → 改动卡。

    改动卡 {claims_changed: [...], verdict_per_node: {节点: 符合/不符/未声明},
    leftover: [...], pass: bool}——pass=false ＝ 语义对照红（打回本叶）。
    seat=None ＝ 对照缺席面 → 返回 pass=True 的缺席卡并带 gate_absent=True
    （机械判卷说了算，如实记缺席，不静默冒充）。越形 raise IntentSeatError。"""
    node_list = [str(n) for n in (nodes or [])]
    if seat is None:
        return {"claims_changed": [], "verdict_per_node": {}, "leftover": [],
                "pass": True, "gate_absent": True}
    request = _recheck_prompt(step_report, diff_summary, acceptance_cmd,
                               node_list)
    try:
        payload = _parse_seat_json(seat(request), "再过形")
    except IntentSeatError:
        raise
    except Exception as exc:            # 席调用炸了＝缺席面，但缺席要如实记
        raise IntentSeatError(f"再过形：拆解席调用失败：{exc}") from exc
    return _check_card(payload, node_list)


def make_builtin_seat(provider_name: str, *, seat_label: str = "intent-loop"):
    """内置适配器工厂：现役 LLM 面（make_provider）造一个 seat 可调用
    （request: str -> str，回 JSON 原文）——结构化提示词由施工席按本件 docstring
    契约组装；provider 缺席/调用失败 raise IntentSeatError（调用方回退）。"""
    try:
        # 惰性 import：机械回退面零 LLM 依赖——拆解席缺席不许瘫痪回退面。
        from sihruntime.providers import make_provider
        provider = make_provider(provider_name)
    except Exception as exc:
        raise IntentSeatError(
            f"拆解席 provider 不在场：{provider_name}（{exc}）") from exc

    def _seat(request: str) -> str:
        """席调用：只把 request 内容本身送模型，回模型 JSON 原文（解析归调用方）。

        提示词纪律：除「输出必须是合法 JSON」一条外零行为指令——组件的判断面
        就是模型，编排面不加私货（charter 只放这一句，task 逐字放 request）。
        """
        try:
            resp = provider.complete({
                "agent": seat_label,
                "seat": seat_label,
                "charter": "输出必须是合法 JSON。",
                "task": request,
                "history": [],
                "tools": [],
            })
        except Exception as exc:
            raise IntentSeatError(f"拆解席调用失败：{exc}") from exc
        if not isinstance(resp, dict):
            raise IntentSeatError(
                f"拆解席回的不是响应对象：{type(resp).__name__}")
        text = resp.get("text", "")
        if not isinstance(text, str) or not text.strip():
            raise IntentSeatError("拆解席回空（无文本）")
        return text

    _seat.provider = provider
    _seat.seat_label = seat_label
    return _seat

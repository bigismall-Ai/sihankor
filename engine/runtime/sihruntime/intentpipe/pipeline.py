"""本地意图管线：一句话 → 一棵树（M1 最小闭环 ＋ M2 折叠层，零外部进程）。

编排（三级：出卡／收表／挂枝 → 折叠）：

    出根卡 → 填 → 收表三闸 ─┬─ 不过：打回重问（≤2 次）
                            └─ 过：按挂枝规则表挂子卡
                                             ↓
    子卡逐张填 → 三闸（兄弟/祖先一起判矛盾）─┬─ 不过：只重问被拒的卡（≤2 次）
                                             └─ 过：树收口
                                                     ↓
    折叠（四段律 P1 同承接面并／P2 近面并／P3 空卡删／P4 层折叠兜底）
                                                     ↓
                                              契约输出

输出形复用 `contract.py`（字段闭集、失败枚举、树校验同一份判据）：
    {ok, mode, tree, readings, rejected, errors, pipeline_sha}
失败一律 `ok=false`＋闭集 `reason`：填卡端口没配／三次不过闸 → `upstream_unavailable`；
树不合 → `structure_invalid`；输入不合 → `bad_input`／`over_budget`／`domain_violation`。

`pipeline_sha`＝管线指纹（模板、要点、三闸规则表、挂枝规则表、填卡参数、折叠策略）取 sha16：
**判据变、指纹就变**，账上能看出这一单跑的是哪套判据。

`fill` 是可注入的取答函数（`fill.from_provider／from_transport／from_env`）；
不给就按环境变量建端口，建不出来即失败关闭（不静默出空树）。
"""
from __future__ import annotations

import time

from ..canon import canonical_json, sha16
from . import attach, cards, fold as fold_mod, validate
from . import fill as fill_mod
from . import readings as readings_mod
from .contract import (ContractError, check_input, check_tree, failure,
                       normalize_output, resolve_budget)
from .tree import Tree, TreeError

PIPELINE_NAME = "sih-intent-local@1"
GATE_ROUNDS = validate.MAX_REJECTS + 1   # 初答＋2 次重问


def fingerprint() -> dict:
    """管线指纹的构成面（判据全在表里，改一处指纹就变）。"""
    return {
        "name": PIPELINE_NAME,
        "root_points": list(cards.ROOT_POINTS),
        "child_points": list(cards.CHILD_POINTS),
        "answer_keys": list(cards.answer_keys()),
        "claim_slots": {k: list(v) for k, v in cards.CLAIM_SLOTS.items()},
        "templates": dict(cards.TEMPLATES),
        "gates": list(validate.GATE_TABLE),
        "contradiction": list(validate.CONTRADICTION_RULES),
        "attach": list(attach.ATTACH_RULES),
        "fold": {"phases": list(fold_mod.PHASE_RULES),
                 "policy": dict(fold_mod.DEFAULT_POLICY)},
        "max_tokens": None,               # 2026-11-25 裁定：本组件不带输出上限
        "retry_on_truncation": fill_mod.RETRY_ON_TRUNCATION,
    }


PIPELINE_SHA = sha16(canonical_json(fingerprint()))


class GateFailure(Exception):
    """三次不过闸：带累计的 `rejected` 与一句人话。"""

    def __init__(self, detail: str, rejected: list[dict]):
        super().__init__(detail)
        self.detail = detail
        self.rejected = list(rejected)


def _new_readings() -> dict:
    return {
        "pipeline": PIPELINE_NAME,
        "cards": 0,
        "calls": 0,
        "tokens": 0,
        "retries": 0,
        "truncated": 0,
        "gates": {gate: 0 for gate in validate.GATES},
        "max_tokens": None,               # 2026-11-25 裁定：本组件不带输出上限
        "depth": 1,
    }


def _bump_gates(readings: dict, rejected) -> None:
    for row in rejected:
        gate = row.get("gate")
        if gate in readings["gates"]:
            readings["gates"][gate] += 1


def _whys(rejected) -> list[str]:
    return [f"[{row.get('gate')}] {row.get('why')}" for row in rejected]


def _ask(card: cards.Card, fill, readings: dict) -> dict:
    result = fill(card)
    if not isinstance(result, dict) or not isinstance(result.get("text"), str):
        raise fill_mod.FillError(
            f"fill 返回值须为 {{text, tokens, truncated}}，实得 {type(result).__name__}")
    readings["calls"] += int(result.get("attempts") or 1)
    readings["tokens"] += int(result.get("tokens") or 0)
    if result.get("truncated"):
        readings["truncated"] += 1
    return result


def _build_root(body: str, fill, readings: dict):
    """出根卡→填→三闸→挂子卡；三次不过即 `GateFailure`。"""
    card = cards.make_root_card(body)
    readings["cards"] += 1
    rejected: list[dict] = []

    for _round in range(GATE_ROUNDS):
        result = _ask(card, fill, readings)
        verdict = validate.validate([card], {card.card_id: result["text"]})
        if not verdict["ok"]:
            rejected.extend(verdict["rejected"])
            readings["retries"] += 1
            _bump_gates(readings, verdict["rejected"])
            card.with_feedback(_whys(verdict["rejected"]))
            continue

        answer = verdict["answers"][card.card_id]
        tree = Tree(root_id="root")
        tree.add_node("root", answer["title"], leaf=False,
                      faces=answer["faces"], card_id=card.card_id)
        specs = [{"id": f"n{i + 1}", "title": row["title"], "face": row["face"],
                  "leaf": True, "card_id": f"n{i + 1}"}
                 for i, row in enumerate(answer["children"])]
        attached = attach.attach_children(tree, "root", specs)
        if not attached["ok"]:
            rej = [validate.rejection(row.get("child_id") or card.card_id,
                                      validate.GATE_ATTACH,
                                      row.get("why") or "挂枝规则拒")
                   for row in attached["rejected"]]
            if not rej:
                rej = [validate.rejection(card.card_id, validate.GATE_ATTACH,
                                          attached.get("invariant_why") or "树不合法")]
            rejected.extend(rej)
            readings["retries"] += 1
            _bump_gates(readings, rej)
            card.with_feedback(_whys(rej))
            continue
        return tree, answer, specs, rejected

    raise GateFailure(
        f"根卡 {GATE_ROUNDS} 次都没过闸（格式/覆盖/矛盾/挂枝）", rejected)


def _build_children(tree: Tree, root_answer: dict, specs: list[dict], body: str,
                    fill, readings: dict) -> list[dict]:
    """子卡逐张填→一批收表；只重问被拒的卡，≤2 次。"""
    child_cards = [
        cards.make_child_card(body, node_id=spec["id"],
                              card_title=spec["title"], face=spec["face"],
                              parent_title=root_answer["title"])
        for spec in specs
    ]
    readings["cards"] += len(child_cards)
    answers: dict[str, str] = {}
    for card in child_cards:
        answers[card.card_id] = _ask(card, fill, readings)["text"]

    ancestors = [("root", root_answer)]
    rejected: list[dict] = []
    verdict = validate.validate(child_cards, answers, ancestors=ancestors)

    for _round in range(validate.MAX_REJECTS):
        if verdict["ok"]:
            break
        rejected.extend(verdict["rejected"])
        readings["retries"] += 1
        _bump_gates(readings, verdict["rejected"])
        for card in child_cards:
            whys = [row["why"] for row in verdict["rejected"]
                    if row["card_id"] == card.card_id]
            if not whys:
                continue
            card.with_feedback(whys)
            answers[card.card_id] = _ask(card, fill, readings)["text"]
        verdict = validate.validate(child_cards, answers, ancestors=ancestors)

    if not verdict["ok"]:
        rejected.extend(verdict["rejected"])
        _bump_gates(readings, verdict["rejected"])
        raise GateFailure(
            f"子卡 {validate.MAX_REJECTS} 次重问后仍不过闸（格式/覆盖/矛盾）", rejected)

    for card in child_cards:
        tree.set_title(card.node_id, verdict["answers"][card.card_id]["title"])
    return rejected


def _fail(reason: str, detail: str, readings: dict, rejected=None) -> dict:
    out = failure(reason, detail, "decompose", readings=readings)
    if rejected:
        out["rejected"] = list(rejected)
    return out


def decompose(text, fill=None, budget: dict | None = None, *,
              options: dict | None = None,
              policy: dict | None = None) -> dict:
    """一句话需求 → 一棵树（契约输出）。全离线（注入脚本 fill 即零网络）。

    `policy`＝折叠策略（P1/P2/P3/P4 开关＋`p2_threshold`／`max_children`），
    缺省＝`fold.DEFAULT_POLICY`（四段全开，阈值 0.8／上限 8）。
    """
    started = time.monotonic()
    readings = _new_readings()

    def elapsed_ms() -> int:
        return int(round((time.monotonic() - started) * 1000))

    try:
        payload = check_input("decompose",
                              {"text": text, "options": dict(options or {})},
                              budget)
    except ContractError as exc:
        return failure(exc.reason, exc.detail, "decompose")

    b = budget or resolve_budget(payload["options"])
    body = payload["text"]

    try:
        if fill is None:
            fill = fill_mod.from_env()
            if fill is None:
                raise fill_mod.FillError(
                    "未配置填卡端口：设 SIH_BASE_URL／SIH_API_KEY，或直接注入 fill")
        tree, rejected = _build_root_children(body, fill, readings)
        tree.validate()
        folded = fold_mod.fold(tree, policy)
    except fill_mod.FillError as exc:
        readings["elapsed_ms"] = elapsed_ms()
        return _fail(exc.reason, exc.detail, readings)
    except GateFailure as exc:
        readings["elapsed_ms"] = elapsed_ms()
        return _fail("upstream_unavailable", exc.detail, readings, exc.rejected)
    except TreeError as exc:
        readings["elapsed_ms"] = elapsed_ms()
        return _fail(exc.reason, exc.detail, readings)
    except fold_mod.FoldError as exc:
        readings["elapsed_ms"] = elapsed_ms()
        return _fail(exc.reason, exc.detail, readings)

    folded_tree = folded["tree"]
    try:
        check_tree(folded_tree, b)
    except ContractError as exc:
        readings["elapsed_ms"] = elapsed_ms()
        return _fail(exc.reason, exc.detail, readings)

    readings["fold"] = {"phases": dict(folded["readings"]["phases"]),
                        "events": folded["readings"]["events"],
                        "changed": folded["readings"]["changed"],
                        "policy": dict(folded["readings"]["policy"]),
                        "ledger_sha16": folded["ledger_sha16"],
                        "invariants": folded["invariants"]["ok"]}
    readings["elapsed_ms"] = elapsed_ms()
    readings["pipeline_sha"] = PIPELINE_SHA
    # 结构读数（节点/边/分支/深度/粒度）＋calls/tokens/耗时统一由 readings 装配；
    # `nodes`／`tree_sha16` 与契约默认口径同值（契约侧仍会兜底一次）。
    readings.update(readings_mod.assemble(
        folded_tree,
        calls=readings["calls"],
        tokens=readings["tokens"],
        elapsed_ms=readings["elapsed_ms"]))
    data = {
        "ok": True,
        "mode": "decompose",
        "tree": folded_tree,
        "readings": readings,
        "rejected": rejected,
        "errors": [],
        "pipeline_sha": PIPELINE_SHA,
    }
    return normalize_output(data, "decompose", b)


def _build_root_children(body: str, fill, readings: dict):
    tree, root_answer, specs, rejected = _build_root(body, fill, readings)
    kids_rejected = _build_children(tree, root_answer, specs, body, fill, readings)
    return tree, rejected + kids_rejected

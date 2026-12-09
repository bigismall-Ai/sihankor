"""收表三闸：格式／覆盖／矛盾（机械判据，零 LLM）。

一 格式（format）  严格 JSON＋字段闭集＋类型＋`leaf`/`children` 互斥＋卡类型约束；
二 覆盖（coverage）父卡要点必须被回答逐条覆盖：缺要点、外来要点都拒；
三 矛盾（contradiction）同一槽位两种互斥取值：
       - 兄弟卡同槽异值（同一要点两种互斥结论）；
       - 子卡与祖先卡同槽异值（前后冲突）。

判据是**数据**：槽位闭集在 `cards.CLAIM_SLOTS`，规则表在本件 `CONTRADICTION_RULES`；
机械面之外一律不判（不做语义打分、不请模型当判官）。

不过闸的卡进 `rejected`，由编排层打回重问（`MAX_REJECTS`＝2 次）；打回次数用尽
仍不过 → 上层失败关闭（`ok=false`），不把半棵树交下去。
"""
from __future__ import annotations

from . import cards

GATE_FORMAT = "format"
GATE_COVERAGE = "coverage"
GATE_CONTRADICTION = "contradiction"
GATE_ATTACH = "attach"
GATES = (GATE_FORMAT, GATE_COVERAGE, GATE_CONTRADICTION, GATE_ATTACH)

MAX_REJECTS = 2

GATE_TABLE = (
    {"id": GATE_FORMAT,
     "what": "严格 JSON＋字段闭集＋类型＋leaf/children 互斥＋卡类型约束"},
    {"id": GATE_COVERAGE,
     "what": "covers 必须逐条覆盖卡上要点：缺要点拒、外来要点也拒"},
    {"id": GATE_CONTRADICTION,
     "what": "同槽异值：兄弟卡互斥、子卡与祖先卡冲突"},
)

CONTRADICTION_RULES = (
    {"id": "sibling-slot", "scope": "siblings",
     "why": "兄弟卡同槽异值：{slot}={a} 与 {other}={b}"},
    {"id": "ancestor-slot", "scope": "ancestors",
     "why": "与祖先卡同槽异值：{slot}={a} 与 {other}={b}"},
)


def rejection(card_id: str, gate: str, why: str) -> dict:
    if gate not in GATES:
        raise ValueError(f"未知闸: {gate!r}")
    return {"card_id": str(card_id), "gate": gate, "why": str(why)}


def check_format(card: cards.Card, answer: dict) -> list[str]:
    return cards.check_shape(card, answer)


def check_coverage(card: cards.Card, answer: dict) -> list[str]:
    declared = list(answer["covers"])
    want = list(card.points)
    missing = [p for p in want if p not in declared]
    alien = [p for p in declared if p not in want]
    problems = []
    if missing:
        problems.append("缺要点：" + "、".join(missing))
    if alien:
        problems.append("外来要点（不在本卡面上）：" + "、".join(alien))
    return problems


def _claim_conflicts(a: dict, b: dict) -> list[tuple[str, str, str]]:
    out = []
    for slot in sorted(set(a) & set(b)):
        if a[slot] != b[slot]:
            out.append((slot, a[slot], b[slot]))
    return out


def check_contradiction(card: cards.Card, answer: dict, *, siblings=(),
                        ancestors=()) -> list[str]:
    """`siblings`／`ancestors` 为 `(card_id, answer)` 序列（已过格式闸的）。"""
    mine = answer.get("claims") or {}
    problems: list[str] = []
    for rule in CONTRADICTION_RULES:
        peers = siblings if rule["scope"] == "siblings" else ancestors
        for other_id, other in peers:
            theirs = (other or {}).get("claims") or {}
            for slot, a, b in _claim_conflicts(mine, theirs):
                problems.append(rule["why"].format(
                    slot=slot, a=a, other=other_id, b=b))
    return problems


def _as_answer(value) -> dict:
    if isinstance(value, str):
        return cards.parse_answer(value)
    if isinstance(value, dict):
        return value
    raise cards.AnswerError(f"答案须为 JSON 文本或对象，实得 {type(value).__name__}")


def validate(card_list, answers: dict, *, ancestors=(), sibling_sets=None,
             max_rejects: int = MAX_REJECTS) -> dict:
    """一批卡一起收表；返回 `{ok, rejected, answers, max_rejects}`。

    `answers`：card_id → 答案（JSON 文本或已解析对象）。逐卡先过格式＋覆盖，
    过了的卡再互相比矛盾（同一批默认互为兄弟；`sibling_sets` 可按卡给白名单）。
    """
    rejected: list[dict] = []
    parsed: dict[str, dict] = {}

    for card in card_list:
        raw = answers.get(card.card_id)
        if raw is None:
            rejected.append(rejection(card.card_id, GATE_FORMAT, "没有答案"))
            continue
        try:
            answer = _as_answer(raw)
        except cards.AnswerError as exc:
            rejected.append(rejection(card.card_id, GATE_FORMAT, exc.why))
            continue
        problems = check_format(card, answer)
        if problems:
            rejected.append(rejection(card.card_id, GATE_FORMAT, "；".join(problems)))
            continue
        gaps = check_coverage(card, answer)
        if gaps:
            rejected.append(rejection(card.card_id, GATE_COVERAGE, "；".join(gaps)))
            continue
        parsed[card.card_id] = answer

    for card in card_list:
        answer = parsed.get(card.card_id)
        if answer is None:
            continue
        if sibling_sets is None:
            peers = [(cid, ans) for cid, ans in parsed.items()
                     if cid != card.card_id]
        else:
            peers = [(cid, parsed[cid]) for cid in sibling_sets.get(card.card_id, ())
                     if cid in parsed and cid != card.card_id]
        problems = check_contradiction(card, answer, siblings=peers,
                                       ancestors=ancestors)
        if problems:
            rejected.append(rejection(card.card_id, GATE_CONTRADICTION,
                                      "；".join(problems)))

    return {
        "ok": not rejected,
        "rejected": rejected,
        "answers": parsed,
        "max_rejects": int(max_rejects),
    }

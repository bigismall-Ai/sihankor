"""卡协议：卡类型（root／child）、题面模板（数据驱动）、答案解析（严格 JSON）。

一张卡只问一件事，题面由 `TEMPLATES` 里的常量套出来——模板是**数据**，不拼
字符串、不带任何机器路径。答案协议是**字段闭集**的单个 JSON 对象：

    {"title": 非空字符串,
     "covers": [要点 id, ...],          # 必须逐条覆盖卡上要点
     "faces": [承接面 id, ...],         # 本节点声明的承接面（叶子为空表）
     "children": [{"title": 字符串, "face": 承接面 id}, ...],
     "leaf": 布尔,
     "claims": {槽位: 取值}}             # 可选；矛盾闸的机械面

拒收口径（一条都不放过）：
  非 JSON／JSON 前后有多余内容／顶层不是对象／多键／缺键／类型不对／
  空串／承接面或要点重复／`claims` 槽位不在闭集。

卡类型只有两种（M1 只做两层，不做折叠）：
  root   根卡：把一句话拆成第一层，`leaf=false` 且至少一条子卡
  child  子卡：只交一条可验收的叶子，`leaf=true` 且不许再拆
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

CARD_KINDS = ("root", "child")

# 要点（卡面提问的维度）：根卡三要点＝要什么／边界／验收；子卡只有交付。
ROOT_POINTS = ("goal", "scope", "acceptance")
CHILD_POINTS = ("deliverable",)

# 答案字段闭集：必填五键＋可省 `claims`（缺省＝空表，不参与矛盾判定）。
ANSWER_KEYS = ("title", "covers", "faces", "children", "leaf")
OPTIONAL_KEYS = ("claims",)
CHILD_KEYS = ("title", "face")

# 矛盾闸的槽位闭集：同槽异值即互斥（`validate.check_contradiction` 用）。
CLAIM_SLOTS = {
    "decision": ("keep", "drop", "defer"),
    "target": ("ui", "api", "data", "ops"),
    "scope": ("local", "global"),
}

ANSWER_SCHEMA_HINT = (
    '{"title": 字符串, "covers": [要点 id], "faces": [承接面 id], '
    '"children": [{"title": 字符串, "face": 承接面 id}], "leaf": 布尔, '
    '"claims": {槽位: 取值}}'
)

SYSTEM_PROMPT = (
    "你是意图拆解器。只回一个严格 JSON 对象：键不多不少、类型对、"
    "不要解释、不要 Markdown 围栏。答案要能让执行者照着干。"
)

_ROOT_TEMPLATE = """\
把下面一句话需求拆成第一层任务树。

需求原文：
{text}

请只回一个 JSON 对象（形状：{schema}）：
- title：根任务一句话（不超过 30 字）；
- covers：逐条覆盖卡上要点，只能填 {points} 里的 id，一个不许缺、也不许多；
- faces：本节点声明的承接面 id（自己起名，如 f1、f2），每个承接面将来挂一条子卡；
- children：每个承接面恰好一条子卡，face 必须取自 faces，同面不许重复；
- leaf：根卡固定填 false；
- claims：可省（不确定就整个省略）；{claims}。{feedback}"""

_CHILD_TEMPLATE = """\
根任务：{parent_title}
本卡只问一件事：{card_title}（承接面 {face}）

需求原文：
{text}

请只回一个 JSON 对象（形状：{schema}）：
- title：这条叶子任务一句话（不超过 30 字，能单独验收）；
- covers：必须原样包含以下全部 id：{points}（不许缺、不许自己造）；
- faces：叶子固定填空表 []；
- children：叶子固定填空表 []；
- leaf：叶子固定填 true；
- claims：可省（不确定就整个省略）；{claims}。{feedback}"""

TEMPLATES = {"root": _ROOT_TEMPLATE, "child": _CHILD_TEMPLATE}


class AnswerError(Exception):
    """答案不合协议；`gate` 固定 format（其余闸在 `validate`）。"""

    def __init__(self, why: str, gate: str = "format"):
        super().__init__(why)
        self.why = why
        self.gate = gate


@dataclass
class Card:
    card_id: str
    kind: str
    node_id: str
    points: tuple[str, ...]
    text: str
    card_title: str = ""
    face: str = ""
    parent_title: str = ""
    feedback: list[str] = field(default_factory=list)

    def __post_init__(self):
        if self.kind not in CARD_KINDS:
            raise ValueError(f"未知卡类型: {self.kind!r}")

    def with_feedback(self, whys) -> "Card":
        self.feedback.extend(str(w) for w in whys if str(w).strip())
        return self

    def prompt(self) -> str:
        return prompt_for(self)


def make_root_card(text: str) -> Card:
    return Card(card_id="root", kind="root", node_id="root",
                points=ROOT_POINTS, text=text)


def make_child_card(text: str, *, node_id: str, card_title: str, face: str,
                    parent_title: str) -> Card:
    return Card(card_id=node_id, kind="child", node_id=node_id,
                points=CHILD_POINTS, text=text, card_title=card_title,
                face=face, parent_title=parent_title)


def _feedback_block(card: Card) -> str:
    if not card.feedback:
        return ""
    lines = "\n".join(f"- {why}" for why in card.feedback)
    return f"\n前答被拒（收表闸），请逐条改掉：\n{lines}"


def _claims_hint() -> str:
    """claims 槽位与取值的闭集提示（与 `validate` 的判据同源，只此一份）。"""
    rows = [f"{slot}={'/'.join(values)}" for slot, values in CLAIM_SLOTS.items()]
    return "若填，槽位与取值只能是 " + "、".join(rows)


def prompt_for(card: Card) -> str:
    template = TEMPLATES[card.kind]
    return template.format(
        text=card.text,
        points="、".join(card.points),
        claims=_claims_hint(),
        schema=ANSWER_SCHEMA_HINT,
        parent_title=card.parent_title or card.text,
        card_title=card.card_title or card.text,
        face=card.face or "-",
        feedback=_feedback_block(card),
    ).strip()


def _str_list(answer: dict, key: str) -> list[str]:
    value = answer[key]
    if not isinstance(value, list):
        raise AnswerError(f"{key} 须为列表")
    out = []
    for i, item in enumerate(value):
        if not isinstance(item, str) or not item.strip():
            raise AnswerError(f"{key}[{i}] 须为非空字符串")
        out.append(item.strip())
    if len(set(out)) != len(out):
        raise AnswerError(f"{key} 有重复项")
    return out


def _children_list(answer: dict) -> list[dict]:
    value = answer["children"]
    if not isinstance(value, list):
        raise AnswerError("children 须为列表")
    out = []
    for i, row in enumerate(value):
        if not isinstance(row, dict):
            raise AnswerError(f"children[{i}] 须为对象")
        extra = sorted(set(row) - set(CHILD_KEYS))
        if extra:
            raise AnswerError(f"children[{i}] 多键: {', '.join(extra)}")
        missing = [k for k in CHILD_KEYS if k not in row]
        if missing:
            raise AnswerError(f"children[{i}] 缺键: {', '.join(missing)}")
        title, face = row["title"], row["face"]
        if not isinstance(title, str) or not title.strip():
            raise AnswerError(f"children[{i}].title 须为非空字符串")
        if not isinstance(face, str) or not face.strip():
            raise AnswerError(f"children[{i}].face 须为非空字符串")
        out.append({"title": title.strip(), "face": face.strip()})
    return out


def _claims_map(answer: dict) -> dict:
    raw = answer.get("claims", {})
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise AnswerError("claims 须为对象")
    out = {}
    for slot, value in raw.items():
        if not isinstance(slot, str) or slot not in CLAIM_SLOTS:
            raise AnswerError(f"claims 槽位不在闭集: {slot!r}")
        allowed = CLAIM_SLOTS[slot]
        if not isinstance(value, str) or value not in allowed:
            raise AnswerError(
                f"claims.{slot} 取值 {value!r} 不在闭集 {'/'.join(allowed)}")
        out[slot] = value
    return out


def parse_answer(text) -> dict:
    """严格解析一张卡的答案；不合即抛 `AnswerError`（gate=format）。"""
    if not isinstance(text, str) or not text.strip():
        raise AnswerError("答案为空")
    body = text.strip()
    try:
        value, end = json.JSONDecoder().raw_decode(body)
    except json.JSONDecodeError as exc:
        raise AnswerError(f"不是合法 JSON：{exc.msg}（位置 {exc.pos}）") from exc
    rest = body[end:].strip()
    if rest:
        raise AnswerError("JSON 之后还有多余内容（只许一个对象）")
    if not isinstance(value, dict):
        raise AnswerError(f"顶层须为对象，实得 {type(value).__name__}")

    extra = sorted(set(value) - set(ANSWER_KEYS) - set(OPTIONAL_KEYS))
    if extra:
        raise AnswerError("多键：" + ", ".join(extra))
    missing = [key for key in ANSWER_KEYS if key not in value]
    if missing:
        raise AnswerError("缺键：" + ", ".join(missing))

    title = value["title"]
    if not isinstance(title, str) or not title.strip():
        raise AnswerError("title 须为非空字符串")
    leaf = value["leaf"]
    if not isinstance(leaf, bool):
        raise AnswerError("leaf 须为布尔")

    return {
        "title": title.strip(),
        "covers": _str_list(value, "covers"),
        "faces": _str_list(value, "faces"),
        "children": _children_list(value),
        "leaf": leaf,
        "claims": _claims_map(value),
    }


def check_shape(card: Card, answer: dict) -> list[str]:
    """格式闸的卡面部分：`leaf` 与 `children` 互斥、卡类型约束。返回问题清单。"""
    problems: list[str] = []
    kids = answer["children"]
    leaf = answer["leaf"]
    if leaf and kids:
        problems.append("leaf=true 却声明了子卡（children 与 leaf 互斥）")
    if not leaf and not kids:
        problems.append("leaf=false 却没有子卡（非叶子须至少一条子卡）")
    if card.kind == "root":
        if leaf:
            problems.append("根卡 leaf 须为 false（根卡负责拆第一层）")
    else:
        if not leaf:
            problems.append("子卡 leaf 须为 true（M1 只做两层，子卡不再拆）")
        if kids:
            problems.append("子卡不许再有子卡（children 须为空表）")
        if answer["faces"]:
            problems.append("子卡不声明承接面（faces 须为空表）")
    return problems


def answer_keys() -> tuple[str, ...]:
    """答案允许出现的键（含可省键），供测试与报告引用。"""
    return tuple(ANSWER_KEYS) + tuple(OPTIONAL_KEYS)

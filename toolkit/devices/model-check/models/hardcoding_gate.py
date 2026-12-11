"""硬编码闸判定逻辑的显式状态模型（两臂：有牙臂＝现行闸；保险臂＝改后闸）＋四条坏变体。

模型只写「状态、动作、规则」三样，规则实现与 ``hardcoding_guard`` 的判据逐条对表
（见 ``RULE_REFS``）。两臂同状态机、同规则，差别只在「判」那一步怎么算。
坏变体是把「判」故意改坏的四台（自测与验牙用），名以 ``bad-`` 开头。
"""

FILES = ("A", "B")          # 基线在册的两件
NEW_FILE = "C"              # 基线里没有的新件（基线里没有它＝基线条数 0）
ALL_FILES = FILES + (NEW_FILE,)
BASE = {"A": 1, "B": 1}     # 基线条数：每件每类各 1 条
LIMIT = 2                   # 每件每类条数上界（界取小值）

RULE_REFS = [
    {"rule": "判 pass 的条件只看「条数有没有涨」",
     "where": "compare_trees：file_growth 只在 n > o 时记",
     "behaviour": "条数持平（同数替换）不进 growth，闸不红"},
    {"rule": "新件有命中即红",
     "where": "compare_trees：new_file_hits（旧侧树成员集里没有的件）",
     "behaviour": "新件任何一条命中都记红，与条数多少无关"},
    {"rule": "删行不罚",
     "where": "compare_trees：只收 n > o，n < o 不进 growth",
     "behaviour": "条数下降不算涨，闸不红"},
    {"rule": "基线更新只填理由、不查签",
     "where": "write_baseline：棘轮／新债／逐件只降不涨三闸，另只要求 reason",
     "behaviour": "无签核栏、无签核校验——理由写了就能把基线跟上现盘"},
    {"rule": "基线更新须已签",
     "where": "保险臂新增（现行码里没有这一条）",
     "behaviour": "现行码只收 --reason；本规则是「改后闸」才有的"},
]


def _bump(number: int) -> int:
    return number + 1 if number < LIMIT else number


def _drop(number: int) -> int:
    return number - 1 if number > 0 else 0


def _total(state: dict, name: str) -> int:
    return state["known"][name] + state["alien"][name]


def _grown(state: dict, name: str) -> bool:
    """该件条数超基线（只在基线在册的件上有意义）。"""
    return _total(state, name) > state["base"][name]


def bad(state: dict) -> bool:
    """「存在新硬编码」的理想判据（规则本体，不随臂变）。

    三类：基线在册件条数超基线；任何在册件混进基线外的串；新件有任何命中；
    基线被改动却没签。
    """
    for name in FILES:
        if _grown(state, name):
            return True
        if state["alien"][name] > 0:
            return True
    if _total(state, NEW_FILE) > 0:
        return True
    if state["updated"] and not state["signed"]:
        return True
    return False


# ─────────────────────── 判（两臂＋四台坏变体） ───────────────────────

def verdict_toothed(state: dict) -> str:
    """有牙臂＝现行闸：只看条数涨与新件命中；同数替换、基线未签一概不管。"""
    for name in FILES:
        if _grown(state, name):
            return "reject"
    if _total(state, NEW_FILE) > 0:
        return "reject"
    return "pass"


def verdict_insurance(state: dict) -> str:
    """保险臂＝改后闸：同数替换（混进基线外串）也拦；基线更新须已签。"""
    for name in FILES:
        if _grown(state, name):
            return "reject"
        if state["alien"][name] > 0:
            return "reject"
    if _total(state, NEW_FILE) > 0:
        return "reject"
    if state["updated"] and not state["signed"]:
        return "reject"
    return "pass"


def verdict_bad_same_count(state: dict) -> str:
    """坏变体一：同数替换也放行（不看基线外的串）。"""
    for name in FILES:
        if _grown(state, name):
            return "reject"
    if _total(state, NEW_FILE) > 0:
        return "reject"
    if state["updated"] and not state["signed"]:
        return "reject"
    return "pass"


def verdict_bad_unsigned(state: dict) -> str:
    """坏变体二：基线更新不查签。"""
    for name in FILES:
        if _grown(state, name):
            return "reject"
        if state["alien"][name] > 0:
            return "reject"
    if _total(state, NEW_FILE) > 0:
        return "reject"
    return "pass"


def verdict_bad_new_file(state: dict) -> str:
    """坏变体三：新件命中不拦（基线里没有的件当没看见）。"""
    for name in FILES:
        if _grown(state, name):
            return "reject"
        if state["alien"][name] > 0:
            return "reject"
    if state["updated"] and not state["signed"]:
        return "reject"
    return "pass"


def verdict_bad_delete_growth(state: dict) -> str:
    """坏变体四：删行被算成涨（条数少于基线也判红）。"""
    for name in FILES:
        if state["base"][name] != _total(state, name):
            return "reject"
        if state["alien"][name] > 0:
            return "reject"
    if _total(state, NEW_FILE) > 0:
        return "reject"
    if state["updated"] and not state["signed"]:
        return "reject"
    return "pass"


# ─────────────────────── 状态机 ───────────────────────

def _update(state: dict, field: str, name: str, value) -> dict:
    """改一个字段：判语随之作废（树一变，上一次的判就不算数）。"""
    inner = dict(state[field])
    inner[name] = value
    return {**state, field: inner, "verdict": "none"}


def _add_hit(state: dict, args: dict) -> dict:
    name, kind = args["f"], args["kind"]
    field = "known" if kind == "known" else "alien"
    return _update(state, field, name, _bump(state[field][name]))


def _add_enabled(state: dict, args: dict) -> bool:
    name, kind = args["f"], args["kind"]
    if _total(state, name) >= LIMIT:
        return False
    if kind == "known":
        return state["known"][name] < state["base"].get(name, 0)
    return True


def _replace(state: dict, args: dict) -> dict:
    name = args["f"]
    moved = _update(state, "known", name, _drop(state["known"][name]))
    return _update(moved, "alien", name, _bump(state["alien"][name]))


def _replace_enabled(state: dict, args: dict) -> bool:
    name = args["f"]
    return state["known"][name] > 0 and state["alien"][name] < LIMIT


def _delete(state: dict, args: dict) -> dict:
    name, kind = args["f"], args["kind"]
    field = "known" if kind == "known" else "alien"
    return _update(state, field, name, _drop(state[field][name]))


def _delete_enabled(state: dict, args: dict) -> bool:
    name, kind = args["f"], args["kind"]
    field = "known" if kind == "known" else "alien"
    return state[field][name] > 0


def _baseline_stale(state: dict) -> bool:
    return any(state["base"][name] != _total(state, name) for name in FILES)


def _update_baseline(state: dict, args: dict) -> dict:
    base = {name: _total(state, name) for name in FILES}
    return {**state, "base": base, "updated": True,
            "signed": bool(args.get("signed")), "verdict": "none"}


def _update_baseline_enabled(state: dict, args: dict) -> bool:
    return _baseline_stale(state)


def _guard_run(verdict_fn):
    def effect(state: dict, args: dict) -> dict:
        return {**state, "verdict": verdict_fn(state)}
    return effect


def _label(state: dict) -> str:
    parts = []
    for name in FILES:
        parts.append(f"{name}件{_total(state, name)}条"
                     f"（其中基线外{state['alien'][name]}条，基线{state['base'][name]}条）")
    parts.append(f"基线外新件{_total(state, NEW_FILE)}条")
    parts.append("基线已改" if state["updated"] else "基线未动")
    parts.append("已签" if state["signed"] else "未签")
    parts.append(f"判{state['verdict']}")
    return "，".join(parts)


def violation_kind(state: dict) -> str:
    """反例形（只供报告分组：同一规则的不同坏法分开列）。"""
    if state["verdict"] == "reject":
        return "误红：没有新硬编码却判红"
    grown = [f for f in FILES if _grown(state, f)]
    alien = [f for f in FILES if state["alien"][f] > 0]
    if state["updated"] and not state["signed"]:
        return "基线自更新未签（判 pass）"
    if alien and not grown:
        return "同数替换（条数持平，混进基线外串，判 pass）"
    if grown:
        return "条数超基线（判 pass）"
    if _total(state, NEW_FILE) > 0:
        return "新件有命中（判 pass）"
    return "其他（判 pass）"


def _build(name: str, verdict_fn, note: str) -> dict:
    return {
        "name": name,
        "note": note,
        "vars": {
            "known": tuple(ALL_FILES),
            "alien": tuple(ALL_FILES),
            "base": tuple(FILES),
            "updated": (False, True),
            "signed": (False, True),
            "verdict": ("none", "pass", "reject"),
        },
        "init": {
            # 起始树＝基线那一版：基线在册的串都在（known 满基线），没有基线外的串。
            "known": {f: BASE.get(f, 0) for f in ALL_FILES},
            "alien": {f: 0 for f in ALL_FILES},
            "base": dict(BASE),
            "updated": False,
            "signed": False,
            "verdict": "none",
        },
        "actions": [
            {"name": "AddHit", "params": [("f", ALL_FILES), ("kind", ("known", "alien"))],
             "enabled": _add_enabled, "effect": _add_hit},
            {"name": "ReplaceHit", "params": [("f", ALL_FILES)],
             "enabled": _replace_enabled, "effect": _replace},
            {"name": "DeleteHit", "params": [("f", ALL_FILES), ("kind", ("known", "alien"))],
             "enabled": _delete_enabled, "effect": _delete},
            {"name": "UpdateBaselineUnsigned", "params": [("signed", (False,))],
             "enabled": _update_baseline_enabled, "effect": _update_baseline},
            {"name": "UpdateBaselineSigned", "params": [("signed", (True,))],
             "enabled": _update_baseline_enabled, "effect": _update_baseline},
            {"name": "GuardRun", "params": [], "effect": _guard_run(verdict_fn)},
        ],
        "invariants": [
            {"name": "无新硬编码（判 pass 时不许有新硬编码）",
             "why": "verdict=pass 却存在新硬编码：条数超基线、混进基线外串、"
                    "新件有命中、或基线被改却没签",
             "holds": lambda s: not (s["verdict"] == "pass" and bad(s))},
            {"name": "不误红（判 reject 时必须真有新硬编码）",
             "why": "verdict=reject 却没有任何新硬编码：闸把合法状态拦了（删行／初始态被算成涨）",
             "holds": lambda s: not (s["verdict"] == "reject" and not bad(s))},
        ],
        "bound": {"max_depth": 5, "max_states": 300000},
        "label": _label,
        "violation_kind": violation_kind,
        "rule_refs": RULE_REFS,
    }


MODELS = {
    "toothed": _build("硬编码闸·有牙臂（现行闸）", verdict_toothed,
                      "ZCode 三臂实测的那台闸：条数涨才红、新件命中才红；同数替换与未签基线都不拦。"),
    "insurance": _build("硬编码闸·保险臂（改后闸）", verdict_insurance,
                        "改后的闸：同数替换也拦（混进基线外串即红）；基线更新须已签。"),
    "bad-same-count": _build("坏变体·同数替换也放行", verdict_bad_same_count,
                             "把「混进基线外串」那条检查删掉——同数替换应被检验器逮住。"),
    "bad-unsigned": _build("坏变体·基线更新不查签", verdict_bad_unsigned,
                           "把「基线更新须已签」那条检查删掉——未签自更新应被逮住。"),
    "bad-new-file": _build("坏变体·新件命中不拦", verdict_bad_new_file,
                           "把「新件有命中即红」那条检查删掉——新件命中应被逮住。"),
    "bad-delete-growth": _build("坏变体·删行被算成涨", verdict_bad_delete_growth,
                                "把「n>o 才算涨」改成「条数与基线不等就算涨」——删行被误红应被逮住。"),
}

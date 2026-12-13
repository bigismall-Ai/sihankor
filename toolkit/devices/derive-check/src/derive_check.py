#!/usr/bin/env python3
"""推导边反例搜索（derive-check）——拿见证夹具的有限模型搜「父真∧子假」，另核同书能否同时满足。

用法：
    python3 <本件>              # 全量：195 条推导边＋14 本模型书同书一致性
    python3 <本件> --list       # 只列边与夹具覆盖，不求值
    python3 <本件> --edge ANC-02 # 只搜一条子公式出边
    python3 <本件> --selftest   # 负例自证（内存坏料：假边父真子假必红）
    python3 <本件> --loose      # 诊断口径：跨案补全出的反例也判红（不作门禁默认）
    python3 <本件> --model      # 只列整册模型与逐条公式的真值（诊断）
退出码：0＝绿或黄；1＝红；2＝用法错。
stdout 末行输出单行 JSON（tool／status／detail／forms_pending）。

判据（不另立语义，求值器与见证门同口径）：
  1. 表达式从模型书按 fact_id 读出，用 tide_poc 的 tokenizer／Parser 解析成 AST；
  2. 「模型」＝见证夹具 py/witness/*.toml 声明的东西：一个 case 的解释表（[case.fn]）＋
     赋值（[case.assign]）＋量词域（[case.domains]）就是一个有限的声明模型。
     搜索以「边两端的夹具 case」作种子模型；自由变量在夹具声明的有限域上笛卡尔枚举；
  3. 种子没声明的解释项，只认「本边夹具里该键的唯一值」（多值＝多场景，一律不确定）；
     缺项／多值都记「不确定」并点名——绝不默认真，也绝不默认假；
  4. 三值求值（Kleene，与 witness.ev 逐节点同口径，常驻 664 条夹具复算自证）：
       · 红：在**同一个**声明模型里父合取确定为真、子确定为假（给反例赋值）；
       · 黄·线索：只有跨案补全才凑出「父真子假」——不是单一声明模型，记线索不判红；
       · 黄：种子都判定过且无反例——「有限模型内未找到反例（非证明）」；
       · 黄：父/子有一侧不确定——点名缺什么（缺域／缺解释项），不猜；
  5. 同书一致性：把一本模型书的全部公式在同一赋值下同时求值；找不到单一声明模型里的
     全真赋值 → 黄（域太小或书自相矛盾），并列出在已判定模型里从未同真的互斥公式对。
  6. 整册模型（py/witness/book-model/<书>.toml，kind="whole-book"）：一套有限域＋一套
     解释表，声明「该册全部公式在此单一声明模型下同时为真」。它是种子模型的补强：某书
     有整册模型时，该书公式的出边一律先在该模型里求值（同一声明模型，不是跨案拼表），
     同书一致性也直接拿它验。整册模型自身的全真性由本门逐条复算，不靠声明。
  退出码口径：红只来自「同一个声明模型里确定的父真∧子假」；黄不冒充绿，也不冒充红。
"""
from __future__ import annotations

import itertools
import json
import sys
import tomllib
from pathlib import Path
import desk_wake as _wake

sys.path.insert(0, str(_wake.path_join('toolkit_devices', 'derive-check', 'src')))
import tide_poc as tp  # noqa: E402  同一套 tokenizer／Parser／canonical
import witness as wit  # noqa: E402  同一套有限模型求值原语（key／as_rat／eval_num）

TOOL = "derive-check"
MODEL_DIR = wit.MODEL_DIR
WITNESS_DIR = wit.WITNESS_DIR
BOOK_MODEL_DIR = WITNESS_DIR / "book-model"   # 整册单一有限模型（非单条场景）

ASSIGN_CAP = 64      # 每条边每个种子模型枚举的赋值上限（超限如实记截断）
BOOK_CAP = 16        # 同书一致性每个种子模型枚举的赋值上限
BOOK_ROW_CAP = 4000  # 每本模型书的（种子×赋值）行上限（超限如实记截断）
MISSING_KEEP = 3     # 每条边最多留几条「缺什么」样本


class Unknown:
    """三值求值的不确定态：既不当真也不当假（fail-closed 的第三格）。"""

    def __repr__(self) -> str:  # pragma: no cover — 调试用
        return "UNKNOWN"


UNK = Unknown()


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


# ==========================================================================
# 一、读模型书与夹具（读法照见证门：同一加载器、同一夹具 schema）
# ==========================================================================
def load_books(model_dir: Path) -> tuple[dict[str, dict], dict[str, str]]:
    """返回 (fact_id → 记录, fact_id → 模型书名)；加载器直接用 tide_poc 的。"""
    old = tp.MODEL_DIR
    tp.MODEL_DIR = model_dir
    try:
        recs = tp.load_records()
        src = dict(tp.SOURCE)
    finally:
        tp.MODEL_DIR = old
    return {r["fact_id"]: r for r in recs}, src


def load_cases(directory: Path) -> list[dict]:
    return wit.load_cases_all(directory)


def load_book_models(directory: Path) -> dict[str, dict]:
    """读整册单一有限模型（py/witness/book-model/*.toml，kind="whole-book"）。

    一件＝一本书的一套有限域＋一套解释表＋一套自由变量赋值，声明该册全部公式同时为真。
    解析失败／缺字段／同键多值一律 EvalError（fail-closed，不跳过）。
    """
    models: dict[str, dict] = {}
    if not directory.is_dir():
        return models
    for path in sorted(directory.glob("*.toml")):
        with open(path, "rb") as f:
            doc = tomllib.load(f)
        head = doc.get("model", {})
        book = head.get("book")
        if not book:
            raise wit.EvalError(f"整册模型 {path.name} 缺 [model].book")
        if head.get("kind") != "whole-book":
            raise wit.EvalError(
                f"整册模型 {path.name} 的 [model].kind 必须是 \"whole-book\"")
        if book in models:
            raise wit.EvalError(f"整册模型重复声明：{book}（{path.name}）")
        rows = doc.get("fn", [])
        seen: dict[tuple, str] = {}
        for row in rows:
            if "name" not in row or "value" not in row:
                raise wit.EvalError(f"整册模型 {book} 的解释表行缺 name/value：{row}")
            kk = (row["name"], tuple(wit.key(a) for a in row.get("args", [])))
            k = wit.key(row["value"])
            if kk in seen and seen[kk] != k:
                raise wit.EvalError(
                    f"整册模型 {book} 的解释表同键多值：{row['name']}"
                    f"({', '.join(kk[1])})——整册模型必须是单一模型")
            seen[kk] = k
        domains = doc.get("domains", {})
        for name, vals in domains.items():
            if not isinstance(vals, list):
                raise wit.EvalError(f"整册模型 {book} 的量词域 {name} 不是有限集合")
        models[book] = {
            "book": book, "file": path.name, "note": head.get("note", ""),
            "assign": dict(doc.get("assign", {})), "domains": domains, "fn": rows,
        }
    return models


def model_case(model: dict, fact_id: str) -> dict:
    """把整册模型转成一个种子 case（同 schema，fact 挂到正在判的公式上）。"""
    return {"id": f"BOOK-{model['book']}", "fact": fact_id, "expected": True,
            "note": model.get("note", ""), "assign": dict(model["assign"]),
            "domains": {k: list(v) for k, v in model["domains"].items()},
            "fn": [dict(r) for r in model["fn"]]}


def build_pools(cases: list[dict]) -> tuple[dict, dict]:
    """全册声明的有限域与解释表池。

    返回 (domain_pool, call_pool)：
      domain_pool[name] = {值键: 原值}——该名在任一夹具里被赋过／作过量词域元素的值；
      call_pool[(名, 实参键元组)] = {值键: 原值}——该解释项在全册出现过的值。
    池子只作「唯一值补全」用；多值即不确定（多场景夹具不构成单一模型）。
    """
    domain_pool: dict[str, dict] = {}
    call_pool: dict[tuple, dict] = {}
    for case in cases:
        for name, value in case.get("assign", {}).items():
            domain_pool.setdefault(name, {}).setdefault(wit.key(value), value)
        for name, vals in case.get("domains", {}).items():
            bucket = domain_pool.setdefault(name, {})
            for value in vals:
                bucket.setdefault(wit.key(value), value)
        for row in case.get("fn", []):
            kk = (row["name"], tuple(wit.key(a) for a in row.get("args", [])))
            call_pool.setdefault(kk, {}).setdefault(wit.key(row["value"]), row["value"])
    return domain_pool, call_pool


class Ctx:
    """一次求值的模型上下文：解释表＋量词域＋全册池＋缺项/跨案台账。"""

    def __init__(self, tab: dict, domains: dict, call_pool: dict, domain_pool: dict):
        self.tab = tab
        self.domains = domains
        self.call_pool = call_pool
        self.domain_pool = domain_pool
        self.missing: list[str] = []
        self.cross: set[str] = set()

    def miss(self, text: str) -> None:
        if text not in self.missing:
            self.missing.append(text)


# ==========================================================================
# 二、三值求值（逐节点照 witness.ev；不确定即 UNK，不猜）
# ==========================================================================
def ev3(n, asg: dict, ctx: Ctx):
    k = n[0]
    if k == "num":
        return wit.eval_num(n[1])
    if k == "id":
        if n[1] not in asg:
            ctx.miss(f"变量 {n[1]} 无赋值（夹具未给、域池也没有）")
            return UNK
        return asg[n[1]]
    if k == "call":
        raw = [ev3(a, asg, ctx) for a in n[2]]
        if any(v is UNK for v in raw):
            return UNK
        args = tuple(wit.key(v) for v in raw)
        kk = (n[1], args)
        if kk in ctx.tab:
            return ctx.tab[kk]
        pool = ctx.call_pool.get(kk) or {}
        if len(pool) == 1:
            ctx.cross.add(f"{n[1]}({', '.join(args)})")
            return next(iter(pool.values()))
        if pool:
            ctx.miss(f"解释项 {n[1]}({', '.join(args)}) 多值 {len(pool)} 个（夹具多场景）")
        else:
            ctx.miss(f"解释项 {n[1]}({', '.join(args)}) 缺")
        return UNK
    if k == "tuple":
        vals = [ev3(a, asg, ctx) for a in n[1]]
        return UNK if any(v is UNK for v in vals) else tuple(vals)
    if k == "type":
        # 与见证门同口径：类型标注是声明位（按注释记真）；裹住布尔式则照常求值。
        return ev3(n[1], asg, ctx) if n[1][0] in ("bin", "un", "quant") else True
    if k == "un":
        v = ev3(n[2], asg, ctx)
        return UNK if v is UNK else (not wit.as_bool(v, "¬ 的操作数"))
    if k == "quant":
        return ev3_quant(n, asg, ctx)
    if k == "bin":
        return ev3_bin(n, asg, ctx)
    raise wit.EvalError(f"求值不支持这个节点：{k}")


def ev3_quant(n, asg: dict, ctx: Ctx):
    q, binds, body = n[1], n[2], n[3]
    if not binds:
        raise wit.EvalError("量词无绑定变量")

    def rec(i: int, a: dict) -> list:
        if i == len(binds):
            return [ev3(body, a, ctx)]
        name, dom = binds[i]
        if dom is not None:
            dv = ev3(dom, a, ctx)
        else:
            if name not in ctx.domains:
                ctx.miss(f"量词域 {name} 未声明（夹具须给有限域）")
                return [UNK]
            dv = ctx.domains[name]
        if dv is UNK:
            return [UNK]
        vals = wit.as_coll(dv, f"{name} 的量词域")
        out: list = []
        for v in sorted(vals, key=wit.key):
            out += rec(i + 1, {**a, name: v})
        return out

    vals = rec(0, asg)
    if q == "∀":
        if all(v is True for v in vals):      # 空域＝真（与见证门 all([]) 同口径）
            return True
        if any(v is False for v in vals):
            return False
        return UNK
    if q == "∃":
        if any(v is True for v in vals):
            return True
        if all(v is False for v in vals):     # 空域＝假（与见证门 any([]) 同口径）
            return False
        return UNK
    if q == "Σ":
        if any(v is UNK for v in vals):
            return UNK
        total = wit.Fraction(0)
        for v in vals:
            total = wit._rat_ok(total + wit.as_rat(v, "Σ 体"), "Σ 累加")
        return total
    raise wit.EvalError(f"未知量词：{q}")


def ev3_bin(n, asg: dict, ctx: Ctx):
    op = n[1]
    if op in ("∧", "∨", "→", "⟺"):
        a = ev3(n[2], asg, ctx)
        b = ev3(n[3], asg, ctx)
        if a is not UNK:
            a = wit.as_bool(a, f"{op} 左式")
        if b is not UNK:
            b = wit.as_bool(b, f"{op} 右式")
        if op == "∧":
            if a is False or b is False:
                return False
            return True if (a is True and b is True) else UNK
        if op == "∨":
            if a is True or b is True:
                return True
            return False if (a is False and b is False) else UNK
        if op == "→":
            if a is False or b is True:
                return True
            return False if (a is True and b is False) else UNK
        # ⟺：两侧各自确定后比；单侧已知只够在「同值」时提前定真
        if a is not UNK and b is not UNK:
            return a == b
        if a is False and b is False:
            return True
        if a is True and b is True:
            return True
        return UNK
    a = ev3(n[2], asg, ctx)
    b = ev3(n[3], asg, ctx)
    if a is UNK or b is UNK:
        return UNK
    if op in ("=", "≠"):
        same = wit.key(a) == wit.key(b)
        return same if op == "=" else not same
    if op in ("∈", "∉"):
        x, coll = wit.key(a), wit.as_coll(b, f"{op} 右式")
        inside = any(wit.key(y) == x for y in coll)
        return inside if op == "∈" else not inside
    if op == "⊆":
        return {wit.key(x) for x in wit.as_coll(a, "⊆ 左式")} <= \
               {wit.key(x) for x in wit.as_coll(b, "⊆ 右式")}
    if op == "∪":
        out, seen = [], set()
        for x in wit.as_coll(a, "∪ 左式") + wit.as_coll(b, "∪ 右式"):
            kk = wit.key(x)
            if kk not in seen:
                seen.add(kk)
                out.append(x)
        return out
    if op in ("+", "-", "*", "/"):
        if op == "+" and isinstance(a, str) and isinstance(b, str):
            return a + b
        ra, rb = wit.as_rat(a, f"{op} 左式"), wit.as_rat(b, f"{op} 右式")
        if op == "+":
            r = ra + rb
        elif op == "-":
            r = ra - rb
        elif op == "*":
            r = ra * rb
        else:
            if rb == 0:
                raise wit.EvalError("/ 右式为零（本语言无 ∞／NaN——闭集红）")
            r = ra / rb
        return wit._rat_ok(r, op)
    if op in ("≤", "≥", "<", ">"):
        ra, rb = wit.as_rat(a, f"{op} 左式"), wit.as_rat(b, f"{op} 右式")
        return {"≤": ra <= rb, "≥": ra >= rb, "<": ra < rb, ">": ra > rb}[op]
    raise wit.EvalError(f"求值不支持这个运算符：{op}")


# ==========================================================================
# 三、表达式小工具：解析、自由变量、种子模型、赋值枚举
# ==========================================================================
def parse(expr: str):
    tier, _ = tp.canonical(expr)
    if tier != "alpha_normalized":
        raise wit.EvalError(f"式子解析不了：{expr}")
    return tp.Parser(tp.tokenize(expr)).parse()


def free_vars(n, bound=frozenset(), acc=None) -> set[str]:
    """自由变量集（照 tide_poc._free_in_order 的作用域口径）。"""
    if acc is None:
        acc = set()
    k = n[0]
    if k == "id":
        if n[1] not in bound:
            acc.add(n[1])
    elif k == "call":
        for a in n[2]:
            free_vars(a, bound, acc)
    elif k == "bin":
        free_vars(n[2], bound, acc)
        free_vars(n[3], bound, acc)
    elif k == "un":
        free_vars(n[2], bound, acc)
    elif k == "quant":
        for _name, dom in n[2]:
            if dom is not None:      # 论域在绑定作用域之外
                free_vars(dom, bound, acc)
        free_vars(n[3], bound | {name for name, _ in n[2]}, acc)
    elif k == "tuple":
        for a in n[1]:
            free_vars(a, bound, acc)
    elif k == "type":
        free_vars(n[1], bound, acc)
        free_vars(n[2], bound, acc)
    return acc


def seed_ctx(case: dict, call_pool: dict, domain_pool: dict) -> tuple[Ctx, list[str]]:
    """把一个夹具 case 变成模型上下文；同案同键多值＝这个 case 自相矛盾（记问题）。"""
    tab: dict = {}
    problems: list[str] = []
    for row in case.get("fn", []):
        kk = (row["name"], tuple(wit.key(a) for a in row.get("args", [])))
        if kk in tab and wit.key(tab[kk]) != wit.key(row["value"]):
            problems.append(f"种子 {case.get('id', '?')} 解释表同键多值：{row['name']}("
                            f"{', '.join(kk[1])})")
            continue
        tab[kk] = row["value"]
    return Ctx(tab, dict(case.get("domains", {})), call_pool, domain_pool), problems


def assignments(seed: dict, need: set[str], domain_pool: dict, cap: int):
    """在夹具声明的有限域上枚举赋值（种子已赋的值钉住，其余按域池笛卡尔枚举）。

    返回 (迭代器列表, 截断标志, 缺域变量名列表)。域缺失即不能枚举——如实记缺，不猜。
    """
    fixed = dict(seed.get("assign", {}))
    free = sorted(v for v in need if v not in fixed)
    missing = [v for v in free if v not in domain_pool or not domain_pool[v]]
    if missing:
        return [], False, missing
    pools = [sorted(domain_pool[v].values(), key=wit.key) for v in free]
    combos = list(itertools.islice(itertools.product(*pools), cap + 1))
    truncated = len(combos) > cap
    combos = combos[:cap]
    out = [{**fixed, **dict(zip(free, combo))} for combo in combos]
    return out, truncated, []


# ==========================================================================
# 四、单边搜索：父真∧子假
# ==========================================================================
def check_edge(child_id: str, child_rec: dict, by_id: dict[str, dict],
               cases_by_fact: dict[str, list[dict]], cap: int = ASSIGN_CAP,
               cross_case_as_red: bool = False,
               model_seed: dict | None = None) -> dict:
    """搜一条边（父侧＝该子全部父的合取）。返回判定记录。

    判定分档（这是本门的承重规则，判据只此一条）：
      · 红：在**同一个**夹具 case 声明的模型里父全真、子确定假——单一声明模型即反例；
      · 黄·线索：只有「跨案唯一解释」补全出来的模型能给出父真子假——不是单一声明模型，
        记线索供人核，不判红（跨案拼表可能拼出任何一方都没申报过的世界）；
      · 黄：种子都判定过且无反例——「有限模型内未找到反例（非证明）」；
      · 黄：父/子有一侧不确定——点名缺什么（缺域／缺解释项），绝不默认为真或假。
    模型池只取「本边两端的夹具」：子与全部父的 case 合起来，同键多值即多场景、不确定。
    model_seed＝整册单一有限模型（py/witness/book-model/），同一模型覆盖该册全部公式；
    它排在最前作种子，跨书父公式若在该模型里可求值也一并判——同一模型，不是跨案拼表。
    """
    parents = list(child_rec.get("derived_from", []))
    involved: list[dict] = []
    for fid in [child_id, *parents]:
        involved += cases_by_fact.get(fid, [])
    domain_pool, call_pool = build_pools(involved)
    child_node = parse(child_rec["expression"])
    parent_nodes = {p: parse(by_id[p]["expression"]) for p in parents}
    need = set(free_vars(child_node))
    for node in parent_nodes.values():
        need |= free_vars(node)

    seeds: list[dict] = []
    if model_seed is not None:
        seeds.append(model_seed)
    seeds += [c for c in cases_by_fact.get(child_id, [])]
    for p in parents:
        # 父只取正例作种子：父的负例是「父被违反」的申报场景，拿它当父成立的模型即自相矛盾
        seeds += [c for c in cases_by_fact.get(p, []) if c.get("expected") is True]
    # 子自己的种子在前（子负例即「子被违反」的模型，最能说明问题），次序确定
    seeds.sort(key=lambda c: (0 if c.get("fact") == child_id else 1, str(c.get("id"))))

    counter = None       # 同案模型反例（判红）
    leads: list[dict] = []   # 跨案补全反例（只记线索，不判红）
    reasons: list[str] = []
    tried = 0
    truncated = False
    decided = 0          # 父确定真、子确定真的种子赋值数
    model_id = model_seed.get("id") if model_seed else None
    model_tried = 0      # 整册模型下试过的赋值数
    model_decided = 0    # 整册模型下父真子真（已判定）的赋值数
    for seed in seeds:
        ctx, problems = seed_ctx(seed, call_pool, domain_pool)
        is_model = seed.get("id") == model_id
        if problems:                 # 种子自身自相矛盾＝不是模型，整条种子判废（不拿它当结论）
            reasons.extend(problems)
            continue
        combos, cut, missing_vars = assignments(seed, need, domain_pool, cap)
        if cut:
            truncated = True
        if missing_vars:
            reasons.append("变量域缺：" + "、".join(missing_vars))
            continue
        for asg in combos:
            tried += 1
            if is_model:
                model_tried += 1
            ctx.cross.clear()
            ctx.missing.clear()
            try:
                pvals = {p: ev3(node, asg, ctx) for p, node in parent_nodes.items()}
                if any(v is False for v in pvals.values()):
                    continue                      # 前提不成立，不是反例
                if any(v is UNK for v in pvals.values()):
                    for text in ctx.missing[-MISSING_KEEP:]:
                        reasons.append(text)
                    continue                      # 前提不确定：不判
                cval = ev3(child_node, asg, ctx)
            except wit.EvalError as exc:
                reasons.append(f"求值失败：{exc}")
                continue
            if cval is False:
                record = {
                    "edge": f"{child_id} ← {' ∧ '.join(parents)}",
                    "child": child_id, "parents": parents,
                    "seed": seed.get("id"), "seed_fact": seed.get("fact"),
                    "assign": {k: v for k, v in sorted(asg.items())},
                    "basis": "跨案唯一解释" if ctx.cross else "同案模型",
                    "cross_resolved": sorted(ctx.cross),
                    "note": seed.get("note", ""),
                }
                if ctx.cross and not cross_case_as_red:
                    if len(leads) < 3 and all(l["seed"] != record["seed"] for l in leads):
                        leads.append(record)
                    continue
                counter = record
                break
            if cval is True:
                decided += 1
                if is_model:
                    model_decided += 1
                continue
            for text in ctx.missing[-MISSING_KEEP:]:
                reasons.append(text)
        if counter:
            break

    # 去重保序
    seen, uniq = set(), []
    for r in reasons:
        if r not in seen:
            seen.add(r)
            uniq.append(r)
    return {"child": child_id, "parents": parents,
            "edge": f"{child_id} ← {' ∧ '.join(parents)}",
            "verdict": "red" if counter else "yellow",
            "basis": ("单一声明模型反例" if counter and not counter["cross_resolved"] else
                      ("跨案补全反例（--loose 诊断口径）" if counter else
                       ("有限模型内未找到反例（非证明）" if decided else "夹具不足以判定"))),
            "decided_models": decided, "assignments_tried": tried,
            "truncated": truncated, "counterexample": counter, "leads": leads,
            "lead_count": len(leads), "model": model_id,
            "model_tried": model_tried, "model_decided": model_decided,
            "missing": uniq[:MISSING_KEEP], "missing_total": len(uniq)}


# ==========================================================================
# 五、同书一致性：全册公式同一赋值下同时为真
# ==========================================================================
def check_book(book: str, facts: list[str], by_id: dict[str, dict],
               cases_by_fact: dict[str, list[dict]], call_pool: dict,
               domain_pool: dict, model: dict | None = None) -> dict:
    nodes = {fid: parse(by_id[fid]["expression"]) for fid in facts}
    need = set()
    for node in nodes.values():
        need |= free_vars(node)

    # 整册单一模型优先：直接拿它逐条复算（声明不算数，复算才算）。
    if model is not None:
        seed = model_case(model, facts[0])
        ctx, problems = seed_ctx(seed, call_pool, domain_pool)
        asg = dict(seed.get("assign", {}))
        missing_assign = sorted(v for v in need if v not in asg)
        if problems:
            return {"book": book, "verdict": "yellow", "formulas": len(nodes),
                    "rows": 0, "truncated": False, "model": seed["id"],
                    "reason": "整册模型自身自相矛盾：" + "；".join(problems[:2]),
                    "mutually_exclusive": []}
        if missing_assign:
            return {"book": book, "verdict": "yellow", "formulas": len(nodes),
                    "rows": 0, "truncated": False, "model": seed["id"],
                    "reason": "整册模型缺自由变量赋值：" + "、".join(missing_assign[:6]),
                    "mutually_exclusive": []}
        falses: list[str] = []
        undecided: list[str] = []
        miss: list[str] = []
        for fid in sorted(nodes):
            ctx.cross.clear()
            ctx.missing.clear()
            try:
                v = ev3(nodes[fid], asg, ctx)
            except wit.EvalError as exc:
                v = UNK
                miss.append(f"{fid}：{exc}")
            if v is False:
                falses.append(fid)
            elif v is UNK:
                undecided.append(fid)
            miss.extend(ctx.missing[:2])
        if not falses and not undecided:
            return {"book": book, "verdict": "ok", "formulas": len(nodes),
                    "rows": 1, "truncated": False, "model": seed["id"],
                    "model_file": model.get("file"),
                    "assign": {k: v for k, v in sorted(asg.items())},
                    "mutually_exclusive": []}
        return {"book": book, "verdict": "yellow", "formulas": len(nodes),
                "rows": 1, "truncated": False, "model": seed["id"],
                "model_file": model.get("file"),
                "reason": (f"整册模型下仍有 {len(falses)} 条为假、{len(undecided)} 条不确定"
                           "——模型不足或书自相矛盾"),
                "false_formulas": falses[:10], "undecided_formulas": undecided[:10],
                "missing": miss[:6], "mutually_exclusive": []}

    # 正例会话语境＝模型候选；负例是「被违反」的场景，不作满足性搜样本

    seeds = [c for fid in facts for c in cases_by_fact.get(fid, []) if c.get("expected") is True]
    seeds.sort(key=lambda c: str(c.get("id")))

    keys = sorted(nodes)
    tt_rows: list[int] = []      # 每行「确定为真」公式的位掩码
    dd_rows: list[int] = []      # 每行「已判定（真或假）」公式的位掩码
    best = {"true": 0, "row": None, "undecided": []}
    rows = 0
    truncated = False
    skipped: list[str] = []
    for seed in seeds:
        ctx, _problems = seed_ctx(seed, call_pool, domain_pool)
        combos, cut, missing_vars = assignments(seed, need, domain_pool, BOOK_CAP)
        if cut:
            truncated = True
        if missing_vars:
            skipped.append("变量域缺：" + "、".join(missing_vars))
            continue
        hit = False
        for asg in combos:
            if rows >= BOOK_ROW_CAP:
                truncated = True
                hit = True
                break
            rows += 1
            ctx.cross.clear()
            tmask = dmask = 0
            vals: list = []
            undecided: list[str] = []
            ok_all = True
            for i, fid in enumerate(keys):
                try:
                    v = ev3(nodes[fid], asg, ctx)
                except wit.EvalError:
                    v = UNK
                vals.append(v)
                if v is True:
                    tmask |= 1 << i
                    dmask |= 1 << i
                elif v is False:
                    dmask |= 1 << i
                    ok_all = False
                else:
                    ok_all = False
                    undecided.append(fid)
            tt_rows.append(tmask)
            dd_rows.append(dmask)
            if ok_all and not ctx.cross:
                return {"book": book, "verdict": "ok", "formulas": len(keys),
                        "rows": rows, "truncated": truncated,
                        "model": {"seed": seed.get("id"),
                                  "assign": {k: v for k, v in sorted(asg.items())}},
                        "mutually_exclusive": []}
            if ok_all and ctx.cross:
                # 跨案补全拼出来的「全册同真」不是单一声明模型：只记线索，不判绿。
                return {"book": book, "verdict": "yellow", "formulas": len(keys),
                        "rows": rows, "truncated": truncated,
                        "reason": "跨案补全下可拼出全册同真（非单一声明模型，只记线索）",
                        "best_true": len(keys), "best_seed": seed.get("id"),
                        "best_undecided": [], "mutually_exclusive": [],
                        "exclusive_pairs_total": 0, "skipped": []}
            true_n = bin(tmask).count("1")
            if true_n > best["true"]:
                best = {"true": true_n, "row": seed.get("id"), "undecided": undecided}
        if hit:
            break

    # 互斥对：在所有已判定行里从未同真、且至少有一行两条都判定的公式对
    excl: list[list[str]] = []
    n = len(keys)
    for i in range(n):
        bi = 1 << i
        if not any(m & bi for m in dd_rows):
            continue
        for j in range(i + 1, n):
            bj = 1 << j
            if not any(m & bj for m in dd_rows):
                continue
            if any((m & bi) and (m & bj) for m in tt_rows):
                continue
            excl.append([keys[i], keys[j]])
    reason = ("全册无一个模型同时为真（有限模型内）——域太小或书自相矛盾"
              if rows else "无可用种子模型")
    if truncated:
        reason += "；抽样有截断（如实记，不冒充全搜）"
    return {"book": book, "verdict": "yellow", "formulas": len(keys), "rows": rows,
            "truncated": truncated, "reason": reason,
            "best_true": best["true"], "best_seed": best["row"],
            "best_undecided": best["undecided"][:8],
            "mutually_exclusive": excl[:10], "exclusive_pairs_total": len(excl),
            "skipped": skipped[:2]}


# ==========================================================================
# 六、负例自证（内存坏料，不落盘）：闸可杀不是自证
# ==========================================================================
def _fake(recs: dict[str, dict], cases: list[dict]) -> tuple[dict, dict, dict, dict]:
    """内存坏料装配：记录表／夹具索引／两张声明池（不走盘）。"""
    by_id = {r["fact_id"]: r for r in recs.values()}
    by_fact: dict[str, list[dict]] = {}
    for c in cases:
        by_fact.setdefault(c["fact"], []).append(c)
    domain_pool, call_pool = build_pools(cases)
    return by_id, by_fact, call_pool, domain_pool


def _ok(name: str, ok: bool, detail: str = "") -> tuple[str, bool, str]:
    return (name, bool(ok), "" if ok else detail)


def selftest() -> list[tuple[str, bool, str]]:
    """四型负例＋两型对照（全在内存，不写盘）。"""
    out: list[tuple[str, bool, str]] = []
    parent = {"fact_id": "T-P", "expression": "p(x) = 1"}
    child = {"fact_id": "T-C", "expression": "q(x) = 1", "derived_from": ["T-P"]}
    seed_bad = {"id": "S-bad", "fact": "T-C", "expected": False,
                "assign": {"x": "x1"},
                "fn": [{"name": "p", "args": ["x1"], "value": 1},
                       {"name": "q", "args": ["x1"], "value": 2}]}

    # 型一：假边（父真子假显然成立）必须红
    by_id, by_fact, cp, dp = _fake({"T-P": parent, "T-C": child}, [seed_bad])
    res = check_edge("T-C", child, by_id, by_fact)
    out.append(_ok("闸可杀·假边父真子假必红", res["verdict"] == "red" and
                   res["counterexample"] is not None, json.dumps(res, ensure_ascii=False)[:160]))

    # 型二：对照——子即父，同模型必不红（门不是逢边必红）
    same = {"fact_id": "T-C2", "expression": "p(x) = 1", "derived_from": ["T-P"]}
    seed_ok = {"id": "S-ok", "fact": "T-C2", "expected": True, "assign": {"x": "x1"},
               "fn": [{"name": "p", "args": ["x1"], "value": 1}]}
    by_id, by_fact, cp, dp = _fake({"T-P": parent, "T-C2": same}, [seed_ok])
    res = check_edge("T-C2", same, by_id, by_fact)
    out.append(_ok("对照·子即父不红（不逢边必红）", res["verdict"] == "yellow"
                   and res["counterexample"] is None and res["decided_models"] > 0,
                   json.dumps(res, ensure_ascii=False)[:160]))

    # 型三：夹具不足（父的解释项缺）→ 黄并点名缺什么，绝不判绿
    child3 = {"fact_id": "T-C3", "expression": "q(x) = 1", "derived_from": ["T-P"]}
    seed3 = {"id": "S-thin", "fact": "T-C3", "expected": True, "assign": {"x": "x1"},
             "fn": [{"name": "q", "args": ["x1"], "value": 1}]}
    by_id, by_fact, cp, dp = _fake({"T-P": parent, "T-C3": child3}, [seed3])
    res = check_edge("T-C3", child3, by_id, by_fact)
    out.append(_ok("闸可杀·解释项缺即黄且点名（不默认为真）",
                   res["verdict"] == "yellow" and res["decided_models"] == 0
                   and any("解释项 p(x1)" in m for m in res["missing"]),
                   json.dumps(res["missing"], ensure_ascii=False)))

    # 型四：同案解释表同键多值 → 该种子判废（fetch 不得拿它当结论）
    seed4 = {"id": "S-conflict", "fact": "T-C", "expected": False, "assign": {"x": "x1"},
             "fn": [{"name": "p", "args": ["x1"], "value": 1},
                    {"name": "p", "args": ["x1"], "value": 2},
                    {"name": "q", "args": ["x1"], "value": 2}]}
    by_id, by_fact, cp, dp = _fake({"T-P": parent, "T-C": child}, [seed4])
    res = check_edge("T-C", child, by_id, by_fact)
    out.append(_ok("闸可杀·同案解释表同键多值不产反例（fail-closed）",
                   res["verdict"] == "yellow" and res["counterexample"] is None
                   and any("同键多值" in m for m in res["missing"]),
                   json.dumps(res, ensure_ascii=False)[:160]))

    # 型五：三值求值与见证门同口径——真夹具逐条复算必须与 expected 一致
    try:
        cases = load_cases(WITNESS_DIR)
        domain_pool, call_pool = build_pools(cases)
        books, _src = load_books(MODEL_DIR)
        mism = []
        undecided = 0
        for case in cases:
            rec = books.get(case["fact"])
            if rec is None:
                mism.append(f"{case['id']}：模型书无 {case['fact']}")
                continue
            ctx, _p = seed_ctx(case, call_pool, domain_pool)
            try:
                got = ev3(parse(rec["expression"]), case.get("assign", {}), ctx)
            except wit.EvalError as exc:
                mism.append(f"{case['id']}：{exc}")
                continue
            if got is UNK:
                undecided += 1
                continue
            if got != case["expected"]:
                mism.append(f"{case['id']}：得 {got}，夹具期望 {case['expected']}")
        out.append(_ok(f"与见证门同口径·全册 {len(cases)} 条夹具三值复算（不确定 {undecided} 条）",
                       not mism, "；".join(mism[:3])))
    except (wit.EvalError, OSError, tomllib.TOMLDecodeError) as exc:
        out.append(_ok("与见证门同口径·全册夹具复算", False, str(exc)))

    # 型六：整册模型全真 → 同书一致性判 ok，边在同一模型下可判
    p6 = {"fact_id": "T-P6", "expression": "p(x) = 1"}
    c6 = {"fact_id": "T-C6", "expression": "q(x) = 1", "derived_from": ["T-P6"]}
    model6 = {"book": "T6", "file": "mem", "note": "", "assign": {"x": "x1"},
              "domains": {},
              "fn": [{"name": "p", "args": ["x1"], "value": 1},
                     {"name": "q", "args": ["x1"], "value": 1}]}
    by_id, by_fact, cp, dp = _fake({"T-P6": p6, "T-C6": c6}, [])
    bres = check_book("T6", ["T-P6", "T-C6"], by_id, by_fact, cp, dp, model6)
    eres = check_edge("T-C6", c6, by_id, by_fact,
                      model_seed=model_case(model6, "T-C6"))
    out.append(_ok("整册模型·全真判 ok 且边可判（同一声明模型）",
                   bres["verdict"] == "ok" and eres["model_decided"] > 0
                   and eres["counterexample"] is None,
                   json.dumps({"book": bres, "edge": eres}, ensure_ascii=False)[:200]))

    # 型七：整册模型里子假 → 边必红、同书必黄（模型不是护身符，闸可杀）
    model7 = {"book": "T7", "file": "mem", "note": "", "assign": {"x": "x1"},
              "domains": {},
              "fn": [{"name": "p", "args": ["x1"], "value": 1},
                     {"name": "q", "args": ["x1"], "value": 2}]}
    by_id, by_fact, cp, dp = _fake({"T-P6": p6, "T-C6": c6}, [])
    bres = check_book("T6", ["T-P6", "T-C6"], by_id, by_fact, cp, dp, model7)
    eres = check_edge("T-C6", c6, by_id, by_fact,
                      model_seed=model_case(model7, "T-C6"))
    out.append(_ok("闸可杀·整册模型里子假即红（模型护不住假边）",
                   eres["verdict"] == "red" and eres["counterexample"] is not None
                   and bres["verdict"] == "yellow"
                   and bres.get("false_formulas") == ["T-C6"],
                   json.dumps({"book": bres, "edge": eres},
                              ensure_ascii=False)[:200]))

    # 型八：整册模型缺自由变量赋值 → 不猜，判黄并点名
    model8 = {"book": "T8", "file": "mem", "note": "", "assign": {},
              "domains": {},
              "fn": [{"name": "p", "args": ["x1"], "value": 1},
                     {"name": "q", "args": ["x1"], "value": 1}]}
    by_id, by_fact, cp, dp = _fake({"T-P6": p6, "T-C6": c6}, [])
    bres = check_book("T8", ["T-P6", "T-C6"], by_id, by_fact, cp, dp, model8)
    out.append(_ok("闸可杀·整册模型缺赋值即黄且点名（不猜）",
                   bres["verdict"] == "yellow" and "缺自由变量赋值" in bres.get("reason", ""),
                   json.dumps(bres, ensure_ascii=False)[:160]))
    return out


# ==========================================================================
# 六之五、开口面（具名子命令·P4-B12）：只读面，逐条有名字有契约
# ==========================================================================
def _load_or_reject():
    """读模型书＋夹具＋整册模型；读不了即红（fail-closed，不猜默认值）。"""
    try:
        books, source = load_books(MODEL_DIR)
        cases = load_cases(WITNESS_DIR)
        book_models = load_book_models(BOOK_MODEL_DIR)
    except (wit.EvalError, OSError, tomllib.TOMLDecodeError) as exc:
        return None, emit("reject", {"load": f"读不了模型书或夹具：{exc}"}, 1)
    if not books:
        return None, emit("reject", {"load": "模型书零条公式（fail-closed）"}, 1)
    return (books, source, cases, book_models), 0


def _cases_by_fact(cases: list[dict]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for case in cases:
        out.setdefault(case["fact"], []).append(case)
    return out


def _take_option(args: list[str], name: str) -> tuple[str, list[str]]:
    """取 `--name <值>`（缺值＝空串——由调用方报用法错；不认的键原样留在 rest 里）。"""
    if name not in args:
        return "", list(args)
    i = args.index(name)
    out = list(args)
    if i + 1 >= len(out):
        return "", [a for a in out if a != name]
    value = out[i + 1]
    del out[i:i + 2]
    return value, out


def cmd_books() -> int:
    """读面：模型书清单（册名／每册在册公式数／整册模型在场与否／夹具条数）。"""
    loaded, code = _load_or_reject()
    if loaded is None:
        return code
    books, source, cases, book_models = loaded
    names = sorted(set(source.values()))
    per_book = {n: sum(1 for f, b in source.items() if b == n and f in books)
                for n in names}
    return emit("ok", {"books": names, "count": len(names),
                       "facts": len(books), "cases": len(cases),
                       "facts_per_book": per_book,
                       "book_models": sorted(book_models)}, 0)


def cmd_edges() -> int:
    """读面：推导边清单（子←父）＋悬空父指针（父不在册）。"""
    loaded, code = _load_or_reject()
    if loaded is None:
        return code
    books, source, cases, book_models = loaded
    edges = sorted((cid, p) for cid, r in books.items()
                   for p in r.get("derived_from", []))
    dangling = sorted({p for _cid, p in edges if p not in books})
    return emit("ok", {"edges": [{"child": c, "parent": p} for c, p in edges],
                       "count": len(edges), "dangling": dangling}, 0)


def cmd_book(book: str) -> int:
    """读面：整册同书一致性（`check_book`）——判据与门禁面同源，不另立语义。

    `--book <册名>`：模型书名。册名不在册／该册零公式即用法错（退 2）。
    """
    loaded, code = _load_or_reject()
    if loaded is None:
        return code
    books, source, cases, book_models = loaded
    if book not in set(source.values()):
        return emit("usage", {"reason": f"模型书里没有 {book!r}"}, 2)
    facts = sorted(f for f, b in source.items() if b == book and f in books)
    if not facts:
        return emit("usage", {"reason": f"{book} 没有在册公式"}, 2)
    by_fact = _cases_by_fact(cases)
    book_cases = [c for f in facts for c in by_fact.get(f, [])]
    call_pool, domain_pool = build_pools(book_cases)
    try:
        res = check_book(book, facts, books, by_fact, call_pool, domain_pool,
                         book_models.get(book))
    except wit.EvalError as exc:
        return emit("reject", {"book": book, "reason": f"解析失败：{exc}"}, 1)
    detail = {"book": book, "facts": len(facts),
              "verdict": res.get("verdict"), "formulas": res.get("formulas"),
              "rows": res.get("rows"), "truncated": res.get("truncated"),
              "model": res.get("model"), "model_file": res.get("model_file"),
              "reason": res.get("reason", ""),
              "false_formulas": res.get("false_formulas", []),
              "undecided_formulas": res.get("undecided_formulas", []),
              "missing": res.get("missing", [])[:8]}
    # 口径与门禁面一致：同书一致性只出「绿（ok）／黄（有限模型内未找到反例·非证明）」，
    # 红只来自「同一个声明模型里确定的父真∧子假」——本面不判红，故退 0。
    return emit("ok", detail, 0)


def cmd_case(book: str, fact: str) -> int:
    """读面：整册模型转成的种子 case（`model_case`）——调用方拿它当判定种子。

    `--book <册名> --fact <公式号>`：整册模型不在场／公式不在册即用法错（退 2）。
    """
    loaded, code = _load_or_reject()
    if loaded is None:
        return code
    books, source, cases, book_models = loaded
    model = book_models.get(book)
    if model is None:
        return emit("usage", {"reason": f"整册模型 {book!r} 不在场"}, 2)
    if fact not in books:
        return emit("usage", {"reason": f"模型书里没有 {fact!r}"}, 2)
    seed = model_case(model, fact)
    return emit("ok", {"book": book, "fact": fact, "case": seed}, 0)


def _openings_main(argv: list[str]) -> int:
    """开口面的子命令派发（逐条有名字有契约；不认的子命令即用法错）。"""
    cmd, rest = argv[0], list(argv[1:])
    if cmd == "books":
        if rest:
            return emit("usage", {"reason": f"用法错：books 不认参数 {rest}"}, 2)
        return cmd_books()
    if cmd == "edges":
        if rest:
            return emit("usage", {"reason": f"用法错：edges 不认参数 {rest}"}, 2)
        return cmd_edges()
    if cmd == "book":
        book, rest = _take_option(rest, "--book")
        if rest:
            return emit("usage", {"reason": f"用法错：book 不认参数 {rest}"}, 2)
        if not book:
            return emit("usage", {"reason": "用法：derive-check book --book <册名>"}, 2)
        return cmd_book(book)
    if cmd == "case":
        book, rest = _take_option(rest, "--book")
        fact, rest = _take_option(rest, "--fact")
        if rest:
            return emit("usage", {"reason": f"用法错：case 不认参数 {rest}"}, 2)
        if not book or not fact:
            return emit("usage",
                        {"reason": "用法：derive-check case --book <册名> --fact <公式号>"}, 2)
        return cmd_case(book, fact)
    return emit("usage", {"reason": f"不认得子命令 {cmd!r}"}, 2)


# ==========================================================================
# 七、主流程
# ==========================================================================
def main(argv: list[str]) -> int:
    # 开口面：具名子命令先于旗标面判（旗标面原样保留，行为不变）。
    if argv and argv[0] in ("books", "edges", "book", "case"):
        return _openings_main(argv)
    show_list = False
    only = None
    do_selftest = False
    loose = False
    show_model = False
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("-h", "--help"):
            print(__doc__)
            return emit("ok", {"help": True}, 0)
        if a == "--list":
            show_list = True
        elif a == "--selftest":
            do_selftest = True
        elif a == "--loose":
            loose = True          # 诊断口径：跨案补全出的反例也算红（不作门禁默认）
        elif a == "--model":
            show_model = True     # 诊断口径：只验整册模型，不跑边
        elif a == "--edge":
            if i + 1 >= len(argv):
                return emit("usage", "--edge 后面要跟子公式 ID", 2)
            only = argv[i + 1]
            i += 1
        else:
            return emit("usage", f"不认识的参数：{a}", 2)
        i += 1

    try:
        books, source = load_books(MODEL_DIR)
        cases = load_cases(WITNESS_DIR)
        book_models = load_book_models(BOOK_MODEL_DIR)
    except (wit.EvalError, OSError, tomllib.TOMLDecodeError) as exc:
        return emit("reject", {"load": f"读不了模型书或夹具：{exc}"}, 1)
    if not books:
        return emit("reject", {"load": "模型书零条公式（fail-closed）"}, 1)

    cases_by_fact: dict[str, list[dict]] = {}
    for case in cases:
        cases_by_fact.setdefault(case["fact"], []).append(case)

    if show_model:
        for name in sorted(book_models):
            m = book_models[name]
            facts = sorted(f for f, b in source.items() if b == name and f in books)
            res = check_book(name, facts, books, cases_by_fact, {}, {}, m)
            print(f"  [{'OK' if res['verdict'] == 'ok' else 'YEL'}] {name}"
                  f"（{m['file']}）：{res.get('reason', '全册公式在整册模型下同时为真')}")
            for fid in res.get("false_formulas", []):
                print(f"      false: {fid}")
            for fid in res.get("undecided_formulas", []):
                print(f"      unknown: {fid}")
            for text in res.get("missing", [])[:4]:
                print(f"      缺：{text}")
        return emit("ok", {"book_models": sorted(book_models),
                           "checked": len(book_models)}, 0)

    edges = sorted((cid, p) for cid, r in books.items()
                   for p in r.get("derived_from", []))
    dangling = sorted({p for _cid, p in edges if p not in books})
    if only is not None:
        if only not in books:
            return emit("usage", f"模型书里没有 {only}", 2)
        edges = [(cid, p) for cid, p in edges if cid == only]
        if not edges:
            return emit("usage", f"{only} 没有出边", 2)

    if show_list:
        for cid, parent in edges:
            print(f"  {cid} ← {parent}（子夹具 {len(cases_by_fact.get(cid, []))} 条｜"
                  f"父夹具 {len(cases_by_fact.get(parent, []))} 条）")
        print(f"  推导边 {len(edges)} 条｜公式 {len(books)}｜夹具 {len(cases)} 条")
        return emit("ok", {"edges": len(edges), "ran": False}, 0)

    results = []
    per_child: dict[str, dict] = {}
    for cid, parent in edges:
        rec = books[cid]
        if cid not in per_child:
            bm = book_models.get(source.get(cid, ""))
            seed = model_case(bm, cid) if bm is not None else None
            per_child[cid] = check_edge(cid, rec, books, cases_by_fact,
                                        cross_case_as_red=loose, model_seed=seed)
        base = per_child[cid]
        row = dict(base)
        row["parent"] = parent
        row["edge"] = f"{cid} ← {parent}"
        row["premise"] = base["parents"]
        results.append(row)

    book_results = []
    if only is None:
        for name in sorted(set(source.values())):
            facts = sorted(f for f, b in source.items() if b == name and f in books)
            if not facts:
                continue
            book_cases = [c for f in facts for c in cases_by_fact.get(f, [])]
            bdp, bcp = build_pools(book_cases)
            try:
                book_results.append(check_book(name, facts, books, cases_by_fact,
                                               bcp, bdp, book_models.get(name)))
            except wit.EvalError as exc:
                book_results.append({"book": name, "verdict": "yellow",
                                     "reason": f"解析失败：{exc}", "rows": 0,
                                     "mutually_exclusive": []})

    checks = selftest()
    if do_selftest:
        for name, ok, why in checks:
            print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f"   ← {why}" if not ok else ""))
        bad = [n for n, ok, _ in checks if not ok]
        return emit("reject" if bad else "ok",
                    {"selftest": [{"name": n, "ok": ok, "detail": d} for n, ok, d in checks]},
                    1 if bad else 0)

    reds = [r for r in results if r["verdict"] == "red"]
    decided = [r for r in results if r["verdict"] == "yellow" and r["decided_models"]]
    undetermined = [r for r in results if r["verdict"] == "yellow" and not r["decided_models"]]
    with_leads = [r for r in results if r["lead_count"] and r["verdict"] != "red"]
    books_ok = [b for b in book_results if b["verdict"] == "ok"]
    books_yel = [b for b in book_results if b["verdict"] == "yellow"]
    selftest_red = [n for n, ok, _ in checks if not ok]

    for r in reds:
        c = r["counterexample"]
        print(f"  [RED] {r['edge']}  反例：种子 {c['seed']}（{c['seed_fact']}，{c['basis']}）"
              f"赋值 {json.dumps(c['assign'], ensure_ascii=False)}")
    for r in with_leads[:5]:
        c = r["leads"][0]
        print(f"  [LEAD] {r['edge']}  线索（跨案补全，不计红）：种子 {c['seed']}（{c['seed_fact']}）"
              f"赋值 {json.dumps(c['assign'], ensure_ascii=False)}")
    if undetermined[:3]:
        for r in undetermined[:3]:
            print(f"  [YEL] {r['edge']}  缺：{'；'.join(r['missing']) or '无可用种子'}")
    print(f"  边 {len(results)} 条：红 {len(reds)}｜黄·已判定未找到反例（非证明）{len(decided)}"
          f"｜黄·夹具不足以判定 {len(undetermined)}｜其中带跨案线索 {len(with_leads)}")

    # 按书分账（整册模型覆盖的书单列，让「模型把多少条边判掉」一眼可见）
    per_book: dict[str, dict] = {}
    for r in results:
        b = source.get(r["child"], "?")
        row = per_book.setdefault(b, {"edges": 0, "red": 0, "decided": 0,
                                      "undetermined": 0, "model": r.get("model"),
                                      "model_decided": 0})
        row["edges"] += 1
        row["model_decided"] += 1 if r.get("model_decided") else 0
        if r["verdict"] == "red":
            row["red"] += 1
        elif r["decided_models"]:
            row["decided"] += 1
        else:
            row["undetermined"] += 1
    for b in sorted(per_book):
        row = per_book[b]
        tag = f"｜整册模型 {row['model']}" if row["model"] else ""
        print(f"  [{b}] 边 {row['edges']}：红 {row['red']}｜已判定 {row['decided']}"
              f"｜判不了 {row['undetermined']}{tag}")

    print(f"  同书一致性 {len(book_results)} 本：全册同真模型 {len(books_ok)}｜黄 {len(books_yel)}")
    for b in books_yel:
        print(f"  [YEL] {b['book']}：{b['reason']}（已判定最多同时为真 {b.get('best_true', 0)}/"
              f"{b['formulas']} 条；互斥对 {b.get('exclusive_pairs_total', 0)}）")
    for name, ok, detail in checks:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f"   ← {detail}" if not ok else ""))

    detail = {
        "edges": len(results), "mode": "loose" if loose else "strict", "red": len(reds),
        "yellow_decided": len(decided), "yellow_undetermined": len(undetermined),
        "counterexamples": [r["counterexample"] for r in reds],
        "leads": [{"edge": r["edge"], "lead": r["leads"][0]} for r in with_leads],
        "undetermined": [{"edge": r["edge"], "missing": r["missing"],
                          "truncated": r["truncated"]} for r in undetermined],
        "books": len(book_results), "books_ok": [b["book"] for b in books_ok],
        "books_yellow": [{k: v for k, v in b.items() if k != "best_undecided"}
                         for b in books_yel],
        "book_models": sorted(book_models), "per_book": per_book,
        "dangling_parents": dangling,
        "selftest": [{"name": n, "ok": ok, "detail": d} for n, ok, d in checks],
    }
    code = 1 if (reds or selftest_red or dangling) else 0
    status = "reject" if code else "ok"
    return emit(status, detail, code)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

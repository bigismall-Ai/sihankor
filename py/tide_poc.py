#!/usr/bin/env python3
"""潮汐事务 PoC —— 法源件→注册→潮汐（息/消/闭合）→派生视图，走一遍是否可行。

跑法：
    cd sihankor && tide-poc
退出码：0＝全绿；1＝有红。

验证面：
  ✅ 公理入册：版本＝内容哈希（法源件无 version 字段）；公式 axiom_context＝id 指针
  ✅ 三文件合并加载：全局 fact_id 唯一；重名／悬空／成环／退人上游一律整目录拒、零注册
  ✅ 语义身份：α-归一规范文本＋公理上下文指纹＋推导上游身份派生；解析不了退人（带警告）
  ✅ 人话：内联 gloss；lint 前哨（禁元数据词／禁日期／一句）；绑版本；stale 为派生量
  ✅ 潮汐：正向闭包、息/消事件、两路独立重算判闭合、commit/rollback、增量＝全量
  ✅ 派生文字视图：模板填充、字节确定、缺格标缺、不回流、与已提交版对表（git HEAD）
  ✅ 回指列：索引每条公式行印材料断言号（←M-xxx／无锚 ←∅；RT-02/03/04 的输入），
     照 D 三规矩——两渲字节同、不回流（只读材料册不写账）、不编造（无锚印 ∅ 不造号）
  ✅ 审计三点：结构孤儿、隐边、死边（全档大潮逐公理掀潮，只看不改）
  ✅ 基线对表：既有指纹漂移／条目删除必须显式申报（不再数「36」这个常数）
  ✅ 退人隔离：解析不了的式子默认无签名，不自动记成「人已确认」
  ✅ 账本可重放：事件落自测生成物目录（键 generated／selftest），重放身份表＝现态
  ✅ 判重第二规范形：自由变量按首现序归一（canon_free），换名等价即拒；身份派生零改动
  ✅ 同名覆写防护＋账图对账：在册 fact_id 拒覆写（FACT_ID_EXISTS）；身份表逐条对回账本事件链
  ✅ 变异对照：篡改回执／基线指纹／账本／身份表，四处坏样本都能让闸红（不再是自证）
  ❌ 缓做（设备层）：基础件/设备/组件运行时、铭牌查重双钩、Rust 核心、nomenclator 接线
  ❌ 缓做（语义层）：符号表与定义/定理分层、TID-06 读法修正、法源里的测试夹具公理

建模取舍（如实声明，不是法）：
  1. 公式的重算输出＝identity，输入含推导上游（derived_from）的身份——
     推导边因此能把波传下去；设备世界的对应物是 out_hash。
  2. rollback 用「暂存区不落地」实现：闭合失败则事件不入账、身份不换、公理还原，
     可观测后果（账本哈希不变）与真回滚一致。
  3. lint 只装三条前哨；词册与「无新对象」检查缓做。
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import tomllib
from collections import Counter
from pathlib import Path

from boot import repo_root, paths as _paths  # noqa: E402  唯一 bootstrap
ROOT = repo_root(Path(__file__)); PATHS = _paths(ROOT)
sys.path.insert(0, str(Path(__file__).resolve().parent))  # 本件同目录设备（不按布局名拼）
SELFTEST_LEDGER = "ledger.ndjson"  # 本设备自测账文件名（裸名住所属设备）
from ruling import check_all as check_ruling_format  # noqa: E402  归一化设备
MODEL_DIR = PATHS.get("core_mathematical_model")
CLAIMS_PATH = MODEL_DIR / "_material" / "claims.toml"  # 材料断言册（回指列数据源）
LAW_DIR = PATHS.get("core_law")
REBASE_DIR = LAW_DIR / "rebases"  # 指纹变更申报（改既有公式必须留一张）
GEN_DIR = PATHS.get("generated")
MODEL_OUT = GEN_DIR / "model"
SELFTEST_OUT = GEN_DIR / "selftest"

GENESIS = "0" * 16
HUMAN_WARNING = "解析器不认这条式子：身份由人显式命名，机械派生被禁止。"
FORBIDDEN = ("这个公式说的是", "本条", "本公式", "裁定", "MOC")
DATE_RE = re.compile(r"\d{4}")

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, ok, detail="") -> None:
    RESULTS.append((name, bool(ok), str(detail)))


def sha16(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:16]


# ==========================================================================
# 一、表达式：lexer / parser / α-归一规范渲染
# ==========================================================================
class ExprError(Exception):
    pass


ALIAS = (("<->", "⟺"), ("->", "→"), ("<=", "≤"), (">=", "≥"), ("!=", "≠"))
TOKEN_RE = re.compile(
    r"\s*(?:(?P<num>\d+(?:\.\d+)?)"
    r"|(?P<op>Σ|⟺|→|∧|∨|¬|≠|≤|≥|∈|∉|⊆|∪|∩|∀|∃|[=*/+\-^=<>,.:\(\)])"
    r"|(?P<ident>[A-Za-zΑ-Ωα-ω][A-Za-zΑ-Ωα-ω0-9_'.]*))"
)


def tokenize(src: str):
    for a, b in ALIAS:
        src = src.replace(a, b)
    out, pos = [], 0
    while pos < len(src):
        m = TOKEN_RE.match(src, pos)
        if not m or m.end() == pos:
            if src[pos:].strip() == "":
                break
            raise ExprError(f"lex@{pos}: {src[pos:pos + 8]!r}")
        pos = m.end()
        if m.lastgroup == "num":
            out.append(("num", m.group("num")))
        elif m.lastgroup == "op":
            out.append(("op", m.group("op")))
        else:
            out.append(("ident", m.group("ident")))
    return out


class Parser:
    CMP = {"=", "≠", "≤", "≥", "<", ">", "∈", "∉", "⊆"}

    def __init__(self, toks):
        self.toks, self.i = toks, 0

    def peek(self):
        return self.toks[self.i] if self.i < len(self.toks) else (None, None)

    def accept(self, val, kind="op"):
        k, v = self.peek()
        if k == kind and v == val:
            self.i += 1
            return v
        return None

    def expect(self, kind, val=None):
        k, v = self.peek()
        if k == kind and (val is None or v == val):
            self.i += 1
            return v
        raise ExprError(f"expect {kind} {val}, got {k} {v}")

    def parse(self):
        node = self.parse_type()
        if self.i != len(self.toks):
            raise ExprError("trailing tokens")
        return node

    def parse_type(self):
        l = self.parse_iff()
        if self.accept(":"):
            return ("type", l, self.parse_type())
        return l

    def parse_iff(self):
        l = self.parse_imp()
        while self.accept("⟺"):
            l = ("bin", "⟺", l, self.parse_imp())
        return l

    def parse_imp(self):
        l = self.parse_or()
        while self.accept("→"):
            l = ("bin", "→", l, self.parse_or())
        return l

    def parse_or(self):
        l = self.parse_and()
        while self.accept("∨"):
            l = ("bin", "∨", l, self.parse_and())
        return l

    def parse_and(self):
        l = self.parse_cmp()
        while self.accept("∧"):
            l = ("bin", "∧", l, self.parse_cmp())
        return l

    def parse_cmp(self):
        l = self.parse_add()
        while True:
            k, v = self.peek()
            if k == "op" and v in self.CMP:
                self.i += 1
                l = ("bin", v, l, self.parse_add())
            else:
                return l

    def parse_add(self):
        l = self.parse_mul()
        while True:
            k, v = self.peek()
            if k == "op" and v in {"+", "-", "∪"}:
                self.i += 1
                l = ("bin", v, l, self.parse_mul())
            else:
                return l

    def parse_mul(self):
        l = self.parse_unary()
        while True:
            k, v = self.peek()
            if k == "op" and v in {"*", "/", "∩", "^"}:
                self.i += 1
                l = ("bin", v, l, self.parse_unary())
            else:
                return l

    def parse_unary(self):
        k, v = self.peek()
        if k == "op" and v == "¬":
            self.i += 1
            return ("un", "¬", self.parse_unary())
        if k == "op" and v in ("∀", "∃"):
            self.i += 1
            return self.parse_quant(v)
        if k == "op" and v == "Σ":
            # 语法 v2（裁定 intent-dock-1 丙项）：有界求和走量词同构节点
            # （"quant","Σ",…）——render／canon_free／α 归一按符号参数化，零新机制。
            self.i += 1
            return self.parse_quant(v)
        return self.parse_atom()

    def parse_quant(self, q):
        binds = []
        while True:
            name = self.expect("ident")
            dom = None
            if self.accept("∈"):
                dom = self.parse_atom()
            binds.append((name, dom))
            if self.accept(","):
                continue
            break
        self.expect("op", ".")
        return ("quant", q, binds, self.parse_type())

    def parse_atom(self):
        k, v = self.peek()
        if k == "num":
            self.i += 1
            return ("num", v)
        if k == "op" and v == "(":
            self.i += 1
            items = [self.parse_type()]
            while self.accept(","):
                items.append(self.parse_type())
            self.expect("op", ")")
            return items[0] if len(items) == 1 else ("tuple", items)
        if k == "ident":
            self.i += 1
            if self.accept("("):
                args = [self.parse_type()]
                while self.accept(","):
                    args.append(self.parse_type())
                self.expect("op", ")")
                return ("call", v, args)
            return ("id", v)
        raise ExprError(f"atom got {k} {v}")


NEEDS_PAREN = {"bin", "type", "un", "quant"}


def _par(n, env, ctr):
    s = render(n, env, ctr)
    return "(" + s + ")" if n[0] in NEEDS_PAREN else s


def render(n, env=None, ctr=None):
    """α-归一规范渲染：约束变量按绑定序改名为 q0,q1,…；自由变量保持原名。"""
    if env is None:
        env = {}
    if ctr is None:
        ctr = [0]
    k = n[0]
    if k == "num":
        return n[1]
    if k == "id":
        return env.get(n[1], n[1])
    if k == "call":
        return n[1] + "(" + ", ".join(render(a, env, ctr) for a in n[2]) + ")"
    if k == "tuple":
        return "(" + ", ".join(render(a, env, ctr) for a in n[1]) + ")"
    if k == "type":
        return _par(n[1], env, ctr) + " : " + _par(n[2], env, ctr)
    if k == "bin":
        return _par(n[2], env, ctr) + " " + n[1] + " " + _par(n[3], env, ctr)
    if k == "un":
        return "¬" + _par(n[2], env, ctr)
    if k == "quant":
        _, q, binds, body = n
        newenv, parts = dict(env), []
        for name, dom in binds:
            qn = f"q{ctr[0]}"
            ctr[0] += 1
            newenv[name] = qn
            parts.append(qn + (" ∈ " + render(dom, env, ctr) if dom is not None else ""))
        return q + " " + ", ".join(parts) + " . " + render(body, newenv, ctr)
    raise ExprError(k)


def canonical(stmt: str):
    """三档之两档：能解析→alpha_normalized（附规范文本）；否则 unsupported。"""
    try:
        ast = Parser(tokenize(stmt)).parse()
        return "alpha_normalized", render(ast)
    except ExprError:
        return "unsupported", None


def _free_in_order(n, bound, order, seen) -> None:
    """按渲染序（＝文本首现序）收自由变量名；约束作用域内不算。"""
    k = n[0]
    if k == "id":
        if n[1] not in bound and n[1] not in seen:
            seen.add(n[1])
            order.append(n[1])
    elif k == "call":
        for a in n[2]:
            _free_in_order(a, bound, order, seen)
    elif k == "bin":
        _free_in_order(n[2], bound, order, seen)
        _free_in_order(n[3], bound, order, seen)
    elif k == "un":
        _free_in_order(n[2], bound, order, seen)
    elif k == "quant":
        for _name, dom in n[2]:
            if dom is not None:  # 论域在绑定作用域之外，先按外层走
                _free_in_order(dom, bound, order, seen)
        _free_in_order(n[3], bound | {name for name, _ in n[2]}, order, seen)
    elif k == "tuple":
        for a in n[1]:
            _free_in_order(a, bound, order, seen)
    elif k == "type":
        _free_in_order(n[1], bound, order, seen)
        _free_in_order(n[2], bound, order, seen)


def _all_names(n, acc: set) -> None:
    """收式子里出现过的所有名字（含函数名与约束名），占位名避让用。"""
    k = n[0]
    if k == "id":
        acc.add(n[1])
    elif k == "call":
        acc.add(n[1])
        for a in n[2]:
            _all_names(a, acc)
    elif k == "bin":
        _all_names(n[2], acc)
        _all_names(n[3], acc)
    elif k == "un":
        _all_names(n[2], acc)
    elif k == "quant":
        for name, dom in n[2]:
            acc.add(name)
            if dom is not None:
                _all_names(dom, acc)
        _all_names(n[3], acc)
    elif k == "tuple":
        for a in n[1]:
            _all_names(a, acc)
    elif k == "type":
        _all_names(n[1], acc)
        _all_names(n[2], acc)


def canon_free(stmt: str) -> tuple[str, str | None]:
    """第二规范形：自由变量按首现序改名为 qfv0、qfv1…（约束变量照旧 α-归一）。

    判重用的第二证据，不进身份派生——身份仍只吃 canon，存量指纹零漂移。
    占位名避让式内已出现的名字，防与函数名／既有名撞车。
    """
    try:
        ast = Parser(tokenize(stmt)).parse()
    except ExprError:
        return "unsupported", None
    order, seen = [], set()
    _free_in_order(ast, frozenset(), order, seen)
    used: set = set()
    _all_names(ast, used)
    env: dict[str, str] = {}
    for i, name in enumerate(order):
        ph = f"qfv{i}"
        while ph in used:
            ph += "'"
        used.add(ph)
        env[name] = ph
    return "alpha_normalized", render(ast, env)


# ==========================================================================
# 二、账本：append-only ＋ 哈希链
# ==========================================================================
LEDGER: list[dict] = []

# 事件型闭集（fail-closed）：账本事件的合法型全集，别的型一律拒。
# 存量 18 型按调用面分组照录（tide_poc 自身／ironbird 网关／ironbird PCM）；
# intent.hypothesis.* 三型系 D5 意图事件族入账批扩员——公式面 INT-23..25 的
# 事件谓词名与此处型串同名对表（册、码同名绑定，改名须贯通两处）。
EVENT_TYPES = frozenset({
    # tide_poc 自身（注册／人话／装载／潮汐／退役）
    "register_rejected", "formula_registered", "identity_underivable",
    "gloss_registered", "gloss_rejected", "load_rejected", "identity_updated",
    "flow", "ebb", "tide_committed", "formula_retired",
    # ironbird 网关（py/ironbird/gateway.py：执行必入账＋证据＋门）
    "dev.record", "evidence", "gate",
    # ironbird PCM（py/ironbird/pcm.py：批与钻）
    "batch", "drill",
    # 意图事件族（D5：立假设／改κ／状态迁移——每事件带 κ 值与状态）
    "intent.hypothesis.opened", "intent.hypothesis.kappa_changed",
    "intent.hypothesis.transitioned",
})


def append_event(type_: str, payload: dict) -> dict:
    if type_ not in EVENT_TYPES:
        raise ValueError(f"事件型 {type_!r} 不在闭集（fail-closed，不默认）")
    prev = LEDGER[-1]["hash"] if LEDGER else GENESIS
    body = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    ev = {"type": type_, "payload": payload, "t": len(LEDGER),
          "prev": prev, "hash": sha16(prev + "|" + type_ + "|" + body)}
    LEDGER.append(ev)
    return ev


def ledger_hash() -> str:
    return LEDGER[-1]["hash"] if LEDGER else GENESIS


def verify_chain() -> bool:
    prev = GENESIS
    for i, ev in enumerate(LEDGER):
        body = json.dumps(ev["payload"], ensure_ascii=False, sort_keys=True)
        # t＝行位（R-08 五本对齐：只篡 t 也要红——t 不入哈希体，链验必须单查）
        if ev.get("t") != i or ev["prev"] != prev \
                or ev["hash"] != sha16(prev + "|" + ev["type"] + "|" + body):
            return False
        prev = ev["hash"]
    return True


# ==========================================================================
# 三、公理册（版本＝内容哈希）与公式注册（语义身份派生）
# ==========================================================================
AXIOMS: dict[str, dict] = {}
RAW_AXIOM_ROWS: list[dict] = []  # 原始公理行（查「无手写 version」用，来源 law/axioms/）
REG: dict[str, dict] = {}
IDENT2FACT: dict[str, str] = {}
FREE2FACT: dict[tuple, str] = {}  # (canon_free 文本, ctx 排序键) → fact_id 第二判重索引
QUARANTINE: dict[str, dict] = {}  # 退人档隔离区：未显式签名者不得算已签
EDGES: list[tuple[str, str]] = []  # (consumer, producer) 正向声明
TIDES: list[dict] = []
SOURCE: dict[str, str] = {}  # fact_id → 来源文件名（跨模型证据）


class LoadReject(Exception):
    """加载拒载：整目录拒、零注册。rule 用于执法条款（TID-08）。"""

    def __init__(self, reason: str, detail: str = "", rule: str | None = None):
        super().__init__(f"{reason}: {detail}")
        self.reason, self.detail, self.rule = reason, detail, rule


def load_axioms() -> None:
    RAW_AXIOM_ROWS.clear()
    for path in sorted((LAW_DIR / "axioms").glob("*.toml")):
        with open(path, "rb") as f:
            doc = tomllib.load(f)
        for a in doc["axiom"]:
            RAW_AXIOM_ROWS.append(a)
            tier, canon = canonical(a["statement"])
            AXIOMS[a["axiom_id"]] = {
                "statement": a["statement"], "canon": canon,
                "version": sha16(canon or a["statement"]),
                "provenance": a.get("provenance", {}),
            }


def ctx_version(ids) -> str:
    return sha16("|".join(sorted(AXIOMS[i]["version"] for i in ids)))


def content_parts(expr, ctx, canon, upstream_idents) -> str:
    parts = [canon if canon else expr, ctx_version(ctx)]
    parts += sorted(upstream_idents)
    return "|".join(parts)


def derive_identity(fact_id, expression, axiom_context, upstream_ids):
    """唯一身份派生入口：基线脚本与加载器都只走这里。"""
    tier, canon = canonical(expression)
    if tier != "alpha_normalized":
        return tier, canon, "human:" + fact_id
    return tier, canon, "si:" + sha16(content_parts(expression, axiom_context, canon, upstream_ids))


def gloss_lint(text: str):
    if not text.strip():
        return False, "空"
    for w in FORBIDDEN:
        if w in text:
            return False, f"禁词 {w}"
    if DATE_RE.search(text):
        return False, "含日期"
    if len(text) > 40:
        return False, "超长"
    if text.count("。") > 1:
        return False, "多句"
    return True, ""


def register(rec: dict, signed_by: str | None = None) -> dict:
    """注册一条公式。

    退人档（解析不了）不再自动获得人情签名：默认 signed_by=None，进入隔离区
    QUARANTINE，必须由本批显式传入签名人才能算「已签」。默认值签名是假签，
    它会让账本里出现一个从未表态的人。

    两道执法闸（RUL dedup-and-replace，只拦新登记、不动身份派生）：
      一、同名覆写：在册 fact_id 直接拒（FACT_ID_EXISTS），换内容走 rebases 申报路；
      二、第二规范形判重：canon 不同而 canon_free 相同（自由变量换名等价）即拒。
    """
    if rec["fact_id"] in REG:
        append_event("register_rejected", {
            "fact_id": rec["fact_id"], "reason": "FACT_ID_EXISTS",
            "existing_identity": REG[rec["fact_id"]]["identity"],
            "detail": "在册 fact_id 拒覆写，换内容走 rebases 申报路",
            "rule": "dedup-and-replace"})
        return {"decision": "FACT_ID_EXISTS",
                "identity": REG[rec["fact_id"]]["identity"],
                "tier": REG[rec["fact_id"]]["tier"]}
    ups = [REG[u]["identity"] for u in rec.get("derived_from", [])]
    tier, canon, ident = derive_identity(
        rec["fact_id"], rec["expression"], rec["axiom_context"], ups)
    if ident in IDENT2FACT:
        append_event("register_rejected", {
            "fact_id": rec["fact_id"], "reason": "NAME_COLLISION",
            "collides_with": IDENT2FACT[ident]})
        return {"decision": "NAME_COLLISION", "identity": ident, "tier": tier}
    cfree_key = None
    if tier == "alpha_normalized":
        cf_tier, cf = canon_free(rec["expression"])
        if cf_tier == "alpha_normalized":
            cfree_key = (cf, tuple(sorted(rec["axiom_context"])))
            twin = FREE2FACT.get(cfree_key)
            if twin is not None and REG[twin]["canon"] != canon:
                append_event("register_rejected", {
                    "fact_id": rec["fact_id"], "reason": "NAME_COLLISION",
                    "collides_with": twin, "detail": "自由变量换名等价",
                    "rule": "dedup-and-replace"})
                return {"decision": "NAME_COLLISION", "identity": ident, "tier": tier}
    IDENT2FACT[ident] = rec["fact_id"]
    if cfree_key is not None:
        FREE2FACT[cfree_key] = rec["fact_id"]
    entry = {
        "fact_id": rec["fact_id"], "label": rec.get("semantic_label", ""),
        "expr": rec["expression"], "tier": tier, "canon": canon,
        "ctx": list(rec["axiom_context"]), "derived": list(rec.get("derived_from", [])),
        "identity": ident, "needs_human": tier != "alpha_normalized",
        "cfree": cfree_key,
    }
    REG[rec["fact_id"]] = entry
    append_event("formula_registered", {
        "fact_id": rec["fact_id"], "identity": ident, "tier": tier,
        "ctx": entry["ctx"], "derived": entry["derived"]})
    decision = "OK"
    if entry["needs_human"]:
        QUARANTINE[rec["fact_id"]] = {"identity": ident, "signed_by": signed_by}
        append_event("identity_underivable", {
            "fact_id": rec["fact_id"], "warning": HUMAN_WARNING, "signed_by": signed_by})
        if signed_by is None:
            decision = "QUARANTINED"
    g = rec.get("gloss", "")
    if g:
        ok, why = gloss_lint(g)
        if ok:
            append_event("gloss_registered", {"fact_id": rec["fact_id"], "identity": ident, "gloss": g})
        else:
            append_event("gloss_rejected", {"fact_id": rec["fact_id"], "gloss": g, "why": why})
    return {"decision": decision, "identity": ident, "tier": tier}


# ==========================================================================
# 四、三文件合并加载：校验先行，整目录拒、零注册
# ==========================================================================
def reset_state() -> None:
    AXIOMS.clear()
    RAW_AXIOM_ROWS.clear()
    REG.clear()
    IDENT2FACT.clear()
    FREE2FACT.clear()
    QUARANTINE.clear()
    EDGES.clear()
    TIDES.clear()
    LEDGER.clear()
    SOURCE.clear()


def load_records() -> list[dict]:
    """按文件名顺序合并各模型书的 formula（顶层 *.toml；_ 分区不参与）。"""
    recs: list[dict] = []
    SOURCE.clear()
    for path in sorted(MODEL_DIR.glob("*.toml")):
        with open(path, "rb") as f:
            doc = tomllib.load(f)
        for rec in doc.get("formula", []):
            recs.append(rec)
            SOURCE.setdefault(rec["fact_id"], path.stem)
    return recs


def validate_records(recs: list[dict]):
    """纯校验函数：不碰 REG／账本。返回 (by_id, tier)。"""
    ids = [r["fact_id"] for r in recs]
    dup = sorted(fid for fid, n in Counter(ids).items() if n > 1)
    if dup:
        raise LoadReject("DUP_FACT_ID", "、".join(dup))
    by_id = {r["fact_id"]: r for r in recs}

    dangling = sorted({d for r in recs for d in r.get("derived_from", []) if d not in by_id})
    if dangling:
        raise LoadReject("DANGLING_UPSTREAM", "、".join(dangling))

    state: dict[str, int] = {}

    def walk(node: str, path: list[str]) -> None:
        st = state.get(node, 0)
        if st == 1:
            raise LoadReject("CYCLE", " → ".join(path + [node]))
        if st == 2:
            return
        state[node] = 1
        for up in by_id[node].get("derived_from", []):
            walk(up, path + [node])
        state[node] = 2

    for fid in sorted(by_id):
        walk(fid, [])

    tiers = {fid: canonical(r["expression"])[0] for fid, r in by_id.items()}
    handwritten = sorted(
        (r["fact_id"], up)
        for r in recs
        for up in r.get("derived_from", [])
        if tiers[up] != "alpha_normalized")
    if handwritten:
        raise LoadReject("HANDWRITTEN_UPSTREAM",
                         "、".join(f"{a}→{b}" for a, b in handwritten),
                         rule="TID-08")
    return by_id, tiers


def topo_records(by_id: dict[str, dict]) -> list[str]:
    """先上游后下游；同层按 fact_id 排序，保证确定。"""
    order: list[str] = []
    seen: set[str] = set()

    def visit(node: str) -> None:
        if node in seen:
            return
        seen.add(node)
        for up in by_id[node].get("derived_from", []):
            visit(up)
        order.append(node)

    for fid in sorted(by_id):
        visit(fid)
    return order


def reject(reason: str, detail: str = "", rule: str | None = None) -> None:
    payload = {"reason": reason, "detail": detail}
    if rule:
        payload["rule"] = rule
    append_event("load_rejected", payload)


def load_and_register(recs: list[dict] | None = None):
    """两遍注册：第一遍算 canon/tier（校验），第二遍按拓扑序 register()。"""
    if recs is None:
        recs = load_records()
    try:
        by_id, tiers = validate_records(recs)
    except LoadReject as e:
        reject(e.reason, e.detail, e.rule)
        raise
    for fid in topo_records(by_id):
        register(by_id[fid])
    return by_id, tiers


# ==========================================================================
# 五、潮汐：正向闭包、息推、消回、闭合、commit/rollback
# ==========================================================================
def rebuild_edges() -> None:
    EDGES.clear()
    for f in REG.values():
        for a in f["ctx"]:
            EDGES.append((f["fact_id"], a))
        for u in f["derived"]:
            EDGES.append((f["fact_id"], u))


def consumers_of(node: str):
    return [c for (c, p) in EDGES if p == node]


def affect(roots) -> set[str]:
    seen, stack = set(), list(roots)
    while stack:
        n = stack.pop()
        for c in consumers_of(n):
            if c not in seen:
                seen.add(c)
                stack.append(c)
    return seen


def topo(nodes) -> list[str]:
    order, visited = [], set()

    def visit(n):
        if n in visited:
            return
        visited.add(n)
        for u in REG[n]["derived"]:
            if u in nodes:
                visit(u)
        order.append(n)

    for n in sorted(nodes):
        visit(n)
    return order


def recompute(fact_id: str, staging: dict) -> str:
    f = REG[fact_id]
    ups = [staging.get(u, {}).get("identity", REG[u]["identity"]) for u in f["derived"]]
    _, _, ident = derive_identity(fact_id, f["expr"], f["ctx"], ups)
    return ident


def staged_output(node: str, staging: dict) -> str:
    if node in staging:
        return staging[node]["identity"]
    if node in REG:
        return REG[node]["identity"]
    return AXIOMS[node]["version"]


def tide(axiom_id: str, new_statement: str,
         fail_inject=frozenset(), corrupt=frozenset()) -> dict:
    """一次潮汐：改公理 → 波及闭包 → 息（拓扑序重算）→ 消（逆序回执）→ 闭合判定。

    闭合不再是自己跟自己比：第一遍算出中间态，第二遍走**独立重算**（只吃上游
    已发布值），两路不一致即判不闭合。fail_inject／corrupt 是变异对照用的坏样本，
    用来证明这道闸真的会红。
    """
    old = dict(AXIOMS[axiom_id])
    tier, canon = canonical(new_statement)
    AXIOMS[axiom_id].update({"statement": new_statement, "canon": canon,
                             "version": sha16(canon or new_statement)})
    rebuild_edges()
    affected = affect([axiom_id])
    order = topo(affected)
    staging, flows, ebbs = {}, [], []
    for u in order:
        staging[u] = {"identity": recompute(u, staging)}
        for p in REG[u]["ctx"] + REG[u]["derived"]:
            flows.append({"edge": (p, u), "out": staged_output(p, staging)})
    for u in set(fail_inject) | set(corrupt):
        if u in staging:
            staging[u]["identity"] = "si:" + "0" * 16
    # 第二遍独立重算：上游取「已发布值」，不用第一遍的 staging 中间结果
    fresh = {}
    for u in order:
        ups = [fresh.get(x, staged_output(x, staging)) for x in REG[u]["derived"]]
        _, _, fresh[u] = derive_identity(u, REG[u]["expr"], REG[u]["ctx"], ups)
    accepts = {u: fresh[u] == staging[u]["identity"] for u in order}
    hash_ok = all(accepts.values())
    flow_out = {tuple(fl["edge"]): fl["out"] for fl in flows}
    for u in reversed(order):
        for p in REG[u]["ctx"] + REG[u]["derived"]:
            ebbs.append({"edge": (u, p), "consumed": flow_out.get((p, u)),
                         "accept": accepts[u]})
    # 结构配对：每条声明边恰好一息一消，且消收到的是息发出的那个值
    paired = (len(flows) == len(ebbs)
              and {fl["edge"] for fl in flows}
              == {(eb["edge"][1], eb["edge"][0]) for eb in ebbs}
              and all(flow_out.get((eb["edge"][1], eb["edge"][0])) == eb["consumed"]
                      for eb in ebbs))
    closed = paired and hash_ok
    if closed:
        for u in order:
            old_id = REG[u]["identity"]
            if old_id != staging[u]["identity"]:
                append_event("identity_updated",
                             {"fact_id": u, "old": old_id, "new": staging[u]["identity"]})
            REG[u]["identity"] = staging[u]["identity"]
        for fl in flows:
            append_event("flow", {"from": fl["edge"][0], "to": fl["edge"][1], "out": fl["out"]})
        for eb in ebbs:
            append_event("ebb", {"from": eb["edge"][0], "to": eb["edge"][1],
                                 "consumed": eb["consumed"], "accept": eb["accept"]})
        append_event("tide_committed", {"root": axiom_id, "affected": sorted(order)})
        TIDES.append({"root": axiom_id, "affected": sorted(order),
                      "flows": flows, "ebbs": ebbs, "verdict": "commit"})
        return {"verdict": "commit", "affected": sorted(order), "flows": flows,
                "ebbs": ebbs, "hash_ok": hash_ok, "paired": paired}
    AXIOMS[axiom_id].update(old)  # 事务回滚：公理还原，事件与身份不动
    return {"verdict": "rollback", "affected": sorted(order), "flows": flows,
            "ebbs": ebbs, "hash_ok": hash_ok, "paired": paired}


def full_recompute_all() -> dict:
    fresh = {}
    for u in topo(set(REG)):
        f = REG[u]
        ups = [fresh.get(x, REG[x]["identity"]) for x in f["derived"]]
        _, _, fresh[u] = derive_identity(u, f["expr"], f["ctx"], ups)
    return fresh


# ==========================================================================
# 五之二、账本重放与基线对表（闸的独立证据来源）
# ==========================================================================
def fold_identities(events=None) -> dict[str, str]:
    """从账本重放身份表：注册、更新、退役三类事件。"""
    ids: dict[str, str] = {}
    for ev in (LEDGER if events is None else events):
        if ev["type"] == "formula_registered":
            ids[ev["payload"]["fact_id"]] = ev["payload"]["identity"]
        elif ev["type"] == "identity_updated":
            ids[ev["payload"]["fact_id"]] = ev["payload"]["new"]
        elif ev["type"] == "formula_retired":
            ids.pop(ev["payload"]["fact_id"], None)
    return ids


def parse_identities_tsv(text: str) -> dict[str, tuple[str, str]]:
    rows: dict[str, tuple[str, str]] = {}
    for line in text.splitlines()[1:]:
        if not line.strip():
            continue
        fid, tier, ident = line.split("\t")
        rows[fid] = (tier, ident)
    return rows


def git_show(relpath: str) -> str | None:
    """读 git HEAD 里的已提交版本；无 git 或未入仓时返回 None。"""
    try:
        p = subprocess.run(["git", "-C", str(ROOT), "show", f"HEAD:{relpath}"],
                           capture_output=True, text=True, check=False)
    except OSError:
        return None
    return p.stdout if p.returncode == 0 else None


def git_show_index(relpath: str) -> str | None:
    """读暂存区（index）版本；pre-commit 用（此时 HEAD 还是父提交）。"""
    try:
        p = subprocess.run(["git", "-C", str(ROOT), "show", f":{relpath}"],
                           capture_output=True, text=True, check=False)
    except OSError:
        return None
    return p.stdout if p.returncode == 0 else None


def baseline_diff(old: dict, new: dict) -> dict[str, list[str]]:
    """基线对表：changed＝同一 fact_id 指纹变了；added／removed＝集合变了。"""
    changed = sorted(k for k in old.keys() & new.keys() if old[k] != new[k])
    return {"changed": changed,
            "added": sorted(new.keys() - old.keys()),
            "removed": sorted(old.keys() - new.keys())}


def load_rebases() -> dict[str, list[tuple[str, str]]]:
    """读指纹变更申报：fact_id → [(旧身份, 新身份), …]。

    多条申报按「旧→新」串成链，允许同一公式跨批多次申报；
    申报与实际逐字不符即红。
    """
    out: dict[str, list[tuple[str, str]]] = {}
    if not REBASE_DIR.exists():
        return out
    for path in sorted(REBASE_DIR.glob("*.toml")):
        with open(path, "rb") as f:
            doc = tomllib.load(f)
        for r in doc.get("rebase", []):
            out.setdefault(r["fact_id"], []).append((r["old"], r["new"]))
    return out


def rebase_reach(entries, base: str) -> set[str]:
    """从基线出发沿申报链可达的身份集合（向前）。"""
    seen = {base}
    frontier = {base}
    while frontier:
        nxt = set()
        for v in frontier:
            for old, new in entries:
                if old == v and new not in seen:
                    seen.add(new)
                    nxt.add(new)
        frontier = nxt
    return seen


def rebase_history(entries, base: str) -> set[str]:
    """从基线往回追：已被历史申报消费过的身份（向后）。"""
    seen = {base}
    frontier = {base}
    while frontier:
        nxt = set()
        for v in frontier:
            for old, new in entries:
                if new == v and old not in seen:
                    seen.add(old)
                    nxt.add(old)
        frontier = nxt
    return seen


def reconcile_identities(rows: dict[str, tuple[str, str]], events,
                         declared: dict[str, list[tuple[str, str]]]) -> list[str]:
    """账图对账：identities.tsv 每条身份必须对回账本事件链（登记／申报）。

    现态值来自 fold_identities（登记／更新／退役三类事件重放）；表里既不是
    现态值、又不在从现态出发／回追的申报可达集里，就是绕开账本换了血——红。
    纯函数：不碰 REG／账本，篡改样本进来只出不进。
    """
    folded = fold_identities(events)
    problems: list[str] = []
    for fid, (_tier, ident) in sorted(rows.items()):
        cur = folded.get(fid)
        if cur is None:
            problems.append(f"{fid} 账本无登记事件")
            continue
        if ident == cur:
            continue
        entries = declared.get(fid, [])
        if ident not in rebase_reach(entries, cur) | rebase_history(entries, cur):
            problems.append(f"{fid} 身份对不上账本事件链（表 {ident[:10]}，账 {cur[:10]}）")
    return problems


# ==========================================================================
# 六、审计两点：结构孤儿、隐边
# ==========================================================================
def audit(extra_declared=()):
    referenced = {a for f in REG.values() for a in f["ctx"]}
    orphans = sorted(set(AXIOMS) - referenced)
    declared = {(f["fact_id"], p) for f in REG.values() for p in f["ctx"] + f["derived"]}
    declared |= set(extra_declared)
    witnessed = {(ev["payload"]["from"], ev["payload"]["to"])
                 for ev in LEDGER if ev["type"] == "ebb"}
    hidden = sorted(e for e in witnessed if e not in declared)
    dead = sorted(declared - witnessed)
    return orphans, hidden, dead


def full_tide_audit(extra_declared=()) -> dict:
    """全档大潮检测（AUD-01：只看不改）：逐公理掀一次潮，数声明边的见证面。

    每条公理换一个可解析的等价变体（原式 ∧ 原式）掀潮，让波及闭包内的每条
    声明边都真实走一遍息／消；跑完把公理、身份、账本、潮汐栈全部还原——
    账本哈希与身份表不变（readonly），两跑同果（idempotent）。
    extra_declared 只给自测造坏样本用（造一条没有潮能到达的声明边）。
    """
    snap_axioms = {k: dict(v) for k, v in AXIOMS.items()}
    snap_reg = {k: dict(v) for k, v in REG.items()}
    led_len, tides_len = len(LEDGER), len(TIDES)
    h0 = ledger_hash()
    ids0 = {k: v["identity"] for k, v in REG.items()}
    declared = {(f["fact_id"], p) for f in REG.values() for p in f["ctx"] + f["derived"]}
    declared |= set(extra_declared)
    runs = []
    try:
        for aid in sorted(AXIOMS):
            stmt = AXIOMS[aid]["statement"]
            try:
                res = tide(aid, f"({stmt}) ∧ ({stmt})")
                runs.append({"axiom": aid, "verdict": res["verdict"],
                             "affected": len(res["affected"])})
            except Exception as e:  # 解析不了即如实记，不吞
                runs.append({"axiom": aid, "verdict": "error", "detail": str(e)})
        orphans, hidden, dead = audit(extra_declared)
    finally:
        AXIOMS.clear(); AXIOMS.update(snap_axioms)
        REG.clear(); REG.update(snap_reg)
        del LEDGER[led_len:]
        del TIDES[tides_len:]
        rebuild_edges()
    readonly = (ledger_hash() == h0
                and all(REG[k]["identity"] == v for k, v in ids0.items()))
    return {"runs": runs, "declared": len(declared), "dead": dead,
            "orphans": orphans, "hidden": hidden, "readonly": readonly}


# ==========================================================================
# 七、派生文字视图（模板填充、字节确定、源哈希新鲜度）
# ==========================================================================
def gloss_state(f: dict):
    evs = [e for e in LEDGER if e["type"] == "gloss_registered"
           and e["payload"]["fact_id"] == f["fact_id"]]
    if not evs:
        return None, False
    g = evs[-1]["payload"]
    return g["gloss"], g["identity"] != f["identity"]


def load_claims_map() -> dict[str, list[str]]:
    """材料断言 → 回指映射：fact_id → [claim id]（升序，确定）。

    只读不写（D：不回流）；缺材料册即抛错——渲染面不许拿「全 ←∅」冒充
    「没有材料」（D：不编造），缺文件的账由覆盖门（coverage）红。
    """
    with open(CLAIMS_PATH, "rb") as f:
        doc = tomllib.load(f)
    out: dict[str, list[str]] = {}
    for c in doc.get("claim", []):
        for fid in c.get("derived_to", []):
            out.setdefault(fid, []).append(c["id"])
    for v in out.values():
        v.sort()
    return out


def render_index() -> str:
    """模型索引（正脸）。回指列印该公式行的材料断言号：←M-063,M-064；无锚印 ←∅。"""
    claims = load_claims_map()
    lines = ["<!-- source: ledger@" + ledger_hash() + " -->",
             "# 潮汐事务 · 模型索引（生成物，勿手改）", ""]
    for fid in sorted(REG):
        f = REG[fid]
        g, stale = gloss_state(f)
        gs = "〔缺〕" if g is None else (("〔陈旧〕" + g) if stale else g)
        refs = claims.get(fid, [])
        back = "←" + ",".join(refs) if refs else "←∅"
        lines.append(f"- {fid}｜{f['label']}｜{f['tier']}｜`{f['expr']}`｜"
                     f"人话：{gs}｜公理：{'、'.join(f['ctx'])}｜回指：{back}")
    return "\n".join(lines) + "\n"


def render_identities() -> str:
    rows = sorted((fid, f["tier"], f["identity"]) for fid, f in REG.items())
    return "fact_id\ttier\tidentity\n" + "".join(
        f"{a}\t{b}\t{c}\n" for a, b, c in rows)


def render_tide_report(t: dict) -> str:
    lines = ["<!-- source: ledger@" + ledger_hash() + " -->",
             "# 潮汐报告（生成物，勿手改）", "",
             f"变更 {t['root']} 波及 {len(t['affected'])} 点：{'、'.join(t['affected'])}", "",
             "涨 · 息："]
    for fl in t["flows"]:
        lines.append(f"- {fl['edge'][0]} → {fl['edge'][1]}（out={fl['out'][:8]}…）")
    lines.append("")
    lines.append("落 · 消：")
    for eb in t["ebbs"]:
        mark = "pass" if eb["accept"] else "FAIL"
        lines.append(f"- {eb['edge'][0]} ⇢ {eb['edge'][1]}"
                     f"（consumed={eb['consumed'][:8]}…，{mark}）")
    lines.append("")
    lines.append(f"闭合：{t['verdict']}；息 {len(t['flows'])} 条、消 {len(t['ebbs'])} 条")
    return "\n".join(lines) + "\n"


def drop_fixtures(prefix: str = "TMP-") -> None:
    """自测夹具退出全局态：先落退役事件（账本只追加），再清注册表。

    以前只删 REG 不记退役，账本与现态永久分歧——重放闸一开就会红。
    """
    for fid in [f for f in REG if f.startswith(prefix)]:
        key = REG[fid].get("cfree")
        if key is not None:
            FREE2FACT.pop(key, None)
        append_event("formula_retired", {"fact_id": fid, "identity": REG[fid]["identity"]})
        IDENT2FACT.pop(REG[fid]["identity"], None)
        QUARANTINE.pop(fid, None)
        del REG[fid]
    rebuild_edges()


def expect_reject(name: str, recs: list[dict], reason: str, rule=None) -> None:
    """拒载自测：断言拒因、事件、以及「抛错前零注册」；账本回滚到测试前。"""
    reg_before = {k: v["identity"] for k, v in REG.items()}
    led_len = len(LEDGER)
    got = None
    try:
        load_and_register(recs)
    except LoadReject as e:
        got = e
    zero_reg = {k: v["identity"] for k, v in REG.items()} == reg_before
    ev = LEDGER[led_len] if len(LEDGER) > led_len else None
    ev_ok = (ev is not None and ev["type"] == "load_rejected"
             and ev["payload"].get("reason") == reason)
    if rule is not None:
        ev_ok = ev_ok and ev["payload"].get("rule") == rule
    ok = got is not None and got.reason == reason and zero_reg and ev_ok
    detail = f"reason={getattr(got, 'reason', None)} zero_reg={zero_reg} event={ev_ok}"
    if rule is not None:
        detail += f" rule={getattr(got, 'rule', None)}"
    check(name, ok, detail)
    del LEDGER[led_len:]


# ==========================================================================
# 八、走一遍：canonical 段（先渲正脸）→ selftest 段（另账自测）
# ==========================================================================
def main(argv=None) -> int:
    args = list(argv or [])
    if any(a != "--hook" for a in args):
        print("用法：tide-poc [--hook]")
        return 2
    hook_mode = "--hook" in args

    # —— canonical 段：只录正式法源，正脸先渲 ——
    reset_state()
    load_axioms()
    recs = load_records()
    by_id, tiers = load_and_register(recs)

    # 公理原始行已随 load_axioms() 收进 RAW_AXIOM_ROWS（来源 law/axioms/）

    # 基线对表：基线来自 git 里已提交的 identities.tsv（不在数「36」这个常数上）
    baseline_text = git_show(PATHS.rel("generated", "model", "identities.tsv"))
    baseline_src = "git HEAD"
    if baseline_text is None:
        p = MODEL_OUT / "identities.tsv"
        baseline_text = p.read_text(encoding="utf-8") if p.exists() else ""
        baseline_src = "盘上旧件" if baseline_text else "无基线"
    baseline = parse_identities_tsv(baseline_text) if baseline_text else {}
    current = {fid: (f["tier"], f["identity"]) for fid, f in REG.items()}
    bd = baseline_diff(baseline, current)
    declared = load_rebases()
    undeclared, dangling_decl = [], []
    for fid in bd["changed"]:
        base_ident = baseline.get(fid, (None, None))[1]
        if current[fid][1] not in rebase_reach(declared.get(fid, []), base_ident):
            undeclared.append(fid)
    for fid in bd["changed"]:
        base_ident = baseline.get(fid, (None, None))[1]
        entries = declared.get(fid, [])
        reach = rebase_reach(entries, base_ident) | rebase_history(entries, base_ident)
        if any(new_ident not in reach for _old, new_ident in entries):
            dangling_decl.append(fid)
    check("指纹漂移均有申报（旧→新逐字对上）", not undeclared,
          f"源={baseline_src} 未申报={undeclared}")
    check("申报无残留（每条都对应本次变化）", not dangling_decl,
          f"对不上={dangling_decl}")
    check("无未申报删除（删条目须显式改基线）", not bd["removed"],
          f"消失={bd['removed']}")
    recon = reconcile_identities(baseline, LEDGER, declared)
    check("身份表对回账本（每条对回登记／申报）", not recon, "；".join(recon[:3]))

    ruling_findings = check_ruling_format()
    check("裁定格式与引用合规（归一化设备）", not ruling_findings,
          "；".join(f"{n}:{m}" for n, m in ruling_findings[:3]))

    check("fact_id 唯一", len(by_id) == len(recs))
    check("公理册无手写 version", all("version" not in a for a in RAW_AXIOM_ROWS))
    check("公理指针全可解", all(a in AXIOMS for r in recs for a in r["axiom_context"]))
    check("推导指针全可解", all(d in by_id for r in recs for d in r.get("derived_from", [])))
    check("全部注册（注册数＝法源条数）", len(REG) == len(by_id), f"{len(REG)}/{len(by_id)}")
    unsigned = sorted(fid for fid, f in REG.items()
                      if f["needs_human"] and QUARANTINE.get(fid, {}).get("signed_by") is None)
    check("退人档无签名即隔离（不得算已签）", not unsigned, "、".join(unsigned))

    if not hook_mode:
        MODEL_OUT.mkdir(parents=True, exist_ok=True)
        SELFTEST_OUT.mkdir(parents=True, exist_ok=True)
        (GEN_DIR / "model-index.md").unlink(missing_ok=True)
        (GEN_DIR / "tide-report.md").unlink(missing_ok=True)

    idx = render_index()
    ids = render_identities()
    if not hook_mode:
        (MODEL_OUT / "model-index.md").write_text(idx, encoding="utf-8")
        (MODEL_OUT / "identities.tsv").write_text(ids, encoding="utf-8")
    check("正脸索引确定（两渲字节同）", idx == render_index())
    check("正脸身份表确定（两渲字节同）", ids == render_identities())
    if hook_mode:
        committed_idx = git_show_index(PATHS.rel("generated", "model", "model-index.md"))
        committed_ids = git_show_index(PATHS.rel("generated", "model", "identities.tsv"))
        face_name = "正脸与暂存版一致（不自我比对）"
        face_detail = "正脸未随模型更新（需重渲并 git add 生成物目录）"
    else:
        committed_idx = git_show(PATHS.rel("generated", "model", "model-index.md"))
        committed_ids = git_show(PATHS.rel("generated", "model", "identities.tsv"))
        face_name = "正脸与已提交版一致（不自我比对）"
        face_detail = "正脸未随模型更新（需重渲并提交生成物目录）"
    if committed_idx is None or committed_ids is None:
        check(face_name, True, "无 git 基线，跳过")
    else:
        check(face_name, committed_idx == idx and committed_ids == ids, face_detail)
    face = idx + ids
    check("正脸无 TMP", "TMP" not in face)

    # —— selftest 段：重置模型/账本（保留检查结果列表），另起一本账 ——
    reset_state()
    load_axioms()
    recs = load_records()
    by_id, tiers = load_and_register(recs)

    # —— 场景：α-等价撞车（改变量名不成新事实）——
    r1 = register({"fact_id": "TMP-ALPHA-1", "semantic_label": "α等价甲",
                   "expression": "∀ x . x = x", "axiom_context": ["AX-ALPHA"], "gloss": "换名不换事。"})
    r2 = register({"fact_id": "TMP-ALPHA-2", "semantic_label": "α等价乙",
                   "expression": "∀ y . y = y", "axiom_context": ["AX-ALPHA"], "gloss": "换名不换事。"})
    check("α-等价异名撞车（拒绝）", r1["decision"] == "OK" and r2["decision"] == "NAME_COLLISION")

    # —— 场景：越界式子退人 ——
    r3 = register({"fact_id": "TMP-UNSUP", "semantic_label": "越界例",
                   "expression": "A ⊕ B", "axiom_context": ["AX-CANON-SUBSET"], "gloss": "越界式子退人。"})
    warned = any(e["type"] == "identity_underivable" and e["payload"]["fact_id"] == "TMP-UNSUP"
                 for e in LEDGER)
    check("解析不了退人＋警告", r3["identity"].startswith("human:") and warned)
    check("退人档默认无签名（不自动记账成人已确认）",
          r3["decision"] == "QUARANTINED"
          and QUARANTINE.get("TMP-UNSUP", {}).get("signed_by") is None)
    r3b = register({"fact_id": "TMP-SIGNED", "semantic_label": "显式签名例",
                    "expression": "C ⊕ D", "axiom_context": ["AX-ALPHA"]},
                   signed_by="human:test")
    check("退人档显式签名后不算隔离",
          r3b["decision"] == "OK" and QUARANTINE["TMP-SIGNED"]["signed_by"] == "human:test")

    # —— 场景：坏人话被 lint 拒 ——
    register({"fact_id": "TMP-BADG", "semantic_label": "坏人话",
              "expression": "a = a", "axiom_context": ["AX-ALPHA"], "gloss": "MOC 裁定 2026 的规矩"})
    check("坏人话被拒（禁词＋日期）", any(e["type"] == "gloss_rejected" for e in LEDGER))

    # —— 场景：自由变量换名等价（第二规范形判重，RUL dedup-and-replace）——
    rf1 = register({"fact_id": "TMP-FV-1", "semantic_label": "自由变量甲",
                    "expression": "∀ x . hash(u) ≠ hash(v)",
                    "axiom_context": ["AX-HASH"], "gloss": "换自由变量名不换事。"})
    rf2 = register({"fact_id": "TMP-FV-2", "semantic_label": "自由变量乙",
                    "expression": "∀ y . hash(a) ≠ hash(b)",
                    "axiom_context": ["AX-HASH"], "gloss": "换自由变量名不换事。"})
    fv_ev = [e for e in LEDGER if e["type"] == "register_rejected"
             and e["payload"].get("fact_id") == "TMP-FV-2"]
    check("自由变量换名等价撞车拒绝（第二规范形）",
          rf1["decision"] == "OK" and rf2["decision"] == "NAME_COLLISION"
          and bool(fv_ev) and fv_ev[-1]["payload"].get("detail") == "自由变量换名等价",
          f"r1={rf1['decision']} r2={rf2['decision']} "
          f"detail={fv_ev[-1]['payload'].get('detail') if fv_ev else None}")
    rf3 = register({"fact_id": "TMP-FV-3", "semantic_label": "自由变量丙",
                    "expression": "∀ z . hash(c) < hash(d)",
                    "axiom_context": ["AX-HASH"], "gloss": "真不同语义，不误伤。"})
    check("自由变量真不同不误伤", rf3["decision"] == "OK", rf3["decision"])

    # —— 场景：同名覆写防护（FACT_ID_EXISTS，RUL dedup-and-replace）——
    ro1 = register({"fact_id": "TMP-OVR", "semantic_label": "覆写目标",
                    "expression": "w ≠ w", "axiom_context": ["AX-ALPHA"],
                    "gloss": "在册身份不许原地覆写。"})
    expr0, ident0 = REG["TMP-OVR"]["expr"], REG["TMP-OVR"]["identity"]
    ro2 = register({"fact_id": "TMP-OVR", "semantic_label": "覆写攻击",
                    "expression": "b ≠ b", "axiom_context": ["AX-ALPHA"],
                    "gloss": "在册身份不许原地覆写。"})
    ovr_ev = [e for e in LEDGER if e["type"] == "register_rejected"
              and e["payload"].get("fact_id") == "TMP-OVR"]
    check("同名覆写被拒（FACT_ID_EXISTS，事件带 rule）",
          ro1["decision"] == "OK" and ro2["decision"] == "FACT_ID_EXISTS"
          and REG["TMP-OVR"]["expr"] == expr0 and REG["TMP-OVR"]["identity"] == ident0
          and bool(ovr_ev) and ovr_ev[-1]["payload"].get("rule") == "dedup-and-replace",
          f"decision={ro2['decision']} expr={REG['TMP-OVR']['expr']} "
          f"rule={ovr_ev[-1]['payload'].get('rule') if ovr_ev else None}")

    # —— 闸可杀：篡改身份表一行，账图对账必须红 ——
    rows_true = {fid: (f["tier"], f["identity"]) for fid, f in REG.items()}
    tampered = dict(rows_true)
    hit_fid = sorted(tampered)[0]
    tampered[hit_fid] = (tampered[hit_fid][0], "si:" + "e" * 16)
    recon_true = reconcile_identities(rows_true, LEDGER, load_rebases())
    recon_bad = reconcile_identities(tampered, LEDGER, load_rebases())
    check("闸可杀·篡改身份表由账图对账检出",
          not recon_true and len(recon_bad) == 1 and hit_fid in recon_bad[0],
          f"true={recon_true} bad={recon_bad}")

    # —— 场景：潮汐 commit ——
    before_ids = {k: v["identity"] for k, v in REG.items()}
    res = tide("AX-HASH", "hash16(a) = hash16(b) ⟺ a = b")
    check("潮汐 commit", res["verdict"] == "commit")
    alpha_aff = [k for k in res["affected"] if REG[k]["tier"] == "alpha_normalized"]
    human_aff = [k for k in res["affected"] if REG[k]["tier"] != "alpha_normalized"]
    check("波及非空且 α 档身份全换、退人档身份不动",
          len(alpha_aff) > 0
          and all(REG[k]["identity"] != before_ids[k] for k in alpha_aff)
          and all(REG[k]["identity"] == before_ids[k] for k in human_aff),
          f"affected={len(res['affected'])} α={len(alpha_aff)} human={len(human_aff)}")
    check("息消逐边配对", len(res["flows"]) == len(res["ebbs"]) > 0,
          f"息 {len(res['flows'])}／消 {len(res['ebbs'])}")
    check("增量＝全量", all(REG[k]["identity"] == v for k, v in full_recompute_all().items()))

    # —— 场景：闭合失败回滚 ——
    h0, ids0 = ledger_hash(), {k: v["identity"] for k, v in REG.items()}
    res2 = tide("AX-HASH", "hash32(a) = hash32(b) ⟺ a = b", fail_inject={"THM-02"})
    check("闭合失败判回滚", res2["verdict"] == "rollback")
    check("回滚后账本哈希不变", ledger_hash() == h0)
    check("回滚后身份不变", all(REG[k]["identity"] == ids0[k] for k in REG))

    # —— 变异对照：证明闸真的会红，不是自己跟自己比 ——
    res_corrupt = tide("AX-HASH", "hash16(a) = hash16(b) ⟺ a = b", corrupt={"THM-02"})
    check("闸可杀·篡改回执即判不闭合", res_corrupt["verdict"] == "rollback"
          and not res_corrupt["hash_ok"], f"verdict={res_corrupt['verdict']}")
    syn_old = {"TMP-BASE": ("alpha_normalized", "si:" + "1" * 16)}
    syn_new = {"TMP-BASE": ("alpha_normalized", "si:" + "2" * 16)}
    check("闸可杀·基线指纹漂移可检出",
          baseline_diff(syn_old, syn_new)["changed"] == ["TMP-BASE"])
    replay_ok = fold_identities() == {fid: f["identity"] for fid, f in REG.items()}
    append_event("identity_updated",
                 {"fact_id": "TID-03", "old": "x", "new": "si:" + "f" * 16})
    replay_catches = fold_identities() != {fid: f["identity"] for fid, f in REG.items()}
    LEDGER.pop()
    check("闸可杀·账本篡改由重放检出", replay_ok and replay_catches)

    # —— 场景：公理变后旧人话判陈旧 ——
    g, stale = gloss_state(REG["TID-03"])
    check("旧人话判陈旧（派生量）", g is not None and stale)

    # —— 场景：审计（绕过声明的消费 → 隐边；无人引用 → 孤儿）——
    # 坏样本只在内存里造，不占法源条目（RUL orphan-axiom-retirement）
    led_len = len(LEDGER)
    fake_orphan = "TMP-ORPHAN"
    _tier, fake_canon = canonical("witnessed(i) ∨ orphan(i)")
    AXIOMS[fake_orphan] = {"statement": "witnessed(i) ∨ orphan(i)",
                           "canon": fake_canon, "version": sha16(fake_canon),
                           "provenance": {}}
    append_event("ebb", {"from": "TID-03", "to": "AX-GLOSS", "consumed": "bypass", "accept": True})
    fx_orphans, fx_hidden, _fx_dead = audit()
    check("孤儿点名", fx_orphans == [fake_orphan], str(fx_orphans))
    check("隐边检出", fx_hidden == [("TID-03", "AX-GLOSS")], str(fx_hidden))
    del LEDGER[led_len:]  # 假边只作自测输入，不留在可重放的账本里
    del AXIOMS[fake_orphan]

    # —— 大潮全档：逐公理掀潮，实测死边清零（只看不改，跑完还原）——
    full1 = full_tide_audit()
    full2 = full_tide_audit()
    check("大潮全档·每条公理都掀得动（全 commit、无解析失败）",
          all(r["verdict"] == "commit" for r in full1["runs"]),
          str([r for r in full1["runs"] if r["verdict"] != "commit"]))
    check("大潮全档·死边清零", full1["dead"] == [], str(full1["dead"][:5]))
    check("大潮全档·只看不改（账本与身份还原）", full1["readonly"])
    check("大潮全档·幂等（两跑同果）", full1 == full2)
    bad = full_tide_audit(extra_declared=[("TMP-NO-WAVE", "AX-NONE")])
    check("闸可杀·无潮可及的声明边被判死",
          bad["dead"] == [("TMP-NO-WAVE", "AX-NONE")], str(bad["dead"][:5]))
    orphans, hidden, dead = full1["orphans"], full1["hidden"], full1["dead"]

    # —— 场景：事件型闭集执法（D5 意图事件族入账批扩员）——
    led_len = len(LEDGER)
    ev_new_ok = all(
        append_event(t, {"h": "h1", "kappa": "1/2", "state": "U"})["type"] == t
        for t in ("intent.hypothesis.opened", "intent.hypothesis.kappa_changed",
                  "intent.hypothesis.transitioned"))
    try:
        append_event("intent.hypothesis.made_up", {"h": "h1"})   # 闭集外坏型
        ev_bad_rejected = False
    except ValueError:
        ev_bad_rejected = True
    check("事件型闭集执法（三型在册、坏型必拦）", ev_new_ok and ev_bad_rejected)
    del LEDGER[led_len:]  # 自测事件不入可重放的账本

    # —— 场景：派生视图（确定、不回流、新鲜）——
    h_view = ledger_hash()
    idx1, idx2 = render_index(), render_index()
    rep1 = render_tide_report(TIDES[-1])
    rep2 = render_tide_report(TIDES[-1])
    check("视图确定（两渲字节同）", idx1 == idx2 and rep1 == rep2)
    check("视图不回流", ledger_hash() == h_view)
    if hook_mode:
        check("新鲜度（重渲与落盘一致）", True, "hook 模式不落盘，跳过")
    else:
        (SELFTEST_OUT / "tide-report.md").write_text(rep1, encoding="utf-8")
        check("新鲜度（重渲与落盘一致）",
              (SELFTEST_OUT / "tide-report.md").read_text(encoding="utf-8")
              == render_tide_report(TIDES[-1]))
    check("账本链自洽", verify_chain())

    # —— 四类拒载：纯校验先行，整目录拒、零注册 ——
    expect_reject("拒载·重名", [
        {"fact_id": "TMP-DUP", "expression": "a = a", "axiom_context": ["AX-ALPHA"]},
        {"fact_id": "TMP-DUP", "expression": "b = b", "axiom_context": ["AX-ALPHA"]},
    ], "DUP_FACT_ID")
    expect_reject("拒载·悬空上游", [
        {"fact_id": "TMP-DANGLING", "expression": "a = a",
         "axiom_context": ["AX-ALPHA"], "derived_from": ["TMP-NOT-THERE"]},
    ], "DANGLING_UPSTREAM")
    expect_reject("拒载·有环", [
        {"fact_id": "TMP-CYC-A", "expression": "a = a",
         "axiom_context": ["AX-ALPHA"], "derived_from": ["TMP-CYC-B"]},
        {"fact_id": "TMP-CYC-B", "expression": "b = b",
         "axiom_context": ["AX-ALPHA"], "derived_from": ["TMP-CYC-A"]},
    ], "CYCLE")
    expect_reject("拒载·退人上游（TID-08）", [
        {"fact_id": "TMP-HAND-UP", "expression": "A ⊕ B", "axiom_context": ["AX-ALPHA"]},
        {"fact_id": "TMP-HAND-DN", "expression": "c = c",
         "axiom_context": ["AX-ALPHA"], "derived_from": ["TMP-HAND-UP"]},
    ], "HANDWRITTEN_UPSTREAM", rule="TID-08")
    expect_reject("拒载·退人→退人（TID-08 严格口径）", [
        {"fact_id": "TMP-HAND-A", "expression": "A ⊕ B", "axiom_context": ["AX-ALPHA"]},
        {"fact_id": "TMP-HAND-B", "expression": "C ⊕ D",
         "axiom_context": ["AX-ALPHA"], "derived_from": ["TMP-HAND-A"]},
    ], "HANDWRITTEN_UPSTREAM", rule="TID-08")

    drop_fixtures()

    # —— 跨模型潮汐：改 AX-CANON-SUBSET，三本必须齐动（放在所有旧检查之后）——
    res_cross = tide("AX-CANON-SUBSET", "parseable(e) ∨ mark(e, unsupported) ∨ recoverable(e)")
    check("跨模型潮汐 commit", res_cross["verdict"] == "commit")
    dep_books = {SOURCE[r["fact_id"]] for r in recs
                 if "AX-CANON-SUBSET" in r["axiom_context"]}
    check("潮到每一本声明依赖的模型", {SOURCE[f] for f in res_cross["affected"]} >= dep_books,
          str(sorted({SOURCE[f] for f in res_cross["affected"]})) + " ⊉ " + str(sorted(dep_books)))
    rep = render_tide_report(TIDES[-1])
    if hook_mode:
        check("自测报告确定（两渲字节同）", rep == render_tide_report(TIDES[-1]))
    else:
        (SELFTEST_OUT / "tide-report.md").write_text(rep, encoding="utf-8")
        check("自测报告新鲜度（重渲与落盘一致）",
              (SELFTEST_OUT / "tide-report.md").read_text(encoding="utf-8") == rep)
    check("账本链自洽（终态，含跨模型潮汐）", verify_chain())

    # —— 账本落盘＋重放：账本不再只活在内存里 ——
    state_now = {fid: f["identity"] for fid, f in REG.items()}
    check("账本可重放（内存重放＝现态）", fold_identities() == state_now)
    led_path = SELFTEST_OUT / SELFTEST_LEDGER
    if hook_mode:
        check("账本落盘且可重放（文件重放＝现态）", True, "hook 模式不落盘，跳过")
    else:
        led_path.write_text("".join(json.dumps(ev, ensure_ascii=False, sort_keys=True) + "\n"
                                   for ev in LEDGER), encoding="utf-8")
        from_file = [json.loads(line) for line in
                     led_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        check("账本落盘且可重放（文件重放＝现态）",
              fold_identities(from_file) == state_now, f"{led_path.name} 事件 {len(from_file)} 条")

    # —— 汇报 ——
    tiers = Counter(f["tier"] for f in REG.values())
    print(f"潮汐：AX-HASH 变更波及 {len(res['affected'])} 点 → {res['verdict']}；"
          f"回滚潮波及 {len(res2['affected'])} 点 → {res2['verdict']}")
    print(f"跨模型：AX-CANON-SUBSET 波及 {len(res_cross['affected'])} 点 → "
          f"{res_cross['verdict']}；来源 "
          f"{sorted({SOURCE[f] for f in res_cross['affected']})}")
    print(f"档位：{dict(tiers)}｜孤儿：{orphans}｜隐边：{hidden}｜死边 {len(dead)} 条"
          f"（全档大潮：{len(full1['runs'])} 条公理逐条掀潮，已清零）")
    print()
    passed = sum(1 for _, ok, _ in RESULTS if ok)
    for name, ok, detail in RESULTS:
        mark = "PASS" if ok else "FAIL"
        line = f"  [{mark}] {name}"
        if detail and not ok:
            line += f"   ← {detail}"
        print(line)
    print(f"\n  {passed}/{len(RESULTS)} 项通过")
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

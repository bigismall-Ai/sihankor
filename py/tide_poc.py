#!/usr/bin/env python3
"""潮汐事务 PoC —— 法源件→注册→潮汐（息/消/闭合）→派生视图，走一遍是否可行。

跑法：
    cd sihankor && python3 py/tide_poc.py
退出码：0＝全绿；1＝有红。

验证面：
  ✅ 公理入册：版本＝内容哈希（法源件无 version 字段）；公式 axiom_context＝id 指针
  ✅ 语义身份：α-归一规范文本＋公理上下文指纹＋推导上游身份派生；解析不了退人（带警告）
  ✅ 人话：内联 gloss；lint 前哨（禁元数据词／禁日期／一句）；绑版本；stale 为派生量
  ✅ 潮汐：正向闭包、息/消事件、闭合、commit/rollback、增量＝全量
  ✅ 派生文字视图：模板填充、字节确定、缺格标缺、源哈希新鲜度、不回流
  ✅ 审计两点：结构孤儿、隐边（大潮全档缓做）
  ❌ 缓做（设备层）：基础件/设备/组件运行时、铭牌查重双钩、Rust 核心、nomenclator 接线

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
import sys
import tomllib
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODEL_DIR = ROOT / "core" / "mathematical-model"
GEN_DIR = ROOT / "generated"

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
    r"|(?P<op>⟺|→|∧|∨|¬|≠|≤|≥|∈|∉|⊆|∪|∩|∀|∃|[=*/+\-^=<>,.:\(\)])"
    r"|(?P<ident>[A-Za-zΑ-Ωα-ω][A-Za-zΑ-Ωα-ω0-9_']*))"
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


# ==========================================================================
# 二、账本：append-only ＋ 哈希链
# ==========================================================================
LEDGER: list[dict] = []


def append_event(type_: str, payload: dict) -> dict:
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
    for ev in LEDGER:
        body = json.dumps(ev["payload"], ensure_ascii=False, sort_keys=True)
        if ev["prev"] != prev or ev["hash"] != sha16(prev + "|" + ev["type"] + "|" + body):
            return False
        prev = ev["hash"]
    return True


# ==========================================================================
# 三、公理册（版本＝内容哈希）与公式注册（语义身份派生）
# ==========================================================================
AXIOMS: dict[str, dict] = {}
REG: dict[str, dict] = {}
IDENT2FACT: dict[str, str] = {}
EDGES: list[tuple[str, str]] = []  # (consumer, producer) 正向声明
TIDES: list[dict] = []


def load_axioms() -> None:
    with open(MODEL_DIR / "axioms.toml", "rb") as f:
        doc = tomllib.load(f)
    for a in doc["axiom"]:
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


def register(rec: dict, confirmed_by="poc-human") -> dict:
    tier, canon = canonical(rec["expression"])
    ups = [REG[u]["identity"] for u in rec.get("derived_from", [])]
    if tier == "alpha_normalized":
        ident = "si:" + sha16(content_parts(rec["expression"], rec["axiom_context"], canon, ups))
    else:
        ident = "human:" + rec["fact_id"]
    if ident in IDENT2FACT:
        append_event("register_rejected", {
            "fact_id": rec["fact_id"], "reason": "NAME_COLLISION",
            "collides_with": IDENT2FACT[ident]})
        return {"decision": "NAME_COLLISION", "identity": ident, "tier": tier}
    IDENT2FACT[ident] = rec["fact_id"]
    entry = {
        "fact_id": rec["fact_id"], "label": rec.get("semantic_label", ""),
        "expr": rec["expression"], "tier": tier, "canon": canon,
        "ctx": list(rec["axiom_context"]), "derived": list(rec.get("derived_from", [])),
        "identity": ident, "needs_human": tier != "alpha_normalized",
    }
    REG[rec["fact_id"]] = entry
    append_event("formula_registered", {
        "fact_id": rec["fact_id"], "identity": ident, "tier": tier,
        "ctx": entry["ctx"], "derived": entry["derived"]})
    if entry["needs_human"]:
        append_event("identity_underivable", {
            "fact_id": rec["fact_id"], "warning": HUMAN_WARNING, "confirmed_by": confirmed_by})
    g = rec.get("gloss", "")
    if g:
        ok, why = gloss_lint(g)
        if ok:
            append_event("gloss_registered", {"fact_id": rec["fact_id"], "identity": ident, "gloss": g})
        else:
            append_event("gloss_rejected", {"fact_id": rec["fact_id"], "gloss": g, "why": why})
    return {"decision": "OK", "identity": ident, "tier": tier}


# ==========================================================================
# 四、潮汐：正向闭包、息推、消回、闭合、commit/rollback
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
    tier, canon = canonical(f["expr"])
    ups = [staging.get(u, {}).get("identity", REG[u]["identity"]) for u in f["derived"]]
    if tier == "alpha_normalized":
        return "si:" + sha16(content_parts(f["expr"], f["ctx"], canon, ups))
    return "human:" + fact_id


def staged_output(node: str, staging: dict) -> str:
    if node in staging:
        return staging[node]["identity"]
    if node in REG:
        return REG[node]["identity"]
    return AXIOMS[node]["version"]


def tide(axiom_id: str, new_statement: str, fail_inject=frozenset()) -> dict:
    """一次潮汐：改公理 → 波及闭包 → 息（拓扑序重算）→ 消（逆序回执）→ 闭合判定。"""
    old = dict(AXIOMS[axiom_id])
    tier, canon = canonical(new_statement)
    AXIOMS[axiom_id].update({"statement": new_statement, "canon": canon,
                             "version": sha16(canon or new_statement)})
    rebuild_edges()
    affected = affect([axiom_id])
    order = topo(affected)
    staging, flows, ebbs = {}, [], []
    for u in order:
        ident = recompute(u, staging)
        accept = (ident == recompute(u, staging)) and (u not in fail_inject)
        staging[u] = {"identity": ident, "accept": accept}
        for p in REG[u]["ctx"] + REG[u]["derived"]:
            flows.append({"edge": (p, u), "out": staged_output(p, staging)})
    flow_out = {tuple(fl["edge"]): fl["out"] for fl in flows}
    for u in reversed(order):
        for p in REG[u]["ctx"] + REG[u]["derived"]:
            ebbs.append({"edge": (u, p), "consumed": flow_out[(p, u)],
                         "accept": staging[u]["accept"]})
    closed = all(staging[u]["accept"] for u in order)
    if closed:
        for u in order:
            REG[u]["identity"] = staging[u]["identity"]
        for fl in flows:
            append_event("flow", {"from": fl["edge"][0], "to": fl["edge"][1], "out": fl["out"]})
        for eb in ebbs:
            append_event("ebb", {"from": eb["edge"][0], "to": eb["edge"][1],
                                 "consumed": eb["consumed"], "accept": eb["accept"]})
        append_event("tide_committed", {"root": axiom_id, "affected": sorted(order)})
        TIDES.append({"root": axiom_id, "affected": sorted(order),
                      "flows": flows, "ebbs": ebbs, "verdict": "commit"})
        return {"verdict": "commit", "affected": sorted(order), "flows": flows, "ebbs": ebbs}
    AXIOMS[axiom_id].update(old)  # 事务回滚：公理还原，事件与身份不动
    return {"verdict": "rollback", "affected": sorted(order), "flows": flows, "ebbs": ebbs}


def full_recompute_all() -> dict:
    fresh = {}
    for u in topo(set(REG)):
        f = REG[u]
        tier, canon = canonical(f["expr"])
        ups = [fresh.get(x, REG[x]["identity"]) for x in f["derived"]]
        if tier == "alpha_normalized":
            fresh[u] = "si:" + sha16(content_parts(f["expr"], f["ctx"], canon, ups))
        else:
            fresh[u] = "human:" + u
    return fresh


# ==========================================================================
# 五、审计两点：结构孤儿、隐边
# ==========================================================================
def audit():
    referenced = {a for f in REG.values() for a in f["ctx"]}
    orphans = sorted(set(AXIOMS) - referenced)
    declared = {(f["fact_id"], p) for f in REG.values() for p in f["ctx"] + f["derived"]}
    witnessed = {(ev["payload"]["from"], ev["payload"]["to"])
                 for ev in LEDGER if ev["type"] == "ebb"}
    hidden = sorted(e for e in witnessed if e not in declared)
    dead = sorted(declared - witnessed)
    return orphans, hidden, dead


# ==========================================================================
# 六、派生文字视图（模板填充、字节确定、源哈希新鲜度）
# ==========================================================================
def gloss_state(f: dict):
    evs = [e for e in LEDGER if e["type"] == "gloss_registered"
           and e["payload"]["fact_id"] == f["fact_id"]]
    if not evs:
        return None, False
    g = evs[-1]["payload"]
    return g["gloss"], g["identity"] != f["identity"]


def render_index() -> str:
    lines = ["<!-- source: ledger@" + ledger_hash() + " -->",
             "# 潮汐事务 · 模型索引（生成物，勿手改）", ""]
    for fid in sorted(REG):
        f = REG[fid]
        g, stale = gloss_state(f)
        gs = "〔缺〕" if g is None else (("〔陈旧〕" + g) if stale else g)
        lines.append(f"- {fid}｜{f['label']}｜{f['tier']}｜`{f['expr']}`｜"
                     f"人话：{gs}｜公理：{'、'.join(f['ctx'])}")
    return "\n".join(lines) + "\n"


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


# ==========================================================================
# 七、走一遍
# ==========================================================================
def main() -> int:
    load_axioms()
    with open(MODEL_DIR / "axioms.toml", "rb") as f:
        ax_doc = tomllib.load(f)
    with open(MODEL_DIR / "tide-transaction.toml", "rb") as f:
        recs = tomllib.load(f)["formula"]

    fact_ids = {r["fact_id"] for r in recs}
    check("法源件 31 条齐", len(recs) == 31, str(len(recs)))
    check("fact_id 唯一", len(fact_ids) == len(recs))
    check("公理册无手写 version", all("version" not in a for a in ax_doc["axiom"]))
    check("公理指针全可解", all(a in AXIOMS for r in recs for a in r["axiom_context"]))
    check("推导指针全可解", all(d in fact_ids for r in recs for d in r.get("derived_from", [])))

    for r in recs:
        register(r)
    check("31 条全部注册", len(REG) == 31, str(len(REG)))
    tiers = Counter(f["tier"] for f in REG.values())
    check("α 档为主（≥25）", tiers.get("alpha_normalized", 0) >= 25, str(dict(tiers)))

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

    # —— 场景：坏人话被 lint 拒 ——
    register({"fact_id": "TMP-BADG", "semantic_label": "坏人话",
              "expression": "a = a", "axiom_context": ["AX-ALPHA"], "gloss": "MOC 裁定 2026 的规矩"})
    check("坏人话被拒（禁词＋日期）", any(e["type"] == "gloss_rejected" for e in LEDGER))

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

    # —— 场景：公理变后旧人话判陈旧 ——
    g, stale = gloss_state(REG["TID-03"])
    check("旧人话判陈旧（派生量）", g is not None and stale)

    # —— 场景：审计（绕过声明的消费 → 隐边；无人引用 → 孤儿）——
    append_event("ebb", {"from": "TID-03", "to": "AX-GLOSS", "consumed": "bypass", "accept": True})
    orphans, hidden, dead = audit()
    check("孤儿点名", orphans == ["AX-ORPHAN-DEMO"], str(orphans))
    check("隐边检出", hidden == [("TID-03", "AX-GLOSS")], str(hidden))

    # —— 场景：派生视图（确定、不回流、新鲜）——
    h_view = ledger_hash()
    idx1, idx2 = render_index(), render_index()
    rep1 = render_tide_report(TIDES[-1])
    rep2 = render_tide_report(TIDES[-1])
    check("视图确定（两渲字节同）", idx1 == idx2 and rep1 == rep2)
    check("视图不回流", ledger_hash() == h_view)
    GEN_DIR.mkdir(exist_ok=True)
    (GEN_DIR / "model-index.md").write_text(idx1, encoding="utf-8")
    (GEN_DIR / "tide-report.md").write_text(rep1, encoding="utf-8")
    check("新鲜度（重渲与落盘一致）",
          (GEN_DIR / "model-index.md").read_text(encoding="utf-8") == render_index()
          and (GEN_DIR / "tide-report.md").read_text(encoding="utf-8") == render_tide_report(TIDES[-1]))
    check("账本链自洽", verify_chain())

    # —— 汇报 ——
    print(f"潮汐：AX-HASH 变更波及 {len(res['affected'])} 点 → {res['verdict']}；"
          f"回滚潮波及 {len(res2['affected'])} 点 → {res2['verdict']}")
    print(f"档位：{dict(tiers)}｜孤儿：{orphans}｜隐边：{hidden}｜死边 {len(dead)} 条（未潮及的声明边，大潮全档缓做）")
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
    sys.exit(main())

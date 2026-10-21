#!/usr/bin/env python3
"""潮汐事务 PoC —— 法源件→注册→潮汐（息/消/闭合）→派生视图，走一遍是否可行。

跑法：
    cd sihankor && python3 py/tide_poc.py
退出码：0＝全绿；1＝有红。

验证面：
  ✅ 公理入册：版本＝内容哈希（法源件无 version 字段）；公式 axiom_context＝id 指针
  ✅ 三文件合并加载：全局 fact_id 唯一；重名／悬空／成环／退人上游一律整目录拒、零注册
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
SOURCE: dict[str, str] = {}  # fact_id → 来源文件名（跨模型证据）


class LoadReject(Exception):
    """加载拒载：整目录拒、零注册。rule 用于执法条款（TID-08）。"""

    def __init__(self, reason: str, detail: str = "", rule: str | None = None):
        super().__init__(f"{reason}: {detail}")
        self.reason, self.detail, self.rule = reason, detail, rule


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


def register(rec: dict, confirmed_by="poc-human") -> dict:
    ups = [REG[u]["identity"] for u in rec.get("derived_from", [])]
    tier, canon, ident = derive_identity(
        rec["fact_id"], rec["expression"], rec["axiom_context"], ups)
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
# 四、三文件合并加载：校验先行，整目录拒、零注册
# ==========================================================================
def reset_state() -> None:
    AXIOMS.clear()
    REG.clear()
    IDENT2FACT.clear()
    EDGES.clear()
    TIDES.clear()
    LEDGER.clear()
    SOURCE.clear()


def load_records() -> list[dict]:
    """按文件名顺序合并三本模型的 formula；跳过公理册。"""
    recs: list[dict] = []
    SOURCE.clear()
    for path in sorted(MODEL_DIR.glob("*.toml")):
        if path.name == "axioms.toml":
            continue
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
        ups = [fresh.get(x, REG[x]["identity"]) for x in f["derived"]]
        _, _, fresh[u] = derive_identity(u, f["expr"], f["ctx"], ups)
    return fresh


# ==========================================================================
# 六、审计两点：结构孤儿、隐边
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
# 七、派生文字视图（模板填充、字节确定、源哈希新鲜度）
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
    """自测夹具退出全局态：跨模型潮汐只对正式法源取来源证据。"""
    for fid in [f for f in REG if f.startswith(prefix)]:
        IDENT2FACT.pop(REG[fid]["identity"], None)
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
def main() -> int:
    EXPECTED_FORMULAS = 36  # 加删公式时改这一处（只作回归快照）

    # —— canonical 段：只录正式法源，正脸先渲 ——
    reset_state()
    load_axioms()
    recs = load_records()
    by_id, tiers = load_and_register(recs)

    with open(MODEL_DIR / "axioms.toml", "rb") as f:
        ax_doc = tomllib.load(f)
    check(f"法源件 {EXPECTED_FORMULAS} 条齐", len(recs) == EXPECTED_FORMULAS, str(len(recs)))
    check("fact_id 唯一", len(by_id) == len(recs))
    check("公理册无手写 version", all("version" not in a for a in ax_doc["axiom"]))
    check("公理指针全可解", all(a in AXIOMS for r in recs for a in r["axiom_context"]))
    check("推导指针全可解", all(d in by_id for r in recs for d in r.get("derived_from", [])))
    check(f"{EXPECTED_FORMULAS} 条全部注册", len(REG) == EXPECTED_FORMULAS, str(len(REG)))
    tiers_canon = Counter(f["tier"] for f in REG.values())
    check(f"{EXPECTED_FORMULAS} 条全部 alpha_normalized",
          tiers_canon.get("alpha_normalized", 0) == EXPECTED_FORMULAS, str(dict(tiers_canon)))

    MODEL_OUT.mkdir(parents=True, exist_ok=True)
    SELFTEST_OUT.mkdir(parents=True, exist_ok=True)
    (GEN_DIR / "model-index.md").unlink(missing_ok=True)
    (GEN_DIR / "tide-report.md").unlink(missing_ok=True)

    idx = render_index()
    ids = render_identities()
    (MODEL_OUT / "model-index.md").write_text(idx, encoding="utf-8")
    (MODEL_OUT / "identities.tsv").write_text(ids, encoding="utf-8")
    check("正脸索引确定（两渲字节同）", idx == render_index())
    check("正脸身份表确定（两渲字节同）", ids == render_identities())
    check("正脸新鲜度（重渲与落盘一致）",
          (MODEL_OUT / "model-index.md").read_text(encoding="utf-8") == render_index()
          and (MODEL_OUT / "identities.tsv").read_text(encoding="utf-8") == render_identities())
    face = ((MODEL_OUT / "model-index.md").read_text(encoding="utf-8")
            + (MODEL_OUT / "identities.tsv").read_text(encoding="utf-8"))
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
    check("三本齐动", {SOURCE[f] for f in res_cross["affected"]}
          == {"layer-boundary", "tide-transaction", "nameplate-registry"},
          str(sorted({SOURCE[f] for f in res_cross["affected"]})))
    (SELFTEST_OUT / "tide-report.md").write_text(
        render_tide_report(TIDES[-1]), encoding="utf-8")
    check("自测报告新鲜度（重渲与落盘一致）",
          (SELFTEST_OUT / "tide-report.md").read_text(encoding="utf-8")
          == render_tide_report(TIDES[-1]))
    check("账本链自洽（终态，含跨模型潮汐）", verify_chain())

    # —— 汇报 ——
    tiers = Counter(f["tier"] for f in REG.values())
    print(f"潮汐：AX-HASH 变更波及 {len(res['affected'])} 点 → {res['verdict']}；"
          f"回滚潮波及 {len(res2['affected'])} 点 → {res2['verdict']}")
    print(f"跨模型：AX-CANON-SUBSET 波及 {len(res_cross['affected'])} 点 → "
          f"{res_cross['verdict']}；三本来源 "
          f"{sorted({SOURCE[f] for f in res_cross['affected']})}")
    print(f"档位：{dict(tiers)}｜孤儿：{orphans}｜隐边：{hidden}｜死边 {len(dead)} 条"
          f"（未潮及的声明边，大潮全档缓做）")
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

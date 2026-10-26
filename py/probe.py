#!/usr/bin/env python3
"""近邻探针（probe）——五层漏斗把一句话或一份草稿对着全册公式列近邻，机器只列不判。

用法：
    python3 py/probe.py "<一句话>"        # 自由文本：L4 词族＋L5 语义近邻（L1-L3 照试，解析不了如实报）
    python3 py/probe.py --draft <file>    # 草稿（单条或 [[formula]] 书）：逐条走完整 L1-L5
    python3 py/probe.py --selftest        # 自检夹具（确定性、L1/L2/L3 已知对、铭牌稳定）
退出码：0＝列出；2＝用法错或工具异常。机器只列不判：本件不是闸，不拦任何东西。
stdout 末行输出单行 JSON（tool/status/detail/forms_pending）。

五层漏斗（RUL probe-layers §一）：
  L1 字面：canon 同（α-归一规范文本逐字同）——复用 tide_poc.canonical；
  L2 换名：canon_free 同（自由变量按首现序归一后同）——复用 tide_poc.canon_free；
  L3 骨架：shape_of 同（全部标识符含谓词/函数名按类首现序换占位 P0…/F0…/C0…，
           约束变量照 α-归一 q0…；全册预计算骨架索引，命中报「同构换名」）；
  L4 同族：输入文本切出在册词条（terms.toml 全 cn+aliases）＋草稿符号与符号表交集，
           反查引用同词条（claims.terms）／同符号（式子 call 名）的公式清单；
  L5 语义近邻 v1：字符 n-gram 余弦——纯 Python 确定实现，零外部依赖、离线；
           语料＝每条公式的 claims.text（经 derived_to 关联）＋semantic_label＋gloss 拼串。

L5 换装口径（RUL probe-layers §四）：sim_fn 可插拔，铭牌＝算法规格串哈希
（sim_nameplate()）；v2 换分意器时换实现＋换规格串，铭牌换哈希，签核包与审计
对铭牌即知换了装（自动对表，不静默）。

给签核侧（py/signoff.py）的面：build_face／face_from_snapshot／probe_one／
merged_neighbors——neighbors 节与注入防线都从这套面求值（RUL probe-layers §三）。
"""
from __future__ import annotations

import json
import math
import re
import sys
import tomllib
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = Path(__file__).resolve().parent
LAW = ROOT / "core" / "law"
MODEL = ROOT / "core" / "mathematical-model"
TERMS_PATH = LAW / "terms.toml"
SIG_PATH = LAW / "signature.toml"
CLAIMS_PATH = MODEL / "_material" / "claims.toml"

sys.path.insert(0, str(PY))
import tide_poc as tp  # noqa: E402  解析器与双规范形复用（判重口径同源，不另立一本）

TOOL = "probe"
JOINER = "·"
NGRAM_SIZES = (2, 3, 4)

# L5-v1 相似度器铭牌（换装口径见头注释与 RUL probe-layers §四）：
# v2 换分意器＝换 sim_fn 实现＋改本规格串，铭牌哈希即换，签核包/审计对铭牌自动对表。
SIM_SPEC = "v1:char-ngram[2,3,4]:cosine:corpus=claims+label+gloss:join=·"
SIM_NAMEPLATE = "sim:" + tp.sha16(SIM_SPEC)


def sim_fn(a: str, b: str) -> float:
    """字符 n-gram 余弦：2/3/4-gram 计数向量，cos 排序。纯 Python、确定、离线。"""
    return cosine(ngrams(a), ngrams(b))


def ngrams(s: str, sizes=NGRAM_SIZES) -> Counter:
    out = Counter()
    for n in sizes:
        for i in range(len(s) - n + 1):
            out[s[i:i + n]] += 1
    return out


def cosine(a: Counter, b: Counter) -> float:
    if not a or not b:
        return 0.0
    dot = sum(w * b.get(g, 0) for g, w in a.items())
    if not dot:
        return 0.0
    na = math.sqrt(sum(w * w for w in a.values()))
    nb = math.sqrt(sum(w * w for w in b.values()))
    return dot / (na * nb)


# ==========================================================================
# 一、L3 骨架：全部标识符（含谓词/函数名）按类首现序换占位
# ==========================================================================
_LOGICAL = {"⟺", "→", "∧", "∨"}


def shape_of(stmt: str) -> tuple[str, str | None]:
    """骨架指纹：解析后把全部标识符按各类首现序换占位（P0…／F0…／C0…）渲染成骨架串。

    分类（纯语法、确定）：
      谓词 P——命题位出现的 call 名（逻辑联结词／量词体／式子根之下的直接子式）；
      函数 F——词项位出现的 call 名（比较式与算术的操数、谓词/函数的实参、论域）；
      常量 C——自由标识符与数字字面量（按首现序）。
    约束变量：先经 α-归一（canonical）再解析回来，已是 q0,q1… 位置编码，原样保留
    ——α-等价与约束变量换名不改变骨架。解析不了→unsupported。
    """
    tier, canon = tp.canonical(stmt)
    if tier != "alpha_normalized" or canon is None:
        return "unsupported", None
    try:
        ast = tp.Parser(tp.tokenize(canon)).parse()
    except tp.ExprError:
        return "unsupported", None
    envs: dict[str, dict[str, str]] = {"P": {}, "F": {}, "C": {}}
    return "alpha_normalized", _shape_render(ast, True, envs, frozenset())


def _shape_render(n, prop: bool, envs: dict, bound: frozenset) -> str:
    def ph(cls: str, name: str) -> str:
        m = envs[cls]
        if name not in m:
            m[name] = f"{cls}{len(m)}"
        return m[name]

    def par(node, p: bool) -> str:
        s = _shape_render(node, p, envs, bound)
        return "(" + s + ")" if node[0] in tp.NEEDS_PAREN else s

    k = n[0]
    if k == "num":
        return ph("C", "num:" + n[1])
    if k == "id":
        if n[1] in bound:
            return n[1]                       # q0,q1… 位置编码，原样保留
        return ph("C", "id:" + n[1])
    if k == "call":
        head = ph("P" if prop else "F", "call:" + n[1])
        return head + "(" + ", ".join(_shape_render(a, False, envs, bound)
                                      for a in n[2]) + ")"
    if k == "tuple":
        return "(" + ", ".join(_shape_render(a, False, envs, bound) for a in n[1]) + ")"
    if k == "type":
        return par(n[1], False) + " : " + par(n[2], False)
    if k == "bin":
        kids_prop = n[1] in _LOGICAL          # 逻辑联结词操数是命题；比较/算术操数是词项
        return par(n[2], kids_prop) + " " + n[1] + " " + par(n[3], kids_prop)
    if k == "un":
        return "¬" + par(n[2], True)
    if k == "quant":
        _, q, binds, body = n
        parts = []
        for name, dom in binds:
            d = "" if dom is None else " ∈ " + _shape_render(dom, False, envs, bound)
            parts.append(name + d)
        return q + " " + ", ".join(parts) + " . " + _shape_render(
            body, True, envs, bound | {name for name, _ in binds})
    raise tp.ExprError(k)


# ==========================================================================
# 二、面（face）：全册公式的一次性预计算索引（L1-L5 全吃它）
# ==========================================================================
def load_terms() -> tuple[dict[str, str], set[str]]:
    """词册：别名/中文名 → 正名 cn 的映射＋全体名面。缺词册＝空（如实，不编造）。"""
    alias2cn: dict[str, str] = {}
    if not TERMS_PATH.is_file():
        return alias2cn, set(alias2cn)
    doc = tomllib.loads(TERMS_PATH.read_text(encoding="utf-8"))
    for t in doc.get("term", []):
        alias2cn[t["cn"]] = t["cn"]
        for a in t.get("aliases", []):
            alias2cn[a] = t["cn"]
    return alias2cn, set(alias2cn)


def load_symbol_names() -> set[str]:
    if not SIG_PATH.is_file():
        return set()
    doc = tomllib.loads(SIG_PATH.read_text(encoding="utf-8"))
    return {r["name"] for r in doc.get("symbol", [])}


def load_claims() -> dict[str, dict]:
    """fact_id → {texts: [断言原文…], terms: [正名 cn…]}（derived_to 关联，升序确定）。"""
    out: dict[str, dict] = {}
    if not CLAIMS_PATH.is_file():
        return out
    doc = tomllib.loads(CLAIMS_PATH.read_text(encoding="utf-8"))
    for c in doc.get("claim", []):
        for fid in c.get("derived_to", []):
            slot = out.setdefault(fid, {"texts": [], "terms": []})
            slot["texts"].append(c["text"])
            slot["terms"].extend(c.get("terms", []))
    for slot in out.values():
        slot["texts"].sort()
        slot["terms"] = sorted(set(slot["terms"]))
    return out


def corpus_text(label: str, gloss: str, claim_texts: list[str]) -> str:
    """L5 语料拼串：断言原文们＋标签＋人话，· 相隔（口径住 RUL probe-layers §一，与铭牌同宣）。"""
    return JOINER.join([t for t in claim_texts if t]
                       + [x for x in (label, gloss) if x])


def face_from_snapshot(snapshot: dict, exclude=frozenset()) -> dict:
    """从一份 repo_snapshot 形快照造面（facts/claims 两键即够；签核侧 before/after 都用这口）。

    面＝{fid: {label, gloss, expr, canon, canon_free, shape, symbols, corpus, vec,
    claim_terms}}＋shape_index。解析不了的式子 canon/canon_free/shape 记 None、
    symbols 记空集（probe 不执法，只如实报）。exclude 里的 fid 不入面（签核重算时
    排掉包内条目，防公式跟自己当近邻）。
    """
    alias2cn, _term_names = load_terms()
    claims_by_fid: dict[str, list[str]] = {}
    claim_terms_by_fid: dict[str, list[str]] = {}
    for c in snapshot.get("claims", []):
        for fid in c.get("derived_to", []):
            claims_by_fid.setdefault(fid, []).append(c["text"])
            claim_terms_by_fid.setdefault(fid, []).extend(c.get("terms", []))
    face: dict[str, dict] = {}
    shape_index: dict[str, list[str]] = {}
    for fid, f in sorted(snapshot.get("facts", {}).items()):
        if fid in exclude:
            continue
        expr = f.get("expression", "")
        tier, canon = tp.canonical(expr)
        cf = None
        if tier == "alpha_normalized":
            t2, cf = tp.canon_free(expr)
            cf = cf if t2 == "alpha_normalized" else None
        stier, shape = shape_of(expr)
        symbols: set[str] = set()
        if tier == "alpha_normalized":
            try:
                ast = tp.Parser(tp.tokenize(expr)).parse()
            except tp.ExprError:
                ast = None
            if ast is not None:
                calls: list[tuple[str, int]] = []
                ids: list[str] = []
                from intake import walk as _walk  # noqa: PLC0415  同一调用面（intake 自身无副作用）
                _walk(ast, calls, ids)
                symbols = {name for name, _arity in calls}
        texts = sorted(claims_by_fid.get(fid, []))
        label, gloss = f.get("label", ""), f.get("gloss", "")
        ctext = corpus_text(label, gloss, texts)
        face[fid] = {
            "label": label, "gloss": gloss, "expr": expr,
            "canon": canon, "canon_free": cf,
            "shape": shape if stier == "alpha_normalized" else None,
            "symbols": symbols, "corpus": ctext, "vec": ngrams(ctext),
            "claim_terms": sorted(set(claim_terms_by_fid.get(fid, []))),
        }
        if face[fid]["shape"] is not None:
            shape_index.setdefault(face[fid]["shape"], []).append(fid)
    for fids in shape_index.values():
        fids.sort()
    return {"by_fid": face, "shape_index": shape_index, "alias2cn": alias2cn}


def build_face(exclude=frozenset()) -> dict:
    """从盘上模型书现造一份面（自举 tide_poc；probe 自用口，签核侧用 face_from_snapshot）。"""
    tp.reset_state()
    tp.load_axioms()
    recs = tp.load_records()
    tp.load_and_register(recs)
    facts: dict[str, dict] = {}
    for rec in recs:
        fid = rec["fact_id"]
        facts[fid] = {"expression": rec["expression"],
                      "label": rec.get("semantic_label", ""),
                      "gloss": rec.get("gloss", "")}
    return face_from_snapshot({"facts": facts, "claims": _raw_claims()}, exclude)


def _raw_claims() -> list[dict]:
    if not CLAIMS_PATH.is_file():
        return []
    return tomllib.loads(CLAIMS_PATH.read_text(encoding="utf-8")).get("claim", [])


# ==========================================================================
# 三、漏斗：L1-L5 逐层（纯求值，只列不判）
# ==========================================================================
def probe_one(expr: str | None, text: str, face: dict, topk: int = 10,
              symbol_names: set[str] | None = None) -> dict:
    """一条输入过五层。expr 可为 None（自由文本）；text＝L4/L5 的文本面。

    返回：{parse, l1, l2, l3, l4, l5, merged, sim}。l1/l2/l3＝命中 fid 列表；
    l4＝[{fid, via:[共享词/符号]}]；l5＝[(fid, sim)] 降序（同分按 fid 升序）；
    merged＝L4/L5 合并去重 topk（层低者优先标，排序＝分数降序、fid 升序）。
    """
    alias2cn = face["alias2cn"]
    by_fid = face["by_fid"]
    out: dict = {"parse": None, "l1": [], "l2": [], "l3": [], "l4": [],
                 "l5": [], "merged": [], "sim": SIM_NAMEPLATE}
    if expr:
        tier, canon = tp.canonical(expr)
        out["parse"] = tier
        if tier == "alpha_normalized":
            _t, cf = tp.canon_free(expr)
            _st, shape = shape_of(expr)
            out["l1"] = sorted(o for o, f in by_fid.items()
                               if f["canon"] is not None and f["canon"] == canon)
            out["l2"] = sorted(o for o, f in by_fid.items()
                               if o not in out["l1"] and cf is not None
                               and f["canon_free"] is not None and f["canon_free"] == cf)
            out["l3"] = sorted(o for o, f in by_fid.items()
                               if o not in out["l1"] and o not in out["l2"]
                               and shape is not None and f["shape"] == shape)
    # L4 同族：词条反查（claims.terms 经词册正名对上）＋符号反查（call 名与符号表交集）
    hit_terms = sorted({cn for name, cn in alias2cn.items() if name and name in text})
    hit_syms: set[str] = set()
    if expr and out["parse"] == "alpha_normalized" and symbol_names is not None:
        try:
            ast = tp.Parser(tp.tokenize(expr)).parse()
        except tp.ExprError:
            ast = None
        if ast is not None:
            from intake import walk as _walk  # noqa: PLC0415
            calls: list[tuple[str, int]] = []
            ids: list[str] = []
            _walk(ast, calls, ids)
            hit_syms = {name for name, _a in calls} & symbol_names
    l4: dict[str, list[str]] = {}
    for o, f in by_fid.items():
        via = sorted((set(hit_terms) & set(f["claim_terms"]))
                     | (hit_syms & f["symbols"]))
        if via:
            l4[o] = via
    out["l4"] = [{"fid": o, "via": via}
                 for o, via in sorted(l4.items(), key=lambda kv: (-len(kv[1]), kv[0]))]
    # L5 语义近邻：字符 n-gram 余弦对全语料
    vec = ngrams(text)
    out["l5"] = sorted(((o, cosine(vec, f["vec"])) for o, f in by_fid.items()),
                       key=lambda t: (-t[1], t[0]))[:topk]
    # 合并去重（L4/L5）：排序＝L5 分数降序、fid 升序；层＝同族(4) 优先于近邻(5)
    fam = {e["fid"] for e in out["l4"]}
    sims = dict(out["l5"])
    pool = fam | set(sims)
    out["merged"] = [{"fid": o, "layer": 4 if o in fam else 5, "sim": sims.get(o, 0.0)}
                     for o in sorted(pool, key=lambda x: (-(sims.get(x, 0.0)), x))][:topk]
    return out


def one_line(face: dict, fid: str) -> str:
    """近邻行的一句话断言：首条材料断言原文，无锚退人话，再退标签（不编造）。"""
    f = face["by_fid"].get(fid)
    if f is None:
        return ""
    if f["corpus"]:
        parts = f["corpus"].split(JOINER)
        return parts[0]
    return ""


# ==========================================================================
# 四、CLI：自由文本／草稿／自检
# ==========================================================================
def _print_result(head: str, res: dict, face: dict) -> None:
    print(head)
    if res["parse"] is None:
        print("  解析面：无表达式（自由文本，只走 L4/L5）")
    elif res["parse"] == "alpha_normalized":
        print("  解析面：ok（alpha_normalized）")
    else:
        print("  解析面：解析失败（unsupported——L1-L3 无从比，如实报，退人档口径）")
    for tag, key in (("L1 字面同（canon 同）", "l1"), ("L2 换名同（canon_free 同）", "l2"),
                     ("L3 骨架同构（shape 同，报「同构换名」）", "l3")):
        hits = res[key]
        print(f"  {tag}：{'、'.join(hits) if hits else '无'}")
    l4 = res["l4"]
    print(f"  L4 同族（在册词条/符号反查）：{'无' if not l4 else ''}")
    for e in l4[:8]:
        print(f"    - {e['fid']}｜共享 {'、'.join(e['via'])}")
    print(f"  L5 语义近邻 v1（{res['sim']}，字符 n-gram 余弦）：")
    for i, (fid, s) in enumerate(res["l5"][:10], 1):
        print(f"    {i:>2}. {fid:<8} {s:.4f}｜{one_line(face, fid)[:44]}")
    print("  近邻前排（L4/L5 合并去重，机器只列不判）：")
    for i, e in enumerate(res["merged"], 1):
        print(f"    {i:>2}. {e['fid']:<8} 层{e['layer']}｜{e['sim']:.4f}｜{one_line(face, e['fid'])[:40]}")


def _draft_records(doc: dict) -> list[dict]:
    if doc.get("formula"):
        return doc["formula"]
    if doc.get("fact_id") and doc.get("expression"):
        return [doc]
    return []


def run_free_text(text: str, topk: int = 10) -> dict:
    face = build_face()
    res = probe_one(text.strip(), text.strip(), face, topk, load_symbol_names())
    _print_result(f"== 自由文本｜{text.strip()[:40]}", res, face)
    return {"mode": "text", "results": [{"input": text.strip(), "result": _jsonable(res)}]}


def run_draft(path: Path, topk: int = 10) -> dict:
    doc = tomllib.load(open(path, "rb"))
    recs = _draft_records(doc)
    if not recs:
        return {"mode": "draft", "error": f"{path} 既无 [[formula]] 也非单条草稿"}
    face = build_face()
    sym_names = load_symbol_names()
    results = []
    for rec in recs:
        fid = rec.get("fact_id", "?")
        text = corpus_text(rec.get("semantic_label", ""), rec.get("gloss", ""),
                           [rec["claim"]] if rec.get("claim") else [])
        res = probe_one(rec.get("expression"), text, face, topk, sym_names)
        _print_result(f"== {fid}｜{rec.get('semantic_label', '')}｜{rec.get('expression', '')[:60]}", res, face)
        results.append({"fact_id": fid, "result": _jsonable(res)})
    return {"mode": "draft", "draft": str(path), "results": results}


def _jsonable(res: dict) -> dict:
    return {"parse": res["parse"], "l1": res["l1"], "l2": res["l2"], "l3": res["l3"],
            "l4": res["l4"], "l5": [[f, round(s, 4)] for f, s in res["l5"]],
            "merged": res["merged"], "sim": res["sim"]}


def selftest() -> int:
    face = build_face()
    by_fid = face["by_fid"]
    ok = []

    def rec(name: str, cond, detail: str = "") -> None:
        ok.append((name, bool(cond), str(detail)))

    rec("面非空（全册现数）", len(by_fid) > 0, f"{len(by_fid)} 条")
    rec("骨架索引齐（可解析条条有骨架）",
        all((f["shape"] is not None) == (f["canon"] is not None) for f in by_fid.values()))
    # L1：喂在册式子原文（α-等价变约束名也算同）
    sample = next(iter(sorted(by_fid)))
    expr0 = by_fid[sample]["expr"]
    r1 = probe_one(expr0, "自检", face, 5, load_symbol_names())
    rec("L1 命中自己（喂原文）", sample in r1["l1"], f"{sample}")
    # L2：自由变量换名（canon 不同、canon_free 同）
    free_target = next((o for o in sorted(by_fid)
                        if by_fid[o]["canon_free"] is not None
                        and by_fid[o]["canon_free"] != by_fid[o]["canon"]), None)
    if free_target is not None:
        import string
        expr_f = by_fid[free_target]["expr"]
        # 机械换名：把式子里最长的自由标识符换成自造名（只求 canon 变、结构不变）
        ids = sorted({m for m in re.findall(r"[A-Za-z_][A-Za-z0-9_'.]*", expr_f)
                      if "(" not in m}, key=len, reverse=True)
        renamed = None
        for cand in ids:
            trial = expr_f.replace(cand, "zz_selftest")
            t, c = tp.canonical(trial)
            if t == "alpha_normalized" and c != by_fid[free_target]["canon"]:
                renamed = trial
                break
        if renamed is not None:
            r2 = probe_one(renamed, "自检", face, 5, None)
            rec("L2 自由变量换名命中", free_target in r2["l2"],
                f"{free_target}（canon 变、canon_free 同）")
        else:
            rec("L2 自由变量换名命中", False, "没造出可用的换名样本")
    else:
        rec("L2 自由变量换名命中", False, "册里没有含自由变量的式子")
    # L3：谓词/函数全部换名 → 骨架同、canon/canon_free 不同
    skel_target = None
    for o in sorted(by_fid):
        f = by_fid[o]
        if f["shape"] is None or not f["symbols"]:
            continue
        trial = f["expr"]
        for i, s in enumerate(sorted(f["symbols"])):
            trial = trial.replace(s, f"pselftest{i}x")
        t, c = tp.canonical(trial)
        if t == "alpha_normalized":
            skel_target = (o, trial)
            break
    if skel_target is not None:
        o, trial = skel_target
        r3 = probe_one(trial, "自检", face, 5, None)
        rec("L3 骨架同构（谓词/函数全换名仍命中）", o in r3["l3"],
            f"{o}｜骨架 {by_fid[o]['shape'][:40]}…")
    else:
        rec("L3 骨架同构（谓词/函数全换名仍命中）", False, "没造出可用的换名样本")
    # L5：确定性与铭牌
    rec("L5 铭牌稳定", SIM_NAMEPLATE == "sim:" + tp.sha16(SIM_SPEC), SIM_NAMEPLATE)
    t1, t2 = "上下文由选中的小节装配而成", "上下文由选中的小节装配而成"
    rec("L5 自似＝1", abs(sim_fn(t1, t2) - 1.0) < 1e-12)
    rec("L5 全异＝0", sim_fn("上下文装配", "哈希碰撞抗性") == 0.0)
    r_a = probe_one("a = a", "自检甲", face, 10, None)
    r_b = probe_one("a = a", "自检甲", face, 10, None)
    rec("漏斗确定（同料两次逐字节同）", json.dumps(_jsonable(r_a)) == json.dumps(_jsonable(r_b)))
    rec("换装面在（sim_fn 可插拔＋铭牌哈希）", callable(sim_fn) and SIM_NAMEPLATE.startswith("sim:"))

    passed = sum(1 for _, o, _ in ok if o)
    for name, o, detail in ok:
        mark = "PASS" if o else "FAIL"
        line = f"  [{mark}] {name}"
        if detail and not o:
            line += f"   ← {detail}"
        print(line)
    return passed == len(ok)


def main(argv: list[str]) -> int:
    if not argv:
        print(json.dumps({"tool": TOOL, "status": "usage",
                          "detail": 'probe.py "<一句话>" │ --draft <file.toml> │ --selftest',
                          "forms_pending": []}, ensure_ascii=False))
        return 2
    if argv[0] == "--selftest":
        good = selftest()
        return emit("ok" if good else "reject", {"selftest": good}, 0 if good else 1)
    if argv[0] == "--draft":
        if len(argv) < 2:
            return emit("usage", "--draft 缺文件参数", 2)
        path = Path(argv[1])
        if not path.is_file():
            return emit("usage", f"草稿件不在场：{path}", 2)
        out = run_draft(path)
        if "error" in out:
            return emit("usage", out["error"], 2)
        return emit("ok", out, 0)
    if argv[0].startswith("--"):
        return emit("usage", f"不认识的参数 {argv[0]!r}", 2)
    text = " ".join(argv)
    out = run_free_text(text)
    return emit("ok", out, 0)


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

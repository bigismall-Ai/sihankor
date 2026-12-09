#!/usr/bin/env python3
"""近邻探针（probe）——五层漏斗＋眼睛插座把一句话或草稿对着全册公式列近邻与追加提名。

用法：
    python3 probe.py "<一句话>"        # 自由文本：L4 词族＋L5 定排者＋提名者（L1-L3 照试）
    python3 probe.py --draft <file>    # 草稿（单条或 [[formula]] 书）：逐条走完整 L1-L5
    python3 probe.py --eye <名>[,..] … # 临时换眼（只许选在册眼，选单须含恰一只定排者）
    python3 probe.py --selftest        # 自检夹具（确定性、L1/L2/L3 已知对、铭牌稳定、眼睛面）
    python3 probe.py --code scan       # 代码 AST 判重索引：扫 py/ 与 runtime 执行根，出 code-index.json（generated 键下）
    python3 probe.py --code query <符号> # 同名/同签名/同体候选（只列不判）
    python3 probe.py --code check --base <ref> # 只对相对 base 改动文件里的精确重复判红
退出码：0＝列出；2＝用法错或工具异常。机器只列不判：本件不是闸，不拦任何东西。
stdout 末行输出单行 JSON（tool/status/detail/forms_pending）。

--code 模式（代码 AST 判重索引，判据住 code-probe-policy.toml（core_law 键））：
  扫描 Python AST，每符号记 path/kind/name/signature_hash/ast_hash/body_hash/imports/起止行。
  * 精确重复（NPL-02：同 signature_hash ∧ 同 body_hash）⇒ check 面**红**（只对相对 base
    改动文件涉及的组——存量重复不红，避免噪音）；
  * 同签名不同体（NPL-04：同口不同规格）⇒ 合法共存，不判重；
  * 近似候选（MEM-03：token shingle Jaccard）⇒ 只列 suspect，**不自动合并、不阻断**（NPL-03）。
  零模型、零网络、零写被扫描文件；不新增门。

五层漏斗（RUL probe-layers §一）：
  L1 字面：canon 同（α-归一规范文本逐字同）——复用 tide_poc.canonical；
  L2 换名：canon_free 同（自由变量按首现序归一后同）——复用 tide_poc.canon_free；
  L3 骨架：shape_of 同（全部标识符含谓词/函数名按类首现序换占位 P0…/F0…/C0…，
           约束变量照 α-归一 q0…；全册预计算骨架索引，命中报「同构换名」）；
  L4 同族：输入文本切出在册词条（terms.toml 全 cn+aliases）＋草稿符号与符号表交集，
           反查引用同词条（claims.terms）／同符号（式子 call 名）的公式清单；
  L5 定排者：eye-ngram（字符 n-gram 余弦——L5 v1 原班迁入 eyes 面 ngram 件，行为不变，
           纯 Python 确定、零外部依赖、离线）；语料＝每条公式的 claims.text＋
           semantic_label＋gloss 拼串。

眼睛插座（RUL eye-socket，判据住 eye-policy.toml（core_law 键），代码只求值）：
  角色二分——定排者（ranker）恰一只在役、必须确定性（结果可逐字节重算；非确定设备
  注册为定排者＝加载即拒）；提名者（nominator）0..N 只、允许锚定非确定（录音可回放）。
  热集＝定排者前 k 名（首名须过地板线，否则定排者面空）∪ 各提名者追加提名（去重）
  ——k 与地板线住 eye-policy，与 signoff-policy [neighbors] 同数双对表。
  probe 输出记眼睛清单（eye id＋铭牌哈希＋缺席如实记）；anchored 提名带原始响应哈希
  （录音住 eye-recordings 目录（generated 键下），审计回放用）。端点不可达→提名者自动缺席，
  probe 永不因借眼而瘫。

L5 换装口径（RUL probe-layers §四）：sim_fn 可插拔，铭牌＝算法规格串哈希
（sim_nameplate()）；v2 换分意器时换实现＋换规格串，铭牌换哈希，签核包与审计
对铭牌即知换了装（自动对表，不静默）。

给签核侧（核签设备 signoff）的面：build_face／face_from_snapshot／probe_one／
merged_neighbors——neighbors 节与注入防线都从这套面求值（RUL probe-layers §三）。
"""
from __future__ import annotations

import json
import re
import sys
import tomllib
from pathlib import Path

from boot import repo_root, paths as _paths  # noqa: E402  唯一 bootstrap

ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)
LAW = PATHS.get("core_law")
MODEL = PATHS.get("core_mathematical_model")
TERMS_PATH = PATHS.join("core_law", "terms.toml")
SIG_PATH = PATHS.join("core_law", "signature.toml")
CLAIMS_PATH = PATHS.join("core_mathematical_model", "_material", "claims.toml")

sys.path.insert(0, str(PATHS.get("toolkit_devices")))
import tide_poc as tp  # noqa: E402  解析器与双规范形复用（判重口径同源，不另立一本）
import eyes  # noqa: E402  眼睛插座（RUL eye-socket）：定排者＋提名者，判据住 eye-policy
from eyes.ngram import NGRAM_SIZES, SIM_SPEC, cosine, ngrams, sim_fn  # noqa: E402  L5 v1 原班（行为不变）

TOOL = "probe"
JOINER = "·"

# L5-v1 相似度器铭牌（换装口径见头注释与 RUL probe-layers §四）：
# v2 换分意器＝换 sim_fn 实现＋改本规格串，铭牌哈希即换，签核包/审计对铭牌自动对表。
SIM_NAMEPLATE = eyes.ngram.SIM_NAMEPLATE          # 定排者铭牌（＝"sim:"+sha16(SIM_SPEC)，承自 probe 批）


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


def face_from_snapshot(snapshot: dict, exclude=frozenset(), term_data=None) -> dict:
    """从一份 repo_snapshot 形快照造面（facts/claims 两键即够；签核侧 before/after 都用这口）。

    面＝{fid: {label, gloss, expr, canon, canon_free, shape, symbols, corpus, vec,
    claim_terms}}＋shape_index。解析不了的式子 canon/canon_free/shape 记 None、
    symbols 记空集（probe 不执法，只如实报）。exclude 里的 fid 不入面（签核重算时
    排掉包内条目，防公式跟自己当近邻）。term_data 可传入本次调用已装载的
    (alias2cn, term_names)，只在本调用内复用，不跨调用缓存。
    """
    alias2cn, _term_names = term_data if term_data is not None else load_terms()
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
              symbol_names: set[str] | None = None, session=None,
              parts: dict | None = None) -> dict:
    """一条输入过五层＋眼睛面。expr 可为 None（自由文本）；text＝L4/L5 的文本面。

    session＝眼睛会话（EyesSession；缺省按 eye-policy 开默认军——定排者＋默认提名者）；
    parts＝草稿分件 {label, gloss, claim}（提名者剧本匹配与录音查询哈希吃分件）。
    返回：{parse, l1, l2, l3, l4, l5, merged, sim,
           eye_policy, eyes, nominations, hot}。l1/l2/l3＝命中 fid 列表；
    l4＝[{fid, via:[共享词/符号]}]；l5＝定排者全册排序前 topk（降序、同分 fid 升序）；
    merged＝L4/L5 合并去重 topk（机器清单）；eyes＝眼睛清单（缺席如实记）；
    nominations＝各提名者追加提名（anchored 带响应哈希）；hot＝热集（定排者前 k ∪ 提名）。
    """
    sess = session if session is not None else eyes.open_eyes()
    alias2cn = face["alias2cn"]
    by_fid = face["by_fid"]
    out: dict = {"parse": None, "l1": [], "l2": [], "l3": [], "l4": [],
                 "l5": [], "merged": [], "sim": SIM_NAMEPLATE,
                 "eye_policy": sess.version, "eyes": sess.report(),
                 "nominations": [], "hot": []}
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
    # L5 定排者（eye-ngram，L5 v1 原班迁入）：全册排序，与旧口径逐字节同（行为不变）
    ranking = sess.rank(expr, text, face, parts)
    out["l5"] = ranking[:topk]
    # 眼睛面：各提名者追加提名＋热集（定排者前 k ∪ 提名，去重）
    out["nominations"] = sess.nominate(expr, text, face, parts)
    out["hot"] = sess.hot(ranking, out["nominations"])
    out["eyes"] = sess.report()
    out["eye_policy"] = sess.version
    # 合并去重（L4/L5）：排序＝L5 分数降序、fid 升序；层＝同族(4) 优先于近邻(5)
    # （sims 只吃定排者前 topk——与旧口径逐字节同：榜外 L4 条目 sim 记 0.0，行为不变）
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
    print(f"  L5 定排者榜（{res['sim']}，{res['l5'][0][0] if res['l5'] else '∅'} 居首）：")
    for i, (fid, s) in enumerate(res["l5"][:10], 1):
        print(f"    {i:>2}. {fid:<8} {s:.4f}｜{one_line(face, fid)[:44]}")
    print("  近邻前排（L4/L5 合并去重，机器只列不判）：")
    for i, e in enumerate(res["merged"], 1):
        print(f"    {i:>2}. {e['fid']:<8} 层{e['layer']}｜{e['sim']:.4f}｜{one_line(face, e['fid'])[:40]}")
    eyes_row = "、".join(
        f"{e['id']}［{e['role']}·{'确定' if e['determinism'] == 'deterministic' else '锚定'}"
        f"·{e['cost']}·{e['status']}{('：' + e['reason']) if e.get('reason') else ''}］"
        for e in res["eyes"])
    print(f"  眼睛清单（政策 {res['eye_policy'][:11]}…，铭牌哈希入签核包）：{eyes_row}")
    print("  热集（必处置面＝定排者前 k ∪ 追加提名，缺席眼不占席）：")
    for i, h in enumerate(res["hot"], 1):
        why = f"｜{h['why'][:40]}" if h.get("why") else ""
        print(f"    {i:>2}. {h['fid']:<8} {h['sim']:.4f}｜via {'、'.join(h['via'])}{why}")


def _draft_records(doc: dict) -> list[dict]:
    if doc.get("formula"):
        return doc["formula"]
    if doc.get("fact_id") and doc.get("expression"):
        return [doc]
    return []


def run_free_text(text: str, topk: int = 10, session=None) -> dict:
    sess = session if session is not None else eyes.open_eyes()
    face = build_face()
    res = probe_one(text.strip(), text.strip(), face, topk, load_symbol_names(), session=sess)
    _print_result(f"== 自由文本｜{text.strip()[:40]}", res, face)
    return {"mode": "text", "results": [{"input": text.strip(), "result": _jsonable(res)}]}


def run_draft(path: Path, topk: int = 10, session=None) -> dict:
    sess = session if session is not None else eyes.open_eyes()
    doc = tomllib.load(open(path, "rb"))
    recs = _draft_records(doc)
    if not recs:
        return {"mode": "draft", "error": f"{path} 既无 [[formula]] 也非单条草稿"}
    face = build_face()
    sym_names = load_symbol_names()
    results = []
    for rec in recs:
        fid = rec.get("fact_id", "?")
        parts = {"label": rec.get("semantic_label", ""), "gloss": rec.get("gloss", ""),
                 "claim": rec.get("claim", "")}
        text = corpus_text(parts["label"], parts["gloss"],
                           [parts["claim"]] if parts["claim"] else [])
        res = probe_one(rec.get("expression"), text, face, topk, sym_names,
                        session=sess, parts=parts)
        _print_result(f"== {fid}｜{rec.get('semantic_label', '')}｜{rec.get('expression', '')[:60]}", res, face)
        results.append({"fact_id": fid, "result": _jsonable(res)})
    return {"mode": "draft", "draft": str(path), "results": results}


def _jsonable(res: dict) -> dict:
    return {"parse": res["parse"], "l1": res["l1"], "l2": res["l2"], "l3": res["l3"],
            "l4": res["l4"], "l5": [[f, round(s, 4)] for f, s in res["l5"]],
            "merged": res["merged"], "sim": res["sim"],
            "eye_policy": res["eye_policy"], "eyes": res["eyes"],
            "nominations": res["nominations"],
            "hot": [{**h, "sim": round(h["sim"], 4)} for h in res["hot"]]}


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
            trial = re.sub(rf"\b{re.escape(cand)}\b", "zz_selftest", expr_f)
            t, c = tp.canonical(trial)
            if t != "alpha_normalized" or c == by_fid[free_target]["canon"]:
                continue
            # 换名样本必须是「自由变量换名」而非函数名换名：canon_free 须与靶同
            # （陈病修复：旧版只查 canon 变，函数名换名也入围——canon_free 跟着变，
            # L2 必不命中；AGT 批起潜伏，本批探装眼跑自测时现形）。
            _, cf = tp.canon_free(trial)
            if cf == by_fid[free_target]["canon_free"]:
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

    # —— 眼睛插座（RUL eye-socket）：政策、定排者行为不变、热集口径、缺席如实、负例 ——
    try:
        epol = eyes.load_policy()
        esess = eyes.open_eyes()
        rec("眼睛政策在场且自洽（定排者恰一只且确定、提名者在册、热集 k 与地板线住政策）",
            epol["policy"]["ranker"] == "eye-ngram"
            and esess.ranker.determinism == "deterministic"
            and epol["_version"].startswith("ep:")
            and esess.hot_k == epol["policy"]["hot_k"], epol["_version"])
    except eyes.EyeError as e:
        esess = None
        rec("眼睛政策在场且自洽（定排者恰一只且确定、提名者在册、热集 k 与地板线住政策）",
            False, str(e))
    if esess is not None:
        # 行为不变对照：定排者榜与旧口径直算（probe 批 L5 式内联重算）逐字节同
        text_probe = "上下文只记引用·上下文箱里的大块内容换成可解指针与短预览，全文原文放物件库。·上下文箱里的大块内容只记引用。"
        expr_probe = "record(ctx(a, t)) → cited(ctx(a, t))"
        r_eye = probe_one(expr_probe, text_probe, face, 10, None,
                          session=esess, parts={"label": "上下文只记引用",
                                                "gloss": "上下文箱里的大块内容换成可解指针与短预览，全文原文放物件库。",
                                                "claim": "上下文箱里的大块内容只记引用。"})
        vec_old = ngrams(text_probe)
        l5_old = sorted(((o, cosine(vec_old, f["vec"])) for o, f in by_fid.items()),
                        key=lambda t: (-t[1], t[0]))[:10]
        rec("定排者行为不变（eye-ngram 榜与旧口径直算逐字节同，L5 v1 原班迁入）",
            json.dumps([[f, round(s, 12)] for f, s in r_eye["l5"]])
            == json.dumps([[f, round(s, 12)] for f, s in l5_old]),
            f"首名 {r_eye['l5'][0][0] if r_eye['l5'] else '∅'}")
        hot_fids = [h["fid"] for h in r_eye["hot"]]
        ranker_topk = [f for f, _s in r_eye["l5"][:esess.hot_k]]
        noms_fids = [n["fid"] for n in r_eye["nominations"]]
        rec("热集＝定排者前 k ∪ 追加提名（去重；k 住 eye-policy）",
            hot_fids[:esess.hot_k] == ranker_topk
            and set(noms_fids) <= set(hot_fids)
            and len(hot_fids) == len(set(hot_fids)),
            f"hot={hot_fids}")
        rec("追加提名承重（AGT-13 考题：EVI-03 不在定排者前 k、由提名者逼进热集）",
            "EVI-03" not in ranker_topk and "EVI-03" in hot_fids
            and "EVI-03" in noms_fids,
            f"ranker_topk={ranker_topk}｜noms={noms_fids}")
        statuses = {e["id"]: e for e in r_eye["eyes"]}
        roster = {epol["policy"]["ranker"], *epol["policy"]["nominators"]}
        rec("眼睛清单记缺席（名册对政策；缺席理由闭集住 eyes.ABSENT_REASONS）",
            set(statuses) == roster
            and all(e["status"] in ("present", "absent", "rejected") for e in statuses.values())
            and all(not e.get("reason") or e["reason"].split("：")[0] in
                    eyes.ABSENT_REASONS + eyes.REJECTED_REASONS
                    or e["reason"].startswith("提名越册")
                    for e in statuses.values()),
            eyes.canon({k: v["status"] for k, v in statuses.items()}))
        rec("铭牌哈希入眼睛清单（np: 前缀，probe 输出与签核包同源）",
            all(e["plate"].startswith("np:") and len(e["plate"]) == 19
                for e in r_eye["eyes"]))
    # 负例一：非确定设备注册为定排者 → 加载即拒
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        bad_pol = Path(td) / "eye-policy.toml"
        bad_pol.write_text(PATHS.join("core_law", "eye-policy.toml").read_text(encoding="utf-8")
                           .replace('ranker = "eye-ngram"', 'ranker = "eye-llm-judge"'),
                           encoding="utf-8")
        try:
            eyes.open_eyes(policy_path=bad_pol)
            n1 = False
        except eyes.EyeError:
            n1 = True
        rec("负例·非确定设备注册为定排者即加载拒（anchored 不得当 ranker）", n1)
    # 负例二：提名指向不在册 fid → 该眼全数弃用（拒），其余眼照跑
    clean, bad = eyes.vet_nominations(
        [{"fid": "GRA-02", "why": "在册"}, {"fid": "ZZZ-99", "why": "越册"}], {"GRA-02"})
    rec("负例·提名指向不在册 fid 即拒（越册提名全数弃用）",
        bad == ["ZZZ-99"] and [n["fid"] for n in clean] == ["GRA-02"])
    # 负例三：换眼只许选在册眼／选单须含恰一只定排者
    try:
        eyes.open_eyes(select=["no-such-eye"])
        n3a = False
    except eyes.EyeError:
        n3a = True
    try:
        eyes.open_eyes(select=["eye-scripted-judge", "eye-llm-judge"])
        n3b = False
    except eyes.EyeError:
        n3b = True
    try:
        eyes.open_eyes(select=["eye-ngram"])
        n3c = True
    except eyes.EyeError:
        n3c = False
    rec("负例·换眼只许在册眼且须含恰一只定排者（未知名拒／纯提名者拒／单定排者开）",
        n3a and n3b and n3c)

    passed = sum(1 for _, o, _ in ok if o)
    for name, o, detail in ok:
        mark = "PASS" if o else "FAIL"
        line = f"  [{mark}] {name}"
        if detail and not o:
            line += f"   ← {detail}"
        print(line)
    return passed == len(ok)


def _run_code_mode(argv: list[str]) -> int:
    """--code 模式：scan｜query｜check（判据住 code-probe-policy.toml（core_law 键），代码只求值）。

    scan  造索引并落 code-index.json（generated 键下；生成物面，随渲重产）。
    query <符号> 同名/同签名/同体候选（只列不判）。
    check --base <ref> 只对「相对 base 涉及改动文件」的精确重复组判红（NPL-02）；
          存量重复不红；近似候选只报不红（MEM-03/NPL-03）。
    """
    import code_index as ci  # noqa: PLC0415  同 probe 设备的执行根，不新增门
    args = list(argv)
    args.remove("--code")
    flags: dict[str, str] = {}
    positionals: list[str] = []
    while args:
        a = args.pop(0)
        if a in ("--base", "--root", "--out"):
            if not args:
                return emit("usage", f"{a} 缺参数", 2)
            flags[a[2:]] = args.pop(0)
        elif a.startswith("--"):
            return emit("usage", f"不认识的参数 {a!r}", 2)
        else:
            positionals.append(a)
    if not positionals:
        return emit("usage", "--code 缺模式（scan｜query｜check）", 2)
    mode = positionals[0]
    root = Path(flags["root"]).resolve() if flags.get("root") else ROOT
    try:
        pol = ci.load_policy()
    except ci.CodeProbeError as e:
        return emit("usage", str(e), 2)
    try:
        index = ci.build_index(pol, root)
    except Exception as e:  # noqa: BLE001  工具面异常＝用法错面（不静默降级）
        return emit("reject", f"索引面不可造：{e}", 2)

    if mode == "scan":
        out_path = Path(flags["out"]) if flags.get("out") else None
        p = ci.write_index(index, out_path, pol)
        print(f"  代码索引：{len(index['symbols'])} 符号／{len(index['files'])} 文件"
              f"（政策 {pol['_version']}）")
        print(f"  精确重复组：{len(index['exact_groups'])}"
              f"（NPL-02：同 signature_hash ∧ 同 body_hash）")
        print(f"  近似候选：{len(index['suspect_pairs'])}"
              f"（MEM-03：Jaccard ≥ {pol.get('theta_suspect')}，只审阅不判红）")
        for g in index["exact_groups"][:10]:
            mem = "、".join(f"{m['path']}:{m['qualname']}@{m['start_line']}"
                            for m in g["members"])
            print(f"    - {g['name']}（{g['kind']}）：{mem}")
        print(f"  索引件：{p}")
        return emit("ok", {"mode": "scan", "index_path": str(p),
                           "symbol_count": len(index["symbols"]),
                           "file_count": len(index["files"]),
                           "exact_groups": len(index["exact_groups"]),
                           "suspect_pairs": len(index["suspect_pairs"]),
                           "digest": index["digest"]}, 0)

    if mode == "query":
        if len(positionals) < 2:
            return emit("usage", "--code query 缺符号名", 2)
        res = ci.query(index, positionals[1])
        print(f"  查询：{res['symbol']}（候选 {res['hit_count']}，机器只列不判）")
        for h in res["hits"][:20]:
            extra = f"｜Jaccard {h['jaccard']}" if "jaccard" in h else ""
            print(f"    - {'、'.join(h['relation'])}｜{h['symbol']['path']}"
                  f":{h['symbol']['qualname']}@{h['symbol']['start_line']}{extra}")
        return emit("ok", {"mode": "query", **res}, 0)

    if mode == "check":
        base = flags.get("base")
        if not base:
            return emit("usage", "--code check 缺 --base <ref>", 2)
        changed = ci.changed_files(base, root)
        base_idx = ci.base_index(base, pol, root)
        verdict = ci.check(index, changed, base_idx)
        print(f"  改动面（相对 {base}）：{len(changed)} 文件"
              f"｜基线对表：{'在' if verdict['base_compared'] else '缺席（退回保守口径）'}")
        print(f"  精确重复组：全册 {verdict['exact_group_count']}／"
              f"改动面新增 {verdict['red_count']} 红／存量 {verdict['stored_count']} 只报不红")
        print(f"  近似候选（只审阅，不判红）：{verdict['suspect_count']}")
        for g in verdict["red"]:
            mem = "、".join(f"{m['path']}:{m['qualname']}@{m['start_line']}"
                            for m in g["members"])
            new = "、".join(f"{m['path']}:{m['qualname']}@{m['start_line']}"
                            for m in g.get("new_members", []))
            print(f"    ✗ 精确重复：{g['name']}（{g['kind']}）：{mem}"
                  + (f"｜新增成员：{new}" if new else ""))
        if verdict["verdict"] == "red":
            print("  判定：红（改动面内新增精确重复——NPL-02 同口同规格）")
        else:
            print("  判定：绿（改动面内无新增精确重复）")
        return emit("reject" if verdict["verdict"] == "red" else "ok",
                    {"mode": "check", **verdict}, 1 if verdict["verdict"] == "red" else 0)

    return emit("usage", f"不认识的 --code 模式 {mode!r}（scan｜query｜check）", 2)


def main(argv: list[str]) -> int:
    rest = list(argv)
    if "--code" in rest:
        return _run_code_mode(rest)
    session = None
    if "--eye" in rest:
        i = rest.index("--eye")
        if i + 1 >= len(rest):
            return emit("usage", "--eye 缺眼名参数（<名>[,..]，只许选在册眼，须含恰一只定排者）", 2)
        names = [x.strip() for x in rest[i + 1].split(",") if x.strip()]
        del rest[i:i + 2]
        try:
            session = eyes.open_eyes(select=names)
        except eyes.EyeError as e:
            return emit("usage", f"换眼失败：{e}", 2)
        print(f"  换眼：{'、'.join(names)}（定排者 {session.ranker.id}）")
    if not rest:
        print(json.dumps({"tool": TOOL, "status": "usage",
                          "detail": 'probe.py "<一句话>" │ --draft <file.toml> │ '
                                    '--eye <名>[,..] │ --selftest │ '
                                    '--code scan｜query｜check',
                          "forms_pending": []}, ensure_ascii=False))
        return 2
    if rest[0] == "--selftest":
        good = selftest()
        return emit("ok" if good else "reject", {"selftest": good}, 0 if good else 1)
    if rest[0] == "--draft":
        if len(rest) < 2:
            return emit("usage", "--draft 缺文件参数", 2)
        path = Path(rest[1])
        if not path.is_file():
            return emit("usage", f"草稿件不在场：{path}", 2)
        try:
            out = run_draft(path, session=session)
        except eyes.EyeError as e:
            return emit("reject", f"眼睛面不可开：{e}", 2)
        if "error" in out:
            return emit("usage", out["error"], 2)
        return emit("ok", out, 0)
    if rest[0].startswith("--"):
        return emit("usage", f"不认识的参数 {rest[0]!r}", 2)
    text = " ".join(rest)
    try:
        out = run_free_text(text, session=session)
    except eyes.EyeError as e:
        return emit("reject", f"眼睛面不可开：{e}", 2)
    return emit("ok", out, 0)


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

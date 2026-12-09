#!/usr/bin/env python3
"""公理性质测试（axiom property tests）——独立脚本，不改 tide_poc 一字。

跑法：
    cd sihankor && PYTHONPATH=py python3 py/prop_tests.py
退出码：0＝全过；1＝有红。
stdout 末行输出单行 JSON（tool/status/total/passed/failed/skipped/observed）。

测试面（性质测试＝测公理的律，不是证公理）：
  ✅ AX-ALPHA（α-归一不变性）：四本模型书全部 [[formula]] expression 逐条做
     约束变量换名（tokenizer 逐 token 替换＋绑定作用域跟踪＋避撞），断言
     canonical(原文) == canonical(换名文)。跑在真语料上，输出测试 N 条与失败清单。
  ✅ AX-REP 三律之两律（微型样本实现，居脚本内不进法源）：
     convert 族验可逆——存在左逆（撤销键，ONT-06 口径：∃ j . after(j, i) = id）；
     project/normalize 族验幂等（after(i, i) = i，ONT-07 口径）；
     两个 convert 的组合仍可逆（左逆＝两撤销键复合，after(g⁻¹, f⁻¹)）。
  📒 convert 拼 project 只记录不断言：闭包半句是立法（AX-REP；layer-split 裁定
     明言「可逆的换形拼不可逆的投影」有反例，拼装封闭是立法选择不是推导结论）。
     测试只测律，不测立法。
  ✅ AX-GLOSS（人话不进指纹）：在理想哈希模型（单射）内，pair 取**指纹投影**
     （人话随行、不入被哈希的那一层）时 hash(pair(Phi,G)) = hash(Phi) 对任意 h
     成立；真语料 255 对全测。实现面以 tide_poc 的唯一身份入口 derive_identity
     复核「同式异话撞同一身份」，并设负对照（异式必得不同身份，证明哈希确实看式子）。
     ⚠ 口径：若把 pair 读作二元组（人话进哈希层），理想哈希的单射性使该式**不成立**；
     本测钉住的是本仓立法（「人话不进指纹」）的投影读法，不替 statement 改字。
  ✅ AX-LEX（封闭词表）：W＝本仓 core/law/terms.toml。真语料 262 条材料断言的
     声明词面（terms 字段）逐词对册；机械切词器（transcriber.cut_terms）造正样本
     （纯词册词句，残留为空）与负样本（含词册外新词，必被检出）。
     ⚠ 口径：terms(x) 按本仓机械定义是词面函数（声明词／切词命中），不是「整段
     文本的每一个字词」；后一读法在真语料上 0/262 成立（虚词不在册），作为观察
     如实记录，不改 statement。

口径声明（如实，不是法）：
  1. 测的是实现不是理想：被测对象是 py/tide_poc.py 的 tokenizer/parser/α-归一
     渲染这一具体 Python 实现；理想 α-律的形式化候 Lean 化（裁定 axiom-upgrade）。
  2. 只换约束变量（α-律的本体）：canonical 对约束变量按绑定序归一为 q0,q1,…、
     对自由变量保名。换约束变量不改规范形＝α-不变性；换自由变量得不同规范形
     属词法身份，不属 α-律，故不入本测。无约束变量可换的公式记 skipped。
  3. 换名避撞：新名不得与式内任何既存 ident 撞（含函数名），杜绝捕获；
     新名取 b'（撇号是合法 ident 字符），例示映射 u→w、v→x 可用则优先。
  4. AX-GLOSS 测的是立法选择在实现上的可测律：hash 只吃 content_parts
     （规范式｜公理上下文版本｜上游身份），人话不在其内；理想哈希读法下的
     「单射会区分二元组」恰是反证：statement 只有在 pair 取投影时成立。
  5. AX-LEX 测的是声明词面（claims.toml 的 terms 字段）与机械切词器的越册检出；
     文本逐字读法（残留为空）只记录不断言——它是 statement 之外的更强读法。
"""
from __future__ import annotations

import json
import sys
import tomllib
import unicodedata
from pathlib import Path

from boot import repo_root, paths as _paths  # noqa: E402  唯一 bootstrap

ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)
sys.path.insert(0, str(PATHS.get("toolkit_devices")))
import tide_poc  # noqa: E402  复用其 canonical/tokenize/Parser，不改它
import transcriber  # noqa: E402  复用其机械切词器 cut_terms（同一把尺子量词册）

MODEL_DIR = tide_poc.MODEL_DIR
TOKENIZE = tide_poc.tokenize
CANONICAL = tide_poc.canonical
PARSER = tide_poc.Parser
EXPR_ERROR = tide_poc.ExprError

RESULTS: list[tuple[str, bool, str]] = []
SKIPPED: list[tuple[str, str]] = []
OBSERVATIONS: list[str] = []


def check(name: str, ok, detail: str = "") -> None:
    RESULTS.append((name, bool(ok), str(detail)))


# ==========================================================================
# 一、AX-ALPHA：约束变量换名（α-换名）不改规范形
# ==========================================================================
PREFERRED = {"u": "w", "v": "x"}  # 例示换名对；目标名撞车即让位给撇号法


def all_ident_names(toks) -> set:
    return {t for k, t in toks if k == "ident"}


def bound_names(ast) -> set:
    """收集 ∀/∃ 绑定的变量名（AST 里 quant 节点的绑定名）。"""
    names: set = set()

    def walk(n):
        if not isinstance(n, tuple):
            return
        if n[0] == "quant":
            for name, _dom in n[2]:
                names.add(name)
        for child in n[1:]:
            if isinstance(child, tuple):
                walk(child)
            elif isinstance(child, list):
                for c in child:
                    if isinstance(c, tuple):
                        walk(c)

    walk(ast)
    return names


def alpha_rename(toks, mapping):
    """逐 token 换约束变量名：绑定名与其约束出现才换，自由出现不动。

    作用域口径照 tide_poc.render 的绑定语义：绑定项的作用域＝其所处括号组
    到组尾（量化体按解析器取最大体）；绑定头里的域注解按外层作用域换名
    （render 对 dom 用外层 env；语料零域注解，此处仍照此口径实现）。
    逐 token 替换，不做任何子串替换，避免误伤长名（如 u 撞进 count）。
    """
    out = []
    frames = []  # [(引入时的括号深度, {旧名: 新名})]；栈顶最近绑定优先
    depth = 0

    def outer(name):
        for d, m in reversed(frames):
            if name in m:
                return m[name]
        return name

    i, n = 0, len(toks)
    while i < n:
        kind, text = toks[i]
        if kind == "op" and text in ("∀", "∃"):
            out.append((kind, text))
            i += 1
            frame, in_dom = {}, False
            while i < n:  # 绑定头：名字 [, 名字]*（各可带 ∈ 域注解）到 . 收口
                k2, t2 = toks[i]
                if k2 == "ident" and not in_dom:
                    frame[t2] = mapping.get(t2, t2)
                    out.append((k2, frame[t2]))
                elif k2 == "op" and t2 == "∈":
                    in_dom = True
                    out.append((k2, t2))
                elif k2 == "op" and t2 == ",":
                    in_dom = False
                    out.append((k2, t2))
                elif k2 == "op" and t2 == ".":
                    frames.append((depth, frame))
                    out.append((k2, t2))
                    i += 1
                    break
                elif k2 == "op" and t2 == "(":
                    depth += 1
                    out.append((k2, t2))
                elif k2 == "op" and t2 == ")":
                    depth -= 1
                    frames = [f for f in frames if f[0] <= depth]
                    out.append((k2, t2))
                elif k2 == "ident" and in_dom:
                    out.append((k2, outer(t2)))
                else:
                    out.append((k2, t2))
                i += 1
            continue
        if kind == "op" and text == "(":
            depth += 1
            out.append((kind, text))
        elif kind == "op" and text == ")":
            depth -= 1
            frames = [f for f in frames if f[0] <= depth]
            out.append((kind, text))
        elif kind == "ident":
            out.append((kind, outer(text)))
        else:
            out.append((kind, text))
        i += 1
    return out


def load_formulas():
    """四本模型书（MODEL_DIR 平级 *.toml）的全部 [[formula]] expression。"""
    out = []
    for path in sorted(MODEL_DIR.glob("*.toml")):
        with open(path, "rb") as f:
            doc = tomllib.load(f)
        for rec in doc.get("formula", []):
            out.append((path.stem, rec["fact_id"], rec["expression"]))
    return out


def run_ax_alpha() -> int:
    corpus = 0
    for book, fid, expr in load_formulas():
        corpus += 1
        name = f"AX-ALPHA·{fid}（{book}）"
        if CANONICAL(expr)[0] != "alpha_normalized":
            SKIPPED.append((name, "解析不了（退人档），α-换名不适用"))
            continue
        toks = list(TOKENIZE(expr))
        try:
            ast = PARSER(list(toks)).parse()
        except EXPR_ERROR:
            SKIPPED.append((name, "AST 解析失败"))
            continue
        bounds = bound_names(ast)
        if not bounds:
            SKIPPED.append((name, "无约束变量（α-换名无可换之名）"))
            continue
        taken = all_ident_names(toks)
        mapping = {}
        for b in sorted(bounds):
            cand = PREFERRED.get(b)
            if cand is None or cand in taken:
                cand = b + "'"
                while cand in taken:
                    cand += "'"
            taken.add(cand)
            mapping[b] = cand
        renamed = " ".join(t for _, t in alpha_rename(toks, mapping))
        canon_ok = CANONICAL(expr) == CANONICAL(renamed)
        vacuous = renamed == expr  # 换了名却一字未变＝空转，不许充数
        check(name, canon_ok and not vacuous,
              f"canon_equal={canon_ok} vacuous={vacuous} 换名后={renamed!r}")
    return corpus


# ==========================================================================
# 二、AX-REP 两律：可逆（左逆）与幂等——脚本内微型样本实现
# ==========================================================================
def after(f, g):
    """先 g 后 f（与法源符号约定 after(f, g) 同构：layer-boundary 头注）。"""
    return lambda x: f(g(x))


ROT13 = str.maketrans(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ",
    "nopqrstuvwxyzabcdefghijklmNOPQRSTUVWXYZABCDEFGHIJKLM")


def rot13(s: str) -> str:
    return s.translate(ROT13)


CONVERTS = [
    ("convert·hex 编码（bytes→hex 文）", bytes.hex, bytes.fromhex,
     [b"", b"si", b"\x00\xff\x10", b"tide" * 5]),
    ("convert·suc（自然数后继）",
     lambda n: n + 1, lambda m: m - 1, [0, 1, 7, 41]),
    ("convert·大端整数码（自然数→8 字节大端）",
     lambda n: n.to_bytes(8, "big"), lambda b: int.from_bytes(b, "big"),
     [0, 1, 255, 2 ** 63]),
]

PROJECTS = [
    ("project·取小写", str.lower, ["AbC", "TIDE-42", "Être", ""]),
    ("normalize·Unicode NFC 归一",
     lambda s: unicodedata.normalize("NFC", s),
     ["e\u0301clair", "a\u0308b", "x", ""]),
    ("normalize·空白折叠",
     lambda s: " ".join(s.split()), ["  a  b  ", " \t c \n ", "one", ""]),
]

CONVERT_COMPOSITIONS = [
    ("组合·utf8 编码 拼 hex 编码（str→bytes→hex，convert∘convert）",
     after(bytes.hex, lambda s: s.encode("utf-8")),
     after(lambda s: s.decode("utf-8"), bytes.fromhex),
     ["潮汐", "abc", "", "⟺∀"]),
    ("组合·加倍 拼 后继（n→2n→2n+1，convert∘convert）",
     after(lambda n: n + 1, lambda n: 2 * n),
     lambda m: (m - 1) // 2,
     [0, 1, 5, 100]),
]

# convert 拼 project：闭包立法项——只记录，不断言（见文件头口径声明）。
MIXED_OBSERVATIONS = [
    ("记录·空白修剪（project）拼 加框（convert）",
     after(lambda s: "[" + s + "]", str.strip),
     ["a", " a ", "  a", ""]),
    ("记录·取小写（project）拼 rot13（convert）",
     after(rot13, str.lower),
     ["AbC", "Tide", "ABC", ""]),
]


def sample_injective(f, inputs) -> bool:
    """抽样探单射（可逆的必要条件）：出现撞值即无左逆。记录用，非证明。"""
    seen = {}
    for x in inputs:
        y = f(x)
        if y in seen:
            return False
        seen[y] = x
    return True


def run_ax_rep() -> None:
    for name, f, inv, inputs in CONVERTS:
        for x in inputs:  # 左逆还原（撤销键，ONT-06 口径：单向够用）
            y, back = f(x), inv(f(x))
            check(f"{name}·左逆还原 {x!r}", back == x, f"去得 {y!r} 回得 {back!r}")
    for name, f, inputs in PROJECTS:
        for x in inputs:  # 幂等（ONT-07 口径：投一次＝投两次）
            once, twice = f(x), f(f(x))
            check(f"{name}·幂等 {x!r}", once == twice,
                  f"一次 {once!r} 两次 {twice!r}")
    for name, comp, inv, inputs in CONVERT_COMPOSITIONS:
        for x in inputs:  # 两个 convert 组合：左逆＝两撤销键复合，仍可逆
            back = inv(comp(x))
            check(f"{name}·左逆还原 {x!r}", back == x, f"还原得 {back!r}")
    for name, f, inputs in MIXED_OBSERVATIONS:
        idem = all(f(f(x)) == f(x) for x in inputs)
        invertible = sample_injective(f, inputs)
        OBSERVATIONS.append(
            f"{name}：幂等={idem} 可逆={invertible}（输入 {inputs!r}）")


# ==========================================================================
# 三、AX-GLOSS：人话不进指纹（hash(pair(Phi, G)) = hash(Phi)）
# ==========================================================================
def load_gloss_pairs():
    """真语料里的（式子, 人话）对：四本模型书全部带 gloss 的 formula。"""
    return [(r["fact_id"], r["expression"], r["gloss"])
            for r in tide_poc.load_records() if r.get("gloss")]


def pair_projected(phi, g):
    """pair 的指纹投影读法：人话随行，但不落在被哈希的那一层（本仓立法）。"""
    return phi


def pair_tuple(phi, g):
    """pair 的二元组读法：人话进哈希层——负对照，理想哈希下单射即可区分。"""
    return (phi, g)


def ideal_hash(value):
    """理想哈希模型：单射（无碰撞）——规范编码不同即身份不同。"""
    return "ideal:" + json.dumps(value, ensure_ascii=False, sort_keys=True)


def run_ax_gloss() -> int:
    pairs = load_gloss_pairs()
    n = len(pairs)

    ok_ideal = all(ideal_hash(pair_projected(phi, g)) == ideal_hash(phi)
                   for _fid, phi, g in pairs)
    check(f"AX-GLOSS·理想哈希对消（{n} 对真语料）", ok_ideal,
          "存在 ideal_hash(pair(Phi,G)) ≠ ideal_hash(Phi) 的对——投影读法失守")

    ok_sha = all(tide_poc.sha16(pair_projected(phi, g)) == tide_poc.sha16(phi)
                 for _fid, phi, g in pairs)
    check(f"AX-GLOSS·具体哈希 sha16 对消（{n} 对真语料）", ok_sha,
          "存在 sha16 不等的人话对")

    ok_neg = all(ideal_hash(pair_tuple(phi, g)) != ideal_hash(phi)
                 for _fid, phi, g in pairs)
    check(f"AX-GLOSS·负对照：二元组读法在理想哈希下可区分（{n} 对）", ok_neg,
          "存在二元组读法仍相等——负对照失效，测试是空转")

    # 实现面：本仓唯一身份派生入口（derive_identity）只吃 content_parts。
    tide_poc.reset_state()
    tide_poc.load_axioms()
    recs = tide_poc.load_records()
    by_id, _tiers = tide_poc.load_and_register(recs)

    reg = tide_poc.REG
    recomputed = [fid for fid, r in reg.items()
                  if tide_poc.derive_identity(
                      fid, r["expr"], r["ctx"],
                      [reg[u]["identity"] for u in r["derived"]])[2] != r["identity"]]
    check(f"AX-GLOSS·实现面：身份派生只走 content_parts（{len(reg)} 条重算一致）",
          not recomputed, f"重算不符：{recomputed[:5]}")

    same, bad = 0, []
    for fid in sorted(reg):
        src = by_id[fid]
        clone = {**src, "fact_id": f"{fid}·话改",
                 "gloss": (src.get("gloss") or "") + "（改）"}
        res = tide_poc.register(clone)
        if res["decision"] == "NAME_COLLISION" and res["identity"] == reg[fid]["identity"]:
            same += 1
        else:
            bad.append((fid, res["decision"]))
    check(f"AX-GLOSS·实现面：同式异话撞同一身份（{same}/{n} 条 NAME_COLLISION）",
          same == n and not bad, f"异话改了身份或未撞：{bad[:5]}")

    # 负对照：异式必得不同身份（哈希确实看式子，不是恒等）。
    e1 = "zzzprop1(a) = zzzprop1(a)"
    e2 = "zzzprop1(a) = zzzprop1(b)"
    r1 = tide_poc.register({"fact_id": "AX-GLOSS·式一", "expression": e1,
                            "axiom_context": ["AX-ALPHA"], "gloss": "式子一。"})
    r2 = tide_poc.register({"fact_id": "AX-GLOSS·式二", "expression": e2,
                            "axiom_context": ["AX-ALPHA"], "gloss": "式子二。"})
    check("AX-GLOSS·负对照：异式得不同身份（2 条控制样本）",
          r1["decision"] == "OK" and r2["decision"] == "OK"
          and r1["identity"] != r2["identity"],
          f"式一 {r1} 式二 {r2}")

    # GRA-13：陈旧＝身份不等，不是人话变了。
    gs = {"fact_id": "AX-GLOSS·陈旧", "expression": "zzzprop2(a) = zzzprop2(a)",
          "axiom_context": ["AX-ALPHA"], "gloss": "样本话。"}
    res = tide_poc.register(gs)
    g, stale = tide_poc.gloss_state(tide_poc.REG[gs["fact_id"]])
    check("AX-GLOSS·人话改了不判陈旧（gloss_state 正例）",
          res["decision"] == "OK" and g == "样本话。" and stale is False,
          f"decision={res['decision']} gloss={g!r} stale={stale}")
    fake = dict(tide_poc.REG[gs["fact_id"]], identity="si:" + "0" * 16)
    _g2, stale2 = tide_poc.gloss_state(fake)
    check("AX-GLOSS·负对照：身份变了才判陈旧（gloss_state 反例）", stale2 is True,
          f"stale={stale2}")

    # 观察（不断言）：更强的字面读法——把 pair 当二元组、理想哈希单射。
    literal_fail = sum(1 for _fid, phi, g in pairs
                       if ideal_hash(pair_tuple(phi, g)) != ideal_hash(phi))
    OBSERVATIONS.append(
        f"AX-GLOSS 字面读法（二元组进理想哈希）在 {literal_fail}/{n} 对上不等——"
        f"statement 只在 pair 取指纹投影时成立；本测按投影读法判绿。")
    return n


# ==========================================================================
# 四、AX-LEX：封闭词表执法（W ＝ core/law/terms.toml）
# ==========================================================================
TERMS_PATH = tide_poc.LAW_DIR / "terms.toml"
CLAIMS_PATH = tide_poc.MODEL_DIR / "_material" / "claims.toml"
CUT_NAMES = transcriber.load_terms()  # cn＋别名，按长度降序（长词优先）
LEX_PUNCT = "".join(sorted(set(transcriber.PUNCT) | set("。！？；\n")))


def load_vocab() -> tuple[list[dict], set, set]:
    """词册三面：整行；切词名（cn＋别名）；声明面允许名（cn／别名／id，同 terms.py）。"""
    doc = tomllib.loads(TERMS_PATH.read_text(encoding="utf-8"))
    rows = doc.get("term", [])
    declared = set()
    for r in rows:
        if r.get("cn"):
            declared.add(r["cn"])
        declared.update(a for a in r.get("aliases", []) if isinstance(a, str))
        if r.get("id"):
            declared.add(r["id"])
    return rows, set(CUT_NAMES), declared


def lex_unregistered(text: str) -> list[str]:
    """文本越册判定：机械切词后的残留片段（去掉标点空白）即词册外内容。"""
    _hits, unresolved = transcriber.cut_terms(text, CUT_NAMES)
    return [f.strip(LEX_PUNCT) for f in unresolved if f.strip(LEX_PUNCT)]


def load_claims() -> list[dict]:
    return tomllib.loads(CLAIMS_PATH.read_text(encoding="utf-8")).get("claim", [])


def run_ax_lex() -> int:
    rows, cut_names, declared = load_vocab()
    claims = load_claims()
    n_terms, n_words = len(rows), 0
    viol = []
    for c in claims:
        for w in c.get("terms", []):
            n_words += 1
            if w not in declared:
                viol.append((c.get("id"), w))
    check(f"AX-LEX·真语料：材料断言声明词全在册（{len(claims)} 条断言，{n_words} 词）",
          not viol, f"越册：{viol[:5]}")

    hit_viol, hits_total = [], 0
    for c in claims:
        hits, _unres = transcriber.cut_terms(c.get("text", ""), CUT_NAMES)
        hits_total += len(hits)
        for h in hits:
            if h not in cut_names:
                hit_viol.append((c.get("id"), h))
    check(f"AX-LEX·真语料：机械切词命中必在 W（{hits_total} 个命中）",
          not hit_viol, f"命中越册：{hit_viol[:5]}")

    # 正样本：只由词册里的词与标点拼成的句子，机械切词后残留应为空。
    positives = [
        ("声明词拼句一", "，".join(claims[0]["terms"]) if claims and claims[0]["terms"]
         else "组件，计划"),
        ("声明词拼句二", "，".join(claims[1]["terms"]) if len(claims) > 1
         and claims[1]["terms"] else "回执，连线"),
        ("词册词拼句三", "组件，计划、参数，验收"),
    ]
    for name, text in positives:
        resid = lex_unregistered(text)
        check(f"AX-LEX·正样本 {name}（{text}）", not resid, f"残留 {resid!r}")

    # 负样本：混入词册外新词，机械切词必须检出（且新词不含任何在册名的子串）。
    negatives = [
        ("AX-LEX·负样本 量子旋钮", "组件，量子旋钮", "量子旋钮"),
        ("AX-LEX·负样本 涡轮增压器", "回执，涡轮增压器", "涡轮增压器"),
        ("AX-LEX·负样本 反重力锚", "计划，反重力锚", "反重力锚"),
    ]
    for name, text, word in negatives:
        assert not any(len(n) > 0 and n in word for n in CUT_NAMES), \
            f"负样本坏料：{word!r} 含在册名子串，切词会误判"
        resid = lex_unregistered(text)
        check(name, any(word in frag for frag in resid), f"未检出，残留 {resid!r}")

    # 负样本：声明词面里混入越册词，声明面必须拒绝（同 terms.py 口径）。
    bad_decl = [{"id": "M-FIXTURE-LEX-1", "terms": ["组件", "量子旋钮"]},
                {"id": "M-FIXTURE-LEX-2", "terms": ["涡轮增压器"]}]
    caught = all(any(w not in declared for w in c["terms"]) for c in bad_decl)
    check("AX-LEX·负样本：声明词面越册必被拒（2 条夹具）", caught,
          "越册词被当成在册")

    # 观察（不断言）：更强的逐字读法。
    covered = sum(1 for c in claims if not lex_unregistered(c.get("text", "")))
    OBSERVATIONS.append(
        f"AX-LEX 逐字读法（整段文本切词零残留）在 {covered}/{len(claims)} 条断言上成立——"
        f"虚词／判断词不在册；statement 的 terms(x) 按本仓机械定义是词面函数，"
        f"不是整段字词。")
    return len(claims)


# ==========================================================================
# 五、汇报
# ==========================================================================
GROUPS = [
    ("AX-ALPHA", "四本模型书真语料 α-换名性质测试"),
    ("AX-REP", "convert 族可逆（左逆）· project/normalize 族幂等 · 组合仍可逆"),
    ("AX-GLOSS", "人话不进指纹：hash(pair(Phi,G)) = hash(Phi)"),
    ("AX-LEX", "封闭词表：registered(x) → terms(x) ⊆ W（W＝core/law/terms.toml）"),
]


def family_of(name: str) -> str:
    for prefix, _title in GROUPS:
        if name.startswith(prefix + "·"):
            return prefix
    return "AX-REP"  # AX-REP 的条目名为 convert·…／project·…／组合·…


def main() -> int:
    corpus = run_ax_alpha()
    run_ax_rep()
    n_gloss = run_ax_gloss()
    n_claims = run_ax_lex()

    counts = {prefix: 0 for prefix, _ in GROUPS}
    for name, _ok, _detail in RESULTS:
        counts[family_of(name)] += 1

    for prefix, title in GROUPS:
        print(f"—— {prefix}：{title}（{counts[prefix]} 条）——")
        if prefix == "AX-ALPHA":
            print(f"  真语料 {corpus} 条。")
        if prefix == "AX-GLOSS":
            print(f"  真语料人话对 {n_gloss} 对。")
        if prefix == "AX-LEX":
            print(f"  材料断言 {n_claims} 条。")
        for name, ok, detail in RESULTS:
            if family_of(name) != prefix:
                continue
            mark = "PASS" if ok else "FAIL"
            line = f"  [{mark}] {name}"
            if detail and not ok:
                line += f"   ← {detail}"
            print(line)
        print()

    print(f"—— 跳过 {len(SKIPPED)} 条（α-换名不适用）——")
    for name, why in SKIPPED:
        print(f"  [SKIP] {name}  ← {why}")
    print()
    print("—— convert 拼 project：闭包立法项，只记录不断言 ——")
    print("  闭包半句是立法（AX-REP）：可逆的换形拼不可逆的投影有反例，")
    print("  组合态不必然继承任何一律——测试只测律，不测立法。")
    for line in OBSERVATIONS:
        print(f"  [NOTE] {line}")

    passed = sum(1 for _, ok, _ in RESULTS if ok)
    failed = len(RESULTS) - passed
    print()
    print(f"  性质测试 {len(RESULTS)} 条：{passed} 过 / {failed} 败；"
          f"另跳过 {len(SKIPPED)} 条、记录 {len(OBSERVATIONS)} 条（不断言）")
    print(f"  AX-GLOSS 族 {counts['AX-GLOSS']} 条；AX-LEX 族 {counts['AX-LEX']} 条")
    summary = {"tool": "prop_tests",
               "status": "ok" if failed == 0 else "fail",
               "total": len(RESULTS), "passed": passed, "failed": failed,
               "skipped": len(SKIPPED), "observed": len(OBSERVATIONS),
               "families": {"AX-ALPHA": counts["AX-ALPHA"], "AX-REP": counts["AX-REP"],
                            "AX-GLOSS": counts["AX-GLOSS"], "AX-LEX": counts["AX-LEX"]}}
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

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

口径声明（如实，不是法）：
  1. 测的是实现不是理想：被测对象是 py/tide_poc.py 的 tokenizer/parser/α-归一
     渲染这一具体 Python 实现；理想 α-律的形式化候 Lean 化（裁定 axiom-upgrade）。
  2. 只换约束变量（α-律的本体）：canonical 对约束变量按绑定序归一为 q0,q1,…、
     对自由变量保名。换约束变量不改规范形＝α-不变性；换自由变量得不同规范形
     属词法身份，不属 α-律，故不入本测。无约束变量可换的公式记 skipped。
  3. 换名避撞：新名不得与式内任何既存 ident 撞（含函数名），杜绝捕获；
     新名取 b'（撇号是合法 ident 字符），例示映射 u→w、v→x 可用则优先。
"""
from __future__ import annotations

import json
import sys
import tomllib
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tide_poc  # noqa: E402  复用其 canonical/tokenize/Parser，不改它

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
# 三、汇报
# ==========================================================================
def main() -> int:
    corpus = run_ax_alpha()
    run_ax_rep()

    print(f"—— AX-ALPHA：四本模型书真语料 {corpus} 条，α-换名性质测试 ——")
    for name, ok, detail in RESULTS:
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
    print("—— AX-REP：convert 族可逆（左逆）· project/normalize 族幂等 · 组合仍可逆 ——")
    print("  （逐项结果已并入上表 PASS/FAIL 清单）")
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
    summary = {"tool": "prop_tests",
               "status": "ok" if failed == 0 else "fail",
               "total": len(RESULTS), "passed": passed, "failed": failed,
               "skipped": len(SKIPPED), "observed": len(OBSERVATIONS)}
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

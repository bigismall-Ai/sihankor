#!/usr/bin/env python3
"""Lean 骨架（lean_sketch）——把模型书自动译成 Lean 4 骨架并跑类型检查。

用法：
    python3 py/lean_sketch.py --all                # 译全部书并逐本跑 lean
    python3 py/lean_sketch.py --book <name>        # 只跑一本（可重复）
    python3 py/lean_sketch.py --all --verbose      # 逐条公式打印译法
    python3 py/lean_sketch.py --all --clean        # 检查完删掉生成物（默认保留）
退出码：0＝全绿；1＝有红（Lean 拒、符号表缺名、无 Lean）；2＝用法错。
stdout 末行输出单行 JSON。

目的：**只验类型与元数一致，不证明命题为真**。
  · 符号表里的 predicate → `axiom name : U → … → Prop`；
  · function／meta → `… → U`（参数与返回统一用 `U : Type`，meta 0 元即 `axiom name : U`）；
  · 每条公式 → `axiom F_<fact_id> : <prop>`（陈述库存；**不写证明，不用 sorry**）。
    fact_id 里的连字符译作下划线（Lean 名不吃 `-`）：ONT-01 → `F_ONT_01`。
公式里的自由变量（∀/∃ 没束定的名字）译成该条公理的显式参数 `(i j : U)`。

译法（与式子解析器 py/tide_poc.py 的 AST 一一对应）：
  call → `name a1 … an`；id → 同名变量/常量；num → `uNum <n>`
  ∧∨¬＝≠ → And / Or / Not / Eq / Ne；→ → `a → b`（Lean 4 无 `Implies`，这是同一个箭头）
  ⟺ → Iff；∈ → `Mem a b`；∉ → `Not (Mem a b)`；⊆ → `Subset a b`
  ∀/∃ x . body → `∀ x : U, body` / `∃ x : U, body`

降级（译不了的节点按最保守方式处理，逐条计数并在生成文件里留注释）：
  · `type` 节点（如 `(In : I → Fmt)`）是元语言注记，不是 Lean 类型 → 整枝略去；
    若一条公式只剩它，该公理退成 `True`（注释里写明）；
  · 元组 `(a, b, c)` → 不透明二元组桩 `Pair a (Pair b c)`（只保结构，不保投影语义）；
  · 算式算子 `+ - * / ^ ∪ ∩` 与序 `≤ ≥ < >` 在论域 `U` 上不可见 → 分别译成同名桩
    `uAdd uSub uMul uDiv uPow uUnion uInter uLe uGe uLt uGt`（只保元数）；
  · `pred = 0/1`（特征函数读法，符号表 note 已声明两读同义）→ `Not pred` / `pred`。
桩与 `U/Mem/Subset/uNum/Pair` 都是**骨架零件，不表达语义**，生成文件里有专段说明。

纪律：本工具只读 core/，只写 generated/lean/<book>.lean；不改模型、不改符号表、不落证明。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = Path(__file__).resolve().parent
MODEL = ROOT / "core" / "mathematical-model"
SIG = ROOT / "core" / "law" / "signature.toml"
OUT = ROOT / "generated" / "lean"
TOOL = "lean_sketch"
TIMEOUT = 300

sys.path.insert(0, str(PY))
from tide_poc import ExprError, Parser, tokenize  # noqa: E402  式子解析器只此一份

# Lean 4 先占名（`id` 是核心函数，不能重声明）：改名后逐个留注释。
# 先占名改名：id 是 Lean 预置单子名；inline 是 Lean 核心已声明的名字（批 69：
# CTX-22 的 inline/2 入册后骨架报「inline has already been declared」，与 match 同类处理）。
PRELUDE_CLASH = {"id": "id_unit", "inline": "u_inline",
                 # Lean 先占名（Init/WF.lean：abbrev measure —— 量词度量，非本仓「测量值」）
                 "measure": "u_measure"}
# Lean 4 保留字/关键字：`match`/`section` 等不能当标识符；统一加 `u_` 前缀。
LEAN_RESERVED = {
    "match", "section", "end", "fun", "let", "in", "where", "do", "if", "then",
    "else", "have", "show", "by", "from", "open", "namespace", "structure",
    "class", "instance", "theorem", "lemma", "def", "axiom", "variable",
    "universe", "import", "private", "protected", "noncomputable", "partial",
    "mutual", "deriving", "extends", "example", "abbrev", "opaque", "constant",
    "attribute", "macro", "syntax", "notation", "infix", "prefix", "postfix",
    "elab", "with", "at", "this", "Type", "Prop", "Sort", "sorry", "admit",
    "calc", "suffices", "obtain", "rcases", "rintro", "intro", "exact", "apply",
    "rw", "simp", "unfold", "fold", "specialize", "generalize", "clear",
    "rename_i", "case", "next", "all_goals", "any_goals", "focus", "try",
    "repeat", "first", "iterate", "assumption", "contradiction", "exfalso",
    "by_contra", "by_cases", "split", "constructor", "injection", "inversion",
    "subst", "omega", "linarith", "ring", "norm_num", "decide", "native_decide",
    "rfl", "trivial", "tauto", "aesop", "dsimp", "change", "refine", "convert",
    "ext", "funext", "propext", "Quot", "Classical", "unsafe", "inductive",
    "coinductive", "export", "scoped", "local",
}
PRELUDE_CLASH.update({name: f"u_{name}" for name in LEAN_RESERVED})
# 骨架零件（只保类型与元数，不表达语义）。
CORE_STUBS = [
    ("U", "Type"),
    ("Mem", "U → U → Prop"),
    ("Subset", "U → U → Prop"),
]
OP_STUBS = {
    "+": ("uAdd", "U → U → U"),
    "-": ("uSub", "U → U → U"),
    "*": ("uMul", "U → U → U"),
    "/": ("uDiv", "U → U → U"),
    "^": ("uPow", "U → U → U"),
    "∪": ("uUnion", "U → U → U"),
    "∩": ("uInter", "U → U → U"),
    "≤": ("uLe", "U → U → Prop"),
    "≥": ("uGe", "U → U → Prop"),
    "<": ("uLt", "U → U → Prop"),
    ">": ("uGt", "U → U → Prop"),
}
STUB_ORDER = ["uNum", "Pair", "boolOf", "uBool", "uAdd", "uSub", "uMul", "uDiv",
              "uPow", "uUnion", "uInter", "uLe", "uGe", "uLt", "uGt"]
STUB_SIG = {"uNum": "Nat → U", "Pair": "U → U → U",
            "boolOf": "Prop → U", "uBool": "U → Prop"}
STUB_SIG.update({lean: sig for lean, sig in OP_STUBS.values()})


class SketchError(Exception):
    """译不了且不许降级的硬伤（符号表缺名等）——直接判红。"""


# ==========================================================================
# 一、读模型书与符号表
# ==========================================================================
def load_books() -> list[dict]:
    books: list[dict] = []
    for path in sorted(MODEL.glob("*.toml")):
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
        name = (doc.get("model") or {}).get("name") or path.stem
        books.append({"name": name, "path": path, "formulas": doc.get("formula", [])})
    return books


def load_signature() -> dict[str, dict]:
    doc = tomllib.loads(SIG.read_text(encoding="utf-8"))
    table: dict[str, dict] = {}
    for row in doc.get("symbol", []):
        name, kind = row.get("name"), row.get("kind", "unknown")
        arity = row.get("arity", 0)
        multi = isinstance(arity, list)
        if multi:
            arity = arity[0] if arity else 0
        table[name] = {"kind": kind, "arity": arity, "multi": multi}
    return table


def lean_ident(name: str) -> str:
    """符号→Lean 名：点号保留（Lean 的层级名），先占名改名。"""
    return PRELUDE_CLASH.get(name, name)


def axiom_name(fact_id: str) -> str:
    """fact_id 里有连字符，Lean 会读成减号：`ONT-01` → `F_ONT_01`。"""
    return "F_" + "".join(c if (c.isalnum() or c == "_") else "_" for c in fact_id)


def symbol_type(row: dict) -> str:
    """符号表 kind/arity → Lean 类型。谓词出 Prop，函数/元语言记号出 U。"""
    arity = row["arity"]
    if row["kind"] == "predicate":
        return " → ".join(["U"] * arity + ["Prop"])
    return " → ".join(["U"] * arity + ["U"])


# ==========================================================================
# 二、AST → Lean 表达式
# ==========================================================================
class Translator:
    """一条公式的 AST → (Lean 文本, 排序)。排序只两档：Prop / U，外加 None＝该枝略去。"""

    def __init__(self, sig: dict[str, dict], fact_id: str):
        self.sig = sig
        self.fact = fact_id
        self.used: list[str] = []        # 用到的符号（按出现序）
        self.free: list[str] = []        # 自由变量（按出现序）
        self.stubs: set[str] = set()     # 用到的骨架零件
        self.notes: list[str] = []       # 全部注释（含普通译法说明）
        self.rewrites: list[str] = []    # 改写/降级（变形的，逐条计数）
        self.missing: list[str] = []     # 表里缺的名字（硬伤）

    # —— 记账 ——
    def use(self, name: str) -> None:
        if name not in self.used:
            self.used.append(name)

    def free_var(self, name: str) -> None:
        if name not in self.free:
            self.free.append(name)

    def note(self, text: str) -> None:
        if text not in self.notes:
            self.notes.append(text)

    def dev(self, text: str) -> None:
        """改写/降级：既留注释，也进计数（不许悄悄变形）。"""
        self.note(text)
        if text not in self.rewrites:
            self.rewrites.append(text)

    def stub(self, name: str) -> str:
        self.stubs.add(name)
        return name

    # —— 过桥：谓词与项的位次不匹配时用显式桩，不偷偷改声明 ——
    def to_u(self, text: str, sort: str) -> str:
        if sort == "U":
            return text
        if sort == "Prop":
            self.stub("boolOf")
            self.dev("谓词出现在项位：经 `boolOf : Prop → U` 过桥（符号表 kind 只有一套）")
            return f"(boolOf {text})"
        raise SketchError(f"{self.fact}: 注记节点不能当项用")

    def to_prop(self, text: str, sort: str) -> str:
        if sort == "Prop":
            return text
        if sort == "U":
            self.stub("uBool")
            self.dev("项出现在布尔位：经 `uBool : U → Prop` 过桥（同一符号两读候裁）")
            return f"(uBool {text})"
        raise SketchError(f"{self.fact}: 注记节点不能当命题用")

    # —— 主译 ——
    def tr(self, node, env: dict[str, str]):
        """返回 (Lean 文本, 排序)；文本为 None 表示该枝按降级规则略去。"""
        tag = node[0]
        if tag == "num":
            self.stub("uNum")
            self.dev("数字字面量经 `uNum` 进论域（U 里没有原生数）")
            return f"(uNum {node[1]})", "U"
        if tag == "id":
            name = node[1]
            if name in env:
                return name, "U"
            row = self.sig.get(name)
            if row is None:
                self.free_var(name)
                return name, "U"
            self.use(name)
            ln = lean_ident(name)
            if ln != name:
                self.note(f"`{name}` 是 Lean 先占名，译作 `{ln}`")
            sort = "Prop" if (row["kind"] == "predicate" and row["arity"] == 0) else "U"
            return ln, sort
        if tag == "call":
            name, args = node[1], node[2]
            row = self.sig.get(name)
            if row is None:
                # 表里缺名是硬伤：不猜、不降级，直接报红（类型与元数无从校验）。
                self.missing.append(name)
                raise SketchError(f"{self.fact}: 符号表缺名 `{name}`（调用点 {len(args)} 元）")
            self.use(name)
            ln = lean_ident(name)
            if ln != name:
                self.note(f"`{name}` 是 Lean 先占名，译作 `{ln}`")
            parts = []
            for a in args:
                text, sort = self.tr(a, env)
                parts.append(self.to_u(text, sort))
            return "(" + " ".join([ln] + parts) + ")", (
                "Prop" if row["kind"] == "predicate" else "U")
        if tag == "tuple":
            self.stub("Pair")
            self.dev("元组降级为不透明二元组桩 `Pair`（只保结构，不保投影语义）")
            items = [self.to_u(*self.tr(a, env)) for a in node[1]]
            acc = items[-1]
            for it in reversed(items[:-1]):
                acc = f"(Pair {it} {acc})"
            return acc, "U"
        if tag == "type":
            # `(x : T)` 是元语言注记；T 往往是 `I → Fmt` 这类论域记号，不是 Lean 类��。
            lhs, _ = self.tr(node[1], env)
            self.dev(f"type 注记 `{lhs} : …` 不是 Lean 类型，整枝略去")
            return None, None
        if tag == "un":
            text, sort = self.tr(node[2], env)
            return f"(Not {self.to_prop(text, sort)})", "Prop"
        if tag == "quant":
            _, q, binds, body = node
            kw = "∀" if q == "∀" else "∃"
            env2 = dict(env)
            names = []
            for name, dom in binds:
                if dom is not None:
                    self.dev(f"量词 `{q} {name} ∈ …` 的论域约束略去（论域统一 U）")
                if name in self.sig:
                    self.note(f"量词变量 `{name}` 与符号同名，按局部绑定处理")
                env2[name] = "U"
                names.append(name)
            text, sort = self.tr(body, env2)
            inner = self.to_prop(text, sort)
            for name in reversed(names):
                inner = f"({kw} {name} : U, {inner})"
            return inner, "Prop"
        if tag == "bin":
            return self.tr_bin(node, env)
        raise SketchError(f"{self.fact}: 未知节点 {tag}")

    def tr_bin(self, node, env):
        op, lhs, rhs = node[1], node[2], node[3]
        if op == "∧":
            parts = []
            for side in (lhs, rhs):
                text, sort = self.tr(side, env)
                if text is not None:
                    parts.append(self.to_prop(text, sort))
            if not parts:
                return None, None          # 整枝都是注记：交给上层或顶层退 True
            acc = parts[0]
            for it in parts[1:]:
                acc = f"(And {acc} {it})"
            return acc, "Prop"
        if op in ("∨", "→", "⟺"):
            l, ls = self.tr(lhs, env)
            r, rs = self.tr(rhs, env)
            l, r = self.to_prop(l, ls), self.to_prop(r, rs)
            if op == "∨":
                return f"(Or {l} {r})", "Prop"
            if op == "⟺":
                return f"(Iff {l} {r})", "Prop"
            self.note("`→` 译作 Lean 箭头（Lean 4 没有 `Implies`，同一个构造子）")
            return f"({l} → {r})", "Prop"
        if op in ("=", "≠"):
            return self.tr_cmp(op, lhs, rhs, env)
        if op in ("∈", "∉", "⊆"):
            l, ls = self.tr(lhs, env)
            r, rs = self.tr(rhs, env)
            l, r = self.to_u(l, ls), self.to_u(r, rs)
            if op == "∈":
                return f"(Mem {l} {r})", "Prop"
            if op == "∉":
                return f"(Not (Mem {l} {r}))", "Prop"
            return f"(Subset {l} {r})", "Prop"
        if op in OP_STUBS:
            l, ls = self.tr(lhs, env)
            r, rs = self.tr(rhs, env)
            fn = self.stub(OP_STUBS[op][0])
            self.dev(f"算子 `{op}` 在论域上不可见，译作桩 `{fn}`（只保元数）")
            return f"({fn} {self.to_u(l, ls)} {self.to_u(r, rs)})", \
                ("Prop" if op in ("≤", "≥", "<", ">") else "U")
        raise SketchError(f"{self.fact}: 算子 `{op}` 无译法")

    def tr_cmp(self, op, lhs, rhs, env):
        """等式/不等式。谓词与 0/1 字面量比大小按「特征函数」两读处理。"""
        l, ls = self.tr(lhs, env)
        r, rs = self.tr(rhs, env)
        if ls != rs:
            prop_text, num_node = (l, rhs) if ls == "Prop" else (r, lhs)
            if num_node[0] == "num" and num_node[1] in ("0", "1"):
                want_true = num_node[1] == "1"
                if op == "≠":
                    want_true = not want_true
                self.dev("谓词与 0/1 比大小按特征函数读法（符号表 note 已声明两读同义）")
                # 这一支没有真的用到 uNum：把刚才记的「数字进论域」撤回，账要准。
                if "(uNum " not in prop_text:
                    self.notes = [n for n in self.notes if not n.startswith("数字字面量")]
                    self.rewrites = [x for x in self.rewrites if not x.startswith("数字字面量")]
                    self.stubs.discard("uNum")
                return (prop_text if want_true else f"(Not {prop_text})"), "Prop"
            # 其余混比：把谓词侧抬到项位，等式留在论域里。
            l, r = self.to_u(l, ls), self.to_u(r, rs)
        head = "Eq" if op == "=" else "Ne"
        return f"({head} {l} {r})", "Prop"


# ==========================================================================
# 三、一本书 → 一个 Lean 文件
# ==========================================================================
def render_book(book: dict, sig: dict[str, dict]) -> tuple[str, dict]:
    """返回 (Lean 源码, 记账)。记账含每条公理的行号，用来给 Lean 报错定位。"""
    facts: list[dict] = []
    used: list[str] = []
    stubs: set[str] = set()
    degraded: list[str] = []
    hard: list[str] = []

    for rec in book["formulas"]:
        fid = rec["fact_id"]
        tr = Translator(sig, fid)
        try:
            ast = Parser(tokenize(rec["expression"])).parse()
            text, sort = tr.tr(ast, {})
            if text is None:
                prop = "True"
                tr.note("整条公式只剩注记节点，退成 `True`")
            else:
                prop = tr.to_prop(text, sort)   # 顶层必须是命题
        except ExprError as e:
            raise SketchError(f"{fid}: 式子解析不了：{e}")
        except SketchError as e:
            hard.append(str(e))
            prop = None
        facts.append({"fact_id": fid, "label": rec.get("semantic_label", ""),
                      "expr": rec["expression"], "lean": axiom_name(fid),
                      "prop": prop, "free": list(tr.free), "notes": list(tr.notes)})
        for n in tr.used:
            if n not in used:
                used.append(n)
        stubs |= tr.stubs
        degraded += [f"{fid}：{n}" for n in tr.rewrites]

    lines: list[str] = []
    lines.append("/-")
    lines.append(f"  自动生成：py/lean_sketch.py（勿手改）｜书：{book['name']}｜公式 {len(facts)} 条")
    lines.append("")
    lines.append("  目的：只验类型与元数一致，不证明命题为真；只陈述，不写证明、不放占位。")
    lines.append("  骨架零件（只保类型，不表达语义）：")
    lines.append("    U : Type                     —— 统一论域（参数与返回值同型）")
    lines.append("    Mem Subset : U → U → Prop    —— ∈ / ⊆ 的关系桩（不建集合论）")
    lines.append("    uNum : Nat → U               —— 数字字面量进论域")
    lines.append("    Pair : U → U → U             —— 元组降级（右嵌套，只保结构）")
    lines.append("    boolOf : Prop → U            —— 谓词落到项位的过桥")
    lines.append("    uBool : U → Prop             —— 项落到布尔位的过桥")
    lines.append("    uAdd uSub uMul uDiv uPow      —— 算式算子桩（只保元数）")
    lines.append("    uUnion uInter uLe uGe uLt uGt —— 集合/序算子桩（只保元数）")
    lines.append("")
    lines.append("  译法：call→套用；id→变量；num→uNum；∧∨¬⟺＝≠→And/Or/Not/Iff/Eq/Ne；")
    lines.append("        →→Lean 箭头（Lean 4 无 Implies）；∈→Mem；⊆→Subset；∀∃→∀/∃ x : U。")
    if degraded:
        lines.append("")
        lines.append(f"  本册改写/降级 {len(degraded)} 处（逐条注释在公理上方）：")
        for d in degraded:
            lines.append(f"    · {d}")
    lines.append("-/")
    lines.append("")
    lines.append("set_option autoImplicit false")
    lines.append("")
    lines.append("-- ── 骨架零件 ──────────────────────────────────────────────")
    for name, ty in CORE_STUBS:
        lines.append(f"axiom {name} : {ty}")
    for name in STUB_ORDER:
        if name in stubs:
            lines.append(f"axiom {name} : {STUB_SIG[name]}")
    lines.append("")
    lines.append("-- ── 符号表（core/law/signature.toml）：谓词出 Prop，函数/元语言记号出 U ──")
    for name in sorted(used):
        row = sig[name]
        ln = lean_ident(name)
        ty = symbol_type(row)
        tag = f"  -- 原 {name}" if ln != name else ""
        lines.append(f"axiom {ln} : {ty}{tag}")
    lines.append("")
    lines.append("-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────")
    line_map: dict[int, str] = {}
    for f in facts:
        lines.append("")
        lines.append(f"-- [{f['fact_id']}] {f['label']}")
        lines.append(f"--   原文：{f['expr']}")
        for n in f["notes"]:
            lines.append(f"--   注：{n}")
        if f["prop"] is None:
            lines.append(f"--   [RED] 译不了：见 stderr/JSON")
            continue
        params = f" ({' '.join(f['free'])} : U)" if f["free"] else ""
        line_map[len(lines) + 1] = f["fact_id"]
        lines.append(f"axiom {f['lean']}{params} : {f['prop']}")
    lines.append("")
    return "\n".join(lines), {"facts": facts, "degraded": degraded, "hard": hard,
                              "line_map": line_map, "used": used}


# ==========================================================================
# 四、跑 Lean
# ==========================================================================
def lean_path() -> tuple[str | None, str | None]:
    found = shutil.which("lean")
    if found:
        return found, None
    for cand in (Path.home() / ".elan" / "bin" / "lean", Path("/usr/local/bin/lean")):
        if cand.is_file():
            return str(cand), None
    return None, "PATH 与 ~/.elan/bin 都没有 lean（装法：curl https://elan.lean-lang.org | sh）"


def lean_version(binary: str) -> str:
    try:
        p = subprocess.run([binary, "--version"], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    first = (p.stdout or p.stderr).strip().splitlines()
    return first[0] if first else "unknown"


def run_lean(binary: str, path: Path, book: dict, line_map: dict[int, str]) -> dict:
    env = dict(os.environ)
    env["PATH"] = str(Path(binary).parent) + ":" + env.get("PATH", "")
    t0 = time.perf_counter()
    try:
        p = subprocess.run([binary, str(path)], capture_output=True, text=True,
                           timeout=TIMEOUT, cwd=str(OUT), env=env)
    except subprocess.TimeoutExpired:
        return {"exit": 124, "seconds": round(time.perf_counter() - t0, 2),
                "errors": [{"book": book["name"], "fact_id": None, "where": book["name"],
                            "message": f"超时 {TIMEOUT}s"}], "output": []}
    seconds = round(time.perf_counter() - t0, 2)
    raw = (p.stdout + p.stderr).strip()
    out_lines = [ln for ln in raw.splitlines() if ln.strip()]
    errors = []
    for ln in out_lines:
        if not re.match(r"^\S+:\d+:\d+: (error|warning)", ln):
            continue
        m = re.match(r"^\S+:(\d+):(\d+): (error|warning)", ln)
        line_no = int(m.group(1)) if m else None
        fid, loc = None, book["name"]
        if line_no is not None:
            best = max((k for k in line_map if k <= line_no), default=None)
            fid = line_map.get(best) if best else None
            loc = f"{book['name']}.lean:{line_no}"
        errors.append({"book": book["name"], "fact_id": fid,
                       "where": loc, "message": ln})
    if p.returncode != 0 and not errors:
        errors.append({"book": book["name"], "fact_id": None, "where": book["name"],
                       "message": out_lines[0] if out_lines else f"lean exit {p.returncode}"})
    return {"exit": p.returncode, "seconds": seconds, "errors": errors,
            "output": out_lines[:8]}


# ==========================================================================
# 五、主流程
# ==========================================================================
def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


def main(argv: list[str]) -> int:
    verbose = "--verbose" in argv
    clean = "--clean" in argv
    books_arg: list[str] = []
    do_all = "--all" in argv
    rest = list(argv)
    while rest:
        a = rest.pop(0)
        if a == "--book":
            if not rest:
                return emit("usage", "--book 后要跟书名", 2)
            books_arg.append(rest.pop(0))
        elif a in ("--all", "--keep", "--clean", "--verbose"):
            continue
        else:
            return emit("usage", f"不认识的参数 {a}（--all │ --book <name> │ --keep │ --clean │ --verbose）", 2)
    if not do_all and not books_arg:
        print("  用法：python3 py/lean_sketch.py --all │ --book <name> │ [--verbose] [--clean]")
        return emit("usage", "缺选择器：--all 或 --book <name>", 2)

    books = load_books()
    by_name = {b["name"]: b for b in books}
    if books_arg:
        unknown = [n for n in books_arg if n not in by_name]
        if unknown:
            return emit("usage", f"没这本书：{unknown}（在册：{sorted(by_name)}）", 2)
        picked = [by_name[n] for n in books_arg]
    else:
        picked = books

    sig = load_signature()
    binary, why = lean_path()
    if binary is None:
        print(f"  [RED] {why}")
        return emit("reject", {"lean": None, "reason": why}, 1)
    version = lean_version(binary)
    print(f"  Lean：{version}")
    print(f"  lean：{binary}｜符号表 {len(sig)} 行｜书 {len(picked)} 本")
    print("  口径：只验类型与元数一致，不证明命题为真（只陈述、无证明、无 sorry）")

    OUT.mkdir(parents=True, exist_ok=True)
    report: dict[str, dict] = {}
    reds: list[dict] = []
    total_start = time.perf_counter()

    for book in picked:
        try:
            src, meta = render_book(book, sig)
        except SketchError as e:
            # 译不了（式子解析不了/注记当项用）：不生成半截文件，直接判红。
            reds.append({"book": book["name"], "fact_id": str(e).split(":")[0],
                         "where": book["name"], "message": str(e)})
            print(f"  [FAIL] {book['name']}｜译不了：{e}")
            report[book["name"]] = {"exit": None, "formulas": 0, "degraded": 0,
                                    "lines": 0, "seconds": 0.0, "red": 1, "file": None}
            continue
        path = OUT / f"{book['name']}.lean"

        if meta["hard"]:
            path.unlink(missing_ok=True)   # 有硬伤就不留半截生成物
            for h in meta["hard"]:
                reds.append({"book": book["name"], "fact_id": h.split(":")[0], "message": h})
            print(f"  [RED] {book['name']}：译不了 {len(meta['hard'])} 条（符号表缺名）")
            for h in meta["hard"][:3]:
                print(f"        · {h}")
            report[book["name"]] = {"exit": None, "formulas": len(meta["facts"]),
                                    "degraded": len(meta["degraded"]), "lines": 0,
                                    "seconds": 0.0, "red": len(meta["hard"]), "file": None}
            continue

        path.write_text(src, encoding="utf-8")
        res = run_lean(binary, path, book, meta["line_map"])
        green = res["exit"] == 0
        mark = "PASS" if green else "FAIL"
        n_lines = len(src.splitlines())
        print(f"  [{mark}] {book['name']}｜公式 {len(meta['facts'])}｜降级 {len(meta['degraded'])}"
              f"｜{n_lines} 行｜{res['seconds']}s｜exit {res['exit']}")
        if not green:
            reds.extend(res["errors"])
            for e in res["errors"][:3]:
                tag = f"{e['fact_id']}" if e["fact_id"] else "?"
                print(f"        ← {e['where']} 公式 {tag}：{e['message']}")
            for ln in res["output"][:5]:
                print(f"        | {ln}")
        report[book["name"]] = {"exit": res["exit"], "formulas": len(meta["facts"]),
                                "degraded": len(meta["degraded"]), "lines": n_lines,
                                "seconds": res["seconds"], "red": len(res["errors"]),
                                "file": str(path.relative_to(ROOT))}
        if verbose:
            for f in meta["facts"]:
                p = f["prop"] if f["prop"] is not None else "<译不了>"
                print(f"      {f['fact_id']:<8} {f['lean']:<12} {p}")

    total = round(time.perf_counter() - total_start, 2)
    greens = sum(1 for r in report.values() if r["exit"] == 0)
    print(f"  共 {len(report)} 本：绿 {greens}、红 {len(report) - greens}｜总耗时 {total}s")

    if clean:
        for name in report:
            (OUT / f"{name}.lean").unlink(missing_ok=True)
        print(f"  --clean：已删 {len(report)} 个生成物")

    detail = {"lean": version, "lean_path": binary, "books": report,
              "total_seconds": total,
              "degraded": sum(r["degraded"] for r in report.values()),
              "red": reds}
    return emit("ok" if not reds else "reject", detail, 0 if not reds else 1)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

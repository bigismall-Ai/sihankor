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
  · 符号表里的 predicate → `axiom name : U → … → Prop`（0 元谓词 type 可留空或填 `prop`，
    签名的返回都是 Prop；0 元符号返回 prop 却记成 function 等一律拒）；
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

语义档（--semantic）的算子译法——**一律 Lean 核心真运算，不立无约束公理桩**：
  ∈ → List.Mem（`x ∈ l`）；∉ → `¬ (x ∈ l)`；
  ⊆ → 展开成 ∀-包含（`∀ z : α, z ∈ a → z ∈ b`），不另立 Subset 公理、不建集合论；
  Σ x ∈ S . e → `List.foldr (fun x acc => e + acc) 0 S`（有界求和＝真的逐项加总）；
  ∪ → List.append（`a ++ b`）；有界量词 ∀/∃ x ∈ S . e → `∀/∃ x : α, x ∈ S → e`。
  边界（写清楚，免得下一个人以为都能用）：
    · ∩ 要可判等（DecidableEq），核心不透明种类没有该实例 → **不接**，遇即整册退旧译法、进降级账；
    · 数值升降档（count／money／real 互转）尚未建：一条式子里把计数与实数混算，
      只能在字典里二选一，选不出即整条判不了；
    · `type` 注记（`(x : T)`）是元语言声明，不是 Lean 类型 → 语义档不接（与旧译法同判，进降级账）。
  负例自证：每次跑都跑 selftest_type_layer（坏式三条＋prop 误用负例一条必须被杀、
  好式六条必须过且 Lean 真接受），
  不传 --semantic 也跑——pre-commit 的 `lean_sketch --all --semantic` 即把它带进 CI。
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
from dataclasses import dataclass
from pathlib import Path

# 引导（登记形·R129.1 第二步）：本件自己的目录进 sys.path（现布局＝py 面；目标布局＝本设备
# src 面），根与逻辑键一律经引导件取——**不数父目录、不猜布局**。
sys.path.insert(0, str(Path(__file__).resolve().parent))
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
ROOT = boot.repo_root(Path(__file__))
PY = Path(__file__).resolve().parent
MODEL = ROOT / "core" / "mathematical-model"
LAW = ROOT / "core" / "law"
SIG = LAW / "signature.toml"
SORTS = LAW / "sorts.toml"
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
                 "measure": "u_measure",
                 # `control` 是 Lean 预置的单子控制函数；MEM-05 的用途常量入册后须改名
                 "control": "u_control",
                 # `λ` 是 Lean 的 lambda 绑定符，不能当标识符（CONV-07 的压缩常数）
                 "λ": "lam"}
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
        table[name] = {"kind": kind, "arity": arity, "multi": multi, "row": row}
    return table


class FreeVarTypes(dict):
    """全局自由变量类型＋按 fact_id 限定的类型；dict 面保持旧调用方兼容。"""

    def __init__(self, global_types: dict[str, object], scoped: dict[str, dict[str, object]]):
        super().__init__(global_types)
        self.scoped = scoped

    def for_fact(self, fact_id: str) -> dict[str, object]:
        out = dict(self)
        out.update(self.scoped.get(fact_id, {}))
        return out


def load_free_var_types(sorts: SortTable) -> FreeVarTypes:
    """装载 `[[freevar]]` 预登记（自由变量的类型声明）。

    自由变量本不入符号表（纯项位裸名口径）；但当它的种类原先由某个窄签名副作用
    偷偷钉住时，签名一泛型它就悬空。这里把这种「钉住」落成显式数据：输出仍是
    自由变量（公式的显式参数），只是种类确定。缺段＝空表。
    `facts` 把同名异类参数限定到具体公式；不写＝全局。"""
    doc = tomllib.loads(SIG.read_text(encoding="utf-8"))
    rows = doc.get("freevar", [])
    if not isinstance(rows, list):
        raise SortError("signature.toml 的 [[freevar]] 必须是数组")
    known_facts = {rec["fact_id"] for book in load_books() for rec in book["formulas"]}
    global_types: dict[str, object] = {}
    scoped: dict[str, dict[str, object]] = {}
    seen_names: set[str] = set()
    for i, row in enumerate(rows, 1):
        missing = {"name", "type"} - set(row)
        if missing:
            raise SortError(f"[[freevar]] 第 {i} 条缺字段：{sorted(missing)}")
        extra = set(row) - {"name", "type", "note", "facts"}
        if extra:
            raise SortError(f"[[freevar]] 第 {i} 条多了字段：{sorted(extra)}")
        name, text = row["name"], row["type"]
        if not isinstance(name, str) or not name.strip():
            raise SortError(f"[[freevar]] 第 {i} 条 name 为空")
        if name in seen_names:
            raise SortError(f"[[freevar]] 重名：{name}")
        seen_names.add(name)
        facts = row.get("facts")
        if facts is not None:
            if (not isinstance(facts, list) or not facts
                    or any(not isinstance(f, str) or not f.strip() for f in facts)
                    or len(set(facts)) != len(facts)):
                raise SortError(f"[[freevar]] {name} 的 facts 必须是非空不重复的 fact_id 数组")
            unknown = sorted(set(facts) - known_facts)
            if unknown:
                raise SortError(f"[[freevar]] {name} 的 facts 指向不在册公式：{unknown}")
        p = TypeParser(text, sorts)
        items = p.parse_all()
        if p.binder() or len(items) != 1 or _contains_tvar(items[0]):
            raise SortError(f"自由变量 `{name}` 的 type 必须是单个闭种类项，实为 {text!r}")
        if facts is None:
            global_types[name] = items[0]
        else:
            for fid in facts:
                scoped.setdefault(fid, {})[name] = items[0]
    return FreeVarTypes(global_types, scoped)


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
# 一·五、类型层（core/law/sorts.toml）——只在 --semantic 时装载
# ==========================================================================
SORT_KEYS = {"name", "cn", "meaning", "lean", "params", "ordered", "numeric"}
SUBTYPE_KEYS = {"from", "to"}
REGISTRY_KEYS = {"id", "ruling", "note"}
SORT_NAME_RE = re.compile(r"^[a-z][a-z0-9]*$")
# Lean 4 核心自带、不必再声明的类型名（sorts.toml 的 lean 字段可以直接写它们）。
LEAN_BUILTIN = {"Nat", "Int", "Bool", "String", "Prop", "Type", "Unit", "Float", "Rat"}
# 完整泛型（G1）词法：`∀`／`∈`／`{`／`}`／`,`／`.`／`_`／希腊小写单字母进记号。
# 希腊字母与 sorts.toml 的 ASCII 小写种类名零交集，所以「变量 vs 种类」无歧义层。
GREEK = "αβγδεζηθικλμνξοπρστυφχψω"
TYPE_TOKEN = re.compile(
    r"->|∀|∈|\{|\}|,|\.|\*|[()]|_|[A-Za-z][A-Za-z0-9_]*|[" + GREEK + r"]")
# 泛型类型变量用符号级负 id 占位；推理时由 instantiate 换成新鲜正变量。
GREEK_ORDER = list(GREEK)


class SortError(Exception):
    """sorts.toml 装载即验失败（缺段／越闭集／占位对不上）——整册拒载。"""


@dataclass(frozen=True)
class Ty:
    """种类项：Ty('set', (Ty('ref'),)) 读作「ref 的集合」。"""
    name: str
    args: tuple = ()


PROP = Ty("Prop")
UNIV = Ty("U")
# `*` 语法已废（F1 类型真值守卫修复）：`set *` 曾用、已由 `∀ α` 取代；
# 签名类型串里再出现 `*`（参数位／返回位／任何嵌套）一律装载即拒。
# TYPE_TOKEN 仍认 `*` 记号，只为给出「不再受理」的明确报错，不让它静默跳过。


@dataclass(frozen=True)
class TyVar:
    """类型变量：推理时先用它占位，最后必须落成具体种类。

    负数 id 是签名层的符号级变量（`∀ α.` 绑定的名字），instantiate 时换成正整数新变量；
    正整数 id 是推理层的新鲜变量，必须落成具体种类（返回位 existential 可 skolem）。"""
    id: int


@dataclass(frozen=True)
class Skolem:
    """返回位残余变量 skolem 成的不透明种类（每册内递增、确定性命名）。"""
    name: str


@dataclass(frozen=True)
class SigType:
    """一个符号的真签名：参数种类（可能有多个）＋返回种类（谓词固定 Prop）。

    `binder` 是符号级类型变量表：((负 id, 变量名, 有限域 frozenset|None), …)。"""
    args: tuple
    ret: object
    binder: tuple = ()


class SortTable:
    def __init__(self, sorts: dict[str, dict], registry: dict,
                 subtypes: list[tuple[str, str]] | None = None):
        self.sorts = sorts
        self.registry = registry
        self.subtypes = list(subtypes or [])
        # from → {to…}：只存直接边；coerces 走传递闭包（成环已在装载时拒掉）。
        self._edges: dict[str, set[str]] = {}
        for frm, to in self.subtypes:
            self._edges.setdefault(frm, set()).add(to)

    def get(self, name: str) -> dict | None:
        return self.sorts.get(name)

    def coerces(self, frm: str, to: str) -> bool:
        """`frm` 能否当 `to` 用（单向子类型）。只认在册原子种类；成环已拒载。"""
        if frm == to:
            return False
        if frm not in self.sorts or to not in self.sorts:
            return False
        seen: set[str] = set()
        stack = [frm]
        while stack:
            cur = stack.pop()
            for nxt in self._edges.get(cur, ()):
                if nxt == to:
                    return True
                if nxt not in seen:
                    seen.add(nxt)
                    stack.append(nxt)
        return False

    def is_ordered(self, ty) -> bool:
        return isinstance(ty, Ty) and ty.name in self.sorts and bool(self.sorts[ty.name]["ordered"])

    def is_numeric(self, ty) -> bool:
        return isinstance(ty, Ty) and ty.name in self.sorts and bool(self.sorts[ty.name]["numeric"])

    def lean(self, ty) -> str:
        """种类项 → Lean 类型文本；类型变量或未知种类即硬伤。"""
        if isinstance(ty, Skolem):
            return ty.name
        if isinstance(ty, TyVar):
            raise SortError(f"类型变量 ?{ty.id} 未落定，不能出 Lean 类型")
        if ty.name == "Prop":
            return "Prop"
        if ty.name == "U":
            return "U"
        row = self.sorts.get(ty.name)
        if row is None:
            raise SortError(f"未登记的种类 `{ty.name}`")
        if len(ty.args) != row["params"]:
            raise SortError(f"种类 `{ty.name}` 要 {row['params']} 个参数，给了 {len(ty.args)} 个")
        out = row["lean"]
        for i, arg in enumerate(ty.args):
            rendered = self.lean(arg)
            # 复合类型当参数必须先加括号：List List SRef 会被 Lean 读成 (List List) SRef。
            if " " in rendered or "→" in rendered:
                rendered = f"({rendered})"
            out = out.replace("{%d}" % i, rendered)
        return out


def _check_lean_template(name: str, lean: str, params: int) -> None:
    found = [int(x) for x in re.findall(r"\{(\d+)\}", lean)]
    if params == 0:
        if found or "{" in lean or "}" in lean:
            raise SortError(f"种类 `{name}` params=0，lean 里不该有占位符：{lean!r}")
        return
    if sorted(set(found)) != list(range(params)):
        raise SortError(f"种类 `{name}` 的 lean 占位符应恰为 "
                        f"{['{%d}' % i for i in range(params)]}，实为 {lean!r}")
    if lean.count("{") != len(found) or lean.count("}") != len(found):
        raise SortError(f"种类 `{name}` 的 lean 花括号不成对：{lean!r}")


def load_sorts() -> SortTable:
    """装载 sorts.toml：缺段／越闭集／字段不合法一律拒载（fail-closed）。"""
    if not SORTS.is_file():
        raise SortError(f"缺种类词表 {SORTS.relative_to(ROOT)}（fail-closed，不跳过）")
    try:
        doc = tomllib.loads(SORTS.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise SortError(f"种类词表解析失败：{e}") from e
    extra = set(doc) - {"registry", "sort", "subtype"}
    if extra:
        raise SortError(f"种类词表顶层多了段：{sorted(extra)}（闭集只许 registry／sort／subtype）")
    registry = doc.get("registry")
    if not isinstance(registry, dict):
        raise SortError("缺 [registry] 段（fail-closed，不跳过）")
    extra = set(registry) - REGISTRY_KEYS
    if extra:
        raise SortError(f"[registry] 多了键：{sorted(extra)}（闭集只许 {sorted(REGISTRY_KEYS)}）")
    for key in ("id", "ruling"):
        if not isinstance(registry.get(key), str) or not registry[key].strip():
            raise SortError(f"[registry] 缺 `{key}`（fail-closed，不跳过）")
    rows = doc.get("sort", [])
    if not isinstance(rows, list) or not rows:
        raise SortError("缺 [[sort]] 段或为空（fail-closed，不跳过）")
    sorts: dict[str, dict] = {}
    for i, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise SortError(f"[[sort]] 第 {i} 条不是表")
        missing = SORT_KEYS - set(row)
        if missing:
            raise SortError(f"[[sort]] 第 {i} 条缺字段：{sorted(missing)}")
        extra = set(row) - SORT_KEYS
        if extra:
            raise SortError(f"[[sort]] 第 {i} 条多了字段：{sorted(extra)}（闭集拒载）")
        name = row["name"]
        if not isinstance(name, str) or not SORT_NAME_RE.match(name):
            raise SortError(f"[[sort]] 第 {i} 条 name 不合法：{name!r}（小写字母开头，只许小写字母数字）")
        if name in ("Prop", "U"):
            raise SortError(f"种类名 `{name}` 是 Lean 保留名，不许入册")
        if name in sorts:
            raise SortError(f"种类重名：{name}")
        for key in ("cn", "meaning", "lean"):
            if not isinstance(row[key], str) or not row[key].strip():
                raise SortError(f"种类 `{name}` 的 {key} 为空")
        params = row["params"]
        if not isinstance(params, int) or isinstance(params, bool) or params < 0:
            raise SortError(f"种类 `{name}` 的 params 必须是非负整数：{params!r}")
        for key in ("ordered", "numeric"):
            if not isinstance(row[key], bool):
                raise SortError(f"种类 `{name}` 的 {key} 必须是布尔：{row[key]!r}")
        _check_lean_template(name, row["lean"], params)
        sorts[name] = row
    subtypes = _load_subtypes(doc.get("subtype", []), sorts)
    return SortTable(sorts, registry, subtypes)


def _load_subtypes(rows, sorts: dict[str, dict]) -> list[tuple[str, str]]:
    """装载子类型边：端点在册、不许自环、不许成环（fail-closed）。"""
    if not isinstance(rows, list):
        raise SortError("[[subtype]] 必须是数组")
    subtypes: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for i, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise SortError(f"[[subtype]] 第 {i} 条不是表")
        missing = SUBTYPE_KEYS - set(row)
        if missing:
            raise SortError(f"[[subtype]] 第 {i} 条缺字段：{sorted(missing)}")
        extra = set(row) - SUBTYPE_KEYS
        if extra:
            raise SortError(f"[[subtype]] 第 {i} 条多了字段：{sorted(extra)}（闭集拒载）")
        frm, to = row["from"], row["to"]
        if not isinstance(frm, str) or not isinstance(to, str):
            raise SortError(f"[[subtype]] 第 {i} 条 from／to 必须是字符串")
        for end in (frm, to):
            if end not in sorts:
                raise SortError(f"[[subtype]] 第 {i} 条的端点 `{end}` 不在册种类里")
        if frm == to:
            raise SortError(f"[[subtype]] 第 {i} 条自环：{frm} → {to}")
        if (frm, to) in seen:
            raise SortError(f"[[subtype]] 第 {i} 条重复：{frm} → {to}")
        seen.add((frm, to))
        subtypes.append((frm, to))
    # 成环检测：沿 from→to 走，回到起点即拒（传递闭包由 SortTable.coerces 现算）。
    edges: dict[str, list[str]] = {}
    for frm, to in subtypes:
        edges.setdefault(frm, []).append(to)

    def walk(node: str, path: set[str]) -> None:
        for nxt in edges.get(node, ()):
            if nxt in path:
                raise SortError(f"[[subtype]] 成环：{' → '.join(sorted(path))} → {nxt}")
            walk(nxt, path | {nxt})

    for frm in edges:
        walk(frm, {frm})
    return subtypes


class TypeParser:
    """种类类型串 → Ty/箭头链。参数个数从 sorts.toml 现读，不猜。

    完整泛型（G1）：可选前缀 `∀ α ∈ {claim, id}, β. ` 声明符号级类型变量；
    `_` 是匿名变量（每次出现各造一个新变量）；`*` 语法已废，出现即装载即拒。"""
    def __init__(self, text: str, sorts: SortTable):
        self.text = text
        self.tokens = TYPE_TOKEN.findall(text)
        # 防「看起来解析成功、其实吞了乱字符」：去掉合法记号与空白后必须什么都不剩。
        leftover = TYPE_TOKEN.sub("", text).replace(" ", "").replace("\t", "").replace("\n", "")
        if leftover:
            raise SortError(f"类型串 `{text}` 含不合法字符：{leftover!r}")
        self.i = 0
        self.sorts = sorts
        self.binds: list[tuple[int, str, frozenset | None]] = []
        self.varmap: dict[str, int] = {}
        self._next_var = 0

    def peek(self) -> str | None:
        return self.tokens[self.i] if self.i < len(self.tokens) else None

    def take(self) -> str | None:
        tok = self.peek()
        if tok is not None:
            self.i += 1
        return tok

    def _new_var(self, name: str, bound: frozenset | None) -> TyVar:
        self._next_var += 1
        vid = -self._next_var
        self.binds.append((vid, name, bound))
        if not name.startswith("_"):
            self.varmap[name] = vid
        return TyVar(vid)

    def parse_binder(self) -> None:
        """解析可选 `∀ varbind (',' varbind)* '.'` 前缀。"""
        if self.peek() != "∀":
            return
        self.take()
        while True:
            tok = self.take()
            if tok is None or tok not in GREEK:
                raise SortError(f"类型串 `{self.text}`：`∀` 后要跟小写希腊单字母变量，实得 {tok!r}")
            if tok in self.varmap:
                raise SortError(f"类型串 `{self.text}`：类型变量 `{tok}` 重复绑定")
            bound = None
            if self.peek() == "∈":
                self.take()
                if self.take() != "{":
                    raise SortError(f"类型串 `{self.text}`：`∈` 后要跟 `{{…}}` 有限域")
                entries: set = set()
                while True:
                    ty = self.parse_type()
                    if _contains_tvar(ty):
                        raise SortError(f"类型串 `{self.text}`：有限域里不许写类型变量")
                    if ty == PROP:
                        raise SortError(f"类型串 `{self.text}`：变量域排除 `prop`（命题不是值）")
                    entries.add(ty)
                    nxt = self.take()
                    if nxt == ",":
                        continue
                    if nxt == "}":
                        break
                    raise SortError(f"类型串 `{self.text}`：有限域未闭合（实得 {nxt!r}）")
                bound = frozenset(entries)
            self._new_var(tok, bound)
            sep = self.take()
            if sep == ",":
                continue
            if sep == ".":
                return
            raise SortError(f"类型串 `{self.text}`：变量绑定应以 `,` 或 `.` 结束，实得 {sep!r}")

    def parse_type(self):
        tok = self.take()
        if tok is None:
            raise SortError(f"类型串 `{self.text}` 意外结束")
        if tok == "*":
            # F1 类型真值守卫修复：`set *` 曾用、已废（由 `∀ α` 取代）。
            # 不再保留「参数位糖」——参数位写 `*` 与返回位写 `*` 同罪，一律装载即拒。
            raise SortError(f"类型串 `{self.text}`：`*` 不再受理"
                            "（`set *` 曾是 L1 的历史语法，已被 `∀ α` 取代；"
                            "参数位与返回位都不许写 `*`）")
        if tok == "_":
            # `_` 是匿名变量：每次出现各造一个新变量，零新语义。
            return self._new_var("_hole", None)
        if tok in GREEK:
            if tok not in self.varmap:
                raise SortError(f"类型串 `{self.text}`：类型变量 `{tok}` 未在 `∀` 里绑定")
            return TyVar(self.varmap[tok])
        if tok == "(":
            inside = self.parse_list()
            if len(inside) != 1:
                raise SortError(f"类型串 `{self.text}`：括号里只能是单个种类（箭头写最外层）")
            if self.take() != ")":
                raise SortError(f"类型串 `{self.text}` 缺右括号")
            return inside[0]
        if tok in ("->", ")", "∈", "{", "}", ",", "."):
            raise SortError(f"类型串 `{self.text}` 在 `{tok}` 处缺类型名")
        row = self.sorts.get(tok)
        if row is None:
            raise SortError(f"类型串 `{self.text}` 用了未登记的种类 `{tok}`")
        # 命题种类（sorts.toml 里 lean="Prop" 的原子种类）就是内部 PROP；
        # 不这样认，Ty("prop") 与谓词返回的 PROP 是两个名字，真谓词进不了命题参数位。
        if row["params"] == 0 and row["lean"] == "Prop":
            return PROP
        # `*` 不再受理（parse_type 即拒），构造子参数照常解析。
        args = tuple(self.parse_type() for _ in range(row["params"]))
        return Ty(tok, args)

    def parse_list(self) -> list:
        items = [self.parse_type()]
        while self.peek() == "->":
            self.take()
            items.append(self.parse_type())
        return items

    def parse_all(self) -> list:
        self.parse_binder()
        items = self.parse_list()
        if self.peek() is not None:
            raise SortError(f"类型串 `{self.text}` 还剩记号：{self.tokens[self.i:]}")
        return items

    def binder(self) -> tuple:
        return tuple(self.binds)


def parse_type_list(text: str, sorts: SortTable) -> list:
    return TypeParser(text, sorts).parse_all()


def _contains_tvar(ty) -> bool:
    if isinstance(ty, TyVar):
        return True
    if not isinstance(ty, Ty):
        return False
    return any(_contains_tvar(a) for a in ty.args)


def _collect_tvar_ids(ty) -> set[int]:
    if isinstance(ty, TyVar):
        return {ty.id}
    if not isinstance(ty, Ty):
        return set()
    out: set[int] = set()
    for a in ty.args:
        out |= _collect_tvar_ids(a)
    return out


def _subst_sig(ty, mapping: dict[int, object]):
    """把签名层负 id 变量换成给定项（递归）。"""
    if isinstance(ty, TyVar):
        return mapping.get(ty.id, ty)
    if isinstance(ty, Ty):
        return Ty(ty.name, tuple(_subst_sig(a, mapping) for a in ty.args))
    return ty


def parse_sig_type(row: dict, sorts: SortTable, arity: int, name: str):
    """符号表 type 字段 → SigType。谓词只写参数，返回固定 Prop；函数最后一段是返回。"""
    text = row.get("type", "")
    if isinstance(row.get("arity"), list):
        raise SortError(f"符号 `{name}` 是双读（arity 数组），类型化只支持单读")
    if row.get("kind") == "predicate" and arity == 0:
        # 0 元谓词本身就是一个命题：type 可留空，也可显式填 `prop`
        # （S1 第 18 种类，lean=Prop）。只认 `prop` 这一种，别的一律拒——
        # 豁免是定向下给命题的，不许拿它当万能类型位偷偷改形。
        if not isinstance(text, str) or not text.strip():
            return SigType((), PROP)
        p = TypeParser(text, sorts)
        items = p.parse_all()
        if len(items) != 1 or items[0] != PROP:
            raise SortError(f"0 元谓词 `{name}` 的 type 只许留空或填 `prop`，实为 {text!r}")
        return SigType((), PROP)
    if not isinstance(text, str) or not text.strip():
        return None
    p = TypeParser(text, sorts)
    items = p.parse_all()
    binder = p.binder()
    if row.get("kind") == "predicate":
        if len(items) != arity:
            raise SortError(f"谓词 `{name}` 声明 {arity} 元，type 里给了 {len(items)} 段")
        return SigType(tuple(items), PROP, binder)
    if len(items) != arity + 1:
        raise SortError(f"函数 `{name}` 声明 {arity} 元，type 里应给 {arity + 1} 段"
                        f"（参数＋返回），实给 {len(items)} 段")
    # 返回位禁裸变量（D2）：`α`／`_` 会让调用方自选返回种类；`set β` 这类构造子内部可以。
    if isinstance(items[-1], TyVar):
        raise SortError(f"函数 `{name}` 的返回位是裸类型变量"
                        "（`α`／`_`）——要泛型请泛在参数位或构造子内部（如 `set β`）")
    # prop 不是普通值：0 元符号返回 prop 其实就是命题，kind 该记 predicate。
    # 只卡 0 元这一档（不碰既有带参函数——它们的 function/predicate 错记是另案候裁）。
    if arity == 0 and items[-1] == PROP:
        raise SortError(f"0 元符号 `{name}` 的 kind 是 {row.get('kind')!r}，"
                        f"返回 prop 说明它是命题——kind 应记 predicate（prop 不许当函数的返回）")
    return SigType(tuple(items[:-1]), items[-1], binder)


def load_symbol_types(sig: dict[str, dict], sorts: SortTable) -> dict[str, SigType]:
    """把所有填了 type 的符号解析成真签名；填了却解析不了即拒载。"""
    out: dict[str, SigType] = {}
    for name, rec in sig.items():
        try:
            st = parse_sig_type(rec["row"], sorts, rec["arity"], name)
        except SortError as e:
            raise SortError(f"符号 `{name}` 的 type 不合法：{e}") from e
        if st is not None:
            out[name] = st
    return out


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
                return lean_ident(name), "U"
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
# 二·五、语义档：类型推理（种类层）——只在 --semantic 时走
# ==========================================================================
class Unresolved(Exception):
    """这条公式在语义档里定不了类型：整册退旧译法，逐条进降级账。"""


class BoundViolation(Unresolved):
    """实例化落在 bound 外（或两 bound 交集空）——泛型引入的新错误类，单列。"""


class Residual(Unresolved):
    """推理完还剩非 existential 变量——签名或数据缺一块，硬错，不许 skolem。"""


def walk_ast(node):
    """只读遍历 AST；用来查一条公式用了哪些符号。"""
    yield node
    tag = node[0]
    if tag in ("num", "id"):
        return
    if tag == "call":
        for a in node[2]:
            yield from walk_ast(a)
    elif tag == "tuple":
        for a in node[1]:
            yield from walk_ast(a)
    elif tag == "type":
        yield from walk_ast(node[1])
        yield from walk_ast(node[2])
    elif tag == "bin":
        yield from walk_ast(node[2])
        yield from walk_ast(node[3])
    elif tag == "un":
        yield from walk_ast(node[2])
    elif tag == "quant":
        for _, dom in node[2]:
            if dom is not None:
                yield from walk_ast(dom)
        yield from walk_ast(node[3])


class Inferencer:
    """一条公式的类型推理＋Lean 文本生成。定不了就抛 Unresolved，不猜。"""

    def __init__(self, sig: dict[str, dict], symtypes: dict[str, SigType],
                 sorts: SortTable, fact_id: str,
                 freevars: dict[str, object] | None = None):
        self.sig = sig
        self.symtypes = symtypes
        self.sorts = sorts
        self.fact = fact_id
        self.freevars = freevars if freevars is not None else {}
        self.subst: dict[int, object] = {}
        self.counter = 0
        self.env: dict[str, TyVar] = {}
        self.free: dict[str, TyVar] = {}
        self.free_order: list[str] = []
        self.binder_ty: dict[tuple[int, str], Ty] = {}
        self.used: list[str] = []
        self.binder_seq = 0                  # 展开 ⊆／Σ 时用的新鲜束定名序号（防捕获自由变量）
        self.subset_ty: dict[int, object] = {}   # ⊆ 节点的元素种类，展开成 ∀-包含时要标出来
        self.numeric_vars: set[int] = set()   # 数字字面量留下的「须为 numeric 种类」约束
        self.ordered_vars: set[int] = set()   # 比较算子留下的「须为 ordered 种类」约束
        # 完整泛型（G1）：每个类型变量的有限域（None＝全域，只排除 prop）。
        self.bounds: dict[int, frozenset | None] = {}
        # 每使用点新建的一套变量；只出现在返回位的变量才是 existential（可 skolem）。
        self.existential: set[int] = set()
        self.instantiations: dict[int, list[TyVar]] = {}   # 调用节点 id → 本次新鲜变量
        self.call_symbol: dict[int, str] = {}              # 调用节点 id → 符号名
        self.inst_types: dict[int, list] = {}              # 调用节点 id → 落定后的类型实参
        self.skolems: dict[int, Skolem] = {}
        self.skolem_seq = 0
        self.poly_symbols: set[str] = set()        # 书级：多实例化（发射 {α : Type}）
        self.explicit_symbols: set[str] = set()    # 书级：返回位变量须显式 @ 传类型实参
        # 本公式里发生的 id→content 转换（引用被取值），逐次记账供书级汇总审计。
        self.coercions: list[dict] = []
        # 混排册里真类型片段用 `Coerced.` 前缀，避免与旧译法的 U 侧同名声明打架。
        self.sym_prefix = ""
        # 齐次算子（＝／≠）两侧种类不同、靠 coercion 放行的节点：记下要把哪侧显式转过去。
        # Lean 的 `Eq a b` 先由 a 钉死 α，不会反向插 Coe——不显式写 `coerce_… a` 就判类型不匹配。
        self.eq_coerce: dict[int, tuple[str, str]] = {}

    # —— 类型变量与合一 ——
    def fresh(self, bound: frozenset | None = None) -> TyVar:
        self.counter += 1
        self.bounds[self.counter] = bound
        return TyVar(self.counter)

    def _top_is_prop(self, ty) -> bool:
        return ty == PROP

    def _check_bound(self, var: TyVar, ty, why: str) -> None:
        """变量绑到具体种类项时查有限域：全域只排除 prop；有限域按闭项相等。"""
        bound = self.bounds.get(var.id)
        w = self.walk(ty)
        if isinstance(w, TyVar):
            return
        if self._top_is_prop(w):
            raise BoundViolation(f"{self.fact}: 类型变量 ?{var.id} 的域排除 prop，"
                                 f"实得命题 {why}")
        if bound is not None and w not in bound:
            allowed = "、".join(self.show(t) for t in sorted(bound, key=self.show))
            raise BoundViolation(f"{self.fact}: 类型变量 ?{var.id} 的域是 {{{allowed}}}，"
                                 f"实得 {self.show(w)} {why}")

    def walk(self, ty):
        while isinstance(ty, TyVar) and ty.id in self.subst:
            ty = self.subst[ty.id]
        return ty

    def occurs(self, var: TyVar, ty) -> bool:
        ty = self.walk(ty)
        if isinstance(ty, TyVar):
            return ty.id == var.id
        if not isinstance(ty, Ty):
            return False
        return any(self.occurs(var, a) for a in ty.args)

    def unify(self, a, b, why: str = "", coerce: bool = True):
        a, b = self.walk(a), self.walk(b)
        if isinstance(a, TyVar) and isinstance(b, TyVar) and a.id == b.id:
            return a
        if isinstance(a, TyVar):
            if self.occurs(a, b):
                raise Unresolved(f"{self.fact}: 类型自指 ?{a.id} {why}")
            self._constrain(a, b, why)
            self.subst[a.id] = b
            return b
        if isinstance(b, TyVar):
            if self.occurs(b, a):
                raise Unresolved(f"{self.fact}: 类型自指 ?{b.id} {why}")
            self._constrain(b, a, why)
            self.subst[b.id] = a
            return a
        if a.name != b.name:
            # 子类型单向：实际（a）是期待（b）的子类 → 放行并记账。
            # 只在原子种类、合一最外层生效；构造子内部的元素不自动改写（set id ≠ set content）。
            if (coerce and not a.args and not b.args
                    and self.sorts.coerces(a.name, b.name)):
                self.coercions.append({"fact": self.fact, "from": a.name,
                                       "to": b.name, "why": why})
                return b
            raise Unresolved(f"{self.fact}: 类型对不上 {self.show(a)} vs {self.show(b)} {why}")
        if len(a.args) != len(b.args):
            raise Unresolved(f"{self.fact}: 类型参数个数对不上 {self.show(a)} vs {self.show(b)} {why}")
        for x, y in zip(a.args, b.args):
            self.unify(x, y, why, coerce=False)
        return self.walk(a)

    def _constrain(self, var: TyVar, ty, why: str) -> None:
        """变量绑到另一项时把约束搬过去：
        数字／有序约束随合一传播；有限域绑到具体种类时验，变量合并时取交集。"""
        w = self.walk(ty)
        if isinstance(w, TyVar):
            # 变量合并：domain 取交集（None 视为全域）；数字／有序约束随代表元搬。
            a = self.bounds.get(var.id)
            b = self.bounds.get(w.id)
            if a is None:
                merged = b
            elif b is None:
                merged = a
            else:
                merged = a & b
                if not merged:
                    raise BoundViolation(f"{self.fact}: 两个类型变量的域不相交 {why}")
            self.bounds[w.id] = merged
            self.bounds.pop(var.id, None)
            if var.id in self.numeric_vars:
                self.numeric_vars.add(w.id)
            if var.id in self.ordered_vars:
                self.ordered_vars.add(w.id)
            # existential 标记随代表元搬：返回位残余的 skolem 资格不能因合并丢掉。
            if var.id in self.existential:
                self.existential.add(w.id)
                self.existential.discard(var.id)
            return
        # 变量 → 具体种类项：先查有限域，再查数字／有序约束。
        self._check_bound(var, w, why)
        if var.id in self.numeric_vars and not self.sorts.is_numeric(w):
            raise Unresolved(f"{self.fact}: 该位置要 numeric 种类，实为"
                             f"（{self.show(w)}）{why}")
        if var.id in self.ordered_vars and not self.sorts.is_ordered(w):
            raise Unresolved(f"{self.fact}: 该位置要 ordered 种类，实为"
                             f"（{self.show(w)}）{why}")

    def _require(self, ty, kind: str, op: str) -> None:
        """算子在种类上不可见时不留桩：要么落成合约束的种类，要么整条判不了。"""
        w = self.walk(ty)
        if isinstance(w, TyVar):
            (self.numeric_vars if kind == "numeric" else self.ordered_vars).add(w.id)
            return
        ok = self.sorts.is_numeric(w) if kind == "numeric" else self.sorts.is_ordered(w)
        if not ok:
            raise Unresolved(f"{self.fact}: 算子 `{op}` 的操作数不是 {kind} 种类"
                             f"（{self.show(w)}）")

    def show(self, ty) -> str:
        ty = self.walk(ty)
        if isinstance(ty, Skolem):
            return ty.name
        if isinstance(ty, TyVar):
            return f"?{ty.id}"
        if not ty.args:
            return ty.name
        return ty.name + "(" + ",".join(self.show(a) for a in ty.args) + ")"

    def resolve(self, ty):
        """落定类型项。未落定变量分两种：
        existential（只出现在返回位）→ skolem 成不透明种类；其余 → Residual 硬错。"""
        ty = self.walk(ty)
        if isinstance(ty, Skolem):
            return ty
        if isinstance(ty, TyVar):
            if ty.id in self.existential:
                sk = self.skolems.get(ty.id)
                if sk is None:
                    self.skolem_seq += 1
                    sk = Skolem(f"S_sk_{self.skolem_seq}")
                    self.skolems[ty.id] = sk
                return sk
            raise Residual(f"{self.fact}: 类型变量 ?{ty.id} 未落定")
        return Ty(ty.name, tuple(self.resolve(a) for a in ty.args))

    def instantiate(self, st: SigType, node) -> SigType:
        """每使用点新建一套新鲜变量（继承 bound）；记录本次实例化供发射决策。"""
        mapping: dict[int, object] = {}
        fresh_vars: list[TyVar] = []
        arg_var_ids = {a.id for a in st.args if isinstance(a, TyVar)}
        for arg in st.args:
            arg_var_ids |= _collect_tvar_ids(arg)
        for vid, _vname, bound in st.binder:
            fv = self.fresh(bound)
            mapping[vid] = fv
            fresh_vars.append(fv)
            if vid not in arg_var_ids:
                self.existential.add(fv.id)
        args = tuple(_subst_sig(a, mapping) for a in st.args)
        ret = _subst_sig(st.ret, mapping)
        self.instantiations[id(node)] = fresh_vars
        return SigType(args, ret, ())

    def use(self, name: str) -> None:
        if name not in self.used:
            self.used.append(name)

    def get_var(self, name: str):
        if name in self.env:
            return self.walk(self.env[name])
        if name not in self.free:
            if name in self.freevars:
                # 预登记的自由变量：种类已定，但输出仍是公式的显式参数（不是常量公理）。
                self.free[name] = self.freevars[name]
            else:
                self.free[name] = self.fresh()
            self.free_order.append(name)
        return self.walk(self.free[name])

    # —— 推理 ——
    def infer(self, node):
        tag = node[0]
        if tag == "num":
            # 数字字面量：种类由上下文定（`1` 在计数位是 count、在概率位是 real）；
            # 这里只钉「必须是 numeric 种类」，落定由合一决定，落不定即整条报 Unresolved。
            v = self.fresh()
            self.numeric_vars.add(v.id)
            return self.walk(v)
        if tag == "id":
            name = node[1]
            if name in self.env:
                return self.walk(self.env[name])
            if name in self.symtypes:
                st = self.symtypes[name]
                if st.args:
                    raise Unresolved(f"{self.fact}: `{name}` 是 {len(st.args)} 元符号，裸名出现")
                self.use(name)
                if st.binder:
                    st = self.instantiate(st, node)
                    self.call_symbol[id(node)] = name
                return st.ret
            if name in self.sig:
                raise Unresolved(f"{self.fact}: 符号 `{name}` 没有类型")
            return self.get_var(name)
        if tag == "call":
            name, args = node[1], node[2]
            if name not in self.sig:
                raise SketchError(f"{self.fact}: 符号表缺名 `{name}`（调用点 {len(args)} 元）")
            self.use(name)
            st = self.symtypes.get(name)
            if st is None:
                raise Unresolved(f"{self.fact}: 符号 `{name}` 没有类型")
            if len(args) != len(st.args):
                raise Unresolved(f"{self.fact}: `{name}` 签名 {len(st.args)} 元，调用 {len(args)} 元")
            if st.binder:
                st = self.instantiate(st, node)
                self.call_symbol[id(node)] = name
            for arg, expect in zip(args, st.args):
                self.unify(self.infer(arg), expect, f"（{name} 的实参）")
            return st.ret
        if tag == "tuple":
            items = [self.infer(a) for a in node[1]]
            if not items:
                raise Unresolved(f"{self.fact}: 空元组无法类型化")
            ty = items[-1]
            for it in reversed(items[:-1]):
                ty = Ty("prod", (it, ty))
            return ty
        if tag == "type":
            raise Unresolved(f"{self.fact}: `type` 注记不是 Lean 类型")
        if tag == "un":
            self.unify(self.infer(node[2]), PROP, "（¬ 的操作数）")
            return PROP
        if tag == "quant":
            _, q, binds, body = node
            saved = dict(self.env)
            names = []
            for name, dom in binds:
                if dom is not None:
                    # 有界量词／有界求和（`∀ x ∈ S .`／`Σ x ∈ S .`）：论域必须是集合，
                    # 束定变量取集合的成员种类。译法是真运算（List.Mem／List.foldr），不是桩。
                    elem = self.fresh()
                    self.unify(self.infer(dom), Ty("set", (elem,)),
                               f"（量词 `{q} {name} ∈ …` 的论域必须是集合）")
                    v = elem
                else:
                    v = self.fresh()
                if name in self.env:
                    raise Unresolved(f"{self.fact}: 量词变量 `{name}` 重名遮蔽")
                self.env[name] = v
                names.append((name, v))
            body_ty = self.infer(body)
            if q == "Σ":
                # 求和体必须是 numeric 种类；落不定就进 numeric_vars，由末检兜底（不许默认成计数）。
                self._require(body_ty, "numeric", "Σ")
                ret = body_ty
            else:
                self.unify(body_ty, PROP, "（量词体必须是命题）")
                ret = PROP
            for name, v in names:
                self.binder_ty[(id(node), name)] = self.resolve(v)
            self.env = saved
            return ret
        if tag == "bin":
            return self.infer_bin(node)
        raise Unresolved(f"{self.fact}: 未知节点 {tag}")

    def infer_bin(self, node):
        op, lhs, rhs = node[1], node[2], node[3]
        if op in ("∧", "∨", "→", "⟺"):
            self.unify(self.infer(lhs), PROP, f"（{op} 左侧）")
            self.unify(self.infer(rhs), PROP, f"（{op} 右侧）")
            return PROP
        if op in ("=", "≠"):
            lt, rt = self.infer(lhs), self.infer(rhs)
            before = len(self.coercions)
            self.unify(lt, rt, f"（{op} 两侧）")
            if len(self.coercions) > before:
                c = self.coercions[-1]
                # 合一放行的是「左（实际）升高到右（期待）」；文本侧必须显式写 coerce，
                # 否则 Lean 拿左边钉死 α 后拒收右边（Eq 是齐次的）。
                self.eq_coerce[id(node)] = (c["from"], c["to"])
            return PROP
        if op in ("∈", "∉"):
            left = self.infer(lhs)
            right = self.infer(rhs)
            self.unify(right, Ty("set", (left,)), f"（{op} 右侧应为集合）")
            return PROP
        if op == "⊆":
            left = self.infer(lhs)
            right = self.infer(rhs)
            elem = self.fresh()
            self.unify(left, Ty("set", (elem,)), "（⊆ 左侧应为集合）")
            self.unify(right, Ty("set", (elem,)), "（⊆ 右侧应为集合）")
            self.subset_ty[id(node)] = elem
            return PROP
        if op in ("+", "-", "*", "/", "^"):
            ty = self.unify(self.infer(lhs), self.infer(rhs), f"（{op} 两侧）")
            self._require(ty, "numeric", op)
            return ty
        if op in ("≤", "≥", "<", ">"):
            ty = self.unify(self.infer(lhs), self.infer(rhs), f"（{op} 两侧）")
            self._require(ty, "ordered", op)
            return PROP
        if op == "∪":
            left = self.infer(lhs)
            right = self.infer(rhs)
            elem = self.fresh()
            self.unify(left, Ty("set", (elem,)), "（`∪` 左侧应为集合）")
            self.unify(right, Ty("set", (elem,)), "（`∪` 右侧应为集合）")
            return Ty("set", (elem,))
        if op == "∩":
            # 交集要可判等（List.filter 需要 DecidableEq），本仓核心里不透明种类没有这个实例；
            # 不拿桩冒充——整册退旧译法，逐条进降级账。
            raise Unresolved(f"{self.fact}: 算子 `∩` 要可判等，核心不透明种类无可判等实例"
                             "（本轨不接，留降级）")
        raise Unresolved(f"{self.fact}: 算子 `{op}` 无类型规则")

    def infer_formula(self, ast) -> None:
        self.unify(self.infer(ast), PROP, "（顶层必须是命题）")
        for name in self.free_order:
            self.resolve(self.free[name])
        # 每个使用点的类型实参落定：非 existential 悬空＝Residual 硬错；
        # 只出现在返回位的 existential 才 skolem（D6）。
        for node_id, vars in self.instantiations.items():
            self.inst_types[node_id] = [self.resolve(v) for v in vars]
        # 字面量／算子留下的种类约束必须落定：落不定就是「这条定不了类型」，不许默认成计数。
        for vid in sorted(self.numeric_vars | self.ordered_vars):
            self.resolve(TyVar(vid))

    def sym_ref(self, name: str) -> str:
        """符号引用名：混排册的真类型片段加 `Coerced.` 前缀（束定名／自由变量不加）。"""
        return self.sym_prefix + lean_ident(name)

    def _eq_operand(self, node, text: str) -> str:
        """＝／≠ 左侧：若合一靠 id→content coercion 放行，显式套上转换函数。
        关系是齐次的（`Eq : α → α → Prop`），Lean 不会从右侧反向插 Coe。"""
        edge = self.eq_coerce.get(id(node))
        if edge is None:
            return text
        return f"(coerce_{edge[0]}_{edge[1]} {text})"

    # —— 文本 ——
    def text(self, node) -> str:
        tag = node[0]
        if tag == "num":
            return str(node[1])
        if tag == "id":
            name = node[1]
            if name in self.env or name not in self.symtypes:
                return lean_ident(name)
            return self.sym_ref(name)
        if tag == "call":
            name, args = node[1], node[2]
            parts = [self.text(a) for a in args]
            head = [self.sym_ref(name)]
            tys = self.inst_types.get(id(node))
            if tys and name in self.explicit_symbols:
                # 返回位变量 Lean 无法从实参反推：显式 `@` 传全部类型实参。
                head.append("@" + self.sym_ref(name))
                head = ["@" + self.sym_ref(name)] + [self.sorts.lean(t) for t in tys]
            return "(" + " ".join(head + parts) + ")"
        if tag == "tuple":
            items = [self.text(a) for a in node[1]]
            acc = items[-1]
            for it in reversed(items[:-1]):
                acc = f"(Prod.mk {it} {acc})"
            return acc
        if tag == "un":
            return f"(Not {self.text(node[2])})"
        if tag == "quant":
            _, q, binds, body = node
            inner = self.text(body)
            kw = {"∀": "∀", "∃": "∃"}.get(q)
            for name, dom in reversed(binds):
                ty = self.resolve(self.binder_ty[(id(node), name)])
                tyt = self.sorts.lean(ty)
                idt = lean_ident(name)
                if dom is not None:
                    domt = self.text(dom)
                    if q == "Σ":
                        # 真运算：对集合（List）逐项加总的 foldr，不是桩。
                        acc = self.fresh_binder("acc")
                        inner = (f"(List.foldr (fun {idt} {acc} => {inner} + {acc}) 0 {domt})")
                    elif q == "∀":
                        inner = f"(∀ {idt} : {tyt}, ({idt} ∈ {domt} → {inner}))"
                    else:
                        inner = f"(∃ {idt} : {tyt}, ({idt} ∈ {domt} ∧ {inner}))"
                elif kw is not None:
                    inner = f"({kw} {idt} : {tyt}, {inner})"
                else:
                    raise Unresolved(f"{self.fact}: 无界求和 `Σ {name}` 无文本译法")
            return inner
        if tag == "bin":
            op, lhs, rhs = node[1], node[2], node[3]
            left, right = self.text(lhs), self.text(rhs)
            if op == "∧":
                return f"(And {left} {right})"
            if op == "∨":
                return f"(Or {left} {right})"
            if op == "→":
                return f"({left} → {right})"
            if op == "⟺":
                return f"(Iff {left} {right})"
            if op == "=":
                return f"(Eq {self._eq_operand(node, left)} {right})"
            if op == "≠":
                return f"(Ne {self._eq_operand(node, left)} {right})"
            if op == "∈":
                # 真运算：Lean 核心的 List.Mem（`x ∈ l`），不另立成员关系公理。
                return f"({left} ∈ {right})"
            if op == "∉":
                return f"(¬ ({left} ∈ {right}))"
            if op == "⊆":
                # 真运算：包含展开成 ∀-包含（不建集合论，只用 List.Mem）。
                elem = self.sorts.lean(self.resolve(self.subset_ty[id(node)]))
                v = self.fresh_binder("sub")
                return f"(∀ {v} : {elem}, ({v} ∈ {left} → {v} ∈ {right}))"
            if op in ("+", "-", "*", "/", "^", "≤", "≥", "<", ">"):
                return f"({left} {op} {right})"
            if op == "∪":
                # 真运算：List.append（`++`），不是桩。
                return f"({left} ++ {right})"
            if op == "∩":
                raise Unresolved(f"{self.fact}: 算子 `∩` 本轨不接（要可判等，见 infer_bin）")
            raise Unresolved(f"{self.fact}: 算子 `{op}` 无文本译法")
        raise Unresolved(f"{self.fact}: 节点 {tag} 无文本译法")

    def fresh_binder(self, base: str) -> str:
        """展开 ⊆／Σ 用的束定名：必须不撞自由变量、不撞已用的束定名、不撞符号表，
        否则 Lean 里会捕获（`∀ x, …` 把式子里的自由 x 吃掉）。"""
        while True:
            self.binder_seq += 1
            name = f"{base}{self.binder_seq}"
            if name in self.free or name in self.env or name in self.sig:
                continue
            if any(name == lean_ident(n) for n in self.used):
                continue
            return name

    def free_param_groups(self) -> list[tuple[list[str], Ty]]:
        groups: list[tuple[list[str], Ty]] = []
        for name in self.free_order:
            ty = self.resolve(self.free[name])
            lean_name = lean_ident(name)
            if groups and groups[-1][1] == ty:
                groups[-1][0].append(lean_name)
            else:
                groups.append(([lean_name], ty))
        return groups

    def symbol_insts(self) -> dict[str, list]:
        """本公式里每个泛型符号的实例化元组（按调用序；发射特化／多态用）。"""
        out: dict[str, list] = {}
        for node_id, tys in self.inst_types.items():
            name = self.call_symbol.get(node_id)
            if name:
                out.setdefault(name, []).append(tuple(tys))
        return out

    def skolem_types(self) -> list[str]:
        return [sk.name for sk in self.skolems.values()]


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
        params = (f" ({' '.join(lean_ident(n) for n in f['free'])} : U)"
                  if f["free"] else "")
        line_map[len(lines) + 1] = f["fact_id"]
        lines.append(f"axiom {f['lean']}{params} : {f['prop']}")
    lines.append("")
    return "\n".join(lines), {"facts": facts, "degraded": degraded, "hard": hard,
                              "line_map": line_map, "used": used}


# ==========================================================================
# 三·五、语义档：一本书 → 真类型 Lean 文件（定不了就整册退旧译法）
# ==========================================================================
def _render_ty(ty, sorts: SortTable, repl: dict[int, str]) -> str:
    """渲染种类项：签名层变量按 repl 换成 Lean 文本；Skolem 直接出名。"""
    if isinstance(ty, Skolem):
        return ty.name
    if isinstance(ty, TyVar):
        if ty.id not in repl:
            raise SortError(f"类型变量 ?{ty.id} 未落定，不能出 Lean 类型")
        return repl[ty.id]
    if ty.name in ("Prop", "U"):
        return ty.name
    row = sorts.get(ty.name)
    if row is None:
        raise SortError(f"未登记的种类 `{ty.name}`")
    if len(ty.args) != row["params"]:
        raise SortError(f"种类 `{ty.name}` 要 {row['params']} 个参数，给了 {len(ty.args)} 个")
    out = row["lean"]
    for i, arg in enumerate(ty.args):
        rendered = _render_ty(arg, sorts, repl)
        if " " in rendered or "→" in rendered:
            rendered = f"({rendered})"
        out = out.replace("{%d}" % i, rendered)
    return out


def _lean_sig(st: SigType, sorts: SortTable, insts: list | None = None) -> str:
    """签名 → Lean 函数类型文本（谓词的返回已是 Prop）。

    完整泛型（G1）的两种发射（D9）：
      · 全册只有一种具体实例化（insts 去重后只剩一种）→ 特化，逐字节同今日；
      · 多种或含 skolem → 隐式类型参数 `{α : Type} → …`。
    `∀ α` 是唯一泛型写法（`set *` 糖已废）：这两种发射同此两条路。"""
    if not st.binder:
        return " → ".join(sorts.lean(a) for a in (*st.args, st.ret))

    concrete = None
    if insts:
        seen: list[tuple] = []
        ok = True
        for tup in insts:
            if any(isinstance(t, (TyVar, Skolem)) for t in tup):
                ok = False
                break
            if tup not in seen:
                seen.append(tup)
        if ok and len(seen) == 1:
            concrete = seen[0]
    if concrete is not None:
        repl = {vid: sorts.lean(t)
                for (vid, _name, _bound), t in zip(st.binder, concrete)}
        return " → ".join(_render_ty(a, sorts, repl) for a in (*st.args, st.ret))
    names = [GREEK_ORDER[i] if i < len(GREEK_ORDER) else f"α{i}"
             for i in range(len(st.binder))]
    repl = {vid: name for (vid, _name, _bound), name in zip(st.binder, names)}
    binders = " → ".join(f"{{{n} : Type}}" for n in names)
    return binders + " → " + " → ".join(_render_ty(a, sorts, repl) for a in (*st.args, st.ret))


def _collect_opaque(ty, sorts: SortTable, seen: set[str]) -> None:
    if isinstance(ty, Skolem):
        seen.add(ty.name)
        return
    if not isinstance(ty, Ty):
        return
    if ty.name in ("Prop", "U"):
        return
    row = sorts.get(ty.name)
    if row is None:
        raise SortError(f"未登记的种类 `{ty.name}`")
    if row["params"] == 0 and row["lean"] not in LEAN_BUILTIN:
        seen.add(row["lean"])
    for arg in ty.args:
        _collect_opaque(arg, sorts, seen)


def _book_uses_typed(book: dict, symtypes: dict[str, SigType]) -> bool:
    for rec in book["formulas"]:
        try:
            ast = Parser(tokenize(rec["expression"])).parse()
        except ExprError:
            continue
        for node in walk_ast(ast):
            if node[0] == "call" and node[1] in symtypes:
                return True
            if node[0] == "id" and node[1] in symtypes:
                return True
    return False


def _aggregate_insts(inferred: list, symtypes: dict[str, SigType]):
    """书级发射决策：收集每符号的实例化元组，定特化／多态与显式 `@` 集合。"""
    sym_insts: dict[str, list] = {}
    for _rec, inf, _ast in inferred:
        for name, tuples in inf.symbol_insts().items():
            sym_insts.setdefault(name, []).extend(tuples)
    poly: set[str] = set()
    explicit: set[str] = set()
    for name, tuples in sym_insts.items():
        st = symtypes.get(name)
        if st is None or not st.binder:
            continue
        unresolved = any(isinstance(t, (TyVar, Skolem)) for tup in tuples for t in tup)
        if unresolved or len(set(tuples)) > 1:
            poly.add(name)
        arg_ids: set[int] = set()
        for a in st.args:
            arg_ids |= _collect_tvar_ids(a)
        if name in poly and any(vid not in arg_ids for vid, _n, _b in st.binder):
            explicit.add(name)
    return sym_insts, poly, explicit


def _insert_semantic_note(src: str, note: str) -> str:
    """把语义档说明插进旧译法头注的「目的」行之后；只动注释，不动公理。"""
    trailing = "\n" if src.endswith("\n") else ""
    lines = src.splitlines()
    for i, line in enumerate(lines):
        if "目的：" in line:
            lines.insert(i + 1, "  " + note)
            return "\n".join(lines) + trailing
    return src


def render_book_semantic(book: dict, sig: dict[str, dict],
                         sorts: SortTable, symtypes: dict[str, SigType],
                         lean_rejects: set[str] | None = None,
                         promote: set[str] | None = None,
                         freevars: dict[str, object] | None = None) -> tuple[str, dict]:
    """语义档：先试全册真类型；定不了就退旧译法。
    若某条公式仅靠 id→content coercion 就能定型，则该条混排出真类型（Coerced 命名空间），
    其余公式仍走旧译法；没有 coercion 的书仍整册退旧译法，逐字节与基线相同。

    `lean_rejects`：引擎判为可类型化、但 Lean 试编译拒收的公式（单条回退旧译法）；
    `promote`：显式指定哪几条推理成功的公式出真类型（回退时保住其余真类型公式）。"""
    inferred = []          # (rec, inf, ast)：推理成功、待书级发射决策
    texts = []             # (rec, inf, text, ast)
    errors: list[tuple[str, str]] = []
    bound_errors: list[tuple[str, str]] = []
    residual_errors: list[tuple[str, str]] = []
    used: list[str] = []
    coercions: list[dict] = []

    for rec in book["formulas"]:
        fid = rec["fact_id"]
        if lean_rejects and fid in lean_rejects:
            # 引擎合一放行、Lean 判类型不匹配：本条回退旧译法，不许整册红、也不许静默。
            errors.append((fid, "Lean 拒收（引擎判为可类型化，Lean 判类型不匹配）；按单条回退旧译法"))
            continue
        try:
            ast = Parser(tokenize(rec["expression"])).parse()
        except ExprError as e:
            raise SketchError(f"{fid}: 式子解析不了：{e}")
        fact_freevars = freevars.for_fact(fid) if isinstance(freevars, FreeVarTypes) else freevars
        inf = Inferencer(sig, symtypes, sorts, fid, fact_freevars)
        try:
            inf.infer_formula(ast)
        except BoundViolation as e:
            errors.append((fid, str(e)))
            bound_errors.append((fid, str(e)))
            continue
        except Residual as e:
            errors.append((fid, str(e)))
            residual_errors.append((fid, str(e)))
            continue
        except (Unresolved, SortError) as e:
            errors.append((fid, str(e)))
            continue
        inferred.append((rec, inf, ast))
        coercions.extend(inf.coercions)
        for n in inf.used:
            if n not in used:
                used.append(n)

    # 书级发射决策：全册唯一具体实例化 → 特化；多实例化／skolem → 多态。
    sym_insts, poly_symbols, explicit_symbols = _aggregate_insts(inferred, symtypes)

    # 逐条出文本（此时已知本书哪些符号走多态／哪些要显式 `@`）。
    for rec, inf, ast in inferred:
        inf.poly_symbols = poly_symbols
        inf.explicit_symbols = explicit_symbols
        try:
            text = inf.text(ast)
        except BoundViolation as e:
            errors.append((rec["fact_id"], str(e)))
            bound_errors.append((rec["fact_id"], str(e)))
            continue
        except Residual as e:
            errors.append((rec["fact_id"], str(e)))
            residual_errors.append((rec["fact_id"], str(e)))
            continue
        except (Unresolved, SortError) as e:
            errors.append((rec["fact_id"], str(e)))
            continue
        texts.append((rec, inf, text, ast))

    if errors:
        # 有 coercion 能单独定型的公式：混排上真类型（只升级用了转换的公式，其余仍旧译法），
        # 这样降级数按公式真降；没有 coercion 的书仍走整册旧译法，逐字节不变。
        if promote is not None:
            promoted = [t for t in texts if t[0]["fact_id"] in promote]
        else:
            # 整册 fallback 时只有「靠类型层新能力才定型」的公式进混排：
            # id→content coercion 与泛型实例化都属这类（用 Coerced 命名空间与 U 侧隔离）。
            promoted = [t for t in texts if t[1].coercions or t[1].instantiations]
        if promoted:
            return render_book_mixed(book, sig, sorts, symtypes, texts, promoted,
                                     errors, coercions, freevars,
                                     bound_errors, residual_errors)
        # 整册退旧译法：生成物与关档逐字节同构，只在头注多一行「为什么退」。
        src, meta = render_book(book, sig)
        n = len(meta["degraded"])
        if _book_uses_typed(book, symtypes):
            why = (f"语义档：开；本册有 {len(errors)} 条公式定不了类型"
                   f"（首个：{errors[0][0]}：{errors[0][1]}），整册退旧译法；"
                   f"本册降级 {n} 处（因：语义档定不了类型，回落到旧骨架的桩／过桥／元组降级）。")
            meta["semantic"] = "fallback"
        else:
            why = (f"语义档：开；本册无已定类型符号，沿用旧译法；"
                   f"本册降级 {n} 处（旧译法原账，因：算子／过桥／元组在旧骨架里只有桩）。")
            meta["semantic"] = "legacy"
        meta["semantic_errors"] = [f"{fid}：{msg}" for fid, msg in errors]
        meta["bound_errors"] = [f"{fid}：{msg}" for fid, msg in bound_errors]
        meta["residual_errors"] = [f"{fid}：{msg}" for fid, msg in residual_errors]
        return _insert_semantic_note(src, why), meta

    # 全册类型都定下来了：出真类型文件。
    insts = sym_insts
    skolems: set[str] = set()
    for _rec, inf, _text, _ast in texts:
        skolems.update(inf.skolem_types())
    opaque: set[str] = set(skolems)
    for name in used:
        st = symtypes[name]
        for arg in st.args:
            _collect_opaque(arg, sorts, opaque)
        _collect_opaque(st.ret, sorts, opaque)
    for _rec, inf, _text, _ast in texts:
        for name in inf.free_order:
            _collect_opaque(inf.resolve(inf.free[name]), sorts, opaque)
        for ty in inf.binder_ty.values():
            _collect_opaque(ty, sorts, opaque)
        for tys in inf.inst_types.values():
            for t in tys:
                _collect_opaque(t, sorts, opaque)
    edges: list[tuple[str, str]] = []
    for c in coercions:
        if (c["from"], c["to"]) not in edges:
            edges.append((c["from"], c["to"]))
    for frm, to in edges:
        _collect_opaque(Ty(frm), sorts, opaque)
        _collect_opaque(Ty(to), sorts, opaque)

    lines: list[str] = []
    lines.append("/-")
    lines.append(f"  自动生成：py/lean_sketch.py（勿手改）｜书：{book['name']}｜公式 {len(texts)} 条")
    lines.append("")
    lines.append("  目的：只验类型与元数一致，不证明命题为真；只陈述，不写证明、不放占位。")
    lines.append(f"  语义档：开（core/law/sorts.toml，{len(sorts.sorts)} 种类）"
                 "——符号按种类词表映射成真 Lean 类型。")
    lines.append("  本册降级 0 处（没有定不了的符号；无桩、无过桥、无元组降级）。")
    if coercions:
        cfacts = []
        for c in coercions:
            if c["fact"] not in cfacts:
                cfacts.append(c["fact"])
        lines.append(f"  本册 coercion {len(coercions)} 次（id→content，引用被取值）；"
                     f"用过转换的公式：{'、'.join(cfacts)}。")
    lines.append("")
    lines.append("  类型层零件（真类型，不是桩）：")
    if opaque:
        lines.append(f"    {' '.join(sorted(opaque))} : Type"
                     "  —— sorts.toml 里 params=0 的不透明种类")
    else:
        lines.append("    （无自有不透明种类）")
    lines.append("    （∈／⊆／Σ／∪ 不立公理桩：一律译成 Lean 核心的真运算——")
    lines.append("      ∈ 用 List.Mem，⊆ 展开成 ∀-包含，Σ 用 List.foldr，∪ 用 List.append；")
    lines.append("      ∩ 要可判等、核心不透明种类没有该实例，本轨不接，遇即整册退旧译法。）")
    lines.append("")
    lines.append("  译法：call→套用；id→变量；num→Nat 字面量；∧∨¬⟺＝≠→And/Or/Not/Iff/Eq/Ne；")
    lines.append("        →→Lean 箭头；∈→List.Mem；⊆→∀-包含；≤≥+-*/^→真运算；元组→Prod.mk；")
    lines.append("        Σ→List.foldr；∪→List.append；有界量词→∀/∃＋成员前提；")
    lines.append("        ∀∃→∀/∃ x : 真类型。")
    lines.append("-/")
    lines.append("")
    lines.append("set_option autoImplicit false")
    lines.append("")
    lines.append("-- ── 类型层零件（core/law/sorts.toml）─────────────────────────")
    for t in sorted(opaque):
        lines.append(f"axiom {t} : Type")
    for frm, to in edges:
        lf, lt = sorts.lean(Ty(frm)), sorts.lean(Ty(to))
        lines.append(f"axiom coerce_{frm}_{to} : {lf} → {lt}")
        lines.append(f"noncomputable instance : Coe {lf} {lt} := ⟨coerce_{frm}_{to}⟩")
    lines.append("")
    lines.append("-- ── 符号表（core/law/signature.toml）：按 type 字段出真类型 ──")
    for name in sorted(used):
        ln = lean_ident(name)
        ty = _lean_sig(symtypes[name], sorts, insts.get(name))
        tag = f"  -- 原 {name}" if ln != name else ""
        lines.append(f"axiom {ln} : {ty}{tag}")
    lines.append("")
    lines.append("-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────")
    facts: list[dict] = []
    line_map: dict[int, str] = {}
    for rec, inf, text, _ast in texts:
        fid = rec["fact_id"]
        lines.append("")
        lines.append(f"-- [{fid}] {rec.get('semantic_label', '')}")
        lines.append(f"--   原文：{rec['expression']}")
        params = ""
        for names, ty in inf.free_param_groups():
            params += f" ({' '.join(names)} : {sorts.lean(ty)})"
        line_map[len(lines) + 1] = fid
        lines.append(f"axiom {axiom_name(fid)}{params} : {text}")
        facts.append({"fact_id": fid, "label": rec.get("semantic_label", ""),
                      "expr": rec["expression"], "lean": axiom_name(fid),
                      "prop": text, "free": list(inf.free_order), "notes": []})
    lines.append("")
    skolem_names = sorted({s for _r, inf, _t, _a in texts
                           for s in inf.skolem_types()})
    return "\n".join(lines), {"facts": facts, "degraded": [], "hard": [],
                              "line_map": line_map, "used": used,
                              "semantic": "typed_skolem" if skolem_names else "typed",
                              "coercions": coercions,
                              "skolems": skolem_names,
                              "bound_errors": [], "residual_errors": []}


def render_book_mixed(book: dict, sig: dict[str, dict], sorts: SortTable,
                      symtypes: dict[str, SigType], texts: list, promoted: list,
                      errors: list[tuple[str, str]], coercions: list[dict],
                      freevars: dict[str, object] | None = None,
                      bound_errors: list[tuple[str, str]] | None = None,
                      residual_errors: list[tuple[str, str]] | None = None) -> tuple[str, dict]:
    """混排：整册仍 fallback，但**用了 coercion 且已定型的公式**出真类型；
    其余公式仍走旧译法。真类型符号住 `Coerced` 命名空间，与旧译法的 U 侧同名声明隔离。
    降级账只计仍走旧译法的公式——被 coercion 提升的公式不再占桩。"""
    promoted_ids = {rec["fact_id"] for rec, _inf, _text, _ast in promoted}
    old: dict[str, tuple[dict, Translator]] = {}
    used_old: list[str] = []
    stubs: set[str] = set()
    degraded: list[str] = []
    for rec in book["formulas"]:
        fid = rec["fact_id"]
        if fid in promoted_ids:
            continue
        tr = Translator(sig, fid)
        try:
            ast = Parser(tokenize(rec["expression"])).parse()
            text, sort = tr.tr(ast, {})
            if text is None:
                prop = "True"
                tr.note("整条公式只剩注记节点，退成 `True`")
            else:
                prop = tr.to_prop(text, sort)
        except ExprError as e:
            raise SketchError(f"{fid}: 式子解析不了：{e}")
        old[fid] = ({"fact_id": fid, "label": rec.get("semantic_label", ""),
                     "expr": rec["expression"], "lean": axiom_name(fid),
                     "prop": prop, "free": list(tr.free), "notes": list(tr.notes)}, tr)
        for n in tr.used:
            if n not in used_old:
                used_old.append(n)
        stubs |= tr.stubs
        degraded += [f"{fid}：{n}" for n in tr.rewrites]

    # 真类型片段：先把符号引用切到 Coerced 命名空间，再取文本。
    typed_infos = []
    used_typed: list[str] = []
    insts: dict[str, list] = {}
    opaque: set[str] = set()
    edges: list[tuple[str, str]] = []
    for rec, inf, _text, ast in promoted:
        inf.sym_prefix = "Coerced."
        typed_infos.append((rec, inf, inf.text(ast)))
        for n in inf.used:
            if n not in used_typed:
                used_typed.append(n)
        for wname, wtys in inf.symbol_insts().items():
            insts.setdefault(wname, []).extend(wtys)
        for name in inf.used:
            st = symtypes[name]
            for arg in st.args:
                _collect_opaque(arg, sorts, opaque)
            _collect_opaque(st.ret, sorts, opaque)
        for name in inf.free_order:
            _collect_opaque(inf.resolve(inf.free[name]), sorts, opaque)
        for ty in inf.binder_ty.values():
            _collect_opaque(ty, sorts, opaque)
        for tys in inf.inst_types.values():
            for t in tys:
                _collect_opaque(t, sorts, opaque)
        for c in inf.coercions:
            if (c["from"], c["to"]) not in edges:
                edges.append((c["from"], c["to"]))
    for frm, to in edges:
        _collect_opaque(Ty(frm), sorts, opaque)
        _collect_opaque(Ty(to), sorts, opaque)

    cfacts: list[str] = []
    for c in coercions:
        if c["fact"] not in cfacts:
            cfacts.append(c["fact"])

    lines: list[str] = []
    lines.append("/-")
    lines.append(f"  自动生成：py/lean_sketch.py（勿手改）｜书：{book['name']}｜公式 {len(book['formulas'])} 条")
    lines.append("")
    lines.append("  目的：只验类型与元数一致，不证明命题为真；只陈述，不写证明、不放占位。")
    lines.append(f"  语义档：开（core/law/sorts.toml，{len(sorts.sorts)} 种类）；本册整册仍 fallback"
                 f"（{len(errors)} 条公式定不了类型）。")
    coercing = {c["fact"] for c in coercions if c["fact"] in promoted_ids}
    lines.append(f"  混排：{len(promoted)} 条公式出真类型"
                 f"（其中 {len(coercing)} 条经 id→content coercion），"
                 f"其符号住 `Coerced` 命名空间；其余公式仍走旧译法（U 侧同名符号不混排）。")
    if cfacts:
        lines.append(f"  本册 coercion {len(coercions)} 次；用过转换的公式：{'、'.join(cfacts)}。")
    else:
        lines.append("  本册 coercion 0 次（没有引用被取值的公式）。")
    lines.append(f"  本册降级 {len(degraded)} 处（只计仍走旧译法的公式，逐条注释在公理上方）：")
    for d in degraded:
        lines.append(f"    · {d}")
    lines.append("")
    lines.append("  骨架零件（旧译法侧，只保类型，不表达语义）：")
    lines.append("    U : Type｜Mem Subset : U → U → Prop｜uNum Pair boolOf uBool｜uAdd…uGt")
    lines.append("-/")
    lines.append("")
    lines.append("set_option autoImplicit false")
    lines.append("")
    lines.append("-- ── 骨架零件（旧译法侧）────────────────────────────────────")
    for name, ty in CORE_STUBS:
        lines.append(f"axiom {name} : {ty}")
    for name in STUB_ORDER:
        if name in stubs:
            lines.append(f"axiom {name} : {STUB_SIG[name]}")
    lines.append("")
    lines.append("-- ── 旧译法符号表（U 侧）───────────────────────────────────")
    for name in sorted(used_old):
        row = sig[name]
        ln = lean_ident(name)
        tag = f"  -- 原 {name}" if ln != name else ""
        lines.append(f"axiom {ln} : {symbol_type(row)}{tag}")
    lines.append("")
    lines.append("-- ── 真类型零件（core/law/sorts.toml）──────────────────────")
    for t in sorted(opaque):
        lines.append(f"axiom {t} : Type")
    for frm, to in edges:
        lf, lt = sorts.lean(Ty(frm)), sorts.lean(Ty(to))
        lines.append(f"axiom coerce_{frm}_{to} : {lf} → {lt}")
        lines.append(f"noncomputable instance : Coe {lf} {lt} := ⟨coerce_{frm}_{to}⟩")
    lines.append("")
    lines.append("-- ── 真类型符号（Coerced 命名空间，与 U 侧隔离）─────────────")
    lines.append("namespace Coerced")
    for name in sorted(used_typed):
        ln = lean_ident(name)
        tag = f"  -- 原 {name}" if ln != name else ""
        lines.append(f"axiom {ln} : {_lean_sig(symtypes[name], sorts, insts.get(name))}{tag}")
    lines.append("end Coerced")
    lines.append("")
    lines.append("-- ── 公式库存：每条一条公理，只陈述不证明 ──────────────────")
    facts: list[dict] = []
    line_map: dict[int, str] = {}
    for rec in book["formulas"]:
        fid = rec["fact_id"]
        lines.append("")
        if fid in promoted_ids:
            _rec, inf, ttext = next(t for t in typed_infos if t[0]["fact_id"] == fid)
            via = "（真类型，经 coercion）" if inf.coercions else "（真类型）"
            lines.append(f"-- [{fid}] {rec.get('semantic_label', '')}{via}")
            lines.append(f"--   原文：{rec['expression']}")
            for c in inf.coercions:
                lines.append(f"--   注：coercion {c['from']}→{c['to']}{c['why']}")
            params = ""
            for names, ty in inf.free_param_groups():
                params += f" ({' '.join(names)} : {sorts.lean(ty)})"
            line_map[len(lines) + 1] = fid
            lines.append(f"axiom {axiom_name(fid)}{params} : {ttext}")
            facts.append({"fact_id": fid, "label": rec.get("semantic_label", ""),
                          "expr": rec["expression"], "lean": axiom_name(fid),
                          "prop": ttext, "free": list(inf.free_order), "notes": []})
        else:
            f, tr = old[fid]
            lines.append(f"-- [{fid}] {f['label']}")
            lines.append(f"--   原文：{f['expr']}")
            for n in f["notes"]:
                lines.append(f"--   注：{n}")
            params = (f" ({' '.join(lean_ident(n) for n in f['free'])} : U)"
                      if f["free"] else "")
            line_map[len(lines) + 1] = fid
            lines.append(f"axiom {f['lean']}{params} : {f['prop']}")
            facts.append(f)
    lines.append("")
    return "\n".join(lines), {"facts": facts, "degraded": degraded, "hard": [],
                              "line_map": line_map, "used": used_old,
                              "semantic": "fallback", "mixed": True,
                              "mixed_formulas": sorted(promoted_ids),
                              "coercions": coercions,
                              "skolems": sorted({s for _r, inf, _t, _a in promoted
                                                 for s in inf.skolem_types()}),
                              "bound_errors": [f"{fid}：{msg}" for fid, msg in (bound_errors or [])],
                              "residual_errors": [f"{fid}：{msg}" for fid, msg in (residual_errors or [])],
                              "semantic_errors": [f"{fid}：{msg}" for fid, msg in errors]}


def _insert_engine_disagreement(src: str, fids: list[str]) -> str:
    """头注写「引擎/Lean 判定不一致 N 条」——零条也写，让分歧永远可见（不许假装没事）。"""
    trailing = "\n" if src.endswith("\n") else ""
    listing = "、".join(fids) if fids else "无"
    note = (f"  引擎/Lean 判定不一致 {len(fids)} 条（{listing}）："
            "引擎判为可类型化、Lean 试编译拒收的公式已按单条回退旧译法。")
    lines = src.splitlines()
    for i, line in enumerate(lines):
        if "语义档：" in line:
            lines.insert(i + 1, note)
            return "\n".join(lines) + trailing
    return src


def render_semantic_checked(book: dict, sig: dict[str, dict], sorts: SortTable,
                            symtypes: dict[str, SigType], binary: str,
                            freevars: dict[str, object] | None = None) -> tuple[str, dict, dict]:
    """语义档渲染＋Lean 试编译：单条公式被 Lean 拒收即回退旧译法，逐条计数留痕。

    规则（不许改口径）：
      · 只有「引擎判为可类型化、Lean 判类型不匹配」的公式才回退；归不到具体公式的错误
        一律不回退，保持红（不许把错误吞掉）。
      · 回退不改任何类型检查：仍在 `Coerced` 命名空间里的公式必须被 Lean 真接受才留下。
      · 每轮重渲后重跑 Lean；连续无进展即停（剩下的红如实上报）。
    返回 (src, meta, lean 结果)；meta["engine_disagreement"] 为回退过的 fact_id 列表。"""
    demoted: list[tuple[str, str]] = []
    rejects: set[str] = set()
    promote: set[str] | None = None
    path = OUT / f"{book['name']}.lean"

    src, meta = render_book_semantic(book, sig, sorts, symtypes, freevars=freevars)
    for _ in range(len(book["formulas"]) + 1):
        path.write_text(src, encoding="utf-8")
        res = run_lean(binary, path, book, meta["line_map"])
        if res["exit"] == 0:
            break
        if meta.get("semantic") == "typed":
            eligible = {f["fact_id"] for f in meta["facts"]}
        else:
            eligible = set(meta.get("mixed_formulas") or [])
        fresh: list[str] = []
        for e in res["errors"]:
            if ": error" not in e["message"]:
                continue
            fid = e["fact_id"]
            if fid and fid in eligible and fid not in rejects and fid not in fresh:
                fresh.append(fid)
        if not fresh:
            break                       # 归不到具体公式：不回退、保持红（不许吞掉）
        if promote is None:
            promote = set(eligible)
        for fid in fresh:
            msg = next(e["message"] for e in res["errors"] if e["fact_id"] == fid)
            demoted.append((fid, msg))
            rejects.add(fid)
        promote = {f for f in promote if f not in rejects}
        src, meta = render_book_semantic(book, sig, sorts, symtypes,
                                         lean_rejects=rejects, promote=promote,
                                         freevars=freevars)

    meta["engine_disagreement"] = [fid for fid, _ in demoted]
    meta["engine_disagreement_notes"] = [f"{fid}：{msg}" for fid, msg in demoted]
    patched = _insert_engine_disagreement(src, meta["engine_disagreement"])
    if patched != src:
        # 头注插了一行：行号映射同步下移，末轮跑红的归因仍准。
        meta["line_map"] = {k + 1: v for k, v in meta["line_map"].items()}
        src = patched
    path.write_text(src, encoding="utf-8")
    res = run_lean(binary, path, book, meta["line_map"])
    return src, meta, res



# ==========================================================================
# 三·六、类型层负例自证（闸可杀，不自证）——坏式必须红、好式必须绿
# ==========================================================================
# 每次跑都跑（不传 --semantic 也跑）：pre-commit 调 `lean_sketch --all --semantic`，本段随之进 CI。
# 坏式＝故意让种类对不上（集合位给计数、命题位给计数），必须判不了（整册退旧译法）；
# 好式＝把 ∈／⊆／Σ／∪／有界量词四条真运算各写一次，另加 `st_holds(st_idv)`（id→content
# 单向 coercion 正例），必须判得了，且 Lean 真接受；坏式另加「content 传 id 位」反向负例。
SELFTEST_SIG = [
    ("st_set", "function", 1, "id -> set claim"),
    ("st_cnt", "function", 1, "id -> count"),
    ("st_prop", "predicate", 1, "id"),
    ("st_onclaim", "predicate", 1, "claim"),
    ("st_num", "function", 1, "id -> real"),
    ("st_ids", "meta", 0, "set claim"),
    ("st_ids2", "meta", 0, "set id"),
    ("st_zero", "predicate", 0, "prop"),
    # 完整泛型自证件：有界变量、无界集合变量、返回位只出现变量的 skolem 正例。
    # F1 起 `set *` 语法已废，泛型只此一条路（`∀ α`）。
    ("st_bound", "predicate", 1, "∀ α ∈ {claim}. α"),
    ("st_gclaim", "meta", 0, "claim"),
    ("st_countg", "function", 1, "∀ α. set α -> count"),
    ("st_declg", "predicate", 1, "∀ α. set α"),
    ("st_retid", "function", 1, "∀ β ∈ {claim, id}. id -> set β"),
    # 子类型正负例：st_holds 吃 content；st_idv 是 id；st_want_id 吃 id；st_contentv 是 content。
    ("st_holds", "predicate", 1, "content"),
    ("st_idv", "meta", 0, "id"),
    ("st_want_id", "predicate", 1, "id"),
    ("st_contentv", "meta", 0, "content"),
]
SELFTEST_GOOD = [
    "st_set(a) ⊆ st_set(b)",
    "∀ c ∈ st_set(a) . st_onclaim(c)",
    "st_num(a) = (Σ c ∈ st_set(a) . 1)",
    "st_set(a) ∪ st_set(b) = st_set(c)",
    "st_cnt(a) ≥ 0",
    "x ∈ st_set(a)",
    "st_zero",
    "st_holds(st_idv)",      # 期待 content、实得 id → 放行并记 coercion
    "st_countg(st_set(a)) ≥ 0",   # 显式泛型第一种实例化（set claim）
    "st_countg(st_ids2) ≥ 0",     # N6：同一泛型符号第二种实例化（set id）→ 多态发射
    "st_declg(st_set(a))",        # 泛型谓词吃任意元素集合 → 放行
    "st_bound(st_gclaim)",        # 有界泛型吃域内实参 → 放行
]
SELFTEST_BAD = [
    ("集合位给了计数", "st_cnt(a) ⊆ st_set(b)"),
    ("命题与计数比大小", "st_prop(a) = st_cnt(b)"),
    ("交集本轨不接", "st_set(a) ∩ st_set(b) = st_set(c)"),
    ("内容当引用（期待 id、实得 content）", "st_want_id(st_contentv)"),
    ("泛型 count 收到数字", "st_countg(42) ≥ 0"),
    ("泛型 count 收到 id（非集合）", "st_countg(st_idv) ≥ 0"),
    ("泛型 declared 收到单个 content（非集合）", "st_declg(st_contentv)"),
    ("N3 有界泛型吃域外实参（content ∉ {claim}）", "st_bound(st_contentv)"),
    ("N7 元素种类无人定的 count → residual 硬错", "st_countg(a) ≥ 0"),
]


def _selftest_sig(sorts: SortTable) -> tuple[dict, dict]:
    sig: dict[str, dict] = {}
    for name, kind, arity, text in SELFTEST_SIG:
        row = {"name": name, "kind": kind, "arity": arity, "type": text,
               "status": "stable", "term": "selftest"}
        sig[name] = {"kind": kind, "arity": arity, "multi": False, "row": row}
    return sig, load_symbol_types(sig, sorts)


def _selftest_compile(src: str) -> str | None:
    """好式必须被 Lean 真吃掉；返回 None 表示过，返回文本表示红因。"""
    binary, why = lean_path()
    if binary is None:
        return f"没有 lean（{why}）"
    import tempfile
    OUT.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix="_selftest_", suffix=".lean", dir=str(OUT))
    try:
        Path(name).write_text(src, encoding="utf-8")
        p = subprocess.run([binary, name], capture_output=True, text=True,
                           timeout=TIMEOUT, cwd=str(OUT),
                           env={**os.environ,
                                "PATH": str(Path(binary).parent) + ":" + os.environ.get("PATH", "")})
        if p.returncode != 0:
            return ((p.stdout + p.stderr).strip().splitlines() or ["lean 非零退出"])[0][:200]
        return None
    finally:
        Path(name).unlink(missing_ok=True)


def selftest_type_layer() -> list[str]:
    """返回问题清单；空即自证过。任何一条不过 → 整个门判红（不许静默）。"""
    problems: list[str] = []
    try:
        sorts = load_sorts()
    except SortError as e:
        return [f"种类词表装载失败：{e}"]
    sig, symtypes = _selftest_sig(sorts)

    good = {"name": "_selftest_good",
            "formulas": [{"fact_id": f"_ST-G{i}", "expression": e,
                          "semantic_label": "自证正例"} for i, e in enumerate(SELFTEST_GOOD, 1)]}
    try:
        src, meta = render_book_semantic(good, sig, sorts, symtypes)
    except (SketchError, SortError) as e:
        return [f"正例整套译不了：{e}"]
    if meta.get("semantic") != "typed":
        problems.append("正例（∈／⊆／Σ／∪／有界量词各一）没定成真类型——"
                        f"{meta.get('semantic_errors', ['?'])[0]}")
    else:
        red = _selftest_compile(src)
        if red:
            problems.append(f"正例过了类型推理但 Lean 不收：{red}")
        if not meta.get("coercions"):
            problems.append("正例 `st_holds(st_idv)` 没记 coercion（id→content 应放行并记账）")
        # N6：同册两种实例化必须发多态，不许特化成任何一边。
        if "{α : Type}" not in src:
            problems.append("N6 没被杀：多实例化未出现 `{α : Type}`")
        if "axiom st_countg : List" in src:
            problems.append("N6 没被杀：多实例化的 st_countg 被特化了")

    # 子类型装载即验：自环／成环／端点不在册必须拒（方向数据不许坏）。
    for why, rows in [
        ("自环", [{"from": "id", "to": "id"}]),
        ("成环", [{"from": "id", "to": "content"}, {"from": "content", "to": "id"}]),
        ("端点不在册", [{"from": "id", "to": "nope"}]),
    ]:
        try:
            _load_subtypes(rows, sorts.sorts)
            problems.append(f"子类型坏数据没被拒（{why}）")
        except SortError:
            pass

    for why, expr in SELFTEST_BAD:
        bad = {"name": "_selftest_bad",
               "formulas": [{"fact_id": "_ST-X1", "expression": expr,
                             "semantic_label": "自证负例"}]}
        try:
            _src, meta = render_book_semantic(bad, sig, sorts, symtypes)
        except (SketchError, SortError):
            continue          # 硬拒也算红（杀掉即合格）
        if meta.get("semantic") != "fallback":
            problems.append(f"负例没被杀（{why}）：{expr}")
        if why.startswith("N3") and not meta.get("bound_errors"):
            problems.append(f"N3 分类不对：应进 bound_errors，实为 {meta.get('semantic_errors')}")
        if why.startswith("N7") and not meta.get("residual_errors"):
            problems.append(f"N7 分类不对：应进 residual_errors，实为 {meta.get('semantic_errors')}")

    # 返回位只出现变量的 existential 残余必须 skolem（正例），发射含 `S_sk_` 与显式 `@`。
    sk = {"name": "_selftest_skolem",
          "formulas": [{"fact_id": "_ST-SK1", "expression": "st_declg(st_retid(st_idv))",
                        "semantic_label": "skolem 正例"}]}
    try:
        ssrc, smeta = render_book_semantic(sk, sig, sorts, symtypes)
    except (SketchError, SortError) as e:
        problems.append(f"skolem 正例译不了：{e}")
    else:
        if not smeta.get("skolems"):
            problems.append("skolem 正例没记 skolem（返回位残余变量应 skolem）")
        if "S_sk_" not in ssrc or "(@st_retid" not in ssrc:
            problems.append("skolem 正例发射不对：应出现 `S_sk_` 与显式 `@st_retid`")
        red = _selftest_compile(ssrc)
        if red:
            problems.append(f"skolem 正例 Lean 不收：{red}")

    # prop 豁免是定向下给 0 元谓词的：0 元函数填 prop 必须拒（防 prop 成万能位）。
    bad_fn = {"name": "st_zero_fn", "kind": "function", "arity": 0,
              "type": "prop", "status": "stable", "term": "selftest"}
    try:
        parse_sig_type(bad_fn, sorts, 0, "st_zero_fn")
        problems.append("负例没被杀：0 元函数填 type=prop 应拒（prop 不是万能位）")
    except SortError:
        pass
    # 反面：0 元谓词留空与填 prop 必须同签（都是 () → Prop）。
    blank_pred = {"name": "st_zero_blank", "kind": "predicate", "arity": 0,
                  "type": "", "status": "stable", "term": "selftest"}
    try:
        st = parse_sig_type(blank_pred, sorts, 0, "st_zero_blank")
        if st != SigType((), PROP):
            problems.append(f"0 元谓词留空的签名不是 () → Prop：{st}")
    except SortError as e:
        problems.append(f"0 元谓词留空被拒（应放过）：{e}")
    # 泛型宿主／通配的装载面负例：裸变量返回、未绑定变量、`*`（已废）各种写法必须装载即拒。
    for why, text, kind, arity in [
        ("N4 返回位裸变量", "∀ α. α -> α", "function", 1),
        ("N5 未绑定的类型变量", "set γ -> count", "function", 1),
        ("返回位写 *（规格限制一，恢复守卫）", "set * -> set *", "function", 1),
        ("参数位写 *（糖已废，同罪）", "set * -> count", "function", 1),
        ("裸用 *", "* -> count", "function", 1),
        ("prod 里写 *", "prod * content -> count", "function", 1),
        ("嵌在更深层 set 里", "set (set *) -> count", "function", 1),
        ("有限域里写 prop", "∀ α ∈ {prop}. α", "predicate", 1),
    ]:
        bad = {"name": "st_bad_wild", "kind": kind, "arity": arity,
               "type": text, "status": "stable", "term": "selftest"}
        try:
            parse_sig_type(bad, sorts, arity, "st_bad_wild")
            problems.append(f"泛型装载负例没被杀：{why}（{text}）")
        except SortError:
            pass
    # 正例：泛型主路径 `∀ α` 必须照常装载（`*` 移除后这条是唯一泛型写法）。
    good_g = {"name": "st_good_generic", "kind": "function", "arity": 1,
              "type": "∀ α. set α -> count", "status": "stable", "term": "selftest"}
    try:
        st = parse_sig_type(good_g, sorts, 1, "st_good_generic")
        ok = (len(st.binder) == 1 and st.binder[0][2] is None
              and len(st.args) == 1 and st.args[0].name == "set"
              and isinstance(st.args[0].args[0], TyVar)
              and st.args[0].args[0].id == st.binder[0][0]
              and st.ret == Ty("count"))
        if not ok:
            problems.append(f"泛型 `∀ α. set α -> count` 装载结果不对：{st}")
    except SortError as e:
        problems.append(f"泛型正例 `∀ α. set α -> count` 被拒（应放过）：{e}")
    return problems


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
    semantic = "--semantic" in argv
    books_arg: list[str] = []
    do_all = "--all" in argv
    rest = list(argv)
    while rest:
        a = rest.pop(0)
        if a == "--book":
            if not rest:
                return emit("usage", "--book 后要跟书名", 2)
            books_arg.append(rest.pop(0))
        elif a in ("--all", "--keep", "--clean", "--verbose", "--semantic"):
            continue
        else:
            return emit("usage", f"不认识的参数 {a}（--all │ --book <name> │ --keep │ --clean │ --verbose │ --semantic）", 2)
    if not do_all and not books_arg:
        print("  用法：python3 py/lean_sketch.py --all │ --book <name> │ [--verbose] [--clean] [--semantic]")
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
    sorts = None
    symtypes: dict[str, SigType] = {}
    freevars: dict[str, object] = {}
    if semantic:
        try:
            sorts = load_sorts()
            symtypes = load_symbol_types(sig, sorts)
            freevars = load_free_var_types(sorts)
        except SortError as e:
            print(f"  [RED] {e}")
            return emit("reject", {"semantic": True, "reason": str(e)}, 1)
    binary, why = lean_path()
    if binary is None:
        print(f"  [RED] {why}")
        return emit("reject", {"lean": None, "reason": why}, 1)
    version = lean_version(binary)
    print(f"  Lean：{version}")
    print(f"  lean：{binary}｜符号表 {len(sig)} 行｜书 {len(picked)} 本")
    if semantic:
        print(f"  语义档：开｜种类 {len(sorts.sorts)}｜已定类型符号 {len(symtypes)}"
              f"｜未定类型符号 {len(sig) - len(symtypes)}")
    print("  口径：只验类型与元数一致，不证明命题为真（只陈述、无证明、无 sorry）")

    OUT.mkdir(parents=True, exist_ok=True)

    st = selftest_type_layer()
    if st:
        for p in st:
            print(f"  [SELFTEST RED] {p}")
        return emit("reject", {"selftest": st}, 1)
    print(f"  [SELFTEST] 通过：坏式 {len(SELFTEST_BAD)} 条＋装载负例 8 条全被杀（含集合位给计数、"
          "泛型收非集合、返回位/参数位/裸用/其它构造子写 *）、好式（∈／⊆／Σ／∪／有界量词"
          "＋id→content coercion＋∀ α）Lean 真接受")

    report: dict[str, dict] = {}
    reds: list[dict] = []
    total_start = time.perf_counter()

    for book in picked:
        res = None
        try:
            if semantic:
                # 真类型渲染＋Lean 试编译：单条被 Lean 拒收即回退旧译法并留痕。
                src, meta, res = render_semantic_checked(book, sig, sorts,
                                                         symtypes, binary, freevars)
            else:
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
        if res is None:
            res = run_lean(binary, path, book, meta["line_map"])
        green = res["exit"] == 0
        mark = "PASS" if green else "FAIL"
        n_lines = len(src.splitlines())
        sem_tag = f"｜语义 {meta.get('semantic')}" if semantic else ""
        print(f"  [{mark}] {book['name']}｜公式 {len(meta['facts'])}｜降级 {len(meta['degraded'])}"
              f"{sem_tag}｜{n_lines} 行｜{res['seconds']}s｜exit {res['exit']}")
        if not green:
            reds.extend(res["errors"])
            for e in res["errors"][:3]:
                tag = f"{e['fact_id']}" if e["fact_id"] else "?"
                print(f"        ← {e['where']} 公式 {tag}：{e['message']}")
            for ln in res["output"][:5]:
                print(f"        | {ln}")
        entry = {"exit": res["exit"], "formulas": len(meta["facts"]),
                 "degraded": len(meta["degraded"]), "lines": n_lines,
                 "seconds": res["seconds"], "red": len(res["errors"]),
                 "file": str(path.relative_to(ROOT))}
        if semantic:
            entry["semantic"] = meta.get("semantic")
            entry["engine_disagreement"] = list(meta.get("engine_disagreement") or [])
            cfacts = []
            for c in meta.get("coercions", []):
                if c["fact"] not in cfacts:
                    cfacts.append(c["fact"])
            entry["coercions"] = len(meta.get("coercions", []))
            entry["coercion_facts"] = cfacts
        report[book["name"]] = entry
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
    if semantic:
        detail["semantic"] = True
        detail["sorts"] = len(sorts.sorts)
        detail["typed_symbols"] = len(symtypes)
        detail["typed_books"] = sorted(n for n, r in report.items()
                                       if r.get("semantic") == "typed")
        detail["fallback_books"] = sorted(n for n, r in report.items()
                                          if r.get("semantic") == "fallback")
        detail["legacy_books"] = sorted(n for n, r in report.items()
                                        if r.get("semantic") == "legacy")
        detail["coercions"] = sum(r.get("coercions", 0) for r in report.values())
        detail["coercion_formulas"] = {n: r.get("coercion_facts", [])
                                       for n, r in report.items()
                                       if r.get("coercion_facts")}
        detail["engine_disagreement"] = [
            {"book": n, "fact_id": fid}
            for n, r in report.items() for fid in r.get("engine_disagreement", [])]
        detail["engine_disagreement_count"] = len(detail["engine_disagreement"])
        dis = detail["engine_disagreement"]
        desc = "、".join(f"{d['book']}/{d['fact_id']}" for d in dis) if dis else "无"
        print(f"  引擎/Lean 判定不一致 {len(dis)} 条（{desc}）")
    return emit("ok" if not reds else "reject", detail, 0 if not reds else 1)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

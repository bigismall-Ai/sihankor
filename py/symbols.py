#!/usr/bin/env python3
"""符号表门禁（symbols）——扫公式抽符号、算派生面、与声明面对表。

用法：
    python3 py/symbols.py                        # 跑门禁＋重写派生面
    python3 py/symbols.py --list                 # 列符号与四查状态
    python3 py/symbols.py --draft <path> [--force]  # 起草声明面（机器出稿，不覆盖既有件）
退出码：0＝全绿（可有黄）；1＝有红；2＝用法错。
stdout 末行输出单行 JSON。

每次跑的动作：
  扫 core/mathematical-model/*.toml 的公式 → 解析（复用 tide_poc 的 tokenize/Parser，
  不重写解析器）→ 抽符号（名字、类、各元数、出现次数、左侧出现位）→ 与
  core/law/signature.toml 对表 → 写 generated/model/symbols.tsv（派生面，勿手改）。

四查：
  1. 式子里用了、表里没有 → 红；
  2. 同一个名字的参数个数与表里申报的对不上（含「式子用了两种元数、表里只记一种」）→ 红；
  3. status=stable 的行 type/term 必须填（proposed 行允许空，不拿未定类型判对错）→ 红；
  4. 表里有、公式里没用 → 黄（只报不红）。

取词口径（机械判据，不是裁定）：
  · 符号＝被套用的名字（call 头）、布尔位出现的名字、或元语言记号（META）；
  · 纯项位裸名按变量/对象实参处理，不入册（另在 detail 里报数）；
  · arity＝调用点参数个数；同名多读时声明面可写数组并注「双读候裁」。
"""
from __future__ import annotations

import json
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = Path(__file__).resolve().parent
MODEL = ROOT / "core" / "mathematical-model"
LAW = ROOT / "core" / "law"
SIG = LAW / "signature.toml"
TERMS = LAW / "terms.toml"
OUT = ROOT / "generated" / "model" / "symbols.tsv"

sys.path.insert(0, str(PY))
from tide_poc import ExprError, Parser, tokenize  # noqa: E402  解析器只此一份

TOOL = "symbols"
KINDS = ("predicate", "function", "meta", "unknown")
STATUSES = ("proposed", "stable")
BOOL_OPS = {"∧", "∨", "→", "⟺"}
NAME_RE = re.compile(r"^[A-Za-zΑ-Ωα-ω][A-Za-zΑ-Ωα-ω0-9_'.]*$")

# 元语言记号：模型书符号约定里声明过的写法，不是公式定义的符号。
# 只在公式里真的出现过时才入表（表外无人用的不登记）。
META = {
    "In": "元语言记号：输入口（符号约定声明）",
    "Out": "元语言记号：输出口（符号约定声明）",
    "F": "元语言记号：域／公式（符号约定声明，同名两义候裁）",
    "Raw": "元语言记号：未加工输出（符号约定声明）",
    "nil": "元语言记号：空输入（符号约定声明）",
    "id": "元语言记号：单位态射（符号约定声明）",
    "I": "论域记号：基础件集合",
    "D": "论域记号：设备集合",
    "L": "论域记号：账本",
    "G": "论域记号：依赖图",
    "G_imp": "论域记号：实现族的图",
    "G_orch": "论域记号：编排族的图",
    "G_prov": "论域记号：血缘族的图",
    "L0": "论域记号：账本前态",
    "L1": "论域记号：账本后态",
    "M": "论域记号：材料断言集",
    "Reach": "论域记号：可达集",
    "Registry": "论域记号：在册全集",
}


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


# ==========================================================================
# 一、扫公式、抽符号
# ==========================================================================
def load_formulas() -> list[tuple[str, str]]:
    rows: list[tuple[str, str]] = []
    for path in sorted(MODEL.glob("*.toml")):
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
        for f in doc.get("formula", []):
            rows.append((f["fact_id"], f["expression"]))
    return rows


def _rec() -> dict:
    return {"count": 0, "arities": set(), "bool": False, "bare_term": 0}


def _same_head(node, name: str) -> bool:
    """右式本身就是同名套用（如 hash(a) = hash(b)）：那是等式，不是定义。"""
    return node[0] == "call" and node[1] == name


def _def_site(node, fact: str, defs: dict[str, list[str]], top: bool = True) -> None:
    """记「左侧出现位」：顶层合取树里的 =/⟺，左式是该名套用（实参全互异裸名）或裸名，
    且右式不是同名套用（等式不算定义）。只认顶层合取，是因为量词体／蕴含结论里的等式是断言，不是定义。"""
    tag = node[0]
    if top and tag == "bin" and node[1] in ("=", "⟺"):
        lhs, rhs = node[2], node[3]
        name = None
        if lhs[0] == "id":
            name = lhs[1]
        elif lhs[0] == "call":
            args = lhs[2]
            names = [a[1] for a in args if a[0] == "id"]
            if len(names) == len(args) and len(set(names)) == len(names):
                name = lhs[1]
        if name and not _same_head(rhs, name):
            bucket = defs.setdefault(name, [])
            if fact not in bucket:
                bucket.append(fact)
    child_top = top and tag == "bin" and node[1] == "∧"
    for child in _children(node):
        _def_site(child, fact, defs, child_top)


def _children(node):
    tag = node[0]
    if tag in ("num",):
        return ()
    if tag == "id":
        return ()
    if tag == "call":
        return tuple(node[2])
    if tag == "tuple":
        return tuple(node[1])
    if tag == "type":
        return (node[1], node[2])
    if tag == "bin":
        return (node[2], node[3])
    if tag == "un":
        return (node[2],)
    if tag == "quant":
        doms = tuple(d for _, d in node[2] if d is not None)
        return doms + (node[3],)
    return ()


def _walk(node, pos: str, env: frozenset[str], obs: dict[str, dict]) -> None:
    tag = node[0]
    if tag == "num":
        return
    if tag == "id":
        name = node[1]
        if name in env:
            return                                   # 量词束定变量，不是符号
        rec = obs.setdefault(name, _rec())
        rec["count"] += 1
        if pos == "bool":
            rec["bool"] = True
        else:
            rec["bare_term"] += 1
        return
    if tag == "call":
        rec = obs.setdefault(node[1], _rec())
        rec["count"] += 1
        rec["arities"].add(len(node[2]))
        if pos == "bool":
            rec["bool"] = True
        for a in node[2]:
            _walk(a, "term", env, obs)
        return
    if tag == "tuple":
        for a in node[1]:
            _walk(a, "term", env, obs)
        return
    if tag == "type":
        _walk(node[1], "term", env, obs)
        _walk(node[2], "term", env, obs)
        return
    if tag == "bin":
        inner = "bool" if node[1] in BOOL_OPS else "term"
        _walk(node[2], inner, env, obs)
        _walk(node[3], inner, env, obs)
        return
    if tag == "un":
        _walk(node[2], "bool", env, obs)
        return
    if tag == "quant":
        env2 = set(env)
        for name, dom in node[2]:
            if dom is not None:
                _walk(dom, "term", env, obs)
            env2.add(name)
        _walk(node[3], "bool", frozenset(env2), obs)
        return
    raise ExprError(f"unknown node {tag}")


def observe(formulas: list[tuple[str, str]]) -> tuple[dict[str, dict], dict[str, dict], list[str]]:
    """返回 (符号表, 未入册的纯项位裸名, 解析错误)。"""
    obs: dict[str, dict] = {}
    defs: dict[str, list[str]] = {}
    errors: list[str] = []
    for fact, expr in formulas:
        try:
            ast = Parser(tokenize(expr)).parse()
        except ExprError as e:
            errors.append(f"{fact} 解析不了：{e}")
            continue
        _walk(ast, "bool", frozenset(), obs)
        _def_site(ast, fact, defs)

    symbols: dict[str, dict] = {}
    variables: dict[str, dict] = {}
    for name, rec in obs.items():
        if not (name in META or rec["bool"] or rec["arities"]):
            variables[name] = rec
            continue
        kind = "meta" if name in META else ("predicate" if rec["bool"] else "function")
        arities = sorted(rec["arities"]) if rec["arities"] else [0]
        symbols[name] = {
            "name": name,
            "kind": kind,
            "arities": arities,
            "count": rec["count"],
            "defined_in": defs.get(name, []),
            "bare_term": rec["bare_term"],
        }
    return symbols, variables, errors


# ==========================================================================
# 二、声明面与派生面
# ==========================================================================
def load_signature() -> tuple[list[dict], list[str]]:
    if not SIG.is_file():
        return [], [f"缺声明面 {SIG.relative_to(ROOT)}（fail-closed，不跳过）"]
    try:
        doc = tomllib.loads(SIG.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        return [], [f"声明面解析失败：{e}"]
    rows = doc.get("symbol", [])
    if not rows:
        return [], ["声明面为空（fail-closed，不跳过）"]
    return rows, []


def load_term_ids() -> tuple[set[str], dict[str, str], list[str]]:
    """返回 (id 集, 名字→id 提示, 错误)。提示用来发现「可挂未挂」。"""
    if not TERMS.is_file():
        return set(), {}, [f"缺词册 {TERMS.relative_to(ROOT)}（fail-closed，不跳过）"]
    try:
        doc = tomllib.loads(TERMS.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        return set(), {}, [f"词册解析失败：{e}"]
    ids = {r["id"] for r in doc.get("term", []) if "id" in r}
    hint = {tid: tid for tid in ids}
    for r in doc.get("term", []):
        for a in r.get("aliases", []):
            hint.setdefault(a, r["id"])
    return ids, hint, []


def arity_of(row: dict):
    """把声明面的 arity 统一成列表；不合法返回 None。"""
    a = row.get("arity")
    vals = a if isinstance(a, list) else [a]
    if not vals or any(not isinstance(v, int) or isinstance(v, bool) or v < 0 for v in vals):
        return None
    return sorted(vals)


def render_tsv(symbols: dict[str, dict]) -> str:
    lines = ["name\tkind\tarity\tcount\tdefined_in"]
    for name in sorted(symbols):
        s = symbols[name]
        lines.append("\t".join([name, s["kind"], "/".join(map(str, s["arities"])),
                                str(s["count"]), ",".join(s["defined_in"])]))
    return "\n".join(lines) + "\n"


def note_for(s: dict) -> str:
    if s["kind"] == "meta":
        parts = [META[s["name"]]]
        if s["defined_in"]:
            parts.append("左侧出现位：" + "、".join(s["defined_in"]))
        if len(s["arities"]) > 1:
            parts.append("同名双读（" + "／".join(map(str, s["arities"])) + " 元），候裁")
        return "；".join(parts) + "。"
    parts = ["布尔位出现，按谓词记" if s["kind"] == "predicate" else "项位被套用，按函数记"]
    if len(s["arities"]) > 1:
        parts.append("同名双读（" + "／".join(map(str, s["arities"])) + " 元），候裁")
    if s["defined_in"]:
        parts.append("左侧出现位：" + "、".join(s["defined_in"]))
    else:
        parts.append("无左侧出现位（原始符号，定义候裁）")
    if s["bare_term"]:
        parts.append(f"另有裸名引用 {s['bare_term']} 处（按值引用，不计元数）")
    return "；".join(parts) + "。"


def render_draft(symbols: dict[str, dict], hint: dict[str, str]) -> str:
    lines = [
        "# 符号表（signature）——第一版，机器起草，待用户裁。",
        "# 来源：core/mathematical-model/*.toml 的公式，由 py/symbols.py 抽语法树得出。",
        "# kind／arity／defined_in 是机械派生量；手改即与派生面对不上（generated/model/symbols.tsv）。",
        "# type 一律空：本版不编造类型；status 全 proposed，未裁前门禁不拿类型判对错。",
        "",
    ]
    for name in sorted(symbols):
        s = symbols[name]
        arity = (str(s["arities"][0]) if len(s["arities"]) == 1
                 else "[" + ", ".join(map(str, s["arities"])) + "]")
        lines += [
            "[[symbol]]",
            f'name = "{name}"',
            f'kind = "{s["kind"]}"',
            f"arity = {arity}",
            f'defined_in = "{",".join(s["defined_in"])}"',
            'status = "proposed"',
            'type = ""',
            f'term = "{hint.get(name, "")}"',
            f'note = "{note_for(s)}"',
            "",
        ]
    return "\n".join(lines)


# ==========================================================================
# 三、对表四查
# ==========================================================================
def main(argv: list[str]) -> int:
    listing = "--list" in argv
    draft_path = None
    force = "--force" in argv
    rest = [a for a in argv if a not in ("--list", "--force")]
    if rest:
        if rest[0] != "--draft" or len(rest) != 2:
            return emit("usage", "symbols.py [--list] | --draft <path> [--force]", 2)
        draft_path = Path(rest[1])

    formulas = load_formulas()
    symbols, variables, parse_errors = observe(formulas)
    facts = {fid for fid, _ in formulas}
    rows, problems = load_signature()
    term_ids, term_hint, term_problems = load_term_ids()
    problems += parse_errors + term_problems

    if draft_path is not None:
        if draft_path.exists() and not force:
            return emit("reject", f"{draft_path} 已存在（起草不覆盖；要覆盖加 --force）", 1)
        draft_path.parent.mkdir(parents=True, exist_ok=True)
        draft_path.write_text(render_draft(symbols, term_hint), encoding="utf-8")
        print(f"  已起草 {draft_path}：符号 {len(symbols)} 条（type 全空、status 全 proposed）")
        return emit("ok", {"draft": str(draft_path), "symbols": len(symbols)}, 0)

    table: dict[str, dict] = {}
    for row in rows:
        name = row.get("name")
        if not isinstance(name, str) or not NAME_RE.match(name):
            problems.append(f"行名不合法：{name!r}")
            continue
        if name in table:
            problems.append(f"表里重名：{name}")
            continue
        table[name] = row
        kind, status = row.get("kind"), row.get("status")
        if kind not in KINDS:
            problems.append(f"{name} 的 kind 越界：{kind!r}（只许 {'/'.join(KINDS)}）")
        if status not in STATUSES:
            problems.append(f"{name} 的 status 越界：{status!r}（只许 {'/'.join(STATUSES)}）")
        if arity_of(row) is None:
            problems.append(f"{name} 的 arity 不合法：{row.get('arity')!r}（非负整数或整数数组）")
        defined = row.get("defined_in", "")
        if not isinstance(defined, str):
            problems.append(f"{name} 的 defined_in 必须是字符串")
            defined = ""
        for fact in [d.strip() for d in defined.split(",") if d.strip()]:
            if fact not in facts:
                problems.append(f"{name} 的 defined_in 指向不在册公式：{fact}")
        for field in ("type", "term"):
            if not isinstance(row.get(field, ""), str):
                problems.append(f"{name} 的 {field} 必须是字符串")
        term = row.get("term", "")
        if isinstance(term, str) and term and term not in term_ids:
            problems.append(f"{name} 的 term 指向不在册词条：{term}")
        if status == "stable":
            for field in ("type", "term"):
                if not row.get(field):
                    problems.append(f"{name} 已 stable，{field} 必须填（未定就不许标 stable）")
        role = row.get("role")
        if role not in ("defined", "meta", "primitive", "undefined"):
            problems.append(f"{name} 的 role 缺失或越界：{role!r}")

    yellows: list[str] = []
    missing = sorted(set(symbols) - set(table))
    if missing:
        problems.append(f"式子里用了、表里没有：{'、'.join(missing)}")

    arity_bad, double = [], []
    for name in sorted(set(symbols) & set(table)):
        declared = arity_of(table[name])
        if declared is None:
            continue
        observed = symbols[name]["arities"]
        if observed != declared:
            arity_bad.append(f"{name}（式子 {'/'.join(map(str, observed))} 元，表里 "
                             f"{'/'.join(map(str, declared))} 元）")
        elif len(declared) > 1:
            double.append(f"{name} 同名双读 {'/'.join(map(str, declared))}（一名一义，拆开再入表）")
    if arity_bad:
        problems.append(f"同名参数个数对不上：{'；'.join(arity_bad)}")

    # 零元符号以裸名出现（如 count(ebb.all)）也算用到：变量表里出现过即可。
    zero_ary = {n for n, row in table.items() if arity_of(row) == [0]}
    used_bare = zero_ary & set(variables)
    unused = sorted(set(table) - set(symbols) - used_bare)
    if unused:
        yellows.append(f"表里有、公式里没用：{'、'.join(unused)}")
    problems += double

    for name in sorted(set(symbols) & set(table)):
        kind = table[name].get("kind")
        if kind in KINDS and kind != "meta" and kind != symbols[name]["kind"]:
            yellows.append(f"{name} 表里记 {kind}，机械判读 {symbols[name]['kind']}（候裁）")
        term = table[name].get("term", "")
        if isinstance(term, str) and not term and name in term_hint:
            yellows.append(f"{name} 可挂词册 {term_hint[name]}，term 尚空（候裁）")

    if listing:
        for name in sorted(symbols):
            s = symbols[name]
            row = table.get(name, {})
            print(f"  {name:<14} {s['kind']:<9} {('/'.join(map(str, s['arities']))):<4} "
                  f"{s['count']:>2} 次  term={row.get('term', '') or '—'}"
                  f"{'  [YELLOW]' if name in unused or len(s['arities']) > 1 else ''}")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(render_tsv(symbols), encoding="utf-8")

    from collections import Counter
    roles = Counter(row.get("role") for row in table.values())
    print(f"  公式 {len(formulas)}｜符号 {len(symbols)}｜表行 {len(table)}｜"
          f"变量不入册 {len(variables)}｜双读 {len(double)}｜黄 {len(yellows)}")
    print(f"  角色：已定义 {roles.get('defined', 0)}｜本原 {roles.get('primitive', 0)}｜"
          f"元语言 {roles.get('meta', 0)}｜待定义 {roles.get('undefined', 0)}")
    for p in problems:
        print(f"  [RED] {p}")
    for y in yellows:
        print(f"  [YELLOW] {y}")

    detail = {"formulas": len(formulas), "symbols": len(symbols), "rows": len(table),
              "variables": len(variables), "missing_in_table": missing,
              "arity_conflict": len(arity_bad), "unused_rows": unused,
              "roles": dict(Counter(row.get("role") for row in table.values())),
              "double_read": len(double), "yellows": len(yellows),
              "tsv": str(OUT.relative_to(ROOT)), "problems": problems}
    return emit("ok" if not problems else "reject", detail, 0 if not problems else 1)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

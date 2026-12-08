#!/usr/bin/env python3
"""组件构成见证设备（witness）——拿有限赋值把公式算一遍，跟夹具的期望对表。

用法：
    python3 witness.py                       # 跑见证夹具目录（witness_fixtures 键）全部夹具
    python3 witness.py --fact ONT-10          # 只跑一条公式的夹具
    python3 witness.py --list                # 只列公式与夹具，不算
    python3 witness.py --selftest            # 把每条期望取反，断言必须红
    python3 witness.py --fixture <file>      # 只跑一本夹具
    python3 witness.py --model-dir <dir>     # 换一本模型书（变异对照用）
退出码：0＝全绿；1＝有红；2＝用法错。

做法（不另立语义）：
  1. 表达式从模型书按 fact_id 读出，用 tide_poc 的 tokenizer/Parser 解析成 AST；
  2. AST 只在夹具给出的有限赋值上求值：变量靠量词域枚举，函数／谓词靠解释表
     逐项查（缺项即红，绝不默认成真——默认真会让夹具自己骗自己）；
  3. 求值结果必须是布尔值，跟夹具 expected 比；不一致即红。

夹具 schema（见证夹具目录（witness_fixtures 键）的 *.toml，默认整目录；入库通道按公式写一本 INT-xx.toml）：
    [[case]]
    id = "C10-01"            # 夹具名，全局唯一
    fact = "ONT-10"          # 见证哪条公式
    expected = true          # 这条赋值下公式应为真还是假
    note = "人话：这条赋值说的是什么"
    [case.assign]            # 自由变量逐条赋值（公式里的 c 就是它；没赋即红）
    c = "c1"
    [case.domains]           # 量词域（有限枚举；量词无域即红，不许隐式全域）
    e = ["E1", "E2"]
    [[case.fn]]              # 解释表：谓词／函数逐项给值
    name = "comp"
    args = ["c1"]            # 实参逐字（按值的规范文本比对）
    value = true             # 布尔、字符串、数字，或字符串数组（集合）

变异对照（实测过，见本批提交信息）：
    把 ONT-10 的 ∧ 改成 ∨，见证必须红。可复现步骤（不动正本）：
        cp -r <模型书目录（core_mathematical_model 键）> /tmp/mut
        sed -i '' 's/plan(c) ∧ param(c)/plan(c) ∨ param(c)/' /tmp/mut/layer-boundary.toml
        python3 witness.py --model-dir /tmp/mut     # 期望：exit 1，缺验收／缺参数两条红
"""
from __future__ import annotations

import json
import re
import sys
import tomllib
from fractions import Fraction
from functools import lru_cache
from pathlib import Path

from boot import repo_root, paths as _paths  # noqa: E402  唯一 bootstrap

ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)
sys.path.insert(0, str(PATHS.get("toolkit_devices")))
import tide_poc as tp  # noqa: E402  复用同一套 tokenizer／Parser／canonical

TOOL = "witness"
MODEL_DIR = PATHS.get("core_mathematical_model")
WITNESS_DIR = PATHS.get("witness_fixtures")
FIXTURE = WITNESS_DIR / "comp.toml"   # --fixture 的单本默认；整目录见 load_cases_all


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


class EvalError(Exception):
    """夹具不足或值类型不对：一律红，不猜。"""


# ==========================================================================
# 一、读模型书与夹具
# ==========================================================================
def load_formulas(model_dir: Path) -> dict[str, dict]:
    """按 fact_id 取表达式；读法直接借用 tide_poc 的加载器（同一条规矩）。"""
    old = tp.MODEL_DIR
    tp.MODEL_DIR = model_dir
    try:
        recs = tp.load_records()
    finally:
        tp.MODEL_DIR = old
    return {r["fact_id"]: r for r in recs}


@lru_cache(maxsize=1)
def load_constants() -> dict[str, object]:
    """读 signature.toml 的 0 元常量真实值；带 value 的非 0 元符号即拒载。"""
    path = PATHS.join("core_law", "signature.toml")
    with open(path, "rb") as f:
        doc = tomllib.load(f)
    out: dict[str, object] = {}
    for row in doc.get("symbol", []):
        if "value" not in row:
            continue
        if row.get("arity") != 0:
            raise EvalError(f"常量 {row.get('name')} 带 value 但 arity 不是 0")
        out[row["name"]] = row["value"]
    return out


def validate_case_constants(case: dict, constants: dict[str, object]) -> None:
    """常量不是自由参数：异值换绑在夹具装载阶段即拒；同值冗余赋值兼容旧夹具。"""
    for name, value in case.get("assign", {}).items():
        if name in constants and key(value) != key(constants[name]):
            raise EvalError(f"常量不可换绑：{name} 固定为 {constants[name]!r}，夹具却赋 {value!r}")


def load_cases(path: Path, constants: dict[str, object] | None = None) -> list[dict]:
    if not path.is_file():
        raise EvalError(f"夹具不存在：{path}")
    if constants is None:
        constants = load_constants()
    with open(path, "rb") as f:
        doc = tomllib.load(f)
    cases = doc.get("case", [])
    if not cases:
        raise EvalError(f"夹具为空：{path}")
    seen = set()
    for c in cases:
        for key in ("id", "fact", "expected"):
            if key not in c:
                raise EvalError(f"夹具缺字段 {key}：{c}")
        if not isinstance(c["expected"], bool):
            raise EvalError(f"夹具 {c['id']} 的 expected 不是布尔值")
        validate_case_constants(c, constants)
        if c["id"] in seen:
            raise EvalError(f"夹具 id 重名：{c['id']}")
        seen.add(c["id"])
    return cases


def load_cases_all(directory: Path) -> list[dict]:
    """默认面：整目录逐本读；夹具 id 跨文件也不许重名（覆盖门禁同一条规矩）。"""
    files = sorted(directory.glob("*.toml"))
    if not files:
        raise EvalError(f"夹具目录为空：{directory}")
    cases: list[dict] = []
    owner: dict[str, str] = {}
    constants = load_constants()
    for path in files:
        for c in load_cases(path, constants):
            if c["id"] in owner:
                raise EvalError(f"夹具 id 跨文件重名：{c['id']}（{owner[c['id']]} 与 {path.name}）")
            owner[c["id"]] = path.name
            cases.append(c)
    return cases


def load_claims(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    with open(path, "rb") as f:
        return tomllib.load(f).get("claim", [])


# ==========================================================================
# 二、求值：AST × 有限赋值 → 布尔
# ==========================================================================
def key(v) -> str:
    """解释表的实参键：按值的结构规范文本比对，类型混不得。

    列表与元组按同一种结构记（TOML 只有数组，公式里的元组必须能对上）；
    逐项递归，长度与次序都进键——顺序不同即不同值。
    有理数（v2 语法）：整数形打整数、分数打 a/b（既约、分母为正）。
    """
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, Fraction):
        return str(v.numerator) if v.denominator == 1 else f"{v.numerator}/{v.denominator}"
    if isinstance(v, (str, int, float)):
        return str(v)
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(key(x) for x in v) + "]"
    raise EvalError(f"解释表不支持这种实参：{v!r}")


RAT_BOUND = 1 << 40   # v2 有理纪律：|分子|／分母 ≤ 2^40（先堵双核整型溢出）


def _rat_ok(r: Fraction, where: str):
    """有理结果过界即红（闭集，不产 ∞／静默截断）；整数形归一为 int（键与等值同构）。"""
    if abs(r.numerator) > RAT_BOUND or r.denominator > RAT_BOUND:
        raise EvalError(f"{where} 越界（有理纪律 |分子|／分母 ≤ 2^40）：{r}")
    return int(r) if r.denominator == 1 else r


def as_rat(v, where: str) -> Fraction:
    """算术操作数（v2 精确有理）：int／Fraction 直收；字符串收 n｜a/b｜d.dd 三形
    （十进制按精确分数脱糖）；布尔与浮点一律拒——全程无浮点是双核字节同源的桩。"""
    if isinstance(v, bool):
        raise EvalError(f"{where} 是布尔不是数：{v!r}")
    if isinstance(v, Fraction):
        return v
    if isinstance(v, int):
        return Fraction(v)
    if isinstance(v, str):
        s = v.strip()
        if re.fullmatch(r"-?\d+", s):
            if abs(int(s)) > RAT_BOUND:
                raise EvalError(f"{where} 字面量越界（≤ 2^40）：{s}")
            return Fraction(int(s))
        if re.fullmatch(r"-?\d+/-?\d+", s):
            num, den = int(s.split("/")[0]), int(s.split("/")[-1])
            if den == 0:
                raise EvalError(f"{where} 分母为零：{s}")
            return _rat_ok(Fraction(num, den), where)
        if re.fullmatch(r"-?\d+\.\d+", s):
            return _rat_ok(Fraction(s), where)
    raise EvalError(f"{where} 不是有理数：{v!r}")


def as_num(v, where: str):
    """算术操作数：只收数字；布尔、字符串、集合一律报错，不静默转型。"""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise EvalError(f"{where} 不是数字：{v!r}")
    return v


def eval_num(text: str):
    """数字字面量（v2 精确有理）：整数读 int（界内），小数精确脱糖 Fraction——全程无浮点。"""
    if text.isdigit():
        v = int(text)
        if v > RAT_BOUND:
            raise EvalError(f"字面量越界（≤ 2^40）：{text}")
        return v
    return _rat_ok(Fraction(text), "小数字面量")


def as_bool(v, where: str) -> bool:
    if not isinstance(v, bool):
        raise EvalError(f"{where} 不是布尔值：{v!r}")
    return v


def as_coll(v, where: str):
    if isinstance(v, (list, tuple)):
        return list(v)
    raise EvalError(f"{where} 不是有限集合：{v!r}")


def ev(n, asg: dict, fns: dict, domains: dict):
    k = n[0]
    if k == "num":
        return eval_num(n[1])
    if k == "id":
        if n[1] not in asg:
            raise EvalError(f"自由变量未赋值：{n[1]}")
        return asg[n[1]]
    if k == "call":
        args = tuple(key(ev(a, asg, fns, domains)) for a in n[2])
        if (n[1], args) not in fns:
            raise EvalError(f"解释表缺项：{n[1]}({', '.join(args)})")
        return fns[(n[1], args)]
    if k == "tuple":
        return tuple(ev(a, asg, fns, domains) for a in n[1])
    if k == "type":
        # 类型标注求值时不参与布尔判定：声明位（裸名／套用）按注释处理，记真；
        # 但若标注裹住的是可求布尔式（合取、比较、量词），照常求值——
        # 否则整条公式会被一条类型注释吞成恒真。
        if n[1][0] in ("bin", "un", "quant"):
            return ev(n[1], asg, fns, domains)
        return True
    if k == "un":
        return not as_bool(ev(n[2], asg, fns, domains), "¬ 的操作数")
    if k == "quant":
        return ev_quant(n, asg, fns, domains)
    if k == "bin":
        op = n[1]
        if op in ("∧", "∨", "→", "⟺"):
            a = as_bool(ev(n[2], asg, fns, domains), f"{op} 左式")
            b = as_bool(ev(n[3], asg, fns, domains), f"{op} 右式")
            return {"∧": a and b, "∨": a or b,
                    "→": (not a) or b, "⟺": a == b}[op]
        if op in ("=", "≠"):
            same = key(ev(n[2], asg, fns, domains)) == key(ev(n[3], asg, fns, domains))
            return same if op == "=" else not same
        if op in ("∈", "∉"):
            x = key(ev(n[2], asg, fns, domains))
            s = as_coll(ev(n[3], asg, fns, domains), f"{op} 右式")
            inside = any(key(y) == x for y in s)
            return inside if op == "∈" else not inside
        if op == "⊆":
            a = {key(x) for x in as_coll(ev(n[2], asg, fns, domains), "⊆ 左式")}
            b = {key(x) for x in as_coll(ev(n[3], asg, fns, domains), "⊆ 右式")}
            return a <= b
        if op == "∪":
            a = as_coll(ev(n[2], asg, fns, domains), "∪ 左式")
            b = as_coll(ev(n[3], asg, fns, domains), "∪ 右式")
            out, seen = [], set()
            for x in a + b:
                kk = key(x)
                if kk not in seen:
                    seen.add(kk)
                    out.append(x)
            return out
        if op in ("+", "-", "*", "/"):
            a = ev(n[2], asg, fns, domains)
            b = ev(n[3], asg, fns, domains)
            if op == "+" and isinstance(a, str) and isinstance(b, str):
                return a + b            # 字符串拼接：按需；混型仍报错
            # v2 精确有理：四则全走 Fraction，除零闭集红，越 2^40 界闭集红。
            ra, rb = as_rat(a, f"{op} 左式"), as_rat(b, f"{op} 右式")
            if op == "+":
                r = ra + rb
            elif op == "-":
                r = ra - rb
            elif op == "*":
                r = ra * rb
            else:
                if rb == 0:
                    raise EvalError("/ 右式为零（本语言无 ∞／NaN——闭集红）")
                r = ra / rb
            return _rat_ok(r, op)
        if op in ("≤", "≥", "<", ">"):
            a = as_rat(ev(n[2], asg, fns, domains), f"{op} 左式")
            b = as_rat(ev(n[3], asg, fns, domains), f"{op} 右式")
            return {"≤": a <= b, "≥": a >= b, "<": a < b, ">": a > b}[op]
        raise EvalError(f"求值不支持这个运算符：{op}")
    raise EvalError(f"求值不支持这个节点：{k}")


def ev_quant(n, asg: dict, fns: dict, domains: dict):
    q, binds, body = n[1], n[2], n[3]
    if not binds:
        raise EvalError("量词无绑定变量")

    def rec(i: int, a: dict) -> list:
        if i == len(binds):
            return [ev(body, a, fns, domains)]
        name, dom = binds[i]
        if dom is not None:
            vals = as_coll(ev(dom, a, fns, domains), f"{name} 的量词域")
        else:
            if name not in domains:
                raise EvalError(f"量词域未声明：{name}（夹具须给有限域，禁隐式全域）")
            vals = as_coll(domains[name], f"{name} 的量词域")
        # 域枚举序＝元素键文本升序（v2 确定性桩：∀/∃ 本序无感，Σ 的累加序由此钉死）
        out = []
        for v in sorted(vals, key=key):
            out += rec(i + 1, {**a, name: v})
        return out

    vals = rec(0, asg)
    if q == "∀":
        return all(as_bool(v, "量词体") for v in vals)
    if q == "∃":
        return any(as_bool(v, "量词体") for v in vals)
    if q == "Σ":
        # v2 有界求和：体须逐项有理，精确累加、逐步过界（空域＝0）。
        total = Fraction(0)
        for v in vals:
            total = _rat_ok(total + as_rat(v, "Σ 体"), "Σ 累加")
        return total
    raise EvalError(f"未知量词：{q}")


def eval_formula(expr: str, case: dict) -> bool:
    tier, canon = tp.canonical(expr)
    if tier != "alpha_normalized":
        raise EvalError(f"式子解析不了，见证做不了：{expr}")
    ast = tp.Parser(tp.tokenize(expr)).parse()
    fns = {(row["name"], tuple(key(a) for a in row.get("args", []))): row["value"]
           for row in case.get("fn", [])}
    domains = case.get("domains", {})
    constants = load_constants()
    validate_case_constants(case, constants)
    asg = dict(case.get("assign", {}))
    asg.update(constants)       # 常量值由签名表钉死，夹具不能覆盖
    return as_bool(ev(ast, asg, fns, domains), "公式整体")


# ==========================================================================
# 三、求值器自测：五项扩展各给正反小测（不必借模型书，直接喂式子）
# ==========================================================================
def _row(name: str, args: list, value):
    return {"name": name, "args": args, "value": value}


def eval_selftest() -> list[tuple[str, bool, str]]:
    """每项扩展都验正反两面；边界要求报错就必须报错，不许静默。"""
    specs = [
        # ∪：集合去重并集，先左后右、首次出现
        {"label": "∪ 正：去重并集保首次出现序",
         "expr": "G = G_imp ∪ G_orch ∪ G_prov",
         "assign": {"G": ["a", "b", "c"], "G_imp": ["a"],
                    "G_orch": ["b"], "G_prov": ["a", "c"]},
         "expect": True},
        {"label": "∪ 反：结果次序不同即假",
         "expr": "G = G_imp ∪ G_orch ∪ G_prov",
         "assign": {"G": ["a", "c", "b"], "G_imp": ["a"],
                    "G_orch": ["b"], "G_prov": ["a", "c"]},
         "expect": False},
        {"label": "∪ 边界：非集合操作数报错",
         "expr": "G = G_imp ∪ 1",
         "assign": {"G_imp": ["a"]},
         "expect": "error"},
        # +、*：只对数字；+ 另许字符串拼接；越界类型报错
        {"label": "+ × 正：算术优先级",
         "expr": "1 + 2 * 3 = 7", "assign": {}, "expect": True},
        {"label": "+ × 反：结果不等即假",
         "expr": "1 + 2 * 3 = 9", "assign": {}, "expect": False},
        {"label": "+ 正：字符串拼接",
         "expr": "src(x) + src(y) = src(z)",
         "assign": {"x": "x1", "y": "y1"},
         "fn": [_row("src", ["x1"], "a"), _row("src", ["y1"], "b"),
                _row("src", ["z1"], "ab")],
         "assign_more": {"z": "z1"},
         "expect": True},
        {"label": "+ 边界：数字与字符串混型报错",
         "expr": "nm(x) + 1 = 2",
         "assign": {"x": "x1"},
         "fn": [_row("nm", ["x1"], "a")],
         "expect": "error"},
        # 元组等值：结构逐项比，长度不等即假
        {"label": "元组 正：逐项相等",
         "expr": "(a, b) = (c, d)",
         "assign": {"a": "1", "b": "2", "c": "1", "d": "2"},
         "expect": True},
        {"label": "元组 反：一项不同即假",
         "expr": "(a, b) = (c, d)",
         "assign": {"a": "1", "b": "2", "c": "1", "d": "9"},
         "expect": False},
        {"label": "元组 反：长度不等即假",
         "expr": "(a, b) = (c, d, e)",
         "assign": {"a": "1", "b": "2", "c": "1", "d": "2", "e": "3"},
         "expect": False},
        # 类型标注：声明位按注释，裹住的布尔式照常求值
        {"label": "类型 正：声明旁置，其余照算",
         "expr": "(x : I → Fmt) ∧ x = x",
         "assign": {"x": "i1"}, "expect": True},
        {"label": "类型 反：注释不把假式救成真",
         "expr": "(x : I → Fmt) ∧ x = y",
         "assign": {"x": "i1", "y": "i2"}, "expect": False},
        {"label": "类型 反：裹住布尔式仍求值",
         "expr": "(x = y : Prop)",
         "assign": {"x": "i1", "y": "i2"}, "expect": False},
        # 集合当实参：列表按结构进解释表
        {"label": "集合实参 正：列表按结构命中",
         "expr": "gateway(plan.of(c)) = compose(c)",
         "assign": {"c": "c1"},
         "fn": [_row("plan.of", ["c1"], ["d1", "d2"]),
                _row("gateway", [["d1", "d2"]], "G1"),
                _row("compose", ["c1"], "G1")],
         "expect": True},
        {"label": "集合实参 反：结构不同不命中（缺项即红）",
         "expr": "gateway(plan.of(c)) = compose(c)",
         "assign": {"c": "c1"},
         "fn": [_row("plan.of", ["c1"], ["d1", "d2"]),
                _row("gateway", [["d2", "d1"]], "G1"),
                _row("compose", ["c1"], "G1")],
         "expect": "error"},
        {"label": "集合实参 反：命中但值不同即假",
         "expr": "gateway(plan.of(c)) = compose(c)",
         "assign": {"c": "c1"},
         "fn": [_row("plan.of", ["c1"], ["d1", "d2"]),
                _row("gateway", [["d1", "d2"]], "G2"),
                _row("compose", ["c1"], "G1")],
         "expect": False},
        # v2 语法（裁定 intent-dock-1 丙项，docs/grammar-v2-design.md）：Σ 有界求和
        # ＋精确有理。文法注记：Σ 体与量词体同贪婪（吃到最低优先级比较符为止），
        # 求和结果作左操作数时须加括号。红蓝点逐条入永久绊线。
        {"label": "Σ 正：分数字符串表值精确求和",
         "expr": "(Σ x ∈ D . P(x)) = 3/4",
         "assign": {"D": ["a", "b"]},
         "fn": [_row("P", ["a"], "1/2"), _row("P", ["b"], "1/4")],
         "expect": True},
        {"label": "Σ 反：和不对即假",
         "expr": "(Σ x ∈ D . P(x)) = 1/2",
         "assign": {"D": ["a", "b"]},
         "fn": [_row("P", ["a"], "1/2"), _row("P", ["b"], "1/4")],
         "expect": False},
        {"label": "Σ 边界：空域＝0（闭集定义）",
         "expr": "(Σ x ∈ D . P(x)) = 0",
         "assign": {"D": []},
         "expect": True},
        {"label": "Σ 确定序：域倒序写同果（枚举序＝键升序钉死）",
         "expr": "(Σ x ∈ D . P(x) - Q(x)) = 0",
         "assign": {"D": ["b", "a"]},
         "fn": [_row("P", ["a"], "1/2"), _row("P", ["b"], "1/4"),
                _row("Q", ["a"], "1/4"), _row("Q", ["b"], "1/2")],
         "expect": True},
        {"label": "Σ 边界：体非数报错",
         "expr": "(Σ x ∈ D . P(x)) = 1",
         "assign": {"D": ["a"]},
         "fn": [_row("P", ["a"], "非数")],
         "expect": "error"},
        {"label": "有理 正：无浮点铁证（0.1+0.2=0.3——浮点必假，精确必真）",
         "expr": "0.1 + 0.2 = 0.3", "assign": {}, "expect": True},
        {"label": "有理 正：小数与分数同值",
         "expr": "0.5 = 1/2", "assign": {}, "expect": True},
        {"label": "除法 边界：除零闭集红（本语言无 ∞／NaN）",
         "expr": "1 / 0 = 1", "assign": {}, "expect": "error"},
        {"label": "有理 边界：字面量越 2^40 界闭集红",
         "expr": "1099511627777 + 1 = 1", "assign": {}, "expect": "error"},
    ]
    out: list[tuple[str, bool, str]] = []
    for s in specs:
        name = f"求值自测·{s['label']}"
        asg = dict(s.get("assign", {}))
        asg.update(s.get("assign_more", {}))
        case = {"assign": asg, "fn": s.get("fn", []), "domains": {}}
        try:
            got = eval_formula(s["expr"], case)
        except EvalError as e:
            ok = s["expect"] == "error"
            out.append((name, ok, "" if ok else f"意外报错：{e}"))
            continue
        if s["expect"] == "error":
            out.append((name, False, f"应报错却得 {got}"))
        else:
            ok = got == s["expect"]
            out.append((name, ok, "" if ok else f"得 {got}，期望 {s['expect']}"))
    return out


# ==========================================================================
# 四、跑夹具
# ==========================================================================
def run_case(case: dict, formulas: dict, flip: bool = False) -> tuple[bool, str]:
    fid = case["fact"]
    if fid not in formulas:
        return False, f"模型书里没有 {fid}"
    try:
        got = eval_formula(formulas[fid]["expression"], case)
    except EvalError as e:
        return False, f"求值失败：{e}"
    expected = (not case["expected"]) if flip else case["expected"]
    ok = got == expected
    detail = f"得 {got}，期望 {expected}"
    if not ok:
        detail += f"；{case.get('note', '')}"
    return ok, detail


def check_claims(claims: list[dict], formulas: dict) -> list[tuple[str, bool, str]]:
    """材料断言的对账面：有处置、指针可解、编号唯一。"""
    rows = []
    ids = [c.get("id") for c in claims]
    rows.append(("断言编号唯一", len(ids) == len(set(ids)), str(ids)))
    orphan = sorted(c.get("id", "?") for c in claims if not c.get("disposition"))
    rows.append(("无孤儿断言（每条都有处置）", not orphan, "、".join(orphan)))
    dangling = sorted(f"{c.get('id')}→{t}" for c in claims
                      for t in c.get("derived_to", []) if t not in formulas)
    rows.append(("断言指针全可解（炼成的公式在册）", not dangling, "、".join(dangling)))
    missing = sorted(c.get("id", "?") for c in claims
                     if c.get("disposition") == "derived" and not c.get("derived_to"))
    rows.append(("derived 必有落点", not missing, "、".join(missing)))
    return rows


def main(argv: list[str]) -> int:
    fact = None
    show_list = False
    selftest = False
    model_dir = MODEL_DIR
    fixture = None          # None＝整目录（py/witness/*.toml）
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("-h", "--help"):
            print(__doc__)
            return emit("ok", {"help": True}, 0)
        if a == "--list":
            show_list = True
        elif a == "--selftest":
            selftest = True
        elif a in ("--fact", "--model-dir", "--fixture"):
            if i + 1 >= len(argv):
                return emit("usage", f"{a} 后面要跟值", 2)
            val = argv[i + 1]
            i += 1
            if a == "--fact":
                fact = val
            elif a == "--model-dir":
                model_dir = Path(val).resolve()
            else:
                fixture = Path(val).resolve()
        else:
            return emit("usage", f"不认识的参数：{a}", 2)
        i += 1

    try:
        formulas = load_formulas(model_dir)
        cases = load_cases_all(WITNESS_DIR) if fixture is None else load_cases(fixture)
    except (EvalError, OSError, tomllib.TOMLDecodeError) as e:
        return emit("usage", f"读不了模型书或夹具：{e}", 2)

    if fact is not None and fact not in formulas:
        return emit("usage", f"模型书里没有 {fact}", 2)
    selected = [c for c in cases if fact is None or c["fact"] == fact]
    if not selected:
        return emit("usage", f"{fact} 没有夹具", 2)

    if show_list:
        for fid in sorted({c["fact"] for c in selected}):
            print(f"  {fid}｜{formulas[fid].get('semantic_label', '')}｜"
                  f"`{formulas[fid]['expression']}`")
        for c in selected:
            print(f"  [{'真' if c['expected'] else '假'}] {c['id']}  {c['fact']}"
                  f"  {c.get('note', '')}")
        return emit("ok", {"facts": len({c["fact"] for c in selected}),
                           "cases": len(selected), "ran": False}, 0)

    results: list[tuple[str, bool, str]] = []
    for c in selected:
        ok, detail = run_case(c, formulas)
        results.append((f"{c['fact']} / {c['id']}", ok, detail))

    claims = load_claims(model_dir / "_material" / "claims.toml")
    if claims:
        results += check_claims(claims, formulas)

    if selftest:
        # 每条期望都取反一次：必须每条都红，否则「期望」不承重、见证是摆设
        dead = []
        for c in selected:
            ok, _ = run_case(c, formulas, flip=True)
            if ok:
                dead.append(c["id"])
        results.append(("自测·每条期望取反必红", not dead, "、".join(dead)))

    # 求值器自测常跑（v2 语法批起：Σ／精确有理的红蓝点是常驻绊线，不只住 --selftest）
    results += eval_selftest()

    for name, ok, detail in results:
        line = f"  [{'PASS' if ok else 'FAIL'}] {name}"
        if detail and not ok:
            line += f"   ← {detail}"
        print(line)

    failed = [name for name, ok, _ in results if not ok]
    print(f"  夹具 {len(selected)} 条，{len(results) - len(failed)}/{len(results)} 项通过"
          f"｜公式源：{model_dir.name}／"
          f"{WITNESS_DIR.name if fixture is None else fixture.name}")
    return emit("ok" if not failed else "reject",
                {"cases": len(selected), "failed": failed,
                 "selftest": selftest}, 0 if not failed else 1)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

#!/usr/bin/env python3
"""类型层负例（type-negatives）——「该拒的都拒」真跑探针；任一该红不红即红。

用法：
    python3 <本件>

跑两族真探针，不写仓、不读生成物：
  一、装载负例（真跑 parse_sig_type）：`*` 语法已废——返回位、参数位、裸用、
      其它构造子、更深层 set 里出现 `*` 一律必须 SortError（装载即拒）；
      另含返回位裸变量、未绑定类型变量两型。
  二、合一负例（真跑 Inferencer）：非集合当集合传、单值 content／set claim 越出
      declared 有限域，必须拒；真实读法（set id／set claim 计数、set content 声明、
      id 声明）必须照常通过。
退出码：0＝全部按预期（该红都红、该绿都绿）；1＝有预期落空（闸红）；2＝用法错。

本件是门「类型层负例」的执法面：任一条「该红不红」即 exit 1，gates 照红。
"""
from __future__ import annotations

import sys
import tomllib
from pathlib import Path

from boot import repo_root, paths as _paths  # noqa: E402  唯一 bootstrap

ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)
sys.path.insert(0, str(PATHS.get("toolkit_devices")))

import lean_sketch as L  # noqa: E402
import witness as W  # noqa: E402
from tide_poc import Parser, tokenize  # noqa: E402

TOOL = "type-negatives"
#: 常量负例夹具面（本件旁边的 constants/ 目录——按登记串解析，不按相邻推；
#: 该位在 path-map 有行、待补键，先经 resolve_declared 现解析）。
CONSTANT_NEGATIVE_DIR = PATHS.resolve_declared(
    "/".join(["py", "type_negatives", "constants"]))

# 装载负例：类型串 → 必须装载即拒（SortError）。
LOAD_NEGATIVES = [
    ("返回位写 *（规格限制一，F1 恢复守卫）", "set * -> set *", "function", 1),
    ("参数位写 *（糖已废，同罪）", "set * -> count", "function", 1),
    ("裸用 *", "* -> count", "function", 1),
    ("prod 里写 *", "prod * content -> count", "function", 1),
    ("嵌在更深层 set 里", "set (set *) -> count", "function", 1),
    ("返回位裸变量", "∀ α. α -> α", "function", 1),
    ("未绑定的类型变量", "set γ -> count", "function", 1),
]

# 合一负例：表达式 → 必须被 Inferencer 拒（任何异常都算红，不特判类）。
INFER_NEGATIVES = [
    ("数字当集合传", "count(42) ≥ 0"),
    ("id 值当集合传", "count(tn_id) ≥ 0"),
    ("claim 越出 declared 域（F1 删掉的零使用读法）", "declared(tn_claim)"),
    ("set claim 越出 declared 域（F1 删掉的零使用读法）", "declared(tn_set_claim)"),
]

# 合一正例：表达式 → 必须照常通过（∀ α 主路径与 declared 保留读法）。
INFER_POSITIVES = [
    ("任意元素集合：set id", "count(tn_set_id) ≥ 0"),
    ("任意元素集合：set claim", "count(tn_set_claim) ≥ 0"),
    # content 是真实读法（AGT-15：declared_effect／declared_risk 都返回 content），
    # 收紧后保留，故「单值 content」必须照常放行——不是假绿，是本域的真实依据。
    ("declared 真实读法：单值 content（AGT-15）", "declared(tn_content)"),
    ("declared 真实读法：set content（CTX-13／MEM-10）", "declared(tn_set_content)"),
    ("declared 真实读法：id（CTX-15/22 经 kind_of）", "declared(tn_id)"),
]


def build_symtypes() -> tuple[dict, dict, L.SortTable]:
    """真签名表＋四个只为探针补的 0 元值（真实符号表没有单值常量）。"""
    sorts = L.load_sorts()
    sig = L.load_signature()
    for name, ty in (("tn_id", "id"), ("tn_content", "content"),
                     ("tn_claim", "claim"), ("tn_set_id", "set id"),
                     ("tn_set_claim", "set claim"),
                     ("tn_set_content", "set content")):
        sig[name] = {"kind": "meta", "arity": 0, "multi": False,
                     "row": {"name": name, "kind": "meta", "arity": 0,
                             "type": ty, "status": "stable", "term": "rig"}}
    return sig, L.load_symbol_types(sig, sorts), sorts


def main(argv: list[str]) -> int:
    if argv:
        print(f"用法：python3 <本件>（不接参数，实得 {argv}）")
        return 2

    sig, symtypes, sorts = build_symtypes()
    failures: list[str] = []

    print("== 装载负例（真跑 parse_sig_type）：`*` 已废，任何写法都必须装载即拒 ==")
    for why, text, kind, arity in LOAD_NEGATIVES:
        row = {"name": "tn_bad", "kind": kind, "arity": arity,
               "type": text, "status": "stable", "term": "rig"}
        try:
            L.parse_sig_type(row, sorts, arity, "tn_bad")
            failures.append(f"装载负例没拒：{why}（{text}）")
            print(f"  [BAD ] {why}：{text} —— 装载通过（应拒）")
        except L.SortError as e:
            print(f"  [RED ] {why}：{text} —— {e}")

    print("== 合一负例（真跑 Inferencer）：该红的必须红 ==")
    for why, expr in INFER_NEGATIVES:
        try:
            inf = L.Inferencer(sig, symtypes, sorts, "TYPE-NEG")
            inf.infer_formula(Parser(tokenize(expr)).parse())
            failures.append(f"合一负例没红：{why}（{expr}）")
            print(f"  [BAD ] {why}：{expr} —— 仍然通过（应红）")
        except Exception as e:  # noqa: BLE001 - 任何拒绝都算红
            print(f"  [RED ] {why}：{expr} —— {type(e).__name__}: {e}")

    print("== 合一正例（真跑 Inferencer）：`∀ α` 与 declared 保留读法必须照常 ==")
    for why, expr in INFER_POSITIVES:
        try:
            inf = L.Inferencer(sig, symtypes, sorts, "TYPE-NEG")
            inf.infer_formula(Parser(tokenize(expr)).parse())
            print(f"  [OK  ] {why}：{expr}")
        except Exception as e:  # noqa: BLE001
            failures.append(f"合一正例被拒：{why}（{expr}）：{e}")
            print(f"  [FAIL] {why}：{expr} —— {type(e).__name__}: {e}")

    print("== 常量换绑负例（真跑 witness 装载）：每个固定常量换值即拒 ==")
    negatives = sorted(CONSTANT_NEGATIVE_DIR.glob("*.toml"))
    if not negatives:
        failures.append("常量换绑负例目录为空")
    for path in negatives:
        with open(path, "rb") as f:
            doc = tomllib.load(f)
        rows = doc.get("case", [])
        if len(rows) != 1:
            failures.append(f"{path.name} 必须恰有一条 case")
            continue
        row = rows[0]
        case = {"id": row["id"], "fact": row["fact"], "expected": True,
                "assign": {row["constant"]: row["bad_value"]}}
        try:
            W.load_cases(path, W.load_constants())
            failures.append(f"常量换绑没拒：{row['constant']}")
            print(f"  [BAD ] {row['constant']}：装载通过（应拒）")
        except W.EvalError as e:
            print(f"  [RED ] {row['constant']}：{e}")

    print("== 自由变量作用域负例（facts 限定，同名跨书不得串型） ==")
    registry = L.load_free_var_types(sorts)
    scope_checks = [
        ("A", "ONT-26", True), ("A", "EVC-07", False),
        ("B", "ONT-26", True), ("B", "EVC-07", False),
        ("K", "INT-02", True), ("K", "MEM-02", False),
        ("S", "INT-09", True), ("S", "INT-10", True),
        ("S", "INT-12", True), ("S", "MEM-02", False),
        ("call_state_set", "AGT-38", True),
        ("GC", "BLOB-04", True),
        ("impl_min", "AGT-27", True), ("impl_max", "AGT-27", True),
    ]
    for name, fid, want in scope_checks:
        got = name in registry.for_fact(fid)
        ok = got == want
        if not ok:
            failures.append(f"自由变量作用域不符：{name}@{fid} 期望 {want}，实得 {got}")
        print(f"  [{'OK' if ok else 'FAIL'}] {name}@{fid}：{'在册' if got else '不在册'}")
    for name in ("A", "B", "K", "S", "call_state_set", "GC", "impl_min", "impl_max"):
        if name in registry:
            failures.append(f"按公式限定的自由变量泄漏到全局册：{name}")
            print(f"  [FAIL] {name} 泄漏到全局册")
        else:
            print(f"  [OK  ] {name} 未泄漏到全局册")

    if failures:
        print("\nFAIL（该红不红／该绿不绿）：")
        for f in failures:
            print("  ·", f)
        print(f"{TOOL}：{len(failures)} 条预期落空")
        return 1
    print(f"\nOK：装载负例 {len(LOAD_NEGATIVES)} 条全拒、合一负例 "
          f"{len(INFER_NEGATIVES)} 条全红、合一正例 {len(INFER_POSITIVES)} 条全过、"
          f"常量换绑负例 {len(negatives)} 条全拒、自由变量作用域检查 {len(scope_checks)} 条全过")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

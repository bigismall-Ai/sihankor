#!/usr/bin/env python3
"""判卷机核心对照向量（kernel_vectors）——Python 法源侧实跑产出，喂 Rust 对表。

用法：
    python3 <本件>               # 产出 generated 键下的向量件
    python3 <本件> --out <路径>  # 产出到指定路径
    python3 <本件> --check       # 门禁面：重产与盘上逐字节对，不写盘
退出码：0＝产出/新鲜；1＝不新鲜；2＝用法错或异常。
stdout 末行输出单行 JSON（tool/status/detail/forms_pending）。

向量面（第十七道「内核对表」门的实跑对照来源；权威＝本件实跑 tide_poc 法源）：
  - formulas：四本…全部模型书（顶层 *.toml）每条 [[formula]]——
    expression → tier／canon／canon_free／content_parts 原串／identity
    （身份含上游身份——按 tide_poc 注册链实算）；
  - axioms：每条 [[axiom]] statement → tier／canon／canon_free／version；
  - ctx_versions：全部公理的全部子集（2^n 组，含空集）——
    ctx_version(sorted ids) 与逆序喂入双算（sorted 吸收顺序的实证面）；
  - human_cases：退人档口径（解析不了 → unsupported 档、身份＝human: 前缀）；
  - unsupported_axiom_version：公理版本退人半边（sha16(statement) 吃原文）。

纪律：不改 tide_poc 一字，只 import 实跑（同 prop_tests 的口径）。
"""
from __future__ import annotations

import json
import sys
import tomllib
from itertools import combinations
from pathlib import Path

from boot import repo_root, paths as _paths  # noqa: E402  唯一 bootstrap

ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)
sys.path.insert(0, str(PATHS.get("toolkit_devices")))
import tide_poc as tp  # noqa: E402  法源侧参考实现，只读复用

#: 产出落点（generated 键下——按登记串解析，不手拼目录段）。
OUT_DEFAULT = PATHS.resolve_declared(
    "/".join(["generated", "model", "kernel-vectors.json"]))
TOOL = "kernel_vectors"


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


def build_vectors() -> dict:
    # —— 公理册（文件名序，tide_poc.load_axioms 同口径）——
    tp.reset_state()
    tp.load_axioms()
    axioms = []
    for path in sorted((tp.LAW_DIR / "axioms").glob("*.toml")):
        with open(path, "rb") as f:
            doc = tomllib.load(f)
        for a in doc["axiom"]:
            tier, canon = tp.canonical(a["statement"])
            cf_tier, cf = tp.canon_free(a["statement"])
            axioms.append({
                "axiom_id": a["axiom_id"], "file": path.name,
                "statement": a["statement"],
                "tier": tier, "canon": canon,
                "canon_free_tier": cf_tier, "canon_free": cf,
                "version": tp.AXIOMS[a["axiom_id"]]["version"],
            })

    # —— 公式册（顶层 *.toml，load_records＋load_and_register 实跑注册链）——
    recs = tp.load_records()
    tp.load_and_register(recs)
    formulas = []
    for rec in recs:
        fid = rec["fact_id"]
        f = tp.REG[fid]
        ups = [tp.REG[u]["identity"] for u in f["derived"]]
        expr = f["expr"]
        cf_tier, cf = tp.canon_free(expr)
        formulas.append({
            "fact_id": fid, "book": tp.SOURCE[fid], "expression": expr,
            "tier": f["tier"], "canon": f["canon"],
            "canon_free_tier": cf_tier, "canon_free": cf,
            "ctx": f["ctx"], "derived": f["derived"],
            "content_parts": tp.content_parts(expr, f["ctx"], f["canon"], ups),
            "identity": f["identity"],
        })

    # —— ctx_version 全子集（2^n 组，含空集；正逆双喂证 sorted 吸收顺序）——
    all_ids = sorted(tp.AXIOMS)
    ctx_versions = []
    for k in range(len(all_ids) + 1):
        for combo in combinations(all_ids, k):
            fwd = tp.ctx_version(list(combo))
            rev = tp.ctx_version(list(reversed(combo)))
            ctx_versions.append({
                "ids": list(combo), "n": k, "ctx_version": fwd, "ctx_version_rev": rev,
            })

    # —— 退人档口径（unsupported 档：身份＝human: 前缀，机械派生被禁止）——
    human_cases = []
    for i, expr in enumerate(["A ⊕ B", "f(x,)", "a = b c"]):
        fact_id = f"HUMAN-CASE-{i + 1}"
        tier, canon, ident = tp.derive_identity(fact_id, expr, ["AX-ALPHA"], [])
        cf_tier, cf = tp.canon_free(expr)
        human_cases.append({
            "fact_id": fact_id, "expression": expr,
            "tier": tier, "canon": canon,
            "canon_free_tier": cf_tier, "canon_free": cf,
            "identity": ident,
        })
    unsupported_axiom_version = [
        {"statement": "A ⊕ B", "version": tp.sha16("A ⊕ B")},
        {"statement": "f(x,)", "version": tp.sha16("f(x,)")},
    ]

    return {
        "axioms": axioms,
        "formulas": formulas,
        "ctx_versions": ctx_versions,
        "human_cases": human_cases,
        "unsupported_axiom_version": unsupported_axiom_version,
    }


def render(vectors: dict) -> str:
    meta = {"tool": TOOL, "axioms": len(vectors["axioms"]),
            "formulas": len(vectors["formulas"]),
            "ctx_versions": len(vectors["ctx_versions"]),
            "human_cases": len(vectors["human_cases"])}
    body = dict(vectors)
    body["meta"] = meta
    return json.dumps(body, ensure_ascii=False, sort_keys=True, indent=1) + "\n"


def main(argv: list[str]) -> int:
    if not argv:
        OUT_DEFAULT.parent.mkdir(parents=True, exist_ok=True)
        OUT_DEFAULT.write_text(render(build_vectors()), encoding="utf-8")
        n = json.loads(OUT_DEFAULT.read_text(encoding="utf-8"))["meta"]
        return emit("ok", {"out": str(OUT_DEFAULT.relative_to(ROOT)), "counts": n}, 0)
    if argv == ["--check"]:
        fresh = render(build_vectors())
        if not OUT_DEFAULT.is_file():
            return emit("reject", f"缺 {OUT_DEFAULT.relative_to(ROOT)}（先跑本件落盘）", 1)
        if OUT_DEFAULT.read_text(encoding="utf-8") != fresh:
            return emit("reject", f"盘上 kernel-vectors.json 不新鲜（重产与盘上不一致）", 1)
        n = json.loads(fresh)["meta"]
        return emit("ok", {"fresh": True, "counts": n}, 0)
    if len(argv) == 2 and argv[0] == "--out":
        Path(argv[1]).parent.mkdir(parents=True, exist_ok=True)
        Path(argv[1]).write_text(render(build_vectors()), encoding="utf-8")
        return emit("ok", {"out": argv[1]}, 0)
    return emit("usage", "kernel_vectors.py [--out PATH | --check]", 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

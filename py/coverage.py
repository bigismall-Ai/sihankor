#!/usr/bin/env python3
"""覆盖门禁（coverage）——双向覆盖：公式有材料锚、有见证，缺一即红。

用法：
    python3 py/coverage.py            # 核全部公式
    python3 py/coverage.py --list     # 列出覆盖状态
退出码：0＝全绿；1＝有红；2＝用法错。
stdout 末行输出单行 JSON。

四条规矩（fail-closed）：
  1. 材料册与见证目录必须存在；缺文件即红，不许「文件不在就跳过」。
  2. 每条公式必须「有材料锚」（claims.derived_to 指到它）且「有见证」（夹具 fact 指到它）。
  3. 本批前存量可列 core/law/coverage.toml 的 legacy；legacy 只减不增：
     一旦某条已同时有材料与见证，必须从 legacy 移除。
  4. legacy 里的 id 必须在册；指向不存在的公式即红。
"""
from __future__ import annotations

import json
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODEL = ROOT / "core" / "mathematical-model"
CLAIMS = MODEL / "_material" / "claims.toml"
WITNESS_DIR = ROOT / "py" / "witness"
LEGACY = ROOT / "core" / "law" / "coverage.toml"


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": "coverage", "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


def load_formulas() -> set[str]:
    out: set[str] = set()
    for path in sorted(MODEL.glob("*.toml")):
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
        for f in doc.get("formula", []):
            out.add(f["fact_id"])
    return out


def load_claims() -> tuple[dict[str, list[str]], list[str]]:
    """返回 (fact_id → [claim_id], 错误列表)。"""
    errors: list[str] = []
    if not CLAIMS.is_file():
        return {}, [f"缺材料册 {CLAIMS.relative_to(ROOT)}（fail-closed，不跳过）"]
    doc = tomllib.loads(CLAIMS.read_text(encoding="utf-8"))
    claims = doc.get("claim", [])
    seen: set[str] = set()
    by_fact: dict[str, list[str]] = {}
    for c in claims:
        cid = c.get("id", "?")
        if cid in seen:
            errors.append(f"断言 id 重复：{cid}")
        seen.add(cid)
        for fid in c.get("derived_to", []):
            by_fact.setdefault(fid, []).append(cid)
    return by_fact, errors


def load_witnesses() -> tuple[dict[str, list[str]], list[str]]:
    """返回 (fact_id → [case_id], 错误列表)。"""
    errors: list[str] = []
    if not WITNESS_DIR.is_dir():
        return {}, [f"缺见证目录 {WITNESS_DIR.relative_to(ROOT)}（fail-closed，不跳过）"]
    files = sorted(WITNESS_DIR.glob("*.toml"))
    if not files:
        return {}, ["见证目录为空（fail-closed，不跳过）"]
    by_fact: dict[str, list[str]] = {}
    seen: set[str] = set()
    for path in files:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
        for case in doc.get("case", []):
            cid = case.get("id", "?")
            if cid in seen:
                errors.append(f"夹具 id 重复：{cid}")
            seen.add(cid)
            fact = case.get("fact")
            if not fact:
                errors.append(f"夹具缺 fact 字段：{cid}")
                continue
            by_fact.setdefault(fact, []).append(cid)
    return by_fact, errors


def load_legacy() -> tuple[set[str], list[str]]:
    errors: list[str] = []
    if not LEGACY.is_file():
        return set(), [f"缺存量申报 {LEGACY.relative_to(ROOT)}（fail-closed，不跳过）"]
    doc = tomllib.loads(LEGACY.read_text(encoding="utf-8"))
    ids = doc.get("legacy", {}).get("fact_ids", [])
    if len(ids) != len(set(ids)):
        errors.append("存量申报有重复 id")
    return set(ids), errors


def main(argv: list[str]) -> int:
    if any(a not in ("--list",) for a in argv):
        return emit("usage", "coverage.py [--list]", 2)

    formulas = load_formulas()
    claims, claim_errors = load_claims()
    witnesses, witness_errors = load_witnesses()
    legacy, legacy_errors = load_legacy()

    claim_covered = set(claims) & formulas
    witness_covered = set(witnesses) & formulas
    covered = claim_covered & witness_covered

    dangling_claim = sorted(set(claims) - formulas)
    dangling_witness = sorted(set(witnesses) - formulas)
    stale_legacy = sorted(legacy - formulas)
    legacy_covered = sorted(legacy & covered)          # 已补齐却还赖在存量表
    new_uncovered = sorted(formulas - covered - legacy)

    if "--list" in argv:
        for fid in sorted(formulas):
            state = ("covered" if fid in covered else
                     "legacy" if fid in legacy else "UNCOVERED")
            print(f"  {fid:<8} {state}")

    problems: list[str] = []
    problems += claim_errors + witness_errors + legacy_errors
    if dangling_claim:
        problems.append(f"材料指向不在册公式：{'、'.join(dangling_claim)}")
    if dangling_witness:
        problems.append(f"见证指向不在册公式：{'、'.join(dangling_witness)}")
    if stale_legacy:
        problems.append(f"存量申报指向不在册公式：{'、'.join(stale_legacy)}")
    if legacy_covered:
        problems.append(f"已补齐却仍在存量表（须移除）：{'、'.join(legacy_covered)}")
    if new_uncovered:
        problems.append(f"新增公式缺材料或见证：{'、'.join(new_uncovered)}")

    print(f"  公式 {len(formulas)}｜已覆盖 {len(covered)}｜存量 {len(legacy)}｜"
          f"未覆盖新增 {len(new_uncovered)}")
    for p in problems:
        print(f"  [RED] {p}")
    if problems:
        return emit("reject", {"formulas": len(formulas), "covered": len(covered),
                               "legacy": len(legacy), "problems": problems}, 1)
    return emit("ok", {"formulas": len(formulas), "covered": len(covered),
                       "legacy": len(legacy), "problems": []}, 0)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

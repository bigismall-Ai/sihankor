#!/usr/bin/env python3
"""覆盖门禁（coverage）——双向覆盖＋设备面执法：公式有材料锚、有见证；铭牌有考卷。缺一即红。

用法：
    python3 coverage.py            # 核全部公式＋铭牌考卷
    python3 coverage.py --list     # 列出覆盖状态
退出码：0＝全绿；1＝有红；2＝用法错。
stdout 末行输出单行 JSON。

五条规矩（fail-closed）：
  1. 材料册与见证目录必须存在；缺文件即红，不许「文件不在就跳过」。
  2. 每条公式必须「有材料锚」（claims.derived_to 指到它）且「有见证」（夹具 fact 指到它）。
  3. 本批前存量可列 coverage.toml（core_law 键）的 legacy；legacy 只减不增：
     一旦某条已同时有材料与见证，必须从 legacy 移除。
  4. legacy 里的 id 必须在册；指向不存在的公式即红。
  5. 铭牌必有考卷（scaffold 批立，RUL scaffold-device §一末条）：device-plates.toml 每张
     在册铭牌必须被铁鸟计划册（ironbird_plans 键）至少一个组件引用；未被引用且未 sealed＝设备孤儿，
     红。法源挂靠＝AUD-02（结构孤儿：在册却没人用）／AUD-05（双向对齐）孤儿纪律的设备面
     执法＋节律六「凡设备必被盯、无人盯即红」。sealed=true 是封存豁免位（退役封存例，
     只认真布尔 true，写字面量他值按未封存论红）：封存铭牌不红但计数报告。
"""
from __future__ import annotations

import contextlib
import io
import json
import re
import sys
import tomllib
from pathlib import Path

import platec  # 铭牌索引（只读映射）：新鲜度＋impl／裁定／出处

from boot import repo_root, paths as _paths  # noqa: E402  唯一 bootstrap

ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)
#: 仓根锚＝向路径源要（注册表自带的仓根锚；模块级 ROOT 变量不参与路径拼装）。
REPO_ANCHOR = PATHS.root
MODEL = PATHS.get("core_mathematical_model")
CLAIMS = PATHS.join("core_mathematical_model", "_material", "claims.toml")
WITNESS_DIR = PATHS.get("witness_fixtures")
LEGACY = PATHS.join("core_law", "coverage.toml")
PLATES = PATHS.join("core_law", "device-plates.toml")
PLANS = PATHS.get("ironbird_plans")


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


# ==========================================================================
# 五、铭牌必有考卷（scaffold 批立；AUD-02／AUD-05 孤儿纪律的设备面执法＋节律六）
# ==========================================================================
def load_plates() -> tuple[list[dict], list[str]]:
    """读铭牌册（device-plates.toml）：全部在册铭牌＋格式错（缺册／空册／id 重复）。"""
    errors: list[str] = []
    if not PLATES.is_file():
        return [], [f"缺铭牌册 {PLATES.relative_to(ROOT)}（fail-closed，不跳过）"]
    doc = tomllib.loads(PLATES.read_text(encoding="utf-8"))
    plates = doc.get("plate", [])
    if not plates:
        errors.append(f"铭牌册为空 {PLATES.relative_to(ROOT)}（fail-closed，不跳过）")
    seen: set[str] = set()
    for p in plates:
        pid = str(p.get("id", "?"))
        if pid in seen:
            errors.append(f"铭牌 id 重复：{pid}")
        seen.add(pid)
    return plates, errors


def load_plan_devices() -> tuple[set[str], list[str]]:
    """读装配册（plans.toml）计划里排的全部设备名（＝铭牌的「考卷」面）。"""
    errors: list[str] = []
    if not PLANS.is_file():
        return set(), [f"缺装配册 {PLANS.relative_to(ROOT)}（fail-closed，不跳过）"]
    doc = tomllib.loads(PLANS.read_text(encoding="utf-8"))
    out: set[str] = set()
    for comp in doc.get("component", {}).values():
        for st in comp.get("plan", []) or []:
            out.add(str(st.get("device", "")))
    if not out:
        errors.append(f"装配册无任何计划步骤设备 {PLANS.relative_to(ROOT)}")
    return out, errors


def load_watch_refs() -> set[str]:
    """值守面真身集（数据住铭牌、真身住代码事实）：
    gate:<名>＝gates 设备 GATES 清单里的门名；gateway:<名>＝出现在铁鸟设备面（ironbird_src 键）源码里的名字。
    值守面只认真身——写了 gate:不存在的门即红（fail-closed，不给谎报值守的走私道）。"""
    refs: set[str] = set()
    gates_src = PATHS.get("gates_src").read_text(encoding="utf-8")
    refs |= {f"gate:{m}" for m in re.findall(r'\("([^"]+)",\s*"[a-z0-9-]+"', gates_src)}
    ib = "".join(f.read_text(encoding="utf-8") for f in PATHS.get("ironbird_src").glob("*.py"))
    refs |= {f"gateway:{m}" for m in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", ib)}
    return refs


def device_orphan_findings(plates: list[dict], plan_devices: set[str],
                           watch_refs: set[str] | None = None) -> tuple[list[str], list[str]]:
    """铭牌必有考卷：未被组件引用、未声明有效值守面、且未 sealed＝设备孤儿红；sealed 计数报告。

    考卷三取一（scaffold 裁定 §二宽口径）：plans 组件引用｜watch 值守面（gate:门名／gateway:角色，
    真身须实存）｜sealed 封存。纯函数（负例夹具吃同一函数）。sealed 只认真布尔 true；
    watch 指空门/空角色即红（fail-closed，不给谎报值守的走私道）。
    """
    watch_refs = watch_refs or set()
    problems: list[str] = []
    sealed: list[str] = []
    for p in plates:
        pid = str(p.get("id", "?"))
        is_sealed = False
        if "sealed" in p:
            if p["sealed"] is True:
                is_sealed = True
                sealed.append(pid)
            else:
                problems.append(f"铭牌 {pid} 的 sealed 只认真布尔 true（现值 {p['sealed']!r}，按未封存论）")
        watched = False
        if "watch" in p:
            w = str(p["watch"])
            if w in watch_refs:
                watched = True
            else:
                problems.append(
                    f"铭牌 {pid} 的值守面不实：{w!r}（gate:须为 GATES 清单门名、gateway:须见于 ironbird 源码）")
        if not is_sealed and not watched and pid not in plan_devices:
            problems.append(
                f"设备孤儿：铭牌 {pid} 未被 {PLANS.relative_to(ROOT)} 任何组件引用、无有效值守面"
                f"（AUD-02 结构孤儿·设备面＋AUD-05 双向对齐＋节律六凡设备必被盯）——"
                f"处置三选一：接最小任务（组件引用，如 scaffold 的 plans-fragment 草稿）／"
                f"声明 watch 值守面（被某道门或网关以现役身份实跑）／sealed=true 封存（人签裁定）")
    return problems, sealed


def device_orphan_selftest() -> list[tuple[str, bool, str]]:
    """负例夹具（闸可杀：造无引用铭牌必红、封存必不红但计数——不自己证明自己）。纯内存坏料。"""
    out: list[tuple[str, bool, str]] = []

    def rec(name, ok, detail=""):
        out.append((name, bool(ok), str(detail)))

    base = {"id": "x", "sig": "口：nil → X（效应件：自检坏料）", "spec": "自检坏料", "prov": "自检坏料"}
    probs, _ = device_orphan_findings([dict(base, id="ghost_device")], set())
    rec("闸可杀·无引用铭牌即红（孤儿门，AUD-02 设备面）",
        any("设备孤儿" in x and "ghost_device" in x for x in probs), "；".join(probs[:1]))
    probs, sealed = device_orphan_findings([dict(base, id="museum_device", sealed=True)], set())
    rec("闸可杀·sealed 封存不红但计数报告",
        not probs and sealed == ["museum_device"], f"problems={probs}；sealed={sealed}")
    probs, _ = device_orphan_findings([dict(base, id="sloppy_device", sealed="true")], set())
    rec("闸可杀·sealed 非真布尔即红（按未封存论，不留走私道）",
        any("sealed 只认真布尔" in x for x in probs) and any("设备孤儿" in x for x in probs),
        "；".join(probs[:2]))
    probs, _ = device_orphan_findings([dict(base, id="wired_device")], {"wired_device"})
    rec("对照·被组件引用的铭牌不红（门不是逢牌必红）", not probs, "；".join(probs[:1]))
    probs, _ = device_orphan_findings([dict(base, id="watched_device", watch="gate:誊写")], set(), {"gate:誊写"})
    rec("对照·声明有效值守面的铭牌不红（宽口径：被门实跑也算被盯）", not probs, "；".join(probs[:1]))
    probs, _ = device_orphan_findings([dict(base, id="liar_device", watch="gate:不存在的门")], set(), {"gate:誊写"})
    rec("闸可杀·值守面指空门即红（fail-closed，不给谎报值守的走私道）",
        any("值守面不实" in x for x in probs) and any("设备孤儿" in x for x in probs),
        "；".join(probs[:2]))
    return out


def main(argv: list[str]) -> int:
    if any(a not in ("--list",) for a in argv):
        return emit("usage", "coverage.py [--list]", 2)

    formulas = load_formulas()
    claims, claim_errors = load_claims()
    witnesses, witness_errors = load_witnesses()
    legacy, legacy_errors = load_legacy()
    plates, plate_errors = load_plates()
    plan_devices, plan_errors = load_plan_devices()
    orphan_problems, sealed_ids = device_orphan_findings(plates, plan_devices, load_watch_refs())
    orphan_selftest = device_orphan_selftest()
    map_problems, map_fresh, _map_text = platec.check()
    with contextlib.redirect_stdout(io.StringIO()):
        map_selftest_rc = platec.selftest()

    claim_covered = set(claims) & formulas
    witness_covered = set(witnesses) & formulas
    covered = claim_covered & witness_covered

    dangling_claim = sorted(set(claims) - formulas)
    dangling_witness = sorted(set(witnesses) - formulas)
    stale_legacy = sorted(legacy - formulas)
    legacy_covered = sorted(legacy & covered)          # 已补齐却还赖在存量表
    new_uncovered = sorted(formulas - covered - legacy)
    referenced = [p for p in plates if str(p.get("id", "?")) in plan_devices]
    watch_refs = load_watch_refs()
    orphan_ids = [str(p.get("id", "?")) for p in plates
                  if str(p.get("id", "?")) not in plan_devices and p.get("sealed") is not True
                  and str(p.get("watch", "")) not in watch_refs]

    if "--list" in argv:
        for fid in sorted(formulas):
            state = ("covered" if fid in covered else
                     "legacy" if fid in legacy else "UNCOVERED")
            print(f"  {fid:<8} {state}")

    problems: list[str] = []
    problems += claim_errors + witness_errors + legacy_errors
    problems += plate_errors + plan_errors + orphan_problems + map_problems
    if not map_fresh:
        problems.append("铭牌索引不新鲜（重跑铭牌索引设备 platec --write）")
    if map_selftest_rc != 0:
        problems.append("铭牌索引负例夹具红（platec --selftest）")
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
    selftest_red = [n for n, ok, _ in orphan_selftest if not ok]
    if selftest_red:
        problems.append(f"孤儿门负例夹具红：{'、'.join(selftest_red)}")

    print(f"  公式 {len(formulas)}｜已覆盖 {len(covered)}｜存量 {len(legacy)}｜"
          f"未覆盖新增 {len(new_uncovered)}")
    print(f"  铭牌 {len(plates)}｜被组件引用 {len(referenced)}｜封存 {len(sealed_ids)}"
          + (f"（{'、'.join(sealed_ids)}）" if sealed_ids else "")
          + f"｜孤儿 {len(orphan_ids)}"
          + f"｜索引{'新鲜' if map_fresh else '陈旧'}"
          + (f"（{'、'.join(orphan_ids)}）" if orphan_ids else ""))
    for name, ok, detail in orphan_selftest:
        mark = "PASS" if ok else "FAIL"
        line = f"  [{mark}] {name}"
        if detail and not ok:
            line += f"   ← {detail}"
        print(line)
    for p in problems:
        print(f"  [RED] {p}")
    if problems:
        return emit("reject", {"formulas": len(formulas), "covered": len(covered),
                               "legacy": len(legacy), "plates": len(plates),
                               "plates_referenced": len(referenced),
                               "sealed": sealed_ids,
                               "device_orphans": orphan_ids,
                               "problems": problems}, 1)
    return emit("ok", {"formulas": len(formulas), "covered": len(covered),
                       "legacy": len(legacy), "plates": len(plates),
                       "plates_referenced": len(referenced),
                       "sealed": sealed_ids, "device_orphans": [],
                       "problems": []}, 0)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

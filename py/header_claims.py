#!/usr/bin/env python3
"""防漂门（header-claims）——头注声明与代码检查逐条对表，缺检查即红。

用法：
    python3 header_claims.py --check     # 对表＋锚点在位＋检查真跑＋负例五型自证
    python3 header_claims.py --list      # 打印每条声明与对应检查（人读，不做判定）
退出码：0＝全绿；1＝有红；2＝用法错或内部异常。
stdout 末行输出单行 JSON（tool/status/detail/forms_pending）。

为什么要有这道门（批 25 红队实测）：法册头注写着「id==locator 且 loading≠derived 即整册拒载」，
代码里没有这条检查；头注说「全文哈希」，实现只哈希 kinds 行；头注说「加载即验未知 kind」，
实际在装配时才验。**声明与实现各漂各的，谁都不红**——因为没有任何机器把两面对起来。

判据（判据面住 header-claims.toml（core_law 键），实现住声明检查件 claim_checks）：
  1. 每条 [[claim]] 必有 id／where／anchor／claim／check／status，键闭集、id 唯一；
  2. anchor 必须逐字出现在 where 件里——法册那句改了而本表没改＝红（声明与检查脱钩）；
  3. check 必须登记在声明检查件（claim_checks）且**本次真跑**；返回 false 或抛异常＝红；
  4. 登记了却无人引用的检查也红（白写的检查＝不受门，等于假门）；
  5. [[todo]] 是明确「没做」的候办（必带 id／what／why_not／next），不是承诺——
     已实现的承诺不许留在 todo，没实现的承诺不许留在 claim。
负例五型（内存坏料自证，闸可杀不是自证）：删 check 字段／check 未登记／检查实现被删／
锚点失配／检查无人引用——每型都必须被抓到，漏一型本门自红。
"""
from __future__ import annotations

import copy
import json
import sys
import tomllib
from pathlib import Path

from boot import repo_root, paths as _paths  # noqa: E402  唯一 bootstrap

ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)
#: 仓根锚＝向路径源要（注册表自带的仓根锚；模块级 ROOT 变量不参与路径拼装）。
REPO_ANCHOR = PATHS.root
sys.path.insert(0, str(PATHS.get("toolkit_devices")))
import claim_checks  # noqa: E402

CLAIMS = PATHS.join("core_law", "header-claims.toml")
TOOL = "header-claims"

CLAIM_KEYS = frozenset({"id", "where", "anchor", "claim", "check", "status"})
TODO_KEYS = frozenset({"id", "what", "why_not", "next"})
STATUSES = frozenset({"implemented", "declared-limit"})


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


# ==========================================================================
# 一、装载（失败关闭）
# ==========================================================================
def load(path: Path = CLAIMS) -> tuple[dict, list[str]]:
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}, [f"声明对表不在场：{path}"]
    except (OSError, tomllib.TOMLDecodeError) as e:
        return {}, [f"声明对表读不了：{e}"]

    problems: list[str] = []
    meta = doc.get("meta")
    if not isinstance(meta, dict):
        problems.append("缺 [meta] 段")
    else:
        for f in ("schema", "ruling"):
            if not (isinstance(meta.get(f), str) and meta[f].strip()):
                problems.append(f"[meta] 缺 {f}")
    claims = doc.get("claim")
    if not isinstance(claims, list) or not claims:
        problems.append("无任何 [[claim]]（空表不防漂）")
    return doc, problems


# ==========================================================================
# 二、对表（纯函数：claims＋检查表 → 问题清单；checks 参数供负例注入）
# ==========================================================================
def evaluate(doc: dict, checks: dict | None = None,
             root: Path | None = None) -> list[str]:
    checks = claim_checks.CHECKS if checks is None else checks
    root = REPO_ANCHOR if root is None else root
    problems: list[str] = []
    seen: set[str] = set()
    referenced: set[str] = set()
    texts: dict[str, str | None] = {}

    for i, row in enumerate(doc.get("claim") or [], start=1):
        tag = f"[[claim]] 第 {i} 条"
        if not isinstance(row, dict):
            problems.append(f"{tag} 不是表")
            continue
        missing = CLAIM_KEYS - set(row)
        if missing:
            problems.append(f"{tag} 缺键 {sorted(missing)}")
            continue
        extra = set(row) - CLAIM_KEYS
        if extra:
            problems.append(f"{tag} 多键 {sorted(extra)}（键闭集，防拼写走私）")
        cid = row["id"]
        if not (isinstance(cid, str) and cid.strip()):
            problems.append(f"{tag} id 须非空字符串")
            continue
        if cid in seen:
            problems.append(f"claim id 重复：{cid}")
        seen.add(cid)
        if row["status"] not in STATUSES:
            problems.append(f"{cid}：status 不在 {sorted(STATUSES)}")
        for f in ("where", "anchor", "claim"):
            if not (isinstance(row[f], str) and row[f].strip()):
                problems.append(f"{cid}：{f} 须非空字符串")

        # 锚点：法册里必须逐字有这句（声明被改＝当场红，逼两边同批动）
        where = row["where"]
        if not (isinstance(where, str) and where.strip()):
            problems.append(f"{cid}：where 须非空字符串")
        else:
            if where not in texts:
                p = root / where
                texts[where] = p.read_text(encoding="utf-8") if p.is_file() else None
            text = texts[where]
            if text is None:
                problems.append(f"{cid}：where {where} 不在场（锚点无处可对）")
            elif row["anchor"] not in text:
                problems.append(f"{cid}：锚点不在 {where}——法册那句改了，本表没跟上"
                                f"（声明与检查脱钩）")

        check = row["check"]
        if not (isinstance(check, str) and check.strip()):
            problems.append(f"{cid}：check 须非空字符串（声明无检查＝假门）")
            continue
        entry = checks.get(check)
        if entry is None:
            problems.append(f"{cid}：check {check!r} 未在声明检查件（claim_checks）登记"
                            f"（或实现被删）")
            continue
        referenced.add(check)
        desc, fn = entry
        try:
            result = fn()
        except Exception as e:  # noqa: BLE001 — 检查炸了同样是红，不许当通过
            problems.append(f"{cid}：检查 {check}（{desc}）抛异常：{e}")
            continue
        if not (isinstance(result, tuple) and len(result) == 2):
            problems.append(f"{cid}：检查 {check} 返回形不合（须 (ok, detail)）")
        elif not result[0]:
            problems.append(f"{cid}：检查 {check} 未通过——{result[1]}")

    for dead in sorted(set(checks) - referenced):
        problems.append(f"检查 {dead} 已登记却无人引用（白写的检查＝假门："
                        f"要么挂 claim，要么删）")

    for i, todo in enumerate(doc.get("todo") or [], start=1):
        tag = f"[[todo]] 第 {i} 条"
        if not isinstance(todo, dict):
            problems.append(f"{tag} 不是表")
            continue
        missing = TODO_KEYS - set(todo)
        if missing:
            problems.append(f"{tag} 缺键 {sorted(missing)}（候办也要说清为什么没做）")
        if set(todo) - TODO_KEYS:
            problems.append(f"{tag} 多键 {sorted(set(todo) - TODO_KEYS)}")
    return problems


def _checks_with_product_snapshot() -> dict:
    """给本次 --check 一副复用的检查表：产品根只扫一次，负例判读仍逐次真跑。"""
    checks = dict(claim_checks.CHECKS)
    entry = checks.get("foreign_dependency_free")
    if entry is None:
        return checks
    desc, fn = entry
    snapshot: list[str] | None = None

    def run_with_snapshot() -> tuple[bool, str]:
        nonlocal snapshot
        if snapshot is None:
            snapshot = claim_checks._scan_product_roots(REPO_ANCHOR)
        return fn(snapshot)

    checks["foreign_dependency_free"] = (desc, run_with_snapshot)
    return checks


# ==========================================================================
# 三、负例自证（五型坏料，全内存；漏抓一型＝本门自红）
# ==========================================================================
def selftest(doc: dict, checks: dict | None = None) -> list[str]:
    checks = claim_checks.CHECKS if checks is None else checks
    problems: list[str] = []
    base = copy.deepcopy(doc)
    rows = base.get("claim") or []
    if not rows or not isinstance(rows[0], dict) or "check" not in rows[0]:
        return ["负例无法构造：对表里没有可用的 claim"]

    def caught(label: str, bad: dict, table: dict) -> None:
        if not evaluate(bad, checks=table):
            problems.append(f"负例未抓到：{label}（门对这类坏料不红＝假门）")

    bad = copy.deepcopy(base)                            # 型一：删 check 字段
    bad["claim"][0].pop("check")
    caught("删 check 字段", bad, checks)

    bad = copy.deepcopy(base)                            # 型二：check 未登记
    bad["claim"][0]["check"] = "no-such-check"
    caught("check 未登记", bad, checks)

    used = rows[0]["check"]                              # 型三：检查实现被删
    if used in checks:
        reduced = {k: v for k, v in checks.items() if k != used}
        caught("检查实现被删", base, reduced)

    bad = copy.deepcopy(base)                            # 型四：锚点失配（法册那句改了）
    bad["claim"][0]["anchor"] = "这句话法册里根本不存在（负例）"
    caught("锚点失配", bad, checks)

    dead = dict(checks)                                  # 型五：登记了却无人引用
    dead["dead-check-fixture"] = ("负例夹具", lambda: (True, "ok"))
    caught("检查无人引用", base, dead)
    return problems


# ==========================================================================
# 四、入口
# ==========================================================================
def list_claims(doc: dict) -> None:
    print("声明 ↔ 检查（header-claims.toml（core_law 键）现况）：")
    for row in doc.get("claim") or []:
        if not isinstance(row, dict):
            continue
        print(f"  - {row.get('id', '?')}［{row.get('status', '?')}］{row.get('claim', '')}")
        print(f"      check={row.get('check', '?')}｜anchor 在 {row.get('where', '?')}")
    for row in doc.get("todo") or []:
        if isinstance(row, dict):
            print(f"  - 候办 {row.get('id', '?')}（未实现）：{row.get('what', '')}")


def main(argv: list[str]) -> int:
    args = list(argv)
    if args == ["--list"]:
        doc, problems = load()
        if problems:
            for p in problems:
                print(f"  [FAIL] {p}")
            return emit("reject", problems, 1)
        list_claims(doc)
        return emit("ok", {"claims": len(doc.get("claim") or []),
                           "todos": len(doc.get("todo") or [])}, 0)
    if args != ["--check"]:
        return emit("usage", "header_claims.py --check｜--list", 2)

    doc, problems = load()
    if problems:
        for p in problems:
            print(f"  [FAIL] {p}")
        return emit("reject", {"load": problems}, 1)

    checks = _checks_with_product_snapshot()
    problems += evaluate(doc, checks=checks)
    problems += selftest(doc, checks=checks)
    rows = doc.get("claim") or []
    todos = doc.get("todo") or []
    for row in rows:
        if not isinstance(row, dict):
            continue
        mark = "PASS" if not any(str(row.get("id")) in p for p in problems) else "FAIL"
        print(f"  [{mark}] {row.get('id')} ← {row.get('check')}（{row.get('status')}）")
    for p in problems:
        print(f"  [FAIL] {p}")
    print(f"  {len(rows)} 条声明 × {len(claim_checks.CHECKS)} 个检查／{len(todos)} 条候办："
          f"{'绿' if not problems else '红'}（锚点在位、检查真跑、负例五型自证）")
    return emit("ok" if not problems else "reject",
                {"claims": len(rows), "checks": len(claim_checks.CHECKS),
                 "todos": len(todos), "failed": problems},
                0 if not problems else 1)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception as exc:  # noqa: BLE001 — 工具异常按用法错退出，不冒充绿
        sys.exit(emit("error", str(exc), 2))

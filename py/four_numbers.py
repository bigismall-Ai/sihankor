#!/usr/bin/env python3
"""四数报账（four-numbers）——一条命令现算法源的四层读数：形状、双向见证、推导边、机器证明。

用法：
    python3 py/four_numbers.py            # 现算四数＋语义降级＋欠账三态
    python3 py/four_numbers.py --md       # 另出一张可贴进报告的四行 Markdown 表
    python3 py/four_numbers.py --selftest # 负例自证：只有正例的假公式目录不进双向见证
退出码：0＝正常；1＝自证或组件失败；2＝用法错。
stdout 末行输出单行 JSON（tool／status／detail／forms_pending）。

四个数全部现算，不缓存、不抄常量：
  1. 形状：直接调 py/lean_sketch.py 的骨架类型检查（--all），取绿本与绿本里的公式数；
     不传 --semantic 的那一趟才叫「θ 骨架」。
  2. 双向见证：读 py/witness/*.toml 的夹具，数同一 fact 是否同时有 expected=true 与
     expected=false；只有单向夹具的公式不进这个数。
  3. 推导边：import py/derive_check.py 现跑（不重写求值器），取它的 edges／red／
     yellow_decided／yellow_undetermined。
  4. 机器证明：import py/certificates.py 的证据档位现算（proof／property／
     counterexample／none）。**公式级有定理**只认「证书／定理直接指向该 fact_id」——
     公理证书不算（引了已证公理只说明假设有证明，不说明公式成立）；扫
     core/law/axioms/analysis/ 里以该 fact 命名的定理／文件名，以及 certificate 里
     点名该 fact 的条目。

两条附注同样现算：
  · 语义降级数：lean_sketch --semantic --all 的 degraded 合计；
  · 欠账三态：certificates 的 green／yellow／red（红优先于黄、黄优先于绿）。
  · 公理底座齐全：该公式 axiom_context 全部 proof 档——只说明假设有证明，
    不等于公式成立，故降为附注、不占第四数。

纪律：只读不写盘（lean_sketch 的生成物写进系统临时目录，跑完即删）。
"""
from __future__ import annotations

import contextlib
import io
import json
import re
import shutil
import sys
import tempfile
import tomllib
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = Path(__file__).resolve().parent
MODEL_DIR = ROOT / "core" / "mathematical-model"
ANALYSIS_DIR = ROOT / "core" / "law" / "axioms" / "analysis"
TOOL = "four-numbers"

sys.path.insert(0, str(PY))
import certificates as cert  # noqa: E402  档位与欠账三态只此一份
import derive_check as derive  # noqa: E402  推导边求值器不重写
import lean_sketch as sketch  # noqa: E402  骨架类型检查只此一份
import witness as wit  # noqa: E402  夹具加载与见证口径只此一份

TIERS = ("proof", "property", "counterexample", "none")


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


def _temp_lean_root(prefix: str) -> Path:
    """临时 Lean 根：抄一份 lean-toolchain，免得 elan 每次现找工具链（实测慢十倍）。"""
    tmp = Path(tempfile.mkdtemp(prefix=prefix))
    toolchain = ROOT / "lean-toolchain"
    if toolchain.is_file():
        (tmp / "lean-toolchain").write_text(toolchain.read_text(encoding="utf-8"),
                                            encoding="utf-8")
    return tmp


def _run_captured(module, argv: list[str]) -> tuple[int, dict | None, str]:
    """跑一个在册工具的 main()，吞掉它的打印，取回它末行的 JSON。"""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = module.main(list(argv))
    text = buf.getvalue()
    payload = None
    for line in reversed([ln for ln in text.splitlines() if ln.strip()]):
        if line.startswith("{"):
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            break
    return code, payload, text


# ==========================================================================
# 一、形状：θ 骨架类型检查（lean_sketch --all）
# ==========================================================================
def shape_stats() -> dict:
    """现跑骨架类型检查；生成物写系统临时目录，不落仓。"""
    old_root, old_out = sketch.ROOT, sketch.OUT
    tmp = _temp_lean_root("four-numbers-lean-")
    try:
        # lean_sketch 用 path.relative_to(ROOT) 记生成物路径；临时根只影响这一行显示。
        sketch.ROOT = tmp
        sketch.OUT = tmp / "generated" / "lean"
        code, payload, _ = _run_captured(sketch, ["--all"])
    finally:
        sketch.ROOT, sketch.OUT = old_root, old_out
        shutil.rmtree(tmp, ignore_errors=True)
    detail = (payload or {}).get("detail") or {}
    books = detail.get("books") or {}
    green = {name: row for name, row in books.items() if row.get("exit") == 0}
    return {
        "tool_status": (payload or {}).get("status"),
        "exit_code": code,
        "books": len(books),
        "green_books": len(green),
        "formulas": sum(int(row.get("formulas", 0)) for row in books.values()),
        "green_formulas": sum(int(row.get("formulas", 0)) for row in green.values()),
        "red_books": sorted(name for name in books if name not in green),
    }


# ==========================================================================
# 二、双向见证：同一 fact 是否正反夹具齐备
# ==========================================================================
def witness_stats(cases: list[dict]) -> dict:
    """按 fact 聚合 expected；只有正例或只有反例的都单列，不混进 both。"""
    by_fact: dict[str, set[bool]] = {}
    for case in cases:
        by_fact.setdefault(case["fact"], set()).add(bool(case.get("expected")))
    both = sorted(f for f, s in by_fact.items() if s == {True, False})
    positive_only = sorted(f for f, s in by_fact.items() if s == {True})
    negative_only = sorted(f for f, s in by_fact.items() if s == {False})
    return {"facts": len(by_fact), "both": len(both), "both_ids": both,
            "positive_only": positive_only, "negative_only": negative_only,
            "positive_only_count": len(positive_only),
            "negative_only_count": len(negative_only)}


def load_witness() -> list[dict]:
    return wit.load_cases_all(wit.WITNESS_DIR)


def witness_selftest() -> list[dict]:
    """负例自证：造一个只有正例的假公式目录（内存料），断言它不进双向见证。"""
    fake_fact_dir = [
        {"id": "FAKE-POS-1", "fact": "FAKE-ONLY-POS", "expected": True},
        {"id": "FAKE-POS-2", "fact": "FAKE-ONLY-POS", "expected": True},
    ]
    both_fact_dir = [
        {"id": "FAKE-BOTH-1", "fact": "FAKE-BOTH", "expected": True},
        {"id": "FAKE-BOTH-2", "fact": "FAKE-BOTH", "expected": False},
    ]
    stats = witness_stats(fake_fact_dir + both_fact_dir)
    checks = [
        {"name": "只有正例的假公式不进双向见证",
         "ok": "FAKE-ONLY-POS" not in stats["both_ids"]
               and stats["positive_only"] == ["FAKE-ONLY-POS"],
         "detail": f"both={stats['both_ids']}｜positive_only={stats['positive_only']}"},
        {"name": "正反齐备的假公式进双向见证",
         "ok": stats["both_ids"] == ["FAKE-BOTH"] and stats["facts"] == 2,
         "detail": f"both={stats['both_ids']}｜facts={stats['facts']}"},
    ]
    return checks


def theorem_selftest() -> list[dict]:
    """公式级有定理负例：引了已证公理但无自身定理的假公式，不混进这个数。"""
    formulas = [
        {"fact_id": "FAKE-ASSUMED-ONLY", "axiom_context": ["AX-OK"]},
        {"fact_id": "FAKE-PROVED", "axiom_context": ["AX-OK"]},
    ]
    fake_cert_doc = {"formula": [{"fact_id": "FAKE-PROVED",
                                  "provenance": {"certificate": {
                                      "prover": "lean4", "fact_id": "FAKE-PROVED"}}}],
                     "formula_certificate": [{"fact_id": "FAKE-PROVED"}]}
    cert_targets: set[str] = set()
    _walk_certificate_targets(fake_cert_doc, cert_targets)
    result = classify_formulas(formulas, {"AX-OK"}, cert_targets, {"FAKE_PROVED_lemma"})
    checks = [
        {"name": "引了已证公理但无自身定理的假公式不进公式级有定理",
         "ok": "FAKE-ASSUMED-ONLY" in result["base_covered"]
               and "FAKE-ASSUMED-ONLY" not in result["direct"],
         "detail": f"base_covered={result['base_covered']}｜direct={sorted(result['direct'])}"},
        {"name": "证书直接指向 fact_id 的假公式进公式级有定理",
         "ok": cert_targets == {"FAKE-PROVED"} and result["direct"] == {"FAKE-PROVED"},
         "detail": f"cert_targets={sorted(cert_targets)}｜direct={sorted(result['direct'])}"},
        {"name": "公式级证书（[[formula_certificate]]）的 fact_id 也进公式级有定理",
         "ok": cert_targets == {"FAKE-PROVED"},
         "detail": f"cert_targets={sorted(cert_targets)}"},
    ]
    return checks


# ==========================================================================
# 三、推导边：import derive_check 现跑，不重写求值器
# ==========================================================================
def derive_stats() -> dict:
    code, payload, _ = _run_captured(derive, [])
    detail = (payload or {}).get("detail") or {}
    return {
        "tool_status": (payload or {}).get("status"),
        "exit_code": code,
        "edges": detail.get("edges"),
        "red": detail.get("red"),
        "decided": detail.get("yellow_decided"),
        "undetermined": detail.get("yellow_undetermined"),
        "dangling_parents": detail.get("dangling_parents") or [],
    }


# ==========================================================================
# 四、机器证明：公理证书档位分布＋公式级有定理（直接指向 fact_id）
# ==========================================================================
CERT_TARGET_KEYS = ("fact_id", "fact", "target_fact", "formula_id")
CERT_COLLECT_KEYS = ("covers", "formulas")


def _walk_certificate_targets(node, out: set[str]) -> None:
    """递归找 certificate 表里点名 fact 的字段（不在 certificate 里的普通 fact_id 不算）。"""
    if isinstance(node, dict):
        certificate = node.get("certificate")
        if isinstance(certificate, dict):
            for key in CERT_TARGET_KEYS:
                value = certificate.get(key)
                if isinstance(value, str):
                    out.add(value)
            for key in CERT_COLLECT_KEYS:
                value = certificate.get(key)
                if isinstance(value, list):
                    out.update(item for item in value if isinstance(item, str))
        # 公式级证书（[[formula_certificate]]，P4-B 分档）：fact_id 直接点名该公式。
        for row in node.get("formula_certificate") or []:
            if isinstance(row, dict) and isinstance(row.get("fact_id"), str):
                out.add(row["fact_id"])
        for value in node.values():
            _walk_certificate_targets(value, out)
    elif isinstance(node, list):
        for value in node:
            _walk_certificate_targets(value, out)


def load_certificate_targets() -> set[str]:
    """读公理册与模型书里所有 certificate 表，收集它们直接点名的 fact_id。"""
    targets: set[str] = set()
    paths = sorted((ROOT / "core" / "law" / "axioms").glob("*.toml"))
    paths += sorted(MODEL_DIR.glob("*.toml"))
    for path in paths:
        _walk_certificate_targets(tomllib.loads(path.read_text(encoding="utf-8")), targets)
    return targets


def load_theorem_names() -> set[str]:
    """分析档里以公式命名的定理名／文件名（Lean 名不吃连字符，两种写法都收）。"""
    names: set[str] = set()
    for path in sorted(ANALYSIS_DIR.glob("*.lean")):
        names.add(path.stem)
        names.update(re.findall(r"^\s*(?:theorem|lemma)\s+([A-Za-z0-9_'.]+)",
                                path.read_text(encoding="utf-8"), re.M))
    return names


def _fact_variants(fact_id: str) -> set[str]:
    return {fact_id, fact_id.replace("-", "_"), fact_id.replace("_", "-")}


def _named_for_fact(name: str, fact_id: str) -> bool:
    for variant in _fact_variants(fact_id):
        if name == variant or name.startswith(variant + "_") or name.startswith(variant + "-"):
            return True
    return False


def direct_theorem_facts(fact_ids: list[str], cert_targets: set[str],
                         theorem_names: set[str]) -> set[str]:
    """公式级有定理：certificate 精确点名该 fact，或有定理／文件名以该 fact 命名。"""
    found: set[str] = set()
    for fact_id in fact_ids:
        variants = _fact_variants(fact_id)
        if variants & cert_targets:
            found.add(fact_id)
        elif any(_named_for_fact(name, fact_id) for name in theorem_names):
            found.add(fact_id)
    return found


def classify_formulas(formulas: list[dict], proof_axioms: set[str],
                      cert_targets: set[str], theorem_names: set[str]) -> dict:
    """两个数分开算，标签不许混：公理底座齐全 ≠ 公式级有定理。"""
    base_covered: list[str] = []
    base_without: list[str] = []
    fact_ids: list[str] = []
    for formula in formulas:
        fact_id = formula.get("fact_id", "?")
        fact_ids.append(fact_id)
        context = formula.get("axiom_context") or []
        if context and all(axiom in proof_axioms for axiom in context):
            base_covered.append(fact_id)
        else:
            base_without.append(fact_id)
    direct = direct_theorem_facts(fact_ids, cert_targets, theorem_names)
    return {"base_covered": base_covered, "base_without": base_without, "direct": direct}


def proof_stats() -> dict:
    rows = cert.evidence_rows()
    counted = Counter(row["tier"] for row in rows)
    tiers = {tier: counted.get(tier, 0) for tier in TIERS}
    proof_axioms = {row["axiom_id"] for row in rows if row["tier"] == cert.TIER_PROOF}

    formulas: list[dict] = []
    for path in sorted(MODEL_DIR.glob("*.toml")):
        formulas.extend(tomllib.loads(path.read_text(encoding="utf-8")).get("formula", []))
    result = classify_formulas(formulas, proof_axioms,
                               load_certificate_targets(), load_theorem_names())

    analysis_files = sorted(ANALYSIS_DIR.glob("*.lean"))
    analysis_theorems = sum(
        len(re.findall(r"^theorem\s", path.read_text(encoding="utf-8"), re.M))
        for path in analysis_files)

    return {
        "axioms": len(rows),
        "tiers": tiers,
        "formulas": len(formulas),
        "analysis_files": len(analysis_files),
        "analysis_theorems": analysis_theorems,
        "axiom_base": {"covered": len(result["base_covered"]),
                       "without": result["base_without"]},
        "formula_theorems": {"count": len(result["direct"]),
                             "facts": sorted(result["direct"])},
    }


# ==========================================================================
# 五、附注：语义降级数＋欠账三态
# ==========================================================================
def semantic_stats() -> dict:
    old_root, old_out = sketch.ROOT, sketch.OUT
    tmp = _temp_lean_root("four-numbers-lean-sem-")
    try:
        sketch.ROOT = tmp
        sketch.OUT = tmp / "generated" / "lean"
        code, payload, _ = _run_captured(sketch, ["--all", "--semantic"])
    finally:
        sketch.ROOT, sketch.OUT = old_root, old_out
        shutil.rmtree(tmp, ignore_errors=True)
    detail = (payload or {}).get("detail") or {}
    return {
        "tool_status": (payload or {}).get("status"),
        "exit_code": code,
        "degraded": detail.get("degraded"),
        "typed_books": len(detail.get("typed_books") or []),
        "fallback_books": len(detail.get("fallback_books") or []),
    }


def debt_stats() -> dict:
    rows = cert.evidence_rows()
    green = cert.evidenced_rows(rows)
    yellow = cert.debt_rows(rows)
    red = cert.falsified_rows(rows)
    state = "red" if red else ("yellow" if yellow else "green")
    return {"green": len(green), "yellow": len(yellow), "red": len(red),
            "state": state,
            "yellow_ids": [row["axiom_id"] for row in yellow],
            "red_ids": [row["axiom_id"] for row in red]}


# ==========================================================================
# 六、汇总与主流程
# ==========================================================================
def compute() -> dict:
    shape = shape_stats()
    wit_stats = witness_stats(load_witness())
    wit_stats.pop("both_ids", None)   # 明细只留计数与缺项；254 条名单不塞进 JSON
    der = derive_stats()
    prf = proof_stats()
    sem = semantic_stats()
    debt = debt_stats()
    return {"shape": shape, "witness": wit_stats, "derive": der, "proof": prf,
            "semantic": sem, "debt": debt}


def print_human(d: dict) -> None:
    shape, wit, der, prf = d["shape"], d["witness"], d["derive"], d["proof"]
    sem, debt = d["semantic"], d["debt"]
    print(f"  形状：{shape['green_formulas']}/{shape['formulas']} 条公式通过 θ 骨架类型检查"
          f"（{shape['green_books']}/{shape['books']} 本书绿）")
    print(f"  双向见证：{wit['both']}/{wit['facts']} 条公式正反夹具齐备"
          f"（只有正例 {wit['positive_only_count']}、只有反例 {wit['negative_only_count']}）")
    print(f"  推导边：{der['edges']} 条｜红 {der['red']}｜已判定 {der['decided']}"
          f"｜判不了 {der['undetermined']}")
    tiers = prf["tiers"]
    print(f"  机器证明：公理 {prf['axioms']} 条＝proof {tiers['proof']}／property "
          f"{tiers['property']}／counterexample {tiers['counterexample']}／none {tiers['none']}"
          f"｜公式级有定理 {prf['formula_theorems']['count']}/{prf['formulas']}")
    print(f"  语义降级：{sem['degraded']} 处（--semantic）")
    print(f"  欠账三态：{_state_cn(debt['state'])}（绿 {debt['green']}｜黄 {debt['yellow']}"
          f"｜红 {debt['red']}）")
    print(f"  附注·公理底座齐全：{prf['axiom_base']['covered']}/{prf['formulas']}"
          f"（只说明假设有证明，不等于公式成立）")


def _state_cn(state: str) -> str:
    return {"green": "绿", "yellow": "黄", "red": "红"}.get(state, state)


def md_table(d: dict) -> str:
    """四行 Markdown 表（可直接贴进报告）；数字与 JSON 同一份 detail。"""
    shape, wit, der, prf = d["shape"], d["witness"], d["derive"], d["proof"]
    tiers, sem, debt = prf["tiers"], d["semantic"], d["debt"]
    lines = [
        "## 四数报账",
        "",
        "| 数 | 读数 | 口径 |",
        "|---|---|---|",
        f"| 形状 | {shape['green_formulas']}/{shape['formulas']} 条公式"
        f"（{shape['green_books']}/{shape['books']} 本书绿） | lean_sketch 骨架类型检查 |",
        f"| 双向见证 | {wit['both']}/{wit['facts']} 条公式 | py/witness/*.toml 正反夹具 |",
        f"| 推导边 | {der['edges']} 条（红 {der['red']}／已判定 {der['decided']}"
        f"／判不了 {der['undetermined']}） | derive_check 现算 |",
        f"| 公式级有定理 | {prf['formula_theorems']['count']}/{prf['formulas']} 条公式"
        f" | 证书／定理直接指向 fact_id（公理证书不算） |",
        "",
        f"附注·公理 {prf['axioms']} 条：proof {tiers['proof']}／property "
        f"{tiers['property']}／counterexample {tiers['counterexample']}／none {tiers['none']}；"
        f"公理底座齐全 {prf['axiom_base']['covered']}/{prf['formulas']}"
        f"（只说明假设有证明，不等于公式成立）",
        f"语义降级 {sem['degraded']} 处（--semantic）｜欠账三态：{_state_cn(debt['state'])}"
        f"（绿 {debt['green']}／黄 {debt['yellow']}／红 {debt['red']}）",
    ]
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    want_md = False
    want_selftest = False
    rest = list(argv)
    while rest:
        arg = rest.pop(0)
        if arg in ("-h", "--help"):
            print(__doc__)
            return emit("ok", {"help": True}, 0)
        if arg == "--md":
            want_md = True
        elif arg == "--selftest":
            want_selftest = True
        else:
            return emit("usage", f"不认识的参数：{arg}（--md │ --selftest）", 2)

    checks = witness_selftest() + theorem_selftest()
    if want_selftest:
        for check in checks:
            print(f"  [{'PASS' if check['ok'] else 'FAIL'}] {check['name']}"
                  + ("" if check["ok"] else f"   ← {check['detail']}"))
        bad = [check for check in checks if not check["ok"]]
        return emit("reject" if bad else "ok", {"selftest": checks},
                    1 if bad else 0)

    try:
        detail = compute()
    except (OSError, tomllib.TOMLDecodeError, wit.EvalError) as exc:
        return emit("reject", {"error": f"现算失败：{exc}"}, 1)

    detail["selftest"] = checks
    if want_md:
        print(md_table(detail))
    else:
        print_human(detail)
        for check in checks:
            print(f"  [{'PASS' if check['ok'] else 'FAIL'}] {check['name']}")
    bad = (detail["shape"]["red_books"] or detail["derive"]["red"]
           or detail["derive"]["dangling_parents"]
           or any(not check["ok"] for check in checks))
    return emit("reject" if bad else "ok", detail, 1 if bad else 0)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

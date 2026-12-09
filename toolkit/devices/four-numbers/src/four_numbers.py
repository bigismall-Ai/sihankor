#!/usr/bin/env python3
"""四数报账（four-numbers）——一条命令现算法源的四层读数：形状、双向见证、推导边、机器证明。

用法：
    python3 four_numbers.py            # 现算四数＋语义降级＋欠账三态
    python3 four_numbers.py --md       # 另出一张可贴进报告的四行 Markdown 表
    python3 four_numbers.py --selftest # 负例自证：只有正例的假公式目录不进双向见证
退出码：0＝正常；1＝自证或组件失败；2＝用法错。
stdout 末行输出单行 JSON（tool／status／detail／forms_pending）。

四个数全部现算，不缓存、不抄常量：
  1. 形状：直接调 lean-sketch 设备（骨架类型检查 --all），取绿本与绿本里的公式数；
     不传 --semantic 的那一趟才叫「θ 骨架」。
  2. 双向见证：读见证夹具目录（witness_fixtures 键）的夹具，数同一 fact 是否同时有 expected=true 与
     expected=false；只有单向夹具的公式不进这个数。
  3. 推导边：import derive-check 设备现跑（不重写求值器），取它的 edges／red／
     yellow_decided／yellow_undetermined。
  4. 机器证明：import certificates 设备的证据档位现算（proof／property／
     counterexample／none）。**公式级有定理**只认「证书带链接件且链接件验过」——
     链接件把公式原文、定理语句与符号映射逐字对上；公理证书不算（引了已证公理
     只说明假设有证明，不说明公式成立）。**模型级定理**＝只有定理名＋证明、
     没有链接件的证书：只证某模型实例，不进公式级数。链接件坏掉记红、两端都不计。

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

from boot import repo_root, paths as _paths  # noqa: E402  唯一 bootstrap

ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)
#: 仓根锚＝向路径源要（注册表自带的仓根锚；模块级 ROOT 变量不参与路径拼装）。
REPO_ANCHOR = PATHS.root
MODEL_DIR = PATHS.get("core_mathematical_model")
ANALYSIS_DIR = PATHS.join("core_law", "axioms", "analysis")
#: 收敛率证明件（读必需件：按键取，不「取现名再钉回仓根」——R96.1④）。
RATE_FILE = PATHS.join("core_law", "axioms", "analysis", "ConvergenceRate.lean")
TOOL = "four-numbers"

sys.path.insert(0, str(PATHS.get("toolkit_devices")))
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
    toolchain = PATHS.get("lean_toolchain")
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
        sketch.OUT = tmp / PATHS.rel("generated", "lean")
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
    """公式级／模型级负例（C1 语句级链接批）：写真文件、走证书门同一套判法。

    三型（都不许混进公式级数）：
      ① 只有定理名＋证明、没有 link → 模型级；
      ② link 指向的公式与模型书对不上 → 红，两端都不计；
      ③ link 齐全且语句与公式对上 → 才算公式级（正例，防闸常闭）。
    """
    blob_proof = PATHS.join("core_law", "axioms", "BLOB-01.lean")
    no_link = {"fact_id": "BLOB-01", "theorem": "Blobstore.blob01_roundtrip",
               "prover": "lean4", "proof": PATHS.rel("core_law", "axioms", "BLOB-01.lean"),
               "check": "true", "hash": "sha256:" + cert.sha256(blob_proof)}
    no_link_status, _ = cert.statement_link_status(no_link)

    scopes: dict[str, dict] = {"BLOB-01": {"scope": cert.LINK_SCOPES[no_link_status]}}
    good_status = cert.LINK_STATUS_BROKEN
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_root = Path(tmpdir)
        links = tmp_root / cert.LINK_DIR
        links.mkdir(parents=True)
        rel_rate = Path(PATHS.rel("core_law", "axioms", "analysis", "ConvergenceRate.lean"))
        (tmp_root / rel_rate).parent.mkdir(parents=True)
        (tmp_root / rel_rate).write_text(RATE_FILE.read_text(encoding="utf-8"),
                                         encoding="utf-8")
        # ② 链接件重录的公式与模型书不一致（CONV-01 的真公式不写，改写成恒真式）。
        (links / "CONV-01-wrong.link.toml").write_text(
            '[statement_link]\n'
            'fact_id = "CONV-01"\ntheorem = "Analysis.conv01"\n'
            f'proof = "{PATHS.rel("core_law", "axioms", "analysis", "ConvergenceRate.lean")}"\n'
            'formula = "∀ x . x = x"\nstatement = "True"\n'
            'symbol_map = [ { symbol = "finite", lean = "Set.Finite" } ]\n',
            encoding="utf-8")
        wrong_cert = {"fact_id": "CONV-01", "theorem": "Analysis.conv01",
                      "prover": "lean4",
                      "proof": str(rel_rate),
                      "check": "true", "hash": "sha256:" + "0" * 64,
                      "link": f"{cert.LINK_DIR}/CONV-01-wrong.link.toml"}
        wrong_status, _ = cert.statement_link_status(wrong_cert, root=tmp_root)
        scopes["CONV-01"] = {"scope": cert.LINK_SCOPES[wrong_status]}

        # ③ 正例：公式、定理语句、符号桥全对上 → 才算公式级。
        (links / "CONV-01-good.link.toml").write_text(
            '[statement_link]\n'
            'fact_id = "CONV-01"\ntheorem = "Analysis.conv01"\n'
            f'proof = "{rel_rate}"\n'
            'formula = "((finite(Tests) ∧ (∀ s . F(s) ⊆ Tests)) → '
            'wf_subset(pow(Tests)))"\n'
            'statement = "{α State : Type*} {Tests : Set α} (hfin : Tests.Finite) '
            '(F : State → Set α) (_hsub : ∀ s, F s ⊆ Tests) : '
            'wf_subset (Set.powerset Tests)"\n'
            'symbol_map = [ { symbol = "finite", lean = "Set.Finite" }, '
            '{ symbol = "pow", lean = "Set.powerset" }, '
            '{ symbol = "wf_subset", lean = "wf_subset" } ]\n',
            encoding="utf-8")
        good_cert = {**wrong_cert, "link": f"{cert.LINK_DIR}/CONV-01-good.link.toml",
                     "hash": "sha256:" + cert.sha256(RATE_FILE)}
        good_status, _ = cert.statement_link_status(good_cert, root=tmp_root)

    formulas = [{"fact_id": "BLOB-01", "axiom_context": []},
                {"fact_id": "CONV-01", "axiom_context": []}]
    result = classify_formulas(formulas, set(), scopes, set())
    good_result = classify_formulas(formulas, set(),
                                    {"CONV-01": {"scope": cert.LINK_SCOPES[good_status]}},
                                    set())
    checks = [
        {"name": "只有定理名、没有 link 的证书算模型级、不进公式级",
         "ok": no_link_status == cert.LINK_STATUS_NONE
               and "BLOB-01" in result["model_level"]
               and "BLOB-01" not in result["formula_level"],
         "detail": f"link_status={no_link_status}｜model={sorted(result['model_level'])}"
                   f"｜formula={sorted(result['formula_level'])}"},
        {"name": "link 语句与公式对不上 → 红，两端都不计",
         "ok": wrong_status == cert.LINK_STATUS_BROKEN
               and "CONV-01" in result["broken"]
               and "CONV-01" not in result["formula_level"]
               and "CONV-01" not in result["model_level"],
         "detail": f"link_status={wrong_status}｜broken={sorted(result['broken'])}"},
        {"name": "只有链接件验过的证书才算公式级（正例不被误伤）",
         "ok": good_status == cert.LINK_STATUS_OK
               and good_result["formula_level"] == {"CONV-01"}
               and "CONV-01" not in good_result["model_level"],
         "detail": f"link_status={good_status}｜formula={sorted(good_result['formula_level'])}"},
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
# 四、机器证明：公理证书档位分布＋公式级／模型级两档（C1 语句级链接批）
# ==========================================================================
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


def load_formula_scopes() -> dict[str, dict]:
    """按证书现算每条公式的档位（C1 语句级链接批）：

      · formula＝证书带链接件且链接件验过（定理语句与公式对上）；
      · model  ＝证书有定理名＋证明，但没有链接件——只证某模型实例；
      · broken ＝证书写了 link 却验不过（证书门判红，两端都不计）。

    判法与证书门共用 certificates.statement_link_status，不另立一套口径。
    """
    scopes: dict[str, dict] = {}
    for _path, cert_row in cert.load_formula_certificates():
        status, detail = cert.statement_link_status(cert_row)
        fact_id = str(cert_row.get("fact_id", ""))
        scopes[fact_id] = {"scope": cert.LINK_SCOPES[status],
                           "link_status": status,
                           "theorem": str(cert_row.get("theorem", "")),
                           "link_detail": detail}
    return scopes


def classify_formulas(formulas: list[dict], proof_axioms: set[str],
                      cert_scopes: dict[str, dict],
                      theorem_names: set[str]) -> dict:
    """两个数分开算，标签不许混：公理底座齐全 ≠ 公式级有定理。

    formula_level 只收链接件验过的证书；没有 link 的证书如实落 model_level；
    只有定理名像（无证书）的单列 named_only，不混进任何一个数。
    """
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
    formula_level: set[str] = set()
    model_level: set[str] = set()
    broken: set[str] = set()
    for fact_id in fact_ids:
        scope = (cert_scopes.get(fact_id) or {}).get("scope")
        if scope == "formula":
            formula_level.add(fact_id)
        elif scope == "model":
            model_level.add(fact_id)
        elif scope == "broken":
            broken.add(fact_id)
    named_only = {fact_id for fact_id in fact_ids
                  if fact_id not in cert_scopes
                  and any(_named_for_fact(name, fact_id) for name in theorem_names)}
    return {"base_covered": base_covered, "base_without": base_without,
            "formula_level": formula_level, "model_level": model_level,
            "broken": broken, "named_only": named_only}


def proof_stats() -> dict:
    rows = cert.evidence_rows()
    counted = Counter(row["tier"] for row in rows)
    tiers = {tier: counted.get(tier, 0) for tier in TIERS}
    proof_axioms = {row["axiom_id"] for row in rows if row["tier"] == cert.TIER_PROOF}

    formulas: list[dict] = []
    for path in sorted(MODEL_DIR.glob("*.toml")):
        formulas.extend(tomllib.loads(path.read_text(encoding="utf-8")).get("formula", []))
    result = classify_formulas(formulas, proof_axioms,
                               load_formula_scopes(), load_theorem_names())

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
        "formula_theorems": {
            "formula": len(result["formula_level"]),
            "model": len(result["model_level"]),
            "formula_facts": sorted(result["formula_level"]),
            "model_facts": sorted(result["model_level"]),
            "broken": sorted(result["broken"]),
            "named_only": sorted(result["named_only"]),
        },
    }


# ==========================================================================
# 五、附注：语义降级数＋欠账三态
# ==========================================================================
def semantic_stats() -> dict:
    old_root, old_out = sketch.ROOT, sketch.OUT
    tmp = _temp_lean_root("four-numbers-lean-sem-")
    try:
        sketch.ROOT = tmp
        sketch.OUT = tmp / PATHS.rel("generated", "lean")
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
    ft = prf["formula_theorems"]
    print(f"  机器证明：公理 {prf['axioms']} 条＝proof {tiers['proof']}／property "
          f"{tiers['property']}／counterexample {tiers['counterexample']}／none {tiers['none']}"
          f"｜公式级有定理 {ft['formula']}/{prf['formulas']}"
          f"｜模型级定理 {ft['model']}/{prf['formulas']}")
    print("  附注·公式级＝证书带链接件且定理语句与公式对上；模型级＝只证了某模型实例"
          "（定理名＋证明可验，但证明的不是抽象公式本身）——两者不可混报"
          + (f"；链接件坏掉 {len(ft['broken'])} 条（证书门已红）" if ft["broken"] else ""))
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
    ft = prf["formula_theorems"]
    lines = [
        "## 四数报账",
        "",
        "| 数 | 读数 | 口径 |",
        "|---|---|---|",
        f"| 形状 | {shape['green_formulas']}/{shape['formulas']} 条公式"
        f"（{shape['green_books']}/{shape['books']} 本书绿） | lean_sketch 骨架类型检查 |",
        f"| 双向见证 | {wit['both']}/{wit['facts']} 条公式 | 见证夹具目录（witness_fixtures 键）正反夹具 |",
        f"| 推导边 | {der['edges']} 条（红 {der['red']}／已判定 {der['decided']}"
        f"／判不了 {der['undetermined']}） | derive_check 现算 |",
        f"| 公式级有定理 | {ft['formula']}/{prf['formulas']} 条公式"
        f" | 证书带可验链接件（定理语句与公式逐字对上） |",
        f"| 模型级定理 | {ft['model']}/{prf['formulas']} 条公式"
        f" | 只有定理名＋证明，只证某模型实例（不进公式级） |",
        "",
        "附注·公式级 vs 模型级：公式级要求链接件把公式原文、定理语句与符号映射逐字对上；"
        "模型级只证明某条具体模型（如往返实例）成立，不等于抽象公式本身成立——"
        "两者不可相加、不可互相顶替。"
        + (f"链接件坏掉 {len(ft['broken'])} 条（证书门已红）。" if ft["broken"] else ""),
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

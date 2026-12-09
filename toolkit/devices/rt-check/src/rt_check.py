#!/usr/bin/env python3
"""合拢门禁（rt_check）——回溯闭合的执法面：对已发布的索引面跑四检。

用法：
    python3 py/rt_check.py
退出码：0＝全绿；1＝有红；2＝用法错或工具异常。
stdout 末行输出单行 JSON（tool/status/detail/forms_pending）。

判据＝core/mathematical-model/roundtrip-closure.toml RT-02/03/04/05 的机械读法
（本门是执法不是立法，十条公式正文零改动；候办史见 RUL structure-and-rt §四）：

  RT-02 覆盖    每条 derived 断言都要被至少一条公式行回指：
                derived_to 为空＝无落点，红；有在册落点却没出现在任何回指列
                （渲染器漏渲／索引被改）＝静默丢失，红。
                derived_to 非空但落点全不在册归 RT-05 管（RT-07 口径：被在册
                公式认作源料才算炼过），RT-02 对其不叠红。
  RT-03 无走私  保守版：断言 terms 字段的每个词必须在词册（terms.toml 的 cn
                或别名）。词级切分不可机械判，索引行文本不切；公式符号与
                符号表对表那半面归符号门（symbols.py），不重复立。
  RT-04 回指可解 索引每个 ←M-xxx 必须在 claims.toml 对上号、disposition=
                derived、derived_to 含该行公式；指空即红。行缺回指列
                （旧版索引／渲染器回归）也红。
  RT-05 新鲜    claim 的 derived_to 指向的公式必须仍在册；公式删了 claim
                悬空即红。

纯函数纪律：rt_check 只吃（索引文本、断言行、词表、在册公式集），只吐红单，
不写盘一字。门面读已发布的 generated/model/model-index.md 并经 tide_poc 重派
在册集——索引没随渲本身就是陈旧，红（fail-closed，缺任一法源件亦红）。

负例夹具（全部内存坏料，测完盘上如初，摘要对表）：断言指空公式（RT-04 两型）、
claim 悬空（RT-05）、terms 不在册（RT-03）、derived 断言无落点＋丢回声（RT-02
两型）各证一次红——闸可杀，不是自证。
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
import sys
import tomllib
from pathlib import Path

from boot import repo_root, paths as _paths  # noqa: E402  唯一 bootstrap

ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)
PY = PATHS.get("toolkit_devices")
MODEL = PATHS.get("core_mathematical_model")
CLAIMS = MODEL / "_material" / "claims.toml"
TERMS = PATHS.join("core_law", "terms.toml")
INDEX = PATHS.join("generated", "model", "model-index.md")

TOOL = "rt_check"
LINE_HEAD_RE = re.compile(r"^- ([^｜]+)｜")
BACKREF_RE = re.compile(r"｜回指：←([^｜]*)$")


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


# ==========================================================================
# 一、rt_check 纯函数：四检，进出皆值，不碰盘
# ==========================================================================
def rt_check(index_text: str, claim_rows: list[dict],
             term_names: frozenset[str] | set[str],
             formula_ids: frozenset[str] | set[str]) -> tuple[list[str], dict]:
    """照 RT-02/03/04/05 口径对表。返回（红单，统计）。

    index_text＝已渲染的模型索引全文；claim_rows＝claims.toml 断言原始行；
    term_names＝词册可用名集（cn＋别名）；formula_ids＝在册公式 fact_id 集。
    """
    problems: list[str] = []
    claims: dict[str, dict] = {}
    for c in claim_rows:
        cid = c.get("id", "?")
        if cid in claims:
            problems.append(f"RT-04｜断言 id 重复：{cid}（对不上唯一的号）")
            continue
        claims[cid] = c

    # —— 索引面：逐公式行解析回指列（RT-04 的对象）——
    index_refs: dict[str, list[str]] = {}
    for ln in index_text.splitlines():
        if not ln.startswith("- "):
            continue
        m_head = LINE_HEAD_RE.match(ln)
        m_back = BACKREF_RE.search(ln)
        if m_head is None:
            continue
        fid = m_head.group(1)
        if m_back is None:
            index_refs[fid] = []
            problems.append(f"RT-04｜{fid} 行缺回指列（旧版索引或渲染器回归）")
            continue
        body = m_back.group(1)
        if body == "∅":
            index_refs[fid] = []
        elif body == "":
            index_refs[fid] = []
            problems.append(f"RT-04｜{fid} 行回指列空（须 ←M-xxx 或 ←∅）")
        else:
            index_refs[fid] = body.split(",")
    echoed = {cid for ids in index_refs.values() for cid in ids}

    # —— RT-04 回指可解：每个 ←M-xxx 对得上号 ——
    for fid, ids in sorted(index_refs.items()):
        for cid in ids:
            c = claims.get(cid)
            if c is None:
                problems.append(f"RT-04｜{fid} 行回指 ←{cid} 指空（claims.toml 对不上号）")
            elif c.get("disposition") != "derived":
                problems.append(f"RT-04｜{fid} 行回指 ←{cid} 非 derived 断言")
            elif fid not in c.get("derived_to", []):
                problems.append(f"RT-04｜{fid} 行回指 ←{cid} 对不上号"
                                f"（derived_to 不含 {fid}）")

    # —— RT-02 覆盖：derived 断言必有回声 ——
    for cid, c in sorted(claims.items()):
        if c.get("disposition") != "derived":
            continue
        if not c.get("derived_to"):
            problems.append(f"RT-02｜derived 断言 {cid} 无落点（derived_to 为空）")
        elif cid not in echoed and any(f in formula_ids for f in c["derived_to"]):
            problems.append(f"RT-02｜derived 断言 {cid} 无回声"
                            f"（有在册落点却未被任何公式行回指，静默丢失）")

    # —— RT-03 无走私（保守版）：断言 terms 对词册 ——
    for cid, c in sorted(claims.items()):
        for w in c.get("terms", []):
            if w not in term_names:
                problems.append(f"RT-03｜断言 {cid} 用词「{w}」不在词册"
                                f"（保守版：terms 字段对表）")

    # —— RT-05 新鲜：derived_to 指向的公式仍在册 ——
    for cid, c in sorted(claims.items()):
        for fid in c.get("derived_to", []):
            if fid not in formula_ids:
                problems.append(f"RT-05｜断言 {cid} 悬空"
                                f"（derived_to 指向不在册公式 {fid}）")

    stats = {"claims": len(claims),
             "derived": sum(1 for c in claims.values()
                            if c.get("disposition") == "derived"),
             "index_lines": len(index_refs),
             "backrefs": sum(len(ids) for ids in index_refs.values()),
             "formulas": len(formula_ids)}
    return problems, stats


# ==========================================================================
# 二、法源面装载（fail-closed：缺件即红，不跳过）
# ==========================================================================
def load_claim_rows() -> tuple[list[dict], list[str]]:
    if not CLAIMS.is_file():
        return [], [f"缺材料册 {CLAIMS.relative_to(ROOT)}（fail-closed，不跳过）"]
    return tomllib.loads(CLAIMS.read_text(encoding="utf-8")).get("claim", []), []


def load_term_names() -> tuple[frozenset[str], list[str]]:
    if not TERMS.is_file():
        return frozenset(), [f"缺词册 {TERMS.relative_to(ROOT)}（fail-closed，不跳过）"]
    rows = tomllib.loads(TERMS.read_text(encoding="utf-8")).get("term", [])
    if not rows:
        return frozenset(), ["词册为空（fail-closed，不跳过）"]
    names = {r["cn"] for r in rows if isinstance(r.get("cn"), str)}
    for r in rows:
        names.update(a for a in r.get("aliases", []) if isinstance(a, str))
    return frozenset(names), []


def load_index_text() -> tuple[str, list[str]]:
    if not INDEX.is_file():
        return "", [f"缺索引面 {INDEX.relative_to(ROOT)}（fail-closed，不跳过；"
                    f"重渲请跑 py/tide_poc.py）"]
    return INDEX.read_text(encoding="utf-8"), []


def load_formula_ids() -> tuple[frozenset[str], list[str]]:
    sys.path.insert(0, str(PY))
    import tide_poc as tp  # 与 view.py／signoff.py 同款：只读重派，不写盘

    tp.reset_state()
    tp.load_axioms()
    recs = tp.load_records()
    try:
        tp.load_and_register(recs)
    except tp.LoadReject as e:
        return frozenset(), [f"模型册拒载，在册集不可派：{e}"]
    return frozenset(tp.REG), []


# ==========================================================================
# 三、负例夹具：四种坏料各证一次红（全部内存拷贝，测完盘上如初）
# ==========================================================================
def _digest(*paths: Path) -> str:
    h = hashlib.sha256()
    for p in paths:
        h.update(str(p.relative_to(ROOT)).encode("utf-8"))
        h.update(p.read_bytes() if p.exists() else b"\x00missing")
    return h.hexdigest()[:16]


def _fixtures(index_text: str, claim_rows: list[dict],
              term_names: frozenset[str], formula_ids: frozenset[str],
              ) -> list[tuple[str, bool, str]]:
    out: list[tuple[str, bool, str]] = []

    def rec(name: str, ok, detail: str = "") -> None:
        out.append((name, bool(ok), str(detail)))

    watched = [CLAIMS, TERMS, INDEX, *sorted(MODEL.glob("*.toml"))]
    before = _digest(*watched)

    problems, stats = rt_check(index_text, claim_rows, term_names, formula_ids)
    rec("基线绿（真料四检零红，坏料只进拷贝）", not problems,
        f"{stats}；{'；'.join(problems[:3])}")
    rec("纯函数确定（同料两跑红单字节同）",
        (lambda p2, s2: (p2, s2) == (problems, stats))(
            *rt_check(index_text, claim_rows, term_names, formula_ids)))

    some_fid = sorted(formula_ids)[0]  # 取一条在册公式做落点

    # —— RT-02 坏料一：derived 断言无落点（derived_to 为空）——
    bad_rows = list(claim_rows) + [{"id": "M-901", "text": "夹具：无落点。",
                                    "terms": [], "disposition": "derived",
                                    "derived_to": []}]
    p, _ = rt_check(index_text, bad_rows, term_names, formula_ids)
    rec("RT-02 可杀·derived 断言无落点即红",
        any("RT-02" in x and "M-901" in x and "无落点" in x for x in p),
        "；".join(x for x in p if "M-901" in x)[:120])

    # —— RT-02 坏料二：丢回声（索引被人抹掉一条真回指，静默丢失）——
    victim = "M-003"  # ONT-10 行的真回指（←M-001,M-003）
    bad_index = index_text.replace(f"←M-001,{victim}", "←M-001")
    p, _ = rt_check(bad_index, claim_rows, term_names, formula_ids)
    rec("RT-02 可杀·真回指被抹即红（静默丢失）",
        any("RT-02" in x and victim in x and "无回声" in x for x in p),
        "；".join(x for x in p if victim in x)[:120])

    # —— RT-03 坏料：terms 不在册 ——
    bad_rows = list(claim_rows) + [{"id": "M-902", "text": "夹具：走私词。",
                                    "terms": ["夹具走私词"], "disposition": "pending"}]
    p, _ = rt_check(index_text, bad_rows, term_names, formula_ids)
    rec("RT-03 可杀·terms 不在册即红",
        any("RT-03" in x and "M-902" in x for x in p),
        "；".join(x for x in p if "M-902" in x)[:120])

    # —— RT-04 坏料一：断言指空公式（回指号在 claims.toml 对不上）——
    bad_index = index_text.replace("←M-084", "←M-084,M-984")
    p, _ = rt_check(bad_index, claim_rows, term_names, formula_ids)
    rec("RT-04 可杀·回指 ←M-984 指空即红",
        any("RT-04" in x and "M-984" in x and "指空" in x for x in p),
        "；".join(x for x in p if "M-984" in x)[:120])

    # —— RT-04 坏料二：真号挂错行（derived_to 不含该公式）——
    bad_index = index_text.replace("｜回指：←M-084\n", "｜回指：←M-084,M-085\n")
    p, _ = rt_check(bad_index, claim_rows, term_names, formula_ids)
    rec("RT-04 可杀·真号挂错行（derived_to 不含该公式）即红",
        any("RT-04" in x and "M-085" in x and "对不上号" in x for x in p),
        "；".join(x for x in p if "M-085" in x)[:120])

    # —— RT-04 坏料三：行缺回指列（旧版索引）——
    old_line = next(ln for ln in index_text.splitlines()
                    if ln.startswith(f"- {some_fid}｜"))
    bad_index = index_text.replace(
        old_line, re.sub(r"｜回指：←[^｜]*$", "", old_line))
    p, _ = rt_check(bad_index, claim_rows, term_names, formula_ids)
    rec("RT-04 可杀·行缺回指列（旧版索引）即红",
        any("RT-04" in x and some_fid in x and "缺回指列" in x for x in p),
        "；".join(p[:2])[:120])

    # —— RT-05 坏料：claim 悬空（指向不在册公式）——
    bad_rows = list(claim_rows) + [{"id": "M-903", "text": "夹具：悬空。",
                                    "terms": [], "disposition": "derived",
                                    "derived_to": ["GONE-99"]}]
    p, _ = rt_check(index_text, bad_rows, term_names, formula_ids)
    rec("RT-05 可杀·derived_to 指向不在册公式即红（claim 悬空）",
        any("RT-05" in x and "M-903" in x and "GONE-99" in x for x in p),
        "；".join(x for x in p if "M-903" in x)[:120])

    rec("夹具不落盘（测完盘上如初，摘要对表）", before == _digest(*watched))
    return out


# ==========================================================================
# 四、CLI：法源面四检＋负例夹具
# ==========================================================================
def main(argv: list[str]) -> int:
    try:
        if argv:
            return emit("usage", "rt_check.py", 2)
        results: list[tuple[str, bool, str]] = []

        claim_rows, problems0 = load_claim_rows()
        term_names, problems1 = load_term_names()
        index_text, problems2 = load_index_text()
        formula_ids, problems3 = load_formula_ids()
        problems = problems0 + problems1 + problems2 + problems3

        stats: dict = {}
        if not problems:
            problems, stats = rt_check(index_text, claim_rows,
                                       term_names, formula_ids)
            if stats["index_lines"] != stats["formulas"]:
                problems.append(f"索引与在册不同宽（索引 {stats['index_lines']} 行 ≠ "
                                f"在册 {stats['formulas']} 条，索引未随渲）")
        results.append((f"四检（RT-02 覆盖／RT-03 无走私／RT-04 回指可解／"
                        f"RT-05 新鲜；回指 {stats.get('backrefs', 0)} 条）",
                        not problems, "；".join(problems[:5])))

        if not problems:
            results += _fixtures(index_text, claim_rows, term_names, formula_ids)

        passed = sum(1 for _, ok, _ in results if ok)
        for name, ok, detail in results:
            mark = "PASS" if ok else "FAIL"
            line = f"  [{mark}] {name}"
            if detail and not ok:
                line += f"   ← {detail}"
            print(line)
        print(f"\n  {passed}/{len(results)} 项通过")
        return emit("ok" if passed == len(results) else "reject",
                    {"problems": problems, "stats": stats,
                     "fixtures": {"pass": passed, "total": len(results)}},
                    0 if passed == len(results) else 1)
    except (OSError, ValueError, tomllib.TOMLDecodeError) as e:
        return emit("error", f"{type(e).__name__}: {e}", 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

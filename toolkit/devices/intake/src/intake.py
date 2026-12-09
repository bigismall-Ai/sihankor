#!/usr/bin/env python3
"""入库通道（intake）——把一条新公式从草稿送到「能不能入册」的判定。

用法：
    python3 intake.py --replay-all        # 回放现有模型：逐条重算身份并对表
    python3 intake.py book                # 读面：归属书表（前缀 → 书册文件）
    python3 intake.py check --draft <件>  # 读面：判一条草稿能不能入册（不落盘）
    python3 intake.py <draft.toml>        # 新条目干跑（不改任何文件）
    python3 intake.py <draft.toml> --write  # 过闸则写回模型书＋断言＋夹具
                                              # ＋自动生成签核包五件套（RUL signoff-packet）
退出码：0＝过；1＝拦；2＝用法错或工具异常。
（P3-B12 开口面：`book`／`check` 两条具名子命令——只读面，逐条有契约；
  `book`／`check` 为保留子命令名，位置参数形草稿请用别的文件名。）

草稿格式（TOML）：
    fact_id = "ONT-22"
    semantic_label = "……"
    expression = "……"
    gloss = "一句话，≤40 字。"
    axiom_context = ["AX-…"]
    derived_from = []            # 可选
    claim = "这条公式对应的人话断言。"   # 必填，写入材料册
    terms = ["组件"]                     # 可选，须在词册
    [[case]]                             # 至少一条见证
    id = "……"
    expected = true
    note = "……"
    [case.assign]
    ……
"""
from __future__ import annotations

import json
import re
import sys
import tomllib
from pathlib import Path

from boot import repo_root, paths as _paths  # noqa: E402  唯一 bootstrap

ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)
#: 仓根锚＝向路径源要（注册表自带的仓根锚；模块级 ROOT 变量不参与路径拼装）。
REPO_ANCHOR = PATHS.root
MODEL = PATHS.get("core_mathematical_model")
LAW = PATHS.get("core_law")
TERMS = PATHS.join("core_law", "terms.toml")
CLAIMS = PATHS.join("core_mathematical_model", "_material", "claims.toml")
SIG = PATHS.join("core_law", "signature.toml")
IDS = PATHS.join("generated", "model", "identities.tsv")

sys.path.insert(0, str(PATHS.get("toolkit_devices")))
import tide_poc as tp  # noqa: E402

BOOK = {
    "ONT": "layer-boundary.toml", "NPL": "nameplate-registry.toml",
    "TID": "tide-transaction.toml", "THM": "tide-transaction.toml",
    "GRA": "tide-transaction.toml", "AUD": "tide-transaction.toml",
    "RT": "roundtrip-closure.toml", "INT": "intent.toml",
    "EVI": "evidence.toml", "CTX": "context.toml", "AGT": "agent-runtime.toml",
    "ANC": "anchor-algebra.toml",
    "LSE": "lease.toml",
    # 批 55：MEM 前缀归宿（memory.toml）——散册批 I 的 MEM 族新条走此行入册。
    "MEM": "memory.toml",
    # 批 61：CONV 前缀归宿（session-convergence.toml）——会话收敛册（防缠斗
    # 数学面）；归册由近邻探针定形（CONV 六条 L1-L4 全空、L5 弱邻居 0.027–0.074
    # 指向 AGT 探活家族但语义对象不同——独立新册，见该册头注）。
    "CONV": "session-convergence.toml",
    # 活页账 v2 规矩册批：PGL 前缀归宿（ledger.toml）——页账法面（PGL-01..14），
    # 执法面 py/page_ledger/；归册依据见该册头注与 spec-page-ledger-v2.md §6。
    "PGL": "ledger.toml",
}


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": "intake", "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


def load_symbols() -> dict[str, dict]:
    rows = tomllib.loads(SIG.read_text(encoding="utf-8"))["symbol"]
    return {r["name"]: r for r in rows}


def load_terms() -> set[str]:
    doc = tomllib.loads(TERMS.read_text(encoding="utf-8"))
    out = set()
    for t in doc.get("term", []):
        out.add(t["cn"])
        out.update(t.get("aliases", []))
    return out


def load_claims() -> dict[str, list[str]]:
    doc = tomllib.loads(CLAIMS.read_text(encoding="utf-8"))
    out: dict[str, list[str]] = {}
    for c in doc.get("claim", []):
        for fid in c.get("derived_to", []):
            out.setdefault(fid, []).append(c["id"])
    return out


def used_symbols(expr: str) -> set[str]:
    return set(re.findall(r"([A-Za-zΑ-Ωα-ω][A-Za-zΑ-Ωα-ω0-9_.']*)\s*\(", expr))


def walk(ast, out_calls: list[tuple[str, int]], out_ids: list[str]) -> None:
    k = ast[0]
    if k == "call":
        out_calls.append((ast[1], len(ast[2])))
        for a in ast[2]:
            walk(a, out_calls, out_ids)
    elif k == "bin":
        walk(ast[2], out_calls, out_ids)
        walk(ast[3], out_calls, out_ids)
    elif k == "un":
        walk(ast[2], out_calls, out_ids)
    elif k == "quant":
        for _name, dom in ast[2]:
            if dom is not None:
                walk(dom, out_calls, out_ids)
        walk(ast[3], out_calls, out_ids)
    elif k == "tuple":
        for a in ast[1]:
            walk(a, out_calls, out_ids)
    elif k == "type":
        walk(ast[1], out_calls, out_ids)
        walk(ast[2], out_calls, out_ids)
    elif k == "id":
        out_ids.append(ast[1])


def lhs_name(ast) -> str | None:
    if ast[0] == "bin" and ast[1] in ("=", "⟺"):
        left = ast[2]
        if left[0] == "id":
            return left[1]
        if left[0] == "call":
            return left[1]
    return None


def boot() -> None:
    tp.reset_state()
    tp.load_axioms()
    tp.load_records()
    tp.load_and_register()


def replay_all() -> int:
    boot()
    current = {l.split("\t")[0]: l.split("\t")[2]
               for l in IDS.read_text(encoding="utf-8").splitlines()[1:] if l.strip()}
    bad = []
    for fid, f in sorted(tp.REG.items()):
        if current.get(fid) != f["identity"]:
            bad.append((fid, current.get(fid), f["identity"]))
    claims = load_claims()
    no_claim = [f for f in tp.REG if f not in claims]
    print(f"  公式 {len(tp.REG)}｜身份对上 {len(tp.REG) - len(bad)}｜无材料锚 {len(no_claim)}")
    for fid, old, new in bad[:10]:
        print(f"  [RED] {fid} 表 {old} ≠ 算 {new}")
    return emit("ok" if not bad else "reject",
                {"formulas": len(tp.REG), "identity_mismatch": bad,
                 "no_claim": no_claim}, 0 if not bad else 1)


def check_draft(draft: dict) -> tuple[list[str], dict]:
    problems: list[str] = []
    info: dict = {}
    fid = draft.get("fact_id")
    expr = draft.get("expression", "")
    if not fid or not expr:
        return ["缺 fact_id 或 expression"], info

    boot()
    if fid in tp.REG:
        problems.append(f"{fid} 已在册（入库通道只收新条目）")

    tier, canon = tp.canonical(expr)
    if tier != "alpha_normalized":
        problems.append("表达式解析不了（会退人档，不许入册）")
    info["canon"] = canon

    syms = load_symbols()
    try:
        ast = tp.Parser(tp.tokenize(expr)).parse()
    except tp.ExprError:
        ast = None
    calls: list[tuple[str, int]] = []
    ids: list[str] = []
    if ast is not None:
        walk(ast, calls, ids)

    unknown = sorted({n for n, _ in calls} - set(syms))
    if unknown:
        problems.append(f"用了符号表里没有的名字：{'、'.join(unknown)}")

    # 元数与种类：同名不许换签名；论域记号不许当函数调用
    for name, arity in sorted(set(calls)):
        row = syms.get(name)
        if not row:
            continue
        declared = row.get("arity")
        allowed = declared if isinstance(declared, list) else [declared]
        if arity not in allowed:
            problems.append(f"{name} 按 {arity} 元调用，表里申报 {allowed} 元")
        if row.get("kind") == "meta" or row.get("role") == "meta":
            problems.append(f"{name} 是论域记号，不许当函数调用")

    # 定义目标不许撞论域记号
    target = lhs_name(ast) if ast is not None else None
    if target and target in syms and (syms[target].get("kind") == "meta"
                                      or syms[target].get("role") == "meta"):
        problems.append(f"定义目标 {target} 是论域记号，不许重定义")

    prefix = fid.split("-")[0] if "-" in fid else ""
    if prefix not in BOOK:
        problems.append(f"编号前缀 {prefix!r} 没有归宿（BOOK 里没有这本）")

    for a in draft.get("axiom_context", []):
        if a not in tp.AXIOMS:
            problems.append(f"公理指针不存在：{a}")
    for d in draft.get("derived_from", []):
        if d not in tp.REG:
            problems.append(f"推导上游不在册：{d}")

    ok, why = tp.gloss_lint(draft.get("gloss", ""))
    if not ok:
        problems.append(f"人话不合规：{why}")

    claim = draft.get("claim", "").strip()
    if not claim:
        problems.append("缺材料断言（claim）")
    terms = load_terms()
    missing_terms = [t for t in draft.get("terms", []) if t not in terms]
    if missing_terms:
        problems.append(f"词不在册：{'、'.join(missing_terms)}")

    cases = draft.get("case", [])
    if not cases:
        problems.append("缺见证夹具（至少一条）")

    if not problems:
        ups = [tp.REG[d]["identity"] for d in draft.get("derived_from", [])]
        t, c, ident = tp.derive_identity(fid, expr, draft.get("axiom_context", []), ups)
        info["identity"] = ident
        if ident in tp.IDENT2FACT:
            problems.append(f"身份撞车：与 {tp.IDENT2FACT[ident]} 同身份")
        elif t == "alpha_normalized":
            # 第二规范形判重（RUL dedup-and-replace）：canon 不同而自由变量换名等价，干跑即拦
            cf_tier, cf = tp.canon_free(expr)
            if cf_tier == "alpha_normalized":
                twin = tp.FREE2FACT.get((cf, tuple(sorted(draft.get("axiom_context", [])))))
                if twin is not None and tp.REG[twin]["canon"] != c:
                    problems.append(f"自由变量换名等价：与 {twin} 同形（canon 不同、自由变量同构）")
    return problems, info


def _toml_scalar(value) -> str:
    """TOML 标量：布尔/数字不加引号，字符串加引号；工具面保真，不改判据。"""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    return f'"{value}"'


def _toml_key(k: str) -> str:
    """TOML 键：带点键加引号（裸点键会被读成嵌套表，照 INT-02 口径；
    引号键与无点裸键语义同，只修键面不动其他语义）。"""
    return f'"{k}"' if "." in k else k


def write_draft(draft: dict, info: dict) -> None:
    fid = draft["fact_id"]
    book = BOOK.get(fid.split("-")[0])
    if not book:
        raise ValueError(f"未知编号前缀：{fid}")
    formula = ["", "[[formula]]",
               f'fact_id = "{fid}"',
               f'semantic_label = "{draft["semantic_label"]}"',
               f'expression = "{draft["expression"]}"',
               f'gloss = "{draft["gloss"]}"']
    if draft.get("derived_from"):
        formula.append('derived_from = [' + ", ".join(f'"{d}"' for d in draft["derived_from"]) + ']')
    formula.append('axiom_context = [' + ", ".join(f'"{a}"' for a in draft["axiom_context"]) + ']')
    with open(MODEL / book, "a", encoding="utf-8") as f:
        f.write("\n".join(formula) + "\n")

    existing = [c["id"] for c in tomllib.loads(CLAIMS.read_text(encoding="utf-8")).get("claim", [])]
    nums = [int(c.split("-")[1]) for c in existing if c.startswith("M-") and c.split("-")[1].isdigit()]
    claim_id = f"M-{max(nums, default=0) + 1:03d}"
    with open(CLAIMS, "a", encoding="utf-8") as f:
        f.write(f'\n[[claim]]\nid = "{claim_id}"\ntext = "{draft["claim"]}"\n')
        f.write('terms = [' + ", ".join(f'"{t}"' for t in draft.get("terms", [])) + ']\n')
        f.write(f'disposition = "derived"\nderived_to = ["{fid}"]\n')

    witness = ["# 入库通道写入的见证夹具", ""]
    for c in draft["case"]:
        witness.append("[[case]]")
        witness.append(f'id = "{c["id"]}"')
        witness.append(f'fact = "{fid}"')
        witness.append(f'expected = {str(c["expected"]).lower()}')
        witness.append(f'note = "{c.get("note", "")}"')
        if c.get("assign"):
            witness.append("[case.assign]")
            for k, v in c["assign"].items():
                if isinstance(v, bool):
                    witness.append(f'{_toml_key(k)} = ' + str(v).lower())
                elif isinstance(v, (list, tuple)):
                    witness.append(f'{_toml_key(k)} = [' + ", ".join(f'"{x}"' for x in v) + ']')
                elif isinstance(v, (int, float)):
                    witness.append(f'{_toml_key(k)} = {v}')
                else:
                    witness.append(f'{_toml_key(k)} = "{v}"')
        if c.get("domains"):
            witness.append("[case.domains]")
            for k, v in c["domains"].items():
                witness.append(f'{_toml_key(k)} = [' + ", ".join(f'"{x}"' for x in v) + ']')
        for fn in c.get("fn", []):
            witness.append("[[case.fn]]")
            witness.append(f'name = "{fn["name"]}"')
            witness.append('args = [' + ", ".join(_toml_scalar(a) for a in fn.get("args", [])) + ']')
            value = fn.get("value")
            if isinstance(value, bool):
                witness.append("value = " + str(value).lower())
            elif isinstance(value, (list, tuple)):
                witness.append("value = [" + ", ".join(f'"{x}"' for x in value) + "]")
            else:
                witness.append("value = " + _toml_scalar(value))
        witness.append("")
    (PY / "witness" / f"{fid}.toml").write_text("\n".join(witness), encoding="utf-8")


def cmd_book() -> int:
    """读面：归属书表（前缀 → 书册文件）——调用方据此知道新条目该入哪本册。

    只读：不连库、不落件、不回放。
    """
    books = {str(k): str(v) for k, v in BOOK.items()}
    return emit("ok", {"books": books, "count": len(books),
                       "book_files": sorted(set(books.values()))}, 0)


def cmd_check(draft_arg: str) -> int:
    """读面：判一条草稿能不能入册（干跑，**不落盘**）。

    `--draft <件>`：草稿件路径（TOML）。缺件／坏 TOML 即用法错（退 2）；
    判读有红单即拦（退 1，`status="reject"`）；全绿即过（退 0）。
    """
    path = Path(draft_arg)
    if not path.is_file():
        return emit("usage", {"reason": f"草稿缺件：{draft_arg}"}, 2)
    try:
        with open(path, "rb") as f:
            draft = tomllib.load(f)
    except (tomllib.TOMLDecodeError, OSError) as exc:
        return emit("usage", {"reason": f"草稿读不了：{exc}"}, 2)
    problems, info = check_draft(draft)
    detail = {"draft": str(path), "problems": list(problems), "info": info}
    if problems:
        return emit("reject", detail, 1)
    return emit("ok", detail, 0)


def main(argv: list[str]) -> int:
    if not argv:
        return emit("usage", "intake.py --replay-all | book | "
                              "check --draft <件> | <draft.toml> [--write]", 2)
    if argv[0] == "--replay-all":
        return replay_all()
    if argv[0] == "book":
        if len(argv) > 1:
            return emit("usage", {"reason": f"用法错：book 不认参数 {argv[1:]}"}, 2)
        return cmd_book()
    if argv[0] == "check":
        rest = list(argv[1:])
        draft = ""
        while rest:
            if rest[0] == "--draft" and len(rest) > 1:
                draft = rest[1]
                rest = rest[2:]
                continue
            return emit("usage", {"reason": f"用法错：check 不认参数 {rest[0]!r}"}, 2)
        if not draft:
            return emit("usage", {"reason": "用法：intake check --draft <草稿件>"}, 2)
        return cmd_check(draft)

    path = Path(argv[0])
    with open(path, "rb") as f:
        draft = tomllib.load(f)
    problems, info = check_draft(draft)
    if problems:
        for p in problems:
            print(f"  [RED] {p}")
        return emit("reject", {"problems": problems}, 1)
    print(f"  [PASS] {draft['fact_id']} 可入册；身份 {info['identity']}")
    if "--write" in argv[1:]:
        import signoff as so  # 签核包五件套（RUL signoff-packet）：落盘成功自动产包
        before = so.repo_snapshot()          # 写盘前先照一张（包的 before 面）
        write_draft(draft, info)
        print("  已写回模型书／断言／夹具；提交后跑 python3 gates.py 复核")
        pol = so.load_policy()
        after = so.repo_snapshot()
        cls = so.classify(before, after, pol)
        packet = so.build_packet(before, after, cls, pol)
        ppath = so.write_packet_file(packet, draft["fact_id"], pol)
        print(f"  签核包五件套已生成 {ppath.relative_to(REPO_ANCHOR)}"
              f"（档 {packet['tier']}，处置 {packet['disposition']}，"
              f"包哈希 {packet['packet_hash'][:11]}…）")
        return emit("ok", {"fact_id": draft["fact_id"], "identity": info["identity"],
                           "written": True,
                           "packet": {"tier": packet["tier"],
                                      "disposition": packet["disposition"],
                                      "packet_hash": packet["packet_hash"],
                                      "path": str(ppath.relative_to(REPO_ANCHOR))}}, 0)
    return emit("ok", {"fact_id": draft["fact_id"], "identity": info["identity"],
                       "written": False}, 0)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

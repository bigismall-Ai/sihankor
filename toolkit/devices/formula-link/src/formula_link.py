#!/usr/bin/env python3
"""语句链接闸（formula-link）——定理类型必须就是同一棵 AST 渲染出的公式类型。

用法：
    python3 formula_link.py --check NPL-02      # 验一条（前置定义层＋证明＋链接断言，跑 lean）
    python3 formula_link.py --all               # 验全部带链接件的公式级证书＋负例自证
    python3 formula_link.py --render NPL-02     # 只打印同一棵 AST 渲染出的类型与绑定
    python3 formula_link.py --selftest          # 只跑负例（闸可杀，不自证）
退出码：0＝全绿；1＝有红；2＝用法错。

为什么要有这道闸（B1 批，2026-12-04）：
  证书门只核「定理名在证明文件里有声明」，C1 链接件只核「公式原文／定理语句／符号桥
  三处文字对得上」。两者都不核「定理的类型真的等于公式」。本条从**同一棵 AST**（与
  lean-sketch 设备语义档共用的解析器与翻译器）重新渲染公式类型，再把定理当证明项
  喂给 `example : <渲染类型> := <定理>`——Lean 只有在该类型与定理类型定义等价时才收。
  于是「把 ∧ 写成 ∨」「证成 True／证成别的命题」都当场红，且点名 fact_id。

组装规则（fail-closed，缺一即红）：
  · 定义层：链接件的 `prelude`（单文件）或 `preludes`（按序拼接的多文件）指向的 Lean 定义层；多文件用于“公共类型只定义一次、各书只落本书符号”的零 import 核心档；
  · 证明：链接件的 `proof` 文件，原样前置（只写 theorem，不重复定义）；
  · 断言：`example <渲染绑定> : <渲染类型> := <定理> <未落定义的绑定>`；
  · 链接件 `symbol_map` 里映射到定义层常量的符号（如 deny／ask／allow），
    在渲染绑定里不再当自由变量绑定——它们由定义层提供，这就是符号桥的含义。
禁管道、单命令直跑；证明器只在 CI 里被调用，不进运行时。
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

from boot import repo_root, paths as _paths  # noqa: E402  唯一 bootstrap

ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)
#: 仓根锚＝向路径源要（注册表自带的仓根锚；模块级 ROOT 变量不参与路径拼装）。
REPO_ANCHOR = PATHS.root
sys.path.insert(0, str(PATHS.get("toolkit_devices")))
import lean_sketch as sketch  # noqa: E402  同一棵 AST：复用语义档解析器／翻译器，不另写一套

LIND_DIR = PATHS.join("core_law", "axioms", "links")
LINK_TABLE = "statement_link"
TIMEOUT = 300
AXIOM_LINE = re.compile(r"^axiom\s+(\S+)\s*(.*)$")


class LinkError(Exception):
    """链接件／渲染／编译层面的红因（带人话说明）。"""


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": "formula-link", "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


def lean_binary() -> str | None:
    """找 lean：PATH 优先，退 ~/.elan/bin（与证书门同一口径）。"""
    for name in ("lean",):
        for d in os.environ.get("PATH", "").split(os.pathsep):
            if d and (Path(d) / name).is_file():
                return str(Path(d) / name)
        elan = Path.home() / ".elan" / "bin" / name
        if elan.is_file():
            return str(elan)
    return None


def load_link(fact_id: str) -> dict:
    path = LIND_DIR / f"{fact_id}.link.toml"
    if not path.is_file():
        raise LinkError(f"链接件不存在：{path.relative_to(ROOT)}")
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise LinkError(f"链接件读不了：{path.relative_to(ROOT)}（{exc}）") from exc
    table = doc.get(LINK_TABLE)
    if not isinstance(table, dict):
        raise LinkError(f"链接件缺 [{LINK_TABLE}] 段：{path.relative_to(ROOT)}")
    return table


# --------------------------------------------------------------------------
# 同一棵 AST → 渲染类型（复用 lean_sketch 语义档；整册未定型即红，不拿旧骨架凑）
# --------------------------------------------------------------------------
_RENDER_CACHE: dict[str, dict[str, dict]] = {}


def _parse_binders(text: str) -> list[dict]:
    """把 `(i j : SId) (r : SId)` 拆成 [{names:[...], ty:"SId"}, ...]。

    绑定文本只含「括号组」；类型里可能再有括号（如 `List SClaim`），按括号深度切。
    """
    groups: list[dict] = []
    i = 0
    while i < len(text):
        if text[i].isspace():
            i += 1
            continue
        if text[i] != "(":
            raise LinkError(f"渲染绑定形不对：{text!r}")
        depth, j = 0, i
        while j < len(text):
            if text[j] == "(":
                depth += 1
            elif text[j] == ")":
                depth -= 1
                if depth == 0:
                    break
            j += 1
        if depth != 0:
            raise LinkError(f"渲染绑定括号不配：{text!r}")
        inner = text[i + 1:j].strip()
        names, sep, ty = inner.partition(" : ")
        if not sep or not names.strip() or not ty.strip():
            raise LinkError(f"渲染绑定缺名字／类型：{inner!r}")
        groups.append({"names": names.split(), "ty": ty.strip()})
        i = j + 1
    return groups


def render_book(book: dict) -> dict[str, dict]:
    """整本书渲染一次：{fact_id: {binders, prop}}。整册未定型即红。"""
    name = book["name"]
    if name in _RENDER_CACHE:
        return _RENDER_CACHE[name]
    sig = sketch.load_signature()
    sorts = sketch.load_sorts()
    symtypes = sketch.load_symbol_types(sig, sorts)
    freevars = sketch.load_free_var_types(sorts)
    src, meta = sketch.render_book_semantic(book, sig, sorts, symtypes, freevars=freevars)
    if meta.get("semantic") not in ("typed", "typed_skolem"):
        raise LinkError(f"书 {name} 语义档未定型（{meta.get('semantic')}）："
                        "没有真类型可做语句级链接（先修类型面，不许拿旧骨架凑）")
    facts = {f["fact_id"]: f for f in meta["facts"]}
    out: dict[str, dict] = {}
    for line in src.splitlines():
        m = AXIOM_LINE.match(line)
        if not m or not m.group(1).startswith("F_"):
            continue
        lean_name, tail = m.group(1), m.group(2)
        fact_id = next((fid for fid in facts
                        if sketch.axiom_name(fid) == lean_name), None)
        if fact_id is None:
            continue
        prop = facts[fact_id]["prop"]
        marker = ": " + prop
        if not tail.endswith(marker):
            raise LinkError(f"{fact_id}：渲染行切不出绑定／类型（{line[:120]}…）")
        binder_text = tail[: -len(marker)].strip()
        out[fact_id] = {"binders": _parse_binders(binder_text),
                        "prop": prop, "lean": lean_name}
    missing = sorted(set(facts) - set(out))
    if missing:
        raise LinkError(f"书 {name} 有公式没渲染出类型行：{missing}")
    _RENDER_CACHE[name] = out
    return out


def find_fact(fact_id: str) -> tuple[dict, dict]:
    """在模型书里找这条公式（返回书与公式记录）。"""
    for book in sketch.load_books():
        for rec in book["formulas"]:
            if rec["fact_id"] == fact_id:
                return book, rec
    raise LinkError(f"公式不在册：{fact_id}")


def render_type(fact_id: str, link: dict) -> dict:
    """同一棵 AST 渲染出的类型面：绑定（落掉符号桥常量）＋命题文本。"""
    book, _rec = find_fact(fact_id)
    rendered = render_book(book).get(fact_id)
    if rendered is None:
        raise LinkError(f"{fact_id}：本书渲染面里没有这条公式")
    bridge = {str((e or {}).get("symbol", "")).strip()
              for e in (link.get("symbol_map") or []) if (e or {}).get("symbol")}
    binders: list[dict] = []
    for group in rendered["binders"]:
        names = [n for n in group["names"] if n not in bridge]
        if names:
            binders.append({"names": names, "ty": group["ty"]})
    args = [n for group in binders for n in group["names"]]
    return {"binders": binders, "args": args, "prop": rendered["prop"],
            "lean": rendered["lean"]}


def binder_text(binders: list[dict]) -> str:
    return " ".join(f"({' '.join(g['names'])} : {g['ty']})" for g in binders)


def prelude_paths(fact_id: str, link: dict) -> list[Path]:
    """定义层出处：兼容单 `prelude`，并支持按序拼接的 `preludes`（缺件即红）。"""
    if "preludes" in link:
        rels = link.get("preludes")
        if not isinstance(rels, list) or not rels or not all(isinstance(x, str) and x.strip() for x in rels):
            raise LinkError(f"{fact_id}：preludes 必须是非空字符串数组")
    else:
        rel = str(link.get("prelude") or "").strip()
        if not rel:
            raise LinkError(f"{fact_id}：链接件缺 prelude／preludes（定义层出处）")
        rels = [rel]
    paths: list[Path] = []
    for rel in rels:
        path = PATHS.resolve_declared(rel.strip())
        if not path.is_file():
            raise LinkError(f"{fact_id}：定义层文件不存在：{rel}")
        paths.append(path)
    return paths


def build_check_source(fact_id: str, link: dict, proof_text: str,
                       prelude_text: str | None = None) -> str:
    """组装「定义层＋证明＋链接断言」的 Lean 源（全部原样前置，不改证明一字）。

    prelude_text 只供负例自证在内存里替换定义层常量值；生产调用不传，仍读盘上原件。
    多 prelude 与内存替换不可同时用（避免不知道替换哪一件）。
    """
    preludes = prelude_paths(fact_id, link)
    if prelude_text is not None and len(preludes) != 1:
        raise LinkError(f"{fact_id}：prelude_text 负例注入只支持单 prelude")
    prelude_sources = ([prelude_text] if prelude_text is not None
                       else [path.read_text(encoding="utf-8") for path in preludes])
    theorem = str(link.get("theorem") or "").strip()
    if not theorem:
        raise LinkError(f"{fact_id}：链接件缺 theorem")
    rendered = render_type(fact_id, link)
    head = binder_text(rendered["binders"])
    args = " ".join(rendered["args"])
    apply = f"{theorem} {args}".strip()
    return "\n".join([
        *prelude_sources,
        "",
        f"-- ── 证明（{link.get('proof')}，原样前置）────────────────────────────",
        proof_text,
        "",
        "-- ── 语句链接（语句链接闸机械生成，勿手改）──────────────────────",
        f"-- 同一棵 AST 渲染：{fact_id}",
        f"-- 定理类型必须定义等价于渲染类型；否则本行编译不过，整闸红。",
        f"example {head + ' ' if head else ''}: {rendered['prop']} := {apply}",
        "",
    ])


def run_lean_source(src: str) -> tuple[int, str]:
    binary = lean_binary()
    if binary is None:
        raise LinkError("环境缺件：lean 不在 PATH，也不在 ~/.elan/bin（未验，非证明失败）")
    try:
        proc = subprocess.run([binary, "--stdin"], input=src, capture_output=True,
                              text=True, timeout=TIMEOUT, cwd=ROOT)
    except subprocess.TimeoutExpired as exc:
        raise LinkError(f"环境缺件：lean 超时（>{TIMEOUT}s）") from exc
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def check_fact(fact_id: str, proof_text: str | None = None,
               prelude_text: str | None = None) -> tuple[bool, str, str]:
    """验一条：返回（过?, 说明, lean 原输出）。

    proof_text／prelude_text 仅供负例自证在内存里替换证明正文／定义层常量值。
    """
    link = load_link(fact_id)
    proof_rel = str(link.get("proof") or "").strip()
    if not proof_rel:
        raise LinkError(f"{fact_id}：链接件缺 proof")
    proof = PATHS.resolve_declared(proof_rel)
    if proof_text is None:
        if not proof.is_file():
            raise LinkError(f"{fact_id}：证明文件不存在：{proof_rel}")
        proof_text = proof.read_text(encoding="utf-8")
    src = build_check_source(fact_id, link, proof_text, prelude_text=prelude_text)
    code, output = run_lean_source(src)
    if code == 0:
        return True, f"{fact_id}：定理类型＝同一棵 AST 渲染（{link.get('theorem')}）", output
    errors = [ln.strip() for ln in output.splitlines() if ": error" in ln]
    why = errors[0] if errors else (output.strip().splitlines() or [f"lean 退出 {code}"])[-1]
    return False, f"{fact_id}：语句链接红——{why}", output


# --------------------------------------------------------------------------
# 覆盖闸：进入公式级线的书，每条公式必须 linked 或 assumed（没有第三态）
# --------------------------------------------------------------------------
ASSUMED_PATH = PATHS.join("core_law", "axioms", "links", "ASSUMED.toml")


def load_assumed() -> tuple[list[str], dict[str, dict], list[str]]:
    """读未证登记：返回（已入线的书名, {fact_id: 条目}, 装载问题）。"""
    if not ASSUMED_PATH.is_file():
        return [], {}, ["未证登记缺席：ASSUMED.toml（links 目录，core_law 键）不在场（fail-closed）"]
    try:
        doc = tomllib.loads(ASSUMED_PATH.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        return [], {}, [f"未证登记读不了：{exc}"]
    scope = (doc.get("scope") or {}).get("books")
    if not isinstance(scope, list) or not all(isinstance(b, str) for b in scope):
        return [], {}, ["未证登记缺 [scope].books（字符串数组）"]
    assumed: dict[str, dict] = {}
    problems: list[str] = []
    for entry in doc.get("assumed") or []:
        fid = str((entry or {}).get("fact_id", "")).strip()
        if not fid:
            problems.append("未证登记有条目缺 fact_id")
        elif fid in assumed:
            problems.append(f"未证登记重复：{fid}")
        else:
            assumed[fid] = entry
    return scope, assumed, problems


def coverage_problems(linked: set[str], assumed: set[str],
                      facts_by_book: dict[str, list[str]],
                      scope: list[str]) -> list[str]:
    """一态查（纯函数，负例可注入）：入线书每条公式必须 linked 或 assumed。"""
    problems: list[str] = []
    for book in scope:
        facts = facts_by_book.get(book)
        if facts is None:
            problems.append(f"未证登记点名的书不在册：{book}")
            continue
        for fid in facts:
            if fid not in linked and fid not in assumed:
                problems.append(f"{fid}：既没有链接件证书、也不在未证登记——第三态不许存在")
    for fid in sorted(assumed & linked):
        problems.append(f"{fid}：既登记 assumed 又挂了链接件证书——一态不许两写")
    return problems


def coverage_selftest(scope: list[str], assumed: set[str],
                      facts_by_book: dict[str, list[str]],
                      linked: set[str]) -> list[str]:
    """负例：把一条已链公式从 linked 里拿掉，覆盖闸必须点名。"""
    problems: list[str] = []
    sample = None
    for book in scope:
        for fid in facts_by_book.get(book, []):
            if fid in linked:
                sample = fid
                break
        if sample:
            break
    if sample is None:
        return ["覆盖闸负例无法构造：入线书里没有已链公式"]
    if not coverage_problems(linked - {sample}, assumed, facts_by_book, scope):
        problems.append(f"覆盖闸负例未抓到：拿掉 {sample} 的链接证书后仍绿")
    return problems


def all_formulas_by_book() -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for book in sketch.load_books():
        out[book["name"]] = [rec["fact_id"] for rec in book["formulas"]]
    return out


# --------------------------------------------------------------------------
# 负例自证：闸可杀，不自证（三种坏料都必须红，且点名 fact_id；正例必须绿）
# --------------------------------------------------------------------------
SELFTEST_FACT = "NPL-02"

# 0 元闭集常量的换值负例：把定义层常量改成别值，语句链接必须红。
# 这打的是「常量被偷换成自由参数／别的集合」的口子，不是改证明文字。
CONSTANT_VALUE_NEGATIVES = [
    ("CTX-23", "dropped_why_closed",
     "def dropped_why_closed : List Content := dropWhys",
     'def dropped_why_closed : List Content := [Content.raw "bad" [] 0 false]'),
    ("CTX-28", "context_slots_closed",
     "def context_slots_closed : List Nat := contextSlotOrders",
     "def context_slots_closed : List Nat := [21]"),
]


def constant_value_selftest() -> list[str]:
    problems: list[str] = []
    for fact_id, symbol, old, new in CONSTANT_VALUE_NEGATIVES:
        link = load_link(fact_id)
        prelude_rel = str(link.get("prelude") or "").strip()
        if not prelude_rel:
            problems.append(f"{fact_id}：常量负例缺 prelude")
            continue
        prelude = PATHS.resolve_declared(prelude_rel)
        if not prelude.is_file():
            problems.append(f"{fact_id}：常量负例的 prelude 不在场：{prelude_rel}")
            continue
        original = prelude.read_text(encoding="utf-8")
        if old not in original:
            problems.append(f"{fact_id}：常量负例找不到 {symbol} 的定义")
            continue
        mutated = original.replace(old, new, 1)
        ok, why, _out = check_fact(fact_id, prelude_text=mutated)
        if ok:
            problems.append(f"{fact_id}：常量 {symbol} 换值后闸仍绿")
        elif fact_id not in why:
            problems.append(f"{fact_id}：常量 {symbol} 换值红了但没点名：{why}")
    return problems


def selftest() -> list[str]:
    problems: list[str] = []
    try:
        prelude_paths(SELFTEST_FACT, {"preludes": []})
    except LinkError:
        pass
    else:
        problems.append("定义层负例未抓到：空 preludes 仍被接受")
    link = load_link(SELFTEST_FACT)
    proof = PATHS.resolve_declared(str(link.get("proof", "")))
    original = proof.read_text(encoding="utf-8")

    ok, _why, _out = check_fact(SELFTEST_FACT)
    if not ok:
        problems.append(f"正例被误伤：{SELFTEST_FACT} 未改一字却不绿")

    # 坏料①：把定理语句里的 ∧ 改成 ∨（用户点名的负例）。
    decl = re.search(r"theorem\s+" + re.escape(str(link.get("theorem", "")).rsplit(".", 1)[-1])
                     + r"\b", original)
    if not decl:
        problems.append("负例①无法构造：找不到定理声明")
    else:
        mutated = original[:decl.end()] + original[decl.end():].replace("∧", "∨", 1)
        if mutated == original:
            problems.append("负例①无法构造：定理语句里找不到 ∧")
        else:
            ok, why, _out = check_fact(SELFTEST_FACT, proof_text=mutated)
            if ok:
                problems.append("负例①未抓到：∧→∨ 后闸仍绿")
            elif SELFTEST_FACT not in why:
                problems.append(f"负例①红了但没点名：{why}")

    # 坏料②：定理证成 True（「证了别的」——只有名字对，语句不对）。
    head = re.search(r"theorem\s+" + re.escape(str(link.get("theorem", "")).rsplit(".", 1)[-1])
                     + r"\b[^:]*:", original)
    if not head:
        problems.append("负例②无法构造：找不到定理声明")
    else:
        mutated = original[:head.end()] + " True := trivial\n" + original[
            original.index("\n", head.end()) + 1:]
        ok, why, _out = check_fact(SELFTEST_FACT, proof_text=mutated)
        if ok:
            problems.append("负例②未抓到：证成 True 后闸仍绿")
        elif SELFTEST_FACT not in why:
            problems.append(f"负例②红了但没点名：{why}")
    problems.extend(constant_value_selftest())
    return problems


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def certified_facts_with_links() -> list[str]:
    facts: list[str] = []
    model_dir = PATHS.get("core_mathematical_model")
    for path in sorted(model_dir.glob("*.toml")):
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
        for cert in doc.get("formula_certificate", []):
            if str(cert.get("link") or "").strip():
                facts.append(str(cert.get("fact_id", "")))
    return facts


def linked_facts() -> set[str]:
    """证书门同一判法现算「公式级」集合（链接件验过的 fact_id）。"""
    import certificates as cert  # 局部 import：共用同一判法，不另立口径
    out: set[str] = set()
    for _path, row in cert.load_formula_certificates():
        status, _detail = cert.statement_link_status(row)
        if status == cert.LINK_STATUS_OK:
            out.add(str(row.get("fact_id", "")))
    return out


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__.strip().splitlines()[2])
        return emit("usage", "缺选择器：--check <fact_id> │ --all │ --render <fact_id> │ --selftest", 2)
    if argv[0] == "--selftest":
        problems = selftest()
        for p in problems:
            print(f"  [FAIL] {p}")
        print(f"  负例自证：{'红' if problems else '过'}"
              f"（正例 1＋坏料 {2 + len(CONSTANT_VALUE_NEGATIVES)}）")
        return emit("reject" if problems else "ok", {"problems": problems},
                    1 if problems else 0)
    if argv[0] == "--render" and len(argv) == 2:
        fact_id = argv[1]
        link = load_link(fact_id)
        rendered = render_type(fact_id, link)
        print(f"  {fact_id} 同一棵 AST 渲染：")
        print(f"    绑定：{binder_text(rendered['binders']) or '（无）'}")
        print(f"    类型：{rendered['prop']}")
        return emit("ok", {"fact_id": fact_id, "binders": binder_text(rendered["binders"]),
                           "prop": rendered["prop"]}, 0)
    if argv[0] == "--check" and len(argv) == 2:
        fact_id = argv[1]
        try:
            ok, why, output = check_fact(fact_id)
        except LinkError as exc:
            print(f"  [FAIL] {exc}")
            return emit("reject", {"fact_id": fact_id, "reason": str(exc)}, 1)
        print(f"  [{'PASS' if ok else 'FAIL'}] {why}")
        for line in output.strip().splitlines():
            print(f"  {line}")
        return emit("ok" if ok else "reject", {"fact_id": fact_id, "detail": why},
                    0 if ok else 1)
    if argv[0] == "--all":
        facts = certified_facts_with_links()
        if not facts:
            print("  [RED] 没有带链接件的公式级证书（fail-closed，不冒充绿）")
            return emit("reject", {"facts": []}, 1)
        reds: list[str] = []
        for fact_id in facts:
            try:
                ok, why, output = check_fact(fact_id)
            except LinkError as exc:
                ok, why, output = False, f"{fact_id}：{exc}", ""
            print(f"  [{'PASS' if ok else 'FAIL'}] {why}")
            for line in output.strip().splitlines():
                print(f"  {line}")
            if not ok:
                reds.append(fact_id)
        problems = selftest()

        # 一态查：入线书每条公式必须 linked 或 assumed（没有第三态）。
        scope, assumed, load_problems = load_assumed()
        linked = linked_facts()
        facts_by_book = all_formulas_by_book()
        cover = load_problems + coverage_problems(linked, set(assumed),
                                                  facts_by_book, scope)
        cover += coverage_selftest(scope, set(assumed), facts_by_book, linked)
        for p in cover:
            print(f"  [COVERAGE FAIL] {p}")
        problems += cover
        if scope:
            scoped = [f for b in scope for f in facts_by_book.get(b, [])]
            linked_in_scope = [f for f in scoped if f in linked]
            assumed_in_scope = [f for f in scoped if f in assumed]
            print(f"  一态覆盖：{len(linked_in_scope) + len(assumed_in_scope)}/{len(scoped)}"
                  f"（linked {len(linked_in_scope)}｜assumed {len(assumed_in_scope)}"
                  f"｜第三态 {len(scoped) - len(linked_in_scope) - len(assumed_in_scope)}）")

        print(f"  语句链接：{len(facts) - len(reds)}/{len(facts)} 绿"
              f"｜负例自证{'红' if problems else '过'}（正例 1＋坏料 3）")
        status = "ok" if not reds and not problems else "reject"
        return emit(status, {"facts": facts, "red": reds, "selftest": problems},
                    0 if status == "ok" else 1)
    return emit("usage", f"不认识的参数 {argv}", 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

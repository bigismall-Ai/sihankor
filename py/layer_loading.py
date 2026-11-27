#!/usr/bin/env python3
"""装载对表闸（layer-loading）——册↔码机器对表（ONT-03「总台独拼」组合声明）。

用法：
    python3 py/layer_loading.py             # 门面：符号面＋结构面＋见证面
    python3 py/layer_loading.py --selftest  # 负例自证（内存坏料：册改／码改／见证缺臂必红）
    python3 py/layer_loading.py --stats     # 读数
退出码：0＝绿；1＝有红；2＝用法错。

判据住 core/law/layer-boundary-loading.toml（符号期望集／AST 锚点／见证两臂），
代码只求值：AST 存在性／形态／计数／先后（结构断言），**判卷零 LLM**。
本闸**只验不改**：不改网关运行时行为，不写任何码面文件。

三面：
  ①符号面——从模型书 layer-boundary.toml 的 ONT-03 expression 机械抽符号集，
    与覆盖面册声明的期望符号集对表（册改了没跟上＝红）。
  ②结构面——每个符号在码侧 runtime/sihruntime/gateway.py 有 AST 锚点
    （网关是唯一拼装面、计划元素先过设备域 PLATES 才准拼）。
  ③见证面——同义副本 py/witness/layer-boundary.toml 里 ONT-03 有正反两臂。
"""
from __future__ import annotations

import ast
import json
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAW_PATH = ROOT / "core" / "law" / "layer-boundary-loading.toml"

#: 检查型闭集：kind → 允许的键（键闭集，防拼写走私）。
CHECK_KEYS: dict[str, set[str]] = {
    "class": {"kind", "name"},
    "method": {"kind", "class", "name"},
    "param": {"kind", "class", "method", "name"},
    "import": {"kind", "name"},
    "use": {"kind", "name", "in_class", "in_method", "min", "max", "outside_max"},
    "attr_use": {"kind", "name", "in_class", "in_method", "min", "max", "outside_max"},
    "subscript": {"kind", "name", "in_class", "in_method", "min", "max", "outside_max"},
    "before": {"kind", "first", "second", "in_class", "in_method"},
}

#: 标识符（含点链）——公式符号的机械抽法。
SYMBOL_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*")


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": "layer-loading", "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


# ---------------------------------------------------------------------------
# 一、法源侧读法（装载即验，失败关闭）
# ---------------------------------------------------------------------------
def load_law(path: Path = LAW_PATH) -> tuple[dict, list[str]]:
    """读覆盖面册（判据面）；段/键闭集缺一即红。"""
    problems: list[str] = []
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        return {}, [f"装载对表册读不了（fail-closed）：{exc}"]
    schema = doc.get("schema") or {}
    if not isinstance(schema, dict) or not schema.get("version"):
        problems.append("缺 [schema] 段（版本指针）——判据面没了")
    kinds = set(schema.get("check_kinds") or [])
    if not kinds:
        problems.append("[schema].check_kinds 缺（检查型闭集）")
    elif kinds != set(CHECK_KEYS):
        problems.append(f"[schema].check_kinds 与工具实现不闭合：册 {sorted(kinds)}"
                        f"／工具 {sorted(CHECK_KEYS)}")
    for sec in ("book", "witness_book"):
        block = doc.get(sec)
        if not isinstance(block, dict) or not block.get("path") or not block.get("fact_id"):
            problems.append(f"缺 [{sec}] 段（册路径＋fact_id）")
    rules = doc.get("rule")
    if not isinstance(rules, list) or not rules:
        problems.append("无 [[rule]] 段（对表规则缺位）")
        return doc, problems
    for i, rule in enumerate(rules, start=1):
        tag = f"[[rule]] 第 {i} 条 {rule.get('fact_id', '?')}"
        if not isinstance(rule, dict):
            problems.append(f"{tag} 不是表")
            continue
        extra = set(rule) - {"fact_id", "semantic_label", "symbols", "code", "mode",
                              "note", "checks"}
        if extra:
            problems.append(f"{tag} 多键 {sorted(extra)}")
        if not (isinstance(rule.get("fact_id"), str) and rule["fact_id"].strip()):
            problems.append(f"{tag} 缺 fact_id")
        syms = rule.get("symbols")
        if not (isinstance(syms, list) and syms and
                all(isinstance(s, str) and s.strip() for s in syms)):
            problems.append(f"{tag} symbols 须是非空字符串数组")
        checks = rule.get("checks")
        if checks is not None and not isinstance(checks, list):
            problems.append(f"{tag} checks 须为列表")
            continue
        for j, chk in enumerate(checks or [], start=1):
            ctag = f"{tag} checks[{j}]"
            if not isinstance(chk, dict):
                problems.append(f"{ctag} 不是表")
                continue
            kind = str(chk.get("kind") or "")
            if kind not in CHECK_KEYS:
                problems.append(f"{ctag} kind 越闭集：{kind!r}")
                continue
            extra = set(chk) - CHECK_KEYS[kind]
            if extra:
                problems.append(f"{ctag} 多键 {sorted(extra)}（型 {kind} 键闭集）")
    return doc, problems


def extract_symbols(expression: str) -> list[str]:
    """公式 expression 的符号集（机械抽：标识符含点链，去重排序）。"""
    return sorted(set(SYMBOL_RE.findall(str(expression or ""))))


def book_expression(book_text: str, fact_id: str) -> str | None:
    """从模型书正文取某条的 expression（取不到＝None）。"""
    try:
        doc = tomllib.loads(book_text)
    except tomllib.TOMLDecodeError:
        return None
    for rec in doc.get("formula", []) or []:
        if isinstance(rec, dict) and rec.get("fact_id") == fact_id:
            return str(rec.get("expression") or "")
    return None


# ---------------------------------------------------------------------------
# 二、码侧结构断言（AST，判卷零 LLM）
# ---------------------------------------------------------------------------
def _scope_nodes(tree: ast.AST, in_class: str | None, in_method: str | None):
    """作用域内的节点：全文件／class 体／class 内某方法体。"""
    if not in_class and not in_method:
        yield from ast.walk(tree)
        return
    cls = None
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == in_class:
            cls = node
            break
    if cls is None:
        return
    if not in_method:
        yield from ast.walk(cls)
        return
    for item in cls.body:
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name == in_method:
            yield from ast.walk(item)
            return


def _name_loads(nodes, name: str) -> list[int]:
    """作用域内该名被当作名字引用的行号（Name/Load）。"""
    return sorted(n.lineno for n in nodes
                  if isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, ast.Load))


def _attr_loads(nodes, name: str) -> list[int]:
    """作用域内该属性名被引用的行号（self.x）。"""
    return sorted(n.lineno for n in nodes
                  if isinstance(n, ast.Attribute) and n.attr == name)


def _subscript_loads(nodes, name: str) -> list[int]:
    """作用域内该名被当下标取的行号（名[键]）。"""
    return sorted(n.lineno for n in nodes
                  if isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name)
                  and n.value.id == name)


def _imported_names(tree: ast.AST) -> set[str]:
    """模块层 import 进来的名字。"""
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                out.add(alias.asname or alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                out.add(alias.asname or alias.name)
    return out


def _method_node(tree: ast.AST, cls_name: str, method_name: str):
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == cls_name:
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                        and item.name == method_name:
                    return item
    return None


def check_structure(source: str, checks: list[dict], tag: str) -> list[str]:
    """对一文件源码跑结构断言（返回红项清单）。"""
    problems: list[str] = []
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return [f"{tag}：码侧解析不了（fail-closed）：{exc}"]
    all_nodes = list(ast.walk(tree))
    for chk in checks:
        kind = str(chk.get("kind") or "")
        cls = chk.get("in_class")
        meth = chk.get("in_method")
        scope = list(_scope_nodes(tree, cls, meth))
        if kind == "class":
            names = [n.name for n in tree.body if isinstance(n, ast.ClassDef)]
            if chk.get("name") not in names:
                problems.append(f"{tag}：顶层无 class {chk.get('name')!r}")
        elif kind == "method":
            if _method_node(tree, str(chk.get("class")), str(chk.get("name"))) is None:
                problems.append(f"{tag}：class {chk.get('class')!r} 内无方法 "
                                f"{chk.get('name')!r}")
        elif kind == "param":
            node = _method_node(tree, str(chk.get("class")), str(chk.get("method")))
            if node is None:
                problems.append(f"{tag}：class {chk.get('class')!r} 内无方法 "
                                f"{chk.get('method')!r}")
            else:
                args = node.args
                names = ([a.arg for a in args.posonlyargs] + [a.arg for a in args.args] +
                         [a.arg for a in args.kwonlyargs])
                if chk.get("name") not in names:
                    problems.append(f"{tag}：方法 {chk.get('method')!r} 签名无形参 "
                                    f"{chk.get('name')!r}")
        elif kind == "import":
            if chk.get("name") not in _imported_names(tree):
                problems.append(f"{tag}：模块层未 import {chk.get('name')!r}")
        elif kind in ("use", "attr_use", "subscript"):
            name = str(chk.get("name"))
            if kind == "use":
                inside = _name_loads(scope, name)
            elif kind == "attr_use":
                inside = _attr_loads(scope, name)
            else:
                inside = _subscript_loads(scope, name)
            lo = chk.get("min")
            hi = chk.get("max")
            if lo is not None and len(inside) < int(lo):
                problems.append(f"{tag}：{kind} {name!r} 在作用域内出现 {len(inside)} 次"
                                f"（至少 {lo}）")
            if hi is not None and len(inside) > int(hi):
                problems.append(f"{tag}：{kind} {name!r} 在作用域内出现 {len(inside)} 次"
                                f"（至多 {hi}）")
            out_max = chk.get("outside_max")
            if out_max is not None:
                outside = len(_name_loads(all_nodes, name)) - len(_name_loads(scope, name))
                if outside > int(out_max):
                    problems.append(f"{tag}：{name!r} 在作用域外还有 {outside} 处引用"
                                    f"（至多 {out_max}）——唯一性破")
        elif kind == "before":
            first = _name_loads(scope, str(chk.get("first")))
            second = _name_loads(scope, str(chk.get("second")))
            if not first or not second:
                problems.append(f"{tag}：先后断言定不了位（{chk.get('first')}／"
                                f"{chk.get('second')} 在作用域内没出现）")
            elif first[0] >= second[0]:
                problems.append(f"{tag}：先后错位——{chk.get('first')} 首现行 {first[0]} "
                                f"不早于 {chk.get('second')} 首现行 {second[0]}")
    return problems


# ---------------------------------------------------------------------------
# 三、三面对表（册↔册／册↔码／见证面）
# ---------------------------------------------------------------------------
def check_loading(root: Path = ROOT, law: dict | None = None, law_path: Path = LAW_PATH,
                  book_text: str | None = None, code_text: str | None = None,
                  witness_text: str | None = None) -> list[str]:
    """装载对表全判读：符号面＋结构面＋见证面。"""
    problems: list[str] = []
    if law is None:
        law, law_problems = load_law(law_path)
        if law_problems:
            return law_problems
    book = law.get("book") or {}
    book_path = root / str(book.get("path") or "")
    try:
        text = book_text if book_text is not None else book_path.read_text(encoding="utf-8")
    except OSError as exc:
        return [f"模型书读不了（fail-closed）：{exc}"]

    for rule in law.get("rule") or []:
        if not isinstance(rule, dict):
            continue
        fid = str(rule.get("fact_id") or "")
        tag = f"{fid}"
        expression = book_expression(text, fid)
        if expression is None:
            problems.append(f"{tag}：模型书 {book.get('path')} 里没有这一条")
            continue
        got = extract_symbols(expression)
        want = sorted(set(rule.get("symbols") or []))
        if got != want:
            problems.append(f"{tag}：符号面偏离——册抽出 {got}，册声明 {want}"
                            f"（法源改了而对表册没跟上，或反之）")
        if str(rule.get("mode") or "") == "symbols-only":
            continue
        code_rel = str(rule.get("code") or "")
        if not code_rel:
            problems.append(f"{tag}：缺 code 路径（结构面无对表对象）")
            continue
        source = code_text
        if source is None:
            try:
                source = (root / code_rel).read_text(encoding="utf-8")
            except OSError as exc:
                problems.append(f"{tag}：码侧读不了（fail-closed）：{exc}")
                continue
        problems += check_structure(source, list(rule.get("checks") or []),
                                    f"{tag}@{code_rel}")

    witness = law.get("witness_book") or {}
    try:
        wtext = (witness_text if witness_text is not None
                 else (root / str(witness.get("path") or "")).read_text(encoding="utf-8"))
    except OSError as exc:
        return problems + [f"见证册读不了（fail-closed）：{exc}"]
    try:
        wdoc = tomllib.loads(wtext)
    except tomllib.TOMLDecodeError as exc:
        return problems + [f"见证册读不了（fail-closed）：{exc}"]
    arms = {bool(c["expected"]) for c in (wdoc.get("case") or [])
            if isinstance(c, dict) and c.get("fact") == witness.get("fact_id")
            and "expected" in c}
    want_arms = {bool(a) for a in (witness.get("require_arms") or [])}
    if not arms:
        problems.append(f"见证面：{witness.get('path')} 里没有 {witness.get('fact_id')} 的夹具")
    elif not want_arms.issubset(arms):
        problems.append(f"见证面：{witness.get('fact_id')} 缺臂——"
                        f"有 {sorted(arms)}，须含 {sorted(want_arms)}（负臂＝夹具有牙）")
    return problems


def selftest(root: Path = ROOT, law_path: Path = LAW_PATH) -> list[str]:
    """负例自证（内存坏料，不落盘）：册改／码改／见证缺臂，三型必红。"""
    problems: list[str] = []
    law, law_problems = load_law(law_path)
    if law_problems:
        return [f"负例无法构造：装载对表册本身有红 {law_problems[:2]}"]
    base = check_loading(root, law=law, law_path=law_path)
    if base:
        return [f"负例无法构造：基线本应无红，却有 {base[:3]}"]

    book_path = root / str((law.get("book") or {}).get("path"))
    book_text = book_path.read_text(encoding="utf-8")
    witness_path = root / str((law.get("witness_book") or {}).get("path"))
    witness_text = witness_path.read_text(encoding="utf-8")
    code_rel = next((str(r.get("code")) for r in law.get("rule") or []
                     if isinstance(r, dict) and r.get("code")), "")
    code_text = (root / code_rel).read_text(encoding="utf-8")

    # 型一：册改（组合声明改了、对表册没跟上）→ 必红
    mutated_book = book_text.replace("⊆ D", "⊆ E", 1)
    if mutated_book == book_text:
        problems.append("负例型一未抓到：册里找不到可改的组合声明文本")
    elif not check_loading(root, law=law, law_path=law_path, book_text=mutated_book):
        problems.append("负例型一未抓到：册改而闸不红")

    # 型二：码改（唯一拼装面被拆掉）→ 必红
    mutated_code = code_text.replace("IMPL[tool]", "RUN[tool]")
    if mutated_code == code_text:
        problems.append("负例型二未抓到：码里找不到可改的拼装调用")
    elif not check_loading(root, law=law, law_path=law_path, code_text=mutated_code):
        problems.append("负例型二未抓到：码改而闸不红")

    # 型三：见证缺负臂（假夹具）→ 必红
    mutated_witness = "\n".join(
        line for line in witness_text.splitlines()
        if not (line.strip().startswith("expected = false")))
    if mutated_witness == witness_text:
        problems.append("负例型三未抓到：见证册里找不到负臂可去")
    elif not check_loading(root, law=law, law_path=law_path, witness_text=mutated_witness):
        problems.append("负例型三未抓到：见证缺负臂而闸不红")
    return problems


def main(argv: list[str]) -> int:
    if argv not in ([], ["--stats"], ["--selftest"]):
        return emit("usage", "layer_loading.py [--stats|--selftest]", 2)
    law, law_problems = load_law()
    if law_problems:
        for p in law_problems:
            print(f"    - {p}")
        return emit("reject", {"law": law_problems}, 1)
    if argv == ["--selftest"]:
        problems = selftest()
        if problems:
            for p in problems:
                print(f"    - {p}")
            return emit("reject", {"selftest": problems}, 1)
        print("装载对表负例自证绿：册改／码改／见证缺臂，三型都红。")
        return emit("ok", {"selftest": "三型可杀"}, 0)
    problems = check_loading()
    rules = [r for r in law.get("rule") or [] if isinstance(r, dict)]
    anchored = [r for r in rules if r.get("code")]
    stats = {"rules": len(rules), "anchored": len(anchored),
             "symbols_only": len(rules) - len(anchored)}
    if problems:
        for p in problems:
            print(f"    - {p}")
        return emit("reject", {"problems": problems, "stats": stats}, 1)
    print(f"装载对表绿：规则 {len(rules)} 条（结构面对表 {len(anchored)} 条／"
          f"只对符号面 {len(rules) - len(anchored)} 条）；符号面＋结构面＋见证面全过。")
    return emit("ok", stats, 0)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

#!/usr/bin/env python3
"""代码 AST 判重索引（code_index）——probe --code 模式的执行根：机械索引 Python AST，判精确重复与近似候选。

判据住 code-probe-policy.toml（core_law 键）（扫描根与排除式、阈值口径），法源语义住模型书：
  * NPL-02 机械判重：dup(i,j) ⟺ sig(i) = sig(j) ∧ canon(spec(i)) = canon(spec(j))
    —— 本件落法：signature_hash 同 ∧ body_hash 同 ⇒ **精确重复**（check 面红）。
  * NPL-04 合法共存：sig(i) = sig(j) ∧ spec(i) ≠ spec(j) → coexist(i,j)
    —— 本件落法：signature_hash 同 ∧ body_hash 异 ⇒ 不判重（合法共存，不红）。
  * NPL-03 疑似退人：suspect(i,j) → human(i,j) ∧ ¬merge(i,j)
    —— 本件落法：近似候选只列 suspect，不自动合并、不阻断。
  * MEM-03 相似去重：近重复只作审阅（代码面只取审阅义，不取合并义）。

纪律：零模型、零网络、零写被扫描文件；只读扫描＋（scan 模式）写 code-index.json（generated 键下）。
对外仍是 probe 设备的一个模式——本件不新增门、不改产品行为。
"""
from __future__ import annotations

import ast
import hashlib
import io
import json
import keyword
import math
import subprocess
import sys
import tomllib
import tokenize
from collections import Counter, defaultdict
from pathlib import Path

from boot import repo_root, paths as _paths  # noqa: E402  唯一 bootstrap

ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)
import pathreg  # noqa: E402  共享解析库（扫描根换根时经它取键）


def _paths_for(root: Path = ROOT):
    """按根取逻辑句柄：生产根用本件句柄；换根时复用真注册表（R77.1-3）。"""
    root = Path(root).resolve()
    if root == ROOT:
        return PATHS
    return pathreg.Registry(root, registry_path=PATHS.registry_path)


LAW = PATHS.get("core_law")
POLICY_PATH = PATHS.join("core_law", "code-probe-policy.toml")

sys.path.insert(0, str(PATHS.get("toolkit_devices")))
import tide_poc as tp  # noqa: E402  哈希口径同源复用（判重口径同源，不另立一本）

TOOL = "code-index"
SCHEMA = "code-index@1"

# 符号 kind 常量（与政策 kinds 闭集对齐）。
K_FUNCTION = "function"
K_ASYNC = "async_function"
K_METHOD = "method"
K_CLASS = "class"


class CodeProbeError(Exception):
    """判据面缺件／用法错——fail-closed，不静默降级。"""


def sha16(text: str) -> str:
    """哈希口径同源：复用 tide_poc.sha16（本件不另立一本——否则自己就成了判重对象）。"""
    return tp.sha16(text)


# ==========================================================================
# 一、政策面（判据住 core/law/code-probe-policy.toml，代码只求值）
# ==========================================================================
def load_policy(path: Path | str | None = None) -> dict:
    """装载政策件：缺件即红（判据不在场不得自设默认）。返回 policy 字典＋_version（全文哈希指纹）。"""
    p = Path(path) if path is not None else POLICY_PATH
    if not p.is_file():
        raise CodeProbeError(f"政策件不在场：{p}（判据住法源侧，代码不私设默认）")
    raw = p.read_text(encoding="utf-8")
    doc = tomllib.loads(raw)
    pol = doc.get("policy")
    if not isinstance(pol, dict):
        raise CodeProbeError(f"政策件缺 [policy] 段：{p}")
    pol = dict(pol)
    for key in ("roots", "excludes", "kinds"):
        if key not in pol:
            raise CodeProbeError(f"政策件缺键 {key!r}：{p}")
    pol["_version"] = "cp:" + sha16(raw)
    pol["_path"] = str(p)
    return pol


def _excluded(rel: str, excludes: set[str]) -> bool:
    """排除式：路径任一段命中排除名即排除（目录段名／文件名同名皆中）。"""
    return any(part in excludes for part in Path(rel).parts)


def iter_source_files(policy: dict, root: Path) -> list[Path]:
    """扫描根下的 .py 文件（按仓内相对路径升序，确定）。"""
    excludes = set(policy.get("excludes", []))
    out: dict[str, Path] = {}
    for r in policy["roots"]:
        # 扫描根是政策件登记的仓根相对串：先按更正二走 resolve_declared（py→toolkit_devices、
        # runtime/sihruntime→runtime_sihruntime 等按键对号）；父键 engine_runtime 仍 blocked
        # （runtime/bench 尚无独立键）→ 该根按 resolve_rel 兜底（仍是注册表取根，不手拼仓根）。
        try:
            base = _paths_for(root).resolve_declared(r)
        except pathreg.PathregError:
            base = _paths_for(root).resolve_rel(r)
        if not base.is_dir():
            continue
        for p in base.rglob("*.py"):
            if not p.is_file():
                continue
            rel = p.relative_to(root).as_posix()
            if _excluded(rel, excludes):
                continue
            out[rel] = p
    return [out[k] for k in sorted(out)]


# ==========================================================================
# 二、符号抽取（AST 口径：口＝签名，规格＝体）
# ==========================================================================
def _render_args(a: ast.arguments) -> str:
    """参数表逐字渲染（含注解与默认值）——签名「口」的组成部分。"""
    parts: list[str] = []
    posonly = list(getattr(a, "posonlyargs", []))
    allargs = posonly + list(a.args)
    defaults = list(a.defaults)
    offset = len(allargs) - len(defaults)
    for i, arg in enumerate(allargs):
        s = ast.unparse(arg)
        if i >= offset:
            s += "=" + ast.unparse(defaults[i - offset])
        parts.append(s)
        if posonly and i == len(posonly) - 1:
            parts.append("/")
    if a.vararg is not None:
        parts.append("*" + ast.unparse(a.vararg))
    elif a.kwonlyargs:
        parts.append("*")
    for arg, dflt in zip(a.kwonlyargs, a.kw_defaults):
        s = ast.unparse(arg)
        if dflt is not None:
            s += "=" + ast.unparse(dflt)
        parts.append(s)
    if a.kwarg is not None:
        parts.append("**" + ast.unparse(a.kwarg))
    return ", ".join(parts)


def _render_signature(node: ast.AST, kind: str) -> str:
    """签名「口」的规范渲染：函数＝名＋参数表＋返回注解＋装饰器；类＝名＋基类＋关键字。"""
    if kind == K_CLASS:
        bases = ",".join(ast.unparse(b) for b in node.bases)  # type: ignore[attr-defined]
        kw = ",".join(f"{k.arg}={ast.unparse(k.value)}"
                      for k in node.keywords)  # type: ignore[attr-defined]
        return f"class {node.name}({bases};{kw})"
    args = _render_args(node.args)  # type: ignore[attr-defined]
    ret = ast.unparse(node.returns) if node.returns is not None else ""  # type: ignore[attr-defined]
    decs = ",".join(ast.unparse(d) for d in node.decorator_list)  # type: ignore[attr-defined]
    return f"{node.name}({args})->{ret}|decs={decs}"


def _module_imports(tree: ast.Module) -> list[str]:
    """模块层 import 面（升序、去重）——记进每个符号的 imports 字段。"""
    out: set[str] = set()
    for n in tree.body:
        if isinstance(n, ast.Import):
            for a in n.names:
                out.add(a.name)
        elif isinstance(n, ast.ImportFrom):
            mod = "." * (n.level or 0) + (n.module or "")
            for a in n.names:
                out.add(f"{mod}.{a.name}" if mod else a.name)
    return sorted(out)


def _module_names(tree: ast.Module) -> set[str]:
    """模块层可见名（导入名＋模块层定义名）——近似候选的「全局名」白名单（本地名照占位符归一）。"""
    names: set[str] = set()
    for n in tree.body:
        if isinstance(n, ast.Import):
            for a in n.names:
                names.add(a.asname or a.name.split(".")[0])
        elif isinstance(n, ast.ImportFrom):
            for a in n.names:
                names.add(a.asname or a.name)
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(n.name)
    return names


def _visit_symbols(node: ast.AST, qual: str, in_class: bool, out: list[tuple]) -> None:
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
            kind = K_ASYNC if isinstance(child, ast.AsyncFunctionDef) else (
                K_METHOD if in_class else K_FUNCTION)
            out.append((child, kind, f"{qual}.{child.name}" if qual else child.name))
            _visit_symbols(child, f"{qual}.{child.name}" if qual else child.name,
                           isinstance(child, ast.ClassDef), out)
        elif isinstance(child, ast.ClassDef):
            out.append((child, K_CLASS, f"{qual}.{child.name}" if qual else child.name))
            _visit_symbols(child, f"{qual}.{child.name}" if qual else child.name, True, out)
        else:
            _visit_symbols(child, qual, in_class, out)


def _token_lines(source: str) -> list[tuple[int, int, int, str]]:
    """文件级 token 流：(start_line, end_line, type, text)。取不到 tokenize 则空表（如实）。"""
    out: list[tuple[int, int, int, str]] = []
    try:
        for tok in tokenize.generate_tokens(io.StringIO(source).readline):
            out.append((tok.start[0], tok.end[0], tok.type, tok.string))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return out
    return out


def _normalized_tokens(toks: list[tuple[int, int, int, str]],
                       global_names: set[str],
                       own_name: str) -> list[str]:
    """规范化 token 序列：本地标识符照首现序换占位（#0、#1…），全局名/关键字/字面量原样。

    —— 这是「改名但结构同」仍能进近似候选的关键：结构口径不认人起的名（照 L3 骨架同构口径）。
    """
    gl = {n for n in global_names if n != own_name}
    seq: list[str] = []
    placeholders: dict[str, str] = {}
    for _sl, _el, ttype, text in toks:
        if ttype in (tokenize.NEWLINE, tokenize.NL, tokenize.INDENT,
                     tokenize.DEDENT, tokenize.COMMENT, tokenize.ENCODING,
                     tokenize.ENDMARKER):
            continue
        if ttype == tokenize.STRING:
            seq.append("S")
            continue
        if ttype == tokenize.NAME:
            if keyword.iskeyword(text) or text in gl or text in {"self", "cls"}:
                seq.append(text)
                continue
            if text not in placeholders:
                placeholders[text] = f"#{len(placeholders)}"
            seq.append(placeholders[text])
            continue
        seq.append(text)
    return seq


def _shingles(seq: list[str], k: int) -> set[int]:
    """token shingle 集（k 窗；哈希成 64 位整数，存面小）。"""
    if len(seq) < k:
        return set()
    out: set[int] = set()
    for i in range(len(seq) - k + 1):
        blob = "\x00".join(seq[i:i + k]).encode("utf-8")
        out.add(int.from_bytes(hashlib.blake2b(blob, digest_size=8).digest(), "big"))
    return out


def index_file(path: Path, root: Path) -> list[dict]:
    """索引一个 .py 文件里的全部符号（读不到／解析不了即空表，如实不编造）。"""
    try:
        source = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    try:
        tree = ast.parse(source, filename=str(path))
    except SyntaxError:
        return []
    rel = path.relative_to(root).as_posix()
    imports = _module_imports(tree)
    global_names = _module_names(tree)
    raw_toks = _token_lines(source)
    found: list[tuple] = []
    _visit_symbols(tree, "", False, found)
    out: list[dict] = []
    for node, kind, qual in found:
        start = node.lineno
        if getattr(node, "decorator_list", None):
            start = min([d.lineno for d in node.decorator_list] + [start])
        end = getattr(node, "end_lineno", node.lineno) or node.lineno
        sig = _render_signature(node, kind)
        body_dump = ast.dump(ast.Module(body=node.body, type_ignores=[]),
                             annotate_fields=True, include_attributes=False)
        ast_dump = ast.dump(node, annotate_fields=True, include_attributes=False)
        toks = [(sl, el, tt, tx) for sl, el, tt, tx in raw_toks if sl >= start and sl <= end]
        seq = _normalized_tokens(toks, global_names, node.name)
        out.append({
            "id": f"{rel}::{qual}@{start}",
            "path": rel,
            "kind": kind,
            "name": node.name,
            "qualname": qual,
            "signature": sig,
            "signature_hash": "sig:" + sha16(sig),
            "ast_hash": "ast:" + sha16(ast_dump),
            "body_hash": "bod:" + sha16(body_dump),
            "imports": imports,
            "start_line": start,
            "end_line": end,
            "token_count": len(seq),
            "_seq": seq,          # 私有：近似候选用的规范化 token 序列（落盘时剥掉）
        })
    return out


# ==========================================================================
# 三、索引与判重（精确组＋近似候选）
# ==========================================================================
def build_index(policy: dict | None = None, root: Path | None = None) -> dict:
    """造一份代码索引面（纯求值、确定、可复算；不写盘）。"""
    pol = policy if policy is not None else load_policy()
    r = Path(root) if root is not None else ROOT
    symbols: list[dict] = []
    files: list[dict] = []
    for p in iter_source_files(pol, r):
        syms = index_file(p, r)
        symbols.extend(syms)
        try:
            digest = hashlib.sha256(p.read_bytes()).hexdigest()
        except OSError:
            digest = ""
        files.append({"path": p.relative_to(r).as_posix(), "sha256": digest,
                      "symbols": len(syms)})
    symbols.sort(key=lambda s: (s["path"], s["start_line"], s["qualname"]))
    index = {
        "tool": TOOL,
        "schema": SCHEMA,
        "policy_version": pol["_version"],
        "roots": list(pol["roots"]),
        "excludes": list(pol.get("excludes", [])),
        "files": files,
        "symbols": symbols,
    }
    index["exact_groups"] = exact_groups(index)
    index["suspect_pairs"] = suspect_pairs(index, pol)
    index["digest"] = "idx:" + sha16(json.dumps(
        [s["id"] for s in symbols]
        + [g["key"] for g in index["exact_groups"]]
        + [[p["a"], p["b"], p["jaccard"]] for p in index["suspect_pairs"]],
        ensure_ascii=False, sort_keys=True))
    return index


def exact_groups(index: dict) -> list[dict]:
    """精确重复组（NPL-02）：同 signature_hash ∧ 同 body_hash。组内成员按 (path, start_line) 升序。"""
    buckets: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for s in index["symbols"]:
        buckets[(s["signature_hash"], s["body_hash"])].append(s)
    groups: list[dict] = []
    for (sig, bod), members in buckets.items():
        if len(members) < 2:
            continue
        members = sorted(members, key=lambda s: (s["path"], s["start_line"]))
        groups.append({
            "key": f"{sig}|{bod}",
            "signature_hash": sig,
            "body_hash": bod,
            "name": members[0]["name"],
            "kind": members[0]["kind"],
            "members": [{"path": m["path"], "name": m["name"], "qualname": m["qualname"],
                         "kind": m["kind"], "start_line": m["start_line"],
                         "end_line": m["end_line"], "id": m["id"]} for m in members],
        })
    groups.sort(key=lambda g: (-len(g["members"]), g["key"]))
    return groups


def _shingle_map(index: dict, pol: dict) -> dict[str, set[int]]:
    """符号 id → shingle 集（本地名归一后的 token 窗；token 数不足者不入近似面）。"""
    min_tokens = int(pol.get("near_min_tokens", 8))
    k = int(pol.get("shingle_size", 5))
    out: dict[str, set[int]] = {}
    for s in index["symbols"]:
        if s["token_count"] < min_tokens:
            continue
        sh = _shingles(s.get("_seq") or [], k)
        if sh:
            out[s["id"]] = sh
    return out


def _symbol_by_id(index: dict) -> dict[str, dict]:
    return {s["id"]: s for s in index["symbols"]}


def suspect_pairs(index: dict, pol: dict) -> list[dict]:
    """近似候选（MEM-03 审阅义）：token shingle Jaccard ≥ theta ⇒ suspect，只列不判。

    精确重复组不重复进本清单（NPL-02 已判重）；只出近似候选，不自动合并、不阻断。
    候选生成用前缀过滤（PPJoin 口径，按全局 df 序）——全量两两比会爆。
    """
    theta = float(pol.get("theta_suspect", 0.85))
    top_per = int(pol.get("suspect_top_per_symbol", 5))
    max_pairs = int(pol.get("suspect_max_pairs", 500))
    sets = _shingle_map(index, pol)
    if not sets:
        return []
    df: Counter = Counter()
    for sh in sets.values():
        df.update(sh)

    def prefix(sid: str) -> list[int]:
        sh = sorted(sets[sid], key=lambda h: (df[h], h))
        alpha = math.ceil(theta * len(sh))
        p = max(len(sh) - alpha + 1, 1)
        return sh[:p]

    inverted: dict[int, set[str]] = defaultdict(set)
    for sid in sets:
        for h in prefix(sid):
            inverted[h].add(sid)
    # 精确重复对不进近似清单（已判重，不重复点名）
    exact_pairs: set[tuple[str, str]] = set()
    for g in index.get("exact_groups", []):
        ids = sorted(m["id"] for m in g["members"])
        for i in range(len(ids)):
            for j in range(i + 1, len(ids)):
                exact_pairs.add((ids[i], ids[j]))
    found: list[tuple[float, str, str]] = []
    seen: set[tuple[str, str]] = set()
    for sid in sorted(sets, key=lambda x: (len(sets[x]), x)):
        a = sets[sid]
        cands: set[str] = set()
        for h in prefix(sid):
            cands |= inverted.get(h, set())
        for cid in cands:
            if cid == sid:
                continue
            b = sets[cid]
            mn, mx = min(len(a), len(b)), max(len(a), len(b))
            if mx == 0 or mn / mx < theta:
                continue
            key = tuple(sorted((sid, cid)))
            if key in seen or key in exact_pairs:
                continue
            seen.add(key)
            inter = len(a & b)
            union = len(a | b)
            j = inter / union if union else 0.0
            if j >= theta:
                found.append((j, key[0], key[1]))
    # 每符号限前 top_per（降序取前几，同分按 id 升序），再全局限 max_pairs
    per: dict[str, list[tuple[float, str, str]]] = defaultdict(list)
    for j, a_id, b_id in found:
        per[a_id].append((j, a_id, b_id))
        per[b_id].append((j, a_id, b_id))
    keep: set[tuple[float, str, str]] = set()
    for sid, lst in per.items():
        lst.sort(key=lambda t: (-t[0], t[1], t[2]))
        for t in lst[:top_per]:
            keep.add(t)
    out = sorted(keep, key=lambda t: (-t[0], t[1], t[2]))[:max_pairs]
    by_id = _symbol_by_id(index)
    res: list[dict] = []
    for j, a_id, b_id in out:
        a, b = by_id[a_id], by_id[b_id]
        res.append({
            "jaccard": round(j, 6),
            "a": a_id, "b": b_id,
            "a_path": a["path"], "b_path": b["path"],
            "a_name": a["name"], "b_name": b["name"],
            "a_line": a["start_line"], "b_line": b["start_line"],
            "verdict": "suspect",
        })
    return res


# ==========================================================================
# 四、check 面（相对 base 的改动面）
# ==========================================================================
def changed_files(base: str, root: Path | None = None) -> set[str]:
    """相对 base 的改动文件集（仓内相对路径）：git diff ＋ 未跟踪文件。"""
    r = Path(root) if root is not None else ROOT
    out: set[str] = set()
    try:
        res = subprocess.run(["git", "diff", "--name-only", base, "--"],
                             cwd=str(r), capture_output=True, text=True, timeout=60)
        if res.returncode == 0:
            for line in res.stdout.splitlines():
                if line.strip():
                    out.add(line.strip())
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        res2 = subprocess.run(["git", "ls-files", "--others", "--exclude-standard"],
                              cwd=str(r), capture_output=True, text=True, timeout=60)
        if res2.returncode == 0:
            for line in res2.stdout.splitlines():
                if line.strip():
                    out.add(line.strip())
    except (OSError, subprocess.SubprocessError):
        pass
    return out


def base_index(base: str, policy: dict, root: Path | None = None) -> dict | None:
    """造 base 时刻的索引面（git archive 到临时树再扫）——用来判「新增重复」而非「存量重复」。

    取不到 base（无 git／ref 不存在）⇒ 返回 None（调用面据此退回保守口径并如实记）。
    """
    r = Path(root) if root is not None else ROOT
    try:
        res = subprocess.run(["git", "archive", "--format=tar", base],
                             cwd=str(r), capture_output=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        return None
    if res.returncode != 0 or not res.stdout:
        return None
    import tarfile
    import tempfile
    try:
        with tempfile.TemporaryDirectory() as td:
            with tarfile.open(fileobj=io.BytesIO(res.stdout)) as tf:
                tf.extractall(td)
            return build_index(policy, Path(td))
    except (OSError, tarfile.TarError):
        return None


def _base_keys(base_idx: dict | None) -> set[tuple]:
    """base 时刻已存在的 (path, qualname, signature_hash, body_hash) 集——存量重复据此排除。"""
    if not base_idx:
        return set()
    return {(s["path"], s["qualname"], s["signature_hash"], s["body_hash"])
            for s in base_idx.get("symbols", [])}


def evaluate(index: dict, changed: set[str], base_idx: dict | None = None) -> dict:
    """判定面：精确重复组里**改动文件新增出来的成员**⇒ 红；存量重复只报不红。

    base_idx 在场 ⇒ 「新增」＝该 (path, qualname, signature_hash, body_hash) 在 base 不存在；
    base_idx 缺席（取不到 base）⇒ 退回保守口径：触及改动文件的组即红（fail-closed，如实记）。
    """
    bkeys = _base_keys(base_idx)
    have_base = base_idx is not None
    red: list[dict] = []
    stored: list[dict] = []
    for g in index.get("exact_groups", []):
        new_members = [m for m in g["members"]
                       if (m["path"], m["qualname"], g["signature_hash"],
                           g["body_hash"]) not in bkeys]
        touched = [m for m in g["members"] if m["path"] in changed]
        new_touched = [m for m in new_members if m["path"] in changed]
        if new_touched or (not have_base and touched):
            red.append({
                "key": g["key"], "name": g["name"], "kind": g["kind"],
                "members": g["members"],
                "new_members": [{"path": m["path"], "qualname": m["qualname"],
                                 "start_line": m["start_line"]} for m in new_members],
                "touched": [{"path": m["path"], "qualname": m["qualname"],
                             "start_line": m["start_line"]} for m in touched],
            })
        else:
            stored.append({"key": g["key"], "name": g["name"], "kind": g["kind"],
                           "members": g["members"]})
    suspects = [p for p in index.get("suspect_pairs", [])
                if p["a_path"] in changed or p["b_path"] in changed]
    return {"red": red, "stored": stored, "suspects": suspects,
            "red_count": len(red), "stored_count": len(stored),
            "suspect_count": len(suspects), "base_compared": have_base}


def check(index: dict, changed: set[str], base_idx: dict | None = None) -> dict:
    """check 判定（check --base 的核心）：改动面内**新增**的精确重复 ⇒ 判红。"""
    ev = evaluate(index, changed, base_idx)
    return {
        "verdict": "red" if ev["red_count"] else "green",
        "red": ev["red"],
        "red_count": ev["red_count"],
        "stored_count": ev["stored_count"],
        "suspect_count": ev["suspect_count"],
        "suspects": ev["suspects"],
        "changed_files": sorted(changed),
        "exact_group_count": len(index.get("exact_groups", [])),
        "symbol_count": len(index.get("symbols", [])),
        "base_compared": ev["base_compared"],
    }


# ==========================================================================
# 五、query 面与 scan 面
# ==========================================================================
def query(index: dict, symbol: str) -> dict:
    """query <symbol>：同名／同签名／同体候选（只列不判）。"""
    by_id = _symbol_by_id(index)
    hits: list[dict] = []
    for s in index["symbols"]:
        rels: list[str] = []
        if s["name"] == symbol or s["qualname"] == symbol:
            rels.append("same_name")
        if rels:
            hits.append({"relation": rels, "symbol": _brief(s)})
    for g in index.get("exact_groups", []):
        if any(m["name"] == symbol or m["qualname"] == symbol for m in g["members"]):
            for m in g["members"]:
                hits.append({"relation": ["same_signature", "same_body"], "symbol": _brief(m),
                             "group_key": g["key"]})
    # 同签名不同体（NPL-04 合法共存）也要列出——「同口不同规格」的候选
    sig_map: dict[str, list[dict]] = defaultdict(list)
    for s in index["symbols"]:
        sig_map[s["signature_hash"]].append(s)
    for s in index["symbols"]:
        if s["name"] == symbol or s["qualname"] == symbol:
            for other in sig_map[s["signature_hash"]]:
                if other["id"] == s["id"]:
                    continue
                hits.append({"relation": ["same_signature"], "symbol": _brief(other),
                             "group_key": s["signature_hash"]})
    for p in index.get("suspect_pairs", []):
        if p["a_name"] == symbol or p["b_name"] == symbol:
            other = by_id[p["b"] if p["a_name"] == symbol else p["a"]]
            hits.append({"relation": ["suspect"], "symbol": _brief(other),
                         "jaccard": p["jaccard"]})
    seen: set[str] = set()
    uniq: list[dict] = []
    for h in hits:
        k = json.dumps(h, ensure_ascii=False, sort_keys=True)
        if k in seen:
            continue
        seen.add(k)
        uniq.append(h)
    return {"symbol": symbol, "hits": uniq, "hit_count": len(uniq)}


def _brief(s: dict) -> dict:
    return {"id": s.get("id", ""), "path": s.get("path", ""), "name": s.get("name", ""),
            "qualname": s.get("qualname", s.get("name", "")), "kind": s.get("kind", ""),
            "start_line": s.get("start_line", 0), "end_line": s.get("end_line", 0),
            "signature_hash": s.get("signature_hash", ""), "body_hash": s.get("body_hash", "")}


def write_index(index: dict, out_path: Path | None = None,
                policy: dict | None = None) -> Path:
    """scan 面落盘（生成物面：随渲重产，勿手改）。"""
    pol = policy if policy is not None else load_policy()
    if out_path is not None:
        p = Path(out_path)
    else:
        declared = str(pol.get("index_out") or "").strip()
        p = (PATHS.resolve_declared(declared) if declared
             else PATHS.join("generated", "code-index.json"))
    p.parent.mkdir(parents=True, exist_ok=True)
    clean_symbols = [{k: v for k, v in s.items() if not k.startswith("_")}
                      for s in index.get("symbols", [])]
    payload = {k: v for k, v in index.items() if k != "symbols"}
    payload["symbols"] = clean_symbols
    p.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                 encoding="utf-8")
    return p

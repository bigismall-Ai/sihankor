#!/usr/bin/env python3
"""证书门禁（certificates）——核「有证必绿」，只进 CI，不进运行时。

用法：
    python3 py/certificates.py                     # 核全部在册证书
    python3 py/certificates.py --selftest          # 只跑负例夹具自证（闸可杀）
    python3 py/certificates.py --print-hash <file> # 取证明文件的 sha256
    python3 py/certificates.py --list              # 只列证书，不跑命令
    python3 py/certificates.py --add --axiom AX-XXXX --proof <相对路径>
                               [--check "<命令>"] [--force]   # 挂证书＋算 hash＋试跑
退出码：0＝全绿；1＝有红；2＝用法错。

四查（任一红即整门红）：
  1. proof 文件存在；
  2. 文件 sha256 与 certificate.hash 逐字相同；
  3. 证明文件名＝公理文件名换后缀（AX-APPEND.toml ↔ AX-APPEND.lean）；
  4. check 命令原样执行，退出码 0。

另加两查（P1-A 证明账本批）：
  5. #print axioms 落盘：check 绿后解析 lean stdout 的 `#print axioms` 段
     （`'名字' depends on axioms: [...]`／`'名字' does not depend on any axioms`），
     产出 generated/lean/axioms-used.tsv（公理、定理、依赖公理、证明 sha256、渲染时间戳）。
     证明文件里列了而输出里没有的定理 → 记 unparsed 并红（不猜、不默认空集）。
     工具链缺件时不重渲该公理行（保留上次好行，红走 env_missing 口径）。
  6. sorry 禁令：core/law/axioms/*.lean 与 generated/lean/*.lean 里 sorry／admit
     以关键字出现即红——按 Lean 词法近似判：-- 行注释、/- -/ 块注释（可嵌套）、
     字符串字面量与 «引号标识符» 内不算；紧邻字母数字、下划线、撇号、感叹号、
     问号或点号的不算（`intent.judge.admit`、`admitFoo` 一类合法符号名放过）。

红因分离（P1-A）：工具链缺件（env_missing）与证明真跑而不过（check_failed）都红，
  但 detail 逐条可区分（env_missing 明标「环境缺件，非证明失败」），报告里分别计数；
  文件／hash 不过而没跑（not_run）另计一态，不与前两者混。

挂证（--add）：算 hash、写 provenance（保留 ruling/source/scope）、当场跑一次
check；check 红则原样回滚文件。已有证书须 --force 才覆盖。
纪律：默认模式不改 hash、不修证明、不摘证书；hash 落笔只走 --add 或 --print-hash。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import tomllib
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AXIOMS = ROOT / "core" / "law" / "axioms"
GENERATED_LEAN = ROOT / "generated" / "lean"
AXIOMS_USED = GENERATED_LEAN / "axioms-used.tsv"
TIMEOUT = 600

# 红因闭集（P1-A 红因分离）：ok／env_missing（工具链缺件，非证明失败）／
# check_failed（判卷器真跑而证不过）／not_run（文件或 hash 不过，没跑）。
CHECK_OK = "ok"
ENV_MISSING = "env_missing"
CHECK_FAILED = "check_failed"
NOT_RUN = "not_run"

# sorry 禁令的二字闭集；判定按 Lean 词法近似，不做子串匹配。
SORRY_WORDS = ("sorry", "admit")
IDENT_CHARS = frozenset("_'!.?")
TSV_HEADER = ("axiom_id", "theorem", "depends_on", "proof_sha256", "rendered_at")


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": "certificates", "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_certificates() -> list[tuple[Path, dict, dict]]:
    out: list[tuple[Path, dict, dict]] = []
    for path in sorted(AXIOMS.glob("*.toml")):
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
        for axiom in doc.get("axiom", []):
            cert = (axiom.get("provenance") or {}).get("certificate")
            if cert:
                out.append((path, axiom, cert))
    return out


def check_one(path: Path, axiom: dict, cert: dict) -> tuple[bool, dict, list[dict]]:
    """核一张证书；返回（全绿?, 行明细, #print axioms 行）。

    行明细里有 check_status（ok／env_missing／check_failed／not_run）——
    env_missing 与 check_failed 都红，但 detail 可区分（报告分别计数）。
    """
    proof = ROOT / cert["proof"]
    checks = {
        "proof_exists": proof.is_file(),
        "name_matches": proof.stem == path.stem,
        "axiom_matches": axiom["axiom_id"] == path.stem,
    }
    checks["hash_matches"] = (
        checks["proof_exists"] and "sha256:" + sha256(proof) == cert["hash"]
    )
    detail = ""
    output = ""
    status = NOT_RUN
    if checks["proof_exists"] and checks["hash_matches"]:
        status, detail, output = run_check(cert["check"])
    else:
        detail = "未跑（文件或 hash 不过）"
    checks["check_ok"] = status == CHECK_OK

    used: list[dict] = []
    if cert["proof"].endswith(".lean") and status in (CHECK_OK, CHECK_FAILED):
        used, problems = collect_axioms_used(axiom["axiom_id"], proof, output)
        if problems:
            checks["axioms_parsed"] = False
            detail = "；".join([p for p in (detail, *problems) if p])
    return all(checks.values()), {**checks, "check_status": status, "detail": detail}, used


def find_axiom(axiom_id: str) -> tuple[Path, dict] | None:
    """在 core/law/axioms/*.toml 里按 axiom_id 找公理件（找不到返回 None）。"""
    for path in sorted(AXIOMS.glob("*.toml")):
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
        for axiom in doc.get("axiom", []):
            if axiom.get("axiom_id") == axiom_id:
                return path, axiom
    return None


def _toml_value(value) -> str:
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        return "[" + ", ".join(_toml_value(v) for v in value) + "]"
    if isinstance(value, dict):
        return _toml_table(value)
    raise TypeError(f"不支持写回的 TOML 值类型：{type(value).__name__}")


def _toml_table(mapping: dict) -> str:
    return "{ " + ", ".join(f"{k} = {_toml_value(v)}" for k, v in mapping.items()) + " }"


def _brace_delta(text: str) -> int:
    """数一行里内联表的括号增减（跳过字符串里的括号）。"""
    depth, in_str, esc = 0, False, False
    for ch in text:
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
    return depth


def _locate_provenance(lines: list[str], axiom_id: str) -> tuple[int, int] | None:
    """返回 provenance 内联表的首末行号（含）；只认单行起头的 `provenance = {`。"""
    starts = [i for i, line in enumerate(lines) if line.startswith("[")]
    starts.append(len(lines))
    for begin, end in zip(starts, starts[1:]):
        block = lines[begin:end]
        if not any(re.match(rf'\s*axiom_id\s*=\s*"{re.escape(axiom_id)}"', l) for l in block):
            continue
        for offset, line in enumerate(block):
            if not re.match(r"\s*provenance\s*=", line):
                continue
            depth, last = 0, None
            for k in range(begin + offset, end):
                depth += _brace_delta(lines[k])
                if depth == 0:
                    last = k
                    break
            return (begin + offset, last) if last is not None else None
    return None


def write_certificate(path: Path, axiom_id: str, cert: dict) -> str:
    """把 certificate 写进该公理的 provenance（保留其余字段），返回新文件全文。"""
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)
    span = _locate_provenance(lines, axiom_id)
    if span is None:
        raise ValueError("找不到可写的 provenance 内联表（仅支持单行内联表形）")
    first, last = span
    provenance = tomllib.loads(text)  # 只为取原表内容
    for axiom in provenance.get("axiom", []):
        if axiom.get("axiom_id") == axiom_id:
            old = dict(axiom.get("provenance") or {})
            break
    else:
        raise ValueError("公理件里没有该 axiom_id")
    new = {k: (cert if k == "certificate" else v) for k, v in old.items()}
    new.setdefault("certificate", cert)
    indent = lines[first][: len(lines[first]) - len(lines[first].lstrip())]
    tail = lines[last][lines[last].rfind("}") + 1:]
    lines[first:last + 1] = [f"{indent}provenance = {_toml_table(new)}{tail}"]
    return "".join(lines)


def run_check(command: str) -> tuple[str, str, str]:
    """跑一条 check 命令；PATH 里没有 lean 时把 ~/.elan/bin 前置。

    返回（status, detail, output）：status ∈ ok／env_missing／check_failed。
    env_missing＝工具链缺件或不可用（判卷器没给出结果——不是证明失败）；
    check_failed＝判卷器真跑而退出码非 0（证明真的错）。output＝判卷器全输出。
    """
    parts = shlex.split(command)
    env = dict(os.environ)
    elan = Path.home() / ".elan" / "bin"
    if not any((Path(d) / parts[0]).is_file() for d in env.get("PATH", "").split(os.pathsep) if d):
        if (elan / parts[0]).is_file():
            env["PATH"] = f"{elan}{os.pathsep}{env.get('PATH', '')}"
    try:
        proc = subprocess.run(parts, cwd=ROOT, capture_output=True, text=True,
                              timeout=TIMEOUT, env=env)
    except FileNotFoundError:
        return ENV_MISSING, f"环境缺件，非证明失败：{parts[0]} 不在 PATH", ""
    except subprocess.TimeoutExpired:
        return ENV_MISSING, f"环境缺件，非证明失败：工具链超时（>{TIMEOUT}s）", ""
    output = (proc.stdout or "") + (proc.stderr or "")
    if proc.returncode == 0:
        return CHECK_OK, "", output
    tail = (proc.stderr or proc.stdout).strip().splitlines()
    return CHECK_FAILED, tail[-1] if tail else f"exit {proc.returncode}", output


# ==========================================================================
# 一、#print axioms 解析与落盘（generated/lean/axioms-used.tsv）
# ==========================================================================
PRINT_LINE = re.compile(r"^#\s*print\s+axioms\s+([^\s]+)\s*$")
DEPS_LINE = re.compile(
    r"^'([^']+)' (?:depends on axioms: \[(.*)\]|does not depend on any axioms)$")


def expected_print_names(proof: Path) -> list[str]:
    """证明文件里 `#print axioms <名>` 的定理名（按文件顺序）。"""
    names: list[str] = []
    for line in proof.read_text(encoding="utf-8").splitlines():
        m = PRINT_LINE.match(line.strip())
        if m:
            names.append(m.group(1))
    return names


def parse_print_axioms(output: str) -> tuple[dict[str, list[str]], list[str]]:
    """解析 lean 输出里的 #print axioms 结果。

    返回（{定理名: 依赖公理表}, 认不出的有关行）。认不出的行不猜——交给调用方记 unparsed。
    """
    deps: dict[str, list[str]] = {}
    bad: list[str] = []
    for raw in output.splitlines():
        line = raw.strip()
        m = DEPS_LINE.match(line)
        if m:
            name, blob = m.group(1), m.group(2)
            deps[name] = [] if blob is None else [d.strip() for d in blob.split(",") if d.strip()]
        elif line.startswith("'") and "depend" in line:
            bad.append(line)
    return deps, bad


def collect_axioms_used(axiom_id: str, proof: Path, output: str) -> tuple[list[dict], list[str]]:
    """把一份证明的 #print axioms 结果整理成 TSV 行（deps=None 记 unparsed）。"""
    names = expected_print_names(proof)
    parsed, bad = parse_print_axioms(output)
    digest = sha256(proof)
    rows: list[dict] = []
    problems: list[str] = []
    if not names:
        problems.append("证明文件里没有 #print axioms 行")
    for name in names:
        hit = parsed.get(name)
        rows.append({"axiom_id": axiom_id, "theorem": name, "deps": hit, "sha": digest})
        if hit is None:
            why = f"；无法解析行：{bad[0]}" if bad else ""
            problems.append(f"#print axioms 输出里解析不到 {name}{why}")
    return rows, problems


def render_axioms_used(rows: list[dict]) -> list[str]:
    """渲染 TSV 行；deps=None 写 unparsed，零依赖写 '-'。"""
    lines: list[str] = []
    for row in rows:
        deps = row["deps"]
        if deps is None:
            blob = "unparsed"
        else:
            blob = ",".join(deps) if deps else "-"
        lines.append("\t".join((row["axiom_id"], row["theorem"], blob, row["sha"])))
    return lines


def previous_axioms_used() -> dict[str, list[dict]]:
    """读上一次的 TSV，按 axiom_id 分组（环境缺件时保留上次好行）。"""
    out: dict[str, list[dict]] = {}
    if not AXIOMS_USED.is_file():
        return out
    for line in AXIOMS_USED.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith(TSV_HEADER[0] + "\t"):
            continue
        cols = line.split("\t")
        if len(cols) != len(TSV_HEADER):
            continue
        blob = cols[2]
        deps = None if blob == "unparsed" else ([] if blob == "-" else blob.split(","))
        out.setdefault(cols[0], []).append(
            {"axiom_id": cols[0], "theorem": cols[1], "deps": deps, "sha": cols[3]})
    return out


def write_axioms_used(rows: list[dict]) -> tuple[bool, str]:
    """重渲 TSV：行内容不变则不动文件（时间戳不制造空 diff）。返回（是否重写, 说明）。"""
    body = render_axioms_used(rows)
    existing: list[str] = []
    if AXIOMS_USED.is_file():
        existing = ["\t".join(l.split("\t")[:4])
                    for l in AXIOMS_USED.read_text(encoding="utf-8").splitlines()
                    if l and not l.startswith(TSV_HEADER[0] + "\t")]
    if existing == body:
        return False, "未变（不重写）"
    GENERATED_LEAN.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = ["\t".join(TSV_HEADER)]
    out.extend([f"{line}\t{stamp}" for line in body])
    AXIOMS_USED.write_text("\n".join(out) + "\n", encoding="utf-8")
    return True, f"重渲 {len(body)} 行"


# ==========================================================================
# 二、sorry 禁令（Lean 词法近似：注释／字符串／标识符片段放过）
# ==========================================================================
def _ident_char(ch: str) -> bool:
    return bool(ch) and (ch.isalnum() or ch in IDENT_CHARS)


def lean_keyword_hits(text: str) -> list[tuple[int, int, str]]:
    """扫 sorry／admit 关键字：返回 [(行, 列, 词)]（1 基）。

    近似 Lean 词法：-- 行注释、/- -/ 块注释（可嵌套）、字符串、«引号标识符» 的内容不算；
    关键字两侧紧邻标识符字符（字母数字、_ ' ! ? .）不算——`intent.judge.admit` 是符号名。
    """
    hits: list[tuple[int, int, str]] = []
    i, line, col, depth, n = 0, 1, 1, 0, len(text)
    while i < n:
        if depth:
            if text.startswith("/-", i):
                depth += 1
                i += 2
                col += 2
                continue
            if text.startswith("-/", i):
                depth -= 1
                i += 2
                col += 2
                continue
            if text[i] == "\n":
                line, col = line + 1, 1
            else:
                col += 1
            i += 1
            continue
        if text.startswith("--", i):
            nl = text.find("\n", i)
            if nl < 0:
                break
            i = nl
            continue
        if text.startswith("/-", i):
            depth = 1
            i += 2
            col += 2
            continue
        if text[i] == '"':
            i += 1
            col += 1
            while i < n:
                ch = text[i]
                if ch == "\\":
                    i, col = i + 2, col + 2
                    continue
                if ch == '"':
                    i, col = i + 1, col + 1
                    break
                if ch == "\n":
                    line, col = line + 1, 1
                else:
                    col += 1
                i += 1
            continue
        if text[i] == "«":
            i += 1
            col += 1
            while i < n:
                if text[i] == "»":
                    i += 1
                    col += 1
                    break
                if text[i] == "\n":
                    line, col = line + 1, 1
                else:
                    col += 1
                i += 1
            continue
        for word in SORRY_WORDS:
            if text.startswith(word, i):
                before = text[i - 1] if i else ""
                after = text[i + len(word)] if i + len(word) < n else ""
                if not _ident_char(before) and not _ident_char(after):
                    hits.append((line, col, word))
                break
        if text[i] == "\n":
            line, col = line + 1, 1
        else:
            col += 1
        i += 1
    return hits


def lean_files() -> list[Path]:
    return sorted(AXIOMS.glob("*.lean")) + sorted(GENERATED_LEAN.glob("*.lean"))


def scan_sorry(files: list[Path] | None = None) -> list[dict]:
    """扫全部证明与骨架 Lean 文件；命中即红。"""
    hits: list[dict] = []
    for path in files if files is not None else lean_files():
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            hits.append({"file": str(path.relative_to(ROOT)), "line": 0, "word": "unreadable",
                         "detail": str(exc)})
            continue
        for line, col, word in lean_keyword_hits(text):
            hits.append({"file": str(path.relative_to(ROOT)), "line": line, "col": col,
                         "word": word})
    return hits


# ==========================================================================
# 三、负例自证（闸可杀：坏料必红、合法名必绿）
# ==========================================================================
def _check_scan(tmp: Path, name: str, body: str, expect: bool) -> list[str]:
    probe = tmp / f"{name}.lean"
    probe.write_text(body, encoding="utf-8")
    text = probe.read_text(encoding="utf-8")
    got = bool(lean_keyword_hits(text))
    if got != expect:
        want = "红（抓到关键字）" if expect else "绿（不抓）"
        return [f"负例「{name}」失守：期望{want}，实测 {'抓到' if got else '没抓到'}"]
    return []


def selftest() -> list[str]:
    """负例自证四组：临时 Lean 文件造 sorry／合法 admit 符号名／注释字符串／解析器与红因。"""
    problems: list[str] = []
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        problems += _check_scan(tmp, "sorry-keyword",
                                "theorem t : 1 = 1 := by\n  sorry\n", True)
        problems += _check_scan(tmp, "admit-keyword",
                                "theorem t : 1 = 1 := by\n  admit\n", True)
        problems += _check_scan(tmp, "admit-as-symbol",
                                "axiom intent.judge.admit : Nat → Nat → Prop\n"
                                "def admitFoo : Nat := 1\n"
                                "def admit' : Nat := 2\n"
                                "def mySorry : Nat := 3\n"
                                "def x := intent.judge.admit\n", False)
        problems += _check_scan(tmp, "sorry-in-line-comment",
                                "-- sorry admit\n/- sorry admit -/\n"
                                "def x : Nat := 1\n", False)
        problems += _check_scan(tmp, "sorry-in-nested-block-comment",
                                "/- outer /- inner sorry -/ admit -/\n"
                                "def x : Nat := 1\n", False)
        problems += _check_scan(tmp, "sorry-in-string",
                                'def s : String := "sorry admit"\n', False)

    deps, bad = parse_print_axioms(
        "'a' does not depend on any axioms\n"
        "'b' depends on axioms: [propext, Quot.sound]\n"
        "'c' depends on axioms: ???\n")
    if deps.get("a") != [] or deps.get("b") != ["propext", "Quot.sound"]:
        problems.append(f"#print axioms 解析失守：{deps}")
    if not bad:
        problems.append("#print axioms 解析失守：认不出的行没有记 unparsed")

    status, detail, _ = run_check("no-such-toolchain-binary-xyz")
    if status != ENV_MISSING or "环境缺件" not in detail:
        problems.append(f"红因分离失守：缺件应记 env_missing，实测 {status}")
    status, detail, _ = run_check("false")
    if status != CHECK_FAILED:
        problems.append(f"红因分离失守：false 应记 check_failed，实测 {status}")
    return problems


def add_certificate(argv: list[str]) -> int:
    opts = {"axiom": None, "proof": None, "check": None, "force": False}
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--force":
            opts["force"] = True
            i += 1
        elif arg in ("--axiom", "--proof", "--check"):
            if i + 1 >= len(argv):
                return emit("usage", f"{arg} 缺值", 2)
            opts[arg[2:]] = argv[i + 1]
            i += 2
        else:
            return emit("usage", f"不认的参数：{arg}", 2)
    if not opts["axiom"] or not opts["proof"]:
        return emit("usage", "--add 须给 --axiom 与 --proof", 2)

    axiom_id, proof_arg = opts["axiom"], opts["proof"]
    found = find_axiom(axiom_id)
    if found is None:
        print(f"  在册无此公理：{axiom_id}")
        return emit("usage", {"axiom": axiom_id, "found": False}, 2)
    toml_path, axiom = found

    proof_rel_path = Path(proof_arg)
    if proof_rel_path.is_absolute():
        return emit("usage", "--proof 须给相对仓根路径", 2)
    proof_rel = str(Path(os.path.normpath(proof_arg)))
    proof = ROOT / proof_rel
    if not proof.is_file():
        print(f"  证明文件不存在：{proof_rel}")
        return emit("reject", {"axiom": axiom_id, "proof": proof_rel, "why": "proof_missing"}, 1)
    if proof.stem != toml_path.stem:
        print(f"  文件名对不上：{proof.name} 须与 {toml_path.name} 同名换后缀")
        return emit("reject", {"axiom": axiom_id, "proof": proof_rel, "why": "name_mismatch"}, 1)

    old_cert = (axiom.get("provenance") or {}).get("certificate")
    if old_cert and not opts["force"]:
        print(f"  {axiom_id} 已有证书（{old_cert.get('hash')}）；要覆盖加 --force")
        return emit("reject", {"axiom": axiom_id, "why": "certificate_exists"}, 1)

    cert = {
        "prover": "lean4",
        "proof": proof_rel,
        "check": opts["check"] or f"lean {proof_rel}",
        "hash": "sha256:" + sha256(proof),
    }
    original = toml_path.read_text(encoding="utf-8")
    try:
        new_text = write_certificate(toml_path, axiom_id, cert)
        tomllib.loads(new_text)
    except (ValueError, tomllib.TOMLDecodeError) as exc:
        print(f"  写证书失败：{exc}")
        return emit("reject", {"axiom": axiom_id, "why": "write_failed", "detail": str(exc)}, 1)

    toml_path.write_text(new_text, encoding="utf-8")
    status, detail, _ = run_check(cert["check"])
    if status != CHECK_OK:
        toml_path.write_text(original, encoding="utf-8")
        print(f"  check 未过（{status}：{detail}），已回滚 {toml_path.name}")
        return emit("reject", {"axiom": axiom_id, "proof": proof_rel, "hash": cert["hash"],
                               "check": status, "detail": detail, "rolled_back": True}, 1)

    print(f"  已挂证书 {axiom_id}：{proof_rel}  {cert['hash']}  check 退出 0")
    return emit("ok", {"axiom": axiom_id, "proof": proof_rel, "hash": cert["hash"],
                       "check": status}, 0)


def main(argv: list[str]) -> int:
    if argv[:1] == ["--selftest"]:
        problems = selftest()
        if problems:
            for p in problems:
                print(f"  [FAIL] 负例自证：{p}")
            return emit("reject", {"selftest": problems}, 1)
        print("  负例自证绿：sorry／admit 坏料必红、合法符号名与注释必绿、解析器与红因可区分")
        return emit("ok", {"selftest": "green"}, 0)

    if argv[:1] == ["--print-hash"]:
        if len(argv) != 2:
            return emit("usage", "--print-hash <file>", 2)
        print("sha256:" + sha256(ROOT / argv[1]))
        return 0

    if argv[:1] == ["--add"]:
        return add_certificate(argv[1:])

    certs = load_certificates()
    if "--list" in argv:
        for path, axiom, cert in certs:
            print(f"  {axiom['axiom_id']}  {cert['prover']}  {cert['proof']}")
        return emit("ok", {"certificates": len(certs), "ran": False}, 0)

    # 负例自证每次真跑（快、零外部依赖）：闸可杀不是自证。
    selftest_problems = selftest()

    # sorry 禁令：全量证明＋骨架 Lean 文件。
    sorry_hits = scan_sorry()
    for hit in sorry_hits:
        print(f"  [FAIL] sorry 禁令：{hit['file']}:{hit['line']} 出现关键字 {hit['word']}")

    if not certs:
        print("  在册证书：零")
        return emit("ok" if not selftest_problems and not sorry_hits else "reject",
                    {"certificates": 0, "failed": [], "sorry": sorry_hits,
                     "selftest": selftest_problems}, 0 if not selftest_problems and not sorry_hits else 1)

    failed = []
    reasons = {CHECK_FAILED: [], ENV_MISSING: [], NOT_RUN: [], "unparsed": []}
    previous = previous_axioms_used()
    used_rows: list[dict] = []
    for path, axiom, cert in certs:
        ok, row, used = check_one(path, axiom, cert)
        mark = "PASS" if ok else "FAIL"
        print(f"  [{mark}] {axiom['axiom_id']}  {row}")
        if not ok:
            failed.append(axiom["axiom_id"])
            status = row["check_status"]
            if status in (CHECK_FAILED, ENV_MISSING, NOT_RUN):
                reasons[status].append(axiom["axiom_id"])
            elif row.get("axioms_parsed") is False:
                reasons["unparsed"].append(axiom["axiom_id"])
        if cert["proof"].endswith(".lean"):
            if row["check_status"] in (ENV_MISSING, NOT_RUN):
                # 判卷器没跑（缺件／没跑）：保留上次好行，不拿环境缺件当证伪。
                used_rows.extend(previous.get(axiom["axiom_id"], []))
            else:
                used_rows.extend(used)

    rewritten, note = write_axioms_used(used_rows)
    print(f"  #print axioms 账：{len(used_rows)} 行 → "
          f"{AXIOMS_USED.relative_to(ROOT)}（{note}）")

    print(f"  证书 {len(certs)} 张，{len(certs) - len(failed)} 绿"
          f"；红因：证明失败 {len(reasons[CHECK_FAILED])}／环境缺件 {len(reasons[ENV_MISSING])}"
          f"／未跑 {len(reasons[NOT_RUN])}／axioms 未解析 {len(reasons['unparsed'])}"
          f"；sorry 命中 {len(sorry_hits)}")

    red = bool(failed or sorry_hits or selftest_problems)
    return emit("ok" if not red else "reject",
                {"certificates": len(certs), "failed": failed, "reasons": reasons,
                 "sorry": sorry_hits, "selftest": selftest_problems,
                 "axioms_used": str(AXIOMS_USED.relative_to(ROOT)),
                 "axioms_used_rows": len(used_rows), "rewritten": rewritten},
                0 if not red else 1)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

#!/usr/bin/env python3
"""证书门禁（certificates）——核「有证必绿」，只进 CI，不进运行时。

用法：
    python3 py/certificates.py                     # 核全部在册证书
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
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AXIOMS = ROOT / "core" / "law" / "axioms"
TIMEOUT = 600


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


def check_one(path: Path, axiom: dict, cert: dict) -> tuple[bool, dict]:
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
    if checks["proof_exists"] and checks["hash_matches"]:
        try:
            proc = subprocess.run(shlex.split(cert["check"]), cwd=ROOT,
                                  capture_output=True, text=True, timeout=TIMEOUT)
        except FileNotFoundError:
            checks["check_exit_zero"] = False
            detail = f"命令不可执行：{shlex.split(cert['check'])[0]} 不在 PATH"
        else:
            checks["check_exit_zero"] = proc.returncode == 0
            if proc.returncode != 0:
                tail = (proc.stderr or proc.stdout).strip().splitlines()
                detail = tail[-1] if tail else f"exit {proc.returncode}"
    else:
        checks["check_exit_zero"] = False
        detail = "未跑（文件或 hash 不过）"
    return all(checks.values()), {**checks, "detail": detail}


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


def run_check(command: str) -> tuple[int | None, str]:
    """跑一条 check 命令；PATH 里没有 lean 时把 ~/.elan/bin 前置。返回（退出码, 尾行）。"""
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
        return None, f"命令不可执行：{parts[0]} 不在 PATH"
    except subprocess.TimeoutExpired:
        return None, f"命令超时（>{TIMEOUT}s）"
    if proc.returncode == 0:
        return 0, ""
    tail = (proc.stderr or proc.stdout).strip().splitlines()
    return proc.returncode, tail[-1] if tail else f"exit {proc.returncode}"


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
    code, detail = run_check(cert["check"])
    if code != 0:
        toml_path.write_text(original, encoding="utf-8")
        print(f"  check 未过（{code if code is not None else '不可执行'}），已回滚 {toml_path.name}")
        return emit("reject", {"axiom": axiom_id, "proof": proof_rel, "hash": cert["hash"],
                               "check": code, "detail": detail, "rolled_back": True}, 1)

    print(f"  已挂证书 {axiom_id}：{proof_rel}  {cert['hash']}  check 退出 0")
    return emit("ok", {"axiom": axiom_id, "proof": proof_rel, "hash": cert["hash"],
                       "check": code}, 0)


def main(argv: list[str]) -> int:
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

    if not certs:
        print("  在册证书：零")
        return emit("ok", {"certificates": 0, "failed": []}, 0)

    failed = []
    for path, axiom, cert in certs:
        ok, row = check_one(path, axiom, cert)
        mark = "PASS" if ok else "FAIL"
        print(f"  [{mark}] {axiom['axiom_id']}  {row}")
        if not ok:
            failed.append(axiom["axiom_id"])
    print(f"  证书 {len(certs)} 张，{len(certs) - len(failed)} 绿")
    return emit("ok" if not failed else "reject",
                {"certificates": len(certs), "failed": failed},
                0 if not failed else 1)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

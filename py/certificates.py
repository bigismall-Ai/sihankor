#!/usr/bin/env python3
"""证书门禁（certificates）——核「有证必绿」，只进 CI，不进运行时。

用法：
    python3 py/certificates.py                     # 核全部在册证书
    python3 py/certificates.py --print-hash <file> # 取证明文件的 sha256
    python3 py/certificates.py --list              # 只列证书，不跑命令
退出码：0＝全绿；1＝有红；2＝用法错。

四查（任一红即整门红）：
  1. proof 文件存在；
  2. 文件 sha256 与 certificate.hash 逐字相同；
  3. 证明文件名＝公理文件名换后缀（AX-APPEND.toml ↔ AX-APPEND.lean）；
  4. check 命令原样执行，退出码 0。

纪律：本脚本不自动改 hash、不自动修证明、不摘证书。hash 由人 --print-hash 取。
"""
from __future__ import annotations

import hashlib
import json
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


def main(argv: list[str]) -> int:
    if argv[:1] == ["--print-hash"]:
        if len(argv) != 2:
            return emit("usage", "--print-hash <file>", 2)
        print("sha256:" + sha256(ROOT / argv[1]))
        return 0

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

#!/usr/bin/env python3
"""内核对表（kernel_check）——判卷机核心 v1 过验收单的执法面（第十七道门）。

用法：
    python3 kernel_check.py            # 落盘面：build＋跑 kernel-parity 落 rust-identities.tsv
                                         #   ＋diff identities.tsv 零差＋cargo test＋向量新鲜
    python3 kernel_check.py --check    # 门禁面：双跑临时目录（两跑字节同＝确定性）
                                         #   ＋盘上 rust-identities.tsv 新鲜＋diff 零差
                                         #   ＋cargo test＋向量件新鲜度，不写 generated/
退出码：0＝内核对表绿（Rust 判卷机核心与 Python 法源逐字节一致）；1＝有差或有红；
2＝用法错或工具异常。stdout 末行输出单行 JSON（tool/status/detail/forms_pending）。

对表口径（RUL rust-core-v1）：权威不翻——身份计算的权威仍是 Python 法源侧
（潮汐事务设备 tide-poc）；Rust 面（真机内核的 lex/parse/alpha/identity）只证明
逐字节一致。四查：
  1. 构建：cargo build --release 绿；
  2. 重算：kernel-parity 读全部模型书＋公理册，重算全部公式身份（含档位）与
     公理版本，产出 rust-identities.tsv（identities.tsv 同格式）；两跑字节同
     （D 三规矩·确定性）；
  3. 对表：rust-identities.tsv 与 Python 面 identities.tsv 逐行逐字节 diff 零差
     （＝95 条身份逐行一致）；向量面（cargo test 含 tests/kernel_parity.rs）全绿
     ——canonical／canon_free 对全部 95 条表达式、ctx_version 对全部公理组合
     （全部公理子集正逆双喂）、content_parts 原串、退人档口径逐条一致；
  4. 新鲜度：盘上 rust-identities.tsv 与重跑一致、kernel-vectors.json 重产一致。
Rust 若算出任何不一致，先假定 Rust 错、对照 Python 修 Rust；Python 法源一字不动。
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from boot import repo_root, paths as _paths  # noqa: E402  唯一 bootstrap

ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)
#: 仓根锚＝向路径源要（注册表自带的仓根锚；模块级 ROOT 变量不参与路径拼装）。
REPO_ANCHOR = PATHS.root
CRATE = PATHS.get("engine_kernel")
#: cargo 构建目录＝crate 内的 cargo 缺省位（工具链面，非仓内逻辑路径；cache_cargo 键
#: 属政策字段未补齐的一类，本批不新增消费者）。
RUST_BIN = CRATE / "target" / "release" / "sihankor-kernel-parity"
GEN = PATHS.join("generated", "model")
TSV = GEN / "rust-identities.tsv"
PY_TSV = GEN / "identities.tsv"
VECTORS = GEN / "kernel-vectors.json"
TOOL = "kernel_check"


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


def cargo_path() -> str:
    found = shutil.which("cargo")
    if found:
        return found
    fallback = Path.home() / ".cargo" / "bin" / "cargo"
    if fallback.is_file():
        return str(fallback)
    raise RuntimeError("cargo 不在 PATH（Rust 1.96 应在；内核对表门需要它）")


def run_proc(cmd: list[str], what: str, timeout: int = 900) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        tail = (proc.stdout + proc.stderr).strip().splitlines()[-6:]
        raise RuntimeError(f"{what} 红：" + " / ".join(tail))
    return proc


def build_rust() -> None:
    run_proc([cargo_path(), "build", "--release",
              "--manifest-path", str(CRATE / "Cargo.toml")], "cargo build --release")


def run_parity(out_dir: Path) -> str:
    run_proc([str(RUST_BIN), "--root", str(ROOT), "--out", str(out_dir)],
             "sihankor-kernel-parity 重算", timeout=300)
    path = out_dir / "rust-identities.tsv"
    if not path.is_file():
        raise RuntimeError(f"kernel-parity 未落 {path.name}")
    return path.read_text(encoding="utf-8")


def run_cargo_test() -> None:
    run_proc([cargo_path(), "test", "--manifest-path", str(CRATE / "Cargo.toml")],
             "cargo test（向量逐条断言含 tests/kernel_parity.rs）", timeout=1800)


def diff_lines(a: str, b: str) -> int:
    al, bl = a.splitlines(), b.splitlines()
    return sum(1 for x, y in zip(al, bl) if x != y) + abs(len(al) - len(bl))


def do_check(write: bool) -> int:
    problems: list[str] = []
    try:
        build_rust()
    except RuntimeError as e:
        return emit("reject", {"problems": [str(e)]}, 1)

    # 双跑确定性＋（落盘面）写 rust-identities.tsv
    try:
        with tempfile.TemporaryDirectory() as td1, tempfile.TemporaryDirectory() as td2:
            t1 = run_parity(Path(td1))
            t2 = run_parity(Path(td2))
        if t1 != t2:
            problems.append("Rust 重算两跑不同（确定性红：D 三规矩）")
        if write:
            GEN.mkdir(parents=True, exist_ok=True)
            TSV.write_text(t1, encoding="utf-8")
    except RuntimeError as e:
        return emit("reject", {"problems": [str(e)]}, 1)

    # 对表：与 Python 面 identities.tsv 逐行逐字节 diff 零差
    if not PY_TSV.is_file():
        problems.append(f"缺 {PY_TSV.relative_to(REPO_ANCHOR)}（Python 正脸未落盘）")
    else:
        py_text = PY_TSV.read_text(encoding="utf-8")
        if py_text != t1:
            n = diff_lines(py_text, t1)
            problems.append(f"身份对表 {n} 行不一致（权威＝Python 法源；先假定 Rust 错，对照潮汐事务设备 tide-poc 修 Rust）")
    rows = len([ln for ln in t1.splitlines() if ln.strip()]) - 1

    # 盘上新鲜度（门禁面）
    if not write:
        if not TSV.is_file():
            problems.append(f"缺 {TSV.relative_to(REPO_ANCHOR)}（先跑 python3 kernel_check.py 落盘）")
        elif TSV.read_text(encoding="utf-8") != t1:
            problems.append("盘上 rust-identities.tsv 不新鲜（重跑产出与盘上不一致）")

    # 向量面：cargo test 全绿（tests/kernel_parity.rs 逐条断言）
    try:
        run_cargo_test()
    except RuntimeError as e:
        problems.append(str(e))

    # 向量件新鲜度：Python 重产与盘上逐字节一致
    proc = subprocess.run([sys.executable, str(PATHS.get("kernel_vectors_src")), "--check"],
                          cwd=ROOT, capture_output=True, text=True, timeout=300)
    if proc.returncode != 0:
        problems.append("kernel-vectors.json 不新鲜或缺件：" + proc.stdout.strip()[-160:])

    ok = not problems
    print(f"  内核对表：{rows} 条身份逐行一致={not any('身份对表' in p for p in problems)}"
          f"｜cargo test 全绿={not any('cargo test' in p for p in problems)}"
          f"｜新鲜度={not any('不新鲜' in p or '缺' in p for p in problems)}")
    for p in problems:
        print(f"  [RED] {p}")
    print(f"  内核对表门：{'绿——Rust 判卷机核心与 Python 法源逐字节一致（权威不翻）' if ok else '红'}")
    return emit("ok" if ok else "reject",
                {"rows": rows, "problems": problems, "write": write},
                0 if ok else 1)


def main(argv: list[str]) -> int:
    try:
        if not argv:
            return do_check(write=True)
        if argv == ["--check"]:
            return do_check(write=False)
        return emit("usage", "kernel_check.py [--check]", 2)
    except (OSError, ValueError, KeyError, RuntimeError) as e:
        return emit("error", f"{type(e).__name__}: {e}", 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

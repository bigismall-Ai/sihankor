#!/usr/bin/env python3
"""总门禁（gates）——一条命令跑完十七道门；任一红即红。

用法：
    python3 py/gates.py
退出码：0＝全绿；1＝有红；2＝用法错。
stdout 末行输出单行 JSON。

十七道门：
  1. 自检      py/tide_poc.py        （身份、拒载、潮汐、账本重放、回指列）
  2. 裁定      py/ruling.py check    （格式、编号、引用）
  3. 证书      py/certificates.py    （Lean 证明：文件、hash、命令）
  4. 见证      py/witness.py         （正反样例）
  5. 覆盖      py/coverage.py        （公式有材料锚、有见证）
  6. 合拢      py/rt_check.py        （RT-02/03/04/05 四检：覆盖、无走私、回指可解、新鲜）
  7. 词册      py/terms.py           （id/cn/别名/状态/释义，断言用词在册）
  8. 符号      py/symbols.py         （式子与符号表对表，派生面重算）
  9. 核签      py/signoff.py check   （政策件、签核台账与包仓五红线、D1 收签流、夹具负正测；
              RUL signoff-d0/signoff-packet/preflight-screws §三）
 10. 誊写      py/transcriber.py --check（铭牌、事件链、账图对账；RUL transcriber-v1）
 11. Lean      py/lean_sketch.py --all
 12. 通道      py/intake.py --replay-all
 13. 视图      py/view.py --check    （模板件、回指列、材料册；RUL view-template）
 14. 铁鸟      py/ironbird/pcm.py --check（PCM 全跑＋报告新鲜度＋账链自洽＋零未处置偏差；RUL iron-bird-env）
 15. 真机对表  py/ironbird/crosscheck.py --check（Rust 核心 v0 构建＋跑批＋与铁鸟账本逐事件对表零偏差
              ＋双跑确定性＋报告新鲜度；RUL rust-core-v0）
 16. 内核对表  py/kernel_check.py --check（Rust 判卷机核心 v1 构建＋全册身份重算与 identities.tsv
              逐行逐字节零差＋向量面 cargo test 全绿＋双跑与向量新鲜度；权威不翻，RUL rust-core-v1）
 17. 提交门    py/hookgate.py        （GRA-14 执法面在位检查）

环境：证书门需要 PATH 里有 lean；真机对表与内核对表门需要 PATH 里有 cargo。若
~/.elan/bin 或 ~/.cargo/bin 存在而不在 PATH，本脚本自动放到最前（只影响本进程）。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = Path(__file__).resolve().parent

GATES = [
    ("自检", [str(PY / "tide_poc.py")]),
    ("裁定", [str(PY / "ruling.py"), "check"]),
    ("证书", [str(PY / "certificates.py")]),
    ("见证", [str(PY / "witness.py")]),
    ("覆盖", [str(PY / "coverage.py")]),
    ("合拢", [str(PY / "rt_check.py")]),
    ("词册", [str(PY / "terms.py")]),
    ("符号", [str(PY / "symbols.py")]),
    ("核签", [str(PY / "signoff.py"), "check"]),
    ("誊写", [str(PY / "transcriber.py"), "--check"]),
    ("Lean", [str(PY / "lean_sketch.py"), "--all"]),
    ("通道", [str(PY / "intake.py"), "--replay-all"]),
    ("视图", [str(PY / "view.py"), "--check"]),
    ("铁鸟", [str(PY / "ironbird" / "pcm.py"), "--check"]),
    ("真机对表", [str(PY / "ironbird" / "crosscheck.py"), "--check"]),
    ("内核对表", [str(PY / "kernel_check.py"), "--check"]),
    ("提交门", [str(PY / "hookgate.py")]),
]


def main(argv: list[str]) -> int:
    if argv:
        print(json.dumps({"tool": "gates", "status": "usage", "detail": "gates.py",
                          "forms_pending": []}, ensure_ascii=False))
        return 2

    env = dict(os.environ)
    for tool_dir, tool in ((Path.home() / ".elan" / "bin", "lean"),
                           (Path.home() / ".cargo" / "bin", "cargo")):
        if tool_dir.is_dir() and shutil.which(tool, path=env.get("PATH", "")) is None:
            env["PATH"] = str(tool_dir) + os.pathsep + env.get("PATH", "")

    failed = []
    for name, cmd in GATES:
        proc = subprocess.run([sys.executable, *cmd], cwd=ROOT, env=env,
                              capture_output=True, text=True, timeout=1800)
        tail = [ln for ln in (proc.stdout + proc.stderr).strip().splitlines() if ln.strip()]
        mark = "PASS" if proc.returncode == 0 else "FAIL"
        print(f"  [{mark}] {name}" + (f"  ← {tail[-1][:160]}" if proc.returncode else ""))
        if proc.returncode != 0:
            failed.append(name)

    print(f"  十七道门：{len(GATES) - len(failed)}/{len(GATES)} 绿")
    print(json.dumps({"tool": "gates", "status": "ok" if not failed else "reject",
                      "detail": {"failed": failed}, "forms_pending": []},
                     ensure_ascii=False))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

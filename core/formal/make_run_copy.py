#!/usr/bin/env python3
"""批57 工程面：TLC 运行副本的**机械生成件**（仓本位 spec → 运行副本）。

为什么有这件：批51 尾款在考场机真跑了两臂 TLC，两处**机械形变**当时是手抄的
（①去 5 行 `[] (` 包裹；②头部注释块后插入一段运行副本注记）——手抄位＝下次改
spec 就忘了同步运行副本，diff 留痕与实物便对不上。本件把这两步做成**机械步骤**：
输入＝仓本位 `core/formal/closure-gate.tla`，输出＝运行副本内容，**不留手工位**。

机械规则（两条，均 fail-closed）：
  ① 去 `[] (` 包裹：只动**性质段**（TypeOK 定义之后）的行——动作/常量/
     Init/Next/Spec/TypeOK 一字不动；命中处数必须恰为 5（与注记块所记
     「仅 5 行」相符），且 TypeOK 之前不得出现 `[] (`。
  ② 插入注记块：在**头部注释块之后**（首个顶层声明行 EXTENDS/CONSTANTS/…
     之前）插入**固定**的运行副本注记块——注记文字**逐字**复用
     `core/formal/tlc-b51/run-copy.diff` 里已存的那段，不另起版本、不改写。

纪律（TLA+ 要求文件名＝模块名，模块名不允许连字符——解析器直报 "File name
does not match the name of the top level module"）：
  仓本位的连字符件名（`closure-gate.tla`）只作**仓内可读名**，不直接喂 TLC；
  喂 TLC 的件 stem 必须＝模块名（`ClosureGate`）——仓内以 `-run-copy` 后缀标记
  运行副本（`ClosureGate-run-copy.tla`＝去后缀后 stem＝模块名），实际喂 TLC
  时复制/重命名为模块名（`ClosureGate.tla`，见运行档 `tlc-b51/run-manifest.md`）。

用法：
  python3 core/formal/make_run_copy.py --out <路径>    # 生成运行副本到 <路径>
  python3 core/formal/make_run_copy.py --check <路径>  # 与 <路径> 逐字节对表（不符即红）
  python3 core/formal/make_run_copy.py                 # 打到 stdout

纯标准库、无第三方依赖。
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

#: 本件所在目录＝core/formal/（仓本位 spec 的同目录）。
HERE = Path(__file__).resolve().parent
#: 缺省输入＝仓本位棋规件（法源侧锚件，本件只读不改）。
DEFAULT_SPEC = HERE / "closure-gate.tla"

#: 运行副本注记块（**逐字**复用 core/formal/tlc-b51/run-copy.diff 里已存的那段
#: ——12 行；不改写、不另起版本）。
NOTE_BLOCK = (
    '(* ⚠️ 运行副本注记（批51尾款 2026-11-27，/srv/siagent/bench/tlc-b51/）：    *)\n'
    '(* 本件与仓本位 closure-gate.tla（HEAD a143d44）的差异**只有**两处机械形变：*)\n'
    '(* ① 文件名 ClosureGate.tla——TLA+ 要求文件名＝模块名，仓本位连字符件名     *)\n'
    '(*    进不了 TLC 解析器；                                                    *)\n'
    '(* ② Safety／RuleMatchesTerminal／ForcedSubmitCarriesSubmit 三条性质把      *)\n'
    '(*    `[] (` 包裹改为 `(`——TLC 的 INVARIANTS 槽只收状态谓词（1.7.4 实测：   *)\n'
    '(*    带 [] 报 "not a state predicate"）。等值性：[]P 对 Spec 全部行为成立  *)\n'
    '(*    ⇔ P 对全部可达状态成立（TLC 逐状态查 invariant 即后者）。             *)\n'
    '(* 动作、常量、Init/Next/Spec、TypeOK 一字未动；diff 留痕见运行档           *)\n'
    '(* run-copy.diff。仓本位 spec 的运行形修复候批57 定夺（对表闸锚着           *)\n'
    '(* `Safety == [](...)` 形状，本尾款单不越权改仓本位）。                      *)\n'
    '(***************************************************************************)\n'
)

#: 机械规则①：`[] (` 包裹的记号（TLC 的 INVARIANTS 槽只收状态谓词）。
WRAPPER = "[] ("

#: 机械规则①：去包裹的处数必须恰为此值（与注记块所记「仅 5 行」相符）。
EXPECTED_WRAPPER_HITS = 5

#: 机械规则②：注记块插在首个**顶层声明行**之前（＝头部注释块之后）。
TOP_LEVEL_RE = re.compile(
    r"^(?:EXTENDS|CONSTANTS|VARIABLES|VARIABLE|LOCAL|ASSUME|THEOREM)\b")

#: 件内声明的模块名（TLA+ 头注行）。
MODULE_RE = re.compile(
    r"^[ \t]*-{3,}[ \t]*MODULE[ \t]+([A-Za-z0-9_]+)[ \t]*-{3,}[ \t]*$",
    re.M)


class TransformError(RuntimeError):
    """机械变换失败（fail-closed：不产半成品）。"""


def module_name(text: str) -> str:
    """读件内声明的模块名（读不出＝抛错，不猜）。"""
    m = MODULE_RE.search(text)
    if not m:
        raise TransformError("件内没有 MODULE 头注行——模块名读不出（fail-closed）")
    return m.group(1)


def strip_temporal_wrapper(text: str) -> tuple[str, int]:
    """机械规则①：去性质段的 `[] (` 包裹（只动那几条性质行）。

    返回（变换后文本，命中处数）。命中处数≠5、或 TypeOK 之前出现 `[] (` →
    抛 TransformError（fail-closed：不产半成品）。
    """
    lines = text.splitlines(keepends=True)
    typeok_idx = None
    for i, line in enumerate(lines):
        if re.match(r"^TypeOK\s*==", line):
            typeok_idx = i
            break
    if typeok_idx is None:
        raise TransformError("件内没有 TypeOK 定义行——性质段起点读不出（fail-closed）")
    hits = 0
    out: list[str] = []
    for i, line in enumerate(lines):
        if WRAPPER in line:
            if i <= typeok_idx:
                raise TransformError(
                    f"第 {i + 1} 行在 TypeOK 之前带 `[] ` 包裹——"
                    "动作/常量/Init/Next/Spec/TypeOK 一字不动（fail-closed）")
            line = line.replace(WRAPPER, "(", 1)
            hits += 1
        out.append(line)
    if hits != EXPECTED_WRAPPER_HITS:
        raise TransformError(
            f"去 `[] ` 包裹命中 {hits} 处，与注记块所记 {EXPECTED_WRAPPER_HITS} 处不符"
            "（spec 形状变了？先改注记块再改本件——fail-closed）")
    return "".join(out), hits


def insert_note_block(text: str) -> str:
    """机械规则②：在头部注释块之后插入固定的运行副本注记块。"""
    lines = text.splitlines(keepends=True)
    idx = None
    for i, line in enumerate(lines):
        if TOP_LEVEL_RE.match(line):
            idx = i
            break
    if idx is None:
        raise TransformError(
            "件内没有顶层声明行（EXTENDS/CONSTANTS/…）——插入点读不出（fail-closed）")
    return "".join(lines[:idx]) + NOTE_BLOCK + "".join(lines[idx:])


def build_run_copy(spec_text: str) -> str:
    """仓本位 spec 文本 → 运行副本文本（全机械，无手工位）。"""
    text, _hits = strip_temporal_wrapper(spec_text)
    return insert_note_block(text)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="从仓本位 TLA+ spec 机械生成 TLC 运行副本（批57）")
    ap.add_argument("--spec", type=Path, default=DEFAULT_SPEC,
                    help="仓本位 spec（缺省＝本件同目录的 closure-gate.tla）")
    ap.add_argument("--out", type=Path, default=None,
                    help="把生成结果写到该路径")
    ap.add_argument("--check", type=Path, default=None,
                    help="把生成结果与该路径逐字节对表（不符即红，退码 1）")
    args = ap.parse_args(argv)

    try:
        spec_bytes = args.spec.read_bytes()
        out_bytes = build_run_copy(spec_bytes.decode("utf-8")).encode("utf-8")
    except (OSError, UnicodeDecodeError, TransformError) as exc:
        print(f"生成失败（fail-closed）：{exc}", file=sys.stderr)
        return 2

    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_bytes(out_bytes)
    if args.check is not None:
        try:
            landed = args.check.read_bytes()
        except OSError as exc:
            print(f"对表件读不到（fail-closed）：{exc}", file=sys.stderr)
            return 2
        if landed != out_bytes:
            print(f"对表红：生成件 ≠ {args.check}（字节不等）", file=sys.stderr)
            return 1
        print(f"对表绿：生成件 ＝ {args.check}（字节逐字相同）")
    if args.out is None and args.check is None:
        sys.stdout.write(out_bytes.decode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

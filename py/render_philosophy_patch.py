#!/usr/bin/env python3
"""哲学反哺 patch 渲染设备（render-philosophy-patch）——把采纳的草案渲成 unified diff，供用户亲套。

用法：
    python3 py/render_philosophy_patch.py --draft <草案件> --target <哲学仓目标文件>
                                           --out <patch 落点> [--heading <H2 标题>]
                                           [--root <哲学仓根>] [--format-check] [--json]
退出码：0＝绿（渲出）；1＝有红（拒渲）；2＝用法错。

红线（工程永不写哲学仓）：
  · 目标文件一律只读打开（'r' 模式），本件只产出 .patch 文本；
  · patch 落点若落在哲学仓根之内 → 拒渲红（不许写哲学仓）；
  · 目标文件不在盘 → 拒渲红（不拿空文件充数）；
  · 草案与目标重复段冲突（同名 H2 段，或逐字重复的正文段）→ 拒渲红；
  · 草案的一级标题不随 patch 落地（全文一级标题唯一，patch 永不新增 H1）。

体例面（--format-check）：对照哲学仓 FORMAT.md 查草案禁则——箭头符号／粗体／斜体／
  水平线／未标语言的围栏代码块／以块引用框注哲学命题；违者点名红。
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from pathlib import Path

TOOL = "render-philosophy-patch"
ROOT = Path(__file__).resolve().parent.parent

ARROWS = {"→": "U+2192", "←": "U+2190", "↑": "U+2191", "↓": "U+2193", "⇒": "U+21D2"}
FENCE_RE = re.compile(r"^\s*```(.*)$")
BOLD_RE = re.compile(r"\*\*")
ITALIC_RE = re.compile(r"(?<!\*)\*(?!\*)")
HR_RE = re.compile(r"^\s*(-{3,}|\*{3,}|_{3,})\s*$")
TABLE_SEP_RE = re.compile(r"^\|[\s\-:|]*\|$")
H2_RE = re.compile(r"^##\s+(.+?)\s*$")
H1_RE = re.compile(r"^#\s+(.+?)\s*$")
HEAD_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail}, ensure_ascii=False))
    return code


def paragraphs(text: str) -> list[str]:
    """分段：空行分隔的块（逐行右trim 后拼）。"""
    blocks: list[str] = []
    cur: list[str] = []
    for line in text.splitlines():
        if line.strip():
            cur.append(line.rstrip())
        else:
            if cur:
                blocks.append("\n".join(cur))
                cur = []
    if cur:
        blocks.append("\n".join(cur))
    return blocks


def norm(block: str) -> str:
    """归一：逐行左trim后拼（空格差异不算冲突，行序变化算）。"""
    return "\n".join(ln.strip() for ln in block.splitlines())


def split_draft(text: str) -> tuple[str, str]:
    """拆草案：去一级标题（patch 永不新增 H1），余下为正文体。"""
    lines = text.splitlines()
    i = 0
    while i < len(lines) and not lines[i].strip():
        i += 1
    if i < len(lines) and H1_RE.match(lines[i]):
        i += 1
    return "\n".join(lines[i:]).strip("\n"), (H1_RE.match(lines[i - 1]).group(1)
                                               if i > 0 and H1_RE.match(lines[i - 1]) else "")


def format_problems(draft: str) -> list[str]:
    """FORMAT 禁则自查：箭头／粗体／斜体／水平线／无语言围栏／块引用框注。"""
    problems: list[str] = []
    in_fence = False
    for idx, line in enumerate(draft.splitlines(), start=1):
        m = FENCE_RE.match(line)
        if m:
            if not in_fence:
                in_fence = True
                if not m.group(1).strip():
                    problems.append(f"第 {idx} 行：围栏代码块未标语言（FORMAT 禁则）")
            else:
                in_fence = False
            continue
        if in_fence:
            continue
        for ch, code in ARROWS.items():
            if ch in line:
                problems.append(f"第 {idx} 行：箭头符号 {ch}（{code}）——FORMAT 禁则，层层相承用文字")
        if BOLD_RE.search(line):
            problems.append(f"第 {idx} 行：粗体标记 ** ——FORMAT 禁则，术语强调改行内代码")
        if ITALIC_RE.search(line):
            problems.append(f"第 {idx} 行：斜体标记 * ——FORMAT 禁则")
        if HR_RE.match(line):
            problems.append(f"第 {idx} 行：水平分割线 ——FORMAT 禁则")
        if line.lstrip().startswith("> "):
            problems.append(f"第 {idx} 行：块引用框注 ——FORMAT 禁则，块引用只限引用外部文本")
    return problems


def demote_h2(body: str) -> str:
    """草案内的二级标题降一级（落进新段容器之下，避免与既有二级标题平级铺开）。"""
    out = []
    for line in body.splitlines():
        m = H2_RE.match(line)
        out.append(f"### {m.group(1)}" if m else line)
    return "\n".join(out)


def heading_titles(text: str) -> list[str]:
    """全文标题名（任意层级）——重复标题即冲突。"""
    out = []
    for line in text.splitlines():
        m = HEAD_RE.match(line)
        if m:
            out.append(m.group(2))
    return out


def find_root(target: Path, explicit: str | None) -> Path | None:
    """哲学仓根：显式 --root，或目标向上最近含 FORMAT.md 的目录（哲学仓标记件）。
    找不到即 None——目标不在哲学仓内（如离线牙床的临时目标），此时无写护栏。"""
    if explicit:
        return Path(explicit).resolve()
    for parent in [target.parent] + list(target.parents):
        if (parent / "FORMAT.md").is_file():
            return parent
    return None


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--draft", default=None)
    ap.add_argument("--target", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--heading", default=None)
    ap.add_argument("--root", default=None)
    ap.add_argument("--format-check", action="store_true")
    ap.add_argument("--json", dest="as_json", action="store_true")
    ap.add_argument("--help", "-h", action="store_true")
    try:
        args = ap.parse_args(argv)
    except SystemExit:
        return emit("reject", "参数不认得", 2)
    if args.help or not (args.draft and args.target and args.out):
        print(__doc__)
        return emit("reject", "用法错：--draft／--target／--out 必填", 2)

    draft_path = Path(args.draft).resolve()
    target_path = Path(args.target).resolve()
    out_path = Path(args.out).resolve()
    problems: list[str] = []

    # ———— 红线一：目标只读；不在盘即拒渲 ————
    if not draft_path.is_file():
        problems.append(f"草案件不在盘：{draft_path}")
    if not target_path.is_file():
        problems.append(f"目标文件缺失，拒渲：{target_path}（不拿空文件充数）")
    if problems:
        print("render-philosophy-patch 红：")
        for p in problems:
            print(f"  - {p}")
        return emit("reject", problems, 1)

    target_text = target_path.read_text(encoding="utf-8")   # 只读打开（'r'）
    draft_text = draft_path.read_text(encoding="utf-8")
    root = find_root(target_path, args.root)

    # ———— 红线二：patch 落点不得落在哲学仓内 ————
    if out_path == target_path:
        problems.append(f"patch 落点与目标文件同路径，拒写：{out_path}")
    if root is not None:
        try:
            out_path.relative_to(root)
            problems.append(f"patch 落点落在哲学仓内（{root}），拒写：{out_path}")
        except ValueError:
            pass

    body, h1 = split_draft(draft_text)
    heading = args.heading or (re.sub(r"（[^）]*）\s*$", "", h1).strip() if h1 else "")
    if heading:
        body = demote_h2(body)

    # ———— 红线三：重复段冲突检测 ————
    target_paras = {norm(p) for p in paragraphs(target_text)}
    target_lines = {ln.strip() for ln in target_text.splitlines() if ln.strip()}
    target_titles = heading_titles(target_text)
    if heading and heading in target_titles:
        problems.append(f"冲突：目标已有同名标题「{heading}」——重复段，拒渲")
    for p in paragraphs(body):
        m = HEAD_RE.match(p.splitlines()[0]) if p.splitlines() else None
        if m and m.group(2) in target_titles:
            problems.append(f"冲突：草案标题「{m.group(2)}」与目标同名——重复段，拒渲")
            continue
        if len(norm(p)) >= 12 and norm(p) in target_paras:
            head = norm(p).splitlines()[0][:40]
            problems.append(f"冲突：草案正文段与目标逐字重复——「{head}」，拒渲")
    # 行级重复：单行逐字重复也是重复段（段落级抓不到时的兜底）
    # 表格结构行不算内容重复（表头行与分隔行是通用记法，逐字撞上不算冲突）。
    body_lines = body.splitlines()
    for i, ln in enumerate(body_lines):
        s = ln.strip()
        if not s:
            continue
        if s.startswith("|"):
            if TABLE_SEP_RE.match(s):
                continue
            nxt = body_lines[i + 1].strip() if i + 1 < len(body_lines) else ""
            if TABLE_SEP_RE.match(nxt):
                continue
        if len(s) >= 12 and s in target_lines:
            problems.append(f"冲突：草案正文行与目标逐字重复——「{s[:40]}」，拒渲")
    if args.format_check:
        problems += format_problems(body)

    if problems:
        print("render-philosophy-patch 红：")
        for p in problems:
            print(f"  - {p}")
        return emit("reject", problems, 1)

    # ———— 渲染：目标正文＋新增二级段（patch 只增不改） ————
    new_body = f"\n## {heading}\n\n{body}\n" if heading else f"\n{body}\n"
    new_text = target_text if target_text.endswith("\n") else target_text + "\n"
    new_text = new_text + new_body
    rel = target_path.relative_to(root).as_posix() if root is not None and root in target_path.parents else target_path.name
    diff = list(difflib.unified_diff(
        target_text.splitlines(keepends=True), new_text.splitlines(keepends=True),
        fromfile=f"a/{rel}", tofile=f"b/{rel}", n=3))
    patch = "".join(diff)
    if not patch:
        problems.append("渲染结果为空 diff（草案与目标无差异）")
        print("render-philosophy-patch 红：")
        for p in problems:
            print(f"  - {p}")
        return emit("reject", problems, 1)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(patch, encoding="utf-8")
    if args.as_json:
        print(json.dumps({"tool": TOOL, "status": "ok",
                          "detail": {"target": str(target_path), "out": str(out_path),
                                     "heading": heading, "bytes": len(patch.encode("utf-8")),
                                     "added_lines": sum(1 for ln in diff if ln.startswith("+")
                                                        and not ln.startswith("+++"))}},
                         ensure_ascii=False))
        return emit("ok", f"patch 已渲：{out_path}", 0)
    print(f"render-philosophy-patch 渲出：{out_path}（{len(patch.encode('utf-8'))} 字节）")
    print(f"目标（只读）：{target_path}")
    print(f"落点段标题：## {heading}")
    print("工程不套用——patch 供用户亲套（工程永不写哲学仓）。")
    return emit("ok", f"patch 已渲：{out_path}", 0)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

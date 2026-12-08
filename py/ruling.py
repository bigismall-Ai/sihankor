#!/usr/bin/env python3
"""裁定归一化设备（ruling）——裁定正文只由设备渲，不手写迁入。

用法：
    python3 py/ruling.py check                 # 查 law/rulings/ 格式与引用
    python3 py/ruling.py render <draft.toml>   # 草稿 → 固定格式裁定
    python3 py/ruling.py sign <file.md> --by X # 待签 → 已签发（只动那一行）
    python3 py/ruling.py show <file.md>        # 打印解析结果
退出码：0＝合规/成功；1＝有违例；2＝用法错或内部异常。
stdout 末行输出单行 JSON（tool/status/detail/forms_pending）。

规范格式（六条）：
  1. 文件名就是引用名：<slug>.md（小写字母/数字/连字符），全局唯一。
  2. 首行 # 标题[（待签）]；不写日期、不写序号——何时归 git，顺序无意义。
  3. 待签只在首行加后缀；签发即删后缀，正文一字不动。
  4. 节序 ## 一、二、三…… 连续；附件独立编号 ## 附件 A · 名称。
  5. 末行必为「来源：……」；法源目录自包含，不写 docs/ 活指针。
  6. 引用可用：法源里 ruling = "<slug>" 必须指得到本目录同名裁定。
"""
from __future__ import annotations

import json
import re
import sys
import tomllib
from pathlib import Path

from boot import repo_root, paths as _paths  # noqa: E402  唯一 bootstrap

ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)
import pathreg  # noqa: E402  共享库（路径源件相对位由它给出；导入位由 boot.paths 装好）
RULINGS = PATHS.join("core_law", "rulings")
#: 法源面扫查范围：core/ 下的两棵现存子树（core_law／core_mathematical_model
#: 两键各一根——core/ 无单一目录键；core_specs／core_formal 两键只存在于目标
#: 布局（当前布局缺件，取键即红），故不列入当前扫描面）＋路径源件本身
#: （其相对位由共享库 pathreg 给出，本件不手拼）。
CORE_TREES = tuple(PATHS.get(k) for k in ("core_law", "core_mathematical_model")) \
    + (PATHS.root / pathreg.REGISTRY_REL,)

TOOL = "ruling"
CN = "一二三四五六七八九十"
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
SECTION_RE = re.compile(r"^## ([一二三四五六七八九十]+)、(.+)$")
APPENDIX_RE = re.compile(r"^## 附件 ([A-Z]) · (.+)$")
STATUS_SUFFIX = "（待签）"
LIVE_DOCS_PTR = re.compile(r"docs/[\w./-]*\.md")
RULING_REF_RE = re.compile(r'ruling\s*=\s*"([^"]+)"')


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


# ==========================================================================
# 解析
# ==========================================================================
def parse(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    info = {"path": path, "slug": path.stem, "problems": []}

    if not SLUG_RE.match(path.stem):
        info["problems"].append("文件名不合 <slug>.md（小写字母/数字/连字符）")

    head = lines[0] if lines else ""
    if not head.startswith("# ") or not head[2:].strip():
        info["problems"].append("首行不合 `# 标题[（待签）]`")
        info["title"], info["status"] = None, None
    else:
        title = head[2:].strip()
        if title.endswith(STATUS_SUFFIX):
            info["status"], info["title"] = "待签", title[: -len(STATUS_SUFFIX)]
        else:
            info["status"], info["title"] = "已签发", title

    sections = []
    for line in lines[1:]:
        s = SECTION_RE.match(line)
        if s:
            sections.append(s.group(1))
        elif APPENDIX_RE.match(line):
            sections.append("附件")
    info["sections"] = [s for s in sections if s != "附件"]
    expected = list(CN[: len(info["sections"])])
    if info["sections"] and info["sections"] != expected:
        info["problems"].append(
            f"节序不连续：{''.join(info['sections'])}（应为 {''.join(expected)}）")

    tail = [ln for ln in lines if ln.strip()]
    info["has_source"] = bool(tail) and tail[-1].startswith("来源：")
    if not info["has_source"]:
        info["problems"].append("末行缺「来源：……」")

    for line in lines:
        if LIVE_DOCS_PTR.search(line) and "迁入" not in line:
            info["problems"].append("出现 docs/ 活指针（法源目录须自包含）")
            break

    return info


def load_all() -> list[dict]:
    if not RULINGS.exists():
        return []
    return [parse(p) for p in sorted(RULINGS.glob("*.md"))]


def check_refs() -> list[tuple[str, str]]:
    """法源里的 ruling = "<slug>" 必须指得到同名裁定。"""
    out: list[tuple[str, str]] = []
    slugs = {p.stem for p in RULINGS.glob("*.md")} if RULINGS.exists() else set()
    for tree in CORE_TREES:
        for path in sorted(tree.rglob("*.toml")):
            text = path.read_text(encoding="utf-8")
            for slug in RULING_REF_RE.findall(text):
                if slug not in slugs:
                    out.append((str(path.relative_to(ROOT)), f"引用不存在的裁定 {slug!r}"))
    return out


def check_all() -> list[tuple[str, str]]:
    """返回 (文件, 问题) 列表；空列表＝合规。"""
    out: list[tuple[str, str]] = []
    for r in load_all():
        for problem in r["problems"]:
            out.append((r["path"].name, problem))
    out += check_refs()
    return out


# ==========================================================================
# 渲染
# ==========================================================================
def render_draft(draft: dict) -> tuple[str, str]:
    slug, title = draft["slug"], draft["title"]
    status = draft.get("status", "待签")
    if status not in ("待签", "已签发"):
        raise ValueError(f"status 只能是 待签/已签发，收到 {status!r}")
    if not SLUG_RE.fullmatch(slug):
        raise ValueError(f"slug 只能是小写字母/数字/连字符，收到 {slug!r}")

    head = f"# {title}" + (STATUS_SUFFIX if status == "待签" else "")
    status_line = "签发即生效，签发前为草稿。" if status == "待签" else "本件已签发。"
    out = [head, "",
           f"本件是裁定叙事的冷档；法源件只留裁定指针。{status_line}", ""]

    for i, sec in enumerate(draft.get("section", [])):
        out += [f"## {CN[i]}、{sec['heading']}", ""]
        out += [f"- {b}" for b in sec.get("bullets", [])]
        out.append("")

    for i, app in enumerate(draft.get("appendix", [])):
        out += [f"## 附件 {chr(65 + i)} · {app['name']}", ""]
        out += list(app.get("lines", [])) + [""]

    out.append(f"来源：{draft['source']}")
    return "\n".join(out) + "\n", f"{slug}.md"


# ==========================================================================
# 命令
# ==========================================================================
def cmd_check(argv: list[str]) -> int:
    findings = check_all()
    if findings:
        for name, problem in findings:
            print(f"  [RED] {name}  ← {problem}")
        return emit("reject", {"violations": len(findings)}, 1)
    print(f"  裁定 {len(load_all())} 件，格式与引用全绿")
    return emit("ok", {"rulings": len(load_all())}, 0)


def cmd_render(argv: list[str]) -> int:
    if len(argv) != 1:
        return emit("usage", "render <draft.toml>", 2)
    with open(Path(argv[0]), "rb") as f:
        draft = tomllib.load(f)
    text, name = render_draft(draft)
    target = RULINGS / name
    if target.exists():
        return emit("reject", f"{name} 已存在（不覆盖已落盘裁定）", 1)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    print(f"  已渲染 {target.relative_to(ROOT)}")
    return emit("ok", {"path": str(target.relative_to(ROOT))}, 0)


def cmd_sign(argv: list[str]) -> int:
    by = None
    args = list(argv)
    if "--by" in args:
        i = args.index("--by")
        by = args[i + 1]
        del args[i:i + 2]
    if len(args) != 1 or not by:
        return emit("usage", "sign <file.md> --by <签名人>", 2)
    path = RULINGS / Path(args[0]).name
    if not path.exists():
        return emit("reject", f"{path.name} 不存在", 1)
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines[0].endswith(STATUS_SUFFIX):
        return emit("reject", "本来就已签发（无待签后缀）", 1)
    lines[0] = lines[0][: -len(STATUS_SUFFIX)]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"  已签发 {path.name}（{by}）")
    return emit("ok", {"path": path.name, "signed_by": by}, 0)


def cmd_show(argv: list[str]) -> int:
    if len(argv) != 1:
        return emit("usage", "show <file.md>", 2)
    info = parse(RULINGS / Path(argv[0]).name)
    print(json.dumps({k: v for k, v in info.items() if k != "path"},
                     ensure_ascii=False, indent=2))
    ok = not info["problems"]
    return emit("ok" if ok else "reject", info["problems"], 0 if ok else 1)


# ==========================================================================
# 归一化：把结构差异收成一种写法（默认只报，不写）
# ==========================================================================
CODE_FENCE_RE = re.compile(r"^\s*```")
BULLET_RE = re.compile(r"^(\s*)[*•]\s+")


def canonical_intro(status: str) -> str:
    tail = "签发即生效，签发前为草稿。" if status == "待签" else "本件已签发。"
    return "本件是裁定叙事的冷档；法源件只留裁定指针。" + tail


def normalize_text(text: str, status: str) -> tuple[str, list[str]]:
    changes: list[str] = []
    lines = text.splitlines()

    fences = sum(1 for ln in lines if CODE_FENCE_RE.match(ln))
    if fences:
        lines = [ln for ln in lines if not CODE_FENCE_RE.match(ln)]
        changes.append(f"去代码围栏 {fences} 行（内容留作平铺原文）")

    bullets = 0
    fixed = []
    for ln in lines:
        m = BULLET_RE.match(ln)
        if m:
            ln = BULLET_RE.sub(lambda mm: mm.group(1) + "- ", ln, count=1)
            bullets += 1
        fixed.append(ln)
    lines = fixed
    if bullets:
        changes.append(f"条目符号统一为「- 」{bullets} 处")

    trailing = sum(1 for ln in lines if ln != ln.rstrip())
    if trailing:
        lines = [ln.rstrip() for ln in lines]
        changes.append(f"去行尾空格 {trailing} 行")

    idx = next((i for i in range(1, len(lines)) if lines[i].strip()), None)
    if idx is not None and not lines[idx].startswith("## "):
        want = canonical_intro(status)
        if lines[idx] != want:
            lines[idx] = want
            changes.append("引言句归一")

    squeezed, blanks = [], 0
    for ln in lines:
        if not ln.strip():
            blanks += 1
            if blanks > 1:
                continue
        else:
            blanks = 0
        squeezed.append(ln)
    if squeezed != lines:
        changes.append("压缩连续空行")
    lines = squeezed

    tail = len(lines) - 1
    while tail >= 0 and not lines[tail].strip():
        tail -= 1
    if tail >= 0 and lines[tail].startswith("来源：") and tail - 1 >= 0 and lines[tail - 1].strip():
        lines.insert(tail, "")
        changes.append("来源前补空行")

    out = "\n".join(lines).rstrip("\n") + "\n"
    if out != text and not changes:
        changes.append("行文末尾归一")
    return out, changes


def cmd_normalize(argv: list[str]) -> int:
    write = "--write" in argv
    report = {}
    changed = 0
    for path in sorted(RULINGS.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        status = parse(path)["status"] or "已签发"
        new, changes = normalize_text(text, status)
        if not changes:
            continue
        changed += 1
        report[path.name] = changes
        print(f"  [DIFF] {path.name}")
        for c in changes:
            print(f"         · {c}")
        if write:
            path.write_text(new, encoding="utf-8")
    if not changed:
        print("  全部已是规范形，无需归一")
    print(f"  {'已写回' if write else '仅报告（加 --write 才落盘）'}：{changed} 件")
    return emit("ok", {"changed": changed, "written": write, "files": report}, 0)


def main(argv: list[str]) -> int:
    try:
        if not argv:
            return emit("usage", "check | normalize [--write] | render <draft.toml> | sign <file> --by X | show <file>", 2)
        cmd, rest = argv[0], argv[1:]
        if cmd == "check":
            return cmd_check(rest)
        if cmd == "render":
            return cmd_render(rest)
        if cmd == "sign":
            return cmd_sign(rest)
        if cmd == "show":
            return cmd_show(rest)
        if cmd == "normalize":
            return cmd_normalize(rest)
        return emit("usage", f"未知子命令 {cmd}", 2)
    except (OSError, KeyError, ValueError, tomllib.TOMLDecodeError) as e:
        return emit("error", f"{type(e).__name__}: {e}", 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

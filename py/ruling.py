#!/usr/bin/env python3
"""裁定归一化设备（ruling）——裁定正文只由设备渲，不手写迁入。

用法：
    python3 py/ruling.py check                 # 查 _rulings/ 格式与编号
    python3 py/ruling.py render <draft.toml>   # 草稿 → 固定格式裁定
    python3 py/ruling.py sign <file.md> --by X # 待签 → 已签发（只动那一行）
    python3 py/ruling.py show <file.md>        # 打印解析结果
退出码：0＝合规/成功；1＝有违例；2＝用法错或内部异常。
stdout 末行输出单行 JSON（tool/status/detail/forms_pending）。

规范格式（七条）：
  1. 文件名  YYYY-MM-DD-<slug>.md
  2. 首行    # RUL-YYYY-MM-DD-NN · 标题[（待签）]
  3. 编号    全局唯一，且日期与文件名日期一致
  4. 状态    首行后缀（待签）；无后缀＝已签发；其它写法即违例
  5. 节序    ## 一、二、三…… 连续；附件独立编号（## 附件 A · 名称）
  6. 末行    来源：……
  7. 指针    法源目录自包含：不写 docs/ 下的活指针
"""
from __future__ import annotations

import json
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RULINGS = ROOT / "core" / "mathematical-model" / "_rulings"

TOOL = "ruling"
CN = "一二三四五六七八九十"
FILE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})-([a-z0-9][a-z0-9-]*)\.md$")
HEAD_RE = re.compile(r"^# RUL-(\d{4}-\d{2}-\d{2})-(\d{2}) · (.+?)\s*$")
SECTION_RE = re.compile(r"^## ([一二三四五六七八九十]+)、(.+)$")
APPENDIX_RE = re.compile(r"^## 附件 ([A-Z]) · (.+)$")
STATUS_SUFFIX = "（待签）"
LIVE_DOCS_PTR = re.compile(r"docs/[\w./-]*\.md")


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
    info = {"path": path, "text": text, "problems": []}
    m = FILE_RE.match(path.name)
    if not m:
        info["problems"].append("文件名不合 YYYY-MM-DD-<slug>.md")
        info["file_date"] = None
    else:
        info["file_date"] = m.group(1)

    head = lines[0] if lines else ""
    h = HEAD_RE.match(head)
    if not h:
        info["problems"].append("首行不合 `# RUL-YYYY-MM-DD-NN · 标题`")
        info.update({"date": None, "number": None, "title": None, "status": None})
    else:
        info["date"], info["number"] = h.group(1), h.group(2)
        title = h.group(3)
        if title.endswith(STATUS_SUFFIX):
            info["status"], info["title"] = "待签", title[: -len(STATUS_SUFFIX)]
        else:
            info["status"], info["title"] = "已签发", title
        if info["file_date"] and info["date"] != info["file_date"]:
            info["problems"].append("编号日期与文件名日期不一致")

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

    if info["sections"] and info["sections"][0] != "一":
        info["problems"].append("正文须从「一、」起")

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


def check_all() -> list[tuple[str, str]]:
    """返回 (文件名, 问题) 列表；空列表＝合规。"""
    out: list[tuple[str, str]] = []
    seen: dict[tuple[str, str], str] = {}
    for r in load_all():
        for problem in r["problems"]:
            out.append((r["path"].name, problem))
        if r["date"] and r["number"]:
            key = (r["date"], r["number"])
            if key in seen:
                out.append((r["path"].name, f"编号撞车：同 {seen[key]}"))
            else:
                seen[key] = r["path"].name
    return out


# ==========================================================================
# 渲染
# ==========================================================================
def render_draft(draft: dict) -> tuple[str, str]:
    date, number = draft["date"], draft["number"]
    slug, title = draft["slug"], draft["title"]
    status = draft.get("status", "待签")
    if status not in ("待签", "已签发"):
        raise ValueError(f"status 只能是 待签/已签发，收到 {status!r}")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        raise ValueError(f"date 须为 YYYY-MM-DD，收到 {date!r}")
    if not re.fullmatch(r"\d{2}", number):
        raise ValueError(f"number 须为两位数字，收到 {number!r}")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", slug):
        raise ValueError(f"slug 只能是小写字母/数字/连字符，收到 {slug!r}")

    head = f"# RUL-{date}-{number} · {title}" + (STATUS_SUFFIX if status == "待签" else "")
    status_line = "签发即生效，签发前为草稿。" if status == "待签" else "本件已签发。"
    out = [head, "",
           f"本件是裁定叙事的冷档；法源件只留裁定号指针。{status_line}", ""]

    for i, sec in enumerate(draft.get("section", [])):
        out += [f"## {CN[i]}、{sec['heading']}", ""]
        out += [f"- {b}" for b in sec.get("bullets", [])]
        out.append("")

    for i, app in enumerate(draft.get("appendix", [])):
        out += [f"## 附件 {chr(65 + i)} · {app['name']}", ""]
        out += list(app.get("lines", [])) + [""]

    out.append(f"来源：{draft['source']}")
    return "\n".join(out) + "\n", f"{date}-{slug}.md"


# ==========================================================================
# 命令
# ==========================================================================
def cmd_check(argv: list[str]) -> int:
    findings = check_all()
    if findings:
        for name, problem in findings:
            print(f"  [RED] {name}  ← {problem}")
        return emit("reject", {"violations": len(findings)}, 1)
    print(f"  裁定 {len(load_all())} 件，格式与编号全绿")
    return emit("ok", {"rulings": len(load_all())}, 0)


def cmd_render(argv: list[str]) -> int:
    if len(argv) != 1:
        return emit("usage", "render <draft.toml>", 2)
    draft_path = Path(argv[0])
    with open(draft_path, "rb") as f:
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
    print(json.dumps({k: v for k, v in info.items() if k not in ("path", "text")},
                     ensure_ascii=False, indent=2))
    return emit("ok" if not info["problems"] else "reject", info["problems"], 0 if not info["problems"] else 1)


def main(argv: list[str]) -> int:
    try:
        if not argv:
            return emit("usage", "check | render <draft.toml> | sign <file> --by X | show <file>", 2)
        cmd, rest = argv[0], argv[1:]
        if cmd == "check":
            return cmd_check(rest)
        if cmd == "render":
            return cmd_render(rest)
        if cmd == "sign":
            return cmd_sign(rest)
        if cmd == "show":
            return cmd_show(rest)
        return emit("usage", f"未知子命令 {cmd}", 2)
    except (OSError, KeyError, ValueError, tomllib.TOMLDecodeError) as e:
        return emit("error", f"{type(e).__name__}: {e}", 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

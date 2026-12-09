#!/usr/bin/env python3
"""词册门禁（terms）——自建词册第一版：查词条本身，再核材料断言用词在册。

用法：
    python3 py/terms.py            # 跑门禁
    python3 py/terms.py --list     # 列词条
退出码：0＝全绿；1＝有红；2＝用法错。
stdout 末行输出单行 JSON。

五查（fail-closed：缺文件即红，不跳过）：
  1. id 合法（小写字母/数字开头，只含小写字母、数字、连字符）且唯一；
  2. cn 非空且唯一；
  3. 别名不得与任何 id／cn／别的别名撞；
  4. status 在闭集 {proposed, stable}；definition 非空且 ≤60 字；anchor 非空；
  5. claims.toml 的 terms 字段每个词必须在册（对上 cn 或别名）。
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
TERMS = PATHS.join("core_law", "terms.toml")
CLAIMS = PATHS.join("core_mathematical_model", "_material", "claims.toml")

TOOL = "terms"
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
STATUSES = ("proposed", "stable")
DEF_MAX = 60
REQUIRED = ("id", "cn", "aliases", "definition", "status", "anchor")


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


def load_terms() -> tuple[list[dict], list[str]]:
    if not TERMS.is_file():
        return [], [f"缺词册 {TERMS.relative_to(ROOT)}（fail-closed，不跳过）"]
    try:
        doc = tomllib.loads(TERMS.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        return [], [f"词册解析失败：{e}"]
    rows = doc.get("term", [])
    if not rows:
        return [], ["词册为空（fail-closed，不跳过）"]
    return rows, []


def load_claim_terms() -> tuple[list[str], list[str]]:
    """材料断言里出现过的词，按出现序去重。"""
    if not CLAIMS.is_file():
        return [], [f"缺材料册 {CLAIMS.relative_to(ROOT)}（fail-closed，不跳过）"]
    try:
        doc = tomllib.loads(CLAIMS.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        return [], [f"材料册解析失败：{e}"]
    words: list[str] = []
    for claim in doc.get("claim", []):
        for w in claim.get("terms", []):
            if w not in words:
                words.append(w)
    return words, []


def check_rows(rows: list[dict]) -> tuple[list[str], dict[str, str]]:
    """返回 (问题列表, cn/别名 → id)。分两遍：先收齐 id/cn，再查别名撞车。"""
    problems: list[str] = []
    ids: dict[str, str] = {}
    cns: dict[str, str] = {}
    aliases: dict[str, str] = {}          # 别名 → 属主 id
    usable: list[dict] = []

    for i, row in enumerate(rows, 1):
        missing = [k for k in REQUIRED if k not in row]
        if missing:
            problems.append(f"第 {i} 条缺字段：{'、'.join(missing)}")
            continue
        usable.append(row)

        tid, cn = row["id"], row["cn"]
        if not isinstance(tid, str) or not ID_RE.match(tid):
            problems.append(f"id 不合法：{tid!r}（小写字母/数字/连字符，字母或数字开头）")
        elif tid in ids:
            problems.append(f"id 重复：{tid}")
        else:
            ids[tid] = cn

        if not isinstance(cn, str) or not cn.strip():
            problems.append(f"{tid} 的 cn 为空")
        elif cn in cns:
            problems.append(f"cn 重复：{cn}（{cns[cn]} 与 {tid}）")
        else:
            cns[cn] = tid

        if not isinstance(row["aliases"], list) or any(
                not isinstance(a, str) or not a.strip() for a in row["aliases"]):
            problems.append(f"{tid} 的 aliases 必须是字符串数组")
            row["aliases"] = []

        if row["status"] not in STATUSES:
            problems.append(f"{tid} 的 status 越界：{row['status']!r}（只许 {'/'.join(STATUSES)}）")

        definition = row["definition"]
        if not isinstance(definition, str) or not definition.strip():
            problems.append(f"{tid} 的 definition 为空")
        elif len(definition) > DEF_MAX:
            problems.append(f"{tid} 的 definition 超长：{len(definition)} 字 > {DEF_MAX}")

        anchor = row["anchor"]
        if not isinstance(anchor, str) or not anchor.strip():
            problems.append(f"{tid} 的 anchor 为空（自造词写「内部术语，豁免待裁」）")

    for row in usable:
        tid = row["id"]
        for a in row["aliases"]:
            if a in ids:
                problems.append(f"{tid} 的别名 {a!r} 与 id 撞")
            elif a in cns:
                problems.append(f"{tid} 的别名 {a!r} 与 cn 撞")
            elif a in aliases:
                problems.append(f"别名 {a!r} 重复：{aliases[a]} 与 {tid}")
            else:
                aliases[a] = tid

    lookup = dict(cns)
    for a, owner in aliases.items():
        lookup.setdefault(a, owner)
    for tid, cn in ids.items():
        lookup.setdefault(tid, tid)
    return problems, lookup


def main(argv: list[str]) -> int:
    if any(a not in ("--list",) for a in argv):
        return emit("usage", "terms.py [--list]", 2)

    rows, problems = load_terms()
    words, claim_problems = load_claim_terms()
    problems += claim_problems

    if rows:
        row_problems, lookup = check_rows(rows)
        problems += row_problems
        unmapped = [w for w in words if w not in lookup]
        if unmapped:
            problems.append(f"材料断言用词不在册：{'、'.join(unmapped)}")
        enrolled = len(words) - len(unmapped)
    else:
        lookup, unmapped, enrolled = {}, words, 0

    if "--list" in argv:
        for row in rows:
            aliases = "、".join(row.get("aliases", [])) or "—"
            print(f"  {row.get('id', '?'):<14} {row.get('cn', '?'):<6} "
                  f"[{row.get('status', '?')}] 别名：{aliases}")
            print(f"                 {row.get('definition', '')}")

    print(f"  词条 {len(rows)}｜断言用词 {enrolled}/{len(words)} 在册")
    for p in problems:
        print(f"  [RED] {p}")
    if problems:
        return emit("reject", {"terms": len(rows), "claim_terms": len(words),
                               "enrolled": enrolled, "problems": problems}, 1)
    return emit("ok", {"terms": len(rows), "claim_terms": len(words),
                       "enrolled": enrolled, "problems": []}, 0)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

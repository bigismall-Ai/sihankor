#!/usr/bin/env python3
"""铭牌索引（platec）——把 device-plates.toml 映射成只读索引，机器维护。

用法：
    python3 py/platec.py --write     # 重生成 generated/model/plate-map.tsv
    python3 py/platec.py --check     # 新鲜度＋落点＋裁定＋impl 解析（门禁用）
    python3 py/platec.py --selftest  # 负例自检（坏 impl／未签裁定／缺字段／陈旧）
退出码：0＝绿/已写；1＝有红；2＝用法错。

判据：
  · 每张牌必有 id／sig／spec／prov／ruling／impl；
  · impl 形如 `<仓内相对路径>:<符号>`，文件存在、符号在该文件里真实存在（Python 走 AST）；
  · ruling 指向 core/law/rulings/<slug>.md 且已签发；prov 指向的裁定同样已签；
  · 索引＝机器生成，手改即红（新鲜度）。
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import sys
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLATES = ROOT / "core" / "law" / "device-plates.toml"
RULINGS = ROOT / "core" / "law" / "rulings"
MAP = ROOT / "generated" / "model" / "plate-map.tsv"
TOOL = "plate-map"
REQUIRED = ("id", "sig", "spec", "prov", "ruling", "impl")
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]*$")
HEADER = "id\timpl\truling\tprov\tsig_sha16\tspec_sha16\twatch"


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


def sha16(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def signed(p: Path) -> bool:
    if not p.is_file():
        return False
    head = p.read_text(encoding="utf-8").splitlines()[0] if p.read_text(encoding="utf-8") else ""
    return not head.rstrip().endswith("（待签）")


def symbols_in(path: Path) -> set[str] | None:
    if path.suffix != ".py":
        return None
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out: set[str] = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            out.add(node.name)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    out.add(target.id)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            out.add(node.target.id)
    return out


def row_problems(row: dict, root: Path = ROOT, rulings: Path = RULINGS) -> list[str]:
    pid = row.get("id", "?")
    problems = []
    missing = [f for f in REQUIRED if not str(row.get(f, "")).strip()]
    if missing:
        return [f"铭牌 {pid} 缺字段 {missing}"]
    impl = str(row["impl"])
    path_s, sep, sym = impl.rpartition(":")
    if not sep or not path_s or not sym:
        return [f"铭牌 {pid} 的 impl 须为 <路径>:<符号>，收到 {impl!r}"]
    p = root / path_s
    if not p.is_file():
        return [f"铭牌 {pid} 的 impl 文件不存在：{path_s}"]
    names = symbols_in(p)
    if names is not None and sym not in names:
        return [f"铭牌 {pid} 的 impl 符号 {sym} 不在 {path_s} 顶层"]
    if not SLUG.fullmatch(str(row["ruling"])):
        problems.append(f"铭牌 {pid} 的 ruling 不是合法 slug：{row['ruling']!r}")
    rp = rulings / f"{row['ruling']}.md"
    if not rp.is_file():
        problems.append(f"铭牌 {pid} 的 ruling 不在场：{rp.name}")
    elif not signed(rp):
        problems.append(f"铭牌 {pid} 的 ruling 未签发：{rp.name}")
    prov = Path(str(row["prov"]))
    if not prov.is_absolute():
        prov = root / prov
    if not prov.is_file():
        problems.append(f"铭牌 {pid} 的 prov 不在场：{row['prov']}")
    elif prov.is_relative_to(rulings) and not signed(prov):
        problems.append(f"铭牌 {pid} 的 prov 未签发：{prov.name}")
    return problems


def render(rows: list[dict], root: Path = ROOT,
           rulings: Path = RULINGS) -> tuple[str, list[str]]:
    problems: list[str] = []
    lines = [HEADER]
    seen: set[str] = set()
    for row in sorted(rows, key=lambda r: str(r.get("id", ""))):
        pid = str(row.get("id", ""))
        if pid in seen:
            problems.append(f"铭牌 id 重复：{pid}")
        seen.add(pid)
        problems += row_problems(row, root=root, rulings=rulings)
        lines.append("\t".join([
            pid, str(row.get("impl", "")), str(row.get("ruling", "")),
            str(row.get("prov", "")), sha16(str(row.get("sig", ""))),
            sha16(str(row.get("spec", ""))), str(row.get("watch", "")),
        ]))
    return "\n".join(lines) + "\n", problems


def load_rows(path: Path = PLATES) -> list[dict]:
    doc = tomllib.loads(path.read_text(encoding="utf-8"))
    return doc.get("plate", [])


def check(path: Path = PLATES, map_path: Path = MAP) -> tuple[list[str], bool, str]:
    text, problems = render(load_rows(path))
    fresh = map_path.is_file() and map_path.read_text(encoding="utf-8") == text
    return problems, fresh, text


def main(argv: list[str]) -> int:
    args = set(argv)
    if "--selftest" in args:
        return selftest()
    if "--write" in args:
        problems, _fresh, text = check()
        if problems:
            for p in problems:
                print(f"  [RED] {p}")
            return emit("reject", problems, 1)
        MAP.parent.mkdir(parents=True, exist_ok=True)
        MAP.write_text(text, encoding="utf-8")
        print(f"  已生成 {MAP.relative_to(ROOT)}（{len(text.splitlines()) - 1} 张牌）")
        return emit("ok", {"map": str(MAP.relative_to(ROOT))}, 0)
    if "--check" in args:
        problems, fresh, _text = check()
        for p in problems:
            print(f"  [RED] {p}")
        if not fresh:
            problems.append("铭牌索引不新鲜（重跑 platec --write）")
            print("  [RED] 铭牌索引不新鲜（重跑 platec --write）")
        if problems:
            return emit("reject", problems, 1)
        print(f"  铭牌索引新鲜｜{len(load_rows())} 张牌｜impl／裁定／出处全可解")
        return emit("ok", {"rows": len(load_rows())}, 0)
    print("用法：platec.py --write | --check | --selftest")
    return emit("usage", "platec.py --write | --check | --selftest", 2)


def selftest() -> int:
    import tempfile
    ok = True

    def rec(name, cond, detail=""):
        nonlocal ok
        ok = ok and bool(cond)
        print(f"  [{'PASS' if cond else 'FAIL'}] {name}" + (f"   ← {detail}" if not cond else ""))

    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        (td / "rulings").mkdir()
        (td / "mod.py").write_text("def foo():\n    pass\n", encoding="utf-8")
        (td / "rulings" / "good.md").write_text("# good\n\n本件已签发。\n", encoding="utf-8")
        (td / "rulings" / "draft.md").write_text("# draft（待签）\n", encoding="utf-8")
        good = {"id": "x", "sig": "口：a → b", "spec": "规格", "prov": str(td / "rulings" / "good.md"),
                "ruling": "good", "impl": str(td / "mod.py") + ":foo"}

        rec("正例·impl 符号与已签裁定齐",
            not row_problems(dict(good), root=td, rulings=td / "rulings"))
        bad = dict(good, impl=str(td / "mod.py") + ":missing")
        rec("负例·impl 符号不存在即红",
            any("符号" in x for x in row_problems(bad, root=td, rulings=td / "rulings")))
        bad = dict(good, ruling="draft")
        rec("负例·裁定未签发即红",
            any("未签发" in x for x in row_problems(bad, root=td, rulings=td / "rulings")))
        bad = dict(good); bad.pop("impl")
        rec("负例·缺字段即红",
            any("缺字段" in x for x in row_problems(bad, root=td, rulings=td / "rulings")))
        text, problems = render([good], root=td, rulings=td / "rulings")
        rec("正例·索引渲染确定（同料两次同字节）",
            render([good], root=td, rulings=td / "rulings")[0] == text and not problems)
        bad = dict(good, impl=str(td / "mod.py") + ":missing")
        rec("负例·坏牌进红单",
            bool(render([bad], root=td, rulings=td / "rulings")[1]))
    print(f"  {'全绿' if ok else '有红'}｜platec 自检")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

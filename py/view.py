#!/usr/bin/env python3
"""总览视图（view）——把模型渲成一张单文件 HTML，人双击就能看。

用法：
    python3 py/view.py            # 生成 generated/view/index.html
    python3 py/view.py --open     # 生成并用系统默认浏览器打开
    python3 py/view.py --check    # 重渲并与盘上逐字节比对（确定性与新鲜度）
退出码：0＝成功/一致；1＝不一致；2＝用法错。

纪律：
  · 确定：同输入渲同字节，不写时间戳、不写随机。
  · 不回流：视图只读模型与账册；人改了下一次重渲就覆盖。
  · 不编造：缺什么就标「—」，不拿默认值冒充。
"""
from __future__ import annotations

import hashlib
import html
import json
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = Path(__file__).resolve().parent
MODEL = ROOT / "core" / "mathematical-model"
LAW = ROOT / "core" / "law"
OUT = ROOT / "generated" / "view" / "index.html"

sys.path.insert(0, str(PY))
import tide_poc as tp  # noqa: E402

BOOKS = [
    ("layer-boundary", "层边界（零件怎么拼）"),
    ("tide-transaction", "潮汐事务（怎么跑、怎么回滚）"),
    ("nameplate-registry", "铭牌登记（怎么登记、查重）"),
    ("roundtrip-closure", "回溯闭合（材料、公式、人话对账）"),
    ("intent", "意图识别（认什么、问什么、退不退）"),
]


def sha16(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


def load_claims() -> dict[str, list[str]]:
    doc = tomllib.loads((MODEL / "_material" / "claims.toml").read_text(encoding="utf-8"))
    out: dict[str, list[str]] = {}
    for c in doc.get("claim", []):
        for fid in c.get("derived_to", []):
            out.setdefault(fid, []).append(c["id"])
    return out


def load_witness() -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for path in sorted((PY / "witness").glob("*.toml")):
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
        for case in doc.get("case", []):
            out.setdefault(case.get("fact", ""), []).append(case.get("id", "?"))
    return out


def load_legacy() -> set[str]:
    doc = tomllib.loads((LAW / "coverage.toml").read_text(encoding="utf-8"))
    return set(doc.get("legacy", {}).get("fact_ids", []))


def load_roles() -> dict[str, str]:
    rows = tomllib.loads((LAW / "signature.toml").read_text(encoding="utf-8"))["symbol"]
    return {r["name"]: r.get("role", "?") for r in rows}


def load_books() -> dict[str, list[dict]]:
    books: dict[str, list[dict]] = {}
    for name, _title in BOOKS:
        doc = tomllib.loads((MODEL / f"{name}.toml").read_text(encoding="utf-8"))
        books[name] = doc.get("formula", [])
    return books


def render() -> str:
    tp.reset_state()
    tp.load_axioms()
    tp.load_records()
    tp.load_and_register()
    ident = {fid: f["identity"] for fid, f in tp.REG.items()}
    claims = load_claims()
    witness = load_witness()
    legacy = load_legacy()
    roles = load_roles()
    books = load_books()

    total = len(tp.REG)
    covered = [f for f in tp.REG if f in claims and f in witness]
    axioms = sorted(tp.AXIOMS)
    role_count: dict[str, int] = {}
    for r in roles.values():
        role_count[r] = role_count.get(r, 0) + 1
    red = [f for f in tp.REG if f not in claims and f not in legacy]
    no_wit = [f for f in tp.REG if f not in witness and f not in legacy]

    src = "identities@" + sha16((ROOT / "generated" / "model" / "identities.tsv").read_bytes())
    parts: list[str] = []
    parts.append(f"<!-- source: {src} -->")
    parts.append("<!doctype html><html lang=zh><meta charset=utf-8>")
    parts.append("<title>司衡模型总览</title>")
    parts.append("""<style>
body{font:15px/1.6 -apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif;margin:0;background:#fafafa;color:#1a1a1a}
header{background:#111;color:#fff;padding:20px 28px}
header h1{margin:0;font-size:20px;font-weight:600}
header p{margin:6px 0 0;color:#aaa;font-size:13px}
main{max-width:1180px;margin:0 auto;padding:24px}
.cards{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:24px}
.card{background:#fff;border:1px solid #e5e5e5;border-radius:10px;padding:14px 18px;min-width:140px}
.card .n{font-size:26px;font-weight:600}
.card .k{color:#777;font-size:12px}
h2{font-size:16px;margin:28px 0 10px;border-left:4px solid #111;padding-left:10px}
table{width:100%;border-collapse:collapse;background:#fff;border:1px solid #e5e5e5;border-radius:8px;overflow:hidden;font-size:13px}
th{background:#f3f3f3;text-align:left;padding:8px;font-weight:600}
td{padding:8px;border-top:1px solid #eee;vertical-align:top}
code{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px}
.ok{color:#1a7f37}.no{color:#b42318}
.bad{background:#fff1f0}
.muted{color:#999}.tag{background:#eee;color:#666;border-radius:4px;padding:1px 6px;font-size:11px}
details{margin:6px 0}
summary{cursor:pointer;color:#555}
</style>""")
    parts.append("<header><h1>司衡模型总览</h1>")
    parts.append(f"<p>生成物，勿手改 · 源 {html.escape(src)} · 公式 {total} 条 · 公理 {len(axioms)} 条</p></header>")
    parts.append("<main>")
    parts.append("<div class=cards>")
    for n, k in [(total, "公式"), (len(axioms), "公理"),
                 (len(covered), "有出处且有见证"),
                 (len(red), "缺出处"), (len(no_wit), "缺见证"),
                 (role_count.get("undefined", 0), "待定义符号")]:
        cls = "no" if k in ("缺出处", "缺见证", "待定义符号") and n else ""
        parts.append(f"<div class=card><div class='n {cls}'>{n}</div><div class=k>{k}</div></div>")
    parts.append("</div>")

    parts.append("<h2>红黄灯</h2><table><tr><th>项</th><th>数量</th><th>点名</th></tr>")
    def row(name, items):
        cls = "bad" if items else ""
        names = "、".join(items[:20]) + ("…" if len(items) > 20 else "")
        parts.append(f"<tr class={cls}><td>{name}</td><td>{len(items)}</td><td>{html.escape(names) or '—'}</td></tr>")
    row("缺材料出处（且不在存量表）", red)
    row("缺见证（且不在存量表）", sorted(no_wit))
    row("符号待定义", sorted(n for n, r in roles.items() if r == "undefined"))
    parts.append("</table>")
    parts.append("<p class=muted>「存量」＝通道建成前就在册的公式（见 core/law/coverage.toml 存量表），"
                 "出处与见证尚未补誊；不是漏显示，也不拿默认值冒充。</p>")

    for name, title in BOOKS:
        rows = sorted(books[name], key=lambda f: f["fact_id"])
        parts.append(f"<h2>{html.escape(title)}　<code>{name}</code></h2>")
        parts.append("<table><tr><th>编号</th><th>人话</th><th>公式</th><th>身份</th><th>出处</th><th>见证</th></tr>")
        for f in rows:
            fid = f["fact_id"]
            c = claims.get(fid, [])
            w = witness.get(fid, [])
            cls = " class=bad" if (fid in red or fid in no_wit) else ""
            idshort = ident.get(fid, "")
            claim_cell = ('✓ ' + html.escape('、'.join(c))) if c else (
                '<span class=tag>存量</span>' if fid in legacy else '<span class=no>—</span>')
            wit_cell = ('✓ ' + html.escape('、'.join(w))) if w else (
                '<span class=tag>存量</span>' if fid in legacy else '<span class=no>—</span>')
            parts.append(
                f"<tr{cls}><td><code>{html.escape(fid)}</code></td>"
                f"<td>{html.escape(f.get('semantic_label', ''))}</td>"
                f"<td><code>{html.escape(f.get('expression', ''))}</code>"
                f"<details><summary>人话</summary>{html.escape(f.get('gloss', ''))}</details></td>"
                f"<td><code>{html.escape(idshort[:12])}</code></td>"
                f"<td>{claim_cell}</td><td>{wit_cell}</td></tr>")
        parts.append("</table>")

    parts.append("</main></html>")
    return "\n".join(parts) + "\n"


def main(argv: list[str]) -> int:
    if any(a not in ("--open", "--check") for a in argv):
        print(json.dumps({"tool": "view", "status": "usage",
                          "detail": "view.py [--open|--check]", "forms_pending": []},
                         ensure_ascii=False))
        return 2
    text = render()
    if "--check" in argv:
        ok = OUT.is_file() and OUT.read_text(encoding="utf-8") == text
        print("  视图与重渲一致" if ok else "  视图与重渲不一致（需重渲）")
        print(json.dumps({"tool": "view", "status": "ok" if ok else "reject",
                          "detail": {"fresh": ok}, "forms_pending": []}, ensure_ascii=False))
        return 0 if ok else 1
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text, encoding="utf-8")
    print(f"  已生成 {OUT.relative_to(ROOT)}")
    if "--open" in argv:
        subprocess.run(["open", str(OUT)], check=False)
    print(json.dumps({"tool": "view", "status": "ok",
                      "detail": {"path": str(OUT.relative_to(ROOT))}, "forms_pending": []},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

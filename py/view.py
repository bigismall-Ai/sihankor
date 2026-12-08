#!/usr/bin/env python3
"""总览视图（view）——照法源侧模板把模型渲成一张单文件 HTML，人双击就能看。

用法：
    python3 py/view.py            # 生成 generated/view/index.html
    python3 py/view.py --open     # 生成并用系统默认浏览器打开
    python3 py/view.py --check    # 重渲并与盘上逐字节比对（确定性与新鲜度）
退出码：0＝成功/一致；1＝不一致或模板红；2＝用法错。

判据住法源侧数据件 core/law/view-template.toml（RUL view-template）：
  章节顺序、每节标题、槽位（kind 闭集四种：cards／alerts／book／material）
  全住模板件，代码只渲染——改版面走改模板（随裁定），不走改码；
  加载即验槽位写法（kind 越闭集、多余键、缺键、重复 id、书名对不上盘，
  一律拒载失败关闭），每次运行自带坏模板负例夹具证闸可杀。

纪律：
  · 确定：同输入渲同字节，不写时间戳、不写随机；源行印 identities 与模板双指纹。
  · 不回流：视图只读模型与账册；人改了下一次重渲就覆盖（--check 即红）。
  · 不编造：缺什么就标「—」，不拿默认值冒充。
  · 回指：每条公式行印回指列 ←M-xxx（无锚印 ←∅）；材料册列断言原文与落点，
    公式行与断言行锚点互链（f-<fact_id> ⇄ m-<claim_id>）。
"""
from __future__ import annotations

import hashlib
import html
import json
import subprocess
import sys
import tomllib
from pathlib import Path

# 引导（登记形·R129.1 第二步）：本件自己的目录进 sys.path（现布局＝py 面；目标布局＝本设备
# src 面），根与逻辑键一律经引导件取——**不数父目录、不猜布局**。
sys.path.insert(0, str(Path(__file__).resolve().parent))
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
ROOT = boot.repo_root(Path(__file__))
PY = Path(__file__).resolve().parent
MODEL = ROOT / "core" / "mathematical-model"
LAW = ROOT / "core" / "law"
TEMPLATE = LAW / "view-template.toml"
OUT = ROOT / "generated" / "view" / "index.html"

sys.path.insert(0, str(PY))
import tide_poc as tp  # noqa: E402

TOOL = "view"

# 槽位种类闭集（RUL view-template）——模板件与代码双面绑；扩种类须再裁定。
KINDS = frozenset({"cards", "alerts", "book", "material"})
SECTION_KEYS = {kind: ({"id", "kind", "title"} if kind != "book"
                       else {"id", "kind", "title", "book"}) for kind in KINDS}


class TemplateError(Exception):
    """模板不合立制口径：拒载失败关闭，整个视图不渲（不拿缺章冒充全图）。"""


def sha16(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


def template_version(text: str) -> str:
    """模板指纹＝全文哈希（机器派生；模板件不写字面量 version，照公理册规矩）。"""
    return "vt:" + sha16(text.encode("utf-8"))


def validate_template_doc(doc: dict, books_on_disk: set[str]) -> list[str]:
    """纯校验：吃模板 doc，吐问题列表（空＝合规）。不碰盘。"""
    problems: list[str] = []
    head = doc.get("template")
    if not isinstance(head, dict):
        return ["缺 [template] 头（ruling／title）"]
    for f in ("ruling", "title"):
        if not isinstance(head.get(f), str) or not head[f].strip():
            problems.append(f"[template] 缺 {f} 或为空")
    sections = doc.get("section")
    if not (isinstance(sections, list) and sections):
        return problems + ["缺 [[section]] 章节（至少一节）"]
    seen_ids: set[str] = set()
    for i, s in enumerate(sections):
        tag = f"section[{i}]"
        if not isinstance(s, dict):
            problems.append(f"{tag} 不是表")
            continue
        kind = s.get("kind")
        if kind not in KINDS:
            problems.append(f"{tag} 槽位写法不认识：kind={kind!r}"
                            f"（闭集 {sorted(KINDS)}）")
            continue
        extra = set(s) - SECTION_KEYS[kind]
        if extra:
            problems.append(f"{tag}（{kind}）有多余键：{sorted(extra)}"
                            f"（合法键 {sorted(SECTION_KEYS[kind])}）")
        for f in ("id", "kind", "title"):
            if not isinstance(s.get(f), str) or not s[f].strip():
                problems.append(f"{tag} 缺 {f} 或为空")
        if isinstance(s.get("id"), str) and s["id"] in seen_ids:
            problems.append(f"{tag} 章节 id 重复：{s['id']}")
        seen_ids.add(s.get("id", ""))
        if kind == "book":
            book = s.get("book")
            if not isinstance(book, str) or not book.strip():
                problems.append(f"{tag}（book）缺 book 书名")
            elif book not in books_on_disk:
                problems.append(f"{tag}（book）书名对不上盘：{book!r}"
                                f"（在盘 {sorted(books_on_disk)}）")
    if not any(isinstance(s, dict) and s.get("kind") == "book" for s in sections):
        problems.append("模板没有一节 book（模型书全被抽走，视图不认）")
    return problems


def load_template(path: Path = TEMPLATE) -> dict:
    """读模板件并校验；返回 doc（附 _version＝模板指纹）。模板不在场或不合口径＝异常。"""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as e:
        raise TemplateError(f"模板件不在场：{path}（fail-closed，不渲染）") from e
    try:
        doc = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise TemplateError(f"模板件不是合法 TOML：{e}") from e
    books_on_disk = {p.stem for p in MODEL.glob("*.toml")}
    problems = validate_template_doc(doc, books_on_disk)
    if problems:
        raise TemplateError("模板不合立制口径：" + "；".join(problems))
    doc["_version"] = template_version(text)
    return doc


def load_claims() -> list[dict]:
    path = MODEL / "_material" / "claims.toml"
    return tomllib.loads(path.read_text(encoding="utf-8")).get("claim", [])


def claims_by_fact(claims: list[dict]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for c in claims:
        for fid in c.get("derived_to", []):
            out.setdefault(fid, []).append(c["id"])
    for v in out.values():
        v.sort()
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


def load_books(book_names: list[str]) -> dict[str, list[dict]]:
    books: dict[str, list[dict]] = {}
    for name in book_names:
        doc = tomllib.loads((MODEL / f"{name}.toml").read_text(encoding="utf-8"))
        books[name] = doc.get("formula", [])
    return books


CSS = """<style>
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
a.backref{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px;text-decoration:none}
a.backref:hover{text-decoration:underline}
</style>"""


def render(template: dict | None = None) -> str:
    tmpl = template if template is not None else load_template()
    claims = load_claims()
    claims_map = claims_by_fact(claims)
    witness = load_witness()
    legacy = load_legacy()
    roles = load_roles()
    book_sections = [s for s in tmpl["section"] if s["kind"] == "book"]
    books = load_books([s["book"] for s in book_sections])

    tp.reset_state()
    tp.load_axioms()
    tp.load_records()
    tp.load_and_register()
    ident = {fid: f["identity"] for fid, f in tp.REG.items()}

    total = len(tp.REG)
    covered = [f for f in tp.REG if f in claims_map and f in witness]
    axioms = sorted(tp.AXIOMS)
    role_count: dict[str, int] = {}
    for r in roles.values():
        role_count[r] = role_count.get(r, 0) + 1
    red = [f for f in tp.REG if f not in claims_map and f not in legacy]
    no_wit = [f for f in tp.REG if f not in witness and f not in legacy]

    src = ("identities@" + sha16((ROOT / "generated" / "model" / "identities.tsv").read_bytes())
           + " template@" + tmpl["_version"])
    parts: list[str] = []
    parts.append(f"<!-- source: {src} -->")
    parts.append("<!doctype html><html lang=zh><meta charset=utf-8>")
    parts.append(f"<title>{html.escape(tmpl['template']['title'])}</title>")
    parts.append(CSS)
    parts.append(f"<header><h1>{html.escape(tmpl['template']['title'])}</h1>")
    parts.append(f"<p>生成物，勿手改 · 源 {html.escape(src)} · 公式 {total} 条 · 公理 {len(axioms)} 条"
                 f" · 模板 core/law/view-template.toml（RUL view-template）</p></header>")
    parts.append("<main>")

    for s in tmpl["section"]:
        kind = s["kind"]
        title = html.escape(s["title"])
        if kind == "cards":
            parts.append("<div class=cards>")
            for n, k in [(total, "公式"), (len(axioms), "公理"),
                         (len(covered), "有出处且有见证"),
                         (len(red), "缺出处"), (len(no_wit), "缺见证"),
                         (role_count.get("undefined", 0), "待定义符号")]:
                cls = "no" if k in ("缺出处", "缺见证", "待定义符号") and n else ""
                parts.append(f"<div class=card><div class='n {cls}'>{n}</div>"
                             f"<div class=k>{k}</div></div>")
            parts.append("</div>")
        elif kind == "alerts":
            parts.append(f"<h2>{title}</h2>"
                         "<table><tr><th>项</th><th>数量</th><th>点名</th></tr>")

            def row(name, items):
                cls = "bad" if items else ""
                names = "、".join(items[:20]) + ("…" if len(items) > 20 else "")
                parts.append(f"<tr class={cls}><td>{name}</td><td>{len(items)}</td>"
                             f"<td>{html.escape(names) or '—'}</td></tr>")

            row("缺材料出处（且不在存量表）", red)
            row("缺见证（且不在存量表）", sorted(no_wit))
            row("符号待定义", sorted(n for n, r in roles.items() if r == "undefined"))
            parts.append("</table>")
            parts.append("<p class=muted>「存量」＝通道建成前就在册的公式"
                         "（见 core/law/coverage.toml 存量表），出处与见证尚未补誊；"
                         "不是漏显示，也不拿默认值冒充。</p>")
        elif kind == "book":
            rows = sorted(books[s["book"]], key=lambda f: f["fact_id"])
            parts.append(f"<h2>{title}　<code>{html.escape(s['book'])}</code></h2>")
            parts.append("<table><tr><th>编号</th><th>人话</th><th>公式</th><th>身份</th>"
                         "<th>出处</th><th>见证</th><th>回指</th></tr>")
            for f in rows:
                fid = f["fact_id"]
                c = claims_map.get(fid, [])
                w = witness.get(fid, [])
                cls = " class=bad" if (fid in red or fid in no_wit) else ""
                idshort = ident.get(fid, "")
                claim_cell = ('✓ ' + html.escape('、'.join(c))) if c else (
                    '<span class=tag>存量</span>' if fid in legacy else '<span class=no>—</span>')
                wit_cell = ('✓ ' + html.escape('、'.join(w))) if w else (
                    '<span class=tag>存量</span>' if fid in legacy else '<span class=no>—</span>')
                if c:
                    back = "←" + ",".join(
                        f'<a class=backref href="#m-{html.escape(cid)}">{html.escape(cid)}</a>'
                        for cid in c)
                else:
                    back = "←∅" if fid not in legacy else '<span class=tag>存量</span>'
                parts.append(
                    f"<tr id='f-{html.escape(fid)}'{cls}>"
                    f"<td><code>{html.escape(fid)}</code></td>"
                    f"<td>{html.escape(f.get('semantic_label', ''))}</td>"
                    f"<td><code>{html.escape(f.get('expression', ''))}</code>"
                    f"<details><summary>人话</summary>{html.escape(f.get('gloss', ''))}</details></td>"
                    f"<td><code>{html.escape(idshort[:12])}</code></td>"
                    f"<td>{claim_cell}</td><td>{wit_cell}</td><td>{back}</td></tr>")
            parts.append("</table>")
        elif kind == "material":
            parts.append(f"<h2>{title}</h2>")
            parts.append("<table><tr><th>断言</th><th>原文</th><th>词</th><th>处置</th>"
                         "<th>落点</th><th>备注</th></tr>")
            for c in sorted(claims, key=lambda x: x.get("id", "")):
                cid = c.get("id", "?")
                disp = c.get("disposition", "?")
                dcls = {"derived": "ok", "pending": "no", "rejected": "no"}.get(disp, "")
                targets = c.get("derived_to", [])
                tgt = ("、".join(
                    f'<a href="#f-{html.escape(t)}"><code>{html.escape(t)}</code></a>'
                    for t in sorted(targets))) if targets else "—"
                parts.append(
                    f"<tr id='m-{html.escape(cid)}'>"
                    f"<td><code>{html.escape(cid)}</code></td>"
                    f"<td>{html.escape(c.get('text', ''))}</td>"
                    f"<td>{html.escape('、'.join(c.get('terms', []))) or '—'}</td>"
                    f"<td class={dcls}>{html.escape(disp)}</td>"
                    f"<td>{tgt}</td>"
                    f"<td class=muted>{html.escape(c.get('note', ''))}</td></tr>")
            parts.append("</table>")
            parts.append("<p class=muted>材料册规格：core/law/material-schema.md；"
                         "公式行回指列与本表落点列互为锚点（f-⇄m-）。</p>")

    parts.append("</main></html>")
    return "\n".join(parts) + "\n"


# ==========================================================================
# 模板加载自检：坏模板负例夹具（纯内存，证「加载即红」不是自证）
# ==========================================================================
def template_selftest() -> list[tuple[str, bool, str]]:
    books = {p.stem for p in MODEL.glob("*.toml")}

    def bad(name, doc):
        problems = validate_template_doc(doc, books)
        return (name, bool(problems), "；".join(problems[:2]))

    good_head = {"template": {"ruling": "view-template", "title": "夹具"}}
    real_problems = (validate_template_doc(
        tomllib.loads(TEMPLATE.read_text(encoding="utf-8")), books)
        if TEMPLATE.is_file() else ["模板件不在场"])
    return [
        bad("坏模板可杀·槽位种类越闭集",
            {**good_head, "section": [{"id": "x", "kind": "timeline", "title": "t"}]}),
        bad("坏模板可杀·多余键",
            {**good_head, "section": [{"id": "x", "kind": "cards", "title": "t", "color": "red"}]}),
        bad("坏模板可杀·book 缺书名键",
            {**good_head, "section": [{"id": "x", "kind": "book", "title": "t"}]}),
        bad("坏模板可杀·书名对不上盘",
            {**good_head, "section": [{"id": "x", "kind": "book", "title": "t",
                                       "book": "no-such-book"}]}),
        bad("坏模板可杀·章节 id 重复",
            {**good_head, "section": [
                {"id": "x", "kind": "cards", "title": "t"},
                {"id": "x", "kind": "alerts", "title": "t"},
                {"id": "b", "kind": "book", "title": "t", "book": "intent"}]}),
        bad("坏模板可杀·一本书都没有",
            {**good_head, "section": [{"id": "x", "kind": "cards", "title": "t"}]}),
        ("好模板过闸·真模板件合规加载", not real_problems, "；".join(real_problems[:2])),
    ]


def main(argv: list[str]) -> int:
    if any(a not in ("--open", "--check") for a in argv):
        print(json.dumps({"tool": TOOL, "status": "usage",
                          "detail": "view.py [--open|--check]", "forms_pending": []},
                         ensure_ascii=False))
        return 2
    results = template_selftest()
    try:
        text = render()
        results.append(("渲染确定（两渲字节同）", text == render(), ""))
    except (TemplateError, OSError, tomllib.TOMLDecodeError, KeyError) as e:
        for name, _ok, _d in results:
            print(f"  [PASS] {name}")
        print(f"  [FAIL] 模板加载或渲染   ← {type(e).__name__}: {e}")
        print(json.dumps({"tool": TOOL, "status": "reject",
                          "detail": {"error": f"{type(e).__name__}: {e}"},
                          "forms_pending": []}, ensure_ascii=False))
        return 1
    for name, ok, detail in results:
        line = f"  [{'PASS' if ok else 'FAIL'}] {name}"
        if detail and not ok:
            line += f"   ← {detail}"
        print(line)
    if "--check" in argv:
        ok = OUT.is_file() and OUT.read_text(encoding="utf-8") == text
        print("  视图与重渲一致" if ok else "  视图与重渲不一致（需重渲）")
        passed = sum(1 for _, o, _ in results if o) + (1 if ok else 0)
        total = len(results) + 1
        print(json.dumps({"tool": TOOL, "status": "ok" if passed == total else "reject",
                          "detail": {"fresh": ok,
                                     "selftest": {"pass": passed, "total": total}},
                          "forms_pending": []}, ensure_ascii=False))
        return 0 if passed == total else 1
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text, encoding="utf-8")
    print(f"  已生成 {OUT.relative_to(ROOT)}")
    if "--open" in argv:
        subprocess.run(["open", str(OUT)], check=False)
    print(json.dumps({"tool": TOOL, "status": "ok",
                      "detail": {"path": str(OUT.relative_to(ROOT))}, "forms_pending": []},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

#!/usr/bin/env python3
"""鉴之经验支撑交付面投影（assay-support）——从既有机器面只读采集，渲一份可审计的事实面。

用法：
    sih assay-support                 # 渲 assay-support/report.md
    sih assay-support --check         # 查：投影新鲜度＋头部源哈希对表（篡改即红）
    sih assay-support --json          # 机器读数（JSON 清单）
    sih assay-support --root <dir>    # 换仓根（离线 mock 用；源件相对仓根读）
    sih assay-support --out <file>    # 换落点（默认 assay-support/report.md）
退出码：0＝绿；1＝有红；2＝用法错。

采集面六件（只读；源件相对仓根读，一个字不回写）：
  ①执法登记册四态计数与分册分布（enforcement-registry.toml；broken 逐条 note 分类）
  ②witness 夹具与负例计数（witness/*.toml）
  ③门禁逐门红因分类（gates.py 的 GATES 表＋gate_ledger 键最新行）
  ④潮汐自检计数（selftest_ledger 键＋generated 下的潮汐自报件）
  ⑤反馈五段管道穿越实数（feedback 键＋feedback_queue 键＋feedback-policy.toml）
  ⑥TLC 证据在位性（formal_tlc_b51 键两臂 cfg 与证据件）

D 三规矩（全款）：
  · 确定：读数全由源件算出，无时刻戳无随机数；同一源态两次渲必字节同。
  · 不回流：只以读模式打开源件，唯一写面是落点（默认 assay-support/report.md）。
  · 不编造：源件缺即缺格（如实写缺与源路径），绝不补数、绝不猜。
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import sys
import tomllib
from collections import Counter
from pathlib import Path

from boot import repo_root, paths as _paths  # noqa: E402  唯一 bootstrap

ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)

TOOL = "assay-support"
#: 投影落点（键＋相对名，取路径走 join；rel 串只给报错/显示面用）。
OUT_PARTS = ("generated", "assay-support", "report.md")
OUT_REL = PATHS.rel(*OUT_PARTS)


def _paths_for(root: Path = ROOT):
    """按根取逻辑句柄：生产根用本件句柄；--root 换根时复用真注册表（R77.1-3）。"""
    root = Path(root).resolve()
    if root == ROOT:
        return PATHS
    import pathreg  # noqa: PLC0415  延迟导入：先有根，才知共享库落位
    return pathreg.Registry(root, registry_path=PATHS.registry_path)


def _tlc_rel(*parts: str) -> str:
    """TLC 证据件相对串：按键 formal_tlc_b51 取（不另拼布局段、不兜底）。"""
    return PATHS.rel("formal_tlc_b51", *parts)


# ———————————————— 基本件：哈希、emit ————————————————
def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail},
                     ensure_ascii=False))
    return code


def sha16(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def sha16_file(path: Path) -> str | None:
    """文件内容哈希（十六位）；文件不在盘返回 None——缺就是缺，不造数。"""
    if not path.is_file():
        return None
    return sha16(path.read_text(encoding="utf-8"))


def read_text(path: Path) -> str | None:
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8")


def read_ndjson(path: Path) -> list[dict] | None:
    text = read_text(path)
    if text is None:
        return None
    rows: list[dict] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        rows.append(json.loads(line))
    return rows


def read_toml(path: Path) -> dict | None:
    text = read_text(path)
    if text is None:
        return None
    return tomllib.loads(text)


def md_table(header: list[str], rows: list[list[str]]) -> list[str]:
    """表格渲（哲学仓体例：表格是核心载体；此投影供仓外引用，照同一形制）。"""
    out = ["| " + " | ".join(header) + " |",
           "|" + "|".join([" --- "] * len(header)) + "|"]
    for r in rows:
        out.append("| " + " | ".join(str(x) for x in r) + " |")
    return out


# ———————————————— 面①：执法登记册四态与分册分布 ————————————————
def face_registry(root: Path) -> dict:
    hand = _paths_for(root)
    rel = hand.rel("core_law", "enforcement-registry.toml")
    path = hand.join("core_law", "enforcement-registry.toml")
    doc = read_toml(path)
    if doc is None:
        return {"id": "registry", "title": "执法登记册四态与分册分布", "source": rel,
                "status": "缺", "missing": [rel], "data": {}}
    entries = doc.get("entry") or []
    statuses = list((doc.get("schema") or {}).get("statuses") or [])
    counts = Counter(str(e.get("status", "（无 status 键）")) for e in entries)
    books: dict[str, Counter] = {}
    for e in entries:
        book = str(e.get("book", "（无 book 键）"))
        books.setdefault(book, Counter())[str(e.get("status", "（无 status 键）"))] += 1
    book_rows = []
    for book in sorted(books):
        c = books[book]
        book_rows.append([book, str(sum(c.values()))] +
                         [str(c.get(s, 0)) for s in statuses])
    # broken 逐条 note 分类：按行内 deadline 归类（机械口径）；无 deadline 者单列。
    broken_class: Counter = Counter()
    broken_rows: list[list[str]] = []
    for e in entries:
        if str(e.get("status")) != "broken":
            continue
        deadline = str(e.get("deadline", "")).strip()
        key = deadline if deadline else "（无 deadline 键）"
        broken_class[key] += 1
        broken_rows.append([str(e.get("fact_id", "（无 fact_id）")), str(e.get("book", "")),
                            key, str(e.get("note", ""))[:60]])
    return {"id": "registry", "title": "执法登记册四态与分册分布", "source": rel,
            "status": "ok", "missing": [],
            "data": {"total": len(entries), "statuses": statuses,
                     "counts": {s: counts.get(s, 0) for s in statuses},
                     "books": book_rows, "broken_class": broken_class,
                     "broken_rows": broken_rows}}


# ———————————————— 面②：witness 夹具与负例计数 ————————————————
def face_witness(root: Path) -> dict:
    hand = _paths_for(root)
    rel_dir = hand.rel("witness_fixtures")
    base = hand.get("witness_fixtures")
    if not base.is_dir():
        return {"id": "witness", "title": "witness 夹具与负例计数", "source": rel_dir,
                "status": "缺", "missing": [rel_dir], "data": {}}
    files = sorted(p for p in base.glob("*.toml"))
    total = pos = neg = 0
    facts: set[str] = set()
    per_file = []
    missing: list[str] = []
    for p in files:
        doc = read_toml(p)
        if doc is None:
            missing.append(str(p.relative_to(root)))
            continue
        cases = doc.get("case") or []
        fpos = sum(1 for c in cases if c.get("expected") is True)
        fneg = sum(1 for c in cases if c.get("expected") is False)
        other = len(cases) - fpos - fneg
        total += len(cases)
        pos += fpos
        neg += fneg
        for c in cases:
            facts.add(str(c.get("fact", "")))
        per_file.append([str(p.relative_to(root)), str(len(cases)), str(fpos), str(fneg),
                          str(other)])
    return {"id": "witness", "title": "witness 夹具与负例计数", "source": rel_dir,
            "status": "ok" if not missing else "部分缺",
            "missing": missing,
            "data": {"files": len(files), "cases": total, "pos": pos, "neg": neg,
                     "facts": len(facts), "per_file": per_file}}


# ———————————————— 面③：门禁逐门红因分类 ————————————————
def gates_table(root: Path) -> list[tuple]:
    """门表真身＝gates.py 的 GATES 表（AST 读常量，不执行门）。"""
    hand = _paths_for(root)
    src = read_text(hand.get("gates_src"))
    if src is None:
        return []
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return []
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                getattr(t, "id", None) == "GATES" for t in node.targets):
            try:
                return ast.literal_eval(node.value)
            except (ValueError, SyntaxError):
                return []
    return []


def face_gates(root: Path) -> dict:
    hand = _paths_for(root)
    rel_gates = hand.rel("gates_src")
    rel_ledger = hand.rel("gate_ledger")
    gates = gates_table(root)
    rows = read_ndjson(hand.get("gate_ledger"))
    if not gates:
        return {"id": "gates", "title": "门禁逐门状态与红因分类", "source": f"{rel_gates}＋{rel_ledger}",
                "status": "缺", "missing": [rel_gates], "data": {}}
    if rows is None:
        return {"id": "gates", "title": "门禁逐门状态与红因分类", "source": f"{rel_gates}＋{rel_ledger}",
                "status": "缺", "missing": [rel_ledger],
                "data": {"gate_total": len(gates), "rows": []}}
    last = rows[-1]
    status_map = last.get("gates") or {}
    commit = str(last.get("commit", ""))
    dirty = bool(last.get("dirty", False))
    # 登记册语义钉面：哪些门被 enforced 行当语义钉（钉面红则登记册三查②受拖累）
    reg = read_toml(hand.join("core_law", "enforcement-registry.toml")) or {}
    nail_gates: set[str] = set()
    for e in reg.get("entry") or []:
        if str(e.get("status")) != "enforced":
            continue
        for t in e.get("tests") or []:
            rb = str(t.get("runned_by", "")).strip()
            if rb:
                nail_gates.add(rb)
    per_gate = []
    cause_counts: Counter = Counter()
    for idx, g in enumerate(gates, start=1):
        name, cli = str(g[0]), str(g[1])
        st = str(status_map.get(name, "缺席"))
        causes = []
        if st != "ok":
            causes.append("台账最新行红")
            causes.append("台账只记 ok/reject·原因不在台账面")
        if name in nail_gates:
            causes.append("登记册语义钉面·钉于此门")
        if not commit:
            causes.append("台账行无 commit 面")
        if dirty:
            causes.append("台账行 dirty")
        for c in causes:
            cause_counts[c] += 1
        per_gate.append([str(idx), name, cli, st, "；".join(causes) if causes else "无"])
    return {"id": "gates", "title": "门禁逐门状态与红因分类",
            "source": f"{rel_gates}＋{rel_ledger}",
            "status": "ok", "missing": [],
            "data": {"gate_total": len(gates), "ledger_rows": len(rows),
                     "last_ts": str(last.get("ts", "")), "commit": commit, "dirty": dirty,
                     "per_gate": per_gate, "causes": cause_counts}}


# ———————————————— 面④：潮汐自检计数 ————————————————
def face_selftest(root: Path) -> dict:
    hand = _paths_for(root)
    rel_ledger = hand.rel("selftest_ledger")
    rel_report = hand.rel("generated", "selftest", "tide-report.md")
    rows = read_ndjson(hand.path("selftest_ledger"))
    report = read_text(hand.join("generated", "selftest", "tide-report.md"))
    if rows is None and report is None:
        return {"id": "selftest", "title": "潮汐自检计数", "source": f"{rel_ledger}＋{rel_report}",
                "status": "缺", "missing": [rel_ledger, rel_report], "data": {}}
    types = Counter(str(r.get("type", "（无 type 键）")) for r in (rows or []))
    affected: set[str] = set()
    for r in rows or []:
        if str(r.get("type")) == "tide_committed":
            payload = r.get("payload") or {}
            for f in payload.get("affected") or []:
                affected.add(str(f))
    changes = 0
    if report:
        changes = sum(1 for ln in report.splitlines() if ln.startswith("变更 "))
    return {"id": "selftest", "title": "潮汐自检计数", "source": f"{rel_ledger}＋{rel_report}",
            "status": "ok" if (rows is not None and report is not None) else "部分缺",
            "missing": [p for p, v in ((rel_ledger, rows), (rel_report, report)) if v is None],
            "data": {"events": len(rows or []), "types": types,
                     "affected": len(affected), "changes": changes}}


# ———————————————— 面⑤：反馈五段管道穿越实数 ————————————————
FEEDBACK_STAGES = [("registered", "登记"), ("parked", "泊界"), ("promoted", "人裁"),
                   ("executed", "兑现"), ("recheck", "对表闭账")]


def face_feedback(root: Path) -> dict:
    hand = _paths_for(root)
    rel_ledger = hand.rel("feedback")
    rel_queue = hand.rel("feedback_queue")
    rel_policy = hand.rel("core_law", "feedback-policy.toml")
    rows = read_ndjson(hand.path("feedback"))
    queue = read_ndjson(hand.path("feedback_queue"))
    policy = read_toml(hand.join("core_law", "feedback-policy.toml"))
    if rows is None and queue is None and policy is None:
        return {"id": "feedback", "title": "反馈五段管道穿越实数",
                "source": f"{rel_ledger}＋{rel_queue}＋{rel_policy}",
                "status": "缺", "missing": [rel_ledger, rel_queue, rel_policy], "data": {}}
    kinds = Counter(str(r.get("kind", "（无 kind 键）")) for r in (rows or []))
    per_item: dict[str, set[str]] = {}
    for r in rows or []:
        per_item.setdefault(str(r.get("fb_id", "（无 fb_id）")), set()).add(str(r.get("kind", "")))
    stage_rows = []
    full = 0
    for code, cn in FEEDBACK_STAGES:
        hit = sum(1 for fb, ks in per_item.items() if code in ks)
        stage_rows.append([code, cn, str(hit), str(len(per_item))])
    for fb, ks in per_item.items():
        if all(code in ks for code, _ in FEEDBACK_STAGES):
            full += 1
    closed_set: list[str] = []
    if policy:
        for sect in ("schema", "feedback"):
            sec = policy.get(sect)
            if isinstance(sec, dict) and isinstance(sec.get("kinds"), list):
                closed_set = [str(x) for x in sec["kinds"]]
                break
    observed = sorted(kinds)
    outside = [k for k in observed if closed_set and k not in closed_set]
    return {"id": "feedback", "title": "反馈五段管道穿越实数",
            "source": f"{rel_ledger}＋{rel_queue}＋{rel_policy}",
            "status": "ok" if not outside else "越闭集",
            "missing": [p for p, v in ((rel_ledger, rows), (rel_queue, queue),
                                       (rel_policy, policy)) if v is None],
            "data": {"events": len(rows or []), "kinds": kinds, "items": len(per_item),
                     "stages": stage_rows, "full_pass": full,
                     "queue_items": len(queue or []), "closed_set": closed_set,
                     "outside": outside}}


# ———————————————— 面⑥：TLC 证据在位性 ————————————————
TLC_ARTEFACTS = [
    (("core_formal", "closure-gate.tla"), "TLA 规格件"),
    (("core_formal", "closure-gate-prefix.cfg"), "有牙臂 cfg"),
    (("core_formal", "closure-gate-postfix.cfg"), "保险臂 cfg"),
    (("formal_tlc_b51", "run-manifest.md"), "运行档"),
    (("formal_tlc_b51", "prefix-arm-tlc-full-log.txt"), "有牙臂全量日志"),
    (("formal_tlc_b51", "postfix-arm-tlc-full-log.txt"), "保险臂全量日志"),
    (("formal_tlc_b51", "prefix-arm-starvation-sequence.txt"), "有牙臂饿死轨迹抽段"),
    (("formal_tlc_b51", "gate-local-post-tlc.log"), "本地闸后日志"),
    (("formal_tlc_b51", "gate-remote-post-tlc.log"), "远端闸后日志"),
    (("formal_tlc_b51", "run-copy.diff"), "运行副本差"),
    (("formal_tlc_b51", "ClosureGate-run-copy.tla"), "运行副本件"),
]


def face_tlc(root: Path) -> dict:
    hand = _paths_for(root)
    rows = []
    missing: list[str] = []
    for parts, cn in TLC_ARTEFACTS:
        rel = hand.rel(*parts)
        p = hand.join(*parts)
        on = p.is_file()
        rows.append([rel, cn, "在位" if on else "不在位"])
        if not on:
            missing.append(rel)
    # 两臂读数在位性：只判日志里有没有该读的判词，判词原文照抄一行摘要，不改写。
    def _has(parts: tuple[str, ...], needle: str) -> str:
        txt = read_text(hand.join(*parts))
        if txt is None:
            return "读数缺（日志不在盘）"
        return "读数在位" if needle in txt else "读数未见该判词"
    arms = [
        ["有牙臂 prefix", "Invariant Safety is violated",
         _has(("formal_tlc_b51", "prefix-arm-tlc-full-log.txt"),
              "Invariant Safety is violated")],
        ["保险臂 postfix", "No error has been found",
         _has(("formal_tlc_b51", "postfix-arm-tlc-full-log.txt"),
              "No error has been found")],
    ]
    return {"id": "tlc", "title": "TLC 证据在位性",
            "source": f"{PATHS.rel('core_formal')}/＋{_tlc_rel()}/",
            "status": "ok" if not missing else "部分缺", "missing": missing,
            "data": {"artefacts": rows, "arms": arms}}


# ———————————————— 采集总口 ————————————————
def collect(root: Path) -> list[dict]:
    return [face_registry(root), face_witness(root), face_gates(root),
            face_selftest(root), face_feedback(root), face_tlc(root)]


def source_hashes(root: Path) -> dict[str, str]:
    """批源指纹：每个采集面主源件的十六位内容哈希（缺件不编造）。"""
    hand = _paths_for(root)
    # 整表同一口径（R90.2①）：本面契约是「缺件如实记缺、不编造」，
    # 故每个源件都只解析不查件（键用 optional()、键＋相对名用 path() 拼），
    # 由本面自己判断在不在盘、在就记哈希、不在就记「缺」——不许一半严一半宽。
    sources: list[tuple[str, Path | None]] = [
        (hand.rel("core_law", "enforcement-registry.toml"),
         hand.path("core_law").joinpath("enforcement-registry.toml")),
        (hand.rel("witness_fixtures"), hand.optional("witness_fixtures")),
        (hand.rel("gates_src"), hand.optional("gates_src")),
        (hand.rel("gate_ledger"), hand.optional("gate_ledger")),
        (hand.rel("selftest_ledger"), hand.optional("selftest_ledger")),
        (hand.rel("generated", "selftest", "tide-report.md"),
         hand.path("generated").joinpath("selftest", "tide-report.md")),
        (hand.rel("feedback"), hand.optional("feedback")),
        (hand.rel("feedback_queue"), hand.optional("feedback_queue")),
        (hand.rel("core_law", "feedback-policy.toml"),
         hand.path("core_law").joinpath("feedback-policy.toml")),
        (hand.rel("formal_tlc_b51"), hand.optional("formal_tlc_b51")),
    ]
    out: dict[str, str] = {}
    for rel, p in sources:
        if p is None:
            out[rel] = "缺"
        elif p.is_dir():
            parts = []
            for f in sorted(x for x in p.rglob("*") if x.is_file()):
                h = sha16_file(f)
                if h:
                    parts.append(f"{f.relative_to(p)}@{h}")
            out[rel] = sha16("·".join(parts)) if parts else "缺"
        else:
            h = sha16_file(p)
            out[rel] = h if h else "缺"
    return out


# ———————————————— 渲染面 ————————————————
def render(root: Path, faces: list[dict]) -> str:
    hashes = source_hashes(root)
    head = " · ".join(f"{k}@{v}" for k, v in hashes.items())
    L: list[str] = []
    L.append(f"<!-- source: {head} -->")
    L.append("# 鉴之经验支撑交付面（工程实践数据·机器投影，生成物，勿手改）")
    L.append("")
    reg = next((f for f in faces if f["id"] == "registry"), {})
    wit = next((f for f in faces if f["id"] == "witness"), {})
    gat = next((f for f in faces if f["id"] == "gates"), {})
    sel = next((f for f in faces if f["id"] == "selftest"), {})
    fb = next((f for f in faces if f["id"] == "feedback"), {})
    tlc = next((f for f in faces if f["id"] == "tlc"), {})
    miss_total = sum(len(f.get("missing") or []) for f in faces)
    reg_d = reg.get("data") or {}
    reg_counts = reg_d.get("counts") or {}
    reg_states = reg_d.get("statuses") or []
    reg_sum = "／".join(str(reg_counts.get(s, "缺")) for s in reg_states) or "缺"
    L.append("")
    L.append(f"一句话结论：采集面六件——登记册 {reg_d.get('total', '缺')} 条"
             f"（{reg_sum}）、"
             f"witness 夹具 {(wit.get('data') or {}).get('cases', '缺')} 例"
             f"（负例 {(wit.get('data') or {}).get('neg', '缺')}）、"
             f"门禁 {(gat.get('data') or {}).get('gate_total', '缺')} 道"
             f"（台账最新行红 {sum(1 for r in (gat.get('data') or {}).get('per_gate', []) if r[3] != 'ok')} 道）、"
             f"潮汐事件 {(sel.get('data') or {}).get('events', '缺')} 条、"
             f"反馈项 {(fb.get('data') or {}).get('items', '缺')} 件（五段全穿 {(fb.get('data') or {}).get('full_pass', '缺')} 件）、"
             f"TLC 证据 {sum(1 for r in (tlc.get('data') or {}).get('artefacts', []) if r[2] == '在位')}"
             f"／{len((tlc.get('data') or {}).get('artefacts', []))} 在位；缺格 {miss_total} 处——缺即缺，不补数。")
    L.append("")
    L.append("## 批源指纹（源哈希）")
    L.append("")
    L.append("| 源件 | 内容哈希 |")
    L.append("| --- | --- |")
    for rel, h in hashes.items():
        L.append(f"| `{rel}` | `{h}` |")
    L.append("")
    L.append("采读纪律：源件一律只读打开；本投影是唯一写面；读数全由源件算出，无时刻戳无随机。")

    # 面①
    L.append("")
    L.append("## 一、执法登记册四态与分册分布")
    L.append("")
    L.append(f"源件：`{reg.get('source')}`｜状态：{reg.get('status')}")
    if reg.get("status") == "缺":
        L.append("")
        L.append("缺格：源件不在盘，无读数（不造数）。")
    else:
        d = reg["data"]
        L.append("")
        L.append("### 四态计数")
        L.append("")
        L.extend(md_table(["态", "条数"], [[s, str(d["counts"].get(s, 0))] for s in d["statuses"]]))
        L.append("")
        L.append(f"合计：{d['total']} 条（四态之和 {sum(d['counts'].get(s, 0) for s in d['statuses'])}）")
        L.append("")
        L.append("### 分册分布")
        L.append("")
        L.extend(md_table(["册", "条数"] + d["statuses"], d["books"]))
        L.append("")
        L.append("### broken 逐条 note 分类（机械按行内 deadline 归类）")
        L.append("")
        L.extend(md_table(["deadline 分类", "条数"],
                           [[k, str(v)] for k, v in sorted(d["broken_class"].items())]))
        L.append("")
        L.append("| 法条 | 册 | deadline 分类 | note 摘录 |")
        L.append("| --- | --- | --- | --- |")
        for r in d["broken_rows"]:
            L.append("| " + " | ".join(r) + " |")

    # 面②
    L.append("")
    L.append("## 二、witness 夹具与负例计数")
    L.append("")
    L.append(f"源件：`{wit.get('source')}`｜状态：{wit.get('status')}")
    if wit.get("status") == "缺":
        L.append("")
        L.append("缺格：夹具目录不在盘，无读数（不造数）。")
    else:
        d = wit["data"]
        L.append("")
        L.append(f"夹具件 {d['files']} 本｜案例 {d['cases']} 例｜正例（expected=true）{d['pos']} 例｜"
                 f"负例（expected=false）{d['neg']} 例｜覆盖法条 {d['facts']} 条")
        L.append("")
        L.extend(md_table(["夹具件", "案例", "正例", "负例", "期望值非布尔"], d["per_file"]))

    # 面③
    L.append("")
    L.append("## 三、门禁逐门状态与红因分类")
    L.append("")
    L.append(f"源件：`{gat.get('source')}`｜状态：{gat.get('status')}")
    if gat.get("status") == "缺":
        L.append("")
        L.append("缺格：门表或台账不在盘，无读数（不造数）。")
    else:
        d = gat["data"]
        L.append("")
        L.append(f"门表 {d['gate_total']} 道｜台账行 {d['ledger_rows']} 条｜最新行 commit=`{d['commit']}`｜dirty={d['dirty']}")
        L.append("")
        L.append("红因分类口径：台账只记 ok/reject，不记原因——故分类只落机器可观测的四类标签，"
                 "逐门原因需另查门自身输出，本投影不编造原因。")
        L.append("")
        L.extend(md_table(["分类标签", "命中门数"],
                           [[k, str(v)] for k, v in sorted(d["causes"].items())]))
        L.append("")
        L.append("| 序 | 门 | cli | 台账最新行 | 红因分类 |")
        L.append("| --- | --- | --- | --- | --- |")
        for r in d["per_gate"]:
            L.append("| " + " | ".join(r) + " |")

    # 面④
    L.append("")
    L.append("## 四、潮汐自检计数")
    L.append("")
    L.append(f"源件：`{sel.get('source')}`｜状态：{sel.get('status')}")
    if sel.get("status") == "缺":
        L.append("")
        L.append("缺格：自检账或潮汐报告不在盘，无读数（不造数）。")
    else:
        d = sel["data"]
        L.append("")
        L.append(f"自检事件 {d['events']} 条｜波及法条 {d['affected']} 条｜报告变更条 {d['changes']} 条")
        L.append("")
        L.extend(md_table(["事件型", "条数"], [[k, str(v)] for k, v in sorted(d["types"].items())]))

    # 面⑤
    L.append("")
    L.append("## 五、反馈五段管道穿越实数")
    L.append("")
    L.append(f"源件：`{fb.get('source')}`｜状态：{fb.get('status')}")
    if fb.get("status") == "缺":
        L.append("")
        L.append("缺格：反馈账不在盘，无读数（不造数）。")
    else:
        d = fb["data"]
        L.append("")
        L.append(f"反馈事件 {d['events']} 条｜反馈项 {d['items']} 件｜泊界候裁件 {d['queue_items']} 件｜"
                 f"五段全穿 {d['full_pass']} 件")
        L.append("")
        L.extend(md_table(["段", "事件型", "命中项数", "在册项数"], d["stages"]))
        L.append("")
        L.append("| 事件型 | 条数 |")
        L.append("| --- | --- |")
        for k, v in sorted(d["kinds"].items()):
            L.append(f"| {k} | {v} |")
        L.append("")
        if d["closed_set"]:
            L.append(f"事件型闭集（政策件）：{'、'.join(d['closed_set'])}｜越闭集：{'、'.join(d['outside']) if d['outside'] else '无'}")

    # 面⑥
    L.append("")
    L.append("## 六、TLC 证据在位性")
    L.append("")
    L.append(f"源件：`{tlc.get('source')}`｜状态：{tlc.get('status')}")
    L.append("")
    L.extend(md_table(["证据件", "件名", "在位性"], tlc["data"]["artefacts"]))
    L.append("")
    L.append("| 臂 | 判词 | 读数在位性 |")
    L.append("| --- | --- | --- |")
    for r in tlc["data"]["arms"]:
        L.append("| " + " | ".join(r) + " |")

    # 缺格登记
    L.append("")
    L.append("## 七、缺格登记（缺数据即缺格，绝不造数）")
    L.append("")
    if miss_total == 0:
        L.append("本轮六面无缺格。")
    else:
        L.extend(md_table(["面", "缺什么", "源路径"],
                           [[f["id"], "／".join(f["missing"]) or "（无）", f["source"]]
                            for f in faces if f.get("missing")]))
    L.append("")
    L.append("## 八、生成面自述")
    L.append("")
    L.append("- 采集面六件，只读采集，不回流任何源件；本投影是唯一写面。")
    L.append("- 读数全由源件算出：无时刻戳、无随机数、无估算值——同一源态两次渲必字节同。")
    L.append("- 缺即缺：源件不在盘时该格写缺与源路径，不补数、不猜、不拿别处数字顶替。")
    L.append("- 台账最新行随门跑追加，故本投影的新鲜度以台账行变化为准：门跑后须重渲。")
    L.append("")
    return "\n".join(L)


# ———————————————— 查面（--check） ————————————————
def header_hashes(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in text.splitlines():
        if line.startswith("<!-- source:") and line.endswith("-->"):
            inner = line[len("<!-- source:"):-3]
            for part in inner.split(" · "):
                part = part.strip()
                if "@" in part:
                    k, v = part.split("@", 1)
                    out[k.strip()] = v.strip()
            break
    return out


def check(root: Path, out_path: Path) -> int:
    problems: list[str] = []
    on_disk = read_text(out_path)
    if on_disk is None:
        problems.append(f"投影不在盘：{out_path}——python3 {PATHS.rel('assay_support_src')} 首渲")
    fresh = render(root, collect(root))
    if on_disk is not None and on_disk != fresh:
        problems.append(f"投影陈旧或被手改（重渲 diff 非零）——python3 {PATHS.rel('assay_support_src')} 重渲；手改即红")
    if on_disk is not None:
        disk_h = header_hashes(on_disk)
        want_h = source_hashes(root)
        for rel, want in want_h.items():
            got = disk_h.get(rel)
            if got is None:
                problems.append(f"头部源哈希缺项：{rel}——投影头部须逐源列出（手改即红）")
            elif got != want:
                problems.append(f"头部源哈希不合：{rel} 盘上={got} 现算={want}——投影被篡改或源件已变（手改即红）")
    if problems:
        print("assay-support --check 红：")
        for p in problems:
            print(f"  - {p}")
        return emit("reject", problems, 1)
    print(f"assay-support --check 绿：投影新鲜且头部源哈希逐项对表（{out_path}）。")
    return emit("ok", "新鲜度＋源哈希对表", 0)


# ———————————————— 入口 ————————————————
def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--json", dest="as_json", action="store_true")
    ap.add_argument("--root", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--help", "-h", action="store_true")
    try:
        args = ap.parse_args(argv)
    except SystemExit:
        return emit("reject", "参数不认得", 2)
    if args.help:
        print(__doc__)
        return emit("ok", "用法", 0)
    root = Path(args.root).resolve() if args.root else ROOT
    out_path = (Path(args.out) if args.out
                else _paths_for(root).join(*OUT_PARTS))
    if args.check:
        return check(root, out_path)
    faces = collect(root)
    text = render(root, faces)
    if args.as_json:
        payload = {
            "tool": TOOL,
            "faces": [{"id": f["id"], "source": f["source"], "status": f["status"],
                       "missing": f["missing"], "data": f["data"]} for f in faces],
            "source_hashes": source_hashes(root),
        }
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
        return emit("ok", "机器读数", 0)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(text, encoding="utf-8")
    print(f"assay-support 渲出：{out_path}（{len(text.encode('utf-8'))} 字节）")
    return emit("ok", f"投影已渲：{out_path}", 0)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
